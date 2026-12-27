"""GenerationPipeline v3 Orchestrator — Request Normalizer → Planner → Builder → Gates → Reviewer → Prober."""

from __future__ import annotations

import asyncio
import json
import platform
import shlex
import sqlite3
import time
import uuid
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app import bank, cluster, commands, config, curriculum, db, planner, provider
from app.doctor import ClusterDoctor
from app.events import EventBroker
from app.llm_client import LLMClient
from app.models import DIFFICULTIES, DOMAINS, ScenarioEnvelope, SolutionSpec
from app.pipeline.gates import (
    BLOCKLIST,
    _references_missing_local_file,
    _uses_stdin_filename,
    clamp_band_scalars,
    consistency_errors,
    enrich_defaults,
    extract_json,
    host_path_errors,
    namespace_errors,
    param_errors,
    tier_band_errors,
    validate_gates,
)
from app.pipeline.prober import ProbeOutcome, ScenarioProber
from app.pipeline.prompts import (
    _HARD_EXAMPLE,
    ARCHITECT_SYSTEM,
    BLIND_SOLVER_SYSTEM,
    BUILDER_MAX_TOKENS,
    BUILDER_SYSTEM,
    HARD_TIER_ADDENDUM,
    NORMALIZER_MAX_TOKENS,
    NORMALIZER_SYSTEM,
    POLISH_SYSTEM,
    REPAIR_SYSTEM,
    REVIEW_MAX_TOKENS,
    REVIEWER_SYSTEM,
    band_text,
    repair_cycles_text,
    tier_budget,
)
from app.scenario_engine import ScenarioEngine

JSON_SNIPPET_LIMIT = 4000


class GenerateRequest(BaseModel):
    domains: list[str] = Field(default_factory=lambda: list(DOMAINS))
    subtopics: list[str] = Field(default_factory=list)
    difficulty: str = "exam_standard"
    count: int = Field(default=3, ge=1, le=15)
    focus_hint: str | None = None
    target_archetype_id: str | None = None
    target_archetypes: list[str] | None = None
    blind_verify: bool | None = None


class GenerationRequestModel(BaseModel):
    domains: list[str]
    subtopics: list[str] = []
    difficulty: str
    count: int
    constraints: list[str] = []
    blind_verify: bool | None = None


class JobActiveError(RuntimeError):
    pass


