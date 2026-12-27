"""Tests for Study Mode contextual question-to-lesson matching, session payload, and UI assets."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re

from fastapi.testclient import TestClient

from app import bank, db, main as main_mod, study
from app.models import ScenarioEnvelope

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_gateway_api_questions_resolve_to_gateway_lessons() -> None:
    db.init_db()
    for aid, expected_primary in (
        ("sn-gateway-httproute", "sn-gateway-api-core"),
        ("sn-ingress-to-gateway-migration", "sn-ingress-to-gateway"),
        ("sn-gateway-canary-weights", "sn-gateway-traffic-split"),
    ):
        topics = study.topics_for_question(aid, domain="Services & Networking")
        assert topics, aid
        assert topics[0]["id"] == expected_primary
        assert topics[0]["primary"] is True
        detail = study.get_topic(expected_primary)
        assert detail is not None
        assert detail["lesson"]["topic_id"] == expected_primary
        assert len(detail["lesson"]["diagram"]["steps"]) == 4
        assert len(detail["cheatsheet"]) >= 4

    # Even without archetype_id, Gateway API title/subtopics resolve to sn-gateway-api-core
    unmapped = study.topics_for_question(
        None,
        domain="Services & Networking",
        title="Configure Gateway API HTTPRoute Traffic Splitting",
        subtopics=["gateway", "httproute", "referencegrant"],
        prompt="Create a Gateway and HTTPRoute in namespace web-gw.",
    )
    assert unmapped
    assert any(t["id"] == "sn-gateway-api-core" for t in unmapped)
    assert unmapped[0]["id"].startswith("sn-gateway")


def test_shared_archetype_specificity_picks_primary_topic() -> None:
    expected = {
        "sn-expose-clusterip": "sn-services-endpoints",
        "sn-networkpolicy-dns": "sn-networkpolicies",
        "ca-etcd-restore": "ca-etcd-backup-restore",
        "wl-hpa-autoscale": "wl-hpa-autoscaling",
        "ts-coredns-broken": "ts-service-dns-debug",
        "ca-kubeadm-node-upgrade": "ca-kubeadm-upgrades",
    }
    for aid, want_tid in expected.items():
        assert study.topic_id_for_archetype(aid) == want_tid
        topics = study.topics_for_question(aid)
        assert topics[0]["id"] == want_tid
        # Shared archetypes should surface both relevant topics
        assert len(topics) >= 2, aid


def test_all_seed_scenarios_map_to_valid_lessons() -> None:
    db.init_db()
    seed_files = sorted((REPO_ROOT / "scenarios" / "seed").glob("*.json"))
    assert len(seed_files) >= 17
    for path in seed_files:
        env = ScenarioEnvelope.model_validate(json.loads(path.read_text()))
        topics = study.topics_for_question(
            env.archetype_id,
            domain=env.domain,
            title=env.title,
            subtopics=env.subtopics,
            prompt=env.prompt,
        )
        assert topics, f"no study topic matched for {path.name}"
        detail = study.get_topic(topics[0]["id"])
        assert detail is not None and detail["lesson"] is not None, path.name


def test_session_payload_includes_related_topics_for_gateway_question(monkeypatch) -> None:
    db.init_db()
    # Publish Gateway API seed into isolated test DB
    gw_seed = json.loads((REPO_ROOT / "scenarios" / "seed" / "sn-gateway-httproute.json").read_text())
    env = ScenarioEnvelope.model_validate(gw_seed)
    published = bank.publish_question(env, source="seed")

    async def fake_apply_setup(_env):
        return {"ok": True}

    async def fake_cleanup(_env):
        return {}

    monkeypatch.setattr(main_mod.scenario_engine, "apply_setup", fake_apply_setup)
    monkeypatch.setattr(main_mod.scenario_engine, "cleanup", fake_cleanup)
    monkeypatch.setattr(main_mod.lease, "ensure_for_practice", lambda: None)
    monkeypatch.setattr(
        main_mod.doctor,
        "preflight",
        lambda *a, **kw: asyncio.sleep(0, result={"ok": True, "api_ready": True, "nodes_ready": 3, "total_nodes": 3, "required_addons": [], "missing_addons": [], "warnings": []}),
    )

    client = TestClient(main_mod.app)
    created = asyncio.run(
        main_mod.sessions.create(
            1,
            mode="study",
            variant="study",
            archetype_id="sn-gateway-httproute",
        )
    )
    sid = created["session"]["id"]
    try:
        res = client.get(f"/api/sessions/{sid}")
        assert res.status_code == 200
        active_env = res.json()["active"]["envelope"]
        assert active_env["codex_topic_id"] == "sn-gateway-api-core"
        assert len(active_env["related_topics"]) >= 1
        assert active_env["related_topics"][0]["id"] == "sn-gateway-api-core"
        assert active_env["related_topics"][0]["primary"] is True
        assert published["id"]
    finally:
        with db.connect() as conn:
            conn.execute("UPDATE sessions SET status = 'finished' WHERE id = ?", (sid,))


def test_static_lesson_modal_assets_and_version_consistency() -> None:
    index_html = (REPO_ROOT / "static" / "index.html").read_text()
    assert 'id="btn-lesson"' in index_html
    assert 'id="workspace-lesson-modal"' in index_html
    assert 'id="lesson-modal-body"' in index_html
    assert "?v=7.0" not in index_html

    lesson_js = REPO_ROOT / "static" / "js" / "lesson-modal.js"
    assert lesson_js.is_file()

    for js_path in sorted((REPO_ROOT / "static" / "js").glob("*.js")):
        txt = js_path.read_text()
        assert "?v=7.0" not in txt, js_path.name
        for m in re.finditer(r'from\s+["\']\.\/([^"\'?]+)(?:\?v=[^"\']+)?["\']', txt):
            target = REPO_ROOT / "static" / "js" / m.group(1)
            assert target.is_file(), f"missing JS import target {target} in {js_path.name}"


def test_static_js_imports_and_helper_calls_are_defined() -> None:
    js_files = sorted((REPO_ROOT / "static" / "js").glob("*.js"))
    exports: dict[str, set[str]] = {}
    for path in js_files:
        src = path.read_text()
        exports[path.name] = set(
            re.findall(r"export\s+(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", src)
        )

    helper_syms = set()
    for helper in ("ui.js", "api.js", "icons.js", "drills.js", "syntax.js"):
        helper_syms |= exports.get(helper, set())

    issues: list[str] = []
    for path in js_files:
        src = path.read_text()
        imported: set[str] = set()
        for m in re.finditer(r'import\s*\{([^}]+)\}\s*from\s*["\']\.\/([^"\'?]+)(?:\?[^"\']*)?["\']', src):
            target = m.group(2)
            for item in m.group(1).split(","):
                item = item.strip()
                if not item:
                    continue
                parts = re.split(r"\s+as\s+", item)
                orig = parts[0].strip()
                local = parts[-1].strip()
                imported.add(local)
                if target in exports and orig not in exports[target]:
                    issues.append(f"{path.name}: imports non-exported '{orig}' from {target}")

        defined = set(re.findall(r"(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)", src))
        for sym in sorted(helper_syms):
            if sym == "el":
                continue
            if re.search(rf"(?<![.\w$]){re.escape(sym)}\s*\(", src):
                if sym not in imported and sym not in defined:
                    issues.append(f"{path.name}: calls '{sym}(...)' without importing or defining it")

    assert issues == [], "JS import/helper issues:\n" + "\n".join(issues)
