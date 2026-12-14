> Historical audit: this note describes an earlier revision. The current timing and author order are specified in `TIMING_AUTHOR_ORDER_UPDATE.md`.

# Source and figure audit

## Project version

The examined original-project release is v0.1.1, short commit `b9958d3`:

https://github.com/selimhanemre/Drone_GPS_Simulation/releases/tag/v0.1.1

The release describes restoration of the original project and explicitly states that no original calculations or results were changed and no analysis was rerun for that release. This package cites the release; it does not independently certify every archived file against a separate original repository ZIP.

## Implementation-to-manuscript mapping

| Source in the tagged repository | Information used |
|---|---|
| `src/missions/run_mission.py` | Mission geometry, altitude, waypoint tolerance, dwell, and timeout conventions |
| `src/missions/gnss_mitm_injector.py` | Gazebo NavSat interception, east longitude/velocity changes, step/ramp/stealth equations, executable timing |
| `src/pipeline/01_extract_logs.py` | Logged GNSS/IMU/EKF/ground-truth fields and estimator-diagnostic fallbacks |
| `src/pipeline/02_resample_sync.py` | Duplicate handling, 20-ms resampling, interpolation, complete-row selection, retained time origin |
| `src/pipeline/03_evaluate_defenses.py` | Scalar feature, smoothing, nominal fitting, upper-z threshold, Isolation Forest parameters, CUSUM recurrence, label boundary, latches, per-flight metrics, plotting semantics |
| `src/pipeline/03b_visualize_internals.py` | Additional archived visualization context; the reported benchmark definitions follow `03_evaluate_defenses.py` |
| `results/metrics/detector_benchmark.csv` | 120 per-flight detector rows and category summaries |

Tagged raw URLs follow this prefix:

`https://raw.githubusercontent.com/selimhanemre/Drone_GPS_Simulation/v0.1.1/`

The numeric CSV in this manuscript package is a transparent transcription of the archived values. Flight identifiers and scores are preserved; binary-floating-point display artifacts in the published delay strings are normalized to two decimals. It is not claimed to be a byte-identical download. Run `scripts/build_figures.py` to reproduce the aggregate summaries from this transcription.

## Figure mapping

| Manuscript figure | Source and evidence type |
|---|---|
| 1: Position and velocity bias | Analytical curves from the injector equations; no measured flight trace |
| 2: System architecture | Editable TikZ description of source-code signal flow; truth goes only to evaluation |
| 3: Constant-input CUSUM | Exact recurrence solution; analytical illustration, not an additional benchmark |
| 4: F1 and false-alert flights | Aggregation of the archived per-flight numerical transcription |
| 5: Stealth internals | Supplied `fig_stealth_internals(1).pdf` vector paths; display and labels revised |
| 6: CUSUM across profiles | Supplied `fig_cusum_comparison(1).pdf` vector paths; original upper clipping retained |
| 7: East estimation error | Supplied `fig_physical_deviation(1).pdf` vector paths; axis/caption describe the quantity actually computed in code |

The extraction script records coordinate calibrations and selected PDF path indices. `data/vector_trace_*.csv` preserves those vertices and discontinuities. These files are suitable for auditing the redraw, not for treating the recovered vertices as 50-Hz raw telemetry. Plot-path simplification, clipping, and PDF export precision limit their use.

## Mathematical deductions, not new empirical results

For the implemented `lambda = 0.85`, `beta = 0.5`, `h = 10` recurrence, the constant-input closed form, finite detection boundary `z > 2`, first-crossing expression, decay-time calculation, and the alarm-latching F1 example are derived directly in the text. They do not represent new simulations or observed physical latency. Supplementary numerical assertions are recorded in `VALIDATION.json`.

## Literature basis

The original five-part review and its twenty reference keys were retained as the foundation, with stronger distinctions between signal-level, estimator-level, direct kinematic, and sequential defenses. The manuscript adds direct project/documentation references and recent related work without comparing incomparable cross-paper F1 or delay numbers.

Particularly relevant primary research examined includes:

- Wan et al., 2020, DOI `10.1109/CDC42340.2020.9304304`: close forgetting-factor CUSUM precedent; prevents a first-use novelty claim.
- Mao, Ren, and Ni, 2025, DOI `10.1007/s10291-025-01819-7`: LSTM processing of GNSS autocorrelation-function information; different inputs from this study.
- Wang et al., GPS Solutions 2026, online December 2025, DOI `10.1007/s10291-025-01996-5`: incremental LSTM for GNSS spoofing detection; already represented in the source review and clarified here.
- Hakani et al., 2026, DOI `10.1038/s41598-026-53481-9`: hardware/telemetry study supporting cross-sensor motivation, not a directly matched benchmark.

Official PX4, NumPy, and scikit-learn documentation is cited for frame, gradient, threshold, and F1 semantics. Current documentation is not evidence of the original experiment's package version. The bibliography contains 29 references; their citation keys are resolved in the compiled PDF. No statement is made that every reference's full implementation or experimental results were independently reproduced.
