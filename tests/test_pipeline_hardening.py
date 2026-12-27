"""Tests for LLM pipeline hardening, unified single model, live model catalog, and blind-solve verification."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import bank, cluster, config, db, llm_client, main, planner
from app.events import EventBroker
from app.models import CheckSpec, NodeCommand, ScenarioEnvelope
from app.pipeline import __main__ as pipeline_cli
from app.pipeline import gates
from app.pipeline.orchestrator import GenerateRequest, GenerationPipeline, GenerationRequestModel
from app.pipeline.prober import ProbeOutcome
from app.ssh_runner import ProcResult


BASE = {
    "id": "gen-harden",
    "title": "Fix Payment Gateway Service",
    "domain": "Services & Networking",
    "difficulty": "exam_standard",
    "weight": 4,
    "estimated_minutes": 4,
    "prompt": (
        "Traffic to `pay-svc` in namespace `payments` is failing.\n\n"
        "Perform the following tasks:\n"
        "1. Fix the `pay` Deployment selector in `payments`.\n"
        "2. Verify `pay-svc` serves `nginx:1.27-alpine`."
    ),
    "copy_tokens": ["pay-svc", "payments", "pay", "nginx:1.27-alpine"],
    "hints": [
        "Inspect Service endpoints and Deployment pod labels.",
        "Ensure selector labels match the Pod template labels.",
    ],
    "fast_solution_commands": ["k -n payments describe svc pay-svc"],
    "setup": {
        "namespaces": ["payments"],
        "manifests": [
            "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: pay\n  namespace: payments\n"
            "spec:\n  replicas: 1\n  selector:\n    matchLabels:\n      app: pay\n"
            "  template:\n    metadata:\n      labels:\n        app: pay\n"
            "    spec:\n      containers:\n      - name: web\n        image: nginx:1.27-alpine\n"
        ],
    },
    "checks": [
        {
            "id": "c1",
            "description": "Deployment ready",
            "type": "pod_status_ready",
            "params": {"namespace": "payments", "label_selector": "app=pay", "min_ready": 1},
            "weight_ratio": 1.0,
        },
        {
            "id": "c2",
            "description": "Image preserved",
            "type": "kubectl_jsonpath",
            "params": {
                "kind": "deployment",
                "name": "pay",
                "namespace": "payments",
                "jsonpath": "{.spec.template.spec.containers[0].image}",
                "operator": "equals",
                "expected": "nginx:1.27-alpine",
            },
            "weight_ratio": 1.0,
        },
    ],
    "solution": {
        "manifests": [],
        "commands": ["kubectl -n payments rollout restart deployment pay"],
    },
    "cleanup": {"namespaces": ["payments"]},
}


def _make_env(**overrides) -> ScenarioEnvelope:
    return ScenarioEnvelope.model_validate({**BASE, **overrides})


def _make_pipeline() -> GenerationPipeline:
    cfg = {
        "provider": "openai_compatible",
        "protocol": "openai",
        "base_url": "http://127.0.0.1:9/v1",
        "auth_mode": "api_key",
        "api_key": "sk-test",
        "model": "unified-model-1",
        "model_flash": "unified-model-1",
        "timeout_s": 10.0,
        "thinking": "off",
    }
    return GenerationPipeline(llm_client.LLMClient(cfg=cfg), EventBroker(), None, None)  # type: ignore[arg-type]


@pytest.fixture()
def _ok_kubectl(monkeypatch):
    async def ok(_args, timeout=20, stdin_data=None):
        return ProcResult(0, "", "")

    monkeypatch.setattr(cluster, "kubectl", ok)


# ---------------------------------------------------------------- Unified model, retry & catalog


def test_unified_model_ignores_flash_role(tmp_path, monkeypatch) -> None:
    path = tmp_path / "llm_config.json"
    monkeypatch.setattr(config, "LLM_CONFIG_PATH", path)
    saved = llm_client.save_config({
        "provider": "openai_compatible",
        "base_url": "https://api.example.com/v1",
        "api_key": "sk-abc-1234",
        "model": "single-best-model",
        "model_flash": "ignored-flash-model",
    })
    assert saved["model"] == "single-best-model"
    assert saved["model_flash"] == "single-best-model"

    captured_models: list[str] = []

    async def fake_post(self, url, headers=None, json=None, timeout=None):
        captured_models.append(json["model"])
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    client = llm_client.LLMClient()
    asyncio.run(client.complete([{"role": "user", "content": "hi"}], role="flash"))
    asyncio.run(client.complete([{"role": "user", "content": "hi"}], role="main"))
    asyncio.run(client.aclose())
    assert captured_models == ["single-best-model", "single-best-model"]


def test_llm_client_retries_429_and_503_but_not_401(monkeypatch) -> None:
    monkeypatch.setattr(llm_client, "RETRY_BACKOFF_BASE_S", 0.0)
    cfg = {
        "provider": "openai_compatible",
        "protocol": "openai",
        "base_url": "https://api.example.com/v1",
        "auth_mode": "api_key",
        "api_key": "sk-test",
        "model": "m1",
        "model_flash": "m1",
        "timeout_s": 5.0,
        "thinking": "off",
    }
    responses = [
        httpx.Response(429, text="rate limited"),
        httpx.Response(503, text="overloaded"),
        httpx.Response(200, json={"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]}),
    ]
    calls = {"n": 0}

    async def fake_post(self, url, headers=None, json=None, timeout=None):
        calls["n"] += 1
        return responses.pop(0)

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    client = llm_client.LLMClient(cfg=cfg)
    text, _meta = asyncio.run(client.complete([{"role": "user", "content": "hi"}]))
    assert text == "OK"
    assert calls["n"] == 3

    calls["n"] = 0

    async def fake_401(self, url, headers=None, json=None, timeout=None):
        calls["n"] += 1
        return httpx.Response(401, text="bad key")

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_401)
    with pytest.raises(llm_client.LLMError):
        asyncio.run(client.complete([{"role": "user", "content": "hi"}]))
    assert calls["n"] == 1
    asyncio.run(client.aclose())


def test_list_models_supports_openai_anthropic_ollama_and_gemini(monkeypatch) -> None:
    async def run():
        # OpenAI /models
        async def openai_get(self, url, headers=None, timeout=None):
            assert url == "https://api.openai.com/v1/models"
            return httpx.Response(200, json={"data": [{"id": "gpt-b", "owned_by": "openai"}, {"id": "gpt-a"}]})

        monkeypatch.setattr(httpx.AsyncClient, "get", openai_get)
        res = await llm_client.list_models({
            "provider": "openai_compatible",
            "protocol": "openai",
            "base_url": "https://api.openai.com/v1",
            "auth_mode": "api_key",
            "api_key": "sk-1",
        })
        assert [m["id"] for m in res["models"]] == ["gpt-a", "gpt-b"]

        # Anthropic /v1/models
        async def anth_get(self, url, headers=None, timeout=None):
            assert url == "https://api.anthropic.com/v1/models?limit=100"
            assert headers.get("x-api-key") == "sk-ant"
            return httpx.Response(200, json={"data": [{"id": "claude-sonnet", "display_name": "Claude Sonnet"}]})

        monkeypatch.setattr(httpx.AsyncClient, "get", anth_get)
        res_anth = await llm_client.list_models({
            "provider": "anthropic",
            "protocol": "anthropic",
            "base_url": "https://api.anthropic.com",
            "auth_mode": "api_key",
            "api_key": "sk-ant",
        })
        assert res_anth["models"] == [{"id": "claude-sonnet", "label": "Claude Sonnet", "owned_by": "anthropic"}]

        # Ollama fallback to /api/tags
        async def ollama_get(self, url, headers=None, timeout=None):
            if url.endswith("/v1/models"):
                return httpx.Response(404, text="not found")
            assert url == "http://127.0.0.1:11434/api/tags"
            return httpx.Response(200, json={"models": [{"name": "qwen2.5-coder:14b"}]})

        monkeypatch.setattr(httpx.AsyncClient, "get", ollama_get)
        res_ol = await llm_client.list_models({
            "provider": "ollama",
            "protocol": "openai",
            "base_url": "http://127.0.0.1:11434/v1",
            "auth_mode": "none",
            "api_key": "",
        })
        assert [m["id"] for m in res_ol["models"]] == ["qwen2.5-coder:14b"]

        # Gemini models/... prefix stripped
        async def gem_get(self, url, headers=None, timeout=None):
            return httpx.Response(200, json={"models": [{"name": "models/gemini-2.5-pro", "displayName": "Gemini 2.5 Pro"}]})

        monkeypatch.setattr(httpx.AsyncClient, "get", gem_get)
        res_gem = await llm_client.list_models({
            "provider": "openai_compatible",
            "protocol": "openai",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "auth_mode": "api_key",
            "api_key": "g-key",
        })
        assert res_gem["models"][0]["id"] == "gemini-2.5-pro"

    asyncio.run(run())


def test_api_llm_models_origin_binding_blocks_key_exfiltration(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "LLM_CONFIG_PATH", tmp_path / "llm_config.json")
    db.init_db()
    llm_client.save_config({
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com",
        "api_key": "sk-secret-9999",
        "model": "deepseek-v4-pro",
    })
    seen_headers: list[dict] = []

    async def fake_list(cfg):
        seen_headers.append({"base_url": cfg["base_url"], "api_key": cfg["api_key"]})
        if not cfg["api_key"]:
            raise llm_client.LLMError("missing api_key")
        return {"ok": True, "provider": cfg["provider"], "base_url": cfg["base_url"], "count": 1, "models": [{"id": "deepseek-v4-pro", "label": "deepseek-v4-pro"}], "source": "live"}

    monkeypatch.setattr("app.routers.settings.list_models", fake_list)
    with TestClient(main.app) as client:
        ok_resp = client.post("/api/llm/models", json={})
        assert ok_resp.status_code == 200
        assert seen_headers[-1]["api_key"] == "sk-secret-9999"

        evil_resp = client.post("/api/llm/models", json={"base_url": "https://attacker.example/v1"})
        assert evil_resp.status_code == 502
        assert seen_headers[-1]["api_key"] == ""


# ---------------------------------------------------------------- Contract & Section 3 gates


def test_gates_reject_stdin_dash_f_and_setup_ordering(_ok_kubectl) -> None:
    env_sol = _make_env(solution={"manifests": [], "commands": ["kubectl -n payments apply -f -"]})
    errs = asyncio.run(gates.validate_gates(env_sol))
    assert any("'-f -'" in e for e in errs), errs

    env_setup = _make_env(setup={
        "namespaces": ["payments"],
        "manifests": BASE["setup"]["manifests"],
        "commands": [
            "kubectl -n payments rollout status deployment/pay",
            "kubectl -n payments patch deployment pay -p '{}'",
        ],
    })
    errs_s = asyncio.run(gates.validate_gates(env_setup))
    assert any("rollout status" in e for e in errs_s), errs_s
    assert any("declared in setup.manifests" in e for e in errs_s), errs_s


def test_dry_run_rewrites_namespace_to_default_and_catches_invalid_requests(monkeypatch) -> None:
    seen_payloads: list[str] = []

    async def fake_kubectl(args, timeout=20, stdin_data=None):
        seen_payloads.append(stdin_data or "")
        if "namespace: default" in (stdin_data or ""):
            return ProcResult(1, "", "Invalid value: requests must be less than or equal to limits")
        return ProcResult(0, "", "")

    monkeypatch.setattr(cluster, "kubectl", fake_kubectl)
    env = _make_env(
        setup={
            "namespaces": ["nonexistent-ns"],
            "manifests": [
                "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: pay\n  namespace: nonexistent-ns\n"
                "spec:\n  template:\n    spec:\n      containers:\n      - name: web\n        image: nginx:1.27-alpine\n"
                "        resources:\n          requests:\n            cpu: 500m\n          limits:\n            cpu: 100m\n"
            ],
        },
        checks=[
            {"id": "c1", "description": "ok", "type": "kubectl_resource_exists",
             "params": {"kind": "deployment", "name": "pay", "namespace": "nonexistent-ns"}},
        ],
    )
    errs = asyncio.run(gates.validate_gates(env))
    assert any("requests must be less than" in e for e in errs), errs
    assert env.setup.manifests[0].find("nonexistent-ns") != -1  # original envelope not mutated
    assert seen_payloads and "namespace: default" in seen_payloads[0]


def test_dry_run_tolerates_crd_declared_in_setup(monkeypatch) -> None:
    async def fake_kubectl(args, timeout=20, stdin_data=None):
        if "kind: Widget" in (stdin_data or ""):
            return ProcResult(1, "", "no matches for kind \"Widget\" in version \"demo.io/v1\"")
        return ProcResult(0, "", "")

    monkeypatch.setattr(cluster, "kubectl", fake_kubectl)
    env = _make_env(
        setup={
            "namespaces": ["payments"],
            "manifests": [
                "apiVersion: apiextensions.k8s.io/v1\nkind: CustomResourceDefinition\nmetadata:\n  name: widgets.demo.io\n"
                "spec:\n  group: demo.io\n  names:\n    kind: Widget\n    plural: widgets\n    singular: widget\n"
            ],
        },
        solution={
            "manifests": [
                "apiVersion: demo.io/v1\nkind: Widget\nmetadata:\n  name: w1\n  namespace: payments\n"
            ],
            "commands": [],
        },
        cleanup={"namespaces": ["payments"], "commands": ["kubectl delete crd widgets.demo.io"]},
    )
    errs = asyncio.run(gates.validate_gates(env))
    assert not any("dry-run server rejeitou" in e for e in errs), errs


def test_gates_block_json_latest_cmd_latest_security_and_forbidden_verbs(_ok_kubectl) -> None:
    # JSON manifest with :latest
    json_env = _make_env(setup={
        "namespaces": ["payments"],
        "manifests": [json.dumps({
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": "p1", "namespace": "payments"},
            "spec": {"containers": [{"name": "c", "image": "nginx:latest"}]},
        })],
    })
    assert any("sem pin de versão" in e for e in asyncio.run(gates.validate_gates(json_env)))

    # privileged + hostPID + dangerous hostPath
    sec_env = _make_env(setup={
        "namespaces": ["payments"],
        "manifests": [
            "apiVersion: v1\nkind: Pod\nmetadata:\n  name: p1\n  namespace: payments\n"
            "spec:\n  hostPID: true\n  volumes:\n  - name: root\n    hostPath:\n      path: /\n"
            "  containers:\n  - name: c\n    image: nginx:1.27-alpine\n    securityContext:\n      privileged: true\n"
        ],
    })
    sec_errs = asyncio.run(gates.validate_gates(sec_env))
    assert any("privileged" in e for e in sec_errs)
    assert any("hostPID" in e for e in sec_errs)
    assert any("hostPath" in e for e in sec_errs)

    # hostPath /tmp and hostNetwork remain allowed
    ok_env = _make_env(setup={
        "namespaces": ["payments"],
        "manifests": [
            "apiVersion: v1\nkind: Pod\nmetadata:\n  name: p1\n  namespace: payments\n"
            "spec:\n  hostNetwork: true\n  volumes:\n  - name: tmpd\n    hostPath:\n      path: /tmp/demo\n"
            "  containers:\n  - name: c\n    image: nginx:1.27-alpine\n"
        ],
    })
    ok_errs = asyncio.run(gates.validate_gates(ok_env))
    assert not any("hostPath" in e or "hostNetwork" in e for e in ok_errs), ok_errs

    # Forbidden verbs, flags, kube-system mutation, cmd :latest
    cmd_env = _make_env(solution={
        "manifests": [],
        "commands": [
            "kubectl run foo --image=nginx:latest -n payments",
            "kubectl set image deploy/pay web=nginx:latest -n payments",
            "kubectl -n payments exec deploy/pay -- ls",
            "kubectl --kubeconfig /etc/x get pods",
            "kubectl -n kube-system delete deployment coredns",
        ],
    })
    cmd_errs = asyncio.run(gates.validate_gates(cmd_env))
    assert any("verb 'run'" in e for e in cmd_errs)
    assert any("verb 'exec'" in e for e in cmd_errs)
    assert any("--kubeconfig" in e for e in cmd_errs)
    assert any("kube-system" in e for e in cmd_errs)
    assert any("sem pin de versão" in e for e in cmd_errs)

    # Read-only kube-system top allowed
    top_env = _make_env(solution={"manifests": [], "commands": ["kubectl top pods -n kube-system"]})
    assert not any("kube-system" in e for e in asyncio.run(gates.validate_gates(top_env)))


def test_gates_node_verbs_and_static_pods(_ok_kubectl) -> None:
    drain_bad = _make_env(
        destructive=False,
        solution={"manifests": [], "commands": ["kubectl drain node01 --force"]},
    )
    errs = asyncio.run(gates.validate_gates(drain_bad))
    assert any("destrutiva" in e for e in errs)
    assert any("uncordon node01" in e for e in errs)

    taint_ok = _make_env(
        destructive=False,
        setup={"namespaces": ["payments"], "commands": ["kubectl taint nodes node02 app=blue:NoSchedule"]},
        cleanup={"namespaces": ["payments"], "commands": ["kubectl taint nodes node02 app=blue:NoSchedule-"]},
    )
    assert not any("taint" in e for e in asyncio.run(gates.validate_gates(taint_ok)))

    taint_noexec = _make_env(
        destructive=False,
        setup={"namespaces": ["payments"], "commands": ["kubectl taint nodes node02 app=blue:NoExecute"]},
        cleanup={"namespaces": ["payments"], "commands": ["kubectl taint nodes node02 app=blue:NoExecute-"]},
    )
    assert any("destrutiva" in e for e in asyncio.run(gates.validate_gates(taint_noexec)))

    static_bad = _make_env(
        destructive=False,
        setup={
            "namespaces": ["payments"],
            "node_commands": [NodeCommand(node="controlplane", command="sed -i 's/a/b/' /etc/kubernetes/manifests/kube-apiserver.yaml", sudo=True, backup_paths=["/etc/kubernetes/manifests/kube-apiserver.yaml"])],
        },
    )
    assert any("/etc/kubernetes/manifests" in e for e in asyncio.run(gates.validate_gates(static_bad)))


# ---------------------------------------------------------------- Prober sanity & Orchestrator loop


def test_prober_sanity_requires_half_weight_failure(monkeypatch) -> None:
    gp = _make_pipeline()

    class WeakEngine:
        async def apply_setup(self, env): return {}
        async def settle(self, ns, timeout_s=60): return True
        async def cleanup(self, env): return {}
        async def run_checks(self, env, **kw):
            return {
                "all_passed": False,
                "infra_error": False,
                "results": [
                    {"check_id": "c1", "status": "FAIL", "description": "x"},
                    {"check_id": "c2", "status": "PASS", "description": "y"},
                    {"check_id": "c3", "status": "PASS", "description": "z"},
                    {"check_id": "c4", "status": "PASS", "description": "w"},
                ],
            }

    clock = {"t": 0.0}

    async def fast_sleep(_s): return None
    def fake_monotonic():
        clock["t"] += 20.0
        return clock["t"]

    monkeypatch.setattr("app.pipeline.prober.asyncio.sleep", fast_sleep)
    monkeypatch.setattr("app.pipeline.prober.time.monotonic", fake_monotonic)
    gp.prober.engine = WeakEngine()  # type: ignore[assignment]
    env = _make_env(checks=[
        CheckSpec(id=f"c{i}", description="d", type="kubectl_resource_exists", params={"kind": "pod", "name": "p", "namespace": "payments"}, weight_ratio=1.0)
        for i in range(1, 5)
    ])
    out = asyncio.run(gp.prober.probe_locked_detailed(env))
    assert out.ok is False
    assert "25% weight" in out.detail


def test_build_one_skips_repair_when_probe_report_missing(tmp_path, monkeypatch, _ok_kubectl) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()
    gp = _make_pipeline()
    env = _make_env()

    async def fake_complete(messages, **kwargs):
        return env.model_dump_json(), {"provider": "mock", "model": "unified-model-1"}

    repair_mock = AsyncMock()
    probe_seq = [
        ProbeOutcome(False, "solution apply failed: no objects passed to apply", "content", report=None),
        ProbeOutcome(True, "ok", "ok", report={"all_passed": True, "results": []}),
    ]
    monkeypatch.setattr(gp.client, "complete", fake_complete)
    monkeypatch.setattr(gp, "_review", AsyncMock(return_value=("approve", [], {"provider": "mock", "model": "m"}, {"quality_score": 90, "blockers": []})))
    monkeypatch.setattr(gp, "_repair", repair_mock)
    monkeypatch.setattr(gp, "_probe_retry_detailed", AsyncMock(side_effect=probe_seq))

    slot = planner.plan_slots(
        domains=["Services & Networking"], difficulty="exam_standard", count=1,
        constraints=[], available_addons=set(), coverage_cells=[], recent_rows=[], seed="s1",
    )[0]
    res_env, err, _ = asyncio.run(gp._build_one(
        "job-1",
        GenerationRequestModel(domains=["Services & Networking"], difficulty="exam_standard", count=1),
        "topo",
        slot,
    ))
    assert err == "" and res_env is not None
    assert repair_mock.await_count == 0


def test_build_one_reruns_review_after_repair_and_blocks_on_regression(tmp_path, monkeypatch, _ok_kubectl) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()
    gp = _make_pipeline()
    env = _make_env()

    async def fake_complete(messages, **kwargs):
        return env.model_dump_json(), {"provider": "mock", "model": "unified-model-1"}

    reviews = [
        ("approve", [], {"provider": "mock", "model": "m"}, {"quality_score": 92, "blockers": []}),
        ("patch", ["check weakened"], {"provider": "mock", "model": "m"}, {"quality_score": 60, "blockers": ["check weakened"]}),
    ]
    call_idx = {"n": 0}

    async def fake_review(_env, _diff):
        res = reviews[min(call_idx["n"], len(reviews) - 1)]
        call_idx["n"] += 1
        return res

    probes = [
        ProbeOutcome(False, "check c1 failed", "content", report={"results": [{"check_id": "c1", "status": "FAIL"}]}),
        ProbeOutcome(True, "ok", "ok", report={"all_passed": True, "results": []}),
    ]
    monkeypatch.setattr(gp.client, "complete", fake_complete)
    rev_mock = AsyncMock(side_effect=fake_review)
    monkeypatch.setattr(gp, "_review", rev_mock)
    monkeypatch.setattr(gp, "_repair", AsyncMock(return_value=env))
    monkeypatch.setattr(gp, "_probe_retry_detailed", AsyncMock(side_effect=probes))

    slot = planner.plan_slots(
        domains=["Services & Networking"], difficulty="exam_standard", count=1,
        constraints=[], available_addons=set(), coverage_cells=[], recent_rows=[], seed="s2",
        target_archetype_id="sn-service-selector-mismatch",
    )[0]
    monkeypatch.setattr(gp, "_gates", AsyncMock(return_value=[]))
    res_env, err, _ = asyncio.run(gp._build_one(
        "job-2",
        GenerationRequestModel(domains=["Services & Networking"], difficulty="exam_standard", count=1),
        "topo",
        slot,
    ))
    assert res_env is None
    assert "check weakened" in err
    assert rev_mock.await_count >= 2


def test_review_fails_closed_after_retry(monkeypatch) -> None:
    gp = _make_pipeline()
    calls = {"n": 0}

    async def boom(messages, **kwargs):
        calls["n"] += 1
        raise RuntimeError("transient boom")

    monkeypatch.setattr("app.pipeline.orchestrator.asyncio.sleep", AsyncMock())
    monkeypatch.setattr(gp.client, "complete", boom)
    verdict, issues, meta, report = asyncio.run(gp._review(_make_env(), "exam_standard"))
    assert calls["n"] == 2
    assert verdict == "review_error"
    assert report is None
    assert issues and "transient boom" in issues[0]
    assert "review-error" in meta["model"]


def test_blind_verify_auto_enabled_on_hardcore_and_hides_checks(tmp_path, monkeypatch, _ok_kubectl) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()
    gp = _make_pipeline()
    hc_env = _make_env(
        difficulty="hardcore",
        weight=7,
        estimated_minutes=5,
        prompt=(
            "Traffic to `pay-svc` in namespace `payments` is failing.\n\n"
            "Perform the following tasks:\n"
            "1. Fix Deployment `pay` in `payments`.\n"
            "2. Ensure Service `pay-svc` targets port `80`.\n"
            "3. Keep image `nginx:1.27-alpine`."
        ),
        checks=[
            {"id": "c1", "description": "r1", "type": "pod_status_ready", "params": {"namespace": "payments", "label_selector": "app=pay", "min_ready": 1}},
            {"id": "c2", "description": "r2", "type": "service_endpoints_ready", "params": {"namespace": "payments", "service_name": "pay-svc", "min_ready_addresses": 1}},
            {"id": "c3", "description": "r3", "type": "deployment_rollout_ready", "params": {"namespace": "payments", "name": "pay", "min_ready_replicas": 1}},
            {"id": "c4", "description": "r4", "type": "kubectl_resource_exists", "params": {"kind": "service", "name": "pay-svc", "namespace": "payments"}},
        ],
        setup={
            "namespaces": ["payments"],
            "manifests": [
                "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: pay\n  namespace: payments\n"
                "spec:\n  selector:\n    matchLabels:\n      app: pay\n"
                "  template:\n    metadata:\n      labels:\n        app: pay\n"
                "    spec:\n      containers:\n      - name: web\n        image: nginx:1.27-alpine\n",
                "apiVersion: v1\nkind: Service\nmetadata:\n  name: pay-svc\n  namespace: payments\n"
                "spec:\n  selector:\n    app: pay\n  ports:\n  - port: 80\n",
            ],
        },
        solution={"manifests": [], "commands": ["kubectl -n payments rollout restart deployment pay"]},
    )

    blind_payloads: list[dict] = []

    async def fake_complete(messages, **kwargs):
        if "solving a lab task BLIND" in messages[0]["content"]:
            blind_payloads.append(json.loads(messages[1]["content"]))
            return json.dumps({
                "manifests": [],
                "commands": ["kubectl -n payments rollout restart deployment pay"],
                "node_commands": [],
                "ambiguities": [],
            }), {"provider": "mock", "model": "unified-model-1"}
        return hc_env.model_dump_json(), {"provider": "mock", "model": "unified-model-1"}

    monkeypatch.setattr(gp.client, "complete", fake_complete)
    monkeypatch.setattr(gp, "_review", AsyncMock(return_value=("approve", [], {"provider": "mock", "model": "m"}, {"quality_score": 90, "blockers": []})))
    monkeypatch.setattr(gp, "_probe_retry_detailed", AsyncMock(return_value=ProbeOutcome(True, "ok", "ok", report={"all_passed": True, "results": []})))
    cand_probe = AsyncMock(return_value=ProbeOutcome(True, "blind ok", "ok", report={"all_passed": True, "results": []}))
    monkeypatch.setattr(gp, "_probe_candidate_retry", cand_probe)

    slot = planner.plan_slots(
        domains=["Services & Networking"], difficulty="hardcore", count=1,
        constraints=[], available_addons=set(), coverage_cells=[], recent_rows=[], seed="hc1",
        target_archetype_id="sn-service-selector-mismatch",
    )[0]
    monkeypatch.setattr(gp, "_gates", AsyncMock(return_value=[]))
    # Simulate fill-archetypes where request.difficulty is exam_standard but slot.difficulty is hardcore
    res_env, err, _ = asyncio.run(gp._build_one(
        "job-hc",
        GenerationRequestModel(domains=["Services & Networking"], difficulty="exam_standard", count=1),
        "topo",
        slot,
    ))
    assert err == "" and res_env is not None
    assert res_env.difficulty == "hardcore"
    assert cand_probe.await_count == 1
    assert blind_payloads
    bp = blind_payloads[0]
    for secret_key in ("checks", "solution", "hints", "fast_solution_commands", "reference_solution"):
        assert secret_key not in bp
    assert gp._slot_quality[0][1]["blind_verified"] is True


def test_similarity_dedup_detects_near_duplicate(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    db.init_db()
    env1 = _make_env(id="dup-1", title="Fix Payment Gateway Service", archetype_id="sn-svc-selector")
    bank.publish_question(env1, source="seed", state="published")
    env2 = _make_env(id="dup-2", title="Fix Payment Gateway Service Routing", archetype_id="sn-svc-selector")
    sim = bank.find_similar_published(env2)
    assert sim is not None and sim["similarity"] >= 0.72


def test_eval_cli_defaults_to_no_publish(monkeypatch) -> None:
    seen: list[tuple[bool, bool | None]] = []

    async def fake_eval(count, diffs, publish, blind_verify=None):
        seen.append((publish, blind_verify))
        return {"published": 1}

    monkeypatch.setattr(pipeline_cli, "_run_eval", fake_eval)
    assert pipeline_cli.main(["eval", "--count", "1"]) == 0
    assert pipeline_cli.main(["eval", "--count", "1", "--publish", "--blind-verify"]) == 0
    assert seen == [(False, None), (True, True)]


def test_seed_validate_gates_only_works_without_cluster(tmp_path, monkeypatch) -> None:
    from app import seed

    monkeypatch.setattr(config, "KUBECONFIG_PATH", tmp_path / "missing-kubeconfig")

    async def fail_kubectl(*args, **kwargs):
        raise AssertionError("kubectl must not be called when run_dry_run=False / offline gates-only")

    monkeypatch.setattr(cluster, "kubectl", fail_kubectl)
    errs = asyncio.run(gates.validate_gates(_make_env(), run_dry_run=False))
    assert errs == [], errs
    failures = asyncio.run(seed.validate(ids=["seed-wl-hpa-autoscale"], gates_only=True))
    assert failures == 0
