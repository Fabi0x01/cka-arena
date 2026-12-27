# LLM Generation Pipeline, Question Bank & Evaluation Contract

This document specifies how optional AI scenario generation works (`app/pipeline/`), how the persistent question bank samples exams (`app/bank.py`), and the formal grading contract executed by `app/validator.py`.

## 1. Five-Stage Cascaded Pipeline

Rather than using a heavy autonomous agent framework, CKA Arena runs a deterministic async Python pipeline with specialized LLM stages and code-level verification gates (rationale in [decisions.md](decisions.md#adr-02-deterministic-cascaded-llm-pipeline-without-langgraph)).

```mermaid
flowchart TD
    U["Studio Request\ndomains[] · difficulty · count · focus_hint"] -->|"POST /api/generate"| A
    subgraph PIPE["app/pipeline/ — async job with SSE progress"]
        A["Stage A · Normalizer (fast-path)\n→ canonical GenerationRequest"] --> B["Stage B · Builder\nSlot Planner brief + exemplar → ScenarioEnvelope"]
        B --> D["Stage D · Deterministic Gates + Dedup (no LLM)\nYAML/JSON · security · ordering · scratch dry-run · similarity"]
        D -->|error| B
        D -->|ok| C["Stage C · Reviewer (fail-closed)\nrubric: fairness, exam voice, Copy-Tokens, solution"]
        C -->|needs patch / error| B
        C -->|ok| E["Stage E · Cluster Prove-Out\n1. Apply setup in probe namespace\n2. Sanity: >=50% check weight MUST fail\n3. Solvability Probe: consecutive full PASS\n4. Cleanup + leak check"]
        E -->|content failure| B
        E -->|ok| V["Stage V · Blind-Solve Verification\n(auto on hardcore & boss_fight)\ncandidate-only prompt → probe"]
        V -->|blind failure| B
    end
    V -->|pass| BANK[("bank_questions\nstate: published")]
    E -->|exam_standard pass| BANK
    B -->|budget exhausted| DRAFT["bank_questions\nstate: draft (quarantined)"]
```

### Stage Responsibilities

All LLM stages share the **single unified model** configured in **Settings -> AI provider**.

- **Stage A — Normalizer:** Converts free-form `focus_hint` text into a structured `GenerationRequest` (English constraints, valid subtopics, normalized difficulty). Already-structured requests without a `focus_hint` skip the LLM call (fast-path).
- **Stage B — Builder:** Uses the **Slot Planner** (`app/planner.py`) to assign coverage gaps, avoid recent titles/archetypes, and select a neutral business namespace. Injects the **archetype brief** (`app/curriculum.py`), per-slot difficulty (`slot_plan.difficulty`), causal incident blueprint (for `boss_fight`), live cluster topology, and a published same-domain exemplar.
- **Stage D — Deterministic Gates & Similarity Dedup (code only):** Validates Pydantic schema, parsed YAML **and** JSON manifests (`containers`, `initContainers`, `ephemeralContainers` image whitelist, no `:latest`, no `privileged`/`hostPID`/`hostIPC`, safe `hostPath`), forbidden verbs/flags (`exec`, `debug`, `run`, `--kubeconfig`, `--context`), protected `kube-system` mutations, node-verb cleanup (`drain`/`cordon` require `destructive: true` + `uncordon`, `taint` requires untaint), `setup.commands` ordering (runs before `setup.manifests`, no `rollout status`/`wait`), prohibition of `-f -` (commands run without stdin), `archetype_alignment_errors()`, server dry-run in an existing scratch namespace (catching real admission errors like `requests > limits` even when the scenario namespace doesn't exist yet), numeric band clamping, and structural/token similarity deduplication against already-published scenarios.
- **Stage C — Reviewer (fail-closed, 1 retry):** Audits clarity, blind completeness, fairness, resulting-state checks, exam voice, backticked `copy_tokens`, and whether `solution` satisfies every check. Transient exceptions retry once and fail closed (never auto-approve). Any successful **solver-repair** re-runs Stage C before publishing.
- **Stage E — Cluster Prove-Out (code only):**
  1. Applies `setup` (in an ephemeral probe namespace for namespace-scoped scenarios, or under the exclusive probe lock for node/cluster-scoped tasks).
  2. **Sanity check:** Verifies that **at least 50% of check weight FAILS** right after setup (rejects trivial scenarios).
  3. **Solvability Probe:** Applies `solution` and requires **strict consecutive all-PASS** rounds (`2` consecutive rounds for runtime checks; oscillating 2-of-3 rounds are rejected).
  4. Distinguishes **infrastructure errors** (`ERROR`, retried without burning the LLM repair budget) from **content errors** (returned per-call via `ProbeOutcome` with zero shared mutable state across concurrent slots). Setup/apply failures without a check report go straight back to the Builder; check failures invoke **solver-repair** followed by mandatory re-review.
- **Stage V — Blind-Solve Verification (auto on `hardcore` & `boss_fight`):** Uses the same configured LLM as an independent blind candidate seeing **only** candidate-visible prompt fields, topology, and initial `observable_cluster_resources` (never `checks`, `solution`, `hints`, or `reference_solution`). Its solution is safety-checked and probed live against the real checks; failures feed exact ambiguities back to the Builder. Control explicitly with `blind_verify` on `/api/generate` or `--blind-verify` / `--no-blind-verify` on `python -m app.pipeline eval` (which defaults to non-publishing unless `--publish` is passed).

### Concurrency & Reasoning Models

- One generation job runs at a time (coordinated via `ClusterLease`).
- Up to 3 Builders run in parallel (`asyncio.Semaphore(3)`).
- Purely namespace-scoped probes run up to 2 concurrently (`asyncio.Semaphore(2)`); `node_commands`, cluster-scoped, or `destructive` probes acquire the exclusive lock.
- Reasoning-capable models receive generous token limits for structured JSON output and route fast vs. deep reasoning based on whether a repair requires structural reasoning (`schema`/`probe` vs. mechanical gate fixes).

## 2. Question Bank (`bank_questions`)

Generation **publishes** to the bank; practice **consumes** from the bank — producing and practicing are completely decoupled.

- **States:** `draft` (failed prove-out or quarantined) -> `probed` (passed Stage E) -> `published` (eligible for practice) -> `retired` (removed from pool with `retired_reason`).
- **Immutability:** Once `published`, a question's envelope is immutable (`envelope_hash`). Fixes create a new row linked via `supersedes_question_id`.
- **Semantic deduplication:** Normalized fingerprint of `(domain, sorted subtopics, normalized title, setup manifest hash)` prevents duplicate questions from crowding the bank.
- **Coverage grid:** 5 domains x 3 difficulties; Studio highlights cells with fewer than 3 `published` questions and provides targeted fill actions (`/api/generate/fill-gaps`, `/api/generate/fill-archetypes`, `/api/generate/archetype/{id}`).

## 3. Exam-Weight Sampling (`app/bank.py`)

`draw_exam_sample()` allocates session questions using the **largest-remainder method** over the official CNCF CKA domain weights:

- Troubleshooting: `30%`
- Cluster Architecture, Installation & Configuration: `25%`
- Services & Networking: `20%`
- Workloads & Scheduling: `15%`
- Storage: `10%`

When domains or difficulty are filtered, weights renormalize across the eligible subset. Within each cell, candidates are ordered by `(times_used ASC, random())` with no repeats per session. If a cell is empty, slots fall back proportionally and the UI preview flags the fallback.

| Session Size `N` | Raw Share (T / CA / SN / WS / ST) | Allocated Count |
| :--- | :--- | :--- |
| `15` (mock exam) | `4.5 / 3.75 / 3.0 / 2.25 / 1.5` | **5 / 4 / 3 / 2 / 1** |
| `5` (battery) | `1.5 / 1.25 / 1.0 / 0.75 / 0.5` | **2 / 1 / 1 / 1 / 0** |
| `3` (quick) | `0.9 / 0.75 / 0.6 / 0.45 / 0.3` | **1 / 1 / 1 / 0 / 0** |

## 4. Formal Evaluation Contract (`app/validator.py`)

Grading is **100% deterministic** on resulting cluster and node state — the LLM is never involved when you click **Check**.

### Per-Check Statuses

| Status | Meaning | Counts Toward Verdict? | Automatic Retry? |
| :--- | :--- | :--- | :--- |
| `PASS` | Predicate holds on the cluster/node | Yes (pass) | No |
| `FAIL` | Predicate is false due to candidate state | Yes (fail) | Never (state won't change on its own) |
| `SKIP` | Precondition missing (e.g. parent object absent) | Yes (blocks until resolved) | Re-evaluated on next Check |
| `ERROR` | Infrastructure failure (unreachable API, SSH drop, timeout) | No (invalidates round) | Retried automatically with backoff |

### Timeouts, Execution & Verdict

- **Default timeouts:** `10s` per standard check, `15s` for `node_command_*`, `20s` for `helm_release_state`, `45s` for `pod_exec_*`.
- **Negative checks (`pod_exec_must_fail`):** Must include an embedded command timeout (e.g. `curl --max-time 5`, `nc -w 3`).
- **Smart settle & parallel groups:** Before evaluation, target pods settle to a stable phase (up to 60s cap). Checks execute in parallel within groups ordered cheap -> expensive: API reads, pod checks, and node/host commands.
- **Verdict:** A task passes **all-or-nothing** when 100% of checks return `PASS`. In mock exams, partial credit uses `checks[].weight_ratio`.
- **Progressive hints:** First failed attempt shows raw cluster evidence only; `failure_hint` reveals automatically from the second failed round onward.
- **Read-only guarantee:** Checks never mutate candidate workloads. Ephemeral probe pods carry `cka-arena.io/probe: "true"` and are cleaned up with a 120s TTL.
