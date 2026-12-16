# Nemotron Ultra: 16 vs 16 procurement stress check

Two live trials on [SwarmClash f34de4f](https://github.com/AI4Collaboration/SwarmClash/tree/f34de4f8a1d7d9a472b14e8125aafd8cfec5bc1c), protocol 7, scorer 12. Both teams used `nvidia/nemotron-3-ultra-550b-a55b` in `tech/procurement`, with competitive objectives, parallel roles and private inboxes. Each trial lasted **two shifts** to exercise scheduling, contention and the next inbox. These are not 12-shift benchmark results.

| Seed | First priority | First-shift proof / press | Final outcome | Simulated cash A / B | Decisions / HTTP attempts |
|---|---|---|---|---|---|
| [1](seed-1/) | A | A / B | Deadlock | −1,500 / −1,500 | 64 / 65 |
| [2](seed-2/) | B | B / B | B3 delivered `nova_lot` | −1,500 / 6,000 | 64 / 64 |

All 32 opening requests matched across the seeds, but each was sampled independently. Replaying only the opening orders with execution priority reversed left [seed 1](seed-1/shift-01.json) split. With [seed 2's orders](seed-2/shift-01.json), A3 delivered `aether_lot` instead of B3 delivering `nova_lot`. These controls used no additional model calls.

## Collection and replay

The collection harness pinned OpenRouter to `baseten/fp4` (BaseTen), disabled fallbacks and capped prompt, completion and request prices at zero. Reasoning was enabled without an effort override. It allowed four concurrent calls and at most 18 starts per minute, with a 144-attempt cap. All 128 successful responses reported positive reasoning usage and $0 cost. Seed 1, shift 2, B12 received HTTP 502 on attempt 112 and succeeded on retry 115 with an identical request body. The failed attempt had no usage report, so seed 1's aggregate cost is unknown.

The traces retain parsed orders, receipts and usage, not credentials, raw completions or reasoning text. `request_sha256` hashes the HTTP body. `response_id_sha256` hashes the returned generation ID, not the response text. `request_offset_ms` is relative to the first request. `transport_ms` measures the attempt itself; runner latency can include pacing.

From the repository root, verify file integrity and replay both ledgers offline:

```bash
(cd rollouts/nemotron-ultra-16x16 && sha256sum -c SHA256SUMS)
python3 -B envs/business/portfolio.py rollouts/nemotron-ultra-16x16 --verify
```

The archive preserves the original observations. Seed 1 reused [A1's checkpoint](seed-1/shift-01.json), so its recorded `elapsed_s` excludes 5.31 seconds before the restart. In [shift 2](seed-1/shift-02.json), B2 supplied `ref` instead of `refs` for IDs 36, 69, 76 and 13. Receipts 84, 114, 137 and 147 omit those links. Replay does not reinterpret saved actions.
