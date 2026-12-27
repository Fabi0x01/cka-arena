# CKA Arena

> Local-first Certified Kubernetes Administrator (CKA) exam simulator with a real 3-node cluster, embedded browser terminal, interactive 40-topic curriculum, and optional AI scenario generation.

[![CI](https://github.com/Fabi0x01/cka-arena/actions/workflows/ci.yml/badge.svg)](https://github.com/Fabi0x01/cka-arena/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![Kubernetes 1.37](https://img.shields.io/badge/kubernetes-v1.37-326CE5.svg)](https://kubernetes.io/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

![CKA Arena Overview — KubeCraft v4 CNCF Workbench](docs/assets/overview.png)

## Why CKA Arena

Preparing for the CKA means practicing under real operational constraints, not memorizing multiple-choice answers. CKA Arena runs locally against a real 3-node `kubeadm` cluster (`controlplane`, `node01`, `node02`) and gives you:

- **Deterministic state-based grading:** Clicking **Check** inspects the resulting cluster and node state with 13 deterministic check types — never the commands you typed.
- **Single-window exam cockpit:** Read the task prompt, copy exact identifiers with Copy-Pills, and work in a real embedded `xterm.js` PTY terminal with tabs for your local exam shell and each lab node.
- **Guided 40-topic curriculum:** Six structured modules with animated SVG diagrams, a Split-Pane Interactive YAML Dissector, live guided sandboxes, focused drills, field sheets, and quizzes.
- **110 pre-built scenarios + FSRS-style readiness:** Practice out of the box across all five official CNCF domains, all three difficulty tiers, and all `71/71` curriculum archetypes (`67` curated reviewable seeds in `scenarios/seed/` CI-gated + `43` additional bundled scenarios in `backups/cka_arena_backup.db`), weighted to the real exam blueprint (30 / 25 / 20 / 15 / 10).
- **Optional AI Scenario Studio:** Bring your own LLM (or local Ollama) to generate new scenarios through a 5-stage pipeline that only publishes scenarios proven solvable on your live cluster.

## Quick Start

One command detects your OS, audits prerequisites, **asks before installing** anything missing, provisions a 3-node lab, restores the bundled 110-scenario question bank, and launches the app:

```bash
git clone https://github.com/Fabi0x01/cka-arena.git && cd cka-arena
./setup.sh
```

| Environment | Lab driver |
| :--- | :--- |
| macOS (`arm64` / `x86_64`) | Multipass VMs (bridged network) |
| Ubuntu / Debian (`x86_64` / `arm64`) | Multipass VMs (bridged network) |
| Windows 11 (WSL2 with `systemd`) | `kind` containers inside WSL (no Docker Desktop needed) |
| Fedora / Arch | Best effort (Multipass when available) |

**Prerequisites:** 8 GB RAM minimum (16 GB recommended), ~30 GB free disk, and internet access for images and packages. Python >= 3.12 is managed automatically by `uv`.

When setup finishes, open **http://127.0.0.1:8765**.

Useful flags: `./setup.sh --check` (audit only), `./setup.sh --yes` (skip prompts), `./setup.sh --help` (all options). See [docs/getting-started.md](docs/getting-started.md) for troubleshooting, environment variables, and clean removal.

## Feature Tour

### Interactive Curriculum & Lesson Studio

Learn all 40 exam topics across 6 modules using animated SVG architecture diagrams, numbered Split-Pane YAML dissection, exam-trap warnings, live cluster sandboxes, and 5-stage progression (`Understand` -> `Lab` -> `Drills` -> `Field Sheet` -> `Quiz`). Switch between **Full** and **Express (80/20)** tracks anytime.

![CKA Arena Curriculum Lesson — Split-Pane Interactive YAML Dissector](docs/assets/curriculum-lesson.png)

### Exam Lab & Embedded Terminal

Run six session variants (`study`, `weakness_drill`, `speed_blitz`, `mistake_replay`, `guided_mock`, `blind_exam`) in a distraction-free Exam Focus Mode. The embedded matte charcoal PTY terminal runs an isolated exam shell (`k` = `kubectl`, `$do`, `$now`, vim YAML defaults) with per-tab scratch directories, plus one-click tabs for `controlplane`, `node01`, and `node02`.

![CKA Arena Exam Lab Launchpad](docs/assets/exam-lab.png)

### AI Scenario Studio & Dark Carbon Theme

Inspect your 5x3 bank coverage matrix (`domain x difficulty`), audit and repair questions, or generate fresh scenarios with the optional 5-stage AI pipeline (Normalizer -> Builder -> Reviewer -> Deterministic Gates -> Cluster Solvability Probe). CKA Arena ships both **Light Blueprint** (default) and **Neutral Carbon Graphite** dark themes.

![CKA Arena Studio in Dark Carbon Theme](docs/assets/studio-dark.png)

## Optional AI Scenario Generation

Everything in the bundled 110-scenario bank and 40-topic curriculum works **without an API key**. If you want to generate new scenarios, open **Settings -> AI provider**, pick a provider (`glm_coding`, `deepseek`, `opencode_go`, `anthropic`, `openai_compatible`, or local `ollama`), click **Model catalog** to fetch and select a live model from your provider (one unified model powers every stage), add your key, and click **Test connection**. Keys are stored locally in `llm_config.json` (git-ignored) and masked in the UI. On **Hardcore** and **Boss Fight** tiers, generated scenarios automatically pass **blind-solve verification** using your configured model before publishing.

See [docs/ai-providers.md](docs/ai-providers.md) for configuration options, environment variables, and privacy details.

## Security Notice

CKA Arena is a **single-user, local-only** tool that exposes a **real host shell** inside the browser:

- It binds strictly to `127.0.0.1`. **Never put a proxy, tunnel, or port-forward in front of it.**
- It uses a dedicated kubeconfig (`~/.cka-arena/kubeconfig`), never your personal `~/.kube/config`.
- Lab scenarios intentionally break cluster services (`kubelet`, static pods, `etcd`). Only run it against the disposable lab created by `setup.sh`.
- Local shell command logging powers the Speed Coach, filters secret-like lines, stays in local SQLite, and is excluded from portable backups and LLM prompts.

Read [SECURITY.md](SECURITY.md) for the full threat model and vulnerability reporting instructions.

## Documentation

| Document | Audience | Contents |
| :--- | :--- | :--- |
| [Getting Started](docs/getting-started.md) | New users | Prerequisites, `setup.sh` flags, env vars, filesystem layout, troubleshooting, and uninstall |
| [User Guide](docs/user-guide.md) | Learners | All 6 views, curriculum modules, session modes, FSRS-style readiness, terminal, shortcuts, backups, and CLI |
| [AI Providers](docs/ai-providers.md) | Studio users | Provider catalog, `llm_config.json`, Ollama local setup, env vars, and data sent to LLMs |
| [Authoring Scenarios](docs/authoring-scenarios.md) | Contributors | `ScenarioEnvelope v1.2` schema, prompt format, 13 check types, difficulty rubric, guardrails, and validation |
| [Architecture](docs/architecture.md) | Developers | System design, node providers, SSH/kind bridge, safety/rollback, terminal PTY, SQLite schema, and API overview |
| [LLM Pipeline](docs/llm-pipeline.md) | Developers | 5-stage generation pipeline, question bank, largest-remainder sampling, and formal Check contract |
| [Design System](docs/design-system.md) | UI contributors | KubeCraft v4 principles, Light/Dark tokens, typography, shell geometry, and UX patterns |
| [Decisions (ADRs)](docs/decisions.md) | Maintainers | Concise rationale for core architectural choices |

## Contributing

Contributions are welcome — especially **new seed scenarios**, curriculum fixes, and bug reports.

- Read [CONTRIBUTING.md](CONTRIBUTING.md) for dev setup, tests, and PR guidelines.
- Follow [docs/authoring-scenarios.md](docs/authoring-scenarios.md) to add and validate scenarios in `scenarios/seed/`.
- Interactive API docs (OpenAPI/Swagger) are available at `http://127.0.0.1:8765/docs` while the server is running.

## License & Disclaimer

MIT — see [LICENSE](./LICENSE). Third-party notices live in [NOTICE](./NOTICE).

*CKA Arena is an independent open-source study tool. "Certified Kubernetes Administrator" and "CKA" are trademarks of The Linux Foundation. This project is not affiliated with or endorsed by The Linux Foundation, CNCF, or any exam simulator provider, and contains no official exam content.*
