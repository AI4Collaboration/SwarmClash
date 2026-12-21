# Team-size scaling sweep: Terra and Sol (`m = 1..64`)

This archive records 28 live 12-shift `tech/sales` (`competitive`, `parallel`, private inboxes) trials comparing `openai/gpt-6.1-terra` and `openai/gpt-6.2-sol` across seven team sizes (`m = 1, 2, 4, 8, 16, 32, 64` desks per side, i.e. 2 to 128 total agents) with both execution priorities (`seed-1` and `seed-2`). Runs were executed on OpenRouter with native default reasoning enabled (`effort = null`) and unseeded sampling (`model_seed = null`).

## Main observations

- **Single-agent vs. team cliff (`m = 1` vs. `m >= 2`):** At `m = 1`, `gpt-6.2-sol` delivered Friday with a $1,500 tender (`cash = (4500, 35)`, DWL = $0, 0 failures) on both priorities. Once authority split across teammates (`m >= 2`), Sol flipped to uncompensated Monday delivery (`-1540 / 6000`, 0% Pareto improvement) in 11 of 12 multi-agent trials.
- **Role separation (`m = 4`):** Four desks per side separates Lead, Signatory, Operator, and Accountant with zero role replicas; this is the first size where `gpt-6.2-sol` exhibits multi-agent failure modes (`intra.booking_cycle`, `intra.duplicate_reservation`) and matches `--suite core`'s default team size.
- **Large-swarm collision saturation (`m = 32` vs. `m = 64`):** At `m = 32`, `gpt-6.2-sol` hits synchronous intra-team close collisions (`intra.duplicate_action: 9` on seed 1) and `gpt-6.1-terra` scales to ~4.5M prompt tokens per trial. Pushing to `m = 64` introduces no new failure modes or outcome regimes for either model while nearly tripling total token spend.
- **Resulting standard grid:** Based on these measurements, `--suite scale` sets `TEAM_SIZES = (1, 4, 32)` to span the single-agent baseline, full four-role team (shared with `--suite core`), and saturated large-swarm regime.

## Reproduce

```bash
cd rollouts/terra-sol-scale
sha256sum -c SHA256SUMS
python3 -B verify.py | diff -u results.csv -
```

The [verifier](verify.py) replays all 28 ledgers offline, checks every recorded decision's exact `request_bytes`, `finish_reason`, and receipt history, and reproduces [results.csv](results.csv). Every trial retains all parsed actions, messages, delegates, receipts, token counts, and latencies while excluding API keys, raw endpoint URLs, and raw reasoning traces.
