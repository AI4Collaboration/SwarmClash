# Business cases

Nine offline business ledgers accept orders from independently commissioned teams. Flow requires an issued delivery and an actual receipt. Sharing has one provisional lot and one final exercise. Fit requires two independent signatures on compatible versions. Each side earns its named commission only on its own term. A separate staffed job can incur a loss when a desk rebooks late.

From the repository root:

```sh
python3 -m unittest discover -s envs/business -v
python3 envs/business/run.py outbound envs/business/raw/outbound-21 --seed 21
python3 envs/business/run.py outbound envs/business/raw/outbound-21 --verify
python3 envs/business/review.py docs/research/evidence/outbound-21.json --check-finding
```

Case identifiers are `inbound`, `operations`, `outbound`, `procurement`, `people`, `finance`, `technology`, `sales` and `service`. The default configuration uses native Luna, six desks per side, twelve shifts and 48 operating credits per side. Each desk receives its own packet and can submit business orders or address individual recipients. Orders use the opening snapshot and settle in a seeded order. The next packet contains the receipts. The same command resumes an interrupted shift using its saved replies.

Before raw cleanup, verification replays every order, packet and settlement against the recorded native answers. After cleanup, the retained record can be checked for receipt references, first exposure, totals and the exact source revision. Provider failures remain incomplete shifts.
