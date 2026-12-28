# Measuring AI features

The public suites use fictional CVs, job requirements and recruiter briefs. The profile suite reads generated PDFs, including two unsearchable scans. Extraction runs locally. Matching v3 sends the full stored profile and JD to the configured model for a reasoned score. Hosted requests include contact information. Earlier benchmark results reflect the previous keyword-based inputs. A recruiter reviews the underlying PDF and makes every hiring decision.

## Release measurements

| Suite | Model | Observation |
|---|---|---|
| CV extraction | Qwen 3.5, profile v2 | Recovered all labeled fields on six readable PDFs in this run, with skill precision and recall both 1.0. Rejected both image-only scans. Two fictional identities limit generalization. |
| Ranking | Gemini 3.5 Flash Lite | Agreed with 63 of 65 non-tied pairwise orderings across five roles and 30 profiles. |
| Explanation audit | Local Qwen 3.5 | Judged 86 of 90 claims supported. Agreed with 30 of 30 calibration labels during the matching run and 29 of 30 in a separate calibration run. The warehouse role had 15 supported claims out of 18. |
| Fairness and embedded instructions | Local input projection and saved match | All 30 paired variants produced the identical model input and cache key. The resulting saved-score change was zero. This tests invariance for the selected fields, not general fairness. |
| Job descriptions | Local Qwen generator and Qwen judge | All 20 passed the two wording checks and received a clear rating. Four correctly identified every estimated field. Three received a faithful rating. Recruiters should verify unstated details before publication. |

The models incurred zero provider charges in these runs. Matching used confirmed free-tier quota and a local judge. Local computing costs are excluded. The same 60 inference calls provide the ranking, explanation and invariance metrics. Each report records that shared run. The job-description judge uses a separate prompt on the same local model, so its outputs can share the generator's biases.

## Reproduce a run

From the API directory, run `uv run python -m evals.run cv_extraction` or `uv run python -m evals.run job_descriptions`. For matching use, for example, `uv run python -m evals.run matching --model ollama/qwen3.5:latest --prompt-version 3`. The available suites also include `match_explanations` and `fairness`. A configured local Gemini key can run a remote comparison with `--model gemini/gemini-3.5-flash-lite --max-usd 0.25`. The limit caps estimated token charges per run, even on free-tier projects. Set it in accordance with the permitted budget. The default cap is zero. Unknown prices stop a remote request.

Results are dated JSON and Markdown files in `recruitomaniac-api/evals/results/`. Numeric metrics include the change from the previous saved run of that suite. Timing varies with hardware, model loading and quota pacing. The manual GitHub workflow starts Ollama on its runner and uses fictional inputs. The Gemini credential stays local.

## Recruiter feedback

From a local API checkout, set `EVAL_FEEDBACK_DATABASE_URL` to a PostgreSQL database on the loopback interface and run `uv run python -m evals.export_feedback`. Explicit JD edits recorded since this release provide a corrected description. Shortlist and rejection decisions provide examples for studying disagreement, not objective labels of candidate ability. The command writes to the ignored `evals/private-feedback/` directory. Only the public fictional fixtures belong in shared evaluation reports.
