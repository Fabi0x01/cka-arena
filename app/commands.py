"""Local tool command dispatcher (kubectl/helm) for setup/solution/cleanup."""

from __future__ import annotations

import os
from pathlib import Path
import shlex

from app import cluster, config, provider
from app.ssh_runner import ProcResult, run_local

ALLOWED_TOOLS = ("kubectl", "helm")
_NODE_TARGET_VERBS = frozenset({"taint", "label", "annotate"})
_DIRECT_NODE_VERBS = frozenset({"cordon", "uncordon", "drain"})


class CommandRejected(ValueError):
    pass


def resolve_asset_token(token: str) -> str:
    """Resolve relative asset paths (assets/... or scenarios/seed/assets/...) safely within asset roots."""
    for prefix in ("scenarios/seed/assets/", "assets/"):
        if token.startswith(prefix):
            rel = token[len(prefix):]
            if not rel or Path(rel).is_absolute():
                raise CommandRejected(f"invalid asset path: {token}")
            for base in (config.ASSETS_DIR, config.SOURCE_ASSETS_DIR):
                root = base.resolve()
                candidate = (base / rel).resolve()
                if not candidate.is_relative_to(root):
                    raise CommandRejected(f"asset path escapes root: {token}")
                if candidate.exists():
                    return str(candidate)
            root = config.SOURCE_ASSETS_DIR.resolve()
            fallback = (config.SOURCE_ASSETS_DIR / rel).resolve()
            if not fallback.is_relative_to(root):
                raise CommandRejected(f"asset path escapes root: {token}")
            return str(fallback)
    return token


def _translate_kubectl_node_tokens(tokens: list[str]) -> list[str]:
    """Translate logical node names (controlplane/node01/node02) to kind node names when active."""
    if len(tokens) < 3 or tokens[0] != "kubectl" or provider.provider_name() != "kind":
        return tokens
    out = list(tokens)
    verb = ""
    verb_idx = -1
    skip_next = False
    for idx in range(1, len(out)):
        if skip_next:
            skip_next = False
            continue
        tok = out[idx]
        if tok.startswith("-"):
            if "=" not in tok and idx + 1 < len(out):
                skip_next = True
            continue
        verb = tok
        verb_idx = idx
        break
    if verb in _DIRECT_NODE_VERBS:
        for idx in range(verb_idx + 1, len(out)):
            if out[idx] in config.VM_NAMES:
                out[idx] = provider.resolve_node_name(out[idx])
    elif verb in _NODE_TARGET_VERBS:
        saw_node_resource = False
        for idx in range(verb_idx + 1, len(out)):
            tok = out[idx]
            if tok.startswith("-"):
                continue
            if not saw_node_resource:
                if tok in ("node", "nodes", "no"):
                    saw_node_resource = True
                elif tok.startswith(("node/", "nodes/")):
                    prefix, _, name = tok.partition("/")
                    if name in config.VM_NAMES:
                        out[idx] = f"{prefix}/{provider.resolve_node_name(name)}"
                    saw_node_resource = True
                continue
            if tok in config.VM_NAMES:
                out[idx] = provider.resolve_node_name(tok)
    return out


async def run_tool_command(raw: str, *, timeout: float = 120) -> ProcResult:
    try:
        tokens = shlex.split(raw)
    except ValueError as exc:
        raise CommandRejected(f"invalid command quoting: {exc}") from exc
    if not tokens:
        raise CommandRejected("empty command")

    # Safe stdout redirection (> / >>) strictly limited to /tmp or ~/.cka-arena/scratch (no shell).
    redirect_path: Path | None = None
    redirect_mode = "w"
    if len(tokens) >= 3 and tokens[-2] in (">", ">>"):
        target_raw = tokens[-1]
        redirect_mode = "a" if tokens[-2] == ">>" else "w"
        tokens = tokens[:-2]
        allowed_roots = (Path("/tmp").resolve(), config.SCRATCH_ROOT.resolve())
        try:
            candidate = Path(target_raw).resolve()
        except OSError as exc:
            raise CommandRejected(f"invalid redirect target: {target_raw}") from exc
        if not any(candidate.is_relative_to(root) for root in allowed_roots):
            raise CommandRejected(f"redirect target outside allowed roots: {target_raw}")
        redirect_path = candidate

    tokens = [resolve_asset_token(t) for t in tokens]
    tool = tokens[0]
    if tool not in ALLOWED_TOOLS:
        raise CommandRejected(f"disallowed tool: {tool} (use {'/'.join(ALLOWED_TOOLS)})")
    if tool == "kubectl":
        tokens = _translate_kubectl_node_tokens(tokens)
        res = await cluster.kubectl(tokens[1:], timeout=timeout)
    else:
        # helm/network: always use the dedicated kubeconfig — never ~/.kube/config
        env = {**os.environ, "KUBECONFIG": str(config.KUBECONFIG_PATH)}
        res = await run_local(tokens, timeout=timeout, env=env)
    if redirect_path is not None and res.ok:
        redirect_path.parent.mkdir(parents=True, exist_ok=True)
        with redirect_path.open(redirect_mode, encoding="utf-8") as fh:
            fh.write(res.out)
    return res


def tool_allowed(raw: str) -> bool:
    try:
        tokens = shlex.split(raw)
    except ValueError:
        return False
    return bool(tokens) and tokens[0] in ALLOWED_TOOLS
