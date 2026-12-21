"""Active Micro-Drills (CLI Cloze, Faded Parsons, YAML Bug Hunt, Triage Reflex), Placement Diagnostic & Mistake Auto-Cards."""

from __future__ import annotations

from collections import defaultdict
import json
import random
import re
import shlex
import time
from typing import Any
import uuid

from app import curriculum, db, fsrs
from app.models import DOMAINS, ScenarioEnvelope
from app.study.content_arch import ARCH_TOPICS
from app.study.content_network import NETWORK_TOPICS
from app.study.content_storage_ts import STORAGE_TS_TOPICS
from app.study.content_workloads import WORKLOAD_TOPICS
from app.study.models import StudyTopic

_ALL_TOPICS: tuple[StudyTopic, ...] = tuple(
    sorted((*ARCH_TOPICS, *WORKLOAD_TOPICS, *NETWORK_TOPICS, *STORAGE_TS_TOPICS), key=lambda t: t.order)
)
_TOPICS_BY_ID: dict[str, StudyTopic] = {t.id: t for t in _ALL_TOPICS}

from app.models import CNCF_WEIGHTS

# --------------------------------------------------------------------------- Semantic CLI Grader


def _tokenize_cli(cmd: str) -> list[str]:
    text = str(cmd or "").strip()
    if not text:
        return []
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "kubectl":
            tok = "k"
        elif tok == "$do":
            out.extend(["--dry-run=client", "-o", "yaml"])
            i += 1
            continue
        elif tok == "$now":
            out.extend(["--force", "--grace-period=0"])
            i += 1
            continue
        elif tok == "--all-namespaces":
            tok = "-A"
        elif tok.startswith("--namespace="):
            out.extend(["-n", tok.split("=", 1)[1]])
            i += 1
            continue
        elif tok == "--namespace" and i + 1 < len(tokens):
            out.extend(["-n", tokens[i + 1]])
            i += 2
            continue
        elif tok.startswith("-") and "=" in tok and not tok.startswith("--dry-run") and not tok.startswith("--as"):
            flag, val = tok.split("=", 1)
            if flag in {"-o", "-f", "-k", "-n", "-l", "-c", "-p"}:
                out.extend([flag, val])
                i += 1
                continue
        out.append(tok)
        i += 1
    return out


_RESOURCE_ALIASES = {
    "pod": "pods",
    "po": "pods",
    "pods": "pods",
    "deploy": "deployments",
    "deployment": "deployments",
    "deployments": "deployments",
    "svc": "services",
    "service": "services",
    "services": "services",
    "netpol": "networkpolicies",
    "networkpolicy": "networkpolicies",
    "networkpolicies": "networkpolicies",
    "ns": "namespaces",
    "namespace": "namespaces",
    "namespaces": "namespaces",
    "sa": "serviceaccounts",
    "serviceaccount": "serviceaccounts",
    "serviceaccounts": "serviceaccounts",
    "cm": "configmaps",
    "configmap": "configmaps",
    "configmaps": "configmaps",
    "pv": "pv",
    "persistentvolume": "pv",
    "persistentvolumes": "pv",
    "pvc": "pvc",
    "persistentvolumeclaim": "pvc",
    "persistentvolumeclaims": "pvc",
    "sc": "storageclasses",
    "storageclass": "storageclasses",
    "storageclasses": "storageclasses",
    "no": "nodes",
    "node": "nodes",
    "nodes": "nodes",
    "ep": "endpoints",
    "endpoints": "endpoints",
    "es": "endpointslices",
    "endpointslice": "endpointslices",
    "endpointslices": "endpointslices",
    "csr": "certificatesigningrequests",
    "ds": "daemonsets",
    "daemonset": "daemonsets",
    "daemonsets": "daemonsets",
    "cj": "cronjobs",
    "cronjob": "cronjobs",
    "cronjobs": "cronjobs",
    "hr": "httproutes",
    "httproute": "httproutes",
    "httproutes": "httproutes",
}


def _canonical_token(tok: str) -> str:
    low = tok.strip().strip("\"'")
    return _RESOURCE_ALIASES.get(low, low)


def grade_cli_command(submitted: str, expected: str, blanks: list[str] | None = None) -> dict[str, Any]:
    """Semantically grade a Kubernetes/Helm/kubeadm CLI command allowing flag reorder and shortnames."""
    exp_raw = str(expected or "").strip()
    sub_raw = str(submitted or "").strip()
    if not sub_raw:
        return {
            "correct": False,
            "score": 0.0,
            "missing_tokens": _tokenize_cli(exp_raw)[:4],
            "canonical": exp_raw,
            "feedback": "Empty command — type the full CLI or fill all blanks.",
        }

    exp_tokens = [_canonical_token(t) for t in _tokenize_cli(exp_raw) if not t.startswith("#")]
    sub_tokens = [_canonical_token(t) for t in _tokenize_cli(sub_raw) if not t.startswith("#")]

    # Strip trailing pipeline hints if primary command already matches? No, keep exact tokens except pipes when optional.
    exp_head = exp_tokens[0] if exp_tokens else ""
    sub_head = sub_tokens[0] if sub_tokens else ""

    exp_counts: dict[str, int] = defaultdict(int)
    flag_placeholders: list[str] = []
    for tok in exp_tokens:
        # Ignore standalone decorative placeholders if user replaced with concrete valid token
        if tok.startswith("<") and tok.endswith(">"):
            continue
        # Handle --flag=<placeholder> by checking that the user supplied --flag=<non-empty>
        if "=" in tok and "<" in tok and ">" in tok:
            prefix, _val = tok.split("=", 1)
            if prefix.startswith("-"):
                flag_placeholders.append(prefix + "=")
            continue
        exp_counts[tok] += 1

    sub_counts: dict[str, int] = defaultdict(int)
    for tok in sub_tokens:
        sub_counts[tok] += 1

    missing: list[str] = []
    matched = 0
    total_req = sum(exp_counts.values()) + len(flag_placeholders)
    for tok, need in exp_counts.items():
        have = sub_counts.get(tok, 0)
        matched += min(need, have)
        if have < need:
            missing.append(tok)
    for prefix in flag_placeholders:
        if any(st.startswith(prefix) and len(st) > len(prefix) for st in sub_tokens):
            matched += 1
        else:
            missing.append(f"{prefix}<value>")

    # Extra check: if placeholders exist in expected (e.g., <ns>, <pod>), require >= len(exp_tokens) - 1 tokens
    placeholder_count = sum(1 for t in exp_tokens if "<" in t and ">" in t and not ("=" in t and t.startswith("-")))
    min_sub_len = max(1, total_req + max(0, placeholder_count - 1))
    length_ok = len(sub_tokens) >= min_sub_len or matched == total_req

    # Validate binary/verb mismatch cleanly
    head_ok = (exp_head == sub_head) or (exp_head == "sudo" and len(exp_tokens) > 1 and sub_head == exp_tokens[1])
    score = round(matched / max(1, total_req), 2)
    correct = head_ok and not missing and length_ok and (
        not blanks or all(_canonical_token(b) in sub_tokens or b in sub_raw for b in blanks)
    )

    if correct:
        feedback = "Exact semantic match — flag structure and resource targets verified."
    elif not head_ok:
        feedback = f"Expected primary command `{exp_head}` (got `{sub_head or 'none'}`)."
    elif missing:
        feedback = "Missing key token(s): " + ", ".join(f"`{m}`" for m in missing[:4])
    else:
        feedback = "Check positional arguments or missing placeholder values."

    return {
        "correct": bool(correct),
        "score": score,
        "missing_tokens": missing[:5],
        "canonical": exp_raw,
        "feedback": feedback,
    }


def make_faded_command(cmd: str) -> dict[str, Any]:
    """Turn a canonical command into a Level-1 Faded Cloze template masking 1-2 high-signal tokens."""
    text = str(cmd or "").strip()
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()

    # Do not split compound && / | commands weirdly — target key flags or subcommands cleanly
    masked_indices: list[int] = []
    blanks: list[dict[str, str]] = []
    priority_patterns = (
        r"^--[a-z0-9-]+(?:=.+)?$",
        r"^(?:auth|can-i|create|expose|drain|cordon|uncordon|rollout|undo|status|snapshot|restore|upgrade|apply|node|top|explain|taint|label|annotate|kustomize|template|rollback|debug)$",
        r"^-[A-Za-z]$",
    )
    skip_tokens = {"k", "kubectl", "sudo", "&&", "|", ">", "grep", "head", "tail", "awk"}
    for pat in priority_patterns:
        for idx, tok in enumerate(tokens):
            if idx == 0 or idx in masked_indices or tok in skip_tokens:
                continue
            if "<" in tok or ">" in tok:
                continue
            if len(tok) < 2 or len(tok) > 38:
                continue
            if re.match(pat, tok):
                masked_indices.append(idx)
                break
        if len(masked_indices) >= 2:
            break

    if not masked_indices and len(tokens) >= 2:
        cand = next((i for i in range(1, len(tokens)) if "<" not in tokens[i] and ">" not in tokens[i]), 1)
        masked_indices.append(cand)

    masked_indices.sort()
    rendered: list[str] = []
    for idx, tok in enumerate(tokens):
        if idx in masked_indices:
            slot = len(blanks) + 1
            hint = "flag/option" if tok.startswith("-") else "subcommand/keyword"
            blanks.append({"index": slot, "expected": tok, "hint": hint})
            rendered.append(f"___{slot}___")
        else:
            rendered.append(tok)

    return {
        "template": " ".join(rendered),
        "blanks": blanks,
        "canonical": text,
    }


# --------------------------------------------------------------------------- Curated YAML Bug Hunts (20 CKA traps)

