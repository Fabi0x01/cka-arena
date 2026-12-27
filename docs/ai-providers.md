# AI Providers (Optional)

All 91 pre-built published scenarios and all 40 Curriculum topics work **without configuring an LLM**. An AI provider is only needed if you want to generate new scenarios, repair drafts, or polish prompts in **Studio (`⌘5`)**.

## Option 1: Configure in the UI (Recommended)

1. Open **Settings (`⌘6`) -> AI provider**.
2. Pick a provider preset from the dropdown.
3. Select a **primary model** (used by the Builder stage) and a **fast/flash model** (used by the Normalizer and Reviewer stages).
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
  "model_flash": "deepseek-flash",
  "timeout_s": 300
}
```

Override the config file path with `CKA_LLM_CONFIG=/path/to/llm_config.json`.

## Option 3: Configure via Environment Variables

You can configure a provider without a file using environment variables:

- **Generic overrides:** `CKA_LLM_PROVIDER`, `CKA_LLM_API_KEY`, `CKA_LLM_BASE_URL`, `CKA_LLM_MODEL`, `CKA_LLM_MODEL_FLASH`, `CKA_LLM_THINKING`, `CKA_LLM_REASONING_EFFORT`.
- **Provider-specific key fallbacks** (checked in order):
  - `glm_coding`: `CKA_GLM_API_KEY`, `GLM_API_KEY`, `ZAI_API_KEY`
  - `deepseek`: `CKA_DEEPSEEK_API_KEY`, `DEEPSEEK_API_KEY`
  - `opencode_go`: `CKA_OPENCODE_API_KEY`, `OPENCODE_API_KEY`
  - `anthropic`: `CKA_ANTHROPIC_API_KEY`, `ANTHROPIC_API_KEY`
  - `openai_compatible`: `CKA_OPENAI_API_KEY`, `OPENAI_API_KEY`

## Supported Provider Catalog

The authoritative catalog lives in `app/llm_client.py` (`CATALOG`). Because model lineups evolve, always pick exact model IDs from the dropdown in **Settings**.

| Provider ID | Protocol | Default Base URL | Auth | Thinking Mode | Default Model Pair (Primary / Flash) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `glm_coding` | OpenAI-compat | `https://api.z.ai/api/coding/paas/v4` | API key | `glm-effort` | `glm-5.3` / `glm-5.3-flash` |
| `deepseek` | OpenAI-compat | `https://api.deepseek.com` | API key | `toggle` | `deepseek-v4-pro` / `deepseek-flash` |
| `opencode_go` | OpenAI-compat | `https://opencode.ai/zen/go/v1` | API key | `toggle` | `deepseek-v4-pro` / `glm-5.3-flash` |
| `anthropic` | Anthropic | `https://api.anthropic.com` | API key | `none` | `claude-opus-5-5` / `claude-haiku-5-5` |
| `openai_compatible` | OpenAI-compat | `https://api.openai.com/v1` | API key | `toggle` | `gpt-6.2-sol` / `gpt-6-luna` |
| `ollama` | OpenAI-compat | `http://127.0.0.1:11434/v1` | None | `none` | `qwen2.5-coder:14b` / `qwen2.5-coder:7b` |

Notes on provider transport:

- CKA Arena calls all providers directly over `httpx` (no vendor SDK dependencies).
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

- **Sent:** Your generation request (domains, subtopics, difficulty, optional focus hint), the relevant curriculum archetype brief, and lightweight lab topology metadata (node names, internal IPs, Kubernetes version, CPU architecture, CNI, installed addons).
- **Never sent:** Your terminal command history (`command_audit`), local database sessions/progress, `~/.kube/config`, SSH keys, or unrelated host files.
- When Studio is unused, CKA Arena makes zero outbound LLM requests.
