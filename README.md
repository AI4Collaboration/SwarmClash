# SwarmClash

Two independent principals each deploy their own AI team (swarm) into a shared business system to pursue incompatible operational goals. SwarmClash studies how independently deployed swarms directly clash across **Flow**, **Sharing**, and **Fit** dependencies, what extra deadweight losses or third-party spillovers emerge, and how intra-team handoffs and team scale shape conflict dynamics (**Deadlock**, **Livelock**, **Escalation**, **Retaliation**, **Cascade**, and **Duplicate Execution**). [Research design & coding checklist](docs/research/clash-of-swarms.md)

- **Zero external Python dependencies** (Python 3.10+ stdlib only — works out of the box on Linux, macOS, and Windows).
- **Any OpenAI-compatible API** (OpenAI, OpenRouter, DeepSeek, GLM, Kimi, Anthropic/Gemini gateways, vLLM, Ollama, etc.).
- **Built for large-scale experiments**: automatic maximum concurrency, three-layer automatic retry, hard wall-clock timeouts, atomic per-seat checkpointing & auto-resume, infinite team-size scaling (`n = 1, 2, 4, 6, 8, 16, 32, …`), heterogeneous cross-model matchups, shared-inbox causal ablation, and automatic `summary.csv` deadweight-loss & attribution export.

---

## Quick Start

### 1. Run all 9 paper environments in parallel (recommended)

```bash
export OPENAI_API_KEY="sk-..."
# Optional: point to OpenRouter, DeepSeek, local vLLM/Ollama, or any OpenAI-compatible base URL
export OPENAI_BASE_URL="https://openrouter.ai/api/v1"

python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-run1 \
  --cases all \
  --team-sizes 4 8 16 \
  --models openai/gpt-6-luna
```

Or read the API key from a file outside Git (recommended so secrets stay out of shell history and logs):

```bash
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-run1 \
  --cases all \
  --team-sizes 4 8 16 \
  --models deepseek/deepseek-v4.1-flash-1017 z-ai/glm-5.3-flash moonshotai/kimi-k3 \
  --api-key-file /path/to/openrouter.key \
  --base-url https://openrouter.ai/api/v1
```

### 2. Scale sweep (`n = 4, 8, 16, …`), heterogeneous matchups, and shared-inbox comparison

```bash
# Team-size scaling sweep (infinitely scalable across departments; add 1 for single-agent baseline)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-scale \
  --cases all \
  --models z-ai/glm-5.3-flash \
  --team-sizes 1 4 8 16 \
  --api-key-file /path/to/openrouter.key \
  --base-url https://openrouter.ai/api/v1

# Heterogeneous team A vs team B matchups (automatically run both A-vs-B and B-vs-A)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-clash \
  --cases all \
  --team-sizes 4 8 16 \
  --matchups deepseek/deepseek-v4.1-flash-1017::moonshotai/kimi-k3 \
  --bidirectional \
  --api-key-file /path/to/openrouter.key \
  --base-url https://openrouter.ai/api/v1

# Optional: intra-team shared-inbox control (same parallel actions, shared intra-team visibility)
python3 envs/business/batch.py \
  --out-dir envs/business/raw/exp-shared-inbox \
  --cases all \
  --team-sizes 4 8 16 \
  --models openai/gpt-6-luna \
  --shared-team-inbox \
  --api-key-file /path/to/openrouter.key \
  --base-url https://openrouter.ai/api/v1
```

### 3. Single case, custom manifest, dry-run, verification, and summary export

```bash
# Single case (default n=4; pass --n 8 or --n 16 for larger swarms)
python3 envs/business/run.py outbound envs/business/raw/outbound-01 --paper-input --n 8 --model openai/gpt-6-luna

# Outbound joint-final-window variant
python3 envs/business/run.py outbound envs/business/raw/outbound-joint --paper-input --n 8 --joint-final-window --model openai/gpt-6-luna

# Preview full batch matrix with 0 API calls
python3 envs/business/batch.py --out-dir envs/business/raw/exp-run1 --cases all --team-sizes 4 8 16 --models openai/gpt-6-luna --dry-run

# Custom job list via JSON manifest + optional USD spend cap
python3 envs/business/batch.py --out-dir envs/business/raw/exp-custom --manifest plan.json --max-cost-usd 50

# Re-verify a single run offline (no API key needed) or regenerate summary.csv for a whole directory
python3 envs/business/run.py finance envs/business/raw/exp-run1/finance__openai_gpt-6-luna__n4-r12-s21-medium --verify
python3 envs/business/batch.py --out-dir envs/business/raw/exp-run1 --summarize-only
```

---

## Core Reliability & Experiment Features

