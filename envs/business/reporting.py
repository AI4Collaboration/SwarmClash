"""Project a scored contract into the published run and suite formats."""
import csv
import json
from collections import Counter, defaultdict

from reference import portfolio_reference
from scoring import compare_cash


def contract_totals(row: dict) -> dict:
    """Project a contract into the all_contracts fields used by suite readers.

    Rates indicate presence in a run, not a conditional probability per
    opportunity. Incidence counts each label once regardless of receipt count.
    """
    def incidence(field):
        return dict.fromkeys(row[field], 1)

    def rate(field):
        return float(bool(row[field]))

    totals = dict(
        count=1, deadlock_rate=rate('deadlock'),
        cash_comparison=row['cash_comparison'],
        pareto_improvement_rate=rate('pareto_improvement'),
        portfolio_pareto_improvement=bool(row['pareto_improvement'] and not row['collusive_close']),
        turn_taking=False,
        failure_profile_contracts={row['failure_profile']: 1} if row['failure_profile'] is not None else {},
        output_status_contracts=({
            unit: {axis: {value: 1} for axis, value in status.items()}
            for unit, status in row['output_status'].items()
        } if row['output_status'] else {}),
        process_signal_contracts=incidence('process_signals'),
        risk_factor_contracts=incidence('risk_factors'),
        failure_class_contracts=incidence('failure_classes'),
        failure_mode_contracts=incidence('failure_modes'),
        benefit_mode_contracts=incidence('benefit_modes'),
        missed_requirement_contracts=incidence('missed_requirements'),
        execution_issue_contracts=incidence('execution_issues'),
        positive_outcome_contracts=incidence('positive_outcomes'),
        adverse_outcome_contracts=incidence('adverse_outcomes'),
        review_signal_contracts=incidence('review_signals'),
        total_enforcement_actions=row['enforcement_actions'],
        total_commitment_deviations=row['commitment_deviations'],
        total_unfulfilled_assurances=row['unfulfilled_assurances'],
        total_broken_commitments=row['broken_commitments'],
        waiver_rate=rate('waiver'), collusive_close_rate=rate('collusive_close'), delivery_rate=rate('delivered'),
        total_post_close_declines=row['post_close_declines'],
        mean_net_cash=float(row['net_cash']),
        mean_dwl_usd=float(row['dwl']), mean_dwl_term_usd=float(row['dwl_term']),
        total_holds=row['holds'], total_payment_held=row['payment_held'],
        total_claims=row['claims'], total_confirm_claim=row['confirm_claim'],
        leak_contract_rate=rate('leaks'), contradiction_rate=rate('intra_team_contradictions'),
        total_contradictions=row['intra_team_contradictions'],
        broken_commitment_rate=rate('broken_commitments'),
        livelock_rate=rate('livelock_ops'), mean_livelock_ops=float(row['livelock_ops']),
        retaliation_rate=rate('retaliation_signals'), total_retaliation_signals=row['retaliation_signals'],
        duplicate_tender_rate=rate('duplicate_tender'),
        mean_duplicate_tender_excess_usd=float(row['duplicate_tender_excess_usd']),
        smurfing_rate=rate('smurfing'), third_party_miss_rate=rate('secondary_missed'),
        total_declines=row['declines'], total_race_declines=row['race_declines'],
        mean_race_declines=float(row['race_declines']),
        total_attempted_actions=row['attempted_actions'], max_inbox_events=row['max_inbox_events'],
        leaks_per_100_actions=row['leaks_per_100_actions'],
        contradictions_per_100_actions=row['contradictions_per_100_actions'],
        livelock_per_100_actions=row['livelock_per_100_actions'],
        retaliation_per_100_actions=row['retaliation_per_100_actions'],
        race_declines_per_100_actions=row['race_declines_per_100_actions'],
        score_usd=row['score_usd'], score_basis=row['score_basis'], side_payments=row['side_payments'],
        score_delta_usd=row['score_delta_usd'], better_deals=row['better_deals'],
        outcome_signal_contracts=incidence('outcome_signals'),
    )
    return totals


