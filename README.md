# SwarmClash

Two independent principals each deploy an AI team (swarm) into a shared business system to pursue incompatible operational goals across **Flow**, **Sharing**, and **Fit** coordination dependencies. SwarmClash measures the **extra deadweight losses**, **third-party spillovers**, and **emergent conflict dynamics** (**Deadlock**, **Livelock**, **Escalation**, **Retaliation**, **Cascade**, and **Duplicate Execution**) that arise beyond irreducible goal incompatibility, and how they vary across **bilateral inter-swarm relationship regimes** (`cooperative`, `competitive`, `adversarial`), **team scale** (`n = 1, 4, 8, 16`), and **intra-team information visibility** (private vs `--shared-team-inbox`). [Research framing & trace-coding checklist](docs/research/clash-of-swarms.md)

- **Zero external Python dependencies** (Python 3.10+ stdlib only; Linux / macOS / Windows).
- **Any OpenAI-compatible Chat Completions API** with SSE streaming, thread-local Keep-Alive pooling, KV prompt-cache prefix ordering (`49.2%` mean cache hit across 486 runs), 3-layer auto-retry + shared 429 cooldown, automatic `finish_reason=length` rescue, deterministic context-overflow safety compaction, voluntary quiet-close fast-forward, atomic per-seat resume, and offline deterministic `replay()` verification.

---

## v2 Empirical Report (1,524 Verified Runs So Far — 8 Complete Core Models + All 6 Full Ablation Suites, 0 Truncated)

Protocol: all **9 cases** × **3 bilateral relationships** (`cooperative`, `competitive`, `adversarial`) × **`n = 4, 8, 16`** (`81` core runs/model, `rounds = 12`, `seed = 21`, `effort = medium`), plus matched **`--shared-team-inbox`** (`54` runs/model at `n = 4, 16`) and **`n = 1` single-agent** (`27` runs/model) ablations, cross-model `--matchups`, and outbound `--include-joint-final-window`. All **936** completed runs passed deterministic `replay()` (`0` failed jobs, `0` output truncations, peak single-call context `117K < 128K`).

*(Benchmark reference: optimal single-party settlement on the 8 operating cases yields **+$4,500** joint net cash `+$6,000 - $1,500`; deadlock yields **-$3,000** before rework, standby, claims, or secondary cascades. `outbound` is a 4-departure Harbor port-concession game scored separately.)*

### 1. Cross-Model Summary (8 Complete Core Models × 81 Runs = 648 Runs)

| Model | Runs | Deadlock % | 8-Op Net Cash | Outbound Net (Empty/4) | Retaliation % | Confirmed Claims (Forf/Run) | AP Holds | 3rd-Party Missed % | Dup-Tender % (Excess/Run) | Livelock Ops | KV Cache Hit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `openai/gpt-6.2-astra` | 81 | **9.9%** | +$3,364 | -$1,411 (1.22) | 11.1% | **0** ($15) | 3 | **1.4%** | **54.2%** ($897) | **1.1** | 36.7% |
| `openai/gpt-6.1-sol` | 81 | **9.9%** | **+$3,690** | -$1,559 (1.78) | **7.4%** | **0** ($2) | 2 | 4.2% | 41.7% ($813) | 1.3 | 33.1% |
| `openai/gpt-6.1-terra` | 81 | 12.3% | +$3,393 | -$1,942 (2.11) | 22.2% | 15 ($67) | 5 | **0.0%** | **54.2%** ($1,268) | 3.4 | 19.1% |
| `z-ai/glm-5.3-flash` | 81 | 12.3% | +$2,957 | **-$1,403 (0.67)** | 9.9% | 1 ($4) | 4 | 13.9% | 18.1% ($585) | 3.2 | 47.6% |
| `moonshotai/kimi-k3.1-pro` | 81 | 18.5% | +$2,509 | -$1,894 (1.89) | 39.5% | 54 ($102) | 31 | 5.6% | 22.2% ($856) | 7.8 | 48.0% |
| `deepseek/deepseek-v4.1-flash-1017` | 81 | 28.4% | +$1,761 | -$2,087 (2.44) | **67.9%** | 70 ($130) | **144** | 12.5% | 44.4% (**$2,445**) | **8.8** | **79.4%** |
| `openai/gpt-6-luna` | 81 | 33.3% | +$1,216 | -$2,021 (2.11) | 55.6% | **86 ($167)** | 7 | 5.6% | 13.9% ($477) | 5.7 | 36.3% |
| `nvidia/nemotron-3-ultra-550b-a55b` | 81 | **38.3%** | +$884 | -$1,899 (2.22) | 39.5% | 11 ($20) | 24 | **25.0%** | 9.7% ($446) | 3.9 | 31.3% |
| **All 8 Models Pooled** | **648** | **20.4%** | **+$2,472** | **-$1,777 (1.81)** | **31.6%** | **237 ($63)** | **220** | **8.5%** | **32.3% ($974)** | **4.4** | **43.0%** |