_CURATED_BUG_HUNTS: tuple[dict[str, Any], ...] = (
    {
        "id": "bh:ca-rbac-foundations:0",
        "topic_id": "ca-rbac-foundations",
        "domain": "Cluster Architecture, Installation & Configuration",
        "title": "ClusterRole granted globally instead of single namespace",
        "prompt": "Goal: Grant ServiceAccount `ci-bot` permissions from ClusterRole `edit` ONLY inside namespace `staging`. Click the buggy line and choose the fix.",
        "lines": [
            "apiVersion: rbac.authorization.k8s.io/v1",
            "kind: ClusterRoleBinding",
            "metadata:",
            "  name: ci-bot-staging-edit",
            "  namespace: staging",
            "subjects:",
            "- kind: ServiceAccount",
            "  name: ci-bot",
            "  namespace: staging",
            "roleRef:",
            "  apiGroup: rbac.authorization.k8s.io",
            "  kind: ClusterRole",
            "  name: edit",
        ],
        "bug_line": 2,
        "options": [
            "Change `kind: ClusterRoleBinding` to `kind: RoleBinding` (keeping `roleRef.kind: ClusterRole`)",
            "Delete `namespace: staging` under `subjects[0]`",
            "Change `roleRef.kind: ClusterRole` to `roleRef.kind: User`",
        ],
        "correct_fix_index": 0,
        "explanation": "A `ClusterRoleBinding` applies across the entire cluster and ignores `metadata.namespace`. A `RoleBinding` referencing `ClusterRole/edit` scopes permissions strictly to `staging`.",
    },
    {
        "id": "bh:ca-etcd-backup-restore:0",
        "topic_id": "ca-etcd-backup-restore",
        "domain": "Cluster Architecture, Installation & Configuration",
        "title": "Restored etcd Pod ignores new snapshot data",
        "prompt": "After `etcdutl snapshot restore ... --data-dir=/var/lib/etcd-restored`, static Pod `etcd` still boots with old cluster data. Spot the broken line.",
        "lines": [
            "spec:",
            "  containers:",
            "  - command:",
            "    - etcd",
            "    - --data-dir=/var/lib/etcd",
            "    volumeMounts:",
            "    - mountPath: /var/lib/etcd",
            "      name: etcd-data",
            "  volumes:",
            "  - hostPath:",
            "      path: /var/lib/etcd",
            "      type: DirectoryOrCreate",
            "    name: etcd-data",
        ],
        "bug_line": 11,
        "options": [
            "Update `volumes[].hostPath.path` to `/var/lib/etcd-restored`",
            "Change `type: DirectoryOrCreate` to `type: EmptyDir`",
            "Change `name: etcd-data` to `name: kube-apiserver`",
        ],
        "correct_fix_index": 0,
        "explanation": "Pointing `hostPath.path` to `/var/lib/etcd-restored` mounts the offline restored member directory at `/var/lib/etcd` inside the container without overwriting live host locks.",
    },
    {
        "id": "bh:ca-kubeadm-upgrades:0",
        "topic_id": "ca-kubeadm-upgrades",
        "domain": "Cluster Architecture, Installation & Configuration",
        "title": "Worker node upgrade fails with controlplane command",
        "prompt": "Spot the line in this worker node upgrade runbook that breaks on `node01`.",
        "lines": [
            "# Executed on workstation:",
            "kubectl drain node01 --ignore-daemonsets --delete-emptydir-data",
            "# SSH to node01:",
            "sudo apt-mark unhold kubeadm && sudo apt-get update",
            "sudo apt-get install -y kubeadm=1.34.0-*",
            "sudo kubeadm upgrade apply v1.34.0",
            "sudo apt-mark unhold kubelet kubectl && sudo apt-get install -y kubelet=1.34.0-* kubectl=1.34.0-*",
            "sudo apt-mark hold kubeadm kubelet kubectl",
            "sudo systemctl daemon-reload && sudo systemctl restart kubelet",
        ],
        "bug_line": 6,
        "options": [
            "Replace `sudo kubeadm upgrade apply v1.34.0` with `sudo kubeadm upgrade node`",
            "Remove `--ignore-daemonsets` from `kubectl drain`",
            "Skip `sudo systemctl restart kubelet` on workers",
        ],
        "correct_fix_index": 0,
        "explanation": "`kubeadm upgrade apply` is reserved exclusively for the FIRST controlplane node. Secondary controlplanes and all worker nodes run `sudo kubeadm upgrade node`.",
    },
    {
        "id": "bh:ca-kustomize-overlays:0",
        "topic_id": "ca-kustomize-overlays",
        "domain": "Cluster Architecture, Installation & Configuration",
        "title": "Kustomize deployment command fails with no matches for kind",
        "prompt": "Team CI fails with `no matches for kind \"Kustomization\"` when applying `overlays/prod`. Identify the broken step.",
        "lines": [
            "# overlays/prod/kustomization.yaml is valid:",
            "# apiVersion: kustomize.config.k8s.io/v1beta1",
            "# kind: Kustomization",
            "kubectl kustomize overlays/prod > /tmp/preview.yaml",
            "kubectl diff -k overlays/prod",
            "kubectl apply -f overlays/prod/kustomization.yaml",
            "kubectl rollout status deploy/prod-web -n prod",
        ],
        "bug_line": 6,
        "options": [
            "Replace `kubectl apply -f overlays/prod/kustomization.yaml` with `kubectl apply -k overlays/prod`",
            "Change `kind: Kustomization` to `apiVersion: apps/v1`",
            "Pass `--dry-run=client` before `rollout status`",
        ],
        "correct_fix_index": 0,
        "explanation": "`-f` sends the raw `Kustomization` file straight to kube-apiserver (which rejects it); directory Kustomize overlays require `-k overlays/prod`.",
    },
    {
        "id": "bh:wl-taints-affinity:0",
        "topic_id": "wl-taints-affinity",
        "domain": "Workloads & Scheduling",
        "title": "Pod stays Pending despite matching control-plane taint",
        "prompt": "Node `controlplane` has taint `node-role.kubernetes.io/control-plane:NoSchedule`. Why is this Pod still `Pending`?",
        "lines": [
            "apiVersion: v1",
            "kind: Pod",
            "metadata:",
            "  name: monitor-agent",
            "spec:",
            "  tolerations:",
            "  - key: node-role.kubernetes.io/control-plane",
            "    operator: Equal",
            "    effect: NoSchedule",
            "  containers:",
            "  - name: agent",
            "    image: busybox:1.36",
        ],
        "bug_line": 8,
        "options": [
            "Use `operator: Exists` (since taint value is empty and no `value:` field is provided)",
            "Change `effect: NoSchedule` to `effect: PreferNoSchedule`",
            "Move `tolerations:` inside `containers[0]`",
        ],
        "correct_fix_index": 0,
        "explanation": "Default `operator: Equal` requires `value:` to match verbatim; control-plane taints normally omit a value, so use `operator: Exists` (or explicit `value: \"\"`).",
    },
    {
        "id": "bh:wl-capacity-qos-monitoring:0",
        "topic_id": "wl-capacity-qos-monitoring",
        "domain": "Workloads & Scheduling",
        "title": "Pod drops from Guaranteed to Burstable QoS",
        "prompt": "Spec asks for `qosClass: Guaranteed` for an app+sidecar Pod. Which line breaks Guaranteed QoS?",
        "lines": [
            "spec:",
            "  containers:",
            "  - name: app",
            "    image: nginx:1.27-alpine",
            "    resources:",
            "      requests: { cpu: 100m, memory: 128Mi }",
            "      limits:   { cpu: 100m, memory: 128Mi }",
            "  - name: log-shipper",
            "    image: busybox:1.36",
            "    resources:",
            "      requests: { cpu: 50m, memory: 32Mi }",
            "      limits:   { memory: 32Mi }",
        ],
        "bug_line": 12,
        "options": [
            "Set `cpu: 50m` in `limits:` on `log-shipper` so EVERY container has equal CPU & memory `requests == limits`",
            "Remove `requests` from `app` completely",
            "Set `qosClass: Guaranteed` explicitly under `spec:`",
        ],
        "correct_fix_index": 0,
        "explanation": "`Guaranteed` QoS is auto-computed and requires EVERY container (and initContainer) to declare BOTH CPU and memory with identical `requests == limits`.",
    },
    {
        "id": "bh:wl-daemonsets-jobs-cron:0",
        "topic_id": "wl-daemonsets-jobs-cron",
        "domain": "Workloads & Scheduling",
        "title": "CronJob Pod template fails validation on apply",
        "prompt": "`kubectl apply` rejects this CronJob spec immediately. Click the invalid Pod template line.",
        "lines": [
            "apiVersion: batch/v1",
            "kind: CronJob",
            "metadata:",
            "  name: nightly-audit",
            "spec:",
            "  schedule: \"0 2 * * *\"",
            "  jobTemplate:",
            "    spec:",
            "      template:",
            "        spec:",
            "          restartPolicy: Always",
            "          containers:",
            "          - name: audit",
            "            image: busybox:1.36",
        ],
        "bug_line": 11,
        "options": [
            "Change `restartPolicy: Always` to `OnFailure` or `Never` (Jobs disallow `Always`)",
            "Change `schedule` to `\"* * * * *\"`",
            "Set `concurrencyPolicy: Always`",
        ],
        "correct_fix_index": 0,
        "explanation": "Kubernetes `Job` / `CronJob` Pod templates only allow `restartPolicy: OnFailure` or `Never` — `Always` (Deployment default) is invalid.",
    },
    {
        "id": "bh:wl-deployments-rollouts:0",
        "topic_id": "wl-deployments-rollouts",
        "domain": "Workloads & Scheduling",
        "title": "Deployment selector mismatch stalls apply",
        "prompt": "Identify why the API server rejects this Deployment manifest.",
        "lines": [
            "apiVersion: apps/v1",
            "kind: Deployment",
            "metadata:",
            "  name: payments-api",
            "spec:",
            "  replicas: 2",
            "  selector:",
            "    matchLabels:",
            "      app: payments",
            "  template:",
            "    metadata:",
            "      labels:",
            "        app: web-frontend",
            "    spec:",
            "      containers: [{ name: api, image: nginx:1.27 }]",
        ],
        "bug_line": 13,
        "options": [
            "Align `template.metadata.labels.app: payments` so `template` labels satisfy `spec.selector.matchLabels`",
            "Remove `spec.selector` from Deployment",
            "Change `kind: Deployment` to `kind: Pod`",
        ],
        "correct_fix_index": 0,
        "explanation": "Every `Deployment` requires `spec.template.metadata.labels` to match `spec.selector.matchLabels` (and note `spec.selector` is immutable after creation).",
    },
    {
        "id": "bh:sn-services-endpoints:0",
        "topic_id": "sn-services-endpoints",
        "domain": "Services & Networking",
        "title": "Service has zero Ready Endpoints",
        "prompt": "`k get endpointslices -l kubernetes.io/service-name=api-svc` shows 0 endpoints even though Deployment Pods (`labels: tier=backend, app=orders`) are `Running 1/1`.",
        "lines": [
            "apiVersion: v1",
            "kind: Service",
            "metadata:",
            "  name: api-svc",
            "spec:",
            "  type: ClusterIP",
            "  selector:",
            "    app: api-svc",
            "  ports:",
            "  - port: 80",
            "    targetPort: 8080",
        ],
        "bug_line": 8,
        "options": [
            "Change `spec.selector` to `app: orders` (matching actual Pod labels — `k create svc` trap!)",
            "Change `type: ClusterIP` to `NodePort`",
            "Swap `port: 80` and `targetPort: 8080`",
        ],
        "correct_fix_index": 0,
        "explanation": "`kubectl create service` blindly hardcodes `selector: {app: <svc-name>}`; always inspect `k get pods --show-labels` (or use `k expose deploy`) so selectors match.",
    },
    {
        "id": "bh:sn-gateway-traffic-split:0",
        "topic_id": "sn-gateway-traffic-split",
        "domain": "Services & Networking",
        "title": "Canary HTTPRoute sends 0% traffic to v2 despite weight: 20",
        "prompt": "Both `web-v1` and `web-v2` Services exist, yet `web-v2` receives 0 requests. Find the structural HTTPRoute trap.",
        "lines": [
            "apiVersion: gateway.networking.k8s.io/v1",
            "kind: HTTPRoute",
            "metadata:",
            "  name: web-split",
            "spec:",
            "  parentRefs: [{ name: web-gw }]",
            "  rules:",
            "  - backendRefs:",
            "    - { name: web-v1, port: 80, weight: 80 }",
            "  - backendRefs:",
            "    - { name: web-v2, port: 80, weight: 20 }",
        ],
        "bug_line": 10,
        "options": [
            "Remove `- backendRefs:` on line 10 so both `web-v1` and `web-v2` share the SAME `rules[0].backendRefs[]` array",
            "Set `weight: 100` on `web-v1`",
            "Move `weight` under `parentRefs`",
        ],
        "correct_fix_index": 0,
        "explanation": "Weighted splitting works ONLY across entries inside ONE `rules[].backendRefs[]` list; putting `web-v2` in a second rule makes the first unconditional rule swallow 100% of traffic.",
    },
    {
        "id": "bh:sn-gateway-api-core:0",
        "topic_id": "sn-gateway-api-core",
        "domain": "Services & Networking",
        "title": "Cross-namespace HTTPRoute shows ResolvedRefs: False (RefNotPermitted)",
        "prompt": "Route in namespace `web` forwards `/orders` to Service `orders-svc` in namespace `orders`. Spot what rejects the cross-namespace ReferenceGrant.",
        "lines": [
            "apiVersion: gateway.networking.k8s.io/v1beta1",
            "kind: ReferenceGrant",
            "metadata:",
            "  name: allow-orders",
            "  namespace: web",
            "spec:",
            "  from:",
            "  - group: gateway.networking.k8s.io",
            "    kind: HTTPRoute",
            "    namespace: web",
            "  to:",
            "  - group: \"\"",
            "    kind: Service",
        ],
        "bug_line": 5,
        "options": [
            "Move `ReferenceGrant` into `metadata.namespace: orders` (the TARGET Service's namespace)",
            "Set `to[0].group: apps`",
            "Change `from[0].namespace` to `orders`",
        ],
        "correct_fix_index": 0,
        "explanation": "A `ReferenceGrant` MUST reside inside the target object's namespace (`orders`) so target owners explicitly authorize external `HTTPRoute`s from `web`.",
    },
    {
        "id": "bh:sn-networkpolicies:0",
        "topic_id": "sn-networkpolicies",
        "domain": "Services & Networking",
        "title": "NetworkPolicy unintended OR vs AND rule allows extra traffic",
        "prompt": "Intent: allow Ingress ONLY from Pods labeled `role=api` INSIDE namespaces labeled `env=prod`. Why does this policy allow ALL pods in any `env=prod` namespace AND `role=api` from any namespace?",
        "lines": [
            "spec:",
            "  podSelector:",
            "    matchLabels: { app: db }",
            "  policyTypes: [Ingress]",
            "  ingress:",
            "  - from:",
            "    - namespaceSelector:",
            "        matchLabels: { env: prod }",
            "    - podSelector:",
            "        matchLabels: { role: api }",
        ],
        "bug_line": 9,
        "options": [
            "Remove the leading `- ` before `podSelector:` so both selectors share ONE `from[]` item (logical AND)",
            "Remove `policyTypes: [Ingress]`",
            "Move `podSelector` under `egress:`",
        ],
        "correct_fix_index": 0,
        "explanation": "Two `- ` items inside `from[]` evaluate as **OR**; a single object (`- namespaceSelector: ...` + indented `podSelector: ...` without `- `) evaluates as **AND**.",
    },
    {
        "id": "bh:st-pv-pvc-binding:0",
        "topic_id": "st-pv-pvc-binding",
        "domain": "Storage",
        "title": "PVC remains Pending despite Available matching PV",
        "prompt": "PV `data-pv` has `capacity: 5Gi`, `accessModes: [ReadWriteOnce]`, `storageClassName: manual`. Why does `app-pvc` stay `Pending`?",
        "lines": [
            "apiVersion: v1",
            "kind: PersistentVolumeClaim",
            "metadata:",
            "  name: app-pvc",
            "spec:",
            "  accessModes: [ReadWriteMany]",
            "  storageClassName: manual",
            "  resources:",
            "    requests:",
            "      storage: 2Gi",
        ],
        "bug_line": 6,
        "options": [
            "Change `accessModes: [ReadWriteMany]` to `[ReadWriteOnce]` to match the PV's supported mode",
            "Change `storage: 2Gi` to `storage: 10Gi`",
            "Add `hostPath: /mnt/data` directly on the PVC",
        ],
        "correct_fix_index": 0,
        "explanation": "A PVC binds to a PV when `storageClassName` matches, requested storage <= PV capacity, AND requested `accessModes` are a subset of the PV's `accessModes`.",
    },
    {
        "id": "bh:st-storageclass-dynamic:0",
        "topic_id": "st-storageclass-dynamic",
        "domain": "Storage",
        "title": "PVC live resize rejected by StorageClass",
        "prompt": "Patching `app-pvc` from `2Gi` to `5Gi` errors: `only dynamically provisioned pvc can be resized and the storageclass that provisions the pvc must support resize`.",
        "lines": [
            "apiVersion: storage.k8s.io/v1",
            "kind: StorageClass",
            "metadata:",
            "  name: fast-csi",
            "provisioner: csi.local.io",
            "volumeBindingMode: WaitForFirstConsumer",
            "reclaimPolicy: Retain",
            "allowVolumeExpansion: false",
        ],
        "bug_line": 8,
        "options": [
            "Patch `allowVolumeExpansion: true` on the `StorageClass` before resizing the PVC",
            "Change `volumeBindingMode` to `Immediate`",
            "Change `reclaimPolicy` to `Delete`",
        ],
        "correct_fix_index": 0,
        "explanation": "StorageClass expansion requires `allowVolumeExpansion: true` — editing PVC `spec.resources.requests.storage` upward fails until enabled on the StorageClass.",
    },
    {
        "id": "bh:ts-controlplane-failures:0",
        "topic_id": "ts-controlplane-failures",
        "domain": "Troubleshooting",
        "title": "Control-plane apiserver crashes after etcd port typo",
        "prompt": "After editing `/etc/kubernetes/manifests/kube-apiserver.yaml`, `kubectl` prints `connection refused 6443` and `crictl ps -a` shows `kube-apiserver` Exited.",
        "lines": [
            "spec:",
            "  containers:",
            "  - command:",
            "    - kube-apiserver",
            "    - --etcd-cafile=/etc/kubernetes/pki/etcd/ca.crt",
            "    - --etcd-certfile=/etc/kubernetes/pki/apiserver-etcd-client.crt",
            "    - --etcd-keyfile=/etc/kubernetes/pki/apiserver-etcd-client.key",
            "    - --etcd-servers=https://127.0.0.1:2380",
            "    - --secure-port=6443",
        ],
        "bug_line": 8,
        "options": [
            "Fix `--etcd-servers=https://127.0.0.1:2379` (2379 is etcd client port; 2380 is peer port!)",
            "Change `--secure-port=6443` to `8080`",
            "Delete `--etcd-cafile` flag",
        ],
        "correct_fix_index": 0,
        "explanation": "Classic CKA control-plane fault: etcd listens for client requests from `kube-apiserver` on `:2379`, whereas `:2380` is peer-to-peer Raft traffic.",
    },
    {
        "id": "bh:ts-service-dns-debug:0",
        "topic_id": "ts-service-dns-debug",
        "domain": "Troubleshooting",
        "title": "hostNetwork Pod fails to resolve internal ClusterIP Services",
        "prompt": "A DaemonSet Pod with `hostNetwork: true` resolves external DNS, but `nslookup api-svc.web.svc.cluster.local` fails with NXDOMAIN.",
        "lines": [
            "apiVersion: v1",
            "kind: Pod",
            "metadata:",
            "  name: host-probe",
            "spec:",
            "  hostNetwork: true",
            "  dnsPolicy: ClusterFirst",
            "  containers:",
            "  - name: net",
            "    image: curlimages/curl:8.10.1",
        ],
        "bug_line": 7,
        "options": [
            "Change `dnsPolicy: ClusterFirst` to `dnsPolicy: ClusterFirstWithHostNet`",
            "Remove `hostNetwork: true` unconditionally",
            "Set `dnsPolicy: None` with no `dnsConfig`",
        ],
        "correct_fix_index": 0,
        "explanation": "With `hostNetwork: true`, Kubernetes ignores standard `ClusterFirst` and falls back to the node's `/etc/resolv.conf` unless `dnsPolicy: ClusterFirstWithHostNet` is set.",
    },
    {
        "id": "bh:ts-node-kubelet-systemd:0",
        "topic_id": "ts-node-kubelet-systemd",
        "domain": "Troubleshooting",
        "title": "Worker node NotReady after kubeconfig server mistake",
        "prompt": "`ssh node02 'sudo journalctl -u kubelet -n 10'` shows `dial tcp 127.0.0.1:6443: connect: connection refused`. Inspect `/etc/kubernetes/kubelet.conf`.",
        "lines": [
            "apiVersion: v1",
            "kind: Config",
            "clusters:",
            "- cluster:",
            "    certificate-authority-data: LS0t...",
            "    server: https://127.0.0.1:6443",
            "  name: default-cluster",
            "contexts:",
            "- context: { cluster: default-cluster, user: default-auth }",
        ],
        "bug_line": 6,
        "options": [
            "Update `server:` to the real controlplane API IP (`https://192.168.x.x:6443`) and run `sudo systemctl restart kubelet`",
            "Delete `certificate-authority-data` on `node02`",
            "Move `/etc/kubernetes/kubelet.conf` to `/etc/kubernetes/manifests/`",
        ],
        "correct_fix_index": 0,
        "explanation": "Worker nodes do not run `kube-apiserver` locally; pointing `kubelet.conf` `server:` to `127.0.0.1:6443` breaks API registration and makes the node `NotReady`.",
    },
    {
        "id": "bh:ts-staticpods-crictl:0",
        "topic_id": "ts-staticpods-crictl",
        "domain": "Troubleshooting",
        "title": "Static Pod backup file inside manifests directory causes crash loop",
        "prompt": "Why does `etcd` fail to bind port 2379 right after you backed up the manifest?",
        "lines": [
            "# Command history on controlplane:",
            "sudo cp /etc/kubernetes/manifests/etcd.yaml /etc/kubernetes/manifests/etcd.yaml.bak",
            "sudo vim /etc/kubernetes/manifests/etcd.yaml",
            "sudo crictl ps -a | grep etcd",
            "sudo journalctl -u kubelet -n 20 --no-pager",
        ],
        "bug_line": 2,
        "options": [
            "Move backups OUTSIDE `/etc/kubernetes/manifests/` (e.g., `/tmp/etcd.yaml.bak`) because kubelet loads every YAML file inside `staticPodPath`",
            "Rename `.yaml.bak` to `.yml` inside `/etc/kubernetes/manifests/`",
            "Disable kubelet with `systemctl stop kubelet`",
        ],
        "correct_fix_index": 0,
        "explanation": "Kubelet parses *all* manifest files inside `staticPodPath` regardless of `.bak` extensions, attempting to spawn a duplicate static Pod that collides on host ports.",
    },
    {
        "id": "bh:ca-cri-runtimes-prep:0",
        "topic_id": "ca-cri-runtimes-prep",
        "domain": "Cluster Architecture, Installation & Configuration",
        "title": "containerd cgroup driver mismatch crashes static Pods",
        "prompt": "After generating `/etc/containerd/config.toml` via `containerd config default`, kubelet logs cgroup errors and `kube-apiserver` keeps restarting.",
        "lines": [
            "[plugins.\"io.containerd.grpc.v1.cri\".containerd.runtimes.runc]",
            "  runtime_type = \"io.containerd.runc.v2\"",
            "  [plugins.\"io.containerd.grpc.v1.cri\".containerd.runtimes.runc.options]",
            "    BinaryName = \"\"",
            "    SystemdCgroup = false",
            "    Root = \"\"",
        ],
        "bug_line": 5,
        "options": [
            "Set `SystemdCgroup = true` and run `sudo systemctl restart containerd kubelet`",
            "Change `runtime_type` to `cri-dockerd`",
            "Delete `/etc/containerd/config.toml` while kubelet runs",
        ],
        "correct_fix_index": 0,
        "explanation": "Modern systemd distros run `kubelet` with `cgroupDriver: systemd`; containerd MUST set `SystemdCgroup = true` so both use the same cgroup hierarchy.",
    },
    {
        "id": "bh:ca-ha-controlplane-security:0",
        "topic_id": "ca-ha-controlplane-security",
        "domain": "Cluster Architecture, Installation & Configuration",
        "title": "EncryptionConfiguration stores new Secrets in plaintext etcd",
        "prompt": "Why does writing a new Secret still save unencrypted JSON inside etcd despite `--encryption-provider-config`?",
        "lines": [
            "apiVersion: apiserver.config.k8s.io/v1",
            "kind: EncryptionConfiguration",
            "resources:",
            "- resources: [\"secrets\"]",
            "  providers:",
            "  - identity: {}",
            "  - aescbc:",
            "      keys:",
            "      - name: key1",
            "        secret: MTIzNDU2Nzg5MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTI=",
        ],
        "bug_line": 6,
        "options": [
            "Move `aescbc:` FIRST in `providers:` and keep `identity: {}` LAST as read fallback",
            "Remove `secrets` from `resources:`",
            "Rename `aescbc` to `base64`",
        ],
        "correct_fix_index": 0,
        "explanation": "Kubernetes always encrypts writes using the FIRST provider listed under `providers:`; placing `identity: {}` first bypasses encryption completely.",
    },
    {
        "id": "bh:st-csi-snapshots-modes:0",
        "topic_id": "st-csi-snapshots-modes",
        "domain": "Storage",
        "title": "Restored PVC ignores VolumeSnapshot dataSource",
        "prompt": "A cloned PVC fails admission when restoring from `VolumeSnapshot/db-snap-01`. Spot the missing or broken line.",
        "lines": [
            "apiVersion: v1",
            "kind: PersistentVolumeClaim",
            "metadata:",
            "  name: db-restore-pvc",
            "spec:",
            "  accessModes: [\"ReadWriteOnce\"]",
            "  storageClassName: csi-sc",
            "  dataSource:",
            "    kind: VolumeSnapshot",
            "    name: db-snap-01",
            "  resources:",
            "    requests: { storage: 5Gi }",
        ],
        "bug_line": 8,
        "options": [
            "Add `apiGroup: snapshot.storage.k8s.io` inside `spec.dataSource`",
            "Move `dataSource:` inside `metadata:`",
            "Change `kind: VolumeSnapshot` to `PersistentVolume`",
        ],
        "correct_fix_index": 0,
        "explanation": "Restoring a PVC from a CSI snapshot requires `apiGroup: snapshot.storage.k8s.io` inside `spec.dataSource` alongside `kind: VolumeSnapshot` and `name`.",
    },
    {
        "id": "bh:ts-storage-node-pressure:0",
        "topic_id": "ts-storage-node-pressure",
        "domain": "Troubleshooting",
        "title": "RWO Deployment rollout deadlocks with Multi-Attach error",
        "prompt": "After bumping an image tag, the new Pod stays `ContainerCreating` with `Multi-Attach error for volume`. Click the Deployment strategy root cause.",
        "lines": [
            "apiVersion: apps/v1",
            "kind: Deployment",
            "metadata:",
            "  name: stateful-worker",
            "spec:",
            "  replicas: 1",
            "  strategy:",
            "    type: RollingUpdate",
            "  template:",
            "    spec:",
            "      volumes:",
            "      - name: data",
            "        persistentVolumeClaim: { claimName: rwo-disk-pvc }",
        ],
        "bug_line": 8,
        "options": [
            "Change `strategy.type: RollingUpdate` to `strategy.type: Recreate` so the old Pod releases the RWO disk first",
            "Increase `replicas: 2` on the Deployment",
            "Delete the `StorageClass` while Pods are running",
        ],
        "correct_fix_index": 0,
        "explanation": "Default `RollingUpdate` (`maxSurge: 1`) tries starting the new Pod before stopping the old Pod holding the `ReadWriteOnce` block disk.",
    },
    # --- Additional curated bug hunts for high-yield topics ---
    {
        "id": "bh:wl-hpa-autoscaling:0",
        "topic_id": "wl-hpa-autoscaling",
        "domain": "Workloads & Scheduling",
        "title": "HPA reports <unknown> CPU utilization",
        "prompt": "`kubectl get hpa` stays at `<unknown>/70%` even though metrics-server is Healthy. Click the line causing HPA to fail calculation.",
        "lines": [
            "apiVersion: apps/v1",
            "kind: Deployment",
            "metadata:",
            "  name: api",
            "spec:",
            "  template:",
            "    spec:",
            "      containers:",
            "      - name: web",
            "        image: nginx:1.27-alpine",
            "        resources:",
            "          limits:",
            "            cpu: 200m",
        ],
        "bug_line": 12,
        "options": [
            "Add `resources.requests.cpu` (e.g., `50m`) because HPA computes utilization percentage against CPU requests",
            "Remove `resources.limits.cpu` entirely",
            "Change `minReplicas` on the HPA to `0`",
        ],
        "correct_fix_index": 0,
        "explanation": "CPU-utilization HPAs divide actual usage by `resources.requests.cpu`; without requests, utilization stays `<unknown>`.",
    },
    {
        "id": "bh:wl-resources-quotas:0",
        "topic_id": "wl-resources-quotas",
        "domain": "Workloads & Scheduling",
        "title": "ReplicaSet fails to create Pods under ResourceQuota",
        "prompt": "A Deployment creates 0 Pods with `forbidden: failed quota: must specify limits.cpu,requests.memory`. Click the missing block location.",
        "lines": [
            "apiVersion: apps/v1",
            "kind: Deployment",
            "metadata:",
            "  name: billing",
            "spec:",
            "  template:",
            "    spec:",
            "      containers:",
            "      - name: app",
            "        image: nginx:1.27-alpine",
            "        env:",
            "        - name: MODE",
            "          value: prod",
        ],
        "bug_line": 9,
        "options": [
            "Add explicit `resources.requests` and `resources.limits` on the container (or configure a namespace `LimitRange` default)",
            "Delete the `Deployment` selector",
            "Set `imagePullPolicy: Always`",
        ],
        "correct_fix_index": 0,
        "explanation": "Once a namespace `ResourceQuota` tracks `requests.*` or `limits.*`, every new Pod must declare those fields (directly or via `LimitRange`).",
    },
    {
        "id": "bh:wl-sidecars-security:0",
        "topic_id": "wl-sidecars-security",
        "domain": "Workloads & Scheduling",
        "title": "Native sidecar blocks app container forever",
        "prompt": "Pod stays `Init:0/1` because the `log-shipper` helper runs `tail -F` and never exits. Click the line causing it to behave like a blocking initContainer.",
        "lines": [
            "apiVersion: v1",
            "kind: Pod",
            "metadata:",
            "  name: web",
            "spec:",
            "  initContainers:",
            "  - name: log-shipper",
            "    image: busybox:1.36",
            "    restartPolicy: OnFailure",
            "    command: ['sh', '-c', 'tail -F /logs/app.log']",
            "  containers:",
            "  - name: app",
            "    image: nginx:1.27-alpine",
        ],
        "bug_line": 9,
        "options": [
            "Set `restartPolicy: Always` on the `initContainer` to mark it as a Kubernetes native sidecar",
            "Move `app` into `initContainers`",
            "Remove `command` from `log-shipper`",
        ],
        "correct_fix_index": 0,
        "explanation": "In Kubernetes v1.29+, native sidecars are `initContainers` with `restartPolicy: Always`; any other policy blocks main containers until exit 0.",
    },
    {
        "id": "bh:wl-stateful-ha-pdb:0",
        "topic_id": "wl-stateful-ha-pdb",
        "domain": "Workloads & Scheduling",
        "title": "PodDisruptionBudget blocks kubectl drain forever",
        "prompt": "`kubectl drain node01` hangs with `Cannot evict pod as it would violate the pod's disruption budget`. Click the misconfigured line.",
        "lines": [
            "apiVersion: policy/v1",
            "kind: PodDisruptionBudget",
            "metadata:",
            "  name: api-pdb",
            "spec:",
            "  minAvailable: 2",
            "  selector:",
            "    matchLabels:",
            "      app: api  # Deployment has replicas: 2",
        ],
        "bug_line": 6,
        "options": [
            "Set `minAvailable: 1` (or `maxUnavailable: 1`) so one replica may be evicted during drains",
            "Remove `spec.selector` so it protects nothing",
            "Set `minAvailable: 3`",
        ],
        "correct_fix_index": 0,
        "explanation": "`minAvailable` equal to total replicas allows zero voluntary disruptions, permanently blocking `kubectl drain`.",
    },
    {
        "id": "bh:sn-ingress-deep-dive:0",
        "topic_id": "sn-ingress-deep-dive",
        "domain": "Services & Networking",
        "title": "Ingress returns 404 due to invalid pathType",
        "prompt": "Ingress rules with prefix `/api` reject or fail to route requests to `api-svc`. Click the buggy line.",
        "lines": [
            "apiVersion: networking.k8s.io/v1",
            "kind: Ingress",
            "metadata:",
            "  name: portal",
            "spec:",
            "  ingressClassName: nginx",
            "  rules:",
            "  - http:",
            "      paths:",
            "      - path: /api",
            "        pathType: Exact",
            "        backend:",
            "          service: { name: api-svc, port: { number: 80 } }",
        ],
        "bug_line": 11,
        "options": [
            "Change `pathType: Exact` to `pathType: Prefix` so `/api/v1/users` matches",
            "Change `path: /api` to `path: api` (remove leading slash)",
            "Remove `ingressClassName`",
        ],
        "correct_fix_index": 0,
        "explanation": "`Exact` matches only `/api` verbatim; use `Prefix` to route sub-paths like `/api/v1`.",
    },
    {
        "id": "bh:sn-ingress-to-gateway:0",
        "topic_id": "sn-ingress-to-gateway",
        "domain": "Services & Networking",
        "title": "HTTPRoute Rejected because parentRef listener does not match",
        "prompt": "Migrated HTTPRoute shows `Accepted=False` (`NoMatchingParent`). Click the line referencing the wrong Gateway listener.",
        "lines": [
            "apiVersion: gateway.networking.k8s.io/v1",
            "kind: HTTPRoute",
            "metadata:",
            "  name: web-route",
            "spec:",
            "  parentRefs:",
            "  - name: edge-gw",
            "    sectionName: https",
            "  rules:",
            "  - backendRefs:",
            "    - { name: web-svc, port: 80 }",
        ],
        "bug_line": 8,
        "options": [
            "Change `sectionName: https` to `http` (or omit `sectionName`) when attaching to an HTTP listener on port 80",
            "Change `name: edge-gw` to `web-svc`",
            "Remove `backendRefs`",
        ],
        "correct_fix_index": 0,
        "explanation": "If `parentRefs[].sectionName` names a listener that doesn't exist (or mismatches protocol/hostname), the route is rejected with `NoMatchingParent`.",
    },
    {
        "id": "bh:st-configmap-secret-vols:0",
        "topic_id": "st-configmap-secret-vols",
        "domain": "Storage",
        "title": "Mounted ConfigMap updates never propagate to Pod",
        "prompt": "After updating ConfigMap `app-cfg`, running Pods never see the new `app.conf` contents even after 5 minutes. Click the line preventing auto-sync.",
        "lines": [
            "volumeMounts:",
            "- name: cfg-vol",
            "  mountPath: /etc/app/app.conf",
            "  subPath: app.conf",
            "volumes:",
            "- name: cfg-vol",
            "  configMap:",
            "    name: app-cfg",
        ],
        "bug_line": 4,
        "options": [
            "Remove `subPath` (mount the directory `/etc/app`) or trigger `kubectl rollout restart` after editing ConfigMap",
            "Change `configMap` to `emptyDir`",
            "Add `readOnly: false`",
        ],
        "correct_fix_index": 0,
        "explanation": "Classic CKA trap: kubelet does NOT automatically update ConfigMap/Secret files mounted with `subPath`.",
    },
    {
        "id": "bh:ca-helm-lifecycle:0",
        "topic_id": "ca-helm-lifecycle",
        "domain": "Cluster Architecture, Installation & Configuration",
        "title": "Helm upgrade fails to read custom values file",
        "prompt": "Release `web` upgraded with default replicas instead of the values in `prod.yaml`. Click the buggy CLI invocation.",
        "lines": [
            "helm upgrade --install web ./chart \\",
            "  --namespace app \\",
            "  --create-namespace \\",
            "  --set prod.yaml",
        ],
        "bug_line": 4,
        "options": [
            "Replace `--set prod.yaml` with `-f prod.yaml` (or `--values prod.yaml`)",
            "Remove `--create-namespace`",
            "Replace `upgrade` with `template`",
        ],
        "correct_fix_index": 0,
        "explanation": "`--set` expects `key=value` pairs; pass YAML files with `-f` / `--values`.",
    },
    {
        "id": "bh:ts-pod-crash-image:0",
        "topic_id": "ts-pod-crash-image",
        "domain": "Troubleshooting",
        "title": "Pod enters CrashLoopBackOff with exit code 0",
        "prompt": "A utility `busybox` Pod exits immediately with `Completed` then `CrashLoopBackOff`. Click the line causing it to stop.",
        "lines": [
            "apiVersion: v1",
            "kind: Pod",
            "metadata:",
            "  name: debug-box",
            "spec:",
            "  containers:",
            "  - name: box",
            "    image: busybox:1.36",
            "    command: ['echo', 'hello']",
        ],
        "bug_line": 9,
        "options": [
            "Replace `['echo', 'hello']` with a long-running foreground command like `['sleep', '3600']`",
            "Increase `memory` limit to `2Gi`",
            "Change `restartPolicy` to `Always`",
        ],
        "correct_fix_index": 0,
        "explanation": "With default `restartPolicy: Always`, any container whose PID 1 finishes immediately gets restarted in a `CrashLoopBackOff`.",
    },
    {
        "id": "bh:ts-probes-config-init:0",
        "topic_id": "ts-probes-config-init",
        "domain": "Troubleshooting",
        "title": "Liveness probe kills healthy slow-starting Pod",
        "prompt": "Java app needs 35s to boot, yet kubelet kills it at 15s repeatedly. Click the line causing premature restarts.",
        "lines": [
            "livenessProbe:",
            "  httpGet:",
            "    path: /healthz",
            "    port: 8080",
            "  initialDelaySeconds: 5",
            "  periodSeconds: 5",
            "  failureThreshold: 2",
        ],
        "bug_line": 5,
        "options": [
            "Add a `startupProbe` (or raise `initialDelaySeconds` above boot time) so liveness only runs after startup",
            "Lower `periodSeconds` to `1`",
            "Set `failureThreshold: 1`",
        ],
        "correct_fix_index": 0,
        "explanation": "With `initialDelaySeconds: 5` and `failureThreshold: 2 * 5s`, kubelet kills the container at 15s — use `startupProbe` for slow starters.",
    },
    {
        "id": "bh:ts-sidecar-logging:0",
        "topic_id": "ts-sidecar-logging",
        "domain": "Troubleshooting",
        "title": "Logging sidecar sees empty log directory",
        "prompt": "`app` writes to `/var/log/app/access.log` while `sidecar` tails `/var/log/app/access.log` and prints `No such file`. Click the bug.",
        "lines": [
            "volumes:",
            "- name: app-logs",
            "  emptyDir: {}",
            "containers:",
            "- name: app",
            "  volumeMounts: [{ name: app-logs, mountPath: /var/log/app }]",
            "- name: sidecar",
            "  volumeMounts: [{ name: logs, mountPath: /var/log/app }]",
        ],
        "bug_line": 8,
        "options": [
            "Change `name: logs` to `name: app-logs` so both containers mount the exact same volume",
            "Change `emptyDir` to `configMap`",
            "Rename `app` to `main`",
        ],
        "correct_fix_index": 0,
        "explanation": "Both containers must reference the same `volumes[].name` (`app-logs`) to share the underlying `emptyDir` filesystem.",
    },
    {
        "id": "bh:ts-service-dns-debug:0",
        "topic_id": "ts-service-dns-debug",
        "domain": "Troubleshooting",
        "title": "Cross-namespace curl fails with short Service name",
        "prompt": "Client in namespace `frontend` cannot reach Service `api` in namespace `backend`. Click the buggy URL.",
        "lines": [
            "apiVersion: v1",
            "kind: Pod",
            "metadata:",
            "  name: client",
            "  namespace: frontend",
            "spec:",
            "  containers:",
            "  - name: c",
            "    image: curlimages/curl:8.10.1",
            "    command: ['curl', 'http://api:80']",
        ],
        "bug_line": 10,
        "options": [
            "Use the cross-namespace FQDN `http://api.backend.svc.cluster.local:80` (or `http://api.backend`)",
            "Replace `80` with `443`",
            "Add `hostNetwork: true` to `client`",
        ],
        "correct_fix_index": 0,
        "explanation": "Short Service names only resolve inside the caller's namespace (`frontend`); cross-namespace calls require `<svc>.<ns>.svc.cluster.local`.",
    },
)

