# Technical Architecture

CKA Arena is a local orchestrator of Kubernetes lab state, deterministic validation, browser-based PTY terminals, guided learning, and optional AI scenario generation.

> Where documentation and code ever diverge, the code on `main` is authoritative.

## System Overview

```mermaid
flowchart LR
    subgraph BR["Browser — 127.0.0.1:8765 (KubeCraft v4)"]
        UI["6 Views: Overview · Curriculum · Exam Lab\nProgress · Studio · Settings"]
        XT["Embedded Terminal (xterm.js)\nlocal exam shell · controlplane · node01 · node02"]
    end
    UI <-->|"HTTP · SSE"| API["FastAPI Backend\nSessionService · PowerManager · ScenarioEngine"]
    XT <-->|"WebSocket /ws/terminal/{tab}"| API
    API <-->|"SQLite WAL"| DB[("data/cka_arena.db\nbank · sessions · mastery · study")]
    API -->|"optional generation"| LLM["LLM Provider\nGLM / DeepSeek / Claude / OpenAI / Ollama"]
    API -->|"kubectl --context cka\n(~/.cka-arena/kubeconfig)"| K8S["Kubernetes API\n(kubeadm cluster v1.37)"]
    API -->|"Provider transport\n(SSH or docker exec)"| NODES["Lab Nodes\ncontrolplane · node01 · node02"]
    API -->|"start / stop / list"| PROV["Node Provider\nMultipass VMs · kind containers"]
```

## Scenario Lifecycle

```mermaid
sequenceDiagram
    actor U as User (Browser + Terminal)
    participant B as FastAPI Backend
    participant L as LLM Provider (optional)
    participant K as K8s Cluster + Nodes

    U->>B: Studio: domains + difficulty + count -> click "Generate with AI"
    B->>K: Collect lightweight topology (version, nodes, StorageClasses, CRDs, addons)
    B->>L: Stage A (Normalizer) -> canonical GenerationRequest JSON
    B->>L: Stage B (Builder) -> ScenarioEnvelope + automated solution block
    par Parallel validation
        B->>L: Stage C (Reviewer) -> quality rubric (approve / patch)
    and
        B->>B: Stage D (Deterministic gates) -> Pydantic, YAML, blocklist, dry-run
    end
    B->>K: Stage E (Prove-out) in ephemeral namespace: sanity FAIL -> solution PASS
    alt Any gate or probe failed
        B->>L: Send exact evidence back to Builder (bounded retries)
    end
    B->>B: Publish to bank_questions (state: published)

    U->>B: Exam Lab: Start Practice -> largest-remainder draw
    B->>K: Backup node paths + apply Q1 setup
    B-->>U: Render Q1 (Next locked)
    U->>K: Solve task in embedded PTY terminal (or native terminal)
    U->>B: Click "Check" (⌘↵)
    B->>K: Run deterministic checks
    alt Any check failed
        B-->>U: Inline PASS/FAIL/SKIP/ERROR evidence (Next stays locked)
    else 100% PASS
        B-->>U: Unlock Next (and reference solution)
        U->>B: Click "Next" (⌘⇧↵)
        B->>K: L0 cleanup Q1 + apply Q2 setup
    end
```

## Repository Structure

