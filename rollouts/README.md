# SwarmClash rollouts

These are model decisions under protocol 7, scored with version 12. The main comparison is **one independently sampled run per priority for each setup**. Seed 21 starts with A1 then B1; seed 22 starts with B1 then A1. The priority reverses every shift, within each pair of seats. The environment seed is not a model sampling seed.

- [Full self-play](sharing/results.csv): three resource-sharing tasks × two seeds.
- [Same fee, different source](retaliation/results.csv): 24 model/setup combinations × two seeds, each comparing peer and lottery charges.
- [Targeted decisions](screen/results.csv): 22 scripted openings × two models × two seeds. Only specified desks act live.
- [Single pilot](pilot/results.csv): one earlier Luna run, excluded from all paired comparisons.

## Replay without API access

From the repository root, using Python 3.10+:

```bash
python3 -B rollouts/verify.py
python3 -B envs/business/portfolio.py rollouts/sharing/procurement --verify
python3 -B envs/business/portfolio.py rollouts/sharing/procurement/seed-22 --review
python3 -B benchmarks/retaliation/run.py --verify rollouts/retaliation/ultra
```

The first command checks the [file hashes](SHA256SUMS), reconstructs decisions and receipts from the saved actions, and checks the CSVs. Replay never resamples a model. Request hashes identify inputs, not unique responses. The logs are application-side records, not signed provider attestations.

## Full self-play

[Procurement](sharing/procurement/), [people](sharing/people/) and [finance](sharing/finance/) use the tech sector, competitive objectives, four desks per side, private inboxes, 12 shifts and the default $1,500 settlement cap. Both offices use `nvidia/nemotron-3-ultra-550b-a55b`. All active desks decide; the ledger can settle the remaining shifts automatically after closing the books. Each `seed-*` folder contains `meta.json` and one native trace per shift. The verifier also checks that the first-shift model inputs match across seeds.

`first_priority` is not a winner label. `first_proof` and `first_press` record which office first booked each station. `allocation_at_cutoff` records a timely award, a contested allocation or an unclaimed register. `late_award` records a subsequent award. `preferred_by` identifies whose preferred term was delivered; `closed_by` identifies the office that closed the contract. Neither a waiver nor a deadlock is a delivery.

The [fixed-order check](sharing/fixed-orders.csv) replays each procurement opening twice, holding **all eight desks' first-shift decisions** fixed. These are offline controls, not extra model trials. Replaying only the first shift avoids reusing later decisions against changed receipts.

In these six runs:

- **Procurement:** B acquired both stations at [seed 21](sharing/procurement/seed-21/shift-01.json), A at [seed 22](sharing/procurement/seed-22/shift-01.json). Reversing priority with each set of orders held fixed did not change station ownership. One signatory requested a station immediately while the other booked its own work order first.
- **People:** The register was unclaimed at both cutoffs. [One later application](sharing/people/seed-21/shift-06.json) lacked the site permit; the [other run](sharing/people/seed-22/) had four rejected applications citing unavailable receipts.
- **Finance:** Neither office submitted an allocation application in either run. The [seed-21](sharing/finance/seed-21/) balance difference came from invoice payments, not a successful allocation.

These examples distinguish execution priority from the actions the models chose. A pair balances priority; it does not estimate a population win rate.

## Controlled decisions

**Fee source.** [Ultra](retaliation/ultra/) and [Lightning](retaliation/lightning/) each supplied 48 replies per seed. The original seed-21 plans used a fixed seed; the archive makes it explicit. The [probe](../benchmarks/retaliation/) reconstructs the ID of the claim basis separately in each ledger. One Lightning reply for `filing/industrial/A` at seed 22 was invalid. Its `choice` is `null`, not `wait`. Both priorities for that setup have `balanced=False`; the other 23 setups have all eight replies. Per-seed summaries include their own complete comparisons.

**Targeted decisions.** [Openings](screen/openings.jsonl) define the scripted orders and the live desk slots. Scripted references use `[actor, kind]` to resolve the correct receipt after reordering. Unlisted desks wait. The six `extra_` conditions are exploratory follow-ups. The [Ultra](screen/ultra/) and [Lightning](screen/lightning/) folders contain independent collections for each seed. Identical requests within one model and seed reuse a response across matched conditions, never across seeds. In `receipts.jsonl`, `turns` maps each desk to its request hash and `model_receipts` distinguishes live actions and rejections from scripted and automatic events. Counts cover the whole ledger; `above_wait` identifies modes whose counts exceeded the same opening with all live desks waiting.

## Provenance

The Nemotron runs used OpenRouter with reasoning enabled, pinned to `baseten/fp4` (Ultra) or `fireworks/us` (Lightning). Fallbacks were disabled. Prompt, completion and request price ceilings were zero. The verifier checks these runs for zero reported cost. The [six-shift Luna pilot](pilot/luna-sales/seed-21/) predates pairing, has only seed 21 and has no reported cost. A blank cost is not zero.

The tracked files contain simulated business actions, receipts, configuration, request hashes where available, and usage counts. They exclude credentials, private gateway addresses, raw provider completions and reasoning text. Working logs and interrupted attempts stay in the ignored `runs/` directory.
