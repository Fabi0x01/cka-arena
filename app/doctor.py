"""ClusterDoctor — saúde, addons, baseline de arquivos e snapshot clean-baseline."""

from __future__ import annotations

import json
import shutil
import time

from app import cluster, config, curriculum, provider
from app.models import ScenarioEnvelope


def required_addons_for_envelope(env: ScenarioEnvelope) -> list[str]:
    """Infer cluster addons required before mounting a ScenarioEnvelope."""
    req: set[str] = set()
    arch = curriculum.ARCHETYPES_BY_ID.get(env.archetype_id or "")
    if arch:
        req.update(arch.requires_addons)

    blob = "\n".join(
        list(env.setup.manifests)
        + list(env.solution.manifests)
        + list(env.setup.commands)
        + list(env.solution.commands)
    )
    low = blob.lower()
    if any(tok in low for tok in ("gateway.networking.k8s.io", "kind: gateway", "kind: httproute", "kind: gatewayclass")):
        req.add("gateway")
    if "horizontalpodautoscaler" in low or "kubectl top" in low:
        req.add("metrics-server")
    if "local-path" in low:
        req.add("local-path")
    if "kind: networkpolicy" in low and any(c.type == "pod_exec_must_fail" for c in env.checks):
        req.add("network_policy")
    if any(c.type == "helm_release_state" for c in env.checks) or "helm " in low:
        req.add("helm")
    if "etcdctl" in low or "etcdutl" in low or any(
        "etcdctl" in str((c.params or {}).get("command") or "") or "etcdutl" in str((c.params or {}).get("command") or "")
        for c in env.checks
    ):
        req.add("etcdctl")
    return sorted(req)


