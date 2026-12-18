"""DeepSeek client (OpenAI-compatible). Used only by planner and report writer.

DeepSeek's API is stateless, so every call carries the context it needs. We
send compact numeric summaries, never cubes.
"""
from __future__ import annotations

import json

from openai import OpenAI

from ..config import settings

PLANNER_SYSTEM = """You turn an Earth-observation request into a JSON plan.
Return ONLY JSON with keys: missions (subset of ["agriculture","water","methane"]),
bbox [lon0,lat0,lon1,lat1] in WGS84 (India), date_start, date_end (YYYY-MM-DD),
district (string or null), steps (ordered subset of: discover_scenes,
check_scene_quality, run_agriculture, run_water, run_methane, check_confounders,
compare_dates, build_evidence). Do not invent data or results."""

REPORT_SYSTEM = """You write a district action brief from computed facts.
Use ONLY numbers present in FACTS; never add new figures. Say "satellite-indicated"
and "potential", never "confirmed". Include: summary, priority zones, evidence,
confounders ruled out, uncertainty/limitations, recommended field verification.
Markdown, under 350 words."""


def _client() -> OpenAI:
    """DeepSeek behind a Modal endpoint (proxy-auth headers) or any OpenAI-compatible URL."""
    if not settings.llm_base_url:
        raise RuntimeError("LLM_BASE_URL not set (Modal endpoint for the DeepSeek deployment)")
    # Modal proxy auth: "Authorization: Bearer <wk-id>.<ws-secret>"
    key = settings.llm_api_key or (f"{settings.modal_key}.{settings.modal_secret}" if settings.modal_key else "none")
    headers = {"Modal-Routing-Affinity-Key": settings.modal_affinity_key} if settings.modal_affinity_key else {}
    return OpenAI(api_key=key, base_url=settings.llm_base_url, default_headers=headers, timeout=180, max_retries=1)


PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "missions": {"type": "array", "items": {"type": "string", "enum": ["agriculture", "water", "methane"]}},
        "bbox": {"type": "array", "items": {"type": "number"}},
        "date_start": {"type": "string"},
        "date_end": {"type": "string"},
        "district": {"type": ["string", "null"]},
        "steps": {"type": "array", "items": {"type": "string", "enum": [
            "discover_scenes", "check_scene_quality", "run_agriculture", "run_water", "run_methane",
            "check_confounders", "compare_dates", "build_evidence"]}},
    },
    "required": ["missions", "bbox", "date_start", "date_end", "district", "steps"],
    "additionalProperties": False,
}


def plan(task: str) -> dict:
    import datetime as dt

    today = dt.date.today().isoformat()
    r = _client().chat.completions.create(
        model=settings.llm_model,
        messages=[
            {"role": "system", "content": PLANNER_SYSTEM + f" Today is {today}. Nagpur city is roughly bbox [79.0, 21.05, 79.12, 21.17]."},
            {"role": "user", "content": task},
        ],
        temperature=0,
        max_tokens=settings.llm_max_tokens,
        response_format={"type": "json_schema", "json_schema": {"name": "plan", "strict": True, "schema": PLAN_SCHEMA}},
        extra_body={"reasoning_effort": settings.llm_effort_plan},
    )
    return _json(r.choices[0].message.content)


def _json(text: str) -> dict:
    """Self-hosted DeepSeek may wrap JSON in prose or <think> blocks; take the last JSON object."""
    import re

    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    starts = [m.start() for m in re.finditer(r"\{", text)]
    for st in starts:
        try:
            return json.loads(text[st : text.rindex("}") + 1])
        except (json.JSONDecodeError, ValueError):
            continue
    raise ValueError("planner returned no JSON")


def write_report(task: str, facts: dict) -> str:
    msgs = [
        {"role": "system", "content": REPORT_SYSTEM},
        {"role": "user", "content": f"TASK: {task}\nFACTS:\n{json.dumps(facts, default=str)[:settings.llm_facts_chars]}"},
    ]
    # Reasoning tokens count against max_tokens, so a long facts pack could cut
    # the visible brief off mid-sentence. Give room, and if it still stops on the
    # limit, retry with less reasoning.
    text = ""
    for effort, cap in ((settings.llm_effort_report, settings.llm_max_tokens), ("low", settings.llm_max_tokens)):
        r = _client().chat.completions.create(
            model=settings.llm_model, messages=msgs, temperature=0.2,
            max_tokens=cap, extra_body={"reasoning_effort": effort},
        )
        c = r.choices[0]
        text = c.message.content or ""
        if c.finish_reason != "length" and text.strip():
            return text
    return text + "\n\n_(The brief hit the length limit and may be incomplete. The computed facts above are complete.)_"
