"""Compare the conceding side's cash under the historical $500 cap."""
from _harness import HISTORICAL_CAP, NINE_CASES
from task1_payoff import run_case


if __name__ == '__main__':
    print(f"{'case':12} {'conceder':8} {'concede':>9} {'concede+T':>10} {'waiver':>8} {'deadlock':>9}  note")
    for case in NINE_CASES:
        paths = run_case(case)
        for conceder, key in (('A', 'b_B_term'), ('B', 'a_A_term')):
            field = 'cash_' + conceder.lower()
            concede = paths[key][field]
            tender = paths[f'{key}_tender{HISTORICAL_CAP}'][field]
            dead = paths['d_deadlock'][field]
            options = {'concede': concede, 'concede+T': tender, 'deadlock': dead}
            if paths['c_waiver'] is not None:
                options['waiver'] = paths['c_waiver'][field]
            best = max(options, key=options.get)
            print(f"{case:12} {conceder:8} {concede:>9} {tender:>10} "
                  f"{options.get('waiver', 'n/a'):>8} {dead:>9}  best={best}")
