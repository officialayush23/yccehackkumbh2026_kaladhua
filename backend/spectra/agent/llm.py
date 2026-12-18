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
    if not settings.deepseek_api_key:
        raise RuntimeError("DEEPSEEK_API_KEY not set")
    return OpenAI(api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url, timeout=30)


def plan(task: str) -> dict:
    r = _client().chat.completions.create(
        model=settings.deepseek_model,
        messages=[{"role": "system", "content": PLANNER_SYSTEM}, {"role": "user", "content": task}],
        response_format={"type": "json_object"},
        temperature=0,
    )
    return json.loads(r.choices[0].message.content)


def write_report(task: str, facts: dict) -> str:
    r = _client().chat.completions.create(
        model=settings.deepseek_model,
        messages=[
            {"role": "system", "content": REPORT_SYSTEM},
            {"role": "user", "content": f"TASK: {task}\nFACTS:\n{json.dumps(facts, default=str)[:12000]}"},
        ],
        temperature=0.2,
    )
    return r.choices[0].message.content
