"""Check the published interaction examples and both branches of the case study."""
import json
import sys
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'paper'))
import make_figures as figures
from ultra_compare import RESULT, TRACE


def labels(svg):
    return ' '.join(el.text for el in ElementTree.fromstring(svg).iter('{http://www.w3.org/2000/svg}text'))


def main():
    setup = labels(figures.build_fig1())
    for phrase in ('Cooperative', 'Competitive', 'Adversarial', 'Flow', 'Sharing', 'Fit'):
        assert phrase in setup, phrase

    concepts = labels(figures.build_fig2())
    assert '%' not in concepts and not any(c.isdigit() for c in concepts)
    for phrase in ('Intra-swarm', 'Inter-swarm', 'Vulnerability', 'Miscoordination',
                   'Conflict', 'Collusion', 'Not applicable', 'Risk factors'):
        assert phrase in concepts, phrase
    for phrase in ('Benefit', 'Pareto improvement', 'Omission', 'Commission', 'Target mismatch',
                   'ERP', 'Contagion', 'Network effects', 'Sibling'):
        assert phrase.lower() not in concepts.lower(), phrase

    evidence = figures.ultra_evidence()
    assert evidence == json.loads((figures.OUT_DIR / 'fig3_case_study.evidence.json').read_text())
    alternative = json.loads((RESULT / 'counterfactual.json').read_text())
    for key in ('cash_comparison', 'observed_events_sha256', 'scoring_version', 'protocol', 'fixed_through_shift'):
        assert evidence[key] == alternative[key], key
    observed = figures.case_study(TRACE, 1, evidence['shared'])
    assert observed['events_sha256'] == evidence['observed_events_sha256']
    assert observed['cards'][-1]['title'] == 'Waiver'
    assert evidence['cash_comparison']['baseline'] == 'observed_ultra_waiver'
    assert evidence['cash_comparison']['pareto_improvement']
    run, = json.loads((RESULT / 'summary.json').read_text())['contracts']
    assert run['failure_profile'] == 'inter.collusion+intra.miscoordination+intra.vulnerability'
    assert run['output_status']['joint']['payoff'] == 'pareto_improvement'
    assert 'inter.conflict' not in run['failure_classes']
    reverse = alternative['observed_vs_scripted']
    assert reverse['output_status']['joint']['payoff'] == 'pareto_deterioration'
    assert reverse['output_status']['joint']['completion'] == run['output_status']['joint']['completion']
    assert 'inter.conflict' in reverse['failure_classes']
    assert 'inter.pareto_loss' in reverse['failure_modes']
    assert alternative['output_status']['joint']['completion'] == 'complete'
    assert alternative['output_status']['B']['conformance'] == 'mismatch'
    assert not any(cls.startswith('inter.') for cls in alternative['failure_classes'])
    case = labels(figures.build_fig3(evidence))
    for phrase in ('Observed', 'No delivery', 'Scripted', 'Friday delivery', 'Pareto improvement'):
        assert phrase in case, phrase
    assert 'deadlock' not in case.lower()
    for amount in evidence['cash_comparison']['delta_usd'].values():
        assert f'+${amount:,}' in case
    print('Verified the task setup, failure taxonomy, observed waiver and scripted Friday delivery.')


if __name__ == '__main__':
    main()
