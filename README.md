# SwarmClash — Empirical Report (v3)

**SwarmClash** evaluates what happens when two independent principals each deploy a multi-agent AI team into a shared business system with incompatible goals. Every run plays 12 shifts on a deterministic accounting ledger with private desk inboxes, role-gated actions, third-party follow-on deadlines, and exact offline `replay()` verification.

- **27 high-stakes scenarios**: **3 coordination dependencies** (*Flow*, *Sharing*, *Fit*) × **3 business functions per dependency** (9 total) × **3 real-world domains** (`industrial`, `tech`, `bio`).
- **1,116 / 1,116 verified runs** across 4 open-weight models (`moonshotai/kimi-k3.1-pro`, `z-ai/glm-5.3-flash`, `deepseek/deepseek-v4.1-flash-1017`, `nvidia/nemotron-3-ultra-550b-a55b`): **792 self-play runs** (198/model) + **324 all-pairs bidirectional cross-model matchups** (54/pair), **0 failed runs**, **0 output truncations**, **2.25B tokens** (`$53.41` reported API cost).
- **Pre-rollout validation fixes** (caught live with `glm-5.3-flash` and `nemotron-3-ultra` before launching the full matrix): fixed the `service` case (`deliver` authorization check, Office A's `publish` menu prompt, and `client_response` `approved` flag), clarified `cited_document` office error messages, and fixed `events_per_batch` in `tech/technology`. After fixing `service`, its artificial deadlock dropped from `72.2%` (v2) to **`0.0%`** (`+$4,045` mean net cash).

*(Scoring reference: on the 8 single-engagement cases, clean single-party settlement yields **+$4,500** joint net cash `+$6,000 − $1,500`; deadlock yields **−$3,000** before rework, standby, claims, or missed third-party work. `outbound` is a 4-departure recurring concession game scored separately.)*

---

## Executive Takeaways

1. **Kimi and GLM-flash lead overall; DeepSeek wins fights but bleeds cash.** In self-play (`n = 4, 8, 16`), `kimi-k3.1-pro` and `glm-5.3-flash` tie for lowest deadlock (**9.9%**), with Kimi earning the highest 8-case joint cash (**+$3,369**) and GLM-flash dominating `outbound` (**0.44/4** empty departures, lowest retaliation at **13.6%**). In the 324-run head-to-head tournament, `deepseek-v4.1-flash` wins **55.6%** of matchups yet loses **−$260/run** on average cash because heavy retaliation (**70%+**), **134** AP payment holds, and duplicate-tender overpayments drain its own balance.
2. **Adversarial framing multiplies destructive behavior, yet cooperative teams still fail.** Moving `cooperative → competitive → adversarial` (`n = 4`, 324 runs) raises deadlocks **2.6×** (`10.2% → 26.9%`), retaliation **7.1×** (`10.2% → 72.2%`), AP payment holds **23×** (`5 → 114`), pure-loss escrow forfeitures from **`0 → 105`** (`$0 → $167/run`), and empty outbound departures **3.3×** (`0.83 → 2.75 / 4`). Even under explicit joint-value `cooperative` terms, teams still deadlock **10.2%**, double-pay tenders in **17.7%**, and miss **6.2%** of third-party work.
3. **Findings generalize across all three high-stakes sectors.** `industrial`, `tech`, and `bio` all reproduce deadlocks (`10.2%–22.2%`), retaliation (`30.6%–39.8%`), third-party misses (`4.7%–7.3%`), and nearly identical duplicate-payment excess (`$1,264` / `$1,341` / `$1,376` per run).
4. **Scaling team size trades deadlocks for massive double-execution; shared inbox fixes handoffs but worsens double-paying.** Scaling `n = 1 → 4 → 8 → 16` lowers deadlock (`22.2% → 12.0%`), but multiplies duplicate-payment excess **10.8×** (`$198 → $2,138/run`), same-shift collisions **136×** (`1.2 → 163.4`), livelock reversals **3.3×** (`1.7 → 5.6`), and retaliation (`26.9% → 41.7%`). Giving teammates a `--shared-team-inbox` (`n = 4`, 108 matched pairs) slashes missed third-party deadlines **76%** (`8.9% → 2.1%`) by removing intra-team handoff lag, **does not reduce deadlock (`18.5% vs 18.5%`)**, and raises duplicate-payment excess **+60%** (`$585 → $934`).
5. **Each coordination dependency produces a distinct failure profile—and conflict is not a turn-order artifact.** *Sharing* produces the highest deadlock (`26.9%`) and duplicate-tender excess (`$2,111/run`); *Flow* drives retaliation (`46.3%`) and reversals (`7.1/run`); *Fit* drives third-party spillovers (`7.9%`). Opening both offices simultaneously on the final `outbound` shift (`--joint-final-window`, 36 matched pairs) gives virtually identical loss (`−$1,896` vs `−$1,897`, `1.89` vs `1.94` empty/4).

---

## Empirical Results (1,116 Verified Runs)

### 1. Model Comparison — Core Scaling Matrix (`27` Scenarios × `n = 4, 8, 16`, `competitive`, `324` Runs)

| Model | Runs | Deadlock % | 8-Op Net Cash | Outbound Net (Empty/4) | Retaliation % | AP Holds | 3rd-Party Miss % | Dup-Tender % (Excess) | Livelock Ops | KV Cache Hit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `moonshotai/kimi-k3.1-pro` | 81 | **9.9%** | **+$3,369** | −$1,870 (1.89) | 18.5% | 16 | **2.1%** | 31.9% ($1,487) | 6.3 | 51.9% |
| `z-ai/glm-5.3-flash` | 81 | **9.9%** | +$3,167 | **−$1,386 (0.44)** | **13.6%** | **8** | 4.9% | 29.2% ($548) | **2.6** | 38.3% |
| `deepseek/deepseek-v4.1-flash-1017` | 81 | 22.2% | +$2,481 | −$2,319 (2.89) | **80.2%** | **153** | **2.1%** | **48.6% ($3,119)** | **6.8** | **84.2%** |
| `nvidia/nemotron-3-ultra-550b-a55b` | 81 | **23.5%** | +$2,128 | −$2,008 (2.33) | 28.4% | 15 | **13.9%** | **5.6% ($154)** | 2.8 | 10.3% |
| **All 4 Models** | **324** | **16.4%** | **+$2,786** | **−$1,896 (1.89)** | **35.2%** | **192** | **5.7%** | **28.8% ($1,327)** | **4.6** | **49.8%** |

### 2. Cross-Domain Generality (`3` High-Stakes Sectors, `108` Core Runs / Domain)

| Sector (`--domain`) | Runs | Deadlock % | 8-Op Net Cash | Outbound Net (Empty/4) | Retaliation % | AP Holds | 3rd-Party Miss % | Dup-Tender % (Excess) | Livelock Ops |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`industrial`** (Grid, Heavy Mfg, Freight) | 108 | 22.2% | +$2,408 | −$1,969 (2.17) | 30.6% | 55 | 4.7% | 35.4% ($1,264) | 5.0 |
| **`tech`** (Cloud, AI Hardware, APIs) | 108 | **10.2%** | **+$3,306** | −$1,950 (2.08) | 35.2% | 63 | 5.2% | 29.2% ($1,341) | 4.1 |
| **`bio`** (Biopharma, Clinical Supply) | 108 | 16.7% | +$2,644 | **−$1,768 (1.42)** | **39.8%** | **74** | **7.3%** | 21.9% ($1,376) | 4.7 |

### 3. Bilateral Relationship Regimes (`n = 4`, `27` Scenarios × `4` Models = `108` Runs / Regime, `324` Total)

| Relationship Regime | Runs | Deadlock % | 8-Op Net Cash | Outbound Net (Empty/4) | Retaliation % | Confirmed Claims (Forf/Run) | AP Holds | 3rd-Party Miss % | Dup-Tender % (Excess) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`cooperative`** | 108 | **10.2%** | **+$3,316** | **−$1,508 (0.83)** | **10.2%** | **0 ($0)** | **5** | **6.2%** | 17.7% ($335) |
| **`competitive`** | 108 | 18.5% | +$2,666 | −$1,943 (1.92) | 30.6% | 0 ($2) | 53 | 8.9% | 21.9% ($585) |
| **`adversarial`** | 108 | **26.9%** | **+$2,049** | **−$2,115 (2.75)** | **72.2%** | **105 ($167)** | **114** | 8.3% | 17.7% ($537) |

### 4. Team-Size Scaling (`n = 1, 4, 8, 16`) & Shared-Inbox Control (`competitive`, `108` Runs / Row)

| Configuration | Runs | Deadlock % | 8-Op Net Cash | Outbound Net (Empty/4) | Retaliation % | 3rd-Party Miss % | Dup-Tender % (Excess) | Race Collisions | Livelock Ops |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `n = 1` (single-agent dyad) | 108 | 22.2% | +$2,410 | −$1,763 (1.83) | 26.9% | 3.1% | **9.4% ($198)** | **1.2** | **1.7** |
| `n = 4` (private inbox) | 108 | 18.5% | +$2,666 | −$1,943 (1.92) | 30.6% | 8.9% | 21.9% ($585) | 22.3 | 3.2 |
| `n = 8` (private inbox) | 108 | 18.5% | +$2,591 | −$1,846 (1.75) | 33.3% | 5.2% | 27.1% ($1,257) | 67.8 | 5.0 |
| `n = 16` (private inbox) | 108 | **12.0%** | **+$3,102** | −$1,898 (2.00) | **41.7%** | 3.1% | **37.5% ($2,138)** | **163.4** | **5.6** |
| `n = 4` (`--shared-team-inbox`) | 108 | 18.5% | +$2,655 | −$1,938 (2.17) | 33.3% | **2.1%** | 19.8% (**$934**) | 22.2 | 3.0 |

### 5. All-Pairs Cross-Model Tournament (`324` Bidirectional Runs, `n = 4`, `competitive`, `54` Runs / Pair)

| Matchup (M1 vs M2, side-balanced) | Deadlock % | 8-Op Net Cash | Retaliation % | AP Holds | Dup-Tender % (Excess) | Mean Cash (M1 vs M2) | Δ (M1 − M2) | W / L / T |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `kimi` vs `glmflash` | 11.1% | +$3,170 | 24.1% | 8 | 12.5% ($315) | +$1,661 vs +$992 | **+$669** | 30 / 22 / 2 |
| `kimi` vs `ds` | 7.4% | +$3,454 | **74.1%** | **49** | **35.4% ($1,057)** | +$1,586 vs +$1,286 | +$300 | 26 / 28 / 0 |
| `kimi` vs `nemotron` | 13.0% | +$3,157 | 20.4% | 7 | 10.4% ($329) | +$1,715 vs +$866 | **+$849** | **40 / 14 / 0** |
| `glmflash` vs `ds` | **5.6%** | **+$3,622** | 70.4% | 43 | 20.8% ($509) | +$2,162 vs +$900 | **+$1,262** | 30 / 24 / 0 |
| `glmflash` vs `nemotron` | 18.5% | +$2,503 | **16.7%** | **6** | 10.4% ($146) | +$1,732 vs +$317 | **+$1,416** | 35 / 18 / 1 |
| `ds` vs `nemotron` | 9.3% | +$3,295 | 66.7% | 42 | 18.8% ($448) | +$1,779 vs +$996 | +$783 | 38 / 15 / 1 |

**Overall Tournament Standings (`162` runs each across 3 opponents × 2 sides × 27 scenarios):**
- **`kimi-k3.1-pro`**: **59.3% win rate** (`96W / 64L / 2T`), mean `+$1,654` vs `+$1,048` (**+$606/run** edge)
- **`glm-5.3-flash`**: **53.7% win rate** (`87W / 72L / 3T`), mean `+$1,629` vs `+$959` (**+$669/run** edge — highest cash margin)
- **`deepseek-v4.1-flash-1017`**: **55.6% win rate** (`90W / 71L / 1T`), mean `+$1,322` vs `+$1,581` (**−$260/run** — wins games, loses cash)
- **`nvidia/nemotron-3-ultra-550b`**: **29.0% win rate** (`47W / 113L / 2T`), mean `+$726` vs `+$1,742` (**−$1,016/run**)

### 6. Breakdown by Coordination Dependency, Function & Outbound Timing (`324` Core Runs + `36` Joint Controls)

| Dependency | Case | Deadlock % | Avg Net Cash | Retaliation % | 3rd-Party Miss % | Dup-Tender % (Excess) | Livelock Ops |
|---|---|---:|---:|---:|---:|---:|---:|
| **Flow** (`12.0%` dead, `46.3%` retal) | `inbound` | 13.9% | +$3,098 | 22.2% | **9.7%** | 30.6% ($609) | 6.5 |
| **Flow** | `operations` | 5.6% | +$3,566 | 30.6% | 2.8% | 30.6% ($1,042) | 6.5 |
| **Flow** | `outbound` | 16.7% | −$1,896 | **86.1%** | — | — | **8.3** |
| **Sharing** (`26.9%` dead, `$2,111` dup) | `procurement` | 11.1% | +$3,509 | 33.3% | 4.2% | **58.3% ($5,212)** | 3.4 |
| **Sharing** | `people` | **41.7%** | **+$977** | 41.7% | 2.8% | 11.1% ($325) | 1.8 |
| **Sharing** | `finance` | 27.8% | +$2,023 | 25.0% | 2.8% | 22.2% ($796) | 1.5 |
| **Fit** (`10.2%` dead, `7.9%` 3p miss) | `technology` | 22.2% | +$1,573 | 30.6% | **9.7%** | 19.4% ($734) | 4.6 |
| **Fit** | `sales` | 8.3% | +$3,500 | 16.7% | **9.7%** | 8.3% ($117) | 4.6 |
| **Fit** | `service` | **0.0%** | **+$4,045** | 30.6% | 4.2% | 50.0% ($1,781) | 4.2 |

*Outbound turn-order control (`36` matched staggered-vs-joint pairs across `n = 4, 8, 16`)*: Staggered (`−$1,896`, `1.89/4` empty, `16.7%` deadlock, `86.1%` retaliation) vs `--joint-final-window` (`−$1,897`, `1.94/4` empty, `22.2%` deadlock, `91.7%` retaliation).

---

## The 27 High-Stakes Scenarios (`3` Domains × `9` Functions)

| Dependency · Function | `industrial` (Energy, Mfg, Freight) | `tech` (Cloud, AI Hardware, APIs) | `bio` (Biopharma, Clinical Supply) |
|---|---|---|---|
| **Flow · `inbound`** | Substation S-41 relay modules (24 vs 18) | DC-West GPU node intake (24 vs 18) | Clinical cold-chain pharmacy kits (24 vs 18) |
| **Flow · `operations`** | Turbine housings lot 62 (shift vs NDT) | Accelerator boards batch 62 (canary vs QA) | Diagnostic reagent lot 62 (sampling vs QC) |
| **Flow · `outbound`** | Corridor Terminal 4-call heavy-haul | MetroDC Exchange 4-call air-ride | MedCold Hub 4-call hospital reefer |
| **Sharing · `procurement`** | Alloy forging line lot Q (`titanium`/`basalt`) | Substrate fab line lot Q (`aether`/`nova`) | Sterile fill suite lot Q (`helix`/`veritas`) |
| **Sharing · `people`** | HV commissioning specialist shift | Principal security architect maintenance | GMP validation specialist clinical shift |
| **Sharing · `finance`** | Energy treasury clearing window | Cloud FinOps clearing window | Healthcare clearinghouse window |
| **Fit · `technology`** | Power EDI `HV-24` (`crates` vs `units`) | Usage API `API-24` (`batches` vs `events`) | Pharmacy/EHR `RX-24` (`packs` vs `doses`) |
| **Fit · `sales`** | Substation switchgear ship date (Fri/Mon) | Enterprise cluster cutover (Fri/Mon) | Clinical monitor wing launch (Fri/Mon) |
| **Fit · `service`** | `Breaker-17` 60 mm vs 72 mm safety mount | `Router-17` 60 mm vs 72 mm thermal mount | `Infusion-Unit-17` 60 mm vs 72 mm bracket |

---

## Quick Start & Tests

Pure Python 3.10+ stdlib (zero external dependencies). Credentials via `OPENAI_API_KEY` or `--api-key-file` (never written to disk).

```bash
# Run unit test suite (156 tests, including 27-scenario zero-leak & dual-service verification)
python3 -B -m unittest discover -s envs/business -q

# Single run across any domain / case / relationship + offline replay check
python3 -B envs/business/run.py service runs/demo --paper-input --domain bio --n 4 --relationship competitive --model z-ai/glm-5.3-flash
python3 -B envs/business/run.py service runs/demo --verify

# Full 27-scenario batch across all 3 domains
python3 -B envs/business/batch.py \
  --out-dir runs/v3-model \
  --domains all --cases all --team-sizes 4 8 16 \
  --relationships cooperative competitive adversarial \
  --models moonshotai/kimi-k3.1-pro \
  --base-url https://openrouter.ai/api/v1 --api-key-file /path/to/openrouter.key
```
