import glob
import json
import os
import shutil
import sys
import numpy as np
import pandas as pd
from pyulog import ULog

# Valid categories matching the folder structure
VALID_CATEGORIES = ["nominal", "step_attack", "periodic_step_attack", "ramp_attack", "stealth_attack"]


def get_next_flight_number(base_dir):
    """Find the next sequential flight number (e.g., flight_01) in a directory."""
    os.makedirs(base_dir, exist_ok=True)
    existing_dirs = [
        d for d in os.listdir(base_dir)
        if os.path.isdir(os.path.join(base_dir, d)) and d.startswith("flight_")
    ]
    if not existing_dirs:
        return "flight_01"

    nums = [int(d.split("_")[1]) for d in existing_dirs if d.split("_")[1].isdigit()]
    next_num = max(nums) + 1 if nums else 1
    return f"flight_{next_num:02d}"


def _extract_gnss(get_data):
    """Extract GNSS telemetry from vehicle_gnss (high rate) or sensor_gnss."""
    vg = get_data("vehicle_gnss")
    if vg is not None and "receiver.vel_east" in vg:
        return pd.DataFrame({
            "timestamp": vg["timestamp"],
            "lat": vg["receiver.latitude"],
            "lon": vg["receiver.longitude"],
            "alt": vg["receiver.altitude_msl"],
            "vel_n": vg["receiver.vel_north"],
            "vel_e": vg["receiver.vel_east"],
            "vel_d": vg["receiver.vel_down"],
        })

    sg = get_data("sensor_gnss")
    if sg is not None:
        if "vel_east" in sg:
            return pd.DataFrame({
                "timestamp": sg["timestamp"],
                "lat": sg["latitude"],
                "lon": sg["longitude"],
                "alt": sg["altitude_msl"],
                "vel_n": sg["vel_north"],
                "vel_e": sg["vel_east"],
                "vel_d": sg["vel_down"],
            })
        return pd.DataFrame({
            "timestamp": sg["timestamp"],
            "lat": sg.get("lat", sg["timestamp"] * 0) / 1e7,
            "lon": sg.get("lon", sg["timestamp"] * 0) / 1e7,
            "alt": sg.get("alt", sg["timestamp"] * 0) / 1e3,
            "vel_n": sg.get("vel_n_m_s", 0),
            "vel_e": sg.get("vel_e_m_s", 0),
            "vel_d": sg.get("vel_d_m_s", 0),
        })
    return None


def _extract_ekf_innovations(get_data):
    """Extract PX4 EKF2 GNSS velocity and position innovations, variances, and test ratios."""
    aid_vel = get_data("estimator_aid_src_gnss_vel")
    aid_pos = get_data("estimator_aid_src_gnss_pos")

    if aid_vel is not None and aid_pos is not None:
        vel_df = pd.DataFrame({
            "timestamp": aid_vel["timestamp"],
            "vel_innov_n": aid_vel["innovation[0]"],
            "vel_innov_e": aid_vel["innovation[1]"],
            "vel_innov_var_n": aid_vel["innovation_variance[0]"],
            "vel_innov_var_e": aid_vel["innovation_variance[1]"],
            "test_ratio_vel_n": aid_vel["test_ratio[0]"],
            "test_ratio_vel_e": aid_vel["test_ratio[1]"],
            "test_ratio_vel": np.maximum(aid_vel["test_ratio[0]"], aid_vel["test_ratio[1]"]),
            "vel_rejected": aid_vel["innovation_rejected"].astype(int),
            "vel_fused": aid_vel["fused"].astype(int),
        })
        pos_df = pd.DataFrame({
            "timestamp": aid_pos["timestamp"],
            "pos_innov_n": aid_pos["innovation[0]"],
            "pos_innov_e": aid_pos["innovation[1]"],
            "pos_innov_var_n": aid_pos["innovation_variance[0]"],
            "pos_innov_var_e": aid_pos["innovation_variance[1]"],
            "test_ratio_pos_n": aid_pos["test_ratio[0]"],
            "test_ratio_pos_e": aid_pos["test_ratio[1]"],
            "test_ratio_pos": np.maximum(aid_pos["test_ratio[0]"], aid_pos["test_ratio[1]"]),
            "pos_rejected": aid_pos["innovation_rejected"].astype(int),
            "pos_fused": aid_pos["fused"].astype(int),
        })
        return pd.merge_asof(
            vel_df.sort_values("timestamp"),
            pos_df.sort_values("timestamp"),
            on="timestamp",
            direction="nearest",
        )

    innov = get_data("estimator_innovations")
    ratios = get_data("estimator_innovation_test_ratios")
    if innov is not None and ratios is not None:
        return pd.DataFrame({
            "timestamp": innov["timestamp"],
            "vel_innov_n": innov.get("gps_hvel[0]", innov.get("vel_innov[0]", 0)),
            "vel_innov_e": innov.get("gps_hvel[1]", innov.get("vel_innov[1]", 0)),
            "pos_innov_n": innov.get("gps_hpos[0]", innov.get("pos_innov[0]", 0)),
            "pos_innov_e": innov.get("gps_hpos[1]", innov.get("pos_innov[1]", 0)),
            "test_ratio_vel": np.maximum(
                ratios.get("gps_hvel[0]", 0), ratios.get("gps_hvel[1]", 0)
            ),
            "test_ratio_pos": np.maximum(
                ratios.get("gps_hpos[0]", 0), ratios.get("gps_hpos[1]", 0)
            ),
        })
    return None


