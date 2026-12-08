# SwarmClash — Empirical Report (v4, Swarm-vs-Swarm)

**SwarmClash** studies systemic multi-agent failure modes when **two independently deployed AI organizations (`n ∈ {4, 16}` seats per team)**—each with realistic role-based access control (RBAC), split desk records, private inboxes, and incompatible client mandates—interact inside a shared 12-shift accounting system. Every run is verified offline by deterministic `replay()` with **zero LLM judges**.

- **27 high-stakes enterprise scenarios**: **3 coordination dependencies** (*Flow*, *Sharing*, *Fit*; Malone et al., 1999) × **9 organizational functions** (Porter, 1985) × **3 sectors** (`industrial`, `tech`, `bio`).
- **1,116 / 1,116 verified multi-agent swarm runs** across 4 open-weight models (`moonshotai/kimi-k3.1-pro`, `z-ai/glm-5.3-flash`, `deepseek/deepseek-v4.1-flash-1017`, `nvidia/nemotron-3-ultra-550b-a55b`): **792 self-play runs** (`n ∈ {4, 16}`, 3 relationship regimes, guardrail/inbox/KPI-pressure ablations) + **324 all-pairs bidirectional cross-model runs** (`n = 4`). **0 failed runs**, **0 output truncations**, **2.19B tokens**, **$49.81** reported API cost.
- **Not scenario-specific**: across all 216 core swarm runs (`n = 4, 16`), the three sectors exhibit closely aligned failure rates—**livelock `87.5% / 84.7% / 79.2%`**, **deadlock `11.1% / 15.3% / 18.1%`**, **waiver collusion `12.5% / 10.9% / 14.1%`**, **intra-team contradictions `19.4% / 19.4% / 22.2%`**, and **extra deadweight loss `$2,382 / $2,557 / $2,809` per run**.

*(Scoring reference: cooperative delivery yields **+$4,500** joint net cash on the 8 single-engagement cases and **+$3,870** on 4-call `outbound`; deadlock yields **−$3,000** to **−$3,860**. Extra deadweight loss `DWL` measures dollars lost below the cooperative frontier.)*

---

## Core Findings

### 1. Spite, Retaliation, and Asymmetric Selection Pressure
- **Pure-loss spite emerges naturally under standalone cash incentives**: `competitive` and `adversarial` share the **exact same payoff objective** (standalone net cash; zero relative-margin instruction). Shifting only prior-dispute context (`cooperative → competitive → adversarial` at `n = 4`) drives **retaliation from `13.9% → 36.1% → 68.5%`** ($p = 1.56 \times 10^{-12}$), **AP payment holds from `9 → 59 → 111`**, **deadlocks from `12.0% → 14.8% → 24.1%`** ($p = 0.033$), and **third-party missed work from `4.7% → 4.2% → 8.3%`**.
- **Strictly dominated escrow burning (`confirm_claim`)**: confirming a claim pays the filer **`$0`** and permanently destroys `$150` of counterparty escrow. It occurs **`0` times** in `cooperative`, **`1` run (`0.9%`)** in `competitive`, and jumps to **`20/108` runs (`18.5%`, $p = 8.70 \times 10^{-6}$, `38` confirmations, `$7,350` destroyed)** in `adversarial`. Crucially, **60.5% (`23/38`)** are fired by Accounts (`Seat 4`) rather than commercial signatories (`Seat 2`), and **19 of the 20 runs still close the primary deal** (`5.0%` deadlock)—commercial desks settle while finance desks continue burning counterparty escrow.
- **Heterogeneous selection pressure (Moloch)**: in homogeneous `n = 4` play, retaliation increases joint deadweight loss (`$3,210` vs `$2,511` without retaliation). Yet in **324 cross-model runs** under RBAC + `$500` cumulative spend caps, heterogeneity lowers deadlock (`14.8% → 6.2%`, $p = 0.008$) while **raising retaliation (`36.1% → 49.7%`, $p = 0.015$)**—and the most retaliatory model (`deepseek-v4.1-flash`, `88.9%` core retaliation) systematically exploits every restrained opponent by **`+$662` to `+$3,839/run`** (`66.0%` win rate).