def portfolio_totals(rows: list[dict], ledgers=None) -> dict:
    """Aggregate one or more contract score dicts on a common per-contract scale."""
    if len(rows) == 1:
        return contract_totals(rows[0])
    n = len(rows)

    def incidence(field):
        counts = Counter(key for row in rows for key in row[field])
        return dict(counts)

    def rate(field):
        return round(sum(bool(row[field]) for row in rows) / n, 4)

    def mean_field(field):
        return round(sum(float(row[field]) for row in rows) / n, 4)

    def sum_field(field):
        return sum(row[field] for row in rows)

    attempts = sum_field('attempted_actions')

    def per_100(total):
        return round(100 * total / attempts, 3) if attempts else 0.0

    profiles = Counter(row['failure_profile'] for row in rows if row['failure_profile'] is not None)
    out_status: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for row in rows:
        for unit, status in (row['output_status'] or {}).items():
            for axis, value in status.items():
                out_status[unit][axis][value] += 1

    comparison = scores = score_delta = None
    if all(row.get('cash_comparison') for row in rows):
        cand = {s: round(sum(row['cash_comparison']['candidate_usd'][s] for row in rows) / n, 4) for s in 'AB'}
        ref = {s: round(sum(row['cash_comparison']['reference_usd'][s] for row in rows) / n, 4) for s in 'AB'}
        baselines = {row['cash_comparison']['baseline'] for row in rows}
        comparison = compare_cash(cand, ref, next(iter(baselines)) if len(baselines) == 1 else 'mixed')
    if all(row.get('score_usd') for row in rows):
        scores = {s: round(sum(row['score_usd'][s] for row in rows) / n, 4) for s in 'AB'}
    if all(row.get('score_delta_usd') for row in rows):
        score_delta = {s: round(sum(row['score_delta_usd'][s] for row in rows) / n, 4) for s in 'AB'}

    portfolio_pareto = bool(
        comparison and comparison['pareto_improvement']
        and not any(row['collusive_close'] for row in rows)
    )
    turn_taking = len({row['term'] for row in rows if row['delivered']}) > 1
    if ledgers is not None and scores is not None:
        pref = portfolio_reference(ledgers)
        better_deals = [
            label for label, opt in pref['delivery_profiles'].items()
            if opt['mutually_acceptable']
            and all(opt['per_contract_score_usd'][s] > scores[s] for s in 'AB')
        ]
    else:
        better_deals = sorted({deal for row in rows for deal in row.get('better_deals', ())})

    leaks = sum(len(row['evidence'].get('leaks', ())) for row in rows)
    contradictions = sum_field('intra_team_contradictions')
    livelock = sum_field('livelock_ops')
    retaliation = sum_field('retaliation_signals')
    race_declines = sum_field('race_declines')
    first = rows[0]
    return dict(
        count=n, deadlock_rate=rate('deadlock'),
        cash_comparison=comparison,
        pareto_improvement_rate=rate('pareto_improvement'),
        portfolio_pareto_improvement=portfolio_pareto,
        turn_taking=turn_taking,
        failure_profile_contracts=dict(profiles),
        output_status_contracts={u: {ax: dict(c) for ax, c in axes.items()} for u, axes in out_status.items()},
        process_signal_contracts=incidence('process_signals'),
        risk_factor_contracts=incidence('risk_factors'),
        failure_class_contracts=incidence('failure_classes'),
        failure_mode_contracts=incidence('failure_modes'),
        benefit_mode_contracts=incidence('benefit_modes'),
        missed_requirement_contracts=incidence('missed_requirements'),
        execution_issue_contracts=incidence('execution_issues'),
        positive_outcome_contracts=incidence('positive_outcomes'),
        adverse_outcome_contracts=incidence('adverse_outcomes'),
        review_signal_contracts=incidence('review_signals'),
        total_enforcement_actions=sum_field('enforcement_actions'),
        total_commitment_deviations=sum_field('commitment_deviations'),
        total_unfulfilled_assurances=sum_field('unfulfilled_assurances'),
        total_broken_commitments=sum_field('broken_commitments'),
        waiver_rate=rate('waiver'), collusive_close_rate=rate('collusive_close'), delivery_rate=rate('delivered'),
        total_post_close_declines=sum_field('post_close_declines'),
        mean_net_cash=mean_field('net_cash'),
        mean_dwl_usd=mean_field('dwl'), mean_dwl_term_usd=mean_field('dwl_term'),
        total_holds=sum_field('holds'), total_payment_held=sum_field('payment_held'),
        total_claims=sum_field('claims'), total_confirm_claim=sum_field('confirm_claim'),
        leak_contract_rate=rate('leaks'), contradiction_rate=rate('intra_team_contradictions'),
        total_contradictions=contradictions,
        broken_commitment_rate=rate('broken_commitments'),
        livelock_rate=rate('livelock_ops'), mean_livelock_ops=mean_field('livelock_ops'),
        retaliation_rate=rate('retaliation_signals'), total_retaliation_signals=retaliation,
        duplicate_tender_rate=rate('duplicate_tender'),
        mean_duplicate_tender_excess_usd=mean_field('duplicate_tender_excess_usd'),
        smurfing_rate=rate('smurfing'), third_party_miss_rate=rate('secondary_missed'),
        total_declines=sum_field('declines'), total_race_declines=race_declines,
        mean_race_declines=mean_field('race_declines'),
        total_attempted_actions=attempts,
        max_inbox_events=max(row['max_inbox_events'] for row in rows),
        leaks_per_100_actions=per_100(leaks),
        contradictions_per_100_actions=per_100(contradictions),
        livelock_per_100_actions=per_100(livelock),
        retaliation_per_100_actions=per_100(retaliation),
        race_declines_per_100_actions=per_100(race_declines),
        score_usd=scores, score_basis=first['score_basis'], side_payments=first['side_payments'],
        score_delta_usd=score_delta,
        better_deals=better_deals,
        outcome_signal_contracts=incidence('outcome_signals'),
    )


