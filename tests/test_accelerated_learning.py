"""Tests for FSRS scheduler, active micro-drills, placement diagnostic, Pareto track, safe verification, and Socratic hints."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from app import bank, db, fsrs, main as main_mod, mastery, study
from app.models import ScenarioEnvelope
from app.sessions import SessionService
from app.study import drills


def test_fsrs_schedule_growth_and_lapse() -> None:
    now = 1_700_000_000.0
    s1 = fsrs.schedule(None, 3, now=now)
    assert s1.reps == 1
    assert s1.lapses == 0
    assert s1.interval_days >= 1.0

    # Simulate Good recall right at 1.0x interval -> stability grows cleanly
    s2 = fsrs.schedule(
        fsrs.FSRSState(
            stability=s1.stability,
            difficulty=s1.difficulty,
            reps=s1.reps,
            lapses=s1.lapses,
            last_reviewed_at=now,
        ),
        3,
        now=now + s1.interval_days * 86400.0,
    )
    assert s2.stability > s1.stability
    assert s2.interval_days >= s1.interval_days

    # Lapse drops interval back to 0.25d (6h) and increments lapses
    lapse = fsrs.schedule(
        fsrs.FSRSState(stability=s2.stability, difficulty=s2.difficulty, reps=s2.reps, lapses=s2.lapses, last_reviewed_at=now),
        1,
        now=now + 86400.0,
    )
    assert lapse.interval_days == 0.25
    assert lapse.lapses == 1
    assert lapse.stability < s2.stability


def test_semantic_cli_grader_handles_aliases_and_order() -> None:
    expected = "kubectl -n prod auth can-i get pods --as=system:serviceaccount:prod:ci-bot"
    ok1 = drills.grade_cli_command("k auth can-i get po --as=system:serviceaccount:prod:ci-bot -n prod", expected)
    assert ok1["correct"] is True

    ok2 = drills.grade_cli_command("k create deploy web --image=nginx $do", "kubectl create deploy web --image=nginx --dry-run=client -o yaml")
    assert ok2["correct"] is True

    bad = drills.grade_cli_command("k get pods -n prod", expected)
    assert bad["correct"] is False
    assert bad["missing_tokens"]


def test_all_topics_have_interactive_flow_hook_and_drills() -> None:
    db.init_db()
    for topic in study.TOPICS:
        nodes = study.service.build_flow_nodes(topic)
        assert nodes, f"missing flow_nodes for {topic.id}"
        hook = study.service.build_problem_hook(topic)
        assert hook and len(hook["options"]) >= 2, f"missing problem_hook for {topic.id}"

        topic_drills = drills.get_topic_drills(topic.id)
        assert topic_drills and topic_drills["count"] >= 4, f"too few drills for {topic.id}"
        for card in topic_drills["cards"]:
            # Ensure zero answer leakage before submit
            assert "correct_index" not in card
            assert "expected_order" not in card
            assert "bug_line" not in card
            assert "correct_fix_index" not in card


def test_drills_diagnostic_pareto_testout_and_workout_api() -> None:
    db.init_db()
    client = TestClient(main_mod.app)

    # Overview includes new metadata cleanly
    r_ov = client.get("/api/study/overview")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["study_track"] == "full"
    assert ov["pareto_count"] >= 12
    assert "pareto_critical" in ov["topics"][0]

    # Topic payload includes flow_nodes & problem_hook
    r_t = client.get("/api/study/topics/ca-rbac-foundations")
    assert r_t.status_code == 200
    td = r_t.json()
    assert len(td["flow_nodes"]) >= 3
    assert td["problem_hook"]["symptom"]

    # Fetch topic drills and submit a Bug Hunt + Parsons + CLI Cloze
    r_drills = client.get("/api/study/topics/ca-rbac-foundations/drills")
    assert r_drills.status_code == 200
    cards = r_drills.json()["cards"]
    bh = next(c for c in cards if c["kind"] == "bug_hunt")
    r_bh = client.post("/api/study/drills/submit", json={
        "card_id": bh["card_id"],
        "answer": {"line": 2, "option_index": 0},
        "elapsed_ms": 8000,
    })
    assert r_bh.status_code == 200
    assert r_bh.json()["correct"] is True
    assert r_bh.json()["fsrs"]["interval_days"] >= 1.0

    # Diagnostic fetch & submit
    r_diag = client.get("/api/study/diagnostic")
    assert r_diag.status_code == 200
    assert r_diag.json()["count"] == 10
    r_diag_sub = client.post("/api/study/diagnostic/submit", json={
        "answers": [
            {"card_id": "bh:ca-rbac-foundations:0", "answer": {"line": 2, "option_index": 0}, "elapsed_ms": 5000},
            {"card_id": "bh:sn-networkpolicies:0", "answer": {"line": 9, "option_index": 0}, "elapsed_ms": 5000},
        ]
    })
    assert r_diag_sub.status_code == 200
    assert r_diag_sub.json()["recommended_track"] in ("pareto", "full")

    # Pareto track toggle & test-out toggle
    r_tr = client.put("/api/study/track", json={"track": "pareto"})
    assert r_tr.status_code == 200 and r_tr.json()["track"] == "pareto"
    r_to = client.post("/api/study/topics/wl-deployments-rollouts/test-out", json={"tested_out": True})
    assert r_to.status_code == 200 and r_to.json()["progress"]["tested_out"] is True

    # Verify-step blocks template commands cleanly without running arbitrary shell
    r_ver = client.post("/api/study/topics/ca-rbac-foundations/verify-step", json={"step_index": 0})
    assert r_ver.status_code == 200
    assert r_ver.json()["ok"] is False
    assert r_ver.json()["mode"] in ("template", "terminal_only", "executed")

    # Workout plan endpoint
    r_wk = client.get("/api/readiness/workout")
    assert r_wk.status_code == 200
    wk = r_wk.json()
    assert wk["total_minutes"] == 15
    assert len(wk["blocks"]) == 3


def test_socratic_hint_and_mistake_autocards(monkeypatch) -> None:
    db.init_db()
    from app import config

    envelope = ScenarioEnvelope.model_validate(
        json.loads((config.BASE_DIR / "scenarios" / "seed" / "ts-crashloop-fix.json").read_text())
    )
    bank.publish_question(envelope, source="seed")

    class _StubEngine:
        async def apply_setup(self, env): return None
        async def cleanup(self, env): return None
        async def run_checks(self, env, *, settle=True):
            return {
                "all_passed": False,
                "infra_error": False,
                "results": [{"check_id": "chk-1", "status": "FAIL", "description": "Pod running cleanly", "hint": "Fix container command typo"}],
                "duration_ms": 5,
                "ran_at": 1.0,
            }

    class _StubDoc:
        pass

    svc = SessionService(_StubEngine(), _StubDoc())  # type: ignore[arg-type]

    async def flow() -> None:
        sess = await svc.create(1, mode="study", variant="study")
        sid = sess["session"]["id"]
        item_id = sess["active"]["item_id"]
        # Trigger 2 failed checks -> auto mistake card created in custom_drill_cards
        await svc.check(sid)
        await svc.check(sid)

        h1 = svc.get_hint(sid, 1)
        assert h1["style"] == "socratic"
        assert "Failing check right now" in h1["hint"]

        h2 = svc.get_hint(sid, 2)
        assert h2["style"] == "faded"

        pm = svc.get_postmortem(sid, item_id)
        assert pm["auto_drill_queued"] is True

    asyncio.run(flow())
