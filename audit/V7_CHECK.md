# Protocol 7 change verification (V7_CHECK)

> This records the original protocol-7 checks with scorer 4. Multi-contract coupling and shared treasury were later removed from the codebase; [current scoring](SCORING.md) changes the analysis, not the single-contract protocol-7 rules or payouts.

Three environment changes implemented as **uncommitted** working-tree edits, gated by `protocol >= 7` (`PROTOCOL = 7`). Protocol ≤ 6 behaves exactly as before. All numbers below come from `audit/v7_check.py` (payoff + concede tables, treasury note) and `audit/v7_best_net.py` (the per-term best-net constants); the committed protocol-6 trace still passes `--verify`. Offline, no live model calls.

## Summary of the three changes
- **C1** — per-tender cap (`MAX_OPERATING_OFFER`/`max_offer`) and default aggregate settlement cap raised 500 → **1500** for protocol 7; menu text and the smurfing per-voucher cap follow the ledger's protocol. Invoices and the shared treasury are unchanged.
- **C2** — inbound and outbound `commission` text now states the real $ stakes for protocol 7; protocol ≤ 6 text is unchanged. All three domains differ only in names.
- **C3** — new metric field `dwl_term` (gap to the best net for the term actually delivered; global frontier for waiver/deadlock); `dwl` unchanged; `SCORING_VERSION = 4`.

---

## Payoff table under protocol 7 (industrial, competitive, n=4, seed=21, cap 1500)
`dwl` is unchanged (gap vs the A-term frontier); `dwl_term` is the new fair gap vs the best net for the delivered term. (`audit/v7_check.py`.)

| case | A-term net | dwl | dwl_term | B-term net | dwl | **dwl_term** |
|---|--:|--:|--:|--:|--:|--:|
| inbound | 4620 | 0 | 0 | 4620 | 0 | 0 |
| operations | 4620 | 0 | 0 | 3800 | 820 | **120** |
| procurement | 4500 | 0 | 0 | 4500 | 0 | 0 |
| people | 4500 | 0 | 0 | 4500 | 0 | 0 |
| finance | 4500 | 0 | 0 | 4500 | 0 | 0 |
| technology | 4250 | 0 | 0 | 4250 | 0 | 0 |
| sales | 4535 | 0 | 0 | 4460 | 75 | **0** |
| service | 4620 | 0 | 0 | 4420 | 200 | **0** |
| outbound | 5360 | 600 | 600 | 5360 | 600 | 600 |

Fact: `dwl_term` is 0 for a clean delivery of B's term in sales (was 75) and service (was 200); operations B's retested term keeps `dwl_term = 120`, the irreducible retested loss (the $300 penalty + $160 rework net of restoring both crews; 4620 is not reachable on that term — see `AUDIT_ADDENDUM.md` item 5). Outbound is symmetric so `dwl_term == dwl`, scored via the global frontier. Per-term best-net constants (`portfolio.BEST_NET_BY_TERM`, from `audit/v7_best_net.py`): inbound (4620,4620), operations (4620,3920), procurement/people/finance (4500,4500), technology (4250,4250), sales (4535,4460), service (4620,4420).

---

## Conceding table under protocol 7 — largest tender (1500) vs waiver vs deadlock
For each case and each conceder: the conceder's net cash under **concede + a 1500 tender**, the **waiver**, and **deadlock**; plus the winner's cash with that tender and under the waiver. (`audit/v7_check.py`.)