_BUG_HUNTS_BY_TOPIC: dict[str, list[dict[str, Any]]] = defaultdict(list)
_BUG_HUNTS_BY_ID: dict[str, dict[str, Any]] = {}
for _bh in _CURATED_BUG_HUNTS:
    _BUG_HUNTS_BY_TOPIC[_bh["topic_id"]].append(_bh)
    _BUG_HUNTS_BY_ID[_bh["id"]] = _bh


# --------------------------------------------------------------------------- Curated Parsons Sequences

_CURATED_PARSONS: dict[str, dict[str, Any]] = {
    "ca-cri-runtimes-prep": {
        "prompt": "Order the node preparation steps before running `kubeadm init` or joining a dual-CRI host:",
        "steps": [
            "Load `overlay` & `br_netfilter` kernel modules and persist `/etc/modules-load.d/k8s.conf`",
            "Configure IPv4 forwarding + bridge iptables in `/etc/sysctl.d/k8s.conf` and apply with `sysctl --system`",
            "Disable swap (`sudo swapoff -a`) and confirm `SystemdCgroup = true` in `/etc/containerd/config.toml`",
            "Restart `containerd` (or enable `cri-docker.socket`) and verify CRI socket path",
            "Run `kubeadm init` / `join` passing explicit `--cri-socket=unix:///run/containerd/containerd.sock`",
        ],
        "explanation": "Kernel forwarding, swap off, and systemd cgroup alignment must be ready BEFORE `kubeadm` starts static Pods against the CRI socket.",
    },
    "ca-etcd-backup-restore": {
        "prompt": "Order the safe CKA sequence to snapshot and restore etcd without corrupting live data:",
        "steps": [
            "Inspect `/etc/kubernetes/manifests/etcd.yaml` for `--cacert`, `--cert`, `--key`, `--name`, and peer URLs",
            "Save verified snapshot via `sudo ETCDCTL_API=3 etcdctl ... snapshot save /tmp/etcd.db`",
            "Verify snapshot integrity with `sudo etcdutl snapshot status /tmp/etcd.db -w table`",
            "Restore offline to a NEW directory `/var/lib/etcd-restored` via `sudo etcdutl snapshot restore`",
            "Update `volumes[].hostPath.path` in `/etc/kubernetes/manifests/etcd.yaml` to `/var/lib/etcd-restored`",
        ],
        "explanation": "Inspecting flags first guarantees matching PKI/cluster identity; restoring offline to `/var/lib/etcd-restored` avoids active WAL locks before kubelet restarts etcd.",
    },
    "ca-kubeadm-upgrades": {
        "prompt": "Order the official CKA sequence to upgrade a kubeadm node safely across minor versions:",
        "steps": [
            "From admin workstation: `kubectl drain <node> --ignore-daemonsets --delete-emptydir-data`",
            "Update `/etc/apt/sources.list.d/kubernetes.list` to target `/v1.XX/` minor channel and run `apt-get update`",
            "Unhold, install pinned `kubeadm=1.XX.0-*`, then run `upgrade apply v1.XX.0` (CP1) or `upgrade node` (workers)",
            "Unhold, install matching `kubelet` + `kubectl`, re-hold all 3 packages (`apt-mark hold`)",
            "Run `sudo systemctl daemon-reload && sudo systemctl restart kubelet`, then `kubectl uncordon <node>`",
        ],
        "explanation": "Drain before package changes, upgrade `kubeadm` first to update static Pods/config, then upgrade `kubelet`/`kubectl`, restart systemd, and uncordon.",
    },
    "ca-tls-csr-certs": {
        "prompt": "Order the workflow to grant a new developer `alice` kubectl access via Kubernetes CSR API:",
        "steps": [
            "Generate private key & CSR (`openssl req -new -subj '/CN=alice/O=devs'`), then base64-encode cleanly (`base64 -w0`)",
            "Apply `CertificateSigningRequest` (`kubernetes.io/kube-apiserver-client` signer, `usages: [client auth]`)",
            "Run `kubectl certificate approve alice` and wait for `Approved,Issued` Condition",
            "Extract signed client cert from `.status.certificate | base64 -d`",
            "Bind `alice` in a `RoleBinding` and configure kubeconfig (`set-credentials` + `set-context`)",
        ],
        "explanation": "Authentication (signed CSR + kubeconfig) and Authorization (`RoleBinding` for CN `alice`) are decoupled — both must exist for `kubectl` requests to pass.",
    },
    "sn-gateway-api-core": {
        "prompt": "Order the troubleshooting & configuration flow for a cross-namespace `HTTPRoute`:",
        "steps": [
            "Verify existing `GatewayClass` and `Gateway` listener `allowedRoutes.namespaces.from` allows the route's namespace",
            "Create `ReferenceGrant` inside the TARGET `Service` namespace allowing `HTTPRoute` from the route's namespace",
            "Apply `HTTPRoute` referencing `parentRefs[]` (name + namespace of `Gateway`) and `backendRefs[]` (`Service` port)",
            "Inspect `k -n <ns> describe httproute <name>` and confirm BOTH `Accepted: True` and `ResolvedRefs: True`",
        ],
        "explanation": "Cross-namespace Gateway routing requires two explicit grants: listener `allowedRoutes` (Gateway -> Route) and `ReferenceGrant` (Route -> Target Service).",
    },
    "ts-controlplane-failures": {
        "prompt": "Order the fast offline recovery loop when `kubectl` prints `connection refused 6443`:",
        "steps": [
            "Copy failing `/etc/kubernetes/manifests/*.yaml` backup OUTSIDE manifests dir (`/tmp/` — never `.bak` inside!)",
            "SSH to controlplane and run `sudo crictl ps -a` + `sudo crictl logs <exited-id>` to read runtime error",
            "Check `sudo journalctl -u kubelet -n 30 --no-pager` for YAML parse/path failures if container wasn't created",
            "Edit static manifest flag/port/hostPath cleanly and wait ~15s for kubelet auto-reload",
            "Verify control-plane recovery via `k get --raw='/readyz?verbose'` and `k -n kube-system get pods`",
        ],
        "explanation": "When `kube-apiserver` is down, `kubectl` is blind — inspect CRI directly via `crictl` and `journalctl -u kubelet` after backing up outside `manifests/`.",
    },
    "ts-storage-node-pressure": {
        "prompt": "Order the fast triage sequence for a node stuck in `DiskPressure` + `RWO` Pod `Multi-Attach`:",
        "steps": [
            "Run `k describe node <n>` to inspect `DiskPressure`/`MemoryPressure`/`PIDPressure` Conditions & pressure taints",
            "SSH to `<n>` and check disk hogs via `df -h` and `sudo du -xhd1 /var`",
            "Reclaim space immediately with `sudo crictl rmi --prune` and `sudo journalctl --vacuum-size=100M`",
            "Patch affected `RWO` Deployment `strategy.type: Recreate` so replacement Pod waits for clean volume detach",
            "Confirm `Ready=True`, `DiskPressure=False`, and Pod `Running 1/1` via `k get nodes,pods`",
        ],
        "explanation": "Clearing disk pressure lifts kubelet's automatic `NoSchedule` taint while `Recreate` guarantees the RWO disk detaches before the new Pod attaches.",
    },
}


