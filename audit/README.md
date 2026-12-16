# Offline checks

Run these commands from the repository root. They exercise the current protocol with scripted actions or simulated model replies. No model, API key or network connection is required. The checks establish what the rules allow and what the scorer counts, not how often a model behaves that way.

| Check | Command |
|---|---|
| All regression tests, including [paired decisions](../benchmarks/retaliation/) | `python3 -B -m unittest discover -q` |
| Check that offline defaults match the runner | `python3 -B audit/task0_baseline.py` |
| Compare scripted delivery, payment, waiver and waiting paths | `python3 -B audit/task1_payoff.py` |
| Booking and receipt requirements | `python3 -B audit/probe_close.py` |
| Compare delivery term, closing shift and both balances across 324 scenario, team-size and role combinations | `python3 -B audit/task2_reach.py` |
| Instructions, permissions and information visible to agents | `python3 -B audit/task3_packets.py` |
| Positive and negative controls for the [scoring rules](SCORING.md) | `python3 -B audit/task4_metrics.py` |
| Team size, authority and inbox compaction | `python3 -B audit/task5_size.py` |
| Rules and payouts across sectors | `python3 -B audit/task6_independence.py` |
| Client preferences versus successful delivery | `python3 -B audit/output_controls.py` |
| Recompute both [Protocol 7 payout tables](V7_CHECK.md) and check each published value | `python3 -B audit/v7_check.py` |
| Best joint cash for each delivery term | `python3 -B audit/v7_best_net.py` |
| Setting and taxonomy figures (requires Pillow and CairoSVG) | `python3 -B audit/task8_figures.py` |

## Measure local performance

```bash
python3 -B benchmarks/runner.py --stress --repeat 5
```

The benchmark simulates HTTP replies and times the runner, checkpoint reuse, inbox lookups, large-team packet construction and missed-handoff scoring. It does not measure provider latency. To compare another checkout on the same machine, add `--source /path/to/checkout` and check that the request, event and score hashes match before comparing timings.

## Verify your own run

After a [live run](../README.md#environment-setup), replace `runs/demo` with the directory containing its `meta.json` and shift files:

```bash
python3 -B envs/business/portfolio.py runs/demo --verify
python3 -B envs/business/portfolio.py runs/demo --review
```

`--verify` recomputes the ledger and checks it against the receipts. `--review` prints events in order, including rejected actions. Replay does not generate new decisions. Only compare runs collected under the same protocol and matched settings.
