"""Bespoke intuitive lessons and 4-step interactive SVG diagrams for Storage (5) & Troubleshooting (8)."""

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

LESSONS_STORAGE_TS: tuple[TopicLesson, ...] = (
    TopicLesson(
        topic_id="st-pv-pvc-binding",
        why_it_exists=(
            "Containers lose every file on their root disk the second they restart. To keep database files or uploads safe across Pod restarts "
            "and rescheduling, Kubernetes splits storage into two halves: `PersistentVolume` (the real storage disk provided by ops) and "
            "`PersistentVolumeClaim` (the ticket a Pod requests with size + access mode)."
        ),
        mental_model="PV = physical parking spot (`5Gi`, `ReadWriteOnce`), PVC = reservation ticket asking for `<= 5Gi` & matching `AccessMode` + `StorageClass`, Pod `volumeMounts` = parking your car into that bound ticket.",
        building_blocks=(
            BuildingBlock(
                term="Binding Rules (4 Fields Must Match!)",
                role="A PVC binds 1-to-1 to a `PersistentVolume` ONLY when: PV `capacity >= PVC request`, `accessModes` match, `storageClassName` matches exact string, and PV `status` is `Available`.",
                example="Note `storageClassName: \"\"` explicitly means static/no-class binding (omitting it falls back to cluster default StorageClass!).",
            ),
            BuildingBlock(
                term="AccessModes (`RWO` vs `RWX` vs `ROX` vs `RWOP`)",
                role="`ReadWriteOnce` (`RWO`): read-write by ONE node. `ReadWriteMany` (`RWX`): shared across many nodes. `ReadOnlyMany` (`ROX`). `ReadWriteOncePod` (`RWOP`): strictly ONE single Pod.",
                example="Note `RWO` is node-level, NOT Pod-level — two Pods on the SAME node can mount an `RWO` volume.",
            ),
            BuildingBlock(
                term="`persistentVolumeReclaimPolicy`: `Retain` vs `Delete`",
                role="When the PVC is deleted: `Retain` keeps disk data intact in `Released` state (needs admin cleanup of `spec.claimRef` before reuse); `Delete` wipes the underlying disk immediately.",
                example="Always set `Retain` for production databases.",
            ),
        ),
        worked_example=WorkedExample(
            title="Static PV + PVC matching + Pod mount without falling into the StorageClass mismatch trap",
            scenario="Create a `2Gi` `hostPath` PV with `storageClassName: manual`, claim `1Gi` with a PVC, and mount `/data` inside a Pod.",
            snippets=(
                WorkedSnippet(
                    label="PV + matching PVC + Pod volumeMount",
                    code=(
                        "apiVersion: v1\n"
                        "kind: PersistentVolume\n"
                        "metadata: { name: data-pv }\n"
                        "spec:\n"
                        "  capacity: { storage: 2Gi }\n"
                        "  accessModes: [\"ReadWriteOnce\"]\n"
                        "  persistentVolumeReclaimPolicy: Retain\n"
                        "  storageClassName: manual\n"
                        "  hostPath: { path: /mnt/data }\n"
                        "---\n"
                        "apiVersion: v1\n"
                        "kind: PersistentVolumeClaim\n"
                        "metadata: { name: data-pvc }\n"
                        "spec:\n"
                        "  accessModes: [\"ReadWriteOnce\"]\n"
                        "  storageClassName: manual\n"
                        "  resources:\n"
                        "    requests: { storage: 1Gi }\n"
                        "---\n"
                        "apiVersion: v1\n"
                        "kind: Pod\n"
                        "metadata: { name: app }\n"
                        "spec:\n"
                        "  volumes:\n"
                        "  - name: store\n"
                        "    persistentVolumeClaim: { claimName: data-pvc }\n"
                        "  containers:\n"
                        "  - name: busy\n"
                        "    image: busybox\n"
                        "    command: [\"sleep\", \"3600\"]\n"
                        "    volumeMounts:\n"
                        "    - { name: store, mountPath: /data }"
                    ),
                    annotations=(
                        CodeAnnotation("storageClassName: manual on BOTH", "If PV sets `manual` and PVC omits `storageClassName`, PVC uses default SC (e.g. `standard`) and stays `Pending` forever!"),
                        CodeAnnotation("PV 2Gi satisfies PVC 1Gi", "PV capacity only needs to be `>=` PVC request (smallest matching `Available` PV wins)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How Pod -> PVC -> PV Storage Binding Works",
            nodes=(
                DiagramNode("pod", "App Pod", "mountPath: /data", 95, 130, "actor"),
                DiagramNode("pvc", "PVC (Request)", "1Gi · RWO · manual", 280, 130, "gate"),
                DiagramNode("pv", "PV (Resource)", "2Gi · Available -> Bound", 465, 130, "store"),
                DiagramNode("disk", "Node / Backend Disk", "/mnt/data persists", 630, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("pod", "pvc", "claimName"),
                DiagramEdge("pvc", "pv", "1:1 Bound"),
                DiagramEdge("pv", "disk", "reclaimPolicy"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Admin Pre-Creates PV",
                    caption="PV declares `capacity: 2Gi`, `accessModes: [RWO]`, `storageClassName: manual`, and starts `Available`.",
                    active_nodes=("pv", "disk"),
                    active_edges=(("pv", "disk"),),
                    badge="Available",
                ),
                DiagramStep(
                    title="Step 2 — App Submits PVC Claim",
                    caption="Controller hunts for an `Available` PV matching `storageClassName`, `accessModes`, and `capacity >= request`.",
                    active_nodes=("pvc", "pv"),
                    active_edges=(("pvc", "pv"),),
                    badge="Bound 1:1",
                ),
                DiagramStep(
                    title="Step 3 — Pod Mounts PVC Ticket",
                    caption="Pod references `claimName: data-pvc` (never the PV directly!), so Pod YAML stays portable across environments.",
                    active_nodes=("pod", "pvc"),
                    active_edges=(("pod", "pvc"),),
                    badge="Mounted",
                ),
                DiagramStep(
                    title="Step 4 — Delete PVC -> Retain vs Delete",
                    caption="Deleting the PVC releases the PV: `Retain` preserves data in `Released` state (clear `spec.claimRef` to rebind); `Delete` removes disk.",
                    active_nodes=("pvc", "pv"),
                    active_edges=(),
                    broken_nodes=("pv",),
                    badge="Released / Retained",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="st-storageclass-dynamic",
        why_it_exists=(
            "Pre-creating manual `PersistentVolume` disks for hundreds of developers does not scale. "
            "A `StorageClass` lets Kubernetes provision brand-new disks on demand whenever a Pod submits a `PersistentVolumeClaim` — "
            "AND controls whether the disk is carved immediately or ONLY after the Pod picks a specific node (`WaitForFirstConsumer`)."
        ),
        mental_model="StorageClass = Vending Machine Blueprint (`provisioner` + parameters). `Immediate` prints the disk right away (risking wrong availability zone!); `WaitForFirstConsumer` waits until `kube-scheduler` picks a node for the Pod, THEN creates the disk on THAT exact zone/node!",
        building_blocks=(
            BuildingBlock(
                term="`provisioner` & `parameters`",
                role="Names the CSI driver creating volumes (`ebs.csi.aws.com`, `rancher.io/local-path`, `k8s.io/minikube-hostpath`) and disk tier (`type: gp3`).",
                example="Note `kubernetes.io/no-provisioner` is used ONLY for local static volumes (no dynamic provisioning).",
            ),
            BuildingBlock(
                term="`volumeBindingMode`: `Immediate` vs `WaitForFirstConsumer`",
                role="`Immediate` binds PVC at creation time; `WaitForFirstConsumer` leaves PVC `Pending` on purpose until a Pod uses it so scheduler topology (`nodeSelector`/AZ) decides disk placement!",
                example="Seeing PVC `Pending` with event `WaitForFirstConsumer` means you simply haven't created a Pod using it yet!",
            ),
            BuildingBlock(
                term="Default StorageClass Annotation",
                role="PVCs that omit `storageClassName` automatically use whichever SC carries `storageclass.kubernetes.io/is-default-class: \"true\"`.",
                example="Only ONE StorageClass should have this annotation set to `\"true\"`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Creating a `WaitForFirstConsumer` StorageClass with expansion enabled",
            scenario="Define StorageClass `fast-local` with `WaitForFirstConsumer`, `Retain` reclaimPolicy, and `allowVolumeExpansion: true`.",
            snippets=(
                WorkedSnippet(
                    label="StorageClass YAML + default annotation check",
                    code=(
                        "apiVersion: storage.k8s.io/v1\n"
                        "kind: StorageClass\n"
                        "metadata:\n"
                        "  name: fast-local\n"
                        "  annotations:\n"
                        "    storageclass.kubernetes.io/is-default-class: \"false\"\n"
                        "provisioner: rancher.io/local-path\n"
                        "reclaimPolicy: Retain\n"
                        "volumeBindingMode: WaitForFirstConsumer\n"
                        "allowVolumeExpansion: true\n\n"
                        "# Inspect live StorageClasses & default marked with `(default)`:\n"
                        "kubectl get storageclass"
                    ),
                    annotations=(
                        CodeAnnotation("volumeBindingMode: WaitForFirstConsumer", "Prevents PVCs from being bound in AZ-1 while the Pod's `nodeAffinity` pins it to AZ-2!"),
                        CodeAnnotation("allowVolumeExpansion: true", "Mandatory prerequisite if you ever want to resize PVCs created from this StorageClass later."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Dynamic CSI Provisioning: Immediate vs WaitForFirstConsumer",
            nodes=(
                DiagramNode("pvc", "PVC Submitted", "storageClass: fast", 90, 130, "actor"),
                DiagramNode("sc", "StorageClass", "WaitForFirstConsumer", 280, 130, "gate"),
                DiagramNode("sch", "Scheduler + Pod", "picks node01 (zone-a)", 465, 130, "box"),
                DiagramNode("pv", "CSI Creates PV", "auto-bound on node01", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("pvc", "sc", "matches SC"),
                DiagramEdge("sc", "sch", "waits for Pod!"),
                DiagramEdge("sch", "pv", "CSI creates PV"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — User Applies PVC Naming `StorageClass`",
                    caption="Instead of finding an existing PV, the PVC asks StorageClass `fast-local` to carve a new disk.",
                    active_nodes=("pvc", "sc"),
                    active_edges=(("pvc", "sc"),),
                    badge="Dynamic Request",
                ),
                DiagramStep(
                    title="Step 2 — `WaitForFirstConsumer` Pauses Binding",
                    caption="PVC intentionally stays `Pending` (`waiting for first consumer to be created`) — this is normal, NOT an error!",
                    active_nodes=("sc",),
                    active_edges=(),
                    badge="Awaiting Pod",
                ),
                DiagramStep(
                    title="Step 3 — Pod Schedules to Best Node First",
                    caption="`kube-scheduler` respects taints, affinity, and CPU room to pick `node01` before any disk is pinned.",
                    active_nodes=("sc", "sch"),
                    active_edges=(("sc", "sch"),),
                    badge="Topology Known",
                ),
                DiagramStep(
                    title="Step 4 — CSI Provisions & Binds PV on Same Node",
                    caption="CSI dynamically creates the PV in `node01`'s zone/host, binds the PVC, and the Pod starts cleanly.",
                    active_nodes=("sch", "pv"),
                    active_edges=(("sch", "pv"),),
                    badge="Bound & Running",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="st-pvc-volume-expansion",
        why_it_exists=(
            "Databases inevitably fill up their initial `1Gi` volume. Deleting the PVC would wipe data; instead, Kubernetes lets you expand "
            "a live PVC online in-place — provided its `StorageClass` opts into `allowVolumeExpansion: true`."
        ),
        mental_model="Volume expansion has 2 rules: 1) `StorageClass.allowVolumeExpansion: true` is REQUIRED, 2) Volumes ONLY grow (shrinking is blocked by API server). Editing `.spec.resources.requests.storage` triggers CSI block resize -> Pod restart/mount triggers filesystem resize (`FileSystemResizePending`).",
        building_blocks=(
            BuildingBlock(
                term="`allowVolumeExpansion: true` on `StorageClass`",
                role="Without this boolean on the PVC's `StorageClass`, `kubectl patch pvc` rejects any size increase immediately.",
                example="Always verify `k get sc <name> -o yaml | grep allowVolumeExpansion` first!",
            ),
            BuildingBlock(
                term="Online Increase Only (`patch pvc`)",
                role="Patch `.spec.resources.requests.storage` upward (e.g. `1Gi -> 2Gi`). Decreasing capacity returns `Forbidden: field can not be less than previous value`.",
                example="`k patch pvc data -p '{\"spec\":{\"resources\":{\"requests\":{\"storage\":\"2Gi\"}}}}'`.",
            ),
            BuildingBlock(
                term="`FileSystemResizePending` vs `Resizing`",
                role="Some CSI drivers expand the block device live, then wait for the Pod using that PVC to restart (`delete pod` / rollout) so `kubelet` expands the ext4/xfs filesystem on mount.",
                example="Remember ephemeral alternatives (`emptyDir.sizeLimit`, generic ephemeral volumes) reset on Pod delete!",
            ),
        ),
        worked_example=WorkedExample(
            title="Enabling expansion on a StorageClass and growing a bound PVC safely",
            scenario="Resize `db-pvc` from `1Gi` to `2Gi` and inspect `.status.capacity` vs `.status.conditions`.",
            snippets=(
                WorkedSnippet(
                    label="1) Allow expansion on SC -> 2) Patch PVC -> 3) Verify status.capacity",
                    code=(
                        "# 1. Ensure StorageClass permits expansion:\n"
                        "kubectl patch storageclass standard -p '{\"allowVolumeExpansion\":true}'\n\n"
                        "# 2. Expand the Bound PVC upward:\n"
                        "kubectl patch pvc db-pvc -p '{\"spec\":{\"resources\":{\"requests\":{\"storage\":\"2Gi\"}}}}'\n\n"
                        "# 3. Watch condition (Resizing / FileSystemResizePending -> cleared) & actual capacity:\n"
                        "kubectl get pvc db-pvc -o jsonpath='req={.spec.resources.requests.storage} cap={.status.capacity.storage}{\"\\n\"}'"
                    ),
                    annotations=(
                        CodeAnnotation("status.conditions: FileSystemResizePending", "Block storage grew to `2Gi`, and Linux filesystem expansion completes as soon as a Pod mounts/restarts with the PVC."),
                        CodeAnnotation("Cannot shrink PVCs", "Kubernetes strictly rejects shrinking an already-allocated PVC to prevent filesystem corruption."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="PVC Live Volume Expansion Lifecycle",
            nodes=(
                DiagramNode("sc", "StorageClass", "allowVolumeExpansion: true", 95, 130, "gate"),
                DiagramNode("pvc", "Patch PVC Spec", "1Gi -> 2Gi (up only)", 275, 130, "box"),
                DiagramNode("csi", "1. CSI Block Resize", "grows disk to 2Gi", 455, 130, "store"),
                DiagramNode("fs", "2. FS Resize (kubelet)", "status.capacity = 2Gi", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("sc", "pvc", "permits resize"),
                DiagramEdge("pvc", "csi", "ControllerExpand"),
                DiagramEdge("csi", "fs", "NodeExpand / remount"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Check StorageClass Gate",
                    caption="Verify `allowVolumeExpansion: true` on the PVC's StorageClass (`patch sc` if `false` or omitted).",
                    active_nodes=("sc",),
                    active_edges=(),
                    badge="Prerequisite",
                ),
                DiagramStep(
                    title="Step 2 — Patch PVC Request Upward",
                    caption="Increase `.spec.resources.requests.storage`. Shrinking fails validation immediately.",
                    active_nodes=("sc", "pvc"),
                    active_edges=(("sc", "pvc"),),
                    badge="Grow Only",
                ),
                DiagramStep(
                    title="Step 3 — CSI Expands Underlying Volume",
                    caption="Storage backend expands the raw volume (`status.conditions` shows `Resizing`).",
                    active_nodes=("pvc", "csi"),
                    active_edges=(("pvc", "csi"),),
                    badge="Block Grow",
                ),
                DiagramStep(
                    title="Step 4 — Filesystem Expands (`status.capacity`)",
                    caption="If `FileSystemResizePending` appears, restarting the consuming Pod triggers `kubelet` to run `resize2fs`/`xfs_growfs`.",
                    active_nodes=("csi", "fs"),
                    active_edges=(("csi", "fs"),),
                    badge="2Gi Ready",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="st-configmap-secret-vols",
        why_it_exists=(
            "Hardcoding URLs or passwords inside container images forces you to rebuild images for every environment and leaks secrets into Git. "
            "`ConfigMap` and `Secret` decouple configuration from code, and can be injected as environment variables (`envFrom`) or live-updating files (`volumes` + `subPath` / `defaultMode`)."
        ),
        mental_model="ConfigMap = non-sensitive app settings; Secret = base64-encoded credentials (`stringData` writes plaintext cleanly in YAML!). Env vars (`envFrom`) lock values at Pod start and NEVER hot-reload; Volume mounts auto-update ~60s UNLESS you used `subPath:`!",
        building_blocks=(
            BuildingBlock(
                term="Env Vars vs Volume Mounts",
                role="`envFrom` injects every key as `$KEY` environment variables (never updates while Pod runs). Mounting as a `volume` creates one file per key (updates automatically within kubelet sync!).",
                example="`k create configmap app-cfg --from-literal=MODE=prod`.",
            ),
            BuildingBlock(
                term="The `subPath` Mount Behavior (CRITICAL!)",
                role="Mounting a ConfigMap/Secret volume directly onto `/etc/nginx/conf.d` HIDES all other files in `/etc/nginx/conf.d`! Adding `subPath: nginx.conf` mounts ONLY that single file without wiping siblings — **at the cost of disabling auto-reload updates!**",
                example="Check `readOnly: true` and `subPath:` whenever mounting ONE config file into an existing directory.",
            ),
            BuildingBlock(
                term="Secret File Permissions (`defaultMode`) & `optional`",
                role="Default file permission inside a mounted Secret is `0644` (`decimal 420`). Tools like `ssh`/`tls` require strict `0400` (`defaultMode: 0400` in octal or `256` decimal)!",
                example="Always write leading zero in YAML (`defaultMode: 0400`), otherwise `400` is interpreted as decimal `0620`!",
            ),
        ),
        worked_example=WorkedExample(
            title="Mounting a single `subPath` ConfigMap file + strict `0400` Secret file safely",
            scenario="Inject key `PORT` via `env`, mount ONLY `app.conf` into `/etc/app/app.conf` without hiding `/etc/app/`, and mount TLS key with `0400` permissions.",
            snippets=(
                WorkedSnippet(
                    label="Pod YAML demonstrating env, subPath & octal defaultMode",
                    code=(
                        "apiVersion: v1\n"
                        "kind: Pod\n"
                        "metadata: { name: cfg-demo }\n"
                        "spec:\n"
                        "  volumes:\n"
                        "  - name: cfg-vol\n"
                        "    configMap: { name: app-cfg }\n"
                        "  - name: sec-vol\n"
                        "    secret:\n"
                        "      secretName: app-sec\n"
                        "      defaultMode: 0400\n"
                        "  containers:\n"
                        "  - name: app\n"
                        "    image: nginx:alpine\n"
                        "    env:\n"
                        "    - name: PORT\n"
                        "      valueFrom:\n"
                        "        configMapKeyRef: { name: app-cfg, key: PORT }\n"
                        "    volumeMounts:\n"
                        "    - name: cfg-vol\n"
                        "      mountPath: /etc/app/app.conf\n"
                        "      subPath: app.conf\n"
                        "    - name: sec-vol\n"
                        "      mountPath: /etc/secrets\n"
                        "      readOnly: true"
                    ),
                    annotations=(
                        CodeAnnotation("defaultMode: 0400", "YAML parses `0400` (with leading `0`) as octal `0400` (`r--------`). Writing `400` without leading `0` gives wrong permissions!"),
                        CodeAnnotation("subPath: app.conf", "Preserves any pre-existing files inside container's `/etc/app/`, though Kubernetes won't hot-reload `app.conf` until Pod restart."),
                        CodeAnnotation("Secret stringData vs data", "Author Secrets easily using `stringData:` (plain UTF-8 text — Kubernetes base64-encodes it automatically on store)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="How ConfigMaps & Secrets Reach Containers",
            nodes=(
                DiagramNode("cm", "ConfigMap / Secret", "key-value data", 95, 130, "store"),
                DiagramNode("env", "1. env / envFrom", "frozen at start", 345, 55, "box"),
                DiagramNode("vol", "2. Volume Mount", "auto-updates (~60s)", 345, 130, "box"),
                DiagramNode("sub", "3. Volume + subPath", "preserves dir, no sync", 345, 205, "gate"),
                DiagramNode("con", "Running Container", "reads $VAR or files", 620, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("cm", "env", "startup only"),
                DiagramEdge("cm", "vol", "symlink dir"),
                DiagramEdge("cm", "sub", "single file"),
                DiagramEdge("env", "con", ""),
                DiagramEdge("vol", "con", "hot reload"),
                DiagramEdge("sub", "con", "0400 perms"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Store Data Decoupled from Image",
                    caption="`ConfigMap` holds plaintext settings; `Secret` base64-encodes credentials (`stringData` converts plaintext cleanly).",
                    active_nodes=("cm",),
                    active_edges=(),
                    badge="Decoupled",
                ),
                DiagramStep(
                    title="Step 2 — Env Vars (`env` / `envFrom`)",
                    caption="Fastest injection for flags (`$PORT`), but frozen once the container starts — changing the ConfigMap requires a Pod restart.",
                    active_nodes=("cm", "env", "con"),
                    active_edges=(("cm", "env"), ("env", "con")),
                    badge="Static Env",
                ),
                DiagramStep(
                    title="Step 3 — Directory Volume Mount (Hot Reload)",
                    caption="Mounting a whole volume onto `/etc/cfg` hides existing files there, AND lets `kubelet` refresh files via atomic symlinks.",
                    active_nodes=("cm", "vol", "con"),
                    active_edges=(("cm", "vol"), ("vol", "con")),
                    badge="Live Sync",
                ),
                DiagramStep(
                    title="Step 4 — `subPath` & `defaultMode: 0400`",
                    caption="`subPath` injects ONE file alongside existing files (disabling live sync); `defaultMode: 0400` locks Secret file permissions.",
                    active_nodes=("cm", "sub", "con"),
                    active_edges=(("cm", "sub"), ("sub", "con")),
                    badge="Single File / Mode",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="st-csi-snapshots-modes",
        why_it_exists=(
            "Volume expansion lets disks grow, but what about cloning a database before a risky migration or guaranteeing strictly ONE Pod at a time writes to a disk? "
            "CSI `VolumeSnapshot` captures instant point-in-time volume backups you can restore into new PVCs (`dataSource`), while `ReadWriteOncePod` prevents two Pods on the SAME node from ever mounting the same volume."
        ),
        mental_model="VolumeSnapshot = camera photo of a live PVC (`VolumeSnapshotClass` -> `VolumeSnapshot`). Restoring = create a BRAND-NEW PVC setting `spec.dataSource` to that snapshot! `RWOP` = strict single-Pod lock (even stricter than `RWO`).",
        building_blocks=(
            BuildingBlock(
                term="`VolumeSnapshotClass` -> `VolumeSnapshot`",
                role="Just like StorageClass -> PVC, a `VolumeSnapshot` names `volumeSnapshotClassName` + `source.persistentVolumeClaimName` and binds via CSI snapshotter.",
                example="Check `.status.readyToUse: true` before restoring from it.",
            ),
            BuildingBlock(
                term="Restoring Snapshot into a New PVC (`dataSource`)",
                role="Create a fresh PVC with `spec.dataSource: { apiGroup: snapshot.storage.k8s.io, kind: VolumeSnapshot, name: <snap> }` and size `>=` snapshot `restoreSize`.",
                example="You never restore a snapshot 'in place' over an active bound PVC — always restore into a new PVC!",
            ),
            BuildingBlock(
                term="`ReadWriteOncePod` (`RWOP`) AccessMode",
                role="`RWO` still allows 2 Pods on the SAME worker node to mount simultaneously! `RWOP` guarantees strictly 1 Pod across the ENTIRE cluster holds read-write access.",
                example="Ideal for single-writer databases that corrupt data if two Pods mount concurrently.",
            ),
            BuildingBlock(
                term="Generic Ephemeral Volumes (`ephemeral:`)",
                role="Embeds a full `volumeClaimTemplate` directly inside Pod `volumes[]` using any `StorageClass`, and automatically deletes the temporary PVC when the Pod terminates.",
                example="Great for scratch SSDs bigger than node root disk / `emptyDir`.",
            ),
        ),
        worked_example=WorkedExample(
            title="Taking a `VolumeSnapshot` and cloning it into a brand-new `RWOP` PVC",
            scenario="Snapshot `db-pvc`, wait for `readyToUse: true`, and restore into `db-clone-pvc` with `ReadWriteOncePod`.",
            snippets=(
                WorkedSnippet(
                    label="VolumeSnapshot YAML -> Restore PVC from dataSource",
                    code=(
                        "apiVersion: snapshot.storage.k8s.io/v1\n"
                        "kind: VolumeSnapshot\n"
                        "metadata: { name: db-snap }\n"
                        "spec:\n"
                        "  volumeSnapshotClassName: csi-snapclass\n"
                        "  source:\n"
                        "    persistentVolumeClaimName: db-pvc\n"
                        "---\n"
                        "apiVersion: v1\n"
                        "kind: PersistentVolumeClaim\n"
                        "metadata: { name: db-clone-pvc }\n"
                        "spec:\n"
                        "  accessModes: [\"ReadWriteOncePod\"]\n"
                        "  storageClassName: csi-sc\n"
                        "  resources:\n"
                        "    requests: { storage: 2Gi }\n"
                        "  dataSource:\n"
                        "    name: db-snap\n"
                        "    kind: VolumeSnapshot\n"
                        "    apiGroup: snapshot.storage.k8s.io"
                    ),
                    annotations=(
                        CodeAnnotation("dataSource.apiGroup: snapshot.storage.k8s.io", "CRITICAL: omitting `apiGroup` or spelling `VolumeSnapshot` wrong causes apiserver to ignore the snapshot and carve an empty disk!"),
                        CodeAnnotation("ReadWriteOncePod", "Enforces 1-Pod exclusivity cluster-wide; a 2nd Pod requesting `db-clone-pvc` waits `Pending` safely."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="CSI VolumeSnapshot Capture & Restore Clone Pipeline",
            nodes=(
                DiagramNode("src", "Source PVC", "db-pvc (live data)", 95, 130, "store"),
                DiagramNode("snap", "VolumeSnapshot", "snapshot.storage.k8s.io", 280, 130, "gate"),
                DiagramNode("dst", "New Clone PVC", "dataSource -> db-snap", 460, 130, "box"),
                DiagramNode("pod", "Single Pod (RWOP)", "exclusive mount", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("src", "snap", "CSI snap"),
                DiagramEdge("snap", "dst", "dataSource"),
                DiagramEdge("dst", "pod", "1-Pod lock"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Snapshot Source PVC",
                    caption="`VolumeSnapshot` asks `volumeSnapshotClassName`'s CSI driver to capture a point-in-time snapshot of `db-pvc`.",
                    active_nodes=("src", "snap"),
                    active_edges=(("src", "snap"),),
                    badge="Snapshot",
                ),
                DiagramStep(
                    title="Step 2 — Wait for `readyToUse: true`",
                    caption="CSI writes `VolumeSnapshotContent` and sets `status.readyToUse: true` + `restoreSize`.",
                    active_nodes=("snap",),
                    active_edges=(),
                    badge="Ready",
                ),
                DiagramStep(
                    title="Step 3 — Restore Into a New PVC (`dataSource`)",
                    caption="Create a NEW PVC setting `dataSource` (`kind: VolumeSnapshot`, `apiGroup: snapshot.storage.k8s.io`) and matching `StorageClass`.",
                    active_nodes=("snap", "dst"),
                    active_edges=(("snap", "dst"),),
                    badge="Hydrate Clone",
                ),
                DiagramStep(
                    title="Step 4 — Mount Exclusively with `RWOP`",
                    caption="`ReadWriteOncePod` ensures strictly ONE Pod mounts `db-clone-pvc`, protecting restored database integrity.",
                    active_nodes=("dst", "pod"),
                    active_edges=(("dst", "pod"),),
                    badge="Exclusive Lock",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ts-controlplane-failures",
        why_it_exists=(
            "Troubleshooting carries **30% of your entire CKA exam score** — the largest single domain. "
            "When `kube-apiserver`, `kube-scheduler`, or `kube-controller-manager` breaks, `kubectl` either refuses connections (`connection refused :6443`) "
            "or accepts Pods that sit `Pending` forever. Knowing how to walk straight onto the control plane and read static Pod manifests + `crictl` logs wins points fast."
        ),
        mental_model="All 4 control-plane brains run as **Static Pods** managed directly by `kubelet` reading `/etc/kubernetes/manifests/*.yaml` — NEVER managed by `kubectl`! If apiserver is dead, `kubectl` is dead too: SSH to `controlplane` and use `crictl ps -a` + `crictl logs`!",
        building_blocks=(
            BuildingBlock(
                term="Where Static Pods Live (`/etc/kubernetes/manifests/`)",
                role="`kubelet` polls this folder constantly (`staticPodPath` in `/var/lib/kubelet/config.yaml`). Editing a file here restarts that component in seconds!",
                example="Check `ls -la /etc/kubernetes/manifests/` — watch out for broken filenames or backup `.bak.yaml` files accidentally left inside!",
            ),
            BuildingBlock(
                term="Symptom Map by Broken Component",
                role="`apiserver` down -> `kubectl` gets `connection refused` on `:6443`. `scheduler` down -> new Pods stay `Pending` with zero `FailedScheduling` events! `controller-manager` down -> Deployment replica changes create zero Pods!",
                example="Match the symptom immediately to the exact manifest instead of guessing randomly.",
            ),
            BuildingBlock(
                term="`crictl` + `/var/log/pods/` When API Server Is Dead",
                role="When `:6443` refuses connections, `kubectl logs` CANNOT work! Run `sudo crictl ps -a` and `sudo crictl logs <container-id>` (or read `/var/log/pods/kube-system_kube-apiserver*`).",
                example="Always check BOTH `sudo journalctl -u kubelet -n 50` (YAML syntax error) and `crictl logs` (runtime flag/cert typo).",
            ),
        ),
        worked_example=WorkedExample(
            title="Recovering a crashed `kube-apiserver` when `kubectl` itself prints `connection refused`",
            scenario="`kubectl get nodes` fails with `The connection to the server <ip>:6443 was refused`. Walk through the exact 3-step recovery on `controlplane`.",
            snippets=(
                WorkedSnippet(
                    label="SSH to controlplane -> crictl/logs -> repair static Pod manifest",
                    code=(
                        "# 1. See exited control-plane containers even with apiserver down:\n"
                        "sudo crictl ps -a | grep -E 'apiserver|etcd|scheduler|controller'\n\n"
                        "# 2. Read the exact crash reason from latest exited container or /var/log/pods:\n"
                        "sudo crictl logs $(sudo crictl ps -a --name kube-apiserver -q | head -n1)\n"
                        "# (Or if container never even started, YAML syntax broke kubelet:)\n"
                        "sudo journalctl -u kubelet -n 40 --no-pager\n\n"
                        "# 3. Fix typo (wrong flag, wrong etcd port 2379 vs 2380, or bad cert path):\n"
                        "sudo vim /etc/kubernetes/manifests/kube-apiserver.yaml\n"
                        "# Wait ~15s and confirm apiserver comes back:\n"
                        "sudo crictl ps | grep kube-apiserver"
                    ),
                    annotations=(
                        CodeAnnotation("YAML syntax error vs flag typo", "If `crictl ps -a` shows NO recent `kube-apiserver` attempt at all, the YAML file is malformed — `journalctl -u kubelet` shows the exact line error!"),
                        CodeAnnotation("Wait 10–20s after saving manifest", "Avoid rebooting the node; `kubelet` detects the file write automatically and recreates the mirror Pod."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Control Plane Failure Triage (When kubectl Works vs Dies)",
            nodes=(
                DiagramNode("sym", "Symptom", "Refused :6443 / Pending", 90, 130, "actor"),
                DiagramNode("kub", "kubelet (Node OS)", "watches manifests/", 275, 130, "gate"),
                DiagramNode("api", "apiserver / etcd", "crictl logs / certs", 475, 70, "cluster"),
                DiagramNode("ctl", "scheduler / CM", "Static Pod flags", 475, 192, "box"),
                DiagramNode("fix", "Repair YAML", "/etc/kubernetes/manifests/", 635, 130, "store"),
            ),
            edges=(
                DiagramEdge("sym", "kub", "SSH controlplane"),
                DiagramEdge("kub", "api", "crictl logs"),
                DiagramEdge("kub", "ctl", "k logs -n kube-system"),
                DiagramEdge("api", "fix", "edit & auto-restart"),
                DiagramEdge("ctl", "fix", "edit & auto-restart"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Read Symptom Before Touching Files",
                    caption="Connection refused `:6443` = `kube-apiserver` or `etcd`. New Pods stuck `Pending` silently = `kube-scheduler`. Deployments ignoring `replicas` = `controller-manager`.",
                    active_nodes=("sym",),
                    active_edges=(),
                    badge="Triage",
                ),
                DiagramStep(
                    title="Step 2 — If API Server Dead, Bypass `kubectl`",
                    caption="SSH to `controlplane`. Run `sudo crictl ps -a` + `sudo crictl logs` (or `journalctl -u kubelet` if container never launched).",
                    active_nodes=("sym", "kub", "api"),
                    active_edges=(("sym", "kub"), ("kub", "api")),
                    broken_nodes=("api",),
                    badge="crictl Rescue",
                ),
                DiagramStep(
                    title="Step 3 — If API Server Up, Inspect `kube-system`",
                    caption="When `scheduler` or `controller-manager` loops, `kubectl -n kube-system describe pod ...` + `logs` pinpoints bad flags or typos.",
                    active_nodes=("kub", "ctl"),
                    active_edges=(("kub", "ctl"),),
                    badge="Static Pod Logs",
                ),
                DiagramStep(
                    title="Step 4 — Edit Manifest & Let Kubelet Reload",
                    caption="Fix `/etc/kubernetes/manifests/<component>.yaml` (keep backups OUTSIDE `/etc/kubernetes/manifests/`!) and verify recovery.",
                    active_nodes=("api", "ctl", "fix"),
                    active_edges=(("api", "fix"), ("ctl", "fix")),
                    badge="Auto-Restart",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ts-pod-crash-image",
        why_it_exists=(
            "Whenever an app won't start, Kubernetes summarizes it in one short status word: `Pending`, `ImagePullBackOff`, `CrashLoopBackOff`, or `OOMKilled`. "
            "Knowing WHICH exact command inspects EACH state turns 10-minute guesswork into a 30-second mechanical diagnosis."
        ),
        mental_model="Pod Life Sequence: `Pending` (Scheduler can't place it -> check `describe pod` Events) -> `ImagePullBackOff` (Container runtime can't download image -> check `describe` Events for tag/secret) -> `CrashLoopBackOff` / `OOMKilled` (Container started, then died! -> check `k logs --previous` + `Exit Code`).",
        building_blocks=(
            BuildingBlock(
                term="`Pending` (`FailedScheduling`)",
                role="Container hasn't even been assigned a node yet (`NODE: <none>`). Almost always CPU/RAM requests too huge, missing PVC, or node Taints/Selector mismatch.",
                example="Command: `k describe pod <name>` -> scroll straight down to **Events:**!",
            ),
            BuildingBlock(
                term="`ImagePullBackOff` / `ErrImagePull`",
                role="Scheduled onto a node, but `containerd` couldn't pull the image (`404` wrong tag/repo, or missing `imagePullSecrets`).",
                example="Command: `k describe pod <name>` -> look for exact `Failed to pull image \"...\"` line.",
            ),
            BuildingBlock(
                term="`CrashLoopBackOff` (`Exit Code` `1` vs `137`)",
                role="Container started and exited! `Exit Code 1/2/127` = app config error, missing command/binary, or bad args. **`Exit Code 137`** = killed by SIGKILL (`OOMKilled` RAM limit too low!).",
                example="Command: `k logs <pod> --previous` shows what crashed BEFORE backoff waited!",
            ),
        ),
        worked_example=WorkedExample(
            title="The 3-command mechanical triage loop for any broken Pod",
            scenario="You walk into an unfamiliar namespace where 3 Pods show `Pending`, `ImagePullBackOff`, and `CrashLoopBackOff`.",
            snippets=(
                WorkedSnippet(
                    label="get pods -> describe Events -> logs --previous",
                    code=(
                        "# 1. Spot Status, Restarts, and whether NODE is <none>:\n"
                        "kubectl get pods -o wide\n\n"
                        "# 2. For Pending / ImagePullBackOff / CreateContainerConfigError:\n"
                        "kubectl describe pod <pod> | tail -n 25\n\n"
                        "# 3. For CrashLoopBackOff (read BEFORE it died + exact Reason/Exit Code):\n"
                        "kubectl logs <pod> --previous\n"
                        "kubectl get pod <pod> -o jsonpath='{.status.containerStatuses[0].lastState.terminated}'\n\n"
                        "# Quick fix examples once root cause is clear:\n"
                        "kubectl set image deploy/<name> <container>=nginx:1.27-alpine\n"
                        "kubectl set resources deploy/<name> --limits=memory=256Mi --requests=memory=128Mi"
                    ),
                    annotations=(
                        CodeAnnotation("Always check `describe` Events FIRST for Pending", "`kubectl logs` returns empty if a container never started (`Pending` or `ImagePullBackOff`)!"),
                        CodeAnnotation("`--previous` (`-p`)", "During `CrashLoopBackOff` waiting state, plain `kubectl logs` can fail or miss the crash output — `-p` reads the previous crashed container instance."),
                        CodeAnnotation("Reason: OOMKilled + Exit Code 137", "Bump `resources.limits.memory` (note you cannot edit resources on a running Pod in place — update its Deployment or replace the Pod)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Pod Startup Pipeline & Exact Command Per Failure Stage",
            nodes=(
                DiagramNode("sch", "1. Scheduler", "Pending -> describe", 95, 130, "gate"),
                DiagramNode("img", "2. Image Pull", "ImagePull -> describe", 275, 130, "box"),
                DiagramNode("run", "3. Process Start", "CrashLoop -> logs -p", 455, 130, "box"),
                DiagramNode("ok", "4. Running (1/1)", "Healthy container", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("sch", "img", "node picked"),
                DiagramEdge("img", "run", "image pulled"),
                DiagramEdge("run", "ok", "stays alive"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Stuck `Pending` -> Check `describe pod`",
                    caption="Pod has `<none>` node (`FailedScheduling`). Read `Events:` for insufficient CPU/RAM, Taints, Affinity, or unbound PVC.",
                    active_nodes=("sch",),
                    active_edges=(),
                    broken_nodes=("sch",),
                    badge="Stage 1: Schedule",
                ),
                DiagramStep(
                    title="Step 2 — `ImagePullBackOff` -> Check Tag / PullSecret",
                    caption="Node assigned, pull failed. `describe pod` reveals exact image typo (`ngnix:latest`) or private registry auth error.",
                    active_nodes=("sch", "img"),
                    active_edges=(("sch", "img"),),
                    broken_nodes=("img",),
                    badge="Stage 2: Pull",
                ),
                DiagramStep(
                    title="Step 3 — `CrashLoopBackOff` / `OOMKilled` -> `logs -p`",
                    caption="Container ran and died! Check `kubectl logs <pod> --previous` and `lastState.terminated.reason` (`Error` vs `OOMKilled` 137).",
                    active_nodes=("img", "run"),
                    active_edges=(("img", "run"),),
                    broken_nodes=("run",),
                    badge="Stage 3: Exec",
                ),
                DiagramStep(
                    title="Step 4 — Container Stays Up (`Running`)",
                    caption="Fixing image tag, command typo, or memory limit moves the Pod cleanly through all 3 gates into `Running`.",
                    active_nodes=("run", "ok"),
                    active_edges=(("run", "ok"),),
                    badge="Healthy",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ts-probes-config-init",
        why_it_exists=(
            "A Pod saying `Running` does NOT mean it is healthy (`0/1 Ready`!) — and sometimes a Pod restarts every 30 seconds even though its app wasn't broken, "
            "just slow to boot (`livenessProbe` killing it too early!). Understanding Readiness vs Liveness vs Startup probes plus `initContainers` lets you keep Pods alive AND serving traffic cleanly."
        ),
        mental_model="InitContainers = setup checklist BEFORE main app starts. StartupProbe = patience shield while slow apps boot (disables Liveness/Readiness until first success!). ReadinessProbe = gatekeeper adding/removing Pod from `Service` Endpoints (`0/1 Ready`, no restart). LivenessProbe = defibrillator that RESTARTS deadlocked containers.",
        building_blocks=(
            BuildingBlock(
                term="`readinessProbe` (Traffic Gate, NO Restart)",
                role="Failing it drops the Pod IP from `Service` Endpoints (`READY 0/1`) without restarting the container (`RESTARTS: 0`).",
                example="Check probe path/port typo when a Pod stays `Running 0/1` with 0 restarts!",
            ),
            BuildingBlock(
                term="`livenessProbe` (Health Restart Trigger)",
                role="If it fails `failureThreshold` times, `kubelet` **kills and restarts** the container (`RESTARTS` climbs!). Watch for tight `initialDelaySeconds` killing slow apps mid-boot.",
                example="`describe pod` shows `Liveness probe failed: HTTP probe failed with statuscode: 404`.",
            ),
            BuildingBlock(
                term="`startupProbe` + `initContainers`",
                role="`startupProbe` pauses liveness/readiness until app answers once (`failureThreshold * periodSeconds` budget). `initContainers` block ALL main containers in `Init:0/1` until they exit `0`.",
                example="Pod stuck in `Init:CrashLoopBackOff` -> pass `-c <init-container-name>` to `kubectl logs`!",
            ),
        ),
        worked_example=WorkedExample(
            title="Diagnosing `Running 0/1` vs `Init:Error` vs premature Liveness restarts",
            scenario="Read probe failures directly in `kubectl describe` and configure a safe probe trio (`startup` + `readiness` + `liveness`).",
            snippets=(
                WorkedSnippet(
                    label="Inspecting probe & init failures + clean probe spec",
                    code=(
                        "# Read Init Container logs (must pass -c <initName>!):\n"
                        "kubectl logs <pod> -c <init-container-name>\n\n"
                        "# Spot failed Readiness / Liveness probes in Events:\n"
                        "kubectl describe pod <pod> | grep -i -A 5 'Warning\\|Unhealthy\\|Readiness\\|Liveness'\n\n"
                        "# Healthy multi-probe container pattern:\n"
                        "startupProbe:\n"
                        "  httpGet: { path: /healthz, port: 8080 }\n"
                        "  failureThreshold: 30\n"
                        "  periodSeconds: 5\n"
                        "readinessProbe:\n"
                        "  httpGet: { path: /ready, port: 8080 }\n"
                        "  periodSeconds: 5\n"
                        "livenessProbe:\n"
                        "  httpGet: { path: /healthz, port: 8080 }\n"
                        "  periodSeconds: 10"
                    ),
                    annotations=(
                        CodeAnnotation("startupProbe protects slow boots", "`30 * 5s = 150s` grace window — Liveness cannot restart the container prematurely until `startupProbe` passes once!"),
                        CodeAnnotation("`CreateContainerConfigError`", "Usually a missing `ConfigMap` or `Secret` referenced by `envFrom` / `configMapKeyRef` (unless marked `optional: true`)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Init -> Startup -> Readiness (Traffic) & Liveness (Restart)",
            nodes=(
                DiagramNode("init", "1. InitContainers", "must exit 0 first", 90, 130, "gate"),
                DiagramNode("st", "2. startupProbe", "waits for slow boot", 265, 130, "gate"),
                DiagramNode("rd", "3. readinessProbe", "0/1 Ready -> drop from Svc", 460, 70, "box"),
                DiagramNode("lv", "4. livenessProbe", "fail -> restart Pod", 460, 192, "box"),
                DiagramNode("svc", "Service Endpoints", "serves live traffic", 630, 70, "cluster"),
            ),
            edges=(
                DiagramEdge("init", "st", "Init OK"),
                DiagramEdge("st", "rd", "started"),
                DiagramEdge("st", "lv", "started"),
                DiagramEdge("rd", "svc", "Ready 1/1"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — InitContainers Must Exit 0",
                    caption="Pod stays in `Init:0/1` until every init container succeeds. Read failures with `kubectl logs <pod> -c <init-name>`.",
                    active_nodes=("init",),
                    active_edges=(),
                    badge="Init Gate",
                ),
                DiagramStep(
                    title="Step 2 — StartupProbe Shields Slow Apps",
                    caption="While `startupProbe` runs, Liveness & Readiness stay asleep so slow JVMs/migrations aren't killed mid-boot.",
                    active_nodes=("init", "st"),
                    active_edges=(("init", "st"),),
                    badge="Boot Grace",
                ),
                DiagramStep(
                    title="Step 3 — ReadinessProbe Controls Traffic Only",
                    caption="If `readinessProbe` fails (`0/1 Ready`), Pod leaves `Service` Endpoints with 0 restarts; check path/port mismatch!",
                    active_nodes=("st", "rd", "svc"),
                    active_edges=(("st", "rd"), ("rd", "svc")),
                    badge="Ready / Endpoints",
                ),
                DiagramStep(
                    title="Step 4 — LivenessProbe Triggers Container Restarts",
                    caption="If `livenessProbe` fails `failureThreshold` times, `kubelet` restarts the container (`RESTARTS` increments).",
                    active_nodes=("st", "lv"),
                    active_edges=(("st", "lv"),),
                    broken_nodes=("lv",),
                    badge="Auto-Restart",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ts-sidecar-logging",
        why_it_exists=(
            "`kubectl logs my-pod` fails immediately when a Pod runs multiple containers (`error: a container name must be specified`), "
            "and minimal production images (`distroless`/`scratch`) often don't even ship `sh`, `cat`, or `curl` inside them! "
            "Mastering multi-container `-c` flags, shared volumes, and ephemeral `kubectl debug` lets you inspect ANY container safely."
        ),
        mental_model="Sidecar log pattern = Container A writes to shared `emptyDir` -> Container B streams `/var/log/app.log` to stdout so `kubectl logs -c sidecar` works! When a container lacks `sh`/`curl`, `kubectl debug -it --target=...` attaches a temporary `busybox` toolkit straight into its process namespace.",
        building_blocks=(
            BuildingBlock(
                term="`kubectl logs <pod> -c <container>` & `--all-containers`",
                role="Always pass `-c <name>` (or `--all-containers=true --prefix`) on multi-container Pods to avoid ambiguity.",
                example="`k logs web-pod --all-containers --prefix -f` tails every container labeled clearly.",
            ),
            BuildingBlock(
                term="Shared Volume Mount Alignment",
                role="Common bug: app writes to `/var/log/app/out.log` while sidecar tails `/logs/out.log` — or both forgot to mount the SAME `volumes[].name`!",
                example="Check `mountPath` AND filename inside both containers' `volumeMounts`.",
            ),
            BuildingBlock(
                term="Ephemeral Debug Containers (`kubectl debug`)",
                role="Attaches a temporary debug container (`busybox`/`nicolaka/netshoot`) to a live running Pod (`--target=<container>`) OR clones a crashing Pod (`--copy-to=...`).",
                example="`k debug -it distroless-pod --image=busybox --target=app` inspects files/processes without modifying the Deployment!",
            ),
        ),
        worked_example=WorkedExample(
            title="Inspecting multi-container Pods and debugging shell-less containers via `kubectl debug`",
            scenario="Read logs across a 2-container Pod cleanly and attach an ephemeral `busybox` container targeting container `api`.",
            snippets=(
                WorkedSnippet(
                    label="Multi-container logs + ephemeral debug + copy-to",
                    code=(
                        "# 1. List container names inside a Pod:\n"
                        "kubectl get pod web-pod -o jsonpath='{.spec.containers[*].name}{\"\\n\"}'\n\n"
                        "# 2. Read sidecar logs specifically:\n"
                        "kubectl logs web-pod -c log-adapter\n\n"
                        "# 3. Attach ephemeral debug shell sharing target container's process namespace:\n"
                        "kubectl debug -it web-pod --image=busybox:1.36 --target=app\n\n"
                        "# 4. Clone a CrashLooping Pod with overridden sleep entrypoint to inspect files:\n"
                        "kubectl debug broken-pod -it --copy-to=broken-dbg --container=app -- sh"
                    ),
                    annotations=(
                        CodeAnnotation("`--target=app`", "Shares process namespace with `app` so `ps` and `/proc/1/root` inside debug shell can inspect `app`'s exact files!"),
                        CodeAnnotation("`--copy-to=broken-dbg`", "Creates a diagnostic clone (leaving original untouched) and replaces the crashing entrypoint with `sh`."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Multi-Container Sidecar & Ephemeral Debug Mechanics",
            nodes=(
                DiagramNode("app", "Main Container", "writes /var/log/app.log", 100, 70, "box"),
                DiagramNode("vol", "Shared emptyDir", "volumeMounts match!", 360, 70, "store"),
                DiagramNode("side", "Sidecar Container", "streams stdout -> k logs -c", 620, 70, "cluster"),
                DiagramNode("dbg", "Ephemeral Debug", "k debug --target=app", 360, 195, "gate"),
            ),
            edges=(
                DiagramEdge("app", "vol", "writes"),
                DiagramEdge("vol", "side", "reads tail"),
                DiagramEdge("dbg", "app", "shares PID + /proc"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Shared Volume Bridges Containers",
                    caption="Main container writes logs into an `emptyDir` volume; sidecar mounts that SAME volume (`volumeMounts[].name`).",
                    active_nodes=("app", "vol", "side"),
                    active_edges=(("app", "vol"), ("vol", "side")),
                    badge="Shared Mount",
                ),
                DiagramStep(
                    title="Step 2 — Check MountPath Mismatch Bugs",
                    caption="If `kubectl logs -c sidecar` shows file-not-found, compare BOTH `volumeMounts` `mountPath` paths and filenames carefully!",
                    active_nodes=("vol", "side"),
                    active_edges=(("vol", "side"),),
                    broken_nodes=("side",),
                    badge="Path Check",
                ),
                DiagramStep(
                    title="Step 3 — Target Container Logs Explicitly",
                    caption="Pass `-c <container>` (or `--all-containers --prefix`) so `kubectl logs` knows which stream to read.",
                    active_nodes=("side",),
                    active_edges=(),
                    badge="-c Flag",
                ),
                DiagramStep(
                    title="Step 4 — Inject Ephemeral Debug Container",
                    caption="Need tools inside a minimal container? `kubectl debug -it --image=busybox --target=app` attaches tools live with zero image rebuilds.",
                    active_nodes=("dbg", "app"),
                    active_edges=(("dbg", "app"),),
                    badge="Live Rescue",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ts-service-dns-debug",
        why_it_exists=(
            "When Pod A cannot curl Pod B through a Service name, guessing blindly wastes huge exam time. "
            "There is a strict 4-hop chain (`Pod DNS -> Service Selector/Endpoints -> Port/TargetPort -> NetworkPolicy/kube-proxy`) — test it from the bottom up or top down in 4 commands and the exact broken hop lights up immediately."
        ),
        mental_model="Always split DNS vs Service VIP vs Direct Pod IP: 1) Does `curl <PodIP>:<ContainerPort>` work? 2) Does `k get endpoints <svc>` show that Pod IP? 3) Does `curl <ClusterIP>:<ServicePort>` work? 4) Does `nslookup <svc>` resolve that ClusterIP?",
        building_blocks=(
            BuildingBlock(
                term="Hop 1: `kubectl get endpoints <svc>`",
                role="Instantly tests whether the Service selector actually matches `Ready` Pod labels! Empty `<none>` = 90% of exam Service bugs right there.",
                example="Compare `k get svc <svc> -o yaml` (`selector:`) vs `k get pods --show-labels`.",
            ),
            BuildingBlock(
                term="Hop 2: `port` -> `targetPort` vs `containerPort`",
                role="A populated `Endpoints` list ONLY checks Pod Readiness + labels — `targetPort` could still point to port `80` when NGINX actually listens on `8080`!",
                example="Test by curling `<EndpointIP>:<targetPort>` directly from a test Pod.",
            ),
            BuildingBlock(
                term="Hop 3: CoreDNS & Cross-Namespace Names",
                role="Inside `web`, `curl http://api` fails if `api` lives in `payments` (`curl http://api.payments`) OR if `coredns` Pods / `kube-dns` Endpoints are down.",
                example="`k -n kube-system get pods,ep -l k8s-app=kube-dns`.",
            ),
            BuildingBlock(
                term="Hop 4: NetworkPolicy Firewall Drops",
                role="If `Endpoints` exist AND `targetPort` matches, yet connection hangs (`timed out`, NOT `Connection refused`!), check `k get networkpolicy -A`!",
                example="`Connection refused` = wrong port or process not listening. `Connection timed out` = NetworkPolicy or CNI drop!",
            ),
        ),
        worked_example=WorkedExample(
            title="The 4-hop Service & DNS diagnostic ladder from a temporary debug Pod",
            scenario="Pod `client` in `apps` fails calling `http://orders-svc`. Isolate the exact broken layer in 4 quick checks.",
            snippets=(
                WorkedSnippet(
                    label="4-step network isolation sequence",
                    code=(
                        "# 1. Check Service selector vs Pod labels & populated Endpoints:\n"
                        "kubectl get svc,endpoints orders-svc -n apps\n"
                        "kubectl get pods -n apps --show-labels\n\n"
                        "# 2. Check CoreDNS health if hostname fails to resolve:\n"
                        "kubectl -n kube-system get pods -l k8s-app=kube-dns\n\n"
                        "# 3. Check if any NetworkPolicy blocks ingress/egress:\n"
                        "kubectl get netpol -n apps\n\n"
                        "# 4. Spin up one-shot curl/nslookup Pod to test DNS vs VIP vs Pod IP:\n"
                        "kubectl run net-chk -n apps --rm -it --image=busybox:1.36 --restart=Never -- sh -c \\\n"
                        "  'nslookup orders-svc && wget -qO- -T 3 http://orders-svc:80'"
                    ),
                    annotations=(
                        CodeAnnotation("Connection refused vs Timed out", "`Connection refused` reaches the Pod/Node stack — check `targetPort` vs actual listening port! `Timed out` means packets are dropped silently by a `NetworkPolicy` or broken CNI."),
                        CodeAnnotation("`endpoints` shows `<none>`", "Either Service `spec.selector` differs from Pod labels, OR the Pod's `readinessProbe` is failing (`0/1 Ready`)."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="4-Hop Service & DNS Diagnostic Ladder",
            nodes=(
                DiagramNode("dns", "1. CoreDNS Lookup", "nslookup svc-name", 90, 130, "gate"),
                DiagramNode("ep", "2. Service -> Endpoints", "labels + Ready check", 270, 130, "store"),
                DiagramNode("tp", "3. targetPort Match", "port -> containerPort", 455, 130, "box"),
                DiagramNode("np", "4. NetworkPolicy", "timed out vs refused", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("dns", "ep", "returns VIP"),
                DiagramEdge("ep", "tp", "picks Pod IP"),
                DiagramEdge("tp", "np", "passes firewall"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Verify DNS Resolution (CoreDNS)",
                    caption="`nslookup <svc>` (or `<svc>.<ns>`) proves CoreDNS + `/etc/resolv.conf` work. If `SERVFAIL`/`NXDOMAIN`, inspect `kube-system` CoreDNS.",
                    active_nodes=("dns",),
                    active_edges=(),
                    badge="Hop 1: DNS",
                ),
                DiagramStep(
                    title="Step 2 — Verify Service Selector & `Endpoints`",
                    caption="`k get ep <svc>`. If `<none>`, either `spec.selector` has a typo vs Pod labels OR Pods are unready (`0/1`).",
                    active_nodes=("dns", "ep"),
                    active_edges=(("dns", "ep"),),
                    broken_nodes=("ep",),
                    badge="Hop 2: Endpoints",
                ),
                DiagramStep(
                    title="Step 3 — Verify `targetPort` Matches Container Listener",
                    caption="`Connection refused` means traffic reached the node/Pod but `targetPort` doesn't match the process port inside the container.",
                    active_nodes=("ep", "tp"),
                    active_edges=(("ep", "tp"),),
                    badge="Hop 3: Port",
                ),
                DiagramStep(
                    title="Step 4 — Check NetworkPolicy Drops on Timeout",
                    caption="If `wget`/`curl` hangs (`timed out`), inspect `NetworkPolicy` ingress on target Pods AND egress (including port 53!) on client Pods.",
                    active_nodes=("tp", "np"),
                    active_edges=(("tp", "np"),),
                    badge="Hop 4: Firewall",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ts-node-kubelet-systemd",
        why_it_exists=(
            "Every worker node stays `Ready` only as long as its `kubelet` systemd daemon is running, healthy, and talking to `kube-apiserver` over TLS. "
            "When a node goes `NotReady`, `kubectl describe node` tells you whether it's a pressure condition or dead heartbeat — and SSHing into the node with `systemctl`/`journalctl` reveals the exact cause in seconds."
        ),
        mental_model="`kubelet` is a regular Linux `systemd` service (`kubelet.service`), NOT a Pod! When a node reads `NotReady`, SSH to that node: 1) `systemctl status kubelet`, 2) `journalctl -u kubelet -xeu kubelet -n 50`, 3) inspect `/var/lib/kubelet/config.yaml` and `/etc/kubernetes/kubelet.conf`.",
        building_blocks=(
            BuildingBlock(
                term="`systemctl status kubelet` & `containerd`",
                role="Checks whether the Linux daemon crashed, is masked/disabled, or never started after reboot.",
                example="`sudo systemctl enable --now kubelet` fixes a disabled service after reboot immediately.",
            ),
            BuildingBlock(
                term="`journalctl -u kubelet -n 50 --no-pager`",
                role="Prints the exact kubelet error line: wrong `clusterDNS`, bad `cgroupDriver` (`cgroupfs` vs `systemd`), expired client cert, or unreachable apiserver port!",
                example="Check `/var/lib/kubelet/config.yaml` and `/etc/systemd/system/kubelet.service.d/10-kubeadm.conf`.",
            ),
            BuildingBlock(
                term="Node Conditions (`MemoryPressure`, `DiskPressure`, `PIDPressure`)",
                role="Visible under `Conditions:` in `k describe node <n>`. Even when `kubelet` runs, `DiskPressure` / CNI crash turns node `NotReady` or triggers evictions.",
                example="`df -h` / `crictl rmi --prune` inspects/clears full container root disks.",
            ),
        ),
        worked_example=WorkedExample(
            title="Systematic `NotReady` Node Triage on a Worker VM",
            scenario="`node01` flips to `NotReady` in `kubectl get nodes`. Diagnose from workstation -> SSH to `node01` -> inspect daemon, logs, and config.",
            snippets=(
                WorkedSnippet(
                    label="Workstation check -> Worker SSH systemd + journalctl diagnosis",
                    code=(
                        "# 1. From workstation — read Conditions & Addresses:\n"
                        "kubectl get nodes -o wide\n"
                        "kubectl describe node node01 | grep -A 12 'Conditions:'\n\n"
                        "# 2. SSH onto node01:\n"
                        "sudo systemctl status kubelet containerd --no-pager\n"
                        "sudo journalctl -u kubelet -n 40 --no-pager\n\n"
                        "# 3. Common fixes if config/cert typo broke kubelet:\n"
                        "#    - Inspect /var/lib/kubelet/config.yaml (cgroupDriver, staticPodPath)\n"
                        "#    - Inspect /etc/kubernetes/kubelet.conf (apiserver IP:6443!)\n"
                        "sudo systemctl daemon-reload && sudo systemctl restart kubelet"
                    ),
                    annotations=(
                        CodeAnnotation("kubelet.conf server URL", "A very common exam sabotage breaks the `:6443` IP/port inside `/etc/kubernetes/kubelet.conf` so kubelet can't report heartbeats!"),
                        CodeAnnotation("Always run `daemon-reload`", "If you edit drop-in systemd unit files under `/etc/systemd/system/kubelet.service.d/`, `systemctl restart` fails until `daemon-reload` runs."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Diagnosing a `NotReady` Node from API to OS Daemon",
            nodes=(
                DiagramNode("api", "kubectl get nodes", "Status: NotReady", 90, 130, "actor"),
                DiagramNode("sys", "1. systemd Unit", "kubelet / containerd active?", 275, 130, "gate"),
                DiagramNode("jrn", "2. journalctl Logs", "cert / cgroup / 6443 err", 460, 130, "box"),
                DiagramNode("rdy", "3. Restart & Ready", "node heartbeat restored", 630, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("api", "sys", "SSH to node"),
                DiagramEdge("sys", "jrn", "read errors"),
                DiagramEdge("jrn", "rdy", "fix & restart"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Check Node Conditions First",
                    caption="Run `k describe node <name>` to see whether `Ready` says `Kubelet stopped posting node status` (dead daemon) or `NetworkPluginNotReady` (CNI).",
                    active_nodes=("api",),
                    active_edges=(),
                    broken_nodes=("api",),
                    badge="Observe",
                ),
                DiagramStep(
                    title="Step 2 — Verify `kubelet` & `containerd` systemd State",
                    caption="SSH into the broken node and run `sudo systemctl status kubelet containerd`. Start/enable if stopped.",
                    active_nodes=("api", "sys"),
                    active_edges=(("api", "sys"),),
                    badge="OS Daemon",
                ),
                DiagramStep(
                    title="Step 3 — Read `journalctl -u kubelet` & Config Paths",
                    caption="Logs pinpoint bad `kubelet.conf` API URL, mismatched `cgroupDriver`, missing `/var/lib/kubelet/config.yaml`, or bad binary path.",
                    active_nodes=("sys", "jrn"),
                    active_edges=(("sys", "jrn"),),
                    badge="Find Root Cause",
                ),
                DiagramStep(
                    title="Step 4 — Reload, Restart & Confirm `Ready`",
                    caption="Edit the broken file, run `sudo systemctl daemon-reload && sudo systemctl restart kubelet`, and verify `Ready` back on workstation.",
                    active_nodes=("jrn", "rdy"),
                    active_edges=(("jrn", "rdy"),),
                    badge="Node Ready",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ts-staticpods-crictl",
        why_it_exists=(
            "Static Pods run straight on a node's `kubelet` without any scheduler or Deployment controller (`-controlplane` suffix in `kubectl get pods`). "
            "Whenever `kube-apiserver` is broken OR you need to verify raw containers on disk, `crictl` + `/etc/kubernetes/manifests/` are your direct eyes and hands."
        ),
        mental_model="Normal Pod: API Server -> Scheduler -> Kubelet -> CRI (`containerd`). Static Pod: File in `/etc/kubernetes/manifests/*.yaml` -> Kubelet -> CRI (plus Kubelet registers a read-only Mirror Pod back to API Server so `k get pods` shows it!).",
        building_blocks=(
            BuildingBlock(
                term="Static Pod Directory (`staticPodPath`)",
                role="Configured in `/var/lib/kubelet/config.yaml` (usually `/etc/kubernetes/manifests`). Adding/editing YAML files here auto-starts/restarts the container on that node.",
                example="Deleting a Static Pod via `kubectl delete pod` fails — `kubelet` recreates it immediately until you remove the YAML file from disk!",
            ),
            BuildingBlock(
                term="How `crictl` Replaces `docker ps`",
                role="Talks directly to `/run/containerd/containerd.sock` via `/etc/crictl.yaml`. Works even when `kube-apiserver` is offline.",
                example="`sudo crictl ps -a`, `sudo crictl logs <id>`, `sudo crictl pods`, `sudo crictl inspect <id>`.",
            ),
            BuildingBlock(
                term="Node Logs Under `/var/log/pods/`",
                role="Contains symlinked container stdout/stderr logs right on the node filesystem — accessible even after containerd prunes exited container handles.",
                example="`ls /var/log/pods/kube-system_*` finds crashed control-plane logs instantly.",
            ),
        ),
        worked_example=WorkedExample(
            title="Finding `staticPodPath`, creating a Static Pod on a node, and inspecting via `crictl`",
            scenario="Verify where `kubelet` watches static Pods and inspect live container sandboxes directly via `crictl`.",
            snippets=(
                WorkedSnippet(
                    label="Inspect staticPodPath & crictl live containers on node",
                    code=(
                        "# 1. Confirm kubelet's staticPodPath setting:\n"
                        "sudo grep -i staticPodPath /var/lib/kubelet/config.yaml\n\n"
                        "# 2. Generate a static Pod YAML cleanly into manifests/:\n"
                        "kubectl run static-web --image=nginx:alpine --dry-run=client -o yaml > static-web.yaml\n"
                        "# Copy to /etc/kubernetes/manifests/static-web.yaml on the target node -> auto-starts!\n\n"
                        "# 3. Inspect via crictl right on the node:\n"
                        "sudo crictl pods\n"
                        "sudo crictl ps -a\n"
                        "sudo crictl logs <container-id>"
                    ),
                    annotations=(
                        CodeAnnotation("Mirror Pod naming rule", "Kubelet appends `-<nodename>` in `kubectl get pods` (e.g. `static-web-node01`) — you CANNOT delete it via `kubectl`, only by removing the disk YAML."),
                        CodeAnnotation("Keep `/etc/kubernetes/manifests` clean", "Do NOT save `.bak` or `.old` YAML files inside `manifests/` — kubelet tries to run EVERY file there!"),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Static Pod Disk Loop & Direct CRI (`crictl`) Inspection",
            nodes=(
                DiagramNode("dir", "manifests/*.yaml", "staticPodPath on disk", 95, 130, "store"),
                DiagramNode("kub", "kubelet Watcher", "creates + auto-heals", 280, 130, "gate"),
                DiagramNode("cri", "containerd / crictl", "crictl ps / logs", 465, 130, "box"),
                DiagramNode("mir", "Mirror Pod", "read-only view in API", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("dir", "kub", "inotify / poll"),
                DiagramEdge("kub", "cri", "gRPC StartPod"),
                DiagramEdge("kub", "mir", "reports status"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Kubelet Watches `staticPodPath`",
                    caption="`kubelet` reads `/var/lib/kubelet/config.yaml` -> watches `/etc/kubernetes/manifests/*.yaml` directly without `kube-scheduler`.",
                    active_nodes=("dir", "kub"),
                    active_edges=(("dir", "kub"),),
                    badge="Disk Watch",
                ),
                DiagramStep(
                    title="Step 2 — Kubelet Starts Container via CRI",
                    caption="`kubelet` instructs `containerd` directly over CRI socket to launch the Pod — works even if the API server is completely offline!",
                    active_nodes=("kub", "cri"),
                    active_edges=(("kub", "cri"),),
                    badge="Standalone",
                ),
                DiagramStep(
                    title="Step 3 — Mirror Pod Mirrors Status to API Server",
                    caption="Kubelet registers a read-only Mirror Pod (`<name>-<nodename>`) so `kubectl get pods` displays it. Deleting via `kubectl` has no permanent effect!",
                    active_nodes=("kub", "mir"),
                    active_edges=(("kub", "mir"),),
                    badge="Read-Only Mirror",
                ),
                DiagramStep(
                    title="Step 4 — Inspect & Debug Directly with `crictl`",
                    caption="When API server is down, `crictl ps -a`, `crictl logs`, and `/var/log/pods/` inspect containers directly.",
                    active_nodes=("cri",),
                    active_edges=(),
                    badge="crictl Ready",
                ),
            ),
        ),
    ),
    TopicLesson(
        topic_id="ts-storage-node-pressure",
        why_it_exists=(
            "Storage bugs show up as `Pending` PVCs or Pods stuck forever in `ContainerCreating` (`FailedAttachVolume` / `Multi-Attach error`), "
            "while full disks (`DiskPressure`) trigger node taints and Pod evictions. Reading `describe pvc` and `describe pod` Events separates binding issues from node mount errors immediately."
        ),
        mental_model="Storage Troubleshooting has 2 halves: Before Pod starts (`Pending` PVC -> inspect `describe pvc` for SC / capacity / `AccessMode` mismatch) vs While Pod attaches (`ContainerCreating` -> inspect `describe pod` for `FailedMount` / `Multi-Attach` / node `DiskPressure`).",
        building_blocks=(
            BuildingBlock(
                term="PVC Stuck `Pending`",
                role="Check 3 things in `k describe pvc`: 1) `storageClassName` exists and matches PV, 2) `accessModes` match, 3) is it `WaitForFirstConsumer` simply waiting for a Pod?",
                example="Also verify `resources.requests.storage <= PV.spec.capacity.storage`.",
            ),
            BuildingBlock(
                term="`FailedMount` / `Multi-Attach` Error",
                role="PVC IS `Bound`, yet Pod hangs at `ContainerCreating`! Often an `RWO` volume is still locked on dead/old node, or `hostPath`/NFS mount target doesn't exist.",
                example="Check `k describe pod` Events (`Multi-Attach error for volume ... is already exclusively attached to one node`).",
            ),
            BuildingBlock(
                term="Node `DiskPressure` & Evicted Pods",
                role="When node root/image filesystem fills (`imagefs` / `nodefs`), `kubelet` adds taint `node.kubernetes.io/disk-pressure:NoSchedule` and evicts Pods.",
                example="Clean unused images/logs on node (`crictl rmi --prune`) and delete stale `Evicted` Pods (`k delete pods --field-selector=status.phase=Failed`).",
            ),
        ),
        worked_example=WorkedExample(
            title="Isolating a `Pending` PVC vs `ContainerCreating` mount hang in 3 commands",
            scenario="A Pod stays `Pending` / `ContainerCreating` while referencing `app-pvc`. Check Events cleanly and resolve the mismatch.",
            snippets=(
                WorkedSnippet(
                    label="Describe PVC -> Describe Pod -> Inspect Node Pressure Conditions",
                    code=(
                        "# 1. Is PVC Bound or Pending?\n"
                        "kubectl get pvc,pv\n"
                        "kubectl describe pvc app-pvc | tail -n 15\n\n"
                        "# 2. If PVC IS Bound, why can't Pod mount it?\n"
                        "kubectl describe pod <pod> | grep -i -A 6 'Events:'\n\n"
                        "# 3. Check if any node is under DiskPressure / MemoryPressure:\n"
                        "kubectl get nodes -o custom-columns=NAME:.metadata.name,TAINTS:.spec.taints"
                    ),
                    annotations=(
                        CodeAnnotation("Bound PVC + `ContainerCreating`", "The problem is volume ATTACH/MOUNT on the node (`FailedMount`, missing directory, or `RWO` held on another node) — NOT PV/PVC matching!"),
                        CodeAnnotation("Deleting Evicted Pods cleanly", "`kubectl get pods --field-selector=status.phase=Failed` finds old `Evicted` Pods cluttering namespaces."),
                    ),
                ),
            ),
        ),
        diagram=VisualDiagram(
            title="Storage & Node Pressure Diagnostic Split",
            nodes=(
                DiagramNode("pvc", "1. PVC Status", "Pending? describe pvc", 95, 70, "gate"),
                DiagramNode("mnt", "2. Pod Mount", "ContainerCreating?", 95, 192, "gate"),
                DiagramNode("bnd", "Check SC / Mode / Size", "WaitForFirstConsumer?", 365, 70, "box"),
                DiagramNode("nod", "Check Multi-Attach / Disk", "FailedMount / Evicted", 365, 192, "box"),
                DiagramNode("ok", "Pod Running", "Volume Mounted RW", 625, 130, "cluster"),
            ),
            edges=(
                DiagramEdge("pvc", "bnd", "if Pending"),
                DiagramEdge("mnt", "nod", "if Bound + hung"),
                DiagramEdge("bnd", "ok", "fixed & Bound"),
                DiagramEdge("nod", "ok", "mounted OK"),
            ),
            steps=(
                DiagramStep(
                    title="Step 1 — Check `kubectl get pvc` First",
                    caption="If PVC is `Pending`, skip Pod logs and read `k describe pvc` Events immediately.",
                    active_nodes=("pvc", "bnd"),
                    active_edges=(("pvc", "bnd"),),
                    broken_nodes=("pvc",),
                    badge="PVC Pending",
                ),
                DiagramStep(
                    title="Step 2 — If PVC Is `Bound`, Check Pod Events",
                    caption="When PVC is `Bound` yet Pod sits in `ContainerCreating`, read `k describe pod` for `FailedMount` or `Multi-Attach`.",
                    active_nodes=("mnt", "nod"),
                    active_edges=(("mnt", "nod"),),
                    broken_nodes=("mnt",),
                    badge="Mount Hang",
                ),
                DiagramStep(
                    title="Step 3 — Check Node Pressure Taints & Disk Space",
                    caption="If Pods show `Evicted`, inspect `k describe node` for `DiskPressure` / `MemoryPressure` and free space via `crictl rmi --prune`.",
                    active_nodes=("nod",),
                    active_edges=(),
                    badge="Node Pressure",
                ),
                DiagramStep(
                    title="Step 4 — Reconcile & Confirm `Running`",
                    caption="Align `storageClassName`/capacity or clear single-node `RWO` lock, and confirm `MountVolume.SetUp succeeded`.",
                    active_nodes=("bnd", "nod", "ok"),
                    active_edges=(("bnd", "ok"), ("nod", "ok")),
                    badge="Healthy Mount",
                ),
            ),
        ),
    ),
)
