"""Didactic 6-module learning progression across all 40 CKA Study Path topics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LearningModule:
    index: int
    id: str
    title: str
    subtitle: str
    topic_ids: tuple[str, ...]


LEARNING_MODULES: tuple[LearningModule, ...] = (
    LearningModule(
        index=1,
        id="workloads",
        title="Workloads & Scheduling",
        subtitle="Start with how Kubernetes runs, scales, limits, and places Pods on nodes.",
        topic_ids=(
            "wl-deployments-rollouts",
            "wl-resources-quotas",
            "wl-capacity-qos-monitoring",
            "wl-hpa-autoscaling",
            "wl-taints-affinity",
            "wl-daemonsets-jobs-cron",
            "wl-stateful-ha-pdb",
            "wl-sidecars-security",
        ),
    ),
    LearningModule(
        index=2,
        id="networking",
        title="Services & Networking",
        subtitle="Connect Pods reliably with Services, CoreDNS, Ingress, Gateway API, and NetworkPolicies.",
        topic_ids=(
            "sn-services-endpoints",
            "sn-coredns-headless",
            "sn-ingress-deep-dive",
            "sn-gateway-api-core",
            "sn-ingress-to-gateway",
            "sn-gateway-traffic-split",
            "sn-networkpolicies",
            "sn-cni-kubeproxy",
        ),
    ),
    LearningModule(
        index=3,
        id="storage",
        title="Storage & Configuration",
        subtitle="Inject config cleanly and persist data with Volumes, PVCs, StorageClasses, and snapshots.",
        topic_ids=(
            "st-configmap-secret-vols",
            "st-pv-pvc-binding",
            "st-storageclass-dynamic",
            "st-pvc-volume-expansion",
            "st-csi-snapshots-modes",
        ),
    ),
    LearningModule(
        index=4,
        id="access_packaging",
        title="Access, Packaging & Extensions",
        subtitle="Control clusters with kubeconfig & RBAC, package apps with Helm & Kustomize, and extend the API.",
        topic_ids=(
            "ca-kubeconfig-jsonpath",
            "ca-rbac-foundations",
            "ca-helm-lifecycle",
            "ca-kustomize-overlays",
            "ca-crds-operators",
        ),
    ),
    LearningModule(
        index=5,
        id="troubleshooting",
        title="Systematic Troubleshooting",
        subtitle="Diagnose crashing Pods, probes, DNS, storage mounts, kubelet nodes, and control plane breaks.",
        topic_ids=(
            "ts-pod-crash-image",
            "ts-probes-config-init",
            "ts-sidecar-logging",
            "ts-service-dns-debug",
            "ts-storage-node-pressure",
            "ts-node-kubelet-systemd",
            "ts-staticpods-crictl",
            "ts-controlplane-failures",
        ),
    ),
    LearningModule(
        index=6,
        id="cluster_ops",
        title="Cluster Operations & Internals",
        subtitle="Bootstrap kubeadm clusters, upgrade safely, back up etcd, issue PKI certs, and harden HA control planes.",
        topic_ids=(
            "ca-cri-runtimes-prep",
            "ca-kubeadm-bootstrap",
            "ca-kubeadm-upgrades",
            "ca-etcd-backup-restore",
            "ca-tls-csr-certs",
            "ca-ha-controlplane-security",
        ),
    ),
)


def _build_learning_meta() -> dict[str, dict[str, Any]]:
    meta: dict[str, dict[str, Any]] = {}
    cursor = 0
    for mod in LEARNING_MODULES:
        for tid in mod.topic_ids:
            cursor += 1
            meta[tid] = {
                "learning_order": cursor,
                "learning_module": mod.title,
                "learning_module_id": mod.id,
                "learning_module_index": mod.index,
                "learning_module_subtitle": mod.subtitle,
            }
    return meta


LEARNING_META: dict[str, dict[str, Any]] = _build_learning_meta()
