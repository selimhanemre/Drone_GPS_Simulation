import argparse
import os
import time
import warnings
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

warnings.filterwarnings("ignore")

plt.rcParams.update({
    "font.size": 13,
    "axes.titlesize": 15,
    "axes.labelsize": 13,
    "xtick.labelsize": 11,
    "ytick.labelsize": 11,
    "legend.fontsize": 10,
    "lines.linewidth": 2.0,
})

DT = 0.02  # 50 Hz causal grid
GRAVITY = 9.80665


# ---------------------------------------------------------
# 1. Quaternion & Causal Kinematic Residual Features
# ---------------------------------------------------------
def _quat_mul(q, r):
    w0, x0, y0, z0 = q
    w1, x1, y1, z1 = r
    return np.array([
        w0 * w1 - x0 * x1 - y0 * y1 - z0 * z1,
        w0 * x1 + x0 * w1 + y0 * z1 - z0 * y1,
        w0 * y1 - x0 * z1 + y0 * w1 + z0 * x1,
        w0 * z1 + x0 * y1 - y0 * x1 + z0 * w1,
    ])


def _quat_to_rot(q):
    q0, q1, q2, q3 = q
    return np.array([
        [1 - 2 * (q2 * q2 + q3 * q3), 2 * (q1 * q2 - q0 * q3), 2 * (q1 * q3 + q0 * q2)],
        [2 * (q1 * q2 + q0 * q3), 1 - 2 * (q1 * q1 + q3 * q3), 2 * (q2 * q3 - q0 * q1)],
        [2 * (q1 * q3 - q0 * q2), 2 * (q2 * q3 + q0 * q1), 1 - 2 * (q1 * q1 + q2 * q2)],
    ])


def compute_causal_2d_proxy(df, dt=DT):
    """Causal version of the horizontal magnitude proxy |G_k - I_k|."""
    vn = df["gnss_vel_n"].to_numpy(dtype=np.float64)
    ve = df["gnss_vel_e"].to_numpy(dtype=np.float64)
    k_diff = 10
    an_g = np.zeros_like(vn)
    ae_g = np.zeros_like(ve)
    an_g[k_diff:] = (vn[k_diff:] - vn[:-k_diff]) / (k_diff * dt)
    ae_g[k_diff:] = (ve[k_diff:] - ve[:-k_diff]) / (k_diff * dt)
    gnss_mag = pd.Series(np.sqrt(an_g ** 2 + ae_g ** 2)).rolling(10, min_periods=1).mean().to_numpy()

    fx = df["imu_accel_x"].to_numpy(dtype=np.float64)
    fy = df["imu_accel_y"].to_numpy(dtype=np.float64)
    imu_mag = np.sqrt(fx ** 2 + fy ** 2)

    raw_res = np.abs(gnss_mag - imu_mag)
    mu_w = pd.Series(raw_res).rolling(25, min_periods=1).mean().to_numpy()
    return raw_res, mu_w


def _propagate_strapdown_velocity(df, dt=DT, gyro_bias_rad_s=None):
    """Propagate attitude purely via gyroscopes from initial takeoff attitude and integrate horizontal accel."""
    fx = df["imu_accel_x"].to_numpy(dtype=np.float64)
    fy = df["imu_accel_y"].to_numpy(dtype=np.float64)
    fz = df["imu_accel_z"].to_numpy(dtype=np.float64)
    gx = df["imu_gyro_x"].to_numpy(dtype=np.float64)
    gy = df["imu_gyro_y"].to_numpy(dtype=np.float64)
    gz = df["imu_gyro_z"].to_numpy(dtype=np.float64)
    if gyro_bias_rad_s is not None:
        gx = gx + float(gyro_bias_rad_s[0])
        gy = gy + float(gyro_bias_rad_s[1])
        gz = gz + float(gyro_bias_rad_s[2])

    q = np.array([
        df["att_q0"].iloc[0],
        df["att_q1"].iloc[0],
        df["att_q2"].iloc[0],
        df["att_q3"].iloc[0],
    ], dtype=np.float64)
    q /= np.linalg.norm(q)

    a_ned = np.zeros((len(df), 3), dtype=np.float64)
    for k in range(len(df)):
        R = _quat_to_rot(q)
        a_ned[k] = R @ np.array([fx[k], fy[k], fz[k]]) + np.array([0.0, 0.0, GRAVITY])
        w = np.array([gx[k], gy[k], gz[k]])
        ang = np.linalg.norm(w) * dt
        if ang > 1e-12:
            axis = w / np.linalg.norm(w)
            dq = np.array([np.cos(ang / 2.0), *(axis * np.sin(ang / 2.0))])
            q = _quat_mul(q, dq)
            q /= np.linalg.norm(q)

    return np.cumsum(a_ned[:, 0] * dt), np.cumsum(a_ned[:, 1] * dt)


def compute_causal_3d_strapdown(df, window_samples=100, dt=DT):
    """Fixed-grid causal 3D strapdown residual (50 Hz)."""
    vn = df["gnss_vel_n"].to_numpy(dtype=np.float64)
    ve = df["gnss_vel_e"].to_numpy(dtype=np.float64)
    vi_n, vi_e = _propagate_strapdown_velocity(df, dt=dt)

    horizon = window_samples * dt
    dvn_g = pd.Series(vn).diff(window_samples).fillna(0.0).to_numpy() / horizon
    dve_g = pd.Series(ve).diff(window_samples).fillna(0.0).to_numpy() / horizon
    dvn_i = pd.Series(vi_n).diff(window_samples).fillna(0.0).to_numpy() / horizon
    dve_i = pd.Series(vi_e).diff(window_samples).fillna(0.0).to_numpy() / horizon
    return np.abs(np.sqrt(dvn_g ** 2 + dve_g ** 2) - np.sqrt(dvn_i ** 2 + dve_i ** 2))


