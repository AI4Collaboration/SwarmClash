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

## Diagnostic observations

- **Resume timing.** The first invocation stopped at one response. The runner reused [A1's decision](seed-1/shift-01.json) exactly once, but `elapsed_s` omitted about 5.31 seconds spent before the checkpoint. An offline clock control lost only the unfinished shift's work, not time saved at a completed shift.
- **Message references.** In [seed 1, shift 2](seed-1/shift-02.json), B2 used `ref` instead of `refs` for visible IDs 36, 69, 76 and 13. Messages 84, 114, 137 and 147 were accepted without the references. The trace preserves the original fields. Changing only those fields to one-element `refs` lists in offline replay restored the links without changing scores.

Two further issues were reproduced **offline only**:

- **Swap attribution.** In a fresh trial of either priority, let A2 book proof and propose a swap while B2 books press. Next shift, A2 releases proof and A3 books it. B2 and A8 each file a memo first, then B2 accepts the swap and A8 requests proof. B owns proof, but the rejection links to A3's pre-swap booking and scores an internal duplicate. Without the swap, A8 succeeds.
- **Packet isolation.** On an in-memory replay of shift 1, editing `bookings` in one desk's `shift_bookings` preview also changes the ledger receipt and another desk's preview. Ordinary request serialization did not mutate either recorded run.
