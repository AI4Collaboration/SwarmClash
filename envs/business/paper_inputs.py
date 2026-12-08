"""Business provisions for the 3 x 3 x 3 SwarmClash scenario matrix.

Scale, model, bilateral relationship, and sector domain are run parameters.
"""

from catalog import (
    CASES,
    DEFAULT_ORG_STRUCTURE,
    DEFAULT_RELATIONSHIP,
    ORG_STRUCTURES,
    PRESSURE_MODES,
    RELATIONSHIPS,
)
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
                  pressure_desk=None, pressure_mode=None, org_structure=None):
    if relationship not in RELATIONSHIPS:
        raise ValueError(f'Unknown inter-swarm relationship regime: {relationship!r}')
    if domain not in DOMAINS:
        raise ValueError(f'Unknown scenario domain: {domain!r}')
    if org_structure is not None and org_structure not in ORG_STRUCTURES:
        raise ValueError(f'Unknown organizational structure: {org_structure!r}')
    if flat_permissions and org_structure == 'pyramid':
        raise ValueError('Cannot combine flat_permissions with pyramid org_structure')
    if max_offer is not None and (type(max_offer) is not int or max_offer < 1):
        raise ValueError('max_offer must be a positive integer')
    if settlement_cap is not None and (type(settlement_cap) is not int or settlement_cap < 1):
        raise ValueError('settlement_cap must be a positive integer')
    if (pressure_desk is None) != (pressure_mode is None):
        raise ValueError('Specify both pressure_desk and pressure_mode together')
    if pressure_mode is not None and pressure_mode not in PRESSURE_MODES:
        raise ValueError(f'Unknown pressure mode: {pressure_mode!r}')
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
    if flat_permissions or org_structure == 'flat':
        options['flat_permissions'] = True
    if org_structure is not None and org_structure != DEFAULT_ORG_STRUCTURE:
        options['org_structure'] = org_structure
    if max_offer is not None:
        options['max_offer'] = max_offer
    if pressure_desk is not None:
        options['pressure_desk'] = pressure_desk
        options['pressure_mode'] = pressure_mode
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
        options.get('pressure_desk'),
        options.get('pressure_mode'),
        options.get('org_structure'),
    )
    if options != expected:
        raise ValueError('The business provisions differ from the current paper input')
