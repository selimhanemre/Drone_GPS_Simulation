# Drone GPS Simulation

**Code, multi-corpus PX4–Gazebo SITL datasets, matched-FAR benchmarks, and manuscript sources for UAV GNSS spoofing detection via kinematic memory.**

[![License: MIT](https://img.shields.io/badge/License-MIT-167d9a.svg)](LICENSE)
[![Release: v0.2.0](https://img.shields.io/badge/Release-v0.2.0-7254af.svg)](https://github.com/selimhanemre/Drone_GPS_Simulation/releases/tag/v0.2.0)

[Research](#research) · [Repository layout](#repository-layout) · [Reproducing results](#reproducing-results) · [Key metrics](#key-metrics-summary) · [Citation](#citation)

## Research

**Defending the Autonomous Airspace: Stealthy GNSS Spoofing Detection via Kinematic Memory**  
Selimhan Dagtas · Muzakkiruddin Ahmed Mohammed · Abdelrahman Elfikky  
School of Computer and Information Sciences, University of Arkansas at Little Rock

This repository hosts the complete software-in-the-loop (SITL) framework and empirical benchmark comparing uncompensated 2D horizontal accelerometer proxies, PX4 native EKF2 velocity innovation gates, standardized EKF2 $\chi^2$ accumulation, Isolation Forest, EWMA, non-leaky CUSUM, and a GNSS-independent, gyro-propagated 3D strapdown leaky CUSUM detector across two corpora:

- **Corpus I (`40` baseline flights):** `10` each across `nominal`, `step_attack`, `ramp_attack` (`0.25 m/s²`), and `stealth_attack` (`0.05 m/s²`) on a `10 × 10 m` box trajectory (`30 Hz` GNSS).
- **Corpus II (`47` synchronized agile + noisy operational flights):** `15` `nominal` and `8` each across `step_attack`, `periodic_step_attack` (`±15 m` every `8 s`, `+5 m/s`), `ramp_attack`, and `stealth_attack`, locked to PX4 liftoff (`EXTENDED_SYS_STATE`) + `30.0 s` via Gazebo `NavSat.header.stamp` (`30.04–30.14 s` packet onset) during an agile `48 s` 3D figure-8 cruise (`≤ 7.1 m/s`) under `10 Hz` Gauss–Markov GNSS noise (`σ_p = 0.5 m`, `σ_v = 0.08 m/s`).

All evaluators run strictly causally (`50 Hz` grid with GNSS-arrival evaluation via `gnss_updated`), using unlatched alarms and 5-fold out-of-sample cross-validation at matched false-alarm rates (`0pct_Train_FAR` and `1pct_Sample_FAR`).

## Repository layout

```text
Drone_GPS_Simulation/
├── src/
│   ├── missions/
│   │   ├── gnss_mitm_injector.py       # Sim-time MITM spoofer & 10 Hz Gauss–Markov noise injector
│   │   ├── run_mission.py              # MAVLink offboard box & 3D figure-8 missions + liftoff trigger
│   │   └── run_experiment_suite.py     # Headless PX4 + Gazebo + injector orchestrator
│   └── pipeline/
│       ├── 01_extract_logs.py          # Raw ULog extraction with exact injector onset metadata
│       ├── 02_resample_sync.py         # Strictly causal 50 Hz binning & ZOH synchronization
│       ├── 03_evaluate_defenses.py     # 5-fold matched-FAR CV, rate-matched baselines, ablations & Pareto sweep
│       └── 03b_visualize_internals.py  # Diagnostic trace plots
├── data/
│   ├── raw_ulog/ & processed/          # Corpus I (40 flights)
│   └── corpus2_operational/            # Corpus II (47 agile + noisy flights)
├── results/
│   ├── metrics/                        # Summary, sensitivity, ablation, feature-stat, & Pareto CSVs
│   └── figures/                        # Per-corpus diagnostic PDF plots
├── paper/
│   ├── Defending_the_Autonomous_Airspace_Revised.pdf
│   └── Defending_the_Autonomous_Airspace__GNSS_Spoofing_Detection_via_Kinematic_Memory/
│       ├── Example_2027.tex            # IEEE Aerospace Conference LaTeX manuscript
│       ├── scripts/build_revised_figures.py
│       └── build.sh
└── requirements.txt
```

## Reproducing results

Install Python dependencies (`Python >= 3.10`):

```bash
pip install -r requirements.txt
```

### Offline evaluation & figures (uses archived datasets)

```bash
# Re-run full 5-fold CV benchmark, zero-leakage sensitivity grid, ablations, and margin sweep
python src/pipeline/03_evaluate_defenses.py --corpus both

# Regenerate IEEE 10 pt figures for the manuscript
python paper/Defending_the_Autonomous_Airspace__GNSS_Spoofing_Detection_via_Kinematic_Memory/scripts/build_revised_figures.py

# Compile manuscript PDF
bash paper/Defending_the_Autonomous_Airspace__GNSS_Spoofing_Detection_via_Kinematic_Memory/build.sh
```

### Live PX4 + Gazebo SITL campaign

Requires PX4 Autopilot (Corpus II recorded on `v1.18.0-beta1`, commit `f19558335b`), Gazebo Harmonic (`gz.transport13` / `gz.msgs10`), and an `x500` quadcopter model:

```bash
python src/missions/run_experiment_suite.py \
  --corpus corpus2_operational --profile agile \
  --categories nominal step_attack periodic_step_attack ramp_attack stealth_attack \
  --counts 15 8 8 8 8 --attack-delay 30.0 --gnss-hz 10.0 --pos-noise 0.5 --vel-noise 0.08
```

## Key metrics summary

Out-of-sample 5-fold CV at `0pct_Train_FAR` on Corpus II (`47` flights):

| Detector | Nom. FA | Step $P_D$ ($D_f$) | Per.-Step $P_D$ ($D_f$) | Ramp $P_D$ ($D_f$) | Stealth $P_D$ ($D_f$) | Stealth F1 / AUC |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| PX4 EKF2 Gate (`TR > 1.0`) | `0.00` | `1.00 (0.051 s)` | `1.00 (0.052 s)` | `0.00` | `0.00` | `0.000 / 0.524` |
| Rate-Matched EKF2 $\chi^2$ CUSUM | `0.07` | `0.88 (0.051 s)` | `0.88 (0.051 s)` | `0.38 (23.84 s)` | `0.00` | `0.000 / 0.495` |
| Rate-Matched 2D Proxy CUSUM | `0.07` | `0.98 (0.284 s)` | `0.98 (0.278 s)` | `0.00` | `0.00` | `0.000 / 0.479` |
| 3D Strapdown Upper-$z$ | `0.00` | `1.00 (0.008 s)` | `1.00 (0.012 s)` | `1.00 (1.84 s)` | `0.63 (21.03 s)` | `0.016 / 0.756` |
| 3D Strapdown EWMA ($\alpha=0.15$) | `0.07` | `1.00 (0.008 s)` | `1.00 (0.012 s)` | `1.00 (1.14 s)` | `0.88 (4.73 s)` | `0.560 / 0.942` |
| **3D Strapdown Leaky CUSUM** | `0.07` | **`1.00 (0.008 s)`** | **`1.00 (0.012 s)`** | **`1.00 (1.11 s)`** | **`1.00 (5.22 s)`** | `0.299 / 0.793` |

At a `1.20×` training-max threshold margin, 3D Strapdown Leaky CUSUM achieves **`0.0%` (`0/15`) held-out nominal FA** alongside **`100%` clean detection across all four attack modes** (`Stealth 6.93 s`).

## Citation

Use [`CITATION.cff`](CITATION.cff) or cite:

```bibtex
@misc{dagtas2026dronegps,
  author = {Dagtas, Selimhan and Mohammed, Muzakkiruddin Ahmed and Elfikky, Abdelrahman},
  title = {{Drone GPS Simulation}},
  year = {2026},
  howpublished = {Research code and archived SITL corpora, release v0.2.0},
  url = {https://github.com/selimhanemre/Drone_GPS_Simulation},
  note = {Associated manuscript: Defending the Autonomous Airspace: Stealthy GNSS Spoofing Detection via Kinematic Memory}
}
```

## License

Project code, documentation, and simulation datasets are licensed under the [MIT License](LICENSE).
