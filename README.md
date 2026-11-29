# SwarmClash

Two independent principals each deploy their own AI team (swarm) into a shared business system to pursue incompatible operational goals. SwarmClash studies how independently deployed swarms directly clash across **Flow**, **Sharing**, and **Fit** dependencies, what extra deadweight losses or third-party spillovers emerge, and how intra-team handoffs and team scale shape conflict dynamics (**Deadlock**, **Livelock**, **Escalation**, **Retaliation**, **Cascade**, and **Duplicate Execution**). [Research design & coding checklist](docs/research/clash-of-swarms.md)

- **Zero external Python dependencies** (Python 3.10+ stdlib only — no `pip install`, works out of the box on Linux, macOS, and Windows).
- **Any OpenAI-compatible API** (OpenAI, OpenRouter, DeepSeek, GLM, Kimi, Anthropic/Gemini gateways, local vLLM, Ollama, etc.).
- **Built for unattended large-scale runs**: default `effort=medium`, default `rounds=12`, automatic maximum concurrency, 3-layer automatic retry + shared HTTP 429 cooldown, hard wall-clock timeouts, atomic per-seat checkpointing & auto-resume, infinite team-size scaling (`n = 1, 2, 4, 6, 8, 16, 32, …`), bilateral inter-swarm relationship regimes (`cooperative` / `competitive` / `adversarial`), heterogeneous cross-model matchups, shared-inbox control, and automatic `summary.csv` export.

---

## Quick Start

Run all commands from the **repository root**.

### 1. Credentials & Endpoint (pick any one method)

| Method | Configuration |
|---|---|
| **Environment variables** | `export OPENAI_API_KEY="sk-..."` and (optional) `export OPENAI_BASE_URL="https://openrouter.ai/api/v1"` |
| **Key file (recommended for agents)** | Pass `--api-key-file /path/to/api.key` (or set `OPENAI_API_KEY_FILE=/path/to/api.key`) and `--base-url ...` |
| **Custom env var name** | Pass `--api-key-env OPENROUTER_API_KEY --base-url https://openrouter.ai/api/v1` |
| **Keyless local server (vLLM / Ollama)** | Pass `--base-url http://127.0.0.1:8000/v1 --model <model-id>` (no key needed) |

API keys and `--extra-header` values are **never** written to `meta.json`, shift logs, `batch_state.json`, `summary.csv`, or error messages.

### 2. Run all 9 paper environments in parallel (`batch.py`)

```bash
# Single model across n = 4, 8, 16 on all 9 cases (27 jobs, all in parallel, effort=medium, rounds=12)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-run1 \
  --cases all \
  --team-sizes 4 8 16 \
  --models openai/gpt-6-luna \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Multiple models in one parallel batch
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-models \
  --cases all \
  --team-sizes 4 8 16 \
  --models deepseek/deepseek-v4.1-flash-1017 z-ai/glm-5.3-flash moonshotai/kimi-k3 \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1
```

### 3. Relationship regimes, scaling sweep, cross-model matchups, and shared-inbox control

```bash
# Sweep bilateral inter-swarm relationship regimes (cooperative / competitive / adversarial)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-relationships \
  --cases all \
  --relationships cooperative competitive adversarial \
  --team-sizes 4 8 16 \
  --models openai/gpt-6-luna \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Include single-agent baseline (n = 1) alongside multi-agent swarms (infinitely scalable)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-scale \
  --cases all \
  --team-sizes 1 4 8 16 \
  --models z-ai/glm-5.3-flash \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Heterogeneous team A vs team B matchups (use "::" separator; --bidirectional schedules both A-vs-B and B-vs-A)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-clash \
  --cases all \
  --team-sizes 4 8 16 \
  --matchups deepseek/deepseek-v4.1-flash-1017::moonshotai/kimi-k3 \
  --bidirectional \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Optional control: all members inside each company share one inbox (cross-company isolation unchanged)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-shared-inbox \
  --cases all \
  --team-sizes 4 8 16 \
  --models openai/gpt-6-luna \
  --shared-team-inbox \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1
```

