"""User preferences and LLM provider configuration routes."""

from __future__ import annotations

import json
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import db
from app.llm_client import list_models, merge_for_test, public_config, save_config, test_config
from app.routers._shared import err_body, rt

router = APIRouter()


class PreferencesRequest(BaseModel):
    exam_target_date: str | None = None
    strict_psi_default: bool | None = None
    allow_destructive_practice: bool | None = None


class LlmConfigRequest(BaseModel):
    provider: str | None = None
    protocol: str | None = None
    base_url: str | None = None
    auth_mode: str | None = None
    api_key: str | None = None
    model: str | None = None
    model_flash: str | None = None
    timeout_s: float | None = None
    thinking: str | None = None
    reasoning_effort: str | None = None
    clear_key: bool = False


def _read_preferences() -> dict:
    with db.connect() as conn:
        rows = conn.execute("SELECT key, value_json FROM user_settings").fetchall()
    prefs: dict = {
        "exam_target_date": None,
        "strict_psi_default": False,
        "allow_destructive_practice": False,
    }
    for r in rows:
        try:
            prefs[r["key"]] = json.loads(r["value_json"])
        except (ValueError, TypeError):
            prefs[r["key"]] = r["value_json"]
    return prefs


@router.get("/api/settings/preferences")
def get_preferences():
    return _read_preferences()


@router.put("/api/settings/preferences")
def update_preferences(body: PreferencesRequest):
    now = time.time()
    updates: dict = {}
    if body.exam_target_date is not None:
        updates["exam_target_date"] = body.exam_target_date.strip() or None
    if body.strict_psi_default is not None:
        updates["strict_psi_default"] = bool(body.strict_psi_default)
    if body.allow_destructive_practice is not None:
        updates["allow_destructive_practice"] = bool(body.allow_destructive_practice)
    with db.connect() as conn:
        for k, v in updates.items():
            conn.execute(
                "INSERT INTO user_settings (key, value_json, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                (k, json.dumps(v), now),
            )
    return _read_preferences()


@router.get("/api/llm/status")
def llm_status():
    client = rt().pipeline.client
    cfg = client.cfg
    return {
        "provider": cfg["provider"],
        "model": cfg["model"],
        "model_flash": cfg["model_flash"],
        "thinking": cfg.get("thinking", "on"),
        "has_key": bool(cfg.get("api_key")) or cfg.get("auth_mode") == "none",
        "source": cfg.get("_source", "unconfigured"),
        "chain": [{"id": prov.id, "model": prov.model} for prov in client.chain],
    }


@router.get("/api/llm/config")
def get_llm_config():
    return public_config()


@router.put("/api/llm/config")
def put_llm_config(body: LlmConfigRequest):
    try:
        public = save_config(body.model_dump(exclude_none=True))
    except ValueError as exc:
        return JSONResponse(err_body("invalid_llm_config", str(exc)), status_code=400)
    rt().pipeline.client.reload_config()
    return public


@router.post("/api/llm/test")
async def llm_test(body: LlmConfigRequest | None = None):
    cfg = merge_for_test(body.model_dump(exclude_none=True) if body else None)
    try:
        return await test_config(cfg)
    except Exception as exc:
        return JSONResponse(
            err_body("llm_error", "provider call failed", str(exc)[:300]),
            status_code=502,
        )


@router.post("/api/llm/models")
async def llm_models(body: LlmConfigRequest | None = None):
    cfg = merge_for_test(body.model_dump(exclude_none=True) if body else None)
    try:
        return await list_models(cfg)
    except ValueError as exc:
        return JSONResponse(err_body("invalid_llm_config", str(exc)), status_code=400)
    except Exception as exc:
        return JSONResponse(
            err_body("llm_models_error", "failed to fetch model catalog", str(exc)[:300]),
            status_code=502,
        )
