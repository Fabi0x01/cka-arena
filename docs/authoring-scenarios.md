# Authoring Scenarios

CKA Arena ships **67 curated seed scenarios** in `scenarios/seed/` (covering all 71 curriculum archetypes, plus shared Helm/Kustomize fixtures in `scenarios/seed/assets/`). Contributing a new scenario is one of the highest-impact ways to improve the project.

Current seed bank breakdown:

| Domain | Exam Weight | Seed Count |
| :--- | :--- | :--- |
| Troubleshooting | 30% | 11 (10 labs + 1 Boss Fight) |
| Cluster Architecture, Installation & Configuration | 25% | 11 |
| Services & Networking | 20% | 9 |
| Workloads & Scheduling | 15% | 8 |
| Storage | 10% | 5 |

By difficulty: `25` `exam_standard`, `18` `hardcore`, `1` `boss_fight` (`6` marked `destructive: true`). Legacy `killer_hardcore` values are normalized automatically to `hardcore`.

## `ScenarioEnvelope v1.2` JSON Contract

The authoritative Pydantic schema lives in `app/models.py` (`ScenarioEnvelope`). Every JSON file in `scenarios/seed/` must validate against it.

Abbreviated example based on `scenarios/seed/sn-networkpolicy-dns.json`:

```json
{
  "schema_version": "1.2",
  "id": "scn-netpol-dns-01",
  "title": "Allow Selected Traffic Through Default Deny",
  "domain": "Services & Networking",
  "subtopics": ["NetworkPolicy", "egress", "DNS", "default-deny"],
  "difficulty": "hardcore",
  "weight": 7,
  "estimated_minutes": 6,
  "context_command": "kubectl config use-context cka",
  "ssh_target": null,
  "archetype_id": "sn-networkpolicy-dns",
  "prompt": "Allow Selected Traffic Through Default Deny\nTask weight: 7%\nUse context: kubectl config use-context cka\n\nNamespace `cka-netpol` has a `default-deny` NetworkPolicy that blocks all ingress and egress. The Pod `client` must reach `api-svc` (backing Pods labeled `app=api` on port `80`) and must still resolve cluster DNS, while the Pod `intruder` must remain unable to reach the API.\n\nPerform the following tasks:\n1. Create a NetworkPolicy named `allow-client-api` that allows `client` to reach the `api` Pods on port `80`.\n2. Allow DNS egress from `client` to the `kube-system` namespace on UDP and TCP port `53`.\n3. Keep `intruder` blocked from reaching the API.",
  "copy_tokens": ["cka-netpol", "default-deny", "allow-client-api", "client", "api-svc", "app=api", "intruder", "53"],
  "docs_links": [
    {"label": "Network Policies", "url": "https://kubernetes.io/docs/concepts/services-networking/network-policies/"}
  ],
  "hints": [
    "Inspect existing NetworkPolicies in `cka-netpol` (`k -n cka-netpol describe netpol`) and check both Ingress and Egress isolation.",
    "Allow TCP port 80 between the required client/backend pods AND allow UDP/TCP port 53 egress so CoreDNS resolution succeeds."
  ],
  "fast_solution_commands": ["k -n cka-netpol get netpol,pods --show-labels"],
  "setup": {
    "namespaces": ["cka-netpol"],
    "manifests": ["apiVersion: networking.k8s.io/v1\nkind: NetworkPolicy\n..."],
    "commands": [],
    "node_commands": []
  },
  "checks": [
    {
      "id": "chk-client-http",
      "description": "`client` can reach `api-svc` with HTTP 200",
      "type": "pod_exec_exit_zero",
      "params": {
        "namespace": "cka-netpol",
        "label_selector": "app=client",
        "command": ["curl", "-sS", "--max-time", "5", "-o", "/dev/null", "-w", "%{http_code}", "http://api-svc.cka-netpol.svc.cluster.local"],
        "stdout_contains": "200"
      },
      "failure_hint": "Allow ingress to app=api from app=client on port 80 and egress from client to the API.",
      "weight_ratio": 1.0
    },
    {
      "id": "chk-intruder-denied",
      "description": "`intruder` cannot reach the API",
      "type": "pod_exec_must_fail",
      "params": {
        "namespace": "cka-netpol",
        "label_selector": "app=intruder",
        "command": ["curl", "-sS", "--max-time", "5", "http://api-svc.cka-netpol.svc.cluster.local"]
      },
      "failure_hint": "Do not allow app=intruder — default deny must keep it blocked.",
      "weight_ratio": 1.0
    }
  ],
  "solution": {
    "manifests": ["apiVersion: networking.k8s.io/v1\nkind: NetworkPolicy\n..."],
    "commands": [],
    "node_commands": []
  },
  "cleanup": {"namespaces": ["cka-netpol"], "commands": [], "node_commands": []},
  "reference_solution": "Create `allow-client-api` (ingress to `app=api` from `app=client` on port 80) and `allow-client-dns` (egress to `kube-system` UDP/TCP 53 and `app=api` port 80).",
  "destructive": false
}
```

