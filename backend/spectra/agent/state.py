from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, Field

Mission = Literal["agriculture", "water", "methane"]
ALLOWED_TOOLS = {
    "discover_scenes",
    "check_scene_quality",
    "run_agriculture",
    "run_water",
    "run_methane",
    "methane_records",
    "check_confounders",
    "compare_dates",
    "build_evidence",
}


class Plan(BaseModel):
    missions: list[Mission] = Field(min_length=1)
    bbox: list[float] = Field(min_length=4, max_length=4, description="lon0, lat0, lon1, lat1")
    date_start: str
    date_end: str
    district: str | None = None
    steps: list[str]
    outputs: list[str] = ["priority_zones", "evidence", "report"]


class Step(TypedDict):
    node: str
    status: str
    detail: Any
    ms: float


class AgentState(TypedDict, total=False):
    investigation_id: str
    task: str
    plan: dict
    plan_errors: list[str]
    approved: bool
    scenes: list[dict]
    results: Annotated[list[dict], operator.add]
    confounders: dict
    temporal: dict
    evidence: dict
    report: dict
    log: Annotated[list[Step], operator.add]
    error: str
