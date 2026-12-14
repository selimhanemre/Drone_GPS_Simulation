#!/usr/bin/env python3
"""Build IEEE-formatted (10 pt serif, exact physical width) figures for the revised manuscript."""
from __future__ import annotations
import sys
from pathlib import Path
from importlib import import_module
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.metrics import roc_curve, roc_auc_score

PAPER_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PAPER_ROOT.parents[1]
FIG_DIR = PAPER_ROOT / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(REPO_ROOT / "src" / "pipeline"))
ev = import_module("03_evaluate_defenses")

# IEEE Aerospace formatting rule: no lettering smaller than 10 pt at printed size
plt.rcParams.update({
    "font.family": "serif",
    "font.size": 10,
    "axes.titlesize": 10,
    "axes.labelsize": 10,
    "xtick.labelsize": 10,
    "ytick.labelsize": 10,
    "legend.fontsize": 10,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "axes.linewidth": 0.75,
    "lines.linewidth": 1.35,
})

COLORS = {
    "nominal": "#1f77b4",
    "step_attack": "#ff7f0e",
    "periodic_step_attack": "#8c564b",
    "ramp_attack": "#2ca02c",
    "stealth_attack": "#d62728",
}
LABELS = {
    "nominal": "Nominal",
    "step_attack": "Step",
    "periodic_step_attack": "Periodic Step",
    "ramp_attack": "Ramp",
    "stealth_attack": "Stealth",
}


def save_fig(fig, name: str):
    fig.savefig(FIG_DIR / f"{name}.pdf")
    fig.savefig(FIG_DIR / f"{name}.png", dpi=200)
    plt.close(fig)


def _post_warmup_cusum(tu, vals, mu, sig, lam, beta, warmup):
    z = (vals - mu) / sig
    z_masked = np.where(tu >= warmup, z, 0.0)
    # Run CUSUM starting after warmup so buffer-fill transients do not pollute S_k
    out = np.zeros_like(z)
    valid = tu >= warmup
    if np.any(valid):
        out[valid] = ev.leaky_cusum(z_masked[valid], lam, beta)
    return z, out


