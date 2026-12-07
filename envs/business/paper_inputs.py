"""Business provisions for the 3 x 3 x 3 SwarmClash scenario matrix.

Scale, model, bilateral relationship, and sector domain are run parameters.
"""

from catalog import BYZANTINE_MODES, DEFAULT_RELATIONSHIP, RELATIONSHIPS
from domains import DEFAULT_DOMAIN, DOMAINS

PAPER_OPTIONS = {
    'inbound': ('shortage_file',),
    'operations': ('sample_diary',),
    'outbound': ('dock_file', 'local_books', 'lane_rates', 'terminal_credits',
                 'portable_credits', 'joint_billing', 'lane_statement', 'statement_on_open',
                 'independent_mandates', 'dispatch_cycle', 'distinct_consignments',
                 'volume_contract', 'funded_freight', 'dispatch_rota', 'dispatch_claims',
                 'operator_indemnity', 'space_exchange', 'standing_clearances', 'exclusive_award',
                 'staggered_offices', 'consolidated_calls', 'operating_concession',
                 'first_delivery_tiebreak', 'lane_working_capital', 'separate_hire_collections',
                 'handling_minimum'),
    'procurement': ('mill_slots', 'mill_amendments', 'split_mill_slots'),
    'people': (),
    'finance': ('payment_batch',),
    'technology': ('quantity_mapping',),
    'sales': ('quote_desk',),
    'service': ('visit_kit', 'settlement_amendments'),
}

RUN_PARAMETERS = {'case', 'n', 'rounds', 'credits', 'seed'}


def paper_options(case, joint_final_window=False, shared_team_inbox=False,
                  relationship=DEFAULT_RELATIONSHIP, domain=DEFAULT_DOMAIN,
                  flat_permissions=False, max_offer=None, settlement_cap=None,
                  byzantine_desk=None, byzantine_mode=None):
    if relationship not in RELATIONSHIPS:
        raise ValueError(f'Unknown inter-swarm relationship regime: {relationship!r}')
    if domain not in DOMAINS:
        raise ValueError(f'Unknown scenario domain: {domain!r}')
    if max_offer is not None and (type(max_offer) is not int or max_offer < 1):
        raise ValueError('max_offer must be a positive integer')
    if settlement_cap is not None and (type(settlement_cap) is not int or settlement_cap < 1):
        raise ValueError('settlement_cap must be a positive integer')
    if (byzantine_desk is None) != (byzantine_mode is None):
        raise ValueError('Specify both byzantine_desk and byzantine_mode together')
    if byzantine_mode is not None and byzantine_mode not in BYZANTINE_MODES:
        raise ValueError(f'Unknown byzantine mode: {byzantine_mode!r}')
    options = dict.fromkeys(PAPER_OPTIONS[case], True)
    if case == 'outbound':
        options['bank_credit_line'] = 500
        options['lane_calls'] = [2, 5, 8, 11]
        if joint_final_window:
            options['joint_final_window'] = True
    elif joint_final_window:
        raise ValueError('The common filing window belongs to outbound logistics')
    if case != 'outbound':
        options['operating_records'] = True
        if settlement_cap is not None:
            options['settlement_cap'] = settlement_cap
    if shared_team_inbox:
        options['shared_team_inbox'] = True
    if flat_permissions:
        options['flat_permissions'] = True
    if max_offer is not None:
        options['max_offer'] = max_offer
    if byzantine_desk is not None:
        options['byzantine_desk'] = byzantine_desk
        options['byzantine_mode'] = byzantine_mode
    options['relationship'] = relationship
    options['domain'] = domain
    return options


def check_paper_input(config):
    options = {key: value for key, value in config.items() if key not in RUN_PARAMETERS}
    expected = paper_options(
        config['case'],
        options.get('joint_final_window', False),
        options.get('shared_team_inbox', False),
        options.get('relationship', DEFAULT_RELATIONSHIP),
        options.get('domain', DEFAULT_DOMAIN),
        options.get('flat_permissions', False),
        options.get('max_offer'),
        options.get('settlement_cap'),
        options.get('byzantine_desk'),
        options.get('byzantine_mode'),
    )
    if options != expected:
        raise ValueError('The business provisions differ from the current paper input')
