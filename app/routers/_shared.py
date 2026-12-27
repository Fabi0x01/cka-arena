"""Shared router helpers — dynamic runtime lookup keeps monkeypatching on app.main working."""

from __future__ import annotations

import sys
from typing import Any


def err_body(code: str, message: str, detail: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if detail:
        body["error"]["detail"] = detail
    return body


def rt() -> Any:
    """Return the app.main module so tests monkeypatching app.main.* take effect in routers."""
    return sys.modules["app.main"]
