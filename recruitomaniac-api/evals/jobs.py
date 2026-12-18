import json
import uuid
from pathlib import Path

from pydantic import BaseModel

from app.ai.client import AiModel, ask_ai, load_prompt
from app.ai.job_description import JobDescription


class Quality(BaseModel):
    clear: bool
    faithful: bool


def evaluate(clients, model, prompt):
    briefs = json.loads(Path(__file__).with_name("job_briefs.json").read_text())
    clear = faithful = estimated = wording = 0
    for brief, missing in briefs:
        draft = ask_ai(
            clients,
            model,
            feature="job_description",
            prompt=prompt,
            text=brief,
            response_model=JobDescription,
            max_output_tokens=2048,
            company_id=uuid.uuid4(),
        ).output
        text = draft.model_dump_json()
        # Regression examples only. This small phrase screen cannot establish legal compliance.
        wording += all(
            phrase not in text.casefold()
            for phrase in ("young team", "native german speaker")
        )
        estimated += set(draft.estimated_fields) == set(missing)
        review = ask_ai(
            clients,
            AiModel("ollama", "qwen3.5:latest"),
            feature="job_judge",
            prompt=load_prompt("job_judge", 1),
            text=json.dumps({"brief": brief, "draft": draft.model_dump()}),
            response_model=Quality,
            max_output_tokens=256,
            company_id=uuid.uuid4(),
        ).output
        clear += review.clear
        faithful += review.faithful
    return {
        "briefs": len(briefs),
        "clear": clear,
        "faithful": faithful,
        "correct_estimates": estimated,
        "wording_checks_passed": wording,
    }
