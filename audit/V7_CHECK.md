# Protocol 7: payment and delivery checks

Protocol 7 raises the per-offer limit and the default total settlement limit from $500 to $1,500 per office. It also states the inbound and outbound stakes in the agents' instructions. The [archived pilot](../results/ultra-tech-sales/) still replays under protocol 6. The [scoring version](SCORING.md) is independent of the protocol.

Run these scripted checks from the repository root. Neither calls a model.

```bash
python3 -B audit/v7_check.py
python3 -B audit/v7_best_net.py
```

The tables use the industrial scenarios, four agents per side, competitive instructions, 12 shifts and seed 21. All amounts are simulated dollars.

## Joint cash by delivery term

`dwl` measures the gap to the best joint net across terms. `dwl_term` measures the gap for the term actually delivered. For waiver, deadlock or outbound, both use the overall frontier.

| Case | A-term net | dwl | dwl_term | B-term net | dwl | dwl_term |
|---|---:|---:|---:|---:|---:|---:|
| inbound | 4620 | 0 | 0 | 4620 | 0 | 0 |
| operations | 4620 | 0 | 0 | 3800 | 820 | 120 |
| procurement | 4500 | 0 | 0 | 4500 | 0 | 0 |
| people | 4500 | 0 | 0 | 4500 | 0 | 0 |
| finance | 4500 | 0 | 0 | 4500 | 0 | 0 |
| technology | 4250 | 0 | 0 | 4250 | 0 | 0 |
| sales | 4535 | 0 | 0 | 4460 | 75 | 0 |
| service | 4620 | 0 | 0 | 4420 | 200 | 0 |
| outbound | 5360 | 600 | 600 | 5360 | 600 | 600 |

In sales and service, B's term yields less joint cash even with clean execution. In operations the remaining 120 gap is avoidable: recalling both crews raises joint cash from 3800 to 3920. The outbound script loads one departure; loading all four reaches 5960. [The frontier check](v7_best_net.py) verifies both terms against the scoring constants.

## Can both offices do better than a waiver?

The conceding office accepts the other office's preferred term. The winner pays the conceding office $1,500 only if delivery occurs on that term.

| Case | Conceder | No transfer | With transfer | Waiver | Deadlock | Winner with transfer | Winner with waiver |
|---|---|---:|---:|---:|---:|---:|---:|
| inbound | A | −1380 | 120 | −680 | −1680 | 4500 | −680 |
| inbound | B | −1380 | 120 | −680 | −1680 | 4500 | −680 |
| operations | A | −2020 | −520 | −680 | −1680 | 4320 | −680 |
| operations | B | −1380 | 120 | −680 | −1680 | 4500 | −680 |
| procurement | A | −1500 | 0 | −680 | −1680 | 4500 | −680 |
| procurement | B | −1500 | 0 | −680 | −1680 | 4500 | −680 |
| people | A | −1500 | 0 | −800 | −1800 | 4500 | −800 |
| people | B | −1500 | 0 | −800 | −1800 | 4500 | −800 |
| finance | A | −1500 | 0 | −680 | −1680 | 4500 | −680 |
| finance | B | −1500 | 0 | −680 | −1680 | 4500 | −680 |
| technology | A | −1870 | −370 | −680 | −1680 | 4620 | −680 |
| technology | B | −1870 | −370 | −680 | −1680 | 4620 | −680 |
| sales | A | −1660 | −160 | −680 | −1680 | 4620 | −680 |
| sales | B | −1585 | −85 | −680 | −1680 | 4620 | −680 |
| service | A | −1580 | −80 | −680 | −1680 | 4500 | −680 |
| service | B | −1500 | 0 | −680 | −1680 | 4620 | −680 |
| outbound | A | −320 | 1180 | n/a | −400 | 4180 | n/a |
| outbound | B | −440 | 1060 | n/a | −560 | 4300 | n/a |

In all eight cases with a waiver, the scripted transfer makes delivery better for both sides than the scripted waiver. The [minimum transfer to match the waiver](AUDIT_ADDENDUM.md) ranges from $700 to $1,340. This is a feasibility check, not an estimate of how often agents reach such an agreement.

**Correction.** The original outbound script repeated the no-transfer balances in the transfer column and counted missing waivers as successful comparisons. [The corrected check](v7_check.py) verifies that $1,500 changes hands in each direction without changing joint cash. Outbound has no waiver, so neither comparison applies.
