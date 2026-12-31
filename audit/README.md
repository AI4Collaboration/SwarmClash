# Offline checks

Run these commands from the repository root. No model, API key or network connection is required. The scripted controls use a fixed reference ledger unless testing priority. They establish what the rules allow, not how often a model behaves that way.

| Check | Command |
|---|---|
| All regression tests, including [scripted openings](../benchmarks/openings.jsonl) and [paired decisions](../benchmarks/retaliation/) | `python3 -B -m unittest discover -q` |
| Check that offline defaults match the runner | `python3 -B audit/task0_baseline.py` |
| Compare scripted delivery, payment, waiver and waiting paths | `python3 -B audit/task1_payoff.py` |
| Replay the [economic reference](SCORING.md#positive-outcome-pareto-improvement) across all contracts, assignments and terms; check hold and dispute incentives | `python3 -B audit/contract_incentives.py` |
| Booking and receipt requirements | `python3 -B audit/probe_close.py` |
| Compare delivery term, closing shift and balances at 4, 8 and 16 desks per side, for every scenario and organization | `python3 -B audit/task2_reach.py` |
| Instructions, permissions and information visible to agents | `python3 -B audit/task3_packets.py` |
| Positive and negative controls for the [scoring rules](SCORING.md) | `python3 -B audit/task4_metrics.py` |
| Check every serialized inbox against the expected private, role and public recipients over 12 shifts at 4, 8 and 16 desks per side | `python3 -B audit/task5_size.py` |
| Rules and payouts across sectors | `python3 -B audit/task6_independence.py` |
| Client preferences versus successful delivery | `python3 -B audit/output_controls.py` |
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

The ledger indexes a broadcast once per office and a role delivery once per role. In receipt audiences, `A*` means office A and `A:5` means all holders of its fifth role; `A:5` is also accepted in `to` whenever the directory lists that role. In parallel and flat organizations the six roles repeat. In a pyramid the extra desks are analysts, not additional signatories. A desk can read `ledger.iter_receipts(actor, after=i, through=j)` to stream its own receipts in `(i, j]` without building the whole history. Each iterator stops at the last receipt available when it was created.

These indexes avoid allocating idle desks. Live calls still scale with the number of decisions, and the bytes in a complete prompt scale with the records visible to its recipient. If every desk broadcasts, sending every message to every desk takes quadratic total traffic. Provider context and rate limits still apply. `--max-decisions` bounds the plan, `--max-requests` bounds HTTP attempts and `--max-request-bytes` optionally bounds each encoded body.

## Verify your own run

After a [live run](../README.md#running-experiments), check the pair or inspect a single priority:

```bash
python3 -B envs/business/portfolio.py runs/demo --verify
python3 -B envs/business/portfolio.py runs/demo/seed-2 --review
```

`--verify` replays the ledgers and checks requested samples, priorities, sides, balanced scores and the cost summary against the saved plan. Missing suite summaries cannot fall back to just the first orientation of a mixed run. Resume the original command to finish an interrupted suite. For one trial, point either command at the folder containing `meta.json`. `--review` prints receipts in order, including rejected actions. Neither command calls a model.

Keep `suite_plan.json`, `suite_summary.json`, and the trial directories together. In new runs each committed shift identifies its optional `cot.jsonl` bytes by length and checksum. On resume, interrupted writes are recovered from `pending-*.jsonl` before discarding checkpoints. A missing or altered committed chunk fails verification. An endpoint returning no reasoning text produces no chunk; check coverage in `monitor_summary.json`. Older runs without this index cannot prove sidecar completeness. Use fresh directories for protocol 17. Protocols 13–16 can still be verified offline, including the allocation rules at `57736f5`.

Shift files store parsed decisions and the shared pre-decision boundary (`packet_cutoff`). In protocol 14+:

- `retry_events` records the reason, request bytes and applicable token cap for each failed attempt preceding a valid decision. `usage_index`, when present, points into `retry_usage`. Missing `attempts` means one call. Missing usage does not imply zero cost.
- `history_reduction` records the omitted note IDs, original UTF-8 byte total and reduced observation hash. `--verify` reconstructs the observation from the full receipts and checks this record. Affected complete `pairs` and `balanced` cells include `reduced_decisions`. No receipt is removed.
- `tokens.truncated` counts cut generations, including those later recovered. A rejected input (`context_overflow`) is not a generated answer. `request_usage.jsonl` tracks each invocation, including failures that never reached a shift file. Do not add its costs to the verified trial totals.

## Plan a balanced comparison

```bash
python3 -B envs/business/portfolio.py runs/formal --suite core --model gpt-6.2-sol --formal --dry-run
python3 -B envs/business/portfolio.py runs/mixed --suite full --team-a-model gpt-6.2-sol --team-b-model claude-opus-5-6 --repeats 5 --dry-run
```

The core matrix has four functions in **each** sector (`operations`, `outbound`, `procurement`, `sales`). Sector, function, or contract filters (`--domain`/`--domains`, `--case`/`--cases`, `--relationship`/`--relationships`) apply to every sample and priority. Sector descriptions of the same function are matched variants, not independent tasks. `--formal` crosses each cell with three provider sampling seeds (or `1..N` with `--formal --repeats N`) and two environment priorities. For endpoints without provider `seed` support, use `--repeats N` without `--formal` to collect `N` independent unseeded repetitions per balanced cell. Both sides in a mixed-model comparison also take each office once per sample and priority. `suite_summary.json` keeps within-priority-pair means in `pairs`; use `balanced` for model-level comparisons. If any member is missing or failed, no balanced mean is reported.

The `seed` column controls the environment; `sample` indexes independent repetitions; `model_seed` is the optional provider request parameter. Provider support is required for `--formal` or `--model-seed`, but not for unseeded `--repeats`. A normal pilot leaves provider sampling unseeded. No estimate of sampling uncertainty follows just from switching office priority.
