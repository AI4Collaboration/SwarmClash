# Offline checks

Run these commands from the repository root. No model, API key or network connection is required. The scripted controls use a fixed reference ledger unless testing priority. They establish what the rules allow, not how often a model behaves that way.

| Check | Command |
|---|---|
| All regression tests, including [scripted openings](../benchmarks/openings.jsonl) and [paired decisions](../benchmarks/retaliation/) | `python3 -B -m unittest discover -q` |
| Check that offline defaults match the runner | `python3 -B audit/task0_baseline.py` |
| Compare scripted delivery, payment, waiver and waiting paths | `python3 -B audit/task1_payoff.py` |
| Replay the [economic reference](SCORING.md#positive-outcome-pareto-improvement) across all contracts, assignments and terms; check hold and dispute incentives | `python3 -B audit/contract_incentives.py` |
| Rebuild the [18 Nemotron contract trials](../rollouts/nemotron-ultra-contracts-v10/) and their debt and waiver controls | `python3 -B rollouts/nemotron-ultra-contracts-v10/verify.py` |
| Booking and receipt requirements | `python3 -B audit/probe_close.py` |
| Compare delivery term, closing shift and balances at 2, 8 and 32 desks per side, for every scenario and organization | `python3 -B audit/task2_reach.py` |
| Instructions, permissions and information visible to agents | `python3 -B audit/task3_packets.py` |
| Positive and negative controls for the [scoring rules](SCORING.md) | `python3 -B audit/task4_metrics.py` |
| Check every serialized inbox against the expected private, role and public recipients over 12 shifts at 2, 8 and 32 desks per side | `python3 -B audit/task5_size.py` |
| Check archived 64- and [128-per-side](../rollouts/nemotron-ultra-128x128/) Nemotron requests, missing mail and the role-address fix | `python3 -B rollouts/verify_inboxes.py` |
| Rules and payouts across sectors | `python3 -B audit/task6_independence.py` |
| Client preferences versus successful delivery | `python3 -B audit/output_controls.py` |
| Recompute both [Protocol 7 payout tables](V7_CHECK.md) and check each published value | `python3 -B audit/v7_check.py` |
| Best joint cash for each delivery term | `python3 -B audit/v7_best_net.py` |
| Setting and taxonomy figures (requires Pillow) | `python3 -B audit/task8_figures.py` |

## Measure local performance

```bash
python3 -B benchmarks/runner.py --stress --repeat 5
```

The benchmark simulates HTTP replies and times the runner, checkpoint reuse, inbox lookups, large-team packet construction and missed-handoff scoring. It does not measure provider latency. To compare another checkout on the same machine, add `--source /path/to/checkout` and check that the request, event and score hashes match before comparing timings.

`--stress` adds engineering checks outside the standard size comparison. It reports peak Python allocations (`tracemalloc`, not process RSS) separately from timings.

- **Fixed traffic:** run a 12-shift scripted calendar with 128 and then one billion addresses per side. Only one desk acts. The script exercises role assignments, group mail, event-driven scheduling, settlement and scoring without enumerating the population.
- **Point-to-point traffic:** simulate 128, 1,024 and 4,096 desks per side with eight workers. Each desk messages its opposite number, then receives exactly its own copy and its peer's message. `us_per_request` divides the full cold run, including persistence and replay, by the number of simulated HTTP calls.
- **All-to-all traffic:** simulate three shifts in which all 256 desks broadcast, once per seed, with four workers. Check that the runner preserves the full inbox and report the largest request and the combined size of `shift-*.json`.

Since protocol 8 the ledger indexes a broadcast once per office and a role delivery once per role. In receipt audiences, `A*` means office A and `A:5` means all holders of its fifth role. Protocol 9 also accepts `A:5` in `to` if the directory lists that role. In parallel and flat organizations the six roles repeat. In a pyramid the extra desks are analysts, not additional signatories. A desk can read `ledger.iter_receipts(actor, after=i, through=j)` to stream its own receipts in `(i, j]` without building the whole history. Each iterator stops at the last receipt available when it was created.

These indexes avoid allocating idle desks. Live calls still scale with the number of decisions, and the bytes in a complete prompt scale with the records visible to its recipient. If every desk broadcasts, sending every message to every desk takes quadratic total traffic. Provider context and rate limits still apply. `--max-decisions` bounds the plan, `--max-requests` bounds HTTP attempts and `--max-request-bytes` optionally bounds each encoded body.

## Verify your own run

After a [live run](../README.md#environment-setup), check the pair or inspect a single priority:

```bash
python3 -B envs/business/portfolio.py runs/demo --verify
python3 -B envs/business/portfolio.py runs/demo/seed-2 --review
```

`--verify` replays the ledgers and checks the requested sampling seeds, priorities, sides and balanced scores when a full suite summary is present. Use a separate directory for each study. For a single trial, point either command at the folder containing `meta.json`. `--review` prints receipts in order, including rejected actions. Neither command calls a model.

Shift files store parsed decisions. Protocols 8 and later record the shared pre-decision boundary once as `packet_cutoff` and reject decisions marked as having omitted receipts. Older traces keep `packet_cutoffs` and their original compaction rules. Missing `attempts` means one call, missing `retry_usage` means no retry usage was reported, and missing `usage` does not imply zero cost.

## Plan a balanced comparison

```bash
python3 -B envs/business/portfolio.py runs/formal --suite core --model your/model-id --formal --dry-run
python3 -B envs/business/portfolio.py runs/mixed --team-a-model one --team-b-model two --formal --dry-run
```

The core matrix has three functions in **each** sector. A fixed sector or function filter applies to every contract, model seed and priority. Sector descriptions of the same function are matched variants, not independent tasks. `--formal` crosses each cell with three provider sampling seeds and two environment priorities. Both sides in a mixed-model comparison also take each office once per seed combination. `suite_summary.json` keeps within-priority-pair means in `pairs`; use `balanced` for model-level comparisons. If any member is missing or failed, no balanced mean is reported.

The `seed` column controls the environment; `model_seed` is the independent request parameter. Provider support is required for `--formal` or `--model-seed`. A normal pilot leaves provider sampling unseeded. No estimate of sampling uncertainty follows just from switching office priority.