def compute_causal_3d_gnss_aligned(df, horizon_sec=4.0, dt=DT, mode="magnitude", gyro_bias_rad_s=None, cached_vi=None):
    """
    GNSS-arrival-aligned 3D strapdown velocity-increment consistency.
    mode='magnitude' computes | ||dv_G|| - ||dv_I|| | / dt_u (yaw-invariant Eq. 6).
    mode='vec_unaligned' computes ||dv_G - dv_I|| / dt_u.
    mode='vec_kabsch' estimates initial yaw offset over early increments [8s, 15s] and computes ||dv_G - R_z(dpsi) dv_I|| / dt_u.
    """
    if cached_vi is None:
        vi_n, vi_e = _propagate_strapdown_velocity(df, dt=dt, gyro_bias_rad_s=gyro_bias_rad_s)
    else:
        vi_n, vi_e = cached_vi
    t = df["time_sec"].to_numpy(dtype=np.float64)
    upd = (df["gnss_updated"].to_numpy() == 1) if "gnss_updated" in df.columns else np.ones(len(df), dtype=bool)
    tu = t[upd]
    vgn = df["gnss_vel_n"].to_numpy(dtype=np.float64)[upd]
    vge = df["gnss_vel_e"].to_numpy(dtype=np.float64)[upd]
    vin = vi_n[upd]
    vie = vi_e[upd]

    if mode == "vec_kabsch":
        num, den = 0.0, 0.0
        for i in range(len(tu)):
            if tu[i] < 8.0 or tu[i] > 15.0:
                continue
            j_k = int(np.searchsorted(tu, tu[i] - 4.0))
            dgn, dge = vgn[i] - vgn[j_k], vge[i] - vge[j_k]
            din, die = vin[i] - vin[j_k], vie[i] - vie[j_k]
            if np.hypot(dgn, dge) > 1.0 and np.hypot(din, die) > 1.0:
                num += dge * din - dgn * die
                den += dgn * din + dge * die
        dpsi = float(np.arctan2(num, den)) if (num != 0.0 or den != 0.0) else 0.0
        c, s = np.cos(dpsi), np.sin(dpsi)
        vin, vie = c * vin - s * vie, s * vin + c * vie

    r_upd = np.zeros(len(tu), dtype=np.float64)
    j = 0
    for i in range(len(tu)):
        while j < i and (tu[i] - tu[j + 1]) >= horizon_sec:
            j += 1
        d_t = tu[i] - tu[j]
        if d_t >= 0.5 * horizon_sec:
            an_g = (vgn[i] - vgn[j]) / d_t
            ae_g = (vge[i] - vge[j]) / d_t
            an_i = (vin[i] - vin[j]) / d_t
            ae_i = (vie[i] - vie[j]) / d_t
            if mode == "magnitude":
                r_upd[i] = abs(np.hypot(an_g, ae_g) - np.hypot(an_i, ae_i))
            else:
                r_upd[i] = np.hypot(an_g - an_i, ae_g - ae_i)

    r_50hz = np.zeros_like(t)
    idx_u = np.searchsorted(tu, t, side="right") - 1
    valid = idx_u >= 0
    r_50hz[valid] = r_upd[idx_u[valid]]
    return tu, r_upd, r_50hz


def compute_ekf2_signals(df):
    """Extract PX4 native EKF2 velocity test ratio and normalized chi-squared innovation."""
    tr_vel = df["innov_test_ratio_vel"].to_numpy(dtype=np.float64)
    chi2_vel = (
        df["innov_vel_innov_n"].to_numpy(dtype=np.float64) ** 2
        / np.maximum(df["innov_vel_innov_var_n"].to_numpy(dtype=np.float64), 1e-6)
        + df["innov_vel_innov_e"].to_numpy(dtype=np.float64) ** 2
        / np.maximum(df["innov_vel_innov_var_e"].to_numpy(dtype=np.float64), 1e-6)
    )
    return tr_vel, chi2_vel


# ---------------------------------------------------------
# 2. Sequential Decision Statistics
# ---------------------------------------------------------
def leaky_cusum(z, lam=0.95, beta=1.5):
    out = np.zeros_like(z, dtype=np.float64)
    s = 0.0
    for i, zi in enumerate(z):
        s = max(0.0, lam * s + zi - beta)
        out[i] = s
    return out


def ewma_stat(z, alpha=0.10):
    out = np.zeros_like(z, dtype=np.float64)
    e = 0.0
    for i, zi in enumerate(z):
        e = alpha * zi + (1.0 - alpha) * e
        out[i] = e
    return out