### Key Fields

- **`solution`:** Automated manifests/commands applied during the Solvability Probe (`app/pipeline/prober.py`). Must take the scenario from 0% to 100% `PASS` without human intervention. Put explanatory prose in `reference_solution`.
- **`destructive`:** Boolean (default `false`). **Required `true`** whenever `setup` or `solution` modifies cluster-wide state (`etcdctl snapshot restore`, `kubeadm certs renew`/`upgrade`, `kube-apiserver` restarts). Destructive scenarios are excluded from regular study sessions unless opted in, and trigger an automatic L2 clean reset.
- **`hints`:** At least 2 progressive non-spoiler hints (level 1: where to look; level 2: relevant concept/field).
- **`fast_solution_commands`:** Short imperative commands for the post-session Speed Coach.
- **`archetype_id`:** Optional link to one of the 71 curriculum archetypes in `app/curriculum.py`.
- **`checks[].weight_ratio`:** Relative weight (`> 0`) for partial credit scoring in mock exams.
- **`cleanup.kubectl_commands`:** Legacy field still accepted; prefer `cleanup.commands`.

## Exam Prompt Format

Follow the neutral, imperative anatomy of real CKA exams:

```text
Fix Node & Scale Deployment
Task weight: 8%
Use context: kubectl config use-context cka

A Deployment `web-api` in namespace `prod-checkout` is running only 1 of its 3
desired replicas.

Perform the following tasks:
1. Restore the `kubelet` service on `node01` until the node reports `Ready`.
2. Scale `web-api` to `3` replicas in `prod-checkout`.
3. Pin all `web-api` pods to `node01` using `nodeSelector`.

Do not modify any resource outside the mentioned namespaces.
```

Rules:
- Use clear technical **English**, imperative verbs (`Create`, `Fix`, `Scale`, `Save`, `Copy`), and zero solution hints.
- Describe **observable symptoms**, never the root cause.
- Wrap every critical identifier (namespaces, names, ports, labels, paths) in backticks and list them in `copy_tokens` so they render as Copy-Pills.
- Only link to allowed doc domains: `kubernetes.io`, `helm.sh`, `gateway.networking.k8s.io`, `gateway-api.sigs.k8s.io`.

## Supported Check Types (13)

All checks are deterministic and grade **resulting cluster/node state**, never typed commands (`CHECK_TYPES` in `app/models.py`, implemented in `app/validator.py`).

