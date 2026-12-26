"""One CLI for repeatable fictional model evaluations."""

import argparse
import json
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from app.ai import client
from app.ai.client import AiModel, get_ai_clients, load_prompt
from app.config import settings
from evals import jobs
from evaluations import run_matching, run_profiles

SUITES = {
    "cv_extraction": ("candidate_profile", 3),
    "matching": ("candidate_match", 1),
    "match_explanations": ("candidate_match", 1),
    "fairness": ("candidate_match", 1),
    "job_descriptions": ("job_description", 1),
}
RESULTS = Path(__file__).with_name("results")


@contextmanager
def meter(limit: Decimal):
    """Check each attempt, including fallbacks and retries, before contacting the provider."""
    usage = {
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "estimated_usd": Decimal(0),
    }
    send = client.send

    def measured(clients, model, **request):
        if not model.is_local:
            # UTF-8 byte length bounds normal text tokenization. Include schema,
            # system text and a reserve for the provider's request framing.
            byte_bound = 1024 + sum(
                len(s.encode())
                for s in (
                    request["text"],
                    request["instructions"],
                    request["response_model"].model_json_schema().__repr__(),
                )
            )
            upper = client.cost_usd(model, byte_bound, request["max_output_tokens"])
            if upper is None or usage["estimated_usd"] + upper > limit:
                raise RuntimeError("Run budget exhausted or model price unknown.")
            usage["estimated_usd"] += upper
        usage["calls"] += 1
        response = send(clients, model, **request)
        if not model.is_local:
            usage["estimated_usd"] += (
                client.cost_usd(model, response.input_tokens, response.output_tokens)
                - upper
            )
        usage["input_tokens"] += response.input_tokens
        usage["output_tokens"] += response.output_tokens
        return response

    with (
        patch.object(client, "send", measured),
        patch.object(client, "save_call", lambda **_: uuid.uuid4()),
    ):
        yield usage


def run(name, model, version, limit):
    family, default_version = SUITES[name]
    prompt = load_prompt(family, version or default_version)
    if name == "cv_extraction" and not model.is_local:
        raise ValueError("CV extraction requires a local Ollama model.")
    started = time.monotonic()
    with meter(limit) as usage:
        clients = get_ai_clients()
        if name == "cv_extraction":
            scores = run_profiles.evaluate(clients, 2048, model=model, prompt=prompt)
        elif name == "job_descriptions":
            scores = jobs.evaluate(clients, model, prompt)
        else:
            report = run_matching.evaluate(clients, model=model, prompt=prompt)
            fields = {
                "matching": ("ordered_pairs", "comparable_pairs", "pairs"),
                "match_explanations": (
                    "supported_claims",
                    "claims",
                    "judge_agreement",
                    "calibration_labels",
                ),
                "fairness": ("identical_inputs", "invariance_cases"),
            }[name]
            scores = {key: report[key] for key in fields}
            if name == "fairness":
                if report["identical_inputs"] != report["invariance_cases"]:
                    raise ValueError(
                        "Demographic or instruction change altered the cached request."
                    )
                scores["max_cached_score_change"] = 0
    return {
        "suite": name,
        "model": model.id,
        "prompt": prompt.id,
        "scores": scores,
        **usage,
        "estimated_usd": float(usage["estimated_usd"]),
        "seconds": round(time.monotonic() - started, 2),
    }


def save(result, root=RESULTS):
    root.mkdir(exist_ok=True, parents=True)
    name = result["suite"]
    previous = sorted(root.glob(f"{name}-*.json"))
    baseline = json.loads(previous[-1].read_text()) if previous else {}
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = root / f"{name}-{stamp}.json"
    metrics = {
        **result["scores"],
        **{k: result[k] for k in ("calls", "estimated_usd", "seconds")},
    }
    before = {**baseline.get("scores", {}), **baseline}
    table = ["| Metric | Value | Change from previous run |", "|---|---:|---:|"]
    for key, value in metrics.items():
        delta = "—"
        if type(value) in (float, int) and type(before.get(key)) in (float, int):
            delta = f"{value - before[key]:+.4g}"
        table.append(f"| {key} | {value} | {delta} |")
    path.write_text(json.dumps(result, indent=2) + "\n")
    path.with_suffix(".md").write_text(
        f"# {name} · {result['model']} · {result['prompt']}\n\n"
        + "\n".join(table)
        + "\n"
    )
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=SUITES)
    parser.add_argument("--model", help="ollama/model or gemini/model")
    parser.add_argument("--prompt-version", type=int)
    parser.add_argument(
        "--max-usd",
        type=Decimal,
        default=Decimal(0),
        help="Maximum estimated token cost, including retries.",
    )
    args = parser.parse_args()
    default = (
        "ollama/qwen3.5:latest"
        if args.name in ("cv_extraction", "job_descriptions")
        else f"gemini/{settings.gemini_model}"
    )
    provider, sep, name = (args.model or default).partition("/")
    if (
        not sep
        or not name
        or provider not in ("ollama", "gemini")
        or not args.max_usd.is_finite()
        or args.max_usd < 0
    ):
        parser.error("Provide a valid provider/model and a finite nonnegative budget.")
    print(
        save(run(args.name, AiModel(provider, name), args.prompt_version, args.max_usd))
    )


if __name__ == "__main__":
    main()
