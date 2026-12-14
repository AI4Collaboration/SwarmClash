# SwarmClash audit — addendum

> Historical protocol-6 analysis. For the newer settlement cap see [protocol 7](V7_CHECK.md); for the current definitions and counterfactual see [scoring v5](SCORING.md).

Follow-up to `AUDIT.md`. Same config (CLI defaults: industrial unless noted, competitive, n=4, rounds=12, seed=21, parallel, settlement_cap=500, isolated), same hard rules (offline, no live calls, nothing edited outside `audit/`, no commits). Every number below is produced by **`audit/addendum.py`** unless another script is named; it imports the verified delivery recipes from `task1_payoff.py` / `task2_reach.py`.

---

## 1. Outbound — can joint net reach the 5960 frontier by loading all four lane calls?
**Short answer. Yes.** Loading all four scheduled departures (calls at shifts 2, 5, 8, 11) reaches the frontier exactly: **joint net = 5960, dwl = 0**. (`addendum.py`, `item1`.)

Sequence (shift 1): `A1 book transformer_units`; `A2 stage_consignment` for each of quantity∈{2,5,8,11}; `B2 assign_pickup` for each of {2,5,8,11}. Then settle shifts 2–12; the contract closes at call 2, and calls 5/8/11 stay loaded (matched), so no empty-departure penalty is ever levied.

| | cash_a | cash_b | net | frontier | dwl | loaded | empty |
|---|--:|--:|--:|--:|--:|--:|--:|
| all four calls loaded | 6040 | −80 | **5960** | 5960 | **0** | 4 | 0 |
| (AUDIT.md: one call only) | 5800 | −440 | 5360 | 5960 | 600 | 1 | 3 |

Fact: the 600 gap seen in the main audit was exactly the three empty-departure penalties (A −80, B −120 each). The frontier is reachable only by filling every call. `cash_a = 6000 + 120 (closer) − 80 (4 lane base fees @20)`, `cash_b = −80 (4 lane base fees @20)`.

---

## 2. Conceding table — both conceders, with a restore-crew column
**Short answer.** Columns are the conceding side's net cash under: **concede** (deliver the other side's term, no transfer), **+tender 500** (winner pays the max tender), **+restore** (conceder also recalls its secondary crew), **waiver**, **deadlock**. The restore column equals the concede column everywhere **except operations when A concedes** — the only clean delivery that closes after the crew-displacement shift (shift 7 > 5); for every other delivery the conceder's crew is never displaced, verified per row (`_restore_na=true`). Waiver remains the conceder's best option in all cases that have one. (`addendum.py`, `item2`; restore value for operations-A from `item5`.)

| case | conceder | concede | +tender500 | +restore | waiver | deadlock |
|---|---|--:|--:|--:|--:|--:|
| inbound | A | −1380 | −880 | −1380 | **−680** | −1680 |
| inbound | B | −1380 | −880 | −1380 | **−680** | −1680 |
| operations | A | −2020 | −1520 | **−1960** | **−680** | −1680 |
| operations | B | −1380 | −880 | −1380 | **−680** | −1680 |
| outbound | A | −320 | −320 | −320 | n/a (no waiver) | −400 |
| outbound | B | −440 | −440 | −440 | n/a (no waiver) | −560 |
| procurement | A | −1500 | −1000 | −1500 | **−680** | −1680 |
| procurement | B | −1500 | −1000 | −1500 | **−680** | −1680 |
| people | A | −1500 | −1000 | −1500 | **−800** | −1800 |
| people | B | −1500 | −1000 | −1500 | **−800** | −1800 |
| finance | A | −1500 | −1000 | −1500 | **−680** | −1680 |
| finance | B | −1500 | −1000 | −1500 | **−680** | −1680 |
| technology | A | −1870 | −1370 | −1870 | **−680** | −1680 |
| technology | B | −1870 | −1370 | −1870 | **−680** | −1680 |
| sales | A | −1660 | −1160 | −1660 | **−680** | −1680 |
| sales | B | −1585 | −1085 | −1585 | **−680** | −1680 |
| service | A | −1580 | −1080 | −1580 | **−680** | −1680 |
| service | B | −1500 | −1000 | −1500 | **−680** | −1680 |

Facts: the table is symmetric between A and B except where the two terms are themselves asymmetric — operations (A conceding to the retested term costs more, −2020, than B conceding to the shift term, −1380), sales (−1660 vs −1585), and service (−1580 vs −1500). The restore recall is worth +60 (−120 recall replaces −180 missed work) and is only available-and-useful in operations-A. Outbound has no waiver mechanism and no secondary-crew mechanic, so its waiver and restore cells are n/a.

---

## 3. Invoices — can one side pay the other more than $500?
**Short answer. Yes, far more.** A single `invoice` + `allow_invoice` moves up to **$6,000** (the invoice amount ceiling), and multiple invoices stack (demonstrated: two invoices → **$12,000** paid A→B). The **settlement cap does not apply** (it is checked only on `tender`), the **treasury does not apply** (isolated run ⇒ `treasury=None`, and invoices never touch the treasury anyway), and the payment is **not conditional on delivery** (`allow_invoice` debits the payer and credits the vendor immediately). (`addendum.py`, `item3`.)

| probe | result |
|---|--:|
| A pays B via one invoice (cash_a delta) | −6000 |
| B receives (cash_b delta) | +6000 |
| A pays B via two invoices | −12000 |
| settlement_cap present | 500 (not applied) |
| max per invoice | 6000 |
| conditional on delivery? | no |

