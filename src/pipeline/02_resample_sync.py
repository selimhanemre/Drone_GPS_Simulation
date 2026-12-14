import json
import os
import numpy as np
import pandas as pd


def _load_stream(path, prefix, takeoff_us):
    """Load a telemetry CSV and add time_sec relative to takeoff_us."""
    df = pd.read_csv(path)
    df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"], keep="first")
    df["time_sec"] = (df["timestamp"].to_numpy(dtype=np.float64) - float(takeoff_us)) / 1e6
    rename_map = {col: f"{prefix}_{col}" for col in df.columns if col not in ("timestamp", "time_sec")}
    df = df.rename(columns=rename_map)
    return df


def _causal_bin_mean(df, grid_sec, dt=0.02):
    """Strictly causal trailing-window mean over (t_k - dt, t_k], forward-filled for empty bins."""
    t = df["time_sec"].to_numpy(dtype=np.float64)
    val_cols = [c for c in df.columns if c not in ("timestamp", "time_sec")]
    if len(val_cols) == 0:
        return pd.DataFrame(index=grid_sec)

    # Bin index for each sample: sample at t goes into the first grid tick >= t
    idx = np.searchsorted(grid_sec, t, side="left")
    valid = (idx >= 0) & (idx < len(grid_sec))
    sub = df.loc[valid, val_cols].copy()
    sub["_bin"] = idx[valid]
    binned = sub.groupby("_bin").mean()

    out = pd.DataFrame(index=np.arange(len(grid_sec)), columns=val_cols, dtype=np.float64)
    out.loc[binned.index, val_cols] = binned[val_cols].to_numpy(dtype=np.float64)
    out = out.ffill()
    return out


def _causal_zoh(df, grid_sec, prefix):
    """Strictly causal zero-order hold (latest sample with time_sec <= t_k)."""
    val_cols = [c for c in df.columns if c not in ("timestamp", "time_sec")]
    grid_df = pd.DataFrame({"time_sec": grid_sec})
    merged = pd.merge_asof(
        grid_df,
        df[["time_sec"] + val_cols].sort_values("time_sec"),
        on="time_sec",
        direction="backward",
    )
    # Track exact ticks where a new measurement arrived since previous grid tick
    t_samples = df["time_sec"].to_numpy(dtype=np.float64)
    arrived = np.zeros(len(grid_sec), dtype=int)
    tick_idx = np.searchsorted(grid_sec, t_samples, side="left")
    tick_idx = tick_idx[(tick_idx >= 0) & (tick_idx < len(grid_sec))]
    arrived[tick_idx] = 1
    merged[f"{prefix}_updated"] = arrived
    return merged.drop(columns=["time_sec"])


def sync_flight_data(flight_dir, out_filepath):
    """Synchronize a single flight causally at 50 Hz aligned to takeoff (t = 0.0 s)."""
    csv_files = {
        "imu": os.path.join(flight_dir, "imu.csv"),
        "gnss": os.path.join(flight_dir, "gnss.csv"),
        "ekf": os.path.join(flight_dir, "ekf_estimated.csv"),
        "innov": os.path.join(flight_dir, "ekf_innovations.csv"),
        "gt": os.path.join(flight_dir, "ground_truth.csv"),
        "att": os.path.join(flight_dir, "attitude.csv"),
    }
    meta_path = os.path.join(flight_dir, "flight_meta.json")

    for name, path in csv_files.items():
        if not os.path.exists(path):
            print(f"[-] Missing {name}.csv in {flight_dir}, skipping flight...")
            return False

    takeoff_us = None
    attack_onset_sec = np.nan
    if os.path.exists(meta_path):
        with open(meta_path, "r") as f:
            meta = json.load(f)
        takeoff_us = meta.get("takeoff_us")
        cmd_onset = meta.get("commanded_attack_onset_after_takeoff_sec")
        det_onset = meta.get("detected_attack_onset_after_takeoff_sec")
        if cmd_onset is not None:
            attack_onset_sec = float(cmd_onset)
        elif det_onset is not None:
            attack_onset_sec = float(det_onset)

    if takeoff_us is None:
        imu_tmp = pd.read_csv(csv_files["imu"], usecols=["timestamp"])
        takeoff_us = int(imu_tmp["timestamp"].iloc[0])

    streams = {name: _load_stream(path, name, takeoff_us) for name, path in csv_files.items()}

    # Build causal 50 Hz timeline starting at takeoff (t = 0.0 s) up to end of common telemetry
    t_start = max(0.0, max(df["time_sec"].min() for df in streams.values()))
    t_end = min(df["time_sec"].max() for df in streams.values())
    if t_end <= t_start:
        print(f"[-] Invalid timeline for {flight_dir}: [{t_start}, {t_end}]")
        return False

    dt = 0.02
    grid_sec = np.round(np.arange(np.ceil(t_start / dt) * dt, t_end, dt), 4)

    imu_sync = _causal_bin_mean(streams["imu"], grid_sec, dt=dt)
    ekf_sync = _causal_bin_mean(streams["ekf"], grid_sec, dt=dt)
    gt_sync = _causal_bin_mean(streams["gt"], grid_sec, dt=dt)
    att_sync = _causal_bin_mean(streams["att"], grid_sec, dt=dt)
    gnss_sync = _causal_zoh(streams["gnss"], grid_sec, "gnss")
    innov_sync = _causal_zoh(streams["innov"], grid_sec, "innov")

    synced = pd.concat(
        [
            pd.DataFrame({"time_sec": grid_sec, "attack_onset_sec": attack_onset_sec}),
            imu_sync.reset_index(drop=True),
            gnss_sync.reset_index(drop=True),
            ekf_sync.reset_index(drop=True),
            innov_sync.reset_index(drop=True),
            gt_sync.reset_index(drop=True),
            att_sync.reset_index(drop=True),
        ],
        axis=1,
    )
    # Drop any leading ticks before all causal buffers have at least one sample
    required_cols = [c for c in synced.columns if c != "attack_onset_sec"]
    synced = synced.dropna(subset=required_cols).reset_index(drop=True)
    synced.to_csv(out_filepath, index=False)
    return True


def main():
    project_root = os.path.expanduser("~/Documents/Drone_GPS_Simulation")
    processed_dir = os.path.join(project_root, "data", "processed")
    synced_dir = os.path.join(processed_dir, "synced")

    categories = ["nominal", "step_attack", "ramp_attack", "stealth_attack"]

    for cat in categories:
        cat_dir = os.path.join(processed_dir, cat)
        out_cat_dir = os.path.join(synced_dir, cat)
        os.makedirs(out_cat_dir, exist_ok=True)

        if not os.path.exists(cat_dir):
            continue

        flight_dirs = sorted([
            d for d in os.listdir(cat_dir)
            if os.path.isdir(os.path.join(cat_dir, d))
        ])

        for flight in flight_dirs:
            flight_path = os.path.join(cat_dir, flight)
            out_file = os.path.join(out_cat_dir, f"{flight}.csv")

            print(f"[*] Synchronizing: {cat}/{flight} -> synced/{cat}/{flight}.csv")
            success = sync_flight_data(flight_path, out_file)
            if success:
                print("    [+] Success")


if __name__ == "__main__":
    main()
