"""Live 1-click Guided Sandbox Lab engine across all 40 Study Path topics."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import time
from typing import Any, Literal

from app import config, db


@dataclass(frozen=True)
class SandboxTask:
    title: str
    goal: str
    explanation: str
    command: str
    verify_cmd: str
    verify_contains: tuple[str, ...] = ()
    verify_not_contains: tuple[str, ...] = ()
    takeaway: str = ""


@dataclass(frozen=True)
class SandboxRecipe:
    topic_id: str
    namespace: str  # e.g. "cka-lab-helm" or "" for inspect-only cluster topics
    mode: Literal["cluster", "inspect"]
    summary: str
    setup_files: dict[str, str]
    setup_yaml: str
    setup_cmds: tuple[str, ...]
    cleanup_cmds: tuple[str, ...]
    tasks: tuple[SandboxTask, ...]


def lab_root() -> Path:
    return config.CKA_DIR / "study-labs"


def workdir_for(topic_id: str) -> Path:
    return lab_root() / topic_id


def _load_all_recipes() -> dict[str, SandboxRecipe]:
    from app.study.sandbox_recipes_a import RECIPES_A
    from app.study.sandbox_recipes_b import RECIPES_B

    merged: dict[str, SandboxRecipe] = {}
    for group in (RECIPES_A, RECIPES_B):
        for recipe in group:
            merged[recipe.topic_id] = recipe
    return merged


ALL_RECIPES: dict[str, SandboxRecipe] = _load_all_recipes()


def _provider_tokens() -> dict[str, str]:
    from app import provider as provider_mod

    p_name = provider_mod.provider_name()
    cp = provider_mod.resolve_node_name("controlplane")
    n1 = provider_mod.resolve_node_name("node01")
    n2 = provider_mod.resolve_node_name("node02")
    if p_name == "kind":
        exec_cp = f"docker exec {cp} sh -c"
        exec_1 = f"docker exec {n1} sh -c"
    else:
        exec_cp = "ssh -o ConnectTimeout=5 cka-controlplane"
        exec_1 = "ssh -o ConnectTimeout=5 cka-node01"
    return {
        "__NODE_CP__": cp,
        "__NODE_1__": n1,
        "__NODE_2__": n2,
        "__ETCD_POD__": f"etcd-{cp}",
        "__NODE_EXEC_CP__": exec_cp,
        "__NODE_EXEC_1__": exec_1,
    }


def _render_str(text: str, recipe: SandboxRecipe, workdir: Path) -> str:
    out = (
        str(text)
        .replace("__WORKDIR__", str(workdir))
        .replace("__NS__", recipe.namespace)
    )
    if "__NODE_" in out or "__ETCD_POD__" in out:
        for tok, val in _provider_tokens().items():
            out = out.replace(tok, val)
    return out


def _kubectl_env() -> dict[str, str]:
    env = dict(os.environ)
    env["KUBECONFIG"] = str(config.KUBECONFIG_PATH)
    return env


def _kubectl_base() -> list[str]:
    return [
        "kubectl",
        "--kubeconfig",
        str(config.KUBECONFIG_PATH),
        "--context",
        config.KUBECTL_CONTEXT,
    ]


def _run_bash(cmd: str, cwd: Path, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", cmd],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=_kubectl_env(),
    )


def get_sandbox_spec(topic_id: str) -> dict[str, Any] | None:
    recipe = ALL_RECIPES.get(topic_id)
    if not recipe:
        return None
    wd = workdir_for(topic_id)
    return {
        "topic_id": recipe.topic_id,
        "namespace": recipe.namespace,
        "workdir": str(wd),
        "mode": recipe.mode,
        "summary": _render_str(recipe.summary, recipe, wd),
        "tasks": [
            {
                "index": idx,
                "title": _render_str(t.title, recipe, wd),
                "goal": _render_str(t.goal, recipe, wd),
                "explanation": _render_str(t.explanation, recipe, wd),
                "command": _render_str(t.command, recipe, wd),
                "verify_cmd": _render_str(t.verify_cmd, recipe, wd),
                "takeaway": _render_str(t.takeaway, recipe, wd),
            }
            for idx, t in enumerate(recipe.tasks)
        ],
    }


def start_sandbox(topic_id: str) -> dict[str, Any]:
    recipe = ALL_RECIPES.get(topic_id)
    if not recipe:
        raise KeyError(topic_id)

    wd = workdir_for(topic_id)
    if wd.exists():
        shutil.rmtree(wd, ignore_errors=True)
    wd.mkdir(parents=True, exist_ok=True)

    logs: list[str] = []
    for rel_path, content in recipe.setup_files.items():
        target = wd / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_render_str(content, recipe, wd), encoding="utf-8")
    if recipe.setup_files:
        logs.append(f"Prepared {len(recipe.setup_files)} lab file(s) in {wd}")

    env = _kubectl_env()
    if recipe.namespace:
        ns = recipe.namespace
        try:
            del_res = subprocess.run(
                [*_kubectl_base(), "delete", "namespace", ns, "--ignore-not-found", "--wait=true", "--timeout=45s"],
                capture_output=True,
                text=True,
                timeout=50,
                env=env,
            )
            if del_res.returncode != 0 and del_res.stderr.strip():
                logs.append(f"Namespace pre-clean note: {del_res.stderr.strip()[:200]}")
            mk_res = subprocess.run(
                [*_kubectl_base(), "create", "namespace", ns],
                capture_output=True,
                text=True,
                timeout=15,
                env=env,
            )
            if mk_res.returncode != 0:
                return {
                    "ok": False,
                    "topic_id": topic_id,
                    "namespace": ns,
                    "workdir": str(wd),
                    "mode": recipe.mode,
                    "message": mk_res.stderr.strip() or "Failed to create sandbox namespace — is the cluster running?",
                    "log": "\n".join(logs),
                }
            subprocess.run(
                [
                    *_kubectl_base(),
                    "label",
                    "namespace",
                    ns,
                    "cka-arena.io/managed=true",
                    "cka-arena.io/sandbox=true",
                    "--overwrite",
                ],
                capture_output=True,
                text=True,
                timeout=15,
                env=env,
            )
            logs.append(f"Created clean namespace {ns}")
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return {
                "ok": False,
                "topic_id": topic_id,
                "namespace": ns,
                "workdir": str(wd),
                "mode": recipe.mode,
                "message": f"Cluster unavailable while creating {ns}: {exc}",
                "log": "\n".join(logs),
            }

    if recipe.setup_yaml.strip():
        rendered_yaml = _render_str(recipe.setup_yaml, recipe, wd)
        args = [*_kubectl_base(), "apply", "-f", "-"]
        if recipe.namespace:
            args.extend(["-n", recipe.namespace])
        try:
            app_res = subprocess.run(
                args,
                input=rendered_yaml,
                capture_output=True,
                text=True,
                timeout=25,
                env=env,
            )
            if app_res.returncode != 0:
                return {
                    "ok": False,
                    "topic_id": topic_id,
                    "namespace": recipe.namespace,
                    "workdir": str(wd),
                    "mode": recipe.mode,
                    "message": app_res.stderr.strip()[:400] or "Failed applying sandbox resources.",
                    "log": "\n".join(logs),
                }
            logs.append(app_res.stdout.strip() or "Applied sandbox resources")
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return {
                "ok": False,
                "topic_id": topic_id,
                "namespace": recipe.namespace,
                "workdir": str(wd),
                "mode": recipe.mode,
                "message": f"Failed applying sandbox YAML: {exc}",
                "log": "\n".join(logs),
            }

    for raw_cmd in recipe.setup_cmds:
        cmd = _render_str(raw_cmd, recipe, wd)
        try:
            cmd_res = _run_bash(cmd, cwd=wd, timeout=35)
            if cmd_res.returncode != 0:
                return {
                    "ok": False,
                    "topic_id": topic_id,
                    "namespace": recipe.namespace,
                    "workdir": str(wd),
                    "mode": recipe.mode,
                    "message": cmd_res.stderr.strip()[:400] or f"Setup command failed: {cmd}",
                    "log": "\n".join(logs),
                }
            if cmd_res.stdout.strip():
                logs.append(cmd_res.stdout.strip()[:300])
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return {
                "ok": False,
                "topic_id": topic_id,
                "namespace": recipe.namespace,
                "workdir": str(wd),
                "mode": recipe.mode,
                "message": f"Setup command error: {exc}",
                "log": "\n".join(logs),
            }

    return {
        "ok": True,
        "topic_id": topic_id,
        "namespace": recipe.namespace,
        "workdir": str(wd),
        "mode": recipe.mode,
        "summary": recipe.summary,
        "message": (
            f"Guided Lab ready in namespace `{recipe.namespace}`"
            if recipe.namespace
            else f"Guided Inspection Lab ready in `{wd}`"
        ),
        "log": "\n".join(logs),
    }


def verify_sandbox_task(topic_id: str, task_index: int) -> dict[str, Any]:
    recipe = ALL_RECIPES.get(topic_id)
    if not recipe:
        raise KeyError(topic_id)
    if task_index < 0 or task_index >= len(recipe.tasks):
        raise ValueError(f"task_index out of range: {task_index}")

    task = recipe.tasks[task_index]
    wd = workdir_for(topic_id)
    wd.mkdir(parents=True, exist_ok=True)
    cmd = _render_str(task.verify_cmd, recipe, wd)

    try:
        res = _run_bash(cmd, cwd=wd, timeout=15)
        stdout = res.stdout or ""
        stderr = res.stderr or ""
        rc = res.returncode
    except FileNotFoundError as exc:
        return {
            "topic_id": topic_id,
            "task_index": task_index,
            "ok": False,
            "stdout": "",
            "stderr": "",
            "message": f"Required CLI missing: {exc.filename}",
        }
    except subprocess.TimeoutExpired:
        return {
            "topic_id": topic_id,
            "task_index": task_index,
            "ok": False,
            "stdout": "",
            "stderr": "",
            "message": "Verification command timed out after 15s.",
        }

    low = stdout.lower()
    contains_ok = (
        all(token.lower() in low for token in task.verify_contains)
        if task.verify_contains
        else bool(stdout.strip())
    )
    excludes_ok = all(token.lower() not in low for token in task.verify_not_contains)
    passed = rc == 0 and contains_ok and excludes_ok

    verified_steps: list[int] = []
    if passed:
        now = time.time()
        bit = 1 << task_index
        all_done_mask = (1 << len(recipe.tasks)) - 1
        with db.connect() as conn:
            row = conn.execute(
                "SELECT practice_verified_mask, practice_done FROM study_progress WHERE topic_id = ?",
                (topic_id,),
            ).fetchone()
            prev_mask = int(row["practice_verified_mask"] or 0) if row else 0
            new_mask = prev_mask | bit
            auto_practice_done = 1 if (new_mask & all_done_mask) == all_done_mask else (int(row["practice_done"] or 0) if row else 0)
            conn.execute(
                "INSERT INTO study_progress (topic_id, practice_verified_mask, practice_done, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(topic_id) DO UPDATE SET"
                "  practice_verified_mask = excluded.practice_verified_mask,"
                "  practice_done = MAX(study_progress.practice_done, excluded.practice_done),"
                "  updated_at = excluded.updated_at",
                (topic_id, new_mask, auto_practice_done, now),
            )
            verified_steps = [i for i in range(len(recipe.tasks)) if (new_mask & (1 << i)) != 0]

    msg = "Step verified live!" if passed else (
        stderr.strip()[:260]
        or (f"Expected output containing {list(task.verify_contains)}, got: {stdout.strip()[:160]}" if task.verify_contains else "Run the task command in your docked terminal first, then click Verify Step.")
    )
    return {
        "topic_id": topic_id,
        "task_index": task_index,
        "ok": passed,
        "exit_code": rc,
        "stdout": stdout.strip()[:1200],
        "stderr": stderr.strip()[:600],
        "message": msg,
        "takeaway": _render_str(task.takeaway, recipe, wd) if passed else "",
        "verified_steps": verified_steps,
    }


def cleanup_sandbox(topic_id: str) -> dict[str, Any]:
    recipe = ALL_RECIPES.get(topic_id)
    if not recipe:
        raise KeyError(topic_id)
    wd = workdir_for(topic_id)
    env = _kubectl_env()
    for raw_cmd in recipe.cleanup_cmds:
        cmd = _render_str(raw_cmd, recipe, wd)
        try:
            subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=15, env=env)
        except Exception:
            pass
    if recipe.namespace:
        try:
            subprocess.run(
                [*_kubectl_base(), "delete", "namespace", recipe.namespace, "--ignore-not-found", "--wait=false"],
                capture_output=True,
                text=True,
                timeout=15,
                env=env,
            )
        except Exception:
            pass
    if wd.exists():
        shutil.rmtree(wd, ignore_errors=True)
    return {
        "ok": True,
        "topic_id": topic_id,
        "message": f"Cleaned up sandbox for `{topic_id}`.",
    }
