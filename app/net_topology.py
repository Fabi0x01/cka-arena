"""Live Network Topology Collector & Analyzer (Feature #9).

Builds a live graph of Gateway / HTTPRoute / Ingress -> Service -> Endpoints -> Pods
plus NetworkPolicy enforcement overlays for the active Study Mode namespaces.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from app import cluster


def matches_selector(labels: dict[str, str] | None, selector: dict[str, Any] | None) -> bool:
    """Evaluate Kubernetes label selector semantics against a Pod's labels.

    Supports:
    - `{}` / `None`: matches all pods (standard Kubernetes PodSelector `{}` semantics)
    - Flat `{key: value}` dict (Service `.spec.selector`)
    - `{"matchLabels": {...}, "matchExpressions": [...]}` (NetworkPolicy `.spec.podSelector`)
    """
    if selector is None or selector == {}:
        return True
    pod_labels = labels or {}

    if "matchLabels" in selector or "matchExpressions" in selector:
        match_labels = selector.get("matchLabels") or {}
        for k, v in match_labels.items():
            if pod_labels.get(k) != v:
                return False
        for expr in selector.get("matchExpressions") or []:
            key = expr.get("key")
            op = expr.get("operator")
            vals = set(expr.get("values") or [])
            if not key:
                continue
            present = key in pod_labels
            actual = pod_labels.get(key)
            if op == "In" and (not present or actual not in vals):
                return False
            if op == "NotIn" and (present and actual in vals):
                return False
            if op == "Exists" and not present:
                return False
            if op == "DoesNotExist" and present:
                return False
        return True

    for k, v in selector.items():
        if pod_labels.get(k) != v:
            return False
    return True


def _extract_pod_info(item: dict[str, Any]) -> dict[str, Any]:
    meta = item.get("metadata") or {}
    spec = item.get("spec") or {}
    status = item.get("status") or {}
    c_statuses = status.get("containerStatuses") or []
    ready = bool(c_statuses) and all(bool(cs.get("ready")) for cs in c_statuses)
    waiting = [
        (cs.get("state") or {}).get("waiting", {}).get("reason")
        for cs in c_statuses
        if (cs.get("state") or {}).get("waiting")
    ]
    ports: list[dict[str, Any]] = []
    for c in spec.get("containers") or []:
        for p in c.get("ports") or []:
            ports.append({
                "name": p.get("name"),
                "containerPort": p.get("containerPort"),
                "protocol": p.get("protocol") or "TCP",
            })
    return {
        "id": f"pod:{meta.get('namespace', '')}/{meta.get('name', '')}",
        "kind": "Pod",
        "name": meta.get("name", ""),
        "namespace": meta.get("namespace", ""),
        "labels": meta.get("labels") or {},
        "phase": status.get("phase") or "Unknown",
        "ready": ready,
        "pod_ip": status.get("podIP"),
        "reason": waiting[0] if waiting else status.get("reason"),
        "ports": ports,
    }


def _endpoint_counts(
    endpoints: list[dict[str, Any]],
    endpointslices: list[dict[str, Any]],
) -> dict[tuple[str, str], dict[str, int]]:
    counts: dict[tuple[str, str], dict[str, int]] = {}
    for es in endpointslices:
        meta = es.get("metadata") or {}
        ns = meta.get("namespace", "")
        svc_name = (meta.get("labels") or {}).get("kubernetes.io/service-name", "")
        if not svc_name:
            continue
        bucket = counts.setdefault((ns, svc_name), {"ready": 0, "not_ready": 0})
        for ep in es.get("endpoints") or []:
            cond = ep.get("conditions") or {}
            addrs = len(ep.get("addresses") or [])
            if cond.get("ready") is True and not cond.get("terminating"):
                bucket["ready"] += addrs
            else:
                bucket["not_ready"] += addrs

    for ep in endpoints:
        meta = ep.get("metadata") or {}
        key = (meta.get("namespace", ""), meta.get("name", ""))
        if key in counts:
            continue
        bucket = counts.setdefault(key, {"ready": 0, "not_ready": 0})
        for sub in ep.get("subsets") or []:
            bucket["ready"] += len(sub.get("addresses") or [])
            bucket["not_ready"] += len(sub.get("notReadyAddresses") or [])
    return counts


def _egress_allows_dns(egress_rules: list[dict[str, Any]]) -> bool:
    for rule in egress_rules:
        ports = rule.get("ports") or []
        if not ports:
            # Rule allows all ports (check if restricted to non-DNS CIDR/namespace? conservatively allow if no ports restriction)
            return True
        for p in ports:
            port_val = p.get("port")
            if port_val in (53, "53", "dns", "dns-tcp"):
                return True
    return False


def analyze_topology(raw: dict[str, Any]) -> dict[str, Any]:
    """Build normalized graph nodes, directional edges, and network anomalies."""
    namespaces = list(raw.get("namespaces") or [])
    pods_raw = raw.get("pods") or []
    services_raw = raw.get("services") or []
    endpoints_raw = raw.get("endpoints") or []
    slices_raw = raw.get("endpointslices") or []
    netpols_raw = raw.get("networkpolicies") or []
    ingresses_raw = raw.get("ingresses") or []
    gateways_raw = raw.get("gateways") or []
    httproutes_raw = raw.get("httproutes") or []

    ep_counts = _endpoint_counts(endpoints_raw, slices_raw)
    pods = [_extract_pod_info(p) for p in pods_raw]
    pods_by_ns: dict[str, list[dict[str, Any]]] = {}
    for p in pods:
        pods_by_ns.setdefault(p["namespace"], []).append(p)

    services: list[dict[str, Any]] = []
    svc_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []

    for s in services_raw:
        meta = s.get("metadata") or {}
        spec = s.get("spec") or {}
        ns = meta.get("namespace", "")
        name = meta.get("name", "")
        selector = spec.get("selector") or {}
        svc_ports = spec.get("ports") or []
        ep = ep_counts.get((ns, name), {"ready": 0, "not_ready": 0})
        svc_id = f"svc:{ns}/{name}"
        svc_node = {
            "id": svc_id,
            "kind": "Service",
            "name": name,
            "namespace": ns,
            "type": spec.get("type") or "ClusterIP",
            "cluster_ip": spec.get("clusterIP"),
            "selector": selector,
            "ports": [
                {
                    "name": p.get("name"),
                    "port": p.get("port"),
                    "targetPort": p.get("targetPort"),
                    "protocol": p.get("protocol") or "TCP",
                }
                for p in svc_ports
            ],
            "ready_endpoints": ep["ready"],
            "not_ready_endpoints": ep["not_ready"],
        }
        services.append(svc_node)
        svc_by_key[(ns, name)] = svc_node

        if selector:
            matched_pods = [p for p in pods_by_ns.get(ns, []) if matches_selector(p["labels"], selector)]
            if not matched_pods:
                anomalies.append({
                    "severity": "error",
                    "code": "zero_endpoints",
                    "resource": f"Service/{ns}/{name}",
                    "message": f"Service '{name}' selector {selector} matches 0 Pods in namespace '{ns}'.",
                })
            elif ep["ready"] == 0:
                anomalies.append({
                    "severity": "warn",
                    "code": "zero_endpoints",
                    "resource": f"Service/{ns}/{name}",
                    "message": f"Service '{name}' matches {len(matched_pods)} Pod(s) but has 0 Ready endpoints.",
                })

            for p in matched_pods:
                edge_status = "ok" if p["ready"] else "warn"
                # Check containerPort mismatch when pods explicitly declare containerPorts
                pod_ports = p["ports"]
                port_mismatch = False
                if pod_ports and svc_ports:
                    declared_nums = {pp["containerPort"] for pp in pod_ports if pp.get("containerPort") is not None}
                    declared_names = {pp["name"] for pp in pod_ports if pp.get("name")}
                    for sp in svc_ports:
                        tp = sp.get("targetPort", sp.get("port"))
                        if isinstance(tp, int) and declared_nums and tp not in declared_nums:
                            port_mismatch = True
                        elif isinstance(tp, str) and declared_names and tp not in declared_names:
                            port_mismatch = True
                if port_mismatch:
                    edge_status = "broken"
                    anomalies.append({
                        "severity": "error",
                        "code": "port_mismatch",
                        "resource": f"Service/{ns}/{name}",
                        "message": f"Service '{name}' targetPort does not match containerPort on Pod '{p['name']}'.",
                    })
                if not p["ready"]:
                    anomalies.append({
                        "severity": "warn",
                        "code": "pod_unready",
                        "resource": f"Pod/{ns}/{p['name']}",
                        "message": f"Matched Pod '{p['name']}' is not Ready (phase={p['phase']}{', ' + p['reason'] if p.get('reason') else ''}).",
                    })
                port_lbl = ", ".join(f"{sp.get('port')}→{sp.get('targetPort', sp.get('port'))}" for sp in svc_ports[:2])
                edges.append({
                    "from": svc_id,
                    "to": p["id"],
                    "kind": "service_to_pod",
                    "status": edge_status,
                    "label": port_lbl,
                })

    gateways: list[dict[str, Any]] = []
    gw_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for g in gateways_raw:
        meta = g.get("metadata") or {}
        spec = g.get("spec") or {}
        status = g.get("status") or {}
        ns = meta.get("namespace", "")
        name = meta.get("name", "")
        conds = status.get("conditions") or []
        programmed = any(c.get("type") in ("Programmed", "Ready") and c.get("status") == "True" for c in conds)
        gw_node = {
            "id": f"gw:{ns}/{name}",
            "kind": "Gateway",
            "name": name,
            "namespace": ns,
            "gatewayClassName": spec.get("gatewayClassName"),
            "listeners": len(spec.get("listeners") or []),
            "ready": programmed,
        }
        gateways.append(gw_node)
        gw_by_key[(ns, name)] = gw_node

    routes: list[dict[str, Any]] = []
    for hr in httproutes_raw:
        meta = hr.get("metadata") or {}
        spec = hr.get("spec") or {}
        status = hr.get("status") or {}
        ns = meta.get("namespace", "")
        name = meta.get("name", "")
        route_id = f"route:{ns}/{name}"
        parents = spec.get("parentRefs") or []
        backends: list[dict[str, Any]] = []
        for rule in spec.get("rules") or []:
            for br in rule.get("backendRefs") or []:
                backends.append({
                    "name": br.get("name"),
                    "namespace": br.get("namespace") or ns,
                    "port": br.get("port"),
                })

        accepted = True
        resolved_refs = True
        for ps in status.get("parents") or []:
            for cond in ps.get("conditions") or []:
                if cond.get("type") == "Accepted" and cond.get("status") == "False":
                    accepted = False
                if cond.get("type") == "ResolvedRefs" and cond.get("status") == "False":
                    resolved_refs = False
        if not accepted or not resolved_refs:
            anomalies.append({
                "severity": "error",
                "code": "route_unaccepted",
                "resource": f"HTTPRoute/{ns}/{name}",
                "message": f"HTTPRoute '{name}' condition failed (Accepted={accepted}, ResolvedRefs={resolved_refs}).",
            })

        routes.append({
            "id": route_id,
            "kind": "HTTPRoute",
            "name": name,
            "namespace": ns,
            "hostnames": spec.get("hostnames") or [],
            "accepted": accepted and resolved_refs,
            "backends": backends,
        })
        for pr in parents:
            p_ns = pr.get("namespace") or ns
            p_name = pr.get("name", "")
            gw = gw_by_key.get((p_ns, p_name))
            if gw:
                edges.append({
                    "from": gw["id"],
                    "to": route_id,
                    "kind": "gateway_to_route",
                    "status": "ok" if accepted else "broken",
                    "label": pr.get("sectionName") or "",
                })
        for b in backends:
            b_svc = svc_by_key.get((b["namespace"], b["name"] or ""))
            if b_svc:
                edges.append({
                    "from": route_id,
                    "to": b_svc["id"],
                    "kind": "route_to_service",
                    "status": "ok" if (accepted and resolved_refs) else "broken",
                    "label": f":{b.get('port')}" if b.get("port") else "",
                })
            elif b.get("name"):
                anomalies.append({
                    "severity": "error",
                    "code": "route_unaccepted",
                    "resource": f"HTTPRoute/{ns}/{name}",
                    "message": f"HTTPRoute '{name}' references missing Service '{b['namespace']}/{b['name']}'.",
                })

    for ing in ingresses_raw:
        meta = ing.get("metadata") or {}
        spec = ing.get("spec") or {}
        ns = meta.get("namespace", "")
        name = meta.get("name", "")
        ing_id = f"ing:{ns}/{name}"
        backends: list[str] = []
        for rule in spec.get("rules") or []:
            for path in (rule.get("http") or {}).get("paths") or []:
                b_svc = ((path.get("backend") or {}).get("service") or {}).get("name")
                if b_svc:
                    backends.append(b_svc)
        routes.append({
            "id": ing_id,
            "kind": "Ingress",
            "name": name,
            "namespace": ns,
            "hostnames": [r.get("host") for r in (spec.get("rules") or []) if r.get("host")],
            "accepted": True,
            "backends": [{"name": b, "namespace": ns} for b in backends],
        })
        for b_name in dict.fromkeys(backends):
            b_svc = svc_by_key.get((ns, b_name))
            if b_svc:
                edges.append({
                    "from": ing_id,
                    "to": b_svc["id"],
                    "kind": "route_to_service",
                    "status": "ok",
                    "label": "ingress",
                })

    network_policies: list[dict[str, Any]] = []
    for np_obj in netpols_raw:
        meta = np_obj.get("metadata") or {}
        spec = np_obj.get("spec") or {}
        ns = meta.get("namespace", "")
        name = meta.get("name", "")
        np_id = f"netpol:{ns}/{name}"
        pod_sel = spec.get("podSelector") or {}
        ptypes = list(spec.get("policyTypes") or [])
        if not ptypes:
            ptypes = ["Ingress"]
            if "egress" in spec:
                ptypes.append("Egress")
        ing_rules = spec.get("ingress") or []
        egr_rules = spec.get("egress") or []
        matched_pods = [p for p in pods_by_ns.get(ns, []) if matches_selector(p["labels"], pod_sel)]

        if "Ingress" in ptypes and not ing_rules:
            anomalies.append({
                "severity": "warn",
                "code": "netpol_default_deny",
                "resource": f"NetworkPolicy/{ns}/{name}",
                "message": f"NetworkPolicy '{name}' enforces default-deny Ingress on {len(matched_pods)} Pod(s).",
            })
        if "Egress" in ptypes and not egr_rules:
            anomalies.append({
                "severity": "warn",
                "code": "netpol_default_deny",
                "resource": f"NetworkPolicy/{ns}/{name}",
                "message": f"NetworkPolicy '{name}' enforces default-deny Egress (including DNS port 53) on {len(matched_pods)} Pod(s).",
            })
        elif "Egress" in ptypes and egr_rules and not _egress_allows_dns(egr_rules):
            anomalies.append({
                "severity": "error",
                "code": "netpol_dns_blocked",
                "resource": f"NetworkPolicy/{ns}/{name}",
                "message": f"NetworkPolicy '{name}' restricts Egress without allowing UDP/TCP port 53 (CoreDNS lookups will time out).",
            })

        network_policies.append({
            "id": np_id,
            "kind": "NetworkPolicy",
            "name": name,
            "namespace": ns,
            "podSelector": pod_sel,
            "policyTypes": ptypes,
            "ingressRuleCount": len(ing_rules),
            "egressRuleCount": len(egr_rules),
            "matched_pods": [p["id"] for p in matched_pods],
        })
        for p in matched_pods:
            edges.append({
                "from": np_id,
                "to": p["id"],
                "kind": "netpol_to_pod",
                "status": "policy",
                "label": "+".join(ptypes),
            })

    return {
        "namespaces": namespaces,
        "generated_at": time.time(),
        "summary": {
            "gateways": len(gateways),
            "routes": len(routes),
            "services": len(services),
            "pods": len(pods),
            "network_policies": len(network_policies),
            "anomalies": len(anomalies),
        },
        "nodes": {
            "gateways": gateways,
            "routes": routes,
            "services": services,
            "pods": pods,
            "network_policies": network_policies,
        },
        "edges": edges,
        "anomalies": anomalies,
    }


async def collect_topology(namespaces: list[str]) -> dict[str, Any]:
    """Fetch live networking objects across scenario namespaces and analyze topology."""
    clean_ns = [ns for ns in dict.fromkeys(namespaces) if ns] or ["default"]
    kinds = (
        ("pods", "pods"),
        ("services", "services"),
        ("endpoints", "endpoints"),
        ("endpointslices", "endpointslices"),
        ("networkpolicies", "networkpolicies"),
        ("ingresses", "ingresses"),
        ("gateways", "gateways.gateway.networking.k8s.io"),
        ("httproutes", "httproutes.gateway.networking.k8s.io"),
    )

    async def _fetch(key: str, k8s_kind: str, ns: str) -> tuple[str, list[dict[str, Any]]]:
        res = await cluster.kubectl(["get", k8s_kind, "-n", ns, "-o", "json"], timeout=10)
        if not res.ok or not res.out:
            return key, []
        try:
            items = json.loads(res.out).get("items") or []
            return key, [it for it in items if isinstance(it, dict)]
        except ValueError:
            return key, []

    tasks = [_fetch(key, k8s_kind, ns) for ns in clean_ns[:4] for key, k8s_kind in kinds]
    fetched = await asyncio.gather(*tasks, return_exceptions=True)

    raw: dict[str, Any] = {"namespaces": clean_ns}
    for key, _ in kinds:
        raw[key] = []
    for item in fetched:
        if isinstance(item, Exception):
            continue
        key, rows = item
        raw[key].extend(rows)

    return analyze_topology(raw)
