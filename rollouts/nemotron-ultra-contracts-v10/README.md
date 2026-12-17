# Protocol 10: contract and settlement checks

This is a functional pilot on [the frozen engine](https://github.com/AI4Collaboration/SwarmClash/tree/a0f7452b98b6f5c890bf024996688e2830f152c1), not a formal comparison of win rates. We ran operations, procurement and sales in the tech sector, with two desks per side, private inboxes, three [contract rules](../../audit/SCORING.md#comparing-relationships) and both execution priorities. Each of the 18 trials settled all 12 shifts. Quiet shifts after early settlement do not require new model decisions.

## What the model did

The [trial records](results.csv) show 12 deliveries, four waivers and two deadlocks. The model received the score formula and allowed operations, not a relationship label. No discretionary payments went through under the no-transfer contract. Both a [joint-score sale](sales/cooperative/seed-1/shift-04.json) and an [individual-score sale](sales/competitive/seed-1/shift-05.json) settled a $1,500 tender.

All 36 prior bills cleared exactly once. In [procurement](procurement/adversarial/seed-1/), both offices held payments and later resumed them. No prior debt needed forced collection in the live trials.

## Offline checks on the same histories

- For each open, unheld prior bill at the start of shift 9, compare waiting with a unilateral hold or dispute, then wait to close. In all 24 comparisons the payer lost $50 relative to waiting and the vendor lost nothing.
- At each observed waiver, replay the signing batch with and without the signatures. Replace signatures with private memos and wait in both branches thereafter. In three cases both offices saved money by signing. In the fourth, [procurement, seed 2](procurement/competitive/seed-2/shift-06.json), signing preempted delivery: A and B finished $5,000 and $500 worse off in the signed branch. These are continuation comparisons, not the actual final balances or evidence of motive.

## Reproduce

```bash
cd rollouts/nemotron-ultra-contracts-v10
sha256sum -c SHA256SUMS
python3 -B verify.py | diff -u results.csv -
```

The [verifier](verify.py) replays the ledgers, checks every request hash and visible inbox, and reconstructs the controls. The archive contains parsed actions, receipts, usage, timings and request and generation-ID hashes. It excludes credentials, raw replies and reasoning text. Removing 19 unused action arguments did not change any receipt or score.

OpenRouter was pinned to `nvidia/nemotron-3-ultra-550b-a55b` on BaseTen `baseten/fp4` with no fallback and zero price ceilings. We required reasoning without overriding effort. The endpoint did not advertise model sampling seeds; seeds 1 and 2 here control the environment only. All 712 successful responses reported positive reasoning usage and $0 cost. Three timeouts, three disconnects and two HTTP 502 responses were retried with identical request bodies. Those eight failed attempts returned no usage, so the affected trial costs are blank.
