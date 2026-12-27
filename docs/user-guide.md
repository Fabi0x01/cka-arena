# User Guide

CKA Arena uses the **KubeCraft v4** interface: a collapsible left navigation rail (`220px` expanded / `56px` collapsed), a `44px` breadcrumb topbar, and six views. Everything is in **English** to match the real CKA exam.

## Views Overview

| View | Shortcut | Purpose |
| :--- | :--- | :--- |
| **Overview** | `⌘1` / `⌥H` | Live 3-node cluster topology strip, CNCF exam blueprint table, today's 15-minute focus queue, certification gate, and quick launch actions |
| **Curriculum** | `⌘2` | 6-module guided syllabus covering 40 topics with animated SVG diagrams, Split-Pane YAML Dissector, live guided sandboxes, drills, and quizzes |
| **Exam Lab** | `⌘3` | Launchpad and split-pane exam cockpit with task prompt, Copy-Pills, Check -> Next loop, and embedded `k9s`-style PTY terminal |
| **Progress** | `⌘4` | FSRS-style spaced repetition, 71-archetype Skill Matrix, mock exam history, daily workout, and Go/No-Go readiness report |
| **Studio** | `⌘5` | Optional AI scenario generation pipeline, 5x3 bank coverage heatmap, bank inspector, reprobe/repair/polish tools, feedback, and retirement |
| **Settings** | `⌘6` | AI provider configuration and connection test, lab health and addons, portable database backups, preferences, and clean reset (L2) |

On Linux and WSL2, replace `⌘` with `Ctrl` (and use `Ctrl+Shift` when the embedded terminal has focus).

## Curriculum (40 Topics, 6 Modules)

Switch between **Guided** (6 didactic modules) and **Domain** grouping, and between the **Full** track and the **Express (80/20)** high-yield track:

1. **Workloads & Scheduling** (8 topics) — Deployments & rollouts, resources & quotas, capacity/QoS monitoring, HPA autoscaling, taints & affinity, DaemonSets/Jobs/CronJobs, StatefulSets/PDB, sidecars & security.
2. **Services & Networking** (8 topics) — Services & endpoints, CoreDNS & headless Services, Ingress, Gateway API core, Ingress-to-Gateway migration, traffic splitting, NetworkPolicies, CNI & `kube-proxy`.
3. **Storage & Configuration** (5 topics) — ConfigMaps/Secrets, PV/PVC binding, dynamic StorageClasses, volume expansion, CSI snapshots & modes.
4. **Access, Packaging & Extensions** (5 topics) — `kubeconfig` & JSONPath, RBAC, Helm lifecycle, Kustomize overlays, CRDs & operators.
5. **Systematic Troubleshooting** (8 topics) — Pod crash & image pulls, probes/init containers, sidecar logging, Service/DNS debug, storage & node pressure, `kubelet`/systemd, static pods & `crictl`, control-plane failures.
6. **Cluster Operations & Internals** (6 topics) — CRI runtime prep, `kubeadm` bootstrap, `kubeadm` upgrades, `etcd` backup/restore, TLS/CSR certs, HA control-plane security.

Each lesson follows a **5-stage stepper**:

1. **Understand:** Cluster incident warm-up, mental model, animated SVG whiteboard diagram (Play/Pause, clickable nodes), interactive building blocks, and **Split-Pane Interactive YAML Dissector** (numbered lines synced to callout explanations).
2. **Lab:** Guided hands-on steps with progressive fading, optional **Dock Terminal** split, and live cluster sandbox verification.
3. **Drills:** Focused active recall drills, YAML bug hunts, and FSRS-scheduled flash cards.
4. **Field Sheet:** Searchable cheat sheet and exam-trap warnings.
5. **Quiz:** Multiple-choice knowledge check; experienced learners can also run the **Diagnostic** or **Test out** of familiar topics.

## Exam Lab & Practice Sessions

### Session Variants

Six variants draw from your published question bank using the official CNCF weights (Troubleshooting `30%`, Cluster Architecture `25%`, Services & Networking `20%`, Workloads & Scheduling `15%`, Storage `10%`):

- **Study (`study`):** Untimed or target-paced practice with progressive hints unlocked on demand.
- **Weakness Drill (`weakness_drill`):** Targets archetypes with lower mastery scores.
- **Speed Blitz (`speed_blitz`):** Short, high-tempo drills focused on imperative speed.
- **Mistake Replay (`mistake_replay`):** Re-serves scenarios you previously struggled with or skipped.
- **Guided Mock (`guided_mock`):** Full exam weighting with hints available and post-session review.
- **Blind Exam (`blind_exam`):** Strict exam simulation with countdown timer, pacing gauge, flagging for review, and partial credit per check weight.

### Exam Focus Mode & Check -> Next Loop

Active sessions switch into **Exam Focus Mode**, replacing the rail with a topbar question queue, countdown timer, pacing indicator, and **End session**.

