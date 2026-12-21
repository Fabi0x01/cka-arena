"""kind provider — WSL2 / Linux with Docker Engine (no Multipass, no nested VM).

Nodes are kind containers; transport is `docker exec` (no SSH). The mapping between
logical platform names and real kind container/node names lives in
~/.cka-arena/nodes.json, written by scripts/cluster/kind-up.sh.
"""

from __future__ import annotations

import asyncio
import json
import time

from app import config
from app.provider.base import NodeInfo, Provider, _KIND_DEFAULT_NODES
from app.ssh_runner import ProcResult, run_local


def _mapping_path():
    return config.CKA_DIR / "nodes.json"


def _load_mapping() -> dict[str, dict]:
    try:
        data = json.loads(_mapping_path().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _default_container(node: str) -> str:
    return _KIND_DEFAULT_NODES.get(node, f"cka-{node}")


async def _docker(args: list[str], timeout: float = 20.0) -> ProcResult:
    return await run_local(["docker", *args], timeout=timeout)


class KindProvider(Provider):
    name = "kind"
    transport = "docker"
    manages_ssh_keys = False
    _NODES_TTL_S = 2.5

    def __init__(self) -> None:
        self._nodes_cache: tuple[float, dict[str, NodeInfo]] | None = None

    def invalidate_cache(self) -> None:
        self._nodes_cache = None

    async def nodes(self, *, force: bool = False) -> dict[str, NodeInfo]:
        now = time.monotonic()
        if not force and self._nodes_cache and (now - self._nodes_cache[0]) < self._NODES_TTL_S:
            return dict(self._nodes_cache[1])

        mapping = _load_mapping()

        async def _inspect_one(name: str) -> tuple[str, NodeInfo]:
            entry = mapping.get(name) or {}
            container = entry.get("container") or _default_container(name)
            real = entry.get("node") or container
            res = await _docker(
                ["inspect", "-f", "{{.State.Running}}", container], timeout=10
            )
            if res.ok:
                state = "Running" if res.out.strip() == "true" else "Stopped"
            else:
                state = "Unknown"
            return name, NodeInfo(name=name, real_name=real, state=state, container=container)

        pairs = await asyncio.gather(*(_inspect_one(n) for n in config.VM_NAMES))
        out = dict(pairs)
        self._nodes_cache = (time.monotonic(), out)
        return dict(out)

    async def exec(self, node: str, command: str, *, sudo: bool = False,
                   timeout: float = 20.0) -> ProcResult:
        # kind nodes run as root inside the container: sudo is a no-op
        info = (await self.nodes()).get(node)
        if not info or not info.container:
            return ProcResult(255, "", f"node {node} has no kind container")
        return await _docker(["exec", info.container, "sh", "-lc", command], timeout=timeout)

    async def power(self, on: bool) -> ProcResult:
        self.invalidate_cache()
        info = await self.nodes(force=True)
        containers = [i.container for i in info.values() if i.container]
        if not containers:
            return ProcResult(1, "", "no kind containers found")
        # workers first on stop, control plane first on start
        ordered = containers if on else list(reversed(containers))
        for container in ordered:
            res = await _docker(["start" if on else "stop", container], timeout=120)
            if not res.ok:
                return res
        self.invalidate_cache()
        return ProcResult(0, "", "")

    def terminal_command(self, node: str) -> list[str]:
        mapping = _load_mapping()
        container = (mapping.get(node) or {}).get("container") or _default_container(node)
        return ["docker", "exec", "-it", container, "bash"]

    async def wait_ready(self, timeout_s: float = 240) -> dict[str, str]:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            current = await self.nodes(force=True)
            running = {name: (info.container or name) for name, info in current.items() if info.state == "Running"}
            if len(running) >= len(config.VM_NAMES):
                return running
            await asyncio.sleep(2.0)
        current = await self.nodes(force=True)
        return {name: (info.container or name) for name, info in current.items() if info.state == "Running"}