| `type` | Verifies | Key `params` |
| :--- | :--- | :--- |
| `kubectl_resource_exists` | Existence of a Kubernetes API object | `kind`, `name`, `namespace` (optional) |
| `kubectl_jsonpath` | JSONPath comparison (`equals`, `equals_int`, `contains`, `not_contains`, `gte`, `regex`, `len_gte`, `empty`, `not_empty`, `all_match`) | `kind`, `name` **or** `label_selector` (LIST mode starts at `{.items[*]...}`), `namespace`, `jsonpath`, `operator`, `expected` |
| `pod_status_ready` | At least `min_ready` matching pods are `Running` and `Ready=True` | `namespace`, `label_selector`, `min_ready` |
| `node_status_ready` | Node condition `Ready=True` | `node_name` (`controlplane`, `node01`, `node02`) |
| `kubectl_auth_can_i` | RBAC check via `kubectl auth can-i --as=system:serviceaccount:<ns>:<sa>` | `service_account`, `namespace`, `verb`, `resource`, `target_namespace`, `expected_allowed` |
| `pod_exec_exit_zero` | Command inside a live or ephemeral probe pod exits `0` (optional output match) | `namespace`, `label_selector` (or `ephemeral_probe: true`), `command`, `stdout_contains` |
| `pod_exec_must_fail` | Command fails (exit != `0` / timeout). **Must include an embedded timeout** (`curl --max-time 5`, `nc -w 3`, etc.) | `namespace`, `label_selector`, `command` |
| `node_command_exit_zero` | Command on a lab node exits `0` (SSH on Multipass, `docker exec` on `kind`) | `node`, `command`, `stdout_contains` |
| `host_file_contains` | File exists on host or node and matches regex patterns | `location` (`host` \| `controlplane` \| `node01` \| `node02`), `path`, `regex_patterns` |
| `helm_release_state` | Helm release status, chart, and minimum revision | `namespace`, `release_name`, `expected_status`, `min_revision` |
| `service_endpoints_ready` | Minimum ready addresses behind a Service (`EndpointSlice`, fallback to `Endpoints`) | `namespace`, `service_name`, `min_ready_addresses` |
| `deployment_rollout_ready` | Completed rollout with minimum ready replicas (optional expected image) | `namespace`, `name`, `min_ready_replicas`, `expected_image` |
| `pvc_bound` | PVC is `Bound` (optional StorageClass and minimum capacity) | `namespace`, `name`, `storage_class`, `min_storage` |

## Difficulty Rubric

| Axis | `exam_standard` | `hardcore` | `boss_fight` |
| :--- | :--- | :--- | :--- |
| Prompt requirements | 1–2 | 3–4 | 4–6 |
| Resource kinds (setup + solution) | 0–2 | >= 2 | >= 3 + node infra |
| Scope | 0–1 namespace | 0–2 namespaces | Multi-namespace **or** node failure |
| Fair traps | 0 | >= 1 | >= 2 |
| Causal chain depth | 1 (action -> result) | 2 (diagnose -> repair) | >= 3 (infra -> workload -> verify) |
| Checks | 2–3 | 4–6 | 6–10 (incl. >= 1 negative check) |
| Target time | <= 4 min | <= 7 min | <= 12 min |
| Weight | 2–5 | 6–10 | 11–16 |

## Safety & Gate Rules

All scenarios must pass `app/pipeline/gates.py`:

- **Namespaces:** Declare every manifest `metadata.namespace` in `setup.namespaces`. Never deploy app workloads into `kube-system`, `default`, `kube-public`, or `kube-node-lease` (only Troubleshooting control-plane/CoreDNS scenarios may touch `kube-system`).
- **Backups:** Every `node_commands` entry modifying `/etc/kubernetes`, `/var/lib/kubelet`, or `/etc/systemd` must declare `backup_paths`.
- **Forbidden patterns:** `rm -rf /`, `mkfs`, `dd if=`, `kubeadm reset`, global `iptables -F`, deleting protected namespaces, removing `/etc/kubernetes/pki`, and `kubectl apply -f <non-stdin>` (embed YAML inline in `manifests`).
- **Images:** Use multi-arch pinned images from `IMAGE_WHITELIST` (`nginx`, `busybox`, `redis`, `postgres`, `alpine`, `httpd`, `curlimages/curl`, `registry.k8s.io/pause`, `python`, `node`, `mongo`, `mysql`, `traefik`, `envoyproxy`, `ghcr.io`).
- **`etcd` operations:** Always target `node: "controlplane"` in `node_commands` using the node's certificates under `/etc/kubernetes/pki/etcd/`.
- **Golden rule:** Right after `setup`, **at least one check MUST FAIL**. After `solution`, **100% of checks MUST PASS**.

## Validating Your Scenario

1. Place your JSON file in `scenarios/seed/<your-id>.json`.
2. Run deterministic gates (no cluster required — same command CI runs):
   ```bash
   uv run python -m app.seed validate --gates-only
   ```
3. Run a live prove-out against your local CKA Arena lab:
   ```bash
   uv run python -m app.seed validate <your-id>
   ```
4. To refresh the out-of-the-box snapshot shipped to new users (`backups/cka_arena_backup.db`, scrubbed of all personal state, duplicates, and usage counters), run:
   ```bash
   uv run python -m app.backup create --published-only
   ```