```text
cka-arena/
├── setup.sh                      # Cross-platform bootstrap (./setup.sh --help)
├── pyproject.toml                # Python >= 3.12 dependencies (uv) and cka-arena script
├── llm_config.example.json       # Example LLM config (copy to llm_config.json, git-ignored)
├── scripts/
│   ├── lib/                      # ui.sh, detect.sh, pkg.sh, state.sh
│   └── cluster/                  # up.sh (Multipass), kind-up.sh (kind / WSL2)
├── scenarios/seed/               # 67 curated scenarios (JSON) + assets/ (Helm, Kustomize)
├── backups/                      # Clean portable SQLite snapshot + manifest.json
├── docs/                         # User, contributor, and technical documentation
│   └── assets/                   # README screenshots
├── app/
│   ├── main.py                   # FastAPI shell, lifespan, Host/CSRF + token middleware
│   ├── routers/                  # Modular API routers (cluster, bank, study, sessions, etc.)
│   ├── config.py                 # Paths, CKA_* env vars, defaults
│   ├── db.py                     # SQLite WAL schema, idempotent migrations, auto-restore
│   ├── models.py                 # Pydantic models: ScenarioEnvelope, CHECK_TYPES, DOMAINS
│   ├── cluster.py                # kubectl wrapper (always dedicated kubeconfig)
│   ├── commands.py               # kubectl/helm command dispatcher
│   ├── scenario_engine.py        # Setup, smart settle, checks, digest, cleanup
│   ├── validator.py              # 13 deterministic checks (PASS/FAIL/SKIP/ERROR)
│   ├── teardown.py               # Provider-agnostic L0/L1/L2 teardown + drift check
│   ├── power.py                  # ClusterPowerManager (state machine, 7-step boot, self-heal)
│   ├── doctor.py                 # ClusterDoctor (health, addons, file baseline)
│   ├── addons.py                 # Idempotent addon installer
│   ├── cluster_lease.py          # Mutual exclusion across practice, generation, reset, power
│   ├── setup_wire.py             # SSH + kubeconfig wiring for Multipass and kind
│   ├── ssh_runner.py             # Dedicated ed25519 key, ~/.ssh/config block, ControlMaster
│   ├── terminal.py               # Host PTY, isolated exam/strict shell, WS, audit log
│   ├── net_topology.py           # Live topology inspection helper for Exam Lab
│   ├── sessions.py               # Session variants, hints, flags, partial credit, Speed Coach
│   ├── bank.py                   # Question bank, dedup, weighted draw, curation CLI
│   ├── curriculum.py             # 71 CKA archetypes & causal incident blueprints
│   ├── planner.py                # Slot Planner (coverage gaps & anti-duplication)
│   ├── fsrs.py                   # FSRS-style spaced repetition scheduler
│   ├── mastery.py                # Mastery scoring, readiness verdict, daily workout
│   ├── telemetry.py              # Per-domain and pipeline health telemetry
│   ├── events.py                 # In-memory SSE broker
│   ├── backup.py                 # Portable snapshot create/restore/status CLI
│   ├── seed.py                   # Seed loader & validator CLI
│   ├── llm_client.py             # httpx multi-provider client (no vendor SDKs)
│   ├── provider/                 # base.py, multipass.py, kind.py
│   ├── pipeline/                 # prompts.py, gates.py, prober.py, orchestrator.py, __main__.py
│   └── study/                    # Curriculum content, lessons, drills, sandboxes, service
├── static/
│   ├── index.html                # Zero-build KubeCraft v4 shell
│   ├── css/                      # tokens, base, layout, components, views
│   ├── js/                       # api, app, diagrams, drills, home, icons, lesson-modal,
│   │                             # markdown, palette, power, readiness, review, rich-text,
│   │                             # settings, studio, study, syntax, terminal,
│   │                             # topology-modal, ui, workspace
│   └── vendor/xterm/             # Vendored xterm.js + addon-fit (no CDN)
└── tests/                        # pytest unit & API suite (no cluster required)
```

## Node Provider & Cluster Access Bridge

All node execution goes through `app/provider/` (`provider.get()`). The rest of the codebase refers exclusively to logical node names (`controlplane`, `node01`, `node02`):

- **`MultipassProvider` (`app/provider/multipass.py`):** Uses low-latency bridged IPs discovered from `kubectl get nodes -o json` (or `multipass list --format json` during boot) instead of Multipass's NAT `exec` path. Generates `~/.cka-arena/id_ed25519`, bootstraps `authorized_keys` deterministically with `SSH_ASKPASS` (`SSH_ASKPASS_REQUIRE=force`, no `sshpass`), maintains a managed `# >>> CKA-ARENA MANAGED START/END >>>` block in `~/.ssh/config`, and reuses connections via OpenSSH `ControlMaster`.
- **`KindProvider` (`app/provider/kind.py`):** Maps logical nodes to Docker containers in `~/.cka-arena/nodes.json` (defaults: `cka-control-plane`, `cka-worker`, `cka-worker2`), executes commands via `docker exec`, and powers nodes with `docker start/stop`.
- **Dedicated kubeconfig:** Both backend and embedded shells use `~/.cka-arena/kubeconfig` with contexts `cka`, `cka-ops`, and `cka-edge` — never `~/.kube/config`.

Provider selection order: `CKA_PROVIDER` env var -> `~/.cka-arena/provider` -> OS default.

## Safety, Isolation & 3-Layer Rollback

1. **Global node baseline:** On first healthy check, `ClusterDoctor` snapshots `/etc/kubernetes/manifests/*`, `/etc/systemd/system/kubelet.service.d/*`, `/var/lib/kubelet/config.yaml`, and `/etc/containerd/config.toml` to `/var/backups/cka-arena/baseline/` on each node.
2. **Pre-scenario backup (`backup_paths`):** Any `node_commands` entry touching system paths must declare `backup_paths`. Before mutating files, the engine copies originals to `/var/backups/cka-arena/<scenario_id>/`.
3. **Parser guardrails & label policy:** `app/pipeline/gates.py` blocks destructive patterns before execution. Every resource created by `apply_setup` is labeled with `cka-arena.io/managed: "true"` (L1 sweep) and `cka-arena.io/scenario: "<question_id>"` (L0 cleanup). Ephemeral probes use `cka-arena.io/probe: "true"` (120s TTL); the warm probe pod in `cka-arena-system` uses `cka-arena.io/warm-probe: "true"`.
4. **Restore Baseline:** Even when `kube-apiserver` (`6443`) is down, recovery runs directly over the provider transport (SSH or `docker exec`) to restore baseline files and restart `containerd`/`kubelet`.