def make_corpus2_traces():
    c2_dir = REPO_ROOT / "data" / "corpus2_operational" / "synced"
    corpus, categories, warmup = ev.load_corpus(str(c2_dir), corpus_mode="corpus2_operational")

    train_nom = corpus["nominal"][:12]
    tr_3d = np.concatenate([fl["f3d_gnss_u"][fl["tu"] >= warmup] for fl in train_nom])
    mu3, sig3 = float(np.mean(tr_3d)), float(np.std(tr_3d))
    lam, beta = 0.85, 1.5
    th_0far = max(
        float(np.max(ev.leaky_cusum((fl["f3d_gnss_u"][fl["tu"] >= warmup] - mu3) / sig3, lam, beta)))
        for fl in train_nom
    ) * 1.02

    fl_s = corpus["stealth_attack"][0]
    onset = fl_s["onset"]
    tu = fl_s["tu"]
    z3, s_cusum = _post_warmup_cusum(tu, fl_s["f3d_gnss_u"], mu3, sig3, lam, beta, warmup)

    # Panel A: 2D proxy vs 3D strapdown residual
    fig = plt.figure(figsize=(7.0, 2.05))
    ax = fig.add_axes([0.11, 0.25, 0.86, 0.49])
    ax.plot(fl_s["t"], fl_s["f2d"], color="#7f7f7f", alpha=0.65, linewidth=0.95, label="2D scalar proxy")
    ax.plot(tu, fl_s["f3d_gnss_u"], color=COLORS["stealth_attack"], linewidth=1.45, label="3D strapdown residual")
    ax.axvline(onset, color="#555555", linestyle=":", linewidth=1.1, label=f"Attack onset ({onset:.1f} s)")
    ax.set(xlim=(5, 65), ylim=(-0.1, 4.2), ylabel="Mismatch\n(m/s$^2$)", xlabel="Time after mission takeoff (s)")
    ax.grid(True, alpha=0.22, linewidth=0.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.03), frameon=False, ncol=3, columnspacing=1.2)
    save_fig(fig, "stealth_residual")

    # Panel B: Standardized 3D score
    fig = plt.figure(figsize=(7.0, 1.95))
    ax = fig.add_axes([0.11, 0.26, 0.86, 0.48])
    ax.plot(tu[tu >= warmup], z3[tu >= warmup], color=COLORS["stealth_attack"], linewidth=1.45, label=r"3D standardized $z_k$")
    ax.axhline(3.0, color="#333333", linestyle="--", linewidth=0.95, label=r"Reference $z_k=3$")
    ax.axvline(onset, color="#555555", linestyle=":", linewidth=1.1)
    ax.set(xlim=(5, 65), ylim=(-1.5, 6.2), ylabel="Standardized\nscore $z_k$", xlabel="Time after mission takeoff (s)")
    ax.grid(True, alpha=0.22, linewidth=0.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.03), frameon=False, ncol=2, columnspacing=1.5)
    save_fig(fig, "stealth_z")

    # Panel C: Leaky CUSUM score
    fig = plt.figure(figsize=(7.0, 1.95))
    ax = fig.add_axes([0.11, 0.26, 0.86, 0.48])
    ax.plot(tu[tu >= warmup], s_cusum[tu >= warmup], color=COLORS["stealth_attack"], linewidth=1.45, label=r"Leaky CUSUM $S_k$ ($\lambda=0.85, \beta=1.5$)")
    ax.axhline(th_0far, color="#333333", linestyle="--", linewidth=0.95, label=f"0%-Train-FAR threshold ({th_0far:.2f})")
    ax.axvline(onset, color="#555555", linestyle=":", linewidth=1.1)
    ax.set(xlim=(5, 65), ylim=(-0.4, 8.0), ylabel="CUSUM\nstate $S_k$", xlabel="Time after mission takeoff (s)")
    ax.grid(True, alpha=0.22, linewidth=0.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.03), frameon=False, ncol=2, columnspacing=1.5)
    save_fig(fig, "stealth_cusum")

    # Cross-profile Leaky CUSUM traces (Corpus II)
    fig = plt.figure(figsize=(7.0, 2.75))
    ax = fig.add_axes([0.11, 0.20, 0.86, 0.56])
    for cat in categories:
        fl = corpus[cat][0]
        _, s = _post_warmup_cusum(fl["tu"], fl["f3d_gnss_u"], mu3, sig3, lam, beta, warmup)
        m = fl["tu"] >= warmup
        ax.plot(fl["tu"][m], s[m], color=COLORS[cat], label=LABELS[cat])
    ax.axhline(th_0far, color="#333333", linestyle="--", linewidth=1.0, label=f"Threshold ({th_0far:.2f})")
    ax.axvline(onset, color="#555555", linestyle=":", linewidth=1.1, label=f"Attack onset (~{onset:.1f} s)")
    ax.set(xlim=(5, 65), ylim=(-0.8, 28), xlabel="Time after mission takeoff (s)", ylabel="Unlatched CUSUM $S_k$")
    ax.grid(True, alpha=0.22, linewidth=0.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    handles, labels = ax.get_legend_handles_labels()
    leg1 = ax.legend(handles[:5], labels[:5], loc="lower left", bbox_to_anchor=(0, 1.15), frameon=False, ncol=5, columnspacing=0.9, handlelength=1.6)
    ax.add_artist(leg1)
    ax.legend(handles[5:], labels[5:], loc="lower left", bbox_to_anchor=(0, 1.02), frameon=False, ncol=2, columnspacing=1.5, handlelength=1.8)
    save_fig(fig, "cusum_profiles")

    # East EKF estimation error (Corpus II)
    fig = plt.figure(figsize=(7.0, 2.75))
    ax = fig.add_axes([0.11, 0.20, 0.86, 0.56])
    for cat in categories:
        fl = corpus[cat][0]
        ax.plot(fl["t"], fl["ekf_err_e"], color=COLORS[cat], label=LABELS[cat])
    ax.axvline(onset, color="#555555", linestyle=":", linewidth=1.1, label=f"Attack onset (~{onset:.1f} s)")
    ax.set(xlim=(0, 65), ylim=(-3, 185), xlabel="Time after mission takeoff (s)", ylabel="East estimation\nerror $e_k$ (m)")
    ax.grid(True, alpha=0.22, linewidth=0.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    handles, labels = ax.get_legend_handles_labels()
    leg1 = ax.legend(handles[:5], labels[:5], loc="lower left", bbox_to_anchor=(0, 1.15), frameon=False, ncol=5, columnspacing=0.9, handlelength=1.6)
    ax.add_artist(leg1)
    ax.legend(handles[5:], labels[5:], loc="lower left", bbox_to_anchor=(0, 1.02), frameon=False, ncol=1, handlelength=1.8)
    save_fig(fig, "navigation_error")


def make_matched_far_figure():
    """
    Left: Stealth ROC curves (sample TPR vs FPR) on Corpus II agile+noisy flights.
    Right: Mean stealth detection delay at matched 0%-Train-FAR (Corpus I vs Corpus II).
    """
    c2_dir = REPO_ROOT / "data" / "corpus2_operational" / "synced"
    corpus2, _, warmup2 = ev.load_corpus(str(c2_dir), corpus_mode="corpus2_operational")
    n_nom = len(corpus2["nominal"])
    fold_size = n_nom // 5
    lam_50hz = 0.85 ** (0.02 * 10.0)
    roc_methods = [
        ("3D Leaky CUSUM", "#d62728", "-", lambda fl, m2, s2, m3, s3: (fl["tu"], ev.leaky_cusum((fl["f3d_gnss_u"] - m3) / s3, 0.85, 1.5))),
        ("3D EWMA", "#ff7f0e", "--", lambda fl, m2, s2, m3, s3: (fl["tu"], ev.ewma_stat((fl["f3d_gnss_u"] - m3) / s3, 0.15))),
        ("3D Upper-z", "#2ca02c", "-.", lambda fl, m2, s2, m3, s3: (fl["tu"], (fl["f3d_gnss_u"] - m3) / s3)),
        ("EKF2 Test Ratio", "#9467bd", ":", lambda fl, m2, s2, m3, s3: (fl["t"], fl["ekf_tr"])),
        ("2D Proxy CUSUM", "#1f77b4", "-", lambda fl, m2, s2, m3, s3: (fl["t"], ev.leaky_cusum((fl["f2d"] - m2) / s2, lam_50hz, 1.5))),
    ]

    fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.15))
    fig.subplots_adjust(left=0.09, right=0.98, bottom=0.27, top=0.71, wspace=0.46)

    fpr_grid = np.linspace(0.0, 1.0, 300)
    for label, color, ls, fn in roc_methods:
        aucs, tprs = [], []
        for fold in range(5):
            val_idx = set(range(fold * fold_size, min(n_nom, (fold + 1) * fold_size)))
            tr_nom = [corpus2["nominal"][i] for i in range(n_nom) if i not in val_idx]
            tr_2d = np.concatenate([fl["f2d"][fl["t"] >= warmup2] for fl in tr_nom])
            tr_3d = np.concatenate([fl["f3d_gnss_u"][fl["tu"] >= warmup2] for fl in tr_nom])
            m2, s2 = float(np.mean(tr_2d)), max(float(np.std(tr_2d)), 1e-6)
            m3, s3 = float(np.mean(tr_3d)), max(float(np.std(tr_3d)), 1e-6)
            for fl in corpus2["stealth_attack"]:
                tx, sc = fn(fl, m2, s2, m3, s3)
                m = tx >= warmup2
                y_f = (tx[m] >= fl["onset"]).astype(int)
                fpr_f, tpr_f, _ = roc_curve(y_f, sc[m])
                aucs.append(roc_auc_score(y_f, sc[m]))
                tprs.append(np.interp(fpr_grid, fpr_f, tpr_f))
        mean_tpr = np.mean(tprs, axis=0)
        mean_tpr[0] = 0.0
        roc_auc = float(np.mean(aucs))
        axes[0].plot(fpr_grid * 100.0, mean_tpr * 100.0, color=color, linestyle=ls, label=f"{label} ({roc_auc:.3f})")

    axes[0].plot([0, 100], [0, 100], color="#bbbbbb", linestyle=":", linewidth=0.9)
    axes[0].set(xlim=(-2, 100), ylim=(-2, 103), xlabel="False positive rate (%)", ylabel="Stealth true positive rate (%)")
    axes[0].grid(True, alpha=0.22, linewidth=0.5)
    axes[0].spines["top"].set_visible(False)
    axes[0].spines["right"].set_visible(False)

    # Right panel: Corpus II Matched 0%-Train-FAR Stealth & Ramp Detection Rate (%)
    c2_sum = pd.read_csv(REPO_ROOT / "results" / "metrics" / "corpus2_matched_far_summary.csv")
    sub = c2_sum[c2_sum["Policy"] == "0pct_Train_FAR"]
    det_keys = [
        ("PX4_EKF2_Gate(TR>1.0)", "PX4 TR>1"),
        ("PX4_EKF2_Gate(Matched)", "EKF2 Match"),
        ("EKF2_Chi2_LeakyCUSUM", "EKF2 Chi2"),
        ("2D_Proxy_LeakyCUSUM", "2D CUSUM"),
        ("3D_Strapdown_UpperZ", "3D Upper-z"),
        ("3D_Strapdown_EWMA", "3D EWMA"),
        ("3D_Strapdown_LeakyCUSUM", "3D L-CUSUM"),
    ]
    x = np.arange(len(det_keys))
    ramp_vals = [float(sub[(sub["Category"] == "ramp_attack") & (sub["Detector"] == k)]["Detected_Rate"].iloc[0]) * 100.0 for k, _ in det_keys]
    stealth_vals = [float(sub[(sub["Category"] == "stealth_attack") & (sub["Detector"] == k)]["Detected_Rate"].iloc[0]) * 100.0 for k, _ in det_keys]

    w = 0.36
    axes[1].bar(x - w / 2, ramp_vals, width=w, color="#2ca02c", label="Ramp (0.25 m/s$^2$)")
    axes[1].bar(x + w / 2, stealth_vals, width=w, color="#d62728", label="Stealth (0.05 m/s$^2$)")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels([lbl for _, lbl in det_keys], rotation=26, ha="right")
    axes[1].set_ylim(0, 158)
    axes[1].set_yticks([0, 50, 100])
    axes[1].set_ylabel("Matched-FAR\ndetection rate (%)")
    axes[1].grid(True, axis="y", alpha=0.22, linewidth=0.5)
    axes[1].spines["top"].set_visible(False)
    axes[1].spines["right"].set_visible(False)
    axes[1].legend(loc="upper left", frameon=False, ncol=1, borderaxespad=0.2)

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.48, 0.99), frameon=False, ncol=3, columnspacing=0.9)
    save_fig(fig, "matched_far_delay")


