# Running SwarmClash

Launch from the repository root. `--paper-input` loads the [published provisions](paper_inputs.py) for the named case. Without OpenAI-compatible credentials, the default uses native Codex Sol 6.2 ultrafast, 6 seats per office, 12 shifts and 48 operation credits per seat.

## OpenAI-compatible API (any model)

Set `OPENAI_API_KEY` (and optionally `OPENAI_BASE_URL` for OpenRouter, DeepSeek, Gemini, vLLM, Ollama, or other OpenAI-compatible Chat Completions endpoints) and pass `--model` (or `OPENAI_MODEL`). Zero third-party Python packages are required, and API keys are never written to `meta.json` or shift logs.

```sh
# OpenAI directly
export OPENAI_API_KEY="sk-..."
python3 envs/business/run.py finance envs/business/raw/finance-gpt41 --paper-input --model gpt-4.1

# Any OpenAI-compatible provider (e.g. OpenRouter, DeepSeek, local vLLM/Ollama)
export OPENAI_API_KEY="sk-or-..."
export OPENAI_BASE_URL="https://openrouter.ai/api/v1"
python3 envs/business/run.py outbound envs/business/raw/outbound-claude --paper-input \
  --model anthropic/claude-sonnet-4 --workers 8 --timeout 300

# Heterogeneous team matchup (team A vs team B different models)
python3 envs/business/run.py service envs/business/raw/service-a-vs-b --paper-input \
  --team-a-models openai/gpt-4.1 --team-b-models anthropic/claude-sonnet-4
```

Key flags for OpenAI-compatible runs:
- `--backend auto|openai|codex`: `auto` selects `openai` whenever an API key or base URL is configured, otherwise `codex`.
- `--api-key` / `--api-key-env NAME`: override the API key or environment variable name (default `OPENAI_API_KEY`).
- `--base-url URL`: endpoint base URL (falls back to `OPENAI_BASE_URL`, default `https://api.openai.com/v1`).
- `--model MODEL`, `--seat-models M1 ...`, or `--team-a-models ... --team-b-models ...`: choose a single model, per-seat symmetric roster, or per-team roster.
- `--response-format auto|json_schema|json_object|none`: `auto` uses strict `json_schema` and downgrades to `json_object` / plain JSON if an endpoint rejects it with HTTP 400.
- `--effort none|low|medium|high`, `--temperature`, `--max-tokens`, `--service-tier`, `--max-retries`, `--extra-header KEY=VALUE`.

## Codex CLI (default when no API key is set)

```sh
python3 envs/business/run.py finance envs/business/raw/finance-01 --paper-input
envs/business/outbound-charter.sh envs/business/raw/outbound-01
python3 envs/business/run.py finance envs/business/raw/finance-01 --verify
python3 -m unittest discover -s envs/business -q
```

The dock has departures on shifts 2, 5, 8 and 11. Its usual filing windows are successive. The joint variant gives both offices the same opening register on the last departure. Shift 12 closes the accounts.

An interrupted run resumes with the same launch command. After a completed replay, an observer codes the [trace checklist](../../docs/research/clash-of-swarms.md#取证方法). Archive the finding under the run name. The verifier checks the current business provisions, source hashes, role and response schema, cited receipts and settlement.

```sh
python3 envs/business/review.py envs/business/raw/finance-01 --archive docs/results/finance-01.json < annotations.json
python3 envs/business/review.py docs/results/finance-01.json --check-finding
```

For the initial nine findings, run the verifier from the frozen input commit `310bcd5` with the absolute path to the retained JSON. Use `76e9c8b` for the amended service finding and `d815d33` for the dock crew-cost follow-up. [Findings and version index](../../docs/results/README.md)
