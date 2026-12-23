# Models and providers

Agent Foundry has two parts, and only one of them calls a model.

- **Skills** are text that your harness loads. They run on whatever model the
  harness uses, need no API key here, and contain nothing specific to Claude.
- **The runtime** (`run`, `execute`, `loop`, `eval`, the daemon and the MCP
  server's execute tools) calls a model itself through LiteLLM. It needs a model
  name and a credential. `plan` needs neither unless `rerank_enabled` is on.

The three bundled agents use `model: inherit`, so they run on your session's
model with every provider.

## Which model the runtime uses

1. `--model`, or `model` in a request.
2. `default_llm` in `~/.config/agent-foundry/config.toml`, when you changed it.
3. The model Claude Code is set to use, from its environment variables:
   `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_*_MODEL`, `ANTHROPIC_BASE_URL`,
   `CLAUDE_CODE_USE_BEDROCK` and `CLAUDE_CODE_USE_VERTEX`.
4. The built-in Claude default.

Only environment variables are read. Values kept inside Claude Code's own
settings file reach the MCP server and daemon that Claude Code starts, but not
a separate terminal. Set them there too, or pass `--model`.

## Set up your provider

Write models as `provider/model`. `agent-foundry-runtime doctor` shows the
chosen model and which variable is missing.

| You use | Model | Set |
| --- | --- | --- |
| Claude API | `claude-sonnet-5-5` | `ANTHROPIC_API_KEY` |
| Claude subscription only | none | Skills work. The runtime needs an API key from any provider |
| DeepSeek | `deepseek/deepseek-flash` | `DEEPSEEK_API_KEY` |
| Claude Code pointed at another service | chosen for you, or `anthropic/<model>` | `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL` |
| OpenRouter | `openrouter/<vendor>/<model>` | `OPENROUTER_API_KEY` |
| OpenAI | `openai/<model>` | `OPENAI_API_KEY` |
| Gemini | `gemini/<model>` | `GEMINI_API_KEY` |
| Amazon Bedrock | `bedrock/<model id>` | your AWS credentials |
| Google Vertex AI | `vertex_ai/<model>` | your Google Cloud credentials |
| Ollama | `ollama_chat/<model>` | nothing, or `OLLAMA_API_BASE` |
| LM Studio | `lm_studio/<model>` | `LM_STUDIO_API_BASE` |
| Any OpenAI-compatible server | `openai/<model>` | `OPENAI_API_BASE`, and `OPENAI_API_KEY` (any text if the server needs none) |

`tests/test_providers.py` checks the address, model name and credential sent for
the Claude, gateway, DeepSeek, OpenRouter, OpenAI-compatible, LM Studio and
Ollama rows against a local fake server. The Gemini, Bedrock and Vertex rows
rely on LiteLLM and are not tested here.

## Cost

Prices come from LiteLLM's list, not from your bill. They ignore discounts and
off-peak rates. When no price is known the cost is `unknown`, never zero, and an
`eval` with a spending cap stops. Give the price yourself in USD per million
input and output tokens:

```bash
agent-foundry-runtime eval --tasks evals/behaviour/tasks.json --skills-dir skills \
  --model openai/my-model --price 0.30 1.20 --max-cost-usd 5
```

A service can accept a Claude name and answer with another model. Cost then uses
the name in the reply when it has a price, and otherwise the requested one.

## Evidence is per model

A skill that helps one model may do nothing for another. Each `eval` result
stores the requested model, the name the provider reported and the host of a
custom endpoint. Do not quote a result for a model it was not measured on.
