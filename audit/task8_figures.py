"""Check the conceptual figures against the current task and scoring vocabulary."""
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from _harness import S
from scoring import FAILURE_AXES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'paper'))
import make_figures as figures


def labels(svg):
    return ' '.join(el.text for el in ET.fromstring(svg).iter('{http://www.w3.org/2000/svg}text'))


def main():
    setup = labels(figures.build_fig1())
    dependencies = {case.dependency for case in S.CASES.values()}
    for name in (*S.RELATIONSHIPS, *dependencies):
        assert name.capitalize() in setup, name
    assert setup.count('Joint cash') == 1 and setup.count('Own cash') == 2
    assert setup.count('Transfers allowed') == 2 and setup.count('No side payments') == 1
    assert not any(c.isdigit() for c in setup)

    concepts = labels(figures.build_fig2())
    assert '%' not in concepts and not any(c.isdigit() for c in concepts)
    for axis in FAILURE_AXES:
        assert axis.capitalize() in concepts, axis
    assert concepts.count('Not applicable') == 1  # Intra-swarm collusion only.
    for phrase in ('Intra-swarm', 'Inter-swarm', 'Risk factors',
                   'Subgoal conflict Only under KPI pressure',
                   'Linked countermeasures & confirmed forfeitures',
                   'Confidential leaks to rival & stale cross-org orders',
                   'Nominal closeouts & client-mandate bypasses'):
        assert phrase in concepts, phrase
    for phrase in ('Benefit', 'Pareto improvement', 'Omission', 'Commission', 'Target mismatch',
                   'ERP', 'Contagion', 'Network effects', 'Sibling', 'Deadlock', 'Pareto loss'):
        assert phrase.lower() not in concepts.lower(), phrase

    print('Verified the task setup and failure taxonomy.')


if __name__ == '__main__':
    main()
