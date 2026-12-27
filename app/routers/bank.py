"""Question bank curation, preview, audit, and live reprobe/repair/polish routes."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import bank
from app.cluster_lease import ClusterBusyError
from app.models import ScenarioEnvelope, normalize_difficulty
from app.routers._shared import err_body, rt

router = APIRouter()


class AuditRequest(BaseModel):
    apply: bool = False


class RetireRequest(BaseModel):
    reason: str = "retired by user"
    reason_code: str = "other"


class FeedbackRequest(BaseModel):
    reason_code: str = "other"
    note: str = ""


@router.get("/api/bank/coverage")
def bank_coverage():
    return {"cells": bank.coverage(), "published": bank.count_published(), "states": bank.state_counts()}


@router.post("/api/bank/audit")
def audit_bank(body: AuditRequest | None = None):
    return bank.audit_legacy_questions(apply=bool(body.apply) if body else False)


@router.get("/api/bank/preview")
def bank_preview(
    count: int = 5,
    domains: str | None = None,
    difficulty: str | None = None,
    mode: str = "study",
    variant: str | None = None,
    archetype_id: str | None = None,
    allow_destructive: bool | None = None,
):
    domain_list = [domain for domain in (domains or "").split(",") if domain] or None
    strategy = variant if variant in ("weakness_drill", "speed_blitz", "mistake_replay") else "exam_balanced"
    is_mock = mode == "mock_exam" or variant in ("guided_mock", "blind_exam")
    effective_destructive = is_mock if allow_destructive is None else allow_destructive
    sample = bank.draw_exam_sample(
        count,
        domains=domain_list,
        difficulty=normalize_difficulty(difficulty),
        allow_destructive=effective_destructive,
        ensure_disjoint_namespaces=is_mock,
        strategy=strategy,
        archetype_id=archetype_id or None,
    )
    return {
        "allocation": sample["allocation"],
        "returned": sample["returned"],
        "fallbacks": sample["fallbacks"],
        "items": [
            {
                "title": item["title"],
                "domain": item["domain"],
                "difficulty": item["difficulty"],
                "weight": item.get("weight_pct"),
            }
            for item in sample["items"]
        ],
    }


@router.get("/api/bank/questions")
def list_bank_questions(
    state: str | None = None,
    domain: str | None = None,
    difficulty: str | None = None,
    source: str | None = None,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
):
    return bank.list_questions(
        state=state or None,
        domain=domain or None,
        difficulty=normalize_difficulty(difficulty) or None,
        source=source or None,
        query=q or None,
        limit=limit,
        offset=offset,
    )


@router.get("/api/bank/questions/{question_id}")
def get_bank_question(question_id: str):
    item = bank.get_question(question_id)
    if not item:
        return JSONResponse(err_body("not_found", "question not found"), status_code=404)
    return item


@router.get("/api/bank/questions/{question_id}/quality")
def get_bank_question_quality(question_id: str):
    item = bank.get_question(question_id)
    if not item or not item.get("envelope"):
        return JSONResponse(err_body("not_found", "question not found"), status_code=404)
    env = ScenarioEnvelope.model_validate(item["envelope"])
    return bank.evaluate_question_quality(
        env,
        reviewer_score=item.get("quality_score"),
        reviewer_report=item.get("quality_report"),
    )


@router.post("/api/bank/recalibrate-times")
def recalibrate_bank_times():
    return bank.recalibrate_bank_times()


@router.post("/api/bank/questions/{question_id}/reprobe")
async def reprobe_bank_question(question_id: str):
    m = rt()
    try:
        m.lease.ensure_for_generation()
        async with m.lease.acquire(f"reprobe:{question_id}"):
            return await m.pipeline.reprobe_question(question_id)
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    except ValueError as exc:
        return JSONResponse(err_body("not_found", str(exc)), status_code=404)


@router.post("/api/bank/questions/{question_id}/repair")
async def repair_bank_question(question_id: str):
    m = rt()
    try:
        m.lease.ensure_for_generation()
        async with m.lease.acquire(f"repair:{question_id}"):
            return await m.pipeline.repair_question(question_id)
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    except ValueError as exc:
        return JSONResponse(err_body("not_found", str(exc)), status_code=404)


@router.post("/api/bank/questions/{question_id}/polish")
async def polish_bank_question(question_id: str):
    m = rt()
    try:
        m.lease.ensure_for_generation()
        async with m.lease.acquire(f"polish:{question_id}"):
            return await m.pipeline.polish_question(question_id)
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    except ValueError as exc:
        return JSONResponse(err_body("not_found", str(exc)), status_code=404)


@router.post("/api/bank/questions/{question_id}/feedback")
def feedback_bank_question(question_id: str, body: FeedbackRequest):
    if not bank.get_question(question_id):
        return JSONResponse(err_body("not_found", "question not found"), status_code=404)
    return bank.record_feedback(question_id, body.reason_code, body.note)


@router.post("/api/bank/questions/{question_id}/retire")
def retire_bank_question(question_id: str, body: RetireRequest | None = None):
    ok = bank.retire_question(question_id, reason=(body.reason if body else "retired by user"))
    if not ok:
        return JSONResponse(err_body("not_found", "question not found"), status_code=404)
    return {"ok": True, "state": "retired"}


@router.delete("/api/bank/questions/{question_id}")
def delete_bank_question(question_id: str):
    ok, msg = bank.delete_question(question_id)
    if not ok:
        return JSONResponse(err_body("delete_failed", msg), status_code=409)
    return {"ok": True}
