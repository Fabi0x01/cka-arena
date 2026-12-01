"""Bespoke intuitive lessons and 4-step interactive SVG diagrams for Domain 1 (ca-*, 11 topics)."""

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

LESSONS_ARCH: tuple[TopicLesson, ...] = (
    TopicLesson(
        topic_id="ca-rbac-foundations",
        why_it_exists=(
            "Every Pod, CI runner, and engineer talks to the Kubernetes API server. Without RBAC, any compromised container "
            "or junior script could delete Production Deployments or read database Secrets across every namespace. "
            "RBAC lets you lock every identity down to the exact resources and verbs it actually needs — and nothing else."
        ),
        mental_model="Think of building security: Subjects = who holds the badge, Role = which doors it opens, RoleBinding = gluing the badge to those doors inside ONE floor (namespace).",
        building_blocks=(
            BuildingBlock(
                term="Subject (User, Group, or ServiceAccount)",
                role="The caller making an HTTP request to `kube-apiserver`. Apps inside Pods use ServiceAccounts; humans use X.509 User certs or Groups.",
                example="`ServiceAccount: inspector` in namespace `app` (or `--as=system:serviceaccount:app:inspector`).",
            ),
            BuildingBlock(
                term="Role vs ClusterRole (The Rulebook)",
                role="Lists allowed `apiGroups`, `resources`, and `verbs`. A Role only exists inside a single namespace; a ClusterRole is defined cluster-wide.",
                example="`Role` allows `get, list` on `pods`; `ClusterRole` allows `get, list` on `nodes`.",
            ),
            BuildingBlock(
                term="RoleBinding vs ClusterRoleBinding (The Glue)",
                role="Attaches one Rulebook to one or more Subjects. IMPORTANT: binding a ClusterRole with a RoleBinding scopes those rules ONLY to the RoleBinding's namespace.",
                example="`RoleBinding` in `payments` referencing built-in ClusterRole `view` gives read-only access inside `payments` only.",
            ),
            BuildingBlock(
                term="`kubectl auth can-i`",
                role="Dry-run permission tester that asks the API server directly whether an identity may run a verb, without changing anything.",
                example="`k auth can-i delete pods -n app --as=system:serviceaccount:app:inspector` -> `no`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Granting read-only Pod visibility without touching Deployments or other namespaces",
            scenario="A monitoring Pod in namespace `payments` needs to list Pods and read Pod logs, but must be blocked from deleting Pods or reading Secrets.",
            snippets=(
                WorkedSnippet(
                    label="Role + RoleBinding + ServiceAccount",
                    code=(
                        "apiVersion: rbac.authorization.k8s.io/v1\n"
                        "kind: Role\n"
                        "metadata:\n"
                        "  name: pod-observer\n"
                        "  namespace: payments\n"
                        "rules:\n"
                        "- apiGroups: [\"\"]\n"
                        "  resources: [\"pods\", \"pods/log\"]\n"
                        "  verbs: [\"get\", \"list\", \"watch\"]\n"
                        "---\n"
                        "apiVersion: rbac.authorization.k8s.io/v1\n"
                        "kind: RoleBinding\n"
                        "metadata:\n"
                        "  name: bind-observer\n"
                        "  namespace: payments\n"
                        "subjects:\n"
                        "- kind: ServiceAccount\n"
                        "  name: metrics-agent\n"
                        "  namespace: payments\n"
                        "roleRef:\n"
                        "  kind: Role\n"
                        "  name: pod-observer\n"
                        "  apiGroup: rbac.authorization.k8s.io"
                    ),
                    annotations=(
                        CodeAnnotation("apiGroups: [\"\"]", "Core resources like Pods, Services, ConfigMaps, and Secrets live in the empty core group `\"\"`. Deployments live in `\"apps\"`."),
                        CodeAnnotation("resources: [\"pods\", \"pods/log\"]", "Subresources such as `pods/log` or `pods/exec` must be granted explicitly; `pods` alone does NOT grant log reads."),
                        CodeAnnotation("roleRef (immutable)", "Points to `pod-observer`. Once created, `roleRef` cannot be changed with `kubectl edit` — you must delete and recreate the binding."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How kube-apiserver Evaluates an RBAC Request",
            nodes=(
                DiagramNode("req", "Pod / User", "SA token or cert", 90, 130, "actor"),
                DiagramNode("rb", "RoleBinding", "ns: payments", 275, 70, "gate"),
                DiagramNode("role", "Role Rules", "pods: get,list", 460, 70, "box"),
                DiagramNode("crb", "ClusterRoleBinding", "cluster-wide", 275, 192, "gate"),
                DiagramNode("allow", "API Decision", "Allow or 403 Deny", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("req", "rb", "1. namespace req"),
                DiagramEdge("rb", "role", "2. checks rules"),
                DiagramEdge("role", "allow", "3. match -> OK"),
                DiagramEdge("req", "crb", "cluster-wide req"),
                DiagramEdge("crb", "allow", "all namespaces"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Caller authenticates",
                    caption="A Pod sends its ServiceAccount bearer token (or a human sends a client cert) to kube-apiserver. Kubernetes now knows WHO is calling.",
                    active_nodes=("req",),
                    active_edges=(),
                    badge="AuthN",
                ),
                DiagramStep(
                    title="Step 2 — Default Deny + Binding Lookup",
                    caption="Authorization starts at DENY ALL. For a namespaced call (`-n payments`), apiserver checks RoleBindings in `payments` matching that caller.",
                    active_nodes=("req", "rb"),
                    active_edges=(("req", "rb"),),
                    badge="Match Subject",
                ),
                DiagramStep(
                    title="Step 3 — Rule Evaluation (apiGroup + resource + verb)",
                    caption="The RoleBinding points to a Role (or ClusterRole clamped to `payments`). Rules only allow; there are never deny rules.",
                    active_nodes=("rb", "role", "allow"),
                    active_edges=(("rb", "role"), ("role", "allow")),
                    badge="200 OK",
                ),
                DiagramStep(
                    title="Step 4 — Cluster-wide alternative or Forbidden",
                    caption="Cluster resources like `nodes` require a ClusterRoleBinding instead. If neither matches the verb/resource, apiserver returns 403 Forbidden.",
                    active_nodes=("req", "crb", "allow"),
                    active_edges=(("req", "crb"), ("crb", "allow")),
                    broken_nodes=("crb",),
                    badge="Scope Check",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-kubeadm-bootstrap",
        why_it_exists=(
            "Kubernetes does not install itself as one single binary; it is a stack of Linux kernel rules, a container runtime (`containerd`), "
            "`kubelet`, and control-plane static Pods. `kubeadm` is the official orchestrator that generates PKI certs, wires those static Pods, "
            "and hands you a single `kubeadm join` command to attach worker machines cleanly."
        ),
        mental_model="Bootstrapping a node is like building a house: 1) Prepare the Linux foundation (swap off + kernel bridge + cgroups), 2) Start containerd + kubelet, 3) Pour control plane with `kubeadm init`, 4) Plug in CNI networking so nodes wake up Ready.",
        building_blocks=(
            BuildingBlock(
                term="Kernel Preflight (`overlay`, `br_netfilter`, swap off)",
                role="Lets Linux forward IPv4 packets across container bridges and keeps kubelet memory accounting predictable.",
                example="`swapoff -a`, `modprobe br_netfilter`, `net.ipv4.ip_forward = 1`.",
            ),
            BuildingBlock(
                term="CRI Runtime (`containerd` + `SystemdCgroup`)",
                role="Actually pulls images and starts containers on behalf of `kubelet`. Both MUST agree on `systemd` as the cgroup driver.",
                example="`SystemdCgroup = true` inside `/etc/containerd/config.toml`.",
            ),
            BuildingBlock(
                term="`kubeadm init --pod-network-cidr`",
                role="Turns the first node into the Control Plane by generating `/etc/kubernetes/pki/*`, `admin.conf`, and static Pod YAML in `/etc/kubernetes/manifests/`.",
                example="`kubeadm init --pod-network-cidr=10.244.0.0/16` (must match your CNI range!).",
            ),
            BuildingBlock(
                term="Bootstrap Token (`kubeadm join`)",
                role="Short-lived 24h token + CA hash allowing new worker (or HA `--control-plane`) machines to join securely.",
                example="`kubeadm token create --print-join-command` prints the exact one-liner.",
            ),
        ),
        worked_example=WorkedExample(
            title="Clean 4-step node bootstrap sequence from bare Ubuntu VM to Ready cluster",
            scenario="You are handed two fresh VMs (`controlplane` and `node01`). Here is how each config file feeds `kubeadm init` and `join`.",
            snippets=(
                WorkedSnippet(
                    label="1) Kernel + containerd -> 2) kubeadm init -> 3) admin.conf -> 4) CNI + join",
                    code=(
                        "# On ALL nodes:\n"
                        "sudo swapoff -a\n"
                        "printf \"overlay\\nbr_netfilter\\n\" | sudo tee /etc/modules-load.d/k8s.conf\n"
                        "printf \"net.bridge.bridge-nf-call-iptables = 1\\nnet.ipv4.ip_forward = 1\\n\" | sudo tee /etc/sysctl.d/k8s.conf\n"
                        "sudo sysctl --system\n\n"
                        "# On controlplane:\n"
                        "sudo kubeadm init --pod-network-cidr=192.168.0.0/16\n"
                        "mkdir -p $HOME/.kube && sudo cp /etc/kubernetes/admin.conf $HOME/.kube/config\n"
                        "kubectl apply -f calico.yaml\n\n"
                        "# On worker node:\n"
                        "sudo kubeadm join 10.0.0.10:6443 --token abcdef.0123456789abcdef --discovery-token-ca-cert-hash sha256:..."
                    ),
                    annotations=(
                        CodeAnnotation("swapoff -a & sysctl --system", "Without `ip_forward = 1` and `br_netfilter`, Pod traffic cannot cross node boundaries and `kubeadm init` fails preflight."),
                        CodeAnnotation("--pod-network-cidr=192.168.0.0/16", "Allocates per-node Pod subnets. Choosing the wrong CIDR causes CNI Pods to crash or misroute traffic."),
                        CodeAnnotation("Nodes remain NotReady before CNI", "`kubeadm init` finishes with nodes `NotReady` until Calico/Flannel/Cilium writes its config into `/etc/cni/net.d/`."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="kubeadm Bootstrap Sequence",
            nodes=(
                DiagramNode("os", "1. OS & Kernel", "swap off, ip_forward=1", 90, 130, "box"),
                DiagramNode("cri", "2. containerd + CRI", "SystemdCgroup = true", 270, 130, "gate"),
                DiagramNode("init", "3. kubeadm init", "PKI + Static Pods", 450, 130, "cluster"),
                DiagramNode("cni", "4. CNI + join", "Nodes -> Ready", 630, 130, "store"),
            ),
            edges=(
                DiagramEdge("os", "cri", "preflight ok"),
                DiagramEdge("cri", "init", "runtime socket"),
                DiagramEdge("init", "cni", "NotReady -> CNI"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Kernel & Swap Preflight",
                    caption="Disable swap and turn on `overlay`, `br_netfilter`, and `ip_forward = 1` so Linux can bridge container packets.",
                    active_nodes=("os",),
                    active_edges=(),
                    badge="Preflight",
                ),
                DiagramStep(
                    title="Step 2 — Match cgroup drivers",
                    caption="Configure `containerd` with `SystemdCgroup = true` and restart it. Mismatched cgroups make `kubelet` crash-loop later.",
                    active_nodes=("os", "cri"),
                    active_edges=(("os", "cri"),),
                    badge="CRI Ready",
                ),
                DiagramStep(
                    title="Step 3 — Control Plane Initialization",
                    caption="`kubeadm init` builds PKI certs in `/etc/kubernetes/pki` and drops `apiserver`, `etcd`, `scheduler`, `controller-manager` static Pods.",
                    active_nodes=("cri", "init"),
                    active_edges=(("cri", "init"),),
                    badge="Control Plane",
                ),
                DiagramStep(
                    title="Step 4 — Install CNI & Join Workers",
                    caption="Until CNI is applied, nodes stay `NotReady`. Apply CNI matching `--pod-network-cidr`, then run `kubeadm join` on workers.",
                    active_nodes=("init", "cni"),
                    active_edges=(("init", "cni"),),
                    badge="Ready",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-etcd-backup-restore",
        why_it_exists=(
            "`etcd` is the single brain and hard drive of your entire Kubernetes cluster: every Pod, Deployment, Secret, Service, and RBAC rule "
            "lives inside it. If a control plane disk dies or someone deletes critical objects, an `etcd` snapshot is the ONLY way to rewind "
            "the entire cluster state back to an exact point in time."
        ),
        mental_model="Backing up `etcd` is taking a photograph of the cluster's database while it runs (`etcdutl/etcdctl snapshot save`). Restoring is offline: unpack the photo into a NEW folder (`--data-dir`) and tell `etcd.yaml` to point to that new folder.",
        building_blocks=(
            BuildingBlock(
                term="`etcdctl` + Mutual TLS Flags",
                role="In kubeadm, `etcd` refuses unauthenticated callers. Every `snapshot save` needs 4 flags straight out of `etcd.yaml`: endpoint, CA, cert, key.",
                example="`--endpoints=127.0.0.1:2379 --cacert=/etc/kubernetes/pki/etcd/ca.crt ...`",
            ),
            BuildingBlock(
                term="Snapshot Save (Online & Safe)",
                role="Streams a consistent database file (`backup.db`) without stopping Kubernetes or causing downtime.",
                example="`ETCDCTL_API=3 etcdctl ... snapshot save /tmp/etcd.db`.",
            ),
            BuildingBlock(
                term="Snapshot Restore (Offline to NEW dir)",
                role="Unpacks `backup.db` into a brand-new empty directory on disk so it never corrupts live database files.",
                example="`etcdutl snapshot restore /tmp/etcd.db --data-dir=/var/lib/etcd-restored`.",
            ),
            BuildingBlock(
                term="Static Pod Manifest Repointing",
                role="`kubelet` watches `/etc/kubernetes/manifests/etcd.yaml`. Changing the `hostPath` from `/var/lib/etcd` to `/var/lib/etcd-restored` restarts `etcd` automatically on the restored DB.",
                example="Update BOTH `volumeMounts` (leave `/var/lib/etcd` inside container) OR `volumes[].hostPath.path`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Finding the exact TLS flags in `/etc/kubernetes/manifests/etcd.yaml` and restoring cleanly",
            scenario="You never need to memorize certificate filenames — read them directly from the running `etcd` static Pod manifest on the controlplane node.",
            snippets=(
                WorkedSnippet(
                    label="1) Backup flags -> 2) Offline restore -> 3) Repoint hostPath",
                    code=(
                        "# Inspect live certs right in etcd.yaml:\n"
                        "grep -E 'listen-client|trusted-ca|cert-file|key-file|data-dir' /etc/kubernetes/manifests/etcd.yaml\n\n"
                        "# Take online snapshot (always force API v3):\n"
                        "ETCDCTL_API=3 etcdctl \\\n"
                        "  --endpoints=https://127.0.0.1:2379 \\\n"
                        "  --cacert=/etc/kubernetes/pki/etcd/ca.crt \\\n"
                        "  --cert=/etc/kubernetes/pki/etcd/server.crt \\\n"
                        "  --key=/etc/kubernetes/pki/etcd/server.key \\\n"
                        "  snapshot save /tmp/snapshot.db\n\n"
                        "# Restore into a NEW directory:\n"
                        "ETCDCTL_API=3 etcdutl snapshot restore /tmp/snapshot.db --data-dir=/var/lib/etcd-restored\n\n"
                        "# Edit ONLY hostPath.path -> /var/lib/etcd-restored in /etc/kubernetes/manifests/etcd.yaml"
                    ),
                    annotations=(
                        CodeAnnotation("ETCDCTL_API=3", "Always ensure v3 API; older `etcdctl` defaults to v2 unless set."),
                        CodeAnnotation("Restore needs NO TLS certs", "Because `etcdctl/etcdutl snapshot restore` only reads a local file and writes to a new local directory, no running server or TLS flags are needed!"),
                        CodeAnnotation("Edit volumes.hostPath.path ONLY", "Leave container `--data-dir` and `mountPath` untouched at `/var/lib/etcd`. Updating `hostPath.path` swaps the underlying disk folder cleanly."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="etcd Online Backup vs Offline Restore Flow",
            nodes=(
                DiagramNode("live", "Live etcd DB", "/var/lib/etcd", 100, 130, "store"),
                DiagramNode("snap", "Snapshot File", "/tmp/snapshot.db", 280, 130, "box"),
                DiagramNode("rest", "New Data Dir", "/var/lib/etcd-restored", 460, 130, "store"),
                DiagramNode("yaml", "etcd.yaml", "hostPath + restart", 630, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("live", "snap", "1. TLS save"),
                DiagramEdge("snap", "rest", "2. offline restore"),
                DiagramEdge("rest", "yaml", "3. repoint hostPath"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Save Online Snapshot with TLS",
                    caption="Read `--cacert`, `--cert`, and `--key` from `etcd.yaml`, then run `etcdctl snapshot save`. Live Pods continue running untouched.",
                    active_nodes=("live", "snap"),
                    active_edges=(("live", "snap"),),
                    badge="Online Safe",
                ),
                DiagramStep(
                    title="Step 2 — Verify Snapshot Integrity",
                    caption="Optional sanity check: `etcdutl snapshot status /tmp/snapshot.db -w table` confirms keys and revision count before touching anything.",
                    active_nodes=("snap",),
                    active_edges=(),
                    badge="Verify DB",
                ),
                DiagramStep(
                    title="Step 3 — Restore to a Brand-New Directory",
                    caption="Run `snapshot restore --data-dir=/var/lib/etcd-restored` into a NEW folder (never overwrite `/var/lib/etcd` in place).",
                    active_nodes=("snap", "rest"),
                    active_edges=(("snap", "rest"),),
                    badge="Offline Unpack",
                ),
                DiagramStep(
                    title="Step 4 — Repoint `etcd.yaml` hostPath",
                    caption="Update `volumes[].hostPath.path` in `/etc/kubernetes/manifests/etcd.yaml`. Kubelet automatically restarts `etcd` and `kube-apiserver` reconnects.",
                    active_nodes=("rest", "yaml"),
                    active_edges=(("rest", "yaml"),),
                    badge="Cluster Restored",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-kubeadm-upgrades",
        why_it_exists=(
            "Kubernetes releases a new minor version every few months and only supports one minor step at a time (`1.30 -> 1.31`, never `1.30 -> 1.32`). "
            "Upgrading carelessly kills running user traffic or breaks version skew rules (`kubelet` can never be newer than `kube-apiserver`). "
            "`kubeadm` gives you a strict, zero-surprise sequence."
        ),
        mental_model="Upgrading a cluster is always Top-Down & One-Node-at-a-Time: 1) Drain node cleanly -> 2) Upgrade `kubeadm` first -> 3) Upgrade control plane (or `kubeadm upgrade node` on workers) -> 4) Upgrade `kubelet` + `kubectl` & uncordon.",
        building_blocks=(
            BuildingBlock(
                term="Drain & Uncordon",
                role="`kubectl drain` cordons a node (stops new Pods) and safely evicts running Pods elsewhere before rebooting or upgrading `kubelet`.",
                example="`k drain node01 --ignore-daemonsets --delete-emptydir-data` -> upgrade -> `k uncordon node01`.",
            ),
            BuildingBlock(
                term="`kubeadm` Upgrade First",
                role="`kubeadm` itself must reach the target version (`apt-get install kubeadm=1.31.x-*`) BEFORE it can upgrade control-plane manifests or node configs.",
                example="`kubeadm upgrade plan` shows exact available version; `kubeadm upgrade apply v1.31.1` runs on first CP.",
            ),
            BuildingBlock(
                term="Control Plane vs Worker Command",
                role="Primary controlplane runs `kubeadm upgrade apply v1.31.x`; secondary controlplanes and ALL worker nodes run `kubeadm upgrade node`.",
                example="Never run `upgrade apply` on a worker node!",
            ),
            BuildingBlock(
                term="`kubelet` + `kubectl` + Daemon Reload",
                role="Once control plane is upgraded, upgrade `kubelet` + `kubectl` packages, reload systemd, and restart `kubelet`.",
                example="`systemctl daemon-reload && systemctl restart kubelet`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Full 1.30 -> 1.31 minor upgrade order on primary controlplane",
            scenario="Upgrading `controlplane` from `v1.30.x` to `v1.31.2` while preserving running workloads.",
            snippets=(
                WorkedSnippet(
                    label="Drain -> kubeadm -> upgrade apply -> kubelet/kubectl -> uncordon",
                    code=(
                        "# 1. From workstation:\n"
                        "kubectl drain controlplane --ignore-daemonsets\n\n"
                        "# 2. SSH to controlplane (Debian/Ubuntu example):\n"
                        "sudo apt-mark unhold kubeadm kubelet kubectl\n"
                        "sudo apt-get update && sudo apt-get install -y kubeadm='1.31.2-*'\n"
                        "sudo kubeadm upgrade plan\n"
                        "sudo kubeadm upgrade apply v1.31.2\n\n"
                        "# 3. Upgrade kubelet & kubectl:\n"
                        "sudo apt-get install -y kubelet='1.31.2-*' kubectl='1.31.2-*'\n"
                        "sudo systemctl daemon-reload && sudo systemctl restart kubelet\n"
                        "sudo apt-mark hold kubeadm kubelet kubectl\n\n"
                        "# 4. From workstation:\n"
                        "kubectl uncordon controlplane"
                    ),
                    annotations=(
                        CodeAnnotation("apt-mark unhold / hold", "Kubernetes packages are held by default so regular `apt upgrade` doesn't accidentally bump Kubernetes versions."),
                        CodeAnnotation("--ignore-daemonsets", "DaemonSets (like CNI or kube-proxy) belong to every node and cannot be evicted; drain refuses to run without this flag."),
                        CodeAnnotation("Worker difference", "On `node01`, replace `upgrade apply v1.31.2` with `sudo kubeadm upgrade node` after upgrading `kubeadm`."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Top-Down Kubernetes Node Upgrade Pipeline",
            nodes=(
                DiagramNode("drain", "1. Drain Node", "cordon + evict Pods", 90, 130, "gate"),
                DiagramNode("adm", "2. Upgrade kubeadm", "apt unhold + install", 270, 130, "box"),
                DiagramNode("ctrl", "3. upgrade apply / node", "CP static Pods or node", 450, 130, "cluster"),
                DiagramNode("kub", "4. kubelet + uncordon", "restart + schedule", 630, 130, "store"),
            ),
            edges=(
                DiagramEdge("drain", "adm", "Pods moved"),
                DiagramEdge("adm", "ctrl", "plan -> apply"),
                DiagramEdge("ctrl", "kub", "restart + ready"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Cordon & Drain Safely",
                    caption="Mark the target node unschedulable and evict Pods with `--ignore-daemonsets` so live traffic moves cleanly first.",
                    active_nodes=("drain",),
                    active_edges=(),
                    badge="Safe Eviction",
                ),
                DiagramStep(
                    title="Step 2 — Upgrade `kubeadm` Package First",
                    caption="Unhold and upgrade ONLY `kubeadm` initially. Run `kubeadm upgrade plan` to confirm the exact target patch version.",
                    active_nodes=("drain", "adm"),
                    active_edges=(("drain", "adm"),),
                    badge="Tooling Ready",
                ),
                DiagramStep(
                    title="Step 3 — Upgrade Cluster or Node Config",
                    caption="On the first control plane run `kubeadm upgrade apply vX.Y.Z`. On workers (and extra CPs) run `kubeadm upgrade node`.",
                    active_nodes=("adm", "ctrl"),
                    active_edges=(("adm", "ctrl"),),
                    badge="Version Skew OK",
                ),
                DiagramStep(
                    title="Step 4 — Upgrade `kubelet` + `kubectl` & Uncordon",
                    caption="Install matching `kubelet`/`kubectl`, re-hold packages, `systemctl restart kubelet`, and finally `kubectl uncordon`.",
                    active_nodes=("ctrl", "kub"),
                    active_edges=(("ctrl", "kub"),),
                    badge="Node Upgraded",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-tls-csr-certs",
        why_it_exists=(
            "Kubernetes doesn't have a built-in `kubectl create user` database. Every human user and control-plane component proves who they are "
            "using TLS client certificates signed by the cluster's Certificate Authority (`ca.crt`). Understanding CSRs and PKI expiry saves you both "
            "when onboarding new engineers and when cluster certs expire silently after 1 year."
        ),
        mental_model="The CSR's Common Name (`CN`) becomes your Kubernetes username (`User`) and its Organization (`O`) becomes your group (`Group`). Signing the CSR with the Kubernetes CA is like stamping a passport; RBAC then decides which doors that passport opens.",
        building_blocks=(
            BuildingBlock(
                term="CSR File (`openssl`) -> Kubernetes `CertificateSigningRequest`",
                role="Developer generates a private key + `.csr` locally (`/CN=jane/O=ops`), base64-encodes it, and submits a `CertificateSigningRequest` object.",
                example="`signerName: kubernetes.io/kube-apiserver-client` for user auth certs.",
            ),
            BuildingBlock(
                term="`kubectl certificate approve`",
                role="Cluster admin approves the pending CSR; the controller-manager signs it with the cluster CA and populates `.status.certificate`.",
                example="`k certificate approve jane-csr`, then decode `.status.certificate` with `base64 -d`.",
            ),
            BuildingBlock(
                term="`kubeadm certs check-expiration` & `renew`",
                role="Audits and renews kubeadm's own control-plane certs (`apiserver`, `front-proxy`, `etcd`) in one shot.",
                example="`sudo kubeadm certs check-expiration` / `sudo kubeadm certs renew all`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Onboarding developer `dev-jane` with CSR approval and signed cert extraction",
            scenario="You already have `jane.csr` on disk (`CN=jane, O=developers`). Submit it to Kubernetes, approve it, and extract `jane.crt`.",
            snippets=(
                WorkedSnippet(
                    label="1) Create CSR YAML -> 2) Approve -> 3) Extract signed .crt",
                    code=(
                        "# Encode CSR on one clean line:\n"
                        "CSR_B64=$(base64 -w 0 < jane.csr 2>/dev/null || base64 < jane.csr | tr -d '\\n')\n\n"
                        "cat <<EOF | kubectl apply -f -\n"
                        "apiVersion: certificates.k8s.io/v1\n"
                        "kind: CertificateSigningRequest\n"
                        "metadata:\n"
                        "  name: jane-access\n"
                        "spec:\n"
                        "  request: ${CSR_B64}\n"
                        "  signerName: kubernetes.io/kube-apiserver-client\n"
                        "  expirationSeconds: 86400\n"
                        "  usages: [\"client auth\"]\n"
                        "EOF\n\n"
                        "kubectl certificate approve jane-access\n"
                        "kubectl get csr jane-access -o jsonpath='{.status.certificate}' | base64 -d > jane.crt"
                    ),
                    annotations=(
                        CodeAnnotation("base64 without newlines", "YAML strings in `spec.request` break if `base64` wraps lines at 76 chars; `-w 0` (Linux) or `tr -d '\\n'` (macOS) prevents syntax errors."),
                        CodeAnnotation("signerName & usages", "User auth CSRs MUST set `signerName: kubernetes.io/kube-apiserver-client` and `usages: [\"client auth\"]`."),
                        CodeAnnotation("Authentication != Authorization", "Signing `jane.crt` proves she IS `jane`, but she still gets 403 Forbidden until you create a `RoleBinding` for `User: jane`."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="User Certificate Onboarding & Signing Flow",
            nodes=(
                DiagramNode("key", "1. Key + .csr", "CN=jane, O=devs", 90, 130, "actor"),
                DiagramNode("kcsr", "2. K8s CSR Object", "Pending approval", 270, 130, "box"),
                DiagramNode("ca", "3. Approve & Sign", "controller-manager", 450, 130, "gate"),
                DiagramNode("crt", "4. kubeconfig + RBAC", "jane.crt -> User jane", 630, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("key", "kcsr", "base64 request"),
                DiagramEdge("kcsr", "ca", "k certificate approve"),
                DiagramEdge("ca", "crt", "status.certificate"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Private Key + CSR",
                    caption="User creates private key + `.csr` with OpenSSL. The Subject `/CN=jane` is the future Kubernetes username.",
                    active_nodes=("key",),
                    active_edges=(),
                    badge="Private Key Stays Local",
                ),
                DiagramStep(
                    title="Step 2 — Submit Kubernetes CSR",
                    caption="Admin applies a `CertificateSigningRequest` containing the single-line base64 `.csr` and `signerName: kubernetes.io/kube-apiserver-client`.",
                    active_nodes=("key", "kcsr"),
                    active_edges=(("key", "kcsr"),),
                    badge="Condition: Pending",
                ),
                DiagramStep(
                    title="Step 3 — Approve & Sign with Cluster CA",
                    caption="`kubectl certificate approve` triggers `kube-controller-manager` to sign the CSR and store the `.crt` in `.status.certificate`.",
                    active_nodes=("kcsr", "ca"),
                    active_edges=(("kcsr", "ca"),),
                    badge="Approved,Issued",
                ),
                DiagramStep(
                    title="Step 4 — Build kubeconfig + Bind RBAC",
                    caption="Decode `.status.certificate` to `jane.crt`, plug into kubeconfig (`set-credentials`), and bind a Role to `User: jane`.",
                    active_nodes=("ca", "crt"),
                    active_edges=(("ca", "crt"),),
                    badge="Ready to Auth",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-kubeconfig-jsonpath",
        why_it_exists=(
            "In the real CKA exam you jump between multiple clusters (`k8s`, `ek8s`, `hk8s`) and extract exact fields (Pod IPs, sorted volumes, "
            "node ExternalIPs) into text files. Losing points because you forgot to run `kubectl config use-context` — or wasted 5 minutes parsing YAML "
            "manually instead of using `--sort-by` + `jsonpath` — is completely avoidable."
        ),
        mental_model="A `kubeconfig` file is just a phonebook with 3 sections: `clusters` (WHERE the API server lives), `users` (HOW you authenticate), and `contexts` (links Cluster + User + default Namespace into a switchable preset).",
        building_blocks=(
            BuildingBlock(
                term="3-Part Context Tuple",
                role="Every context binds one entry from `clusters[]` + one entry from `users[]` + an optional default `namespace`.",
                example="`k config set-context ops --cluster=prod --user=jane --namespace=payments`.",
            ),
            BuildingBlock(
                term="`kubectl config use-context` & `KUBECONFIG`",
                role="Switches your active `current-context` immediately; `KUBECONFIG=file1:file2` merges multiple files temporarily.",
                example="`k config get-contexts` shows `*` beside the currently active cluster.",
            ),
            BuildingBlock(
                term="`jsonpath` & `custom-columns`",
                role="Extracts exact fields cleanly without awk/sed guesswork — especially across lists using `{range .items[*]}`.",
                example="`k get nodes -o jsonpath='{range .items[*]}{.metadata.name}{\"\\t\"}{.status.addresses[0].address}{\"\\n\"}{end}'`.",
            ),
            BuildingBlock(
                term="Server-side Sorting (`--sort-by`)",
                role="Sorts objects deterministically by any JSONPath field right inside `kubectl`.",
                example="`k get pv --sort-by=.spec.capacity.storage`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Extracting sorted PV capacity or Node IPs cleanly and wiring a kubeconfig context",
            scenario="Write every cluster Node name and InternalIP one per line, and create a new context pointing to namespace `staging`.",
            snippets=(
                WorkedSnippet(
                    label="Clean jsonpath loop + safe context creation",
                    code=(
                        "# Extract Node names + IPs cleanly with newline loops:\n"
                        "kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name} {.status.addresses[?(@.type==\"InternalIP\")].address}{\"\\n\"}{end}'\n\n"
                        "# Even easier for quick exam scripts — custom-columns without headers:\n"
                        "kubectl get nodes --no-headers -o custom-columns=NAME:.metadata.name,IP:.status.addresses[0].address\n\n"
                        "# Create/switch a context inside a specific kubeconfig file:\n"
                        "kubectl --kubeconfig=/tmp/lab.kubeconfig config set-context staging-ctx \\\n"
                        "  --cluster=kubernetes --user=kubernetes-admin --namespace=staging\n"
                        "kubectl --kubeconfig=/tmp/lab.kubeconfig config use-context staging-ctx"
                    ),
                    annotations=(
                        CodeAnnotation("{range .items[*]}...{end}", "Without `range` + `\"\\n\"`, jsonpath prints everything jammed onto a single line."),
                        CodeAnnotation("[?(@.type==\"InternalIP\")]", "Filter expression avoids guessing whether `InternalIP` is index `[0]` or `[1]`."),
                        CodeAnnotation("custom-columns --no-headers", "Saves huge exam time when prompts only ask for columns/values in plain text."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How kubeconfig Wires Contexts to Commands",
            nodes=(
                DiagramNode("clu", "clusters[]", "server URL + CA", 110, 70, "store"),
                DiagramNode("usr", "users[]", "cert / token", 110, 190, "actor"),
                DiagramNode("ctx", "contexts[]", "cluster + user + ns", 360, 130, "gate"),
                DiagramNode("cli", "kubectl CLI", "JSON / jsonpath out", 610, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("clu", "ctx", "API endpoint"),
                DiagramEdge("usr", "ctx", "credentials"),
                DiagramEdge("ctx", "cli", "current-context"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Clusters Define Where",
                    caption="Each item in `clusters[]` holds the API server HTTPS URL and `certificate-authority-data` so TLS verifies.",
                    active_nodes=("clu",),
                    active_edges=(),
                    badge="Where",
                ),
                DiagramStep(
                    title="Step 2 — Users Define Who",
                    caption="Each item in `users[]` holds a client certificate+key pair or a bearer token.",
                    active_nodes=("usr",),
                    active_edges=(),
                    badge="Who",
                ),
                DiagramStep(
                    title="Step 3 — Context Glues Both + Namespace",
                    caption="`current-context` selects ONE context tuple. If `namespace` is set there, `-n` defaults to it automatically.",
                    active_nodes=("clu", "usr", "ctx"),
                    active_edges=(("clu", "ctx"), ("usr", "ctx")),
                    badge="Glue",
                ),
                DiagramStep(
                    title="Step 4 — Query & Format Output",
                    caption="`kubectl` connects using the active context and formats responses with `--sort-by`, `jsonpath`, or `custom-columns`.",
                    active_nodes=("ctx", "cli"),
                    active_edges=(("ctx", "cli"),),
                    badge="Extract",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-helm-lifecycle",
        why_it_exists=(
            "In real clusters, a single microservice is rarely one file — it is a Deployment, Service, ConfigMap, Secret, and HPA that all change "
            "between Dev, Staging, and Production. Copy-pasting YAML folders quickly turns into drift and typos. Helm is Kubernetes' package manager "
            "that separates reusable templates from environment values and tracks every install/upgrade as a versioned Release you can roll back in 2 seconds."
        ),
        mental_model="Chart = Cake Recipe (fixed templates with `{{ .Values.* }}` blanks), Values = Ingredients List (`values.yaml` overridden by `-f prod.yaml` and `--set`), Release = One Baked Cake living in a namespace with revision history (`v1`, `v2`, `v3`).",
        building_blocks=(
            BuildingBlock(
                term="Chart Directory (`Chart.yaml`, `values.yaml`, `templates/`)",
                role="A self-contained folder (or downloaded `.tgz` from a repo) containing Go-templated Kubernetes manifests + default settings.",
                example="Inside `templates/deploy.yaml`: `replicas: {{ .Values.replicaCount }}` reads from `values.yaml`.",
            ),
            BuildingBlock(
                term="Values Precedence (`values.yaml` < `-f` < `--set`)",
                role="Lets you keep defaults clean and only override what differs per environment — last flag wins.",
                example="`helm upgrade web ./chart -n prod -f prod.yaml --set image.tag=1.27`.",
            ),
            BuildingBlock(
                term="Release & Revision Secret (`sh.helm.release.v1.*`)",
                role="Every `install` or `upgrade` writes a compressed Secret inside the target namespace storing rendered manifests so Helm knows how to diff and undo.",
                example="Always pass `-n <ns>` (or `-A` to `helm list`), because Releases are namespace-scoped.",
            ),
            BuildingBlock(
                term="Offline Preview (`helm template`) & Instant Rollback",
                role="`helm template` renders pure YAML without touching the cluster; `helm rollback <rel> <rev>` restores any past healthy revision.",
                example="`helm rollback web 1 -n prod` brings Revision 1 back as a new Revision 3.",
            ),
        ),
        worked_example=WorkedExample(
            title="Inside a real Helm Chart: how template blanks + values override turn into live Kubernetes YAML",
            scenario="Suppose a chart `./web-chart` renders a Deployment whose replica count and image tag are parameterized so Dev uses 1 replica and Prod uses 3.",
            snippets=(
                WorkedSnippet(
                    label="Chart inputs: `Chart.yaml` + `values.yaml` + `templates/deploy.yaml`",
                    code=(
                        "# 1. Chart.yaml — identity & version of the package\n"
                        "apiVersion: v2\n"
                        "name: web-app\n"
                        "version: 0.1.0\n\n"
                        "# 2. values.yaml — default values shipped inside the chart\n"
                        "replicaCount: 1\n"
                        "image:\n"
                        "  repository: nginx\n"
                        "  tag: \"1.25-alpine\"\n\n"
                        "# 3. templates/deploy.yaml — Go template blanks filled at render time\n"
                        "apiVersion: apps/v1\n"
                        "kind: Deployment\n"
                        "metadata:\n"
                        "  name: {{ .Release.Name }}-web\n"
                        "spec:\n"
                        "  replicas: {{ .Values.replicaCount }}\n"
                        "  template:\n"
                        "    spec:\n"
                        "      containers:\n"
                        "      - name: nginx\n"
                        "        image: \"{{ .Values.image.repository }}:{{ .Values.image.tag }}\""
                    ),
                    annotations=(
                        CodeAnnotation("{{ .Release.Name }}-web", "Built-in `.Release.Name` ensures two installs (`alpha` and `beta`) in the same namespace don't collide on Deployment names!"),
                        CodeAnnotation("{{ .Values.replicaCount }}", "Replaced with `1` from `values.yaml` by default — or `3` if you pass `--set replicaCount=3` or `-f prod.yaml`."),
                        CodeAnnotation("Rendered YAML saved in Secret", "Once `helm upgrade --install` finishes, Kubernetes stores the rendered output inside Secret `sh.helm.release.v1.<release>.v1`."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Helm Values Merge -> Render -> Release Lifecycle",
            nodes=(
                DiagramNode("tpl", "Chart Templates", "templates/*.yaml", 95, 70, "box"),
                DiagramNode("val", "Values Merge", "defaults < -f < --set", 95, 192, "gate"),
                DiagramNode("ren", "Rendered YAML", "helm template preview", 360, 130, "box"),
                DiagramNode("rel", "Live Cluster + Secret", "Release v1 -> v2 -> v3", 620, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("tpl", "ren", "Go template"),
                DiagramEdge("val", "ren", "injects values"),
                DiagramEdge("ren", "rel", "upgrade / rollback"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Start with Chart Defaults",
                    caption="A Chart holds skeleton manifests (`templates/*.yaml`) plus baseline defaults in `values.yaml`.",
                    active_nodes=("tpl", "val"),
                    active_edges=(),
                    badge="Inputs",
                ),
                DiagramStep(
                    title="Step 2 — Merge Environment Overrides",
                    caption="Helm layers `-f override.yaml` and `--set key=val` on top of `values.yaml`. More specific CLI flags always win.",
                    active_nodes=("val", "ren"),
                    active_edges=(("tpl", "ren"), ("val", "ren")),
                    badge="Merge Order",
                ),
                DiagramStep(
                    title="Step 3 — Render Pure Kubernetes YAML",
                    caption="`helm template` stops right here so you can inspect the exact YAML. Add `--include-crds` if the chart ships CRDs!",
                    active_nodes=("ren",),
                    active_edges=(),
                    badge="Preview",
                ),
                DiagramStep(
                    title="Step 4 — Apply Release & Track Revisions",
                    caption="`helm upgrade --install` applies the YAML and saves Release `v1` in a namespace Secret. If `v2` breaks, `helm rollback <rel> 1` restores `v1` as `v3`.",
                    active_nodes=("ren", "rel"),
                    active_edges=(("ren", "rel"),),
                    badge="Tracked State",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-kustomize-overlays",
        why_it_exists=(
            "Sometimes you just have plain Kubernetes YAML files and don't want Go template syntax (`{{ }}`) anywhere near them. "
            "Kustomize is built directly into `kubectl` (`-k`) and lets you keep one clean `base/` folder of real YAML, then layer thin `overlays/prod/` "
            "patches on top (swap image tags, bump replicas, inject prefixes) without duplicating manifests."
        ),
        mental_model="Helm fills in blanks inside a template; Kustomize takes a finished base YAML and applies Photoshop-style adjustment layers (`patches`, `namePrefix`, `images`) on top via `kustomization.yaml`.",
        building_blocks=(
            BuildingBlock(
                term="`base/` + `kustomization.yaml`",
                role="Holds the shared working manifests (`deploy.yaml`, `svc.yaml`) and lists them under `resources:`.",
                example="Base must be valid plain YAML on its own.",
            ),
            BuildingBlock(
                term="`overlays/prod/` + Patches",
                role="Points to `../../base` in `resources:` and overrides only differences using strategic merge patches or JSON 6902 patches.",
                example="`replicas: [{name: api, count: 4}]` or `images: [{name: nginx, newTag: 1.27}]`.",
            ),
            BuildingBlock(
                term="`configMapGenerator` & `secretGenerator`",
                role="Creates ConfigMaps/Secrets from `.env` or files with an automatic content-hash suffix (`app-cfg-8b4f...`) so Pod rollouts trigger automatically on config edits!",
                example="Avoid manual `kubectl rollout restart` after ConfigMap changes.",
            ),
            BuildingBlock(
                term="`kubectl kustomize` / `kubectl apply -k`",
                role="`kubectl kustomize dir/` previews full merged YAML safely; `kubectl apply -k dir/` builds and applies directly.",
                example="Note `-k` points to a DIRECTORY containing `kustomization.yaml`, never a file.",
            ),
        ),
        worked_example=WorkedExample(
            title="Layering a Prod overlay over a shared Base without duplicating Deployment YAML",
            scenario="`base/` runs 1 replica of `nginx:1.25`. `overlays/prod/` scales it to 3 replicas, switches tag to `1.27-alpine`, and adds a hashed ConfigMap.",
            snippets=(
                WorkedSnippet(
                    label="overlays/prod/kustomization.yaml",
                    code=(
                        "apiVersion: kustomize.config.k8s.io/v1beta1\n"
                        "kind: Kustomization\n"
                        "namespace: prod\n"
                        "namePrefix: prod-\n"
                        "resources:\n"
                        "- ../../base\n"
                        "images:\n"
                        "- name: nginx\n"
                        "  newTag: \"1.27-alpine\"\n"
                        "replicas:\n"
                        "- name: web\n"
                        "  count: 3\n"
                        "configMapGenerator:\n"
                        "- name: app-env\n"
                        "  literals:\n"
                        "  - ENV=production"
                    ),
                    annotations=(
                        CodeAnnotation("resources: [../../base]", "Imports every manifest declared by the base directory."),
                        CodeAnnotation("images & replicas transformers", "Declarative shorthand: no need to write a whole Deployment patch just to bump replicas or tag!"),
                        CodeAnnotation("configMapGenerator", "Generates `prod-app-env-<hash>` and rewrites any matching `configMapKeyRef: app-env` in your Deployment automatically."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Kustomize Base + Overlay Composition Pipeline",
            nodes=(
                DiagramNode("base", "base/", "deploy.yaml + svc.yaml", 100, 70, "store"),
                DiagramNode("ov", "overlays/prod/", "patches + generators", 100, 192, "gate"),
                DiagramNode("build", "kubectl kustomize", "merged valid YAML", 365, 130, "box"),
                DiagramNode("app", "kubectl apply -k", "live prod namespace", 620, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("base", "build", "base manifests"),
                DiagramEdge("ov", "build", "layer overrides"),
                DiagramEdge("build", "app", "apply directory"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Plain Base Manifests",
                    caption="`base/` stores valid Kubernetes YAML with zero template brackets (`{{ }}`). Any cluster can run it directly.",
                    active_nodes=("base",),
                    active_edges=(),
                    badge="No Templates",
                ),
                DiagramStep(
                    title="Step 2 — Define Overlay Adjustments",
                    caption="`overlays/prod/kustomization.yaml` references `../../base` and adds `images`, `replicas`, `patches`, or hashed generators.",
                    active_nodes=("ov",),
                    active_edges=(),
                    badge="Overrides",
                ),
                DiagramStep(
                    title="Step 3 — Build & Inspect Combined Output",
                    caption="Run `kubectl kustomize overlays/prod/` to render the combined YAML locally and verify hashes/prefixes before touching the cluster.",
                    active_nodes=("base", "ov", "build"),
                    active_edges=(("base", "build"), ("ov", "build")),
                    badge="Preview YAML",
                ),
                DiagramStep(
                    title="Step 4 — Apply Directory with `-k`",
                    caption="`kubectl apply -k overlays/prod/` builds and applies in one atomic step (always pass a directory, never `-f`).",
                    active_nodes=("build", "app"),
                    active_edges=(("build", "app"),),
                    badge="Applied",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-crds-operators",
        why_it_exists=(
            "Built-in Kubernetes only knows Pods, Services, and Deployments — it has no idea what a `Certificate`, `Backup`, or `DatabaseCluster` is. "
            "CustomResourceDefinitions (CRDs) extend the Kubernetes API with brand-new resource types that work natively with `kubectl get`, `describe`, RBAC, and `apply`, "
            "while Operators act as automated SREs watching those custom objects."
        ),
        mental_model="A CRD teaches Kubernetes a new word and grammar rules (schema validation); a Custom Resource (CR) is an actual object written using that word; an Operator is the control loop reading that CR and turning it into real Pods/PVCs.",
        building_blocks=(
            BuildingBlock(
                term="CRD (`CustomResourceDefinition`)",
                role="Schema blueprint registered with `kube-apiserver` declaring `group`, `names.plural`, `scope` (`Namespaced` vs `Cluster`), and OpenAPI v3 field types.",
                example="`k get crd` shows every custom extension installed in your cluster (e.g., `httproutes.gateway.networking.k8s.io`).",
            ),
            BuildingBlock(
                term="Custom Resource (CR)",
                role="An instance of the CRD you create with YAML, complete with `apiVersion: <group>/<version>` and `kind: <Kind>`.",
                example="Validated immediately on apply against the CRD's `openAPIV3Schema`.",
            ),
            BuildingBlock(
                term="`kubectl api-resources` & `kubectl explain`",
                role="Your zero-memorization discovery tools: see every CRD's shortname, apiGroup, and exact field schema from the live cluster.",
                example="`k explain widget.spec --recursive` prints every legal field right in the exam terminal!",
            ),
            BuildingBlock(
                term="Operator Controller Loop",
                role="A Pod watching CR events (`status` subresource updates) and reconciling child Deployments/Services to match the user's CR `spec`.",
                example="CRD without an Operator stores objects cleanly, but nothing reconciles unless a controller watches it.",
            ),
        ),
        worked_example=WorkedExample(
            title="Reading a CRD schema via `kubectl explain` so your Custom Resource passes OpenAPI validation",
            scenario="You must create a `BackupJob` custom resource in namespace `ops`, but you don't know which fields are required or what `retentionDays` expects.",
            snippets=(
                WorkedSnippet(
                    label="Discovery command -> valid Custom Resource YAML",
                    code=(
                        "# 1. Discover exact group, version, and whether it is Namespaced:\n"
                        "kubectl api-resources | grep -i backup\n\n"
                        "# 2. Read the exact live schema straight from apiserver:\n"
                        "kubectl explain backupjob.spec\n\n"
                        "# 3. Apply a valid Custom Resource:\n"
                        "apiVersion: ops.example.io/v1alpha1\n"
                        "kind: BackupJob\n"
                        "metadata:\n"
                        "  name: nightly-db\n"
                        "  namespace: ops\n"
                        "spec:\n"
                        "  schedule: \"0 2 * * *\"\n"
                        "  retentionDays: 7"
                    ),
                    annotations=(
                        CodeAnnotation("kubectl api-resources | grep ...", "Prevents guessing `apiVersion` or whether the resource accepts `-n <namespace>` (`NAMESPACED: true/false`)."),
                        CodeAnnotation("kubectl explain <kind>.spec", "Reads the CRD's OpenAPI v3 schema directly — works offline in the exam even for brand-new third-party CRDs!"),
                        CodeAnnotation("spec vs status", "Users edit `spec`; controllers write progress/errors into `.status` (visible in `kubectl describe`)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How CRDs Extend Kubernetes + Operator Reconciliation",
            nodes=(
                DiagramNode("crd", "1. Register CRD", "OpenAPI v3 Schema", 95, 130, "store"),
                DiagramNode("api", "2. kube-apiserver", "New REST endpoint", 275, 130, "gate"),
                DiagramNode("cr", "3. Custom Resource", "User applies CR YAML", 455, 130, "box"),
                DiagramNode("op", "4. Operator Loop", "Creates real Pods/Svc", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("crd", "api", "teaches API"),
                DiagramEdge("api", "cr", "validates & stores"),
                DiagramEdge("cr", "op", "watches & reconciles"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Install the CRD",
                    caption="Cluster admin applies a `CustomResourceDefinition` defining group, version, scope (`Namespaced`/`Cluster`), and field types.",
                    active_nodes=("crd", "api"),
                    active_edges=(("crd", "api"),),
                    badge="Extend API",
                ),
                DiagramStep(
                    title="Step 2 — Inspect with `kubectl explain`",
                    caption="`kube-apiserver` immediately serves schema metadata so `kubectl api-resources` and `kubectl explain` show all fields.",
                    active_nodes=("api",),
                    active_edges=(),
                    badge="Discoverable",
                ),
                DiagramStep(
                    title="Step 3 — Create Custom Resource (CR)",
                    caption="User applies a CR YAML. If a field has the wrong type or missing required key, OpenAPI validation rejects it immediately.",
                    active_nodes=("api", "cr"),
                    active_edges=(("api", "cr"),),
                    badge="Schema Checked",
                ),
                DiagramStep(
                    title="Step 4 — Operator Reconciles Real Resources",
                    caption="An Operator Pod watching those CRs spins up the underlying Deployments, PVCs, or Secrets and updates the CR's `.status`.",
                    active_nodes=("cr", "op"),
                    active_edges=(("cr", "op"),),
                    badge="Automated",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-cri-runtimes-prep",
        why_it_exists=(
            "Since Kubernetes v1.24 removed `dockershim`, `kubelet` speaks exclusively over the Container Runtime Interface (CRI) Unix socket. "
            "Whether a node runs `containerd` or `cri-dockerd`, misconfigured sockets, kernel modules, or cgroup drivers stop nodes from ever becoming Ready."
        ),
        mental_model="`kubelet` never launches containers itself — it sends gRPC calls down a local Unix socket (`/run/containerd/containerd.sock`) to the CRI daemon. Both `kubelet` and that daemon must agree on the same systemd cgroup rules and network bridges.",
        building_blocks=(
            BuildingBlock(
                term="CRI Socket Path",
                role="The local IPC pipe connecting `kubelet` and `kubeadm` to the container runtime.",
                example="`unix:///run/containerd/containerd.sock` (containerd) vs `unix:///var/run/cri-dockerd.sock` (cri-dockerd).",
            ),
            BuildingBlock(
                term="`SystemdCgroup = true`",
                role="Ensures `containerd` and `kubelet` use the same `systemd` cgroup hierarchy on modern Linux (`cgroup v2`), preventing silent OOM/restart loops.",
                example="Inside `/etc/containerd/config.toml`; requires `systemctl restart containerd`.",
            ),
            BuildingBlock(
                term="Kernel Modules + Sysctls",
                role="`overlay` handles container filesystem layers; `br_netfilter` + `ip_forward=1` lets iptables inspect bridged Pod traffic.",
                example="Persist under `/etc/modules-load.d/k8s.conf` and `/etc/sysctl.d/k8s.conf`.",
            ),
            BuildingBlock(
                term="`crictl` Runtime CLI",
                role="Debug containers directly via the CRI socket when `kube-apiserver` or `kubectl` is down.",
                example="`sudo crictl ps` / `sudo crictl logs <cid>` configured via `/etc/crictl.yaml`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Configuring `containerd` systemd cgroups and pointing `crictl` cleanly",
            scenario="Inspect or repair a Linux worker node before running `kubeadm join`, ensuring both `containerd` and `kubelet` align on `systemd` cgroups.",
            snippets=(
                WorkedSnippet(
                    label="`/etc/containerd/config.toml` + `/etc/crictl.yaml` + sysctl verify",
                    code=(
                        "# Generate default config if missing and flip SystemdCgroup to true:\n"
                        "containerd config default | sed 's/SystemdCgroup = false/SystemdCgroup = true/' | sudo tee /etc/containerd/config.toml >/dev/null\n"
                        "sudo systemctl restart containerd\n\n"
                        "# Tell crictl which CRI socket to talk to without repeating --runtime-endpoint:\n"
                        "cat <<EOF | sudo tee /etc/crictl.yaml\n"
                        "runtime-endpoint: unix:///run/containerd/containerd.sock\n"
                        "image-endpoint: unix:///run/containerd/containerd.sock\n"
                        "EOF\n\n"
                        "# If joining with Docker Engine via cri-dockerd instead of containerd:\n"
                        "sudo kubeadm join <ip>:6443 --token ... --cri-socket unix:///var/run/cri-dockerd.sock"
                    ),
                    annotations=(
                        CodeAnnotation("SystemdCgroup = true", "Default `containerd config default` ships with `false`! Leaving it `false` on systemd distros makes `kubelet` flap endlessly."),
                        CodeAnnotation("/etc/crictl.yaml", "Stops `crictl ps` from printing WARN/connection-refused when probing deprecated `dockershim.sock`."),
                        CodeAnnotation("--cri-socket", "Mandatory when a host has BOTH `containerd` and `cri-dockerd` sockets installed (`kubeadm` refuses to guess)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How kubelet Talks to Linux Containers via CRI",
            nodes=(
                DiagramNode("ker", "Linux Kernel", "overlay + br_netfilter", 100, 130, "store"),
                DiagramNode("cri", "CRI Daemon", "containerd / cri-dockerd", 280, 130, "gate"),
                DiagramNode("sock", "CRI Unix Socket", "/run/containerd/*.sock", 460, 130, "box"),
                DiagramNode("kub", "kubelet + crictl", "SystemdCgroup match", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("ker", "cri", "namespaces + cgroups"),
                DiagramEdge("cri", "sock", "listens gRPC"),
                DiagramEdge("sock", "kub", "PodSandbox API"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Kernel Modules & Forwarding",
                    caption="Kernel enables `overlay`, `br_netfilter`, and `net.ipv4.ip_forward = 1` under `/etc/sysctl.d/`.",
                    active_nodes=("ker",),
                    active_edges=(),
                    badge="Kernel Layer",
                ),
                DiagramStep(
                    title="Step 2 — CRI Runtime Configures cgroup Driver",
                    caption="`containerd` (or `cri-dockerd`) runs via systemd with `SystemdCgroup = true` matching `kubelet`.",
                    active_nodes=("ker", "cri"),
                    active_edges=(("ker", "cri"),),
                    badge="Runtime",
                ),
                DiagramStep(
                    title="Step 3 — Socket Exposes CRI Endpoint",
                    caption="Runtime opens its Unix socket (`/run/containerd/containerd.sock` or `/var/run/cri-dockerd.sock`).",
                    active_nodes=("cri", "sock"),
                    active_edges=(("cri", "sock"),),
                    badge="gRPC Pipe",
                ),
                DiagramStep(
                    title="Step 4 — kubelet & crictl Manage Containers",
                    caption="`kubelet` (and `crictl` during outages) send RunPodSandbox / StartContainer calls across that socket.",
                    active_nodes=("sock", "kub"),
                    active_edges=(("sock", "kub"),),
                    badge="Containers Up",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ca-ha-controlplane-security",
        why_it_exists=(
            "A single control plane is a single point of failure, plain Secrets inside `etcd` are readable as base64 to anyone who grabs an etcd backup, "
            "and unrestricted Pods can run as root on host nodes. Kubernetes gives you stacked/external HA topologies, `EncryptionConfiguration` for Secrets at rest, "
            "and built-in Pod Security Admission (PSA) labels per namespace."
        ),
        mental_model="Three layers of cluster resilience: 1) Redundant Control Planes (odd quorum 3 or 5 behind a Load Balancer), 2) Sealed `etcd` Envelope (`EncryptionConfiguration` encrypts Secrets before hitting disk), 3) Namespace Guardrails (PSA `restricted` blocks privileged/root Pods at admission).",
        building_blocks=(
            BuildingBlock(
                term="Stacked vs External etcd HA",
                role="Stacked co-locates `etcd` inside each control-plane node (`--control-plane-endpoint` + odd quorum); External runs `etcd` on dedicated machines.",
                example="3 control planes tolerate 1 node loss; 5 tolerate 2 (strict majority `(N/2)+1`).",
            ),
            BuildingBlock(
                term="`EncryptionConfiguration` (`aescbc` / `secretbox`)",
                role="Referenced by `--encryption-provider-config` on `kube-apiserver.yaml`. Encrypts Secrets BEFORE writing to `etcd`.",
                example="Putting `aescbc` FIRST encrypts new writes; keeping `identity` LAST still reads old unencrypted Secrets until re-written.",
            ),
            BuildingBlock(
                term="Pod Security Admission (PSA)",
                role="Built-in namespace labels (`privileged`, `baseline`, `restricted`) with modes (`enforce`, `audit`, `warn`) replacing removed PodSecurityPolicy.",
                example="`k label ns prod pod-security.kubernetes.io/enforce=restricted` rejects Pods running as UID 0.",
            ),
        ),
        worked_example=WorkedExample(
            title="Encrypting Secrets at rest with `EncryptionConfiguration` and enforcing `restricted` PSA",
            scenario="Harden namespace `vault` with Pod Security Admission and configure `kube-apiserver` to encrypt Secrets using AES-CBC.",
            snippets=(
                WorkedSnippet(
                    label="1) Namespace PSA labels + 2) `/etc/kubernetes/enc/ec.yaml` + Re-encrypt",
                    code=(
                        "# 1. Enforce Pod Security Admission directly via namespace labels:\n"
                        "kubectl label namespace vault \\\n"
                        "  pod-security.kubernetes.io/enforce=restricted \\\n"
                        "  pod-security.kubernetes.io/warn=restricted\n\n"
                        "# 2. EncryptionConfiguration (/etc/kubernetes/enc/ec.yaml):\n"
                        "apiVersion: apiserver.config.k8s.io/v1\n"
                        "kind: EncryptionConfiguration\n"
                        "resources:\n"
                        "- resources: [\"secrets\"]\n"
                        "  providers:\n"
                        "  - aescbc:\n"
                        "      keys:\n"
                        "      - name: key1\n"
                        "        secret: <32-byte-base64-key>\n"
                        "  - identity: {}\n\n"
                        "# 3. After adding --encryption-provider-config + hostPath mount to kube-apiserver.yaml:\n"
                        "kubectl get secrets -A -o json | kubectl replace -f -"
                    ),
                    annotations=(
                        CodeAnnotation("enforce=restricted", "Immediately blocks any new Pod missing `allowPrivilegeEscalation: false`, `runAsNonRoot: true`, `capabilities.drop: [ALL]`, and `seccompProfile: RuntimeDefault`."),
                        CodeAnnotation("aescbc first, identity second", "Kubernetes encrypts with the FIRST provider in the list. Putting `identity` first leaves Secrets unencrypted!"),
                        CodeAnnotation("kubectl get secrets -A -o json | kubectl replace -f -", "Old Secrets created BEFORE turning encryption on stay plaintext in `etcd` until replaced!"),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Defense in Depth: HA, Admission & Encryption at Rest",
            nodes=(
                DiagramNode("usr", "kubectl / LB", "control-plane-endpoint", 95, 130, "actor"),
                DiagramNode("psa", "1. PSA Admission", "enforce=restricted", 275, 130, "gate"),
                DiagramNode("api", "2. kube-apiserver", "--encryption-provider", 455, 130, "box"),
                DiagramNode("etcd", "3. etcd Quorum", "aescbc ciphertext", 625, 130, "store"),
            ),
            edges=(
                DiagramEdge("usr", "psa", "Pod / Secret YAML"),
                DiagramEdge("psa", "api", "rootless OK"),
                DiagramEdge("api", "etcd", "encrypt Secret"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — HA Load Balancer Routes Requests",
                    caption="Clients connect through a stable `--control-plane-endpoint` VIP/LB backed by odd-numbered control planes (3 or 5).",
                    active_nodes=("usr",),
                    active_edges=(),
                    badge="HA Endpoint",
                ),
                DiagramStep(
                    title="Step 2 — Pod Security Admission Guards Workloads",
                    caption="Before persisting a Pod, PSA checks namespace labels (`baseline`/`restricted`). Root or privileged containers are rejected immediately.",
                    active_nodes=("usr", "psa"),
                    active_edges=(("usr", "psa"),),
                    badge="Admission Gate",
                ),
                DiagramStep(
                    title="Step 3 — Encrypt Secrets with First Provider",
                    caption="`kube-apiserver` encrypts Secrets in memory using the top `aescbc` / `secretbox` provider before sending bytes to `etcd`.",
                    active_nodes=("psa", "api", "etcd"),
                    active_edges=(("psa", "api"), ("api", "etcd")),
                    badge="Encrypted At Rest",
                ),
                DiagramStep(
                    title="Step 4 — Re-Encrypt Existing Secrets",
                    caption="Existing Secrets in `etcd` stay unencrypted until rewritten (`kubectl get secrets -A -o json | kubectl replace -f -`).",
                    active_nodes=("api", "etcd"),
                    active_edges=(("api", "etcd"),),
                    badge="Full Seal",
                ),
            ),
        ),
    ),
)