- **Copy-Pills:** Every identifier wrapped in backticks is clickable — clicking copies the exact string and returns focus to the embedded terminal.
- **Check (`⌘↵`):** Runs all deterministic checks against the live cluster. `PASS` / `FAIL` / `SKIP` / `ERROR` results open inline below the prompt without covering the terminal. Failure hints reveal progressively starting on the second failed attempt.
- **Next (`⌘⇧↵`):** Unlocks at 100% `PASS` (or after confirming **Skip / Give up**). Advancing runs L0 cleanup for the current task and applies the next scenario's setup.
- **Strict exam shell:** Uses a slimmed-down exam shell profile without pre-exported `$do` / `$now` shortcuts.
- **Post-Mortem / Speed Coach:** After finishing a task, inspects your local command history to highlight speed opportunities (such as `k`, `$do`, `$now`, and imperative commands).

### End-of-Session Cleanup (L0 / L1 / L2)

- **L0 (per question):** Removes scenario namespaces/resources and restores per-scenario node backups when advancing or skipping.
- **L1 (session end default):** Global sweep by label `cka-arena.io/managed=true`, restores pending backups, and runs a drift check (~30s).
- **L2 (clean reset):** L1 plus restoring node config files from `/var/backups/cka-arena/baseline/` and restarting `containerd`/`kubelet` while preserving lab addons (~1–2 min). Runs automatically after mock exams or whenever drift / destructive tasks occur.

## Embedded Browser Terminal

The matte charcoal `k9s`-style PTY terminal (`xterm.js`, vendored offline) runs directly inside the browser:

- **Default exam profile:** `alias k=kubectl`, `$do="--dry-run=client -o yaml"`, `$now="--force --grace-period=0"`, `kubectl` tab completion, and YAML-friendly `vim` settings (`tabstop=2`, `expandtab`, `pastetoggle=<F2>`).
- **Isolated environment:** Always sets `KUBECONFIG=~/.cka-arena/kubeconfig` and opens each local shell tab in its own scratch directory (`~/.cka-arena/scratch/<tab_id>`), cleaned up on close.
- **Node tabs:** Use the **`+ Shell`** menu to open `controlplane`, `node01`, or `node02` directly (`ssh cka-<node>` on Multipass, `docker exec` on `kind`).
- **Zen Mode (`⌘B`):** Expands the terminal across the full viewport.
- **Native Mode (`⌘\`):** Hides the built-in terminal so you can pair the browser prompt with your OS terminal.

## Progress & Readiness

- **FSRS-style spaced repetition:** Tracks stability, difficulty, lapses, reps, and mastery across **71 curriculum archetypes** (uses the FSRS power-law forgetting curve with simplified CKA-tuned updates).
- **Go/No-Go Certification Gate:** Combines coverage, accuracy, pacing, and mock exam performance into an actionable readiness verdict.
- **Daily 15-Minute Workout:** Surfaces overdue reviews and high-leverage drills directly on Overview and Progress.

## Keyboard Shortcuts

| Shortcut (macOS) | Action |
| :--- | :--- |
| `⌘1` .. `⌘6` | Switch to Overview, Curriculum, Exam Lab, Progress, Studio, or Settings |
| `⌥H` / `⌘⇧H` | Jump to Overview |
| `⌘K` | Open Command Palette |
| `⌘↵` | Run **Check** on active task (works while terminal is focused) |
| `⌘⇧↵` | Advance to **Next** question when unlocked |
| `⌘B` | Toggle Zen terminal |
| `⌘\` | Hide or show built-in terminal |
| `⌘F` | Search terminal scrollback |
| `⌘L` | Clear active terminal |
| `⌘+` / `⌘-` / `⌘0` | Terminal font zoom in / out / reset |
| `Ctrl+Shift+C` / `V` | Copy / paste inside terminal |
| `⌘/` | Open Keyboard Shortcuts modal |
| `Esc` | Close active dialog or search bar |

On Linux and WSL2, use `Ctrl` in place of `⌘` (and `Ctrl+Shift` when the terminal is focused).

## Backups & CLI Utilities

Your progress and question bank live in `data/cka_arena.db`. On a fresh clone, `./setup.sh` explicitly restores the clean, progress-free snapshot at `backups/cka_arena_backup.db` (**110 unique published scenarios**: 67 curated seeds + 43 bundled labs covering all 71 archetypes, zero personal state, no API keys). On existing installs, `./setup.sh` runs `app.backup sync-bank` to import newly published scenarios without touching your progress.

Navigation supports URL hash deep-linking (`#overview`, `#curriculum`, `#curriculum/<topicId>`, `#exam`, `#progress[/skills|mocks]`, `#studio[/bank]`, `#settings`), so refreshing or bookmarking preserves your exact view and open lesson.

```bash
# Portable backup snapshot commands
uv run python -m app.backup status
uv run python -m app.backup create                    # full personal snapshot (excludes ephemeral/API keys)
uv run python -m app.backup create --published-only   # clean bank-only snapshot (zero personal state)
uv run python -m app.backup sync-bank                 # import missing published questions, keep progress
uv run python -m app.backup restore --force           # backs up existing DB as *.pre-restore-*.bak

# Scenario bank & seed maintenance
uv run python -m app.seed validate --gates-only
uv run python -m app.seed validate <scenario-id>
uv run python -m app.bank audit [--apply]
uv run python -m app.bank prune --apply

# Unit & API tests (no cluster required)
uv run pytest -q
```
