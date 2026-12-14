# Takeoff timing and author-order revision

## Current author-confirmed protocol

Mission takeoff is t=0. All attack categories begin at t=25 seconds after takeoff; nominal remains attack-free. The author-reported recurring step schedule is 25, 33, 41, and 49 seconds in the displayed interval. Attack onset is not 20 or 27 seconds. The 20 ms resampling interval, 25-sample smoothing window, bibliographic reference numbers, and conference/copyright year are unrelated quantities and have not been altered.

## Author order

1. Selimhan Dagtas — sedagtas@ualr.edu
2. Muzakkiruddin Ahmed Mohammed — mmohammed6@ualr.edu
3. Abdelrahman Elfikky — aelfikky1@ualr.edu

The author block, biography order (including the corresponding photographs), and PDF author metadata are updated. Author biography wording and affiliation remain unchanged.

## Scope and scientific provenance

The confirmation supplied in this conversation is the basis for the mission-time origin and 25-second attack onset. No new code, experiment, metric, or independent clock-alignment verification is claimed. The injected-profile equations and detector settings are unchanged.

The prior evaluation script used a 20-second label boundary in a separately referenced log timeline. Existing CSV values and their conditional eligibility decisions cannot be turned into takeoff-referenced 25-second metrics by changing an equation or subtracting five seconds from every row. The paper now defines the corrected labels and delay against 25 seconds and explicitly marks Table 4 and the associated comparisons as historical, unrecomputed archive results. That caveat is not an alternative attack onset.

The plotted crossing at approximately t=39 seconds is approximately 14 seconds after the clarified onset, not 19 seconds. This is a figure-read interval, not a re-evaluation of the original flights or their aggregate delay.

Figure 1 now displays the same analytical bias functions on a takeoff-referenced axis. All measured-profile coordinates, all CSV data, and all detector parameters remain unchanged. Only their axis text/marker descriptions are updated. Original source PDFs and older notes are retained as historical provenance, not current manuscript content.

## Rebuild

Compile `Example_2027.tex` using `latexmk -pdf -interaction=nonstopmode -halt-on-error Example_2027.tex`.