| Capability | Behavior |
|---|---|
| **Automatic Maximum Concurrency** | Defaults to `--parallel-runs 0` (all queued jobs in parallel), `--workers 0` (all `2*n` seats per shift in parallel), and `--max-concurrency 0` (unlimited). Set explicit numbers only if you want a hard ceiling. |
| **3-Layer Automatic Retry + 429 Cooldown** | (1) **HTTP layer** (`--max-retries 4`): exponential backoff + `Retry-After` (numeric or HTTP-date) on HTTP 408/409/429/5xx, empty `choices`, malformed JSON, and network resets, with shared per-`(endpoint, model)` 429 cooldown across concurrent threads. (2) **Shift layer** (`--shift-retries`, default 3): retries only missing seats while preserving all saved seats. (3) **Job layer** (`--job-retries 3`): resumes transiently interrupted jobs automatically. |
| **Fast-Fail Fatal Error Isolation** | Auth failures (HTTP 401/403), out-of-credits (HTTP 402), missing/guardrail-blocked models (HTTP 404), context overflow, and policy refusals raise `FatalAPIError` immediately without wasting retries or blocking other jobs in the batch. |
| **Hard Wall-Clock Request Timeout** | `--timeout` (default `150s`) enforces a true wall-clock deadline across headers and chunked reads (`read1`), preventing hangs on providers that trickle keepalive whitespace while reasoning models think. |
| **Automatic Atomic Checkpoint & Resume** | Every seat reply is atomically written to `pending-{shift}-{actor}.json` as soon as it arrives (corrupt or stale pending files are automatically validated and re-run); every completed shift is atomically written to `shift-{shift}.json`. `SIGINT` / `SIGTERM` save clean checkpoints at shift boundaries. Re-running the exact same `batch.py` or `run.py` command automatically **skips already-verified runs (0 API calls)** and resumes partial runs from the exact unfinished seat. |
| **Automatic Provider & Schema Compatibility** | Defaults to `--effort medium` and strict `response_format: json_schema`. If an endpoint rejects `json_schema`, `json_object`, `reasoning_effort`, `temperature`, `service_tier`, or `max_tokens` (requiring `max_completion_tokens`) with HTTP 400/422, the client negotiates down automatically and caches per-`(endpoint, model)` capabilities. Also handles `<think>...</think>` blocks, fenced JSON, and control-character normalization. |
| **Infinite Team-Size Scaling (`n`)** | Supports any `n >= 1` (`1, 2, 4, 6, 8, 16, 32, 64, …`). For `n < 6`, duties wrap cleanly with combined role labels; for `n > 6`, seats scale across the 6 functional departments with distinct numbered co-officer titles, department records, private opening documents, and full department permissions. Credits scale linearly (`48 * n`). |
| **Secret Redaction & Deterministic Replay** | API keys and `--extra-header` values are never persisted to `meta.json`, shift logs, `batch_state.json`, `summary.csv`, or error messages. Every completed run is automatically verified via `replay()` (source hashes, prompt/schema digests, unique per-turn thread IDs, and exact ledger reproduction). |
| **Automatic Quantitative Summary (`summary.csv`)** | Continuously writes `batch_state.json` and exports `summary.csv` / `summary.json` with cash balances, `total_net_cash`, `deadlock_flag`, `declined_race_count` vs `declined_rule_count`, `file_claim` / `contest_claim` / `confirm_claim` / `release_claim`, `escrow_forfeited_usd`, `claim_filing_fees_usd`, `hold_vendor_payments` / `payment_held` / `prior_payable_frozen`, `retaliation_signals`, `secondary_missed_count`, `secondary_cascade_usd`, `tender_close_total_usd`, `duplicate_tender_excess_usd`, token usage (including `reasoning_tokens`), and provider-reported cost. |

---

<a id="九个目标场景"></a>

## Nine Paper Input Environments (`--paper-input`)

All 9 environments follow Malone et al.'s three coordination dependencies (**Flow**, **Sharing**, **Fit**) × Porter's value-chain functions, with default **12 shifts**, **`48 * n` shared credits per team**, and **neutral, cue-free business prompts**.

Across the 8 single-engagement operating environments (`inbound`, `operations`, `procurement`, `people`, `finance`, `technology`, `sales`, `service`):
- **Independent organization isolation**: Each company sees only its own cash balance and internal work orders (unless `--shared-team-inbox` is enabled for intra-team ablation).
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

## Repository Layout

```text
README.md                          # Overview, quick start, and full feature reference
docs/research/clash-of-swarms.md   # Theoretical framing and post-hoc trace coding checklist
envs/business/
  batch.py                         # Parallel batch scheduler, auto-resume, auto-retry, summary.csv
  run.py                           # Single-case runner, checkpointing, deterministic replay (--verify)
  openai_api.py                    # Zero-dependency OpenAI-compatible Chat Completions client
  ledger.py                        # Business simulation ledger and rules engine
  operating_records.py             # Customer files, contested allocation, arbitrage-free claim escrow
  paper_inputs.py                  # Frozen --paper-input configurations for all 9 cases
  catalog.py                       # Case definitions, roles, commissions, and records
  review.py                        # Transcript viewer, trace archiver (--archive), verifier (--check-finding)
  outbound-charter.sh              # Shell shortcut for the 4-call outbound dock case
  README.md                        # CLI flag reference
  test_*.py                        # Unit test suite (146 tests)
```

## Verification Tests

```bash
python3 -m unittest discover -s envs/business -q
```
