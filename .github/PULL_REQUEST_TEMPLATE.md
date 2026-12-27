## Summary

<!-- Explain what this PR changes and why. -->

## Related Issue

<!-- Fixes #123 -->

## Type of Change

- [ ] Bug fix
- [ ] New feature
- [ ] New or updated seed scenario (`scenarios/seed/`)
- [ ] Curriculum / lesson content (`app/study/`)
- [ ] Documentation
- [ ] Setup / shell script (`setup.sh` or `scripts/`)

## Verification

- [ ] `uv run pytest -q` passes
- [ ] `uv run python -m app.seed validate --gates-only` passes (if scenarios changed)
- [ ] `uv run python -m app.seed validate <id>` passes against a live lab (if adding/editing a scenario and lab is available)
- [ ] `bash -n` and `shellcheck -S warning` pass (if shell scripts changed)
- [ ] Verified both Light Blueprint and Dark Carbon themes (if UI changed)
- [ ] Updated matching files in `docs/` (if behavior, API, config, or check types changed)
- [ ] Confirmed no secrets, `llm_config.json`, or personal `data/*.db` files are included
