# Getting Started

This guide covers supported environments, `./setup.sh` flags, environment variables, local file locations, troubleshooting, and clean removal.

## Requirements

- **Memory:** 8 GB RAM minimum (16 GB recommended for smooth 3-node operation)
- **Disk:** ~30 GB free space for VM images or container images
- **Network:** Internet access during initial setup for packages and container images
- **Python:** >= 3.12 (installed and managed automatically by `uv`)
- **Bridged network (Multipass only):** Required so the host can reach the VMs directly over low-latency bridged IPs (`kind` on WSL2/Docker does not need bridging)

| Environment | Lab driver | Notes |
| :--- | :--- | :--- |
| macOS (`arm64` / `x86_64`) | Multipass VMs | Bridged network, Kubernetes `v1.37` via `kubeadm` |
| Ubuntu / Debian (`x86_64` / `arm64`) | Multipass VMs | Bridged network, Kubernetes `v1.37` via `kubeadm` |
| Windows 11 (WSL2 with `systemd`) | `kind` containers | Runs inside WSL without Docker Desktop or nested VMs (`v1.37.0`) |
| Fedora / Arch | Best effort | Uses Multipass when available, or `kind` with Docker |

## Installation

```bash
git clone https://github.com/Fabi0x01/cka-arena.git && cd cka-arena
./setup.sh
```

`setup.sh` detects your OS/distro, audits prerequisites, **asks before installing** anything missing (unless you pass `--yes`), provisions the 3-node lab (`controlplane`, `node01`, `node02`), wires `~/.cka-arena/kubeconfig` (contexts `cka`, `cka-ops`, `cka-edge`), installs lab addons, restores (or non-destructively syncs) the bundled 89-scenario question bank from `backups/cka_arena_backup.db`, and starts the server at **http://127.0.0.1:8765**.

Default Multipass lab VMs boot with **key-only SSH** using `~/.cka-arena/id_ed25519` (set `CKA_LAB_ALLOW_PASSWORD=1` only if you explicitly need password auth, controlled by `CKA_LAB_PASSWORD`).

All setup actions are logged to `~/.cka-arena/setup.log`.

## `setup.sh` Flags

| Flag | Description |
| :--- | :--- |
| `--yes` | Non-interactive: install missing prerequisites without prompting |
| `--check` | Audit prerequisites only (no installs, no changes); exits `1` if something is missing |
| `--provider NAME` | Force `multipass` (macOS/Linux VMs) or `kind` (WSL2 / Linux + Docker) |
| `--skip-cluster` | Skip provisioning if you already have a lab cluster wired to `~/.cka-arena/kubeconfig` |
| `--restart` | Force restarting the platform server even if a practice session is active |
| `--bridge IFACE` | Network interface for Multipass bridged mode (auto-detected by default) |
| `--llm-config PATH` | Copy an existing LLM provider config file to `./llm_config.json` |
| `--with-addons` | Install `metrics-server`, Gateway API + Envoy Gateway, and `local-path-provisioner` (default) |
| `--no-addons` | Skip lab addon installation |
| `--step NAME` | Run a single step: `deps`, `cluster`, `wire`, `addons`, `seeds`, or `server` |
| `--help` | Show CLI usage |

## Environment Variables

| Variable | Default | Effect |
| :--- | :--- | :--- |
| `CKA_PORT` | `8765` | Server port (always bound to `127.0.0.1`) |
| `CKA_PROVIDER` | Auto per OS | `multipass` or `kind` (also persisted in `~/.cka-arena/provider`) |
| `CKA_AUTO_START` | `1` | Set to `0` to disable automatic lab boot when opening the app |
| `CKA_LAB_PASSWORD` | `ubuntu` | Password for the `ubuntu` user on Multipass lab VMs |
| `CKA_BRIDGE_PREFIX` | Auto-detected | Bridged subnet prefix for Multipass (also persisted in `~/.cka-arena/bridge_prefix`) |
| `CKA_KIND_NODE_VER` | `v1.37.0` | Kubernetes version for `kind` node images |
| `CKA_KIND_IMAGE` | Upstream `kindest/node` | Custom registry/mirror image override for `kind` |
| `CKA_LLM_CONFIG` | `./llm_config.json` | Path to the LLM provider configuration file |
| `CKA_LLM_PROVIDER` | — | Env-based override for LLM provider ID |
| `CKA_LLM_API_KEY` | — | Env-based override for LLM API key |
| `CKA_LLM_BASE_URL` | — | Env-based override for LLM base URL |
| `CKA_LLM_MODEL` | — | Env-based override for primary Builder model |
| `CKA_LLM_MODEL_FLASH` | — | Env-based override for fast Normalizer/Reviewer model |
| `CKA_LLM_THINKING` | — | Set to `on` to enable deep reasoning on toggle-capable providers |
| `CKA_LLM_REASONING_EFFORT` | — | Reasoning effort override for supported providers |
| `CKA_ARENA_TOKEN` | Unset | Requires `Authorization: Bearer <token>` on `/api/*` (`?token=` also accepted on `/api/events`). See [SECURITY.md](../SECURITY.md) |
| `CKA_ARENA_ALLOW_REMOTE` | Disabled | Relaxes WebSocket `Origin` checking (`4403`). Do not enable unless intentionally exposing the app |
| `NO_COLOR` | — | Disables ANSI colors in `setup.sh` output |