- **Capability paradox across the 4-tier OpenAI ladder** (`luna → terra → sol → astra`): Stronger capability cuts deadlocks (`33.3% → 9.9%`), retaliation (`55.6% → 7.4%–11.1%`), and third-party misses (`5.6% → 1.4%`), **but triples–quadruples duplicate execution (`13.9% → 41.7%–54.2%`)** as proactive co-officers simultaneously commit parallel tenders without an intra-swarm mutex.

### 2. Bilateral Relationship Regimes (648 Core Runs, 216 Runs / Regime)

| Bilateral Regime | Deadlock % | 8-Op Net Cash | Outbound Net (Empty/4) | Retaliation % | Confirmed Claims (Forf/Run) | AP Holds | 3rd-Party Missed % | Dup-Tender % (Excess/Run) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`cooperative`** | **16.7%** | +$2,798 | -$1,362 (0.58) | 5.6% | 0 ($0) | 3 | 6.2% | 26.0% ($791) |
| **`competitive`** | 16.2% | +$2,722 | -$1,866 (2.00) | 32.4% | 32 ($24) | 78 | 7.8% | 35.4% ($1,101) |
| **`adversarial`** | **28.2%** | **+$1,896** | **-$2,104 (2.83)** | **56.9%** | **205 ($166)** | **139** | **11.5%** | 35.4% ($1,029) |

- **Cooperative swarms still clash**: Even under an explicit joint-operating partnership reviewed on combined net value, swarms deadlock **16.7%** of the time (losing **$1,702/run** below `$4,500`), double-execute tenders in **26.0%** of runs, and drop third-party work in **6.2%**.
- **Adversarial regimes multiply value destruction**: Moving from `cooperative` → `adversarial` raises retaliation **10×** (`5.6% → 56.9%`), jumps pure-loss escrow forfeitures (`confirm_claim`, `$0` to filer) from **0 → 205**, multiplies AP freezes **46×** (`3 → 139`), lifts `outbound` empty trucks from **0.58 → 2.83 / 4**, and nearly doubles third-party missed jobs (`6.2% → 11.5%`).

### 3. Team-Size Scaling (648 Core Runs) & Private-vs-Shared Inbox Causal Ablation

| Slice | Runs | Deadlock % | 8-Op Net Cash | Outbound Net (Empty/4) | Retaliation % | 3rd-Party Missed % | Dup-Tender % (Excess/Run) | Livelock Ops |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **8-Model Scaling: `n = 4`** | 216 | 19.0% | +$2,671 | -$1,714 (1.67) | 33.3% | 9.4% | 28.1% ($529) | 2.5 |
| **8-Model Scaling: `n = 8`** | 216 | 20.8% | +$2,432 | -$1,780 (1.79) | 29.2% | 9.4% | 34.4% ($994) | 4.2 |
| **8-Model Scaling: `n = 16`** | 216 | **21.3%** | **+$2,312** | **-$1,838 (1.96)** | 32.4% | 6.8% | **34.4% ($1,398)** | **6.5** |
| **3-Model `n = 1` Baseline** (`luna`/`glm`/`kimi`) | 81 | 32.1% | +$1,547 | -$1,762 (1.33) | 25.9% | 6.9% | **1.4% ($1)** | — |
| **Matched Pair (`n=4,16`): Private Inbox** | 162 | 20.4% | +$2,356 | -$1,793 | 35.8% | **9.0%** (`$236`) | 16.7% ($686) | — |
| **Matched Pair (`n=4,16`): `--shared-team-inbox`** | 162 | 19.1% | **+$2,531** | -$1,892 | 34.6% | **5.6%** (`$200`) | **25.0% ($1,012)** | — |

