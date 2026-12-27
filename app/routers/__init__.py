"""Modular FastAPI routers mounted by app.main."""

from app.routers import bank, cluster, generation, readiness, sessions, settings, study, terminal

ALL_ROUTERS = (
    cluster.router,
    generation.router,
    readiness.router,
    bank.router,
    study.router,
    sessions.router,
    terminal.router,
    settings.router,
)

__all__ = ["ALL_ROUTERS"]