# ---------------------------------------------------------
# 3. Corpus Loading & Flight Evaluation
# ---------------------------------------------------------
def load_corpus(synced_dir, corpus_mode="corpus1"):
    if corpus_mode == "corpus2_operational":
        categories = ["nominal", "step_attack", "periodic_step_attack", "ramp_attack", "stealth_attack"]
        horizon_sec = 4.0
        warmup_sec = 5.0
    else:
        categories = ["nominal", "step_attack", "ramp_attack", "stealth_attack"]
        horizon_sec = 2.0
        warmup_sec = 3.0

    corpus = {}
    for cat in categories:
        cat_dir = os.path.join(synced_dir, cat)
        corpus[cat] = []
        if not os.path.exists(cat_dir):
            continue
        for fname in sorted(os.listdir(cat_dir)):
            if not fname.endswith(".csv"):
                continue
            df = pd.read_csv(os.path.join(cat_dir, fname))
            raw_2d, feat_2d = compute_causal_2d_proxy(df)
            feat_3d_w100 = compute_causal_3d_strapdown(df, window_samples=100)
            feat_3d_w50 = compute_causal_3d_strapdown(df, window_samples=50)
            feat_3d_w25 = compute_causal_3d_strapdown(df, window_samples=25)
            tu, ru, r50 = compute_causal_3d_gnss_aligned(df, horizon_sec=horizon_sec)
            ekf_tr, ekf_chi2 = compute_ekf2_signals(df)

            if cat == "nominal":
                onset = None
            else:
                val = df["attack_onset_sec"].iloc[0]
                if pd.notna(val):
                    onset = float(val)
                elif corpus_mode == "corpus2_operational":
                    idx_z = (df["gt_z_true"] <= -0.5).idxmax()
                    onset = float(df.loc[idx_z, "time_sec"] + 25.0)
                else:
                    onset = None

            corpus[cat].append({
                "flight_id": fname.replace(".csv", ""),
                "category": cat,
                "csv_path": os.path.join(cat_dir, fname),
                "t": df["time_sec"].to_numpy(dtype=np.float64),
                "tu": tu,
                "onset": onset,
                "warmup": warmup_sec,
                "raw_2d": raw_2d,
                "f2d": feat_2d,
                "f3d_100": feat_3d_w100,
                "f3d_50": feat_3d_w50,
                "f3d_25": feat_3d_w25,
                "f3d_gnss_u": ru,
                "f3d_gnss_50": r50,
                "ekf_tr": ekf_tr,
                "ekf_chi2": ekf_chi2,
                "ekf_err_e": np.abs(df["ekf_y"].to_numpy() - df["gt_y_true"].to_numpy()),
            })
    return corpus, categories, warmup_sec


def evaluate_detector_flight(t_axis, score, onset, threshold, warmup, compute_auc=True):
    valid = t_axis >= warmup
    t_v = t_axis[valid]
    s_v = score[valid]
    y_pred = (s_v > threshold).astype(int)

    if onset is None:
        return {
            "detected": 0,
            "false_alarm_flight": int(np.any(y_pred == 1)),
            "latency_sec": np.nan,
            "sample_fpr": float(np.mean(y_pred)),
            "unlatched_f1": 0.0,
            "roc_auc": np.nan,
            "pr_auc": np.nan,
        }

    y_true = (t_v >= onset).astype(int)
    pre_mask = t_v < onset
    post_mask = t_v >= onset

    pre_fa = int(np.any(y_pred[pre_mask] == 1)) if np.any(pre_mask) else 0
    post_hits = np.where(y_pred[post_mask] == 1)[0]
    detected = int((not pre_fa) and (len(post_hits) > 0))
    latency = float(t_v[post_mask][post_hits[0]] - onset) if detected else np.nan

    return {
        "detected": detected,
        "false_alarm_flight": pre_fa,
        "latency_sec": latency,
        "sample_fpr": float(np.mean(y_pred[pre_mask])) if np.any(pre_mask) else 0.0,
        "unlatched_f1": float(f1_score(y_true, y_pred, zero_division=0)) if compute_auc else 0.0,
        "roc_auc": float(roc_auc_score(y_true, s_v)) if (compute_auc and len(np.unique(y_true)) > 1) else np.nan,
        "pr_auc": float(average_precision_score(y_true, s_v)) if (compute_auc and len(np.unique(y_true)) > 1) else np.nan,
    }


def make_detector_specs(mu2, sig2, iso2, mu3, sig3, iso3, muc, sigc, corpus_mode):
    lam, beta = (0.85, 1.5) if corpus_mode == "corpus2_operational" else (0.98, 1.5)
    gnss_hz = 10.0 if corpus_mode == "corpus2_operational" else 30.0
    # Rate-match 50 Hz baselines to identical physical forgetting time constant T = -dt_u / ln(lam)
    lam_50hz = float(lam ** (DT * gnss_hz))
    ewma_a = 0.15 if corpus_mode == "corpus2_operational" else 0.05
    return {
        "PX4_EKF2_Gate(TR>1.0)": (lambda fl: (fl["t"], fl["ekf_tr"]), 1.0),
        "PX4_EKF2_Gate(Matched)": (lambda fl: (fl["t"], fl["ekf_tr"]), "matched"),
        "EKF2_Chi2_LeakyCUSUM": (lambda fl: (fl["t"], leaky_cusum((fl["ekf_chi2"] - muc) / sigc, lam_50hz, beta)), "matched"),
        "2D_Proxy_UpperZ": (lambda fl: (fl["t"], (fl["f2d"] - mu2) / sig2), "matched"),
        "2D_Proxy_IsoForest": (lambda fl: (fl["t"], -iso2.score_samples(fl["f2d"].reshape(-1, 1))), "matched"),
        "2D_Proxy_LeakyCUSUM": (lambda fl: (fl["t"], leaky_cusum((fl["f2d"] - mu2) / sig2, lam_50hz, beta)), "matched"),
        "3D_Strapdown_UpperZ": (lambda fl: (fl["tu"], (fl["f3d_gnss_u"] - mu3) / sig3), "matched"),
        "3D_Strapdown_IsoForest": (lambda fl: (fl["tu"], -iso3.score_samples(fl["f3d_gnss_u"].reshape(-1, 1))), "matched"),
        "3D_Strapdown_EWMA": (lambda fl: (fl["tu"], ewma_stat((fl["f3d_gnss_u"] - mu3) / sig3, ewma_a)), "matched"),
        "3D_Strapdown_CUSUM": (lambda fl: (fl["tu"], leaky_cusum((fl["f3d_gnss_u"] - mu3) / sig3, 1.00, beta)), "matched"),
        "3D_Strapdown_LeakyCUSUM": (lambda fl: (fl["tu"], leaky_cusum((fl["f3d_gnss_u"] - mu3) / sig3, lam, beta)), "matched"),
    }


