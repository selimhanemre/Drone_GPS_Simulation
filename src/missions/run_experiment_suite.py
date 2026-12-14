import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time

PROJECT_ROOT = os.path.expanduser("~/Documents/Drone_GPS_Simulation")
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src", "pipeline"))
from importlib import import_module

extract_mod = import_module("01_extract_logs")
sync_mod = import_module("02_resample_sync")

PX4_ROOTFS = os.path.expanduser("~/PX4-Autopilot/build/px4_sitl_default/rootfs")
PX4_BIN = os.path.expanduser("~/PX4-Autopilot/build/px4_sitl_default/bin/px4")
PYTHON_BIN = "/home/ualr/px4_cyber_env/bin/python"
MARKER_PATH = "/tmp/drone_sim_takeoff_marker.json"
ONSET_PATH = "/tmp/drone_sim_onset_meta.json"


def _kill_process_group(proc, timeout=3.0):
    if proc is None or proc.poll() is not None:
        return
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
        proc.wait(timeout=timeout)
    except Exception:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            pass


def _cleanup_stray_sim():
    """Clean up any stray px4 or gz sim processes from interrupted runs."""
    for pattern in ["px4_sitl_default/bin/px4", "gz sim"]:
        subprocess.run(["pkill", "-TERM", "-f", pattern], stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    for pattern in ["px4_sitl_default/bin/px4", "gz sim"]:
        subprocess.run(["pkill", "-KILL", "-f", pattern], stderr=subprocess.DEVNULL)
    for p in (MARKER_PATH, ONSET_PATH):
        if os.path.exists(p):
            os.remove(p)


def run_single_flight(
    category,
    flight_idx,
    corpus_name="corpus2_operational",
    profile="agile",
    attack_delay=30.0,
    gnss_hz=10.0,
    pos_noise=0.5,
    vel_noise=0.08,
    seed=100,
    verbose=False,
):
    """Run one synchronized PX4 + Gazebo + MITM injector + MAVLink mission flight."""
    _cleanup_stray_sim()
    flight_id = f"flight_{flight_idx:02d}"
    print(f"\n=== Running {corpus_name}/{category}/{flight_id} (profile={profile}, seed={seed}) ===", flush=True)

    env = os.environ.copy()
    env["HEADLESS"] = "1"
    env["PX4_SYS_AUTOSTART"] = "4001"
    env["PX4_SIM_MODEL"] = "gz_x500"

    px4_proc = subprocess.Popen(
        [PX4_BIN, "-s", "etc/init.d-posix/rcS"],
        cwd=PX4_ROOTFS,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )

    state = {
        "gz_bridge_up": threading.Event(),
        "ready_for_takeoff": threading.Event(),
        "injector_connected": threading.Event(),
        "ulog_rel_path": None,
    }

    def read_px4():
        for line in iter(px4_proc.stdout.readline, ""):
            s = line.rstrip()
            if verbose:
                print(f"[PX4] {s}", flush=True)
            if "[gz_bridge]" in s:
                state["gz_bridge_up"].set()
            if "Opened full log file:" in s:
                state["ulog_rel_path"] = s.split("Opened full log file:")[-1].strip()
            if "ready for takeoff" in s.lower():
                state["ready_for_takeoff"].set()

    threading.Thread(target=read_px4, daemon=True).start()

    inj_proc = None
    mis_proc = None
    try:
        # 1. Wait for gz_bridge / Gazebo world startup
        if not state["gz_bridge_up"].wait(timeout=25.0):
            raise RuntimeError("Timed out waiting for PX4 gz_bridge initialization.")
        print("[*] PX4 gz_bridge up; launching GNSS MITM injector...", flush=True)

        # 2. Launch GNSS MITM injector (forwarding NavSat; spoofing armed by takeoff marker)
        inj_cmd = [
            PYTHON_BIN,
            os.path.join(PROJECT_ROOT, "src", "missions", "gnss_mitm_injector.py"),
            category,
            "--attack-start", str(attack_delay),
            "--trigger-file", MARKER_PATH,
            "--onset-out", ONSET_PATH,
            "--gnss-hz", str(gnss_hz),
            "--pos-noise", str(pos_noise),
            "--vel-noise", str(vel_noise),
            "--seed", str(seed),
        ]
        inj_proc = subprocess.Popen(
            inj_cmd,
            cwd=PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )

        def read_inj():
            for line in iter(inj_proc.stdout.readline, ""):
                s = line.rstrip()
                if verbose or "Attack armed" in s or "ATTACK ACTIVE" in s:
                    print(f"[INJ] {s}", flush=True)
                if "INTERCEPTOR_CONNECTED" in s:
                    state["injector_connected"].set()

        threading.Thread(target=read_inj, daemon=True).start()

        if not state["injector_connected"].wait(timeout=15.0):
            raise RuntimeError("GNSS injector failed to receive NavSat packets from Gazebo.")

        # 3. Wait for PX4 "Ready for takeoff!"
        if not state["ready_for_takeoff"].wait(timeout=25.0):
            raise RuntimeError("Timed out waiting for PX4 'Ready for takeoff!'")
        print("[*] PX4 reported 'Ready for takeoff!'; launching mission...", flush=True)

        # 4. Launch mission script (writes takeoff marker as drone climbs past 0.5 m)
        mis_cmd = [
            PYTHON_BIN,
            os.path.join(PROJECT_ROOT, "src", "missions", "run_mission.py"),
            "--profile", profile,
            "--takeoff-marker", MARKER_PATH,
            "--attack-delay", str(attack_delay),
        ]
        mis_proc = subprocess.Popen(
            mis_cmd,
            cwd=PROJECT_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        for line in iter(mis_proc.stdout.readline, ""):
            if verbose or any(k in line for k in ("Arming", "Wrote takeoff marker", "Executing", "Landed", "Warning", "Error")):
                print(f"[MIS] {line.rstrip()}", flush=True)
        rc = mis_proc.wait(timeout=120.0)
        if rc != 0:
            raise RuntimeError(f"Mission script exited with code {rc}")

        # Allow PX4 logger to flush trailing samples
        time.sleep(2.5)
        try:
            px4_proc.stdin.write("shutdown\n")
            px4_proc.stdin.flush()
            px4_proc.wait(timeout=8.0)
        except Exception:
            pass
    finally:
        proc_dest = os.path.join(PROJECT_ROOT, "data", corpus_name, "processed", category, flight_id)
        if os.path.exists(ONSET_PATH):
            os.makedirs(proc_dest, exist_ok=True)
            shutil.copy2(ONSET_PATH, os.path.join(proc_dest, "injector_onset.json"))
        _kill_process_group(mis_proc)
        _kill_process_group(inj_proc)
        _kill_process_group(px4_proc)
        _cleanup_stray_sim()

    if not state["ulog_rel_path"]:
        raise RuntimeError("PX4 did not report an opened ULog file path.")
    ulog_src = os.path.join(PX4_ROOTFS, state["ulog_rel_path"].lstrip("./"))
    if not os.path.exists(ulog_src):
        raise RuntimeError(f"Expected ULog not found at {ulog_src}")

    raw_dest = os.path.join(PROJECT_ROOT, "data", corpus_name, "raw_ulog", category, f"{flight_id}.ulg")
    proc_dest = os.path.join(PROJECT_ROOT, "data", corpus_name, "processed", category, flight_id)
    sync_dest = os.path.join(PROJECT_ROOT, "data", corpus_name, "synced", category, f"{flight_id}.csv")
    os.makedirs(os.path.dirname(raw_dest), exist_ok=True)
    os.makedirs(os.path.dirname(sync_dest), exist_ok=True)

    shutil.copy2(ulog_src, raw_dest)
    inj_saved = os.path.join(proc_dest, "injector_onset.json")
    extract_mod.extract_ulog_to_csvs(raw_dest, proc_dest, injector_onset_path=inj_saved if os.path.exists(inj_saved) else None)
    sync_ok = sync_mod.sync_flight_data(proc_dest, sync_dest)

    with open(os.path.join(proc_dest, "flight_meta.json"), "r") as f:
        meta = json.load(f)
    print(
        f"[+] Archived & synced {flight_id}: sync_ok={sync_ok} | "
        f"dur_after_takeoff={meta['flight_duration_after_takeoff_sec']}s | "
        f"cmd_onset={meta.get('commanded_attack_onset_after_takeoff_sec')}s | "
        f"detected_onset={meta['detected_attack_onset_after_takeoff_sec']}s",
        flush=True,
    )
    return meta


def main():
    parser = argparse.ArgumentParser(description="Automated Synchronized PX4+Gazebo Experiment Suite")
    parser.add_argument("--corpus", default="corpus2_operational")
    parser.add_argument("--profile", choices=["box", "agile"], default="agile")
    parser.add_argument("--categories", nargs="+", default=["nominal", "step_attack", "periodic_step_attack", "ramp_attack", "stealth_attack"])
    parser.add_argument("--flights-per-cat", type=int, default=5)
    parser.add_argument("--counts", nargs="+", type=int, default=None, help="Optional per-category flight counts matching --categories")
    parser.add_argument("--attack-delay", type=float, default=30.0)
    parser.add_argument("--gnss-hz", type=float, default=10.0)
    parser.add_argument("--pos-noise", type=float, default=0.5)
    parser.add_argument("--vel-noise", type=float, default=0.08)
    parser.add_argument("--start-idx", type=int, default=1)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    if args.counts is not None and len(args.counts) != len(args.categories):
        raise ValueError("--counts length must match --categories length")

    for cat_i, cat in enumerate(args.categories):
        n_flights = args.counts[cat_i] if args.counts is not None else args.flights_per_cat
        for f_i in range(args.start_idx, args.start_idx + n_flights):
            seed = 1000 + cat_i * 100 + f_i
            for attempt in range(1, 3):
                try:
                    run_single_flight(
                        category=cat,
                        flight_idx=f_i,
                        corpus_name=args.corpus,
                        profile=args.profile,
                        attack_delay=args.attack_delay,
                        gnss_hz=args.gnss_hz,
                        pos_noise=args.pos_noise,
                        vel_noise=args.vel_noise,
                        seed=seed + (attempt - 1) * 10000,
                        verbose=args.verbose,
                    )
                    break
                except Exception as exc:
                    print(f"[!] {cat}/flight_{f_i:02d} attempt {attempt} failed: {exc}", flush=True)
                    if attempt == 2:
                        raise


if __name__ == "__main__":
    main()