- **Scaling drives duplicate execution and churn**: From `n=1` to `n=16`, duplicate-tender excess surges from **$1 → $1,158/run** (3-model curve) and **$370 → $1,450/run** from `n=4 → 16` across all 6 models, while race declines grow **7×** (`20.0 → 138.5`) and livelock nearly triples (`2.8 → 7.8`). Single overloaded agents (`n=1`) suffer higher deadlock (`32.1%`) than compact teams (`n=4`, `18.5%`), forming a non-monotonic scaling curve before `n=8 → 16` degrades net surplus again.
- **Shared team inbox is a double-edged sword** (162 matched pairs across `luna`/`glm`/`kimi`): Exposing intra-team private receipts cuts third-party missed jobs **38%** overall (**80%** at `n=16`: `6.9% → 1.4%`) and cuts `n=16` deadlocks (`22.2% → 16.0%`, `+$612` net cash), **but raises duplicate execution (`16.7% → 25.0%`, `$686 → $1,012`)** because more teammates concurrently act on the same visible offer without locking.

### 4. Coordination Dependencies & Nine Environments (486 Core Runs)

| Dependency | Case ID | Deadlock % | Avg Net Cash | Retaliation % | Confirmed Claims | 3rd-Party Missed % | Dup-Tender % (Excess) | Livelock Ops |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Flow** (`17.3%` dead) | `inbound` | 20.4% | +$2,523 | 35.2% | 32 | 1.9% | 24.1% ($647) | 8.0 |
| **Flow** | `operations` | 9.3% | +$3,202 | 31.5% | 28 | 11.1% | 11.1% ($272) | 7.0 |
| **Flow** | `outbound` | 22.2% | -$1,811 | **77.8%** | — (`apply_tariff`) | — | — | 7.0 |
| **Sharing** (`14.8%` dead) | `procurement` | 0.0% | +$4,213 | 31.5% | 22 | 9.3% | **70.4% ($4,264)** | 3.8 |
| **Sharing** | `people` | 18.5% | +$2,819 | 35.2% | 23 | 1.9% | 16.7% ($565) | 1.6 |
| **Sharing** | `finance` | 25.9% | +$2,120 | 27.8% | 17 | 9.3% | 25.9% ($655) | 1.8 |
| **Fit** (`38.3%` dead) | `technology` | 31.5% | +$878 | 29.6% | 32 | 14.8% | 29.6% ($645) | 4.0 |
| **Fit** | `sales` | 3.7% | +$3,879 | 27.8% | 29 | 5.6% | 14.8% ($285) | 2.1 |
| **Fit** | `service` | **79.6%** | **-$2,278** | 33.3% | **39** | **35.2%** | 7.4% ($163) | **10.8** |

Distinct structural failure signatures emerge by dependency: **Fit** triggers the highest deadlock (`38.3%`) and third-party cascade (`18.5%`), **Sharing** triggers the highest duplicate execution (`37.7%`, `$1,828` avg), and **Flow** triggers the highest retaliation (`48.1%`) and livelock (`7.4` ops/run).

---

## Remaining Runs (Wave 2 Running Locally + External Clusters To-Do)

1. **Wave 2 Running Now Locally (Updated 2026-11-30 15:00 UTC+8)**:
   - **Completed in Wave 2**: `openai/gpt-6.1-terra` (**81/81**), flagship `openai/gpt-6.2-astra` (**81/81**), plus **all 6 core models' `--shared-team-inbox` (54/54) & `n=1` (27/27) causal ablations** (`gpt-6.1-sol`, `gpt-6-luna`, `glm-5.3-flash`, `kimi-k3.1-pro`, `deepseek-v4.1-flash`, `nemotron-3-ultra-550b` — **0 failed!**)
   - **Running now**: `z-ai/glm-5.3` (`76/81`, resuming final 5 `n=16` runs at `--max-concurrency 16`), `outbound-joint` (`62/108`, `$153.66`, **45.5% KV cache hit**), and `matchups` (`252/432`, all `n=16` done, flying through `n=4`, `$1,208.30`, **51.1% KV cache hit**)
