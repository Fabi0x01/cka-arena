"""Bespoke intuitive lessons and 4-step interactive SVG diagrams for Workloads & Scheduling (wl-*, 8 topics)."""

from __future__ import annotations

from app.study.lessons import (
    BuildingBlock,
    CodeAnnotation,
    DiagramEdge,
    DiagramNode,
    DiagramStep,
    TopicLesson,
    VisualDiagram,
    WorkedExample,
    WorkedSnippet,
)

LESSONS_WORKLOADS: tuple[TopicLesson, ...] = (
    TopicLesson(
        topic_id="wl-deployments-rollouts",
        why_it_exists=(
            "If you run a bare Pod directly and its node crashes or you want to deploy a new container image version, that Pod disappears forever "
            "or causes an outage while swapping. A Deployment wraps a ReplicaSet so Kubernetes maintains the exact replica count and swaps old Pods "
            "for new ones gradually with zero downtime — and lets you roll back to the previous ReplicaSet in one command."
        ),
        mental_model="Deployment = Release Manager, ReplicaSet = Counter keeping N Pods alive for ONE exact Pod template/image, Pod = Worker. Updating the image spawns a BRAND-NEW ReplicaSet that scales up while the old ReplicaSet scales down.",
        building_blocks=(
            BuildingBlock(
                term="Deployment -> ReplicaSet -> Pod Hierarchy",
                role="Deployments never delete/recreate Pods directly; they manage versioned ReplicaSets (`rs-v1`, `rs-v2`) so old versions remain available for instant undo.",
                example="`k rollout history deploy/web` lists every kept ReplicaSet revision.",
            ),
            BuildingBlock(
                term="`RollingUpdate` (`maxSurge` & `maxUnavailable`)",
                role="Controls rollout speed vs capacity: `maxSurge` sets extra Pods allowed above desired replicas; `maxUnavailable` sets how many may be down at once.",
                example="`maxUnavailable: 0, maxSurge: 1` guarantees full capacity during every rollout step.",
            ),
            BuildingBlock(
                term="`Recreate` Strategy",
                role="Kills ALL old Pods first before starting any new Pods — needed ONLY when two versions cannot coexist (e.g., `ReadWriteOnce` DB lock).",
                example="Brief intentional downtime, zero old+new overlap.",
            ),
            BuildingBlock(
                term="Batching Edits (`rollout pause` / `resume`)",
                role="Lets you change BOTH image AND resources/env before triggering a single rollout.",
                example="`k rollout pause deploy/web` -> `set image` + `set resources` -> `k rollout resume deploy/web`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Zero-downtime RollingUpdate, recording history, and instant rollback",
            scenario="Upgrade Deployment `api` to `nginx:1.27` with zero lost capacity (`maxUnavailable: 0`) and confirm you can roll back if a release breaks.",
            snippets=(
                WorkedSnippet(
                    label="Deployment YAML strategy + imperative rollout commands",
                    code=(
                        "apiVersion: apps/v1\n"
                        "kind: Deployment\n"
                        "metadata:\n"
                        "  name: api\n"
                        "spec:\n"
                        "  replicas: 3\n"
                        "  strategy:\n"
                        "    type: RollingUpdate\n"
                        "    rollingUpdate:\n"
                        "      maxSurge: 1\n"
                        "      maxUnavailable: 0\n"
                        "  selector:\n"
                        "    matchLabels: { app: api }\n"
                        "  template:\n"
                        "    metadata:\n"
                        "      labels: { app: api }\n"
                        "    spec:\n"
                        "      containers:\n"
                        "      - name: nginx\n"
                        "        image: nginx:1.25\n\n"
                        "# Rollout & Rollback:\n"
                        "kubectl set image deploy/api nginx=nginx:1.27\n"
                        "kubectl rollout status deploy/api\n"
                        "kubectl rollout undo deploy/api"
                    ),
                    annotations=(
                        CodeAnnotation("maxUnavailable: 0, maxSurge: 1", "Spin up 1 new Pod first (4 total temporarily), wait until it passes ReadinessProbe, then terminate 1 old Pod."),
                        CodeAnnotation("kubectl set image deploy/api CONTAINER=IMAGE", "Note `nginx=` must match `containers[].name`, NOT the Deployment name!"),
                        CodeAnnotation("rollout undo", "Scales the previous ReplicaSet back to 3 immediately — no image rebuild needed."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How Deployment RollingUpdate Swaps ReplicaSets Safely",
            nodes=(
                DiagramNode("dep", "Deployment", "desired: 3 replicas", 95, 130, "gate"),
                DiagramNode("rs1", "ReplicaSet v1", "nginx:1.25 (3 -> 0)", 325, 70, "store"),
                DiagramNode("rs2", "ReplicaSet v2", "nginx:1.27 (0 -> 3)", 325, 192, "box"),
                DiagramNode("pods", "Ready Endpoints", "3 live Pods always", 605, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("dep", "rs1", "scales down"),
                DiagramEdge("dep", "rs2", "creates & scales up"),
                DiagramEdge("rs1", "pods", "old traffic"),
                DiagramEdge("rs2", "pods", "new traffic"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Steady State (Revision 1)",
                    caption="Deployment `api` owns `ReplicaSet v1` running 3 Ready Pods of `nginx:1.25`.",
                    active_nodes=("dep", "rs1", "pods"),
                    active_edges=(("dep", "rs1"), ("rs1", "pods")),
                    badge="Rev 1",
                ),
                DiagramStep(
                    title="Step 2 — Image Update Spawns ReplicaSet v2",
                    caption="`set image` updates `.spec.template`. Deployment creates `ReplicaSet v2` and surges 1 new Pod up before killing old ones.",
                    active_nodes=("dep", "rs2"),
                    active_edges=(("dep", "rs2"),),
                    badge="MaxSurge +1",
                ),
                DiagramStep(
                    title="Step 3 — Readiness Gate Checks New Pods",
                    caption="If `v2` Pods fail Readiness or CrashLoop, the rollout HALTS automatically here keeping old `v1` Pods serving traffic!",
                    active_nodes=("rs1", "rs2", "pods"),
                    active_edges=(("rs1", "pods"), ("rs2", "pods")),
                    badge="Zero Downtime",
                ),
                DiagramStep(
                    title="Step 4 — Finish or `rollout undo`",
                    caption="Once `v2` is healthy, `v1` scales to `0` (kept in history). If broken, `rollout undo` simply scales `v1` back up.",
                    active_nodes=("dep", "rs1", "rs2"),
                    active_edges=(("dep", "rs1"), ("dep", "rs2")),
                    badge="Instant Undo",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="wl-taints-affinity",
        why_it_exists=(
            "By default, Kubernetes treats worker nodes as interchangeable boxes. In reality, you have GPU nodes, SSD nodes, spot instances, "
            "or a control plane that regular user apps must NOT land on. Taints keep unwanted Pods AWAY, while nodeAffinity & nodeSelector pull Pods TOWARD specific nodes."
        ),
        mental_model="Taint = 'KEEP OUT' sign nailed onto a Node (only Pods holding a matching Toleration pass the gate — though they STILL might land elsewhere!). nodeAffinity / nodeSelector = magnet on the Pod pulling it onto a labeled Node.",
        building_blocks=(
            BuildingBlock(
                term="Node Taint (`key=value:Effect`)",
                role="Three effects control enforcement: `NoSchedule` (block new Pods), `PreferNoSchedule` (soft avoid), and `NoExecute` (block new AND evict existing running Pods without a matching toleration).",
                example="`k taint nodes node01 gpu=true:NoSchedule` (append `-` at end to untaint: `gpu=true:NoSchedule-`).",
            ),
            BuildingBlock(
                term="Pod Toleration (`operator: Equal` vs `Exists`)",
                role="Permission slip on a Pod to ignore a specific node taint. REMEMBER: toleration allows scheduling there, it does NOT guarantee scheduling there!",
                example="`operator: Exists` with no `value` tolerates ANY value for that taint key.",
            ),
            BuildingBlock(
                term="`nodeSelector` vs `nodeAffinity`",
                role="Both require node labels: `nodeSelector` does exact `key: val` equality; `nodeAffinity` adds `In`, `NotIn`, `Exists`, `Gt` plus `required` (hard) vs `preferred` (soft) weights.",
                example="Pair Taint (keep others out) + nodeAffinity (pull ONLY target Pods in) for dedicated GPU nodes!",
            ),
        ),
        worked_example=WorkedExample(
            title="Dedicating `node01` exclusively for GPU workloads (Taint + Affinity combined)",
            scenario="Only Pods belonging to team `ml` should run on `node01`, and `ml` Pods must ONLY schedule on `node01`.",
            snippets=(
                WorkedSnippet(
                    label="1) Taint & Label node01 -> 2) Pod with BOTH Toleration & nodeAffinity",
                    code=(
                        "kubectl label nodes node01 hw=gpu\n"
                        "kubectl taint nodes node01 hw=gpu:NoSchedule\n\n"
                        "apiVersion: v1\n"
                        "kind: Pod\n"
                        "metadata:\n"
                        "  name: ml-trainer\n"
                        "spec:\n"
                        "  tolerations:\n"
                        "  - key: \"hw\"\n"
                        "    operator: \"Equal\"\n"
                        "    value: \"gpu\"\n"
                        "    effect: \"NoSchedule\"\n"
                        "  affinity:\n"
                        "    nodeAffinity:\n"
                        "      requiredDuringSchedulingIgnoredDuringExecution:\n"
                        "        nodeSelectorTerms:\n"
                        "        - matchExpressions:\n"
                        "          - key: hw\n"
                        "            operator: In\n"
                        "            values: [\"gpu\"]\n"
                        "  containers:\n"
                        "  - name: trainer\n"
                        "    image: busybox\n"
                        "    command: [\"sleep\", \"3600\"]"
                    ),
                    annotations=(
                        CodeAnnotation("tolerations", "Lets `ml-trainer` survive the `NoSchedule` gate on `node01` — other regular Pods get blocked from `node01`."),
                        CodeAnnotation("nodeAffinity (requiredDuring...)", "Acts as the magnet forcing `ml-trainer` onto `hw=gpu` (`node01`) instead of drifting onto `node02`."),
                        CodeAnnotation("NoExecute vs NoSchedule", "`NoExecute` also kicks already-running un-tolerating Pods off the node (`tolerationSeconds` delays eviction)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Scheduler Filters: Affinity Magnet vs Taint Gate",
            nodes=(
                DiagramNode("pod", "Pending Pod", "toleration + affinity?", 95, 130, "actor"),
                DiagramNode("aff", "1. Label Filter", "nodeAffinity / Selector", 285, 70, "gate"),
                DiagramNode("tnt", "2. Taint Gate", "requires Toleration", 285, 192, "gate"),
                DiagramNode("n1", "node01 (tainted)", "hw=gpu:NoSchedule", 605, 70, "cluster"),
                DiagramNode("n2", "node02 (normal)", "no taints", 605, 192, "box"),
            ),
            edges=(
                DiagramEdge("pod", "aff", "attract"),
                DiagramEdge("pod", "tnt", "permission?"),
                DiagramEdge("aff", "n1", "label match"),
                DiagramEdge("tnt", "n1", "tolerated OK"),
                DiagramEdge("tnt", "n2", "toleration alone drifts!"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Regular Pod Meets Taint Gate",
                    caption="A normal Pod with no tolerations is immediately blocked from tainted `node01` and lands on normal `node02`.",
                    active_nodes=("pod", "tnt", "n2"),
                    active_edges=(("pod", "tnt"), ("tnt", "n2")),
                    broken_nodes=("n1",),
                    badge="Repelled",
                ),
                DiagramStep(
                    title="Step 2 — Toleration Alone Is NOT a Magnet",
                    caption="A Pod with ONLY a Toleration CAN land on `node01`, but the scheduler might still put it on `node02`!",
                    active_nodes=("pod", "tnt", "n1", "n2"),
                    active_edges=(("pod", "tnt"), ("tnt", "n1"), ("tnt", "n2")),
                    badge="Common Trap",
                ),
                DiagramStep(
                    title="Step 3 — Add `nodeAffinity` / `nodeSelector`",
                    caption="`requiredDuringScheduling...` filters out `node02` cleanly so ONLY `node01` (`hw=gpu`) stays eligible.",
                    active_nodes=("pod", "aff", "n1"),
                    active_edges=(("pod", "aff"), ("aff", "n1")),
                    badge="Attracted",
                ),
                DiagramStep(
                    title="Step 4 — Taint + Affinity = Dedicated Node",
                    caption="Together: normal Pods are repelled from `node01`, and `ml-trainer` is locked strictly onto `node01`.",
                    active_nodes=("pod", "aff", "tnt", "n1"),
                    active_edges=(("pod", "aff"), ("pod", "tnt"), ("aff", "n1"), ("tnt", "n1")),
                    badge="Locked Exclusively",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="wl-resources-quotas",
        why_it_exists=(
            "Without CPU and memory boundaries, one leaky container can consume all RAM on a worker node and crash critical neighbors. "
            "Requests tell the scheduler how much room to reserve; Limits enforce the ceiling (`kubelet` throttles CPU, OOMKills memory). "
            "Namespace `LimitRange` sets automatic defaults per container, while `ResourceQuota` caps total spending per team namespace."
        ),
        mental_model="Requests = Seat Reservation (used ONLY by `kube-scheduler` when placing the Pod). Limits = Speed Governor / Ceiling (enforced at runtime by Linux cgroups). LimitRange = default menu size per Pod; ResourceQuota = total team monthly budget.",
        building_blocks=(
            BuildingBlock(
                term="`requests` (Scheduling Floor)",
                role="Guaranteed minimum CPU/memory reserved on a node. Scheduler sums `requests` (never `limits`) to decide if a Pod fits (`FailedScheduling` if too high).",
                example="`cpu: 100m, memory: 128Mi` (`1000m = 1 vCPU`).",
            ),
            BuildingBlock(
                term="`limits` (Runtime Ceiling)",
                role="Exceeding CPU limit throttles the container slowly; exceeding memory limit triggers instant Linux **OOMKill (`Exit Code 137`)**.",
                example="`memory: 256Mi` -> hard cgroup memory limit.",
            ),
            BuildingBlock(
                term="`LimitRange` (Per-Container Defaults & Min/Max)",
                role="Automatically stamps `defaultRequest` and `default` limits onto Pods created without resources in that namespace.",
                example="Fixes `ResourceQuota` rejection when teams omit `requests/limits` in Deployment YAML.",
            ),
            BuildingBlock(
                term="`ResourceQuota` (Namespace Total Cap)",
                role="Caps aggregate `requests.cpu`, `limits.memory`, `pods`, `persistentvolumeclaims` across a namespace. Once active, Pods WITHOUT explicit resources (or a `LimitRange`) get rejected on creation!",
                example="`k create quota team-cap --hard=pods=10,requests.cpu=2,limits.memory=2Gi -n team-a`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Enforcing a namespace budget without breaking bare Pods via `ResourceQuota` + `LimitRange`",
            scenario="Cap namespace `team-a` at `2Gi` total memory limits, and ensure Pods without `resources:` don't fail admission.",
            snippets=(
                WorkedSnippet(
                    label="LimitRange (provides defaults) + ResourceQuota (caps total)",
                    code=(
                        "apiVersion: v1\n"
                        "kind: LimitRange\n"
                        "metadata:\n"
                        "  name: defaults\n"
                        "  namespace: team-a\n"
                        "spec:\n"
                        "  limits:\n"
                        "  - type: Container\n"
                        "    defaultRequest: { cpu: 100m, memory: 128Mi }\n"
                        "    default:        { cpu: 250m, memory: 256Mi }\n"
                        "---\n"
                        "apiVersion: v1\n"
                        "kind: ResourceQuota\n"
                        "metadata:\n"
                        "  name: team-budget\n"
                        "  namespace: team-a\n"
                        "spec:\n"
                        "  hard:\n"
                        "    pods: \"8\"\n"
                        "    requests.cpu: \"1\"\n"
                        "    limits.memory: \"2Gi\""
                    ),
                    annotations=(
                        CodeAnnotation("LimitRange defaults first", "Admission runs `LimitRanger` before checking `ResourceQuota`, filling missing requests/limits automatically."),
                        CodeAnnotation("ResourceQuota without LimitRange = Error", "When a `ResourceQuota` sets `requests.cpu`, creating `k run test --image=nginx -n team-a` fails with `forbidden: failed quota ... must specify requests.cpu` unless a `LimitRange` injects defaults."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How Requests, Limits, LimitRange & ResourceQuota Interact",
            nodes=(
                DiagramNode("pod", "Pod Spec", "may omit resources", 95, 130, "actor"),
                DiagramNode("lr", "1. LimitRange", "injects defaults", 275, 130, "gate"),
                DiagramNode("rq", "2. ResourceQuota", "checks ns budget", 455, 130, "gate"),
                DiagramNode("run", "3. Scheduler + Node", "fits request, caps limit", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("pod", "lr", "mutate"),
                DiagramEdge("lr", "rq", "validate sum"),
                DiagramEdge("rq", "run", "schedule + cgroup"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — LimitRange Fills Missing Resources",
                    caption="At admission, `LimitRange` mutates containers that omitted `requests`/`limits`, stamping safe `defaultRequest` and `default` values.",
                    active_nodes=("pod", "lr"),
                    active_edges=(("pod", "lr"),),
                    badge="Mutate Defaults",
                ),
                DiagramStep(
                    title="Step 2 — ResourceQuota Checks Namespace Budget",
                    caption="Quota adds this Pod's requests/limits to current namespace usage. Over budget (or missing resources) returns `403 Forbidden`.",
                    active_nodes=("lr", "rq"),
                    active_edges=(("lr", "rq"),),
                    badge="Budget Gate",
                ),
                DiagramStep(
                    title="Step 3 — Scheduler Packs by `requests` ONLY",
                    caption="`kube-scheduler` reserves `requests` on a node (ignoring `limits`). Sum of Pod requests > node allocatable stays `Pending`.",
                    active_nodes=("rq", "run"),
                    active_edges=(("rq", "run"),),
                    badge="Reserve Seat",
                ),
                DiagramStep(
                    title="Step 4 — Linux cgroups Enforce `limits`",
                    caption="At runtime, exceeding CPU limit slows execution (throttling); exceeding memory limit triggers `OOMKilled` (`Exit 137`).",
                    active_nodes=("run",),
                    active_edges=(),
                    badge="Throttle / OOMKill",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="wl-capacity-qos-monitoring",
        why_it_exists=(
            "When a node runs low on memory (`MemoryPressure`), `kubelet` does not kill Pods at random — it evicts Pods strictly by Quality of Service (QoS) class. "
            "Understanding `Allocatable` node math, QoS eviction order, and `kubectl top` (backed by `metrics-server`) lets you protect production workloads and find resource hogs in seconds."
        ),
        mental_model="QoS is a 3-tier airplane boarding class derived AUTOMATICALLY from your `requests`/`limits`: `Guaranteed` (first-class, `requests == limits` on all containers — last killed), `Burstable` (economy-plus, some requests < limits), `BestEffort` (standby, zero requests/limits — kicked off FIRST!).",
        building_blocks=(
            BuildingBlock(
                term="`Capacity` vs `Allocatable`",
                role="`Allocatable = Capacity - kube-reserved - system-reserved - eviction-threshold`. Scheduler and Pods only ever use `Allocatable`.",
                example="Check exact remaining room via `k describe node <name>` -> `Allocated resources:`.",
            ),
            BuildingBlock(
                term="3 QoS Classes (Never set manually!)",
                role="`Guaranteed`: every container sets BOTH CPU & memory AND `request == limit`. `Burstable`: at least one request/limit set. `BestEffort`: zero requests & limits.",
                example="Eviction priority under node pressure: `BestEffort` -> `Burstable` -> `Guaranteed`.",
            ),
            BuildingBlock(
                term="`metrics-server` + `kubectl top`",
                role="In-memory live CPU/memory usage collector (`metrics.k8s.io`). Powers BOTH `k top nodes/pods` AND HPA autoscaling!",
                example="`k top pods -A --sort-by=cpu` or `--sort-by=memory` finds the noisiest Pod in 1 second.",
            ),
        ),
        worked_example=WorkedExample(
            title="Spotting top resource consumers with `kubectl top` & configuring `Guaranteed` QoS",
            scenario="Find the highest CPU Pod across the cluster, and make `ledger-api` `Guaranteed` QoS so it survives node eviction pressure.",
            snippets=(
                WorkedSnippet(
                    label="kubectl top triage + Guaranteed QoS Pod manifest",
                    code=(
                        "# Rank live CPU & memory usage (requires metrics-server):\n"
                        "kubectl top pods -A --sort-by=cpu\n"
                        "kubectl top nodes\n\n"
                        "# Make EVERY container request == limit for Guaranteed QoS:\n"
                        "resources:\n"
                        "  requests:\n"
                        "    cpu: \"200m\"\n"
                        "    memory: \"256Mi\"\n"
                        "  limits:\n"
                        "    cpu: \"200m\"\n"
                        "    memory: \"256Mi\""
                    ),
                    annotations=(
                        CodeAnnotation("requests == limits on ALL containers", "If a Pod has 2 containers and even ONE leaves `limits` unset or higher than `requests`, the whole Pod drops from `Guaranteed` to `Burstable`!"),
                        CodeAnnotation("k top pods --containers", "Splits usage per container when troubleshooting multi-container sidecar Pods."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Node Allocatable Budget & QoS Eviction Order",
            nodes=(
                DiagramNode("cap", "Node Capacity", "OS + Allocatable", 95, 130, "store"),
                DiagramNode("be", "BestEffort", "no req / no lim", 315, 55, "box"),
                DiagramNode("bu", "Burstable", "req < limit", 315, 130, "box"),
                DiagramNode("gu", "Guaranteed", "req == limit (safe)", 315, 205, "cluster"),
                DiagramNode("kub", "kubelet + top", "evicts if MemPressure", 595, 130, "gate"),
            ),
            edges=(
                DiagramEdge("cap", "be", "low priority"),
                DiagramEdge("cap", "bu", "mid priority"),
                DiagramEdge("cap", "gu", "reserved"),
                DiagramEdge("be", "kub", "1st killed"),
                DiagramEdge("bu", "kub", "2nd killed"),
                DiagramEdge("gu", "kub", "protected last"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Subtract OS & Kubelet Reserves",
                    caption="Scheduler only counts `Allocatable` (`Capacity` minus OS, containerd/kubelet, and eviction reserves).",
                    active_nodes=("cap",),
                    active_edges=(),
                    badge="Allocatable",
                ),
                DiagramStep(
                    title="Step 2 — Kubernetes Assigns QoS Automatically",
                    caption="API server inspects every container's `requests` & `limits` and tags `.status.qosClass` (`BestEffort`, `Burstable`, or `Guaranteed`).",
                    active_nodes=("be", "bu", "gu"),
                    active_edges=(("cap", "be"), ("cap", "bu"), ("cap", "gu")),
                    badge="Auto QoS",
                ),
                DiagramStep(
                    title="Step 3 — Observe Real Usage via `kubectl top`",
                    caption="`metrics-server` polls kubelet Summary API so `kubectl top pods --sort-by=memory` shows real consumption vs limits.",
                    active_nodes=("kub",),
                    active_edges=(),
                    badge="Telemetry",
                ),
                DiagramStep(
                    title="Step 4 — Eviction Order Under MemoryPressure",
                    caption="When RAM runs critically low, `kubelet` evicts `BestEffort` FIRST, then `Burstable` exceeding requests, shielding `Guaranteed` last.",
                    active_nodes=("be", "bu", "kub"),
                    active_edges=(("be", "kub"), ("bu", "kub")),
                    broken_nodes=("be",),
                    badge="Evict BestEffort First",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="wl-hpa-autoscaling",
        why_it_exists=(
            "Traffic spikes rarely wait for a human engineer to run `kubectl scale`. HorizontalPodAutoscaler (HPA) acts as a thermostat: "
            "it checks real CPU/memory utilization every 15 seconds via `metrics-server` and automatically scales your Deployment replicas up or down within safe `minReplicas`/`maxReplicas` bounds."
        ),
        mental_model="Formula: `desiredReplicas = ceil(currentReplicas * (currentMetric / targetMetric))`. CRITICAL RULE: HPA scales against the Pod's `resources.requests` — if the Deployment omitted `resources.requests.cpu`, HPA has nothing to divide by and reports `<unknown>` forever!",
        building_blocks=(
            BuildingBlock(
                term="`spec.scaleTargetRef` + `minReplicas`/`maxReplicas`",
                role="Points HPA at a Deployment/ReplicaSet/StatefulSet and sets hard guardrails so traffic bursts or bugs never scale to 0 or 1,000 Pods.",
                example="`k autoscale deploy web --min=2 --max=6 --cpu-percent=70` creates an HPA cleanly.",
            ),
            BuildingBlock(
                term="`autoscaling/v2` Multi-Metric & `behavior`",
                role="Modern HPA API (`autoscaling/v2`) supports BOTH CPU + memory utilization AND `behavior.scaleDown.stabilizationWindowSeconds` to stop replica flapping.",
                example="Default scaleDown window is `300s` (5m) — don't panic if HPA doesn't shrink 5 seconds after traffic drops!",
            ),
            BuildingBlock(
                term="`metrics-server` + `requests.cpu` Prerequisite",
                role="Both MUST exist for percentage utilization HPA (`AverageUtilization`).",
                example="Missing `requests.cpu` shows `TARGETS: <unknown>/70%` in `kubectl get hpa`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Full `autoscaling/v2` HPA with CPU target + stabilization window",
            scenario="Scale Deployment `web` (whose containers have `requests.cpu: 100m`) between 2 and 6 replicas targeting 60% average CPU, holding scale-down steady for 120s.",
            snippets=(
                WorkedSnippet(
                    label="autoscaling/v2 HorizontalPodAutoscaler YAML",
                    code=(
                        "apiVersion: autoscaling/v2\n"
                        "kind: HorizontalPodAutoscaler\n"
                        "metadata:\n"
                        "  name: web-hpa\n"
                        "spec:\n"
                        "  scaleTargetRef:\n"
                        "    apiVersion: apps/v1\n"
                        "    kind: Deployment\n"
                        "    name: web\n"
                        "  minReplicas: 2\n"
                        "  maxReplicas: 6\n"
                        "  metrics:\n"
                        "  - type: Resource\n"
                        "    resource:\n"
                        "      name: cpu\n"
                        "      target:\n"
                        "        type: Utilization\n"
                        "        averageUtilization: 60\n"
                        "  behavior:\n"
                        "    scaleDown:\n"
                        "      stabilizationWindowSeconds: 120"
                    ),
                    annotations=(
                        CodeAnnotation("apiVersion: autoscaling/v2", "Do NOT use removed `autoscaling/v2beta2`. Keep `v2` for `behavior:` and multi-metric rules."),
                        CodeAnnotation("scaleTargetRef", "Target Deployment MUST declare `resources.requests.cpu` or `TARGETS` will display `<unknown>/60%`."),
                        CodeAnnotation("stabilizationWindowSeconds: 120", "Overrides the 300s default cooldown so HPA waits 2 minutes before removing Pods."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="HPA Thermostat Loop (metrics-server -> Scale Replicas)",
            nodes=(
                DiagramNode("pods", "App Pods", "need requests.cpu!", 95, 130, "box"),
                DiagramNode("ms", "metrics-server", "polls 15s CPU/Mem", 275, 130, "store"),
                DiagramNode("hpa", "HPA Controller", "current / target ratio", 455, 130, "gate"),
                DiagramNode("dep", "Deployment", "min..max replicas", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("pods", "ms", "kubelet stats"),
                DiagramEdge("ms", "hpa", "metrics.k8s.io"),
                DiagramEdge("hpa", "dep", "patches .spec.replicas"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Pods Declare `requests.cpu`",
                    caption="Every container sets `resources.requests.cpu` (e.g. `100m`). Without it, HPA cannot compute `% utilization` (`<unknown>`).",
                    active_nodes=("pods",),
                    active_edges=(),
                    badge="Prerequisite",
                ),
                DiagramStep(
                    title="Step 2 — metrics-server Aggregates Usage",
                    caption="Every ~15s `metrics-server` reads CPU/memory usage across Pod containers and exposes `metrics.k8s.io`.",
                    active_nodes=("pods", "ms"),
                    active_edges=(("pods", "ms"),),
                    badge="Collect",
                ),
                DiagramStep(
                    title="Step 3 — HPA Computes Desired Replicas",
                    caption="Suppose 2 Pods run at `120m` (`120%` of `100m` request) vs `60%` target: `ceil(2 * 120/60) = 4` replicas!",
                    active_nodes=("ms", "hpa"),
                    active_edges=(("ms", "hpa"),),
                    badge="Calculate",
                ),
                DiagramStep(
                    title="Step 4 — Scale Within `[min, max]` + Cooldown",
                    caption="HPA patches `Deployment.spec.replicas` clamped to `[minReplicas, maxReplicas]`, waiting `stabilizationWindowSeconds` before scaling down.",
                    active_nodes=("hpa", "dep"),
                    active_edges=(("hpa", "dep"),),
                    badge="Autoscale",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="wl-daemonsets-jobs-cron",
        why_it_exists=(
            "Not every workload is a web server running forever with N replicas. Sometimes you need exactly ONE copy of a log collector on every machine (`DaemonSet`), "
            "a batch database migration that runs once and exits cleanly (`Job`), or a nightly cleanup running on a schedule (`CronJob`)."
        ),
        mental_model="Deployment = N long-running web workers anywhere; DaemonSet = 1 security guard stationed on EVERY eligible node; Job = 1 contractor hired until `completions` finish; CronJob = alarm clock spawning a Job every cron tick.",
        building_blocks=(
            BuildingBlock(
                term="`DaemonSet` (One Pod Per Matching Node)",
                role="Automatically deploys one Pod onto every worker node (and newly added nodes!), bypassing normal replica counts. Add `tolerations` if it must also run on `controlplane`.",
                example="CNI agents (`calico-node`), `kube-proxy`, Fluentd log collectors.",
            ),
            BuildingBlock(
                term="`Job` (`completions`, `parallelism`, `restartPolicy`)",
                role="Runs containers until exit code `0`. Note `restartPolicy` MUST be `Never` or `OnFailure` (never `Always`!). Set `backoffLimit` and `activeDeadlineSeconds` to bound retries.",
                example="`k create job db-migrate --image=busybox -- sh -c 'echo migrated'`.",
            ),
            BuildingBlock(
                term="`CronJob` (`schedule`, `concurrencyPolicy`)",
                role="5-field cron schedule (`min hour dom mon dow`) spawning Jobs periodically. Use `concurrencyPolicy: Forbid` if overlapping runs would corrupt state.",
                example="`k create cronjob nightly --image=busybox --schedule='0 2 * * *' -- echo cleanup`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Running a batched `Job` with `completions` & `parallelism` and triggering a `CronJob` immediately",
            scenario="Execute a task 4 times (2 running concurrently), and create + manually test-run a nightly CronJob without waiting until 2 AM.",
            snippets=(
                WorkedSnippet(
                    label="Parallel Job YAML + manual CronJob test trigger",
                    code=(
                        "apiVersion: batch/v1\n"
                        "kind: Job\n"
                        "metadata:\n"
                        "  name: batch-hash\n"
                        "spec:\n"
                        "  completions: 4\n"
                        "  parallelism: 2\n"
                        "  backoffLimit: 3\n"
                        "  template:\n"
                        "    spec:\n"
                        "      restartPolicy: Never\n"
                        "      containers:\n"
                        "      - name: worker\n"
                        "        image: busybox\n"
                        "        command: [\"sh\", \"-c\", \"echo ok && sleep 1\"]\n\n"
                        "# Trigger an existing CronJob right now as a one-off Job:\n"
                        "kubectl create job --from=cronjob/nightly manual-test-run"
                    ),
                    annotations=(
                        CodeAnnotation("restartPolicy: Never | OnFailure", "Creating a Job with `restartPolicy: Always` (or omitting it in manual Pod templates) is rejected by apiserver!"),
                        CodeAnnotation("completions: 4, parallelism: 2", "Runs 2 Pods at a time until 4 total Pods exit 0, leaving Completed Pods inspectable for logs."),
                        CodeAnnotation("--from=cronjob/<name>", "Huge exam shortcut: triggers a CronJob immediately so you verify it succeeds without waiting for the schedule."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Workload Controllers: DaemonSet vs Job vs CronJob",
            nodes=(
                DiagramNode("ds", "DaemonSet", "1 Pod per Node", 110, 68, "box"),
                DiagramNode("cj", "CronJob", "5-field cron tick", 110, 192, "gate"),
                DiagramNode("job", "Job Controller", "completions + retries", 360, 192, "box"),
                DiagramNode("clu", "Cluster Nodes", "Running / Completed", 615, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("ds", "clu", "pins 1/node"),
                DiagramEdge("cj", "job", "spawns at tick"),
                DiagramEdge("job", "clu", "runs to exit 0"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — DaemonSet Shadows Every Node",
                    caption="When a node joins (matching any `nodeSelector`/tolerations), `DaemonSet` schedules 1 Pod there; when removed, it cleans up.",
                    active_nodes=("ds", "clu"),
                    active_edges=(("ds", "clu"),),
                    badge="Node Agent",
                ),
                DiagramStep(
                    title="Step 2 — CronJob Wakes Up on Schedule",
                    caption="At each matching minute, `CronJob` checks `concurrencyPolicy` (`Allow`, `Forbid`, `Replace`) and creates a child `Job`.",
                    active_nodes=("cj", "job"),
                    active_edges=(("cj", "job"),),
                    badge="Scheduled",
                ),
                DiagramStep(
                    title="Step 3 — Job Tracks `completions` & `backoffLimit`",
                    caption="Job spins up `parallelism` Pods using `restartPolicy: Never|OnFailure` until `completions` succeed.",
                    active_nodes=("job", "clu"),
                    active_edges=(("job", "clu"),),
                    badge="Run-to-Zero",
                ),
                DiagramStep(
                    title="Step 4 — Completed State & Test Trigger",
                    caption="Completed Pods keep logs intact (`k logs job/batch-hash`). Test any CronJob instantly via `k create job --from=cronjob/...`.",
                    active_nodes=("cj", "job", "clu"),
                    active_edges=(("cj", "job"), ("job", "clu")),
                    badge="Verified",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="wl-stateful-ha-pdb",
        why_it_exists=(
            "Deployments treat Pods like disposable cattle (`web-7d8f9`, sharing one PVC). Databases and message brokers (`etcd`, Postgres, Kafka) "
            "need stable Pod names (`db-0`, `db-1`), predictable ordered startup, their own dedicated disk per replica, and guarantees that cluster upgrades never drain all replicas at once."
        ),
        mental_model="Deployment = random numbered badges sharing one locker; StatefulSet + Headless Service = assigned seats (`db-0`, `db-1`), personal storage lockers (`volumeClaimTemplates`), and sequential ordering — guarded during drains by a `PodDisruptionBudget` (`minAvailable`).",
        building_blocks=(
            BuildingBlock(
                term="StatefulSet + Headless Service (`clusterIP: None`)",
                role="Gives every Pod a permanent ordinal identity (`db-0`, `db-1`) and stable DNS (`db-0.db-svc.ns.svc.cluster.local`).",
                example="`serviceName` in StatefulSet MUST match the Headless Service's `metadata.name`.",
            ),
            BuildingBlock(
                term="`volumeClaimTemplates`",
                role="Instead of sharing 1 PVC, automatically creates a separate PersistentVolumeClaim for each ordinal Pod (`data-db-0`, `data-db-1`).",
                example="Scaling a StatefulSet to 0 preserves PVCs safely on disk.",
            ),
            BuildingBlock(
                term="`PodDisruptionBudget` (PDB) & `PriorityClass`",
                role="PDB protects HA apps from voluntary node drains (`minAvailable` or `maxUnavailable`); `PriorityClass` lets critical Pods preempt lower-priority ones when nodes fill.",
                example="PDB with `minAvailable: 2` on 3 replicas blocks `kubectl drain` if >1 Pod would go down simultaneously.",
            ),
        ),
        worked_example=WorkedExample(
            title="Pairing a Headless Service + StatefulSet (`volumeClaimTemplates`) + PDB",
            scenario="Run a 2-replica stateful app `store` where each Pod keeps its own `1Gi` volume and stable DNS name, and block drains if fewer than 1 Pod remains Ready.",
            snippets=(
                WorkedSnippet(
                    label="Headless Service + StatefulSet + PodDisruptionBudget",
                    code=(
                        "apiVersion: v1\n"
                        "kind: Service\n"
                        "metadata: { name: store-hs }\n"
                        "spec:\n"
                        "  clusterIP: None\n"
                        "  selector: { app: store }\n"
                        "  ports: [{ port: 6379 }]\n"
                        "---\n"
                        "apiVersion: apps/v1\n"
                        "kind: StatefulSet\n"
                        "metadata: { name: store }\n"
                        "spec:\n"
                        "  serviceName: store-hs\n"
                        "  replicas: 2\n"
                        "  selector:\n"
                        "    matchLabels: { app: store }\n"
                        "  template:\n"
                        "    metadata: { labels: { app: store } }\n"
                        "    spec:\n"
                        "      containers:\n"
                        "      - { name: redis, image: redis:7-alpine, volumeMounts: [{ name: data, mountPath: /data }] }\n"
                        "  volumeClaimTemplates:\n"
                        "  - metadata: { name: data }\n"
                        "    spec:\n"
                        "      accessModes: [\"ReadWriteOnce\"]\n"
                        "      resources: { requests: { storage: 1Gi } }\n"
                        "---\n"
                        "apiVersion: policy/v1\n"
                        "kind: PodDisruptionBudget\n"
                        "metadata: { name: store-pdb }\n"
                        "spec:\n"
                        "  minAvailable: 1\n"
                        "  selector:\n"
                        "    matchLabels: { app: store }"
                    ),
                    annotations=(
                        CodeAnnotation("clusterIP: None + serviceName: store-hs", "Without the matching Headless Service, `store-0.store-hs` DNS records are NEVER created!"),
                        CodeAnnotation("volumeClaimTemplates", "Generates `data-store-0` and `data-store-1` automatically — even if `store-0` reschedules to another node, it reattaches `data-store-0`."),
                        CodeAnnotation("PodDisruptionBudget (`policy/v1`)", "Guards voluntary evictions (`kubectl drain`); `minAvailable: 100%` or `maxUnavailable: 0` will block `drain` indefinitely!"),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="StatefulSet Identity, Per-Pod PVCs & PDB Drain Guard",
            nodes=(
                DiagramNode("hs", "Headless Svc", "store-0.store-hs DNS", 100, 70, "gate"),
                DiagramNode("pdb", "PDB Guard", "minAvailable: 1", 100, 192, "gate"),
                DiagramNode("s0", "Pod store-0", "created 1st -> data-0", 380, 70, "cluster"),
                DiagramNode("s1", "Pod store-1", "created 2nd -> data-1", 380, 192, "cluster"),
                DiagramNode("pvc", "Dedicated PVCs", "data-store-0 / -1", 625, 130, "store"),
            ),
            edges=(
                DiagramEdge("hs", "s0", "DNS A"),
                DiagramEdge("hs", "s1", "DNS A"),
                DiagramEdge("pdb", "s1", "blocks drain"),
                DiagramEdge("s0", "pvc", "exclusive"),
                DiagramEdge("s1", "pvc", "exclusive"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Sequential Ordinal Startup",
                    caption="`StatefulSet` creates `store-0` first and WAITS until it is Ready before starting `store-1` (reverse order `1 -> 0` on delete).",
                    active_nodes=("s0", "s1"),
                    active_edges=(),
                    badge="Ordered",
                ),
                DiagramStep(
                    title="Step 2 — Dedicated Storage per Ordinal",
                    caption="`volumeClaimTemplates` creates separate `data-store-0` and `data-store-1` PVCs so replicas never share disk writes.",
                    active_nodes=("s0", "s1", "pvc"),
                    active_edges=(("s0", "pvc"), ("s1", "pvc")),
                    badge="Isolated Disk",
                ),
                DiagramStep(
                    title="Step 3 — Predictable Per-Pod DNS",
                    caption="Headless Service (`clusterIP: None`) resolves `store-0.store-hs` directly to `store-0`'s IP for leader election.",
                    active_nodes=("hs", "s0", "s1"),
                    active_edges=(("hs", "s0"), ("hs", "s1")),
                    badge="Stable DNS",
                ),
                DiagramStep(
                    title="Step 4 — PDB Protects Quorum During Drain",
                    caption="During `kubectl drain`, the Eviction API consults `PodDisruptionBudget` (`minAvailable`) and blocks eviction if quorum would drop.",
                    active_nodes=("pdb", "s1"),
                    active_edges=(("pdb", "s1"),),
                    badge="Drain Guard",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="wl-sidecars-security",
        why_it_exists=(
            "Containers inside the same Pod share localhost networking and mounted volumes — perfect for helper sidecars (log shipppers, mTLS proxies). "
            "Previously, regular multi-container sidecars blocked Jobs from exiting cleanly because helper containers never stopped. "
            "Native Sidecars (`initContainers` with `restartPolicy: Always`, stable in Kubernetes 1.29+) solve startup order AND clean Job exit, while `securityContext` drops root privileges."
        ),
        mental_model="Regular `initContainers` = setup crew (runs BEFORE app, exits 0). Native Sidecar (`initContainers` + `restartPolicy: Always`) = copilot started BEFORE the app, stays running beside it, and shuts down cleanly after the app finishes. `securityContext` locks down Linux user/capabilities inside.",
        building_blocks=(
            BuildingBlock(
                term="Native Sidecar (`initContainers` + `restartPolicy: Always`)",
                role="Starts in order BEFORE main containers (`startupProbe`/`readinessProbe` supported!), keeps running alongside main containers, and doesn't hang batch Jobs.",
                example="Only valid inside `spec.initContainers[]` — do NOT add `restartPolicy: Always` to a single-container Pod!",
            ),
            BuildingBlock(
                term="Pod vs Container `securityContext`",
                role="Pod-level sets `runAsNonRoot`, `runAsUser`, `fsGroup`, `seccompProfile`; Container-level overrides or adds `capabilities` (`drop: [ALL]`, `add: [NET_BIND_SERVICE]`) and `allowPrivilegeEscalation: false`.",
                example="Container `securityContext` always beats Pod `securityContext` if both set `runAsUser`.",
            ),
            BuildingBlock(
                term="Shared `emptyDir` Pattern",
                role="App container writes `/var/log/app.log` into an `emptyDir` volume; sidecar mounts the SAME volume (`readOnly: true`) and tails/forwards logs.",
                example="Because Pods run containers in one network namespace, they also talk via `127.0.0.1`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Hardened Pod running a Native Sidecar sharing an `emptyDir` volume",
            scenario="Configure a Pod with a Native Sidecar (`restartPolicy: Always`) that starts first, shares `/shared` with the main container, and runs rootless (`runAsUser: 1000`).",
            snippets=(
                WorkedSnippet(
                    label="Native Sidecar + non-root securityContext",
                    code=(
                        "apiVersion: v1\n"
                        "kind: Pod\n"
                        "metadata: { name: app-with-sidecar }\n"
                        "spec:\n"
                        "  securityContext:\n"
                        "    runAsNonRoot: true\n"
                        "    runAsUser: 1000\n"
                        "    fsGroup: 2000\n"
                        "  volumes:\n"
                        "  - name: shared-logs\n"
                        "    emptyDir: {}\n"
                        "  initContainers:\n"
                        "  - name: log-shipper\n"
                        "    image: busybox\n"
                        "    restartPolicy: Always\n"
                        "    command: [\"sh\", \"-c\", \"tail -F /logs/out.log 2>/dev/null || sleep 3600\"]\n"
                        "    volumeMounts:\n"
                        "    - { name: shared-logs, mountPath: /logs, readOnly: true }\n"
                        "  containers:\n"
                        "  - name: main-app\n"
                        "    image: busybox\n"
                        "    command: [\"sh\", \"-c\", \"while true; do date >> /logs/out.log; sleep 5; done\"]\n"
                        "    securityContext:\n"
                        "      allowPrivilegeEscalation: false\n"
                        "      capabilities: { drop: [\"ALL\"] }\n"
                        "    volumeMounts:\n"
                        "    - { name: shared-logs, mountPath: /logs }"
                    ),
                    annotations=(
                        CodeAnnotation("initContainers[].restartPolicy: Always", "Turns a regular init container into a Kubernetes 1.29+ Native Sidecar that starts first AND stays alive."),
                        CodeAnnotation("fsGroup: 2000", "Makes mounted volumes (`emptyDir`/PVC) group-owned by `2000` so UID `1000` containers can write without running as root!"),
                        CodeAnnotation("allowPrivilegeEscalation: false + drop ALL", "Exact pattern required by Pod Security Admission `restricted` namespaces."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Native Sidecar Lifecycle & Shared Pod Sandbox",
            nodes=(
                DiagramNode("sec", "securityContext", "UID 1000, drop ALL", 95, 130, "gate"),
                DiagramNode("init", "Init Sidecar", "restartPolicy: Always", 285, 70, "box"),
                DiagramNode("app", "Main Container", "writes /logs/out.log", 285, 192, "box"),
                DiagramNode("vol", "Shared emptyDir", "mountPath: /logs", 605, 130, "store"),
            ),
            edges=(
                DiagramEdge("sec", "init", "restricts"),
                DiagramEdge("sec", "app", "restricts"),
                DiagramEdge("init", "vol", "reads tail"),
                DiagramEdge("app", "vol", "writes logs"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Security Boundaries Wrap Every Container",
                    caption="Pod `securityContext` enforces non-root UID + `fsGroup` for volume permissions; container settings drop Linux capabilities.",
                    active_nodes=("sec",),
                    active_edges=(),
                    badge="Least Privilege",
                ),
                DiagramStep(
                    title="Step 2 — Native Sidecar Starts FIRST",
                    caption="`initContainers` with `restartPolicy: Always` starts (and passes any startup/readiness probe) BEFORE `main-app` launches.",
                    active_nodes=("sec", "init"),
                    active_edges=(("sec", "init"),),
                    badge="Starts First",
                ),
                DiagramStep(
                    title="Step 3 — Both Share `emptyDir` & `localhost`",
                    caption="`main-app` launches and shares both `emptyDir` files and `127.0.0.1` loopback with the running sidecar.",
                    active_nodes=("init", "app", "vol"),
                    active_edges=(("init", "vol"), ("app", "vol")),
                    badge="Co-Running",
                ),
                DiagramStep(
                    title="Step 4 — Clean Shutdown on Completion",
                    caption="Unlike legacy multi-container sidecars, when `main-app` finishes in a Job, `kubelet` terminates the Native Sidecar cleanly so Job succeeds.",
                    active_nodes=("init", "app"),
                    active_edges=(),
                    badge="Clean Exit",
                ),
            ),
        ),
    ),
)

