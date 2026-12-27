# Security Policy

## Scope & Threat Model

CKA Arena is a **single-user, local-only** study tool that intentionally opens a **real shell (PTY) on your host machine** inside your browser so you can run `kubectl`, `helm`, `vim`, and node access commands (`ssh` / `docker exec`).

Because of this design:

- **Anyone who can reach the server port can run commands as your local OS user.**
- CKA Arena is **not** designed for multi-user hosting, public internet deployment, or exposure behind reverse proxies, tunnels, or port-forwards.
- Lab scenarios deliberately break Kubernetes components (`kubelet`, static pods, `etcd`, networking) inside the lab nodes. Only connect CKA Arena to a disposable cluster created for practice.

## Built-In Safeguards

1. **Loopback-only binding:** The FastAPI server binds exclusively to `127.0.0.1` (`CKA_PORT` configures the port, default `8765`).
2. **WebSocket origin validation:** `/ws/terminal/{tab_id}` rejects browser connections (`4403`) whose `Origin` header does not match `http://127.0.0.1:<port>` or `http://localhost:<port>`, unless `CKA_ARENA_ALLOW_REMOTE=1` is explicitly set.
3. **Optional API token (`CKA_ARENA_TOKEN`):** When set, all `/api/*` routes require `Authorization: Bearer <token>` — including `/api/events`, which also accepts `?token=<token>` for browser `EventSource` clients.
   - **Important limitation:** `CKA_ARENA_TOKEN` does **not** protect `/ws/terminal/*`, `/`, or `/static/*`, and the built-in browser UI does not send it. It exists only for local API scripting, not to safely expose the app over a network.
4. **Dedicated kubeconfig:** Both the backend and embedded exam shells always use `~/.cka-arena/kubeconfig` (contexts `cka`, `cka-ops`, `cka-edge`) and never read or mutate your personal `~/.kube/config`.
5. **Isolated terminal scratch directories:** Each local shell tab runs inside `~/.cka-arena/scratch/<tab_id>` with path-guarded cleanup on tab close and startup orphan sweeping.
6. **Scenario safety guardrails:** Before applying scenarios, `app/pipeline/gates.py` blocks destructive patterns (`rm -rf /`, `mkfs`, `dd if=`, `kubeadm reset`, deleting protected namespaces such as `kube-system`/`default`/`kube-public`/`kube-node-lease`), requires `backup_paths` for node mutations under system directories, and requires `destructive: true` for cluster-wide mutations (`etcdctl snapshot restore`, `kubeadm certs renew`/`upgrade`, apiserver restarts).
7. **Secrets & local command telemetry:**
   - LLM API keys live in `llm_config.json` (git-ignored) and are always masked when returned by `/api/llm/config`.
   - Commands typed in local shell tabs are logged to local SQLite (`command_audit`) to power the post-session Speed Coach. Lines matching secret-like patterns (`token`, `password`, `passwd`, `api_key`, `secret`, `sk-...`, `export *KEY`) are dropped before storage. Command logs are excluded from portable backups (`app/backup.py`) and are never sent to LLM providers.
8. **AI provider data boundary:** Optional AI generation sends lab topology metadata (node names, internal IPs, Kubernetes version, architecture, installed addons) and your generation request to the provider you configure. Nothing is sent when AI generation is unused.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report security issues privately using **GitHub Security Advisories** on this repository (`https://github.com/Fabi0x01/cka-arena/security/advisories/new`).

Include:
- A clear description of the issue and its impact
- Reproduction steps or a minimal proof of concept
- Any relevant OS, provider (`multipass` or `kind`), and commit SHA details

Please keep in mind the documented single-user, loopback-only threat model when evaluating severity. Issues that require bypassing loopback binding via a user-configured proxy/tunnel without auth are out of scope, whereas bypasses of the WebSocket `Origin` check, path-guarding escapes, scenario gate bypasses, or unintended host escalation are in scope.