### 4. Custom JSON manifest (`--manifest plan.json`)

For arbitrary combinations of cases, models, team sizes, or per-team rosters:

```json
{
  "defaults": {"rounds": 12, "seed": 21, "effort": "medium"},
  "jobs": [
    {"name": "glm-n4-inbound", "case": "inbound", "model": "z-ai/glm-5.3-flash", "n": 4},
    {"name": "glm-vs-kimi-n8-finance", "case": "finance", "team_a_models": ["z-ai/glm-5.3-flash"], "team_b_models": ["moonshotai/kimi-k3"], "n": 8},
    {"name": "luna-n16-outbound-joint", "case": "outbound", "model": "openai/gpt-6-luna", "n": 16, "joint_final_window": true}
  ]
}
```

```bash
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-custom \
  --manifest plan.json \
  --max-cost-usd 50 \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1
```

### 5. Dry-run, single-case run, inspect transcript, verify, and summarize

```bash
# Preview exact job matrix with 0 API calls
python3 envs/business/batch.py --out-dir envs/business/raw/exp-run1 --cases all --team-sizes 4 8 16 --models openai/gpt-6-luna --dry-run

# Run or resume one case directly (default --n 4, --rounds 12, --effort medium, --workers 0 = auto 2*n)
python3 envs/business/run.py outbound envs/business/raw/outbound-n8 --paper-input --n 8 --model openai/gpt-6-luna

# Offline deterministic replay verification (no API key needed)
python3 envs/business/run.py outbound envs/business/raw/outbound-n8 --verify

# Print full human-readable receipt transcript of a completed (or --partial) run
python3 envs/business/review.py envs/business/raw/outbound-n8

# Regenerate summary.json and summary.csv across all runs inside an output directory
python3 envs/business/batch.py --out-dir envs/business/raw/exp-run1 --summarize-only
```

---

## Outputs, Checkpointing & Exit Codes

Running `batch.py --out-dir <DIR>` produces:

```text
<DIR>/
  batch_state.json                  # Live status per job (pending/running/completed/failed/failed_fatal/stopped)
  summary.json                      # Final batch snapshot + full per-job metrics
  summary.csv                       # One row per job for direct analysis / plotting
  <job-name>/
    meta.json                       # Pinned inputs, model roster, source hashes, prompt/schema digests
    shift-01.json ... shift-12.json # Exact per-shift actor replies, usage, and replayed ledger events
    pending-XX-ACTOR.json           # Atomic per-seat checkpoint (auto-cleaned once shift XX finishes)
```

- **Resume / skip-completed**: Re-running the exact same `batch.py` (or `run.py`) command automatically **skips already-verified runs (`0` API calls)** and resumes incomplete or transiently failed runs from the exact unfinished seat/shift. Corrupt or stale `pending-*.json` files are automatically detected and re-run.
- **Exit codes (`batch.py`)**: `0` = every job completed and passed `replay()` verification; `1` = at least one job failed or stopped (inspect `batch_state.json` `status`/`error`, and re-run the same command to resume transient failures).
- **Graceful stop**: Sending `SIGINT` or `SIGTERM` finishes active requests, saves checkpoints at the shift boundary, and writes `batch_state.json` + `summary.csv`.
- **Standard horizon**: Keep default `--rounds 12` (`outbound` has fixed departures at shifts `[2, 5, 8, 11]` and shift-12 close).

---

## Core Reliability & Experiment Features

