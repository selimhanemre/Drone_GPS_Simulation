> Historical audit: this note describes an earlier revision. The current timing and author order are specified in `TIMING_AUTHOR_ORDER_UPDATE.md`.

# Author checks before scientific submission

The included manuscript compiles to 12 pages and is complete as an implementation-grounded report of the supplied study. The items below are evidence and author-confirmation issues, not missing LaTeX sections. They must not be resolved by silently replacing the archived results with more favorable claims.

## 1. Establish the attack clock

The evaluation script labels attacked records from `time_sec >= 20.0`; all three original figures mark 25 seconds. The executable injector uses a 25-second wall-clock delay from its first NavSat message, whereas synchronized logs have their own retained-sample time origin. Identify injection events in each raw log and align these clocks before claiming physical attack-to-alarm latency. Subtracting five seconds from every archived delay is not justified without that alignment. The paper preserves the existing delays and calls them delays relative to the evaluation label boundary. In the requested presentation revision, only the author-specified 25-second attack-start marker is drawn; the former 20-second vertical marker is removed.

## 2. Confirm the feature and the baseline names

The implemented feature is the smoothed absolute difference between horizontal GNSS-derived acceleration magnitude and body-axis IMU acceleration magnitude. It is not the ideal common-frame, attitude/gravity-compensated vector residual. All three detectors use the shared trailing-mean feature. The nominally named Mahalanobis detector is an upper-tail rule `z > 3`, not `abs(z) > 3` or a multivariate covariance distance. The paper retains the repository label for traceability and identifies the actual rule as upper-z.

## 3. Preserve metric denominators and alarm semantics

Every detector prediction is latched after its first alarm. The archived `False_Positive` value is a binary per-flight flag, so its sum counts affected flights rather than samples. The delay calculation excludes flights with a recorded false alert. Isolation Forest's mean delays therefore use only 1/10 Step, 2/10 Ramp, and 3/10 Stealth flights. Its high sample-level F1 can coexist with early alarms that remain latched throughout the positive-label interval. The manuscript does not claim that Isolation Forest fails to classify stealth samples, nor that its reported mean delay represents all ten trials.

## 4. Confirm calibration and generalization claims

All nominal flights are pooled for calibration and reused in evaluation. The source gives one detector configuration, not a held-out, false-alarm-matched comparison. Exact nominal mean/standard deviation, the original Python/package versions, physical noise seeds, and the precise PX4 revision are not established by the supplied aggregate results. A held-out replay and verified first-alarm analysis would strengthen the same research objective, but neither is presented as a completed experiment.

## 5. Keep claims within the demonstrated setting

The attack is a software measurement-level injection into a PX4–Gazebo simulation, not a demonstrated over-the-air SDR capture. An external residual threshold is not the PX4 innovation gate. Validate actual innovation/test-ratio fields and rejection flags before claiming EKF-gate evasion; some extraction fallbacks can supply zeros for absent fields. The original so-called physical-deviation plot computes `abs(ekf_y - gt_y_true)`: it shows east-axis estimation error, not proven route displacement. No mitigation, safe recovery, runtime benchmark, or causal end-to-end onboard detector was demonstrated by the supplied output.

The title consequently omits the original unvalidated “Real-Time Defense” phrase while retaining the autonomous-airspace, GNSS-spoofing, and kinematic-memory focus.

## 6. Confirm authorship and closing material

The author-supplied biographies and photographs are now included. The title and biographies preserve the existing order: Selimhan Dagtas; Abdelrahman Elfikky; Muzakkiruddin Ahmed Mohammed. The third author's full name is updated throughout the title, biography, and PDF metadata. The shared affiliation is School of Computer and Information Sciences, University of Arkansas at Little Rock, Little Rock, Arkansas, USA. Email addresses are sedagtas@ualr.edu, aelfikky1@ualr.edu, and mmohammed6@ualr.edu, respectively. Final coauthor approval is still appropriate; no independent credential or appointment verification is implied.

The acknowledgment remains exactly the author-approved funding paragraph from the preceding revision. No new support claim is added. The original IEEE Aerospace class and supplied copyright identifier are retained; venue-specific requirements should be confirmed before submission.

## 6a. Reconcile the newly reported repeated-step experiment

The latest author account describes position-bias changes at eight-second intervals, directed opposite to spoof-induced velocity drift. The archived source audit instead describes fixed 15 m and 5 m/s offsets after onset. The manuscript explicitly distinguishes the two accounts. It explains how recurrent position changes could produce repeated estimation-error excursions, but does not treat that mechanism as verified from the plotted error alone or claim that position-only jumps directly generate CUSUM peaks.

Supply the actual generating injector revision, first update time, individual step amplitudes, sign convention, and time-aligned events and estimator-reset logs before converting the author-reported explanation into a verified experimental attribution. Confirm whether the schedule covers the representative plotted run only or all ten Step flights. No attack code, figure data, metric, or detector has been changed in this revision.

## 7. Understand what was and was not reproduced

The provided numerical transcription reproduces the archived aggregate values, and the manuscript's analytical results were checked separately. Original time-series paths were recovered from the supplied vector PDFs, not reconstructed from invented telemetry. No raw-flight replay or rerun of the full detector evaluation was performed during this writing task. A pre-submission replay should use the original synchronized data and documented environment, with all changes tracked separately from release v0.1.1.

The manuscript's defensible central finding is the configured CUSUM advantage over the configured upper-z baseline within this corpus, together with an explicit account of the trade-offs and measurement limitations. It is not a universal superiority claim over machine learning.
