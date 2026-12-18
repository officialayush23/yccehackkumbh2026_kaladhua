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
    headers = {}
    if settings.modal_key and settings.modal_secret:
        headers = {"Modal-Key": settings.modal_key, "Modal-Secret": settings.modal_secret}
    return OpenAI(
        api_key=settings.llm_api_key or "modal",
        base_url=settings.llm_base_url,
        default_headers=headers,
        timeout=60,
    )


def plan(task: str) -> dict:
    r = _client().chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "system", "content": PLANNER_SYSTEM}, {"role": "user", "content": task}],
        temperature=0,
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
    r = _client().chat.completions.create(
        model=settings.llm_model,
        messages=[
            {"role": "system", "content": REPORT_SYSTEM},
            {"role": "user", "content": f"TASK: {task}\nFACTS:\n{json.dumps(facts, default=str)[:12000]}"},
        ],
        temperature=0.2,
    )
    return r.choices[0].message.content