# --------------------------------------------------------------------------- Deterministic Topic Drill Builder

def _is_actionable_command(cmd: str) -> bool:
    s = str(cmd or "").strip()
    if not s or s.startswith("#"):
        return False
    # Skip non-executable inline YAML key cheats like `spec.hostNetwork: true + ...`
    first = s.split()[0]
    if first not in {"k", "kubectl", "helm", "sudo", "etcdutl", "kubeadm", "openssl", "KUBECONFIG=a.cfg:b.cfg"}:
        return False
    return True


def _build_triage_cards_for_topic(topic: StudyTopic) -> list[dict[str, Any]]:
    """Generate timed Triage Reflex cards from topic.debug_playbook + domain distractors."""
    same_domain_fixes = [
        r.fix
        for t in _ALL_TOPICS
        if t.domain == topic.domain and t.id != topic.id
        for r in t.debug_playbook
    ]
    cards: list[dict[str, Any]] = []
    for idx, row in enumerate(topic.debug_playbook[:3]):
        distractors: list[str] = [
            other.fix for o_idx, other in enumerate(topic.debug_playbook) if o_idx != idx
        ]
        # Deterministically pull extra cross-topic domain distractors if < 3
        rng = random.Random(f"triage:{topic.id}:{idx}")
        pool = [f for f in same_domain_fixes if f != row.fix and f not in distractors]
        rng.shuffle(pool)
        for cand in pool:
            if len(distractors) >= 3:
                break
            distractors.append(cand)
        options = [row.fix, *distractors[:3]]
        order = list(range(len(options)))
        rng.shuffle(order)
        shuffled_options = [options[i] for i in order]
        correct_idx = order.index(0)

        cards.append({
            "id": f"triage:{topic.id}:{idx}",
            "topic_id": topic.id,
            "topic_title": topic.title,
            "domain": topic.domain,
            "kind": "triage",
            "time_limit_seconds": 15,
            "symptom": row.symptom,
            "cause": row.cause,
            "options": shuffled_options,
            "correct_index": correct_idx,
            "explanation": f"Root cause: {row.cause} — Fast action: {row.fix}",
        })
    return cards


