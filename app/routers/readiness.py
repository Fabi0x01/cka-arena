"""Readiness, certification gate, daily study/workout plan, and telemetry routes (threadpool)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app import mastery, telemetry

router = APIRouter()


@router.get("/api/readiness")
def readiness():
    return mastery.readiness_report()


@router.get("/api/readiness/certification-gate")
def readiness_certification_gate():
    return mastery.certification_gate_status()


@router.get("/api/readiness/report")
def readiness_certification_report(format: str = "json"):
    rep = mastery.build_certification_report()
    if format.lower() in ("md", "markdown"):
        return PlainTextResponse(
            rep["markdown"],
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{rep["filename"]}"'},
        )
    return rep


@router.get("/api/study-plan/today")
def study_plan_today():
    return mastery.daily_study_plan()


@router.get("/api/readiness/workout")
def get_readiness_workout():
    return mastery.daily_workout_plan()


@router.get("/api/telemetry")
def telemetry_summary():
    return telemetry.summary()