def _cv_ablation_variant(feat_by_cat, categories, warmup_sec, n_folds, fold_size, variant_name, lam, beta, ewma_a):
    """Run out-of-sample CV at matched 0%-Train-FAR for one residual variant."""
    nominal_flights = feat_by_cat["nominal"]
    stats = []
    for stat_name, stat_fn in [
        ("LeakyCUSUM", lambda z: leaky_cusum(z, lam, beta)),
        ("EWMA", lambda z: ewma_stat(z, ewma_a)),
    ]:
        nom_fa = []
        cat_acc = {c: {"det": [], "delay": [], "f1": [], "auc": []} for c in categories[1:]}
        mu_folds, sig_folds = [], []
        for fold in range(n_folds):
            val_idx = set(range(fold * fold_size, min(len(nominal_flights), (fold + 1) * fold_size)))
            tr_nom = [nominal_flights[i] for i in range(len(nominal_flights)) if i not in val_idx]
            va_nom = [nominal_flights[i] for i in range(len(nominal_flights)) if i in val_idx]
            tr_vals = np.concatenate([tu_r[1][tu_r[0] >= warmup_sec] for tu_r in tr_nom])
            mu_f, sig_f = float(np.mean(tr_vals)), max(float(np.std(tr_vals)), 1e-6)
            mu_folds.append(mu_f)
            sig_folds.append(sig_f)
            th = max(np.max(stat_fn((tu_r[1][tu_r[0] >= warmup_sec] - mu_f) / sig_f)) for tu_r in tr_nom) * 1.02
            for tu, r, _ in va_nom:
                res = evaluate_detector_flight(tu, stat_fn((r - mu_f) / sig_f), None, th, warmup_sec)
                nom_fa.append(res["false_alarm_flight"])
            for cat in categories[1:]:
                for tu, r, onset in feat_by_cat[cat]:
                    res = evaluate_detector_flight(tu, stat_fn((r - mu_f) / sig_f), onset, th, warmup_sec)
                    cat_acc[cat]["det"].append(res["detected"])
                    cat_acc[cat]["f1"].append(res["unlatched_f1"])
                    cat_acc[cat]["auc"].append(res["roc_auc"])
                    if pd.notna(res["latency_sec"]):
                        cat_acc[cat]["delay"].append(res["latency_sec"])
        for cat in categories[1:]:
            d_list = cat_acc[cat]["delay"]
            stats.append({
                "Variant": variant_name,
                "Detector": stat_name,
                "Category": cat,
                "Nom_mu": round(float(np.mean(mu_folds)), 4),
                "Nom_sigma": round(float(np.mean(sig_folds)), 4),
                "Nom_FA_Rate": round(float(np.mean(nom_fa)), 4),
                "Detected_Rate": round(float(np.mean(cat_acc[cat]["det"])), 4),
                "Mean_Latency_sec": round(float(np.mean(d_list)), 4) if d_list else np.nan,
                "Unlatched_F1": round(float(np.mean(cat_acc[cat]["f1"])), 4),
                "ROC_AUC": round(float(np.mean(cat_acc[cat]["auc"])), 4),
            })
    return stats


def run_ablations(corpus, categories, warmup_sec, corpus_mode, n_folds, fold_size):
    """Run horizon T_H, yaw-vector vs magnitude, and MEMS gyro-bias sensitivity ablations."""
    lam, beta = (0.85, 1.5) if corpus_mode == "corpus2_operational" else (0.98, 1.5)
    ewma_a = 0.15 if corpus_mode == "corpus2_operational" else 0.05
    dfs = {cat: [(pd.read_csv(fl["csv_path"]), fl["onset"]) for fl in corpus[cat]] for cat in categories}

    configs = [
        ("TH_1.0s", 1.0, "magnitude", None),
        ("TH_2.0s", 2.0, "magnitude", None),
        ("TH_4.0s", 4.0, "magnitude", None),
        ("TH_6.0s", 6.0, "magnitude", None),
    ]
    h_base = 4.0 if corpus_mode == "corpus2_operational" else 2.0
    configs.extend([
        ("Geom_VecUnaligned", h_base, "vec_unaligned", None),
        ("Geom_VecKabsch", h_base, "vec_kabsch", None),
        ("Geom_MagEq6", h_base, "magnitude", None),
    ])
    for deg_s in [0.01, 0.02, 0.05, 0.10]:
        rad_s = float(np.radians(deg_s))
        configs.append((f"GyroBias_{deg_s:.2f}dps", h_base, "magnitude", (rad_s, rad_s, 0.0)))

    vi_cache = {}
    all_rows = []
    for var_name, th_sec, mode, bias in configs:
        bias_key = tuple(bias) if bias is not None else None
        if bias_key not in vi_cache:
            vi_cache[bias_key] = {
                cat: [_propagate_strapdown_velocity(df, dt=DT, gyro_bias_rad_s=bias) for df, _ in dfs[cat]]
                for cat in categories
            }
        feat_by_cat = {}
        for cat in categories:
            feat_by_cat[cat] = []
            for idx_f, (df, onset) in enumerate(dfs[cat]):
                tu, ru, _ = compute_causal_3d_gnss_aligned(
                    df, horizon_sec=th_sec, mode=mode, cached_vi=vi_cache[bias_key][cat][idx_f]
                )
                feat_by_cat[cat].append((tu, ru, onset))
        all_rows.extend(
            _cv_ablation_variant(feat_by_cat, categories, warmup_sec, n_folds, fold_size, var_name, lam, beta, ewma_a)
        )
    return all_rows


