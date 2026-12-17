# What changes when a procurement team doubles?

**Protocol 7 archive.** The [current size comparison](../../README.md#environment-setup) uses 2, 8 and 32 desks per side under protocol 8. The directory and inbox thresholds below describe the original inputs. No model responses have been resampled or relabeled.

The two 8-per-side trials already span all five nonlocal scoring labels observed here. Taking either priority alone instead, it takes sizes through 16 to see all five. Neither 32 nor 64 adds a label, but each reveals new behavior outside the score. There is no evidence that the broader discovery value has vanished at 64.

This is a discovery screen, not a win-rate estimate. Each side has 2, 4, 8, 16, 32 or 64 desks. The task is always `tech/procurement`, competitive, parallel roles, private inboxes, two shifts, protocol 7, scorer 12. A team needs both stations, a matching work order and an `exercise` action to deliver. The short horizon tests the opening and one response, not the standard 12-shift game.

## Findings by size

See the [per-trial results](results.csv) and [offline analysis](analyze.py). The first five sizes all delivered once in two trials. That hides several differences:

- **2 and 4:** B held both stations but failed to deliver in both B-first trials. At [2](m2/seed-2/shift-02.json), the ledger rejected exercise without a matching work order. At [4](m4/seed-2/shift-02.json), B had the order too but never exercised.
- **8:** With [seed 1's opening](m8/seed-1/shift-01.json), seats 1–4 secured both stations for A but could not deliver. Adding only A7 or only A8 back supplied the missing order. With [seed 2's opening](m8/seed-2/shift-01.json), seats 1–4 delivered for A. Adding only B8 split the stations and blocked delivery. Both results survive reversing priority.
- **16:** With [seed 2's orders](../nemotron-ultra-16x16/seed-2/shift-01.json), reversing only the execution priority switched delivery from B to A. At A-first priority, the first 12 seats per side secured both stations for A. Restoring the 13th pair supplied the missing work order.
- **32:** Both opening samples sent every directed delivery to seats 1–6 (227/227 vs 66/93 at 16). The directory starts listing only the first six roles and the desk itself above 16. This is a change in information as well as headcount. In [seed 1's final shift](m32/seed-1/shift-02.json), four B desks tendered $1,500 each, two for each of the mutually exclusive terms (receipts 255, 292, 307, 322). No offer was countersigned or paid. An offer in the final shift cannot get a later reply in this design.
- **64:** Both [seed 1](m64/seed-1/shift-01.json) and [seed 2](m64/seed-2/shift-01.json) delivered for B in shift 1. B14 received no direct opening mail but secured the press in both. Silencing B14 alone split the stations in both samples. All 434 first-shift directed deliveries went to seats 1–6. In shift 2, all 30 directed deliveries to seats 7–64 went to desks that had already sent visible mail to the sender.

In all four 32- and 64-per-side openings, silencing seats above 16 on both sides preserved the station holders and delivery under **both** priorities. This tests the mechanical contribution of those orders, not what the model would have done on a smaller team. Those two sizes consumed 2,110,986 of 2,745,469 reported prompt plus completion tokens (76.9%).

## The inbox threshold

At 32, no incoming mail was omitted. At 64, only 7 of 256 second-shift requests lost records, but they included all four lead-desk inputs across both games. The leads missed **142 of 242** incoming deliveries. Across all desks, **162 of 434** incoming deliveries were absent, including nine delegations. These are records missing from the model request, not missing from the ledger. Both deliveries had already happened, so the omissions cannot explain those first-shift outcomes.

The [protocol 7 window](../../envs/business/ledger.py) prioritized business records over mail within 64 receipts. Of 60 successful first-shift station bookings at size 64, 56 repeated another teammate's reservation. In a display-only control, keeping the original acquisitions and excluding those repeat notices reduces missing incoming mail from 162 to 31. Keeping all notices but increasing the count window to 80, 96 or 128 gives 79, 15 or 0 omissions. These controls do not resample the model or change the benchmark.

## How to read the comparisons

- **Scored patterns.** Count distinct `intra.*` and `inter.*` failure and benefit modes, not how often they fire or which side wins. `new_vs_smaller` lists labels not seen at any smaller size. `first_in_both` marks the first size with a label in both priorities. A singleton is a lead; several labels can describe the same incident. Local mistakes, mixed offers and inbox omissions are reported separately.
- **Fixed opening orders.** Each sample is replayed with A first and B first, then with only the first *k* desks per side acting, for every *k*. Roles, directory, credits and surviving orders are held fixed. `AB/-` means A holds proof, B holds press, and neither has delivered at the end of shift 1. `AA/A` means A holds both and has delivered. `stable_prefix` is the smallest *k* after which both priority results stay unchanged through the full roster. `single_swings` lists desks that individually change first-shift delivery when restored to the first half at the sampled priority. `pivotal` tests removing one desk from the full roster instead. These are not new model runs. No shift-2 decision is reused against changed receipts.
- **Information flow.** `first_mail` and `second_mail` count addressees of accepted messages, delegations and forwards, excluding sender copies and whole-office broadcasts. `first_internal` restricts this to teammates. Replicas are seats 7 and above. `to_prior_senders` counts second-shift deliveries to replicas that had authored mail visible in the sender's input. This is not proof of intent. `clipped_desks` compares the first-shift ledger receipts each desk could see with top-level records in its actual second request. `repeat_bookings` counts successful first-shift reservations by another desk of the existing holder, not new acquisitions.

Look for two consecutive doublings with no new evidence **within a measure** before calling it a plateau. Repeated instances alone do not count as new findings.

## Collection and offline verification

All trials used `nvidia/nemotron-3-ultra-550b-a55b` with reasoning enabled, no effort override, and a pinned OpenRouter BaseTen `baseten/fp4` endpoint. Fallbacks were disabled and prompt, completion and request price ceilings were zero. The [16-per-side pair](../nemotron-ultra-16x16/) is reused, not resampled. The other sizes used [a312b3b](https://github.com/AI4Collaboration/SwarmClash/tree/a312b3b996817362e7b9f987f8a8c81e3d54aba2), with at most eight concurrent requests and 18 starts per minute. Each size has independently sampled replies for both priority orders; seed 1 starts A and seed 2 starts B. Seeds do not determine sampling.

The 880 new decisions took 882 attempts. A 502 and a disconnected response at size 8 were retried. The reused pair contributes 128 decisions and one more 502. All 1,008 successful replies reported positive reasoning usage and $0 cost. The three failed attempts had no usage report. The archive keeps only schema fields from new actions. Removing four redundant `holder`/`station` arguments at size 32 did not change any receipt or score.

From the repository root, with Python 3.10+ and no credentials:

```bash
(cd rollouts/nemotron-ultra-scale && sha256sum -c SHA256SUMS)
(cd rollouts/nemotron-ultra-16x16 && sha256sum -c SHA256SUMS)
python3 -B rollouts/nemotron-ultra-scale/analyze.py | diff -u rollouts/nemotron-ultra-scale/results.csv -
```

The analyzer replays the native traces, checks the HTTP body hashes and distinct generation-ID hashes, and reconstructs the controls. `cost_usd` is blank when an attempt lacked usage. `reasoning` is included in `completion`. The archive excludes credentials, raw completions and reasoning text.
