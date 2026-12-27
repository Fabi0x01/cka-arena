"""Security regression tests: Host/CSRF guard, LLM key origin binding, and gate enforcement."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
import pytest

from app import config, llm_client, main
from app.models import CheckSpec, NodeCommand, ScenarioEnvelope, SetupSpec, CleanupSpec
from app.pipeline import gates


def _minimal_env(**kwargs) -> ScenarioEnvelope:
    base = dict(
        schema_version="1.2",
        id="sec-test-1",
        title="Security Gate Test",
        domain="Troubleshooting",
        difficulty="exam_standard",
        weight=4,
        estimated_minutes=3,
        prompt="Test task.\n\nPerform the following tasks:\n1. Fix pod.",
        copy_tokens=["pod"],
        setup=SetupSpec(namespaces=["cka-sec-test"]),
        checks=[
            CheckSpec(
                id="chk-1",
                description="pod exists",
                type="kubectl_resource_exists",
                params={"kind": "pod", "name": "p", "namespace": "cka-sec-test"},
            )
        ],
        cleanup=CleanupSpec(namespaces=["cka-sec-test"]),
    )
    base.update(kwargs)
    return ScenarioEnvelope(**base)


def test_host_header_blocks_dns_rebinding() -> None:
    client = TestClient(main.app)
    res = client.get("/api/health", headers={"Host": "evil.example"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "forbidden_host"


def test_csrf_blocks_cross_origin_and_cross_site_mutations() -> None:
    client = TestClient(main.app)
    res_origin = client.post("/api/backup/create", headers={"Origin": "http://evil.example"})
    assert res_origin.status_code == 403
    assert res_origin.json()["error"]["code"] == "forbidden_origin"

    res_fetch = client.post("/api/backup/create", headers={"Sec-Fetch-Site": "cross-site"})
    assert res_fetch.status_code == 403
    assert res_fetch.json()["error"]["code"] == "forbidden_origin"

    res_referer = client.post("/api/backup/create", headers={"Referer": "http://evil.example/page"})
    assert res_referer.status_code == 403
    assert res_referer.json()["error"]["code"] == "forbidden_origin"


def test_llm_config_blocks_api_key_exfiltration_on_base_url_change(tmp_path, monkeypatch) -> None:
    cfg_path = tmp_path / "llm_config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "provider": "openai_compatible",
                "protocol": "openai",
                "base_url": "https://api.openai.com/v1",
                "auth_mode": "api_key",
                "api_key": "sk-secret-value-123456",
                "model": "gpt-4.1",
                "model_flash": "gpt-4.1-mini",
            }
        )
    )
    monkeypatch.setattr(config, "LLM_CONFIG_PATH", cfg_path)

    with pytest.raises(ValueError, match="changing base_url"):
        llm_client.save_config(
            {
                "provider": "openai_compatible",
                "base_url": "http://attacker.example/v1",
                "api_key": "••••56",
            }
        )

    merged = llm_client.merge_for_test({"base_url": "http://attacker.example/v1"})
    assert merged["api_key"] == ""

    merged_same = llm_client.merge_for_test({"base_url": "https://api.openai.com/v1"})
    assert merged_same["api_key"] == "sk-secret-value-123456"


@pytest.mark.anyio
async def test_gates_block_protected_ns_pki_delete_and_unrecovered_kubelet(monkeypatch) -> None:
    async def fake_kubectl(*args, **kwargs):
        from app.ssh_runner import ProcResult
        return ProcResult(0, "", "")

    monkeypatch.setattr(gates.cluster, "kubectl", fake_kubectl)

    env_ns = _minimal_env(
        setup=SetupSpec(
            namespaces=["cka-sec-test"],
            commands=["kubectl delete namespace kube-system"],
        )
    )
    errs_ns = await gates.validate_gates(env_ns, require_pedagogy=False)
    assert any("protected namespace: kube-system" in e for e in errs_ns), errs_ns

    env_pki = _minimal_env(
        setup=SetupSpec(
            namespaces=["cka-sec-test"],
            node_commands=[
                NodeCommand(node="controlplane", sudo=True, command="rm -rf /etc/kubernetes/pki")
            ],
        )
    )
    errs_pki = await gates.validate_gates(env_pki, require_pedagogy=False)
    assert any("/etc/kubernetes/pki" in e for e in errs_pki), errs_pki

    env_kubelet = _minimal_env(
        setup=SetupSpec(
            namespaces=["cka-sec-test"],
            node_commands=[
                NodeCommand(node="node01", sudo=True, command="systemctl stop kubelet")
            ],
        )
    )
    errs_kub = await gates.validate_gates(env_kubelet, require_pedagogy=False)
    assert any("without restarting it in cleanup.node_commands" in e for e in errs_kub), errs_kub
