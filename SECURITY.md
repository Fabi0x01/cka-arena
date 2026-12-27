# Security Policy

## Scope & Threat Model

CKA Arena is a **single-user, local-only** study tool that intentionally opens a **real shell (PTY) on your host machine** inside your browser so you can run `kubectl`, `helm`, `vim`, and node access commands (`ssh` / `docker exec`).

Because of this design:

- **Anyone who can reach the server port can run commands as your local OS user.**
- CKA Arena is **not** designed for multi-user hosting, public internet deployment, or exposure behind reverse proxies, tunnels, or port-forwards.
- Lab scenarios deliberately break Kubernetes components (`kubelet`, static pods, `etcd`, networking) inside the lab nodes. Only connect CKA Arena to a disposable cluster created for practice.

## Built-In Safeguards

1. **Loopback-only binding & Host validation (DNS rebinding):** The FastAPI server binds exclusively to `127.0.0.1` (`CKA_PORT` configures the port, default `8765`). `host_and_csrf_guard` rejects untrusted `Host` headers (`403 forbidden_host`) unless `CKA_ARENA_ALLOW_REMOTE=1` is explicitly set.
2. **CSRF & WebSocket origin validation:** Mutating `/api/*` requests (`POST`/`PUT`/`PATCH`/`DELETE`) validate `Origin`, `Sec-Fetch-Site`, and `Referer` against loopback origins (`403 forbidden_origin`). `/ws/terminal/{tab_id}` rejects browser connections (`4403`) whose `Origin` header does not match `http://127.0.0.1:<port>` or `http://localhost:<port>`, unless `CKA_ARENA_ALLOW_REMOTE=1`.
3. **Optional API token (`CKA_ARENA_TOKEN`):** When set, all `/api/*` routes require `Authorization: Bearer <token>` (plus `?token=<token>` accepted on `/api/events`), and `/ws/terminal/{tab_id}` also enforces the token (`4401` on mismatch via `Authorization` header or `?token=` query param).
   - **Important limitation:** `CKA_ARENA_TOKEN` does **not** protect `/` or `/static/*`, and the built-in browser UI does not send it. It exists only for local API scripting, not to safely expose the app over a network.
4. **LLM API key origin binding:** Keys live in `llm_config.json` (git-ignored, `0600` permissions) and are always masked in `/api/llm/config`. Changing `base_url` to a different origin via `PUT /api/llm/config` requires supplying an explicit non-masked `api_key` (`400`), and `POST /api/llm/test` never forwards a stored key to an overridden `base_url` origin.
5. **Key-only lab VM SSH (Multipass):** `scripts/cluster/up.sh` injects `~/.cka-arena/id_ed25519.pub` via cloud-init and disables SSH password auth (`ssh_pwauth: false`) by default (`CKA_LAB_ALLOW_PASSWORD=1` opts back in).
6. **Dedicated kubeconfig:** Both the backend and embedded exam shells always use `~/.cka-arena/kubeconfig` (contexts `cka`, `cka-ops`, `cka-edge`) and never read or mutate your personal `~/.kube/config`.
7. **Isolated terminal scratch directories:** Each local shell tab runs inside `~/.cka-arena/scratch/<tab_id>` with path-guarded cleanup on tab close and startup orphan sweeping.
8. **Scenario safety guardrails:** `app/pipeline/gates.py` blocks destructive patterns (`rm -rf /`, `mkfs`, `dd if=`, `kubeadm reset`, global `iptables -F`, `rm ... /etc/kubernetes/pki`, and deleting protected namespaces `kube-system`, `default`, `kube-public`, `kube-node-lease`), requires `backup_paths` for node mutations under system directories, requires `destructive: true` for cluster-wide mutations (`etcdctl snapshot restore`, `kubeadm certs renew`/`upgrade`, apiserver restarts), and requires cleanup restart commands for any node where setup stops `kubelet` or `containerd`.
9. **Local command telemetry & LLM data boundary:**
   - Commands typed in local shell tabs are logged to local SQLite (`command_audit`) to power the post-session Speed Coach. Lines matching secret-like patterns (`token`, `password`, `passwd`, `api_key`, `secret`, `sk-...`, `export *KEY`) are dropped before storage. Command logs are excluded from portable backups (`app/backup.py`).
   - **When AI is configured:** Studio generation sends lab topology metadata (node names, internal IPs, Kubernetes version, architecture, installed addons) and your generation request. If you request **Hint Level 1** during a task with an LLM configured, up to the **last 6 secret-filtered commands** for that task plus live namespace diagnostics are sent to your configured provider to generate a Socratic question. Nothing is sent when no LLM is configured.
10. **Verified fallback binary downloads:** When system package managers are bypassed in `scripts/lib/pkg.sh`, direct downloads of `kubectl`, `helm`, and `kind` are strictly verified against their official `.sha256` / `.sha256sum` digests before installation.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report security issues privately using **GitHub Security Advisories** on this repository (`https://github.com/Fabi0x01/cka-arena/security/advisories/new`).

Include:
- A clear description of the issue and its impact
- Reproduction steps or a minimal proof of concept
- Any relevant OS, provider (`multipass` or `kind`), and commit SHA details

Please keep in mind the documented single-user, loopback-only threat model when evaluating severity. Issues that require bypassing loopback binding via a user-configured proxy/tunnel without auth are out of scope, whereas bypasses of the WebSocket `Origin` check, path-guarding escapes, scenario gate bypasses, or unintended host escalation are in scope.
