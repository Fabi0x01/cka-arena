"""Study Codex, FSRS-style drills, diagnostic, and guided sandbox routes."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import study
from app.cluster_lease import ClusterBusyError
from app.routers._shared import err_body, rt

router = APIRouter()


class StudyStageRequest(BaseModel):
    stage: Literal["theory", "practice", "cheatsheet"]
    done: bool = True


class StudyQuizRequest(BaseModel):
    choice_index: int
    question_index: int = 0


class StudyDrillSubmitRequest(BaseModel):
    card_id: str
    answer: dict[str, Any]
    elapsed_ms: int = 0
    used_hint: bool = False


class StudyVerifyStepRequest(BaseModel):
    step_index: int


class StudySandboxVerifyRequest(BaseModel):
    task_index: int


class StudyDiagnosticSubmitRequest(BaseModel):
    answers: list[dict[str, Any]]


class StudyTestOutRequest(BaseModel):
    tested_out: bool = True


class StudyTrackRequest(BaseModel):
    track: Literal["pareto", "full"]


@router.get("/api/study/overview")
def get_study_overview():
    return study.get_overview()


@router.get("/api/study/topics/{topic_id}")
def get_study_topic(topic_id: str):
    topic = study.get_topic(topic_id)
    if not topic:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)
    return topic


@router.post("/api/study/topics/{topic_id}/stage")
def update_study_stage(topic_id: str, body: StudyStageRequest):
    try:
        return study.set_stage(topic_id, body.stage, body.done)
    except KeyError:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)
    except ValueError as exc:
        return JSONResponse(err_body("invalid_stage", str(exc)), status_code=422)


@router.get("/api/study/drill")
def get_study_drill(domain: str | None = None, limit: int = 10):
    return study.get_drill_deck(domain=domain, limit=limit)


@router.post("/api/study/topics/{topic_id}/quiz")
def submit_study_quiz(topic_id: str, body: StudyQuizRequest):
    try:
        return study.submit_quiz(topic_id, body.choice_index, body.question_index)
    except KeyError:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)
    except ValueError as exc:
        return JSONResponse(err_body("invalid_choice", str(exc)), status_code=422)


@router.get("/api/study/topics/{topic_id}/drills")
def get_study_topic_drills(topic_id: str):
    res = study.drills.get_topic_drills(topic_id)
    if not res:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)
    return res


@router.post("/api/study/drills/submit")
def submit_study_drill(body: StudyDrillSubmitRequest):
    try:
        return study.drills.submit_drill_answer(
            body.card_id,
            body.answer,
            elapsed_ms=body.elapsed_ms,
            used_hint=body.used_hint,
        )
    except KeyError:
        return JSONResponse(err_body("not_found", f"drill card {body.card_id} not found"), status_code=404)
    except ValueError as exc:
        return JSONResponse(err_body("invalid_answer", str(exc)), status_code=422)


@router.get("/api/study/drills/fsrs")
def get_study_fsrs_drills(domain: str | None = None, limit: int = 10, mode: str = "mixed"):
    return study.drills.get_fsrs_drill_deck(domain=domain, limit=limit, mode=mode)


@router.post("/api/study/topics/{topic_id}/verify-step")
async def verify_study_practice_step(topic_id: str, body: StudyVerifyStepRequest):
    try:
        return await asyncio.to_thread(study.verify_practice_step, topic_id, body.step_index)
    except KeyError:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)
    except ValueError as exc:
        return JSONResponse(err_body("invalid_step", str(exc)), status_code=422)


@router.post("/api/study/topics/{topic_id}/sandbox/start")
async def start_study_sandbox(topic_id: str):
    m = rt()
    try:
        m.lease.ensure_for_sandbox()
        async with m.lease.acquire(f"sandbox:{topic_id}"):
            return await asyncio.to_thread(study.sandbox.start_sandbox, topic_id)
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    except KeyError:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)


@router.post("/api/study/topics/{topic_id}/sandbox/verify")
async def verify_study_sandbox(topic_id: str, body: StudySandboxVerifyRequest):
    def _run():
        result = study.sandbox.verify_sandbox_task(topic_id, body.task_index)
        if result.get("ok"):
            result["overview"] = study.get_overview()
            result["topic"] = study.get_topic(topic_id)
        return result

    try:
        return await asyncio.to_thread(_run)
    except KeyError:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)
    except ValueError as exc:
        return JSONResponse(err_body("invalid_task", str(exc)), status_code=400)


@router.post("/api/study/topics/{topic_id}/sandbox/cleanup")
async def cleanup_study_sandbox(topic_id: str):
    m = rt()
    try:
        m.lease.ensure_for_sandbox()
        async with m.lease.acquire(f"sandbox-cleanup:{topic_id}"):
            return await asyncio.to_thread(study.sandbox.cleanup_sandbox, topic_id)
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    except KeyError:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)


@router.get("/api/study/diagnostic")
def get_study_diagnostic():
    return study.drills.get_placement_diagnostic()


@router.post("/api/study/diagnostic/submit")
def submit_study_diagnostic(body: StudyDiagnosticSubmitRequest):
    return study.drills.submit_placement_diagnostic(body.answers)


@router.post("/api/study/topics/{topic_id}/test-out")
def post_study_test_out(topic_id: str, body: StudyTestOutRequest):
    try:
        return study.test_out_topic(topic_id, body.tested_out)
    except KeyError:
        return JSONResponse(err_body("not_found", f"study topic {topic_id} not found"), status_code=404)


@router.put("/api/study/track")
def update_study_track(body: StudyTrackRequest):
    try:
        return study.set_study_track(body.track)
    except ValueError as exc:
        return JSONResponse(err_body("invalid_track", str(exc)), status_code=422)