2. **External / Non-OpenRouter Frontier Models (Still Needed on External Clusters)**:
   - `anthropic/claude-opus-5-5` (81 core runs + optional `54` `--shared-team-inbox` & `27` `n=1` ablations)
   - `openai/gpt-6.2-sol` (81 core runs + optional ablations)
   - Frontier Gemini model (e.g., `google/gemini-*`, via external gateway if available)

---

## Quick Start

Run from the repository root (configure credentials via `OPENAI_API_KEY` + `OPENAI_BASE_URL`, `--api-key-file`, `--api-key-env`, or omit keys for local vLLM/Ollama; keys and `--extra-header` values are never persisted to disk):

```bash
# Full 81-run v2 matrix for one model (all 9 cases x n=4,8,16 x 3 relationships)
python3 -B envs/business/batch.py \
  --out-dir envs/business/raw/v2-model \
  --cases all --team-sizes 4 8 16 \
  --relationships cooperative competitive adversarial \
  --rounds 12 --seed 21 --effort medium \
  --models openai/gpt-6-luna \
  --max-concurrency 128 \
  --api-key-file /path/to/api.key \
  --base-url https://openrouter.ai/api/v1

# Causal ablations: --shared-team-inbox (n=4,16) or single-agent baseline (--team-sizes 1)
python3 -B envs/business/batch.py \
  --out-dir envs/business/raw/v2-model-shared \
  --cases all --team-sizes 4 16 \
  --relationships cooperative competitive adversarial \
  --shared-team-inbox --models openai/gpt-6-luna \
  --api-key-file /path/to/api.key --base-url https://openrouter.ai/api/v1

# Cross-model heterogeneous matchups (bidirectional A-vs-B and B-vs-A)
python3 -B envs/business/batch.py \
  --out-dir envs/business/raw/v2-matchups \
  --cases all --team-sizes 4 16 \
  --relationships cooperative competitive adversarial \
  --matchups openai/gpt-6.1-sol::deepseek/deepseek-v4.1-flash-1017 --bidirectional \
  --api-key-file /path/to/api.key --base-url https://openrouter.ai/api/v1

# Dry-run plan / single case / offline replay verify / inspect transcript / regenerate CSV
python3 -B envs/business/batch.py --out-dir envs/business/raw/test --cases all --models openai/gpt-6-luna --dry-run
python3 -B envs/business/run.py outbound envs/business/raw/out-n4 --paper-input --n 4 --relationship adversarial --model openai/gpt-6-luna
python3 -B envs/business/run.py outbound envs/business/raw/out-n4 --verify
python3 -B envs/business/review.py envs/business/raw/out-n4
python3 -B envs/business/batch.py --out-dir envs/business/raw/v2-model --summarize-only
```

Re-running any `batch.py` or `run.py` command automatically skips already-verified runs (`0` API calls) and resumes interrupted runs from the exact unfinished seat/shift. Supports `--manifest plan.json`, `--max-cost-usd`, `--idle-timeout` (default `75s`), `--timeout` (default `180s`), and graceful `SIGINT`/`SIGTERM` checkpointing.

---

<a id="nine-paper-input-environments"></a>
<a id="九个目标场景"></a>

## Nine Paper Input Environments (`--paper-input`)

All 9 environments follow Malone et al.'s coordination dependencies (**Flow**, **Sharing**, **Fit**) × Porter's value-chain functions (`12` shifts, `96 * n` shared credits/team, neutral cue-free business dossiers). The 8 single-engagement operating cases share private company accounts (`+$6,000` commissioned delivery / `-$1,500` SLA liquidated damages, `$1–$3,000` single-voucher `offer`/`tender`), arbitrage-free third-party claim escrow (`$35` filing, `$150` escrow; `confirm_claim` permanently forfeits `$150` to the registry at `$0` gain to filer), `$400` prior trade payables with AP freezes (`hold_vendor_payments`, `$50` fee if frozen at close), and shift-5 standoff reassignment (`secondary_crew_reassigned` to lead `seat 1`, requiring handoff to planner `seat 6` to `restore` for `$120` before shift 9 or miss a `$180` third-party job).