Provider-specific API key variables (`CKA_GLM_API_KEY`, `CKA_DEEPSEEK_API_KEY`, `CKA_OPENCODE_API_KEY`, `CKA_ANTHROPIC_API_KEY`, `CKA_OPENAI_API_KEY`, plus their non-prefixed equivalents) are documented in [ai-providers.md](ai-providers.md).

## Where Files Live

| Path | Contents |
| :--- | :--- |
| `data/cka_arena.db` | Local SQLite database: question bank, sessions, mastery, study progress (git-ignored) |
| `backups/cka_arena_backup.db` | Clean portable snapshot restored/synced automatically by `./setup.sh` (110 unique published scenarios: 67 seeds + 43 bundled labs, zero personal state, no API keys) |
| `llm_config.json` | Optional LLM provider configuration and API key (git-ignored) |
| `~/.cka-arena/kubeconfig` | Dedicated lab kubeconfig with contexts `cka`, `cka-ops`, and `cka-edge` |
| `~/.cka-arena/id_ed25519` | Dedicated SSH key for Multipass nodes |
| `~/.cka-arena/nodes.json` | Logical node -> container mapping (`kind` provider) |
| `~/.cka-arena/provider` | Persisted provider choice (`multipass` or `kind`) |
| `~/.cka-arena/bridge_prefix` | Persisted bridged subnet prefix (Multipass provider) |
| `~/.cka-arena/assets/` | Helm chart and Kustomize overlay staged for scenarios |
| `~/.cka-arena/scratch/<tab>/` | Isolated working directory for each local browser terminal tab |
| `~/.cka-arena/setup.log` | Provisioning log written by `setup.sh` |
| `~/.ssh/config` | Managed block between `# >>> CKA-ARENA MANAGED START >>>` and `# <<< CKA-ARENA MANAGED END <<<` (Multipass only) |

## Stopping, Restarting, and Removing

### Stop or Start the Lab

Use the **cluster power menu** in the bottom-left navigation rail to stop or start the lab nodes (`multipass stop/start` or `docker stop/start`).

### Uninstall Everything

```bash
# Multipass lab
multipass delete controlplane node01 node02 --purge

# kind lab
kind delete cluster --name cka

# Local state, SSH key, kubeconfig, logs, scratch dirs, and database
rm -rf ~/.cka-arena data
```

If you used the Multipass provider, remove the managed block between `# >>> CKA-ARENA MANAGED START >>>` and `# <<< CKA-ARENA MANAGED END <<<` from `~/.ssh/config`.

## Troubleshooting

- **Multipass daemon down (`daemon_down` state):** CKA Arena never runs `sudo` on your host at runtime. Restart the daemon manually:
  - macOS: `sudo launchctl kickstart -k system/com.canonical.multipass`
  - Linux: `snap restart multipass`
- **IP changed after VM reboot (DHCP):** Boot step 3 regenerates `~/.ssh/config` automatically, and step 4 runs post-DHCP self-heal to rewrite `~/.cka-arena/kubeconfig` from `/etc/kubernetes/admin.conf`.
- **WSL2 image pull failure:** Override the `kind` node image with a reachable mirror:
  ```bash
  CKA_KIND_IMAGE=<your-mirror>/kindest/node:v1.37.0 ./setup.sh
  ```
- **Cluster left broken by a Troubleshooting scenario:** Open **Settings** or the cluster menu and run **Clean reset (L2)** / **Restore Baseline**. It restores node files from `/var/backups/cka-arena/baseline/` directly over SSH or `docker exec` even when `kube-apiserver` is down.
- **Port `8765` already in use:** Run with a different port via `CKA_PORT=8766 uv run cka-arena`.