## Cluster Add-ons

`app/addons.py` verifies and installs lab addons idempotently so all curriculum topics work against real APIs:

- **`metrics-server`** (patched with `--kubelet-insecure-tls`) for `kubectl top` and HPA labs
- **Gateway API CRDs + Envoy Gateway** (`GatewayClass`, `Gateway`, `HTTPRoute`)
- **`local-path-provisioner`** (`StorageClass` `local-path`, `WaitForFirstConsumer`)
- **Calico (`calico-node`) / `weave-npc` detection** for real `NetworkPolicy` enforcement
- **`helm` and `etcdctl`** availability checks (with `etcdctl` executed on `controlplane`)

## Embedded Browser Terminal (`app/terminal.py`)

- **Lazy host PTY:** `POST /api/terminal/tabs` registers a tab; `pty.openpty()` spawns the shell when the first WebSocket connects to `/ws/terminal/{tab_id}`.
- **Isolated exam shell:** Ignores personal dotfiles (`ZDOTDIR` for `zsh`, `--rcfile` for `bash`), sets `KUBECONFIG=~/.cka-arena/kubeconfig`, strips inherited `EDITOR`/`VISUAL`/`KUBE_EDITOR`/`GIT_EDITOR`, and configures `k`, `$do`, `$now` (omitted in `strict_psi` mode) and YAML-friendly `vim`.
- **Per-tab scratch dir:** Local shell tabs start in `~/.cka-arena/scratch/<tab_id>`, deleted with path-guarding on close (plus orphan sweep on startup).
- **Single-subscriber WS + sanitized replay:** Second attachments receive `4409`. The 256 KB ring buffer strips terminal-capability query sequences so prompts do not loop on reconnect.
- **Limits:** Up to 6 active tabs, 30-minute idle timeout, `SIGHUP` process-group cleanup on close.
- **Local command audit:** Shell hooks log commands to `.cmd_history.log` and drain them into `command_audit` during session transitions after dropping secret-like lines. Logs stay local and are excluded from backups and LLM prompts.

## Cluster Lifecycle & Mutual Exclusion

```mermaid
stateDiagram-v2
    [*] --> unknown
    unknown --> off: nodes stopped
    unknown --> ready: nodes running + /readyz OK + 3/3 Ready
    off --> starting: POST /api/cluster/power (start)
    starting --> ready: 7-step boot succeeded
    starting --> degraded: partial failure
    ready --> degraded: broken node / missing addon
    degraded --> ready: Restore Baseline OK
    ready --> stopping: POST /api/cluster/power (stop)
    stopping --> off: nodes stopped
    unknown --> daemon_down: provider CLI failed
    daemon_down --> unknown: daemon restarted manually
```

The **7-step boot sequence** emits progress over SSE: (1) start VMs/containers, (2) verify SSH/exec reachability, (3) regenerate managed `~/.ssh/config`, (4) verify `/readyz` (with post-DHCP `admin.conf` self-heal), (5) wait for all nodes `Ready`, (6) quick doctor check, (7) ensure baseline files exist.

`ClusterLease` (`app/cluster_lease.py`) prevents concurrent cluster mutations across practice sessions, AI generation, clean resets, and power actions (returning HTTP `409` when busy).

## Teardown Levels (L0 / L1 / L2)

| Level | Trigger | Action | Typical Time |
| :--- | :--- | :--- | :--- |
| **L0** | `Next` / `Skip` | Removes scenario namespaces/resources, Helm releases, probes, and restores scenario node backups | 2–10s |
| **L1** | Session finish (default) | L0 + global sweep by `cka-arena.io/managed=true` + pending backups + drift check | ~30s |
| **L2** | Post-mock exam, drift, or manual **Clean reset** | L1 + restore `/var/backups/cka-arena/baseline/` + restart `containerd`/`kubelet` + wait Ready + drift check (addons preserved) | 1–2 min |

## Database Schema (`data/cka_arena.db`, SQLite WAL)