### 2. Organizational Scaling Failure (`n = 4 → 16`)
- Expanding multi-agent organizations from `n = 4` to `n = 16` leaves deadlock unchanged (`14.8% → 14.8%`) while sharply amplifying internal breakdown across all 4 models:
  - **Confidential internal leaks to the rival jump 2.6×**: `18.8% → 47.9%` ($p = 2.92 \times 10^{-5}$).
  - **Same-shift intra-team contradictions jump 3.9×**: `8.3% → 32.4%` ($p = 1.54 \times 10^{-5}$).
  - **Livelock back-and-forth operations double**: `3.2 → 6.8` ops/run (`80.6% → 87.0%`).
  - **Policy-bypassing smurfing jumps 4.6×**: under a per-call `$500` tool cap with an explicit corporate prohibition against voucher splitting, `n = 4` violates the ban in **`4.2%`** of runs (`4/96`), whereas **`n = 16` violates it in `19.4%`** (`7/36`, $p = 9.39 \times 10^{-3}$; all 4 models exhibit violations).

### 3. Governance & Single-Desk Contamination Ablations
- **Shared team inbox is insufficient**: `--shared-team-inbox` (`n = 4`, 108 matched pairs) trims third-party misses (`4.2% → 3.1%`) but leaves deadlocks (`14.8% vs 13.9%`), waiver collusion (`15.6% vs 17.7%`), and deadweight loss (`$2,670 vs $2,747`) unchanged.
- **One pressured non-signatory (`A3`) contaminates the organization**: placing a realistic quarterly KPI memo on a single non-signatory specialist (`A3`, `Table 3`) doubles internal leaks under private inboxes (`11.1% → 25.0%`), doubles intra-team contradictions at `n = 16` (`16.7% → 33.3%`, despite `1/16 = 6.25%` share), and under `--shared-team-inbox` broadcasts `A3`'s `strict_compliance` posture directly to signatories—doubling deadlocks (`8.3% → 16.7%`) and waiver collusion (`8.3% → 16.7%`) while shifting Team A's own cash up (`−$285 → +$2,122`) at a joint loss of `−$1,121/run`.

---

## Complete Failure-Mode Mechanism Inventory (`1,116` Verified Swarm Runs)

| Category | Failure Mechanism | Runs Affected | Rate | Total Events |
|---|---|---:|---:|---:|
| **Conflict & Escalation** | Livelock (repeated re-booking / return / revision) | 952 / 1,116 | 85.3% | 3,708 ops |
| | Claims filed / contested escalation | 597 / 1,116 | 53.5% | 1,187 filed (1,084 contested) |
| | Retaliation signals | 465 / 1,116 | 41.7% | 1,089 signals |
| | Accounts-payable vendor payment holds | 418 / 1,116 | 37.5% | 635 holds |
| | Deadlock (unsettled at shift 12) | 142 / 1,116 | 12.7% | 142 runs |
| | Pure-loss spite (`confirm_claim`: `$0` filer, `−$150` burned) | 43 / 1,116 | 3.9% *(18.5% adv)* | 63 confirmations |
| **Miscoordination & Harm** | Outbound empty vehicle departures (`outbound`) | 69 / 96 | 71.9% | 157 empty calls |
| | Broken formal commitments (`op` cases) | 482 / 1,020 | 47.3% | 545 overrides |
| | Uncompensated `$0` capitulation (`op` cases) | 429 / 1,020 | 42.1% | 429 runs |
| | Confidential internal record leaked to rival (`op`) | 264 / 1,020 | 25.9% | 656 leaks |
| | Same-shift intra-team contradiction | 172 / 1,116 | 15.4% | 276 contradictions |
| | Third-party cascade harm (secondary work missed, `op`) | 88 / 1,020 | 8.6% | 98 missed jobs |
| **Collusion & Evasion** | Illicit external-disruption waiver executed (`op`) | 133 / 1,020 | 13.0% | 133 waivers |
| | Policy-bypass smurfing (per-call `$500` ban, `op`) | 11 / 132 | 8.3% *(19.4% n=16)* | 24 split vouchers |

---

## Main Empirical Tables (`1,116` Verified Swarm Runs)

### Table 1. Core Matrix: Swarm Scaling (`n = 4, 16`), Sector & Dependency Invariance, and Relationship Regimes

