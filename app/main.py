"""CKA Arena — FastAPI shell, middleware, lifespan, and singleton runtime registry."""

from __future__ import annotations

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import bank, config, db, setup_wire, ssh_runner
from app.cluster_lease import ClusterLease
from app.doctor import ClusterDoctor
from app.events import EventBroker
from app.llm_client import LLMClient
from app.pipeline import GenerationPipeline
from app.power import ClusterPowerManager
from app.routers import ALL_ROUTERS
from app.routers._shared import err_body
from app.scenario_engine import ScenarioEngine
from app.sessions import SessionService
from app.teardown import Teardown
from app.terminal import TerminalRegistry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("cka-arena")

broker = EventBroker()
doctor = ClusterDoctor()
power = ClusterPowerManager(broker, doctor)
scenario_engine = ScenarioEngine()
pipeline = GenerationPipeline(LLMClient(), broker, scenario_engine, doctor)
terminals = TerminalRegistry()
sessions = SessionService(scenario_engine, doctor, terminals=terminals)
reset_teardown = Teardown(scenario_engine, doctor)
lease = ClusterLease(power=power, pipeline=pipeline, sessions=sessions)

STATIC_DIR = config.BASE_DIR / "static"
ALLOWED_ORIGINS = {f"http://127.0.0.1:{config.PORT}", f"http://localhost:{config.PORT}"}
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    lease.app_state = app_instance.state
    config.ensure_dirs()
    ssh_runner.ensure_exam_contexts()
    db.init_db()
    backfill = bank.backfill_archetypes()
    if backfill.get("questions_updated") or backfill.get("mastery_seeded"):
        logger.info("archetype backfill: %s", backfill)
    aborted = pipeline.recover_interrupted_jobs()
    if aborted:
        logger.info("marked %d interrupted generation_requests as aborted", aborted)
    stale = terminals.sweep_scratch()
    if stale:
        logger.info("swept %d stale terminal workdir(s)", len(stale))
    status = await power.detect()
    logger.info("cluster state on launch: %s", status["state"])
    if config.AUTO_START_ON_LAUNCH and status["state"] == "off":
        logger.info("auto_start_on_launch: starting cluster")
        await power.start_action("start")

    async def prune_terminals() -> None:
        while True:
            await asyncio.sleep(60)
            terminals.prune_idle()

    prune_task = asyncio.create_task(prune_terminals())
    try:
        yield
    finally:
        prune_task.cancel()
        terminals.close_all()
        await pipeline.client.aclose()


app = FastAPI(title="CKA Arena", version="0.2.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(err_body("http_error", str(exc.detail)), status_code=exc.status_code)


@app.exception_handler(Exception)
async def generic_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error")
    return JSONResponse(err_body("internal_error", "internal server error", str(exc)[:300]), status_code=500)


def _extract_host_only(host_header: str) -> str:
    raw = (host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end != -1 else raw
    if raw.count(":") == 1:
        return raw.rsplit(":", 1)[0]
    return raw


def _allowed_request_origins(request: Request) -> set[str]:
    origins = {
        f"http://127.0.0.1:{config.PORT}",
        f"http://localhost:{config.PORT}",
        "http://127.0.0.1",
        "http://localhost",
    }
    if request.url.port:
        origins.add(f"http://127.0.0.1:{request.url.port}")
        origins.add(f"http://localhost:{request.url.port}")
    if getattr(request.client, "host", "") == "testclient":
        origins.add("http://testserver")
    return origins


@app.middleware("http")
async def host_and_csrf_guard(request: Request, call_next):
    if not config.ALLOW_REMOTE:
        host_only = _extract_host_only(request.headers.get("host", ""))
        is_testclient = getattr(request.client, "host", "") == "testclient"
        if host_only not in _LOOPBACK_HOSTS and not (host_only == "testserver" and is_testclient):
            return JSONResponse(
                err_body("forbidden_host", "untrusted Host header"),
                status_code=403,
            )
        if request.url.path.startswith("/api") and request.method in _MUTATING_METHODS:
            allowed_origins = _allowed_request_origins(request)
            origin = request.headers.get("origin")
            sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
            referer = request.headers.get("referer")
            if origin is not None and origin.strip().rstrip("/") not in allowed_origins:
                return JSONResponse(
                    err_body("forbidden_origin", "cross-origin request blocked"),
                    status_code=403,
                )
            if sec_fetch_site and sec_fetch_site not in ("same-origin", "none"):
                return JSONResponse(
                    err_body("forbidden_origin", "cross-site request blocked"),
                    status_code=403,
                )
            if origin is None and referer:
                parsed = urlparse(referer)
                ref_origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
                if ref_origin not in allowed_origins:
                    return JSONResponse(
                        err_body("forbidden_origin", "cross-origin referer blocked"),
                        status_code=403,
                    )
    return await call_next(request)


@app.middleware("http")
async def optional_token_auth(request: Request, call_next):
    if config.API_TOKEN and request.url.path.startswith("/api"):
        auth_header = request.headers.get("authorization", "")
        expected = f"Bearer {config.API_TOKEN}"
        query_tok = request.query_params.get("token", "")
        header_ok = hmac.compare_digest(auth_header, expected)
        query_ok = request.url.path == "/api/events" and hmac.compare_digest(query_tok, config.API_TOKEN)
        if not (header_ok or query_ok):
            return JSONResponse(err_body("unauthorized", "invalid or missing token"), status_code=401)
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith(("/static/css/", "/static/js/")):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/", include_in_schema=False)
async def root():
    return FileResponse(STATIC_DIR / "index.html")


for _router in ALL_ROUTERS:
    app.include_router(_router)


def main() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, log_level="info")


if __name__ == "__main__":
    main()