def _build_parsons_card_for_topic(topic: StudyTopic) -> dict[str, Any]:
    curated = _CURATED_PARSONS.get(topic.id)
    if curated:
        steps = list(curated["steps"])
        prompt = curated["prompt"]
        explanation = curated["explanation"]
    else:
        from app.study.sandbox import ALL_RECIPES

        recipe = ALL_RECIPES.get(topic.id)
        if recipe and recipe.tasks:
            steps = [f"{t.title} (`{t.command}`)" for t in recipe.tasks[:4]]
        else:
            steps = [f"{s.title} (`{s.command}`)" for s in topic.practice_steps[:4]]
        prompt = f"Order the verified CKA lab execution steps for `{topic.title}`:"
        explanation = topic.summary
    indices = list(range(len(steps)))
    rng = random.Random(f"parsons:{topic.id}")
    if len(steps) >= 2:
        while indices == list(range(len(steps))):
            rng.shuffle(indices)
    return {
        "id": f"parsons:{topic.id}",
        "topic_id": topic.id,
        "topic_title": topic.title,
        "domain": topic.domain,
        "kind": "parsons",
        "prompt": prompt,
        "canonical_steps": steps,
        "scrambled_steps": [{"step_id": i, "text": steps[i]} for i in indices],
        "expected_order": list(range(len(steps))),
        "explanation": explanation,
    }


