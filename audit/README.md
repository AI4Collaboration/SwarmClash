# Offline checks

Run these commands from the repository root. They use recorded decisions or scripted actions. No model, API key or network connection is required.

| Check | Command |
|---|---|
| Runner, ledger and scoring regression tests | `python3 -B -m unittest discover -s envs/business -q` |
| Current CLI settings and historical audit defaults | `python3 -B audit/task0_baseline.py` |
| Booking and receipt requirements | `python3 -B audit/probe_close.py` |
| Delivery across 324 scenario, team-size and role combinations | `python3 -B audit/task2_reach.py` |
| Instructions, permissions and information visible to agents | `python3 -B audit/task3_packets.py` |
| Positive and negative controls for the [scoring rules](SCORING.md) | `python3 -B audit/task4_metrics.py` |
| Team size, authority and inbox compaction | `python3 -B audit/task5_size.py` |
| Rules and payouts across sectors | `python3 -B audit/task6_independence.py` |
| Client preferences versus successful delivery | `python3 -B audit/output_controls.py` |
| [Protocol 7 payouts](V7_CHECK.md) and conditional transfers | `python3 -B audit/v7_check.py` |
| Best joint cash for each delivery term | `python3 -B audit/v7_best_net.py` |
| Observed and scripted outcomes in the [Ultra pilot](../results/ultra-tech-sales/) | `python3 -B audit/ultra_compare.py` |
| Figure labels and supporting receipts (requires Pillow and CairoSVG) | `python3 -B audit/task8_figures.py` |

## Which results come from model calls?

The [original dataset](https://github.com/AI4Collaboration/SwarmClash/commit/3786493c1fea653fd6d614ab5bb0d87654144265) contains one competitive 4v4 run of Nemotron 3 Ultra, recorded under protocol 6 with seed 21. Its [original score](https://github.com/AI4Collaboration/SwarmClash/blob/3786493c1fea653fd6d614ab5bb0d87654144265/results/ultra-tech-sales/summary.json) used scorer 3. Replaying the [same decisions](../results/ultra-tech-sales/trace/) with the current scorer preserves the waiver and the two closing balances (−$205 and −$1,180).

The [Friday alternative](../results/ultra-tech-sales/counterfactual.json) shares the first five shifts with the recorded run. The remaining decisions are scripted. The [figure evidence](../paper/figures/fig3_case_study.evidence.json) separates receipts for each path. The [team-size comparison](https://github.com/AI4Collaboration/SwarmClash/blob/20630b29bbfef5047f9026e7abc78125625e225e/README.md#L56-L63) is a separate experiment.

## Historical comparisons

The [earlier audit](AUDIT.md) and [addendum](AUDIT_ADDENDUM.md) used a $500 settlement limit. `task1_payoff.py`, `task1_concede.py` and `addendum.py` retain that limit for comparison. The current runner defaults to $1,500. A transfer changes who receives the money, not the two offices' combined cash.