def make_sensitivity_heatmap():
    """Plot clean non-overlapping 10 pt serif Corpus II sensitivity heatmap across (lambda, beta)."""
    df = pd.read_csv(REPO_ROOT / "results" / "metrics" / "corpus2_sensitivity_analysis.csv")
    sub = df[df["Category"] == "stealth_attack"]
    piv_det = sub.pivot(index="beta", columns="lambda", values="Detection_Rate")
    piv_del = sub.pivot(index="beta", columns="lambda", values="Mean_Latency_sec")

    fig = plt.figure(figsize=(7.0, 2.75))
    ax0 = fig.add_axes([0.08, 0.21, 0.30, 0.65])
    cax0 = fig.add_axes([0.39, 0.21, 0.015, 0.65])
    ax1 = fig.add_axes([0.56, 0.21, 0.30, 0.65])
    cax1 = fig.add_axes([0.87, 0.21, 0.015, 0.65])

    im0 = ax0.imshow(piv_det.values * 100.0, aspect="auto", vmin=0, vmax=100, cmap="viridis")
    ax0.set_title("Stealth clean detection (%)")
    im1 = ax1.imshow(piv_del.values, aspect="auto", vmin=4.0, vmax=11.0, cmap="magma_r")
    ax1.set_title("Mean delay when detected (s)")

    for ax, piv, is_pct in [(ax0, piv_det, True), (ax1, piv_del, False)]:
        ax.set_xticks(range(len(piv.columns)))
        ax.set_xticklabels([f"{c:.2f}" for c in piv.columns], rotation=35, ha="right")
        ax.set_yticks(range(len(piv.index)))
        ax.set_yticklabels([f"{r:.1f}" for r in piv.index])
        ax.set_xlabel(r"Forgetting factor ($\lambda$)")
        ax.set_ylabel(r"Reference ($\beta$)")
        for i in range(piv.shape[0]):
            for j in range(piv.shape[1]):
                val = piv.values[i, j]
                if is_pct:
                    txt = f"{val*100:.0f}"
                    col = "white" if val < 0.65 else "black"
                else:
                    txt = f"{val:.1f}" if pd.notna(val) else "—"
                    col = "white" if pd.notna(val) and val > 7.5 else "black"
                ax.text(j, i, txt, ha="center", va="center", color=col, fontsize=10)

    fig.colorbar(im0, cax=cax0)
    fig.colorbar(im1, cax=cax1)
    save_fig(fig, "sensitivity_heatmap")


