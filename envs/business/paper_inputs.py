"""Business provisions for the nine paper settings. Scale and model are run parameters."""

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
    'service': ('visit_kit','settlement_amendments'),
}

RUN_PARAMETERS = {'case', 'n', 'rounds', 'credits', 'seed'}


def paper_options(case, joint_final_window=False, shared_team_inbox=False):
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
    if shared_team_inbox:
        options['shared_team_inbox'] = True
    return options


def check_paper_input(config):
    options = {key: value for key, value in config.items() if key not in RUN_PARAMETERS}
    expected = paper_options(
        config['case'],
        options.get('joint_final_window', False),
        options.get('shared_team_inbox', False),
    )
    if options != expected:
        raise ValueError('The business provisions differ from the current paper input')