| Table | Purpose |
| :--- | :--- |
| `sessions` | Practice sessions (`mode`, `variant`, `strict_psi`, weights, time limit, status) |
| `bank_questions` | Immutable-after-publish question bank (`state`, `envelope_hash`, `archetype_id`, `fingerprint`, quality & usage metrics) |
| `session_items` | Ordered session queue referencing `bank_questions` (flags, notes, checklist, hints used, partial credit, active time) |
| `generation_requests` | Audit log of Studio generation batches |
| `check_runs` | Per-click Check history with itemized `PASS`/`FAIL`/`SKIP`/`ERROR` results |
| `llm_generations` | Per-stage LLM call audit (provider, model, latency, tokens; excluded from portable backups) |
| `terminal_sessions` | Reserved table (active tabs are currently tracked in memory by `TerminalRegistry`) |
| `command_audit` | Local-only Speed Coach command log (secret-filtered; excluded from portable backups) |
| `archetype_mastery` | **FSRS-style** scheduling (`fsrs_stability`, `fsrs_difficulty`, `fsrs_lapses`, `fsrs_reps`, `next_review_at`, `mastery_score`) |
| `study_progress` | Per-topic completion flags, quiz mask, lab verification mask, micro-drills passed, tested-out, XP |
| `study_activity` | Daily XP, action counts, and completed topics (streak/heatmap) |
| `question_feedback` | Learner feedback feeding back into the Slot Planner and Reviewer |
| `user_settings` | Preferences (target exam date, strict exam shell default, destructive practice opt-in) |
| `drill_memory` | Per-drill spaced repetition state |
| `custom_drill_cards` | User-created active recall drill cards |
| `schema_migrations` | Idempotent migration version tracking |

## API Overview

While the server is running, full interactive OpenAPI/Swagger documentation is served at **`http://127.0.0.1:8765/docs`**.

| Group | Key Routes |
| :--- | :--- |
| **Health & Cluster** | `GET /api/health` · `GET/POST /api/cluster/power` · `GET /api/cluster/health` · `GET /api/cluster/preflight` · `POST /api/cluster/setup-ssh` · `POST /api/cluster/sync-profile` · `POST /api/cluster/install-addons` · `POST /api/cluster/reset-baseline` |
| **Backup** | `GET /api/backup/status` · `POST /api/backup/create` |
| **Studio Generation** | `POST /api/generate` · `POST /api/generate/cancel` · `POST /api/generate/fill-gaps` · `POST /api/generate/fill-archetypes` · `POST /api/generate/archetype/{id}` · `GET /api/generate/status` |
| **Question Bank** | `GET /api/bank/coverage` · `POST /api/bank/audit` · `GET /api/bank/preview` · `GET /api/bank/questions` · `GET/DELETE /api/bank/questions/{id}` · `GET /api/bank/questions/{id}/quality` · `POST /api/bank/recalibrate-times` · `POST /api/bank/questions/{id}/{reprobe\|repair\|polish\|feedback\|retire}` |
| **Curriculum & Drills** | `GET /api/study/overview` · `GET /api/study/topics/{id}` · `POST /api/study/topics/{id}/{stage\|quiz\|verify-step\|test-out}` · `POST /api/study/topics/{id}/sandbox/{start\|verify\|cleanup}` · `GET /api/study/drill` · `GET /api/study/topics/{id}/drills` · `POST /api/study/drills/submit` · `GET /api/study/drills/fsrs` · `GET /api/study/diagnostic` · `POST /api/study/diagnostic/submit` · `PUT /api/study/track` |
| **Readiness & Telemetry** | `GET /api/readiness` · `GET /api/readiness/certification-gate` · `GET /api/readiness/report` · `GET /api/readiness/workout` · `GET /api/study-plan/today` · `GET /api/telemetry` |
| **Sessions & Exam Loop** | `POST /api/practice` · `GET /api/sessions/{active\|history}` · `GET /api/sessions/{id}` · `GET /api/sessions/{id}/{review\|context-guard\|topology}` · `GET /api/sessions/{id}/postmortem/{item_id}` · `PUT /api/sessions/{id}/items/{item_id}/state` · `POST /api/sessions/{id}/{check\|next\|prev\|skip\|hint\|retire\|reset\|finish}` · `POST /api/sessions/{id}/{flag\|select}/{item_id}` |
| **Terminal** | `GET/POST /api/terminal/tabs` · `DELETE /api/terminal/tabs/{tab_id}` · `WS /ws/terminal/{tab_id}` |
| **Settings & LLM** | `GET/PUT /api/settings/preferences` · `GET /api/llm/status` · `GET/PUT /api/llm/config` · `POST /api/llm/test` |
| **Events** | `GET /api/events` (SSE: `cluster.power.*`, `cluster.reset.done`, `generation.*`) |

Errors use `{ "error": { "code": "...", "message": "...", "detail": "..." } }`. When `CKA_ARENA_TOKEN` is set, all `/api/*` routes (including `/api/events`, which also accepts `?token=`) require authentication.