def run_evaluation(corpus_mode="corpus1"):
    project_root = os.path.expanduser("~/Documents/Drone_GPS_Simulation")
    if corpus_mode == "corpus2_operational":
        synced_dir = os.path.join(project_root, "data", "corpus2_operational", "synced")
        tag = "corpus2"
    else:
        synced_dir = os.path.join(project_root, "data", "processed", "synced")
        tag = "corpus1"

    metrics_dir = os.path.join(project_root, "results", "metrics")
    figs_dir = os.path.join(project_root, "results", "figures")
    os.makedirs(metrics_dir, exist_ok=True)
    os.makedirs(figs_dir, exist_ok=True)

    print(f"[*] Evaluating {corpus_mode} from {synced_dir} ...")
    corpus, categories, warmup_sec = load_corpus(synced_dir, corpus_mode=corpus_mode)
    nominal_flights = corpus["nominal"]

    n_folds = 5 if len(nominal_flights) >= 10 else 3
    fold_size = max(1, len(nominal_flights) // n_folds)
    rows = []
    feat_stat_rows = []

    for fold in range(n_folds):
        val_idx = set(range(fold * fold_size, min(len(nominal_flights), (fold + 1) * fold_size)))
        train_nom = [nominal_flights[i] for i in range(len(nominal_flights)) if i not in val_idx]
        val_nom = [nominal_flights[i] for i in range(len(nominal_flights)) if i in val_idx]

        tr_2d = np.concatenate([fl["f2d"][fl["t"] >= warmup_sec] for fl in train_nom])
        tr_3d = np.concatenate([fl["f3d_gnss_u"][fl["tu"] >= warmup_sec] for fl in train_nom])
        tr_chi2 = np.concatenate([fl["ekf_chi2"][fl["t"] >= warmup_sec] for fl in train_nom])
        mu2, sig2 = float(np.mean(tr_2d)), float(np.std(tr_2d))
        mu3, sig3 = float(np.mean(tr_3d)), float(np.std(tr_3d))
        muc, sigc = float(np.mean(tr_chi2)), max(float(np.std(tr_chi2)), 1e-6)
        feat_stat_rows.append({
            "Fold": fold, "mu_2d": mu2, "sig_2d": sig2,
            "mu_3d": mu3, "sig_3d": sig3, "mu_chi2": muc, "sig_chi2": sigc,
        })

        iso2 = IsolationForest(n_estimators=100, contamination=0.01, random_state=42).fit(tr_2d.reshape(-1, 1))
        iso3 = IsolationForest(n_estimators=100, contamination=0.01, random_state=42).fit(tr_3d.reshape(-1, 1))
        specs = make_detector_specs(mu2, sig2, iso2, mu3, sig3, iso3, muc, sigc, corpus_mode)

        for det_name, (score_fn, fixed_th) in specs.items():
            train_all, train_max = [], []
            for fl in train_nom:
                tx, sc = score_fn(fl)
                valid_sc = sc[tx >= warmup_sec]
                train_all.append(valid_sc)
                train_max.append(np.max(valid_sc))
            train_all = np.concatenate(train_all)

            if fixed_th == "matched":
                th_0far = float(np.max(train_max) * 1.02)
                th_1pct = float(np.percentile(train_all, 99.0))
            else:
                th_0far = float(fixed_th)
                th_1pct = float(fixed_th)

            for policy, th in [("0pct_Train_FAR", th_0far), ("1pct_Sample_FAR", th_1pct)]:
                for fl in val_nom:
                    tx, sc = score_fn(fl)
                    m = evaluate_detector_flight(tx, sc, None, th, warmup_sec)
                    rows.append({
                        "Corpus": corpus_mode, "Fold": fold, "Policy": policy,
                        "Flight": f"nominal/{fl['flight_id']}", "Category": "nominal",
                        "Detector": det_name, "Threshold": th, **m
                    })
                for cat in categories[1:]:
                    for fl in corpus[cat]:
                        tx, sc = score_fn(fl)
                        m = evaluate_detector_flight(tx, sc, fl["onset"], th, warmup_sec)
                        rows.append({
                            "Corpus": corpus_mode, "Fold": fold, "Policy": policy,
                            "Flight": f"{cat}/{fl['flight_id']}", "Category": cat,
                            "Detector": det_name, "Threshold": th, **m
                        })

    all_df = pd.DataFrame(rows)
    all_df.to_csv(os.path.join(metrics_dir, f"{tag}_detector_benchmark.csv"), index=False)
    if corpus_mode == "corpus1":
        all_df.to_csv(os.path.join(metrics_dir, "detector_benchmark.csv"), index=False)

    summary = (
        all_df.groupby(["Policy", "Category", "Detector"])
        .agg(
            Detected_Rate=("detected", "mean"),
            False_Alarm_Flight_Rate=("false_alarm_flight", "mean"),
            Sample_FPR=("sample_fpr", "mean"),
            Mean_Latency_sec=("latency_sec", "mean"),
            Median_Latency_sec=("latency_sec", "median"),
            Unlatched_F1=("unlatched_f1", "mean"),
            ROC_AUC=("roc_auc", "mean"),
            PR_AUC=("pr_auc", "mean"),
        )
        .round(4)
        .reset_index()
    )
    summary.to_csv(os.path.join(metrics_dir, f"{tag}_matched_far_summary.csv"), index=False)
    if corpus_mode == "corpus1":
        summary.to_csv(os.path.join(metrics_dir, "matched_far_summary.csv"), index=False)

    print(f"\n[+] Out-of-Sample Matched 0%-Train-FAR Summary ({corpus_mode}, {n_folds}-fold CV):")
    sub0 = summary[summary["Policy"] == "0pct_Train_FAR"]
    for cat in categories:
        print(f"\n--- {cat.upper()} ---")
        print(sub0[sub0["Category"] == cat].drop(columns=["Policy", "Category"]).to_string(index=False))

    # Save feature standardization statistics across folds
    feat_df = pd.DataFrame(feat_stat_rows)
    feat_df.to_csv(os.path.join(metrics_dir, f"{tag}_feature_stats.csv"), index=False)
    print(
        f"[+] Nominal feature stats ({tag}): 3D mu={feat_df['mu_3d'].mean():.4f} sig={feat_df['sig_3d'].mean():.4f} | "
        f"2D mu={feat_df['mu_2d'].mean():.4f} sig={feat_df['sig_2d'].mean():.4f} | "
        f"chi2 mu={feat_df['mu_chi2'].mean():.4f} sig={feat_df['sig_chi2'].mean():.4f}"
    )

    # Zero-leakage Out-of-Sample Sensitivity Analysis (same K-fold CV; threshold strictly from train_nom)
    sens_rows = []
    for lam in [0.70, 0.85, 0.90, 0.95, 0.98, 0.99, 1.00]:
        for beta in [0.5, 1.0, 1.5, 2.0]:
            fold_thresholds = []
            nom_fas = []
            cat_stats = {c: {"det": [], "fa": [], "delay": []} for c in categories[1:]}
            for fold in range(n_folds):
                val_idx = set(range(fold * fold_size, min(len(nominal_flights), (fold + 1) * fold_size)))
                tr_nom = [nominal_flights[i] for i in range(len(nominal_flights)) if i not in val_idx]
                va_nom = [nominal_flights[i] for i in range(len(nominal_flights)) if i in val_idx]
                tr_s = np.concatenate([fl["f3d_gnss_u"][fl["tu"] >= warmup_sec] for fl in tr_nom])
                mu_s, sig_s = float(np.mean(tr_s)), float(np.std(tr_s))
                nom_max = [
                    np.max(leaky_cusum((fl["f3d_gnss_u"][fl["tu"] >= warmup_sec] - mu_s) / sig_s, lam, beta))
                    for fl in tr_nom
                ]
                th_m = float(np.max(nom_max) * 1.02)
                fold_thresholds.append(th_m)
                for fl in va_nom:
                    sc = leaky_cusum((fl["f3d_gnss_u"] - mu_s) / sig_s, lam, beta)
                    m = evaluate_detector_flight(fl["tu"], sc, None, th_m, warmup_sec, compute_auc=False)
                    nom_fas.append(m["false_alarm_flight"])
                for cat in categories[1:]:
                    for fl in corpus[cat]:
                        sc = leaky_cusum((fl["f3d_gnss_u"] - mu_s) / sig_s, lam, beta)
                        m = evaluate_detector_flight(fl["tu"], sc, fl["onset"], th_m, warmup_sec, compute_auc=False)
                        cat_stats[cat]["det"].append(m["detected"])
                        cat_stats[cat]["fa"].append(m["false_alarm_flight"])
                        if pd.notna(m["latency_sec"]):
                            cat_stats[cat]["delay"].append(m["latency_sec"])
            mean_nom_fa = round(float(np.mean(nom_fas)), 4)
            mean_th = round(float(np.mean(fold_thresholds)), 3)
            for cat in categories[1:]:
                dets = cat_stats[cat]["det"]
                fas = cat_stats[cat]["fa"]
                delays = cat_stats[cat]["delay"]
                sens_rows.append({
                    "Corpus": corpus_mode, "lambda": lam, "beta": beta,
                    "matched_threshold": mean_th, "Category": cat,
                    "Nom_FA_Rate": mean_nom_fa,
                    "Detection_Rate": round(float(np.mean(dets)), 4),
                    "Detected_Count": int(np.sum(dets)),
                    "Total_Count": len(dets),
                    "Pre_Attack_FAR": round(float(np.mean(fas)), 4),
                    "Mean_Latency_sec": round(float(np.mean(delays)), 4) if delays else np.nan,
                })
    sens_df = pd.DataFrame(sens_rows)
    sens_df.to_csv(os.path.join(metrics_dir, f"{tag}_sensitivity_analysis.csv"), index=False)
    if corpus_mode == "corpus1":
        sens_df.to_csv(os.path.join(metrics_dir, "sensitivity_analysis.csv"), index=False)

    # Physical & modeling ablations (Horizon T_H, Yaw Vector vs Magnitude, Synthetic MEMS Gyro Bias)
    ablation_rows = run_ablations(corpus, categories, warmup_sec, corpus_mode, n_folds, fold_size)
    abl_df = pd.DataFrame(ablation_rows)
    abl_df.to_csv(os.path.join(metrics_dir, f"{tag}_ablations.csv"), index=False)
    print(f"[+] Saved {tag}_ablations.csv ({len(abl_df)} rows)")

    # Safety-margin FAR-vs-PD Pareto sweep on 3D_Strapdown_LeakyCUSUM
    lam_p, beta_p = (0.85, 1.5) if corpus_mode == "corpus2_operational" else (0.98, 1.5)
    margin_rows = []
    for mult in [1.02, 1.10, 1.20, 1.35, 1.50]:
        nom_fas, ths = [], []
        cat_m = {c: {"det": [], "fa": [], "delay": []} for c in categories[1:]}
        for fold in range(n_folds):
            val_idx = set(range(fold * fold_size, min(len(nominal_flights), (fold + 1) * fold_size)))
            tr_nom = [nominal_flights[i] for i in range(len(nominal_flights)) if i not in val_idx]
            va_nom = [nominal_flights[i] for i in range(len(nominal_flights)) if i in val_idx]
            tr_s = np.concatenate([fl["f3d_gnss_u"][fl["tu"] >= warmup_sec] for fl in tr_nom])
            mu_s, sig_s = float(np.mean(tr_s)), float(np.std(tr_s))
            th_m = max(
                float(np.max(leaky_cusum((fl["f3d_gnss_u"][fl["tu"] >= warmup_sec] - mu_s) / sig_s, lam_p, beta_p)))
                for fl in tr_nom
            ) * mult
            ths.append(th_m)
            for fl in va_nom:
                sc = leaky_cusum((fl["f3d_gnss_u"] - mu_s) / sig_s, lam_p, beta_p)
                nom_fas.append(evaluate_detector_flight(fl["tu"], sc, None, th_m, warmup_sec, compute_auc=False)["false_alarm_flight"])
            for cat in categories[1:]:
                for fl in corpus[cat]:
                    sc = leaky_cusum((fl["f3d_gnss_u"] - mu_s) / sig_s, lam_p, beta_p)
                    m = evaluate_detector_flight(fl["tu"], sc, fl["onset"], th_m, warmup_sec, compute_auc=False)
                    cat_m[cat]["det"].append(m["detected"])
                    cat_m[cat]["fa"].append(m["false_alarm_flight"])
                    if pd.notna(m["latency_sec"]):
                        cat_m[cat]["delay"].append(m["latency_sec"])
        for cat in categories[1:]:
            d_list = cat_m[cat]["delay"]
            margin_rows.append({
                "Corpus": corpus_mode, "Margin_Mult": mult,
                "Mean_Threshold": round(float(np.mean(ths)), 3),
                "Nom_FA_Rate": round(float(np.mean(nom_fas)), 4),
                "Category": cat,
                "Detected_Rate": round(float(np.mean(cat_m[cat]["det"])), 4),
                "Pre_Attack_FAR": round(float(np.mean(cat_m[cat]["fa"])), 4),
                "Mean_Latency_sec": round(float(np.mean(d_list)), 4) if d_list else np.nan,
            })
    pd.DataFrame(margin_rows).to_csv(os.path.join(metrics_dir, f"{tag}_margin_pareto.csv"), index=False)
    print(f"[+] Saved {tag}_margin_pareto.csv")

    # Causal runtime benchmark
    fl0 = corpus["stealth_attack"][0]
    z_b = (fl0["f3d_gnss_u"] - mu3) / sig3
    t0 = time.perf_counter()
    for _ in range(200):
        _ = leaky_cusum(z_b, 0.85, 1.5)
    us_per_sample = ((time.perf_counter() - t0) / (200 * len(z_b))) * 1e6
    print(f"\n[+] Causal Leaky CUSUM update latency ({tag}): {us_per_sample:.3f} us/sample")

    # Figures
    lam_p, beta_p = (0.85, 1.5) if corpus_mode == "corpus2_operational" else (0.98, 1.5)
    plot_stealth_internals(corpus["stealth_attack"][0], mu3, sig3, lam_p, beta_p, figs_dir, prefix=f"{tag}_")
    plot_cusum_comparison(corpus, categories, mu3, sig3, train_nom, lam_p, beta_p, warmup_sec, figs_dir, prefix=f"{tag}_")
    plot_physical_deviation(corpus, categories, figs_dir, prefix=f"{tag}_")
    plot_sensitivity_heatmap(sens_df, figs_dir, prefix=f"{tag}_")
    if corpus_mode == "corpus1":
        plot_stealth_internals(corpus["stealth_attack"][0], mu3, sig3, lam_p, beta_p, figs_dir, prefix="")
        plot_cusum_comparison(corpus, categories, mu3, sig3, train_nom, lam_p, beta_p, warmup_sec, figs_dir, prefix="")
        plot_physical_deviation(corpus, categories, figs_dir, prefix="")
        plot_sensitivity_heatmap(sens_df, figs_dir, prefix="")


# ---------------------------------------------------------
# 4. Figure Generation
# ---------------------------------------------------------
def plot_stealth_internals(fl, mu3, sig3, lam, beta, out_dir, prefix=""):
    tu = fl["tu"]
    z3 = (fl["f3d_gnss_u"] - mu3) / sig3
    s_cusum = leaky_cusum(z3, lam, beta)
    onset = fl["onset"]

    fig, axes = plt.subplots(3, 1, figsize=(10, 8), sharex=True)
    fig.suptitle(f"3D GNSS-Aligned Strapdown Residual & Leaky CUSUM (Stealth Flight 01)", fontweight="bold")

    axes[0].plot(tu, fl["f3d_gnss_u"], color="tab:blue", label="3D Strapdown Residual")
    axes[0].axvline(onset, color="red", linestyle="--", label=f"Attack Onset ({onset:.1f} s)")
    axes[0].set_ylabel("Mismatch (m/s²)")
    axes[0].legend(loc="upper left")
    axes[0].grid(True, alpha=0.4)

    axes[1].plot(tu, z3, color="tab:orange", label="Standardized Score ($z_k$)")
    axes[1].axhline(3.0, color="gray", linestyle=":", label="$3\\sigma$ Reference")
    axes[1].axvline(onset, color="red", linestyle="--")
    axes[1].set_ylabel("Z-Score")
    axes[1].legend(loc="upper left")
    axes[1].grid(True, alpha=0.4)

    axes[2].plot(tu, s_cusum, color="purple", label=f"Leaky CUSUM ($\\lambda={lam}, \\beta={beta}$)")
    axes[2].axvline(onset, color="red", linestyle="--")
    axes[2].set_ylabel("CUSUM Score")
    axes[2].set_xlabel("Time Since Takeoff (s)")
    axes[2].legend(loc="upper left")
    axes[2].grid(True, alpha=0.4)

    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, f"{prefix}fig_stealth_internals.pdf"), dpi=300, bbox_inches="tight")
    plt.close()


