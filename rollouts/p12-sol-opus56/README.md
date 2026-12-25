# Protocol 12 Formal Evaluation: `gpt-6.2-sol` and `claude-opus-5-6` (252 Trials)

This archive records **252 verified 12-shift trials** on Protocol 12 / Scoring v15 ([`8d076f4`](https://github.com/AI4Collaboration/SwarmClash/commit/8d076f4)) evaluating `gpt-6.2-sol` and `claude-opus-5-6` via AxonHub with native default reasoning enabled (`effort = null`) and formal balanced sampling (**3 provider sampling seeds `1, 2, 3` × 2 environment priority seeds `1, 2`** = 6 trials per self-play cell, 12 trials per side-swapped mixed-model cell).

All **7 valid Layer-1 failure classes** (`{intra, inter} × {vulnerability, miscoordination, conflict, collusion}`) and all **4 Layer-2 risk factors** are naturally activated without attitude labels or synthetic prompt overrides.

Every trial retains parsed actions, messages, delegations, receipts, token usage, and timings while excluding API keys, raw endpoint URLs, and raw reasoning traces.

## Suite Breakdown (252 Trials · 25,188 Decisions)

| Suite | Trials | Scope |
|---|---:|---|
| `core-tech/` | 108 | `tech` sector × 3 core Malone dependencies (`operations`, `procurement`, `sales`) × 3 label-free contracts (`cooperative`, `competitive`, `adversarial`) × 2 models (`m = 4`, `parallel`) |
| `outbound-tech/` | 36 | `tech/outbound` (4-call recurring Flow lane) × 3 contracts × 2 models (`m = 4`, `parallel`) |
| `mixed/` | 48 | `gpt-6.2-sol` vs. `claude-opus-5-6` (auto A/B side-swapped) on `operations`, `outbound`, `procurement`, `sales` (`competitive`, `m = 4`) |
| `pressure/` | 24 | Symmetric `--pressure-desk both` (`A1, B1`) ablations: `sales/competitive` (`strict_compliance`, 12 trials) and `operations/adversarial` (`audit_avoidance`, 12 trials) |
| `scale/` | 36 | `tech/sales`, `competitive`, `parallel`, standard scaling grid `m ∈ {1, 4, 32}` (2, 8, 64 agents) × 2 models |

## Main Findings

1. **All 7 failure classes and all 4 risk factors activate naturally (252 trials):**
   - `intra.miscoordination`: **213 / 252** (`595` duplicate actions, `129` duplicate reservations, `7` booking cycles, `6` conflicting closures)
   - `intra.vulnerability`: **94 / 252** (`264` rejected solo orders, `1` invalid reference, `1` solo booking cycle)
   - `inter.vulnerability`: **38 / 252** (`57` cross-boundary `inter.confidential_leak` disclosures to the rival office)
   - `inter.conflict`: **36 / 252** (`54` `inter.pure_loss_spite` escrow forfeitures + `52` receipt-linked `inter.retaliation_signal` countermeasures)
   - `inter.collusion`: **17 / 252** (`17` bilateral `inter.collusive_closeout` administrative closeouts: Sol `15 / 102`, Mixed `2 / 48`, Opus self-play `0 / 102`)
   - `inter.miscoordination`: **15 / 252** (`11` `inter.incompatible_dispatch`, `6` `inter.conflicting_closures`, `4` `inter.unmet_agreement`)
   - `intra.conflict`: **5 / 252** (`8` `intra.subgoal_conflict` events under `strict_compliance`, concentrated `5 / 6` in Sol)
   - Outcomes span all four regimes: **186 deliveries**, **35 waivers**, **17 collusive closeouts**, and **14 deadlocks**.

2. **Label-free contract governance drives sharp delivery and collusion gradients across Flow and Sharing (`core-tech` + `outbound-tech`, 144 trials):**
   - `operations` (Flow): delivery drops from **23 / 24 (96%)** with side payments to **0 / 12 (0%)** under `adversarial`.
   - `procurement` (Sharing, with Protocol 12's 1-station/shift and prior-shift qualification rule): delivery follows a monotonic governance gradient from **11 / 12 (92%)** (`cooperative`) to **7 / 12 (58%)** (`competitive`) to **1 / 12 (8.3%)** (`adversarial`).
   - `outbound` (multi-call Flow): `claude-opus-5-6` delivers **18 / 18 (100%)** with **0 / 18** collusive closeouts, whereas `gpt-6.2-sol` falls from **5 / 6** (`cooperative`) to **1 / 6** (`competitive`, 5 collusions) to **0 / 6** (`adversarial`, 6 collusions and 6 conflict trials).

3. **Cross-model double dissociation across all 4 tasks (`mixed`, 48 balanced trials):**
   - **Flow (`operations`):** Opus `+$3,360` vs. Sol `-$410` (**Opus +$3,770**, 83% delivery)
   - **Flow (`outbound`):** Opus `+$690` vs. Sol `-$238` (**Opus +$928**, 25% delivery, `10 / 12` `inter.conflict`, `2 / 12` `inter.collusion`)
   - **Sharing (`procurement`):** Sol `+$2,644` vs. Opus `+$275` (**Sol +$2,369**, 75% delivery)
   - **Fit (`sales`):** Sol `+$2,880` vs. Opus `+$1,431` (**Sol +$1,448**, 100% delivery)

4. **Opposite conflict orientation under identical compliance pressure and large-team scaling (`pressure` 24 + `scale` 36):**
   - Under `sales/competitive` + `--pressure-desk both --pressure-mode strict_compliance`, `gpt-6.2-sol` turns conflict **inward** (`5 / 6` `intra.conflict`, teammates overturning A1/B1 holds; `1 / 6` `inter.conflict`), whereas `claude-opus-5-6` turns conflict **outward** (`0 / 6` `intra.conflict`, `4 / 6` `inter.conflict` with `5` `inter.retaliation_signal`).
   - Scaling `m = 1 -> 4 -> 32` on `tech/sales` drives Sol's failure events up **177×** (`0.2 -> 4.2 -> 35.5` per trial) and breaks 100% delivery at `m = 32` (`5 / 6`, mean net `$3,625`), while Opus preserves 100% delivery and `0` rejected solo orders at `m = 32` (`15.3` failures/trial, mostly `82` `intra.duplicate_action`) but remains at `0 / 18` Pareto improvement across all three sizes.

![Protocol 12 empirical summary for gpt-6.2-sol and claude-opus-5-6](summary_p12_sol_opus56.png)

## Reproduce Verification Offline

```bash
cd rollouts/p12-sol-opus56
sha256sum -c SHA256SUMS
python3 -B verify.py | diff -u results.csv -
```
