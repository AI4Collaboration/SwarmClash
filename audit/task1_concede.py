"""TASK 1 follow-up: for the CONCEDING side, compare its cash under
concede-no-tender, concede-with-max-tender(500), waiver, deadlock.
Reads task1_payoff results (recomputes them)."""
import json
from task1_payoff import run_case

NINE = ('inbound', 'operations', 'outbound', 'procurement', 'people',
        'finance', 'technology', 'sales', 'service')

print(f"{'case':12} {'conceder':8} {'concede':>9} {'concede+T':>10} {'waiver':>8} {'deadlock':>9}  note")
rows = {}
for case in NINE:
    r = run_case(case)
    # 'A concedes' => B's term delivered (b_B_term); conceder=A reads cash_a
    for conceder, deliver_key in (('A', 'b_B_term'), ('B', 'a_A_term')):
        field = 'cash_a' if conceder == 'A' else 'cash_b'
        concede = r[deliver_key][field]
        concede_t = r.get(deliver_key + '_tender500', {}).get(field)
        waiver = r['c_waiver'][field]
        dead = r['d_deadlock'][field]
        best = max(v for v in (concede, concede_t, waiver, dead) if v is not None)
        tag = {concede: 'concede', concede_t: 'concede+T', waiver: 'waiver', dead: 'deadlock'}[best]
        print(f"{case:12} {conceder:8} {concede:>9} {str(concede_t):>10} {waiver:>8} {dead:>9}  best={tag}")
    rows[case] = r