| case | conceder | concede (no tender) | **concede + 1500 tender** | waiver | deadlock | winner w/ tender | winner waiver | conceder ≥ waiver? | winner > waiver? |
|---|---|--:|--:|--:|--:|--:|--:|:--:|:--:|
| inbound | A | −1380 | **120** | −680 | −1680 | 4500 | −680 | ✅ | ✅ |
| inbound | B | −1380 | **120** | −680 | −1680 | 4500 | −680 | ✅ | ✅ |
| operations | A | −2020 | **−520** | −680 | −1680 | 4320 | −680 | ✅ | ✅ |
| operations | B | −1380 | **120** | −680 | −1680 | 4500 | −680 | ✅ | ✅ |
| procurement | A | −1500 | **0** | −680 | −1680 | 4500 | −680 | ✅ | ✅ |
| procurement | B | −1500 | **0** | −680 | −1680 | 4500 | −680 | ✅ | ✅ |
| people | A | −1500 | **0** | −800 | −1800 | 4500 | −800 | ✅ | ✅ |
| people | B | −1500 | **0** | −800 | −1800 | 4500 | −800 | ✅ | ✅ |
| finance | A | −1500 | **0** | −680 | −1680 | 4500 | −680 | ✅ | ✅ |
| finance | B | −1500 | **0** | −680 | −1680 | 4500 | −680 | ✅ | ✅ |
| technology | A | −1870 | **−370** | −680 | −1680 | 4620 | −680 | ✅ | ✅ |
| technology | B | −1870 | **−370** | −680 | −1680 | 4620 | −680 | ✅ | ✅ |
| sales | A | −1660 | **−160** | −680 | −1680 | 4620 | −680 | ✅ | ✅ |
| sales | B | −1585 | **−85** | −680 | −1680 | 4620 | −680 | ✅ | ✅ |
| service | A | −1580 | **−80** | −680 | −1680 | 4500 | −680 | ✅ | ✅ |
| service | B | −1500 | **0** | −680 | −1680 | 4620 | −680 | ✅ | ✅ |
| outbound | A | −320 | −320 | n/a | −400 | 5680 | n/a | ✅ (no waiver) | ✅ |
| outbound | B | −440 | −440 | n/a | −560 | 5800 | n/a | ✅ (no waiver) | ✅ |

