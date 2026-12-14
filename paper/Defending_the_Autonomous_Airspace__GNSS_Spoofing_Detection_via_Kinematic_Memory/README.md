# GNSS spoofing detection via kinematic memory — 12-page LaTeX project

**Main manuscript:** `Example_2027.tex`  
**Compiled manuscript:** `Example_2027.pdf`  
**Length:** 12 US-letter pages, including front matter, figures, tables, acknowledgements, author biographies with photographs, and references.

## Current revision: AI disclosure and expanded Selimhan Dagtas biography

The acknowledgments now include an AI-use disclosure describing the assistance actually used in this project: language refinement, manuscript drafting and organization, literature synthesis, code interpretation, mathematical exposition, and figure preparation. It attributes the underlying research and original experimental data to the authors and retains their responsibility for verification. It does not describe the assistance as solely grammatical.

Selimhan Dagtas's biography now includes the author-supplied COSMOS Research Center experience with the Bias and Toxicity teams, social-media data engineering pipelines, and the connection between his aerospace and data-engineering background and autonomous UAV research. The other biographies and all supplied portraits are unchanged.

All research sections, experimental data, figures, equations, funding acknowledgments, and the author order are unchanged from the preceding revision. Bibliography inter-entry spacing is locally compacted to retain 12 pages; the class file, text size, margins, line spacing, reference content, and citation style are unchanged. See `notes/AI_BIOGRAPHY_UPDATE.md` and `notes/AI_BIOGRAPHY_VALIDATION.json`.

## Previous revision: takeoff-referenced timing and author order

All attack onsets in the active manuscript and displayed figures are **25 seconds after mission takeoff** (`t=0` is takeoff). The repeated-step description uses 25, 33, 41, and 49 seconds. Figure 1 uses mission time rather than injection-relative time; its equations and attack amplitudes are unchanged. The other experimental curve coordinates are unchanged, with axes labeled using the author-confirmed takeoff reference.

Author order: **Selimhan Dagtas; Muzakkiruddin Ahmed Mohammed; Abdelrahman Elfikky**. The title block, emails, biographies, photographs, and PDF metadata follow this order.

The benchmark CSV, numerical table, and archived metrics are not recalculated. Their earlier evaluation convention is explicitly distinguished from the corrected 25-second protocol. See `notes/TIMING_AUTHOR_ORDER_UPDATE.md` for provenance and validation. Historical audit notes describe earlier drafts and are not the current experimental timing specification.

## Compile

From the project directory:

```sh
./build.sh
```

Or use:

```sh
latexmk -pdf -interaction=nonstopmode -halt-on-error Example_2027.tex
```

On Overleaf, upload this ZIP as a project, select `Example_2027.tex` as the main document, and use pdfLaTeX. The project uses standard TeX packages: graphicx, amsmath, amssymb, booktabs, array, tabularx, algorithm, algpseudocode, TikZ, and hyperref. Bibliography entries are maintained manually; no BibTeX run or external `.bib` file is needed. All PDF figures are included, so Python is not required to compile the paper.

The original `IEEEAerospaceCLS.cls` is included **unchanged**. Documented preamble compatibility adjustments preserve its caption appearance and initialize booktabs rule dimensions after the class selects its font. A local acknowledgment-spacing adjustment prevents the legacy negative skip from overlapping its heading with the paragraph; class fonts, margins, and line spacing are unchanged. No margin, type-size, or line-spacing manipulation was used to force the page count. Different TeX/package releases or subsequent edits can affect pagination; the included compiled PDF is verified as exactly 12 pages.

## Organization