def plot_cusum_comparison(corpus, categories, mu3, sig3, train_nom, lam, beta, warmup, out_dir, prefix=""):
    th = np.max([
        np.max(leaky_cusum((fl["f3d_gnss_u"][fl["tu"] >= warmup] - mu3) / sig3, lam, beta))
        for fl in train_nom
    ]) * 1.02

    plt.figure(figsize=(10, 5.5))
    styles = {
        "nominal": ("tab:green", "Nominal"),
        "step_attack": ("tab:red", "Step (+15 m, +5 m/s)"),
        "periodic_step_attack": ("tab:brown", "Periodic Counter-Step (8 s)"),
        "ramp_attack": ("tab:orange", "Ramp (0.25 m/s²)"),
        "stealth_attack": ("purple", "Stealth (0.05 m/s²)"),
    }
    for cat in categories:
        if not corpus.get(cat):
            continue
        color, label = styles.get(cat, ("tab:blue", cat))
        fl = corpus[cat][0]
        s = leaky_cusum((fl["f3d_gnss_u"] - mu3) / sig3, lam, beta)
        plt.plot(fl["tu"], s, color=color, label=label)

    plt.axhline(th, color="black", linestyle="--", label=f"Matched 0%-FAR Threshold ({th:.1f})")
    plt.axvline(corpus["stealth_attack"][0]["onset"], color="gray", linestyle=":", label="Spoofing Onset")
    plt.title("3D Strapdown Leaky CUSUM Response Across Flight Profiles", fontweight="bold")
    plt.xlabel("Time Since Takeoff (s)")
    plt.ylabel("CUSUM Score ($S_k$)")
    plt.ylim(-1, max(30, th * 4.0))
    plt.legend(loc="upper left")
    plt.grid(True, alpha=0.4)
    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, f"{prefix}fig_cusum_comparison.pdf"), dpi=300, bbox_inches="tight")
    plt.close()


