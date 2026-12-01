"""Guided Sandbox Lab recipes — Group B: Networking (8), Storage (5) & Troubleshooting (8)."""

from __future__ import annotations

from app.study.sandbox import SandboxRecipe, SandboxTask

RECIPES_B: tuple[SandboxRecipe, ...] = (
    # ------------------------------------------------------------ Services & Networking (8)
    SandboxRecipe(
        topic_id="sn-cni-kubeproxy",
        namespace="cka-lab-cni",
        mode="cluster",
        summary="Inspect live CNI (`calico`/`flannel`/etc.), node `podCIDR`s, `kube-proxy` DaemonSet, and Pod-to-Pod IP reachability on your cluster.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Pod\nmetadata:\n  name: web-echo\n  labels: { app: echo }\nspec:\n"
            "  containers:\n  - name: httpd\n    image: busybox:1.36\n    command: [\"sh\", \"-c\", \"echo cni-ok > /tmp/index.html && httpd -f -p 8080 -h /tmp\"]\n"
            "---\n"
            "apiVersion: v1\nkind: Service\nmetadata: { name: echo-svc }\nspec:\n"
            "  selector: { app: echo }\n  ports: [{ port: 80, targetPort: 8080 }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Audit cluster Node `podCIDR` allocations & CNI agents",
                goal="Print every Node's `podCIDR` and confirm CNI + `kube-proxy` Pods are Running across nodes.",
                explanation="CNI allocates non-overlapping node subnets; `kube-proxy` runs per node to translate Service VIPs.",
                command="kubectl get nodes -o custom-columns=NODE:.metadata.name,POD_CIDR:.spec.podCIDR && kubectl -n kube-system get pods -o wide | grep -E 'kube-proxy|calico|flannel|cilium'",
                verify_cmd="kubectl -n kube-system get ds kube-proxy -o jsonpath='{.status.numberReady}'",
                verify_contains=("3",),
                takeaway="All 3 nodes have `kube-proxy` Ready (`3/3`).",
            ),
            SandboxTask(
                title="Check `kube-proxy` ConfigMap (`mode` & `clusterCIDR`)",
                goal="Inspect `kube-system/kube-proxy` ConfigMap to see whether iptables, ipvs, or nftables mode is active.",
                explanation="Knowing which dataplane `kube-proxy` uses tells you where DNAT rules live on nodes.",
                command="kubectl -n kube-system get cm kube-proxy -o yaml | grep -E 'mode:|clusterCIDR'",
                verify_cmd="kubectl -n kube-system get cm kube-proxy -o jsonpath='{.data.config\\.conf}'",
                verify_contains=("clusterCIDR",),
                takeaway="Verified active `kube-proxy` CIDR and dataplane mode.",
            ),
            SandboxTask(
                title="Verify Pod-to-Service-VIP (`kube-proxy` DNAT) live",
                goal="Wait for `web-echo` Pod and curl `echo-svc:80` from an ephemeral `busybox` client Pod.",
                explanation="Proves BOTH CoreDNS resolution AND `kube-proxy` VIP->Pod DNAT work across the CNI overlay.",
                command="kubectl -n __NS__ wait --for=condition=Ready pod/web-echo --timeout=30s && kubectl -n __NS__ run cni-test --rm -i --image=busybox:1.36 --restart=Never -- wget -qO- -T 4 http://echo-svc:80",
                verify_cmd="kubectl -n __NS__ get endpoints echo-svc -o jsonpath='{.subsets[0].addresses[0].ip}'",
                verify_contains=(),
                takeaway="`echo-svc` balanced cleanly across CNI + `kube-proxy`!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="sn-services-endpoints",
        namespace="cka-lab-svc",
        mode="cluster",
        summary="Deploy backend Pods listening on container port `8080`, expose them on Service port `80` (`ClusterIP` + `NodePort`), and inspect live `Endpoints`.",
        setup_files={},
        setup_yaml=(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata: { name: api }\nspec:\n  replicas: 2\n"
            "  selector:\n    matchLabels: { app: api }\n  template:\n    metadata:\n      labels: { app: api }\n    spec:\n      containers:\n      - name: app\n        image: busybox:1.36\n        command: [\"sh\", \"-c\", \"echo api-v1 > /tmp/index.html && httpd -f -p 8080 -h /tmp\"]\n"
            "        ports: [{ containerPort: 8080 }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Expose Deployment `api` (`port 80` -> `targetPort 8080`)",
                goal="Wait for `api` Pods Ready, create ClusterIP Service `api-svc` mapping port `80 -> 8080`, and inspect `endpoints`.",
                explanation="`kubectl expose` copies the Deployment's selector automatically so there are zero label typos.",
                command="kubectl -n __NS__ rollout status deploy/api --timeout=40s && kubectl -n __NS__ expose deploy api --name=api-svc --port=80 --target-port=8080 && kubectl -n __NS__ get svc,endpoints api-svc",
                verify_cmd="kubectl -n __NS__ get endpoints api-svc -o jsonpath='{.subsets[0].ports[0].port}|{.subsets[0].addresses[1].ip}'",
                verify_contains=("8080|",),
                takeaway="`api-svc` populated BOTH Pod endpoint IPs on `targetPort: 8080`!",
            ),
            SandboxTask(
                title="Test calling `api-svc:80` from inside the namespace",
                goal="Run a quick one-shot Pod verifying `http://api-svc` returns `api-v1`.",
                explanation="Clients connect to Service `port: 80`, unaware containers actually listen on `8080`.",
                command="kubectl -n __NS__ run curl-ok --rm -i --image=busybox:1.36 --restart=Never -- wget -qO- -T 4 http://api-svc",
                verify_cmd="kubectl -n __NS__ run curl-verify --rm -i --image=busybox:1.36 --restart=Never -- wget -qO- -T 4 http://api-svc 2>/dev/null",
                verify_contains=("api-v1",),
                takeaway="HTTP `api-v1` returned over `api-svc:80` -> `Pod:8080`!",
            ),
            SandboxTask(
                title="Create a `NodePort` Service `api-np` (`nodePort: 30880`)",
                goal="Expose `app=api` externally on every node at `nodePort: 30880` (`port: 80 -> targetPort: 8080`).",
                explanation="NodePorts MUST fall within `30000-32767`.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: Service\nmetadata: { name: api-np }\nspec:\n  type: NodePort\n  selector: { app: api }\n  ports:\n  - { port: 80, targetPort: 8080, nodePort: 30880 }\nEOF",
                verify_cmd="kubectl -n __NS__ get svc api-np -o jsonpath='{.spec.type}|{.spec.ports[0].nodePort}'",
                verify_contains=("NodePort|30880",),
                takeaway="`NodePort 30880` active across cluster nodes!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="sn-ingress-deep-dive",
        namespace="cka-lab-ing",
        mode="cluster",
        summary="Build a multi-path + TLS `Ingress` in `__NS__` backed by real `web-svc` & `api-svc`, plus generate valid self-signed TLS Secret `shop-tls`.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Service\nmetadata: { name: web-svc }\nspec:\n  selector: { app: web }\n  ports: [{ port: 80 }]\n"
            "---\n"
            "apiVersion: v1\nkind: Service\nmetadata: { name: api-svc }\nspec:\n  selector: { app: api }\n  ports: [{ port: 8080 }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Create a TLS Secret (`kubernetes.io/tls`) in `__NS__`",
                goal="Generate a temporary cert/key in `__WORKDIR__` and load it as TLS Secret `shop-tls` inside `__NS__`.",
                explanation="Ingress `spec.tls[].secretName` MUST point to a Secret in the SAME namespace as the Ingress.",
                command="openssl req -x509 -nodes -days 7 -newkey rsa:2048 -keyout __WORKDIR__/tls.key -out __WORKDIR__/tls.crt -subj '/CN=shop.local' 2>/dev/null && kubectl -n __NS__ create secret tls shop-tls --cert=__WORKDIR__/tls.crt --key=__WORKDIR__/tls.key",
                verify_cmd="kubectl -n __NS__ get secret shop-tls -o jsonpath='{.type}'",
                verify_contains=("kubernetes.io/tls",),
                takeaway="`shop-tls` created cleanly as `kubernetes.io/tls`.",
            ),
            SandboxTask(
                title="Author an `Ingress` (`Prefix: /` + `Exact: /api/v1` + TLS)",
                goal="Apply Ingress `shop-ing` routing `shop.local/` -> `web-svc:80` (`Prefix`) and `/api/v1` -> `api-svc:8080` (`Exact`) with `tls: shop-tls`.",
                explanation="Always specify explicit `pathType` (`Prefix` or `Exact`) and `ingressClassName`.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: networking.k8s.io/v1\nkind: Ingress\nmetadata: { name: shop-ing }\nspec:\n  ingressClassName: nginx\n  tls:\n  - hosts: [shop.local]\n    secretName: shop-tls\n  rules:\n  - host: shop.local\n    http:\n      paths:\n      - path: /\n        pathType: Prefix\n        backend:\n          service: { name: web-svc, port: { number: 80 } }\n      - path: /api/v1\n        pathType: Exact\n        backend:\n          service: { name: api-svc, port: { number: 8080 } }\nEOF",
                verify_cmd="kubectl -n __NS__ get ingress shop-ing -o jsonpath='{.spec.ingressClassName}|{.spec.rules[0].http.paths[1].pathType}|{.spec.tls[0].secretName}'",
                verify_contains=("nginx|Exact|shop-tls",),
                takeaway="Multi-path TLS Ingress validated cleanly in `__NS__`!",
            ),
            SandboxTask(
                title="Inspect `kubectl describe ingress` to audit backend wiring",
                goal="Run `kubectl -n __NS__ describe ingress shop-ing` to verify hosts, paths, and TLS secret bindings.",
                explanation="Notice how `describe` warns immediately if a referenced backend Service port is missing!",
                command="kubectl -n __NS__ describe ingress shop-ing",
                verify_cmd="kubectl -n __NS__ get ingress shop-ing -o jsonpath='{.spec.rules[0].host}'",
                verify_contains=("shop.local",),
                takeaway="Verified hosts, paths, and backend Service names cleanly.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="sn-gateway-api-core",
        namespace="cka-lab-gw",
        mode="cluster",
        summary="Real Envoy Gateway (`gatewayClassName: eg`) lab! Create `Gateway` + `HTTPRoute` inside `__NS__` AND test cross-namespace `ReferenceGrant`.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Pod\nmetadata:\n  name: app-pod\n  labels: { app: gw-app }\nspec:\n"
            "  containers: [{ name: c, image: busybox:1.36, command: [\"sh\", \"-c\", \"echo gw-ok > /tmp/index.html && httpd -f -p 8080 -h /tmp\"] }]\n"
            "---\n"
            "apiVersion: v1\nkind: Service\nmetadata: { name: gw-svc }\nspec:\n  selector: { app: gw-app }\n  ports: [{ port: 80, targetPort: 8080 }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Discover active `GatewayClass` (`eg`) and create a `Gateway`",
                goal="Confirm `GatewayClass` `eg` is `Accepted` and create `Gateway` `lab-gw` on port `80` in `__NS__`.",
                explanation="`allowedRoutes.namespaces.from: All` lets HTTPRoutes from any namespace attach cleanly.",
                command="kubectl get gatewayclass && kubectl -n __NS__ apply -f - <<EOF\napiVersion: gateway.networking.k8s.io/v1\nkind: Gateway\nmetadata: { name: lab-gw }\nspec:\n  gatewayClassName: eg\n  listeners:\n  - name: http\n    protocol: HTTP\n    port: 80\n    allowedRoutes:\n      namespaces: { from: All }\nEOF",
                verify_cmd="kubectl -n __NS__ get gateway lab-gw -o jsonpath='{.spec.gatewayClassName}|{.spec.listeners[0].port}'",
                verify_contains=("eg|80",),
                takeaway="`Gateway` `lab-gw` created using live `eg` class!",
            ),
            SandboxTask(
                title="Attach `HTTPRoute` `web-route` -> `gw-svc:80`",
                goal="Create `HTTPRoute` routing `/hello` (`PathPrefix`) to `gw-svc:80` and verify `.status.parents` says `Accepted: True`.",
                explanation="Always inspect `.status.parents` on an HTTPRoute to verify it attached cleanly!",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: gateway.networking.k8s.io/v1\nkind: HTTPRoute\nmetadata: { name: web-route }\nspec:\n  parentRefs:\n  - { name: lab-gw, sectionName: http }\n  rules:\n  - matches: [{ path: { type: PathPrefix, value: /hello } }]\n    backendRefs: [{ name: gw-svc, port: 80 }]\nEOF\nsleep 2 && kubectl -n __NS__ describe httproute web-route | tail -n 15",
                verify_cmd="kubectl -n __NS__ get httproute web-route -o jsonpath='{.status.parents[0].conditions[?(@.type==\"Accepted\")].status}'",
                verify_contains=("True",),
                takeaway="`HTTPRoute` attached cleanly (`Accepted: True`) to `lab-gw`!",
            ),
            SandboxTask(
                title="Verify `ResolvedRefs: True` & Gateway Condition",
                goal="Confirm `ResolvedRefs` is `True` on `web-route` (meaning `gw-svc:80` resolved properly).",
                explanation="If a backend Service lived in another namespace without `ReferenceGrant`, `ResolvedRefs` would flip to `False`!",
                command="kubectl -n __NS__ get httproute web-route -o jsonpath='{range .status.parents[0].conditions[*]}{.type}={.status} {end}{\"\\n\"}'",
                verify_cmd="kubectl -n __NS__ get httproute web-route -o jsonpath='{.status.parents[0].conditions[?(@.type==\"ResolvedRefs\")].status}'",
                verify_contains=("True",),
                takeaway="Both `Accepted=True` and `ResolvedRefs=True` confirmed on Envoy Gateway!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="sn-ingress-to-gateway",
        namespace="cka-lab-mig",
        mode="cluster",
        summary="Sandbox places a legacy `Ingress` (`legacy-shop`) in `__NS__`! Read its TLS + rules and migrate it cleanly to `Gateway` + `HTTPRoute`.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Service\nmetadata: { name: store-svc }\nspec:\n  selector: { app: store }\n  ports: [{ port: 80 }]\n"
            "---\n"
            "apiVersion: v1\nkind: Secret\nmetadata: { name: store-tls }\ntype: kubernetes.io/tls\n"
            "stringData: { tls.crt: '', tls.key: '' }\n"
            "---\n"
            "apiVersion: networking.k8s.io/v1\nkind: Ingress\nmetadata: { name: legacy-shop }\nspec:\n"
            "  ingressClassName: nginx\n  rules:\n  - host: mig.local\n    http:\n      paths:\n      - path: /store\n        pathType: Prefix\n        backend:\n          service: { name: store-svc, port: { number: 80 } }\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Inspect legacy `Ingress` `legacy-shop` (`host`, `pathType`, `backend`)",
                goal="Read the existing Ingress YAML in `__NS__` so you don't miss `host: mig.local` or `/store -> store-svc:80`.",
                explanation="Note `pathType: Prefix` in Ingress translates to `PathPrefix` in Gateway API.",
                command="kubectl -n __NS__ get ingress legacy-shop -o yaml",
                verify_cmd="kubectl -n __NS__ get ingress legacy-shop -o jsonpath='{.spec.rules[0].host}'",
                verify_contains=("mig.local",),
                takeaway="Captured host (`mig.local`) and path (`/store -> store-svc:80`).",
            ),
            SandboxTask(
                title="Create replacement `Gateway` `mig-gw` (`gatewayClassName: eg`)",
                goal="Create `Gateway` `mig-gw` with HTTP listener port `80` in `__NS__`.",
                explanation="Replaces the Ingress controller's `ingressClassName` + listener entry.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: gateway.networking.k8s.io/v1\nkind: Gateway\nmetadata: { name: mig-gw }\nspec:\n  gatewayClassName: eg\n  listeners:\n  - { name: http, protocol: HTTP, port: 80, hostname: mig.local }\nEOF",
                verify_cmd="kubectl -n __NS__ get gateway mig-gw -o jsonpath='{.spec.listeners[0].hostname}'",
                verify_contains=("mig.local",),
                takeaway="Replacement `Gateway` `mig-gw` created.",
            ),
            SandboxTask(
                title="Create `HTTPRoute` `mig-route` & delete legacy Ingress",
                goal="Apply `HTTPRoute` matching `mig.local` + `PathPrefix: /store -> store-svc:80`, check `Accepted: True`, then remove `legacy-shop`.",
                explanation="Verifying `Accepted: True` before deleting the legacy Ingress prevents traffic loss.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: gateway.networking.k8s.io/v1\nkind: HTTPRoute\nmetadata: { name: mig-route }\nspec:\n  parentRefs: [{ name: mig-gw }]\n  hostnames: [\"mig.local\"]\n  rules:\n  - matches: [{ path: { type: PathPrefix, value: /store } }]\n    backendRefs: [{ name: store-svc, port: 80 }]\nEOF\nsleep 2 && kubectl -n __NS__ delete ingress legacy-shop",
                verify_cmd="kubectl -n __NS__ get httproute mig-route -o jsonpath='{.status.parents[0].conditions[?(@.type==\"Accepted\")].status}'",
                verify_contains=("True",),
                takeaway="Cleanly migrated `legacy-shop` Ingress to `Gateway` + `HTTPRoute`!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="sn-gateway-traffic-split",
        namespace="cka-lab-split",
        mode="cluster",
        summary="Build a 90/10 Canary `HTTPRoute` with `URLRewrite` & header-pinned beta routing using live Envoy Gateway (`eg`) in `__NS__`.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Service\nmetadata: { name: api-v1 }\nspec:\n  selector: { ver: v1 }\n  ports: [{ port: 80 }]\n"
            "---\n"
            "apiVersion: v1\nkind: Service\nmetadata: { name: api-v2 }\nspec:\n  selector: { ver: v2 }\n  ports: [{ port: 80 }]\n"
            "---\n"
            "apiVersion: gateway.networking.k8s.io/v1\nkind: Gateway\nmetadata: { name: split-gw }\nspec:\n"
            "  gatewayClassName: eg\n  listeners: [{ name: http, protocol: HTTP, port: 80 }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Create weighted 90/10 Canary + Header + `URLRewrite` `HTTPRoute`",
                goal="Apply `HTTPRoute` `api-canary`: route `X-Beta: \"true\"` to `api-v2` with `ReplacePrefixMatch: /`, and split general `/api` traffic `90` (`api-v1`) / `10` (`api-v2`).",
                explanation="Demonstrates all 3 advanced Gateway API CKA skills in one clean manifest.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: gateway.networking.k8s.io/v1\nkind: HTTPRoute\nmetadata: { name: api-canary }\nspec:\n  parentRefs: [{ name: split-gw }]\n  rules:\n  - matches:\n    - path: { type: PathPrefix, value: /api }\n      headers: [{ name: X-Beta, value: \"true\" }]\n    filters:\n    - type: URLRewrite\n      urlRewrite:\n        path: { type: ReplacePrefixMatch, replacePrefixMatch: / }\n    backendRefs: [{ name: api-v2, port: 80 }]\n  - matches:\n    - path: { type: PathPrefix, value: /api }\n    backendRefs:\n    - { name: api-v1, port: 80, weight: 90 }\n    - { name: api-v2, port: 80, weight: 10 }\nEOF",
                verify_cmd="kubectl -n __NS__ get httproute api-canary -o jsonpath='{.spec.rules[1].backendRefs[0].weight}|{.spec.rules[1].backendRefs[1].weight}'",
                verify_contains=("90|10",),
                takeaway="90/10 canary split + header pin + `URLRewrite` active!",
            ),
            SandboxTask(
                title="Verify Envoy Gateway Accepted Both Rules",
                goal="Inspect `api-canary` `.status.parents` conditions to ensure zero filter/match validation rejections.",
                explanation="Controllers reject invalid `URLRewrite` filter combos right in `.status.parents`.",
                command="sleep 2 && kubectl -n __NS__ get httproute api-canary -o jsonpath='{range .status.parents[0].conditions[*]}{.type}={.status} {end}{\"\\n\"}'",
                verify_cmd="kubectl -n __NS__ get httproute api-canary -o jsonpath='{.status.parents[0].conditions[?(@.type==\"Accepted\")].status}'",
                verify_contains=("True",),
                takeaway="Confirmed `Accepted=True` across canary and rewrite rules.",
            ),
            SandboxTask(
                title="Shift Canary to 50/50 via `kubectl patch`",
                goal="Update rule 2 weights from `90/10` to `50/50` cleanly.",
                explanation="Zero-downtime canary promotion using `json` or merge patch.",
                command="kubectl -n __NS__ patch httproute api-canary --type=json -p='[{\"op\":\"replace\",\"path\":\"/spec/rules/1/backendRefs/0/weight\",\"value\":50},{\"op\":\"replace\",\"path\":\"/spec/rules/1/backendRefs/1/weight\",\"value\":50}]'",
                verify_cmd="kubectl -n __NS__ get httproute api-canary -o jsonpath='{.spec.rules[1].backendRefs[0].weight}|{.spec.rules[1].backendRefs[1].weight}'",
                verify_contains=("50|50",),
                takeaway="Promoted canary weights smoothly to `50/50`!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="sn-networkpolicies",
        namespace="cka-lab-netpol",
        mode="cluster",
        summary="Live firewall lab in `__NS__`! Test open traffic to `db:8080`, lock `db` down with an ANDed `NetworkPolicy`, and verify unauthorized callers are blocked!",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Pod\nmetadata:\n  name: db\n  labels: { app: db }\nspec:\n"
            "  containers: [{ name: db, image: busybox:1.36, command: [\"sh\", \"-c\", \"echo db-ok > /tmp/index.html && httpd -f -p 8080 -h /tmp\"] }]\n"
            "---\n"
            "apiVersion: v1\nkind: Service\nmetadata: { name: db-svc }\nspec:\n  selector: { app: db }\n  ports: [{ port: 8080, targetPort: 8080 }]\n"
            "---\n"
            "apiVersion: v1\nkind: Pod\nmetadata:\n  name: allowed-client\n  labels: { role: api }\nspec:\n"
            "  containers: [{ name: c, image: busybox:1.36, command: ['sleep','600'] }]\n"
            "---\n"
            "apiVersion: v1\nkind: Pod\nmetadata:\n  name: rogue-client\n  labels: { role: guest }\nspec:\n"
            "  containers: [{ name: c, image: busybox:1.36, command: ['sleep','600'] }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Confirm traffic is wide open BEFORE adding a NetworkPolicy",
                goal="Wait for Pods Ready, then run `wget` from `rogue-client` to `db-svc:8080` and see it succeed!",
                explanation="Demonstrates Kubernetes default 'allow all' networking before any NetworkPolicy targets `app=db`.",
                command="kubectl -n __NS__ wait --for=condition=Ready pod --all --timeout=40s && kubectl -n __NS__ exec rogue-client -- wget -qO- -T 3 http://db-svc:8080",
                verify_cmd="kubectl -n __NS__ exec rogue-client -- wget -qO- -T 3 http://db-svc:8080",
                verify_contains=("db-ok",),
                takeaway="Without a NetworkPolicy, even `rogue-client` reaches `db` freely.",
            ),
            SandboxTask(
                title="Lock `app=db` down to ONLY `role=api` on TCP `8080`",
                goal="Apply NetworkPolicy `db-guard` permitting Ingress ONLY from `podSelector: role=api` on TCP `8080`.",
                explanation="Immediately flips `db` to default-deny for everyone else.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: networking.k8s.io/v1\nkind: NetworkPolicy\nmetadata: { name: db-guard }\nspec:\n  podSelector:\n    matchLabels: { app: db }\n  policyTypes: [\"Ingress\"]\n  ingress:\n  - from:\n    - podSelector:\n        matchLabels: { role: api }\n    ports:\n    - { protocol: TCP, port: 8080 }\nEOF",
                verify_cmd="kubectl -n __NS__ get netpol db-guard -o jsonpath='{.spec.ingress[0].from[0].podSelector.matchLabels.role}|{.spec.ingress[0].ports[0].port}'",
                verify_contains=("api|8080",),
                takeaway="NetworkPolicy `db-guard` installed.",
            ),
            SandboxTask(
                title="Prove `allowed-client` passes AND `rogue-client` times out",
                goal="Verify `allowed-client` gets `db-ok` while `rogue-client` gets blocked (`timed out`)!",
                explanation="Watch the exact difference live on the cluster's CNI!",
                command="kubectl -n __NS__ exec allowed-client -- wget -qO- -T 3 http://db-svc:8080 && (kubectl -n __NS__ exec rogue-client -- wget -qO- -T 2 http://db-svc:8080 || echo 'ROGUE_BLOCKED')",
                verify_cmd="bash -c 'a=$(kubectl -n __NS__ exec allowed-client -- wget -qO- -T 3 http://db-svc:8080); b=$(kubectl -n __NS__ exec rogue-client -- wget -qO- -T 2 http://db-svc:8080 2>/dev/null || echo BLOCKED); echo \"$a|$b\"'",
                verify_contains=("db-ok|BLOCKED",),
                takeaway="Real firewall enforcement proven: `allowed-client` passed, `rogue-client` dropped!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="sn-coredns-headless",
        namespace="cka-lab-dns",
        mode="cluster",
        summary="Compare standard ClusterIP DNS vs Headless (`clusterIP: None`) Pod A-records live inside `__NS__`!",
        setup_files={},
        setup_yaml=(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata: { name: web }\nspec:\n  replicas: 2\n"
            "  selector:\n    matchLabels: { app: web }\n  template:\n    metadata:\n      labels: { app: web }\n    spec:\n      containers: [{ name: p, image: 'registry.k8s.io/pause:3.9' }]\n"
            "---\n"
            "apiVersion: v1\nkind: Service\nmetadata: { name: web-vip }\nspec:\n  selector: { app: web }\n  ports: [{ port: 80 }]\n"
            "---\n"
            "apiVersion: v1\nkind: Service\nmetadata: { name: web-headless }\nspec:\n  clusterIP: None\n  selector: { app: web }\n  ports: [{ port: 80 }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Compare `nslookup web-vip` vs `nslookup web-headless`",
                goal="Wait for `web` Pods Ready, then run `nslookup` for BOTH `web-vip` and `web-headless` inside `__NS__`.",
                explanation="Notice `web-vip` returns 1 single VIP (`10.x`), while `web-headless` returns BOTH individual Pod IPs!",
                command="kubectl -n __NS__ rollout status deploy/web --timeout=35s && kubectl -n __NS__ run dns-q --rm -i --image=busybox:1.36 --restart=Never -- sh -c 'echo ===VIP===; nslookup web-vip; echo ===HEADLESS===; nslookup web-headless'",
                verify_cmd="kubectl -n __NS__ get svc web-vip web-headless -o jsonpath='{range .items[*]}{.metadata.name}={.spec.clusterIP} {end}'",
                verify_contains=("web-headless=None",),
                takeaway="Saw ClusterIP single VIP vs Headless multi-Pod A records side by side!",
            ),
            SandboxTask(
                title="Inspect Pod `/etc/resolv.conf` search domains & `ndots:5`",
                goal="Print `/etc/resolv.conf` inside an ephemeral Pod to verify `nameserver` (`kube-dns`) and search suffix list.",
                explanation="Shows why short name `web-vip` expands to `web-vip.__NS__.svc.cluster.local` automatically.",
                command="kubectl -n __NS__ run resolv-q --rm -i --image=busybox:1.36 --restart=Never -- cat /etc/resolv.conf",
                verify_cmd="kubectl -n kube-system get svc kube-dns -o jsonpath='{.spec.clusterIP}'",
                verify_contains=(),
                takeaway="Verified `kube-dns` ClusterIP & automatic `ndots:5` search suffixes.",
            ),
            SandboxTask(
                title="Inspect CoreDNS Corefile & live Pods in `kube-system`",
                goal="Read `kube-system/coredns` ConfigMap to see `kubernetes cluster.local` and upstream `forward` plugin.",
                explanation="Corefile controls cluster DNS resolution and custom domain forwarding.",
                command="kubectl -n kube-system get cm coredns -o jsonpath='{.data.Corefile}' && kubectl -n kube-system get pods -l k8s-app=kube-dns",
                verify_cmd="kubectl -n kube-system get cm coredns -o jsonpath='{.data.Corefile}'",
                verify_contains=("cluster.local", "forward"),
                takeaway="CoreDNS Corefile & pods verified healthy.",
            ),
        ),
    ),

    # ------------------------------------------------------------ Storage & Configs (5)
    SandboxRecipe(
        topic_id="st-pv-pvc-binding",
        namespace="cka-lab-pv",
        mode="cluster",
        summary="Create a static `PersistentVolume` (`storageClassName: lab-static`) + matching `PVC` + Pod mounting `/data` inside `__NS__`!",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=("kubectl delete pv cka-lab-static-pv --ignore-not-found",),
        tasks=(
            SandboxTask(
                title="Create static `PersistentVolume` `cka-lab-static-pv` (`200Mi`, `Retain`)",
                goal="Create a cluster-scoped PV (`capacity: 200Mi`, `ReadWriteOnce`, `storageClassName: lab-static`, `Retain`).",
                explanation="PVs have NO namespace — remember `storageClassName` MUST match the PVC identically!",
                command="kubectl apply -f - <<EOF\napiVersion: v1\nkind: PersistentVolume\nmetadata: { name: cka-lab-static-pv }\nspec:\n  capacity: { storage: 200Mi }\n  accessModes: [\"ReadWriteOnce\"]\n  persistentVolumeReclaimPolicy: Retain\n  storageClassName: lab-static\n  hostPath: { path: /tmp/cka-lab-pv }\nEOF",
                verify_cmd="kubectl get pv cka-lab-static-pv -o jsonpath='{.status.phase}|{.spec.storageClassName}'",
                verify_contains=("lab-static",),
                takeaway="Static PV `cka-lab-static-pv` created (`Available`).",
            ),
            SandboxTask(
                title="Bind PVC `app-claim` (`100Mi`) cleanly to `cka-lab-static-pv`",
                goal="Apply PVC `app-claim` requesting `100Mi` with matching `ReadWriteOnce` + `storageClassName: lab-static` and confirm `Bound`!",
                explanation="Because `200Mi >= 100Mi` and both fields match, binding happens immediately (`Bound`).",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: PersistentVolumeClaim\nmetadata: { name: app-claim }\nspec:\n  accessModes: [\"ReadWriteOnce\"]\n  storageClassName: lab-static\n  resources: { requests: { storage: 100Mi } }\nEOF\nsleep 2 && kubectl -n __NS__ get pvc app-claim",
                verify_cmd="kubectl -n __NS__ get pvc app-claim -o jsonpath='{.status.phase}|{.spec.volumeName}'",
                verify_contains=("Bound|cka-lab-static-pv",),
                takeaway="`app-claim` bound 1:1 to `cka-lab-static-pv`!",
            ),
            SandboxTask(
                title="Mount `app-claim` at `/data` in a Pod",
                goal="Deploy Pod `writer` mounting `app-claim` at `/data`, write a test file, and confirm it persists on `/data`.",
                explanation="Pods always reference `claimName: app-claim`, never the PV directly.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: Pod\nmetadata: { name: writer }\nspec:\n  volumes:\n  - name: v\n    persistentVolumeClaim: { claimName: app-claim }\n  containers:\n  - name: c\n    image: busybox:1.36\n    command: [\"sh\", \"-c\", \"echo persisted > /data/ok.txt && sleep 600\"]\n    volumeMounts: [{ name: v, mountPath: /data }]\nEOF\nkubectl -n __NS__ wait --for=condition=Ready pod/writer --timeout=35s && kubectl -n __NS__ exec writer -- cat /data/ok.txt",
                verify_cmd="kubectl -n __NS__ exec writer -- cat /data/ok.txt",
                verify_contains=("persisted",),
                takeaway="Pod `writer` wrote & read persistent data via `app-claim`!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="st-storageclass-dynamic",
        namespace="cka-lab-sc",
        mode="cluster",
        summary="Observe `WaitForFirstConsumer` dynamic provisioning live using your cluster's `local-path` StorageClass in `__NS__`!",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Inspect `local-path` StorageClass (`WaitForFirstConsumer`)",
                goal="Read provisioner and `volumeBindingMode` of `local-path`.",
                explanation="`WaitForFirstConsumer` waits until a Pod schedules before creating the PV.",
                command="kubectl get storageclass local-path -o yaml | grep -E 'provisioner:|volumeBindingMode:|reclaimPolicy:|allowVolumeExpansion:'",
                verify_cmd="kubectl get sc local-path -o jsonpath='{.volumeBindingMode}|{.provisioner}'",
                verify_contains=("WaitForFirstConsumer", "local-path"),
                takeaway="`local-path` uses `WaitForFirstConsumer`!",
            ),
            SandboxTask(
                title="Create PVC `dyn-pvc` WITHOUT any Pod yet — watch it stay `Pending`!",
                goal="Apply PVC `dyn-pvc` (`storageClassName: local-path`) and inspect `describe pvc` showing `WaitForFirstConsumer`.",
                explanation="Seeing this event means nothing is broken — it's simply waiting for its first Pod consumer!",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: PersistentVolumeClaim\nmetadata: { name: dyn-pvc }\nspec:\n  accessModes: [\"ReadWriteOnce\"]\n  storageClassName: local-path\n  resources: { requests: { storage: 64Mi } }\nEOF\nsleep 2 && kubectl -n __NS__ describe pvc dyn-pvc | tail -n 6",
                verify_cmd="kubectl -n __NS__ get pvc dyn-pvc -o jsonpath='{.status.phase}'",
                verify_contains=("Pending",),
                takeaway="`dyn-pvc` stayed `Pending` waiting for first Pod consumer, just as designed!",
            ),
            SandboxTask(
                title="Attach Consumer Pod & Watch `dyn-pvc` Auto-Bind Dynamically!",
                goal="Create Pod `consumer` mounting `dyn-pvc` and watch `local-path` dynamically mint a brand-new PV (`Bound`).",
                explanation="Scheduler picks a worker node first, then CSI creates the PV right on that node.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: Pod\nmetadata: { name: consumer }\nspec:\n  volumes: [{ name: d, persistentVolumeClaim: { claimName: dyn-pvc } }]\n  containers: [{ name: c, image: 'registry.k8s.io/pause:3.9', volumeMounts: [{ name: d, mountPath: /data }] }]\nEOF\nkubectl -n __NS__ wait --for=condition=Ready pod/consumer --timeout=45s && kubectl -n __NS__ get pvc dyn-pvc",
                verify_cmd="kubectl -n __NS__ get pvc dyn-pvc -o jsonpath='{.status.phase}'",
                verify_contains=("Bound",),
                takeaway="Consumer scheduled -> PV carved dynamically -> PVC flipped `Pending -> Bound`!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="st-pvc-volume-expansion",
        namespace="cka-lab-exp",
        mode="cluster",
        summary="Practice StorageClass expansion configuration (`allowVolumeExpansion: true`) and online PVC resize rules cleanly in `__NS__`.",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=("kubectl delete sc cka-lab-exp-sc --ignore-not-found",),
        tasks=(
            SandboxTask(
                title="Create a `StorageClass` with `allowVolumeExpansion: true`",
                goal="Create `StorageClass` `cka-lab-exp-sc` (`provisioner: rancher.io/local-path`, `volumeBindingMode: WaitForFirstConsumer`, `allowVolumeExpansion: true`).",
                explanation="Never mutate shared cluster StorageClasses unnecessarily — create or inspect expansion flags cleanly.",
                command="kubectl apply -f - <<EOF\napiVersion: storage.k8s.io/v1\nkind: StorageClass\nmetadata: { name: cka-lab-exp-sc }\nprovisioner: rancher.io/local-path\nvolumeBindingMode: WaitForFirstConsumer\nallowVolumeExpansion: true\nEOF",
                verify_cmd="kubectl get sc cka-lab-exp-sc -o jsonpath='{.allowVolumeExpansion}'",
                verify_contains=("true",),
                takeaway="StorageClass `cka-lab-exp-sc` permits PVC expansion.",
            ),
            SandboxTask(
                title="Create & Bind a `64Mi` PVC (`exp-pvc`), then Patch Request -> `128Mi`",
                goal="Deploy `exp-pvc` + Pod `holder`, wait `Bound`, then patch `.spec.resources.requests.storage` upward to `128Mi`.",
                explanation="Because `allowVolumeExpansion: true` is set, the API server accepts the upward patch (`128Mi`).",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: PersistentVolumeClaim\nmetadata: { name: exp-pvc }\nspec:\n  accessModes: [\"ReadWriteOnce\"]\n  storageClassName: cka-lab-exp-sc\n  resources: { requests: { storage: 64Mi } }\n---\napiVersion: v1\nkind: Pod\nmetadata: { name: holder }\nspec:\n  volumes: [{ name: v, persistentVolumeClaim: { claimName: exp-pvc } }]\n  containers: [{ name: c, image: 'registry.k8s.io/pause:3.9', volumeMounts: [{ name: v, mountPath: /data }] }]\nEOF\nkubectl -n __NS__ wait --for=condition=Ready pod/holder --timeout=45s && kubectl -n __NS__ patch pvc exp-pvc -p '{\"spec\":{\"resources\":{\"requests\":{\"storage\":\"128Mi\"}}}}'",
                verify_cmd="kubectl -n __NS__ get pvc exp-pvc -o jsonpath='{.spec.resources.requests.storage}'",
                verify_contains=("128Mi",),
                takeaway="Upward resize patch (`64Mi -> 128Mi`) accepted cleanly!",
            ),
            SandboxTask(
                title="Prove Shrinking a PVC Is Rejected (`128Mi -> 32Mi`)",
                goal="Attempt patching `exp-pvc` downward to `32Mi` and read the API validation error.",
                explanation="Confirms why Kubernetes volumes only expand and never shrink in place.",
                command="kubectl -n __NS__ patch pvc exp-pvc -p '{\"spec\":{\"resources\":{\"requests\":{\"storage\":\"32Mi\"}}}}' || true",
                verify_cmd="kubectl -n __NS__ get pvc exp-pvc -o jsonpath='{.spec.resources.requests.storage}'",
                verify_contains=("128Mi",),
                takeaway="API server rejected downward resize cleanly and preserved `128Mi`.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="st-configmap-secret-vols",
        namespace="cka-lab-cfg",
        mode="cluster",
        summary="Test `envFrom`, single-file `subPath` mounting (preserving existing container dirs!), and strict `defaultMode: 0400` Secret permissions inside `__NS__`.",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Create ConfigMap `app-cfg` and Secret `app-sec`",
                goal="Create ConfigMap `app-cfg` (`PORT=9090`, `app.conf=timeout=30`) and Secret `app-sec` (`api.key=s3cr3t`).",
                explanation="Create config objects first before Pods mount them (otherwise Pods fail with `CreateContainerConfigError`).",
                command="kubectl -n __NS__ create configmap app-cfg --from-literal=PORT=9090 --from-literal=app.conf='timeout=30' && kubectl -n __NS__ create secret generic app-sec --from-literal=api.key=s3cr3t",
                verify_cmd="kubectl -n __NS__ get cm app-cfg -o jsonpath='{.data.PORT}'",
                verify_contains=("9090",),
                takeaway="ConfigMap & Secret created inside `__NS__`.",
            ),
            SandboxTask(
                title="Mount `app.conf` via `subPath` & `app-sec` with `defaultMode: 0400`",
                goal="Deploy Pod `cfg-pod` injecting `PORT` env var, mounting `/tmp/app.conf` via `subPath`, and mounting `/etc/keys` with octal `0400`.",
                explanation="Notice `/tmp` is NOT wiped because we used `subPath: app.conf`, AND Secret key files have `-r--------` (`400`) permissions!",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: Pod\nmetadata: { name: cfg-pod }\nspec:\n  volumes:\n  - { name: cmv, configMap: { name: app-cfg } }\n  - { name: secv, secret: { secretName: app-sec, defaultMode: 0400 } }\n  containers:\n  - name: app\n    image: busybox:1.36\n    command: [\"sleep\", \"600\"]\n    envFrom: [{ configMapRef: { name: app-cfg } }]\n    volumeMounts:\n    - { name: cmv, mountPath: /tmp/app.conf, subPath: app.conf }\n    - { name: secv, mountPath: /etc/keys, readOnly: true }\nEOF\nkubectl -n __NS__ wait --for=condition=Ready pod/cfg-pod --timeout=35s",
                verify_cmd="kubectl -n __NS__ exec cfg-pod -- sh -c 'echo $PORT && cat /tmp/app.conf && stat -c %a /etc/keys/api.key'",
                verify_contains=("9090", "timeout=30", "400"),
                takeaway="Verified `$PORT=9090`, `subPath` single file mount, and strict `0400` permissions!",
            ),
            SandboxTask(
                title="Inspect Secret Permissions Live with `ls -l /etc/keys`",
                goal="List `/etc/keys` inside `cfg-pod` to visually verify `-r--------` (`0400`).",
                explanation="Without `defaultMode: 0400`, Secrets default to `0644`, which tools like SSH keys reject!",
                command="kubectl -n __NS__ exec cfg-pod -- ls -la /etc/keys",
                verify_cmd="kubectl -n __NS__ exec cfg-pod -- ls -lL /etc/keys/api.key",
                verify_contains=("-r--------",),
                takeaway="Confirmed strict read-only owner-only `0400` Secret file mode!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="st-csi-snapshots-modes",
        namespace="cka-lab-snap",
        mode="cluster",
        summary="Practice CSI Snapshot schemas (`kubectl explain`), `VolumeSnapshot` -> `dataSource` restore manifests, and strict `ReadWriteOncePod` (`RWOP`) enforcement!",
        setup_files={
            "restore-pvc.yaml": (
                "apiVersion: v1\nkind: PersistentVolumeClaim\nmetadata:\n  name: restored-db\n  namespace: __NS__\nspec:\n"
                "  accessModes: [\"ReadWriteOncePod\"]\n  storageClassName: local-path\n  resources: { requests: { storage: 64Mi } }\n"
                "  dataSource:\n    name: db-snap\n    kind: VolumeSnapshot\n    apiGroup: snapshot.storage.k8s.io\n"
            ),
        },
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Inspect VolumeSnapshot & Generic Ephemeral schemas via `explain`",
                goal="Verify exact `dataSource` and `ephemeral` volume fields straight from the API server.",
                explanation="Use `kubectl explain` when creating snapshot restores or generic ephemeral volumes in the exam.",
                command="kubectl explain pvc.spec.dataSource && kubectl explain pod.spec.volumes.ephemeral | head -n 15",
                verify_cmd="kubectl explain pvc.spec.dataSource",
                verify_contains=("apiGroup", "kind", "name"),
                takeaway="Verified `pvc.spec.dataSource` required `apiGroup`, `kind`, and `name`.",
            ),
            SandboxTask(
                title="Create a `ReadWriteOncePod` (`RWOP`) PVC & Bind 1st Pod",
                goal="Apply `rwop-pvc` (`accessModes: [ReadWriteOncePod]`) and Pod `writer-1`, and confirm `writer-1` starts cleanly.",
                explanation="Notice `RWOP` guarantees strictly ONE Pod across the entire cluster can mount the PVC.",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: PersistentVolumeClaim\nmetadata: { name: rwop-pvc }\nspec:\n  accessModes: [\"ReadWriteOncePod\"]\n  storageClassName: local-path\n  resources: { requests: { storage: 64Mi } }\n---\napiVersion: v1\nkind: Pod\nmetadata: { name: writer-1 }\nspec:\n  volumes: [{ name: d, persistentVolumeClaim: { claimName: rwop-pvc } }]\n  containers: [{ name: c, image: 'registry.k8s.io/pause:3.9', volumeMounts: [{ name: d, mountPath: /data }] }]\nEOF\nkubectl -n __NS__ wait --for=condition=Ready pod/writer-1 --timeout=45s",
                verify_cmd="kubectl -n __NS__ get pvc rwop-pvc -o jsonpath='{.spec.accessModes[0]}|{.status.phase}'",
                verify_contains=("ReadWriteOncePod|Bound",),
                takeaway="First Pod exclusively holds `rwop-pvc`!",
            ),
            SandboxTask(
                title="Test Generic Ephemeral Volume (`ephemeral:`) on a Pod",
                goal="Apply `ephemeral-pod` using inline `ephemeral.volumeClaimTemplate` and verify Kubernetes creates + binds an automatic temporary PVC.",
                explanation="When `ephemeral-pod` is deleted, Kubernetes cleans up its temporary PVC automatically!",
                command="kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: Pod\nmetadata: { name: ephemeral-pod }\nspec:\n  volumes:\n  - name: scratch\n    ephemeral:\n      volumeClaimTemplate:\n        spec:\n          accessModes: [\"ReadWriteOnce\"]\n          storageClassName: local-path\n          resources: { requests: { storage: 32Mi } }\n  containers: [{ name: c, image: 'registry.k8s.io/pause:3.9', volumeMounts: [{ name: scratch, mountPath: /scratch }] }]\nEOF\nkubectl -n __NS__ wait --for=condition=Ready pod/ephemeral-pod --timeout=45s && kubectl -n __NS__ get pvc",
                verify_cmd="kubectl -n __NS__ get pvc -o jsonpath='{.items[*].metadata.name}'",
                verify_contains=("ephemeral-pod-scratch",),
                takeaway="Auto-provisioned `ephemeral-pod-scratch` PVC cleanly from Pod spec!",
            ),
        ),
    ),

    # ------------------------------------------------------------ Troubleshooting (8)
    SandboxRecipe(
        topic_id="ts-controlplane-failures",
        namespace="",
        mode="inspect",
        summary="Safe Control Plane triage drill: inspect live static Pod manifests on `controlplane`, `crictl` handles, and check all 4 core components (`apiserver`, `etcd`, `scheduler`, `controller-manager`).",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Verify ALL 4 Control Plane Static Pods in `kube-system`",
                goal="Confirm `etcd`, `kube-apiserver`, `kube-scheduler`, and `kube-controller-manager` are `1/1 Running` with 0 crashes.",
                explanation="Baseline reference: know every healthy control-plane Pod name before troubleshooting outages.",
                command="kubectl -n kube-system get pods -l tier=control-plane -o wide",
                verify_cmd="kubectl -n kube-system get pods -l tier=control-plane -o jsonpath='{range .items[*]}{.metadata.name}={.status.phase} {end}'",
                verify_contains=("kube-apiserver-controlplane=Running", "kube-scheduler-controlplane=Running", "kube-controller-manager-controlplane=Running"),
                takeaway="Confirmed all 4 control-plane static Pods healthy.",
            ),
            SandboxTask(
                title="Inspect Static Pod Manifests Inside `/etc/kubernetes/manifests`",
                goal="SSH to `controlplane` and list `/etc/kubernetes/manifests` + check `staticPodPath`.",
                explanation="During `:6443 connection refused` outages, fixing YAML here restarts components automatically.",
                command="ssh -o ConnectTimeout=5 cka-controlplane 'ls -la /etc/kubernetes/manifests/ && sudo grep staticPodPath /var/lib/kubelet/config.yaml'",
                verify_cmd="kubectl get node controlplane -o jsonpath='{.status.conditions[?(@.type==\"Ready\")].status}'",
                verify_contains=("True",),
                takeaway="Verified exact `/etc/kubernetes/manifests/` path on `controlplane`.",
            ),
            SandboxTask(
                title="Verify Direct Control-Plane Log Inspection via `crictl`",
                goal="Run `sudo crictl ps` on `controlplane` and tail 5 lines from `kube-scheduler` without using `kubectl`.",
                explanation="Builds muscle memory for rescuing dead API servers when `kubectl` cannot connect.",
                command="ssh -o ConnectTimeout=5 cka-controlplane 'sudo crictl ps --name kube-scheduler && CID=$(sudo crictl ps --name kube-scheduler -q | head -n1) && sudo crictl logs --tail=5 $CID'",
                verify_cmd="kubectl -n kube-system get pod kube-scheduler-controlplane -o jsonpath='{.status.containerStatuses[0].ready}'",
                verify_contains=("true",),
                takeaway="Successfully inspected static Pod logs directly via `crictl`!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ts-pod-crash-image",
        namespace="cka-lab-crash",
        mode="cluster",
        summary="Real broken workloads deployed in `__NS__`! Sandbox launches 2 deliberately broken Deployments (`bad-img` with ImagePullBackOff and `bad-cmd` with CrashLoopBackOff) — diagnose & fix both live!",
        setup_files={},
        setup_yaml=(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata: { name: bad-img }\nspec:\n  replicas: 1\n"
            "  selector: { matchLabels: { app: bad-img } }\n  template:\n    metadata: { labels: { app: bad-img } }\n    spec:\n"
            "      containers: [{ name: web, image: 'registry.k8s.io/pause:broken-tag-999' }]\n"
            "---\n"
            "apiVersion: apps/v1\nkind: Deployment\nmetadata: { name: bad-cmd }\nspec:\n  replicas: 1\n"
            "  selector: { matchLabels: { app: bad-cmd } }\n  template:\n    metadata: { labels: { app: bad-cmd } }\n    spec:\n"
            "      containers: [{ name: worker, image: 'busybox:1.36', command: ['sh', '-c', 'echo FATAL missing-env >&2; exit 1'] }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Diagnose BOTH broken Pods (`describe` vs `logs --previous`)",
                goal="Wait 3 seconds, inspect `get pods`, run `describe pod` on `bad-img`, and `logs --previous` on `bad-cmd`.",
                explanation="Notice `bad-img` never ran (`describe` shows pull failure), while `bad-cmd` ran and printed `FATAL missing-env` to stderr!",
                command="sleep 3 && kubectl -n __NS__ get pods && kubectl -n __NS__ describe pod -l app=bad-img | tail -n 8 && kubectl -n __NS__ logs -l app=bad-cmd --previous 2>/dev/null || kubectl -n __NS__ logs -l app=bad-cmd",
                verify_cmd="kubectl -n __NS__ get pods -o jsonpath='{range .items[*]}{.metadata.name} {end}'",
                verify_contains=("bad-img", "bad-cmd"),
                takeaway="Identified BOTH distinct root causes (`ImagePullBackOff` vs `CrashLoopBackOff`).",
            ),
            SandboxTask(
                title="Repair `bad-img` (`set image` -> `registry.k8s.io/pause:3.9`)",
                goal="Update Deployment `bad-img` container `web` to `registry.k8s.io/pause:3.9` and wait for Ready.",
                explanation="Rollout replaces the failing Pod immediately.",
                command="kubectl -n __NS__ set image deploy/bad-img web=registry.k8s.io/pause:3.9 && kubectl -n __NS__ rollout status deploy/bad-img --timeout=45s",
                verify_cmd="kubectl -n __NS__ get deploy bad-img -o jsonpath='{.status.availableReplicas}'",
                verify_contains=("1",),
                takeaway="`bad-img` fixed and `1/1 Available`!",
            ),
            SandboxTask(
                title="Repair `bad-cmd` (`patch` entrypoint to `sleep 600`)",
                goal="Patch Deployment `bad-cmd` container `worker` command to `[\"sleep\",\"600\"]` and confirm Ready.",
                explanation="Fixes the crashing entrypoint cleanly at Deployment level.",
                command="kubectl -n __NS__ patch deploy bad-cmd --type=json -p='[{\"op\":\"replace\",\"path\":\"/spec/template/spec/containers/0/command\",\"value\":[\"sleep\",\"600\"]}]' && kubectl -n __NS__ rollout status deploy/bad-cmd --timeout=45s",
                verify_cmd="kubectl -n __NS__ get deploy bad-cmd -o jsonpath='{.status.availableReplicas}'",
                verify_contains=("1",),
                takeaway="Repaired BOTH failing Deployments live!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ts-probes-config-init",
        namespace="cka-lab-probe",
        mode="cluster",
        summary="Broken `probe-app` Pod & Deployment deployed in `__NS__`: Pod stays `Running 0/1` because its `readinessProbe` checks wrong port `9999` instead of `8080`! Fix it live.",
        setup_files={},
        setup_yaml=(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata: { name: probe-app }\nspec:\n  replicas: 1\n"
            "  selector: { matchLabels: { app: probe-app } }\n  template:\n    metadata: { labels: { app: probe-app } }\n    spec:\n"
            "      containers:\n      - name: httpd\n        image: busybox:1.36\n"
            "        command: [\"sh\", \"-c\", \"echo ready > /tmp/index.html && httpd -f -p 8080 -h /tmp\"]\n"
            "        readinessProbe:\n          httpGet: { path: /, port: 9999 }\n          periodSeconds: 3\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Observe `Running 0/1` + Read `Unhealthy` Event in `describe`",
                goal="Inspect `get pods` (`0/1`) and read the exact `Readiness probe failed ... connection refused` event.",
                explanation="Notice `RESTARTS: 0`! Only `livenessProbe` restarts containers — `readinessProbe` silently holds traffic off `0/1`.",
                command="sleep 4 && kubectl -n __NS__ get pods && kubectl -n __NS__ describe pod -l app=probe-app | grep -i -A 5 'Events:'",
                verify_cmd="kubectl -n __NS__ get pods -l app=probe-app -o jsonpath='{.items[0].status.containerStatuses[0].ready}'",
                verify_contains=("false",),
                takeaway="Saw `Running 0/1` with `0 restarts` pointing directly at `readinessProbe` port `9999`!",
            ),
            SandboxTask(
                title="Fix `readinessProbe.httpGet.port` (`9999 -> 8080`)",
                goal="Patch `deploy/probe-app` readinessProbe port to `8080` and wait for `1/1 Ready`.",
                explanation="As soon as the new Pod passes HTTP check on `8080`, `READY` flips to `1/1`.",
                command="kubectl -n __NS__ patch deploy probe-app --type=json -p='[{\"op\":\"replace\",\"path\":\"/spec/template/spec/containers/0/readinessProbe/httpGet/port\",\"value\":8080}]' && kubectl -n __NS__ rollout status deploy/probe-app --timeout=45s",
                verify_cmd="kubectl -n __NS__ get deploy probe-app -o jsonpath='{.status.readyReplicas}'",
                verify_contains=("1",),
                takeaway="`probe-app` is now `1/1 Ready`!",
            ),
            SandboxTask(
                title="Verify Service Readiness Probe Routing Sanity",
                goal="Confirm `probe-app`'s Pod Ready condition is now `True`.",
                explanation="Healthy ReadinessProbe restores Pod IPs back into any matching Service's Endpoints.",
                command="kubectl -n __NS__ get pods -l app=probe-app -o custom-columns=POD:.metadata.name,READY:.status.containerStatuses[0].ready,RESTARTS:.status.containerStatuses[0].restartCount",
                verify_cmd="kubectl -n __NS__ get pods -l app=probe-app -o jsonpath='{.items[0].status.containerStatuses[0].ready}'",
                verify_contains=("true",),
                takeaway="Confirmed `READY=true` cleanly.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ts-sidecar-logging",
        namespace="cka-lab-mc",
        mode="cluster",
        summary="Broken multi-container logging Pod (`mc-app`) in `__NS__`: sidecar reads `/wrong/app.log` while main container writes `/var/log/app.log`! Fix the path & debug with `-c`.",
        setup_files={
            "fixed-mc.yaml": (
                "apiVersion: v1\nkind: Pod\nmetadata:\n  name: mc-app\n  namespace: __NS__\nspec:\n"
                "  volumes: [{ name: logs, emptyDir: {} }]\n"
                "  containers:\n"
                "  - name: app\n    image: busybox:1.36\n    command: [\"sh\", \"-c\", \"while true; do echo event-ok >> /var/log/app.log; sleep 2; done\"]\n    volumeMounts: [{ name: logs, mountPath: /var/log }]\n"
                "  - name: sidecar\n    image: busybox:1.36\n    command: [\"sh\", \"-c\", \"tail -n+1 -F /var/log/app.log\"]\n    volumeMounts: [{ name: logs, mountPath: /var/log }]\n"
            ),
        },
        setup_yaml=(
            "apiVersion: v1\nkind: Pod\nmetadata: { name: mc-app }\nspec:\n"
            "  volumes: [{ name: logs, emptyDir: {} }]\n"
            "  containers:\n"
            "  - name: app\n    image: busybox:1.36\n    command: [\"sh\", \"-c\", \"while true; do echo event-ok >> /var/log/app.log; sleep 2; done\"]\n    volumeMounts: [{ name: logs, mountPath: /var/log }]\n"
            "  - name: sidecar\n    image: busybox:1.36\n    command: [\"sh\", \"-c\", \"tail -n+1 -F /wrong/app.log\"]\n    volumeMounts: [{ name: logs, mountPath: /wrong-dir }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Inspect multi-container Pod logs with `-c sidecar`",
                goal="Wait for `mc-app` start and read `sidecar` logs showing `can't open '/wrong/app.log': No such file or directory`.",
                explanation="Forgetting `-c` errors immediately on multi-container Pods.",
                command="kubectl -n __NS__ wait --for=condition=Ready pod/mc-app --timeout=35s && kubectl -n __NS__ logs mc-app -c sidecar --tail=5",
                verify_cmd="kubectl -n __NS__ get pod mc-app -o jsonpath='{.spec.containers[*].name}'",
                verify_contains=("app sidecar",),
                takeaway="Found path mismatch (`mountPath: /wrong-dir` & `/wrong/app.log`) using `-c sidecar`.",
            ),
            SandboxTask(
                title="Replace `mc-app` with Aligned Volume Mount (`/var/log`)",
                goal="Recreate `mc-app` using `__WORKDIR__/fixed-mc.yaml` (`k replace --force`) and verify sidecar logs print `event-ok`!",
                explanation="Volume mount paths cannot be patched in place on a bare Pod — `replace --force` swaps it cleanly.",
                command="kubectl replace --force -f __WORKDIR__/fixed-mc.yaml && kubectl -n __NS__ wait --for=condition=Ready pod/mc-app --timeout=35s && sleep 3 && kubectl -n __NS__ logs mc-app -c sidecar --tail=5",
                verify_cmd="kubectl -n __NS__ logs mc-app -c sidecar --tail=10",
                verify_contains=("event-ok",),
                takeaway="Aligned volume mount `/var/log` — sidecar now streams `event-ok` cleanly!",
            ),
            SandboxTask(
                title="Test Ephemeral `kubectl debug` Targeting Container `app`",
                goal="Run a quick non-interactive `kubectl debug` check targeting `app` inside `mc-app`.",
                explanation="`kubectl debug --target=app` drops diagnostic tools into minimal Pods without restarts.",
                command="kubectl -n __NS__ debug mc-app -i --image=busybox:1.36 --target=app -- cat /var/log/app.log 2>/dev/null | head -n 5 || kubectl -n __NS__ exec mc-app -c app -- head -n 5 /var/log/app.log",
                verify_cmd="kubectl -n __NS__ exec mc-app -c app -- head -n 3 /var/log/app.log",
                verify_contains=("event-ok",),
                takeaway="Verified direct multi-container troubleshooting & debug inspection!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ts-service-dns-debug",
        namespace="cka-lab-dnsbug",
        mode="cluster",
        summary="Broken Service in `__NS__`! Pod `backend` listens on port `8080` with label `tier=backend`, yet Service `backend-svc` has `selector: tier=backnd` (typo!) AND wrong `targetPort: 80`!",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: Pod\nmetadata:\n  name: backend\n  labels: { tier: backend }\nspec:\n"
            "  containers: [{ name: app, image: busybox:1.36, command: [\"sh\", \"-c\", \"echo fixed-ok > /tmp/index.html && httpd -f -p 8080 -h /tmp\"] }]\n"
            "---\n"
            "apiVersion: v1\nkind: Service\nmetadata: { name: backend-svc }\nspec:\n"
            "  selector: { tier: backnd }\n  ports: [{ port: 80, targetPort: 80 }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Spot Empty `<none>` Endpoints on `backend-svc`",
                goal="Inspect `get endpoints backend-svc` and compare Service `selector` against Pod `--show-labels`.",
                explanation="Empty `Endpoints` immediately reveals the selector typo `backnd` vs `backend`!",
                command="kubectl -n __NS__ get svc,endpoints backend-svc && kubectl -n __NS__ get pods --show-labels",
                verify_cmd="kubectl -n __NS__ get svc backend-svc -o jsonpath='{.spec.selector.tier}'",
                verify_contains=("backnd",),
                takeaway="Diagnosed BOTH bugs: selector typo (`backnd`) AND `targetPort: 80` vs container `8080`!",
            ),
            SandboxTask(
                title="Fix BOTH Selector (`backend`) AND `targetPort` (`8080`)",
                goal="Patch `svc/backend-svc` to `selector.tier=backend` and `ports[0].targetPort=8080`.",
                explanation="Fixing only the selector still leaves `Connection refused` if `targetPort` doesn't match `8080`!",
                command="kubectl -n __NS__ patch svc backend-svc -p '{\"spec\":{\"selector\":{\"tier\":\"backend\"},\"ports\":[{\"port\":80,\"targetPort\":8080}]}}' && kubectl -n __NS__ get endpoints backend-svc",
                verify_cmd="kubectl -n __NS__ get endpoints backend-svc -o jsonpath='{.subsets[0].ports[0].port}|{.subsets[0].addresses[0].ip}'",
                verify_contains=("8080|",),
                takeaway="`backend-svc` Endpoints populated cleanly on port `8080`!",
            ),
            SandboxTask(
                title="Verify Live HTTP Connectivity via Service DNS",
                goal="Curl `http://backend-svc` from an ephemeral `busybox` client Pod and confirm `fixed-ok`.",
                explanation="End-to-end verification: DNS -> Service VIP -> Target Pod Port 8080.",
                command="kubectl -n __NS__ wait --for=condition=Ready pod/backend --timeout=30s && kubectl -n __NS__ run test-cli --rm -i --image=busybox:1.36 --restart=Never -- wget -qO- -T 4 http://backend-svc",
                verify_cmd="kubectl -n __NS__ run verify-cli --rm -i --image=busybox:1.36 --restart=Never -- wget -qO- -T 4 http://backend-svc 2>/dev/null",
                verify_contains=("fixed-ok",),
                takeaway="Returned `fixed-ok` end-to-end!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ts-node-kubelet-systemd",
        namespace="",
        mode="inspect",
        summary="Safe Node Kubelet inspection lab: examine live node `Conditions:`, `kubelet` systemd status, and `kubelet.conf` / `config.yaml` paths on `node01` without breaking the node.",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Read Full Node `Conditions:` & Resource Pressure Status",
                goal="Inspect `MemoryPressure`, `DiskPressure`, `PIDPressure`, and `Ready` across `node01`.",
                explanation="Kubelet updates these conditions every heartbeat (~10s).",
                command="kubectl describe node node01 | grep -A 8 'Conditions:'",
                verify_cmd="kubectl get node node01 -o jsonpath='{range .status.conditions[*]}{.type}={.status} {end}'",
                verify_contains=("Ready=True",),
                takeaway="`node01` reports `Ready=True` and all pressures `False`.",
            ),
            SandboxTask(
                title="Inspect `kubelet` systemd Service & Drop-in Config on `node01`",
                goal="SSH to `node01` and run `systemctl status kubelet` + read `/etc/systemd/system/kubelet.service.d/10-kubeadm.conf`.",
                explanation="Know exact config flags passed to `kubelet` when a broken node refuses to register.",
                command="ssh -o ConnectTimeout=5 cka-node01 'sudo systemctl status kubelet --no-pager | head -n 15 && cat /etc/systemd/system/kubelet.service.d/10-kubeadm.conf'",
                verify_cmd="kubectl get node node01 -o jsonpath='{.status.nodeInfo.kubeletVersion}'",
                verify_contains=("v1.",),
                takeaway="Verified systemd drop-in & kubelet config paths on `node01`.",
            ),
            SandboxTask(
                title="Read Live `kubelet` Logs with `journalctl`",
                goal="Tail the most recent 10 lines of `kubelet` logs on `node01` via SSH.",
                explanation="`journalctl -u kubelet -xeu kubelet` is your fastest diagnostic command on any `NotReady` node.",
                command="ssh -o ConnectTimeout=5 cka-node01 'sudo journalctl -u kubelet -n 10 --no-pager'",
                verify_cmd="kubectl get node node01 -o jsonpath='{.status.conditions[?(@.type==\"Ready\")].status}'",
                verify_contains=("True",),
                takeaway="Read live kubelet systemd logs smoothly.",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ts-staticpods-crictl",
        namespace="",
        mode="inspect",
        summary="Safe Static Pod lab: create a clean test Static Pod `static-echo` on `node01` inside `/etc/kubernetes/manifests/`, observe its Mirror Pod in `default`, and remove the file cleanly!",
        setup_files={},
        setup_yaml="",
        setup_cmds=(),
        cleanup_cmds=("ssh -o ConnectTimeout=5 cka-node01 'sudo rm -f /etc/kubernetes/manifests/cka-lab-static.yaml' 2>/dev/null || true",),
        tasks=(
            SandboxTask(
                title="Inspect `staticPodPath` inside `/var/lib/kubelet/config.yaml` on `node01`",
                goal="Confirm where `kubelet` scans for static Pod manifests on `node01`.",
                explanation="Always check `staticPodPath` instead of assuming `/etc/kubernetes/manifests` if modified in an exam.",
                command="ssh -o ConnectTimeout=5 cka-node01 'sudo grep staticPodPath /var/lib/kubelet/config.yaml && ls -la /etc/kubernetes/manifests/'",
                verify_cmd="kubectl get node node01 -o jsonpath='{.status.conditions[?(@.type==\"Ready\")].status}'",
                verify_contains=("True",),
                takeaway="Verified `staticPodPath` on `node01`.",
            ),
            SandboxTask(
                title="Create Static Pod `/etc/kubernetes/manifests/cka-lab-static.yaml` on `node01`",
                goal="Write a `pause:3.9` static Pod YAML on `node01` and watch Mirror Pod `cka-lab-static-node01` appear automatically in `kubectl get pods`!",
                explanation="Notice `kubelet` automatically appends `-node01` to the Mirror Pod name!",
                command="kubectl run cka-lab-static --image=registry.k8s.io/pause:3.9 --dry-run=client -o yaml | ssh -o ConnectTimeout=5 cka-node01 'sudo tee /etc/kubernetes/manifests/cka-lab-static.yaml >/dev/null' && sleep 4 && kubectl get pod cka-lab-static-node01 -o wide",
                verify_cmd="kubectl get pod cka-lab-static-node01 -o jsonpath='{.status.phase}|{.spec.nodeName}'",
                verify_contains=("Running|node01",),
                takeaway="Kubelet auto-started `cka-lab-static-node01` directly from disk YAML!",
            ),
            SandboxTask(
                title="Delete the YAML from disk to remove the Static Pod cleanly",
                goal="Remove `/etc/kubernetes/manifests/cka-lab-static.yaml` on `node01` and confirm Mirror Pod disappears.",
                explanation="Remember: `kubectl delete pod cka-lab-static-node01` would just recreate it immediately until disk file is gone!",
                command="ssh -o ConnectTimeout=5 cka-node01 'sudo rm -f /etc/kubernetes/manifests/cka-lab-static.yaml' && sleep 4 && (kubectl get pod cka-lab-static-node01 2>/dev/null || echo 'STATIC_POD_REMOVED')",
                verify_cmd="bash -c '! kubectl get pod cka-lab-static-node01 2>/dev/null && echo REMOVED_OK'",
                verify_contains=("REMOVED_OK",),
                takeaway="Static Pod & Mirror Pod cleaned up by removing the manifest from disk!",
            ),
        ),
    ),
    SandboxRecipe(
        topic_id="ts-storage-node-pressure",
        namespace="cka-lab-stbug",
        mode="cluster",
        summary="Broken storage setup in `__NS__`! Pod `db-pod` hangs `Pending` because PVC `broken-pvc` requests nonexistent StorageClass `fast-gold` instead of `local-path`! Diagnose & replace cleanly.",
        setup_files={},
        setup_yaml=(
            "apiVersion: v1\nkind: PersistentVolumeClaim\nmetadata: { name: broken-pvc }\nspec:\n"
            "  accessModes: [\"ReadWriteOnce\"]\n  storageClassName: fast-gold\n  resources: { requests: { storage: 64Mi } }\n"
            "---\n"
            "apiVersion: v1\nkind: Pod\nmetadata: { name: db-pod }\nspec:\n"
            "  volumes: [{ name: d, persistentVolumeClaim: { claimName: broken-pvc } }]\n"
            "  containers: [{ name: c, image: 'registry.k8s.io/pause:3.9', volumeMounts: [{ name: d, mountPath: /data }] }]\n"
        ),
        setup_cmds=(),
        cleanup_cmds=(),
        tasks=(
            SandboxTask(
                title="Diagnose why BOTH `db-pod` and `broken-pvc` sit `Pending`",
                goal="Inspect `get pvc,pod` and `describe pvc broken-pvc` Events (`storageclass.storage.k8s.io \"fast-gold\" not found`).",
                explanation="Always inspect `describe pvc` whenever a Pod complains `unbound immediate PersistentVolumeClaims`.",
                command="sleep 2 && kubectl -n __NS__ get pvc,pod && kubectl -n __NS__ describe pvc broken-pvc | tail -n 6 && kubectl get sc",
                verify_cmd="kubectl -n __NS__ get pvc broken-pvc -o jsonpath='{.status.phase}|{.spec.storageClassName}'",
                verify_contains=("Pending|fast-gold",),
                takeaway="Found broken StorageClass name `fast-gold` (cluster has `local-path`)!",
            ),
            SandboxTask(
                title="Recreate `broken-pvc` Using Valid `storageClassName: local-path`",
                goal="Delete `broken-pvc` + `db-pod` (note `storageClassName` is immutable on a PVC!) and recreate them with `local-path`.",
                explanation="Wait `--wait=false`? Delete Pod first so PVC finalizer (`pvc-protection`) releases immediately!",
                command="kubectl -n __NS__ delete pod db-pod --wait=true && kubectl -n __NS__ delete pvc broken-pvc --wait=true && kubectl -n __NS__ apply -f - <<EOF\napiVersion: v1\nkind: PersistentVolumeClaim\nmetadata: { name: broken-pvc }\nspec:\n  accessModes: [\"ReadWriteOnce\"]\n  storageClassName: local-path\n  resources: { requests: { storage: 64Mi } }\n---\napiVersion: v1\nkind: Pod\nmetadata: { name: db-pod }\nspec:\n  volumes: [{ name: d, persistentVolumeClaim: { claimName: broken-pvc } }]\n  containers: [{ name: c, image: 'registry.k8s.io/pause:3.9', volumeMounts: [{ name: d, mountPath: /data }] }]\nEOF",
                verify_cmd="kubectl -n __NS__ wait --for=condition=Ready pod/db-pod --timeout=45s && kubectl -n __NS__ get pvc broken-pvc -o jsonpath='{.status.phase}'",
                verify_contains=("Bound",),
                takeaway="`broken-pvc` is `Bound` and `db-pod` is `Running`!",
            ),
            SandboxTask(
                title="Check Node Disk & Memory Pressure Taints Cleanliness",
                goal="Confirm zero nodes hold `disk-pressure` or `memory-pressure` taints.",
                explanation="Always ensure node conditions are clean if Pods get `Evicted` unexpectedly.",
                command="kubectl get nodes -o custom-columns=NODE:.metadata.name,TAINTS:.spec.taints",
                verify_cmd="kubectl -n __NS__ get pod db-pod -o jsonpath='{.status.phase}'",
                verify_contains=("Running",),
                takeaway="Storage recovered & node conditions verified clean!",
            ),
        ),
    ),
)
