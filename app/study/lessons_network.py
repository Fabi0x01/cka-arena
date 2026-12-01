"""Bespoke intuitive lessons and 4-step interactive SVG diagrams for Services & Networking (sn-*, 8 topics)."""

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

LESSONS_NETWORK: tuple[TopicLesson, ...] = (
    TopicLesson(
        topic_id="sn-cni-kubeproxy",
        why_it_exists=(
            "Every Pod gets a real IP address, yet Nodes live on completely different hosts and Pods come and go constantly. "
            "Two pieces make networking actually move packets: the CNI plugin gives Pods flat routable IPs across nodes, "
            "while `kube-proxy` programs iptables/IPVS rules on every host so stable Service VIPs load-balance to live Pod IPs."
        ),
        mental_model="CNI = physical road network giving every Pod an address (`10.244.x.y`) across nodes; `kube-proxy` = virtual GPS router rewriting stable Service VIP (`10.96.0.5`) packets onto healthy Pod IPs using `EndpointSlices`.",
        building_blocks=(
            BuildingBlock(
                term="CNI Config (`/etc/cni/net.d/` & `/opt/cni/bin/`)",
                role="Invoked by `kubelet` every time a Pod sandbox starts to allocate an IP from the Pod CIDR and wire veth pairs.",
                example="If `/etc/cni/net.d/` is empty after `kubeadm init`, all nodes remain `NotReady` and Pods stay `ContainerCreating`.",
            ),
            BuildingBlock(
                term="Pod CIDR vs Service CIDR",
                role="NEVER overlap! Pod CIDR comes from `kubeadm init --pod-network-cidr` (real Pod interfaces); Service CIDR comes from `--service-cluster-ip-range` (virtual IPs managed by `kube-proxy`).",
                example="Check live CIDRs quickly with `k cluster-info dump | grep -E 'cluster-cidr|service-cluster-ip-range'`.",
            ),
            BuildingBlock(
                term="`kube-proxy` (`iptables` / `ipvs` / `nftables`)",
                role="A `DaemonSet` in `kube-system` watching Services + EndpointSlices and writing kernel NAT/DNAT rules on every node.",
                example="If `kube-proxy` is crashed on `node01`, Pods on `node01` can ping Pod IPs directly, yet `ClusterIP` curls hang!",
            ),
        ),
        worked_example=WorkedExample(
            title="Separating CNI (Pod-to-Pod) failures from `kube-proxy` (ClusterIP VIP) failures",
            scenario="You need to verify why ClusterIP connectivity fails on `node01` while inspecting cluster CIDRs and `kube-proxy` mode.",
            snippets=(
                WorkedSnippet(
                    label="Inspect CNI files, Pod/Service CIDRs & kube-proxy health",
                    code=(
                        "# 1. Confirm CNI + kube-proxy Pods are Running on every node:\n"
                        "kubectl -n kube-system get pods -o wide | grep -E 'calico|flannel|cilium|kube-proxy'\n\n"
                        "# 2. Check configured Pod CIDR vs Node PodCIDR allocation:\n"
                        "kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{\"\\t\"}{.spec.podCIDR}{\"\\n\"}{end}'\n\n"
                        "# 3. Check kube-proxy mode (iptables vs ipvs) inside kube-system ConfigMap:\n"
                        "kubectl -n kube-system get cm kube-proxy -o yaml | grep -E 'mode:|clusterCIDR'"
                    ),
                    annotations=(
                        CodeAnnotation("kube-system DaemonSets", "Both CNI and `kube-proxy` run per node — check `NODE` column with `-o wide` to spot which host is missing its agent."),
                        CodeAnnotation("podCIDR vs clusterCIDR", "Mismatched CNI manifest CIDR vs `kubeadm init --pod-network-cidr` causes cross-node routing blackholes."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="CNI Pod Overlay vs kube-proxy Service VIP Translation",
            nodes=(
                DiagramNode("src", "Source Pod", "10.244.1.5", 95, 130, "actor"),
                DiagramNode("kp", "kube-proxy DNAT", "10.96.5.20 -> Pod IP", 285, 130, "gate"),
                DiagramNode("cni", "CNI Cross-Node", "br_netfilter / veth", 470, 130, "box"),
                DiagramNode("dst", "Target Pod", "10.244.2.9:80", 630, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("src", "kp", "curl ClusterIP"),
                DiagramEdge("kp", "cni", "DNAT to 10.244.2.9"),
                DiagramEdge("cni", "dst", "tunnel / route"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — App Calls Virtual ClusterIP",
                    caption="Source Pod calls a Service IP (`10.96.5.20`). Note: NO network interface actually owns `10.96.5.20` — it's purely virtual!",
                    active_nodes=("src",),
                    active_edges=(),
                    badge="Virtual IP",
                ),
                DiagramStep(
                    title="Step 2 — kube-proxy Performs DNAT",
                    caption="Kernel iptables/IPVS rules written by `kube-proxy` intercept `10.96.5.20` and rewrite destination to a healthy Endpoint Pod IP (`10.244.2.9`).",
                    active_nodes=("src", "kp"),
                    active_edges=(("src", "kp"),),
                    badge="Load Balance",
                ),
                DiagramStep(
                    title="Step 3 — CNI Routes Packet Across Nodes",
                    caption="CNI bridges/encapsulates (`VXLAN`/`BGP`) packet from `node01` to `node02` using non-overlapping Pod CIDRs.",
                    active_nodes=("kp", "cni"),
                    active_edges=(("kp", "cni"),),
                    badge="Cross-Node",
                ),
                DiagramStep(
                    title="Step 4 — Packet Arrives at Target Container",
                    caption="Destination Pod receives traffic on its real `targetPort` (`80`). Failure before Step 2 = kube-proxy/Endpoints; Step 3 = CNI!",
                    active_nodes=("cni", "dst"),
                    active_edges=(("cni", "dst"),),
                    badge="Delivered",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="sn-services-endpoints",
        why_it_exists=(
            "Pod IPs change every time a Deployment rolls or restarts (`10.244.1.7` becomes `10.244.2.19`). "
            "A `Service` gives clients ONE permanent IP and DNS name (`web-svc`) that watches Pod labels and forwards traffic only to currently Ready Pods — "
            "and optionally opens ports outside the cluster via `NodePort` or `LoadBalancer`."
        ),
        mental_model="Service = Stable Reception Desk (`port: 80` inside cluster), Selector (`app: web`) = Guest List matching Pods, `Endpoints`/`EndpointSlices` = live roll call of Ready Pod IPs (`targetPort: 8080`). Empty Endpoints = selector typo or Readiness probe failing!",
        building_blocks=(
            BuildingBlock(
                term="`port` vs `targetPort` vs `nodePort`",
                role="`port`: what clients call on the Service VIP (`web-svc:80`). `targetPort`: container port inside the Pod (`8080`). `nodePort`: external port (`30000-32767`) opened on every node.",
                example="`k expose deploy web --port=80 --target-port=8080 --type=NodePort`.",
            ),
            BuildingBlock(
                term="`ClusterIP` vs `NodePort` vs `LoadBalancer` vs `ExternalName`",
                role="`ClusterIP` (default): cluster-internal only. `NodePort`: exposes `<NodeIP>:<nodePort>` on all nodes. `LoadBalancer`: provisions cloud LB on top of NodePort. `ExternalName`: DNS CNAME alias to external hostname.",
                example="Check `k get endpoints <svc>` — if `<none>`, traffic NEVER reaches any Pod.",
            ),
            BuildingBlock(
                term="`externalTrafficPolicy: Local` vs `Cluster`",
                role="`Cluster` (default) hops traffic to any node (SNATs source IP); `Local` sends only to Pods ON that receiving node and preserves real client source IP.",
                example="Set `Local` ONLY when preserving client IP matters and node has local Pods.",
            ),
        ),
        worked_example=WorkedExample(
            title="Wiring a `Service` from `port: 80` to container `targetPort: 8080` and verifying live `EndpointSlices`",
            scenario="Deployment `api` listens on containerPort `8080` with label `app=api`. Expose it internally on port `80` and verify Endpoints actually populated.",
            snippets=(
                WorkedSnippet(
                    label="Imperative expose + Service YAML + Endpoint verify",
                    code=(
                        "# Fastest CKA exam way (reads selector straight from deployment):\n"
                        "kubectl expose deployment api --name=api-svc --port=80 --target-port=8080\n\n"
                        "# Verify Selector actually matched Ready Pod IPs (must NOT show <none>):\n"
                        "kubectl get svc api-svc\n"
                        "kubectl get endpoints api-svc\n\n"
                        "# NodePort example opening 30080 externally:\n"
                        "apiVersion: v1\n"
                        "kind: Service\n"
                        "metadata: { name: api-np }\n"
                        "spec:\n"
                        "  type: NodePort\n"
                        "  selector: { app: api }\n"
                        "  ports:\n"
                        "  - port: 80\n"
                        "    targetPort: 8080\n"
                        "    nodePort: 30080"
                    ),
                    annotations=(
                        CodeAnnotation("kubectl expose deploy api ...", "Copies the Deployment's `matchLabels` automatically — zero selector typo risk!"),
                        CodeAnnotation("kubectl get endpoints api-svc", "First debug check in networking! `<none>` means EITHER labels don't match OR Pods aren't `Ready`."),
                        CodeAnnotation("nodePort range 30000-32767", "API server rejects `nodePort` outside `30000-32767` unless apiserver flag overrides range."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Service Ports & Dynamic Endpoint Discovery",
            nodes=(
                DiagramNode("cli", "Client", "calls api-svc:80", 90, 130, "actor"),
                DiagramNode("svc", "Service (VIP)", "port: 80 -> tp: 8080", 275, 130, "gate"),
                DiagramNode("ep", "Endpoints / Slice", "selector: app=api", 460, 130, "store"),
                DiagramNode("pod", "Ready Pods", "10.244.x.y:8080", 630, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("cli", "svc", "port 80"),
                DiagramEdge("svc", "ep", "lookup IPs"),
                DiagramEdge("ep", "pod", "targetPort 8080"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Client Connects to Service Name / VIP",
                    caption="Caller dials `api-svc:80` (ClusterIP) or `<NodeIP>:30080` (NodePort).",
                    active_nodes=("cli", "svc"),
                    active_edges=(("cli", "svc"),),
                    badge="Port 80 / 30080",
                ),
                DiagramStep(
                    title="Step 2 — Selector Populates Endpoints",
                    caption="Controller continuously matches `spec.selector` (`app=api`) against Ready Pods and updates `Endpoints`.",
                    active_nodes=("svc", "ep"),
                    active_edges=(("svc", "ep"),),
                    badge="Ready Only",
                ),
                DiagramStep(
                    title="Step 3 — Port Translation (`port` -> `targetPort`)",
                    caption="`Service` remaps port `80` onto the actual `containerPort` `8080` on a healthy backend Pod.",
                    active_nodes=("ep", "pod"),
                    active_edges=(("ep", "pod"),),
                    badge="TargetPort 8080",
                ),
                DiagramStep(
                    title="Step 4 — What Breaks Connectivity?",
                    caption="Mismatch in `selector` labels OR failing ReadinessProbe empties `Endpoints` (`<none>`) — traffic never reaches Pods.",
                    active_nodes=("svc", "ep"),
                    active_edges=(("svc", "ep"),),
                    broken_nodes=("ep",),
                    badge="Check Endpoints!",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="sn-ingress-deep-dive",
        why_it_exists=(
            "Opening a separate `NodePort` or paid cloud `LoadBalancer` for every single microservice quickly runs out of ports and money. "
            "`Ingress` lets ONE shared HTTP/HTTPS reverse proxy (like NGINX Ingress Controller) terminate TLS and route `app.example.com/api` vs `/web` to dozens of internal ClusterIP Services."
        ),
        mental_model="Ingress = Routing Rules written on a menu (`host` + `path` -> backend `Service`), IngressClass = WHICH Ingress Controller waiter reads that menu, Ingress Controller Pod = actual NGINX/Envoy reverse proxy serving HTTP.",
        building_blocks=(
            BuildingBlock(
                term="`IngressClass` (`spec.ingressClassName`)",
                role="Every cluster can host multiple Ingress controllers (`nginx`, `traefik`). Omitting `ingressClassName` when no default class exists leaves Ingress without an `ADDRESS` forever!",
                example="Run `k get ingressclass` first to see exact class name in the cluster.",
            ),
            BuildingBlock(
                term="`pathType`: `Exact` vs `Prefix`",
                role="`Exact` matches the full URL path byte-for-byte (`/v1` matches `/v1` only). `Prefix` matches slash-bounded path prefixes (`/api` matches `/api` & `/api/users`, NOT `/apiv2`).",
                example="Note `/api/` trailing slash nuances vs NGINX `rewrite-target` annotations.",
            ),
            BuildingBlock(
                term="Same-Namespace Requirement + TLS Secret",
                role="An Ingress in namespace `prod` can ONLY route to Services ALSO in `prod` (cross-namespace requires Gateway API `ReferenceGrant`), and reads TLS certs from a `kubernetes.io/tls` Secret in `prod`.",
                example="`k create ingress web --class=nginx --rule='shop.io/api=api-svc:80' --rule='shop.io/=web-svc:80'`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Multi-path HTTP routing + HTTPS TLS termination in one Ingress resource",
            scenario="Route `https://app.local/api` to `api-svc:8080` (`Prefix`) and `https://app.local/healthz` (`Exact`) to `web-svc:80`, using TLS secret `app-tls`.",
            snippets=(
                WorkedSnippet(
                    label="Ingress YAML (`networking.k8s.io/v1`) + quick imperative generator",
                    code=(
                        "apiVersion: networking.k8s.io/v1\n"
                        "kind: Ingress\n"
                        "metadata:\n"
                        "  name: app-ingress\n"
                        "spec:\n"
                        "  ingressClassName: nginx\n"
                        "  tls:\n"
                        "  - hosts: [\"app.local\"]\n"
                        "    secretName: app-tls\n"
                        "  rules:\n"
                        "  - host: app.local\n"
                        "    http:\n"
                        "      paths:\n"
                        "      - path: /api\n"
                        "        pathType: Prefix\n"
                        "        backend:\n"
                        "          service:\n"
                        "            name: api-svc\n"
                        "            port: { number: 8080 }\n"
                        "      - path: /healthz\n"
                        "        pathType: Exact\n"
                        "        backend:\n"
                        "          service:\n"
                        "            name: web-svc\n"
                        "            port: { number: 80 }\n\n"
                        "# Fast imperative starter during exam:\n"
                        "kubectl create ingress app-ingress --class=nginx --rule='app.local/api=api-svc:8080,tls=app-tls' --dry-run=client -o yaml"
                    ),
                    annotations=(
                        CodeAnnotation("ingressClassName: nginx", "Check `k get ingressclass` so you don't accidentally use a missing class name!"),
                        CodeAnnotation("pathType: Prefix vs Exact", "Required on every path rule in `networking.k8s.io/v1` (cannot be omitted)."),
                        CodeAnnotation("Service must exist in same namespace", "Backend `api-svc` and TLS Secret `app-tls` MUST live in the same namespace as `app-ingress`."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Ingress Layer-7 Routing (Host + Path -> ClusterIP Services)",
            nodes=(
                DiagramNode("usr", "HTTP/HTTPS Client", "Host: app.local", 90, 130, "actor"),
                DiagramNode("ctl", "Ingress Controller", "IngressClass: nginx", 295, 130, "gate"),
                DiagramNode("s1", "api-svc:8080", "Prefix: /api", 580, 70, "cluster"),
                DiagramNode("s2", "web-svc:80", "Exact: /healthz", 580, 192, "cluster"),
            ),
            edges=(
                DiagramEdge("usr", "ctl", "TLS app-tls"),
                DiagramEdge("ctl", "s1", "matches /api/*"),
                DiagramEdge("ctl", "s2", "matches /healthz"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Client Connects with `Host` Header",
                    caption="External traffic hits the Ingress Controller LoadBalancer/NodePort with SNI/Host `app.local`.",
                    active_nodes=("usr", "ctl"),
                    active_edges=(("usr", "ctl"),),
                    badge="L7 Entry",
                ),
                DiagramStep(
                    title="Step 2 — IngressClass + TLS Secret Match",
                    caption="Controller matching `spec.ingressClassName` reads the Ingress rules and decrypts TLS using Secret `app-tls`.",
                    active_nodes=("ctl",),
                    active_edges=(),
                    badge="TLS Terminate",
                ),
                DiagramStep(
                    title="Step 3 — Longest Path Match Routes Traffic",
                    caption="`/api/*` forwards straight to `api-svc:8080` while `/healthz` forwards strictly on exact match to `web-svc:80`.",
                    active_nodes=("ctl", "s1", "s2"),
                    active_edges=(("ctl", "s1"), ("ctl", "s2")),
                    badge="Routed",
                ),
                DiagramStep(
                    title="Step 4 — Verify Address & Test via `Host` Header",
                    caption="Always test cleanly with `curl -H 'Host: app.local' http://<node-or-lb>/api` — `curl` by raw IP without `Host` hits 404!",
                    active_nodes=("usr", "ctl", "s1"),
                    active_edges=(("usr", "ctl"), ("ctl", "s1")),
                    badge="curl -H Host:",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="sn-gateway-api-core",
        why_it_exists=(
            "Legacy `Ingress` crammed infrastructure, TLS, and app routing into one YAML file and needed dozens of vendor-specific annotations for simple tasks like header routing or canary weights. "
            "Gateway API (a first-class **CKA 2025/2026** exam topic!) splits those cleanly into role-oriented CRDs so platform admins control the `Gateway` while app teams own `HTTPRoute`s safely."
        ),
        mental_model="Three separate roles: `GatewayClass` (controller driver, e.g., Envoy/Cilium), `Gateway` (the actual ports/listeners/TLS owned by Platform Ops), `HTTPRoute` (path/header/weight rules attached via `parentRefs` by App Devs) — plus `ReferenceGrant` to unlock cross-namespace routes safely.",
        building_blocks=(
            BuildingBlock(
                term="`GatewayClass` -> `Gateway`",
                role="`GatewayClass` names the controller; `Gateway` declares `gatewayClassName` plus `listeners` (protocol `HTTP/HTTPS`, `port`, optional `tls` and `allowedRoutes.namespaces`).",
                example="Check `k get gatewayclass,gateway -A` to verify `PROGRAMMED: True`.",
            ),
            BuildingBlock(
                term="`HTTPRoute` (`parentRefs` + `rules`)",
                role="Attaches to a `Gateway` using `parentRefs` (naming the Gateway and optional `sectionName` listener) and routes `matches` to `backendRefs`.",
                example="Lives in the app namespace while attaching to an infra-namespace Gateway!",
            ),
            BuildingBlock(
                term="`ReferenceGrant` (Cross-Namespace Security)",
                role="By default, an `HTTPRoute` in namespace `web` CANNOT send traffic to a Service (or Secret) in namespace `shared`. A `ReferenceGrant` placed IN the TARGET namespace explicitly permits it.",
                example="Remember: put `ReferenceGrant` in the **backend/target namespace**, listing `from:` the caller's namespace.",
            ),
        ),
        worked_example=WorkedExample(
            title="Wiring `Gateway` -> `HTTPRoute` -> cross-namespace `Service` unlocked with `ReferenceGrant`",
            scenario="`Gateway` `edge-gw` lives in `infra` (`port 80`), an `HTTPRoute` in `web` handles `/orders`, and sends traffic to `orders-svc` in `payments`.",
            snippets=(
                WorkedSnippet(
                    label="Gateway + HTTPRoute + ReferenceGrant",
                    code=(
                        "apiVersion: gateway.networking.k8s.io/v1\n"
                        "kind: Gateway\n"
                        "metadata: { name: edge-gw, namespace: infra }\n"
                        "spec:\n"
                        "  gatewayClassName: envoy\n"
                        "  listeners:\n"
                        "  - name: http\n"
                        "    protocol: HTTP\n"
                        "    port: 80\n"
                        "    allowedRoutes:\n"
                        "      namespaces: { from: All }\n"
                        "---\n"
                        "apiVersion: gateway.networking.k8s.io/v1\n"
                        "kind: HTTPRoute\n"
                        "metadata: { name: orders-route, namespace: web }\n"
                        "spec:\n"
                        "  parentRefs:\n"
                        "  - { name: edge-gw, namespace: infra, sectionName: http }\n"
                        "  rules:\n"
                        "  - matches: [{ path: { type: PathPrefix, value: /orders } }]\n"
                        "    backendRefs: [{ name: orders-svc, namespace: payments, port: 80 }]\n"
                        "---\n"
                        "apiVersion: gateway.networking.k8s.io/v1beta1\n"
                        "kind: ReferenceGrant\n"
                        "metadata: { name: allow-web-orders, namespace: payments }\n"
                        "spec:\n"
                        "  from: [{ group: gateway.networking.k8s.io, kind: HTTPRoute, namespace: web }]\n"
                        "  to:   [{ group: \"\", kind: Service, name: orders-svc }]"
                    ),
                    annotations=(
                        CodeAnnotation("allowedRoutes.namespaces.from: All", "By default, a Gateway only accepts HTTPRoutes from its OWN namespace (`Same`)! Set `All` or `Selector` for cross-ns routes."),
                        CodeAnnotation("parentRefs.sectionName: http", "Attaches specifically to the named listener on `edge-gw` (`infra` namespace)."),
                        CodeAnnotation("ReferenceGrant lives in `payments`", "The *receiving* namespace (`payments`) grants permission `from` the `HTTPRoute` in `web` to `to` its Service."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Gateway API Role Separation & Cross-Namespace Grants",
            nodes=(
                DiagramNode("gc", "GatewayClass", "controller driver", 95, 70, "store"),
                DiagramNode("gw", "Gateway (infra)", "listeners + allowedRoutes", 95, 192, "gate"),
                DiagramNode("hr", "HTTPRoute (web)", "parentRefs -> rules", 360, 130, "box"),
                DiagramNode("rg", "ReferenceGrant", "lives in payments ns!", 620, 70, "gate"),
                DiagramNode("svc", "orders-svc", "ns: payments:80", 620, 192, "cluster"),
            ),
            edges=(
                DiagramEdge("gc", "gw", "implements"),
                DiagramEdge("gw", "hr", "accepts attach"),
                DiagramEdge("hr", "rg", "cross-ns check"),
                DiagramEdge("hr", "svc", "forwards /orders"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Platform Team Owns GatewayClass & Gateway",
                    caption="Cluster ops creates `Gateway` referencing an active `GatewayClass`, opening listeners and setting `allowedRoutes`.",
                    active_nodes=("gc", "gw"),
                    active_edges=(("gc", "gw"),),
                    badge="Platform Ops",
                ),
                DiagramStep(
                    title="Step 2 — App Team Attaches `HTTPRoute`",
                    caption="Developer creates `HTTPRoute` in `web` pointing `parentRefs` to `infra/edge-gw`. Check `.status.parents` for `Accepted: True`!",
                    active_nodes=("gw", "hr"),
                    active_edges=(("gw", "hr"),),
                    badge="App Team",
                ),
                DiagramStep(
                    title="Step 3 — Cross-Namespace Blocked Without Grant",
                    caption="If `backendRefs` points to `orders-svc` in ANOTHER namespace (`payments`), `ResolvedRefs` turns `False` without permission.",
                    active_nodes=("hr", "rg"),
                    active_edges=(("hr", "rg"),),
                    broken_nodes=("rg",),
                    badge="Needs Grant",
                ),
                DiagramStep(
                    title="Step 4 — `ReferenceGrant` Unlocks Service",
                    caption="Adding `ReferenceGrant` inside `payments` allows `web`'s `HTTPRoute` to route cleanly to `orders-svc`.",
                    active_nodes=("hr", "rg", "svc"),
                    active_edges=(("hr", "rg"), ("hr", "svc")),
                    badge="ResolvedRefs OK",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="sn-ingress-to-gateway",
        why_it_exists=(
            "Many CKA 2025/2026 exams give you a working legacy `Ingress` (with TLS, hostnames, and NGINX path annotations) and ask you to migrate it cleanly to `Gateway` + `HTTPRoute` without breaking routing or TLS."
        ),
        mental_model="Every legacy `Ingress` splits neatly into two halves: 1) `ingressClassName` + `spec.tls` moves onto the `Gateway` listener (`protocol: HTTPS`, `certificateRefs`), and 2) `spec.rules[].http.paths[]` moves onto one or more `HTTPRoute`s.",
        building_blocks=(
            BuildingBlock(
                term="Field Mapping: `Ingress.tls` -> `Gateway.listeners[].tls`",
                role="Ingress had `tls[].secretName`; Gateway configures `protocol: HTTPS`, `port: 443`, `tls: { mode: Terminate, certificateRefs: [{ name: <secret> }] }` directly on the listener.",
                example="Check `Gateway` status (`Programmed: True`) so listener actually binds the TLS cert.",
            ),
            BuildingBlock(
                term="Field Mapping: `pathType: Prefix` -> `PathPrefix`",
                role="Gateway API renames Ingress `Prefix` -> `PathPrefix`, `Exact` -> `Exact`, and adds `RegularExpression` natively (no annotations!).",
                example="Legacy `nginx.ingress.kubernetes.io/rewrite-target: /` turns into native `filters: [{ type: URLRewrite, ... }]`.",
            ),
            BuildingBlock(
                term="Hostnames Field",
                role="`Ingress.rules[].host` becomes `HTTPRoute.spec.hostnames: [\"app.example.com\"]` (and optional `Gateway.listeners[].hostname`).",
                example="Inspect BOTH `HTTPRoute` status (`Accepted` & `ResolvedRefs`) before deleting legacy Ingress.",
            ),
        ),
        worked_example=WorkedExample(
            title="Side-by-side translation of a TLS + Prefix `Ingress` into `Gateway` + `HTTPRoute`",
            scenario="Convert an HTTPS Ingress serving `shop.io/cart` via secret `shop-tls` into native Gateway API resources.",
            snippets=(
                WorkedSnippet(
                    label="Legacy Ingress -> Equivalent Gateway + HTTPRoute",
                    code=(
                        "# BEFORE (Ingress):\n"
                        "# spec.ingressClassName: nginx\n"
                        "# spec.tls: [{ hosts: [shop.io], secretName: shop-tls }]\n"
                        "# spec.rules[0]: host: shop.io, path: /cart (Prefix) -> cart-svc:80\n\n"
                        "# AFTER (Gateway + HTTPRoute):\n"
                        "apiVersion: gateway.networking.k8s.io/v1\n"
                        "kind: Gateway\n"
                        "metadata: { name: shop-gw }\n"
                        "spec:\n"
                        "  gatewayClassName: envoy\n"
                        "  listeners:\n"
                        "  - name: https\n"
                        "    protocol: HTTPS\n"
                        "    port: 443\n"
                        "    hostname: shop.io\n"
                        "    tls:\n"
                        "      mode: Terminate\n"
                        "      certificateRefs: [{ name: shop-tls }]\n"
                        "---\n"
                        "apiVersion: gateway.networking.k8s.io/v1\n"
                        "kind: HTTPRoute\n"
                        "metadata: { name: shop-route }\n"
                        "spec:\n"
                        "  parentRefs: [{ name: shop-gw, sectionName: https }]\n"
                        "  hostnames: [\"shop.io\"]\n"
                        "  rules:\n"
                        "  - matches: [{ path: { type: PathPrefix, value: /cart } }]\n"
                        "    backendRefs: [{ name: cart-svc, port: 80 }]"
                    ),
                    annotations=(
                        CodeAnnotation("tls.mode: Terminate + certificateRefs", "Replaces Ingress `spec.tls[].secretName`. Omitting `mode: Terminate` rejects HTTPS cert termination."),
                        CodeAnnotation("path.type: PathPrefix", "Exact Gateway API enum string (`PathPrefix` / `Exact`, NOT Ingress `Prefix`!)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="1-to-2 Migration Map: Ingress -> Gateway + HTTPRoute",
            nodes=(
                DiagramNode("ing", "Legacy Ingress", "tls + rules + annotations", 100, 130, "store"),
                DiagramNode("gw", "New Gateway", "class + port 443 + TLS", 365, 70, "gate"),
                DiagramNode("hr", "New HTTPRoute", "hostnames + PathPrefix", 365, 192, "box"),
                DiagramNode("ok", "Verified Traffic", "Accepted + ResolvedRefs", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("ing", "gw", "extract TLS & port"),
                DiagramEdge("ing", "hr", "extract paths & svc"),
                DiagramEdge("gw", "ok", "listener ready"),
                DiagramEdge("hr", "ok", "routes /cart"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Audit Existing Ingress",
                    caption="Note 4 things from legacy Ingress: `ingressClassName`, `tls.secretName`, `host`, and every `path`/`pathType`/`service` + annotations.",
                    active_nodes=("ing",),
                    active_edges=(),
                    badge="Audit",
                ),
                DiagramStep(
                    title="Step 2 — Move TLS & Listeners to Gateway",
                    caption="Create `Gateway` with the cluster's `GatewayClass`, port (`80`/`443`), and `tls.certificateRefs` pointing to the TLS Secret.",
                    active_nodes=("ing", "gw"),
                    active_edges=(("ing", "gw"),),
                    badge="Infra Layer",
                ),
                DiagramStep(
                    title="Step 3 — Move Paths & Annotations to HTTPRoute",
                    caption="Create `HTTPRoute` binding `parentRefs` to the Gateway, converting `Prefix` -> `PathPrefix` and annotations -> `filters`.",
                    active_nodes=("ing", "hr"),
                    active_edges=(("ing", "hr"),),
                    badge="Route Layer",
                ),
                DiagramStep(
                    title="Step 4 — Verify Status & Retire Ingress",
                    caption="Check `k describe httproute` for `Accepted: True` and `ResolvedRefs: True`, verify with `curl`, then delete legacy Ingress if requested.",
                    active_nodes=("gw", "hr", "ok"),
                    active_edges=(("gw", "ok"), ("hr", "ok")),
                    badge="Cutover Done",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="sn-gateway-traffic-split",
        why_it_exists=(
            "In real deployments you don't cut 100% of users over to a brand-new `v2` release blindly — you send 90% to `v1` and 10% to `v2`, "
            "or route beta testers carrying `X-Canary: true` straight to `v2` while stripping `/v2` path prefixes cleanly without custom NGINX regexes."
        ),
        mental_model="`matches` = WHO qualifies for this rule (path, query, HTTP method, or exact header), `filters` = WHAT we transform in-flight (`URLRewrite` path or `RequestHeaderModifier`), `backendRefs[].weight` = HOW traffic splits across `v1` and `v2` Services.",
        building_blocks=(
            BuildingBlock(
                term="Canary Traffic Splitting (`weight`)",
                role="List two or more `backendRefs` inside one rule with integer `weight` values (e.g. `weight: 90` and `weight: 10`). Gateway calculates fraction `weight / sum(weights)`.",
                example="`80` + `20` = 80%/20%; omitting `weight` defaults every backend to `1` (50/50 split!).",
            ),
            BuildingBlock(
                term="Header / Method Matching (`matches`)",
                role="Items inside a single `matches` object are **ANDed** (must match path AND header); separate list items (`- path: ...` / `- headers: ...`) are **ORed**.",
                example="`headers: [{ name: X-Env, value: beta }]` routes beta headers to `v2` first.",
            ),
            BuildingBlock(
                term="Native `URLRewrite` & `RequestRedirect` Filters",
                role="`URLRewrite` modifies path/host silently on the way to the backend (`ReplacePrefixMatch`); `RequestRedirect` returns HTTP `301/302` (e.g., HTTP -> HTTPS).",
                example="`replacePrefixMatch: /` turns `/api/users` -> `/users` cleanly!",
            ),
        ),
        worked_example=WorkedExample(
            title="90/10 Canary Split + Header-based Preview + `ReplacePrefixMatch` Rewrite",
            scenario="Route `X-Beta: \"true\"` directly to `api-v2`, rewrite `/api/*` -> `/*`, and split everyone else 90% `api-v1` / 10% `api-v2`.",
            snippets=(
                WorkedSnippet(
                    label="HTTPRoute with header match, URLRewrite & weighted backends",
                    code=(
                        "apiVersion: gateway.networking.k8s.io/v1\n"
                        "kind: HTTPRoute\n"
                        "metadata: { name: api-canary }\n"
                        "spec:\n"
                        "  parentRefs: [{ name: edge-gw }]\n"
                        "  rules:\n"
                        "  - matches:\n"
                        "    - path: { type: PathPrefix, value: /api }\n"
                        "      headers: [{ name: X-Beta, value: \"true\" }]\n"
                        "    filters:\n"
                        "    - type: URLRewrite\n"
                        "      urlRewrite:\n"
                        "        path: { type: ReplacePrefixMatch, replacePrefixMatch: / }\n"
                        "    backendRefs:\n"
                        "    - { name: api-v2, port: 80 }\n"
                        "  - matches:\n"
                        "    - path: { type: PathPrefix, value: /api }\n"
                        "    backendRefs:\n"
                        "    - { name: api-v1, port: 80, weight: 90 }\n"
                        "    - { name: api-v2, port: 80, weight: 10 }"
                    ),
                    annotations=(
                        CodeAnnotation("Rule order & specificity", "Rule 1 matches both `/api` AND header `X-Beta: true` so testers always hit `api-v2`; general `/api` falls through to Rule 2's 90/10 split."),
                        CodeAnnotation("ReplacePrefixMatch: /", "Strips `/api` cleanly before `api-v2` receives the HTTP request (replaces NGINX `rewrite-target`)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="HTTPRoute Match -> Filter -> Weighted Backend Split",
            nodes=(
                DiagramNode("req", "Incoming HTTP", "/api/orders", 90, 130, "actor"),
                DiagramNode("m", "1. Match Rule", "Path + X-Beta header?", 270, 130, "gate"),
                DiagramNode("f", "2. URLRewrite", "strips /api -> /", 445, 130, "box"),
                DiagramNode("v1", "api-v1 (90%)", "stable", 625, 70, "cluster"),
                DiagramNode("v2", "api-v2 (10%)", "canary / beta", 625, 192, "cluster"),
            ),
            edges=(
                DiagramEdge("req", "m", "evaluate"),
                DiagramEdge("m", "f", "apply filters"),
                DiagramEdge("f", "v1", "weight: 90"),
                DiagramEdge("f", "v2", "weight: 10 / Beta"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Evaluate Match Criteria",
                    caption="`HTTPRoute` inspects path, headers, query params, and HTTP method. Separate array items are OR; fields inside one object are AND.",
                    active_nodes=("req", "m"),
                    active_edges=(("req", "m"),),
                    badge="Match",
                ),
                DiagramStep(
                    title="Step 2 — Run In-Flight Filters",
                    caption="Optional `filters:` rewrite path/host (`URLRewrite`), add headers (`RequestHeaderModifier`), or bounce HTTP->HTTPS (`RequestRedirect`).",
                    active_nodes=("m", "f"),
                    active_edges=(("m", "f"),),
                    badge="Filter",
                ),
                DiagramStep(
                    title="Step 3 — Split by Relative Weight",
                    caption="General traffic divides `90 / (90+10) = 90%` to `api-v1` and `10%` to `api-v2`; setting `weight: 0` drains a Service completely.",
                    active_nodes=("f", "v1", "v2"),
                    active_edges=(("f", "v1"), ("f", "v2")),
                    badge="90 / 10 Split",
                ),
                DiagramStep(
                    title="Step 4 — Header Bypass for Testers",
                    caption="Requests carrying `X-Beta: true` match Rule 1 unconditionally and go 100% to `api-v2` without exposing the canary to public users.",
                    active_nodes=("m", "v2"),
                    active_edges=(("m", "f"), ("f", "v2")),
                    badge="Header Pin",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="sn-networkpolicies",
        why_it_exists=(
            "By default in Kubernetes, ANY Pod in ANY namespace can freely open TCP connections to your database Pod in Production! "
            "`NetworkPolicy` turns flat open Pod networking into explicit firewall rules — and **80% of CKA failures here come from one subtle YAML indentation trap (`-` array vs object).**"
        ),
        mental_model="Zero NetworkPolicies = wide open. Once ANY NetworkPolicy selects a Pod for `Ingress` (or `Egress`), that Pod turns DENY-BY-DEFAULT in that direction — only traffic explicitly whitelisted passes. Remember: YAML `-` before an entry means **OR** (separate rule); NO `-` means **AND** (both must match!).",
        building_blocks=(
            BuildingBlock(
                term="`podSelector` + `policyTypes`",
                role="`podSelector` picks which Pods are protected (empty `{}` means ALL Pods in that namespace). `policyTypes: [Ingress, Egress]` activates firewalling in those directions.",
                example="Adding an `Ingress` policy does NOT restrict `Egress` unless `Egress` is also listed in `policyTypes`!",
            ),
            BuildingBlock(
                term="The AND vs OR Selector Trap (CRITICAL!)",
                role="Two items with separate dashes (`- podSelector` and `- namespaceSelector`) = **OR**. Both keys under ONE dash (`- namespaceSelector: ...` + indented `podSelector: ...`) = **AND** (Pods matching X INSIDE namespaces matching Y)!",
                example="Check your dashes carefully — wrong indentation accidentally opens the firewall to the entire namespace!",
            ),
            BuildingBlock(
                term="Always Whitelist DNS (UDP/TCP `53`) on `Egress`!",
                role="Once a Pod has ANY `Egress` NetworkPolicy, it can no longer resolve Service names via CoreDNS unless you add a `port: 53` egress rule!",
                example="Include `ports: [{ protocol: UDP, port: 53 }, { protocol: TCP, port: 53 }]` in strict Egress policies.",
            ),
        ),
        worked_example=WorkedExample(
            title="Default-Deny + Allowing ONLY `tier=web` Pods inside `frontend` namespace to reach `db:5432`",
            scenario="Protect Pod `db` (`app=db`) in namespace `prod`: only Pods labeled `tier=web` inside a namespace labeled `env=prod` may connect on TCP `5432`.",
            snippets=(
                WorkedSnippet(
                    label="AND rule (one `-` item!) + Egress DNS safeguard",
                    code=(
                        "apiVersion: networking.k8s.io/v1\n"
                        "kind: NetworkPolicy\n"
                        "metadata:\n"
                        "  name: db-allow-prod-web\n"
                        "  namespace: prod\n"
                        "spec:\n"
                        "  podSelector:\n"
                        "    matchLabels: { app: db }\n"
                        "  policyTypes: [\"Ingress\"]\n"
                        "  ingress:\n"
                        "  - from:\n"
                        "    - namespaceSelector:\n"
                        "        matchLabels: { env: prod }\n"
                        "      podSelector:\n"
                        "        matchLabels: { tier: web }\n"
                        "    ports:\n"
                        "    - protocol: TCP\n"
                        "      port: 5432"
                    ),
                    annotations=(
                        CodeAnnotation("Single `-` before `namespaceSelector:`", "Notice `podSelector:` has NO `-`! Both conditions are ANDed: source Pod must have `tier=web` AND live in a namespace labeled `env=prod`."),
                        CodeAnnotation("Two dashes = security bug here!", "Putting `- podSelector:` as a second dash would allow ANY Pod in `env=prod` OR ANY `tier=web` Pod in ANY namespace!"),
                        CodeAnnotation("`kubernetes.io/metadata.name`", "Remember Kubernetes automatically labels every namespace with `kubernetes.io/metadata.name: <ns-name>` — handy when namespaces lack custom labels!"),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="NetworkPolicy Firewall: Default-Deny + AND vs OR Selectors",
            nodes=(
                DiagramNode("web", "Caller Pod", "tier=web (ns env=prod)", 95, 70, "actor"),
                DiagramNode("oth", "Other Pod", "wrong ns / label", 95, 192, "actor"),
                DiagramNode("np", "NetworkPolicy", "podSelector: app=db", 360, 130, "gate"),
                DiagramNode("db", "Target: db Pod", "TCP 5432 only", 620, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("web", "np", "matches AND + 5432"),
                DiagramEdge("oth", "np", "dropped (timeout)"),
                DiagramEdge("np", "db", "allowed traffic"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Select Target Pods & Direction",
                    caption="`NetworkPolicy` lives in `prod`, selects `app=db`, and turns on `policyTypes: [Ingress]`. Now `db` rejects everyone else.",
                    active_nodes=("np", "db"),
                    active_edges=(),
                    badge="Deny-By-Default",
                ),
                DiagramStep(
                    title="Step 2 — Authorized Caller Passes AND Rule",
                    caption="Because `namespaceSelector` and `podSelector` share ONE `-` item, `tier=web` inside `env=prod` passes on TCP `5432`.",
                    active_nodes=("web", "np", "db"),
                    active_edges=(("web", "np"), ("np", "db")),
                    badge="Allowed",
                ),
                DiagramStep(
                    title="Step 3 — Unauthorized Caller Times Out",
                    caption="Unlisted Pods (or wrong port) get silently dropped (`connect: connection timed out`, not HTTP 403!).",
                    active_nodes=("oth", "np"),
                    active_edges=(("oth", "np"),),
                    broken_nodes=("oth",),
                    badge="Dropped",
                ),
                DiagramStep(
                    title="Step 4 — Remember Egress + DNS Port 53",
                    caption="If adding `policyTypes: [Egress]`, ALWAYS allow `UDP/TCP 53` to `kube-system` CoreDNS or outbound DNS names break.",
                    active_nodes=("np", "db"),
                    active_edges=(("np", "db"),),
                    badge="DNS Port 53!",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="sn-coredns-headless",
        why_it_exists=(
            "Pods rarely talk by raw IP; they call `http://orders-svc` or `http://db-0.db-hs.prod.svc.cluster.local`. "
            "`CoreDNS` inside `kube-system` resolves every Service name automatically, and `Headless Services` (`clusterIP: None`) "
            "return every backend Pod IP directly instead of a single load-balanced VIP."
        ),
        mental_model="Normal Service DNS -> returns ONE ClusterIP VIP (`10.96.4.12`). Headless Service (`clusterIP: None`) -> returns a LIST of real Pod A-records (`db-0.db-hs`, `db-1.db-hs`). Every Pod's `/etc/resolv.conf` uses CoreDNS + `ndots:5` search paths.",
        building_blocks=(
            BuildingBlock(
                term="FQDN Naming Convention",
                role="Short name (`orders-svc`) works inside the SAME namespace (`orders-svc.default.svc.cluster.local`). Across namespaces you MUST add `.<namespace>` (`orders-svc.payments` or full FQDN).",
                example="Same ns: `curl http://api`; Cross ns: `curl http://api.payments.svc.cluster.local`.",
            ),
            BuildingBlock(
                term="Headless Service (`clusterIP: None`)",
                role="No virtual IP (`ClusterIP` = `None`). DNS queries return ALL Ready Pod IPs, plus per-Pod records `<pod>.<svc>.<ns>.svc.cluster.local` for StatefulSets.",
                example="Check exact A records with `nslookup db-0.db-hs.prod.svc.cluster.local`.",
            ),
            BuildingBlock(
                term="CoreDNS Config (`Corefile` in `kube-system`)",
                role="Controls cluster domain (`cluster.local`), upstream DNS forwarding (`forward . /etc/resolv.conf`), caching, and custom rewrites.",
                example="Edit `k -n kube-system edit cm coredns`, then `k -n kube-system rollout restart deploy coredns`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Inspecting Pod `/etc/resolv.conf`, testing cross-namespace DNS, and querying Headless A-records",
            scenario="Verify why a Pod in `web` reaches `api.payments` and inspect a custom CoreDNS forward entry.",
            snippets=(
                WorkedSnippet(
                    label="CoreDNS checks + ephemeral DNS test commands",
                    code=(
                        "# 1. Inspect CoreDNS Corefile:\n"
                        "kubectl -n kube-system get cm coredns -o yaml\n\n"
                        "# 2. Confirm kube-dns Service matches CoreDNS Pod endpoints:\n"
                        "kubectl -n kube-system get svc,endpoints kube-dns\n\n"
                        "# 3. Test short vs cross-namespace vs Headless DNS from inside cluster:\n"
                        "kubectl run dns-tmp --rm -it --image=busybox:1.36 --restart=Never -- sh -c \\\n"
                        "  'cat /etc/resolv.conf && nslookup kubernetes.default.svc.cluster.local'"
                    ),
                    annotations=(
                        CodeAnnotation("kube-dns Service in kube-system", "Every Pod's `/etc/resolv.conf` points `nameserver` directly to `kube-dns` ClusterIP (`10.96.0.10`) — if `kube-dns` has empty endpoints, all cluster DNS dies."),
                        CodeAnnotation("ndots:5 behavior", "Names with fewer than 5 dots (even `google.com`!) try `google.com.<ns>.svc.cluster.local` first before forwarding upstream — adding a trailing dot (`google.com.`) skips search suffixes!"),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How Kubernetes Pod DNS & CoreDNS Resolution Work",
            nodes=(
                DiagramNode("pod", "App Pod", "/etc/resolv.conf", 95, 130, "actor"),
                DiagramNode("dns", "CoreDNS (10.96.0.10)", "kube-dns Service", 295, 130, "gate"),
                DiagramNode("vip", "Normal Service", "returns 1 ClusterIP", 590, 70, "cluster"),
                DiagramNode("hl", "Headless (None)", "returns Pod A records", 590, 192, "store"),
            ),
            edges=(
                DiagramEdge("pod", "dns", "UDP/TCP 53"),
                DiagramEdge("dns", "vip", "ClusterIP VIP"),
                DiagramEdge("dns", "hl", "Pod IPs list"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Pod Reads `/etc/resolv.conf`",
                    caption="Kubelet writes `nameserver 10.96.0.10` and `search <ns>.svc.cluster.local svc.cluster.local cluster.local` into every Pod.",
                    active_nodes=("pod",),
                    active_edges=(),
                    badge="Search List",
                ),
                DiagramStep(
                    title="Step 2 — CoreDNS Evaluates Query",
                    caption="Query travels over UDP/TCP port `53` to `kube-dns` Service -> `coredns` Pods in `kube-system`.",
                    active_nodes=("pod", "dns"),
                    active_edges=(("pod", "dns"),),
                    badge="Port 53",
                ),
                DiagramStep(
                    title="Step 3 — Normal vs Headless Answer",
                    caption="Normal Services return 1 VIP; Headless Services (`clusterIP: None`) return every Ready Pod IP and `<pod>.<svc>` A-records.",
                    active_nodes=("dns", "vip", "hl"),
                    active_edges=(("dns", "vip"), ("dns", "hl")),
                    badge="A Records",
                ),
                DiagramStep(
                    title="Step 4 — External Names Forward Upstream",
                    caption="Anything outside `cluster.local` hits the Corefile's `forward . /etc/resolv.conf` plugin (`nslookup` external domains).",
                    active_nodes=("dns",),
                    active_edges=(),
                    badge="Forward Plugin",
                ),
            ),
        ),
    ),
)