def plot_physical_deviation(corpus, categories, out_dir, prefix=""):
    plt.figure(figsize=(10, 5.5))
    styles = {
        "nominal": ("tab:green", "Nominal"),
        "step_attack": ("tab:red", "Step Attack"),
        "periodic_step_attack": ("tab:brown", "Periodic Counter-Step"),
        "ramp_attack": ("tab:orange", "Ramp Attack"),
        "stealth_attack": ("purple", "Stealth Attack"),
    }
    for cat in categories:
        if not corpus.get(cat):
            continue
        color, label = styles.get(cat, ("tab:blue", cat))
        fl = corpus[cat][0]
        plt.plot(fl["t"], fl["ekf_err_e"], color=color, label=label)

    plt.axvline(corpus["stealth_attack"][0]["onset"], color="gray", linestyle=":", label="Spoofing Onset")
    plt.title("East-Axis EKF Estimation Error Relative to Ground Truth", fontweight="bold")
    plt.xlabel("Time Since Takeoff (s)")
    plt.ylabel("East Position Estimation Error (m)")
    plt.legend(loc="upper left")
    plt.grid(True, alpha=0.4)
    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, f"{prefix}fig_physical_deviation.pdf"), dpi=300, bbox_inches="tight")
    plt.close()


def plot_sensitivity_heatmap(sens_df, out_dir, prefix=""):
    sub = sens_df[sens_df["Category"] == "stealth_attack"]
    piv_det = sub.pivot(index="beta", columns="lambda", values="Detection_Rate")
    piv_del = sub.pivot(index="beta", columns="lambda", values="Mean_Latency_sec")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    im0 = axes[0].imshow(piv_det.values * 100.0, aspect="auto", vmin=0, vmax=100, cmap="viridis")
    axes[0].set_title("Stealth Detection Rate (%) at 0% Held-Out FAR")
    axes[0].set_xticks(range(len(piv_det.columns)))
    axes[0].set_xticklabels([f"{c:.2f}" for c in piv_det.columns])
    axes[0].set_yticks(range(len(piv_det.index)))
    axes[0].set_yticklabels([f"{r:.1f}" for r in piv_det.index])
    axes[0].set_xlabel("Forgetting Factor ($\\lambda$)")
    axes[0].set_ylabel("Reference Offset ($\\beta$)")
    for i in range(piv_det.shape[0]):
        for j in range(piv_det.shape[1]):
            axes[0].text(j, i, f"{piv_det.values[i, j]*100:.0f}%", ha="center", va="center", color="white" if piv_det.values[i, j] < 0.6 else "black")
    fig.colorbar(im0, ax=axes[0])

    im1 = axes[1].imshow(piv_del.values, aspect="auto", cmap="magma_r")
    axes[1].set_title("Stealth Mean Latency (s) at 0% Held-Out FAR")
    axes[1].set_xticks(range(len(piv_del.columns)))
    axes[1].set_xticklabels([f"{c:.2f}" for c in piv_del.columns])
    axes[1].set_yticks(range(len(piv_del.index)))
    axes[1].set_yticklabels([f"{r:.1f}" for r in piv_del.index])
    axes[1].set_xlabel("Forgetting Factor ($\\lambda$)")
    axes[1].set_ylabel("Reference Offset ($\\beta$)")
    for i in range(piv_del.shape[0]):
        for j in range(piv_del.shape[1]):
            val = piv_del.values[i, j]
            txt = f"{val:.1f}" if pd.notna(val) else "—"
            axes[1].text(j, i, txt, ha="center", va="center", color="black")
    fig.colorbar(im1, ax=axes[1])

    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, f"{prefix}fig_sensitivity_heatmap.pdf"), dpi=300, bbox_inches="tight")
    plt.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate GNSS Spoofing Defenses")
    parser.add_argument("--corpus", choices=["corpus1", "corpus2_operational", "both"], default="both")
    args = parser.parse_args()

    if args.corpus in ("corpus1", "both"):
        run_evaluation("corpus1")
    if args.corpus in ("corpus2_operational", "both"):
        run_evaluation("corpus2_operational")