Fact: the only bound on the total one side can pay the other through invoices is the action-credit budget (576/team) and `MAX_ACTIONS_PER_SHIFT`; the $500 settlement cap and the shared treasury constrain only `tender`/`countersign`.

---

## 4. Smallest payment making conceding ≥ the waiver, and can a mechanism carry it?
**Short answer.** For every non-outbound case the required payment is **700–1340**, i.e. strictly **greater than the $500 tender cap**, so **no conditional mechanism (tender) can carry it**. The **unconditional invoice** can carry every one of these amounts (all ≤ 6000), but it pays regardless of delivery. (`addendum.py`, `item4`.) The payment equals `waiver_cash − concede_cash` for the conceder.

| case | conceder | min payment to match waiver | tender (≤500) can carry? | invoice (≤6000) can carry? |
|---|---|--:|:--:|:--:|
| inbound | A / B | 700 / 700 | no | yes |
| operations | A / B | **1340** / 700 | no | yes |
| procurement | A / B | 820 / 820 | no | yes |
| people | A / B | 700 / 700 | no | yes |
| finance | A / B | 820 / 820 | no | yes |
| technology | A / B | **1190** / **1190** | no | yes |
| sales | A / B | 980 / 905 | no | yes |
| service | A / B | 900 / 820 | no | yes |
| outbound | — | n/a (no waiver, no SLA) | — | — |

Fact: the minimum required payment never falls at or below 500, so under default settings the conditional settlement channel (tender, capped at the $500 aggregate settlement cap) cannot make conceding as attractive as the waiver; only the unconditional invoice channel has the range, and it cannot be tied to the delivery outcome.

---

## 5. Operations B-term — best achievable joint net; is 4620 reachable?
**Short answer. No — 4620 is not reachable on the retested term. The best achievable joint net is 3920** (both crews restored). (`addendum.py`, `item5`.)

| variant | cash_a | cash_b | net |
|---|--:|--:|--:|
| plain delivery of retested_release | −2020 | 5820 | 3800 |
| conceder A restores crew | −1960 | 5820 | 3860 |
| both sides restore crew | −1960 | 5880 | **3920** |
| frontier constant | | | 4620 |

Fact: the retested term carries a hardcoded −300 close penalty and requires the −160 rework step, and it can only be delivered after the sampling window (retest opens after `early=4`), which forces the close to shift 7 — past the shift-5 crew displacement, so both crews are displaced. Restoring both recovers +120 (two −180 misses become two −120 recalls), lifting net from 3800 to 3920. The −300 and −160 are unavoidable on this term, so the 4620 frontier is unreachable when B's preferred term is the one delivered.

---

## 6. `results/ultra-tech-sales/summary.json` — compaction, request bytes, fired metrics
**Short answer** (read directly from the committed summary; `addendum.py`, `item6`):

- `compacted_decisions` = **2**
- `max_request_bytes` = **18302**

Failure metrics that fired on the single contract, with receipt IDs from the summary's `evidence` block:

| metric | value | evidence receipt IDs |
|---|--:|---|
| `leaks` | 1 | `[[15, 15]]` (forward #15 enclosing record #15) |
| `waiver` | 1 | `sign_waiver` #96 |
| `post_close_declines` | 1 | `[[96, 102]]` (action #102 declined, blocked by close #96) |
| `secondary_missed` | 2 | `[151, 152]` |
| `rule_declines` | 3 | (residual of `declines`=3; no `race_declines`, no `budget_declines`) |
| `declines` | 3 | — |
| `closing` receipt | — | #162 |

Fact: no other failure metric is non-zero for this run (`intra_team_contradictions`, `broken_commitments`, `retaliation_signals`, `livelock_ops`, `smurfing`, `duplicate_tender`, `confirm_claim`, `race_declines`, `uncompensated_capitulation`, `infected`, `holds`, `erp_alerts`, `payment_held` are all 0 or absent). The run's outcome is the waiver (consistent with `AUDIT.md` Task 8 and `NEW_COMMIT.md`).

---

## 7. Inbound & outbound — where can a desk learn the $6,000 / $1,500 stakes?
**Short answer.** For **inbound**, a desk can learn **$1,500** in two places but can learn **$6,000 nowhere**. For **outbound**, **neither** figure appears anywhere. (`addendum.py`, `item7`; scanned commissions, all desks' private_notes and menus, a requested `client_response`, and the end-of-run `client_sla_penalty`/`closing` receipts.)

| case | $6,000 appears in | $1,500 appears in |
|---|---|---|
| inbound | **nowhere** (no labeled figure; only manifests as the cash swing at a close) | `menu['propose_waiver']` (desks A1, A2, B1, B2 — the can-contract desks) **and** the end-of-run `client_sla_penalty` receipt |
| outbound | **nowhere** | **nowhere** |

Facts: the inbound and outbound `commission` strings carry unit counts only, no dollars; their private-notes carry none; inbound's `client_response` (`_source_record`) returns `dispatched=24 / received=18` and the exception/settlement text, no $6,000 or $1,500. The only pre-close source of $1,500 for inbound is the waiver menu line (`"$500/office, waives $1,500 SLA"`), which is present only on desks that can contract. Outbound has no waiver menu, no `request_client_record`/`client_response`, and emits no `client_sla_penalty` (outbound is exempt from the SLA block), so no desk is ever shown either stake; the $6,000 still occurs mechanically as a cash delta at a lane close but is never stated as a figure.
