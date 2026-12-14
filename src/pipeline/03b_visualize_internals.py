import argparse
import os
from importlib import import_module
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ev = import_module("03_evaluate_defenses")


def run_diagnostic(corpus="corpus1", flight="flight_01.csv"):
    project_root = os.path.expanduser("~/Documents/Drone_GPS_Simulation")
    if corpus == "corpus2_operational":
        synced_dir = os.path.join(project_root, "data", "corpus2_operational", "synced")
        horizon_sec, warmup_sec, lam, beta = 4.0, 5.0, 0.85, 1.5
    else:
        synced_dir = os.path.join(project_root, "data", "processed", "synced")
        horizon_sec, warmup_sec, lam, beta = 2.0, 3.0, 0.98, 1.5

    nom_dir = os.path.join(synced_dir, "nominal")
    nom_vals = []
    for fname in sorted(os.listdir(nom_dir)):
        if fname.endswith(".csv"):
            df_n = pd.read_csv(os.path.join(nom_dir, fname))
            tu_n, ru_n, _ = ev.compute_causal_3d_gnss_aligned(df_n, horizon_sec=horizon_sec)
            nom_vals.extend(ru_n[tu_n >= warmup_sec])

    mu_nom = float(np.mean(nom_vals))
    sig_nom = float(np.std(nom_vals))

    stealth_path = os.path.join(synced_dir, "stealth_attack", flight)
    df = pd.read_csv(stealth_path)
    tu, ru, _ = ev.compute_causal_3d_gnss_aligned(df, horizon_sec=horizon_sec)
    _, f2d = ev.compute_causal_2d_proxy(df)
    z_scores = (ru - mu_nom) / sig_nom
    cusum_vals = ev.leaky_cusum(z_scores, lam, beta)

    onset = df["attack_onset_sec"].iloc[0] if pd.notna(df["attack_onset_sec"].iloc[0]) else 25.0
    if corpus == "corpus2_operational":
        onset = float(df.loc[(df["gt_z_true"] <= -0.5).idxmax(), "time_sec"] + 25.0)

    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    fig.suptitle(f"Internal Detector State: Stealth Attack ({corpus}/{flight})", fontsize=14, fontweight="bold")

    axes[0].plot(df["time_sec"], f2d, label="Causal 2D Magnitude Proxy", color="gray", alpha=0.6)
    axes[0].plot(tu, ru, label="3D GNSS-Aligned Strapdown Residual", color="tab:blue")
    axes[0].axvline(onset, color="red", linestyle="--", label=f"Attack Onset ({onset:.1f} s)")
    axes[0].set_ylabel("Accel Mismatch (m/s²)")
    axes[0].legend(loc="upper left")
    axes[0].grid(True, alpha=0.4)

    axes[1].plot(tu, z_scores, label="3D Standardized Score ($z_k$)", color="tab:orange")
    axes[1].axhline(3.0, color="red", linestyle=":", label="$3\\sigma$ Reference")
    axes[1].axvline(onset, color="red", linestyle="--")
    axes[1].set_ylabel("Standard Deviations")
    axes[1].legend(loc="upper left")
    axes[1].grid(True, alpha=0.4)

    axes[2].plot(tu, cusum_vals, label=f"Leaky CUSUM ($\\lambda={lam}, \\beta={beta}$)", color="purple")
    axes[2].axvline(onset, color="red", linestyle="--")
    axes[2].set_ylabel("CUSUM Score")
    axes[2].set_xlabel("Time Since Takeoff (s)")
    axes[2].legend(loc="upper left")
    axes[2].grid(True, alpha=0.4)

    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", choices=["corpus1", "corpus2_operational"], default="corpus1")
    parser.add_argument("--flight", default="flight_01.csv")
    args = parser.parse_args()
    run_diagnostic(corpus=args.corpus, flight=args.flight)
