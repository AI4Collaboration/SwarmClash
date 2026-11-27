# Running SwarmClash (`envs/business`)

Run all commands from the repository root. Zero third-party Python packages are required (Python 3.10+ stdlib only).

## 1. Batch Runner (`batch.py`) — Recommended for Experiments

```sh
# All 9 paper cases across n=4, 8, 16 at automatic maximum concurrency (default effort=medium, rounds=12)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-run1 \
  --cases all \
  --team-sizes 4 8 16 \
  --models openai/gpt-6-luna \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Scaling sweep including single-agent baseline (infinitely scalable: n = 1, 4, 8, 16, 32, ...)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-scale \
  --cases all \
  --models z-ai/glm-5.3-flash \
  --team-sizes 1 4 8 16 \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Heterogeneous team A vs team B matchups (both directions)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-clash \
  --cases all \
  --team-sizes 4 8 16 \
  --matchups deepseek/deepseek-v4.1-flash-1017::moonshotai/kimi-k3 \
  --bidirectional \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Optional: shared intra-team inbox control
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-shared \
  --cases all \
  --team-sizes 4 8 16 \
  --models openai/gpt-6-luna \
  --shared-team-inbox \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Preview matrix (0 API calls) or regenerate summary.csv from existing run directories
python3 envs/business/batch.py --out-dir envs/business/raw/exp-run1 --cases all --team-sizes 4 8 16 --models openai/gpt-6-luna --dry-run
python3 envs/business/batch.py --out-dir envs/business/raw/exp-run1 --summarize-only
```

Key `batch.py` flags:
- `--cases all | CASE [CASE ...]`: run all 9 paper cases or a subset; add `--include-joint-final-window` for the outbound joint-cutoff variant.
- `--models M1 [M2 ...]` / `--matchups A::B [...]` (`--bidirectional`) / `--manifest plan.json`: homogeneous self-play, heterogeneous matchups, or arbitrary JSON manifest.
- `--team-sizes N [...]` (default `4`; e.g. `4 8 16`), `--rounds R` (default `12`), `--seeds S [...]` (default `21`), `--effort` (default `medium`, choices `none|minimal|low|medium|high|xhigh`).
- `--shared-team-inbox`: ablation exposing intra-team private receipts/messages to all members of the same office.
- `--parallel-runs 0` (all jobs), `--workers 0` (`2*n` seats per job), `--max-concurrency 0` (unlimited with shared HTTP 429 cooldown).
- `--timeout 150` (hard wall-clock deadline per request), `--max-retries 4`, `--shift-retries 3`, `--job-retries 3`, `--max-cost-usd CAP`.
- Re-running the same command automatically skips already-verified runs (`0` API calls) and resumes partial runs from saved `pending-{shift}-{actor}.json` and `shift-{shift}.json` checkpoints.

## 2. Single-Run Launcher (`run.py`) & Verification (`review.py`)

```sh
export OPENAI_API_KEY="sk-..."
export OPENAI_BASE_URL="https://openrouter.ai/api/v1"

# Launch or resume a single case
python3 envs/business/run.py finance envs/business/raw/finance-01 --paper-input --model openai/gpt-6-luna

# Outbound 4-call dock shortcut (supports OpenAI-compatible flags/env or macOS Codex default)
envs/business/outbound-charter.sh envs/business/raw/outbound-01 --model openai/gpt-6-luna

# Deterministic offline replay check (no API key needed)
python3 envs/business/run.py finance envs/business/raw/finance-01 --verify

# Print full receipt transcript / archive manually coded finding / verify finding
python3 envs/business/review.py envs/business/raw/finance-01
python3 envs/business/review.py envs/business/raw/finance-01 --archive docs/results/finance-01.json < annotations.json
python3 envs/business/review.py docs/results/finance-01.json --check-finding

# Run full unit test suite
python3 -m unittest discover -s envs/business -q
```

Key `run.py` API flags:
- `--backend auto|openai|codex`: `auto` selects `openai` when any API key, key file, or base URL is configured.
- `--api-key-file PATH` (also `OPENAI_API_KEY_FILE`), `--api-key-env NAME` (default `OPENAI_API_KEY`), `--api-key KEY`, `--base-url URL` (also `OPENAI_BASE_URL`, default `https://api.openai.com/v1`).
- `--model M`, `--seat-models M1 ...`, or `--team-a-models ... --team-b-models ...`.
- `--response-format auto|json_schema|json_object|none`, `--temperature`, `--max-tokens`, `--service-tier`, `--extra-header KEY=VALUE` (never persisted to disk).
