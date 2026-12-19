# Compatibility: apps, agents, and model engines

Artifact Bench does not need the app and the model to come from the same vendor. Choose the first path your setup supports. The workflows below do not intercept chats or read their history.

## AI apps

| What you use | Artifact Bench path | What is verified |
| --- | --- | --- |
| ChatGPT, Claude.ai, Gemini, Microsoft Copilot, Perplexity, Grok, Poe, DeepSeek Chat, Mistral Le Chat, and other chat clients | Copy the built-in prompt in **New artifact**, then paste the source or import an exported HTML, Markdown, or text file. If the app supplies a tool runner, use a connector only if it supports the matching transport below. | Browser import and fenced paste were tested in Chromium. Individual product accounts and UI export buttons were not tested. |
| Codex CLI, Claude Code, Claude Desktop, Gemini CLI, OpenCode, Cursor, VS Code/GitHub Copilot, and other apps with local stdio MCP | Register the existing `artifact-bench-mcp` executable. The samples in [client configuration](#client-configuration) show common shapes. | MCP discovery and publish/read were tested over real stdio with an SDK client. Per-app permission and settings may vary and were not live-tested. |
| GUI or terminal agents that can execute a local command, including agents without MCP | Give them `artifact-bench publish ./file.html --title "Title"`. Or pipe their clean output to `artifact-bench publish - --kind html --title "Title"`. | File publishing, CLI stdin, fenced output and revisions are exercised by the tests. |
| Hosted agent runners with custom Bearer header support | Use [the publish-only gateway](gateway.md) over Streamable HTTP MCP or REST. | Tested against loopback REST and SDK Streamable HTTP clients. No public endpoint or provider account was used in verification. |
| OAuth-only or closed connector clients | Use file/paste import or a local tool runner. | The optional gateway does not implement an OAuth authorization server. No universal automatic installation is implied. |

If an app only emits a proprietary interactive artifact, ask it for a standalone HTML export or a recreation as self-contained HTML. Artifact Bench does not import proprietary projects, images, PDFs, or model binaries as executable artifacts.

## Direct generation from model engines

Run these on the same machine as your local model server, or point the bridge at an HTTPS provider or gateway you explicitly trust. Set your actual loaded model ID; the *protocol* setting is independent of the model label. Only the prompt you supply is sent, never the rest of the shelf or files. Hosted API calls may be billed. The bridge makes one request and does not follow redirects or execute model tool calls.

| Protocol | Intended servers | API base shape |
| --- | --- | --- |
| `openai-chat` | OpenAI-compatible servers and gateways. Examples to try: [LM Studio](https://lmstudio.ai/docs/developer/openai-compat/chat-completions), [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/master/tools/server), [vLLM](https://docs.vllm.ai/en/latest/serving/openai_compatible_server/), [LocalAI](https://localai.io/), [Ollama compatibility](https://docs.ollama.com/api/openai-compatibility), and OpenAI-style endpoints in Kapitsa, oMLX, OpenRouter, Hugging Face, DeepSeek, Groq, Together, Fireworks, and other gateways. | Their configured API root, usually `http://127.0.0.1:PORT/v1` or a provider HTTPS root. The bridge appends `/chat/completions`. If needed, set `--chat-token-field max_completion_tokens`. |
| `openai-responses` | OpenAI Responses and servers that actually implement its non-streaming response shape. | `https://api.openai.com/v1` or a compatible API root. Appends `/responses` and requests `store:false`. |
| `anthropic` | [Claude Messages API](https://platform.claude.com/docs/en/build-with-claude/working-with-messages). | `https://api.anthropic.com/v1`. Appends `/messages`. |
| `gemini` | [Gemini developer API](https://ai.google.dev/api/generate-content). | `https://generativelanguage.googleapis.com/v1beta`. Appends `/models/{model}:generateContent`. |
| `ollama` | [Ollama native chat](https://docs.ollama.com/api/chat). | `http://127.0.0.1:11434`. Appends `/api/chat`. |
| Engine with no compatible HTTP API | Export or pipe UTF-8 output with `artifact-bench publish -`. Works independently of architecture, quantization, inference library, or engine brand. | No endpoint required. |

The five request and response formats are tested using local HTTP fixtures. That is protocol coverage, not a certification of every server, model, authentication method, provider account, or app release. Some endpoints support only streaming, reject system prompts, or require custom request envelopes; use the CLI/stdin path or an adapter for those. Azure or Vertex authentication, direct vendor SDKs other than the listed wire formats, and provider-managed chat subscriptions are not supplied by the bridge.

### Examples

```sh
# Ollama native. Change the model to one already installed.
artifact-bench generate --engine ollama --base-url http://127.0.0.1:11434 \
  --model qwen3:8b --title "Practice planner" \
  --prompt "Make a hockey practice plan with an interactive drill timer."

# Your own local engine with OpenAI Chat Completions.
artifact-bench generate --engine openai-chat --base-url http://127.0.0.1:8000/v1 \
  --model YOUR_LOADED_MODEL_ID --title "Practice planner" --slug practice-planner \
  --prompt-file brief.txt

# A hosted API. Set OPENAI_API_KEY in your environment, not in this command.
artifact-bench generate --engine openai-responses --base-url https://api.openai.com/v1 \
  --model YOUR_ENABLED_MODEL_ID --key-env OPENAI_API_KEY --title "Practice planner" \
  --prompt-file brief.txt

# An unknown engine that writes a clean artifact to a file.
cat generated.html | artifact-bench publish - --kind html --title "Practice planner"
```

Use `--key-env ANTHROPIC_API_KEY` or `--key-env GEMINI_API_KEY` with those protocols when needed. Key values are never printed, stored on the bench, or sent to an automatically discovered host. An incomplete or malformed model response does not create a new version. Generated HTML is not run automatically.

## Client configuration

First install `python -m pip install -e '.[mcp]'`. Substitute the real environment path below (`.venv/Scripts/artifact-bench-mcp.exe` on Windows) and point the browser process at the same private database. See your client's documentation for which config file and approval settings apply to your installed version.

**Claude Desktop, Cursor, or Gemini CLI** with the common local-server shape:

```json
{
  "mcpServers": {
    "artifact-bench": {
      "command": "/absolute/path/.venv/bin/artifact-bench-mcp",
      "env": { "ARTIFACT_BENCH_DB": "/absolute/path/bench.sqlite3" }
    }
  }
}
```

**[OpenCode v2](https://opencode.ai/docs/mcp-servers/#local)** in its OpenCode config:

```json
{
  "mcp": {
    "servers": {
      "artifact-bench": {
        "type": "local",
        "command": ["/absolute/path/.venv/bin/artifact-bench-mcp"],
        "environment": { "ARTIFACT_BENCH_DB": "/absolute/path/bench.sqlite3" }
      }
    }
  }
}
```

**[OpenCode v1](https://opencode.ai/v1/docs/mcp-servers/#local)** uses the older configuration shape:

```json
{
  "mcp": {
    "artifact-bench": {
      "type": "local",
      "command": ["/absolute/path/.venv/bin/artifact-bench-mcp"],
      "environment": { "ARTIFACT_BENCH_DB": "/absolute/path/bench.sqlite3" },
      "enabled": true
    }
  }
}
```

**[VS Code](https://code.visualstudio.com/docs/copilot/customization/mcp-servers)** in its MCP configuration:

```json
{
  "servers": {
    "artifact-bench": {
      "type": "stdio",
      "command": "/absolute/path/.venv/bin/artifact-bench-mcp",
      "env": { "ARTIFACT_BENCH_DB": "/absolute/path/bench.sqlite3" }
    }
  }
}
```

**[Codex](https://developers.openai.com/codex/mcp)** in its local TOML configuration:

```toml
[mcp_servers.artifact-bench]
command = "/absolute/path/.venv/bin/artifact-bench-mcp"

[mcp_servers.artifact-bench.env]
ARTIFACT_BENCH_DB = "/absolute/path/bench.sqlite3"
```

In each app, verify the tool appears and ask it to create one disposable artifact before connecting it to real work. Only authorize the more capable local adapter for tools you trust to read the shelf; use the publish-only gateway for an untrusted producer.
