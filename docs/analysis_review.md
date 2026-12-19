# Exploratory analysis review and reproduction record

This document records the historical five-figure run. The current seven-figure
report is in [winter_75_final](results/winter_75_final/), with a separate
[publication comparison](results/winter_75_final/publication_comparison.json).
Historical Docker runs, test counts and figure hashes below remain historical evidence.

## Assessment

For the findings and figures, start with [winter insights](analysis_insights.md).

The exploratory analysis is complete for the agreed five-monitor, three-month,
75%-policy scope. It connects the existing README questions to quantitative
results, five figures, independently checked source data and a reproducible
workflow. This is an assessment of the scoped descriptive analysis, not a claim
that the entire course final project is complete or that measurement accuracy is
guaranteed. DAG integration and the final presentation remain separate work. No additional modeling is needed to answer the current
descriptive questions.

| Question | Evidence and result | Limit |
| --- | --- | --- |
| Do station levels differ? | Means: SCHILPRK 11.04, CHI_COM 9.96, CHI_SP 9.85, Cicero Liberty 8.86, ALSIP 7.88 µg/m³; distributions and medians are also shown. | Not a representative citywide ranking. |
| Do the three months differ? | All five station means are lower in January than in December and February; SQL uses 31, 31 and 28 daily values. | One winter does not establish seasonality. |
| Do stations move together? | Ten daily Pearson correlations: 0.929-0.980; Spearman: 0.901-0.983; change correlations: 0.891-0.979. | Descriptive association, not causal evidence or an independence test. |
| Which dates merit examination? | Both highest five-monitor mean and largest between-monitor gap select February 15, 2026. All five station values are 3.09-4.51 times their own other-day medians; all have 100% coverage. | Same date under two rules, not two independent events or proof of a local source. |

## Accuracy review

- Rechecked 450 original API/source/database observations and all quality decisions.
- Independently matched five overall summaries, 15 monthly summaries and 90 date
  summaries with Python Decimal/statistics calculations from the original CSV.
- Independently checked all 900 paired rows, 30 correlation coefficients, their
  actual 90-date/89-change sample counts, and ten rule/station comparison rows.
- Medians for selected dates use the other 89 dates, excluding the event itself.
- Retained all original values and coverage information; no imputation or
  outlier deletion. Only the explicitly selected 75% run enters analysis.
- Passed **47 offline tests**, including intentionally corrupted means,
  duplicates, paired values, correlation coefficients and baseline values,
  tied ranks, constant-series rejection and accidental selection of the 100% run.
- Database and saved snapshot hashes remain unchanged during analysis.

No numerical mismatch remains under these checks. This does not validate
instrument calibration, infer causality, model serial dependence, or evaluate
how the conclusions change under a 100% coverage requirement.

## Clarity review

The report begins with a short findings list, with longer interpretation behind
an expandable section. It uses consistent station colors, visible units and
sample counts, aligned date axes, and definitions of correlation and the event
baseline. The correlation color scale is fixed at -1 to +1. The selected-date
figure consolidates the duplicate date selected by the two rules. Original
evidence keeps both rule labels for traceability, while the readable table
shows each station/date once. Every figure has been visually inspected.
The HTML report was also rendered in a separate headless browser at desktop and
narrow window sizes. Long tables scroll within their container; headings and
the findings list remain readable. Technical CSV names are replaced with plain
English labels in the rendered report.

The README now provides the ordered entry point: **get data → load database →
clean → analyze → view results**. Each step includes its Docker command, expected
output, and a link to methods. It distinguishes offline replay from live API
collection, collector diagnostics from the 75% policy, and metadata from actual
concentration records. The current README points to the merged `develop` branch. The README links directly to the English
insights and the published result snapshot.

## Clean-environment execution actually performed

Before these changes were prepared for publication, the clean
run used a fresh explicit source export of this working version, rather than
pretending a remote clone already contains it. Only scripts, SQL, tests,
documentation, Docker configuration, `.env.example`, and saved sample evidence
were copied. No `.env`, API key, existing SQLite database, cleaned outputs or
analysis results were copied.

1. Built a separate image, `chicago-air-quality-cleancheck`, with
   `docker build --no-cache` to reinstall the application dependencies.
2. Ran the README replay command against the committed real response snapshot.
3. Loaded a brand-new SQLite database: 450 measurements, five locations and five
   sensors; integrity, foreign keys, uniqueness and round-trip checks passed.
4. Applied the 75% cleaning policy and independently verified 450 accepted rows.
5. Ran the complete analysis with automatic selection of the verified run.
6. Ran the standalone saved-output verifier and all 47 tests.
7. Compared the clean-run outputs with the outputs from the original database.

After a final presentation-only edit to table labels and summary wording, the
image was rebuilt and analysis rerun in both environments. All six focused
analysis tests passed again; all eight CSVs and five PNGs remained unchanged.
The final HTML and findings text match between both environments as well.

Every runtime container used `--network none`. The image build downloaded
dependencies; the workflow itself used no API key or network. This run verifies
offline reproduction of real saved API data, not a new live API request. The
optional live-fetch route is documented but was not rerun in this stage.

All eight CSVs match on every field except `source_batch_id`, where present:
the new import has a different provenance reference and therefore a different
batch identifier. Measurements, dates, source row numbers, quality data,
statistics, correlations and event baselines are identical. Five numerical CSVs
are byte-identical; all five PNG figures are byte-identical. SVG files are not
claimed byte-identical because rendering metadata/identifiers can vary.
Both measurement exports, station metadata, requests and validation JSON from
snapshot replay match the committed versions byte-for-byte.

Machine-readable evidence: [analysis_reproduction.json](analysis_reproduction.json).
The obsolete three-figure validation file has been removed; the final five-figure
reproduction evidence above is the retained historical record.

## Current execution and historical evidence

Use the [run guide](running.md) for the supported execution commands and output
locations. Preparation and analysis have been merged into `develop`. The 47-test
count and Docker results above describe the original pre-publication run, not a
fresh test of every subsequent revision. Run the current suite to verify a new
checkout.

The maintained findings and current result snapshot are available in
[analysis_insights.md](analysis_insights.md) and [results/winter_75_final](results/winter_75_final/).
The [historical snapshot](https://github.com/zhenglin0619/chicago-air-quality-analysis/tree/v1.0.0/docs/results/winter_75) is available in the v1.0.0 release.
The JSON reproduction record retains original environment details and hashes;
local paths and publication notes in that record are historical context, not
current setup instructions.