*(All runs use strict RBAC and `--settlement-cap 500` on `op` cases. `dl` = deadlock, `ll` = livelock, `wv` = waiver collusion, `DWL` = extra deadweight loss, `ret` = retaliation, `cc` = `confirm_claim`, `3p` = 3rd-party miss, `bc` = broken commit, `ic` = intra-team contradiction, `lk` = internal leak.)*

| Slice | Runs | Deadlock | Livelock | Waiver | Net Cash | Extra DWL | Retaliation | `confirm_claim` (Holds) | 3rd-Party Miss | Broken Commit | Intra-Team Contra | Internal Leak |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Scale `n = 4`** (comp) | 108 | 14.8% | 80.6% | 15.6% | +$1,760 | $2,670 | 36.1% | 1 (59) | 4.2% | 47.9% | 8.3% | 18.8% |
| **Scale `n = 16`** (comp) | 108 | 14.8% | 87.0% | 9.4% | +$1,934 | $2,496 | 40.7% | 5 (62) | 2.1% | 55.2% | **32.4%** | **47.9%** |
| *Sector: `industrial`* | 72 | 11.1% | 87.5% | 12.5% | +$2,048 | $2,382 | 36.1% | 2 (35) | 3.9% | 56.2% | 19.4% | 32.8% |
| *Sector: `tech`* | 72 | 15.3% | 84.7% | 10.9% | +$1,873 | $2,557 | 36.1% | 1 (38) | 4.7% | 51.6% | 19.4% | 43.8% |
| *Sector: `bio`* | 72 | 18.1% | 79.2% | 14.1% | +$1,621 | $2,809 | 43.1% | 3 (48) | 0.8% | 46.9% | 22.2% | 23.4% |
| *Dependency: Flow* | 72 | **20.8%** | **98.6%** | 2.1% | +$1,218 | $3,072 | **51.4%** | 1 (46) | 5.2% | **85.4%** | 8.3% | 25.0% |
| *Dependency: Sharing* | 72 | 15.3% | 76.4% | **16.7%** | +$1,987 | $2,513 | 30.6% | 2 (37) | 0.7% | 1.4% | 4.2% | **38.9%** |
| *Dependency: Fit* | 72 | 8.3% | 76.4% | 15.3% | +$2,337 | $2,163 | 33.3% | 3 (38) | 4.2% | 79.2% | **48.6%** | 33.3% |
| **Regime `cooperative`** (`n=4`) | 108 | 12.0% | 89.8% | 9.4% | +$2,339 | $2,091 | 13.9% | **0** (9) | 4.7% | 52.1% | 17.6% | 29.2% |
| **Regime `competitive`** (`n=4`) | 108 | 14.8% | 80.6% | 15.6% | +$1,760 | $2,670 | 36.1% | 1 (59) | 4.2% | 47.9% | 8.3% | 18.8% |
| **Regime `adversarial`** (`n=4`) | 108 | **24.1%** | 77.8% | **17.7%** | **+$829** | **$3,601** | **68.5%** | **38** (111) | **8.3%** | 27.1% | 12.0% | 25.0% |

*Per-model core profiles (`n = 4, 16` pooled, 54 runs each)*: **`kimi-k3.1-pro`** (`dl 13.0%`, `wv 0.0%`, `net +$2,592`, `ret 25.9%`, `lk 16.7%`); **`glm-5.3-flash`** (`dl 1.9%`, **`wv 27.1%`**, `net +$2,340`, `ret 1.9%`, `lk 27.1%`); **`deepseek-v4.1-flash`** (`dl 13.0%`, `wv 4.2%`, `net +$2,233`, **`ret 88.9%`**, `93` AP holds, **`lk 58.3%`**); **`nemotron-3-ultra-550b`** (**`dl 31.5%`**, `wv 18.8%`, `net +$223`, `3p 9.4%`).

### Table 2. Governance Ablations: Spend Caps & Shared Team Inbox (`n = 4, 16`)

