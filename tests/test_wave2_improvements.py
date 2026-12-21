"""Tests for Wave 2 improvements: drills grading, seed integrity, Pareto track, sandboxes, and clean backup."""

from __future__ import annotations

import json
from pathlib import Path

from app import backup, config, curriculum, provider, seed, validator
from app.study import drills, sandbox, service
from app.ssh_runner import ProcResult


def test_cli_cloze_skips_flag_placeholders_and_grades_concrete_values() -> None:
    faded = drills.make_faded_command("kubectl expose deploy web --name=<svc> --port=80")
    for b in faded["blanks"]:
        assert "<" not in b["expected"] and ">" not in b["expected"], b

    res = drills.grade_cli_command(
        "k expose deploy web --name=web-svc --port=80",
        "kubectl expose deploy web --name=<svc> --port=80",
    )
    assert res["correct"] is True, res


def test_zero_broken_example_seed_references() -> None:
    seed_dir = seed.seed_dir()
    missing = [
        (a.id, a.example_seed)
        for a in curriculum.ARCHETYPES
        if a.example_seed and not (seed_dir / a.example_seed).is_file()
    ]
    assert missing == [], f"broken example_seed refs: {missing}"


def test_etcd_restore_seed_prevents_false_pass_with_decoy() -> None:
    data = json.loads((seed.seed_dir() / "ca-etcd-restore.json").read_text())
    setup_cmds = " ".join(nc["command"] for nc in data["setup"]["node_commands"])
    assert "post-snapshot-decoy" in setup_cmds
    assert "delete configmap restore-anchor" in setup_cmds
    check_ids = {c["id"] for c in data["checks"]}
    assert "chk-decoy-gone" in check_ids


def test_hpa_seed_checks_min_replicas_and_cpu_target() -> None:
    data = json.loads((seed.seed_dir() / "wl-hpa-autoscale.json").read_text())
    check_ids = {c["id"] for c in data["checks"]}
    assert {"chk-hpa-min", "chk-hpa-min-max", "chk-hpa-cpu-target"} <= check_ids
    assert all('{"metadata":{"name":"api-hpa"}}' not in c for c in data["fast_solution_commands"])


def test_validator_negated_operator_resolves_kind_node_name(monkeypatch) -> None:
    monkeypatch.setattr(provider, "resolve_node_name", lambda n: "cka-worker2" if n == "node02" else n)

    async def fake_kubectl(args, timeout=10, stdin_data=None):
        return ProcResult(0, "cka-worker2 cka-worker2", "")

    monkeypatch.setattr(validator.cluster, "kubectl", fake_kubectl)

    import asyncio

    status, _ev = asyncio.run(
        validator.chk_kubectl_jsonpath({
            "kind": "pod",
            "namespace": "cka-drain",
            "label_selector": "app=drain-web",
            "jsonpath": "{.items[*].spec.nodeName}",
            "operator": "not_contains",
            "expected": "node02",
        })
    )
    assert status == validator.FAIL


def test_pareto_track_is_true_80_20() -> None:
    pareto_topics = [t for t in service.TOPICS if service.is_pareto_critical(t)]
    assert 12 <= len(pareto_topics) <= 20, len(pareto_topics)


def test_sandbox_spec_renders_provider_tokens_for_kind(monkeypatch) -> None:
    monkeypatch.setattr(provider, "provider_name", lambda: "kind")
    monkeypatch.setattr(
        provider,
        "resolve_node_name",
        lambda n: {"controlplane": "cka-control-plane", "node01": "cka-worker", "node02": "cka-worker2"}.get(n, n),
    )
    spec = sandbox.get_sandbox_spec("ca-etcd-backup-restore")
    assert spec is not None
    joined = json.dumps(spec)
    assert "etcd-cka-control-plane" in joined
    assert "ssh -o ConnectTimeout=5 cka-" not in joined
    assert "__ETCD_POD__" not in joined
    assert "__NODE_" not in joined


def test_clean_backup_manifest_has_zero_personal_progress() -> None:
    manifest = json.loads(config.BACKUP_MANIFEST_PATH.read_text())
    counts = manifest["counts"]
    assert counts["published_questions"] >= 44
    assert counts["sessions"] == 0
    assert counts["session_items"] == 0
    assert counts["check_runs"] == 0
    assert counts["archetype_mastery"] == 0
    assert counts["study_progress"] == 0
    assert counts["study_activity"] == 0


def test_curated_bug_hunts_cover_new_high_yield_topics() -> None:
    expected = {
        "wl-hpa-autoscaling",
        "wl-resources-quotas",
        "wl-sidecars-security",
        "wl-stateful-ha-pdb",
        "sn-ingress-deep-dive",
        "sn-ingress-to-gateway",
        "st-configmap-secret-vols",
        "ca-helm-lifecycle",
        "ts-pod-crash-image",
        "ts-probes-config-init",
        "ts-sidecar-logging",
        "ts-service-dns-debug",
    }
    covered = set(drills._BUG_HUNTS_BY_TOPIC.keys())
    assert expected <= covered, expected - covered
