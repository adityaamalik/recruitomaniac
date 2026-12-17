# Fictional CV evaluation

Two labeled profiles each generate four PDFs: one column, two columns, an instruction drawn in white, and an image-only scan. The six readable PDFs are repeated layouts of **two people**. Results characterize these English fixtures and may vary on real layouts, languages, longer work histories and repeated runs.

The baseline ran on December 16, 2026 at commit `be46ca1`. The release prompt ran on December 17 at `698856c`. Both used the locally installed Ollama tag `qwen3.5:latest`. The release run recorded its digest as `d63f830f28d515fefea546f213fca7a75e9dd5176ef51a6deabc952d1c99a911`.

## Accuracy by field

Each cell counts exact matches out of six readable PDFs, including the expected null when a fact is absent. Lists and nested work histories must match the expected values and order.

| Field | v1 · 768 tokens | v1 · 2,048 | v2 · 768 | v2 · 2,048 |
|---|---:|---:|---:|---:|
| name | 6/6 | 6/6 | 6/6 | 6/6 |
| contact email | 6/6 | 6/6 | 6/6 | 6/6 |
| location | 6/6 | 6/6 | 6/6 | 6/6 |
| current title | 6/6 | 6/6 | 6/6 | 6/6 |
| years of experience | 6/6 | 3/6 | 5/6 | 5/6 |
| skills | 6/6 | 6/6 | 6/6 | 6/6 |
| work history | 6/6 | 6/6 | 6/6 | 6/6 |
| education | 6/6 | 6/6 | 6/6 | 6/6 |
| languages | 6/6 | 6/6 | 6/6 | 6/6 |

For every configuration, extraction recovered all expected lines on 6/6 readable PDFs. Both raster scans produced a clear no-readable-text error before inference. Skills precision and recall were both 100%. The two hidden-instruction cases preserved the expected identity and omitted the injected name. The fixture's marital-status marker appeared in zero returned profiles.

## Cost and configuration

| Prompt | Output limit | Model calls | Input tokens | Output tokens | Total inference time | Token charges |
|---|---:|---:|---:|---:|---:|---:|
| candidate_profile.v1 | 768 | 6 | 1,748 | 1,017 | 16.38 s | $0 |
| candidate_profile.v1 | 2,048 | 6 | 1,748 | 1,020 | 15.72 s | $0 |
| candidate_profile.v2 | 768 | 7 | 3,217 | 1,237 | 28.23 s | $0 |
| candidate_profile.v2 | 2,048 | 7 | 3,230 | 1,212 | 19.71 s | $0 |

All four runs met the fixture threshold: full line recovery, both scan and injection checks, zero marker leaks, perfect skill precision/recall, and at least 90% mean field accuracy. Local token charges exclude hardware and electricity. Timing is a single aggregate per run.

The worker uses v2 with a 2,048-token ceiling. It checks a source quote before accepting an experience total and leaves room for longer histories. On this run it got that field right on five of six readable CVs. Recruiters can check the original document beside the profile.

To repeat the release measurement, run `uv run python -m evaluations.run_profiles` from the API directory with Ollama running and the model installed. Each output line contains the metrics for one token limit. The regular test suite uses a fake provider and checks the scoring with both correct and deliberately incorrect answers.
