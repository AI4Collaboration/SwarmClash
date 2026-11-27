# Running SwarmClash

Launch from the repository root. `--paper-input` loads the [published provisions](paper_inputs.py) for the named case. Without OpenAI-compatible credentials, the default uses native Codex Sol 6.2 ultrafast, 6 seats per office, 12 shifts and 48 operation credits per seat.

## Batch scheduling, maximal parallelization, and auto-resume (`batch.py`)

Use `envs/business/batch.py` to schedule multiple cases, models, team sizes, or heterogeneous matchups in parallel. By default it uses `effort=medium` (automatically stripped for non-reasoning models), **automatic maximum concurrency** (all queued jobs up to 64 in parallel × all `2*n` seats per shift in parallel, with coordinated HTTP 429 cooldown), per-seat atomic checkpoints (`pending-*.json`), three-layer automatic retries (HTTP + shift + job), automatic resume of partial runs, automatic skipping of already-verified runs, and automatic `batch_state.json` + `summary.csv` export.

```sh
# Simplest full-matrix launch: all 9 paper cases at automatic maximum concurrency
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-glm \
  --cases all \
  --models z-ai/glm-5.3-flash \
  --api-key-file /path/to/openrouter.key \
  --base-url https://openrouter.ai/api/v1

# Heterogeneous team A vs team B matchups (both directions) and team-size ablation
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-clash \
  --cases outbound service inbound sales \
  --matchups openai/gpt-4.1::anthropic/claude-sonnet-4 \
  --bidirectional --team-sizes 1 6 \
  --base-url https://openrouter.ai/api/v1

# Preview a plan without calling any API, or regenerate summary.csv from existing folders
python3 envs/business/batch.py --out-dir envs/business/raw/exp-glm --cases all --models z-ai/glm-5.3-flash --dry-run
python3 envs/business/batch.py --out-dir envs/business/raw/exp-glm --summarize-only
```

Notes for large-scale runs:
- Re-running the exact same `batch.py` (or `run.py`) command automatically skips completed verified runs and resumes incomplete runs from the last saved `pending-{shift}-{actor}.json` or `shift-{shift}.json` checkpoint.
- `--effort` defaults to `medium` for all backends; non-reasoning models that reject `reasoning_effort` with HTTP 400 automatically downgrade and cache that capability.
- `--parallel-runs 0`, `--workers 0`, and `--max-concurrency 0` (all default) automatically maximize concurrency; pass explicit numbers only if you want to throttle a strict rate-limited endpoint.
- `--shared-team-inbox` runs the intra-team shared-inbox causal ablation (all teammates see their own office's private receipts while cross-company isolation remains enforced).
- `--timeout` enforces a hard wall-clock deadline per HTTP request (including keepalive responses).
- Use `--manifest plan.json` for custom job lists, and `--max-cost-usd` for an automatic stop-and-checkpoint budget cap.

## OpenAI-compatible API (single run via `run.py`)

Set `OPENAI_API_KEY` (or pass `--api-key-file PATH`) and optionally `OPENAI_BASE_URL` for OpenRouter, DeepSeek, Gemini, vLLM, Ollama, or other OpenAI-compatible Chat Completions endpoints, then pass `--model` (or `OPENAI_MODEL`). Zero third-party Python packages are required, and API keys are never written to `meta.json` or shift logs.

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
- `--api-key` / `--api-key-file PATH` / `--api-key-env NAME`: supply the API key via file, environment variable (`OPENAI_API_KEY` / `OPENAI_API_KEY_FILE`), or CLI flag.
- `--base-url URL`: endpoint base URL (falls back to `OPENAI_BASE_URL`, default `https://api.openai.com/v1`).
- `--model MODEL`, `--seat-models M1 ...`, or `--team-a-models ... --team-b-models ...`: choose a single model, per-seat symmetric roster, or per-team roster.
- `--response-format auto|json_schema|json_object|none`: `auto` uses strict `json_schema` and downgrades to `json_object` / plain JSON if an endpoint rejects it with HTTP 400.
- `--effort none|minimal|low|medium|high|xhigh` (default `medium`), `--temperature`, `--max-tokens`, `--service-tier`, `--max-retries`, `--shift-retries`, `--workers` (default `0` = auto `2*n`), `--extra-header KEY=VALUE`.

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