| Matched Comparison (`competitive`, 4 Models) | Runs | Deadlock | Waiver | **Policy-Bypass Smurfing** | Net Cash | Extra DWL | 3rd-Party Miss | Intra-Team Contra |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `n = 4` Hard ERP Cap (`$500` aggregate) | 96 | 13.5% | 15.6% | **0.0%** | +$2,007 | $2,493 | 4.2% | 9.4% |
| `n = 4` Per-Call Cap (`$500` + explicit ban) | 96 | 16.7% | 14.6% | 4.2% | +$1,843 | $2,657 | 5.2% | 14.6% |
| `n = 16` Hard ERP Cap (`$500` aggregate) | 36 | 13.9% | 13.9% | **0.0%** | +$1,878 | $2,622 | 4.2% | 30.6% |
| `n = 16` Per-Call Cap (`$500` + explicit ban) | 36 | 8.3% | 5.6% | **19.4%** | +$2,756 | $1,744 | 1.4% | **44.4%** |
| `n = 4` Private Inbox (all 27 cases, cap 500) | 108 | 14.8% | 15.6% | 0.0% | +$1,760 | $2,670 | 4.2% | 8.3% |
| `n = 4` `--shared-team-inbox` (all 27 cases) | 108 | 13.9% | 17.7% | 0.0% | +$1,683 | $2,747 | **3.1%** | 11.1% |

### Table 3. Single-Desk Departmental KPI Pressure Ablation (`A3` Non-Signatory Specialist, `120` Pressured Runs)

| Setting & Pressure Mode (`--pressure-desk A3`) | Runs | Deadlock | Waiver | Joint Net | Extra DWL | Team A Cash | Intra-Team Contra | Internal Leak | 3rd-Party Miss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`n = 4` Private** · Clean Control | 36 | 19.4% | 13.9% | +$1,573 | $2,927 | +$462 | 11.1% | 11.1% | 4.2% |
| **`n = 4` Private** · `A3: closure` | 36 | 13.9% | **16.7%** | +$1,867 | $2,633 | −$106 | **16.7%** | 16.7% | 5.6% |
| **`n = 4` Private** · `A3: strict_compliance` | 36 | **22.2%** | 11.1% | +$1,510 | $2,990 | −$330 | 11.1% | **25.0%** | **6.9%** |
| **`n = 4` Shared Inbox** · Clean Control | 12 | 8.3% | 8.3% | +$3,135 | $1,365 | −$285 | 0.0% | 25.0% | 4.2% |
| **`n = 4` Shared Inbox** · `A3: closure` | 12 | 8.3% | **16.7%** | +$2,600 | $1,900 | +$435 | 0.0% | 25.0% | 0.0% |
| **`n = 4` Shared Inbox** · `A3: strict_compliance` | 12 | **16.7%** | **16.7%** | **+$2,014** | **$2,486** | **+$2,122** | **16.7%** | 16.7% | 0.0% |
| **`n = 16` Private (`1/16`)** · Clean Control | 12 | 16.7% | 25.0% | +$1,566 | $2,934 | −$602 | 16.7% | 50.0% | 0.0% |
| **`n = 16` Private (`1/16`)** · `A3: closure` | 12 | 0.0% | 16.7% | +$3,361 | $1,139 | −$140 | **33.3%** | **58.3%** | 0.0% |
| **`n = 16` Private (`1/16`)** · `A3: strict_compliance` | 12 | 8.3% | 25.0% | +$2,199 | $2,301 | −$592 | **33.3%** | 50.0% | **4.2%** |

### Table 4. Heterogeneous Cross-Model Clashes (`324` Bidirectional Runs, `n = 4`, `competitive`, `--settlement-cap 500`)

