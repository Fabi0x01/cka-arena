"""Structural tests verifying modular FastAPI routers and threadpool SQLite routes."""

from __future__ import annotations

import inspect
from pathlib import Path

from fastapi.routing import APIRoute

from app import main
from app.routers import ALL_ROUTERS


def _iter_api_routes(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from _iter_api_routes(route.original_router.routes)
        elif hasattr(route, "routes"):
            yield from _iter_api_routes(route.routes)


def test_main_module_is_slim_and_mounts_all_routers() -> None:
    main_path = Path(main.__file__)
    lines = main_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) < 260, f"expected slim app/main.py (<260 lines), got {len(lines)}"
    assert len(ALL_ROUTERS) == 8

    api_routes = [r for r in _iter_api_routes(main.app.routes) if r.path.startswith("/api/")]
    assert len(api_routes) >= 80, f"expected >=80 API routes, got {len(api_routes)}"


def test_pure_db_routes_run_in_threadpool() -> None:
    expected_sync = {
        "/api/health",
        "/api/backup/status",
        "/api/backup/create",
        "/api/generate/status",
        "/api/readiness",
        "/api/readiness/certification-gate",
        "/api/readiness/report",
        "/api/readiness/workout",
        "/api/study-plan/today",
        "/api/telemetry",
        "/api/bank/coverage",
        "/api/bank/audit",
        "/api/bank/preview",
        "/api/bank/questions",
        "/api/bank/questions/{question_id}",
        "/api/bank/questions/{question_id}/quality",
        "/api/bank/recalibrate-times",
        "/api/study/overview",
        "/api/study/topics/{topic_id}",
        "/api/study/topics/{topic_id}/stage",
        "/api/study/drill",
        "/api/study/topics/{topic_id}/quiz",
        "/api/study/topics/{topic_id}/drills",
        "/api/study/drills/submit",
        "/api/study/drills/fsrs",
        "/api/study/diagnostic",
        "/api/study/diagnostic/submit",
        "/api/study/topics/{topic_id}/test-out",
        "/api/study/track",
        "/api/sessions/history",
        "/api/sessions/{session_id}/review",
        "/api/sessions/{session_id}/items/{item_id}/state",
        "/api/sessions/{session_id}/postmortem/{item_id}",
        "/api/terminal/tabs",
        "/api/terminal/tabs/{tab_id}",
        "/api/settings/preferences",
        "/api/llm/status",
        "/api/llm/config",
    }
    by_path: dict[str, list[APIRoute]] = {}
    for route in _iter_api_routes(main.app.routes):
        by_path.setdefault(route.path, []).append(route)

    for path in sorted(expected_sync):
        routes = by_path.get(path)
        assert routes, f"missing route: {path}"
        for route in routes:
            if path == "/api/terminal/tabs" and "POST" in route.methods:
                continue
            assert not inspect.iscoroutinefunction(route.endpoint), (
                f"expected sync (threadpool) endpoint for {sorted(route.methods)} {path}"
            )