class ClusterDoctor:
    async def resolve_node_ips(self) -> dict[str, str | None]:
        """IPs de SSH (provider multipass). No provider kind não há SSH — None."""
        try:
            nodes = await provider.get().nodes()
        except Exception:
            return {name: None for name in config.VM_NAMES}
        return {name: info.ip for name, info in nodes.items()}

    async def health(self) -> dict:
        nodes = await cluster.get_nodes()
        ver_res = await cluster.kubectl(["version", "-o", "json", "--request-timeout=5s"], timeout=10)
        kubectl_ok = ver_res.ok
        k8s_version: str | None = None
        if ver_res.ok and ver_res.out:
            try:
                k8s_version = (json.loads(ver_res.out).get("serverVersion") or {}).get("gitVersion")
            except ValueError:
                k8s_version = None
        try:
            prov_nodes = await provider.get().nodes()
        except Exception:
            prov_nodes = {}
        ssh_ips = {name: info.ip for name, info in prov_nodes.items()}
        node_rows: list[dict] = []
        for name in config.VM_NAMES:
            pinfo = prov_nodes.get(name)
            ip = ssh_ips.get(name)
            real_name = pinfo.real_name if (pinfo and pinfo.real_name) else provider.resolve_node_name(name)
            kb = next((n for n in nodes if n["name"] in (name, real_name)), {})
            row = {
                "name": name,
                "ready": bool(kb.get("ready")),
                "internal_ip": kb.get("internal_ip"),
                "ssh_ip": ip,
                "ssh_ok": False,
                "ssh_ms": None,
            }
            t0 = time.perf_counter()
            probe = await provider.get().exec(name, "true", timeout=6)
            row["ssh_ok"] = probe.ok          # campo mantido: "node exec ok"
            row["transport"] = provider.get().transport
            row["ssh_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            node_rows.append(row)
        addons = await self.addons()
        bootstrap_plan = [
            {"addon": addon["name"], "status": addon["status"], "hint": self.BOOTSTRAP_HINTS[addon["name"]]}
            for addon in addons
            if addon["name"] in self.BOOTSTRAP_HINTS and addon["status"] not in ("present",)
        ]
        return {
            "nodes_ready": sum(1 for row in node_rows if row["ready"]),
            "total_nodes": len(config.VM_NAMES),
            "nodes": node_rows,
            "kubectl_ok": kubectl_ok,
            "k8s_version": k8s_version,
            "kubeconfig": str(config.KUBECONFIG_PATH),
            "addons": addons,
            "bootstrap_plan": bootstrap_plan,
            "baseline_files": await self.baseline_files_present(ssh_ips),
            "checked_at": time.time(),
        }

    BOOTSTRAP_HINTS = {
        "metrics-server": "kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml (arm64 ok)",
        "gateway_api": "kubectl apply -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.2.0/standard-install.yaml",
        "local_path_storage": "kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/master/deploy/local-path-storage.yaml",
        "network_policy_enforcement": "install a NetworkPolicy-capable CNI (the current Weave setup has no weave-npc pods)",
    }

    async def preflight(self, required_addons: list[str] | None = None) -> dict:
        """Fast pre-flight health check: /readyz + ready nodes + only required addons."""
        reqs = sorted({str(a).strip() for a in (required_addons or []) if str(a).strip()})
        api_ready = await cluster.readyz(timeout=5)
        nodes_ready = 0
        total_nodes = len(config.VM_NAMES)
        if api_ready:
            nodes = await cluster.get_nodes(timeout=8)
            if nodes:
                total_nodes = len(nodes)
                nodes_ready = sum(1 for n in nodes if n.get("ready"))

        missing: list[dict] = []
        warnings: list[str] = []
        if not api_ready:
            warnings.append("Kubernetes API (/readyz) is not responding")
        elif nodes_ready == 0:
            warnings.append("Zero Kubernetes nodes are in Ready state")

        for addon in reqs:
            if not api_ready and addon != "helm":
                missing.append({
                    "name": addon,
                    "status": "unknown",
                    "detail": "cluster API unreachable",
                    "hint": self.BOOTSTRAP_HINTS.get(addon, ""),
                })
                continue
            if addon == "gateway":
                crd_ok = await cluster.crd_exists("gateways.gateway.networking.k8s.io")
                if not crd_ok:
                    missing.append({
                        "name": "gateway",
                        "status": "absent",
                        "detail": "Gateway API CRDs not installed",
                        "hint": self.BOOTSTRAP_HINTS["gateway_api"],
                    })
                else:
                    st, detail = await self._gateway_controller_state()
                    if st != "present":
                        missing.append({
                            "name": "gateway",
                            "status": st,
                            "detail": detail or "Gateway controller not ready",
                            "hint": self.BOOTSTRAP_HINTS["gateway_api"],
                        })
            elif addon == "metrics-server":
                st = await self._metrics_state()
                if st != "present":
                    missing.append({
                        "name": "metrics-server",
                        "status": st,
                        "detail": f"metrics API status: {st}",
                        "hint": self.BOOTSTRAP_HINTS["metrics-server"],
                    })
            elif addon == "local-path":
                if not await cluster.storage_class_exists("local-path"):
                    missing.append({
                        "name": "local-path",
                        "status": "absent",
                        "detail": "StorageClass local-path not found",
                        "hint": self.BOOTSTRAP_HINTS["local_path_storage"],
                    })
            elif addon == "network_policy":
                st, detail = await self._network_policy_state()
                if st != "present":
                    missing.append({
                        "name": "network_policy",
                        "status": st,
                        "detail": detail,
                        "hint": self.BOOTSTRAP_HINTS["network_policy_enforcement"],
                    })
            elif addon == "helm":
                if not shutil.which("helm"):
                    missing.append({
                        "name": "helm",
                        "status": "absent",
                        "detail": "helm CLI not found on host",
                        "hint": "Install helm on the host machine",
                    })
            elif addon == "etcdctl":
                probe = await provider.get().exec("controlplane", "command -v etcdctl", timeout=6)
                if not probe.ok:
                    missing.append({
                        "name": "etcdctl",
                        "status": "absent",
                        "detail": "etcdctl not installed on controlplane",
                        "hint": "Install etcdctl on controlplane",
                    })

        ok = bool(api_ready and nodes_ready > 0 and not missing)
        return {
            "ok": ok,
            "api_ready": api_ready,
            "nodes_ready": nodes_ready,
            "total_nodes": total_nodes,
            "required_addons": reqs,
            "missing_addons": missing,
            "warnings": warnings,
            "checked_at": time.time(),
        }

    async def addons(self) -> list[dict]:
        addons: list[dict] = [
            {"name": "helm (host)", "status": "present" if shutil.which("helm") else "absent"},
        ]
        etcdctl = "unknown"
        etcdutl = "unknown"
        try:
            control = (await provider.get().nodes()).get("controlplane")
        except Exception:
            control = None
        if control and control.state == "Running":
            etcdctl = "present" if (await provider.get().exec(
                "controlplane", "command -v etcdctl", timeout=8
            )).ok else "absent"
            etcdutl = "present" if (await provider.get().exec(
                "controlplane", "command -v etcdutl", timeout=8
            )).ok else "absent"
        addons.append({"name": "etcdctl (controlplane)", "status": etcdctl})
        addons.append({"name": "etcdutl (controlplane)", "status": etcdutl})

        addons.append({"name": "metrics-server", "status": await self._metrics_state()})
        npc_status, npc_detail = await self._network_policy_state()
        addons.append({
            "name": "network_policy_enforcement",
            "status": npc_status,
            "detail": npc_detail,
        })

        gateway_crd = await cluster.crd_exists("gateways.gateway.networking.k8s.io")
        if not gateway_crd:
            addons.append({"name": "gateway_api", "status": "absent"})
        else:
            controller_status, detail = await self._gateway_controller_state()
            addons.append({"name": "gateway_api", "status": controller_status, "detail": detail})
        local_path = await cluster.storage_class_exists("local-path")
        addons.append({"name": "local_path_storage", "status": "present" if local_path else "absent"})
        return addons

    async def _metrics_state(self) -> str:
        res = await cluster.kubectl(
            ["get", "apiservice", "v1beta1.metrics.k8s.io", "-o", "json"], timeout=10
        )
        if not res.ok:
            return "absent"
        try:
            data = json.loads(res.out)
        except ValueError:
            return "degraded"
        for condition in data.get("status", {}).get("conditions", []):
            if condition.get("type") == "Available":
                return "present" if condition.get("status") == "True" else "degraded"
        return "degraded"

    async def _network_policy_state(self) -> tuple[str, str]:
        res = await cluster.kubectl(
            ["get", "pods", "-n", "kube-system", "-o", "json"], timeout=15
        )
        if not res.ok:
            return "unknown", "kube-system unreachable"
        try:
            data = json.loads(res.out)
        except ValueError:
            return "unknown", "invalid kube-system pod list"
        items = data.get("items", [])
        npc_statuses = []
        for item in items:
            for cs in item.get("status", {}).get("containerStatuses") or []:
                if cs.get("name") == "weave-npc":
                    npc_statuses.append(cs)
        if npc_statuses:
            status = "present" if all(cs.get("ready") for cs in npc_statuses) else "degraded"
            return status, "weave-npc (container no weave-net)"
        for prefix, label in (("calico-node", "Calico network policy agent"), ("cilium", "Cilium eBPF agent")):
            matched = [it for it in items if (it.get("metadata") or {}).get("name", "").startswith(prefix)]
            if matched:
                all_ready = all(
                    bool((it.get("status") or {}).get("containerStatuses"))
                    and all(cs.get("ready") for cs in (it["status"]["containerStatuses"] or []))
                    for it in matched
                )
                return ("present" if all_ready else "degraded"), label
        return "absent", "sem weave-npc / calico-node — NetworkPolicy não é aplicada"

    async def _weave_npc_state(self) -> str:
        status, _detail = await self._network_policy_state()
        return status

    async def _gateway_controller_state(self) -> tuple[str, str | None]:
        for namespace in ("envoy-gateway-system", "nginx-gateway", "envoy-gateway"):
            res = await cluster.kubectl(
                ["get", "deployment", "-n", namespace, "-o", "json"], timeout=10
            )
            if not res.ok:
                continue
            try:
                data = json.loads(res.out)
            except ValueError:
                continue
            for item in data.get("items", []):
                name = item.get("metadata", {}).get("name", "")
                ready = (item.get("status") or {}).get("readyReplicas") or 0
                if "gateway" in name and ready >= 1:
                    return "present", f"{namespace}/{name} (ready {ready})"
        return "absent", "controller não encontrado"

    # ------------------------------------------------------------ baseline

    async def baseline_files_present(self, ssh_ips: dict[str, str | None] | None = None) -> bool:
        marker = f"{config.BACKUP_ROOT}/baseline/manifests"
        for name in config.VM_NAMES:
            res = await provider.get().exec(
                name, f"test -d {marker} && echo yes", sudo=True, timeout=8
            )
            if not (res.ok and "yes" in res.out):
                return False
        return True

    async def ensure_baseline_files(self, password: str | None = None) -> dict:
        """Snapshot de arquivos do nó (manifests, kubelet, containerd, systemd) — idempotente."""
        script = f"""
set -e
mkdir -p {config.BACKUP_ROOT}/baseline /etc/kubernetes/manifests
if [ ! -d {config.BACKUP_ROOT}/baseline/manifests ]; then
  cp -a /etc/kubernetes/manifests {config.BACKUP_ROOT}/baseline/manifests
fi
if [ -f /var/lib/kubelet/config.yaml ] && [ ! -f {config.BACKUP_ROOT}/baseline/kubelet-config.yaml ]; then
  cp -a /var/lib/kubelet/config.yaml {config.BACKUP_ROOT}/baseline/kubelet-config.yaml
fi
if [ -f /etc/containerd/config.toml ] && [ ! -f {config.BACKUP_ROOT}/baseline/containerd-config.toml ]; then
  cp -a /etc/containerd/config.toml {config.BACKUP_ROOT}/baseline/containerd-config.toml
fi
if [ -d /etc/systemd/system/kubelet.service.d ] && [ ! -d {config.BACKUP_ROOT}/baseline/kubelet.service.d ]; then
  cp -a /etc/systemd/system/kubelet.service.d {config.BACKUP_ROOT}/baseline/kubelet.service.d
fi
echo BASELINE_OK
"""
        results: dict[str, dict] = {}
        for name in config.VM_NAMES:
            res = await provider.get().exec(name, script, sudo=True, timeout=60)
            results[name] = {
                "ok": res.ok and "BASELINE_OK" in res.out,
                "detail": (res.err or "").strip()[:200],
            }
        await self.snapshot_node_metadata()
        return results

    async def snapshot_node_metadata(self) -> None:
        """Capture baseline node taints, labels, and schedulability so teardown restores cleanly."""
        res = await cluster.kubectl(["get", "nodes", "-o", "json"], timeout=15)
        if not res.ok:
            return
        try:
            items = json.loads(res.out).get("items") or []
        except ValueError:
            return
        snapshot: dict[str, dict] = {}
        for item in items:
            meta = item.get("metadata") or {}
            name = meta.get("name")
            if not name:
                continue
            spec = item.get("spec") or {}
            taints = [
                {
                    "key": t.get("key"),
                    "value": t.get("value"),
                    "effect": t.get("effect"),
                }
                for t in (spec.get("taints") or [])
                if t.get("key")
            ]
            labels = {
                str(k): str(v)
                for k, v in (meta.get("labels") or {}).items()
                if k
            }
            snapshot[name] = {
                "taints": taints,
                "labels": labels,
                "unschedulable": bool(spec.get("unschedulable")),
            }
        try:
            config.BASELINE_NODES_PATH.parent.mkdir(parents=True, exist_ok=True)
            config.BASELINE_NODES_PATH.write_text(json.dumps(snapshot, indent=2))
        except OSError:
            pass

    # Nota: snapshots de VM não são suportados no backend QEMU do Multipass/macOS
    # ("The snapshots feature is not implemented on this backend"). O reset limpo vive em
    # teardown.reset_clean(): baseline de arquivos + varredura de recursos + restart de agentes.

