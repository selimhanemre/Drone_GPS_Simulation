import argparse
import json
import math
import os
import time
import numpy as np
from gz.transport13 import Node
from gz.msgs10.navsat_pb2 import NavSat

R_EARTH = 6378137.0  # WGS-84 equatorial radius


class GNSSSpooferNode:
    def __init__(
        self,
        mode="nominal",
        attack_start_time=25.0,
        trigger_file=None,
        onset_out=None,
        gnss_hz=0.0,
        pos_noise_std=0.0,
        vel_noise_std=0.0,
        seed=42,
    ):
        self.node = Node()
        self.mode = mode.lower()
        self.t_start = float(attack_start_time)
        self.trigger_file = trigger_file
        self.onset_out = onset_out
        self.gnss_hz = float(gnss_hz)
        self.pos_noise_std = float(pos_noise_std)
        self.vel_noise_std = float(vel_noise_std)
        self.rng = np.random.default_rng(seed)

        self.init_sim_t = None
        self.attack_sim_epoch = None
        self.arm_sim_us = None
        self.first_spoofed_sim_us = None
        self.last_pub_sim_t = -1.0
        self.last_log_time = 0.0
        self.msg_count = 0
        self.gm_pos_n = 0.0
        self.gm_pos_e = 0.0

        self.sub_topic = "/world/default/model/x500_0/link/base_link/sensor/navsat_sensor/navsat_raw"
        self.pub_topic = "/world/default/model/x500_0/link/base_link/sensor/navsat_sensor/navsat"

        self.pub = self.node.advertise(self.pub_topic, NavSat)
        self.node.subscribe(NavSat, self.sub_topic, self.callback)
        print(
            f"[*] GNSS Spoofer initialized | mode={self.mode.upper()} | "
            f"trigger_file={self.trigger_file} | gnss_hz={self.gnss_hz} | "
            f"pos_noise={self.pos_noise_std}m | vel_noise={self.vel_noise_std}m/s",
            flush=True,
        )

    def _write_onset_meta(self):
        if not self.onset_out:
            return
        payload = {
            "mode": self.mode,
            "arm_sim_us": self.arm_sim_us,
            "commanded_attack_sim_epoch_us": (
                int(round(self.attack_sim_epoch * 1_000_000))
                if self.attack_sim_epoch is not None else None
            ),
            "first_spoofed_sim_us": self.first_spoofed_sim_us,
        }
        tmp = f"{self.onset_out}.tmp"
        with open(tmp, "w") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp, self.onset_out)

    def _check_trigger(self, sim_t, sim_us):
        if self.attack_sim_epoch is not None:
            return
        if self.trigger_file:
            if os.path.exists(self.trigger_file):
                try:
                    with open(self.trigger_file, "r") as f:
                        payload = json.load(f)
                    delay = float(payload.get("attack_delay_sec", self.t_start))
                    self.arm_sim_us = sim_us
                    self.attack_sim_epoch = sim_t + delay
                    self._write_onset_meta()
                    print(
                        f"[+] Attack armed in sim-time at t_sim={sim_t:.3f}s (onset +{delay:.2f}s -> {self.attack_sim_epoch:.3f}s)",
                        flush=True,
                    )
                except (OSError, ValueError, KeyError):
                    pass
        elif self.init_sim_t is not None:
            self.arm_sim_us = int(round(self.init_sim_t * 1_000_000))
            self.attack_sim_epoch = self.init_sim_t + self.t_start
            self._write_onset_meta()

    def compute_offsets(self, t_rel):
        """Return (d_east_meters, v_east_mps) for t_rel = t - attack_epoch."""
        if self.mode == "nominal" or t_rel is None or t_rel <= 0.0:
            return 0.0, 0.0

        if self.mode == "step_attack":
            return 15.0, 5.0
        if self.mode == "periodic_step_attack":
            # Periodic counter-step every 8s combined with sustained velocity drift
            j = int(t_rel // 8.0)
            d_east = 15.0 if (j % 2 == 0) else -15.0
            return d_east, 5.0
        if self.mode == "ramp_attack":
            a = 0.25
            return 0.5 * a * (t_rel ** 2), a * t_rel
        if self.mode == "stealth_attack":
            a = 0.05
            return 0.5 * a * (t_rel ** 2), a * t_rel
        return 0.0, 0.0

    def callback(self, msg: NavSat):
        now = time.time()
        sim_us = int(msg.header.stamp.sec) * 1_000_000 + int(msg.header.stamp.nsec // 1000)
        sim_t = sim_us * 1e-6 if sim_us > 0 else now
        if self.init_sim_t is None:
            self.init_sim_t = sim_t
            print("INTERCEPTOR_CONNECTED", flush=True)

        self._check_trigger(sim_t, sim_us)

        # Optional realistic GNSS receiver rate limiting in Gazebo simulation time (e.g., 10 Hz)
        if self.gnss_hz > 0.0 and self.last_pub_sim_t >= 0.0:
            if (sim_t - self.last_pub_sim_t) < (1.0 / self.gnss_hz - 0.002):
                return
        dt_pub = (sim_t - self.last_pub_sim_t) if self.last_pub_sim_t >= 0.0 else (
            1.0 / self.gnss_hz if self.gnss_hz > 0.0 else 0.033
        )
        self.last_pub_sim_t = sim_t

        t_rel = (sim_t - self.attack_sim_epoch) if (self.attack_sim_epoch is not None) else None
        d_east, v_east = self.compute_offsets(t_rel)
        if self.mode != "nominal" and t_rel is not None and t_rel > 0.0 and self.first_spoofed_sim_us is None:
            self.first_spoofed_sim_us = sim_us
            self._write_onset_meta()

        spoofed_msg = NavSat()
        spoofed_msg.CopyFrom(msg)

        # Realistic GNSS noise: temporally correlated (Gauss-Markov, tau=5s) position wander + velocity noise
        if self.pos_noise_std > 0.0:
            phi = math.exp(-max(0.001, dt_pub) / 5.0)
            innov_std = self.pos_noise_std * math.sqrt(max(0.0, 1.0 - phi * phi))
            self.gm_pos_n = phi * self.gm_pos_n + float(self.rng.normal(0.0, innov_std))
            self.gm_pos_e = phi * self.gm_pos_e + float(self.rng.normal(0.0, innov_std))
            noise_n = self.gm_pos_n + float(self.rng.normal(0.0, 0.05))
            noise_e = self.gm_pos_e + float(self.rng.normal(0.0, 0.05))
        else:
            noise_n, noise_e = 0.0, 0.0
        noise_vn = float(self.rng.normal(0.0, self.vel_noise_std)) if self.vel_noise_std > 0 else 0.0
        noise_ve = float(self.rng.normal(0.0, self.vel_noise_std)) if self.vel_noise_std > 0 else 0.0

        lat_rad = math.radians(msg.latitude_deg)
        total_e = d_east + noise_e
        if total_e != 0.0 or noise_n != 0.0:
            delta_lat_deg = (noise_n / R_EARTH) * (180.0 / math.pi)
            delta_lon_deg = (total_e / (R_EARTH * math.cos(lat_rad))) * (180.0 / math.pi)
            spoofed_msg.latitude_deg += delta_lat_deg
            spoofed_msg.longitude_deg += delta_lon_deg

        spoofed_msg.velocity_north += noise_vn
        spoofed_msg.velocity_east += v_east + noise_ve

        self.pub.publish(spoofed_msg)
        self.msg_count += 1

        if now - self.last_log_time >= 5.0:
            active = self.mode != "nominal" and t_rel is not None and t_rel > 0.0
            status = "ATTACK ACTIVE" if active else "NOMINAL"
            print(
                f"[{status}] Pkts: {self.msg_count} | d_east: {d_east:.2f} m | v_east: {v_east:.2f} m/s",
                flush=True,
            )
            self.last_log_time = now


def parse_args():
    parser = argparse.ArgumentParser(description="GNSS MITM Spoofing & Noise Injector")
    parser.add_argument("mode", nargs="?", default="nominal", help="nominal, step_attack, periodic_step_attack, ramp_attack, stealth_attack")
    parser.add_argument("--attack-start", type=float, default=30.0, help="Delay after takeoff (or init) in seconds")
    parser.add_argument("--trigger-file", type=str, default=None, help="JSON file written at mission takeoff")
    parser.add_argument("--onset-out", type=str, default=None, help="Output JSON recording exact sim-time onset")
    parser.add_argument("--gnss-hz", type=float, default=0.0, help="Downsample GNSS rate in Hz (0 = pass-through)")
    parser.add_argument("--pos-noise", type=float, default=0.0, help="Gaussian horizontal position noise std (m)")
    parser.add_argument("--vel-noise", type=float, default=0.0, help="Gaussian horizontal velocity noise std (m/s)")
    parser.add_argument("--seed", type=int, default=42, help="RNG seed for GNSS noise")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    spoofer = GNSSSpooferNode(
        mode=args.mode,
        attack_start_time=args.attack_start,
        trigger_file=args.trigger_file,
        onset_out=args.onset_out,
        gnss_hz=args.gnss_hz,
        pos_noise_std=args.pos_noise,
        vel_noise_std=args.vel_noise,
        seed=args.seed,
    )
    try:
        while True:
            time.sleep(0.01)
    except KeyboardInterrupt:
        print("[!] Stopping Spoofer.", flush=True)
