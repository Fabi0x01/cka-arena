"""Global pytest fixtures — isolate persistent state from real user data."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app import config, db, provider


@pytest.fixture(autouse=True)
def _isolate_persistent_state(tmp_path, monkeypatch):
    """Prevent any test from accidentally mutating user state or hitting live clusters."""
    cka_dir = tmp_path / ".cka-arena"
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "LLM_CONFIG_PATH", tmp_path / "llm_config.json")
    monkeypatch.setattr(config, "CKA_DIR", cka_dir)
    monkeypatch.setattr(config, "KUBECONFIG_PATH", cka_dir / "kubeconfig")
    monkeypatch.setattr(config, "AUTO_START_ON_LAUNCH", False)
    db._WAL_INITIALIZED.clear()

    if hasattr(provider, "_cached"):
        monkeypatch.setattr(provider, "_cached", None)
    elif hasattr(provider, "reset"):
        provider.reset()

    try:
        from app import terminal

        if hasattr(terminal, "SCRATCH_ROOT"):
            monkeypatch.setattr(terminal, "SCRATCH_ROOT", cka_dir / "scratch")
    except Exception:
        pass

    try:
        from app import main as app_main

        monkeypatch.setattr(
            app_main.power,
            "detect",
            AsyncMock(return_value={"state": "off", "vms": []}),
        )
        monkeypatch.setattr(app_main.terminals, "sweep_scratch", lambda: [])
    except Exception:
        pass