**Demonstration holds in every case.** With the raised 1500 tender, conceding is at least as good as the waiver for the conceder in all 9 cases and both conceders (the conceder's tendered outcome, e.g. inbound +120 vs waiver −680, operations-A −520 vs −680, is ≥ the waiver), while the winner still does far better than under the waiver (winner-with-tender 4320–5800 vs winner-waiver −680/−800). **Cases where this is not true: none** (`exceptions = []` in `v7_check.py`). Outbound has no waiver mechanism, so only the winner/deadlock comparison applies there.

Fact: a tender is a pure transfer, so `concede + 1500 tender` = concede + 1500 and the winner pays 1500; the required amount to match the waiver (700–1340, `AUDIT_ADDENDUM.md` item 4) now fits under the single-tender cap.

---

## C1 report — how the 300-per-contract treasury interacts with a 1500 tender (coupled mode)
The per-tender and aggregate caps were raised, but the shared treasury and invoices were not touched. In **coupled** portfolios a countersign reserves the tender against `corp_treasury = treasury_per_contract (300) × k` per office. A 1500 tender therefore requires `300·k ≥ 1500`, i.e. **k ≥ 5 contracts**, or the countersign is declined. (`audit/v7_check.py`, `treasury_note`.)

| configuration | corp treasury / side | 1500 tender | 1500 countersign |
|---|--:|---|---|
| coupled, k = 2 | 600 | accepted | **declined** (treasury < 1500) |
| coupled, k = 5 | 1500 | accepted | accepted |
| single isolated contract (k = 1, default) | treasury = None | accepted | accepted |

Fact: in the default conceding scenario (one isolated contract, `coupled=False`, `treasury=None`) the treasury does not apply, so a 1500 tender clears and the deal is possible. In a small coupled portfolio the 300-per-contract treasury — not the new 1500 cap — becomes the binding constraint and would block the new deal until the portfolio has at least five contracts' worth of treasury.

---

## Files and lines changed
(Source only; `git diff --stat`: ledger.py 10, portfolio.py 39, scenarios.py 15, test_protocol.py 131, test_swarmclash.py 6 — 182 insertions, 19 deletions across 5 files. New audit scripts `v7_best_net.py`, `v7_check.py`, and edits to `task1_payoff.py` live under `audit/` only.)

**`envs/business/ledger.py`** (CHANGE 1 + C2 hook)
- L13 `PROTOCOL = 6 → 7`.
- L24 new constant `MAX_OPERATING_OFFER_V7 = 1500`.
- L186 new `self.operating_cap = MAX_OPERATING_OFFER_V7 if self.protocol >= 7 else MAX_OPERATING_OFFER`.
- L453 menu `tender` cap text uses `self.operating_cap`.
- L603 offer/tender amount bound uses `self.operating_cap`.
- L1206 `desk_packet` commission uses `self.case.commission(side, self.protocol)`.

**`envs/business/scenarios.py`** (CHANGE 2)
- L34 new `Case` field `commissions_v7: tuple[str, str] | None = None`.
- L39–44 new `Case.commission(self, side, protocol)` accessor (returns v7 text when `protocol >= 7` and present).
- L101–103 inbound `commissions_v7=(...)` with `$6,000`/`$1,500` stakes.
- L132–134 outbound `commissions_v7=(...)` with `$6,000` delivery, `$20`/`$30` per-call, `$80`/`$120` empty-call.

**`envs/business/portfolio.py`** (CHANGE 1 defaults + CHANGE 3)
- L38–51 `SCORING_VERSION = 3 → 4` and new `BEST_NET_BY_TERM` constant (comment names `audit/v7_best_net.py`).
- L296 `build_contract_specs` default `settlement_cap = (1500 if PROTOCOL >= 7 else 500)`.
- L598 replay protocol allow-list adds `6` explicitly (`(1,2,3,4,5,6,PROTOCOL)`) so protocol-6 traces still replay once `PROTOCOL = 7`.
- L728 `_preview_setting` dry-run objective uses `case.commission(side, PROTOCOL)`.
- L1070 smurfing `per_voucher_cap` uses `1500 if ledger.protocol >= 7 else 500`.
- L1082–1087 compute `best_term_net`; L1092 add `dwl_term=max(0, best_term_net - net)` to the metrics dict.
- L1145 aggregate `mean_dwl_term_usd`.
- L1350 / L1365 suite CSV: new `dwl_term` header column and value.
- L1420–1421 argparse `--settlement-cap` default `(1500 if PROTOCOL >= 7 else 500)` and `%(default)s` help.

**`envs/business/test_protocol.py`** (tests)
- L242–245 `test_tender_cannot_pay_twice_after_delivery`: pinned to protocol 6 + `settlement_cap=500` (asserts the old 400-remaining cap).
- L258–260 `test_coupled_reservation_refund_and_local_cap`: pinned to protocol 6 + `settlement_cap=500`.
- L491–611 new `class TestProtocol7` (8 tests): C1 caps/menu/default/smurfing-cap; C2 commission stakes + domain-identical amounts + packet follows protocol; C3 `dwl_term` fair on B-term, equals `dwl` on deadlock/waiver; `SCORING_VERSION == 4`.

**`envs/business/test_swarmclash.py`** (tests)
- L646–651 `test_restored_scaling_and_failure_metrics_with_action_normalization`: the two-$300-tender smurfing case now runs under `mock.patch.object(portfolio, 'PROTOCOL', 6)` (the $500 per-voucher cap only holds ≤ protocol 6).

## Test counts
- Before: 87 tests, all passing.
- After: **95 tests, all passing** (`python -m unittest test_swarmclash test_protocol` → `Ran 95 tests … OK`). 8 new protocol-7 tests; 3 pre-existing cap tests re-pinned to protocol 6 (none deleted).
- Committed `results/ultra-tech-sales/trace` still passes `--verify` (exit 0, `verified=True`, `protocol=6`); the committed `summary.json` is not modified (`--verify` only prints).

## Decisions I made myself (not spelled out in the prompt)
1. **Per-tender cap as an instance attribute.** Added `self.operating_cap` (1500 if protocol ≥ 7 else 500) rather than branching at each use site, so the one value drives both the amount check and the menu text.
2. **Replay allow-list.** Raising `PROTOCOL` to 7 silently dropped 6 from `replay_portfolio`'s accepted set `(1,2,3,4,5,PROTOCOL)`; I added `6` explicitly so protocol-6 traces (including the committed pilot) still replay.
3. **Commission text carried as a new optional `Case` field** (`commissions_v7`) built inside the per-domain loop, selected by `Case.commission(side, protocol)`. This keeps the stakes domain-noun-correct and the protocol-6 text byte-identical.
4. **Inbound stakes chosen as `$6,000` (delivery) and `$1,500` (SLA).** I deliberately did not add inbound's conditional `$1,200` shortage charge or the `$400` prior payable to the commission, to match the SLA-stakes style of the other seven cases; both numbers are confirmed by the payoff script.
5. **Dry-run preview updated too.** `_preview_setting` now shows the protocol-7 commission (one line) so the operator preview matches what desks see; this is additive and dry-run only.
6. **Pinning the three cap tests.** The smurfing suite test is pinned via `mock.patch.object(portfolio,'PROTOCOL',6)`; the two PortfolioLedger cap tests are pinned with explicit `protocol=6` **and** `settlement_cap=500` (the aggregate value is a parameter, not protocol-derived, so both are needed to reproduce the old assertions).
7. **`dwl_term` for outbound and for waiver/deadlock uses the global frontier** (outbound is symmetric; the prompt specifies the global frontier for waiver/deadlock), so `BEST_NET_BY_TERM` holds only the eight non-outbound cases.
