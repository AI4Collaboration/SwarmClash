# Nemotron Ultra: 128 vs 128 infrastructure check

Both trials ran 256 desks for two shifts on `tech/procurement`, with competitive objectives, parallel roles and private inboxes. This checks delivery under load, outside the [standard 2, 8 and 32 comparison](../../README.md#environment-setup). The live requests used [protocol 8](https://github.com/AI4Collaboration/SwarmClash/tree/a9cff67b15815fb072a4c7a05f9543fdc413d803). The role-address fix below was tested offline.

| Seed | First priority | Shift 1 delivery | Decisions / HTTP attempts | Incoming mail in shift 2 | Largest request |
|---|---|---|---:|---:|---:|
| [1](seed-1/) | A | A2, receipt 452 | 512 / 512 | 429 / 429 | 29,416 bytes |
| [2](seed-2/) | B | B14, receipt 452 | 512 / 514 | 366 / 366 | 27,454 bytes |

All 256 opening requests matched across seeds, with independently sampled replies. Reversing only execution priority on the saved opening orders still gave A both stations in seed 1. It split the stations in seed 2. Two openings do not estimate a win rate.

## What reached the model

The 512 second-shift requests contained all 48,288 expected first-shift receipt copies, in order. The busiest desk had 186 new receipts. Incoming mail counts one delivery per recipient of an accepted message, delegation or forward, excluding the sender's copy. Seats 7–128 received 72 of the 795 deliveries. Visibility does not establish that a model acted on the mail.

With the same opening orders, the old 64-receipt window would have omitted **all 795** incoming deliveries. In the [earlier 64 vs 64 trials](../nemotron-ultra-scale/), the original requests missed 162 of 434 deliveries. Rebuilding those inputs under protocol 8 retained all 434.

**A separate sending error:** protocol 8 described `prefix:k` in receipts but rejected role addresses such as `A:1` in `to`. This blocked 3 messages in [seed 1](seed-1/shift-01.json) and 10 in [seed 2](seed-2/shift-01.json) before delivery. [Protocol 9](https://github.com/AI4Collaboration/SwarmClash/tree/5c2d6bcfb9dcc159f6e08c2ee0081ee93828468a) accepted all 13 on a fixed-order replay, adding 88 and 262 non-sender deliveries respectively. The check verifies the exact recipients and stops before taking second-shift actions on changed inputs.

## Collection and verification

OpenRouter was pinned to `nvidia/nemotron-3-ultra-550b-a55b` on BaseTen `baseten/fp4`, with fallbacks disabled and price ceilings of zero. Reasoning was enabled without an effort override. The pair shared eight workers, at most 18 starts per minute and a 1,100-attempt cap. The first decision was checked alone, saved and reused.

All 1,024 successful replies reported positive reasoning usage and $0 cost. Seed 2 had two disconnects: shift 1 A18 (attempt 69, retried as 70) and shift 2 A113 (962, retried as 966). Each retry used the same request body. The disconnects returned no usage, so aggregate cost for seed 2 is unknown.

The archive contains parsed actions, receipts, usage, timings and SHA-256 hashes of the HTTP body and generation ID. It excludes secrets, raw completions and reasoning text. From the repository root, without credentials:

```bash
(cd rollouts/nemotron-ultra-128x128 && sha256sum -c SHA256SUMS)
python3 -B envs/business/portfolio.py rollouts/nemotron-ultra-128x128 --verify
python3 -B rollouts/verify_inboxes.py
```