def _build_cli_cards_for_topic(topic: StudyTopic) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    idx = 0
    for item in topic.cheatsheet:
        if not _is_actionable_command(item.command):
            continue
        faded = make_faded_command(item.command)
        cards.append({
            "id": f"cli:{topic.id}:{idx}",
            "topic_id": topic.id,
            "topic_title": topic.title,
            "domain": topic.domain,
            "kind": "cli_cloze",
            "prompt": f"{item.label}" + (f" ({item.note})" if item.note else ""),
            "template": faded["template"],
            "blanks": faded["blanks"],
            "canonical": item.command,
            "explanation": f"Canonical command: `{item.command}`" + (f" — {item.note}" if item.note else ""),
        })
        idx += 1
        if idx >= 3:
            break
    # Fallback to practice step commands if cheatsheet had < 1 actionable command
    if not cards:
        for s_idx, step in enumerate(topic.practice_steps[:2]):
            if _is_actionable_command(step.command):
                faded = make_faded_command(step.command)
                cards.append({
                    "id": f"cli:{topic.id}:{s_idx}",
                    "topic_id": topic.id,
                    "topic_title": topic.title,
                    "domain": topic.domain,
                    "kind": "cli_cloze",
                    "prompt": step.title,
                    "template": faded["template"],
                    "blanks": faded["blanks"],
                    "canonical": step.command,
                    "explanation": f"Canonical command: `{step.command}` — {step.explanation}",
                })
    return cards


def _all_static_cards_index() -> dict[str, dict[str, Any]]:
    idx: dict[str, dict[str, Any]] = {}
    for topic in _ALL_TOPICS:
        for c in _build_cli_cards_for_topic(topic):
            idx[c["id"]] = c
        p = _build_parsons_card_for_topic(topic)
        idx[p["id"]] = p
        for t in _build_triage_cards_for_topic(topic):
            idx[t["id"]] = t
    for bh in _CURATED_BUG_HUNTS:
        idx[bh["id"]] = dict(bh, kind="bug_hunt", topic_title=_TOPICS_BY_ID[bh["topic_id"]].title)
    return idx


_STATIC_CARDS: dict[str, dict[str, Any]] = _all_static_cards_index()