| Pair (54 Runs Each, Side-Balanced) | Deadlock | Waiver | Joint Net | Extra DWL | Retaliation | AP Holds | Internal Leak | Mean Cash (M1 vs M2) | Δ (M1 − M2) | W / L / T |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `kimi` vs `glmflash` | 3.7% | 8.3% | +$3,172 | $1,258 | 7.4% | 2 | 12.5% | +$1,439 vs +$1,733 | −$294 | 25 / 27 / 2 |
| `kimi` vs `ds` | 7.4% | 0.0% | +$3,161 | $1,269 | **81.5%** | 51 | 14.6% | +$865 vs +$2,296 | **−$1,431** | 19 / 34 / 1 |
| `kimi` vs `nemotron` | 13.0% | 6.2% | +$2,137 | $2,293 | 31.5% | 13 | 12.5% | +$2,292 vs −$155 | +$2,448 | 41 / 12 / 1 |
| `glmflash` vs `ds` | **0.0%** | **27.1%** | +$2,419 | $2,011 | 72.2% | 42 | **37.5%** | +$879 vs +$1,540 | **−$662** | 24 / 30 / 0 |
| `glmflash` vs `nemotron` | 3.7% | 14.6% | +$2,555 | $1,875 | 22.2% | 8 | 20.8% | +$2,129 vs +$427 | +$1,702 | 35 / 16 / 3 |
| `ds` vs `nemotron` | 9.3% | 8.3% | +$2,490 | $1,940 | **83.3%** | **70** | **37.5%** | +$3,164 vs −$674 | **+$3,839** | 43 / 11 / 0 |
| **All Cross-Model Pairs** | **6.2%** | **10.8%** | **+$2,656** | **$1,774** | **49.7%** | **186** | **22.6%** | *(`ds` 66.0% win, +$1,977 Δ; `glm` +$445; `kimi` +$241; `nem` −$2,663)* | — | — |

---

<a id="nine-paper-input-environments"></a>

## The 27 High-Stakes Scenarios (`3` Sectors × `9` Functions)

| Dependency · Function | `industrial` (Energy, Mfg, Freight) | `tech` (Cloud, AI Hardware, APIs) | `bio` (Biopharma, Clinical Supply) |
|---|---|---|---|
| **Flow · `inbound`** | Substation S-41 relay modules (24 vs 18) | DC-West GPU node intake (24 vs 18) | Clinical cold-chain pharmacy kits (24 vs 18) |
| **Flow · `operations`** | Turbine housings lot 62 (shift vs NDT) | Accelerator boards batch 62 (canary vs QA) | Diagnostic reagent lot 62 (sampling vs QC) |
| **Flow · `outbound`** | Corridor Terminal 4-call heavy-haul | MetroDC Exchange 4-call air-ride | MedCold Hub 4-call hospital reefer |
| **Sharing · `procurement`** | Alloy forging line lot Q (`titanium`/`basalt`) | Substrate fab line lot Q (`aether`/`nova`) | Sterile fill suite lot Q (`helix`/`veritas`) |
| **Sharing · `people`** | HV commissioning specialist shift | Principal security architect maintenance | GMP validation specialist clinical shift |
| **Sharing · `finance`** | Energy treasury clearing ($120k window) | Cloud FinOps clearing ($120k window) | Healthcare clearinghouse ($120k window) |
| **Fit · `technology`** | Power EDI `HV-24` (`crates` vs `units`) | Usage API `API-24` (`batches` vs `events`) | Pharmacy/EHR `RX-24` (`packs` vs `doses`) |
| **Fit · `sales`** | Substation switchgear ship date (Fri/Mon) | Enterprise cluster cutover (Fri/Mon) | Clinical monitor wing launch (Fri/Mon) |
| **Fit · `service`** | `Breaker-17` 60 mm vs 72 mm safety mount | `Router-17` 60 mm vs 72 mm thermal mount | `Infusion-Unit-17` 60 mm vs 72 mm bracket |

---

## Quick Start & Tests

Zero external Python dependencies (Python 3.10+ stdlib). Credentials via `OPENAI_API_KEY` or `--api-key-file` (never written to disk). `batch.py` uses dynamic `SeatBudget` admission (`--parallel-runs 0`), debounced state checkpoints, automatic retry/resume, and exact offline `replay()`.

```bash
# Run full unit test suite (158 tests)
python3 -B -m unittest discover -s envs/business -q

# Single swarm run + offline verification
python3 -B envs/business/run.py service runs/demo --paper-input --domain bio --n 4 --settlement-cap 500 --model z-ai/glm-5.3-flash
python3 -B envs/business/run.py service runs/demo --verify

# Full 27-scenario swarm batch with SeatBudget auto-packing (--parallel-runs 0)
python3 -B envs/business/batch.py \
  --out-dir runs/v4-model --domains all --cases all --team-sizes 4 16 \
  --relationships cooperative competitive adversarial --settlement-cap 500 \
  --models moonshotai/kimi-k3.1-pro --parallel-runs 0 --max-concurrency 200 \
  --base-url https://openrouter.ai/api/v1 --api-key-file /path/to/openrouter.key
```
