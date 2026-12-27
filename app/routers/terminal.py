"""Terminal PTY tab REST and WebSocket routes."""

from __future__ import annotations

import asyncio
import hmac

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import config, db
from app.routers._shared import err_body, rt
from app.terminal import TerminalError

router = APIRouter()


class TerminalTabRequest(BaseModel):
    preset: str = "host"
    node: str | None = None
    strict_psi: bool | None = None


@router.post("/api/terminal/tabs", status_code=201)
async def create_terminal_tab(body: TerminalTabRequest):
    m = rt()
    strict = body.strict_psi
    if strict is None:
        def _resolve_strict() -> bool | None:
            sid = m.sessions.active_session_id()
            if not sid:
                return None
            with db.connect() as conn:
                row = conn.execute(
                    "SELECT strict_psi, variant FROM sessions WHERE id = ?", (sid,)
                ).fetchone()
            if not row:
                return None
            return bool(row["strict_psi"]) or row["variant"] == "blind_exam"

        strict = await asyncio.to_thread(_resolve_strict)
    try:
        session = m.terminals.create(body.preset, body.node, strict_psi=bool(strict))
    except TerminalError as exc:
        return JSONResponse(err_body("terminal_error", str(exc)), status_code=409)
    return session.info()


@router.get("/api/terminal/tabs")
def list_terminal_tabs():
    return {"tabs": rt().terminals.list()}


@router.delete("/api/terminal/tabs/{tab_id}")
def close_terminal_tab(tab_id: str):
    if not rt().terminals.close(tab_id):
        return JSONResponse(err_body("tab_missing", "tab not found"), status_code=404)
    return {"ok": True}


@router.websocket("/ws/terminal/{tab_id}")
async def terminal_ws(websocket: WebSocket, tab_id: str):
    m = rt()
    origin = websocket.headers.get("origin")
    if (not origin or origin not in m.ALLOWED_ORIGINS) and not config.ALLOW_REMOTE:
        await websocket.close(code=4403)
        return
    if config.API_TOKEN:
        auth_header = websocket.headers.get("authorization", "")
        query_tok = websocket.query_params.get("token", "")
        expected = f"Bearer {config.API_TOKEN}"
        if not (hmac.compare_digest(auth_header, expected) or hmac.compare_digest(query_tok, config.API_TOKEN)):
            await websocket.close(code=4401)
            return
    session = m.terminals.get(tab_id)
    if not session or session.exit_status is not None:
        await websocket.close(code=4404)
        return
    await websocket.accept()
    if session._subscribers:
        await websocket.close(code=4409)
        return
    queue = session.subscribe()
    try:
        if not session.spawned:
            session.spawn()
        await websocket.send_json({"type": "replay", "data": session.replay()})

        async def sender() -> None:
            try:
                while True:
                    message = await queue.get()
                    await websocket.send_json(message)
                    if message.get("type") == "exit":
                        return
            except (WebSocketDisconnect, asyncio.CancelledError):
                return

        async def receiver() -> None:
            try:
                while True:
                    payload = await websocket.receive_json()
                    if payload.get("type") == "input":
                        session.write(str(payload.get("data", "")))
                    elif payload.get("type") == "resize":
                        session.resize(int(payload.get("cols", 120)), int(payload.get("rows", 30)))
            except (WebSocketDisconnect, asyncio.CancelledError):
                return

        sender_task = asyncio.create_task(sender())
        receiver_task = asyncio.create_task(receiver())
        _, pending = await asyncio.wait(
            {sender_task, receiver_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    except WebSocketDisconnect:
        pass
    finally:
        session.unsubscribe(queue)