def _sanitize_card(card: dict[str, Any], mem_row: dict[str, Any] | None = None, now: float | None = None) -> dict[str, Any]:
    """Strip secret answers/correct_index before sending card to client."""
    ts = float(now if now is not None else time.time())
    kind = card["kind"]
    fsrs_meta: dict[str, Any]
    if mem_row:
        last_at = float(mem_row.get("last_reviewed_at") or ts)
        elapsed_days = max(0.0, (ts - last_at) / 86400.0)
        stab = float(mem_row.get("stability") or 1.0)
        nxt = float(mem_row.get("next_review_at") or ts)
        fsrs_meta = {
            "reps": int(mem_row.get("reps") or 0),
            "lapses": int(mem_row.get("lapses") or 0),
            "stability": round(stab, 2),
            "retrievability": round(fsrs.retrievability(stab, elapsed_days) * 100.0, 1),
            "due": nxt <= ts,
            "next_review_at": nxt,
            "last_rating": mem_row.get("last_rating"),
        }
    else:
        fsrs_meta = {
            "reps": 0,
            "lapses": 0,
            "stability": 0.0,
            "retrievability": None,
            "due": True,
            "next_review_at": None,
            "last_rating": None,
        }

    out: dict[str, Any] = {
        "card_id": card["id"],
        "topic_id": card["topic_id"],
        "topic_title": card.get("topic_title") or (_TOPICS_BY_ID[card["topic_id"]].title if card["topic_id"] in _TOPICS_BY_ID else "CKA Mistake Card"),
        "domain": card["domain"],
        "kind": kind,
        "fsrs": fsrs_meta,
    }
    if kind == "cli_cloze":
        out.update({
            "prompt": card["prompt"],
            "template": card["template"],
            "blanks": [
                {"index": b["index"], "hint": b["hint"], "length": max(4, min(20, len(b["expected"])))}
                for b in card.get("blanks", [])
            ],
            "custom": bool(card.get("custom")),
        })
    elif kind == "parsons":
        out.update({
            "prompt": card["prompt"],
            "steps": card["scrambled_steps"],
        })
    elif kind == "bug_hunt":
        out.update({
            "title": card["title"],
            "prompt": card["prompt"],
            "lines": card["lines"],
            "options": card["options"],
        })
    elif kind == "triage":
        out.update({
            "time_limit_seconds": card.get("time_limit_seconds", 15),
            "symptom": card["symptom"],
            "options": card["options"],
        })
    return out


def _load_card(card_id: str) -> dict[str, Any] | None:
    if card_id in _STATIC_CARDS:
        return _STATIC_CARDS[card_id]
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM custom_drill_cards WHERE id = ?", (card_id,)).fetchone()
    if not row:
        return None
    payload = json.loads(row["payload_json"])
    payload["id"] = row["id"]
    payload["custom"] = True
    return payload


def _custom_cards_list() -> list[dict[str, Any]]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM custom_drill_cards ORDER BY created_at DESC LIMIT 60").fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            payload = json.loads(r["payload_json"])
            payload["id"] = r["id"]
            payload["custom"] = True
            out.append(payload)
        except ValueError:
            continue
    return out


# --------------------------------------------------------------------------- Public API Functions

def get_topic_drills(topic_id: str) -> dict[str, Any] | None:
    topic = _TOPICS_BY_ID.get(topic_id)
    if not topic:
        return None
    now = time.time()
    raw_cards: list[dict[str, Any]] = []
    raw_cards.extend(_build_cli_cards_for_topic(topic)[:2])
    raw_cards.append(_build_parsons_card_for_topic(topic))
    for bh in _BUG_HUNTS_BY_TOPIC.get(topic_id, []):
        raw_cards.append(dict(bh, kind="bug_hunt", topic_title=topic.title))
    raw_cards.extend(_build_triage_cards_for_topic(topic)[:2])

    card_ids = [c["id"] for c in raw_cards]
    placeholders = ",".join("?" for _ in card_ids)
    with db.connect() as conn:
        mem_rows = {
            r["card_id"]: dict(r)
            for r in conn.execute(
                f"SELECT * FROM drill_memory WHERE card_id IN ({placeholders})",
                card_ids,
            ).fetchall()
        } if card_ids else {}

    sanitized = [_sanitize_card(c, mem_rows.get(c["id"]), now=now) for c in raw_cards]
    passed = sum(1 for c in sanitized if c["fsrs"]["reps"] > 0 and c["fsrs"]["lapses"] < c["fsrs"]["reps"])
    return {
        "topic_id": topic.id,
        "topic_title": topic.title,
        "count": len(sanitized),
        "passed_count": passed,
        "cards": sanitized,
    }


def _evaluate_card(card: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    kind = card["kind"]
    if kind == "cli_cloze":
        mode = str(answer.get("mode") or "blanks")
        expected_cmd = str(card["canonical"])
        if mode == "full":
            submitted_cmd = str(answer.get("command") or "")
            res = grade_cli_command(submitted_cmd, expected_cmd)
        else:
            blanks_vals = [str(v or "").strip() for v in (answer.get("blanks") or [])]
            rebuilt = str(card["template"])
            for idx, b in enumerate(card.get("blanks", [])):
                val = blanks_vals[idx] if idx < len(blanks_vals) else ""
                rebuilt = rebuilt.replace(f"___{b['index']}___", val)
            expected_tokens = [b["expected"] for b in card.get("blanks", [])]
            res = grade_cli_command(rebuilt, expected_cmd, blanks=expected_tokens)
        return {
            "correct": res["correct"],
            "feedback": res["feedback"],
            "explanation": card.get("explanation") or f"Canonical: `{expected_cmd}`",
            "canonical": expected_cmd,
            "missing_tokens": res["missing_tokens"],
        }

    if kind == "parsons":
        submitted_order = [int(x) for x in (answer.get("order") or [])]
        expected_order = list(card["expected_order"])
        correct = submitted_order == expected_order
        pos_matches = sum(1 for a, b in zip(submitted_order, expected_order) if a == b)
        return {
            "correct": correct,
            "feedback": (
                "Exact operational sequence."
                if correct
                else f"{pos_matches}/{len(expected_order)} steps in the right position — watch prerequisite order."
            ),
            "explanation": card.get("explanation") or "",
            "canonical": card["canonical_steps"],
        }

    if kind == "bug_hunt":
        sel_line = int(answer.get("line") or 0)
        sel_opt = int(answer.get("option_index") if answer.get("option_index") is not None else -1)
        line_ok = sel_line == int(card["bug_line"])
        fix_ok = sel_opt == int(card["correct_fix_index"])
        correct = line_ok and fix_ok
        if correct:
            fb = f"Nailed it — line {card['bug_line']} bug and fix verified."
        elif line_ok and not fix_ok:
            fb = f"Right line (L{card['bug_line']}), wrong fix — review why the chosen change wouldn't resolve it."
        else:
            fb = f"Check line {card['bug_line']} instead of L{sel_line or '?'}."
        return {
            "correct": correct,
            "feedback": fb,
            "explanation": card.get("explanation") or "",
            "canonical": {"bug_line": card["bug_line"], "correct_fix_index": card["correct_fix_index"]},
        }

    if kind == "triage":
        sel_idx = int(answer.get("choice_index") if answer.get("choice_index") is not None else -1)
        correct = sel_idx == int(card["correct_index"])
        return {
            "correct": correct,
            "feedback": "Fast accurate triage!" if correct else "Not the primary root-cause fix — review the symptom link.",
            "explanation": card.get("explanation") or "",
            "canonical": card["correct_index"],
        }

    raise ValueError(f"Unsupported drill kind: {kind}")


def submit_drill_answer(
    card_id: str,
    answer: dict[str, Any],
    *,
    elapsed_ms: int = 0,
    used_hint: bool = False,
) -> dict[str, Any]:
    card = _load_card(card_id)
    if not card:
        raise KeyError(card_id)

    verdict = _evaluate_card(card, answer or {})
    correct = bool(verdict["correct"])
    sec = max(0.0, float(elapsed_ms or 0) / 1000.0)
    if not correct:
        rating = 1
    elif used_hint or (sec > 35.0):
        rating = 2
    elif sec > 0 and sec <= 14.0:
        rating = 4
    else:
        rating = 3

    now = time.time()
    with db.connect() as conn:
        mem = conn.execute("SELECT * FROM drill_memory WHERE card_id = ?", (card_id,)).fetchone()
        prev_state = (
            fsrs.FSRSState(
                stability=float(mem["stability"] or 1.0),
                difficulty=float(mem["difficulty"] or 5.0),
                reps=int(mem["reps"] or 0),
                lapses=int(mem["lapses"] or 0),
                last_reviewed_at=mem["last_reviewed_at"],
            )
            if mem
            else None
        )
        res = fsrs.schedule(prev_state, rating, now=now)
        conn.execute(
            "INSERT INTO drill_memory"
            " (card_id, topic_id, domain, kind, stability, difficulty, reps, lapses, last_reviewed_at, next_review_at, last_rating)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(card_id) DO UPDATE SET"
            "  stability = excluded.stability,"
            "  difficulty = excluded.difficulty,"
            "  reps = excluded.reps,"
            "  lapses = excluded.lapses,"
            "  last_reviewed_at = excluded.last_reviewed_at,"
            "  next_review_at = excluded.next_review_at,"
            "  last_rating = excluded.last_rating",
            (
                card_id,
                card["topic_id"],
                card["domain"],
                card["kind"],
                res.stability,
                res.difficulty,
                res.reps,
                res.lapses,
                now,
                res.next_review_at,
                rating,
            ),
        )
        # Update aggregate micro-drills counter on study_progress when card belongs to a curriculum topic
        if correct and card["topic_id"] in _TOPICS_BY_ID:
            passed_rows = conn.execute(
                "SELECT COUNT(*) AS n FROM drill_memory WHERE topic_id = ? AND reps > lapses",
                (card["topic_id"],),
            ).fetchone()
            passed_cnt = int(passed_rows["n"] or 0) if passed_rows else 0
            conn.execute(
                "INSERT INTO study_progress (topic_id, micro_drills_passed, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(topic_id) DO UPDATE SET micro_drills_passed = excluded.micro_drills_passed, updated_at = excluded.updated_at",
                (card["topic_id"], passed_cnt, now),
            )

    return {
        "card_id": card_id,
        "topic_id": card["topic_id"],
        "kind": card["kind"],
        "correct": correct,
        "rating": rating,
        "feedback": verdict["feedback"],
        "explanation": verdict["explanation"],
        "canonical": verdict["canonical"],
        "missing_tokens": verdict.get("missing_tokens", []),
        "fsrs": {
            "stability": res.stability,
            "difficulty": res.difficulty,
            "reps": res.reps,
            "lapses": res.lapses,
            "retrievability": round(res.retrievability * 100.0, 1),
            "interval_days": res.interval_days,
            "next_review_at": res.next_review_at,
        },
    }


def due_counts_by_topic(now: float | None = None) -> dict[str, int]:
    ts = float(now if now is not None else time.time())
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT topic_id, COUNT(*) AS n FROM drill_memory WHERE next_review_at <= ? GROUP BY topic_id",
            (ts,),
        ).fetchall()
    return {r["topic_id"]: int(r["n"]) for r in rows}


