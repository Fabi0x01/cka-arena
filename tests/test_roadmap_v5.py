"""Tests for all 6 structural improvements + Features #9 (Topology) & #12 (Certification Gate)."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import bank, cluster, config, db, main, mastery, net_topology, provider
from app.doctor import ClusterDoctor, required_addons_for_envelope
from app.models import CheckSpec, DocLink, ScenarioEnvelope, SetupSpec, SolutionSpec
from app.scenario_engine import ScenarioEngine, force_clear_namespace_finalizers
from app.sessions import SessionError, SessionService, build_semantic_checklist
from app.ssh_runner import ProcResult
from app.teardown import Teardown


def _env(
    qid: str,
    *,
    domain: str = "Services & Networking",
    namespace: str = "checkout",
    prompt: str | None = None,
    checks: list[CheckSpec] | None = None,
    manifests: list[str] | None = None,
    estimated_minutes: float = 5.0,
) -> ScenarioEnvelope:
    return ScenarioEnvelope(
        id=qid,
        title=f"Scenario {qid}",
        domain=domain,  # type: ignore[arg-type]
        subtopics=["Service", "Endpoints"],
        difficulty="exam_standard",
        weight=7,
        estimated_minutes=estimated_minutes,
        archetype_id="sn-service-targetport",
        prompt=prompt
        or (
            f"Service traffic in `{namespace}` is failing.\n\n"
            "Perform the following tasks:\n"
            "1. Inspect the Service selector and targetPort.\n"
            "2. Ensure Ready endpoints exist."
        ),
        copy_tokens=[namespace, "api-svc"],
        docs_links=[
            DocLink(
                label="Service",
                url="https://kubernetes.io/docs/concepts/services-networking/service/",
            )
        ],
        hints=[
            "Inspect Service selector vs Pod labels.",
            "Compare Service targetPort with containerPort.",
        ],
        fast_solution_commands=[f"k patch svc api-svc -n {namespace} -p '{{\"spec\":{{\"ports\":[{{\"port\":80,\"targetPort\":8080}}]}}}}'"],
        setup=SetupSpec(namespaces=[namespace], manifests=manifests or []),
        checks=checks
        or [
            CheckSpec(
                id="chk-ep",
                description="Service api-svc has ready endpoints",
                type="service_endpoints_ready",
                params={"namespace": namespace, "service_name": "api-svc", "min_ready_addresses": 1},
                failure_hint="Check Service selector and Pod readiness.",
            ),
            CheckSpec(
                id="chk-rollout",
                description="Deployment api is rolled out",
                type="deployment_rollout_ready",
                params={"namespace": namespace, "name": "api", "min_ready_replicas": 1},
            ),
        ],
        solution=SolutionSpec(manifests=[], commands=[f"kubectl get endpoints -n {namespace}"]),
        reference_solution="Update Service targetPort to 8080.",
    )


# ------------------------------------------------------------------ 1. Live Diagnostic Hints

def test_live_diagnostic_hints_include_cluster_observations(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()
    env = _env("hint-live-1")
    bank.publish_question(env, source="seed")

    class DigestEngine:
        async def apply_setup(self, e): return {"ok": True}
        async def cleanup(self, e): return {"ok": True}
        async def run_checks(self, e, *, settle=True):
            return {"all_passed": False, "infra_error": False, "results": [], "duration_ms": 1, "ran_at": time.time()}
        async def namespace_digest(self, namespaces):
            return {
                "checkout": {
                    "pods": [{"name": "api-0", "phase": "Running", "ready": False, "reason": "CrashLoopBackOff"}],
                    "services": [{"name": "api-svc", "selector": {"app": "api"}, "ready_endpoints": 0}],
                    "pvcs": [],
                    "events": [{"reason": "Unhealthy", "object": "api-0", "message": "Readiness probe failed"}],
                    "pod_logs": [{"pod": "api-0", "tail": "bind: address already in use"}],
                }
            }

    svc = SessionService(DigestEngine(), type("D", (), {})())  # type: ignore[arg-type]

    async def _run():
        sess = await svc.create(1)
        sid = sess["session"]["id"]
        h1 = await svc.get_hint_async(sid, level=1)
        assert h1["live_diagnostics"], "expected live cluster observations"
        assert any("api-0" in line for line in h1["live_diagnostics"])
        assert any("api-svc" in line and "0 ready endpoints" in line for line in h1["live_diagnostics"])
        assert "Live cluster state:" in h1["hint"]

        h2 = await svc.get_hint_async(sid, level=2)
        assert any("bind: address already in use" in line for line in h2["live_diagnostics"])

    asyncio.run(_run())


# ------------------------------------------------------------------ 2. LLM Quality Gate

def test_llm_quality_gate_quarantines_flawed_and_publishes_clean(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()

    clean = _env("qgate-ok")
    q_ok = bank.evaluate_question_quality(clean)
    assert q_ok["passed"] is True
    assert q_ok["score"] >= bank.LLM_MIN_QUALITY_SCORE

    res_ok = bank.publish_question(clean, source="llm", state="published", enforce_quality_gate=True)
    assert res_ok["state"] == "published"
    assert res_ok["quarantined_by_gate"] is False

    bad = _env(
        "qgate-bad",
        prompt="Service fails because wrong selector on api-svc.\n\nPerform the following tasks:\n1. Fix it.",
        checks=[],
    )
    bad.docs_links = []
    q_bad = bank.evaluate_question_quality(bad)
    assert q_bad["passed"] is False
    assert q_bad["blockers"]

    res_bad = bank.publish_question(bad, source="llm", state="published", enforce_quality_gate=True)
    assert res_bad["state"] == "draft"
    assert res_bad["quarantined_by_gate"] is True

    # Default enforce_quality_gate=False preserves backward compatibility
    res_legacy = bank.publish_question(bad, source="llm", state="published")
    assert res_legacy["state"] == "published"


# ------------------------------------------------------------------ 3. Namespace Pool & Finalizer Teardown

def test_namespace_pool_and_finalizer_sweeper(monkeypatch) -> None:
    calls: list[list[str]] = []

    async def fake_kubectl(args, timeout=20, stdin_data=None):
        calls.append(list(args))
        if args[:2] == ["get", "namespace"] and "jsonpath={.status.phase}" in args:
            return ProcResult(0, "Terminating", "")
        if args[:2] == ["get", "namespace"] and "-o" in args and "json" in args:
            return ProcResult(0, json.dumps({"metadata": {"name": args[2]}, "spec": {"finalizers": ["kubernetes"]}}), "")
        if args[:2] == ["get", "ns"]:
            return ProcResult(0, json.dumps({"items": [{"metadata": {"name": "ns-stuck"}, "status": {"phase": "Terminating"}}]}), "")
        if args[:2] == ["get", "pods"]:
            return ProcResult(0, json.dumps({"items": [{"metadata": {"name": "stuck-pod", "finalizers": ["foregroundDeletion"], "deletionTimestamp": "2026-01-01T00:00:00Z"}}]}), "")
        if args[0] == "get":
            return ProcResult(0, json.dumps({"items": []}), "")
        return ProcResult(0, "ok", "")

    monkeypatch.setattr(cluster, "kubectl", fake_kubectl)

    async def _run():
        cleared = await force_clear_namespace_finalizers("ns-stuck")
        assert "pods/stuck-pod" in cleared["objects_cleared"]
        assert cleared["namespace_finalized"] is True
        assert any(c[:2] == ["patch", "pods"] for c in calls)
        assert any("replace" in c and "/api/v1/namespaces/ns-stuck/finalize" in " ".join(c) for c in calls)

        engine = ScenarioEngine()
        swept = await engine.pool.sweep_terminating_managed()
        assert swept == ["ns-stuck"]

    asyncio.run(_run())


# ------------------------------------------------------------------ 4. Semantic Checklist

def test_semantic_checklist_links_check_ids_and_masks_blind(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()
    env = _env("sem-chk-1")
    bank.publish_question(env, source="seed")

    class CheckEngine:
        async def apply_setup(self, e): return {"ok": True}
        async def cleanup(self, e): return {"ok": True}
        async def run_checks(self, e, *, settle=True):
            return {
                "all_passed": False,
                "infra_error": False,
                "duration_ms": 5,
                "ran_at": time.time(),
                "results": [
                    {"check_id": "chk-ep", "status": "PASS", "description": "ep ok", "evidence": {}},
                    {"check_id": "chk-rollout", "status": "FAIL", "description": "deploy", "evidence": {"ready": 0, "min_ready": 1}},
                ],
            }

    svc = SessionService(CheckEngine(), type("D", (), {})())  # type: ignore[arg-type]

    async def _run():
        sess = await svc.create(1)
        sid = sess["session"]["id"]
        assert len(sess["active"]["checklist"]) == 2
        assert sess["active"]["checklist"][0]["check_id"] == "chk-ep"
        assert sess["active"]["checklist"][0]["status"] == "PENDING"

        res = await svc.check(sid)
        cl = res["session"]["active"]["checklist"]
        assert cl[0]["status"] == "PASS"
        assert cl[1]["status"] == "FAIL"
        assert cl[1]["evidence"] == {"ready": 0, "min_ready": 1}
        assert 0 in res["session"]["active"]["checked_tasks"]

        blind = build_semantic_checklist(env, res["report"], is_blind=True)
        assert all(c["status"] == "PENDING" and c["evidence"] is None for c in blind)

    asyncio.run(_run())


# ------------------------------------------------------------------ 5. Time Calibration & Context Guard

def test_dynamic_time_calibration_and_mock_context_guard(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()

    cal = bank.calibrated_minutes(5.0, 600.0, 4, difficulty="exam_standard")
    assert cal > 5.0

    env = _env("cal-1", estimated_minutes=5.0)
    qid = bank.publish_question(env, source="seed")["id"]

    class OkEngine:
        async def apply_setup(self, e): return {"ok": True}
        async def cleanup(self, e): return {"ok": True}
        async def run_checks(self, e, *, settle=True):
            return {"all_passed": True, "infra_error": False, "duration_ms": 2, "ran_at": time.time(), "results": [{"check_id": "chk-ep", "status": "PASS"}]}

    monkeypatch.setattr(cluster, "current_context", lambda timeout=4: asyncio.sleep(0, result="wrong-ctx"))
    svc = SessionService(OkEngine(), type("D", (), {})())  # type: ignore[arg-type]

    async def _run():
        sess = await svc.create(1, mode="mock_exam", variant="guided_mock")
        sid = sess["session"]["id"]
        assert sess["active"]["context_mismatch"] is True
        guard = await svc.check_context_guard(sid)
        assert guard["mismatch"] is True
        assert guard["actual_context"] == "wrong-ctx"

        # Simulate 2 historical passes at 10m -> record_pass updates calibrated_minutes
        with db.connect() as conn:
            conn.execute("UPDATE session_items SET state = 'passed' WHERE session_id = ?", (sid,))
            conn.execute(
                "INSERT INTO session_items (id, session_id, bank_question_id, order_index, state)"
                " VALUES ('si-cal-2', ?, ?, 1, 'passed')",
                (sid, qid),
            )
        bank.record_pass(qid, 600.0, first_try=True)
        bank.record_pass(qid, 600.0, first_try=True)
        row = bank.get_question(qid)
        assert row["calibrated_minutes"] is not None and row["calibrated_minutes"] > 5.0

    asyncio.run(_run())


# ------------------------------------------------------------------ 6. Lab Health Pre-Flight

def test_lab_preflight_blocks_unhealthy_cluster_and_missing_addons(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()

    gw_env = _env(
        "pf-gw",
        manifests=["apiVersion: gateway.networking.k8s.io/v1\nkind: HTTPRoute\nmetadata:\n  name: r1\n  namespace: checkout\n"],
    )
    assert "gateway" in required_addons_for_envelope(gw_env)
    bank.publish_question(gw_env, source="seed")

    doc = ClusterDoctor()
    monkeypatch.setattr(cluster, "readyz", lambda timeout=5: asyncio.sleep(0, result=True))
    monkeypatch.setattr(cluster, "get_nodes", lambda timeout=8: asyncio.sleep(0, result=[{"name": "controlplane", "ready": True}]))
    monkeypatch.setattr(cluster, "crd_exists", lambda name: asyncio.sleep(0, result=False))

    svc = SessionService(ScenarioEngine(), doc)

    async def _run():
        pf = await doc.preflight(["gateway"])
        assert pf["ok"] is False
        assert pf["missing_addons"][0]["name"] == "gateway"

        with pytest.raises(SessionError) as exc:
            await svc.create(1)
        assert exc.value.code == "missing_addons"

    asyncio.run(_run())


# ------------------------------------------------------------------ 7. Live Network Topology (Feature #9)

def test_network_topology_analyzer_and_endpoint_access(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()

    raw = {
        "namespaces": ["checkout"],
        "pods": [
            {
                "metadata": {"name": "web-0", "namespace": "checkout", "labels": {"app": "web"}},
                "spec": {"containers": [{"name": "nginx", "ports": [{"containerPort": 8080, "name": "http"}]}]},
                "status": {"phase": "Running", "podIP": "10.244.1.5", "containerStatuses": [{"ready": True}]},
            }
        ],
        "services": [
            {
                "metadata": {"name": "web-svc", "namespace": "checkout"},
                "spec": {"type": "ClusterIP", "clusterIP": "10.96.0.10", "selector": {"app": "web"}, "ports": [{"port": 80, "targetPort": 80}]},
            }
        ],
        "endpoints": [],
        "endpointslices": [
            {
                "metadata": {"name": "web-svc-1", "namespace": "checkout", "labels": {"kubernetes.io/service-name": "web-svc"}},
                "endpoints": [{"conditions": {"ready": True}, "addresses": ["10.244.1.5"]}],
            }
        ],
        "networkpolicies": [
            {
                "metadata": {"name": "deny-dns", "namespace": "checkout"},
                "spec": {
                    "podSelector": {"matchLabels": {"app": "web"}},
                    "policyTypes": ["Egress"],
                    "egress": [{"ports": [{"protocol": "TCP", "port": 443}]}],
                },
            }
        ],
        "ingresses": [],
        "gateways": [],
        "httproutes": [],
    }
    topo = net_topology.analyze_topology(raw)
    codes = {a["code"] for a in topo["anomalies"]}
    assert "port_mismatch" in codes
    assert "netpol_dns_blocked" in codes
    assert topo["summary"]["services"] == 1
    assert topo["summary"]["pods"] == 1

    # Endpoint test: allowed in study mode, blocked in mock_exam
    env = _env("topo-api")
    bank.publish_question(env, source="seed")

    class FakeEng:
        async def apply_setup(self, e): return {"ok": True}
        async def cleanup(self, e): return {"ok": True}
        async def run_checks(self, e, *, settle=True): return {"all_passed": True, "infra_error": False, "results": []}

    test_svc = SessionService(FakeEng(), type("D", (), {})())  # type: ignore[arg-type]
    monkeypatch.setattr(main, "sessions", test_svc)
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _noop_acq(_owner):
        yield

    monkeypatch.setattr(main, "lease", type("L", (), {"ensure_for_practice": lambda self: None, "acquire": lambda self, o: _noop_acq(o)})())
    monkeypatch.setattr(net_topology, "collect_topology", lambda nss: asyncio.sleep(0, result=topo))
    monkeypatch.setattr(cluster, "current_context", lambda timeout=4: asyncio.sleep(0, result="cka"))

    client = TestClient(main.app)
    r_study = client.post("/api/practice", json={"count": 1, "mode": "study"})
    assert r_study.status_code == 201
    sid_study = r_study.json()["session"]["id"]
    r_topo = client.get(f"/api/sessions/{sid_study}/topology")
    assert r_topo.status_code == 200
    assert r_topo.json()["summary"]["anomalies"] >= 2

    with db.connect() as conn:
        conn.execute("UPDATE sessions SET status = 'finished' WHERE id = ?", (sid_study,))
    r_mock = client.post("/api/practice", json={"count": 1, "mode": "mock_exam", "variant": "blind_exam"})
    assert r_mock.status_code == 201
    sid_mock = r_mock.json()["session"]["id"]
    assert client.get(f"/api/sessions/{sid_mock}/topology").status_code == 409


# ------------------------------------------------------------------ 8. Readiness Certification Gate (Feature #12)

def test_certification_gate_requires_three_consecutive_timed_zero_hint_mocks(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()
    qid = bank.publish_question(_env("cert-q1"), source="seed")["id"]

    now = time.time()

    def _insert_mock(sid: str, *, finished_offset: float, score: int, items: int = 12, hints: int = 0, duration_min: float = 90.0):
        fin = now - finished_offset
        st = fin - duration_min * 60.0
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO sessions (id, title, mode, variant, status, started_at, finished_at, total_weight, earned_weight, time_limit_minutes)"
                " VALUES (?, ?, 'mock_exam', 'blind_exam', 'finished', ?, ?, 100, ?, 120)",
                (sid, f"Mock {sid}", st, fin, score),
            )
            for idx in range(items):
                conn.execute(
                    "INSERT INTO session_items (id, session_id, bank_question_id, order_index, state, hints_used)"
                    " VALUES (?, ?, ?, ?, 'passed', ?)",
                    (f"{sid}-i{idx}", sid, qid, idx, hints if idx == 0 else 0),
                )

    # Older pass, then a fail, then 2 passes -> streak should be 2 (not 3)
    _insert_mock("m-old-pass", finished_offset=5000, score=82)
    _insert_mock("m-fail", finished_offset=4000, score=70)
    _insert_mock("m-p1", finished_offset=3000, score=78)
    _insert_mock("m-p2", finished_offset=2000, score=80)
    # Disqualified hinted mock (newest) should NOT break or advance streak
    _insert_mock("m-hinted", finished_offset=1000, score=95, hints=1)

    g1 = mastery.certification_gate_status()
    assert g1["certified"] is False
    assert g1["consecutive_passes"] == 2
    assert len(g1["disqualified_recent"]) == 1

    # Add 3rd consecutive qualifying >=75% mock -> certified!
    _insert_mock("m-p3", finished_offset=500, score=85)
    g2 = mastery.certification_gate_status()
    assert g2["certified"] is True
    assert g2["consecutive_passes"] == 3

    client = TestClient(main.app)
    r_gate = client.get("/api/readiness/certification-gate")
    assert r_gate.status_code == 200 and r_gate.json()["certified"] is True

    r_md = client.get("/api/readiness/report?format=markdown")
    assert r_md.status_code == 200
    assert "Certification Gate" in r_md.text
    assert "PASSED (3/3)" in r_md.text