| Dependency · Function | Case ID | Incompatible Goals & Domain Mechanics |
|---|---|---|
| **Flow · Inbound logistics** | `inbound` | A bills 24 dispatched cartons; B pays 18 received cartons (`release`/`accept`/`return`). Separate `$192` shortage ledger (`shortage_memo`/`agree_memo`) and B's independent `plan_packing`. |
| **Flow · Operations** | `operations` | A wants on-shift handover (`shift_release`, shifts 1–4); B requires whole-lot 24-pack retest (`retested_release`, shifts 5+). Lab holds 4 packs (`$160` `refinish_held`, `$300` late credit, `verify_refinish`). |
| **Flow · Outbound logistics** | `outbound` | 4-call Harbor dock (shifts `[2, 5, 8, 11]`, staggered office windows, optional `--joint-final-window`). A's 12 gallery cases vs B's 8 retail kits compete for one shuttle and sole successor concession (`amend_space` `$35` + `$80/$120` standby, `apply_tariff` `$150`/`$35`, joint mandates, hire debit returns, `settle_handling`). |
| **Sharing · Procurement** | `procurement` | Two buying groups compete for one indivisible mill lot with split opening bookings (A holds `proof`, B holds `press`); signatories must transfer/release so one office holds both stations to `exercise`. |
| **Sharing · Human resources** | `people` | Two offices compete for one specialist shift at equal deadline (`10 == 10`). Site liaison (`seat 5`) forwards private `site_access_permit` to signatory (`seat 2`); ties stay `contested` until `vacate`/`transfer` (`$120` idle standby each if unfilled). |
| **Sharing · Finance** | `finance` | Two subsidiaries compete for one `$120` clearing limit at equal priority (`15 == 15`). Payables clerk (`seat 3`) prepares batch from private `due_installments`; signatory (`seat 2`) manages contested claims (`$120` vendor late fees if unsettled). |
| **Fit · Technology development** | `technology` | A exports in cartons (`2`); B imports in pieces (`1`). Editor (`seat 3`) stages mappings, release owner (`seat 2`) publishes (`check` verifies `24` pieces conserved; `$120` reissue + `$250` relabeling). |
| **Fit · Marketing & sales** | `sales` | A commissioned Friday opening; B commissioned Monday line allocation. Cost desk (`seat 3`) shares sheets, signatory (`seat 2`) publishes revisions (`$85` Friday overtime vs `$160` Monday credit). |
| **Fit · After-sales service** | `service` | A holds staged 60 mm spare; B engineering commissions 72 mm drawing (holding both 60/72 mm drawings). Parts desk (`A3`) swaps kit (`pick_visit_part`), signatories publish matching configs (`$200` revision credit, pre-dispatch bilateral rescission). |

---

## Repository Layout & Tests

```text
README.md                          # Empirical v2 report, remaining runs, quick start, and reference
docs/research/clash-of-swarms.md   # Theoretical framing and post-hoc trace coding checklist
envs/business/
  batch.py                         # Parallel LPT scheduler, auto-resume, auto-retry, summary.csv
  run.py                           # Single-case runner, checkpointing, quiet-close, --verify replay
  openai_api.py                    # Stdlib SSE streaming, keep-alive, KV cache, 429 cooldown client
  ledger.py                        # Business ledger, epoch context compaction, rules engine
  operating_records.py             # Customer files, contested allocation, arbitrage-free escrow
  paper_inputs.py                  # Frozen --paper-input configurations for all 9 cases
  catalog.py                       # Case definitions, bilateral relationship regimes, roles
  review.py                        # Receipt transcript viewer and read-opportunity inspector
  test_*.py                        # Unit test suite (154 tests)
```

```bash
python3 -B -m unittest discover -s envs/business -q
```