- `Example_2027.tex`: original-style document setup, updated author block and shared affiliation, abstract, table of contents, closing material, and bibliography wrapper.
- `literature_review.tex`: revised five-part literature review.
- `sections/`: introduction, threat model, methodology, experimental setup, results, discussion, conclusion, and author-supplied biographies.
- `authors/`: publication-layout headshots and the unchanged supplied originals.
- `figure_sources/results_floats.tex`: results figures and captions, with clarified takeoff timing, queued before their discussion so they do not interrupt the biographies.
- `references_manual.tex`: 29 numbered references, ordered by first citation.
- `figures/`: vector PDF plots and PNG previews. The manuscript contains six numbered figures, including multi-panel figures.
- `figure_sources/architecture.tex`: editable TikZ architecture diagram.
- `figure_sources/original_*.pdf`: the three supplied original vector figures, retained as provenance sources.
- `data/archived_benchmark_transcription.csv`: numeric transcription of the 120 archived detector-result rows; floating-point display artifacts in delays are normalized to two decimals.
- `data/summary_with_denominators.csv`: calculated summaries, including the eligible-delay denominator.
- `data/vector_trace_*.csv`: vertices recovered from the original plotted vector paths, **not raw telemetry**.
- `scripts/build_figures.py`: regenerates the plots and derived summary tables without network access or simulation.
- `scripts/order_references.py`: orders the manual bibliography by first citation; run after substantive citation changes.
- `notes/`: author checks, source audit, and build-validation record.

## Scientific and numerical provenance

The implementation audit describes repository release **v0.1.1**, commit `b9958d3`, and preserves the supplied aggregate results. A new methodology subsection separately records the **author-reported eight-second counter-directed step schedule** for the representative Step trace and explains its difference from the archived fixed-offset rule. The discrepancy is not silently reconciled, and the repeated schedule is not claimed to have been independently reproduced. See `notes/AUTHOR_UPDATE.md`. No parameters or experimental outcomes have been replaced.

The figure sources fall into three explicit categories:

1. **Analytical illustrations:** injection profiles calculated from the injector equations and constant-input CUSUM behavior calculated from the recurrence. These are not additional experiments.
2. **Archived numerical results:** F1 and false-alert plots calculated from the numeric benchmark transcription.
3. **Original experimental plot paths:** time-series traces recovered directly from the three supplied vector PDFs. Their data path geometry is preserved; labels and presentation are clarified. Vector vertices are not an adequate replacement for the raw synchronized logs and were not used to recompute detection metrics. The original upper clipping of the CUSUM comparison is retained rather than inventing missing peaks. The standardized-score panel exposes negative vector values that were hidden by the original plot's zero lower display bound.

The revised time-series figures show only an **Attack start: 25 s** vertical event marker, as specified by the author. The prior 20-second vertical marker has been removed. All archived evaluation labels, delay values, and curve vertices are unchanged. Nominal, Step, Ramp, and Stealth use consistent blue, orange, green, and red solid lines; the processed stealth-specific traces use the same red.

The original Figure 4 (aggregate F1 / false-alert bar plots) has been removed from the manuscript. Its numerical values remain in Table 4. The original Figures 5, 6, and 7 are now Figures 4, 5, and 6, respectively. Unreferenced metric graphics remain available in `figures/` as supplementary assets. See `notes/REQUESTED_REVISION.md` for the complete notation and figure-number mapping.

No original flight simulation, end-to-end detector evaluation on raw logs, new ablation, hardware experiment, or radio-frequency transmission was performed during manuscript preparation. The Python checks validate the transcription-derived summaries, analytical illustrations, and figure generation, not the original experiment's timing or physical validity.

## Rebuild figures (optional)

```sh
python -m pip install -r requirements_figures.txt
python scripts/build_figures.py
./build.sh
```

`requirements_figures.txt` records the environment used for manuscript figure regeneration. It is **not** a reconstruction of the original simulator's dependencies. The supplementary `latency_comparison` graphic is included for inspection but not used in the 12-page paper; the manuscript reports delay denominators explicitly in Table 4.

## Before submission

Read `notes/AI_BIOGRAPHY_UPDATE.md` first, followed by `notes/TIMING_AUTHOR_ORDER_UPDATE.md` and the historical checks in `notes/AUTHOR_CHECKS.md`. The source is ready to compile, but scientific submission still requires author confirmation of clock alignment, interpretation of the implemented feature, experiment provenance, the generating injector revision and repeated-step event logs, final author approval, and conference-specific details. The paper openly documents the limitations rather than presenting unresolved quantities as validated results.