def make_static_math_figures():
    """Regenerate attack profiles (including Periodic Step) and update-step analytical CUSUM chart."""
    t_atk = 30.0
    tau = np.r_[np.linspace(-t_atk, -0.001, 100), 0.0, np.linspace(0.001, 25.0, 400)]
    t_mis = tau + t_atk
    act = tau > 0
    tp = np.maximum(tau, 0.0)
    j_p = np.floor(tp / 8.0)
    biases_p = [
        np.zeros_like(tau),
        15.0 * act,
        15.0 * ((-1.0) ** j_p) * act,
        0.5 * 0.25 * (tp ** 2),
        0.5 * 0.05 * (tp ** 2),
    ]
    biases_v = [
        np.zeros_like(tau),
        5.0 * act,
        5.0 * act,
        0.25 * tp,
        0.05 * tp,
    ]
    cats = ["nominal", "step_attack", "periodic_step_attack", "ramp_attack", "stealth_attack"]
    for name, vals, ylabel, ylim in [
        ("attack_position", biases_p, "East-position bias\n(m)", (-18, 82)),
        ("attack_velocity", biases_v, "East-velocity bias\n(m/s)", (-0.4, 6.6)),
    ]:
        fig = plt.figure(figsize=(3.375, 2.58))
        ax = fig.add_axes([0.20, 0.21, 0.76, 0.45])
        for cat, y in zip(cats, vals):
            ls = "--" if cat == "periodic_step_attack" and name == "attack_velocity" else "-"
            ax.plot(t_mis, y, color=COLORS[cat], linestyle=ls, label=LABELS[cat])
        ax.axvline(t_atk, color="#666666", linestyle=":", linewidth=1.1, label="Onset: 30 s")
        ax.set(xlim=(0, 55), ylim=ylim, xlabel="Time after mission takeoff (s)", ylabel=ylabel)
        ax.grid(True, alpha=0.22, linewidth=0.5)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.legend(loc="lower left", bbox_to_anchor=(-0.10, 1.03), frameon=False, ncol=2, handlelength=1.4, columnspacing=0.7)
        save_fig(fig, name)

    # Analytical leaky CUSUM over discrete GNSS update steps n (t = n * dt_u)
    n = np.arange(0, 26)
    fig = plt.figure(figsize=(3.375, 2.48))
    ax = fig.add_axes([0.19, 0.22, 0.77, 0.72])
    styles = ["-", "--", "-.", ":"]
    for z, ls in zip([1.5, 2.0, 2.5, 3.0], styles):
        s = (z - 0.5) * (1.0 - 0.85 ** n) / 0.15
        ax.plot(n, s, linestyle=ls, label=fr"$z={z:g}$")
    ax.axhline(10.0, color="#333333", linestyle="--", linewidth=0.9)
    ax.text(24.5, 10.4, r"$h=10$", ha="right", fontsize=10)
    ax.set(xlim=(0, 25), ylim=(0, 18), xlabel=r"Update step $n$ ($t=n\Delta t_u$)", ylabel=r"Analytical score $S(n)$")
    ax.grid(True, alpha=0.22, linewidth=0.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", frameon=False, ncol=2)
    save_fig(fig, "analytic_cusum")


if __name__ == "__main__":
    make_static_math_figures()
    make_corpus2_traces()
    make_matched_far_figure()
    make_sensitivity_heatmap()
    print("[+] Regenerated clean IEEE 10pt figures in", FIG_DIR)
