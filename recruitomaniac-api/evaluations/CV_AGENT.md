# CV reader pilot

The opt-in reader covers recruiter uploads and public applications containing embedded PDF text. For a multi-page CV, LangGraph lets the model read a page, search the current document, or submit it for extraction. After at most two lookups, extraction runs over all pages. A single-page CV goes directly to extraction. Page numbers on recruiter skill chips refer to literal mentions in the original PDF. Matching continues to use the existing job requirements and profile fields.

## Local acceptance test

Use the integrated comparison branch and the existing development configuration for the API, private CV bucket and UI. Use a development database with only your local worker consuming its queue so the reader and provider used are predictable.

1. With Ollama running, confirm that `ollama list` shows `qwen3.5:latest`.
2. From `recruitomaniac-api`, run `uv sync --locked` and start the API with `AI_ENVIRONMENT=local CV_PROFILE_AGENT_ENABLED=true CANDIDATE_WORKER_ENABLED=true uv run fastapi dev`. Restart any separately running worker with the same settings. The existing embedded worker is sufficient.
3. From `recruitomaniac-ui`, run `npm run dev` with the frontend pointed at your local API.
4. Apply to a published opening with a new fictional two-page text PDF, then try the same file through Recruiter CV uploads. Open each candidate in the recruiter dashboard. The processing history should show local Qwen inspection and extraction, the profile should show page numbers beside skills, and the existing job match should finish. A fast inspection may complete between UI polls.
5. Existing completed profiles retain their original format. To return to the baseline reader for future work, restart the API and any worker with `CV_PROFILE_AGENT_ENABLED=false`. The branch uses the existing profile JSON column and requires no migration.

## Reproduce the comparison

Run from the API directory with a configured API environment. The harness generates fictional PDFs in memory and captures usage without saving application rows.

```bash
uv run python -m evaluations.text_readers baseline
uv run python -m evaluations.text_readers agent
```

The optional hosted check uses the first fictional two-page document and the project's configured Gemini model. Use a confirmed free-tier key and run `GEMINI_FALLBACK_MODEL='' AI_MAX_ATTEMPTS=1 uv run python -m evaluations.text_readers hosted-smoke`.

## Observed results

Two fictional identities appeared in both layouts. The local model was Qwen 3.5, artifact `d63f830f28d5`. The field metric counts exact matches across nine fields per PDF. Times sum provider request durations across all documents, including retries. Model loading and caching can affect them.

| Reader | Completed | Correct fields | Skill precision / recall | Correct skill page references | Calls | Input / output tokens | Total provider time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Local baseline | 4/4 | 35/36 | 100% / 100% | — | 6 | 3,486 / 1,085 | 28.5 s |
| Local agent | 4/4 | 36/36 | 100% / 100% | 8/8 | 8 | 3,327 / 800 | 22.0 s |
| Hosted agent smoke test | 1/1 | 9/9 | 100% / 100% | 2/2 | 2 | 785 / 220 | 1.4 s |

The baseline missed one years-of-experience value. Both readers extracted every expected skill. The hosted check used Gemini 3.5 Flash Lite on the confirmed free-tier project. Keep the agent opt-in while testing representative CVs locally. This small, repeated fixture set establishes functional behavior and gives an initial comparison. Broader accuracy and latency claims need more documents and repeated runs.

### Review rerun

The evaluator also reports elapsed time per readable PDF, from text extraction through the final profile or failure. The following seconds are from a second local run, with the baseline evaluated first. Each cell represents one observation.

| Fictional CV | Layout | Baseline | Agent |
| --- | --- | ---: | ---: |
| Alex Example | One page | 8.12 | 4.59 |
| Alex Example | Two pages | 4.38 | 5.83 |
| Sam Sample | One page | 4.29 | 3.03 |
| Sam Sample | Two pages | 3.16 | 4.78 |

Both readers matched all 36 field expectations on the rerun. The agent produced 8/8 correct skill page references. That metric tests deterministic lookup of skill mentions after extraction. Measuring the contribution of the inspection tools would require a comparison with inspection disabled under the same extraction prompt.