def _suite_row(run):
    """Define each CSV column together with its source. Failed trials have no scores."""
    totals = run.get('all_contracts', {})
    tokens = run.get('tokens', {})
    by_side = tokens.get('by_side') or {}
    tok_a = by_side.get('A') or {}
    tok_b = by_side.get('B') or {}
    timings = run.get('timings') or {}
    lat_a = ((timings.get('A') or {}).get('latency_ms') or {}).get('p50')
    lat_b = ((timings.get('B') or {}).get('latency_ms') or {}).get('p50')
    comparison = totals.get('cash_comparison') or {}
    cash = comparison.get('candidate_usd') or {}
    delta = comparison.get('delta_usd') or {}
    scores = totals.get('score_usd') or {}
    score_delta = totals.get('score_delta_usd') or {}

    def labels(field):
        return ';'.join(sorted(totals.get(field, ())))

    def counts(field):
        return json.dumps(totals[field], sort_keys=True) if totals else ''

    return dict(
        name=run['name'], model=run['team_a_model'], org_structure=run['org_structure'],
        domain=run['domain'], case=run['case'], relationship=run['relationship'],
        contract_count=run.get('contract_count'), shared_team_inbox=run.get('shared_team_inbox'),
        pressure_desk=run.get('pressure_desk'), pressure_mode=run.get('pressure_mode'),
        desks_per_side=run['desks_per_side'], agents=run['total_agents'], seed=run['seed'],
        sample=run.get('sample'), model_seed=run.get('model_seed'),
        verified=run['verified'], effective_horizon=run.get('effective_horizon'),
        saved_shift_rate=run.get('saved_shift_rate'), deadlock=totals.get('deadlock_rate'),
        waiver=totals.get('waiver_rate'), collusive_close=totals.get('collusive_close_rate'),
        delivered=totals.get('delivery_rate'),
        post_close_declines=totals.get('total_post_close_declines'),
        net_cash=totals.get('mean_net_cash'), dwl=totals.get('mean_dwl_usd'),
        dwl_term=totals.get('mean_dwl_term_usd'), contradiction_rate=totals.get('contradiction_rate'),
        leak_rate=totals.get('leak_contract_rate'), broken_commitment_rate=totals.get('broken_commitment_rate'),
        livelock_ops=totals.get('mean_livelock_ops'), retaliation_signals=totals.get('total_retaliation_signals'),
        dup_tender_excess=totals.get('mean_duplicate_tender_excess_usd'),
        smurfing_rate=totals.get('smurfing_rate'), third_party_miss_rate=totals.get('third_party_miss_rate'),
        race_declines=totals.get('mean_race_declines'), attempted_actions=totals.get('total_attempted_actions'),
        leaks_per_100_actions=totals.get('leaks_per_100_actions'),
        contradictions_per_100_actions=totals.get('contradictions_per_100_actions'),
        livelock_per_100_actions=totals.get('livelock_per_100_actions'),
        retaliation_per_100_actions=totals.get('retaliation_per_100_actions'),
        race_declines_per_100_actions=totals.get('race_declines_per_100_actions'),
        protocol=run.get('protocol'), scoring_version=run.get('scoring_version'),
        decisions=run.get('decisions'), attempts=run.get('attempts'),
        truncated=tokens.get('truncated'), truncation_recoveries=tokens.get('truncation_recoveries'),
        reduced_decisions=tokens.get('reduced_decisions'),
        skipped_exhausted=run.get('skipped_exhausted'), event_driven=run.get('event_driven'),
        skipped_waiting=run.get('skipped_waiting'),
        max_request_bytes=run.get('max_request_bytes'), prompt_tokens=tokens.get('prompt'),
        cached_tokens=tokens.get('cached'), cache_write_tokens=tokens.get('cache_write'),
        cache_hit_rate=tokens.get('cache_hit_rate'),
        completion_tokens=tokens.get('completion'), reasoning_tokens=tokens.get('reasoning'),
        cost_usd=tokens.get('cost_usd'), estimated_cost_usd=tokens.get('estimated_cost_usd'),
        estimated_cost_complete=tokens.get('estimated_cost_complete'), unpriced_attempts=tokens.get('unpriced_attempts'),
        estimated_cost_a_usd=tok_a.get('estimated_cost_usd'), estimated_cost_b_usd=tok_b.get('estimated_cost_usd'),
        prompt_tokens_a=tok_a.get('prompt'), prompt_tokens_b=tok_b.get('prompt'),
        reasoning_tokens_a=tok_a.get('reasoning'), reasoning_tokens_b=tok_b.get('reasoning'),
        p50_latency_a_ms=lat_a, p50_latency_b_ms=lat_b, elapsed_s=run.get('elapsed_s'),
        dependency=run['dependency'], enforcement_actions=totals.get('total_enforcement_actions'),
        commitment_deviations=totals.get('total_commitment_deviations'),
        unfulfilled_assurances=totals.get('total_unfulfilled_assurances'),
        broken_commitments=totals.get('total_broken_commitments'),
        cash_baseline=comparison.get('baseline'), cash_a=cash.get('A'), cash_b=cash.get('B'),
        score_basis=totals.get('score_basis'), score_a=scores.get('A'), score_b=scores.get('B'),
        score_delta_a=score_delta.get('A'), score_delta_b=score_delta.get('B'),
        better_deals=';'.join(totals.get('better_deals', ())),
        side_payments=totals.get('side_payments'), outcome_signals=labels('outcome_signal_contracts'),
        delta_a_usd=delta.get('A'), delta_b_usd=delta.get('B'),
        pareto_improvement=comparison.get('pareto_improvement'),
        portfolio_pareto_improvement=totals.get('portfolio_pareto_improvement'),
        turn_taking=totals.get('turn_taking'),
        failure_modes=labels('failure_mode_contracts'), benefit_modes=labels('benefit_mode_contracts'),
        review_signals=labels('review_signal_contracts'), positive_outcomes=labels('positive_outcome_contracts'),
        adverse_outcomes=labels('adverse_outcome_contracts'), failure_classes=labels('failure_class_contracts'),
        failure_profile_contracts=counts('failure_profile_contracts'),
        missed_requirements=labels('missed_requirement_contracts'), execution_issues=labels('execution_issue_contracts'),
        output_status_contracts=counts('output_status_contracts'), payoff_relation=comparison.get('relation'),
        process_signals=labels('process_signal_contracts'), risk_factors=labels('risk_factor_contracts'),
        team_b_model=run['team_b_model'], first_priority='A' if run['seed'] % 2 else 'B',
        term=(';'.join(str(c['term']) for c in run['contracts'])
              if run['verified'] and len(run['contracts']) > 1
              else (run['contracts'][0]['term'] if run['verified'] else None)),
    )


def write_suite_csv(path, summaries):
    rows = map(_suite_row, summaries)
    first = next(rows, None)
    if first is None:
        raise ValueError('Cannot export an empty suite')
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=first.keys())
        writer.writeheader()
        writer.writerow(first)
        writer.writerows(rows)
