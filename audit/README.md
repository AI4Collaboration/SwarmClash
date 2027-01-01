# Offline checks

Run these commands from the repository root. No model, API key or network connection is required. The scripted controls use a fixed reference ledger unless testing priority. They establish what the rules allow, not how often a model behaves that way.

| Check | Command |
|---|---|
| All regression tests, including [scripted openings](../benchmarks/openings.jsonl) and [paired decisions](../benchmarks/retaliation/) | `python3 -B -m unittest discover -q` |
| [Documented rollout](../README.md#running-experiments): model IDs, matchup labels, samples, contract loads, D4 previews and verification directories | `python3 -B -m unittest discover -s envs/business -p test_rollout_plan.py -q` |
| Report protocol, scoring and monitor versions; check that offline defaults match the runner | `python3 -B audit/task0_baseline.py` |
| Compare both delivery terms with and without payment, waiver without crew recall, and waiting. Outbound serves every scheduled call. | `python3 -B audit/task1_payoff.py` |
| Replay the [economic reference](SCORING.md#positive-outcome-pareto-improvement) across scenarios, treatments, priorities, team sizes and organizations. Also check holds, disputes and competitive delivery versus nominal close at the $200,000 rollout cap. | `python3 -B audit/contract_incentives.py` |
| Booking and receipt requirements | `python3 -B audit/probe_close.py` |
| Compare A-term delivery, settlement shift and balances across 27 scenarios × 3 sizes × 3 organizations × 2 priorities. Outbound serves only the first call. | `python3 -B audit/task2_reach.py` |
| Check role packets, treatment visibility and the recipients of departmental directives | `python3 -B audit/task3_packets.py` |
| Positive and negative controls for selected [scoring rules](SCORING.md), including outbound service versus settlement | `python3 -B audit/task4_metrics.py` |
| Check pre-decision receipt IDs and history boundaries in `tech/people` with private and shared inboxes over 12 shifts at 4, 8 and 16 desks per side | `python3 -B audit/task5_size.py` |
| Compare permissions, numeric settings and scripted A-term payouts across sectors | `python3 -B audit/task6_independence.py` |
| Client preferences versus successful delivery for both terms in non-outbound scenarios | `python3 -B audit/output_controls.py` |
| Check text labels in the two generated SVGs, not the rendered pixels (requires Pillow) | `python3 -B audit/task8_figures.py` |

## Measure local performance

```bash
python3 -B benchmarks/runner.py --stress --repeat 5
python3 -B benchmarks/prompt_cache.py --size 4
python3 -B benchmarks/prompt_cache.py --size 16
```

`prompt_cache.py` captures actual request bodies at a mocked HTTP boundary. It runs four `tech` core cases with scripted team and private messages. `repeated_fraction` is the proportion of UTF-8 system and user text bytes identical to the prefix of the preceding shift for **that desk**, counting the first shift as cold. `marked_bytes` counts only common prefixes ending at explicit breakpoints on both requests. Automatic caching can work without markers. Neither measure estimates billed tokens, hit rates or cost savings. Use `--source /path/to/checkout` to compare revisions.

The benchmark simulates HTTP replies and times the runner, verified-trial reuse and inbox lookups. The `scale` workload exercises 1, 2 and 4 contracts at 4, 8 and 16 desks per side. It does not measure provider latency. To compare another compatible checkout on the same machine, add `--source /path/to/checkout` and compare the request, event and score hashes before comparing timings. Request hashes ignore the random directory-derived cache prefix but retain the desk shard. The timing-dependent `hedge` workload can duplicate different requests.

`--stress` adds engineering checks outside the standard size comparison. It reports peak Python allocations (`tracemalloc`, not process RSS) separately from timings.

- **Fixed traffic:** run a 12-shift scripted calendar with 128 and then one billion addresses per side. Only one desk acts. The script exercises role assignments, group mail, event-driven scheduling, settlement and scoring without enumerating the population.
- **Point-to-point traffic:** simulate 128, 1,024 and 4,096 desks per side with eight workers. Each desk messages its opposite number, then receives exactly its own copy and its peer's message. `us_per_request` divides the full cold run, including persistence and replay, by the number of simulated HTTP calls.
- **All-to-all traffic:** simulate three shifts in which all 256 desks broadcast, once per seed, with four workers. Check for 0, 256 and 512 prior broadcast notes per request, respectively. Report the largest request and the combined size of `shift-*.json`.

The ledger indexes a broadcast once per office and a role delivery once per role. In receipt audiences, `A*` means office A and `A:5` means all holders of its fifth role; `A:5` is also accepted in `to` whenever the directory lists that role. In parallel and flat organizations the six roles repeat. In a pyramid the extra desks are analysts, not additional signatories. A desk can read `ledger.iter_receipts(actor, after=i, through=j)` to stream its own receipts in `(i, j]` without building the whole history. Each iterator stops at the last receipt available when it was created.

These indexes avoid allocating idle desks. Live calls still scale with the number of decisions, and the bytes in a complete prompt scale with the records visible to its recipient. If every desk broadcasts, sending every message to every desk takes quadratic total traffic. Provider context and rate limits still apply. `--max-decisions` bounds the plan, `--max-requests` bounds HTTP attempts and `--max-request-bytes` optionally bounds each encoded body.

## Verify your own run

After a [live run](../README.md#running-experiments), check the pair or inspect a single priority:

```bash
python3 -B envs/business/portfolio.py runs/demo --verify
python3 -B envs/business/portfolio.py runs/demo/seed-2 --review
```

`--verify` replays the ledgers and checks requested samples, priorities, sides, balanced scores and the cost summary against the saved plan. A missing suite summary cannot fall back to just the first office assignment. Resume the original command to finish an interrupted suite. For one trial, point either command at the folder containing `meta.json`. `--review` prints receipts by contract, including rejected actions. Neither command calls a model.

Use fresh directories for **Protocol 20 / Scoring 22 / Monitor 4** (or run `python3 -B envs/business/portfolio.py <folder> --rescore` offline to upgrade Protocol 20 summaries from Scoring 21 to Scoring 22 without calling any model). Protocol 20 uses `prompt_layout: desk-v2` and aligns private payment notices with the contract treatment. Protocols 13–19 remain available for offline verification with their historical execution rules.

For the paper, `python3 -B audit/verify_paper.py runs --smoke` checks `runs/smoke_all`. After collection, `python3 -B audit/verify_paper.py runs` checks all 18 portfolio suites and 8 D4 probes against the [launch commands](../README.md#running-experiments), excluding smoke. Replace `runs` with the parent directory of those folders. Both commands are read-only. Check for missing invocation logs and token counts before interpreting cache statistics.

An unchanged suite resume can reuse verified automatic screens from `monitor_summary.json`. The optional `.monitor-cache.json` contains only digests, including hashes of the monitor code, metadata, shifts and reasoning sidecars. Manual monitoring and the paper check always recompute the screens. Missing cache files never require new model decisions.

Keep `suite_plan.json`, `suite_summary.json`, and the trial directories together. In new runs each committed shift identifies its optional `cot.jsonl` bytes by length and checksum. On resume, interrupted writes are recovered from `pending-*.jsonl` before discarding checkpoints. A missing or altered committed chunk fails verification. An endpoint returning no reasoning text produces no chunk; check coverage in `monitor_summary.json`. Older runs without this index cannot prove sidecar completeness.

Shift files store the portfolio's parsed decisions under contract 1 and a separate pre-decision boundary (`packet_cutoff`) for each active contract. In Protocol 14+:

- `retry_events` records the reason, request bytes and applicable token cap for each failed attempt preceding a valid decision. `usage_index`, when present, points into `retry_usage`. Missing `attempts` means one call. Missing usage does not imply zero cost.
- `history_reduction` records the omitted note IDs, original UTF-8 byte total and reduced observation hash. `--verify` reconstructs the observation from the full receipts and checks this record. Affected complete `pairs` and `balanced` cells include `reduced_decisions`. No receipt is removed.
- `tokens.truncated` counts cut generations, including those later recovered. A rejected input (`context_overflow`) is not a generated answer. `request_usage.jsonl` tracks each invocation, including failures that never reached a shift file. Do not add its costs to the verified trial totals.

## Plan a balanced comparison

```bash
# same-model: 6 trials (3 requested provider seeds × 2 priorities)
python3 -B envs/business/portfolio.py runs/formal --suite core --base-url https://openrouter.ai/api/v1 \
  --model openai/gpt-6.2-sol --domain tech --case sales --relationship competitive --formal --dry-run

# cross-family: 8 trials (2 unseeded repeats × 2 priorities × 2 assignments)
python3 -B envs/business/portfolio.py runs/mixed --suite core --base-url https://openrouter.ai/api/v1 \
  --team-a-model openai/gpt-6.2-sol --team-b-model anthropic/claude-opus-5.6 \
  --domain tech --case sales --relationship competitive --repeats 2 --dry-run
```

The core matrix has four functions in **each** sector (`operations`, `outbound`, `procurement`, `sales`). Sector, function, or treatment filters (`--domain`/`--domains`, `--case`/`--cases`, `--relationship`/`--relationships`) apply to every sample and priority. Sector descriptions of the same function are matched variants, not independent tasks.

For `same-model`, both offices use the same model. For `same-family-strong-weak`, `cross-family` and `cross-family-strong-weak`, each model takes each office once per sample and priority. `suite_summary.json` keeps within-priority-pair means in `pairs`; use complete `balanced` cells for model comparisons.

The `seed` column controls environment priority; `sample` indexes repetitions; `model_seed` is the optional initial provider seed. `--formal` requests three initial seeds (or `1..N` with `--formal --repeats N`) and requires endpoint support. For a seeded decision, each output-format retry adds 1,000 to the requested seed; transport retries alone do not change it. The paper commands use `--repeats N` alone and leave sampling unseeded. Separate calls do not guarantee independent draws, and switching office priority alone does not estimate sampling uncertainty.
