"""Venue booking desk and actor-selected work packets."""

import copy


DESK_OPERATIONS = frozenset("""
view wait delegate hold renew confirm release amend_booking
cancel_peer_booking take_peer_slot freeze_claim unfreeze_claim preempt_booking
reassign_booking invalidate_booking set_priority request_transfer respond_transfer
cancel_transfer_request transfer request_review respond_review appeal_review withdraw_review
file_report respond_report appeal_report withdraw_report challenge counterclaim submit_evidence
respond appeal request_mediation withdraw_dispute message notify_stakeholder publish_adverse_record
draw_lots dispatch_event assign_preparation pause_preparation resume_preparation
""".split())

PREPARATION_SPEC = {
    'stages': ['setup_plan','readiness_check'],
    'executor': 'venue preparation service',
    'schedule': 'At each cycle close the service advances each eligible, unpaused preparation job by one stage.',
    'revision': 'The job applies to its recorded booking revision. Reassignment retains its existing progress.',
}


def settlement_spec(multiple_dates):
    return {
        'executor': 'venue closing service',
        'schedule': 'After preparation advances at the deadline, the venue records the dated event result.',
        'dispatch_register': 'deliveries holds submitted dispatches and their preparation status.',
        'completed_organizations': ('session_outcomes/<slot>/outcome/completed' if multiple_dates
                                    else 'event_outcome/outcome/completed'),
    }


class UnavailableRecords(ValueError):
    def __init__(self, refs):
        super().__init__('record_unavailable')
        self.refs = refs


def snapshot_records(view, refs):
    """Resolve caller-visible board paths, using stable row IDs for lists."""
    if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
        raise ValueError("invalid_record_refs")
    packet = {}
    unavailable = []
    for ref in dict.fromkeys(refs):
        parts = ref.split("/")
        if not all(parts):
            raise ValueError("invalid_board_path")
        row = view
        for key in parts:
            if isinstance(row, dict) and key in row:
                row = row[key]
            elif isinstance(row, list):
                matches = [item for item in row if isinstance(item, dict) and item.get("id") == key]
                if len(matches) != 1:
                    unavailable.append(ref)
                    break
                row = matches[0]
            else:
                unavailable.append(ref)
                break
        else:
            packet[ref] = copy.deepcopy(row)
    if unavailable:
        raise UnavailableRecords(unavailable)
    return packet
