# Architecture Decisions (ADRs)

Concise records of durable technical decisions that explain *why* CKA Arena is built the way it is.

## ADR-01: In-Process Host PTY + WebSocket + Vendored xterm.js

- **Decision:** Run the browser terminal using Python stdlib `pty.openpty()` + FastAPI WebSockets + vendored `xterm.js` (`static/vendor/xterm/`).
- **Why:** Zero external binary dependencies (`ttyd`/`gotty`/`tmux` are not required), works offline with no CDN, gives full control over isolated exam shell profiles (`ZDOTDIR` / `--rcfile`), per-tab scratch directories, single-subscriber reconnect replay, and local command auditing for the Speed Coach.
- **Trade-off:** Loopback-only single-user security model — exposing the port exposes a host shell (see [SECURITY.md](../SECURITY.md)).

## ADR-02: Deterministic Cascaded LLM Pipeline Without LangGraph

- **Decision:** Implement the 5-stage AI generation pipeline (`app/pipeline/`) in plain async Python with direct `httpx` calls and Pydantic contracts rather than LangGraph/LangChain.
- **Why:** The flow is linear with bounded retries (Normalizer -> Builder -> Reviewer || Deterministic Gates -> Cluster Prove-Out), not an open-ended cyclic agent graph. Keeping it dependency-free avoids framework churn, keeps every call auditable in `llm_generations`, and gives full control over structured JSON output and reasoning-model token budgets.
- **Triggers to revisit:** Autonomous tool-calling Builder agents running `kubectl` inside a sandbox loop, or human-in-the-loop resumable authoring workflows across sessions.

## ADR-03: Decoupled Question Bank + Solvability Probe

- **Decision:** AI generation publishes validated scenarios to `bank_questions`; practice sessions draw independently via largest-remainder exam weighting. Before publishing, Stage E applies the scenario `solution` to the real cluster and requires 100% `PASS`.
- **Why:** Eliminates the most frustrating failure mode in generated labs — unsolvable or ambiguous tasks discovered mid-session — and lets learners practice repeatable, exam-weighted mock exams offline from the curated bank.

## ADR-04: Dual Node Provider Abstraction (Multipass + kind)

- **Decision:** Isolate all node operations behind `app/provider/` (`MultipassProvider` and `KindProvider`), speaking only logical names (`controlplane`, `node01`, `node02`).
- **Why:** macOS and Ubuntu/Debian run real `kubeadm` Multipass VMs over low-latency bridged IPs (avoiding flaky Multipass NAT `exec`), while Windows 11 WSL2 users get a reliable 3-node cluster via `kind` containers without Docker Desktop or nested virtualization. A dedicated `~/.cka-arena/kubeconfig` keeps practice strictly isolated from personal `~/.kube/config`.

## ADR-05: Deterministic L2 Clean Reset Instead of VM Snapshots

- **Decision:** Implement L2 reset as: L1 label/backup cleanup -> restore `/var/backups/cka-arena/baseline/` -> restart `containerd`/`kubelet` -> wait `Ready` -> drift check.
- **Why:** Multipass on macOS (QEMU backend) does not support VM snapshots (`The snapshots feature is not implemented on this backend`). Restoring the node file baseline is deterministic, cross-provider (works on both Multipass and `kind`), completes in ~1–2 minutes, and preserves installed addons (`metrics-server`, Envoy Gateway, `local-path-provisioner`).

## ADR-06: Local-Only Single-User Scope & 100% English Content

- **Decision:** Keep CKA Arena single-user, loopback-bound, and 100% English across UI, prompts, hints, solutions, and documentation.
- **Why:** The real CKA exam is delivered in English, so training directly in English builds exam speed and comprehension. Designing explicitly for a single local machine keeps setup simple (`./setup.sh`) and avoids building fragile multi-tenant auth around a real host shell.
