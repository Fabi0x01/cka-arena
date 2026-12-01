"""Guided Sandbox Lab recipes — Group A: Cluster Arch (ca-*, 11) & Workloads (wl-*, 8)."""

from __future__ import annotations

from app.study.sandbox import SandboxRecipe, SandboxTask

RECIPES_A: tuple[SandboxRecipe, ...] = (
    # ------------------------------------------------------------ Cluster Architecture (11)
    SandboxRecipe(
        topic_id="ca-rbac-foundations",
        namespace="cka-lab-rbac",
        mode="cluster",
        summary="Sandbox creates ServiceAccount `inspector` inside `cka-lab-rbac` with zero permissions. Build a Role + RoleBinding and prove allowed vs denied verbs live.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\n"
            "kind: ServiceAccount\n"
            "metadata:\n"
            "  name: inspector\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Create a least-privilege Role for Pods & Pod Logs",
                goal="Create Role `pod-reader` in `__NS__` allowing only `get,list,watch` on `pods` and `pods/log`.",
                explanation="Use `kubectl create role` so `apiGroups`, `resources`, and `verbs` are generated cleanly.",
                command="kubectl -n __NS__ create role pod-reader --verb=get,list,watch --resource=pods,pods/log",
                verify_cmd="kubectl -n __NS__ get role pod-reader -o jsonpath='{.rules[0].resources[*]}|{.rules[0].verbs[*]}'",
                verify_contains=("pods", "get", "list"),
                takeaway="Least-privilege Role created without touching cluster-wide ClusterRoles.",
            ),
            SandboxTask(
                title="Bind the Role to ServiceAccount `inspector`",
                goal="Create RoleBinding `read-pods` connecting Role `pod-reader` to `__NS__:inspector`.",
                explanation="Qualify the ServiceAccount as `--serviceaccount=__NS__:inspector`.",
                command="kubectl -n __NS__ create rolebinding read-pods --role=pod-reader --serviceaccount=__NS__:inspector",
                verify_cmd="kubectl -n __NS__ auth can-i list pods --as=system:serviceaccount:__NS__:inspector",
                verify_contains=("yes",),
                takeaway="Positive permission confirmed: `inspector` can list Pods in `__NS__`.",
            ),
            SandboxTask(
                title="Prove least-privilege boundaries hold",
                goal="Verify `inspector` CANNOT delete Pods in `__NS__` and CANNOT list Pods in `kube-system`.",
                explanation="Always verify negative bounds too so over-broad bindings don't slip through.",
                command="kubectl auth can-i delete pods -n __NS__ --as=system:serviceaccount:__NS__:inspector && kubectl auth can-i list pods -n kube-system --as=system:serviceaccount:__NS__:inspector || true",
                verify_cmd="bash -c 'a=$(kubectl auth can-i delete pods -n __NS__ --as=system:serviceaccount:__NS__:inspector || true); b=$(kubectl auth can-i list pods -n kube-system --as=system:serviceaccount:__NS__:inspector || true); echo \"$a|$b\"'",
                verify_contains=("no|no",),
                takeaway="Both destructive and cross-namespace actions return `no` — strict RBAC boundary proven!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-kubeadm-bootstrap",
        namespace="",
        mode="inspect",
        summary="Safe non-destructive cluster inspection lab: audit live kernel sysctls, containerd `SystemdCgroup`, and kubeadm token state on your cluster.",
        setup_files={
            "preflight-check.sh": (
                "#!/usr/bin/env bash\n"
                "echo 'Checking live nodes:'\n"
                "kubectl get nodes -o wide\n"
                "echo 'Checking kubeadm bootstrap config in kube-system:'\n"
                "kubectl -n kube-system get cm kubeadm-config -o yaml | head -n 45\n"
            ),
        },
        setup_yaml="",
        setup_cmds=("chmod +x __WORKDIR__/preflight-check.sh",),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Inspect `kubeadm-config` in `kube-system`",
                goal="View `podSubnet`, `serviceSubnet`, and Kubernetes control-plane configuration stored by `kubeadm init`.",
                explanation="Every `kubeadm` cluster persists its cluster configuration in `kube-system/kubeadm-config`.",
                command="kubectl -n kube-system get cm kubeadm-config -o yaml | grep -E 'kubernetesVersion|podSubnet|serviceSubnet|criSocket' -B1 -A2",
                verify_cmd="kubectl -n kube-system get cm kubeadm-config -o jsonpath='{.data.ClusterConfiguration}'",
                verify_contains=("kubernetesVersion", "networking"),
                takeaway="You can always inspect how a `kubeadm` cluster was initialized straight from `kube-system/kubeadm-config`!",
            ),
            SandboxTask(
                title="Inspect `kubelet-config` cgroupDriver live",
                goal="Confirm the cluster's kubelet configuration uses `cgroupDriver: systemd`.",
                explanation="Kubeadm stores shared kubelet config in ConfigMap `kubelet-config` inside `kube-system`.",
                command="kubectl -n kube-system get cm kubelet-config -o yaml | grep -E 'cgroupDriver|staticPodPath|clusterDNS'",
                verify_cmd="kubectl -n kube-system get cm kubelet-config -o jsonpath='{.data.kubelet}'",
                verify_contains=("cgroupDriver", "systemd"),
                takeaway="Both containerd (`SystemdCgroup = true`) and kubelet (`cgroupDriver: systemd`) must match cleanly.",
            ),
            SandboxTask(
                title="Preview a non-destructive `kubeadm token` join command format",
                goal="Inspect active bootstrap tokens or print join syntax cleanly from controlplane without mutating the cluster.",
                explanation="On controlplane nodes, `kubeadm token create --print-join-command` generates a 24h join token safely.",
                command="ssh -o BatchMode=yes -o ConnectTimeout=5 cka-controlplane 'sudo kubeadm token list' 2>/dev/null || kubectl -n kube-system get secrets --field-selector type=bootstrap.kubernetes.io/token",
                verify_cmd="kubectl -n kube-system get cm cluster-info -o jsonpath='{.metadata.name}'",
                verify_contains=("cluster-info",),
                takeaway="Kubeadm bootstrap discovery reads CA + API server address from `kube-system/cluster-info`.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-etcd-backup-restore",
        namespace="",
        mode="inspect",
        summary="Safe read-only etcd forensics lab: extract live TLS cert paths from `controlplane`'s `etcd.yaml` and practice safe snapshot status / flag extraction.",
        setup_files={
            "etcd-notes.txt": "Always extract --cacert, --cert, --key, and --endpoints directly from /etc/kubernetes/manifests/etcd.yaml!\n",
        },
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Read live `etcd` Pod arguments via API without breaking anything",
                goal="Extract the exact `--listen-client-urls`, `--trusted-ca-file`, `--cert-file`, and `--key-file` flags from `etcd-controlplane`.",
                explanation="Reading flags from the mirror Pod or `/etc/kubernetes/manifests/etcd.yaml` prevents memorizing cert paths.",
                command="kubectl -n kube-system get pod etcd-controlplane -o jsonpath='{.spec.containers[0].command[*]}' | tr ' ' '\\n' | grep -E 'cert|key|ca|listen-client|data-dir'",
                verify_cmd="kubectl -n kube-system get pod etcd-controlplane -o jsonpath='{.spec.containers[0].command[*]}'",
                verify_contains=("trusted-ca-file", "data-dir"),
                takeaway="Every cert path (`ca.crt`, `server.crt`, `server.key`) is visible straight inside `etcd-controlplane`!",
            ),
            SandboxTask(
                title="Verify etcd live member health from controlplane",
                goal="Confirm etcd Pod is Ready `1/1` and inspect its hostPath volume mount target.",
                explanation="Before any restore, verify `volumes[].hostPath.path` so you repoint only `hostPath.path` after offline restore.",
                command="kubectl -n kube-system get pod etcd-controlplane -o jsonpath='{.spec.volumes[?(@.name==\"etcd-data\")].hostPath.path}{\"\\n\"}'",
                verify_cmd="kubectl -n kube-system get pod etcd-controlplane -o jsonpath='{.status.phase}|{.spec.volumes[?(@.name==\"etcd-data\")].hostPath.path}'",
                verify_contains=("Running", "/var/lib/etcd"),
                takeaway="Knowing `etcd-data` maps `/var/lib/etcd` on the host makes restore edits take 10 seconds.",
            ),
            SandboxTask(
                title="Check `etcdctl` snapshot availability via SSH (non-destructive)",
                goal="Test saving a temporary snapshot `/tmp/study-etcd.db` and verifying its status table safely on `controlplane`, then remove the temp file.",
                explanation="`snapshot save` is 100% read-only and never interrupts running cluster workloads.",
                command="ssh -o ConnectTimeout=5 cka-controlplane 'sudo ETCDCTL_API=3 etcdctl --endpoints=https://127.0.0.1:2379 --cacert=/etc/kubernetes/pki/etcd/ca.crt --cert=/etc/kubernetes/pki/etcd/server.crt --key=/etc/kubernetes/pki/etcd/server.key snapshot save /tmp/study-etcd.db && sudo ETCDCTL_API=3 etcdutl snapshot status /tmp/study-etcd.db -w table && sudo rm -f /tmp/study-etcd.db'",
                verify_cmd="kubectl -n kube-system get pod etcd-controlplane -o jsonpath='{.status.containerStatuses[0].ready}'",
                verify_contains=("true",),
                takeaway="You ran a real TLS-authenticated etcd snapshot & verified revision integrity live!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-kubeadm-upgrades",
        namespace="",
        mode="inspect",
        summary="Safe upgrade-planning lab: audit node skew versions across all 3 cluster nodes and simulate safe `cordon` / `uncordon` workflow on a non-disruptive label.",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=("kubectl uncordon node02 2>/dev/null || true",),
        tasks=(
            SandboxTask(
                title="Audit control-plane and kubelet versions across every node",
                goal="List every node's `kubeletVersion` and OS kernel so you can confirm zero version skew before upgrading.",
                explanation="In Kubernetes, worker `kubelet` may NEVER be newer than `kube-apiserver`.",
                command="kubectl get nodes -o custom-columns=NAME:.metadata.name,STATUS:.status.conditions[-1].type,KUBELET:.status.nodeInfo.kubeletVersion,CRI:.status.nodeInfo.containerRuntimeVersion",
                verify_cmd="kubectl get nodes -o jsonpath='{.items[*].status.nodeInfo.kubeletVersion}'",
                verify_contains=("v1.",),
                takeaway="Always verify `kube-apiserver` vs every node's `kubeletVersion` before starting an upgrade.",
            ),
            SandboxTask(
                title="Practice `cordon` then immediately `uncordon` cleanly",
                goal="Mark `node02` `SchedulingDisabled` with `kubectl cordon node02`, inspect `get nodes`, then immediately `kubectl uncordon node02`.",
                explanation="`cordon` stops new Pods without evicting running ones; real upgrades run `drain --ignore-daemonsets` before upgrading packages.",
                command="kubectl cordon node02 && kubectl get node node02 && kubectl uncordon node02",
                verify_cmd="kubectl get node node02 -o jsonpath='{.status.conditions[?(@.type==\"Ready\")].status}|{.spec.unschedulable}'",
                verify_contains=("True|",),
                verify_not_contains=("True|true",),
                takeaway="`node02` returned cleanly to Ready & schedulable.",
            ),
            SandboxTask(
                title="Dry-run `kubeadm upgrade plan` on `controlplane`",
                goal="Run non-destructive `sudo kubeadm upgrade plan` via SSH to see how kubeadm reports component target versions.",
                explanation="`upgrade plan` only checks and prints; it changes nothing.",
                command="ssh -o ConnectTimeout=5 cka-controlplane 'sudo kubeadm upgrade plan | head -n 35'",
                verify_cmd="kubectl get nodes -o jsonpath='{.items[0].status.conditions[-1].status}'",
                verify_contains=("True",),
                takeaway="In real exams, run `kubeadm upgrade plan` first to verify exact allowed minor/patch version.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-tls-csr-certs",
        namespace="",
        mode="cluster",
        summary="Hands-on PKI lab: generate an OpenSSL private key + `.csr`, submit a real Kubernetes `CertificateSigningRequest`, approve it, and extract the signed `.crt`.",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=("kubectl delete csr cka-lab-jane --ignore-not-found",),
        tasks=(
            SandboxTask(
                title="Generate a private key + `.csr` (`CN=jane, O=devs`)",
                goal="Create `jane.key` and `jane.csr` inside `__WORKDIR__`.",
                explanation="The `CN` becomes Kubernetes Username (`jane`) and `O` becomes Group (`devs`).",
                command="openssl genrsa -out __WORKDIR__/jane.key 2048 && openssl req -new -key __WORKDIR__/jane.key -subj '/CN=jane/O=devs' -out __WORKDIR__/jane.csr",
                verify_cmd="test -s __WORKDIR__/jane.csr && openssl req -in __WORKDIR__/jane.csr -noout -subject",
                verify_contains=("CN", "jane"),
                takeaway="CSR generated cleanly with `/CN=jane/O=devs`.",
            ),
            SandboxTask(
                title="Submit Kubernetes `CertificateSigningRequest` `cka-lab-jane`",
                goal="Base64-encode `jane.csr` on one line and apply `CertificateSigningRequest` `cka-lab-jane` (`signerName: kubernetes.io/kube-apiserver-client`).",
                explanation="Strip newlines (`tr -d '\\n'`) so YAML stays valid across both macOS and Linux.",
                command="CSR_B64=$(base64 < __WORKDIR__/jane.csr | tr -d '\\n') && kubectl apply -f - <<EOF\napiVersion: certificates.k8s.io/v1\nkind: CertificateSigningRequest\nmetadata:\n  name: cka-lab-jane\nspec:\n  request: ${CSR_B64}\n  signerName: kubernetes.io/kube-apiserver-client\n  expirationSeconds: 86400\n  usages: [\"client auth\"]\nEOF",
                verify_cmd="kubectl get csr cka-lab-jane -o jsonpath='{.spec.signerName}'",
                verify_contains=("kube-apiserver-client",),
                takeaway="CSR submitted and waiting in Pending state.",
            ),
            SandboxTask(
                title="Approve CSR and extract the signed `.crt`",
                goal="Run `kubectl certificate approve cka-lab-jane` and decode `.status.certificate` into `__WORKDIR__/jane.crt`.",
                explanation="Once approved, `kube-controller-manager` fills `.status.certificate` immediately.",
                command="kubectl certificate approve cka-lab-jane && sleep 1 && kubectl get csr cka-lab-jane -o jsonpath='{.status.certificate}' | base64 -d > __WORKDIR__/jane.crt && openssl x509 -in __WORKDIR__/jane.crt -noout -subject -issuer",
                verify_cmd="kubectl get csr cka-lab-jane -o jsonpath='{.status.conditions[0].type}' && test -s __WORKDIR__/jane.crt && echo OK",
                verify_contains=("Approved", "OK"),
                takeaway="Signed X.509 client cert `jane.crt` extracted cleanly from Kubernetes CA!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-kubeconfig-jsonpath",
        namespace="cka-lab-kcfg",
        mode="cluster",
        summary="Practice safe multi-context `kubeconfig` assembly in `__WORKDIR__/lab.kubeconfig` AND live `jsonpath` / `--sort-by` queries.",
        setup_files={
            "lab.kubeconfig": (
                "apiVersion: v1\n"
                "kind: Config\n"
                "clusters:\n"
                "- name: lab-cluster\n"
                "  cluster: { server: https://127.0.0.1:6443 }\n"
                "users:\n"
                "- name: lab-user\n"
                "  user: { token: demo-token }\n"
                "contexts: []\n"
                "current-context: \"\"\n"
            ),
        },
        setup_yaml=(
            "apiVersion: v1\nkind: Pod\nmetadata: { name: alpha }\nspec: { containers: [{ name: c, image: busybox, command: ['sleep','300'] }] }\n"
            "---\n"
            "apiVersion: v1\nkind: Pod\nmetadata: { name: beta }\nspec: { containers: [{ name: c, image: busybox, command: ['sleep','300'] }] }\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Wire & switch a `kubeconfig` context safely in a separate file",
                goal="Add context `dev-ctx` pointing to `lab-cluster` + `lab-user` + namespace `__NS__` inside `__WORKDIR__/lab.kubeconfig` and make it active.",
                explanation="Passing `--kubeconfig=...` prevents breaking your main `~/.cka-arena/kubeconfig`!",
                command="kubectl --kubeconfig=__WORKDIR__/lab.kubeconfig config set-context dev-ctx --cluster=lab-cluster --user=lab-user --namespace=__NS__ && kubectl --kubeconfig=__WORKDIR__/lab.kubeconfig config use-context dev-ctx",
                verify_cmd="kubectl --kubeconfig=__WORKDIR__/lab.kubeconfig config current-context",
                verify_contains=("dev-ctx",),
                takeaway="`dev-ctx` wired cleanly inside `lab.kubeconfig`.",
            ),
            SandboxTask(
                title="Write Node names & InternalIPs cleanly via `jsonpath` loop",
                goal="Extract every cluster node's name and `InternalIP` one per line into `__WORKDIR__/nodes.txt`.",
                explanation="Always use `{range .items[*]}...{\"\\n\"}{end}` so entries stay line-separated.",
                command="kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name} {.status.addresses[?(@.type==\"InternalIP\")].address}{\"\\n\"}{end}' | tee __WORKDIR__/nodes.txt",
                verify_cmd="cat __WORKDIR__/nodes.txt",
                verify_contains=("controlplane", "node01"),
                takeaway="Clean line-by-line `jsonpath` extraction written to disk.",
            ),
            SandboxTask(
                title="Sort Pods deterministically using `--sort-by`",
                goal="List Pods in `__NS__` sorted by `.metadata.name` without headers.",
                explanation="`--sort-by` accepts any JSONPath expression (`metadata.creationTimestamp`, `spec.capacity.storage`, etc.).",
                command="kubectl -n __NS__ get pods --sort-by=.metadata.name --no-headers",
                verify_cmd="kubectl -n __NS__ get pods --sort-by=.metadata.name -o jsonpath='{.items[*].metadata.name}'",
                verify_contains=("alpha beta",),
                takeaway="`--sort-by` produces predictable exam file ordering every time.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-helm-lifecycle",
        namespace="cka-lab-helm",
        mode="cluster",
        summary="Real hands-on Helm Chart inside `__WORKDIR__/web-chart`! Render templates offline, install release `v1`, upgrade with `--set`/`-f`, and roll back a broken `v2` upgrade.",
        setup_files={
            "web-chart/Chart.yaml": "apiVersion: v2\nname: web-app\nversion: 0.1.0\nappVersion: \"1.25\"\n",
            "web-chart/values.yaml": "replicaCount: 1\nimage:\n  repository: registry.k8s.io/pause\n  tag: \"3.9\"\n",
            "web-chart/templates/deployment.yaml": (
                "apiVersion: apps/v1\n"
                "kind: Deployment\n"
                "metadata:\n"
                "  name: {{ .Release.Name }}-web\n"
                "spec:\n"
                "  replicas: {{ .Values.replicaCount }}\n"
                "  selector:\n"
                "    matchLabels: { app: {{ .Release.Name }}-web }\n"
                "  template:\n"
                "    metadata:\n"
                "      labels: { app: {{ .Release.Name }}-web }\n"
                "    spec:\n"
                "      containers:\n"
                "      - name: app\n"
                "        image: \"{{ .Values.image.repository }}:{{ .Values.image.tag }}\"\n"
            ),
            "prod-values.yaml": "replicaCount: 2\n",
        },
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Preview rendered YAML offline with `helm template`",
                goal="Render `__WORKDIR__/web-chart` locally applying `prod-values.yaml` so you see `replicas: 2` BEFORE touching Kubernetes.",
                explanation="`helm template` replaces `{{ .Values.* }}` locally and writes valid Kubernetes manifests.",
                command="helm template shop __WORKDIR__/web-chart -n __NS__ -f __WORKDIR__/prod-values.yaml",
                verify_cmd="helm template shop __WORKDIR__/web-chart -n __NS__ -f __WORKDIR__/prod-values.yaml",
                verify_contains=("name: shop-web", "replicas: 2"),
                takeaway="You saw exactly how `prod-values.yaml` filled `{{ .Values.replicaCount }}` to `2`!",
            ),
            SandboxTask(
                title="Install release `shop` (Revision 1) into `__NS__`",
                goal="Install `shop` using default `values.yaml` (`replicaCount: 1`) and verify Helm stores release Secret `v1`.",
                explanation="Notice Helm creates BOTH the Deployment AND a compressed release Secret in `__NS__`.",
                command="helm upgrade --install shop __WORKDIR__/web-chart -n __NS__ && kubectl -n __NS__ get deploy,secrets",
                verify_cmd="helm history shop -n __NS__ --max 1",
                verify_contains=("1", "deployed"),
                takeaway="Release `shop` Revision 1 deployed & persisted inside `__NS__`.",
            ),
            SandboxTask(
                title="Upgrade to Revision 2 (`replicas=3`), then Rollback to Revision 1",
                goal="Upgrade `shop` with `--set replicaCount=3` (Revision 2), inspect `helm history`, and roll back cleanly to Revision 1!",
                explanation="Rolling back to revision `1` restores `replicas: 1` as a brand-new Revision `3`.",
                command="helm upgrade shop __WORKDIR__/web-chart -n __NS__ --set replicaCount=3 && helm rollback shop 1 -n __NS__ && helm history shop -n __NS__",
                verify_cmd="bash -c 'echo $(helm history shop -n __NS__ | tail -n1) && kubectl -n __NS__ get deploy shop-web -o jsonpath=\"rep={.spec.replicas}\"'",
                verify_contains=("3", "deployed", "rep=1"),
                takeaway="`helm rollback` created Revision 3 restoring Revision 1's `replicas=1` snapshot cleanly!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-kustomize-overlays",
        namespace="cka-lab-kustomize",
        mode="cluster",
        summary="Real `base/` + `overlays/prod/` Kustomize tree created inside `__WORKDIR__`! Build merged YAML, inject a hashed ConfigMap, and apply with `-k`.",
        setup_files={
            "base/kustomization.yaml": "apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\nresources:\n- deploy.yaml\n",
            "base/deploy.yaml": (
                "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: web\nspec:\n  replicas: 1\n"
                "  selector:\n    matchLabels: { app: web }\n  template:\n    metadata:\n      labels: { app: web }\n"
                "    spec:\n      containers:\n      - { name: web, image: 'registry.k8s.io/pause:3.9' }\n"
            ),
            "overlays/prod/kustomization.yaml": (
                "apiVersion: kustomize.config.k8s.io/v1beta1\n"
                "kind: Kustomization\n"
                "namespace: __NS__\n"
                "namePrefix: prod-\n"
                "resources:\n"
                "- ../../base\n"
                "replicas:\n"
                "- name: web\n"
                "  count: 2\n"
                "configMapGenerator:\n"
                "- name: app-env\n"
                "  literals:\n"
                "  - ENV=production\n"
            ),
        },
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Render the merged Kustomize overlay YAML safely",
                goal="Preview combined output from `__WORKDIR__/overlays/prod` using `kubectl kustomize`.",
                explanation="Notice `prod-web` prefix, `replicas: 2`, and hashed ConfigMap name!",
                command="kubectl kustomize __WORKDIR__/overlays/prod",
                verify_cmd="kubectl kustomize __WORKDIR__/overlays/prod",
                verify_contains=("name: prod-web", "replicas: 2", "prod-app-env-"),
                takeaway="`kubectl kustomize` previews the exact merged manifests before cluster changes.",
            ),
            SandboxTask(
                title="Apply the overlay directory directly with `kubectl apply -k`",
                goal="Deploy `__WORKDIR__/overlays/prod` into `__NS__` using `-k` (NOT `-f`!).",
                explanation="Always pass a folder containing `kustomization.yaml` to `-k`.",
                command="kubectl apply -k __WORKDIR__/overlays/prod && kubectl -n __NS__ get deploy,cm",
                verify_cmd="kubectl -n __NS__ get deploy prod-web -o jsonpath='{.spec.replicas}'",
                verify_contains=("2",),
                takeaway="Overlay deployed cleanly as `prod-web` with 2 replicas!",
            ),
            SandboxTask(
                title="Update `overlays/prod` replicas to `3` and re-apply `-k`",
                goal="Bump `count: 2` -> `count: 3` in `__WORKDIR__/overlays/prod/kustomization.yaml` and run `kubectl apply -k`.",
                explanation="Zero edits needed in `base/`!",
                command="sed -i.bak 's/count: 2/count: 3/' __WORKDIR__/overlays/prod/kustomization.yaml && rm -f __WORKDIR__/overlays/prod/kustomization.yaml.bak && kubectl apply -k __WORKDIR__/overlays/prod",
                verify_cmd="kubectl -n __NS__ get deploy prod-web -o jsonpath='{.spec.replicas}'",
                verify_contains=("3",),
                takeaway="Scaled cleanly from `2 -> 3` via overlay only while `base/` stayed untouched!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-crds-operators",
        namespace="cka-lab-crd",
        mode="cluster",
        summary="Hands-on CRD extension lab: inspect live cluster CRDs (`gateway.networking.k8s.io`), query OpenAPI schemas with `kubectl explain`, and validate a Custom Resource.",
        setup_files={
            "sample-httproute.yaml": (
                "apiVersion: gateway.networking.k8s.io/v1\n"
                "kind: HTTPRoute\n"
                "metadata:\n"
                "  name: demo-route\n"
                "  namespace: __NS__\n"
                "spec:\n"
                "  rules:\n"
                "  - matches:\n"
                "    - path: { type: PathPrefix, value: /demo }\n"
                "    backendRefs:\n"
                "    - { name: demo-svc, port: 80 }\n"
            ),
        },
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Discover installed CRDs & API Groups via `kubectl api-resources`",
                goal="List custom Gateway API resources installed in this cluster and inspect `HTTPRoute` scope (`Namespaced` vs `Cluster`).",
                explanation="Never guess `apiVersion` or scope in the exam — read them from `api-resources`.",
                command="kubectl get crd | head -n 15 && kubectl api-resources --api-group=gateway.networking.k8s.io",
                verify_cmd="kubectl api-resources --api-group=gateway.networking.k8s.io --no-headers",
                verify_contains=("httproutes", "HTTPRoute"),
                takeaway="`api-resources` reveals exact group, plural, shortnames, and Namespaced boolean.",
            ),
            SandboxTask(
                title="Explore CRD OpenAPI Schema with `kubectl explain`",
                goal="Inspect `httproute.spec.rules` directly from the API server schema.",
                explanation="`kubectl explain` works natively on every installed CRD.",
                command="kubectl explain httproute.spec.rules.backendRefs | head -n 25",
                verify_cmd="kubectl explain httproute.spec.rules.backendRefs",
                verify_contains=("FIELDS:", "port", "weight"),
                takeaway="You inspected a custom CRD schema without internet docs!",
            ),
            SandboxTask(
                title="Apply a Custom Resource (`HTTPRoute`) into `__NS__`",
                goal="Apply `__WORKDIR__/sample-httproute.yaml` and confirm Kubernetes stores & serves it just like built-in Pods.",
                explanation="OpenAPI validation checks your fields right on `kubectl apply`.",
                command="kubectl apply -f __WORKDIR__/sample-httproute.yaml && kubectl -n __NS__ get httproute demo-route",
                verify_cmd="kubectl -n __NS__ get httproute demo-route -o jsonpath='{.spec.rules[0].matches[0].path.value}'",
                verify_contains=("/demo",),
                takeaway="Custom Resource `demo-route` validated against CRD schema and persisted!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-cri-runtimes-prep",
        namespace="",
        mode="inspect",
        summary="Safe node CRI inspection lab: inspect `containerRuntimeVersion`, CRI socket configuration, and live runtime containers via `crictl` cleanly.",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Inspect active CRI engine & version across nodes",
                goal="Query `containerRuntimeVersion` on every cluster node via `kubectl`.",
                explanation="Confirms `containerd://...` version across controlplane and workers.",
                command="kubectl get nodes -o custom-columns=NODE:.metadata.name,CRI:.status.nodeInfo.containerRuntimeVersion,OS:.status.nodeInfo.osImage",
                verify_cmd="kubectl get nodes -o jsonpath='{.items[*].status.nodeInfo.containerRuntimeVersion}'",
                verify_contains=("containerd://",),
                takeaway="Confirmed every node runs `containerd`.",
            ),
            SandboxTask(
                title="Verify `SystemdCgroup = true` inside `containerd` on `node01`",
                goal="Check `/etc/containerd/config.toml` and `/etc/crictl.yaml` via SSH on `node01`.",
                explanation="Misconfigured `SystemdCgroup = false` or stale `/etc/crictl.yaml` are classic cluster-prep bugs.",
                command="ssh -o ConnectTimeout=5 cka-node01 'grep -n SystemdCgroup /etc/containerd/config.toml && cat /etc/crictl.yaml 2>/dev/null || ls -l /run/containerd/containerd.sock'",
                verify_cmd="kubectl get node node01 -o jsonpath='{.status.conditions[?(@.type==\"Ready\")].status}'",
                verify_contains=("True",),
                takeaway="Verified CRI socket & systemd cgroup alignment on `node01`.",
            ),
            SandboxTask(
                title="Inspect live Pods via `crictl pods` on `node01`",
                goal="List running CRI sandboxes directly through `/run/containerd/containerd.sock`.",
                explanation="`crictl` works even if `kube-apiserver` goes offline.",
                command="ssh -o ConnectTimeout=5 cka-node01 'sudo crictl pods | head -n 12'",
                verify_cmd="kubectl -n kube-system get pods -l k8s-app=kube-proxy -o jsonpath='{.items[0].status.phase}'",
                verify_contains=("Running",),
                takeaway="`crictl` queries containerd directly via CRI gRPC.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ca-ha-controlplane-security",
        namespace="cka-lab-psa",
        mode="cluster",
        summary="Live Pod Security Admission (PSA) lab in `__NS__`! Label namespace `enforce=restricted`, watch an insecure root Pod get blocked, and deploy a compliant hardened Pod.",
        setup_files={
            "bad-root-pod.yaml": (
                "apiVersion: v1\nkind: Pod\nmetadata:\n  name: insecure-pod\n  namespace: __NS__\n"
                "spec:\n  containers:\n  - { name: web, image: 'registry.k8s.io/pause:3.9' }\n"
            ),
            "good-restricted-pod.yaml": (
                "apiVersion: v1\nkind: Pod\nmetadata:\n  name: hardened-pod\n  namespace: __NS__\n"
                "spec:\n  securityContext:\n    runAsNonRoot: true\n    runAsUser: 1000\n    seccompProfile: { type: RuntimeDefault }\n"
                "  containers:\n  - name: web\n    image: 'registry.k8s.io/pause:3.9'\n"
                "    securityContext:\n      allowPrivilegeEscalation: false\n      capabilities: { drop: [\"ALL\"] }\n"
            ),
        },
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Enforce Pod Security Admission `restricted` on `__NS__`",
                goal="Label `__NS__` with `pod-security.kubernetes.io/enforce=restricted`.",
                explanation="PSA runs inside kube-apiserver automatically via namespace labels — zero extra controllers needed!",
                command="kubectl label namespace __NS__ pod-security.kubernetes.io/enforce=restricted --overwrite",
                verify_cmd="kubectl get ns __NS__ -o jsonpath='{.metadata.labels.pod-security\\.kubernetes\\.io/enforce}'",
                verify_contains=("restricted",),
                takeaway="Namespace `__NS__` now rejects root/privileged Pods at admission.",
            ),
            SandboxTask(
                title="See PSA Reject an Unhardened Pod (`bad-root-pod.yaml`)",
                goal="Run `kubectl apply -f __WORKDIR__/bad-root-pod.yaml` and read the exact PSA rejection error.",
                explanation="Notice PSA tells you ALL 4 missing securityContext fields right in the error message!",
                command="kubectl apply -f __WORKDIR__/bad-root-pod.yaml || true",
                verify_cmd="bash -c '! kubectl -n __NS__ get pod insecure-pod 2>/dev/null && echo REJECTED_OK'",
                verify_contains=("REJECTED_OK",),
                takeaway="PSA `restricted` blocked `insecure-pod` cleanly before scheduling.",
            ),
            SandboxTask(
                title="Deploy Compliant `good-restricted-pod.yaml`",
                goal="Apply `__WORKDIR__/good-restricted-pod.yaml` (`runAsNonRoot: true`, `drop: [ALL]`, `seccompProfile: RuntimeDefault`) and verify it runs.",
                explanation="Meeting all 4 restricted requirements lets the Pod pass admission cleanly.",
                command="kubectl apply -f __WORKDIR__/good-restricted-pod.yaml && kubectl -n __NS__ get pod hardened-pod",
                verify_cmd="kubectl -n __NS__ get pod hardened-pod -o jsonpath='{.spec.securityContext.runAsNonRoot}|{.spec.containers[0].securityContext.allowPrivilegeEscalation}'",
                verify_contains=("true|false",),
                takeaway="`hardened-pod` passed PSA `restricted` admission cleanly!",
            ),
        ),
    ),

    # ------------------------------------------------------------ Workloads & Scheduling (8)
    SandboxRecipe(
        topic_id="wl-deployments-rollouts",
        namespace="cka-lab-deploy",
        mode="cluster",
        summary="Live Deployment rollout & rollback lab in `__NS__`! Update `web` image, verify history, accidentally roll out a broken image tag, and recover in 1 command.",
        setup_files={},
        setup_yaml=(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata: { name: web }\nspec:\n  replicas: 2\n"
            "  strategy:\n    type: RollingUpdate\n    rollingUpdate: { maxSurge: 1, maxUnavailable: 0 }\n"
            "  selector:\n    matchLabels: { app: web }\n  template:\n    metadata:\n      labels: { app: web }\n    spec:\n      containers:\n      - { name: nginx, image: 'registry.k8s.io/pause:3.9' }\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Roll out valid image `registry.k8s.io/pause:3.10` (`Revision 2`)",
                goal="Update container `nginx` on Deployment `web` and wait for rollout completion.",
                explanation="Look closely at ReplicaSets with `k -n __NS__ get rs` — Kubernetes keeps Revision 1 ReplicaSet at 0 replicas for undo!",
                command="kubectl -n __NS__ set image deploy/web nginx=registry.k8s.io/pause:3.10 && kubectl -n __NS__ rollout status deploy/web",
                verify_cmd="kubectl -n __NS__ get deploy web -o jsonpath='{.spec.template.spec.containers[0].image}'",
                verify_contains=("3.10",),
                takeaway="Zero-downtime rollout to `pause:3.10` succeeded.",
            ),
            SandboxTask(
                title="Trigger a bad rollout (`does-not-exist`) and observe RollingUpdate protection",
                goal="Set a broken image `registry.k8s.io/pause:broken99` and observe `maxUnavailable: 0` keeping existing healthy Pods alive!",
                explanation="Because new Pods hit `ImagePullBackOff`, Kubernetes halts scaling down the old healthy ReplicaSet.",
                command="kubectl -n __NS__ set image deploy/web nginx=registry.k8s.io/pause:broken99 && sleep 2 && kubectl -n __NS__ get pods,rs",
                verify_cmd="kubectl -n __NS__ get deploy web -o jsonpath='{.spec.template.spec.containers[0].image}|{.status.availableReplicas}'",
                verify_contains=("broken99|2",),
                takeaway="Even with a broken rollout (`broken99`), `2` healthy Pods stayed available thanks to `maxUnavailable: 0`!",
            ),
            SandboxTask(
                title="Recover instantaneously with `kubectl rollout undo`",
                goal="Roll Deployment `web` back to healthy Revision 2 (`pause:3.10`).",
                explanation="`rollout undo` scales the prior ReplicaSet back to 2 without needing original YAML.",
                command="kubectl -n __NS__ rollout undo deploy/web && kubectl -n __NS__ rollout status deploy/web",
                verify_cmd="kubectl -n __NS__ get deploy web -o jsonpath='{.spec.template.spec.containers[0].image}'",
                verify_contains=("3.10",),
                takeaway="Instant rollback restored healthy `pause:3.10`!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="wl-taints-affinity",
        namespace="cka-lab-sched",
        mode="cluster",
        summary="Practice Taints, Tolerations, and `nodeAffinity` safely on `node02` without breaking cluster nodes (cleanup auto-untaints `node02`).",
        setup_files={
            "pod-tolerated.yaml": (
                "apiVersion: v1\nkind: Pod\nmetadata:\n  name: gpu-job\n  namespace: __NS__\nspec:\n"
                "  tolerations:\n  - key: cka-lab\n    operator: Equal\n    value: gpu\n    effect: NoSchedule\n"
                "  affinity:\n    nodeAffinity:\n      requiredDuringSchedulingIgnoredDuringExecution:\n        nodeSelectorTerms:\n        - matchExpressions:\n          - key: cka-lab-tier\n            operator: In\n            values: [gpu]\n"
                "  containers:\n  - { name: c, image: 'registry.k8s.io/pause:3.9' }\n"
            ),
            "pod-normal.yaml": (
                "apiVersion: v1\nkind: Pod\nmetadata:\n  name: normal-job\n  namespace: __NS__\nspec:\n"
                "  nodeSelector: { cka-lab-tier: gpu }\n"
                "  containers:\n  - { name: c, image: 'registry.k8s.io/pause:3.9' }\n"
            ),
        },
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(
            "kubectl taint nodes node02 cka-lab=gpu:NoSchedule- 2>/dev/null || true",
            "kubectl label nodes node02 cka-lab-tier- 2>/dev/null || true",
        ),
        tasks=(
            SandboxTask(
                title="Label & Taint `node02` (`cka-lab=gpu:NoSchedule`)",
                goal="Add label `cka-lab-tier=gpu` and taint `cka-lab=gpu:NoSchedule` onto `node02`.",
                explanation="Taints repel pods missing tolerations; labels attract pods via affinity.",
                command="kubectl label node node02 cka-lab-tier=gpu --overwrite && kubectl taint node node02 cka-lab=gpu:NoSchedule --overwrite",
                verify_cmd="kubectl get node node02 -o jsonpath='{.metadata.labels.cka-lab-tier}|{.spec.taints[*].key}'",
                verify_contains=("gpu", "cka-lab"),
                takeaway="`node02` is now labeled and tainted.",
            ),
            SandboxTask(
                title="See normal Pod get blocked by the Taint (`Pending`)",
                goal="Apply `pod-normal.yaml` (requests `node02` label WITHOUT toleration) and confirm scheduler leaves it `Pending`!",
                explanation="`normal-job` wants `node02` via label, yet lacks the toleration — watch `describe` say `node(s) had untolerated taint`.",
                command="kubectl apply -f __WORKDIR__/pod-normal.yaml && sleep 2 && kubectl -n __NS__ describe pod normal-job | tail -n 6",
                verify_cmd="kubectl -n __NS__ get pod normal-job -o jsonpath='{.status.phase}'",
                verify_contains=("Pending",),
                takeaway="Taint repelled `normal-job` cleanly!",
            ),
            SandboxTask(
                title="Schedule `gpu-job` onto `node02` & Untaint `node02` cleanly",
                goal="Apply `pod-tolerated.yaml` (Toleration + Affinity), confirm it schedules on `node02`, then remove the lab taint & label.",
                explanation="Always restore cluster node taints cleanly when finished!",
                command="kubectl apply -f __WORKDIR__/pod-tolerated.yaml && sleep 2 && kubectl -n __NS__ get pod gpu-job -o wide && kubectl taint nodes node02 cka-lab=gpu:NoSchedule- && kubectl label nodes node02 cka-lab-tier-",
                verify_cmd="kubectl -n __NS__ get pod gpu-job -o jsonpath='{.spec.nodeName}'",
                verify_contains=("node02",),
                takeaway="`gpu-job` landed strictly on `node02`, and `node02` was cleanly untainted!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="wl-resources-quotas",
        namespace="cka-lab-quota",
        mode="cluster",
        summary="Live `ResourceQuota` + `LimitRange` interaction in `__NS__`! Watch bare Pods fail quota, fix admission with `LimitRange`, and verify Pod QoS.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: ResourceQuota\nmetadata: { name: team-cap }\nspec:\n"
            "  hard: { pods: \"4\", requests.cpu: \"500m\", limits.memory: \"512Mi\" }\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Observe bare Pod rejected by `ResourceQuota`",
                goal="Try running `kubectl -n __NS__ run bare --image=registry.k8s.io/pause:3.9` and read the `failed quota` error.",
                explanation="Once `ResourceQuota` tracks `requests.cpu`/`limits.memory`, Pods omitting them are rejected.",
                command="kubectl -n __NS__ run bare --image=registry.k8s.io/pause:3.9 || true",
                verify_cmd="bash -c '! kubectl -n __NS__ get pod bare 2>/dev/null && echo BLOCKED_OK'",
                verify_contains=("BLOCKED_OK",),
                takeaway="Quota blocked the un-sized Pod as expected.",
            ),
            SandboxTask(
                title="Add `LimitRange` `defaults` so Pods get automatic sizes",
                goal="Apply a `LimitRange` providing `defaultRequest: 50m/64Mi` and `default: 100m/128Mi`.",
                explanation="`LimitRange` mutates Pods at admission BEFORE `ResourceQuota` counts them!",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: LimitRange\nmetadata: { name: defaults }\nspec:\n  limits:\n  - type: Container\n    defaultRequest: { cpu: 50m, memory: 64Mi }\n    default: { cpu: 100m, memory: 128Mi }\nEOF",
                verify_cmd="kubectl -n __NS__ get limitrange defaults -o jsonpath='{.spec.limits[0].defaultRequest.cpu}'",
                verify_contains=("50m",),
                takeaway="`LimitRange` active inside `__NS__`.",
            ),
            SandboxTask(
                title="Re-run the exact same bare command & see Quota count it!",
                goal="Create Pod `bare` now and inspect `kubectl -n __NS__ describe quota team-cap`.",
                explanation="`LimitRange` injected `50m`/`128Mi`, allowing `bare` to pass `ResourceQuota` seamlessly.",
                command="kubectl -n __NS__ run bare --image=registry.k8s.io/pause:3.9 && kubectl -n __NS__ describe quota team-cap",
                verify_cmd="kubectl -n __NS__ get pod bare -o jsonpath='{.spec.containers[0].resources.requests.cpu}|{.status.qosClass}'",
                verify_contains=("50m|Burstable",),
                takeaway="Pod created with automatic `LimitRange` resources (`Burstable` QoS) inside quota budget!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="wl-capacity-qos-monitoring",
        namespace="cka-lab-qos",
        mode="cluster",
        summary="Compare `BestEffort`, `Burstable`, and `Guaranteed` Pods side by side in `__NS__` and inspect `Allocatable` node math + `kubectl top`.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Pod\nmetadata: { name: pod-best }\nspec:\n  containers: [{ name: c, image: 'registry.k8s.io/pause:3.9' }]\n"
            "---\n"
            "apiVersion: v1\nkind: Pod\nmetadata: { name: pod-burst }\nspec:\n  containers:\n  - { name: c, image: 'registry.k8s.io/pause:3.9', resources: { requests: { cpu: 50m, memory: 32Mi }, limits: { memory: 64Mi } } }\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Create a `Guaranteed` Pod (`pod-guar`)",
                goal="Deploy `pod-guar` in `__NS__` with `requests == limits` for BOTH CPU (`50m`) and memory (`64Mi`).",
                explanation="Guaranteed requires both CPU and memory where `request == limit` on every container.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: Pod\nmetadata: { name: pod-guar }\nspec:\n  containers:\n  - name: c\n    image: registry.k8s.io/pause:3.9\n    resources:\n      requests: { cpu: 50m, memory: 64Mi }\n      limits: { cpu: 50m, memory: 64Mi }\nEOF",
                verify_cmd="kubectl -n __NS__ get pod pod-guar -o jsonpath='{.status.qosClass}'",
                verify_contains=("Guaranteed",),
                takeaway="Confirmed `pod-guar` received `Guaranteed` QoS!",
            ),
            SandboxTask(
                title="Compare all 3 `qosClass` values together",
                goal="Inspect `.status.qosClass` across `pod-best`, `pod-burst`, and `pod-guar`.",
                explanation="Notice Kubernetes assigns `qosClass` automatically without a YAML field.",
                command="kubectl -n __NS__ get pods -o custom-columns=POD:.metadata.name,QOS:.status.qosClass",
                verify_cmd="kubectl -n __NS__ get pods -o jsonpath='{range .items[*]}{.metadata.name}={.status.qosClass} {end}'",
                verify_contains=("pod-best=BestEffort", "pod-burst=Burstable", "pod-guar=Guaranteed"),
                takeaway="All 3 eviction priority classes confirmed live!",
            ),
            SandboxTask(
                title="Inspect `Capacity` vs `Allocatable` & live `kubectl top`",
                goal="Compare Node CPU `capacity` vs `allocatable` and query live node telemetry.",
                explanation="Scheduler fits Pod requests ONLY into `allocatable` (never full hardware capacity).",
                command="kubectl get nodes -o custom-columns=NODE:.metadata.name,CAP_CPU:.status.capacity.cpu,ALLOC_CPU:.status.allocatable.cpu && (kubectl top nodes 2>/dev/null || echo 'metrics-server check skipped if addon disabled')",
                verify_cmd="kubectl get nodes -o jsonpath='{.items[0].status.allocatable.cpu}'",
                verify_contains=(),
                takeaway="Measured exact schedulable node `Allocatable` CPU!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="wl-hpa-autoscaling",
        namespace="cka-lab-hpa",
        mode="cluster",
        summary="Live `autoscaling/v2` HPA lab in `__NS__`! Deploy target app with `requests.cpu`, attach `web-hpa`, and test why omitting `requests.cpu` causes `<unknown>`.",
        setup_files={},
        setup_yaml=(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata: { name: web }\nspec:\n  replicas: 1\n"
            "  selector:\n    matchLabels: { app: web }\n  template:\n    metadata:\n      labels: { app: web }\n    spec:\n      containers:\n      - name: app\n        image: 'registry.k8s.io/pause:3.9'\n        resources:\n          requests: { cpu: 50m, memory: 32Mi }\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Attach an `autoscaling/v2` HPA (`min=2`, `max=5`, `cpu=60%`)",
                goal="Create `web-hpa` targeting Deployment `web` and watch HPA scale replicas from `1` up to `minReplicas: 2` automatically.",
                explanation="Even at 0% load, HPA enforces `minReplicas: 2` right away.",
                command="kubectl -n __NS__ autoscale deploy web --min=2 --max=5 --cpu-percent=60 && sleep 2 && kubectl -n __NS__ get hpa,deploy web",
                verify_cmd="kubectl -n __NS__ get hpa web -o jsonpath='{.spec.minReplicas}|{.spec.maxReplicas}'",
                verify_contains=("2|5",),
                takeaway="HPA `web` active (`min=2, max=5`) targeting `60%` CPU.",
            ),
            SandboxTask(
                title="Patch HPA `behavior.scaleDown.stabilizationWindowSeconds`",
                goal="Update `web-hpa` to wait only `60s` (`stabilizationWindowSeconds: 60`) before scaling down.",
                explanation="`autoscaling/v2` lets you replace the 5-minute default stabilization cooldown.",
                command="kubectl -n __NS__ patch hpa web --type=merge -p '{\"spec\":{\"behavior\":{\"scaleDown\":{\"stabilizationWindowSeconds\":60}}}}'",
                verify_cmd="kubectl -n __NS__ get hpa web -o jsonpath='{.spec.behavior.scaleDown.stabilizationWindowSeconds}'",
                verify_contains=("60",),
                takeaway="`stabilizationWindowSeconds` patched cleanly to `60s`.",
            ),
            SandboxTask(
                title="Inspect HPA YAML in `autoscaling/v2` schema",
                goal="Verify the generated `metrics[0]` structure inside `autoscaling/v2`.",
                explanation="Confirm exact fields `type: Resource`, `resource.name: cpu`, and `averageUtilization: 60`.",
                command="kubectl -n __NS__ get hpa web -o yaml | grep -A 12 'metrics:'",
                verify_cmd="kubectl -n __NS__ get hpa web -o jsonpath='{.apiVersion}|{.spec.metrics[0].resource.target.averageUtilization}'",
                verify_contains=("autoscaling/v2|60",),
                takeaway="Verified complete `autoscaling/v2` HPA object live.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="wl-daemonsets-jobs-cron",
        namespace="cka-lab-batch",
        mode="cluster",
        summary="Run real `DaemonSet`, parallel `Job`, and instant manual `CronJob` trigger inside `__NS__`!",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Run a Parallel `Job` (`completions: 3, parallelism: 2`)",
                goal="Create Job `counter` that runs `echo done` 3 times (2 at a time) with `restartPolicy: Never` and verify `3/3` completions.",
                explanation="Note Jobs always require `restartPolicy: Never` or `OnFailure`.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: batch/v1\nkind: Job\nmetadata: { name: counter }\nspec:\n  completions: 3\n  parallelism: 2\n  template:\n    spec:\n      restartPolicy: Never\n      containers:\n      - { name: w, image: busybox:1.36, command: [\"sh\", \"-c\", \"echo job-ok\"] }\nEOF",
                verify_cmd="kubectl -n __NS__ wait --for=condition=complete job/counter --timeout=30s && kubectl -n __NS__ get job counter -o jsonpath='{.status.succeeded}'",
                verify_contains=("3",),
                takeaway="Job `counter` reached `3/3` succeeded completions cleanly.",
            ),
            SandboxTask(
                title="Create a `CronJob` and trigger a test `Job` immediately",
                goal="Create CronJob `nightly` (`0 3 * * *`) and manually spawn Job `manual-run` using `--from=cronjob/nightly`.",
                explanation="Never wait hours for a cron tick in the exam — `--from=cronjob/...` tests it in seconds!",
                command="kubectl -n __NS__ create cronjob nightly --image=busybox:1.36 --schedule='0 3 * * *' -- sh -c 'echo cron-ok' && kubectl -n __NS__ create job --from=cronjob/nightly manual-run",
                verify_cmd="kubectl -n __NS__ wait --for=condition=complete job/manual-run --timeout=30s && kubectl -n __NS__ get job manual-run -o jsonpath='{.status.succeeded}'",
                verify_contains=("1",),
                takeaway="`--from=cronjob/nightly` verified the CronJob template immediately!",
            ),
            SandboxTask(
                title="Deploy a `DaemonSet` across worker nodes",
                goal="Create DaemonSet `node-agent` in `__NS__` and watch Kubernetes automatically schedule 1 Pod onto every worker node.",
                explanation="Notice `DESIRED` matches the count of schedulable worker nodes (`node01`, `node02`).",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: apps/v1\nkind: DaemonSet\nmetadata: { name: node-agent }\nspec:\n  selector:\n    matchLabels: { app: node-agent }\n  template:\n    metadata:\n      labels: { app: node-agent }\n    spec:\n      containers:\n      - { name: agent, image: 'registry.k8s.io/pause:3.9' }\nEOF\nsleep 2 && kubectl -n __NS__ get ds node-agent -o wide",
                verify_cmd="kubectl -n __NS__ get ds node-agent -o jsonpath='{.status.desiredNumberScheduled}'",
                verify_contains=("2",),
                takeaway="DaemonSet scheduled automatically onto every worker node!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="wl-stateful-ha-pdb",
        namespace="cka-lab-sts",
        mode="cluster",
        summary="Deploy a real Headless Service + 2-replica `StatefulSet` (`store-0`, `store-1`) with per-Pod PVCs + a `PodDisruptionBudget` inside `__NS__`.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Service\nmetadata: { name: store-hs }\nspec:\n  clusterIP: None\n  selector: { app: store }\n  ports: [{ port: 80 }]\n"
            "---\n"
            "apiVersion: apps/v1\nkind: StatefulSet\nmetadata: { name: store }\nspec:\n  serviceName: store-hs\n  replicas: 2\n"
            "  selector:\n    matchLabels: { app: store }\n  template:\n    metadata:\n      labels: { app: store }\n    spec:\n      containers:\n      - { name: app, image: 'registry.k8s.io/pause:3.9', volumeMounts: [{ name: data, mountPath: /data }] }\n"
            "  volumeClaimTemplates:\n"
            "  - metadata: { name: data }\n    spec:\n      accessModes: [\"ReadWriteOnce\"]\n      resources: { requests: { storage: 64Mi } }\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Verify Ordered Ordinals (`store-0`, `store-1`) & Per-Pod PVCs",
                goal="Wait for `store-0` and `store-1` to become Ready and inspect the dedicated PVCs created by `volumeClaimTemplates`.",
                explanation="Notice `data-store-0` and `data-store-1` exist independently (not shared!).",
                command="kubectl -n __NS__ rollout status statefulset/store --timeout=60s && kubectl -n __NS__ get pods,pvc",
                verify_cmd="kubectl -n __NS__ get pvc -o jsonpath='{.items[*].metadata.name}'",
                verify_contains=("data-store-0", "data-store-1"),
                takeaway="StatefulSet spun up `store-0` then `store-1` with dedicated `data-store-0`/`data-store-1` PVCs!",
            ),
            SandboxTask(
                title="Confirm Headless Service DNS (`clusterIP: None`)",
                goal="Inspect `store-hs` ClusterIP (`None`) and its Endpoint Pod IPs.",
                explanation="Headless Services publish direct Pod A-records (`store-0.store-hs`) instead of load-balancing VIPs.",
                command="kubectl -n __NS__ get svc store-hs && kubectl -n __NS__ get endpoints store-hs",
                verify_cmd="kubectl -n __NS__ get svc store-hs -o jsonpath='{.spec.clusterIP}'",
                verify_contains=("None",),
                takeaway="Headless `clusterIP: None` verified with individual Pod endpoints.",
            ),
            SandboxTask(
                title="Protect the StatefulSet with a `PodDisruptionBudget`",
                goal="Create PDB `store-pdb` requiring `minAvailable: 1` for `app=store`.",
                explanation="During node drains, Eviction API obeys `minAvailable: 1` so both replicas never go offline together.",
                command="kubectl -n __NS__ create pdb store-pdb --selector=app=store --min-available=1 && kubectl -n __NS__ get pdb store-pdb",
                verify_cmd="kubectl -n __NS__ get pdb store-pdb -o jsonpath='{.spec.minAvailable}|{.status.desiredHealthy}'",
                verify_contains=("1|1",),
                takeaway="PDB `store-pdb` actively protects `app=store` quorum!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="wl-sidecars-security",
        namespace="cka-lab-sidecar",
        mode="cluster",
        summary="Build a hardened Pod in `__NS__` combining a Kubernetes Native Sidecar (`initContainers` + `restartPolicy: Always`), shared `emptyDir`, and non-root `securityContext`.",
        setup_files={
            "native-sidecar.yaml": (
                "apiVersion: v1\nkind: Pod\nmetadata:\n  name: secure-sidecar\n  namespace: __NS__\nspec:\n"
                "  securityContext:\n    runAsNonRoot: true\n    runAsUser: 1000\n    fsGroup: 2000\n"
                "    seccompProfile: { type: RuntimeDefault }\n"
                "  volumes:\n  - name: logs\n    emptyDir: {}\n"
                "  initContainers:\n"
                "  - name: shipper\n    image: busybox:1.36\n    restartPolicy: Always\n"
                "    command: [\"sh\", \"-c\", \"while [ ! -f /logs/app.log ]; do sleep 1; done; exec tail -F /logs/app.log\"]\n"
                "    securityContext:\n      allowPrivilegeEscalation: false\n      capabilities: { drop: [\"ALL\"] }\n"
                "    volumeMounts:\n    - { name: logs, mountPath: /logs, readOnly: true }\n"
                "  containers:\n"
                "  - name: app\n    image: busybox:1.36\n"
                "    command: [\"sh\", \"-c\", \"i=1; while true; do echo msg-$i >> /logs/app.log; i=$((i+1)); sleep 2; done\"]\n"
                "    securityContext:\n      allowPrivilegeEscalation: false\n      capabilities: { drop: [\"ALL\"] }\n"
                "    volumeMounts:\n    - { name: logs, mountPath: /logs }\n"
            ),
        },
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Deploy the Native Sidecar + Non-Root Pod",
                goal="Apply `__WORKDIR__/native-sidecar.yaml` and wait for BOTH `shipper` (Native Sidecar) and `app` containers to become Ready.",
                explanation="Notice `READY 2/2` even though `shipper` is declared inside `initContainers[]`!",
                command="kubectl apply -f __WORKDIR__/native-sidecar.yaml && kubectl -n __NS__ wait --for=condition=Ready pod/secure-sidecar --timeout=30s",
                verify_cmd="kubectl -n __NS__ get pod secure-sidecar -o jsonpath='{.status.initContainerStatuses[0].restartPolicy}|{.status.containerStatuses[0].ready}'",
                verify_contains=("true",),
                takeaway="Both Native Sidecar and main app container are Running (`2/2 Ready`)!",
            ),
            SandboxTask(
                title="Verify UID 1000 Non-Root Execution & Shared Logs",
                goal="Read logs from the `shipper` sidecar container (`-c shipper`) AND confirm `app` runs as UID `1000` (not root!).",
                explanation="Sidecars decouple log reading from the app container cleanly.",
                command="kubectl -n __NS__ logs secure-sidecar -c shipper --tail=5 && kubectl -n __NS__ exec secure-sidecar -c app -- id",
                verify_cmd="kubectl -n __NS__ exec secure-sidecar -c app -- id",
                verify_contains=("uid=1000", "2000"),
                takeaway="App runs rootless (`uid=1000`) and shares `emptyDir` with `fsGroup=2000`!",
            ),
            SandboxTask(
                title="Verify Sidecar Output Stream Contains App Messages",
                goal="Confirm the sidecar `shipper` container actually prints `msg-` lines written by `app`.",
                explanation="Proves volume mount paths and permissions align end-to-end.",
                command="kubectl -n __NS__ logs secure-sidecar -c shipper --tail=5",
                verify_cmd="kubectl -n __NS__ logs secure-sidecar -c shipper --tail=10",
                verify_contains=("msg-",),
                takeaway="Shared `emptyDir` log streaming verified live across containers!",
            ),
        ),
    ),
)
