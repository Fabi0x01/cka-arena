"""Practice and mock exam session routes."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import net_topology
from app.cluster_lease import ClusterBusyError
from app.models import normalize_difficulty
from app.routers._shared import err_body, rt
from app.routers.bank import RetireRequest
from app.sessions import SessionError

router = APIRouter()


class PracticeRequest(BaseModel):
    count: int = 3
    domains: list[str] | None = None
    difficulty: str | None = None
    mode: str = "study"
    variant: str | None = None
    archetype_id: str | None = None
    allow_destructive: bool | None = None
    strict_psi: bool = False


class ItemStateRequest(BaseModel):
    notes_text: str | None = None
    checked_tasks: list[int] | None = None


class HintRequest(BaseModel):
    level: int = 1


class FinishRequest(BaseModel):
    reset: str = "fast"


@router.get("/api/sessions/active")
async def active_session():
    m = rt()
    session_id = await asyncio.to_thread(m.sessions.active_session_id)
    if not session_id:
        return {"active": None}
    return {"active": await m.sessions.get(session_id)}


@router.get("/api/sessions/history")
def sessions_history(limit: int = 20):
    return {"sessions": rt().sessions.history(limit=limit)}


@router.get("/api/sessions/{session_id}/review")
def session_review(session_id: str):
    try:
        return rt().sessions.review(session_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/prev")
async def session_prev(session_id: str):
    try:
        return await rt().sessions.prev(session_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/practice", status_code=201)
async def practice(body: PracticeRequest):
    m = rt()
    try:
        m.lease.ensure_for_practice()
        async with m.lease.acquire("practice"):
            return await m.sessions.create(
                body.count,
                domains=body.domains,
                difficulty=normalize_difficulty(body.difficulty),
                mode=body.mode,
                variant=body.variant,
                archetype_id=body.archetype_id,
                allow_destructive=body.allow_destructive,
                strict_psi=body.strict_psi,
            )
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.get("/api/sessions/{session_id}")
async def get_session(session_id: str):
    try:
        return await rt().sessions.get(session_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.put("/api/sessions/{session_id}/items/{item_id}/state")
def update_session_item_state(session_id: str, item_id: str, body: ItemStateRequest):
    try:
        return rt().sessions.update_item_state(
            session_id,
            item_id,
            notes_text=body.notes_text,
            checked_tasks=body.checked_tasks,
        )
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/hint")
async def session_hint(session_id: str, body: HintRequest | None = None):
    try:
        return await rt().sessions.get_hint_async(session_id, level=(body.level if body else 1))
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.get("/api/sessions/{session_id}/context-guard")
async def session_context_guard(session_id: str):
    try:
        return await rt().sessions.check_context_guard(session_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.get("/api/sessions/{session_id}/topology")
async def session_topology(session_id: str):
    m = rt()

    def _load_namespaces() -> tuple[dict | None, list[str]]:
        session = m.sessions._session_row(session_id)
        if session["mode"] == "mock_exam" and session["status"] == "active":
            return (
                err_body(
                    "study_mode_only",
                    "Live Network Topology Visualizer is available in Study Mode only.",
                ),
                [],
            )
        active = m.sessions._active_item(session_id)
        if not active:
            return err_body("no_active_item", "no active question in this session"), []
        env = m.sessions._envelope(active["bank_question_id"])
        return None, list(env.setup.namespaces)

    try:
        error, namespaces = await asyncio.to_thread(_load_namespaces)
        if error:
            return JSONResponse(error, status_code=409)
        return await net_topology.collect_topology(namespaces)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.get("/api/sessions/{session_id}/postmortem/{item_id}")
def session_postmortem(session_id: str, item_id: str):
    try:
        return rt().sessions.get_postmortem(session_id, item_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/check")
async def session_check(session_id: str):
    try:
        return await rt().sessions.check(session_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/next")
async def session_next(session_id: str):
    try:
        return await rt().sessions.next(session_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/skip")
async def session_skip(session_id: str):
    try:
        return await rt().sessions.skip(session_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/retire")
async def session_retire_active(session_id: str, body: RetireRequest | None = None):
    try:
        return await rt().sessions.retire_active(
            session_id,
            reason=(body.reason if body else "reported by user"),
            reason_code=(body.reason_code if body else "other"),
        )
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/flag/{item_id}")
async def session_toggle_flag(session_id: str, item_id: str):
    try:
        return await rt().sessions.toggle_flag(session_id, item_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/select/{item_id}")
async def session_select_item(session_id: str, item_id: str):
    try:
        return await rt().sessions.select_item(session_id, item_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/reset")
async def session_reset(session_id: str):
    try:
        return await rt().sessions.reset(session_id)
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)


@router.post("/api/sessions/{session_id}/finish")
async def session_finish(session_id: str, body: FinishRequest | None = None):
    try:
        return await rt().sessions.finish(session_id, reset=(body.reset if body else "fast"))
    except SessionError as exc:
        return JSONResponse(err_body(exc.code, exc.message), status_code=exc.status)
