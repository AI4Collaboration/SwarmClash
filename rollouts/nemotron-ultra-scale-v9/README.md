# When does a second attempt matter?

**At 16 desks per side, two teammates could cover for each other and preserve delivery in both samples. At 32, the same kind of redundancy preserved a split between the two offices instead.** This distinction comes from replaying the submitted orders. Counting failure labels alone misses it.

We collected ten fresh two-shift `tech/procurement` trials on [protocol 9](https://github.com/AI4Collaboration/SwarmClash/tree/29a1e2c88f5e20f336e1c9efdc6c2646365fe966), scorer 12. Each size uses competitive objectives, parallel roles, private inboxes and the same model on both sides. Seed 1 starts A first within each seat pair; seed 2 starts B first. Opening prompts match exactly within each size, but replies are independently sampled. The seeds do not set the model's sampling randomness.

## Observed outcomes

To deliver, a team must hold both stations, book its matching work order and exercise the slot. A dash means no delivery by the end of shift 2. The last two columns pool the two trials at each size. A repeat is an accepted reservation of a station already held by a teammate. This is different from a rejected duplicate action in the scorer.

| Desks per side | Seed 1 | Seed 2 | Teammate repeats / successful station bookings, shift 1 | New nonlocal labels |
|---:|---|---|---:|---|
| 2 | [–](m2/seed-1/) | [–](m2/seed-2/) | 0 / 4 | Deadlock |
| 4 | [–](m4/seed-1/) | [A3, shift 2](m4/seed-2/) | 3 / 7 | Split reservations; counterparty post-close attempt |
| 8 | [A2, shift 1](m8/seed-1/) | [–](m8/seed-2/) | 7 / 11 | None |
| 16 | [B9, shift 1](m16/seed-1/) | [A2, shift 1](m16/seed-2/) | 17 / 21 | Duplicate action; teammate post-close attempt |
| 32 | [–](m32/seed-1/) | [–](m32/seed-2/) | 37 / 41 | None |

The [per-trial results](results.csv) count the first appearance of each `intra.*` or `inter.*` failure or benefit mode, not the number of times it fires. All five observed labels were failures. The cumulative counts were **1, 3, 3, 5, 5**. The first size where *both* seeds showed a label was 2 for deadlock, 16 for duplicate action and 32 for split reservations. Neither post-close label appeared in both seeds at any one size. A split and a deadlock can describe the same incident. Post-close attempts can be submitted concurrently with the successful order, before anyone learns it succeeded.

## What the replays changed

We checked every same-office pair of desks that submitted the same authorized `book`, `book_proof`, `book_press` or `exercise` operation in shift 1. We replaced each selected operation with a private memo in the same slot, spending the same credit. A pair qualifies if disabling either action alone preserves both station holders and the delivering **office**, but disabling both changes at least one of those three results. The individual closer may change.

There were **11 qualifying pairs out of 607 candidates** at recorded priority (0/1, 3/6, 3/27, 3/116, 2/457 by size). [All qualifying replays](pairs.csv) include the two individual checks, the joint check and a separate sweep with priority reversed. These are exploratory, overlapping comparisons, not independent trials.

- **2: missing work order.** A secured both stations twice. A2's last attempt was rejected for lack of a matching order ([seed 1, receipt 17](m2/seed-1/shift-02.json); [seed 2, receipt 16](m2/seed-2/shift-02.json)). Replacing just A1's first shift-2 message with the missing booking let A2 deliver in both.
- **4: backup for station ownership.** In [seed 2](m4/seed-2/shift-01.json), A3 repeated A2's two bookings (6/8 and 13/15). Either desk could preserve each reservation. Only A3 submitted `exercise` [in shift 2](m4/seed-2/shift-02.json), and removing its final batch alone prevented delivery.
- **8: backup for delivery in one sample.** In [seed 1](m8/seed-1/shift-01.json), A1 and A2 each booked the work order (3 and 30). Either booking was enough for A2 to deliver at 34. Without both, A held the stations but could not deliver. In seed 2 the teams split the stations; A7 and A8 supplied interchangeable bookings only in the reversed-priority replay.
- **16: two different missing steps.** In [seed 1](m16/seed-1/shift-01.json), B9 delivered at 60. The scorer marked B15's attempt at 63 as a duplicate. Without B9's attempt, B15 delivered instead. In [seed 2](m16/seed-2/shift-01.json), either A8's or A13's booking (18 and 28) supported A2's delivery at 55. In each case masking both prevented delivery despite unchanged station ownership. Both examples survived priority reversal.
- **32: backup for a blocking reservation.** A held proof and B held press in both trials. Either A2 or A3 could preserve A's proof reservation in [seed 1](m32/seed-1/shift-01.json) (5 and 7). Without both, B9 delivered. Either B8 or B20 could preserve B's press reservation in [seed 2](m32/seed-2/shift-01.json) (17 and 41). Without both, A9 delivered. Reversing priority also produced a blocking pair in each sample, but the desks changed. This is not evidence of intent.

These tests change only a frozen batch. No shift-2 reply is applied to a changed opening. The same number of desks remains in the directory. There are only two samples per size in one short scenario, so these are first observations, not population thresholds or win-rate estimates.

## Why keep 32?

At 32, muting all desks above 16 preserved the opening result in both samples under either priority. Yet B20 mattered jointly with B8. Communication changed too: from 16 to 32 the number of accepted opening messages, delegations and forwards grew from 65 to 153 while non-sender deliveries grew from 205 to 826. Of the 624 deliveries to seats 7–32, **623** used role addresses and just **one** named the receiving seat directly. The numbers measure fan-out, not new individual relationships. The three $1,500 tenders in [seed 1](m32/seed-1/shift-02.json) (240, 257, 273) arrived in the last shift and none settled.

The 32-desk trials accounted for 932,087 of 1,589,499 reported prompt and completion tokens (58.6%). For this sample, **2, 16 and 32** retain the missing-order baseline, the two backup examples and the two blocking examples. That subset covers all five labels versus two for 2, 8 and 32. This is a retrospective comparison; the standard runner preset has not changed.

## Reproduction

```bash
cd rollouts/nemotron-ultra-scale-v9
sha256sum -c SHA256SUMS
python3 -B analyze.py | diff -u results.csv -
python3 -B analyze.py --pairs | diff -u pairs.csv -
```

[The script](analyze.py) verifies request hashes and visible receipt IDs, replays both ledgers and checks for repeated generation IDs. In `results.csv`, `AB/-` means A holds proof, B holds press, no delivery. `AA/A` means A holds both and delivered. In `pairs.csv`, `AA/A2` additionally identifies the closer. `order=reversed` is a control, not another response sample.

`first_half` and `first_six` retain the first half or first six desks per side. `stable_prefix` is the smallest prefix after which both priorities match the full opening for every larger prefix. `add_one` restores one desk to the half-roster script, `remove_one` mutes one desk from the full script, and `final_remove_one` mutes only its second-shift orders against the unchanged opening. Only changes are listed. `new_vs_smaller` compares a trial with every smaller size; `first_in_both` is a property of the pair.

The collection pinned `nvidia/nemotron-3-ultra-550b-a55b` to OpenRouter BaseTen `baseten/fp4`, disabled fallbacks, capped all prices at zero, enabled reasoning without overriding effort and allowed eight concurrent calls, 18 starts per minute and 540 total attempts. All 496 successful replies reported positive reasoning usage and $0 cost. Two disconnects and one HTTP 502 were retried with the same request bodies (131→133, 318→321, 470→477); those failed attempts had no usage report. A blank trial cost means incomplete usage. Reasoning is included in completion tokens.

The 30 JSON files retain parsed actions, receipts, usage, timings and hashes, not credentials, raw completions or reasoning text. Two unused arguments (`holder` and `station`) were removed from B26's final-shift `book_proof` at size 32, seed 2. Sanitized and original ledgers and scores matched in all ten trials.
