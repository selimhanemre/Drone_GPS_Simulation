> Historical audit: this note describes an earlier revision. The current timing and author order are specified in `TIMING_AUTHOR_ORDER_UPDATE.md`.

# Requested presentation revision

Only the requested notation, figure, and funding-acknowledgment edits were applied.

## Figure numbering

Former Figure 4 (the F1 / false-alert bar plots) is removed from the manuscript.
LaTeX renumbers the remaining figures automatically:

| Original figure | Revised figure | Content |
|---|---|---|
| 1 | 1 | Injection profiles |
| 2 | 2 | Architecture |
| 3 | 3 | Analytical CUSUM |
| 4 | Removed | Aggregate metric bar plots |
| 5 | 4 | Stealth internals |
| 6 | 5 | Across-condition CUSUM |
| 7 | 6 | Navigation estimation error |

Only a vertical `Attack start: 25 s` event marker appears in the revised time-series figures. The prior 20 s vertical marker is removed. Existing evaluation labels and all numerical results are unchanged.

Nominal, Step, Ramp, and Stealth use blue, orange, green, and red solid lines, respectively. Stealth-specific panels use the same red for the processed stealth trace; the underlying residual is gray. Threshold and attack-start guide lines remain non-solid.

## Notation

- Remove redundant frame superscripts once the reference frames are defined in prose.
- Write sampled channel components as v_N(k), v_E(k), f_x(k), f_y(k), and d_q(k).
- Use G_k and I_k for the two scalar acceleration magnitudes.
- Use mu and sigma for the nominal calibration statistics.
- Use M_k, F_k, and C_k for the raw detector decisions; state the latch once for a generic decision d_k.
- Write the n-update analytical state as S(n) and the memory time constant as T.
- Write first-positive time as t_a and east-position estimation error as e_k = |p_hat_k - p_k|, with both positions defined in the text.

No attack definition, experimental trace, detector parameter, numerical result, reference, author order, or class file was changed. No new simulations or detector evaluations were run.
