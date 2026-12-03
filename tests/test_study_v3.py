"""Tests for Study Path 3.0: 6-module didactic ordering, 40 bespoke lessons, SVG diagrams & sandbox recipes."""

from __future__ import annotations

from pathlib import Path
import re
from subprocess import CompletedProcess

from fastapi.testclient import TestClient

from app import db, main as main_mod, study
from app.study.curriculum_order import LEARNING_META, LEARNING_MODULES
from app.study.lessons import ALL_LESSONS
from app.study.sandbox import ALL_RECIPES


def test_didactic_learning_order_covers_all_40_topics() -> None:
    topic_ids = {t.id for t in study.TOPICS}
    assert len(topic_ids) == 40
    assert len(LEARNING_MODULES) == 6
    assert set(LEARNING_META.keys()) == topic_ids
    orders = sorted(v["learning_order"] for v in LEARNING_META.values())
    assert orders == list(range(1, 41))


def test_all_40_topics_have_bespoke_lessons_and_valid_svg_diagrams() -> None:
    topic_ids = {t.id for t in study.TOPICS}
    assert set(ALL_LESSONS.keys()) == topic_ids

    for tid, lesson in ALL_LESSONS.items():
        assert len(lesson.why_it_exists.strip()) >= 80, tid
        assert lesson.mental_model.strip(), tid
        assert len(lesson.building_blocks) >= 3, tid
        assert lesson.worked_example.title.strip(), tid
        assert len(lesson.worked_example.snippets) >= 1, tid
        for snip in lesson.worked_example.snippets:
            assert snip.code.strip(), tid
            assert len(snip.annotations) >= 2, tid

        dg = lesson.diagram
        assert dg.title.strip(), tid
        node_ids = {n.id for n in dg.nodes}
        assert len(node_ids) >= 3, tid
        coords = {(n.x, n.y) for n in dg.nodes}
        assert len(coords) == len(dg.nodes), f"duplicate SVG coords in {tid}"
        for n in dg.nodes:
            assert 40 <= n.x <= 680, (tid, n.id, n.x)
            assert 40 <= n.y <= 220, (tid, n.id, n.y)
        for e in dg.edges:
            assert e.source in node_ids and e.target in node_ids, (tid, e)
        assert len(dg.steps) == 4, tid
        for step in dg.steps:
            assert step.title.strip() and step.caption.strip(), tid
            assert set(step.active_nodes) <= node_ids, (tid, step.active_nodes)
            assert set(step.broken_nodes) <= node_ids, (tid, step.broken_nodes)
            for s, d in step.active_edges:
                assert s in node_ids and d in node_ids, (tid, s, d)


def test_all_40_topics_have_valid_sandbox_recipes() -> None:
    topic_ids = {t.id for t in study.TOPICS}
    assert set(ALL_RECIPES.keys()) == topic_ids

    seen_namespaces: set[str] = set()
    for tid, recipe in ALL_RECIPES.items():
        assert recipe.mode in ("cluster", "inspect"), tid
        assert recipe.summary.strip(), tid
        assert len(recipe.tasks) >= 3, tid
        if recipe.namespace:
            assert recipe.namespace.startswith("cka-lab-"), (tid, recipe.namespace)
            assert recipe.namespace not in seen_namespaces, (tid, recipe.namespace)
            seen_namespaces.add(recipe.namespace)
        for task in recipe.tasks:
            assert task.title.strip() and task.goal.strip(), tid
            assert task.command.strip() and task.verify_cmd.strip(), tid
            assert not re.search(r"<[a-z_-]+>", task.command), (tid, task.command)
            assert not re.search(r"<[a-z_-]+>", task.verify_cmd), (tid, task.verify_cmd)


def test_study_v3_overview_topic_and_sandbox_endpoints(monkeypatch, tmp_path: Path) -> None:
    db.init_db()
    client = TestClient(main_mod.app)

    # Overview carries learning_modules + learning_order metadata
    r_ov = client.get("/api/study/overview")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert len(ov["learning_modules"]) == 6
    assert "learning_order" in ov["topics"][0]
    assert "learning_module" in ov["topics"][0]

    # Topic detail carries lesson + sandbox for Helm and RBAC
    for tid in ("ca-helm-lifecycle", "ca-rbac-foundations"):
        rt = client.get(f"/api/study/topics/{tid}")
        assert rt.status_code == 200
        td = rt.json()
        assert td["lesson"]["topic_id"] == tid
        assert len(td["lesson"]["diagram"]["steps"]) == 4
        assert td["sandbox"]["topic_id"] == tid
        assert len(td["sandbox"]["tasks"]) >= 3

    # Sandbox start / verify / cleanup with mocked host commands & isolated temp dir
    monkeypatch.setattr(study.sandbox, "lab_root", lambda: tmp_path / "labs")

    def fake_subproc_run(cmd, *args, **kwargs):
        cmd_str = " ".join(cmd) if isinstance(cmd, list) else str(cmd)
        if "helm template" in cmd_str or "helm history" in cmd_str:
            return CompletedProcess(cmd, 0, stdout="name: shop-web\nreplicas: 2\n", stderr="")
        return CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(study.sandbox.subprocess, "run", fake_subproc_run)

    r_start = client.post("/api/study/topics/ca-helm-lifecycle/sandbox/start")
    assert r_start.status_code == 200
    sdata = r_start.json()
    assert sdata["ok"] is True
    assert sdata["namespace"] == "cka-lab-helm"
    assert (tmp_path / "labs" / "ca-helm-lifecycle" / "web-chart" / "Chart.yaml").exists()

    r_verify = client.post("/api/study/topics/ca-helm-lifecycle/sandbox/verify", json={"task_index": 0})
    assert r_verify.status_code == 200
    vdata = r_verify.json()
    assert vdata["ok"] is True
    assert 0 in vdata["verified_steps"]

    r_bad_idx = client.post("/api/study/topics/ca-helm-lifecycle/sandbox/verify", json={"task_index": 99})
    assert r_bad_idx.status_code == 400

    r_missing = client.post("/api/study/topics/nonexistent-topic/sandbox/start")
    assert r_missing.status_code == 404

    r_clean = client.post("/api/study/topics/ca-helm-lifecycle/sandbox/cleanup")
    assert r_clean.status_code == 200
    assert r_clean.json()["ok"] is True
    assert not (tmp_path / "labs" / "ca-helm-lifecycle").exists()


def test_pedagogical_improvements_capstones_doc_lookup_and_domain_hooks() -> None:
    db.init_db()
    client = TestClient(main_mod.app)

    ov = client.get("/api/study/overview").json()
    capstones = ov["module_capstones"]
    assert len(capstones) == 6
    for cap in capstones:
        assert cap["topics_total"] > 0
        assert len(cap["domains"]) >= 1
        assert cap["recommended_count"] == 3
        assert cap["capstone_ready"] is False

    for tid in ("ca-rbac-foundations", "sn-networkpolicies", "st-pv-pvc-binding"):
        td = client.get(f"/api/study/topics/{tid}").json()
        dlc = td["doc_lookup_challenge"]
        assert dlc is not None
        assert dlc["target_seconds"] == 90
        assert dlc["search_term"]
        assert dlc["doc_url"].startswith("https://")
        hook = td["problem_hook"]
        assert hook is not None
        assert len(hook["options"]) == 3
        assert 0 <= hook["correct_index"] < 3