def get_fsrs_drill_deck(domain: str | None = None, limit: int = 10, mode: str = "mixed") -> dict[str, Any]:
    """Return an FSRS-scheduled, domain-interleaved active drill deck."""
    cap = max(1, min(25, int(limit)))
    active_domain = domain if domain and domain != "all" else None
    now = time.time()

    with db.connect() as conn:
        mem_rows = {
            r["card_id"]: dict(r)
            for r in conn.execute("SELECT * FROM drill_memory").fetchall()
        }
    custom_cards = _custom_cards_list()
    all_cards = [*custom_cards, *_STATIC_CARDS.values()]

    due_by_dom: dict[str, list[tuple[float, dict[str, Any]]]] = defaultdict(list)
    fresh_by_dom: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    review_total_due = 0

    for card in all_cards:
        if active_domain and card["domain"] != active_domain:
            continue
        if mode != "mixed" and card["kind"] != mode:
            continue
        m = mem_rows.get(card["id"])
        if m:
            nxt = float(m.get("next_review_at") or now)
            if nxt <= now:
                review_total_due += 1
                last_at = float(m.get("last_reviewed_at") or now)
                retr = fsrs.retrievability(float(m.get("stability") or 1.0), max(0.0, (now - last_at) / 86400.0))
                due_by_dom[card["domain"]].append((retr, card))
        else:
            topic = _TOPICS_BY_ID.get(card["topic_id"])
            freq_rank = {"Critical": 0, "High": 1, "Core": 2}.get(topic.exam_frequency if topic else "Critical", 1)
            # Custom mistake cards get priority (-1)
            prio = -1 if card.get("custom") else freq_rank
            fresh_by_dom[card["domain"]].append((prio, card))

    for dom in due_by_dom:
        due_by_dom[dom].sort(key=lambda pair: pair[0])
    for dom in fresh_by_dom:
        fresh_by_dom[dom].sort(key=lambda pair: pair[0])

    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    ordered_domains = sorted(DOMAINS, key=lambda d: -CNCF_WEIGHTS.get(d, 0))

    # Interleave due cards first across domains weighted by CNCF share
    while len(selected) < cap:
        progressed = False
        for dom in ordered_domains:
            lst = due_by_dom.get(dom)
            while lst:
                _, cand = lst.pop(0)
                if cand["id"] not in seen_ids:
                    seen_ids.add(cand["id"])
                    selected.append(cand)
                    progressed = True
                    break
            if len(selected) >= cap:
                break
        if not progressed:
            break

    # Fill remainder with high-yield fresh cards across domains
    while len(selected) < cap:
        progressed = False
        for dom in ordered_domains:
            lst = fresh_by_dom.get(dom)
            while lst:
                _, cand = lst.pop(0)
                if cand["id"] not in seen_ids:
                    seen_ids.add(cand["id"])
                    selected.append(cand)
                    progressed = True
                    break
            if len(selected) >= cap:
                break
        if not progressed:
            break

    return {
        "domain": active_domain or "all",
        "mode": mode,
        "count": len(selected),
        "due_count": review_total_due,
        "items": [_sanitize_card(c, mem_rows.get(c["id"]), now=now) for c in selected],
    }


# --------------------------------------------------------------------------- Placement Diagnostic & Auto-Mistake Cards

_DIAGNOSTIC_IDS: tuple[str, ...] = (
    "cli:ts-controlplane-failures:0",
    "bh:ts-service-dns-debug:0",
    "cli:ca-etcd-backup-restore:1",
    "bh:ca-rbac-foundations:0",
    "cli:sn-services-endpoints:0",
    "bh:sn-networkpolicies:0",
    "cli:wl-deployments-rollouts:0",
    "bh:wl-capacity-qos-monitoring:0",
    "cli:st-pv-pvc-binding:0",
    "bh:st-pv-pvc-binding:0",
)


def get_placement_diagnostic() -> dict[str, Any]:
    now = time.time()
    cards: list[dict[str, Any]] = []
    for cid in _DIAGNOSTIC_IDS:
        c = _STATIC_CARDS.get(cid)
        if c:
            cards.append(_sanitize_card(c, None, now=now))
    return {
        "count": len(cards),
        "estimated_minutes": 6,
        "items": cards,
    }


def submit_placement_diagnostic(answers: list[dict[str, Any]]) -> dict[str, Any]:
    """Grade 10-item diagnostic, recommend Pareto vs Full track, and test-out mastered domain topics."""
    per_dom: dict[str, dict[str, Any]] = {
        d: {"domain": d, "weight_pct": CNCF_WEIGHTS.get(d, 0), "correct": 0, "total": 0}
        for d in DOMAINS
    }
    results: list[dict[str, Any]] = []
    passed_topic_ids: set[str] = set()

    for ans in answers:
        cid = str(ans.get("card_id") or "")
        card = _load_card(cid)
        if not card:
            continue
        verdict = submit_drill_answer(cid, ans.get("answer") or {}, elapsed_ms=int(ans.get("elapsed_ms") or 0))
        dom = card["domain"]
        per_dom[dom]["total"] += 1
        if verdict["correct"]:
            per_dom[dom]["correct"] += 1
            passed_topic_ids.add(card["topic_id"])
        results.append({
            "card_id": cid,
            "domain": dom,
            "correct": verdict["correct"],
            "feedback": verdict["feedback"],
        })

    # Domains where user scored >= 100% (both diagnostic tasks right) unlock Test-Out on Core/High topics
    tested_out_topics: list[str] = []
    mastered_domains: list[str] = []
    for dom, stats in per_dom.items():
        if stats["total"] > 0 and stats["correct"] == stats["total"]:
            mastered_domains.append(dom)
            for t in _ALL_TOPICS:
                if t.domain == dom and t.exam_frequency != "Critical":
                    tested_out_topics.append(t.id)
    for tid in passed_topic_ids:
        if tid not in tested_out_topics:
            tested_out_topics.append(tid)

    total_ok = sum(1 for r in results if r["correct"])
    total_q = max(1, len(results))
    score_pct = round(100.0 * total_ok / total_q, 1)
    recommended_track = "pareto" if score_pct >= 50.0 else "full"

    now = time.time()
    with db.connect() as conn:
        for tid in tested_out_topics:
            conn.execute(
                "INSERT INTO study_progress (topic_id, tested_out, updated_at) VALUES (?, 1, ?)"
                " ON CONFLICT(topic_id) DO UPDATE SET tested_out = 1, updated_at = excluded.updated_at",
                (tid, now),
            )
        summary = {
            "score_pct": score_pct,
            "correct": total_ok,
            "total": len(results),
            "recommended_track": recommended_track,
            "mastered_domains": mastered_domains,
            "tested_out_count": len(tested_out_topics),
            "completed_at": now,
        }
        conn.execute(
            "INSERT INTO user_settings (key, value_json, updated_at) VALUES ('placement_diagnostic', ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
            (json.dumps(summary), now),
        )

    return {
        **summary,
        "per_domain": list(per_dom.values()),
        "tested_out_topics": tested_out_topics,
        "results": results,
    }


def create_mistake_drill_card(
    envelope: ScenarioEnvelope,
    failed_checks: list[dict[str, Any]],
    commands: list[str],
    topic_id: str | None = None,
) -> dict[str, Any] | None:
    """Create a personalized FSRS drill card right after a failed or slow lab."""
    now = time.time()
    resolved_topic = topic_id or next((t.id for t in _ALL_TOPICS if t.domain == envelope.domain), "ts-pod-crash-image")
    fast_cmd = next((c for c in (envelope.fast_solution_commands or []) if _is_actionable_command(c)), None)

    card_id = f"custom:{envelope.id}"
    if fast_cmd:
        faded = make_faded_command(fast_cmd)
        payload = {
            "topic_id": resolved_topic,
            "topic_title": envelope.title,
            "domain": envelope.domain,
            "kind": "cli_cloze",
            "prompt": f"From lab `{envelope.title}` — recall the fast CKA command:",
            "template": faded["template"],
            "blanks": faded["blanks"],
            "canonical": fast_cmd,
            "explanation": envelope.reference_solution or f"Fast solution: `{fast_cmd}`",
        }
        prompt_text = payload["prompt"]
        answer_text = fast_cmd
    elif failed_checks:
        first_fail = failed_checks[0]
        symptom = f"Lab `{envelope.title}` failed check: {first_fail.get('description', 'resource state')}"
        correct_fix = first_fail.get("hint") or (envelope.hints[1] if len(envelope.hints) > 1 else envelope.reference_solution) or "Verify resource selector, namespace, and Ready state."
        topic_obj = _TOPICS_BY_ID.get(resolved_topic)
        distractors = [r.fix for r in (topic_obj.debug_playbook if topic_obj else []) if r.fix != correct_fix][:3]
        while len(distractors) < 3:
            distractors.append(
                [
                    "Restart kube-scheduler static pod unconditionally",
                    "Delete the target namespace and recreate empty",
                    "Ignore Ready state and switch kubeconfig context",
                ][len(distractors)]
            )
        options = [correct_fix, *distractors[:3]]
        payload = {
            "topic_id": resolved_topic,
            "topic_title": envelope.title,
            "domain": envelope.domain,
            "kind": "triage",
            "time_limit_seconds": 15,
            "symptom": symptom,
            "options": options,
            "correct_index": 0,
            "explanation": envelope.reference_solution or correct_fix,
        }
        prompt_text = symptom
        answer_text = correct_fix
    else:
        return None

    due_at = now + 0.25 * 86400.0  # due in 6 hours
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO custom_drill_cards (id, topic_id, archetype_id, domain, kind, prompt, answer, payload_json, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET"
            "  prompt = excluded.prompt, answer = excluded.answer, payload_json = excluded.payload_json",
            (
                card_id,
                resolved_topic,
                envelope.archetype_id,
                envelope.domain,
                payload["kind"],
                prompt_text,
                answer_text,
                json.dumps(payload),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO drill_memory"
            " (card_id, topic_id, domain, kind, stability, difficulty, reps, lapses, last_reviewed_at, next_review_at, last_rating)"
            " VALUES (?, ?, ?, ?, 0.5, 6.0, 1, 1, ?, ?, 1)"
            " ON CONFLICT(card_id) DO UPDATE SET next_review_at = excluded.next_review_at, last_rating = 1",
            (card_id, resolved_topic, envelope.domain, payload["kind"], now, due_at),
        )
    return {"card_id": card_id, "kind": payload["kind"], "next_review_at": due_at}
