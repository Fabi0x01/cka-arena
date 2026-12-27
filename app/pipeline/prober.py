"""Cluster Solvability Prober — ephemeral namespace parallelism, pre-cleanup digest, leak gate."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import re
import shlex
import time
import uuid
from typing import Callable

from app import cluster, commands, provider
from app.models import ScenarioEnvelope, SolutionSpec
from app.pipeline.gates import (
    RUNTIME_CHECK_TYPES,
    _references_missing_local_file,
    _uses_stdin_filename,
)
from app.scenario_engine import (
    SCENARIO_LABEL,
    ScenarioEngine,
    clone_with_ephemeral_namespaces,
    is_cluster_scoped,
)


@dataclass
class ProbeOutcome:
    ok: bool
    detail: str
    kind: str
    report: dict | None = None
    digest: dict | None = None


class ScenarioProber:
    def __init__(self, engine: ScenarioEngine) -> None:
        self.engine = engine
        self._probe_lock = asyncio.Lock()
        self._ns_probe_sem = asyncio.Semaphore(2)

    async def probe_detailed(
        self,
        env: ScenarioEnvelope,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> ProbeOutcome:
        """Run isolated solvability probe returning a race-free ProbeOutcome."""
        if not is_cluster_scoped(env) and env.setup.namespaces:
            probe_env = clone_with_ephemeral_namespaces(env, uuid.uuid4().hex[:5])
            async with self._ns_probe_sem:
                return await self.probe_locked_detailed(probe_env, emit=emit)
        async with self._probe_lock:
            return await self.probe_locked_detailed(env, emit=emit)

    async def probe(
        self,
        env: ScenarioEnvelope,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> tuple[bool, str, str]:
        out = await self.probe_detailed(env, emit=emit)
        return out.ok, out.detail, out.kind

    async def probe_retry_detailed(
        self,
        env: ScenarioEnvelope,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> ProbeOutcome:
        out = await self.probe_detailed(env, emit=emit)
        for infra_try in range(1, 4):
            if out.ok or out.kind != "infra":
                return out
            if emit:
                emit(
                    f"probe infra error → retry {infra_try}/3 (cluster hiccup, not counted as a model error)"
                )
            await asyncio.sleep(3 * infra_try)
            out = await self.probe_detailed(env, emit=emit)
        return out

    async def probe_retry(
        self,
        env: ScenarioEnvelope,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> tuple[bool, str, str]:
        out = await self.probe_retry_detailed(env, emit=emit)
        return out.ok, out.detail, out.kind

    async def capture_digest(self, env: ScenarioEnvelope) -> dict:
        digest: dict = {}
        if hasattr(self.engine, "namespace_digest") and env.setup.namespaces:
            try:
                digest = await self.engine.namespace_digest(env.setup.namespaces)
            except Exception:
                digest = {}
        return digest

    @staticmethod
    def _sanity_failure_ratio(env: ScenarioEnvelope, report: dict) -> tuple[float, int, int]:
        weights = {
            c.id: max(0.1, float(c.weight_ratio if c.weight_ratio is not None else 1.0))
            for c in env.checks
        }
        results = report.get("results") or []
        if not results:
            return 0.0, 0, 0
        total_w = 0.0
        failed_w = 0.0
        failed_n = 0
        for r in results:
            w = weights.get(str(r.get("check_id") or ""), 1.0)
            total_w += w
            if r.get("status") != "PASS":
                failed_w += w
                failed_n += 1
        return (failed_w / total_w if total_w else 0.0), failed_n, len(results)

    async def _wait_nodes_ready_after_solution(self, env: ScenarioEnvelope) -> None:
        from app import provider as provider_mod

        target_nodes = {
            provider_mod.resolve_node_name(nc.node)
            for nc in env.solution.node_commands
            if any(tok in nc.command for tok in ("kubelet", "containerd", "kubeadm", "systemctl start", "etcd"))
        }
        logical_nodes = {
            nc.node
            for nc in env.solution.node_commands
            if any(tok in nc.command for tok in ("kubelet", "containerd", "kubeadm", "systemctl start", "etcd"))
        }
        expected = target_nodes | logical_nodes
        if not expected:
            return
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            nodes = {n["name"]: n["ready"] for n in await cluster.get_nodes()}
            if nodes and all(
                nodes.get(provider_mod.resolve_node_name(n)) or nodes.get(n)
                for n in logical_nodes
            ):
                return
            await asyncio.sleep(2.0)

    async def _check_post_cleanup_leaks(self, env: ScenarioEnvelope) -> str:
        """Detect cluster-scoped managed resources orphaned after scenario cleanup."""
        try:
            res = await cluster.kubectl(
                [
                    "get",
                    "pv,clusterrole,clusterrolebinding,sc,crd,priorityclass,csr",
                    "-l",
                    f"{SCENARIO_LABEL}={env.id}",
                    "-o",
                    "name",
                ],
                timeout=12,
            )
        except Exception:
            return ""
        if not res.ok:
            return ""
        leftovers = [line.strip() for line in (res.out or "").splitlines() if line.strip()]
        if leftovers:
            return f"post-cleanup leaked cluster-scoped resources for {env.id}: {', '.join(leftovers[:6])}"
        return ""

    async def probe_locked_detailed(
        self,
        env: ScenarioEnvelope,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> ProbeOutcome:
        """Execute setup -> sanity-fail -> solution -> pass -> cleanup -> leak-check."""
        started = time.monotonic()

        def notify(msg: str) -> None:
            if emit:
                emit(msg)

        async def poll_sleep(index: int) -> None:
            await asyncio.sleep(1.5 if index < 4 else 3.5)

        async def run_checks_fast() -> dict:
            return await self.engine.run_checks(env, settle=False)

        local_report: dict | None = None
        local_digest: dict | None = None
        needs_double_confirm = any(c.type in RUNTIME_CHECK_TYPES for c in env.checks)

        try:
            notify("applying setup on the cluster")
            await self.engine.apply_setup(env)
            await self.engine.settle(env.setup.namespaces, timeout_s=45)
            notify("sanity: running checks — they must FAIL at setup")
            sanity = await self.engine.run_checks(env, settle=False)
            ratio, failed_n, total_n = self._sanity_failure_ratio(env, sanity)
            deadline = time.monotonic() + 35
            poll = 0
            while time.monotonic() < deadline:
                if sanity["infra_error"]:
                    await asyncio.sleep(2.5)
                    sanity = await run_checks_fast()
                    ratio, failed_n, total_n = self._sanity_failure_ratio(env, sanity)
                    continue
                if not sanity["all_passed"] and total_n > 0 and ratio >= 0.5:
                    break
                await poll_sleep(poll)
                poll += 1
                notify(
                    f"sanity: {failed_n}/{total_n} failing ({int(round(ratio * 100))}% weight) — "
                    f"waiting for fault to manifest ({int(time.monotonic() - started)}s)"
                )
                sanity = await run_checks_fast()
                ratio, failed_n, total_n = self._sanity_failure_ratio(env, sanity)

            if sanity["infra_error"]:
                local_report = sanity
                return ProbeOutcome(
                    False,
                    "infrastructure error during sanity check:\n" + self.failure_detail(sanity),
                    "infra",
                    report=local_report,
                )
            if sanity["all_passed"] or (total_n > 0 and ratio < 0.5):
                local_digest = await self.capture_digest(env)
                pct = int(round(ratio * 100))
                return ProbeOutcome(
                    False,
                    (
                        "sanity fail: all checks ALREADY PASSED right after setup"
                        if sanity["all_passed"]
                        else f"sanity fail: only {failed_n}/{total_n} checks ({pct}% weight) failed right after setup (need >=50% check weight failing)"
                    ),
                    "content",
                    report=sanity,
                    digest=local_digest,
                )

            notify("applying reference solution on the cluster")
            apply_err = await self.apply_solution(env)
            if apply_err:
                local_digest = await self.capture_digest(env)
                return ProbeOutcome(
                    False,
                    f"solution apply failed: {apply_err}",
                    "content",
                    digest=local_digest,
                )

            await self._wait_nodes_ready_after_solution(env)
            await self.engine.settle(env.setup.namespaces, timeout_s=15)
            notify("verifying solution against all checks")
            final = await self.engine.run_checks(env, settle=False)
            deadline = time.monotonic() + 90
            poll = 0
            consecutive_full = 0
            required_full = 2 if needs_double_confirm else 1
            confirmed = False
            while time.monotonic() < deadline:
                if final["infra_error"]:
                    await asyncio.sleep(2.5)
                    poll += 1
                    notify(f"verifying solution: check ERROR — retrying ({int(time.monotonic() - started)}s)")
                    final = await run_checks_fast()
                    continue
                check_ids = [r["check_id"] for r in final["results"]]
                passing = {r["check_id"] for r in final["results"] if r["status"] == "PASS"}
                if check_ids and passing == set(check_ids):
                    consecutive_full += 1
                    if consecutive_full >= required_full:
                        final = {**final, "all_passed": True}
                        confirmed = True
                        break
                else:
                    consecutive_full = 0
                if final["all_passed"]:
                    await asyncio.sleep(1.5)
                else:
                    await poll_sleep(poll)
                poll += 1
                passed = sum(1 for r in final["results"] if r["status"] == "PASS")
                notify(f"verifying solution: {passed}/{len(final['results'])} checks passing ({int(time.monotonic() - started)}s)")
                final = await run_checks_fast()

            if final["infra_error"]:
                local_report = final
                return ProbeOutcome(
                    False,
                    "infrastructure error while validating solution:\n" + self.failure_detail(final),
                    "infra",
                    report=local_report,
                )
            if not confirmed or not final["all_passed"]:
                local_report = final
                local_digest = await self.capture_digest(env)
                return ProbeOutcome(
                    False,
                    "solution does not satisfy checks:\n" + self.failure_detail(final),
                    "content",
                    report=local_report,
                    digest=local_digest,
                )

            notify("solvability probe passed")
            ok_outcome = ProbeOutcome(True, "sanity + solvability ok", "ok", report=final)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            err_lower = str(exc).lower()
            content_hints = (
                "is invalid",
                "invalid value",
                "strict decoding",
                "validationerror",
                "forbidden",
                "immutable",
                "must be less than",
                "not found",
                "no matches for kind",
            )
            infra_hints = (
                "ssh",
                "timeout",
                "connect",
                "unavailable",
                "connection",
                "dial tcp",
            )
            if any(h in err_lower for h in content_hints):
                kind = "content"
            else:
                kind = "infra" if any(h in err_lower for h in infra_hints) else "content"
            if kind == "content":
                local_digest = await self.capture_digest(env)
            return ProbeOutcome(
                False,
                f"probe error: {type(exc).__name__}: {str(exc)[:300]}",
                kind,
                report=local_report,
                digest=local_digest,
            )
        finally:
            try:
                await asyncio.shield(self.engine.cleanup(env))
            except Exception:
                pass

        leak_err = await self._check_post_cleanup_leaks(env)
        if leak_err:
            return ProbeOutcome(False, leak_err, "content", report=local_report)
        return ok_outcome

    async def probe_locked(
        self,
        env: ScenarioEnvelope,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> tuple[bool, str, str]:
        out = await self.probe_locked_detailed(env, emit=emit)
        return out.ok, out.detail, out.kind

    async def probe_candidate_solution(
        self,
        env: ScenarioEnvelope,
        candidate_solution: SolutionSpec,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> ProbeOutcome:
        """Probe an independent blind-solver solution against the scenario setup & checks."""
        cand_env = env.model_copy(deep=True)
        cand_env.solution = candidate_solution.model_copy(deep=True)
        if not is_cluster_scoped(cand_env) and cand_env.setup.namespaces:
            probe_env = clone_with_ephemeral_namespaces(cand_env, uuid.uuid4().hex[:5])
            async with self._ns_probe_sem:
                return await self._probe_candidate_locked(probe_env, emit=emit)
        async with self._probe_lock:
            return await self._probe_candidate_locked(cand_env, emit=emit)

    async def probe_candidate_retry(
        self,
        env: ScenarioEnvelope,
        candidate_solution: SolutionSpec,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> ProbeOutcome:
        out = await self.probe_candidate_solution(env, candidate_solution, emit=emit)
        for infra_try in range(1, 4):
            if out.ok or out.kind != "infra":
                return out
            if emit:
                emit(f"blind-verify infra error → retry {infra_try}/3")
            await asyncio.sleep(3 * infra_try)
            out = await self.probe_candidate_solution(env, candidate_solution, emit=emit)
        return out

    async def _probe_candidate_locked(
        self,
        env: ScenarioEnvelope,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> ProbeOutcome:
        started = time.monotonic()

        def notify(msg: str) -> None:
            if emit:
                emit(msg)

        async def poll_sleep(index: int) -> None:
            await asyncio.sleep(1.5 if index < 4 else 3.5)

        needs_double_confirm = any(c.type in RUNTIME_CHECK_TYPES for c in env.checks)
        local_report: dict | None = None
        try:
            notify("blind-verify: applying setup on the cluster")
            await self.engine.apply_setup(env)
            await self.engine.settle(env.setup.namespaces, timeout_s=45)
            notify("blind-verify: applying blind solver solution")
            apply_err = await self.apply_solution(env)
            if apply_err:
                return ProbeOutcome(False, f"blind solution apply failed: {apply_err}", "content")
            await self._wait_nodes_ready_after_solution(env)
            await self.engine.settle(env.setup.namespaces, timeout_s=15)
            notify("blind-verify: running scenario checks")
            final = await self.engine.run_checks(env, settle=False)
            deadline = time.monotonic() + 90
            poll = 0
            consecutive_full = 0
            required_full = 2 if needs_double_confirm else 1
            confirmed = False
            while time.monotonic() < deadline:
                if final["infra_error"]:
                    await asyncio.sleep(2.5)
                    poll += 1
                    final = await self.engine.run_checks(env, settle=False)
                    continue
                check_ids = [r["check_id"] for r in final["results"]]
                passing = {r["check_id"] for r in final["results"] if r["status"] == "PASS"}
                if check_ids and passing == set(check_ids):
                    consecutive_full += 1
                    if consecutive_full >= required_full:
                        final = {**final, "all_passed": True}
                        confirmed = True
                        break
                else:
                    consecutive_full = 0
                if final["all_passed"]:
                    await asyncio.sleep(1.5)
                else:
                    await poll_sleep(poll)
                poll += 1
                final = await self.engine.run_checks(env, settle=False)
            if final["infra_error"]:
                return ProbeOutcome(
                    False,
                    "infrastructure error during blind-verify:\n" + self.failure_detail(final),
                    "infra",
                    report=final,
                )
            if not confirmed or not final["all_passed"]:
                return ProbeOutcome(
                    False,
                    self.failure_detail(final),
                    "content",
                    report=final,
                )
            ok_outcome = ProbeOutcome(True, "blind-verify passed", "ok", report=final)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            err_lower = str(exc).lower()
            infra_hints = ("ssh", "timeout", "connect", "unavailable", "connection", "dial tcp")
            kind = "infra" if any(h in err_lower for h in infra_hints) else "content"
            return ProbeOutcome(False, f"blind-verify error: {type(exc).__name__}: {str(exc)[:300]}", kind, report=local_report)
        finally:
            try:
                await asyncio.shield(self.engine.cleanup(env))
            except Exception:
                pass
        leak_err = await self._check_post_cleanup_leaks(env)
        if leak_err:
            return ProbeOutcome(False, leak_err, "content", report=local_report)
        return ok_outcome

    def failure_detail(self, report: dict) -> str:
        lines: list[str] = []
        for result in report.get("results", []):
            if result.get("status") == "PASS":
                continue
            evidence = result.get("evidence") or {}
            bits = [f"{result['check_id']} ({result.get('description', '')[:60]})"]
            if evidence.get("expected") is not None or evidence.get("actual") is not None:
                bits.append(f"expected={evidence.get('expected')!r} got={evidence.get('actual')!r}")
            if evidence.get("exit_code") is not None:
                first = str(evidence.get("stdout") or evidence.get("stderr") or "").split("\n")[0]
                bits.append(f"exit={evidence['exit_code']} out={first[:100]}")
            if evidence.get("reason"):
                bits.append(str(evidence["reason"])[:120])
            if evidence.get("error"):
                bits.append(str(evidence["error"])[:120])
            lines.append(" - " + " · ".join(bits))
        return "\n".join(lines[:8]) or "all checks failed without evidence"

    async def apply_solution(self, env: ScenarioEnvelope) -> str:
        for node_cmd in env.solution.node_commands:
            if "etcdctl" not in node_cmd.command and "etcdutl" not in node_cmd.command:
                res = await provider.get().exec(
                    node_cmd.node, node_cmd.command, sudo=node_cmd.sudo, timeout=60
                )
                if not res.ok:
                    return (
                        f"solution node_command failed on {node_cmd.node}: "
                        f"{(res.err or res.out).strip()[:200]}"
                    )
        delete_cmds = [
            raw for raw in env.solution.commands
            if re.search(r"\bdelete\b", raw.lower())
        ]
        other_cmds = [
            raw for raw in env.solution.commands
            if not re.search(r"\bdelete\b", raw.lower())
        ]
        for raw in delete_cmds:
            tokens = shlex.split(raw)
            if _uses_stdin_filename(tokens):
                return f"do not use '-f -' in solution.commands (commands run without stdin): {raw[:100]}"
            if _references_missing_local_file(tokens):
                return (
                    f"comando referencia arquivo local inexistente: {raw[:100]} — "
                    "envie o YAML em solution.manifests"
                )
            try:
                res = await commands.run_tool_command(raw, timeout=60)
            except commands.CommandRejected as exc:
                return str(exc)
            if not res.ok:
                return f"{raw[:80]}: {(res.err or res.out).strip()[:200]}"
        if env.solution.manifests:
            payload = self.engine.render_manifests_payload(env.solution.manifests)
            res = await cluster.kubectl(["apply", "-f", "-"], timeout=90, stdin_data=payload)
            if not res.ok:
                return (res.err or res.out).strip()[:300]
        for raw in other_cmds:
            tokens = shlex.split(raw)
            if _uses_stdin_filename(tokens):
                return f"do not use '-f -' in solution.commands (commands run without stdin): {raw[:100]}"
            if _references_missing_local_file(tokens):
                return (
                    f"comando referencia arquivo local inexistente: {raw[:100]} — "
                    "envie o YAML em solution.manifests"
                )
            lowered = raw.lower()
            is_convergence_wait = "rollout status" in lowered or bool(re.search(r"\bwait\b", lowered))
            try:
                res = await commands.run_tool_command(raw, timeout=60)
            except commands.CommandRejected as exc:
                return str(exc)
            if not res.ok and not is_convergence_wait:
                return f"{raw[:80]}: {(res.err or res.out).strip()[:200]}"
        for node_cmd in env.solution.node_commands:
            if "etcdctl" in node_cmd.command or "etcdutl" in node_cmd.command:
                res = await provider.get().exec(
                    node_cmd.node, node_cmd.command, sudo=node_cmd.sudo, timeout=120
                )
                if not res.ok:
                    return (
                        f"solution node_command failed on {node_cmd.node}: "
                        f"{(res.err or res.out).strip()[:200]}"
                    )
        return ""
