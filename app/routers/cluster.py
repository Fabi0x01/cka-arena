"""Cluster health, power, SSH wiring, addons, backup, reset, and SSE events routes."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app import addons as addons_mod, backup as backup_mod, config, provider, ssh_runner
from app.cluster_lease import ClusterBusyError
from app.events import sse_format
from app.models import HealthResponse, PowerRequest, PowerStatus, SetupSshRequest, SetupSshResponse
from app.power import JobActiveError
from app.routers._shared import err_body, rt

router = APIRouter()


@router.get("/api/health", include_in_schema=False)
def health_probe():
    from app import curriculum as _curriculum, llm_client as _llm
    from app import pipeline as _pipeline, planner as _planner
    from app import scenario_engine as _engine, validator as _validator

    try:
        newest = max(
            Path(module.__file__).stat().st_mtime
            for module in (_pipeline, _engine, _validator, _llm, _curriculum, _planner)
        )
        build = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(newest))
    except OSError:
        build = "unknown"
    return {"ok": True, "app": "cka-arena", "version": rt().app.version, "build": build}


@router.get("/api/cluster/power", response_model=PowerStatus)
async def get_power() -> PowerStatus:
    return PowerStatus(**await rt().power.status())


@router.post("/api/cluster/power", status_code=202)
async def post_power(body: PowerRequest):
    m = rt()
    try:
        m.lease.ensure_for_power(body.action.value)
        job_id = await m.power.start_action(body.action.value)
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    except JobActiveError as exc:
        return JSONResponse(
            err_body("job_active", f"another job is already running ({exc})"), status_code=409
        )
    return JSONResponse({"job_id": job_id, "action": body.action.value}, status_code=202)


@router.get("/api/cluster/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    return HealthResponse(**await rt().doctor.health())


@router.get("/api/cluster/preflight")
async def get_preflight(addons: str | None = None):
    req = [a.strip() for a in (addons or "").split(",") if a.strip()]
    return await rt().doctor.preflight(req)


@router.post("/api/cluster/setup-ssh", response_model=SetupSshResponse)
async def setup_ssh(body: SetupSshRequest | None = None):
    password = body.password if body and body.password else config.LAB_PASSWORD
    try:
        vms = await ssh_runner.list_vms()
    except Exception as exc:
        return JSONResponse(
            err_body("multipass_unavailable", "multipass list failed", str(exc)[:300]), status_code=503
        )

    resolved: dict[str, str] = {}
    for name in config.VM_NAMES:
        info = vms.get(name) or {}
        if info.get("state") != "Running":
            return JSONResponse(
                err_body("vm_not_running", f"{name} is not running", "start the cluster first"),
                status_code=409,
            )
        ip = await ssh_runner.resolve_ip(info.get("ips") or [])
        if not ip:
            return JSONResponse(
                err_body("ssh_unreachable", f"{name}: SSH port 22 unreachable"), status_code=503
            )
        resolved[name] = ip

    ssh_runner.ensure_keypair()
    rows: list[dict] = []
    for name in config.VM_NAMES:
        ip = resolved[name]
        authorized = await ssh_runner.ssh_authorized(ip)
        if not authorized:
            copy = await ssh_runner.install_key(ip, password)
            authorized = copy.ok or await ssh_runner.ssh_authorized(ip)
        rows.append({"name": name, "ip": ip, "authorized": authorized})

    ssh_runner.write_managed_ssh_config(resolved)
    kubeconfig_ok = True
    try:
        await ssh_runner.ensure_dedicated_kubeconfig(resolved["controlplane"], password)
    except Exception as exc:
        kubeconfig_ok = False
        rows.append({
            "name": "kubeconfig",
            "ip": resolved["controlplane"],
            "authorized": False,
            "detail": str(exc)[:200],
        })

    ok = all(row["authorized"] for row in rows if row["name"] in config.VM_NAMES) and kubeconfig_ok
    return SetupSshResponse(
        ok=ok,
        nodes=rows,
        ssh_config_path=str(config.SSH_CONFIG_PATH),
        kubeconfig_path=str(config.KUBECONFIG_PATH),
    )


@router.post("/api/cluster/sync-profile")
async def sync_cluster_profile():
    prov = provider.get()
    if prov.name == "kind":
        results = await rt().setup_wire.sync_kind_node_exam_profile()
        return {"ok": any(results.values()), "nodes": results}
    nodes = await prov.nodes()
    ips = {name: info.ip for name, info in nodes.items() if info.ip}
    if not ips:
        return JSONResponse(
            err_body("cluster_unreachable", "no cluster node IPs available for SSH sync"),
            status_code=503,
        )
    results = await ssh_runner.sync_node_exam_profile(ips)
    return {"ok": all(results.values()), "nodes": results}


@router.post("/api/cluster/install-addons")
async def install_cluster_addons():
    results = {
        "metrics_server": await addons_mod.install_metrics_server(),
        "gateway_api": await addons_mod.install_gateway(),
        "local_path_storage": await addons_mod.install_local_path(),
        "etcdutl": await addons_mod.install_etcdutl(),
    }
    return {"ok": all(results.values()), "results": results}


@router.get("/api/backup/status")
def get_backup_status():
    return backup_mod.status_report()


@router.post("/api/backup/create")
def create_backup_snapshot():
    return backup_mod.create_backup()


@router.post("/api/cluster/reset-baseline", status_code=202)
async def reset_baseline():
    m = rt()
    try:
        m.lease.ensure_for_reset()
    except ClusterBusyError as exc:
        return JSONResponse(err_body(exc.owner, exc.detail), status_code=409)
    if getattr(m.app.state, "reset_running", False):
        return JSONResponse(err_body("reset_active", "clean reset already running"), status_code=409)
    m.app.state.reset_running = True

    async def run_reset() -> None:
        try:
            async with m.lease.acquire("reset"):
                result = await m.reset_teardown.reset_clean()
            m.broker.publish("cluster.reset.done", {
                "ok": True,
                "level": result.get("level"),
                "drift": (result.get("drift") or {}).get("drift"),
                "nodes_ready": result.get("nodes_ready"),
            })
        except Exception as exc:
            m.broker.publish("cluster.reset.done", {"ok": False, "error": str(exc)[:300]})
        finally:
            m.app.state.reset_running = False

    asyncio.create_task(run_reset())
    return {"started": True, "mode": "clean-reset"}


@router.get("/api/events")
async def events(request: Request):
    m = rt()
    queue = m.broker.subscribe()

    async def gen():
        try:
            yield "event: hello\ndata: {}\n\n"
            snapshot = m.pipeline.snapshot()
            if snapshot:
                yield sse_format({
                    "topic": "generation.snapshot",
                    "ts": time.time(),
                    "job": snapshot,
                })
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield ": ping\n\n"
                    continue
                yield sse_format(message)
        finally:
            m.broker.unsubscribe(queue)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
