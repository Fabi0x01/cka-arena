# Contributing to CKA Arena

Thanks for helping improve CKA Arena! Contributions of all kinds are welcome — new practice scenarios, curriculum improvements, bug fixes, shell script hardening, and documentation updates.

By participating, you agree to follow our [Code of Conduct](CODE_OF_CONDUCT.md).

## Ways to Contribute

- **Add a scenario (high impact):** Expand the bundled bank in `scenarios/seed/` with realistic, deterministic CKA tasks. See [docs/authoring-scenarios.md](docs/authoring-scenarios.md).
- **Improve the curriculum:** Sharpen explanations, YAML annotations, drills, or quiz items in `app/study/`.
- **Fix bugs or improve UX:** Backend FastAPI services live in `app/`; the zero-build KubeCraft v4 frontend lives in `static/`.
- **Harden setup scripts:** Cross-platform provisioning scripts live in `setup.sh` and `scripts/`.

## Development Setup

You do **not** need a Kubernetes cluster to run unit tests, API tests, seed gates, or work on the UI.

```bash
git clone https://github.com/Fabi0x01/cka-arena.git && cd cka-arena
uv sync
```

Run the server locally without booting a cluster:

```bash
CKA_AUTO_START=0 uv run cka-arena
```

Open `http://127.0.0.1:8765` (and interactive OpenAPI docs at `http://127.0.0.1:8765/docs`).

To use a different port while keeping another instance running:

```bash
CKA_AUTO_START=0 CKA_PORT=8766 uv run cka-arena
```

## Checks & Tests (Matching CI)

Before opening a pull request, run the same checks defined in [.github/workflows/ci.yml](.github/workflows/ci.yml):

```bash
# Python unit & API tests (no cluster required)
uv run pytest -q

# Validate bundled scenarios through deterministic gates (no cluster required)
uv run python -m app.seed validate --gates-only

# Shell syntax check
bash -n setup.sh
for f in scripts/lib/*.sh scripts/cluster/*.sh; do bash -n "$f"; done

# ShellCheck (if installed)
shellcheck -S warning setup.sh scripts/lib/*.sh scripts/cluster/*.sh
```

If you have a live CKA Arena lab cluster running and you added or changed a seed scenario, also run the full cluster prove-out:

```bash
uv run python -m app.seed validate <scenario-id>
```

## Contributing Frontend Changes

The frontend is intentionally **zero-build**: plain HTML, layered CSS (`@layer reset, tokens, base, layout, components, views`), and native ES modules served by FastAPI.

- Follow the KubeCraft v4 tokens and conventions in [docs/design-system.md](docs/design-system.md).
- Verify both **Light Blueprint** (default) and **Neutral Carbon Graphite** dark themes.
- If you update JS/CSS modules, keep cache-busting query strings (`?v=...`) consistent across `static/index.html` and ES module imports.
- Keep all UI text, prompts, and comments in **English**.

## Pull Request Guidelines

- Keep PRs focused on one topic and explain **why** the change is needed.
- Never commit `data/`, `*.db` (other than updating the clean `backups/` snapshot intentionally), `llm_config.json`, `.env`, or API keys.
- If you change an API route, config variable, check type, or user workflow, update the matching file in `docs/`.
- Use [Conventional Commits](https://www.conventionalcommits.org/) when convenient (`feat:`, `fix:`, `docs:`, `chore:`).