class GenerationPipeline:
    def __init__(
        self,
        client: LLMClient,
        broker: EventBroker,
        engine: ScenarioEngine,
        doctor: ClusterDoctor,
    ) -> None:
        self.client = client
        self.broker = broker
        self.doctor = doctor
        self.prober = ScenarioProber(engine)
        self._active_job: dict | None = None
        self._job: dict | None = None
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._last_review_report: dict | None = None
        self._slot_quality: dict[int, tuple[int | None, dict | None]] = {}

    @property
    def engine(self) -> ScenarioEngine:
        return self.prober.engine

    @engine.setter
    def engine(self, value: ScenarioEngine) -> None:
        self.prober.engine = value

    # ------------------------------------------------------------ job control

    async def start(self, request: GenerateRequest) -> str:
        async with self._lock:
            if self._active_job:
                raise JobActiveError(self._active_job["id"])
            job_id = uuid.uuid4().hex[:12]
            self._active_job = {
                "id": job_id,
                "request": request.model_dump(),
                "generation_request_id": f"gen-{uuid.uuid4().hex[:10]}",
                "started_at": time.time(),
            }
            self._job = {
                "id": job_id,
                "request": request.model_dump(),
                "status": "running",
                "started_at": time.time(),
                "finished_at": None,
                "total": request.count,
                "current": {
                    "stage": "queued",
                    "detail": "job accepted",
                    "scenario": None,
                    "updated_at": time.time(),
                },
                "scenarios": {},
                "published": [],
                "quarantined": 0,
                "attempted": 0,
                "error": None,
                "duration_s": None,
            }
        self._task = asyncio.create_task(self._run(job_id, request))
        return job_id

    async def start_for_archetype(
        self, archetype_id: str, *, difficulty: str | None = None
    ) -> str:
        arch = curriculum.ARCHETYPES_BY_ID.get(archetype_id)
        if not arch:
            raise ValueError(f"unknown archetype: {archetype_id}")
        diff = difficulty if (difficulty and difficulty in DIFFICULTIES) else arch.difficulties[0]
        return await self.start(
            GenerateRequest(
                domains=[arch.domain],
                subtopics=list(arch.subtopics),
                difficulty=diff,
                count=1,
                focus_hint=f"focus on {arch.id}: {', '.join(arch.subtopics)}",
                target_archetype_id=arch.id,
            )
        )

    async def start_fill_gaps(self, max_count: int = 5) -> dict:
        """Pick the lowest-covered (domain, difficulty) cell in the 5x3 grid and generate a batch."""
        cov = {(c["domain"], c["difficulty"]): int(c["published"]) for c in bank.coverage()}
        avail = await self._addons_available()
        best_score = None
        best_diff = "exam_standard"
        scored_domains: list[tuple[int, str]] = []
        for diff in ("exam_standard", "hardcore", "boss_fight"):
            total_empty = 0
            per_dom: list[tuple[int, str]] = []
            for dom in DOMAINS:
                if curriculum.eligible_archetypes(dom, diff, avail):
                    val = cov.get((dom, diff), 0)
                    per_dom.append((val, dom))
                    if val == 0:
                        total_empty += 1
            if not per_dom:
                continue
            min_val = min(v for v, _ in per_dom)
            rank = (min_val, -total_empty, 0 if diff == "hardcore" else 1)
            if best_score is None or rank < best_score:
                best_score = rank
                best_diff = diff
                scored_domains = sorted(per_dom)

        chosen_domains = [dom for _v, dom in scored_domains[:max(1, min(5, max_count))]] or list(DOMAINS)
        count = max(1, min(max_count, len(chosen_domains)))
        job_id = await self.start(
            GenerateRequest(domains=chosen_domains, difficulty=best_diff, count=count)
        )
        return {"job_id": job_id, "difficulty": best_diff, "domains": chosen_domains, "count": count}

    async def start_fill_archetypes(self, max_count: int = 8) -> dict:
        """Generate 1 scenario for each curriculum archetype that currently has 0 published questions."""
        avail = await self._addons_available()
        with db.connect() as conn:
            covered = {
                r["archetype_id"]
                for r in conn.execute(
                    "SELECT DISTINCT archetype_id FROM bank_questions"
                    " WHERE state = 'published' AND archetype_id IS NOT NULL AND archetype_id != ''"
                ).fetchall()
            }
        missing = [
            arch for arch in curriculum.ARCHETYPES
            if arch.id not in covered
            and not arch.destructive
            and all(req in avail for req in arch.requires_addons)
        ]
        selected = missing[: max(1, min(15, max_count))]
        if not selected:
            # Fall back to standard gap fill if all non-destructive eligible archetypes are covered
            return await self.start_fill_gaps(max_count=min(5, max_count))
        diff = selected[0].difficulties[0] if selected[0].difficulties else "exam_standard"
        domains = list(dict.fromkeys(a.domain for a in selected))
        target_ids = [a.id for a in selected]
        job_id = await self.start(
            GenerateRequest(
                domains=domains,
                difficulty=diff,
                count=len(target_ids),
                focus_hint="cover missing curriculum archetypes",
                target_archetypes=target_ids,
            )
        )
        return {
            "job_id": job_id,
            "missing_total": len(missing),
            "target_archetypes": target_ids,
            "count": len(target_ids),
        }

    async def cancel(self) -> bool:
        if not self._active_job or not self._task or self._task.done():
            return False
        self._task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(self._task), timeout=5.0)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
            pass
        return True

    def recover_interrupted_jobs(self) -> int:
        try:
            with db.connect() as conn:
                cur = conn.execute(
                    "UPDATE generation_requests SET status = 'aborted' WHERE status = 'running'"
                )
            return cur.rowcount
        except Exception:
            return 0

    def snapshot(self) -> dict | None:
        return self._job

    @property
    def active_job_id(self) -> str | None:
        return self._active_job["id"] if self._active_job else None

    @property
    def active_request_id(self) -> str | None:
        return self._active_job["generation_request_id"] if self._active_job else None

    def _update(
        self,
        job_id: str | None,
        stage: str,
        detail: str,
        *,
        scenario: int | None = None,
        total: int | None = None,
        status: str | None = None,
        question_id: str | None = None,
    ) -> None:
        if not job_id:
            return
        payload = {
            "job_id": job_id,
            "stage": stage,
            "detail": detail,
            "scenario": scenario,
            "total": total,
            "status": status,
            "question_id": question_id,
            "ts": time.time(),
        }
        job = self._job
        if job and job["id"] == job_id:
            job["current"] = {
                "stage": stage,
                "detail": detail,
                "scenario": scenario,
                "updated_at": time.time(),
            }
            if scenario is not None:
                row = job["scenarios"].setdefault(
                    str(scenario),
                    {
                        "index": scenario,
                        "status": "running",
                        "stage": stage,
                        "detail": detail,
                        "attempts": 0,
                        "question_id": None,
                    },
                )
                row["stage"] = stage
                row["detail"] = detail
                if detail.startswith("builder attempt"):
                    try:
                        row["attempts"] = int(detail.split()[2].split("/")[0])
                    except (IndexError, ValueError):
                        pass
                if status:
                    row["status"] = status
                if question_id:
                    row["question_id"] = question_id
        self.broker.publish("generation.progress", payload)

    # ------------------------------------------------------------ main run

    async def _run(self, job_id: str, request: GenerateRequest) -> None:
        started = time.monotonic()
        request_id = self._active_job["generation_request_id"]
        published: list[str] = []
        attempted = 0
        job = self._job

        async def heartbeat() -> None:
            while True:
                await asyncio.sleep(4)
                if not self._job or self._job["id"] != job_id or self._job["status"] != "running":
                    return
                self.broker.publish(
                    "generation.heartbeat",
                    {
                        "job_id": job_id,
                        "elapsed_s": round(time.monotonic() - started, 1),
                        "current": self._job["current"],
                        "published": len(published),
                        "quarantined": self._job["quarantined"],
                        "attempted": attempted,
                        "scenarios": self._job["scenarios"],
                    },
                )

        hb = asyncio.create_task(heartbeat())
        try:
            self._db_request(request_id, request, "running")
            self._update(job_id, "A", "normalizing request & planning curriculum slots")
            normalized = await self._normalize(request)
            try:
                raw_addons = await self.doctor.addons()
            except Exception:
                raw_addons = []
            topology = await self._topology(raw_addons=raw_addons)
            avail_addons = self._extract_available_addons(raw_addons)
            slots = planner.plan_slots(
                domains=normalized.domains,
                difficulty=normalized.difficulty,
                count=normalized.count,
                constraints=normalized.constraints,
                available_addons=avail_addons,
                coverage_cells=bank.coverage(),
                recent_rows=bank.recent_published(40),
                seed=job_id,
                target_archetype_id=request.target_archetype_id,
                target_archetypes=request.target_archetypes,
                feedback_pitfalls=bank.recent_feedback_pitfalls(),
            )
            self._slot_quality.clear()
            self._update(
                job_id,
                "A",
                f"planned {len(slots)} slot(s): {', '.join(s.archetype.id for s in slots)}"[:120],
            )

            semaphore = asyncio.Semaphore(3)
            llm_ready = self.client.is_configured()

            async def run_slot(slot_plan: planner.SlotPlan) -> None:
                nonlocal attempted
                index = slot_plan.slot_index
                scenario = index + 1
                async with semaphore:
                    attempted += 1
                    job["attempted"] = attempted
                    meta = {
                        "strategy": "blueprint_v3",
                        "archetype_id": slot_plan.archetype.id,
                        "incident_id": slot_plan.incident.id if slot_plan.incident else None,
                        "namespace": slot_plan.namespace,
                    }
                    last_candidate: ScenarioEnvelope | None = None
                    if llm_ready:
                        envelope, error, last_candidate = await self._build_one(
                            job_id, normalized, topology, slot_plan
                        )
                    else:
                        envelope, error, last_candidate = None, "no AI provider configured", None

                if envelope is None:
                    job["quarantined"] += 1
                    if last_candidate is not None:
                        bank.publish_question(
                            last_candidate,
                            source="llm",
                            state="draft",
                            probe_result={"error": error[:1000]},
                            generator_meta=meta,
                        )
                    self._update(
                        job_id,
                        "X",
                        f"quarantined (draft): {error}",
                        scenario=scenario,
                        total=normalized.count,
                        status="quarantined",
                    )
                    return

                q_score, q_report = self._slot_quality.pop(index, (None, None))
                result = bank.publish_question(
                    envelope,
                    source="llm",
                    state="published",
                    generator_meta=meta,
                    quality_score=q_score,
                    quality_report=q_report,
                    enforce_quality_gate=True,
                )
                if result.get("quarantined_by_gate"):
                    job["quarantined"] += 1
                    gate_info = result.get("quality_gate") or {}
                    reason = "; ".join(gate_info.get("blockers") or [f"score {result.get('quality_score')} < {bank.LLM_MIN_QUALITY_SCORE}"])
                    self._update(
                        job_id,
                        "X",
                        f"quarantined by quality gate (Q:{result.get('quality_score')}): {reason[:220]}",
                        scenario=scenario,
                        total=normalized.count,
                        status="quarantined",
                        question_id=result["id"],
                    )
                    return
                if result.get("created") is False:
                    job["quarantined"] += 1
                    self._update(
                        job_id,
                        "X",
                        f"duplicate of existing question {result['id']}",
                        scenario=scenario,
                        total=normalized.count,
                        status="quarantined",
                        question_id=result["id"],
                    )
                    return
                eff_q = result.get("quality_score", q_score)
                published.append(result["id"])
                job["published"] = published
                sc_entry = job["scenarios"].get(str(scenario))
                if isinstance(sc_entry, dict) and eff_q is not None:
                    sc_entry["quality_score"] = eff_q
                self._update(
                    job_id,
                    "publish",
                    f"published {result['id']}" + (f" (Q:{eff_q})" if eff_q is not None else ""),
                    scenario=scenario,
                    total=normalized.count,
                    status="published",
                    question_id=result["id"],
                )

            await asyncio.gather(*(run_slot(sp) for sp in slots))

            duration = round(time.monotonic() - started, 1)
            self._db_request(request_id, request, "done", attempted, len(published))
            job.update(
                status="done",
                finished_at=time.time(),
                duration_s=duration,
                published=published,
                attempted=attempted,
            )
            self._update(job_id, "done", f"published {len(published)}/{attempted} in {duration}s")
            self.broker.publish(
                "generation.done",
                {
                    "job_id": job_id,
                    "ok": True,
                    "published": published,
                    "quarantined": job["quarantined"],
                    "duration_s": duration,
                    "job": self.snapshot(),
                },
            )
        except asyncio.CancelledError:
            duration = round(time.monotonic() - started, 1)
            self._db_request(request_id, request, "cancelled", attempted, len(published))
            job.update(
                status="error",
                finished_at=time.time(),
                error="cancelled by user",
                duration_s=duration,
            )
            self._update(job_id, "error", "generation cancelled by user")
            self.broker.publish(
                "generation.done",
                {"job_id": job_id, "ok": False, "error": "cancelled by user", "job": self.snapshot()},
            )
            raise
        except Exception as exc:
            self._db_request(request_id, request, "error", attempted, len(published))
            job.update(
                status="error",
                finished_at=time.time(),
                error=str(exc)[:300],
                duration_s=round(time.monotonic() - started, 1),
            )
            self._update(job_id, "error", f"pipeline failed: {str(exc)[:300]}")
            self.broker.publish(
                "generation.done",
                {"job_id": job_id, "ok": False, "error": str(exc)[:300], "job": self.snapshot()},
            )
        finally:
            hb.cancel()
            self._active_job = None
            self._task = None

    # ------------------------------------------------------------ curation: reprobe & repair

    async def reprobe_question(self, question_id: str) -> dict:
        row = bank.get_question(question_id)
        if not row or not row.get("envelope"):
            raise ValueError("question not found")
        env = ScenarioEnvelope.model_validate(row["envelope"])
        self._enrich_defaults(env)
        gates = await self._gates(env)
        if gates:
            err = "gates: " + " | ".join(gates)[:500]
            bank.update_after_probe(question_id, env, state="draft", probe_result={"error": err})
            return {"ok": False, "state": "draft", "error": err}
        ok, detail, _kind = await self._probe_retry(env, job_id=None, scenario=1, total=1)
        if ok:
            bank.update_after_probe(
                question_id,
                env,
                state="published",
                probe_result={"ok": True},
                enforce_quality_gate=True,
            )
            updated = bank.get_question(question_id)
            if updated and updated.get("state") == "draft":
                err_msg = updated.get("probe_error") or "quarantined by quality gate"
                return {"ok": False, "state": "draft", "error": err_msg}
            return {"ok": True, "state": "published", "error": None}
        bank.update_after_probe(question_id, env, state="draft", probe_result={"error": detail[:800]})
        return {"ok": False, "state": "draft", "error": detail}

    async def polish_question(self, question_id: str) -> dict:
        """Upgrade an existing question to schema v1.2, run Reviewer C v2 + gates + live probe."""
        row = bank.get_question(question_id)
        if not row or not row.get("envelope"):
            raise ValueError("question not found")
        env = ScenarioEnvelope.model_validate(row["envelope"])
        self._enrich_defaults(env)

        user_payload = json.dumps({"envelope": env.model_dump()}, ensure_ascii=False)
        text, meta = await self.client.complete(
            [{"role": "system", "content": POLISH_SYSTEM}, {"role": "user", "content": user_payload}],
            role="main",
            temperature=0.2,
            max_tokens=BUILDER_MAX_TOKENS,
            json_mode=True,
        )
        self._db_generation("P", meta, f"polish:{question_id}", text, "ok")
        data = extract_json(text)
        merged = env.model_dump()
        for k in (
            "schema_version", "prompt", "copy_tokens", "docs_links",
            "hints", "fast_solution_commands", "reference_solution", "checks",
        ):
            if k in data and data[k] not in (None, [], ""):
                merged[k] = data[k]
        merged["schema_version"] = "1.2"
        polished = ScenarioEnvelope.model_validate(merged)
        self._enrich_defaults(polished)
        self._clamp_band_scalars(polished)
        arch = curriculum.ARCHETYPES_BY_ID.get(polished.archetype_id or "")
        gate_errs = await validate_gates(polished, archetype=arch, require_pedagogy=True)
        if gate_errs:
            return {"ok": False, "error": "gates: " + " | ".join(gate_errs)[:400]}
        verdict, issues, _rev_meta, q_report = await self._review(polished, polished.difficulty)
        if verdict == "review_error":
            return {"ok": False, "error": f"review error: {issues[0] if issues else 'reviewer failed'}"}
        q_report = q_report or {}
        q_score = q_report.get("quality_score")
        probe_out = await self._probe_retry_detailed(polished, job_id=None, scenario=1, total=1)
        if not probe_out.ok:
            return {"ok": False, "error": f"probe: {probe_out.detail[:400]}", "quality_score": q_score}
        bank.update_after_probe(
            question_id,
            polished,
            state="published",
            probe_result={"ok": True},
            quality_score=q_score,
            quality_report=q_report or None,
            enforce_quality_gate=True,
        )
        updated = bank.get_question(question_id)
        if updated and updated.get("state") == "draft":
            return {
                "ok": False,
                "state": "draft",
                "error": updated.get("probe_error") or "quarantined by quality gate",
                "quality_score": updated.get("quality_score", q_score),
            }
        return {
            "ok": True,
            "question_id": question_id,
            "quality_score": (updated or {}).get("quality_score", q_score),
            "verdict": verdict,
            "issues": issues,
        }

    async def repair_question(self, question_id: str) -> dict:
        row = bank.get_question(question_id)
        if not row or not row.get("envelope"):
            raise ValueError("question not found")
        env = ScenarioEnvelope.model_validate(row["envelope"])
        self._enrich_defaults(env)
        prev_err = (row.get("probe_result") or {}).get("error") or "solvability check failed"
        probe_out = await self._probe_retry_detailed(env, job_id=None, scenario=1, total=1)
        if probe_out.ok:
            bank.update_after_probe(
                question_id,
                env,
                state="published",
                probe_result={"ok": True},
                enforce_quality_gate=True,
            )
            updated = bank.get_question(question_id)
            if updated and updated.get("state") == "draft":
                return {"ok": False, "state": "draft", "error": updated.get("probe_error") or "quarantined by quality gate"}
            return {"ok": True, "state": "published", "error": None}
        detail = probe_out.detail or prev_err
        cur_report = probe_out.report
        cur_digest = probe_out.digest
        for deep in (False, True):
            if cur_report is None:
                break
            repaired = await self._repair(
                env,
                detail,
                deep=deep,
                report=cur_report,
                digest=cur_digest,
            )
            if not repaired:
                continue
            self._enrich_defaults(repaired)
            if await self._gates(repaired):
                continue
            probe_out2 = await self._probe_retry_detailed(repaired, job_id=None, scenario=1, total=1)
            if probe_out2.ok:
                verdict, issues, _rmeta, q_report = await self._review(repaired, repaired.difficulty)
                q_report = q_report or {}
                q_score = q_report.get("quality_score")
                if verdict == "review_error" or (q_report.get("blockers")) or (q_score is not None and int(q_score) < 80):
                    detail = f"post-repair review rejected: {'; '.join(issues) or verdict}"
                    break
                bank.update_after_probe(
                    question_id,
                    repaired,
                    state="published",
                    probe_result={"ok": True},
                    quality_score=q_score,
                    quality_report=q_report or None,
                    enforce_quality_gate=True,
                )
                updated = bank.get_question(question_id)
                if updated and updated.get("state") == "draft":
                    return {"ok": False, "state": "draft", "error": updated.get("probe_error") or "quarantined by quality gate"}
                return {"ok": True, "state": "published", "error": None}
            detail = probe_out2.detail
            cur_report = probe_out2.report
            cur_digest = probe_out2.digest
            env = repaired
        bank.update_after_probe(question_id, env, state="draft", probe_result={"error": detail[:800]})
        return {"ok": False, "state": "draft", "error": detail}

    # ------------------------------------------------------------ stage A + topology

    async def _normalize(self, request: GenerateRequest) -> GenerationRequestModel:
        fallback = GenerationRequestModel(
            domains=[d for d in request.domains if d in DOMAINS] or list(DOMAINS),
            subtopics=request.subtopics,
            difficulty=request.difficulty if request.difficulty in DIFFICULTIES else "exam_standard",
            count=request.count,
            constraints=[request.focus_hint] if request.focus_hint else [],
            blind_verify=request.blind_verify,
        )
        if (
            not request.focus_hint
            and request.difficulty in DIFFICULTIES
            and request.domains
            and all(d in DOMAINS for d in request.domains)
        ):
            return fallback

        user = json.dumps(
            {
                "domains": request.domains,
                "subtopics": request.subtopics,
                "difficulty": request.difficulty,
                "count": request.count,
                "focus_hint": request.focus_hint or "",
            },
            ensure_ascii=False,
        )
        try:
            text, meta = await self.client.complete(
                [{"role": "system", "content": NORMALIZER_SYSTEM}, {"role": "user", "content": user}],
                temperature=0.0,
                max_tokens=NORMALIZER_MAX_TOKENS,
                json_mode=True,
            )
            self._db_generation("A", meta, user, text, "ok", job_id=self.active_job_id)
            data = extract_json(text)
            model = GenerationRequestModel.model_validate(data)
            model.domains = [d for d in model.domains if d in DOMAINS] or fallback.domains
            if model.difficulty not in DIFFICULTIES:
                model.difficulty = fallback.difficulty
            model.count = max(1, min(15, int(model.count)))
            model.blind_verify = request.blind_verify
            return model
        except Exception as exc:
            self._db_generation(
                "A", {"provider": "-", "model": "-"}, user, "", "fallback",
                str(exc)[:300], job_id=self.active_job_id,
            )
            return fallback

    async def _topology(self, *, raw_addons: list[dict] | None = None) -> str:
        nodes = await cluster.get_nodes()
        version = await self._k8s_version()
        addons_list = raw_addons if raw_addons is not None else await self.doctor.addons()
        addons = [f"{a['name']}={a['status']}" for a in addons_list]
        node_lines = "\n".join(
            f"- {n['name']} (ready={n['ready']}, internalIP={n['internal_ip']})" for n in nodes
        ) or "- controlplane, node01, node02"
        return (
            f"Kubernetes: {version} (kubeadm, {platform.machine()}, {provider.get().name}, containerd)\n"
            f"Nodes:\n{node_lines}\n"
            f"kubectl context: {config.KUBECTL_CONTEXT}\n"
            f"Addons: {', '.join(addons)}"
        )

    async def _k8s_version(self) -> str:
        res = await cluster.kubectl(["version", "-o", "json"], timeout=10)
        if res.ok:
            try:
                data = json.loads(res.out)
                return data.get("serverVersion", {}).get("gitVersion", "v1.37.0")
            except ValueError:
                pass
        return "v1.37.0"

    @staticmethod
    def _extract_available_addons(addons: list[dict]) -> set[str]:
        available: set[str] = set()
        for addon in addons:
            if addon.get("status") != "present":
                continue
            name = (addon.get("name") or "").lower()
            if "gateway" in name:
                available.add("gateway")
            elif "helm" in name:
                available.add("helm")
            elif "etcdctl" in name:
                available.add("etcdctl")
            elif "metrics" in name:
                available.add("metrics-server")
            elif "local-path" in name or "local_path" in name or "storage" in name:
                available.add("local-path")
            elif "network" in name or "weave" in name or "calico" in name:
                available.add("network-policy")
                available.add("network_policy")
        return available

    async def _addons_available(self) -> set[str]:
        try:
            addons = await self.doctor.addons()
        except Exception:
            return set()
        return self._extract_available_addons(addons)

    # ------------------------------------------------------------ stages B/D/C/E

    def _trim_messages(self, messages: list[dict[str, str]], max_len: int = 8) -> list[dict[str, str]]:
        if len(messages) <= max_len:
            return messages
        return messages[:2] + messages[-(max_len - 2):]

    @staticmethod
    def _should_blind_verify(request: GenerationRequestModel, slot_difficulty: str) -> bool:
        if request.blind_verify is not None:
            return bool(request.blind_verify)
        return slot_difficulty in ("hardcore", "boss_fight")

    def _find_similar_safe(self, envelope: ScenarioEnvelope) -> dict | None:
        try:
            return bank.find_similar_published(envelope)
        except sqlite3.OperationalError:
            return None

    async def _build_one(
        self,
        job_id: str,
        request: GenerationRequestModel,
        topology: str,
        slot_plan: planner.SlotPlan,
    ) -> tuple[ScenarioEnvelope | None, str, ScenarioEnvelope | None]:
        index = slot_plan.slot_index
        slot_difficulty = slot_plan.difficulty or request.difficulty
        namespaces_hint = [slot_plan.namespace]
        if slot_plan.secondary_namespace:
            namespaces_hint.append(slot_plan.secondary_namespace)

        slot_brief: dict[str, Any] = {
            "assigned_domain": slot_plan.domain,
            "assigned_archetype": slot_plan.archetype.id,
            "subtopics": list(slot_plan.archetype.subtopics),
            "difficulty": slot_difficulty,
            "assigned_namespaces": namespaces_hint,
            "constraints": request.constraints,
            "guidance": slot_plan.archetype.guidance,
            "required_kinds": list(slot_plan.archetype.required_kinds),
            "required_check_types": list(slot_plan.archetype.required_check_types),
            "destructive": slot_plan.archetype.destructive,
            "avoid_titles_already_in_bank": slot_plan.avoid_titles,
        }
        if slot_plan.avoid_setups:
            slot_brief["avoid_anti_patterns"] = slot_plan.avoid_setups
        if slot_plan.learned_pitfalls:
            slot_brief["learned_user_pitfalls"] = slot_plan.learned_pitfalls
        if slot_plan.incident:
            slot_brief["boss_fight_causal_incident"] = {
                "id": slot_plan.incident.id,
                "theme": slot_plan.incident.title_theme,
                "blueprint": slot_plan.incident.guidance,
            }

        # Run Architect (B1) only for boss_fight to cut tokens & latency on standard/hardcore slots
        if slot_difficulty == "boss_fight" and "complete" not in getattr(self.client, "__dict__", {}):
            arch_bp = await self._architect(job_id, topology, slot_brief, request, difficulty=slot_difficulty)
            if arch_bp:
                slot_brief["architect_blueprint"] = arch_bp

        system = (
            BUILDER_SYSTEM
            .replace("{{TOPOLOGY}}", topology)
            .replace("{{DIFFICULTY}}", slot_difficulty)
            .replace("{{BAND}}", band_text(slot_difficulty))
            .replace("{{SLOT_BRIEF}}", json.dumps(slot_brief, indent=1, ensure_ascii=False))
            .replace("{{FEW_SHOT}}", slot_plan.example_json or _HARD_EXAMPLE)
        )
        if slot_difficulty in ("hardcore", "boss_fight"):
            system += HARD_TIER_ADDENDUM

        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": "Generate the assigned scenario envelope now."},
        ]
        last_error = "no attempt"
        last_candidate: ScenarioEnvelope | None = None
        review_cycles = 0
        correction_cycles = 0
        repairs_done = 0
        hard_tier = slot_difficulty in ("hardcore", "boss_fight")
        max_attempts, correction_limit = tier_budget(slot_difficulty)
        failure_kind = ""

        for attempt in range(max_attempts):
            deep = attempt > 0 and (
                failure_kind in ("schema", "probe", "blind_verify") or (hard_tier and attempt > 2)
            )
            self._update(
                job_id,
                "B",
                f"builder attempt {attempt + 1}/{max_attempts} · {slot_plan.archetype.id} · {slot_difficulty} · thinking {'on' if deep else 'off'}",
                scenario=index + 1,
                total=request.count,
            )
            try:
                text, meta = await self.client.complete(
                    self._trim_messages(messages),
                    temperature=0.6 if attempt == 0 else 0.3,
                    max_tokens=BUILDER_MAX_TOKENS,
                    json_mode=True,
                    deep=deep,
                )
            except Exception as exc:
                last_error = f"LLM: {str(exc)[:240]}"
                self._db_generation(
                    "B", {"provider": "-", "model": "-"}, "", "", "error", last_error, job_id=job_id
                )
                await asyncio.sleep(1)
                continue

            self._db_generation("B", meta, slot_plan.archetype.id, text, "ok", job_id=job_id)
            self._update(
                job_id,
                "B",
                f"builder returned {len(text)} chars",
                scenario=index + 1,
                total=request.count,
            )

            try:
                data = extract_json(text)
                envelope = ScenarioEnvelope.model_validate(data)
            except (ValueError, ValidationError) as exc:
                last_error = f"schema: {str(exc)[:400]}"
                failure_kind = "schema"
                messages.append({"role": "assistant", "content": text[:12000]})
                messages.append({
                    "role": "user",
                    "content": (
                        f"Your previous output failed JSON/Pydantic validation: {last_error}. "
                        "Return ONLY the corrected JSON."
                    ),
                })
                continue

            envelope.difficulty = slot_difficulty
            self._enrich_defaults(envelope, slot_plan)
            last_candidate = envelope
            clamped = self._clamp_band_scalars(envelope)
            if clamped:
                self._update(
                    job_id,
                    "D",
                    "band clamp: " + ", ".join(clamped),
                    scenario=index + 1,
                    total=request.count,
                )

            self._update(
                job_id,
                "D",
                "running static + archetype + dry-run gates (setup & solution)",
                scenario=index + 1,
                total=request.count,
            )
            gate_errors = await self._gates(envelope, archetype=slot_plan.archetype)
            if gate_errors:
                self._update(
                    job_id,
                    "D",
                    f"gates rejected: {gate_errors[0][:360]}",
                    scenario=index + 1,
                    total=request.count,
                )
                correction_cycles += 1
                failure_kind = "gates"
                last_error = "gates: " + " | ".join(gate_errors)[:500]
                if correction_cycles > correction_limit:
                    return None, last_error, last_candidate
                messages.append({"role": "assistant", "content": envelope.model_dump_json()})
                messages.append({
                    "role": "user",
                    "content": (
                        f"Your envelope failed deterministic gates: {last_error}. "
                        "Fix every listed issue and return ONLY the corrected JSON envelope."
                    ),
                })
                continue

            similar = self._find_similar_safe(envelope)
            if similar:
                correction_cycles += 1
                failure_kind = "dedup"
                last_error = (
                    f"dedup: too similar to existing scenario {similar['id']} "
                    f"('{similar['title']}', sim={similar['similarity']})"
                )
                self._update(
                    job_id,
                    "D",
                    f"gates rejected: {last_error}",
                    scenario=index + 1,
                    total=request.count,
                )
                if correction_cycles > correction_limit:
                    return None, last_error, last_candidate
                messages.append({"role": "assistant", "content": envelope.model_dump_json()})
                messages.append({
                    "role": "user",
                    "content": (
                        f"Your scenario is too similar to an existing published question: "
                        f"'{similar['title']}' ({similar['id']}). Invent a genuinely distinct "
                        "scenario with a different incident, title, and resource layout. "
                        "Return ONLY the corrected JSON envelope."
                    ),
                })
                continue

            self._update(job_id, "D", "gates passed", scenario=index + 1, total=request.count)

            rev_tuple = await self._review(envelope, slot_difficulty)
            if len(rev_tuple) == 4:
                verdict, issues, review_meta, rev_report = rev_tuple
            else:
                verdict, issues, review_meta = rev_tuple
                rev_report = {}
            rev_report = rev_report or {}
            q_score = rev_report.get("quality_score")
            blockers = rev_report.get("blockers") or []
            if q_score is not None:
                self._slot_quality[index] = (int(q_score), rev_report)
            self._db_generation(
                "C",
                review_meta,
                envelope.model_dump_json()[:1500],
                json.dumps({"verdict": verdict, "quality_score": q_score, "issues": issues}),
                "error" if verdict == "review_error" else "ok",
                job_id=job_id,
            )
            if verdict == "review_error":
                review_cycles += 1
                failure_kind = "review"
                last_error = f"review error: {'; '.join(str(x) for x in issues)[:300]}"
                self._update(
                    job_id,
                    "C",
                    f"reviewer error (fail-closed): {last_error[:180]}",
                    scenario=index + 1,
                    total=request.count,
                )
                if review_cycles >= 2:
                    return None, last_error, last_candidate
                continue

            score_tag = f" · Q:{q_score}" if q_score is not None else ""
            self._update(
                job_id,
                "C",
                f"reviewer {'approved' if verdict == 'approve' else 'requested patch'}{score_tag}"
                + (f" ({len(issues)} issue(s))" if issues else ""),
                scenario=index + 1,
                total=request.count,
            )
            needs_review_fix = bool(
                (verdict == "patch" and issues)
                or blockers
                or (q_score is not None and int(q_score) < 80)
            )
            if needs_review_fix and review_cycles < 2:
                review_cycles += 1
                failure_kind = "review"
                reason_bits = blockers or issues or [f"quality_score {q_score} < 80"]
                last_error = f"review: {'; '.join(str(x) for x in reason_bits)[:300]}"
                messages.append({"role": "assistant", "content": envelope.model_dump_json()})
                messages.append({
                    "role": "user",
                    "content": (
                        f"The exam reviewer requested fixes: {last_error}. "
                        "Address them (check blind completeness, anti-spoiler rules, hints, and copy_tokens) and return ONLY the corrected JSON envelope."
                    ),
                })
                continue
            if blockers and review_cycles >= 2:
                return None, f"review blocker: {'; '.join(str(x) for x in blockers)[:300]}", last_candidate

            probe_out = await self._probe_retry_detailed(
                envelope, job_id=job_id, scenario=index + 1, total=request.count
            )
            ok, detail, failure_kind_probe = probe_out.ok, probe_out.detail, probe_out.kind
            if not ok and failure_kind_probe == "infra":
                return None, f"infra: {detail[:400]}", last_candidate

            if not ok:
                correction_cycles += 1
                failure_kind = "probe"
                last_error = f"probe: {detail[:400]}"

                # Setup/apply/leak failures have no check report; repairer only edits solution/checks.
                if probe_out.report is None:
                    self._update(
                        job_id,
                        "E",
                        f"probe failed before checks → returning to builder: {detail[:160]}",
                        scenario=index + 1,
                        total=request.count,
                    )
                    if correction_cycles > correction_limit:
                        return None, last_error, last_candidate
                    messages.append({"role": "assistant", "content": envelope.model_dump_json()})
                    messages.append({
                        "role": "user",
                        "content": (
                            f"The solvability probe failed before checks could run:\n{detail[:1500]}\n"
                            "Fix setup/solution manifests and commands (remember setup.commands runs BEFORE setup.manifests, "
                            "and commands run WITHOUT stdin so never use '-f -'). Return ONLY the corrected JSON envelope."
                        ),
                    })
                    continue

                self._update(
                    job_id,
                    "E",
                    f"probe failed → repairing: {detail[:160]}",
                    scenario=index + 1,
                    total=request.count,
                )

                repaired_ok = False
                post_repair_review_err: str | None = None
                while repairs_done < 2:
                    use_deep = repairs_done > 0
                    repairs_done += 1
                    repaired = await self._repair(
                        envelope,
                        detail,
                        deep=use_deep,
                        job_id=job_id,
                        report=probe_out.report,
                        digest=probe_out.digest,
                    )
                    if repaired:
                        self._enrich_defaults(repaired, slot_plan)
                        last_candidate = repaired
                        repair_gates = await self._gates(repaired, archetype=slot_plan.archetype)
                        if not repair_gates:
                            probe_out2 = await self._probe_retry_detailed(
                                repaired, job_id=job_id, scenario=index + 1, total=request.count
                            )
                            ok2, detail2 = probe_out2.ok, probe_out2.detail
                            if ok2:
                                self._update(
                                    job_id,
                                    "E",
                                    "solver-repair resolved the probe → re-reviewing",
                                    scenario=index + 1,
                                    total=request.count,
                                )
                                rev_post = await self._review(repaired, slot_difficulty)
                                if len(rev_post) == 4:
                                    pv, pi, pmeta, prep = rev_post
                                else:
                                    pv, pi, pmeta = rev_post
                                    prep = {}
                                prep = prep or {}
                                pq = prep.get("quality_score")
                                pblockers = prep.get("blockers") or []
                                if pq is not None:
                                    self._slot_quality[index] = (int(pq), prep)
                                self._db_generation(
                                    "C",
                                    pmeta,
                                    repaired.model_dump_json()[:1500],
                                    json.dumps({"verdict": pv, "quality_score": pq, "issues": pi, "post_repair": True}),
                                    "error" if pv == "review_error" else "ok",
                                    job_id=job_id,
                                )
                                if pv == "review_error" or pblockers or (pq is not None and int(pq) < 80):
                                    post_repair_review_err = (
                                        f"post-repair review rejected: {'; '.join(str(x) for x in (pblockers or pi)) or pv}"
                                    )
                                    envelope = repaired
                                    break
                                envelope = repaired
                                repaired_ok = True
                                break
                            probe_out = probe_out2
                            detail = detail2
                            envelope = repaired
                            if probe_out2.report is None:
                                break
                        else:
                            detail = "gates: " + " | ".join(repair_gates)[:400]
                    self._update(
                        job_id,
                        "E",
                        f"solver-repair attempt failed ({repair_cycles_text(repairs_done)})",
                        scenario=index + 1,
                        total=request.count,
                    )
                    if repairs_done == 1:
                        continue
                    break

                if not repaired_ok:
                    if post_repair_review_err:
                        last_error = post_repair_review_err
                    if correction_cycles > correction_limit:
                        return None, last_error, last_candidate
                    messages.append({"role": "assistant", "content": envelope.model_dump_json()})
                    messages.append({
                        "role": "user",
                        "content": (
                            f"{post_repair_review_err or ('The solvability probe failed:\n' + detail[:1500])}\n"
                            "Fix the solution/checks/prompt so applying the solution makes EVERY check PASS "
                            "and passes exam review. Return ONLY the corrected JSON envelope."
                        ),
                    })
                    continue

            self._update(
                job_id,
                "E",
                "probe passed (sanity + solvability)",
                scenario=index + 1,
                total=request.count,
            )

            if self._should_blind_verify(request, slot_difficulty):
                self._update(
                    job_id,
                    "V",
                    f"running blind-solve verification ({slot_difficulty})",
                    scenario=index + 1,
                    total=request.count,
                )
                blind_ok, blind_detail, ambiguities = await self._blind_verify(
                    job_id, envelope, topology, scenario=index + 1, total=request.count
                )
                if not blind_ok:
                    correction_cycles += 1
                    failure_kind = "blind_verify"
                    last_error = f"blind_verify: {blind_detail[:400]}"
                    self._update(
                        job_id,
                        "V",
                        f"blind-solve failed: {blind_detail[:200]}",
                        scenario=index + 1,
                        total=request.count,
                    )
                    if correction_cycles > correction_limit:
                        return None, last_error, last_candidate
                    messages.append({"role": "assistant", "content": envelope.model_dump_json()})
                    messages.append({
                        "role": "user",
                        "content": (
                            "An independent blind solver seeing ONLY candidate-visible fields "
                            f"failed to pass your checks:\n{blind_detail[:1500]}\n"
                            "Ensure every exact resource name, namespace, port, image, label, path, "
                            "and threshold required by checks is stated unambiguously in `prompt`. "
                            "Return ONLY the corrected JSON envelope."
                        ),
                    })
                    continue
                cur_q, cur_rep = self._slot_quality.get(index, (None, None))
                merged_rep = dict(cur_rep or {})
                merged_rep["blind_verified"] = True
                if ambiguities:
                    merged_rep["blind_ambiguities"] = ambiguities[:4]
                self._slot_quality[index] = (cur_q, merged_rep)
                self._update(
                    job_id,
                    "V",
                    "blind-solve verification passed",
                    scenario=index + 1,
                    total=request.count,
                )

            return envelope, "", envelope

        return None, last_error, last_candidate

    async def _blind_verify(
        self,
        job_id: str,
        envelope: ScenarioEnvelope,
        topology: str,
        *,
        scenario: int,
        total: int,
    ) -> tuple[bool, str, list[str]]:
        """Solve the scenario using ONLY candidate-visible fields and probe against real checks."""
        payload = {
            "topology": topology,
            "title": envelope.title,
            "domain": envelope.domain,
            "difficulty": envelope.difficulty,
            "weight": envelope.weight,
            "estimated_minutes": envelope.estimated_minutes,
            "context_command": envelope.context_command,
            "ssh_target": envelope.ssh_target,
            "prompt": envelope.prompt,
            "copy_tokens": envelope.copy_tokens,
            "docs_links": [d.model_dump() for d in envelope.docs_links],
            "observable_cluster_resources": envelope.setup.manifests,
        }
        try:
            text, meta = await self.client.complete(
                [
                    {"role": "system", "content": BLIND_SOLVER_SYSTEM},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                temperature=0.1,
                max_tokens=BUILDER_MAX_TOKENS,
                json_mode=True,
            )
            self._db_generation("V", meta, envelope.id, text, "ok", job_id=job_id)
        except Exception as exc:
            self._db_generation(
                "V", {"provider": "-", "model": "-"}, envelope.id, "", "error", str(exc)[:300], job_id=job_id
            )
            return False, f"blind solver call failed: {type(exc).__name__}: {str(exc)[:200]}", []

        try:
            data = extract_json(text)
            ambiguities = [str(a) for a in (data.get("ambiguities") or []) if str(a).strip()]
            cand_sol = SolutionSpec.model_validate({
                "manifests": data.get("manifests") or [],
                "commands": data.get("commands") or [],
                "node_commands": data.get("node_commands") or [],
            })
        except (ValueError, ValidationError) as exc:
            return False, f"blind solver returned invalid JSON: {str(exc)[:200]}", []

        # Safety check candidate solution before executing on the cluster.
        cand_blob = "\n".join(
            list(cand_sol.manifests)
            + list(cand_sol.commands)
            + [nc.command for nc in cand_sol.node_commands]
        ).lower()
        for pat in BLOCKLIST:
            if pat in cand_blob:
                return False, f"blind solver emitted blocked command: {pat}", ambiguities
        for raw in cand_sol.commands:
            if "<<" in raw:
                return False, f"blind solver used heredoc: {raw[:60]}", ambiguities
            try:
                toks = shlex.split(raw)
            except ValueError:
                return False, f"blind solver invalid command quoting: {raw[:60]}", ambiguities
            if _uses_stdin_filename(toks) or _references_missing_local_file(toks):
                return False, f"blind solver used disallowed file/stdin flag: {raw[:60]}", ambiguities
            if not commands.tool_allowed(raw):
                return False, f"blind solver used disallowed command: {raw[:60]}", ambiguities

        out = await self._probe_candidate_retry(
            envelope, cand_sol, job_id=job_id, scenario=scenario, total=total
        )
        if out.kind == "infra":
            return True, "blind-verify skipped due to infra hiccup", ambiguities
        if out.ok:
            return True, "blind-solve passed", ambiguities
        detail = f"blind solver failed checks:\n{out.detail[:800]}"
        if ambiguities:
            detail += "\nreported ambiguities: " + "; ".join(ambiguities[:4])
        return False, detail, ambiguities

    async def _architect(
        self,
        job_id: str,
        topology: str,
        slot_brief: dict[str, Any],
        request: GenerationRequestModel,
        *,
        difficulty: str | None = None,
    ) -> dict | None:
        """Stage B1: generate a clean blueprint before full YAML envelope synthesis."""
        eff_diff = difficulty or request.difficulty
        self._update(
            job_id,
            "B",
            f"architect designing {eff_diff} blueprint · {slot_brief.get('assigned_archetype')}",
            scenario=int(slot_brief.get("slot_index") or 0) + 1 if "slot_index" in slot_brief else None,
            total=request.count,
        )
        user = json.dumps({"topology": topology, "slot_brief": slot_brief}, ensure_ascii=False)
        try:
            text, meta = await self.client.complete(
                [{"role": "system", "content": ARCHITECT_SYSTEM}, {"role": "user", "content": user}],
                temperature=0.4,
                max_tokens=3000,
                json_mode=True,
                deep=(eff_diff == "boss_fight"),
            )
            self._db_generation("B1", meta, str(slot_brief.get("assigned_archetype", "")), text, "ok", job_id=job_id)
            bp = extract_json(text)
            if isinstance(bp, dict) and ("numbered_tasks" in bp or "symptom_only_summary" in bp):
                return bp
        except Exception:
            pass
        return None

    async def _review(
        self, envelope: ScenarioEnvelope, difficulty: str
    ) -> tuple[str, list[str], dict, dict | None]:
        last_exc: Exception | None = None
        for rev_try in range(2):
            try:
                text, meta = await self.client.complete(
                    [
                        {"role": "system", "content": REVIEWER_SYSTEM},
                        {"role": "user", "content": envelope.model_dump_json()},
                    ],
                    temperature=0.0,
                    max_tokens=REVIEW_MAX_TOKENS,
                    json_mode=True,
                )
                data = extract_json(text)
                verdict = "patch" if data.get("verdict") == "patch" else "approve"
                blockers = [str(item) for item in (data.get("blockers") or [])][:6]
                raw_issues = [str(item) for item in (data.get("issues") or [])][:6]
                issues = list(dict.fromkeys([*blockers, *raw_issues]))[:6]
                q_score_raw = data.get("quality_score")
                q_score = max(0, min(100, int(q_score_raw))) if q_score_raw is not None else (85 if verdict == "approve" else 65)
                report = {
                    "verdict": verdict,
                    "quality_score": q_score,
                    "scores": data.get("scores") or {},
                    "blockers": blockers,
                    "suggestions": [str(item) for item in (data.get("suggestions") or [])][:6],
                    "task_map": data.get("task_map") or {},
                    "issues": issues,
                }
                return verdict, issues, meta, report
            except Exception as exc:
                last_exc = exc
                if rev_try == 0:
                    await asyncio.sleep(0.5)
                    continue
        err_name = type(last_exc).__name__ if last_exc else "UnknownError"
        err_msg = str(last_exc)[:160] if last_exc else "unknown reviewer failure"
        return (
            "review_error",
            [f"reviewer failed: {err_name}: {err_msg}"],
            {"provider": "-", "model": f"review-error:{err_name}"},
            None,
        )

    async def _repair(
        self,
        env: ScenarioEnvelope,
        failure_detail: str,
        *,
        deep: bool = False,
        job_id: str | None = None,
        report: dict | None = None,
        digest: dict | None = None,
        allow_full_repair: bool = False,
    ) -> ScenarioEnvelope | None:
        report = report if report is not None else {}
        matrix = [
            {
                "check_id": result.get("check_id"),
                "description": result.get("description"),
                "status": result.get("status"),
                "evidence": result.get("evidence"),
            }
            for result in report.get("results", [])
        ]
        if digest is not None:
            pass
        elif self.engine and hasattr(self.engine, "namespace_digest"):
            try:
                digest = await self.engine.namespace_digest(env.setup.namespaces)
            except Exception:
                digest = {}
        else:
            digest = {}

        user = json.dumps(
            {
                "envelope": env.model_dump(),
                "failure": failure_detail[:2500],
                "checks": matrix,
                "live_namespace_state": digest,
                "allow_full_repair": allow_full_repair,
            },
            ensure_ascii=False,
        )
        try:
            text, meta = await self.client.complete(
                [{"role": "system", "content": REPAIR_SYSTEM}, {"role": "user", "content": user}],
                role="main",
                temperature=0.2,
                max_tokens=BUILDER_MAX_TOKENS,
                json_mode=True,
                deep=deep,
            )
            self._db_generation("R", meta, failure_detail[:400], text, "ok", job_id=job_id)
        except Exception as exc:
            self._db_generation(
                "R",
                {"provider": "-", "model": "-"},
                failure_detail[:400],
                "",
                "error",
                str(exc)[:300],
                job_id=job_id,
            )
            return None
        try:
            data = extract_json(text)
            merged = env.model_dump()
            if isinstance(data.get("solution"), dict):
                merged["solution"] = data["solution"]
            checks = data.get("checks")
            if isinstance(checks, list) and checks:
                merged["checks"] = checks
            if allow_full_repair:
                for field_name in (
                    "prompt", "copy_tokens", "hints", "fast_solution_commands",
                    "cleanup", "reference_solution",
                ):
                    if field_name in data and data[field_name] not in (None, [], ""):
                        merged[field_name] = data[field_name]
            return ScenarioEnvelope.model_validate(merged)
        except (ValueError, ValidationError):
            return None

    # ------------------------------------------------------------ delegate helpers (kept for unit tests & direct callers)

    def _enrich_defaults(
        self, env: ScenarioEnvelope, slot_plan: planner.SlotPlan | None = None
    ) -> None:
        enrich_defaults(env, slot_plan)

    def _clamp_band_scalars(self, env: ScenarioEnvelope) -> list[str]:
        return clamp_band_scalars(env)

    async def _gates(
        self,
        env: ScenarioEnvelope,
        *,
        archetype: curriculum.Archetype | None = None,
        run_dry_run: bool = True,
    ) -> list[str]:
        return await validate_gates(env, archetype=archetype, run_dry_run=run_dry_run)

    def _host_path_errors(self, env: ScenarioEnvelope) -> list[str]:
        return host_path_errors(env)

    def _namespace_errors(self, env: ScenarioEnvelope) -> list[str]:
        return namespace_errors(env)

    def _consistency_errors(self, env: ScenarioEnvelope) -> list[str]:
        return consistency_errors(env)

    def _param_errors(self, env: ScenarioEnvelope) -> list[str]:
        return param_errors(env)

    def _tier_band_errors(self, env: ScenarioEnvelope) -> list[str]:
        return tier_band_errors(env)

    def _failure_detail(self, report: dict) -> str:
        return self.prober.failure_detail(report)

    async def _capture_digest(self, env: ScenarioEnvelope) -> None:
        await self.prober.capture_digest(env)

    async def _apply_solution(self, env: ScenarioEnvelope) -> str:
        return await self.prober.apply_solution(env)

    async def _probe(
        self,
        env: ScenarioEnvelope,
        *,
        job_id: str | None = None,
        scenario: int | None = None,
        total: int | None = None,
    ) -> tuple[bool, str, str]:
        return await self.prober.probe(
            env,
            emit=lambda msg: self._update(job_id, "E", msg, scenario=scenario, total=total),
        )

    async def _probe_retry_detailed(
        self,
        env: ScenarioEnvelope,
        *,
        job_id: str | None,
        scenario: int,
        total: int,
    ):
        if "_probe_retry" in self.__dict__:
            ok, detail, kind = await self._probe_retry(env, job_id=job_id, scenario=scenario, total=total)
            return ProbeOutcome(ok=ok, detail=detail, kind=kind)
        return await self.prober.probe_retry_detailed(
            env,
            emit=lambda msg: self._update(job_id, "E", msg, scenario=scenario, total=total),
        )

    async def _probe_retry(
        self,
        env: ScenarioEnvelope,
        *,
        job_id: str | None,
        scenario: int,
        total: int,
    ) -> tuple[bool, str, str]:
        return await self.prober.probe_retry(
            env,
            emit=lambda msg: self._update(job_id, "E", msg, scenario=scenario, total=total),
        )

    async def _probe_candidate_retry(
        self,
        env: ScenarioEnvelope,
        candidate_solution: SolutionSpec,
        *,
        job_id: str | None,
        scenario: int,
        total: int,
    ) -> ProbeOutcome:
        return await self.prober.probe_candidate_retry(
            env,
            candidate_solution,
            emit=lambda msg: self._update(job_id, "V", msg, scenario=scenario, total=total),
        )

    async def _probe_locked(
        self,
        env: ScenarioEnvelope,
        *,
        job_id: str | None = None,
        scenario: int | None = None,
        total: int | None = None,
    ) -> tuple[bool, str, str]:
        return await self.prober.probe_locked(
            env,
            emit=lambda msg: self._update(job_id, "E", msg, scenario=scenario, total=total),
        )

    # ------------------------------------------------------------ persistence

    def _db_request(
        self,
        request_id: str,
        request: GenerateRequest,
        status: str,
        attempted: int = 0,
        published: int = 0,
    ) -> None:
        try:
            with db.connect() as conn:
                conn.execute(
                    "INSERT INTO generation_requests (id, request_json, status, scenarios_attempted,"
                    " scenarios_published, created_at) VALUES (?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(id) DO UPDATE SET status = excluded.status,"
                    " scenarios_attempted = excluded.scenarios_attempted,"
                    " scenarios_published = excluded.scenarios_published",
                    (request_id, request.model_dump_json(), status, attempted, published, time.time()),
                )
        except Exception:
            pass

    def _db_generation(
        self,
        stage: str,
        meta: dict[str, Any],
        prompt_excerpt: str,
        raw_response: str,
        status: str,
        error: str = "",
        *,
        job_id: str | None = None,
    ) -> None:
        try:
            with db.connect() as conn:
                conn.execute(
                    "INSERT INTO llm_generations (id, created_at, stage, provider, model,"
                    " prompt_params_json, attempts_used, raw_response, status, error_message,"
                    " job_id, duration_ms, prompt_tokens, completion_tokens, reasoning_tokens)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        f"lg-{uuid.uuid4().hex[:12]}",
                        time.time(),
                        stage,
                        meta.get("provider", "-"),
                        meta.get("model", "-"),
                        json.dumps({"excerpt": prompt_excerpt[:600]}),
                        1,
                        (raw_response or "")[:JSON_SNIPPET_LIMIT],
                        status,
                        error or None,
                        job_id,
                        meta.get("duration_ms"),
                        meta.get("prompt_tokens"),
                        meta.get("completion_tokens"),
                        meta.get("reasoning_tokens"),
                    ),
                )
        except Exception:
            pass