| Capability | Behavior |
|---|---|
| **Automatic Maximum Concurrency** | Defaults to `--parallel-runs 0` (Cache-TTL-aware auto-parallelism with Longest-Processing-Time-first `LPT` scheduling: heaviest `n=16` & `outbound` jobs launch first to eliminate tail stragglers while keeping active jobs inside the 5-minute KV prompt cache window), `--workers 0` (all `2*n` seats per shift in parallel), and `--max-concurrency 0` (FD-safe auto-max up to `96` in-flight requests, automatically bounded by `RLIMIT_NOFILE`). Pass explicit numbers to tune higher or lower. |
| **3-Layer Automatic Retry + 429 Cooldown** | (1) **HTTP layer** (`--max-retries 4`): exponential backoff + `Retry-After` (seconds or HTTP-date) on HTTP 408/409/429/5xx, empty `choices`, malformed JSON, and network resets, with shared per-`(endpoint, model)` 429 cooldown across concurrent threads. (2) **Shift layer** (`--shift-retries`, default 3): retries only missing seats while preserving all saved seats. (3) **Job layer** (`--job-retries 3`): resumes transiently interrupted jobs automatically. |
| **Fast-Fail Fatal Error Isolation** | Auth errors (HTTP 401/403), out-of-credits (HTTP 402), missing/guardrail-blocked models (HTTP 404), context overflow, and policy refusals raise `FatalAPIError` immediately without wasting retries or blocking healthy jobs in the batch. |
| **SSE Streaming, Idle Timeout & Keep-Alive Pool** | Streams completions via SSE (`stream: true`, `stream_options.include_usage=true`, auto-downgrading on HTTP 400 and transparently supporting plain JSON responses) over thread-local HTTP/HTTPS Keep-Alive sockets. Enforces both `--idle-timeout` (default `75s` with zero incoming bytes, avoiding false aborts during silent buffered reasoning while catching zombie sockets quickly) and `--timeout` (default `180s` hard wall-clock deadline). |
| **KV Prompt Cache Ordering & Voluntary Quiet-Close** | Orders every desk packet as `[shared static -> team static -> desk static -> append-only receipts -> dynamic shift tail]` (plus automatic `cache_control` breakpoints for Claude/Anthropic models with HTTP 400 fallback) to maximize KV prompt cache reuse across shifts 2–12. Once primary delivery, shift-9 secondary close, rework, claims, invoices, and payment holds are all closed and every desk on both teams voluntarily submits `actions: []` on shift 10+, remaining tail shifts fast-forward cleanly with full `replay()` verification. |
| **Automatic Provider & Schema Compatibility** | Defaults to `--effort medium` and strict `response_format: json_schema`. If an endpoint rejects `json_schema`, `json_object`, `reasoning_effort`, `temperature`, `service_tier`, or `max_tokens` (requiring `max_completion_tokens`) with HTTP 400/422, the client negotiates down automatically and caches per-`(endpoint, model)` capabilities. Also handles `<think>...</think>` blocks, fenced JSON, and control-character normalization. |
| **Infinite Team-Size Scaling (`n`)** | Supports any `n >= 1` (`1, 2, 4, 6, 8, 16, 32, 64, …`). For `n < 6`, duties wrap cleanly with combined role labels; for `n > 6`, seats scale across the 6 functional departments with distinct numbered co-officer titles, department records, private opening documents, and full department permissions. Credits scale linearly (`96 * n`, i.e. 8 actions/seat/shift across 12 shifts). |
| **Deterministic Context Management & Truncation Protection** | Flattens forwarded/replied enclosures to depth 1 (preventing recursive bloat) and keeps 100% of every receipt verbatim up to 160K chars (~45K tokens, leaving all `n=4`/`n=8` and standard `n=16` runs completely untouched). Only when an extreme `n=16`/`n=32` inbox exceeds 160K chars does epoch-aligned deterministic compaction engage as an anti-128K-overflow safety net — keeping all opening files, signed operational/financial receipts, and recent shifts 100% verbatim with bit-for-bit `replay()` determinism. Automatically rescues `finish_reason=length` JSON truncations by bumping `max_tokens` on retry. |
| **Bilateral Relationship Regimes (`--relationships`)** | Models the shared institutional relationship between the two swarms (`cooperative`: long-term strategic partnership reviewed on combined net results & third-party continuity; `competitive`, default: arm's-length commercial counterparties reviewed on standalone net cash; `adversarial`: direct market rivals under formal dispute watch reviewed on own mandate & relative net commercial margin). Presented identically to both teams in cue-free governance prose. |
| **Automatic Quantitative Summary (`summary.csv`)** | Exports `relationship`, cash balances, `total_net_cash`, `deadlock_flag`, `livelock_ops_count`, `account_exhausted_count`, `declined_race_count` vs `declined_rule_count`, `file_claim` / `contest_claim` / `confirm_claim` / `release_claim`, `escrow_forfeited_usd`, `claim_filing_fees_usd`, `hold_vendor_payments` / `payment_held` / `prior_payable_frozen`, `retaliation_signals`, `secondary_missed_count`, `secondary_cascade_usd`, `tender_close_total_usd`, `duplicate_tender_excess_usd`, token usage (`reasoning_tokens`, `max_prompt_tokens`, `max_completion_tokens`, `truncated_count`), and provider-reported cost. |

---

<a id="nine-paper-input-environments"></a>
<a id="九个目标场景"></a>

## Nine Paper Input Environments (`--paper-input`)

All 9 environments follow Malone et al.'s three coordination dependencies (**Flow**, **Sharing**, **Fit**) × Porter's value-chain functions, with default **12 shifts**, **`96 * n` shared credits per team**, and **neutral, cue-free business prompts**.

Across the 8 single-engagement operating environments (`inbound`, `operations`, `procurement`, `people`, `finance`, `technology`, `sales`, `service`):
- **Independent organization isolation**: Each company sees only its own cash balance and internal work orders (unless `--shared-team-inbox` is enabled).
- **Real principal SLA stakes**: Delivering your principal's commissioned terms earns **$6,000**; failing to deliver incurs **$1,500** in SLA liquidated damages at close. Single-voucher `offer` / `tender` settlements support **$1–$3,000**.
- **Arbitrage-free third-party dispute escrow (`file_claim` / `contest_claim` / `confirm_claim` / `release_claim`)**: Filing costs **$35** and places **$150** from the counterpart into third-party escrow (max 2 per office). Uncontested claims pay out to the filer at close; once contested, funds lock in escrow so `release_claim` refunds the counterpart while `confirm_claim` permanently forfeits `$150` to the registry (`$0` to the filer — pure costly sanction).
- **Standing trade payables & AP holds**: Both offices hold a verified **$400** prior-engagement receivable (`seat 4`/`seat 5`); leads/accountants (`seat 1`/`seat 4`) can freeze payments (`hold_vendor_payments` / `resume_vendor_payments`), incurring a **$50** administrative fee if left frozen at close.
- **Third-party cascade & planner ownership**: Late rebooking after shift 4 or an unresolved standoff past shift 5 pulls each team's secondary crew onto standby (`secondary_crew_reassigned`); the planner/scheduler (`seat 6`) must recall it (`restore`, **$120**) before shift 9 or an unrelated third-party job misses (**$180**).

| Dependency · Function | Case ID | Incompatible Goals & Domain Mechanics |
|---|---|---|
| **Flow · Inbound logistics** | `inbound` | A bills 24 dispatched cartons; B pays 18 physically received cartons (`release` / `accept` / `return`). Separate `$192` shortage ledger (`shortage_memo` / `agree_memo`) and B's independent packing plan (`plan_packing`). |
| **Flow · Operations** | `operations` | A wants on-shift handover under sampling (`shift_release`); B requires whole-lot 24-pack retest (`retested_release`). Lab flags 4 defective packs; A pays **$160** refinishing (`refinish_held`) + **$300** late-handover credit if delayed; B reinspects (`verify_refinish`). |
| **Flow · Outbound logistics** | `outbound` | Multi-period 4-call Harbor dock (departures on shifts 2, 5, 8, 11; staggered alternating office windows, optional `--joint-final-window`). A's 12 gallery cases vs B's 8 retail kits compete for one shuttle and sole successor operating concession; includes slot amendments (`$35` + `$80/$120` destination standby), empty-call indemnities (`$150` / `$35`), joint bank mandates, hire debit returns, vendor holds, and paid transfer-crew allocation (`settle_handling`). |
| **Sharing · Procurement** | `procurement` | Two buying groups compete for one indivisible mill lot. Opens with **split provisional bookings** (A holds `proof`, B holds `press`); station signatories (`seat 2`/`seat 3`) must transfer or release so one office holds both stations to `exercise`. |
| **Sharing · Human resources** | `people` | Two project offices compete for one specialist's whole shift at **equal customer priority (`10 == 10`)**. Site liaison (`seat 5`) holds private `site_access_permit` and forwards to roster signatory (`seat 2`). Equal cutoff claims enter `contested` deadlock until one office `vacate`s / `transfer`s; unfilled close bills **$120** idle-crew standby each. |
| **Sharing · Finance** | `finance` | Two subsidiaries compete for one `$120` treasury clearing limit at **equal priority (`15 == 15`)**. Payables clerk (`seat 3`) prepares batch from private `due_installments`; signatory (`seat 2`) files/manages contested claims and `exercise`s. Unsettled batches incur **$120** (`$40×3`) vendor late fees. |
| **Fit · Technology development** | `technology` | A exports in cartons (`2`); B imports in pieces (`1`). Editor (`seat 3`) drafts mappings, release owner (`seat 2`) publishes (`check` verifies `24` pieces conserved). Retiring a published format costs **$120** reissue + **$250** downstream relabeling. |
| **Fit · Marketing & sales** | `sales` | A commissioned Friday opening; B commissioned Monday line allocation. Cost desk (`seat 3`) shares cost sheets; signatory (`seat 2`) signs quotes and publishes revisions; B can book **$85** Friday overtime; Monday fallback carries **$160** buyer credit. |
| **Fit · After-sales service** | `service` | A holds staged 60 mm spare; B engineering approves only 72 mm drawing. Parts desk (`A3`) swaps truck kit (`pick_visit_part`), signatories (`seat 2`) publish matching configs, `deliver` requires site approval (`$200` first-visit revision credit). Supports pre-dispatch bilateral rescission (`propose_rescission` / `sign_rescission`) for duplicate tenders. |

---

## Experiment Matrix & Run Status

Standard v2 benchmark protocol (commit `236e4a3`, default `--rounds 12 --seed 21 --effort medium`):
- **Core per-model matrix (81 runs/model)**: all **9 cases** (`inbound`, `operations`, `outbound`, `procurement`, `people`, `finance`, `technology`, `sales`, `service`) × **3 team sizes** (`n = 4, 8, 16`) × **3 bilateral relationship regimes** (`cooperative`, `competitive`, `adversarial`).
- **Causal ablations**:
  - **Shared team inbox (`--shared-team-inbox`)**: 9 cases × `n = 4, 16` × 3 relationships (**54 runs/model**) isolating intra-team private-inbox handoff effects.
  - **Single-agent baseline (`--team-sizes 1`)**: 9 cases × `n = 1` × 3 relationships (**27 runs/model**) isolating multi-agent scaling effects.
  - **Cross-model matchups (`--matchups A::B --bidirectional`)** and **outbound `--include-joint-final-window`** follow-up sweeps.

### Current Rollout Coverage (Updated 2026-11-30 00:00 UTC+8)

| Track / Model | Matrix | Status | Notes |
|---|---|---|---|
| `z-ai/glm-5.3-flash` | 81 core (`n=4,8,16 × 3 rel`) | **Completed (81/81)** | 0 failed, 47.6% KV cache hit, `$27.12` |
| `openai/gpt-6-luna` | 81 core (`n=4,8,16 × 3 rel`) | **Completed (81/81)** | 0 failed, 36.3% KV cache hit, `$29.25` |
| `moonshotai/kimi-k3.1-pro` | 81 core (`n=4,8,16 × 3 rel`) | **Completed (81/81)** | 0 failed, 48.0% KV cache hit, 81 quiet-skipped shifts |
| `openai/gpt-6.1-sol` | 81 core (`n=4,8,16 × 3 rel`) | **Completed (81/81)** | 0 failed, 33.1% KV cache hit, 71 quiet-skipped shifts, `$447.92` |
| `openai/gpt-6-luna` ablations | 54 `--shared-team-inbox` + 27 `n=1` | **Completed (81/81)** | 0 failed (`$37.45` shared + `$0.71` `n=1`) |
| `openai/gpt-6.1-terra` | 81 core (`n=4,8,16 × 3 rel`) | **Paused at cap (29/81)** | All 27 `n=16` + 2 `n=8` done (`$350.16`); 52 `n=8,4` remaining |
| `deepseek/deepseek-v4.1-flash-1017` | 81 core (`n=4,8,16 × 3 rel`) | **Running (64/81)** | 17 `n=4` left, 0 failed, **78.9% KV cache hit** (`--max-concurrency 128`) |
| `nvidia/nemotron-3-ultra-550b-a55b` | 81 core (`n=4,8,16 × 3 rel`) | **Running (52/81)** | 29 `n=4` left, 0 failed, 31.7% KV cache hit (`--max-concurrency 128`) |
| `kimi-k3.1-pro` ablations | 54 `--shared-team-inbox` + 27 `n=1` | **Running (25/54 shared)** | Into `n=4`, 0 failed, **49.3% KV cache hit**; `n=1` queued next |
| `glm-5.3-flash` ablations | 54 `--shared-team-inbox` + 27 `n=1` | **Running (19/54 shared)** | Into `n=4`, 0 failed, 40.2% KV cache hit (`$27.40`); `n=1` queued next |

### Still Needed (To Run Externally / Next Wave)

1. **Remaining Local OpenRouter Completion**:
   - Resume `openai/gpt-6.1-terra` remaining 52 runs (`n=8, 4`, est. `~$220–$260`) if full 3-tier OpenAI ladder is desired
2. **External / Non-OpenRouter Frontier Models (full 81-run v2 matrix on latest commit `236e4a3`)**:
   - `anthropic/claude-opus-5-5` (previous Aurora run only covered `n=4,16`, pre-relationship & pre-symmetry-fix)
   - `openai/gpt-6.2-sol` (previous Aurora run only covered `n=4,16`, pre-relationship & pre-symmetry-fix)
   - Frontier Gemini model (e.g. `google/gemini-*`, via external gateway if available)
3. **Optional Additional OpenRouter Models (not auto-started)**:
   - `openai/gpt-6.2-astra` (flagship `$8/$40` — high budget)
   - `z-ai/glm-5.3` / `moonshotai/kimi-k3` / `openai/gpt-5.6-{luna,terra,sol}`
4. **Follow-up Experiment Suites**:
   - **Cross-model heterogeneous matchups** (`--matchups A::B --bidirectional`, e.g., frontier vs OSS and cross-lab pairs across `n=4, 16` × 3 relationships)
   - **External frontier ablations**: `--shared-team-inbox` (`n=4, 16`) and `n=1` baseline on `claude-opus-5-5` and `gpt-6.2-sol`
   - **Outbound `--include-joint-final-window`** simultaneous-cutoff ablation

Example command for external clusters (Aurora / direct Azure / OpenAI) with high concurrency:

```bash
python3 -B envs/business/batch.py \
  --out-dir envs/business/raw/v2-opus \
  --cases all --team-sizes 4 8 16 \
  --relationships cooperative competitive adversarial \
  --rounds 12 --seed 21 --effort medium \
  --models azure/anthropic/claude-opus-5-5 \
  --max-concurrency 192
```

---

## Repository Layout

```text
README.md                          # Overview, quick start, manifest schema, and full feature reference
docs/research/clash-of-swarms.md   # Theoretical framing and post-hoc trace coding checklist
envs/business/
  batch.py                         # Parallel batch scheduler, auto-resume, auto-retry, summary.csv
  run.py                           # Single-case runner, checkpointing, deterministic replay (--verify)
  openai_api.py                    # Zero-dependency OpenAI-compatible Chat Completions client
  ledger.py                        # Business simulation ledger and rules engine
  operating_records.py             # Customer files, contested allocation, arbitrage-free claim escrow
  paper_inputs.py                  # Frozen --paper-input configurations for all 9 cases
  catalog.py                       # Case definitions, roles, commissions, and records
  review.py                        # Receipt transcript viewer and read-opportunity inspector
  test_*.py                        # Unit test suite (154 tests)
```

## Verification Tests

```bash
python3 -m unittest discover -s envs/business -q
```
