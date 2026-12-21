"""Practice sessions — study, weakness/speed/replay drills, blind & guided mock exams, partial credit."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid

from app import bank, cluster, config, curriculum, db, llm_client, mastery
from app.doctor import ClusterDoctor, required_addons_for_envelope
from app.models import ScenarioEnvelope
from app.scenario_engine import ScenarioEngine
from app.study import drills as study_drills, service as study_svc
from app.teardown import Teardown

VALID_MODES = ("study", "mock_exam")
VALID_VARIANTS = (
    "study",
    "weakness_drill",
    "speed_blitz",
    "mistake_replay",
    "guided_mock",
    "blind_exam",
)


class SessionError(RuntimeError):
    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def compute_item_credit(envelope: ScenarioEnvelope, report: dict) -> tuple[float, float]:
    """Return (pass_ratio 0..1, earned_weight) using per-check weight_ratio or uniform weights."""
    results = report.get("results") or []
    if report.get("infra_error"):
        return 0.0, 0.0
    if not results:
        ok = bool(report.get("all_passed"))
        return (1.0 if ok else 0.0), (float(envelope.weight) if ok else 0.0)

    ratio_map = {c.id: float(c.weight_ratio or 1.0) for c in envelope.checks}
    total_units = 0.0
    passed_units = 0.0
    for r in results:
        w = ratio_map.get(r.get("check_id", ""), 1.0)
        total_units += w
        if r.get("status") == "PASS":
            passed_units += w
    if total_units <= 0:
        return 0.0, 0.0
    pass_ratio = round(passed_units / total_units, 4)
    if bool(report.get("all_passed")):
        pass_ratio = 1.0
    earned_weight = round(float(envelope.weight) * pass_ratio, 2)
    return pass_ratio, earned_weight


def build_semantic_checklist(
    envelope: ScenarioEnvelope,
    last_check: dict | None,
    *,
    is_blind: bool = False,
) -> list[dict]:
    """Map each ScenarioEnvelope check to its live verification status and evidence."""
    result_by_id: dict[str, dict] = {}
    if not is_blind and isinstance(last_check, dict):
        for r in last_check.get("results") or []:
            cid = r.get("check_id")
            if cid:
                result_by_id[str(cid)] = r

    items: list[dict] = []
    for idx, chk in enumerate(envelope.checks):
        r = result_by_id.get(chk.id)
        status = "PENDING"
        evidence = None
        hint = None
        if not is_blind and r:
            status = str(r.get("status") or "PENDING")
            raw_ev = r.get("evidence")
            if isinstance(raw_ev, dict) and raw_ev:
                evidence = {k: v for k, v in list(raw_ev.items())[:4]}
            if status == "FAIL":
                hint = r.get("hint") or chk.failure_hint
        items.append({
            "index": idx,
            "check_id": chk.id,
            "description": chk.description,
            "check_type": chk.type,
            "weight_ratio": float(chk.weight_ratio or 1.0),
            "status": status,
            "evidence": evidence,
            "hint": hint,
        })
    return items


def _format_live_diagnosis(digest: dict, *, level: int) -> list[str]:
    """Extract concise, spoiler-free diagnostic observations from namespace_digest."""
    if not isinstance(digest, dict) or not digest:
        return []
    notes: list[str] = []
    for ns, entry in digest.items():
        if not isinstance(entry, dict):
            continue
        for pod in entry.get("pods") or []:
            if not pod.get("ready"):
                reason = pod.get("reason") or pod.get("phase") or "NotReady"
                notes.append(f"[{ns}] Pod `{pod.get('name')}` is {pod.get('phase') or 'Unknown'} (ready=False, reason={reason}).")
        for svc in entry.get("services") or []:
            if int(svc.get("ready_endpoints") or 0) == 0 and svc.get("selector"):
                notes.append(f"[{ns}] Service `{svc.get('name')}` has 0 ready endpoints (selector={svc.get('selector')}).")
        for pvc in entry.get("pvcs") or []:
            if pvc.get("phase") != "Bound":
                notes.append(f"[{ns}] PVC `{pvc.get('name')}` is {pvc.get('phase') or 'Pending'} (storageClass={pvc.get('storageClassName')}).")
        for ev in (entry.get("events") or [])[:2]:
            notes.append(f"[{ns}] Warning {ev.get('reason')} on `{ev.get('object')}`: {str(ev.get('message') or '')[:120]}")
        if level >= 2:
            for log_entry in (entry.get("pod_logs") or [])[:1]:
                tail_line = str(log_entry.get("tail") or "").splitlines()[-1][:140] if log_entry.get("tail") else ""
                if tail_line:
                    notes.append(f"[{ns}] Log `{log_entry.get('pod')}`: {tail_line}")
    return notes[:6]


class SessionService:
    def __init__(
        self,
        engine: ScenarioEngine,
        doctor: ClusterDoctor,
        terminals: object | None = None,
    ) -> None:
        self.engine = engine
        self.doctor = doctor
        self.terminals = terminals
        self._session_lock = asyncio.Lock()
        self.teardown = Teardown(engine, doctor)

    # ------------------------------------------------------------ helpers

    def _envelope(self, question_id: str) -> ScenarioEnvelope:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT envelope_json FROM bank_questions WHERE id = ?", (question_id,)
            ).fetchone()
        if not row:
            raise SessionError("question_missing", "question not found in bank", 404)
        return ScenarioEnvelope.model_validate(json.loads(row["envelope_json"]))

    def _session_row(self, session_id: str) -> dict:
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise SessionError("session_missing", "session not found", 404)
        return dict(row)

    def active_session_id(self) -> str | None:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT id FROM sessions WHERE status = 'active' ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
        return row["id"] if row else None

    def _items(self, session_id: str) -> list[dict]:
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT si.*, b.title, b.domain, b.difficulty, b.weight_pct, b.estimated_minutes,"
                " b.calibrated_minutes, b.archetype_id"
                " FROM session_items si JOIN bank_questions b ON b.id = si.bank_question_id"
                " WHERE si.session_id = ? ORDER BY si.order_index",
                (session_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def _active_item(self, session_id: str) -> dict | None:
        return next((item for item in self._items(session_id) if item["state"] == "active"), None)

    def _collect_terminal_commands(self, session_id: str, item_id: str) -> list[str]:
        if self.terminals and hasattr(self.terminals, "collect_command_history"):
            try:
                return self.terminals.collect_command_history(session_id, item_id)
            except Exception:
                return []
        return []

    def _command_history_for_item(self, item_id: str) -> list[str]:
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT command_text FROM command_audit WHERE session_item_id = ?"
                " ORDER BY ran_at ASC",
                (item_id,),
            ).fetchall()
        return [str(r["command_text"]) for r in rows]

    def _pause_item_timer(self, item: dict, now: float) -> float:
        """Accumulate active work time into active_seconds and clear last_entered_at."""
        prior = float(item.get("active_seconds") or 0.0)
        entered = item.get("last_entered_at") or (
            item.get("started_at") if item.get("state") == "active" else None
        )
        delta = max(0.0, now - float(entered)) if entered and item.get("state") == "active" else 0.0
        total_active = prior + delta
        with db.connect() as conn:
            conn.execute(
                "UPDATE session_items SET active_seconds = ?, last_entered_at = NULL WHERE id = ?",
                (round(total_active, 2), item["id"]),
            )
        return max(1.0, total_active)

    def _effective_solve_seconds(self, item: dict, now: float) -> float:
        """Compute total active seconds on an item including any currently running interval."""
        prior = float(item.get("active_seconds") or 0.0)
        entered = item.get("last_entered_at") or (
            item.get("started_at") if item.get("state") == "active" else None
        )
        delta = max(0.0, now - float(entered)) if entered and item.get("state") == "active" else 0.0
        return max(1.0, prior + delta)

    # ------------------------------------------------------------ create

    async def create(
        self,
        count: int,
        *,
        domains: list[str] | None = None,
        difficulty: str | None = None,
        mode: str = "study",
        variant: str | None = None,
        archetype_id: str | None = None,
        allow_destructive: bool | None = None,
        strict_psi: bool = False,
    ) -> dict:
        async with self._session_lock:
            return await self._create_unlocked(
                count,
                domains=domains,
                difficulty=difficulty,
                mode=mode,
                variant=variant,
                archetype_id=archetype_id,
                allow_destructive=allow_destructive,
                strict_psi=strict_psi,
            )

    async def _create_unlocked(
        self,
        count: int,
        *,
        domains: list[str] | None = None,
        difficulty: str | None = None,
        mode: str = "study",
        variant: str | None = None,
        archetype_id: str | None = None,
        allow_destructive: bool | None = None,
        strict_psi: bool = False,
    ) -> dict:
        resolved_variant = variant
        if mode not in VALID_MODES:
            if mode in VALID_VARIANTS:
                resolved_variant = mode
                mode = "mock_exam" if mode in ("guided_mock", "blind_exam") else "study"
            else:
                raise SessionError("invalid_mode", f"invalid session mode: {mode}", 422)

        if not resolved_variant:
            resolved_variant = "guided_mock" if mode == "mock_exam" else "study"
        elif resolved_variant not in VALID_VARIANTS:
            raise SessionError("invalid_mode", f"invalid session variant: {resolved_variant}", 422)
        if resolved_variant in ("guided_mock", "blind_exam"):
            mode = "mock_exam"

        active = self.active_session_id()
        if active:
            raise SessionError("session_active", f"session {active} is still active", 409)

        strategy = (
            resolved_variant
            if resolved_variant in ("weakness_drill", "speed_blitz", "mistake_replay")
            else "exam_balanced"
        )
        effective_allow_destructive = (mode == "mock_exam") if allow_destructive is None else allow_destructive
        sample = bank.draw_exam_sample(
            count,
            domains=domains,
            difficulty=difficulty,
            allow_destructive=effective_allow_destructive,
            ensure_disjoint_namespaces=(mode == "mock_exam"),
            strategy=strategy,
            archetype_id=archetype_id,
        )
        items = sample["items"]
        if not items:
            raise SessionError("bank_empty", "no published questions match this filter", 409)

        if hasattr(self.doctor, "preflight"):
            first_env = self._envelope(items[0]["id"])
            req_addons = required_addons_for_envelope(first_env)
            pf = await self.doctor.preflight(req_addons)
            if not pf.get("api_ready"):
                raise SessionError(
                    "cluster_not_ready",
                    "Cluster API (/readyz) is not ready — start the cluster first.",
                    503,
                )
            if pf.get("missing_addons"):
                names = ", ".join(a["name"] for a in pf["missing_addons"])
                raise SessionError(
                    "missing_addons",
                    f"Missing required lab addon(s): {names}. Install them in Settings → Cluster Addons.",
                    409,
                )

        session_id = f"s-{uuid.uuid4().hex[:10]}"
        now = time.time()
        total_weight = sum(int(item.get("weight_pct") or item.get("weight") or 0) for item in items)
        time_limit = 120 if mode == "mock_exam" else (25 if resolved_variant == "speed_blitz" else None)
        title_map = {
            "blind_exam": f"Blind Mock Exam ({len(items)}Q)",
            "guided_mock": f"Mock Exam ({len(items)}Q)",
            "weakness_drill": f"Weakness Drill ({len(items)}Q)",
            "speed_blitz": f"Speed Blitz ({len(items)}Q)",
            "mistake_replay": f"Mistake Replay ({len(items)}Q)",
            "study": f"Practice {len(items)}",
        }
        title = title_map.get(resolved_variant, f"Practice {len(items)}")
        contexts = getattr(config, "KUBECTL_CONTEXTS", ("cka",))
        item_ids = [f"si-{uuid.uuid4().hex[:10]}" for _ in items]
        norm_weights: dict[str, int] = {}
        if mode == "mock_exam" and len(items) >= 10:
            raw_w = [max(1, int(it.get("weight_pct") or it.get("weight") or 5)) for it in items]
            raw_sum = max(1, sum(raw_w))
            exact = [100.0 * w / raw_sum for w in raw_w]
            scaled = [max(1, int(x)) for x in exact]
            diff = 100 - sum(scaled)
            rems = sorted(range(len(items)), key=lambda i: -(exact[i] - int(exact[i])))
            idx_r = 0
            while diff != 0 and items:
                i = rems[idx_r % len(rems)]
                if diff > 0:
                    scaled[i] += 1
                    diff -= 1
                elif scaled[i] > 1:
                    scaled[i] -= 1
                    diff += 1
                idx_r += 1
            norm_weights = dict(zip(item_ids, scaled))
            total_weight = sum(scaled)

        with db.connect() as conn:
            conn.execute(
                "INSERT INTO sessions (id, title, mode, variant, difficulty_filter, domains_json,"
                " sample_json, status, started_at, total_weight, time_limit_minutes, strict_psi)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    title,
                    mode,
                    resolved_variant,
                    difficulty,
                    json.dumps(domains or []),
                    json.dumps({
                        "allocation": sample["allocation"],
                        "fallbacks": sample["fallbacks"],
                        **({"normalized_weights": norm_weights} if norm_weights else {}),
                    }),
                    "active",
                    now,
                    total_weight,
                    time_limit,
                    1 if strict_psi else 0,
                ),
            )
            for index, item in enumerate(items):
                ctx_name = contexts[index % len(contexts)] if mode == "mock_exam" else config.KUBECTL_CONTEXT
                conn.execute(
                    "INSERT INTO session_items (id, session_id, bank_question_id, order_index, state, context_name)"
                    " VALUES (?, ?, ?, ?, 'pending', ?)",
                    (item_ids[index], session_id, item["id"], index, ctx_name),
                )

        first = self._items(session_id)[0]
        try:
            await self._activate(session_id, first["id"])
        except Exception:
            with db.connect() as conn:
                conn.execute(
                    "UPDATE sessions SET status = 'aborted', ended_at = ? WHERE id = ?",
                    (time.time(), session_id),
                )
            raise
        return await self.get(session_id)

    async def _activate(self, session_id: str, item_id: str) -> None:
        session = self._session_row(session_id)
        item = next((i for i in self._items(session_id) if i["id"] == item_id), None)
        if not item:
            raise SessionError("item_missing", "session item not found", 404)
        already_mounted = bool(item.get("mounted_at"))
        is_mock = session["mode"] == "mock_exam"
        if not (is_mock and already_mounted):
            envelope = self._envelope(item["bank_question_id"])
            if hasattr(self.doctor, "preflight"):
                pf = await self.doctor.preflight(required_addons_for_envelope(envelope))
                if not pf.get("api_ready"):
                    raise SessionError(
                        "cluster_not_ready",
                        "Cluster API (/readyz) is not ready — start the cluster first.",
                        503,
                    )
                if pf.get("missing_addons"):
                    names = ", ".join(a["name"] for a in pf["missing_addons"])
                    raise SessionError(
                        "missing_addons",
                        f"Missing required lab addon(s): {names}. Install them in Settings → Cluster Addons.",
                        409,
                    )
            await self.engine.apply_setup(envelope)
            bank.record_usage(item["bank_question_id"])
            if not is_mock and hasattr(self.engine, "pool"):
                try:
                    all_items = self._items(session_id)
                    next_pending = next(
                        (
                            it for it in all_items
                            if it["state"] == "pending" and int(it["order_index"]) > int(item["order_index"])
                        ),
                        None,
                    )
                    if next_pending:
                        next_env = self._envelope(next_pending["bank_question_id"])
                        if next_env.setup.namespaces:
                            await self.engine.pool.prewarm(
                                next_env.setup.namespaces,
                                exclude=set(envelope.setup.namespaces),
                            )
                except Exception:
                    pass
        now = time.time()
        with db.connect() as conn:
            conn.execute(
                "UPDATE session_items SET state = 'active', started_at = COALESCE(started_at, ?),"
                " mounted_at = COALESCE(mounted_at, ?), last_entered_at = ? WHERE id = ?",
                (now, now, now, item_id),
            )

    def _normalized_weights(self, session: dict) -> dict[str, int]:
        try:
            raw = json.loads(session.get("sample_json") or "{}")
            nw = raw.get("normalized_weights")
            if isinstance(nw, dict):
                return {str(k): int(v) for k, v in nw.items()}
        except (ValueError, TypeError):
            pass
        return {}

    def _item_weight(self, norm_weights: dict[str, int], item: dict) -> int:
        if item["id"] in norm_weights:
            return int(norm_weights[item["id"]])
        return int(item.get("weight_pct") or 0)

    async def _verify_context_switched(self, session_id: str, item: dict) -> bool:
        ctx_name = item.get("context_name") or config.KUBECTL_CONTEXT
        cmds = self._command_history_for_item(item["id"])
        switched = any(f"use-context {ctx_name}" in c or f"use-context={ctx_name}" in c for c in cmds)
        if not switched:
            try:
                cur = await cluster.current_context()
                if cur == ctx_name:
                    switched = True
            except Exception:
                pass
        if switched and not item.get("context_switched"):
            with db.connect() as conn:
                conn.execute(
                    "UPDATE session_items SET context_switched = 1 WHERE id = ?",
                    (item["id"],),
                )
        return bool(switched or item.get("context_switched"))

    async def check_context_guard(self, session_id: str) -> dict:
        """Compare live kubectl current-context against active question's expected context."""
        session = self._session_row(session_id)
        active = self._active_item(session_id)
        if not active:
            raise SessionError("no_active_item", "no active question in this session", 409)
        expected_ctx = active.get("context_name") or config.KUBECTL_CONTEXT
        actual_ctx: str | None = None
        try:
            actual_ctx = await cluster.current_context(timeout=4)
        except Exception:
            actual_ctx = None
        matched: bool | None = (actual_ctx == expected_ctx) if actual_ctx else None
        if matched is True and not active.get("context_switched"):
            with db.connect() as conn:
                conn.execute(
                    "UPDATE session_items SET context_switched = 1 WHERE id = ?",
                    (active["id"],),
                )
        return {
            "mode": session["mode"],
            "variant": session.get("variant") or "study",
            "expected_context": expected_ctx,
            "actual_context": actual_ctx,
            "matched": matched,
            "mismatch": bool(session["mode"] == "mock_exam" and actual_ctx and actual_ctx != expected_ctx),
            "command": f"kubectl config use-context {expected_ctx}",
            "context_switched": bool(active.get("context_switched") or matched is True),
        }

    # ------------------------------------------------------------ read

    async def get(self, session_id: str) -> dict:
        session = self._session_row(session_id)
        items = self._items(session_id)
        norm_weights = self._normalized_weights(session)
        active = next((item for item in items if item["state"] == "active"), None)
        if not active:
            finished_items = [item for item in items if item["state"] in ("passed", "skipped")]
            active = finished_items[-1] if finished_items else None
        variant = session.get("variant") or ("guided_mock" if session["mode"] == "mock_exam" else "study")
        is_blind = variant == "blind_exam" and session["status"] == "active"

        active_payload = None
        if active:
            envelope = self._envelope(active["bank_question_id"])
            revealed = active["state"] in ("passed", "skipped") and not is_blind
            last_check = None
            if active.get("last_check_json") and not is_blind:
                try:
                    last_check = json.loads(active["last_check_json"])
                except ValueError:
                    last_check = None
            checked_tasks: list[int] = []
            if active.get("checked_tasks_json"):
                try:
                    checked_tasks = json.loads(active["checked_tasks_json"]) or []
                except ValueError:
                    checked_tasks = []
            ctx_name = active.get("context_name") or config.KUBECTL_CONTEXT
            ctx_cmd = f"kubectl config use-context {ctx_name}" if ctx_name else envelope.context_command
            prompt_text = re.sub(
                r"(?im)^use context:\s*.*$",
                f"Use context: {ctx_cmd}",
                envelope.prompt,
            )
            eff_weight = self._item_weight(norm_weights, active)
            arch_id = envelope.archetype_id or active.get("archetype_id")
            related_topics = (
                study_svc.topics_for_question(
                    arch_id,
                    domain=envelope.domain,
                    title=envelope.title,
                    subtopics=envelope.subtopics,
                    prompt=envelope.prompt,
                    limit=3,
                )
                if hasattr(study_svc, "topics_for_question")
                else []
            )
            primary_topic_id = related_topics[0]["id"] if related_topics else (
                study_svc.topic_id_for_archetype(arch_id) if hasattr(study_svc, "topic_id_for_archetype") else None
            )
            base_est = float(envelope.estimated_minutes or 5.0)
            cal_est = active.get("calibrated_minutes")
            eff_est = float(cal_est) if cal_est is not None else base_est
            time_calibrated = bool(cal_est is not None and abs(float(cal_est) - base_est) >= 0.1)

            current_kube_ctx: str | None = None
            ctx_mismatch = False
            if session["mode"] == "mock_exam" and session["status"] == "active":
                try:
                    current_kube_ctx = await cluster.current_context(timeout=3)
                    ctx_mismatch = bool(current_kube_ctx and ctx_name and current_kube_ctx != ctx_name)
                except Exception:
                    current_kube_ctx = None

            active_payload = {
                "item_id": active["id"],
                "bank_question_id": active["bank_question_id"],
                "order_index": active["order_index"],
                "item_state": active["state"],
                "attempts": active["attempts"],
                "flagged": bool(active.get("flagged")),
                "mounted": bool(active.get("mounted_at")),
                "earned_weight": float(active.get("earned_weight") or 0.0),
                "check_pass_ratio": float(active.get("check_pass_ratio") or 0.0),
                "notes_text": active.get("notes_text") or "",
                "checked_tasks": checked_tasks,
                "checklist": build_semantic_checklist(envelope, last_check, is_blind=is_blind),
                "hints_used": int(active.get("hints_used") or 0),
                "passed_at": active["passed_at"],
                "started_at": active["started_at"],
                "active_seconds": float(active.get("active_seconds") or 0.0),
                "last_entered_at": active.get("last_entered_at"),
                "context_name": ctx_name,
                "context_switched": bool(active.get("context_switched")),
                "current_kube_context": current_kube_ctx,
                "context_mismatch": ctx_mismatch,
                "last_check": last_check,
                "envelope": {
                    "id": envelope.id,
                    "title": envelope.title,
                    "domain": envelope.domain,
                    "difficulty": envelope.difficulty,
                    "weight": eff_weight,
                    "estimated_minutes": eff_est,
                    "base_estimated_minutes": base_est,
                    "calibrated_minutes": float(cal_est) if cal_est is not None else None,
                    "time_calibrated": time_calibrated,
                    "context_command": ctx_cmd,
                    "ssh_target": envelope.ssh_target,
                    "destructive": envelope.destructive,
                    "archetype_id": arch_id,
                    "codex_topic_id": primary_topic_id,
                    "related_topics": related_topics,
                    "prompt": prompt_text,
                    "copy_tokens": envelope.copy_tokens,
                    "docs_links": [link.model_dump() for link in envelope.docs_links],
                    "hints_count": 3,
                    "check_descriptions": [
                        {"id": check.id, "description": check.description}
                        for check in envelope.checks
                    ],
                    "reference_solution": envelope.reference_solution if revealed else None,
                    "fast_solution_commands": envelope.fast_solution_commands if revealed else [],
                },
            }

        total_weight = int(session.get("total_weight") or 0) or sum(
            self._item_weight(norm_weights, i) for i in items
        )
        return {
            "session": {
                "id": session["id"],
                "title": session["title"],
                "mode": session["mode"],
                "variant": variant,
                "strict_psi": bool(session.get("strict_psi")),
                "status": session["status"],
                "started_at": session["started_at"],
                "finished_at": session["finished_at"],
                "time_limit_minutes": session.get("time_limit_minutes"),
                "total_weight": total_weight,
                "counts": {
                    "total": len(items),
                    "passed": sum(1 for item in items if item["state"] == "passed"),
                    "skipped": sum(1 for item in items if item["state"] == "skipped"),
                    "pending": sum(1 for item in items if item["state"] == "pending"),
                    "active": sum(1 for item in items if item["state"] == "active"),
                    "mounted": sum(1 for item in items if item.get("mounted_at")),
                    "flagged": sum(1 for item in items if item.get("flagged")),
                },
            },
            "items": [
                {
                    "id": item["id"],
                    "bank_question_id": item["bank_question_id"],
                    "order_index": item["order_index"],
                    "state": item["state"],
                    "flagged": bool(item.get("flagged")),
                    "mounted": bool(item.get("mounted_at")),
                    "title": item["title"],
                    "domain": item["domain"],
                    "difficulty": item["difficulty"],
                    "weight": self._item_weight(norm_weights, item),
                    "earned_weight": float(item.get("earned_weight") or 0.0),
                    "check_pass_ratio": float(item.get("check_pass_ratio") or 0.0),
                    "estimated_minutes": (
                        float(item["calibrated_minutes"])
                        if item.get("calibrated_minutes") is not None
                        else item["estimated_minutes"]
                    ),
                    "attempts": item["attempts"],
                    "started_at": item["started_at"],
                    "active_seconds": float(item.get("active_seconds") or 0.0),
                }
                for item in items
            ],
            "active": active_payload,
        }

    # ------------------------------------------------------------ actions

    async def check(self, session_id: str) -> dict:
        async with self._session_lock:
            return await self._check_unlocked(session_id)

    async def _check_unlocked(self, session_id: str) -> dict:
        session = self._session_row(session_id)
        if session.get("variant") == "blind_exam":
            raise SessionError(
                "blind_exam",
                "Immediate Check is disabled during Blind Mock Exam — click Finish / Submit Exam to grade all tasks.",
                409,
            )
        active = self._active_item(session_id)
        if not active:
            raise SessionError("no_active_item", "no active question in this session", 409)
        self._collect_terminal_commands(session_id, active["id"])
        ctx_guard = await self.check_context_guard(session_id)
        envelope = self._envelope(active["bank_question_id"])
        report = await self.engine.run_checks(envelope)
        now = time.time()
        passed_now = bool(report["all_passed"] and not report["infra_error"])
        norm_weights = self._normalized_weights(session)
        eff_weight = self._item_weight(norm_weights, active)
        pass_ratio, earned_weight = compute_item_credit(envelope, report)
        if active["id"] in norm_weights:
            earned_weight = round(eff_weight * pass_ratio, 2)
        new_attempts = int(active["attempts"] or 0) + (0 if report.get("infra_error") else 1)

        try:
            existing_checked = set(json.loads(active.get("checked_tasks_json") or "[]") or [])
        except ValueError:
            existing_checked = set()
        pass_map = {
            r.get("check_id"): r.get("status") == "PASS"
            for r in (report.get("results") or [])
            if r.get("check_id")
        }
        for idx, chk in enumerate(envelope.checks):
            if pass_map.get(chk.id):
                existing_checked.add(idx)

        with db.connect() as conn:
            conn.execute(
                "INSERT INTO check_runs (id, session_item_id, ran_at, all_passed, duration_ms,"
                " results_json) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    f"cr-{uuid.uuid4().hex[:10]}",
                    active["id"],
                    report["ran_at"],
                    1 if report["all_passed"] else 0,
                    report["duration_ms"],
                    json.dumps(report["results"]),
                ),
            )
            conn.execute(
                "UPDATE session_items SET attempts = ?, last_check_json = ?,"
                " check_pass_ratio = ?, earned_weight = ?, checked_tasks_json = ? WHERE id = ?",
                (
                    new_attempts,
                    json.dumps(report),
                    pass_ratio,
                    earned_weight,
                    json.dumps(sorted(existing_checked)),
                    active["id"],
                ),
            )
            if passed_now:
                conn.execute(
                    "UPDATE session_items SET state = 'passed', passed_at = ? WHERE id = ?",
                    (now, active["id"]),
                )

        if passed_now:
            solve_s = self._pause_item_timer(active, now)
            bank.record_pass(active["bank_question_id"], solve_s, first_try=(new_attempts <= 1))
            arch_id = (
                envelope.archetype_id
                or active.get("archetype_id")
                or curriculum.infer_archetype_id(
                    envelope.domain, envelope.title, envelope.subtopics, envelope.id
                )
            )
            mastery.record_outcome(
                arch_id,
                envelope.domain,
                passed=True,
                first_try=(new_attempts <= 1),
                solve_seconds=solve_s,
                estimated_minutes=envelope.estimated_minutes,
                pass_ratio=1.0,
            )
            target_s = max(60.0, float(envelope.estimated_minutes or 5.0) * 60.0)
            if solve_s > target_s * 1.25:
                try:
                    topic_id = study_svc.topic_id_for_archetype(arch_id)
                    study_drills.create_mistake_drill_card(
                        envelope,
                        [r for r in (report.get("results") or []) if r.get("status") == "FAIL"],
                        self._command_history_for_item(active["id"]),
                        topic_id=topic_id,
                    )
                except Exception:
                    pass
        elif not report.get("infra_error") and new_attempts >= 2:
            try:
                arch_id = envelope.archetype_id or active.get("archetype_id")
                topic_id = study_svc.topic_id_for_archetype(arch_id)
                study_drills.create_mistake_drill_card(
                    envelope,
                    [r for r in (report.get("results") or []) if r.get("status") == "FAIL"],
                    self._command_history_for_item(active["id"]),
                    topic_id=topic_id,
                )
            except Exception:
                pass
        session_payload = await self.get(session_id)
        return {"report": report, "session": session_payload, "context_guard": ctx_guard}

    async def skip(self, session_id: str) -> dict:
        session = self._session_row(session_id)
        active = self._active_item(session_id)
        if not active:
            raise SessionError("no_active_item", "no active question in this session", 409)
        self._collect_terminal_commands(session_id, active["id"])
        envelope = self._envelope(active["bank_question_id"])
        if session["mode"] != "mock_exam":
            await self.engine.cleanup(envelope)
        now = time.time()
        solve_s = self._pause_item_timer(active, now)
        arch_id = (
            envelope.archetype_id
            or active.get("archetype_id")
            or curriculum.infer_archetype_id(
                envelope.domain, envelope.title, envelope.subtopics, envelope.id
            )
        )
        mastery.record_outcome(
            arch_id,
            envelope.domain,
            passed=False,
            first_try=False,
            solve_seconds=solve_s,
            estimated_minutes=envelope.estimated_minutes,
            pass_ratio=float(active.get("check_pass_ratio") or 0.0),
        )
        try:
            topic_id = study_svc.topic_id_for_archetype(arch_id)
            study_drills.create_mistake_drill_card(
                envelope,
                [],
                self._command_history_for_item(active["id"]),
                topic_id=topic_id,
            )
        except Exception:
            pass
        with db.connect() as conn:
            conn.execute("UPDATE session_items SET state = 'skipped' WHERE id = ?", (active["id"],))
        return await self.get(session_id)

    async def retire_active(
        self,
        session_id: str,
        reason: str = "reported by user",
        *,
        reason_code: str = "other",
    ) -> dict:
        async with self._session_lock:
            return await self._retire_active_unlocked(session_id, reason, reason_code=reason_code)

    async def _retire_active_unlocked(
        self,
        session_id: str,
        reason: str = "reported by user",
        *,
        reason_code: str = "other",
    ) -> dict:
        active = self._active_item(session_id)
        if not active:
            raise SessionError("no_active_item", "no active question in this session", 409)
        self._pause_item_timer(active, time.time())
        envelope = self._envelope(active["bank_question_id"])
        await self.engine.cleanup(envelope)
        full_reason = f"[{reason_code}] {reason}".strip() if reason_code else reason
        bank.retire_question(active["bank_question_id"], reason=full_reason)
        bank.record_feedback(
            active["bank_question_id"],
            reason_code,
            reason,
            archetype_id=envelope.archetype_id or active.get("archetype_id"),
        )
        with db.connect() as conn:
            conn.execute("UPDATE session_items SET state = 'skipped' WHERE id = ?", (active["id"],))
        return await self.get(session_id)

    async def toggle_flag(self, session_id: str, item_id: str) -> dict:
        self._session_row(session_id)
        items = self._items(session_id)
        target = next((i for i in items if i["id"] == item_id), None)
        if not target:
            raise SessionError("item_missing", "session item not found", 404)
        new_val = 0 if target.get("flagged") else 1
        with db.connect() as conn:
            conn.execute("UPDATE session_items SET flagged = ? WHERE id = ?", (new_val, item_id))
        return await self.get(session_id)

    async def select_item(self, session_id: str, item_id: str) -> dict:
        async with self._session_lock:
            return await self._select_item_unlocked(session_id, item_id)

    async def _select_item_unlocked(self, session_id: str, item_id: str) -> dict:
        session = self._session_row(session_id)
        if session["mode"] != "mock_exam":
            raise SessionError("mode_disallowed", "free navigation is only enabled in mock_exam mode", 409)
        items = self._items(session_id)
        target = next((i for i in items if i["id"] == item_id), None)
        if not target:
            raise SessionError("item_missing", "session item not found", 404)
        current = self._active_item(session_id)
        if current and current["id"] == item_id:
            return await self.get(session_id)
        if current:
            self._collect_terminal_commands(session_id, current["id"])
            self._pause_item_timer(current, time.time())
            # Non-destructive mock navigation: preserve mounted cluster changes until reset/finish
            with db.connect() as conn:
                conn.execute("UPDATE session_items SET state = 'pending' WHERE id = ?", (current["id"],))
        await self._activate(session_id, item_id)
        return await self.get(session_id)

    def update_item_state(
        self,
        session_id: str,
        item_id: str,
        *,
        notes_text: str | None = None,
        checked_tasks: list[int] | None = None,
    ) -> dict:
        self._session_row(session_id)
        items = self._items(session_id)
        if not any(i["id"] == item_id for i in items):
            raise SessionError("item_missing", "session item not found", 404)
        with db.connect() as conn:
            if notes_text is not None:
                conn.execute(
                    "UPDATE session_items SET notes_text = ? WHERE id = ?",
                    (notes_text[:4000], item_id),
                )
            if checked_tasks is not None:
                conn.execute(
                    "UPDATE session_items SET checked_tasks_json = ? WHERE id = ?",
                    (json.dumps(sorted({int(x) for x in checked_tasks})), item_id),
                )
        return {"ok": True}

    def _failed_checks_for_item(self, active: dict) -> list[dict]:
        raw = active.get("last_check_json")
        if not raw:
            return []
        try:
            report = json.loads(raw) or {}
        except ValueError:
            return []
        return [r for r in (report.get("results") or []) if r.get("status") == "FAIL"]

    def get_hint(self, session_id: str, level: int = 1) -> dict:
        session = self._session_row(session_id)
        if session.get("variant") == "blind_exam":
            raise SessionError("blind_exam", "Hints are disabled during Blind Mock Exam.", 409)
        active = self._active_item(session_id)
        if not active:
            raise SessionError("no_active_item", "no active question in this session", 409)
        self._collect_terminal_commands(session_id, active["id"])
        recent_cmds = self._command_history_for_item(active["id"])[-8:]
        failed_checks = self._failed_checks_for_item(active)
        envelope = self._envelope(active["bank_question_id"])
        lvl = max(1, min(3, int(level)))
        failed_summary = [
            f"{c.get('description', 'Check')}: {json.dumps(c.get('evidence', {}))[:120]}"
            for c in failed_checks[:2]
        ]

        if lvl == 1:
            style = "socratic"
            base = (
                envelope.hints[0]
                if len(envelope.hints) >= 1 and envelope.hints[0]
                else (
                    f"Inspect resources in namespace(s) {', '.join(envelope.setup.namespaces or ['default'])} "
                    "using `k get all`, `k describe`, and check Pod events."
                )
            )
            obs_parts: list[str] = []
            if failed_checks:
                fc = failed_checks[0]
                obs_parts.append(f"Failing check right now: {fc.get('description', 'resource state')}.")
            if recent_cmds:
                if not any("describe" in c or "logs" in c or "events" in c for c in recent_cmds):
                    obs_parts.append(
                        "You have not run `k describe` or `k logs` yet — what event or condition explains the current state?"
                    )
            else:
                obs_parts.append("Before changing anything, which inspection command (`get`/`describe`) verifies the current cluster state?")
            text = f"{base}\n" + " ".join(obs_parts) if obs_parts else base
        elif lvl == 2:
            style = "faded"
            if len(envelope.hints) >= 2 and envelope.hints[1]:
                base2 = envelope.hints[1]
            else:
                doc_hint = envelope.docs_links[0].url if envelope.docs_links else "https://kubernetes.io/docs/"
                first_check_hint = next((c.get("hint") for c in failed_checks if c.get("hint")), "") or next(
                    (c.failure_hint for c in envelope.checks if c.failure_hint), ""
                )
                base2 = first_check_hint or f"Review official docs ({doc_hint}) for subtopics: {', '.join(envelope.subtopics)}."
            faded_lines: list[str] = []
            for cmd in (envelope.fast_solution_commands or [])[:2]:
                faded = study_drills.make_faded_command(cmd)
                faded_lines.append(faded["template"])
            text = base2 + ("\nFaded skeleton: " + " | ".join(faded_lines) if faded_lines else "")
        else:
            style = "canonical"
            fast = (
                "\nFast CLI: " + " && ".join(envelope.fast_solution_commands)
                if envelope.fast_solution_commands
                else ""
            )
            coach = mastery.analyze_command_efficiency(recent_cmds, envelope, float(active.get("active_seconds") or 0.0))
            tip = f"\nSpeed note: {coach['tips'][0]}" if coach.get("tips") else ""
            text = (envelope.reference_solution or "Check solution manifests/commands.") + fast + tip

        new_used = max(int(active.get("hints_used") or 0), lvl)
        with db.connect() as conn:
            conn.execute("UPDATE session_items SET hints_used = ? WHERE id = ?", (new_used, active["id"]))
        return {
            "level": lvl,
            "style": style,
            "hint": text,
            "hints_used": new_used,
            "failed_checks_summary": failed_summary,
            "llm_powered": False,
        }

    async def get_hint_async(self, session_id: str, level: int = 1) -> dict:
        """Async wrapper adding live cluster diagnostics and optional Level-1 LLM Socratic guidance."""
        payload = self.get_hint(session_id, level=level)
        active = self._active_item(session_id)
        if not active:
            return payload
        envelope = self._envelope(active["bank_question_id"])

        live_digest: dict = {}
        if hasattr(self.engine, "namespace_digest") and envelope.setup.namespaces:
            try:
                live_digest = await asyncio.wait_for(
                    self.engine.namespace_digest(envelope.setup.namespaces),
                    timeout=4.0,
                )
            except Exception:
                live_digest = {}

        live_diagnostics = _format_live_diagnosis(live_digest, level=int(payload["level"]))
        payload["live_diagnostics"] = live_diagnostics
        payload["live_digest"] = live_digest
        if live_diagnostics and int(payload["level"]) in (1, 2):
            diag_block = "\n".join(f"- {line}" for line in live_diagnostics)
            payload["hint"] = f"{payload['hint']}\n\nLive cluster state:\n{diag_block}"

        if int(payload["level"]) != 1:
            return payload
        client = llm_client.LLMClient()
        if not client.is_configured():
            return payload
        recent_cmds = self._command_history_for_item(active["id"])[-6:]
        failed = self._failed_checks_for_item(active)
        if not recent_cmds and not failed and not live_diagnostics:
            return payload
        try:
            prompt_msg = (
                f"Task: {envelope.title}\n"
                f"Subtopics: {', '.join(envelope.subtopics)}\n"
                f"Recent commands typed by candidate: {recent_cmds}\n"
                f"Live cluster observations: {live_diagnostics[:4]}\n"
                f"Failed check descriptions/evidence: {[{k: c.get(k) for k in ('description', 'evidence')} for c in failed[:2]]}\n\n"
                "Write ONE concise Socratic guiding question (max 2 short sentences) helping the candidate spot what to inspect or verify next. "
                "NEVER reveal YAML blocks, final commands, or the answer."
            )
            reply, _meta = await asyncio.wait_for(
                client.complete(
                    [
                        {"role": "system", "content": "You are a Socratic Kubernetes CKA coach. Ask focused diagnostic questions without spoiling answers."},
                        {"role": "user", "content": prompt_msg},
                    ],
                    role="flash",
                    max_tokens=160,
                ),
                timeout=5.0,
            )
            cleaned = reply.strip()
            if cleaned:
                payload["hint"] = f"{payload['hint']}\nSocratic coach: {cleaned}"
                payload["llm_powered"] = True
        except Exception:
            pass
        finally:
            await client.aclose()
        return payload

    def get_postmortem(self, session_id: str, item_id: str) -> dict:
        session = self._session_row(session_id)
        items = self._items(session_id)
        item = next((i for i in items if i["id"] == item_id), None)
        if not item:
            raise SessionError("item_missing", "session item not found", 404)
        envelope = self._envelope(item["bank_question_id"])
        is_blind_active = session.get("variant") == "blind_exam" and session["status"] == "active"
        if is_blind_active:
            raise SessionError("blind_exam", "Post-mortem unlocks after finishing Blind Mock Exam.", 409)
        cmds = self._command_history_for_item(item_id)
        ref_end = float(item.get("passed_at") or session.get("finished_at") or time.time())
        solve_s = self._effective_solve_seconds(item, ref_end)
        coach = mastery.analyze_command_efficiency(cmds, envelope, solve_s)
        with db.connect() as conn:
            auto_card = conn.execute(
                "SELECT id FROM custom_drill_cards WHERE id = ?",
                (f"custom:{envelope.id}",),
            ).fetchone()
        return {
            "item_id": item_id,
            "title": envelope.title,
            "domain": envelope.domain,
            "reference_solution": envelope.reference_solution,
            "fast_solution_commands": envelope.fast_solution_commands,
            "solution_manifests": envelope.solution.manifests,
            "solution_commands": envelope.solution.commands,
            "coach": coach,
            "auto_drill_queued": bool(auto_card),
        }

    async def reset(self, session_id: str) -> dict:
        active = self._active_item(session_id)
        if not active:
            raise SessionError("no_active_item", "no active question in this session", 409)
        envelope = self._envelope(active["bank_question_id"])
        await self.engine.cleanup(envelope)
        await self.engine.apply_setup(envelope)
        now = time.time()
        with db.connect() as conn:
            conn.execute(
                "UPDATE session_items SET started_at = ?, mounted_at = ?, last_entered_at = ?,"
                " active_seconds = 0, last_check_json = NULL WHERE id = ?",
                (now, now, now, active["id"]),
            )
        return await self.get(session_id)

    async def next(self, session_id: str) -> dict:
        async with self._session_lock:
            return await self._next_unlocked(session_id)

    async def _next_unlocked(self, session_id: str) -> dict:
        session = self._session_row(session_id)
        current = self._active_item(session_id)
        if not current:
            finished_items = [
                item for item in self._items(session_id) if item["state"] in ("passed", "skipped")
            ]
            current = finished_items[-1] if finished_items else None
        if current and current["state"] not in ("passed", "skipped") and session["mode"] != "mock_exam":
            raise SessionError("item_not_done", "validate or skip the current question first", 409)
        prev_order = int(current["order_index"]) if current else -1
        was_active = bool(current and current["state"] == "active")
        if current:
            self._collect_terminal_commands(session_id, current["id"])
            if session["mode"] != "mock_exam":
                envelope = self._envelope(current["bank_question_id"])
                await self.engine.cleanup(envelope)
            if was_active:
                self._pause_item_timer(current, time.time())
                with db.connect() as conn:
                    conn.execute("UPDATE session_items SET state = 'pending' WHERE id = ?", (current["id"],))

        pending = [item for item in self._items(session_id) if item["state"] == "pending"]
        after = [item for item in pending if int(item["order_index"]) > prev_order]
        if after:
            nxt = after[0]
        elif session["mode"] != "mock_exam" and pending:
            nxt = pending[0]
        else:
            nxt = None

        if nxt is None:
            if session["mode"] == "mock_exam" and was_active and current:
                with db.connect() as conn:
                    conn.execute(
                        "UPDATE session_items SET state = 'active', last_entered_at = ? WHERE id = ?",
                        (time.time(), current["id"]),
                    )
            session_data = await self.get(session_id)
            return {"finished": True, "session": session_data}
        await self._activate(session_id, nxt["id"])
        session_data = await self.get(session_id)
        return {"finished": False, "session": session_data}

    async def prev(self, session_id: str) -> dict:
        session = self._session_row(session_id)
        if session["mode"] != "mock_exam":
            raise SessionError("mode_disallowed", "backward navigation is only enabled in mock_exam mode", 409)
        items = self._items(session_id)
        current = self._active_item(session_id)
        cur_idx = int(current["order_index"]) if current else len(items) - 1
        target_idx = max(0, cur_idx - 1)
        if target_idx == cur_idx and current:
            return {"session": await self.get(session_id)}
        target = next((it for it in items if int(it["order_index"]) == target_idx), None)
        if not target:
            raise SessionError("item_missing", "previous session item not found", 404)
        return {"session": await self.select_item(session_id, target["id"])}

    def history(self, limit: int = 20) -> list[dict]:
        """Return finished sessions sorted newest first for Exam Review & Readiness history."""
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT s.id, s.title, s.mode, s.variant, s.started_at, s.finished_at,"
                " s.total_weight, COALESCE(s.earned_weight_exact, s.earned_weight) AS earned_weight,"
                " COUNT(si.id) AS item_count,"
                " SUM(CASE WHEN si.state = 'passed' THEN 1 ELSE 0 END) AS passed_count"
                " FROM sessions s LEFT JOIN session_items si ON si.session_id = s.id"
                " WHERE s.status = 'finished'"
                " GROUP BY s.id ORDER BY s.finished_at DESC LIMIT ?",
                (max(1, min(100, int(limit))),),
            ).fetchall()
        out: list[dict] = []
        for r in rows:
            tw = max(1, int(r["total_weight"] or 0))
            ew = float(r["earned_weight"] or 0.0)
            score_pct = round(100.0 * ew / tw, 1)
            started = float(r["started_at"] or 0.0)
            finished = float(r["finished_at"] or started)
            out.append({
                "id": r["id"],
                "title": r["title"],
                "mode": r["mode"],
                "variant": r["variant"] or ("guided_mock" if r["mode"] == "mock_exam" else "study"),
                "started_at": started,
                "finished_at": finished,
                "duration_minutes": round(max(0.0, finished - started) / 60.0, 1),
                "total_weight": int(r["total_weight"] or 0),
                "earned_weight": round(ew, 1),
                "score_pct": score_pct,
                "passed_exam": score_pct >= 66.0,
                "item_count": int(r["item_count"] or 0),
                "passed_count": int(r["passed_count"] or 0),
            })
        return out

    def review(self, session_id: str) -> dict:
        """Detailed post-exam review with per-item check assertions, timing, and reference solutions."""
        session = self._session_row(session_id)
        variant = session.get("variant") or ("guided_mock" if session["mode"] == "mock_exam" else "study")
        if variant == "blind_exam" and session["status"] == "active":
            raise SessionError("blind_exam", "Exam review unlocks after finishing the Blind Mock Exam.", 409)
        items = self._items(session_id)
        norm_weights = self._normalized_weights(session)
        per_domain: dict[str, dict] = {}
        detailed_items: list[dict] = []
        total_weight = 0
        earned_weight = 0.0

        for it in items:
            envelope = self._envelope(it["bank_question_id"])
            w = self._item_weight(norm_weights, it)
            total_weight += w
            ew = float(it.get("earned_weight") or 0.0)
            if it["state"] == "passed" and ew <= 0:
                ew = float(w)
            earned_weight += ew
            bucket = per_domain.setdefault(
                it["domain"], {"total": 0, "passed": 0, "weight": 0, "earned_weight": 0.0}
            )
            bucket["total"] += 1
            bucket["weight"] += w
            bucket["earned_weight"] = round(bucket["earned_weight"] + ew, 2)
            if it["state"] == "passed":
                bucket["passed"] += 1

            check_report = {}
            if it.get("last_check_json"):
                try:
                    check_report = json.loads(it["last_check_json"]) or {}
                except ValueError:
                    check_report = {}
            cmds = self._command_history_for_item(it["id"])
            ref_end = float(it.get("passed_at") or session.get("finished_at") or time.time())
            solve_s = self._effective_solve_seconds(it, ref_end)
            coach = mastery.analyze_command_efficiency(cmds, envelope, solve_s)
            arch_id = envelope.archetype_id or it.get("archetype_id")
            related_topics = (
                study_svc.topics_for_question(
                    arch_id,
                    domain=envelope.domain,
                    title=envelope.title,
                    subtopics=envelope.subtopics,
                    prompt=envelope.prompt,
                    limit=3,
                )
                if hasattr(study_svc, "topics_for_question")
                else []
            )
            primary_topic_id = related_topics[0]["id"] if related_topics else (
                study_svc.topic_id_for_archetype(arch_id) if hasattr(study_svc, "topic_id_for_archetype") else None
            )
            detailed_items.append({
                "item_id": it["id"],
                "order_index": it["order_index"],
                "bank_question_id": it["bank_question_id"],
                "title": envelope.title,
                "domain": envelope.domain,
                "difficulty": envelope.difficulty,
                "archetype_id": arch_id,
                "codex_topic_id": primary_topic_id,
                "related_topics": related_topics,
                "weight": w,
                "earned_weight": round(ew, 2),
                "pass_ratio": float(it.get("check_pass_ratio") or (1.0 if it["state"] == "passed" else 0.0)),
                "state": it["state"],
                "flagged": bool(it.get("flagged")),
                "estimated_minutes": envelope.estimated_minutes,
                "active_seconds": round(solve_s, 1),
                "context_name": it.get("context_name") or config.KUBECTL_CONTEXT,
                "context_switched": bool(it.get("context_switched")),
                "check_results": check_report.get("results") or [],
                "reference_solution": envelope.reference_solution,
                "fast_solution_commands": envelope.fast_solution_commands,
                "solution_commands": envelope.solution.commands,
                "coach": coach,
            })

        passed_n = sum(1 for i in items if i["state"] == "passed")
        score_pct = round(100.0 * earned_weight / max(1, total_weight), 1)
        started = float(session["started_at"] or 0.0)
        finished = float(session.get("finished_at") or started)
        return {
            "session_id": session_id,
            "title": session["title"],
            "mode": session["mode"],
            "variant": variant,
            "status": session["status"],
            "summary": {
                "total": len(items),
                "passed": passed_n,
                "skipped": sum(1 for i in items if i["state"] == "skipped"),
                "accuracy_pct": round(100 * passed_n / max(1, len(items))),
                "total_weight": total_weight,
                "earned_weight": round(earned_weight, 1),
                "score_pct": score_pct,
                "passed_exam": score_pct >= 66.0,
                "duration_minutes": round(max(0.0, finished - started) / 60.0, 1),
                "per_domain": per_domain,
            },
            "items": detailed_items,
        }

    async def finish(self, session_id: str, *, reset: str = "fast") -> dict:
        async with self._session_lock:
            return await self._finish_unlocked(session_id, reset=reset)

    async def _finish_unlocked(self, session_id: str, *, reset: str = "fast") -> dict:
        session = self._session_row(session_id)
        if session["status"] == "finished":
            raise SessionError("session_finished", "session already finished", 409)

        items = self._items(session_id)
        active = self._active_item(session_id)
        if active:
            self._collect_terminal_commands(session_id, active["id"])

        now = time.time()
        variant = session.get("variant") or ("guided_mock" if session["mode"] == "mock_exam" else "study")

        norm_weights = self._normalized_weights(session)

        # In mock_exam, grade every mounted non-passed/non-skipped item live BEFORE cleaning up cluster!
        if session["mode"] == "mock_exam":
            for it in items:
                if it["state"] in ("passed", "skipped") or not it.get("mounted_at"):
                    continue
                await self._verify_context_switched(session_id, it)
                envelope = self._envelope(it["bank_question_id"])
                report = await self.engine.run_checks(envelope)
                passed_now = bool(report["all_passed"] and not report["infra_error"])
                pass_ratio, earned_w = compute_item_credit(envelope, report)
                eff_w = self._item_weight(norm_weights, it)
                if it["id"] in norm_weights:
                    earned_w = round(eff_w * pass_ratio, 2)
                attempts = int(it["attempts"] or 0) + (0 if report.get("infra_error") else 1)
                solve_s = self._pause_item_timer(it, now)
                with db.connect() as conn:
                    conn.execute(
                        "INSERT INTO check_runs (id, session_item_id, ran_at, all_passed, duration_ms,"
                        " results_json) VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            f"cr-{uuid.uuid4().hex[:10]}",
                            it["id"],
                            report.get("ran_at", now),
                            1 if passed_now else 0,
                            int(report.get("duration_ms") or 0),
                            json.dumps(report.get("results") or []),
                        ),
                    )
                    conn.execute(
                        "UPDATE session_items SET attempts = ?, last_check_json = ?,"
                        " check_pass_ratio = ?, earned_weight = ?,"
                        " state = ?, passed_at = COALESCE(passed_at, ?) WHERE id = ?",
                        (
                            attempts,
                            json.dumps(report),
                            pass_ratio,
                            earned_w,
                            "passed" if passed_now else "skipped",
                            now if passed_now else None,
                            it["id"],
                        ),
                    )
                if passed_now:
                    bank.record_pass(it["bank_question_id"], solve_s, first_try=True)
                arch_id = (
                    envelope.archetype_id
                    or it.get("archetype_id")
                    or curriculum.infer_archetype_id(
                        envelope.domain, envelope.title, envelope.subtopics, envelope.id
                    )
                )
                mastery.record_outcome(
                    arch_id,
                    envelope.domain,
                    passed=passed_now,
                    first_try=passed_now,
                    solve_seconds=solve_s,
                    estimated_minutes=envelope.estimated_minutes,
                    pass_ratio=pass_ratio,
                )
            items = self._items(session_id)
        elif active:
            self._pause_item_timer(active, now)

        has_destructive = False
        for it in items:
            try:
                env = self._envelope(it["bank_question_id"])
                if env.destructive:
                    has_destructive = True
                if it.get("mounted_at") or it["state"] == "active":
                    await self.engine.cleanup(env)
            except Exception:
                pass

        if reset == "baseline" or has_destructive:
            cleanup = await self.teardown.reset_clean()
        else:
            cleanup = await self.teardown.cleanup_session()

        passed = [item for item in items if item["state"] == "passed"]
        skipped = [item for item in items if item["state"] == "skipped"]
        per_domain: dict[str, dict] = {}
        item_breakdown: list[dict] = []
        total_weight = 0
        earned_weight = 0.0

        for item in items:
            w = self._item_weight(norm_weights, item)
            total_weight += w
            ew = float(item.get("earned_weight") or 0.0)
            if item["state"] == "passed" and ew <= 0:
                ew = float(w)
            earned_weight += ew
            bucket = per_domain.setdefault(
                item["domain"], {"total": 0, "passed": 0, "weight": 0, "earned_weight": 0.0}
            )
            bucket["total"] += 1
            bucket["weight"] += w
            bucket["earned_weight"] = round(bucket["earned_weight"] + ew, 2)
            if item["state"] == "passed":
                bucket["passed"] += 1
            item_breakdown.append({
                "item_id": item["id"],
                "title": item["title"],
                "domain": item["domain"],
                "weight": w,
                "earned_weight": round(ew, 2),
                "pass_ratio": float(item.get("check_pass_ratio") or (1.0 if item["state"] == "passed" else 0.0)),
                "state": item["state"],
                "flagged": bool(item.get("flagged")),
            })

        earned_rounded = round(earned_weight, 1)
        score_pct = round(100 * earned_weight / max(1, total_weight))
        with db.connect() as conn:
            conn.execute(
                "UPDATE sessions SET status = 'finished', finished_at = ?, total_weight = ?,"
                " earned_weight = ?, earned_weight_exact = ? WHERE id = ?",
                (now, total_weight, earned_rounded, round(earned_weight, 4), session_id),
            )

        first_try = sum(1 for item in passed if (item["attempts"] or 0) <= 1)
        return {
            "session_id": session_id,
            "mode": session["mode"],
            "variant": variant,
            "summary": {
                "total": len(items),
                "passed": len(passed),
                "skipped": len(skipped),
                "first_try_passes": first_try,
                "accuracy_pct": round(100 * len(passed) / max(1, len(items))),
                "total_weight": total_weight,
                "earned_weight": earned_rounded,
                "score_pct": score_pct,
                "passed_exam": score_pct >= 66,
                "duration_minutes": round((now - session["started_at"]) / 60, 1),
                "per_domain": per_domain,
                "items": item_breakdown,
            },
            "cleanup": cleanup,
        }