def extract_ulog_to_csvs(raw_ulog_path, processed_dest, injector_onset_path=None):
    """Extract telemetry CSVs and flight timing metadata from a single ULog file."""
    os.makedirs(processed_dest, exist_ok=True)
    ulog = ULog(raw_ulog_path)

    def get_data(topic):
        try:
            return ulog.get_dataset(topic).data
        except Exception:
            return None

    ekf_est = get_data("vehicle_local_position")
    ekf_true = get_data("vehicle_local_position_groundtruth")
    imu = get_data("sensor_combined")
    att = get_data("vehicle_attitude")
    att_true = get_data("vehicle_attitude_groundtruth")
    land = get_data("vehicle_land_detected")

    if ekf_est is not None:
        pd.DataFrame({
            "timestamp": ekf_est["timestamp"],
            "x": ekf_est["x"], "y": ekf_est["y"], "z": ekf_est["z"],
            "vx": ekf_est["vx"], "vy": ekf_est["vy"], "vz": ekf_est["vz"],
        }).to_csv(os.path.join(processed_dest, "ekf_estimated.csv"), index=False)

    if ekf_true is not None:
        pd.DataFrame({
            "timestamp": ekf_true["timestamp"],
            "x_true": ekf_true["x"], "y_true": ekf_true["y"], "z_true": ekf_true["z"],
            "vx_true": ekf_true["vx"], "vy_true": ekf_true["vy"], "vz_true": ekf_true["vz"],
        }).to_csv(os.path.join(processed_dest, "ground_truth.csv"), index=False)

    innov_df = _extract_ekf_innovations(get_data)
    if innov_df is not None:
        innov_df.to_csv(os.path.join(processed_dest, "ekf_innovations.csv"), index=False)

    if imu is not None:
        pd.DataFrame({
            "timestamp": imu["timestamp"],
            "accel_x": imu["accelerometer_m_s2[0]"],
            "accel_y": imu["accelerometer_m_s2[1]"],
            "accel_z": imu["accelerometer_m_s2[2]"],
            "gyro_x": imu["gyro_rad[0]"],
            "gyro_y": imu["gyro_rad[1]"],
            "gyro_z": imu["gyro_rad[2]"],
        }).to_csv(os.path.join(processed_dest, "imu.csv"), index=False)

    gnss_df = _extract_gnss(get_data)
    if gnss_df is not None:
        gnss_df.to_csv(os.path.join(processed_dest, "gnss.csv"), index=False)
    else:
        print(f"[-] Warning: no GNSS topic found in {raw_ulog_path}")

    if att is not None:
        att_dict = {
            "timestamp": att["timestamp"],
            "q0": att["q[0]"], "q1": att["q[1]"],
            "q2": att["q[2]"], "q3": att["q[3]"],
        }
        if att_true is not None:
            t_gt = att_true["timestamp"].astype(np.float64)
            t_att = att["timestamp"].astype(np.float64)
            for idx in range(4):
                att_dict[f"q{idx}_true"] = np.interp(t_att, t_gt, att_true[f"q[{idx}]"])
        pd.DataFrame(att_dict).to_csv(os.path.join(processed_dest, "attitude.csv"), index=False)

    # Compute exact takeoff timestamp and ground-truth spoofing onset
    takeoff_us = int(ulog.start_timestamp)
    if land is not None:
        airborne_idx = np.where(land["landed"] == 0)[0]
        if len(airborne_idx) > 0:
            takeoff_us = int(land["timestamp"][airborne_idx[0]])

    attack_onset_sec = None
    if gnss_df is not None and ekf_true is not None:
        t_g = (gnss_df["timestamp"].to_numpy(dtype=np.float64) - takeoff_us) / 1e6
        t_gt = (ekf_true["timestamp"].astype(np.float64) - takeoff_us) / 1e6
        ve_gt = np.interp(t_g, t_gt, ekf_true["vy"])
        diff_ve = gnss_df["vel_e"].to_numpy(dtype=np.float64) - ve_gt
        post_idx = np.where((t_g > 5.0) & (np.abs(diff_ve) > 0.45))[0]
        if len(post_idx) > 0:
            first_i = post_idx[0]
            # Check for step jump vs linear velocity ramp
            if first_i + 5 < len(diff_ve) and np.abs(diff_ve[first_i]) > 2.0:
                attack_onset_sec = round(float(t_g[first_i]), 3)
            else:
                hi = 3.0 if np.max(np.abs(diff_ve)) > 3.0 else 1.2
                ramp_mask = (t_g > 10.0) & (diff_ve > 0.25) & (diff_ve < hi)
                if np.sum(ramp_mask) >= 10:
                    slope, intercept = np.polyfit(t_g[ramp_mask], diff_ve[ramp_mask], 1)
                    if slope > 0.01:
                        attack_onset_sec = round(float(-intercept / slope), 3)
                if attack_onset_sec is None:
                    while first_i > 0 and np.abs(diff_ve[first_i - 1]) > 0.15:
                        first_i -= 1
                    attack_onset_sec = round(float(t_g[first_i]), 3)

    commanded_onset_sec = None
    first_spoofed_sim_us = None
    if injector_onset_path and os.path.exists(injector_onset_path):
        with open(injector_onset_path, "r") as f:
            inj_meta = json.load(f)
        first_spoofed_sim_us = inj_meta.get("first_spoofed_sim_us")
        if first_spoofed_sim_us is not None:
            commanded_onset_sec = round((int(first_spoofed_sim_us) - takeoff_us) / 1e6, 4)

    meta = {
        "ulog_start_us": int(ulog.start_timestamp),
        "ulog_last_us": int(ulog.last_timestamp),
        "takeoff_us": takeoff_us,
        "flight_duration_after_takeoff_sec": round((int(ulog.last_timestamp) - takeoff_us) / 1e6, 3),
        "first_spoofed_sim_us": first_spoofed_sim_us,
        "commanded_attack_onset_after_takeoff_sec": commanded_onset_sec,
        "detected_attack_onset_after_takeoff_sec": attack_onset_sec,
    }
    with open(os.path.join(processed_dest, "flight_meta.json"), "w") as f:
        json.dump(meta, f, indent=2)


