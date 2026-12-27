"""Scenario generation pipeline routes."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.cluster_lease import ClusterBusyError
from app.models import DIFFICULTIES, DOMAINS, normalize_difficulty
from app.pipeline import GenerateRequest, JobActiveError as GenerationJobActiveError
from app.routers._shared import err_body, rt

router = APIRouter()


@router.post("/api/generate", status_code=202)
async def generate(body: GenerateRequest):
    m = rt()
    if not body.domains or any(domain not in DOMAINS for domain in body.domains):
        return JSONResponse(err_body("invalid_domains", "one or more domains are invalid"), status_code=422)
    body_difficulty = normalize_difficulty(body.difficulty)
    if body_difficulty not in DIFFICULTIES:
        return JSONResponse(err_body("invalid_difficulty", "invalid difficulty"), status_code=422)
    body.difficulty = body_difficulty
    try:
        m.lease.ensure_for_generation()
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    status = await m.power.status()
    if status["state"] != "ready":
        return JSONResponse(
            err_body("cluster_not_ready", f"cluster state is '{status['state']}'", "start the cluster first"),
            status_code=409,
        )
    try:
        job_id = await m.pipeline.start(body)
    except GenerationJobActiveError as exc:
        return JSONResponse(
            err_body("generation_active", f"a generation job is already running ({exc})"), status_code=409
        )
    return JSONResponse(
        {"job_id": job_id, "generation_request_id": m.pipeline.active_request_id}, status_code=202
    )


@router.post("/api/generate/cancel")
async def cancel_generation():
    cancelled = await rt().pipeline.cancel()
    return {"cancelled": cancelled}


@router.post("/api/generate/fill-gaps", status_code=202)
async def generate_fill_gaps(max_count: int = 5):
    m = rt()
    try:
        m.lease.ensure_for_generation()
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    status = await m.power.status()
    if status["state"] != "ready":
        return JSONResponse(
            err_body("cluster_not_ready", f"cluster state is '{status['state']}'", "start the cluster first"),
            status_code=409,
        )
    try:
        info = await m.pipeline.start_fill_gaps(max_count=max(1, min(10, max_count)))
    except GenerationJobActiveError as exc:
        return JSONResponse(
            err_body("generation_active", f"a generation job is already running ({exc})"), status_code=409
        )
    return JSONResponse(info, status_code=202)


@router.post("/api/generate/fill-archetypes", status_code=202)
async def generate_fill_archetypes(max_count: int = 8):
    m = rt()
    try:
        m.lease.ensure_for_generation()
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    status = await m.power.status()
    if status["state"] != "ready":
        return JSONResponse(
            err_body("cluster_not_ready", f"cluster state is '{status['state']}'", "start the cluster first"),
            status_code=409,
        )
    try:
        info = await m.pipeline.start_fill_archetypes(max_count=max(1, min(15, max_count)))
    except GenerationJobActiveError as exc:
        return JSONResponse(
            err_body("generation_active", f"a generation job is already running ({exc})"), status_code=409
        )
    return JSONResponse(info, status_code=202)


@router.post("/api/generate/archetype/{archetype_id}", status_code=202)
async def generate_for_archetype(archetype_id: str, difficulty: str | None = None):
    m = rt()
    try:
        m.lease.ensure_for_generation()
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    status = await m.power.status()
    if status["state"] != "ready":
        return JSONResponse(
            err_body("cluster_not_ready", f"cluster state is '{status['state']}'", "start the cluster first"),
            status_code=409,
        )
    try:
        job_id = await m.pipeline.start_for_archetype(
            archetype_id, difficulty=normalize_difficulty(difficulty)
        )
    except ValueError as exc:
        return JSONResponse(err_body("not_found", str(exc)), status_code=404)
    except GenerationJobActiveError as exc:
        return JSONResponse(
            err_body("generation_active", f"a generation job is already running ({exc})"), status_code=409
        )
    return JSONResponse(
        {"job_id": job_id, "generation_request_id": m.pipeline.active_request_id}, status_code=202
    )


@router.get("/api/generate/status")
def generation_status():
    return {"job": rt().pipeline.snapshot()}
