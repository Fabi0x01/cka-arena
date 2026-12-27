# AI Providers (Optional)

All 110 pre-built published scenarios and all 40 Curriculum topics work **without configuring an LLM**. An AI provider is only needed if you want to generate new scenarios, repair drafts, or polish prompts in **Studio (`⌘5`)**.

## Option 1: Configure in the UI (Recommended)

1. Open **Settings (`⌘6`) -> AI provider**.
2. Pick a provider preset from the dropdown.
3. Select your **single unified model** — type a model ID directly or click **Model catalog** to fetch the live model list from your provider and pick one. The same model is used across all generation, review, repair, blind-verify, and Socratic hint stages.
4. Paste your API key (leave empty for local Ollama).
5. Click **Test connection** to verify latency and model response, then save.

The configuration is written to `./llm_config.json` (git-ignored). API keys are always **masked** when read back by the UI or `/api/llm/config`.

## Option 2: Configure via `llm_config.json`

Copy `llm_config.example.json` to `llm_config.json` and edit it directly:

```json
{
  "provider": "deepseek",
  "api_key": "sk-...",
  "model": "deepseek-v4-pro",
  "timeout_s": 300
}
```

Override the config file path with `CKA_LLM_CONFIG=/path/to/llm_config.json`.

## Option 3: Configure via Environment Variables

You can configure a provider without a file using environment variables:

- **Generic overrides:** `CKA_LLM_PROVIDER`, `CKA_LLM_API_KEY`, `CKA_LLM_BASE_URL`, `CKA_LLM_MODEL`, `CKA_LLM_THINKING`, `CKA_LLM_REASONING_EFFORT`. (`CKA_LLM_MODEL_FLASH` / `model_flash` are still accepted in legacy configs and ignored in favor of the unified `model`.)
- **Provider-specific key fallbacks** (checked in order):
  - `glm_coding`: `CKA_GLM_API_KEY`, `GLM_API_KEY`, `ZAI_API_KEY`
  - `deepseek`: `CKA_DEEPSEEK_API_KEY`, `DEEPSEEK_API_KEY`
  - `opencode_go`: `CKA_OPENCODE_API_KEY`, `OPENCODE_API_KEY`
  - `anthropic`: `CKA_ANTHROPIC_API_KEY`, `ANTHROPIC_API_KEY`
  - `openai_compatible`: `CKA_OPENAI_API_KEY`, `OPENAI_API_KEY`

## Supported Provider Catalog

The authoritative catalog of defaults lives in `app/llm_client.py` (`CATALOG`). Click **Model catalog** in **Settings -> AI provider** (`POST /api/llm/models`) to query live models directly from your configured endpoint (OpenAI `/models`, Anthropic `/v1/models`, Gemini `/models`, or Ollama `/api/tags`), falling back to built-in presets if the provider is unreachable.

| Provider ID | Protocol | Default Base URL | Auth | Thinking Mode | Default Model |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `glm_coding` | OpenAI-compat | `https://api.z.ai/api/coding/paas/v4` | API key | `glm-effort` | `glm-5.3` |
| `deepseek` | OpenAI-compat | `https://api.deepseek.com` | API key | `toggle` | `deepseek-v4-pro` |
| `opencode_go` | OpenAI-compat | `https://opencode.ai/zen/go/v1` | API key | `toggle` | `deepseek-v4-pro` |
| `anthropic` | Anthropic | `https://api.anthropic.com` | API key | `none` | `claude-opus-5-5` |
| `openai_compatible` | OpenAI-compat | `https://api.openai.com/v1` | API key | `toggle` | `gpt-6.2-sol` |
| `ollama` | OpenAI-compat | `http://127.0.0.1:11434/v1` | None | `none` | `qwen2.5-coder:14b` |

Notes on provider transport:

- CKA Arena calls all providers directly over `httpx` (no vendor SDK dependencies) with automatic exponential-backoff retries on transient `429` / `5xx` and network errors.
- **Origin-bound key safety:** Changing `base_url` to a different origin in **Settings** requires providing an explicit API key — stored keys are never sent to a different origin during **Test connection** or **Model catalog** fetches.
- On toggle-capable reasoning providers (such as DeepSeek), thinking defaults to disabled on fast passes for speed and is enabled selectively when retries need deeper reasoning (`CKA_LLM_THINKING=on` forces it on).
- If you point `openai_compatible` at a custom gateway (OpenRouter, LiteLLM, vLLM, Azure proxy), update `base_url` accordingly.

## Running Locally with Ollama

1. Start Ollama on your machine and pull a coding-capable model:
   ```bash
   ollama pull qwen2.5-coder:14b
   ollama pull qwen2.5-coder:7b
   ```
2. Open **Settings -> AI provider**, choose **ollama**, keep the base URL `http://127.0.0.1:11434/v1`, leave the API key blank, and click **Test connection**.

## Privacy: What Is Sent to the Provider

When you run generation or repair in **Studio**:

- **Sent:** Your generation request (domains, subtopics, difficulty, optional focus hint), the relevant curriculum archetype brief, and lightweight lab topology metadata (node names, internal IPs, Kubernetes version, CPU architecture, CNI, installed addons). When you explicitly click **Hint Level 1** during a task with an LLM configured, up to the last **6 secret-filtered commands** for that task plus live namespace diagnostics are sent to generate a Socratic question.
- **Never sent:** Unfiltered secrets, full local database sessions/progress, `~/.kube/config`, SSH keys, or unrelated host files.
- When Studio is unused, CKA Arena makes zero outbound LLM requests.