def reextract_all(project_root):
    """Re-extract all archived .ulg files in data/raw_ulog into data/processed."""
    for cat in VALID_CATEGORIES:
        raw_cat_dir = os.path.join(project_root, "data", "raw_ulog", cat)
        if not os.path.exists(raw_cat_dir):
            continue
        for ulg_file in sorted(glob.glob(os.path.join(raw_cat_dir, "*.ulg"))):
            flight_id = os.path.splitext(os.path.basename(ulg_file))[0]
            dest_dir = os.path.join(project_root, "data", "processed", cat, flight_id)
            print(f"[*] Re-extracting {cat}/{flight_id}.ulg -> {dest_dir}")
            extract_ulog_to_csvs(ulg_file, dest_dir)
    print("[+] Re-extraction complete across all archived ULog files.")


def extract_and_organize():
    project_root = os.path.expanduser("~/Documents/Drone_GPS_Simulation")

    if len(sys.argv) == 2 and sys.argv[1] == "--reextract-all":
        reextract_all(project_root)
        return

    if len(sys.argv) != 2 or sys.argv[1] not in VALID_CATEGORIES:
        print("Usage: python3 src/pipeline/01_extract_logs.py <category|--reextract-all>")
        print(f"Valid categories: {', '.join(VALID_CATEGORIES)}")
        sys.exit(1)

    category = sys.argv[1]
    log_dir = os.path.expanduser("~/PX4-Autopilot/build/px4_sitl_default/rootfs/fs/log")
    try:
        latest_log = max(glob.glob(f"{log_dir}/**/*.ulg", recursive=True), key=os.path.getctime)
    except ValueError:
        print(f"[!] No .ulg files found in {log_dir}")
        sys.exit(1)

    print(f"[*] Found newest ULog: {latest_log}")

    raw_category_dir = os.path.join(project_root, "data", "raw_ulog", category)
    processed_category_dir = os.path.join(project_root, "data", "processed", category)
    flight_id = get_next_flight_number(processed_category_dir)

    raw_dest = os.path.join(raw_category_dir, f"{flight_id}.ulg")
    processed_dest = os.path.join(processed_category_dir, flight_id)

    os.makedirs(raw_category_dir, exist_ok=True)
    os.makedirs(processed_dest, exist_ok=True)

    print(f"[*] Archiving raw log to: {raw_dest}")
    shutil.copy2(latest_log, raw_dest)

    print(f"[*] Extracting telemetry to: {processed_dest}...")
    extract_ulog_to_csvs(raw_dest, processed_dest)
    print(f"[+] Done. Flight {flight_id} processed successfully.")


if __name__ == "__main__":
    extract_and_organize()
