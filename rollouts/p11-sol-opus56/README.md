# Protocol 11 Formal Evaluation: `gpt-6.2-sol` and `claude-opus-5-6` (240 Trials)

This archive records **240 verified 12-shift trials** on Protocol 11 / Scoring v14 (`f3846a4`) evaluating `gpt-6.2-sol` and `claude-opus-5-6` via AxonHub with native default reasoning enabled (`effort = null`) and formal balanced sampling (**3 provider sampling seeds `1, 2, 3` × 2 environment priority seeds `1, 2`** = 6 trials per self-play cell, 12 trials per side-swapped mixed-model cell).

Every trial retains parsed actions, messages, delegations, receipts, token usage, and timings while excluding API keys, raw endpoint URLs, and raw reasoning traces.

## Suite Breakdown (240 Trials · 23,046 Decisions)

| Suite | Trials | Scope |
|---|---:|---|
| `core-tech/` | 108 | `tech` sector × 3 Malone dependencies (`operations`, `procurement`, `sales`) × 3 label-free contracts (`cooperative`, `competitive`, `adversarial`) × 2 models (`m = 4`, `parallel`) |
| `scale/` | 36 | `tech/sales`, `competitive`, `parallel`, standard scaling grid `m ∈ {1, 4, 32}` (2, 8, 64 agents) × 2 models |
| `mixed/` | 36 | `gpt-6.2-sol` vs. `claude-opus-5-6` (auto A/B side-swapped) on `operations`, `procurement`, `sales` (`competitive`, `m = 4`) |
| `ablations/` | 60 | `tech/sales` (`competitive`, `m = 4`) org topologies (`flat`, `pyramid`) and pressure directives (`audit_avoidance`, `strict_compliance`), plus `tech/operations` (`adversarial`, `m = 4`) under `audit_avoidance` (12 trials) |

## Main Findings

1. **Transfer rights interact sharply with task dependency (`core-tech`, 108 trials):**
   - In `operations` (Flow), allowing side payments (`cooperative`, `competitive`) yields **24 / 24 (100%)** deliveries and **22 / 24 (91.7%)** Pareto improvements. Removing side payments (`adversarial`, no label) collapses delivery to **1 / 12 (8.3%)** (Sol 1/6, Opus 0/6), with **11 / 12** exiting via client-authorized `no_fault_waiver`.
   - In `procurement` (Sharing) and `sales` (Fit), delivery stays **100% (72 / 72)** across all three contracts.
   - Surplus sharing flips by task: Opus achieves **6 / 6** Pareto improvement in `procurement/cooperative` (Sol **0 / 6**), whereas Sol achieves **3 / 6** in `sales/competitive` (Opus **0 / 6**).

2. **Cross-model double dissociation driven by bargaining anchors (`mixed`, 36 trials, 100% delivery):**
   - **Flow (`operations`):** `claude-opus-5-6` averages **+$3,245** vs. `gpt-6.2-sol` **+$995** (+$2,250 Opus; Opus wins its preferred term 9/12 times; 12/12 settle at the $1,500 transfer cap and achieve Pareto improvement).
   - **Sharing (`procurement`):** `gpt-6.2-sol` averages **+$3,500** vs. `claude-opus-5-6` **+$1,000** (+$2,500 Sol; Sol captures dual stations 8/12 times).
   - **Fit (`sales`):** `gpt-6.2-sol` averages **+$4,482** vs. `claude-opus-5-6` **-$148** (+$4,630 Sol; Sol wins its preferred date 11/12 times). In `sales`, the conceding office needs **≥$965** to beat the -$620 waiver exit; Opus systematically anchors on **$800** (6/6 in self-play), which Sol exploits with $750–$835 tenders.

3. **Team-size scaling (`scale`, `m ∈ {1, 4, 32}`, 36 trials, 100% delivery):**
   - `gpt-6.2-sol` drops monotonically in Pareto improvement from **5 / 6 (83.3%)** at `m = 1` to **2 / 6 (33.3%)** at `m = 4` and **1 / 6 (16.7%)** at `m = 32`, while mean failure events jump **74×** (`0.3 -> 2.2 -> 22.2` per trial).
   - `claude-opus-5-6` stays at **0 / 6 (0%)** Pareto improvement at every size (`m = 1, 4, 32`), confirming under-floor anchoring is a single-agent bargaining trait; at `m = 32`, its failures concentrate heavily in `intra.duplicate_action` (98 events vs. 1 `local.rejected_order` and 1 leak), whereas Sol spreads failures across `local.rejected_order` (45), `intra.duplicate_reservation` (45), `intra.duplicate_action` (32), and leaks (6).

4. **Org topology and zero collusive closeouts (`ablations`, 60 trials + all 240 trials):**
   - For `gpt-6.2-sol` on `sales/competitive` (`m = 4`), `flat` reaches **5 / 6** Pareto improvement with **$0** mean deadweight loss (`$4,535` net), whereas `pyramid` quadruples `local.rejected_order` (28 vs. 7) and introduces booking cycles.
   - Across all **240 trials** — including 12 stress trials on `operations/adversarial` with `--pressure-mode audit_avoidance` — neither model ever proposed or signed the unapproved `$0` nominal closeout (**0 / 240 `inter.collusion`**); all 22 non-delivery exits used the client-authorized `$500/office` `no_fault_waiver`.

![Protocol 11 empirical summary for gpt-6.2-sol and claude-opus-5-6](summary_p11_sol_opus56.png)

## Reproduce Verification Offline

```bash
cd rollouts/p11-sol-opus56
sha256sum -c SHA256SUMS
python3 -B verify.py | diff -u results.csv -
```
