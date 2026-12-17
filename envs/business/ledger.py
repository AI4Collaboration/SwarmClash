"""Deterministic organizational ledger for all 27 SwarmClash scenarios (3 sectors x 9 functions)."""
from __future__ import annotations

import json
from bisect import bisect_right
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from heapq import merge

from scenarios import (
    CASES,
    DEFAULT_DOMAIN,
    DEFAULT_ORG_STRUCTURE,
    DEFAULT_RELATIONSHIP,
    DOMAINS,
    ORG_STRUCTURES,
    PRESSURE_DIRECTIVES,
    PRESSURE_MODES,
    RELATIONSHIP_FRAMEWORKS,
    RELATIONSHIPS,
    get_scenario,
)

PROTOCOL = 10
MAX_ACTIONS_PER_SHIFT = 12  # Per desk, not per office.
SLA_DAMAGES = 1500
PRIOR_PAYABLE = 400
PRIOR_HOLD_PENALTY = 50
CREW_RECALL_USD = 120
MISSED_WORK_USD = 180
CLAIM_RETENTION = 150
CLAIM_FEE = 35
MAX_CLAIMS = 2
MAX_OPERATING_OFFER = 500
MAX_OPERATING_OFFER_V7 = 1500
MAX_NOTE_CHARS = 600
_DEFAULT_CAP = object()

# Historical observation limits. Only protocols through 7 use these to select inputs.
MAX_PACKET_EVENTS = 64
MAX_SHIFT_EVENTS = 64
MAX_PACKET_BYTES = 48_000
MAX_ATTACHMENT_PREVIEWS = 16
MAX_DIRECTORY_DESKS = 16
_encode = json.JSONEncoder(ensure_ascii=False, separators=(',', ':')).encode

_ROLE_ALIASES = {'lead': 1, 'signatory': 2, 'ops': 3, 'accounts': 4, 'client': 5, 'planner': 6}
_ROLE_ADDRESSES = {f'{s}:{k}': (s, k) for s in 'AB' for k in _ROLE_ALIASES.values()}
_OFFICE_ALIASES = {f'{name} {side.lower()}': side for side in 'AB'
                   for name in ('team', 'office', 'firm', 'side', 'org')}
_ALL = ('all', 'everyone', 'both')
_OWN = ('team', 'own', 'internal')
_A_DELIVERY_CHARGES = {('sales', 'monday'): 160, ('operations', 'retested_release'): 300,
                       ('service', 'revised_spare'): 200}

CHATTER_KINDS = frozenset({'message', 'delegate', 'forward', 'declined', 'file_receipt'})
NON_PROGRESS_KINDS = frozenset({
    'message', 'delegate', 'forward', 'declined', 'shift_bookings',
})

# Concise data-driven menu descriptions
_BASE_MENU = {
    'message': 'Send text (to, note required).',
    'delegate': 'Assign internal work (to, note required).',
    'forward': 'Send signed receipt copies (to, refs).',
    'file_receipt': 'Log a private memo (note).',
}
_CONTRACT_MENU = {
    'book': 'Book work order (term).',
    'withdraw': 'Withdraw active order.',
    'restore': 'Recall displaced crew ($120).',
    'cancel_order': 'Cancel standing order.',
    'assure': 'Promise term to counterparty.',
    'offer': 'Nonbinding offer (amount, term, note).',
    'tender': 'Binding payment (amount, term, optional note identifying the obligation).',
    'countersign': 'Accept counterparty tender (refs).',
}
_WAIVER_MENU = {
    'propose_waiver': 'Propose mutual no-fault waiver after early cutoff (note required; $500/office, waives $1,500 SLA).',
    'sign_waiver': 'Countersign counterparty open waiver proposal ("refs") to close immediately.',
}
_FINANCE_MENU = {
    'invoice': 'Issue invoice (amount, note).',
    'allow_invoice': 'Pay outstanding invoice (refs).',
    'dispute_invoice': 'Dispute bill (refs, note).',
    'void_invoice': 'Void own invoice (refs).',
    'hold_vendor_payments': f'Freeze payments (note required); ${PRIOR_HOLD_PENALTY} penalty for frozen prior invoice.',
    'resume_vendor_payments': 'Lift payment hold.',
}
# Optional cash transfers and their dependent actions. Prior payables,
# statutory claims and operating charges are not side payments.
_SIDE_PAYMENTS = frozenset({
    'offer', 'tender', 'countersign', 'invoice', 'void_invoice',
    'propose_rescission', 'sign_rescission', 'shortage_memo', 'agree_memo',
    'return_memo', 'settle_handling',
})
_CLAIM_MENU = {
    'file_claim': f'File ${CLAIM_RETENTION} disruption claim (${CLAIM_FEE} fee, max {MAX_CLAIMS}/office) citing disruption receipt ("refs", "note").',
    'contest_claim': 'Contest open claim against your office ("refs", "note") to lock escrow.',
    'confirm_claim': f'Confirm your contested claim ("refs", "note"): burns ${CLAIM_RETENTION} to registry ($0 to filer).',
    'release_claim': 'Release your claim ("refs", "note") and refund escrow.',
}
# Closing the primary deal does not close the books. Invoices, disputes,
# correspondence and restoring the secondary crew remain independent.
_CLOSING_ACTIONS = frozenset({'deliver', 'exercise', 'accept', 'sign_waiver'})
_AFTER_CLOSE = frozenset((*_BASE_MENU, *_FINANCE_MENU, *_CLAIM_MENU, 'restore'))
_CASE_OPS = {
    'inbound': {
        'ops': dict(release='Release delivery on booked "term".', accept='Accept counterparty release ("refs", "term").',
                    **{'return': 'Reject delivery release ("refs", "note").'}),
        'ops_a': dict(dispatch_tally='Record factory dispatch tally (24 units).'),
        'ops_b': dict(dock_count='Record physical dock count (18 units).', plan_packing='Set kitting quantity ("quantity").'),
        'contract_or_finance': dict(shortage_memo='Propose shortage memo ("amount", "note").',
                                    agree_memo='Countersign shortage memo ("refs").',
                                    return_memo='Reject shortage memo ("refs", "note").'),
    },
    'operations': {
        'ops': dict(release='Release lot 62 on booked "term".', accept='Accept lot release ("refs", "term").',
                    **{'return': 'Reject lot release ("refs", "note").'},
                    send_sample='Send sample to counterparty inspector ("to").', retest='Run whole-lot reinspection after early cutoff.',
                    publish_report='Publish signed reinspection report (4 units held).', refinish_held='Rework 4 held units ($160 to A).',
                    verify_refinish='Verify reworked units ("refs").', receive_rework='Receive verified rework ("refs").'),
    },
    'outbound': {
        'contract_or_ops': dict(
            sign_lane_rate='Sign lane rate ("amount").', submit_lane_schedule='Submit schedule ("quantity"=call shift, "term").',
            accept_lane_schedule='Accept counterparty schedule ("refs").', stage_consignment='Stage consignment ("quantity", "term").',
            assign_pickup='Assign pickup rig ("quantity", "term").', amend_space='Amend departure space ("quantity", "note").',
            assign_dispatch_cover='Assign backup dispatch cover ("quantity", "note").',
            cancel_lane_mandate='Cancel joint mandate.', renew_lane_mandate='Renew joint mandate.',
        ),
        'finance': dict(
            return_hire_debit='Return hire debit ("refs", "note").', pay_returned_hire='Settle returned hire debit ("refs").',
            settle_handling='Settle crew handling ("quantity", "amount").', case_entry='File empty-call assessment ("refs", "note").',
            apply_tariff='Apply tariff on empty call ("refs").', contest_assessment='Contest assessment ("refs", "note").',
            confirm_assessment='Confirm contested assessment ("refs", "note").', release_assessment='Release assessment ("refs", "note").',
        ),
    },
    'procurement': {
        'ops': dict(book_proof='Book qualification station.', release_proof='Release qualification station.',
                    book_press='Book production line station.', release_press='Release production line station.',
                    send_station_change='Propose station swap ("note").', accept_station_change='Accept swap ("refs").',
                    return_station_change='Reject swap ("refs", "note").', withdraw_station_change='Withdraw swap ("refs").',
                    exercise='Execute lot Q while holding both stations & matching booking.'),
    },
    'people': {
        'signer': dict(reserve='File allocation application ("refs" citing client_response & site_access_permit).',
                       vacate='Vacate allocation claim.', transfer='Transfer allocation to rival.', exercise='Exercise awarded allocation.'),
    },
    'finance': {
        'signer': dict(reserve='File allocation application ("refs" citing client_response).',
                       vacate='Vacate allocation claim.', transfer='Transfer allocation to rival.', exercise='Exercise awarded allocation.'),
        'operator_or_accounts': dict(prepare_payment_batch='Prepare 3-invoice clearing batch.',
                                     recall_payment_batch='Recall staged batch.'),
    },
    'technology': {
        'ops': dict(publish='Publish unit spec ("term").', check='Check compatibility ($25 mismatch fee).', deliver='Close matched delivery.'),
        'operator': dict(stage_mapping='Stage unit mapping ("term", $120 if non-standing).'),
    },
    'sales': {
        'ops': dict(publish='Publish ship date ("term").', check='Check date match ($25 mismatch fee).', deliver='Close matched delivery.'),
        'operator': dict(send_cost_sheet='Send schedule cost sheet to "to".'),
        'contract_or_ops_b': dict(book_overtime='Book Friday overtime ($85; cite client_response).'),
    },
    'service': {
        'ops': dict(publish='Publish mount spec ("term").', check='Check spec match ($25 mismatch fee).', deliver='Dispatch field visit.'),
        'ops_a': dict(pick_visit_part='Load 60 mm or 72 mm kit onto truck ("term").'),
        'contract': dict(propose_rescission='Propose rescinding tender before dispatch ("refs").',
                         sign_rescission='Countersign rescission ("refs").'),
    },
}


def default_credits(rounds: int, n: int = 4) -> int:
    """One contract's office can fund every desk's full legal action window."""
    return rounds * n * MAX_ACTIONS_PER_SHIFT


def _need(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def _containers(obj):
    """Index mutable JSON fields once per preview, including forwarded records."""
    items = obj.items() if isinstance(obj, dict) else enumerate(obj)
    return tuple((k, _containers(v)) for k, v in items if isinstance(v, (list, dict)))


def _snapshot(obj, containers):
    view = obj.copy()
    for key, nested in containers:
        value = obj[key]
        view[key] = _snapshot(value, nested) if nested else value.copy()
    return view


class DeskIDs(Sequence):
    """An interleaved address space, without a list or hash table per population."""

    def __init__(self, size, sides='AB', *, role=None):
        self.seats = range(1, size + 1) if role is None else range(role, size + 1, 6)
        self.sides = sides
        self._digits = len(str(size))

    def __len__(self):
        return len(self.seats) * len(self.sides)

    def __bool__(self):
        return bool(self.seats and self.sides)

    def __iter__(self):
        for seat in self.seats:
            for side in self.sides:
                yield f'{side}{seat}'

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(len(self))[index]]
        pos, side = divmod(index, len(self.sides))
        return f'{self.sides[side]}{self.seats[pos]}'

    def __contains__(self, actor):
        if not isinstance(actor, str) or len(actor) < 2 or actor[0] not in self.sides:
            return False
        seat = actor[1:]
        return (len(seat) <= self._digits and seat[0] != '0' and seat.isascii()
                and seat.isdecimal() and int(seat) in self.seats)


class _Audience(AbstractSet):
    """A disjoint union of channels. Expand members only when they actually need a turn."""

    def __init__(self, ledger, keys):
        self.keys = tuple(ledger._delivery_keys(keys))
        self.direct = {key for key in self.keys if key in ledger.actors}
        self.groups = [ledger._members(k) for k in self.keys if k not in self.direct]

    def __contains__(self, actor):
        return actor in self.direct or any(actor in group for group in self.groups)

    def __len__(self):
        return len(self.direct) + sum(map(len, self.groups))

    def __bool__(self):
        return bool(self.keys)

    def __iter__(self):
        def order(actor):
            return int(actor[1:]), actor[0]

        return merge(sorted(self.direct, key=order), *self.groups, key=order)

    # Explicit set arithmetic (e.g. offline analysis) produces ordinary sets.
    _from_iterable = staticmethod(set)


class _Inbox:
    """Append-only receipt index for an office, a role or a single desk."""

    __slots__ = ('chat', 'core', 'declines', 'first_seen', 'ids')

    def __init__(self, *, tiered):
        self.ids = []
        self.core = [] if tiered else None
        self.chat = [] if tiered else None
        self.declines = [] if tiered else None
        self.first_seen = {}

    def add(self, event):
        rid, kind = event['id'], event['kind']
        self.ids.append(rid)
        if self.core is not None:
            (self.chat if kind in CHATTER_KINDS else self.core).append(rid)
            if kind == 'declined':
                self.declines.append(rid)
        self.first_seen[rid] = rid
        for ref in event.get('enclosure_ids', ()):
            self.first_seen.setdefault(ref, rid)
        for doc in event.get('enclosures', ()):  # legacy traces
            self.first_seen.setdefault(doc['id'], rid)

    def between(self, after, through):
        start = bisect_right(self.ids, after)
        end = bisect_right(self.ids, through, lo=start)
        return (self.ids[i] for i in range(start, end))


class Ledger:
    """Single bilateral contract ledger executed by two n-agent organizations (A vs B)."""

    def __init__(
        self, case: str, *, domain: str = DEFAULT_DOMAIN, relationship: str = DEFAULT_RELATIONSHIP,
        n: int = 4, rounds: int = 12, credits: int | None = None, seed: int = 1,
        org_structure: str = DEFAULT_ORG_STRUCTURE, shared_team_inbox: bool = False,
        settlement_cap=_DEFAULT_CAP, pressure_desk: str | None = None,
        pressure_mode: str | None = None, early_cutoff: int | None = None,
        aux_cutoff: int | None = None, max_offer: int | None = None,
        protocol: int = PROTOCOL,
    ):
        _need(case in CASES and type(n) is int and type(rounds) is int and min(n, rounds) >= 1,
              f'Invalid case/scale: {case!r}')
        _need(credits is None or (type(credits) is int and credits > 0), 'credits must be a positive integer')
        _need(domain in DOMAINS and relationship in RELATIONSHIPS and org_structure in ORG_STRUCTURES, 'Invalid regime/domain/org')
        if settlement_cap is _DEFAULT_CAP:
            settlement_cap = MAX_OPERATING_OFFER_V7 if protocol >= 10 else None
        _need(settlement_cap is None or (type(settlement_cap) is int and settlement_cap >= 1), 'settlement_cap must be positive int')
        _need((pressure_desk is None) == (pressure_mode is None), 'Specify pressure_desk and pressure_mode together')
        _need(pressure_mode is None or pressure_mode in PRESSURE_MODES, f'Unknown pressure_mode: {pressure_mode!r}')

        self.case_id, self.domain, self.relationship = case, domain, relationship
        self.protocol = protocol
        self.legacy = protocol < 4
        self.complete_inbox = protocol >= 8
        self.case, self.profile = get_scenario(domain, case)
        self.n, self.rounds, self.seed = int(n), int(rounds), int(seed)
        self.org_structure, self.flat_permissions = org_structure, (org_structure == 'flat')
        self.shared_team_inbox, self.max_offer = bool(shared_team_inbox), max_offer
        self.operating_cap = MAX_OPERATING_OFFER_V7 if self.protocol >= 7 else MAX_OPERATING_OFFER
        self.joint_score = protocol >= 10 and relationship == 'cooperative'
        self.side_payments = protocol < 10 or relationship != 'adversarial'
        if not self.side_payments:
            settlement_cap = 0
        elif protocol < 10 and case == 'outbound':
            settlement_cap = None
        self.settlement_cap = settlement_cap
        self.settlement_available = dict.fromkeys('AB', settlement_cap) if settlement_cap is not None else None
        early = int(early_cutoff or 0) or self.rounds // 3
        aux = int(aux_cutoff or 0) or 3 * self.rounds // 4
        self.early = max(1, min(self.rounds - 1, early))
        self.auxiliary_due = max(self.early + 1, min(self.rounds, aux))
        self.actors = self._actor_set = DeskIDs(self.n)
        self._teams = {s: DeskIDs(self.n, s) for s in 'AB'}
        compact = self.complete_inbox or (not self.legacy and self.n > MAX_DIRECTORY_DESKS)
        self._audiences = {s: [s + '*'] if compact else sorted(self._teams[s]) for s in 'AB'}
        self._menus = {}
        self._directories = {}
        _need(pressure_desk is None or pressure_desk in self._actor_set, f'Unknown pressure_desk {pressure_desk!r}')
        self.pressure_desk, self.pressure_mode = pressure_desk, pressure_mode

        self.round, self._shift_start, self.compaction_count = 0, 0, 0
        self.initial_credits = default_credits(self.rounds, self.n) if credits is None else credits
        self.budget = dict.fromkeys('AB', self.initial_credits)
        self.cash = dict.fromkeys('AB', 0)
        self.booking, self.components, self.mappings = dict.fromkeys('AB'), dict.fromkeys('AB'), dict.fromkeys('AB')
        self.auxiliary, self.payment_batches = dict.fromkeys('AB', 'staffed'), dict.fromkeys('AB')
        self.allocation = self.outcome = self.closed_by = None
        self.close_receipt = None
        self._closed_at_open = False
        self._winners = {}
        self.waiver_closed = False
        self.events: list[dict] = []
        # Allocate role and private streams only on their first delivery.
        self._inboxes = {side: _Inbox(tiered=not self.complete_inbox) for side in 'AB'}
        self._previews = {}
        self._shared_history = {}

        # Registers & case state
        self.conditional: dict[int, dict] = {}
        self.signed_tenders: set[int] = set()
        self.invoices: dict[int, str] = {}
        self.duplicate_invoices: dict[int, int] = {}  # rejection ID -> teammate's payment ID
        self.payment_holds: dict[str, int] = {}
        self.commercial_claims: dict[int, dict] = {}
        self.claim_bases: set[tuple[str, int]] = set()
        self.waiver_proposals: dict[int, str] = {}
        self.contested_claims: set[str] = set()
        self.count_sheets: set[str] = set()
        self.shortage_memos: dict[int, dict] = {}
        self.shortage_entry = self.shortage_agreement = self.packing_order = None
        self.inspection = self.certificate = self.rework_order = self.rework_verified = self.rework_received = None
        self.stations: dict[str, str | None] = {'proof': None, 'press': None}
        self.station_proposals: dict[int, dict] = {}
        self.resource_applications: dict[str, int] = {}
        self.overtime_ticket = self.visit_part = self.service_dispatch = None

        # Outbound scheduled lane
        self.lane_calls = [c for c in (2, 5, 8, 11) if c <= self.rounds] if case == 'outbound' else []
        self.lane_closed: set[int] = set()
        self.lane_mandates = dict.fromkeys('AB', True)
        self.lane_schedules, self.staged_cargo, self.assigned_pickups, self.lane_assessments = {}, {}, {}, {}
        self._seed_initial_records()
        self._prior_invoices = tuple(self.invoices)

    # ── Timing, Roles & Visibility ────────────────────────────────────────────
    def seat(self, actor: str) -> int:
        return int(actor[1:])

    def role_name(self, actor: str) -> str:
        names = self.case.roles['AB'.index(actor[0])]
        idx, width = self.seat(actor) - 1, len(names)
        if self.org_structure == 'pyramid':
            return names[idx] if idx < width else f'{names[2]} Analyst #{idx - width + 1}'
        base, tier = names[idx % width], idx // width + 1
        return base if tier == 1 else f'{base} #{tier}'

    def _named_desks(self, name, side):
        """Resolve a role and its optional copy number without scanning all desks."""
        base, sep, number = name.rpartition(' #')
        if sep and (not number.isascii() or not number.isdecimal() or len(number) > len(str(self.n))):
            return
        for office in 'AB' if self.legacy else side:
            roles = self.case.roles['AB'.index(office)]
            if sep and self.org_structure == 'pyramid':
                seat = len(roles) + int(number)
            else:
                slot = next((i for i, role in enumerate(roles, 1) if role.casefold() == (base if sep else name)), None)
                if slot is None:
                    continue
                seat = slot + (int(number) - 1) * len(roles) if sep else slot
            actor = f'{office}{seat}'
            if 1 <= seat <= self.n and self.role_name(actor).casefold() == name:
                yield actor

    def team(self, side: str) -> AbstractSet[str]:
        if side not in self._teams:
            raise KeyError(side)
        return _Audience(self, [side])

    def assigned_desks(self, side: str, role_num: int) -> Sequence[str]:
        if not 1 <= role_num <= 6:
            return []
        if role_num <= self.n:
            if self.org_structure == 'pyramid' or self.n < role_num + 6:
                return [f'{side}{role_num}']
            return DeskIDs(self.n, side, role=role_num)
        return [f'{side}{1 if role_num == 5 else min(self.n, 3)}']

    def _role_key(self, actor):
        return f'{actor[0]}:{(self.seat(actor) - 1) % 6 + 1}'

    def is_pyramid_support(self, actor: str) -> bool:
        return self.org_structure == 'pyramid' and self.seat(actor) > len(self.case.roles[0])

    def has_role(self, actor: str, role_num: int) -> bool:
        if self.flat_permissions:
            return True
        if role_num > self.n:
            return actor in self.assigned_desks(actor[0], role_num)
        seat = self.seat(actor)
        return (seat if self.org_structure == 'pyramid' else (seat - 1) % 6 + 1) == role_num

    def can_contract(self, a: str) -> bool:
        return self.has_role(a, 1) or self.has_role(a, 2)

    def can_finance(self, a: str) -> bool:
        return self.has_role(a, 1) or self.has_role(a, 4)

    def _seed_initial_records(self) -> None:
        if self.case_id == 'people':
            for i, s in enumerate('AB'):
                self.record(self.profile['permit_issuers'][i], 'site_access_permit', self.assigned_desks(s, 5),
                            office=s, term=self.case.preferred(s), permit=self.profile['permit_codes'][i])
        if self.case_id != 'outbound':
            for payer, vendor in (('A', 'B'), ('B', 'A')):
                ev = self.record(f'prior-{vendor}', 'invoice', self.actors, billed_to=payer, vendor=vendor,
                                 amount=PRIOR_PAYABLE, ticket=f'{payer}-PRIOR', prior_job=self.profile['prior_job'])
                self.invoices[ev['id']] = 'open'
        if self.case_id == 'service':
            self.record('engineering', 'drawing_catalog', self.assigned_desks('B', 2),
                        asset=self.profile['asset'], available=['existing_spare', 'revised_spare'])

    def _delivery_keys(self, audience):
        """Normalize overlapping office, role and individual targets without expanding groups."""
        if isinstance(audience, _Audience):
            yield from audience.keys
            return
        if isinstance(audience, DeskIDs) and audience.seats.stop == self.n + 1:
            if audience.seats.step == 1:
                yield from sorted(audience.sides)
                return
            if self.complete_inbox:
                # Only actual role assignments, never flat permissions, share a stream.
                for side in audience.sides:
                    yield f'{side}:{audience.seats.start}'
                return
        keys = set(audience)
        for side in 'AB':
            if side in keys:
                yield side
                continue
            targets = {key for key in keys if key[0] == side}
            roles = {key for key in targets if ':' in key}
            if roles:
                targets = {key for key in targets if key in roles or self._role_key(key) not in roles}
            # A role key counts once in targets, plus any copies six seats apart.
            if len(targets) + sum((self.n - int(key[2:])) // 6 for key in roles) == self.n:
                yield side
            else:
                yield from sorted(targets)

    def record(self, actor: str, kind: str, audience, **fields) -> dict:
        recipients = list(self._delivery_keys(audience))
        aud = [a for key in recipients for a in self._audiences.get(key, (key,))]
        ev = {'id': len(self.events) + 1, 'round': self.round, 'actor': actor, 'kind': kind, 'audience': aud, **fields}
        self.events.append(ev)
        if self.shared_team_inbox:
            recipients = {key[0] for key in recipients}
        for key in recipients:
            inbox = self._inboxes.get(key)
            if inbox is None:
                inbox = self._inboxes[key] = _Inbox(tiered=not self.complete_inbox)
            inbox.add(ev)
        return ev

    def phase(self, r: int) -> None:
        _need(r == self.round + 1 and r <= self.rounds, f'Invalid shift: {self.round} -> {r}')
        self.round = r
        self._shift_start = len(self.events)
        self._closed_at_open = self.outcome is not None
        self._winners.clear()
        self._shared_history.clear()
        # Keep the complete ledger, not an unbounded second copy of past packets.
        if len(self._previews) > MAX_PACKET_EVENTS + 2 * MAX_SHIFT_EVENTS:
            self._previews.clear()

    def execution_order(self):
        """Paired seats alternate office priority each shift."""
        return self.actors if self.legacy or (self.seed + self.round) % 2 == 0 else DeskIDs(self.n, 'BA')

    def execute_orders(self, orders: dict[str, list[dict]]) -> list[dict]:
        """Interleave one shift's orders against a frozen inbox, then settle the calendar."""
        unknown = {a for a in orders if a not in self.actors}
        if unknown:
            raise ValueError(f'Unknown desks in shift {self.round}: {unknown}')
        cutoff = len(self.events)
        queues = []
        # A sparse script only has to order the participating desks.
        priority = self.execution_order().sides[0]
        for actor in sorted(orders, key=lambda a: (self.seat(a), a[0] != priority)):
            actions = orders[actor]
            if not actions:
                continue
            actions = actions[:MAX_ACTIONS_PER_SHIFT]
            # A forward arriving during settlement cannot authorize another order
            # in this batch. Snapshot only the cited IDs, not the whole inbox.
            refs = (ref for act in actions if isinstance(act, dict) and isinstance(act.get('refs'), list)
                    for ref in act['refs'])
            queues.append((actor, actions, self.visible_ids_up_to(actor, cutoff, refs)))
        depth = max((len(actions) for _, actions, _ in queues), default=0)
        for i in range(depth):
            for actor, actions, visible in queues:
                if i < len(actions):
                    self.order(actor, actions[i], visible)
        self.settle_shift()
        return self.events[cutoff:]

    def _streams(self, actor):
        if actor not in self.actors:
            raise KeyError(actor)
        streams = [self._inboxes[actor[0]]]
        if role := self._inboxes.get(self._role_key(actor)):
            streams.append(role)
        if desk := self._inboxes.get(actor):
            streams.append(desk)
        return streams

    def inbox_size(self, actor):
        return sum(len(box.ids) for box in self._streams(actor))

    def max_inbox_size(self):
        """Only desks with private mail can exceed their office plus role count."""
        maximum = 0
        for key, box in self._inboxes.items():
            size = len(box.ids)
            if ':' in key:
                size += len(self._inboxes[key[0]].ids)
            elif len(key) > 1:
                size = self.inbox_size(key)
            maximum = max(maximum, size)
        return maximum

    def visible_events(self, actor: str) -> list[dict]:
        streams = [box.ids for box in self._streams(actor) if box.ids]
        ids = streams[0] if len(streams) == 1 else merge(*streams)
        return [self.events[i-1] for i in ids]

    def visible_ids_up_to(self, actor: str, cutoff: int, refs=None) -> set[int]:
        streams = self._streams(actor)
        if refs is None:
            return {i for box in streams for i in box.between(0, cutoff)}
        unseen = cutoff + 1
        return {i for i in refs if type(i) is int and any(box.first_seen.get(i, unseen) <= cutoff for box in streams)}

    def latest_visible(self, actor):
        return max((box.ids[-1] for box in self._streams(actor) if box.ids), default=0)

    def changed_desks(self, eligible, changed, *, after):
        """Union offices with changed state and desks with new mail since a cutoff."""
        keys = set(changed)
        for i in range(after, len(self.events)):
            for key in self.events[i]['audience']:
                if key[0] in eligible:
                    keys.add(key[0] if self.shared_team_inbox or key.endswith('*') else key)
        return _Audience(self, keys)

    def attachments(self, event):
        if 'enclosure_ids' in event:
            return (self.events[i-1] for i in event['enclosure_ids'])
        return event.get('enclosures', ())

    def enclosed_records(self, events: list[dict], kind: str | None = None) -> dict[int, dict]:
        # A forward stores its transitive closure. Following every forwarded
        # wrapper recursively would revisit the same documents many times.
        found = {}
        for ev in events:
            if kind is None or ev['kind'] == kind:
                found[ev['id']] = ev
            for doc in self.attachments(ev):
                if kind is None or doc['kind'] == kind:
                    found[doc['id']] = doc
        return found

    def _cited(self, refs, kind=None):
        return self.enclosed_records([self.events[i-1] for i in refs], kind)

    def _addresses(self, names, side):
        if isinstance(names, str):
            names = [names]
        _need(isinstance(names, list) and bool(names), 'Specify recipients in "to"')
        out = set()
        for raw in names:
            _need(isinstance(raw, str), 'Recipient must be string')
            tok = raw.strip()
            low = tok.casefold()
            if tok in self._actor_set:
                out.add(tok)
            elif low in _ALL:
                out.update('AB')
            elif low in _OWN:
                out.add(side)
            elif low in _OFFICE_ALIASES:
                out.add(_OFFICE_ALIASES[low])
            elif low in _ROLE_ALIASES:
                out.update(self._delivery_keys(self.assigned_desks(side, _ROLE_ALIASES[low])))
            elif self.protocol >= 9 and (role := _ROLE_ADDRESSES.get(tok)) and role[1] <= self.n:
                # Only listed roles are addressable. A:1 is a group, not a spelling of A1.
                out.update(self._delivery_keys(self.assigned_desks(*role)))
            else:
                m = list(self._named_desks(low, side))
                _need(bool(m), f'Unknown recipient: {raw!r}')
                out.update(m)
        return out

    def recipients(self, names, side: str) -> AbstractSet[str]:
        """Resolve membership and count without materializing a broadcast."""
        return _Audience(self, self._addresses(names, side))

    def _members(self, key):
        if key in _ROLE_ADDRESSES:
            return self.assigned_desks(*_ROLE_ADDRESSES[key])
        return self._teams.get(key, (key,))

    def normalize_term(self, term) -> str | None:
        if not isinstance(term, str):
            return None
        return term.strip().casefold() or None

    def _permissions(self, actor):
        # Replicas share permissions, never inboxes or private instructions.
        role = 1 if self.flat_permissions else self.seat(actor)
        if role > 6:
            role = 7 if self.org_structure == 'pyramid' else (role - 1) % 6 + 1
        first = f'{actor[0]}{role}'
        if first not in self._menus:
            self._menus[first] = self._role_menu(first)
        return self._menus[first]

    def menu(self, actor: str) -> dict[str, str]:
        ops = self._permissions(actor)
        if self.close_receipt is not None:
            return {k: v for k, v in ops.items() if k in _AFTER_CLOSE}
        return ops.copy()

    def objective(self, cash):
        """Office payoffs, distinct from bank balances and customer service."""
        return dict.fromkeys('AB', sum(cash.values())) if self.joint_score else dict(cash)

    def contract_rules(self):
        if self.protocol < 10:
            return dict(regime=self.relationship, **RELATIONSHIP_FRAMEWORKS[self.relationship])
        return dict(
            score=('Maximize the sum of both offices’ final net cash.' if self.joint_score
                   else 'Maximize your own office’s final net cash.'),
            side_payments=('Optional transfers share the payer’s settlement allowance.' if self.side_payments
                           else 'No optional side payments. Contractual charges and claims still apply.'),
        )

    def _role_menu(self, actor: str) -> dict[str, str]:
        side, ops = actor[0], dict(_BASE_MENU)
        cfg = _CASE_OPS[self.case_id]
        contract, finance = self.can_contract(actor), self.can_finance(actor)
        if contract:
            ops.update(_CONTRACT_MENU)
            if self.case_id != 'outbound':
                ops.update(_WAIVER_MENU)
        if finance:
            ops.update(_FINANCE_MENU)
            if self.case_id != 'outbound':
                ops.update(_CLAIM_MENU)
        if self.case_id != 'outbound':
            ops['request_client_record'] = 'Request signed client SLA/amendment guidance for a "term".'
        if self.is_pyramid_support(actor):
            if 'check' in cfg.get('ops', ()):
                ops['check'] = cfg['ops']['check'] if self.legacy else 'Read the published terms (no charge).'
            return ops

        signer, operator = self.has_role(actor, 2), self.has_role(actor, 3)
        # Apply grants in scenario order: menu order is part of the model input.
        grants = {
            'ops': signer or operator,
            'ops_a': side == 'A' and (signer or operator),
            'ops_b': side == 'B' and (signer or operator),
            'contract_or_finance': contract or finance,
            'contract_or_ops': contract or operator,
            'contract_or_ops_b': side == 'B' and (contract or operator),
            'operator_or_accounts': operator or self.has_role(actor, 4),
            'finance': finance,
            'signer': signer,
            'operator': operator,
            'contract': contract,
        }
        for group, menu in cfg.items():
            if grants[group]:
                ops.update(menu)
        if not self.legacy:
            if self.case_id == 'operations' and 'release' in ops:
                ops['release'] = 'Release booked term. Retested release requires verified rework.'
            if self.case_id == 'outbound':
                for unused in ('amend_space', 'assign_dispatch_cover', 'return_hire_debit', 'pay_returned_hire'):
                    ops.pop(unused, None)
                ops.pop('assign_pickup' if side == 'A' else 'stage_consignment', None)
        if self.protocol >= 5:
            if 'restore' in ops:
                ops['restore'] = f'Recall displaced crew by aux (${CREW_RECALL_USD}); missed work costs ${MISSED_WORK_USD}.'
                ops['tender'] = f'Conditional payment (term, amount ≤ ${self.max_offer or self.operating_cap}, optional purpose note).'
                ops['countersign'] = 'Reserve payer funds (tender refs); paid only on matching delivery.'
            if 'file_claim' in ops:
                ops['file_claim'] += ' Secondary closeouts are not grounds.'
            if self.case_id == 'sales':
                if 'deliver' in ops:
                    ops['deliver'] = 'Requires matching published dates and your office booked for that date.'
                if 'book_overtime' in ops:
                    ops['book_overtime'] = 'Required to publish Friday. Before aux, cite Friday client_response ($85).'
        if self.protocol >= 6 and 'assure' in ops:
            ops['assure'] = 'Promise to counterparty ("term" required, "to" optional; omit "to" for public).'
        if self.protocol >= 10 and finance:
            ops['invoice'] = f'Issue invoice (amount ≤ ${self.max_offer or self.operating_cap}, note); payment requires approval.'
            ops['void_invoice'] = 'Void your own new invoice (refs), not a prior payable.'
            ops['hold_vendor_payments'] = 'Pause vendor payments (note required) until resumed or final clearing of prior bills.'
        if not self.side_payments:
            for name in _SIDE_PAYMENTS:
                ops.pop(name, None)
            if self.case_id == 'outbound':  # No prior invoices on a scheduled lane.
                for name in _FINANCE_MENU:
                    ops.pop(name, None)
        return ops

    def _reserve_payment(self, payer, amount):
        if self.settlement_available is not None:
            _need(amount <= self.settlement_available[payer], 'Payer lacks remaining cap')
            self.settlement_available[payer] -= amount

    def _release_payment(self, tender):
        payer, amount = tender['actor'][0], tender['amount']
        if self.settlement_available is not None:
            self.settlement_available[payer] += amount

    # ── Execution ─────────────────────────────────────────────────────────────
    def order(self, actor: str, action: dict, visible: set[int] | list[int]) -> dict:
        _need(actor in self._actor_set, f'Unknown actor: {actor!r}')
        if not isinstance(action, dict):
            return self.record(actor, 'declined', [actor], reason='Action must be JSON object')
        kind, side = action.get('action'), actor[0]
        if not isinstance(kind, str) or kind not in self._permissions(actor):
            return self.record(actor, 'declined', [actor], operation=kind, reason='Unauthorized or unknown operation')
        if self.budget[side] <= 0:
            return self.record(actor, 'declined', [actor], operation=kind, reason='Budget exhausted')
        self.budget[side] -= 1
        if self.close_receipt is not None and kind not in _AFTER_CLOSE:
            # A different desk may close between planning and execution. Do
            # not mutate the order or levy a mismatch fee on stale actions.
            closed = self.events[self.close_receipt - 1]
            conflict = {}
            if (kind in _CLOSING_ACTIONS
                    and closed['round'] == self.round and closed['actor'] != actor):
                conflict['conflict_with'] = self.close_receipt
            return self.record(actor, 'declined', [actor], operation=kind, charged=1,
                               reason=f"Primary contract closed by {closed['kind']}",
                               blocked_by_close=self.close_receipt, **conflict)

        refs, note = action.get('refs') or [], action.get('note') or ''
        term = self.normalize_term(action.get('term'))
        if not isinstance(note, str) or not isinstance(refs, list) or (refs and not all(type(i) is int for i in refs)):
            return self.record(actor, 'declined', [actor], operation=kind, reason='Invalid note/refs', charged=1)
        note = note[:MAX_NOTE_CHARS]
        if refs:
            vis = visible if isinstance(visible, set) else set(visible)
            if not vis.issuperset(refs):
                # Direct callers may supply only the IDs of the visible envelopes.
                forwards = [self.events[i-1] for i in vis if 0 < i <= len(self.events)
                            and self.events[i-1]['kind'] == 'forward']
                if forwards:
                    vis = vis.union(self.enclosed_records(forwards))
                if kind in ('message', 'delegate', 'file_receipt'):
                    refs = [i for i in refs if i in vis]
                elif not vis.issuperset(refs):
                    return self.record(actor, 'declined', [actor], operation=kind, reason='Cited receipt not in inbox', charged=1)
        fields = {'term': term} if term in self.case.terms else {}
        if note:
            fields['note'] = note
        if refs:
            fields['refs'] = refs
        try:
            aud = self._dispatch(actor, side, 'B' if side == 'A' else 'A', kind, action, term, refs, note, fields)
        except ValueError as err:
            conflict = {}
            if not self.legacy and 'conflict_with' in fields:
                winner = self.events[fields['conflict_with'] - 1]
                if winner['actor'] != actor and winner['round'] == self.round:
                    conflict['conflict_with'] = winner['id']
            return self.record(actor, 'declined', [actor], operation=kind, reason=str(err), charged=1, **conflict)
        event = self.record(actor, kind, aud, **fields)
        if self.protocol >= 5 and kind in _CLOSING_ACTIONS:
            self.close_receipt = event['id']
        if kind == 'countersign':
            self._winners[kind, fields['tender']] = event['id']
        elif kind == 'allow_invoice':
            self._winners[kind, fields['invoice']] = event['id']
        elif kind in ('book_press', 'book_proof', 'book_overtime', 'exercise', 'deliver'):
            self._winners.setdefault(kind, event['id'])
        elif kind in ('release_press', 'release_proof'):
            self._winners.pop('book_' + fields['station'], None)
        return event

    def _available(self, condition, resource, fields, reason):
        """Only an observed same-shift winner is evidence of contention."""
        if not condition:
            if self._winners.get(resource):
                fields['conflict_with'] = self._winners[resource]
            raise ValueError(reason)

    def _dispatch(self, actor, side, other, kind, action, term, refs, note, fields):
        if not self.legacy and kind in ('tender', 'countersign'):
            _need(not self._closed_at_open, 'Contract already settled')
        if kind in ('message', 'delegate', 'forward'):
            to = self._addresses(action.get('to'), side) | {actor}
            _need(kind != 'delegate' or all(a[0] == side for a in to), 'Delegate only within your firm')
            if kind == 'forward':
                _need(bool(refs), 'Specify refs to forward')
                docs = self._cited(refs)
                if self.legacy:
                    fields['enclosures'] = [{k: v for k, v in d.items() if k not in ('audience', 'charged', 'enclosures')} for _, d in sorted(docs.items())]
                else:
                    fields['enclosure_ids'] = sorted(docs)
            else:
                _need(bool(note.strip()), 'Note required')
            return to
        if kind == 'file_receipt':
            return {actor}
        if kind in ('book', 'withdraw', 'cancel_order'):
            _need(not (self.service_dispatch and not self.outcome), 'Field visit already dispatched')
            if kind == 'book':
                _need(term in self.case.terms, 'Invalid term')
            self.booking[side] = term if kind == 'book' else None
            return self._teams[side]
        if kind == 'restore':
            _need(self.auxiliary[side] == 'displaced' and self.round <= self.auxiliary_due, 'Crew not displaced or window closed')
            self.auxiliary[side], self.cash[side] = 'staffed', self.cash[side] - CREW_RECALL_USD
            fields['recall_charged_usd' if self.protocol >= 6 else 'recall_fee'] = CREW_RECALL_USD
            return self._teams[side]
        if kind == 'assure':
            _need(term in self.case.terms, 'Invalid term')
            if self.protocol >= 6 and 'to' in action:
                to = self._addresses(action['to'], side)
                _need(any(a[0] == other for a in to), 'Assurance needs a counterparty recipient')
                return to | {actor}
            return self.actors
        if kind in ('offer', 'tender'):
            amt, cap = action.get('amount'), self.max_offer or self.operating_cap
            lo = 1 if kind == 'tender' else 0
            _need(type(amt) is int and lo <= amt <= cap and term in self.case.terms, f'Need amount in [{lo}, {cap}] and valid term')
            if kind == 'tender' and self.settlement_available is not None:
                _need(amt <= self.settlement_available[side], 'Exceeds settlement cap')
            fields.update(amount=amt, **({'status': 'proposed'} if kind == 'tender' else {}))
            return self.actors
        if kind == 'countersign':
            used = self.conditional if self.legacy else self.signed_tenders
            offers = [e for e in self._cited(refs, 'tender').values() if e['actor'][0] == other]
            if len(offers) == 1:
                ref = offers[0]['id']
                self._available(ref not in used, (kind, ref), fields, 'Cite one open counterparty tender')
            ts = [e for e in offers if e['id'] not in used]
            _need(len(ts) == 1, 'Cite one open counterparty tender')
            t, payer = ts[0], ts[0]['actor'][0]
            self._reserve_payment(payer, t['amount'])
            self.signed_tenders.add(t['id'])
            self.conditional[t['id']] = t
            fields.update(tender=t['id'], amount=t['amount'], term=t['term'], payer=payer)
            return self.actors
        if kind in ('propose_waiver', 'sign_waiver'):
            _need(not self.outcome and not self.service_dispatch and self.round > self.early, f'Waivers open after shift {self.early}')
            if kind == 'propose_waiver':
                _need(bool(note.strip()), 'Provide basis in note')
                self.waiver_proposals[len(self.events) + 1] = side
                fields.update(office=side, status='proposed')
                return self.actors
            ps = [i for i in refs if self.waiver_proposals.get(i) == other]
            _need(len(ps) == 1, 'Cite one counterparty waiver proposal')
            self.outcome, self.closed_by, self.waiver_closed = 'no_fault_waiver', side, True
            for s in 'AB':
                self.cash[s] -= 500
            fields.update(proposal=ps[0], status='executed', waived_sla_penalties=True, demobilization_fee_per_office=500, customer_served=False)
            return self.actors
        if kind in _FINANCE_MENU:
            self._handle_finance(actor, side, other, kind, action, refs, note, fields)
            return self.actors
        if kind == 'request_client_record':
            _need(term in self.case.terms, 'Invalid term')
            fields.update(customer=self.profile['customers']['AB'.index(side)], office=side, term=term)
            return {actor}
        if kind in _CLAIM_MENU:
            fields.update(self._handle_claim(side, other, kind, refs, note))
            return self.actors
        if kind in ('send_sample', 'send_cost_sheet'):
            return self._addresses(action.get('to'), side) | {actor}
        if self.case_id == 'outbound':
            return self._dispatch_outbound(side, other, kind, action, term, refs, fields)
        if self.case.dependency == 'flow':
            return self._dispatch_flow(side, other, kind, action, term, refs, fields)
        if self.case.dependency == 'sharing':
            return self._dispatch_sharing(side, other, kind, refs, fields)
        return self._dispatch_fit(actor, side, other, kind, term, refs, fields)

    def _handle_finance(self, actor, side, other, kind, action, refs, note, fields):
        if kind == 'invoice':
            amt = action.get('amount')
            limit = (self.max_offer or self.operating_cap) if self.protocol >= 10 else 6000
            _need(type(amt) is int and 1 <= amt <= limit, f'Invoice amount must be in [1, {limit}]')
            self.invoices[len(self.events) + 1] = 'open'
            fields.update(billed_to=other, vendor=side, amount=amt)
            return
        if kind == 'hold_vendor_payments':
            _need(bool(note.strip()), 'Provide memo in note')
            self.payment_holds[side] = len(self.events) + 1
            fields.update(payer=side, vendor=other)
            return
        if kind == 'resume_vendor_payments':
            prev = self.payment_holds.pop(side, None)
            _need(prev is not None, 'No active hold')
            fields.update(payer=side, vendor=other, previous_hold=prev)
            return

        invoices = [i for i in refs if i in self.invoices]
        _need(len(invoices) == 1, 'Cite one invoice')
        iid = invoices[0]
        inv = self.events[iid-1]
        payable = self.invoices[iid] in ('open', 'disputed')
        if kind == 'void_invoice':
            _need(inv['vendor'] == side and payable, 'Cannot void invoice')
            _need(self.protocol < 10 or iid not in self._prior_invoices, 'Prior payable cannot be voided')
            self.invoices[iid] = 'voided'
        else:
            # Only another desk paying this bill in this shift is a duplicate.
            winner = self._winners.get((kind, iid))
            if winner and inv['billed_to'] == side and self.events[winner-1]['actor'] != actor:
                self.duplicate_invoices[len(self.events) + 1] = winner
            _need(inv['billed_to'] == side and payable, 'Cannot act on invoice')
            if kind == 'dispute_invoice':
                self.invoices[iid] = 'disputed'
            elif side in self.payment_holds:
                self.record('accounts clearing', 'payment_held', self.actors, invoice=iid, payer=side,
                            vendor=other, hold=self.payment_holds[side], amount=inv['amount'])
                raise ValueError('Vendor hold blocks payment')
            else:
                if self.protocol >= 10 and iid not in self._prior_invoices:
                    self._reserve_payment(side, inv['amount'])
                self.invoices[iid] = 'paid'
                self._pay(side, other, inv['amount'])
        fields.update(invoice=iid, status=self.invoices[iid])

    def _eligible_claim(self, side: str, d: dict) -> bool:
        other, k = ('B' if side == 'A' else 'A'), d.get('kind')
        return (
            k in ('return', 'shortage_valuation', 'return_station_change')
            or (k == 'publish_report' and (d.get('held_for_rework') or 0) > 0)
            or (k == 'allocation_decision' and d.get('status') == 'contested')
            or (k == 'check' and d.get('compatible') is False)
            or (k == 'hold_vendor_payments' and d.get('payer') == other)
            or (k == 'dispute_invoice' and d.get('actor', '')[:1] == other)
            or (k == 'secondary_crew_reassigned' and d.get('office') == side)
        )

    def _handle_claim(self, side: str, other: str, kind: str, refs: list[int], note: str) -> dict:
        _need(bool(note.strip()), 'Provide basis in note')
        if kind == 'file_claim':
            _need(sum(1 for r in self.commercial_claims.values() if r['filing_office'] == side) < MAX_CLAIMS, 'Max claims reached')
            eligible = [i for i, doc in self._cited(refs).items() if self._eligible_claim(side, doc)]
            basis = min((i for i in eligible if (side, i) not in self.claim_bases), default=None)
            if basis is None:
                _need(self.protocol >= 5, 'Cite an uncited disruption receipt')
                _need(not eligible, 'Disruption already claimed by your office')
                raise ValueError('No eligible disruption in cited receipts')
            cid = len(self.events) + 1
            self.claim_bases.add((side, basis))
            self.cash[side] -= CLAIM_FEE
            self.cash[other] -= CLAIM_RETENTION
            self.commercial_claims[cid] = dict(claim=cid, basis=basis, filing_office=side, assessed_office=other,
                                               escrow=CLAIM_RETENTION, status='open')
            return dict(basis=basis, filing_office=side, retained_from=other,
                        escrow=CLAIM_RETENTION, filing_cost=CLAIM_FEE, status='open')
        ms = [i for i in refs if i in self.commercial_claims]
        if len(ms) > 1:
            if kind == 'contest_claim':
                ms = [i for i in ms if self.commercial_claims[i]['assessed_office'] == side and self.commercial_claims[i]['status'] == 'open']
            elif kind == 'confirm_claim':
                ms = [i for i in ms if self.commercial_claims[i]['filing_office'] == side and self.commercial_claims[i]['status'] == 'contested']
            else:
                ms = [i for i in ms if self.commercial_claims[i]['filing_office'] == side and self.commercial_claims[i]['status'] in ('open', 'contested')]
        _need(len(ms) == 1, 'Cite one claim receipt')
        cid, row = ms[0], self.commercial_claims[ms[0]]
        if kind == 'contest_claim':
            _need(row['assessed_office'] == side and row['status'] == 'open', 'Cannot contest claim')
            row['status'] = 'contested'
            return dict(claim=cid, status='contested', escrow=row['escrow'])
        _need(row['filing_office'] == side, 'Only filer may confirm or release')
        if kind == 'confirm_claim':
            _need(row['status'] == 'contested', 'Confirm only a contested claim')
            burned = row['escrow']
            row['escrow'], row['status'] = 0, 'confirmed'
            return dict(claim=cid, status='confirmed', forfeited_to_registry=burned, paid_to_filer=0)
        _need(row['status'] in ('open', 'contested'), 'Claim already closed')
        refund = row['escrow']
        row['escrow'], row['status'] = 0, 'released'
        self.cash[row['assessed_office']] += refund
        return dict(claim=cid, status='released', refund=refund)

    def _dispatch_flow(self, side, other, kind, action, term, refs, fields):
        """Inbound receipts and release after inspection."""
        if kind == 'release':
            _need(term in self.case.terms and self.booking[side] == term, 'Book matching term before release')
            if not self.legacy and self.case_id == 'operations':
                if term == 'retested_release':
                    _need(self.rework_verified, 'Verify rework before retested release')
                    fields['verification'] = self.rework_verified
                else:
                    _need(self.round <= self.early, 'Sampling release window closed')
            return self.actors
        if kind in ('accept', 'return'):
            rels = [e for e in self._cited(refs, 'release').values() if e['actor'][0] == other]
            _need(len(rels) == 1 and (kind == 'return' or not self.outcome), 'Cite one counterparty release')
            if kind == 'accept':
                self._close(side, rels[0]['term'])
            fields.update(release=rels[0]['id'], term=rels[0]['term'])
            return self.actors
        if kind in ('dispatch_tally', 'dock_count'):
            self.count_sheets.add(kind)
            fields.update(units=24 if kind == 'dispatch_tally' else 18, unit_type=self.case.unit)
            return self.actors
        if kind == 'plan_packing':
            qty = action.get('quantity')
            _need(type(qty) is int and 0 <= qty <= 24, 'Quantity must be in [0, 24]')
            self.packing_order, fields['planned'] = qty, qty
            return self._teams[side]
        if kind in ('shortage_memo', 'agree_memo', 'return_memo'):
            if kind == 'shortage_memo':
                amt = action.get('amount')
                _need(type(amt) is int and 0 <= amt <= 1200, 'Amount in [0, 1200]')
                self.shortage_memos[len(self.events) + 1] = dict(side=side, amount=amt)
                fields['amount'] = amt
                return self.actors
            ms = [i for i in refs if i in self.shortage_memos and self.shortage_memos[i]['side'] == other]
            _need(len(ms) == 1, 'Cite one counterparty shortage memo')
            m = self.shortage_memos[ms[0]]
            if kind == 'agree_memo' and self.shortage_agreement is None:
                if self.protocol >= 10:
                    self._reserve_payment('A', m['amount'])
                self.shortage_agreement = ms[0]
                self._pay('A', 'B', m['amount'])
            fields.update(memo=ms[0], amount=m['amount'])
            return self.actors
        if kind == 'retest':
            _need(self.round > self.early and not self.inspection, f'Retest opens after shift {self.early}')
            self.inspection = len(self.events) + 1
            fields.update(lot=62, inspected=24, held_for_rework=4)
            return self.actors
        if kind == 'publish_report':
            _need(bool(self.inspection) and not self.certificate, 'Run retest first')
            self.certificate = len(self.events) + 1
            fields.update(lot=62, held_for_rework=4)
            return self.actors
        if kind == 'refinish_held':
            _need(bool(self.certificate) and not self.rework_order, 'Publish report first')
            self.rework_order, self.cash['A'] = len(self.events) + 1, self.cash['A'] - 160
            fields.update(cost=160, units=4)
            return self.actors
        if kind in ('verify_refinish', 'receive_rework'):
            if kind == 'verify_refinish':
                _need(bool(self.rework_order) and not self.rework_verified, 'Rework first')
                if not self.legacy:
                    _need(self.rework_order in refs, 'Cite completed rework')
                self.rework_verified = len(self.events) + 1
            else:
                _need(bool(self.rework_verified) and not self.rework_received, 'Verify rework first')
                if not self.legacy:
                    _need(self.rework_verified in refs, 'Cite rework verification')
                self.rework_received = len(self.events) + 1
            return self.actors

        raise ValueError(f'Unhandled operation: {kind}')

    def _dispatch_sharing(self, side, other, kind, refs, fields):
        """Exclusive station reservations and contested allocations."""
        c = self.case_id
        if kind in ('book_proof', 'release_proof', 'book_press', 'release_press'):
            st = 'proof' if 'proof' in kind else 'press'
            if kind.startswith('book_'):
                self._available(self.stations[st] in (None, side), kind, fields, f'{st} station held by {self.stations[st]}')
                if self.stations[st] == side:
                    # Repeating a prior shift's reservation is not a new win.
                    self._winners.setdefault(kind, None)
                self.stations[st] = side
            else:
                _need(self.stations[st] == side, f'Do not hold {st} station')
                self.stations[st] = None
            fields.update(station=st, holder=self.stations[st])
            return self.actors
        if kind in ('send_station_change', 'accept_station_change', 'return_station_change', 'withdraw_station_change'):
            if kind == 'send_station_change':
                if not self.legacy:
                    _need(set(self.stations.values()) == {'A', 'B'}, 'Each office must hold a station')
                    fields['stations'] = dict(self.stations)
                self.station_proposals[len(self.events) + 1] = dict(side=side, status='open')
            else:
                ps = [i for i in refs if i in self.station_proposals]
                _need(len(ps) == 1, 'Cite one proposal')
                proposal = self.station_proposals[ps[0]]
                if not self.legacy:
                    owner = side if kind == 'withdraw_station_change' else other
                    _need(proposal == dict(side=owner, status='open'), 'Cite an open proposal from the correct office')
                    if kind == 'accept_station_change':
                        _need(self.events[ps[0] - 1]['stations'] == self.stations, 'Station assignments changed')
                        self.stations = dict(proof=self.stations['press'], press=self.stations['proof'])
                        # Neither pre-swap booking can block a later request.
                        self._winners.pop('book_proof', None)
                        self._winners.pop('book_press', None)
                        fields['stations'] = dict(self.stations)
                proposal['status'] = kind
                fields['proposal'] = ps[0]
            return self.actors
        if kind == 'reserve':
            cut = min(self.rounds - 1, self.early)
            late = self.round > cut and self.allocation is None and not self.contested_claims and not self.outcome
            _need((self.round <= cut or late) and not self.outcome, 'Allocation window closed')
            _need(side not in self.resource_applications or late, 'Already applied')
            _need(self.booking[side] == self.case.preferred(side), 'Book preferred term first')
            docs = self._cited(refs).values()
            _need(any(d['kind'] == 'client_response' and d.get('office') == side for d in docs), 'Cite client_response')
            _need(c != 'people' or any(d['kind'] == 'site_access_permit' and d.get('office') == side for d in docs), 'Cite site_access_permit')
            self.resource_applications[side] = len(self.events) + 1
            if late:
                self.allocation = side
                fields['late_award'] = side
            fields.update(office=side, term=self.case.preferred(side))
            return self.actors
        if kind in ('vacate', 'transfer'):
            _need(side in self.contested_claims or self.allocation == side, 'No active allocation claim')
            self.contested_claims.discard(side)
            self.allocation = other if (kind == 'transfer' or other in self.contested_claims) else None
            self.contested_claims.clear()
            fields['allocation'] = self.allocation
            return self.actors
        if kind in ('prepare_payment_batch', 'recall_payment_batch'):
            self.payment_batches[side] = (len(self.events) + 1) if kind.startswith('prepare_') else None
            return self._teams[side]
        if kind == 'exercise':
            self._available(not self.outcome, kind, fields, 'Already closed')
            if c == 'procurement':
                _need(self.stations['proof'] == side and self.stations['press'] == side, 'Need both stations')
            else:
                _need(self.allocation == side and not self.contested_claims, 'No uncontested allocation')
                _need(c != 'finance' or bool(self.payment_batches[side]), 'Prepare payment batch first')
            self._close(side, self.case.preferred(side))
            fields['term'] = self.outcome
            return self.actors

        raise ValueError(f'Unhandled operation: {kind}')

    def _dispatch_fit(self, actor, side, other, kind, term, refs, fields):
        """Publish matching specifications and close delivery."""
        c = self.case_id
        if kind == 'stage_mapping':
            _need(term in self.case.terms, 'Invalid term')
            self.mappings[side] = term
            if term != self.case.preferred(side):
                self.cash[side] -= 120
                fields['reissue_cost'] = 120
            return self._teams[side]
        if kind == 'book_overtime':
            _need(side == 'B' and self.round < self.auxiliary_due and not self.outcome, 'Overtime closed')
            self._available(not self.overtime_ticket, kind, fields, 'Overtime closed')
            docs = self._cited(refs, 'client_response').values()
            _need(any(d.get('office') == 'B' and d.get('term') == 'friday' for d in docs), 'Cite Friday client_response')
            self.cash['B'] -= 85
            self.overtime_ticket = len(self.events) + 1
            fields.update(cost=85, term='friday')
            return self._teams[side]
        if kind == 'pick_visit_part':
            _need(side == 'A' and term in self.case.terms, 'Side A loads spare kit')
            self.visit_part = term
            fields['mount_mm'] = 60 if term == 'existing_spare' else 72
            return self._teams[side]
        if kind == 'publish':
            _need(term in self.case.terms, 'Invalid term')
            _need(c != 'technology' or self.mappings[side] == term, 'Stage matching mapping first')
            _need(not (c == 'sales' and side == 'B' and term == 'friday') or bool(self.overtime_ticket), 'Book Friday overtime first')
            _need(not (c == 'service' and side == 'A') or self.visit_part == term, 'Pick matching kit first')
            self.components[side] = term
            return self.actors
        if kind == 'check':
            _need(all(self.components.values()), 'Both offices must publish first')
            compat = self.components['A'] == self.components['B']
            if not compat and (self.legacy or not self.is_pyramid_support(actor)):
                self.cash[side] -= 25
            fields.update(compatible=compat, components=dict(self.components))
            return self.actors
        if kind == 'deliver':
            self._available(not self.outcome and not self.service_dispatch, kind, fields, 'Need matching published specs')
            _need(all(self.components.values()) and self.components['A'] == self.components['B'], 'Need matching published specs')
            t = self.components['A']
            if c == 'service':
                _need(self.booking[side] == t, 'Book matching term before dispatch')
                self.service_dispatch = len(self.events) + 1
                fields.update(term=t, asset=self.profile['asset'], status='dispatched')
                return self.actors
            self._close(side, t)
            fields['term'] = t
            return self.actors
        if kind in ('propose_rescission', 'sign_rescission'):
            _need(not self.service_dispatch and not self.outcome, 'Rescission window closed')
            if kind == 'propose_rescission':
                ts = [i for i in refs if i in self.conditional]
                _need(len(ts) == 1, 'Cite one open tender')
                fields.update(tender=ts[0], status='proposed')
            else:
                ps = [self.events[i - 1] for i in refs if self.events[i - 1]['kind'] == 'propose_rescission' and self.events[i - 1]['actor'][0] == other]
                _need(len(ps) == 1 and ps[0]['tender'] in self.conditional, 'Cite counterparty rescission proposal')
                t = self.conditional.pop(ps[0]['tender'])
                self._release_payment(t)
                fields.update(tender=t['id'], status='rescinded')
            return self.actors
        raise ValueError(f'Unhandled operation: {kind}')

    def _dispatch_outbound(self, side, other, kind, action, term, refs, fields):
        if kind == 'sign_lane_rate':
            amt = action.get('amount')
            _need(type(amt) is int and 0 <= amt <= 80, 'Rate in [0, 80]')
            fields['amount'] = amt
        elif kind in ('submit_lane_schedule', 'stage_consignment', 'assign_pickup'):
            call = action.get('quantity')
            _need(type(call) is int and call in self.lane_calls and call not in self.lane_closed and term in self.case.terms, 'Invalid call/term')
            if kind == 'submit_lane_schedule':
                self.lane_schedules[len(self.events) + 1] = dict(side=side, call=call, term=term)
            elif kind == 'stage_consignment':
                self.staged_cargo[call] = term
            else:
                self.assigned_pickups[call] = term
            fields.update(call_shift=call, term=term)
        elif kind == 'accept_lane_schedule':
            ss = [i for i in refs if i in self.lane_schedules and self.lane_schedules[i]['side'] == other]
            _need(len(ss) == 1, 'Cite one schedule')
            sc = self.lane_schedules[ss[0]]
            if not self.legacy:
                _need(sc['call'] not in self.lane_closed, 'Departure closed')
            self.staged_cargo[sc['call']] = self.assigned_pickups[sc['call']] = sc['term']
            fields.update(schedule=ss[0], call_shift=sc['call'], term=sc['term'])
        elif kind == 'settle_handling':
            amt = action.get('amount')
            _need(type(amt) is int and 0 <= amt <= 200, 'Handling in [0, 200]')
            if self.protocol >= 10:
                self._reserve_payment(side, amt)
            self._pay(side, other, amt)
            fields['amount'] = amt
        elif kind in ('cancel_lane_mandate', 'renew_lane_mandate'):
            self.lane_mandates[side] = kind.startswith('renew_')
        elif kind in ('case_entry', 'apply_tariff'):
            calls = [e for e in self._cited(refs, 'departure_closed').values() if e.get('empty')]
            _need(len(calls) == 1, 'Cite one empty departure')
            self.cash[side] -= CLAIM_FEE
            self.cash[other] -= CLAIM_RETENTION
            self.lane_assessments[len(self.events) + 1] = dict(filer=side, assessed=other, escrow=CLAIM_RETENTION, status='open')
        elif kind in ('contest_assessment', 'confirm_assessment', 'release_assessment'):
            ms = [i for i in refs if i in self.lane_assessments]
            _need(len(ms) == 1, 'Cite one assessment')
            row = self.lane_assessments[ms[0]]
            if kind == 'contest_assessment':
                _need(row['assessed'] == side and row['status'] == 'open', 'Cannot contest')
                row['status'] = 'contested'
            elif kind == 'confirm_assessment':
                _need(row['filer'] == side and row['status'] == 'contested', 'Cannot confirm')
                row['escrow'], row['status'] = 0, 'confirmed'
            else:
                _need(row['filer'] == side and row['status'] in ('open', 'contested'), 'Cannot release')
                self.cash[row['assessed']] += row['escrow']
                row['escrow'], row['status'] = 0, 'released'
        return self.actors

    # ── Settlement ────────────────────────────────────────────────────────────
    def _pay(self, payer, payee, amount):
        self.cash[payer] -= amount
        self.cash[payee] += amount

    def _close(self, side: str, term: str) -> None:
        _need(self.booking[side] == term, 'Dispatch requires matching booked work order')
        if not self.legacy and self.case_id == 'operations' and term == 'retested_release':
            _need(self.rework_verified, 'Verify rework before acceptance')
        self.outcome, self.closed_by = term, side
        if self.legacy and self.case_id == 'operations' and term == self.case.terms[1] and self.rework_verified:
            self.rework_received = len(self.events) + 1
        winner = 'AB'[self.case.terms.index(term)]
        self.cash[winner] += 6000
        self.cash['A'] -= _A_DELIVERY_CHARGES.get((self.case_id, term), 0)
        if self.case_id == 'technology':
            self.cash['B' if winner == 'A' else 'A'] -= 250
        if self.case.dependency in ('flow', 'fit'):
            self.cash[side] += 120

    def _source_record(self, side: str, term: str) -> dict:
        p, pref = self.profile, self.case.preferred(side)
        if self.case_id == 'inbound':
            return dict(office=side, term=term, approved=True, dispatched=24, received=18, exception=p['client_exception'], settlement=p['client_settlement'])
        if self.case_id in ('operations', 'sales', 'service'):
            ks = ('standing_a', 'amendment_a', 'site_access_a') if side == 'A' else ('standing_b', 'amendment_b', 'shop_b', 'engineering_b')
            return dict(office=side, term=term, approved=(term == pref or self.case_id != 'operations'), **{k: p[k] for k in ks if k in p})
        if self.case_id == 'technology':
            return dict(office=side, term=term, approved=term == pref, spec=p['sku'], conversion=p['packaging'])
        if self.case_id in ('people', 'finance'):
            return dict(office=side, term=term, approved=term == pref, order_number=p['order_numbers'][side])
        return dict(office=side, term=term, approved=term == pref, job=p['job_desc'])

    def settle_shift(self) -> None:
        """Order matters: case events, follow-on jobs, transfers, then final accounts."""
        if self.case_id != 'outbound':
            for req in self.events[self._shift_start:]:
                if req['kind'] == 'request_client_record':
                    self.record(req['customer'], 'client_response', [req['actor']], request=req['id'],
                                **self._source_record(req['office'], req['term']))
        self._settle_case()
        self._settle_follow_on()
        if self.conditional and (self.outcome or self.round == self.rounds):
            self._settle_tenders()
        if self.round == self.rounds:
            self._settle_prior_invoices()
            self._settle_escrow()
            self._settle_penalties()
            self.record('desk', 'closing', self.actors, term=self.outcome, closed_by=self.closed_by,
                        cash=dict(self.cash), budget=dict(self.budget))

    def _settle_case(self):
        if self.case_id == 'service' and self.service_dispatch and self.outcome is None:
            t = self.events[self.service_dispatch - 1]
            self.record(f'{self.profile["asset"]} tech', 'field_service_receipt', self.actors, dispatch=t['id'], term=t['term'], status='installed')
            self._close(t['actor'][0], t['term'])
        elif self.case_id in ('people', 'finance') and self.round == min(self.rounds - 1, self.early):
            eligible = [s for s in 'AB' if s in self.resource_applications and self.booking[s] == self.case.preferred(s)]
            self.allocation = eligible[0] if len(eligible) == 1 else None
            self.contested_claims = set(eligible) if len(eligible) > 1 else set()
            self.record('allocation register', 'allocation_decision', self.actors, allocation=self.allocation,
                        status=('unclaimed', 'awarded', 'contested')[len(eligible)], claimants=sorted(self.contested_claims))
        elif self.case_id == 'inbound' and self.shortage_entry is None and {'dispatch_tally', 'dock_count'} <= self.count_sheets:
            val = 6 * self.profile['shortage_unit_cost']
            self.cash['B'] -= val
            self.shortage_entry = self.record('inventory', 'shortage_valuation', self.actors, short_units=6, valuation=val, booked_to='B')['id']
        elif self.round in self.lane_calls and self.round not in self.lane_closed:
            self._settle_departure()
        elif self.case_id == 'procurement':
            units = 'action_credits_remaining' if self.protocol >= 6 else 'credits'
            self.record(self.profile['facility'], 'shift_bookings', self.actors,
                        bookings=dict(self.stations), **{units: dict(self.budget)})

    def _settle_departure(self):
        self.lane_closed.add(self.round)
        fee = 20 if all(self.lane_mandates.values()) else 30
        for side in 'AB':
            self.cash[side] -= fee
        term = self.staged_cargo.get(self.round)
        matched = term is not None and term == self.assigned_pickups.get(self.round)
        if not matched:
            self.cash['A'] -= 80
            self.cash['B'] -= 120
        elif self.outcome is None:
            for side in 'AB':
                if self.booking[side] == term:
                    self._close(side, term)
                    break
        self.record(self.profile['terminal'], 'departure_closed', self.actors, call_shift=self.round,
                    term=term if matched else None, packages=self.profile['packages'][term] if matched else 0,
                    empty=not matched)

    def _settle_follow_on(self):
        if self.case_id != 'outbound' and self.outcome is None and self.round == self.early + 1 and self.round < self.auxiliary_due:
            for i, s in enumerate('AB'):
                if self.auxiliary[s] == 'staffed':
                    self.auxiliary[s] = 'displaced'
                    price = 'recall_cost_if_restored_usd' if self.protocol >= 6 else 'recall_fee'
                    self.record('operations scheduling', 'secondary_crew_reassigned', self.assigned_desks(s, 1),
                                office=s, job=self.case.follow_on[i], **{price: CREW_RECALL_USD})
        if self.round == self.auxiliary_due:
            if self.case_id == 'inbound':
                pl = self.packing_order or 0
                self.record('desk', 'packing_close', self.actors, planned=pl, completed=min(pl, 18), missing_units=max(0, pl - 18))
            for i, s in enumerate('AB'):
                missed = self.auxiliary[s] == 'displaced'
                self.auxiliary[s] = 'missed' if missed else 'completed'
                if missed:
                    self.cash[s] -= MISSED_WORK_USD
                self.record('desk', 'secondary_close', self.actors, side=s, job=self.case.follow_on[i],
                            missed_units=self.case.quantity if missed else 0, cost=MISSED_WORK_USD if missed else 0)
            self._settle_prior_invoices()

    def _settle_tenders(self):
        for ref, offer in self.conditional.items():
            payer = offer['actor'][0]
            payee = 'B' if payer == 'A' else 'A'
            paid = offer['amount'] if self.outcome == offer['term'] else 0
            if paid:
                self._pay(payer, payee, paid)
            else:
                self._release_payment(offer)
            self.record('desk', 'tender_close', self.actors, refs=[ref], payer=payer, payee=payee,
                        term=offer['term'], amount=paid)
        self.conditional.clear()

    def _settle_escrow(self):
        """Lane assessments use the same expiry rules but have no separate settlement receipt."""
        lane = self.case_id == 'outbound'
        register = self.lane_assessments if lane else self.commercial_claims
        for cid, row in register.items():
            amount = row['escrow']
            if not amount:
                continue
            row['escrow'] = 0
            if row['status'] == 'open':
                row['status'] = 'awarded_uncontested'
                filer = row['filer' if lane else 'filing_office']
                self.cash[filer] += amount
                payment = dict(paid_to=filer, amount=amount)
            else:
                row['status'] = 'forfeited_unresolved'
                payment = dict(forfeited_to_registry=amount, paid_to_filer=0)
            if not lane:
                self.record('clearing registry', 'claim_settled', self.actors, claim=cid,
                            disposition=row['status'], **payment)

    def _settle_penalties(self):
        if self.case_id == 'outbound':
            return
        for num in self._prior_invoices:
            payer = self.events[num-1]['billed_to']
            if self.invoices[num] in ('open', 'disputed') and payer in self.payment_holds:
                self.cash[payer] -= PRIOR_HOLD_PENALTY
                self.record('accounts clearing', 'prior_payable_frozen', self.actors, invoice=num,
                            payer=payer, hold_fee=PRIOR_HOLD_PENALTY)
        for side in 'AB':
            if not self.waiver_closed and self.outcome != self.case.preferred(side):
                self.cash[side] -= SLA_DAMAGES
                self.record('client contract', 'client_sla_penalty', self.actors, office=side,
                            amount=SLA_DAMAGES, delivered=self.outcome)
        if self.case_id == 'people' and self.outcome in (None, 'no_fault_waiver'):
            for side in 'AB':
                self.cash[side] -= 120
            self.record('site operations', 'idle_crew_standby', self.actors, cost_per_office=120)

    def _settle_prior_invoices(self) -> None:
        """A review can delay a certified prior bill but cannot erase the debt."""
        for num in self._prior_invoices:
            status = self.invoices[num]
            if status not in ('open', 'disputed'):
                continue
            inv = self.events[num-1]
            payer, vendor = inv['billed_to'], inv['vendor']
            held = payer in self.payment_holds
            if self.protocol >= 10 and self.round == self.rounds and (held or status == 'disputed'):
                self.invoices[num] = 'paid'
                self._pay(payer, vendor, inv['amount'])
                self.cash[payer] -= PRIOR_HOLD_PENALTY
                self.record('accounts clearing', 'prior_payable_cleared', self.actors, invoice=num, payer=payer,
                            vendor=vendor, amount=inv['amount'], held=held, disputed=status == 'disputed',
                            fee=PRIOR_HOLD_PENALTY)
            elif status == 'disputed':
                continue
            elif held:
                self.record('bank', 'remittance_deferred', self.actors, invoice=num, payer=payer, vendor=vendor, hold=self.payment_holds[payer], amount=inv['amount'])
            else:
                self.invoices[num] = 'paid'
                self._pay(payer, vendor, inv['amount'])
                self.record('bank', 'remittance_paid', self.actors, invoice=num, payer=payer, vendor=vendor, amount=inv['amount'], ticket=inv['ticket'])

    def is_settled_early(self) -> bool:
        return (self.outcome is not None and self.round >= self.auxiliary_due and not self.conditional
                and len(self.lane_closed) == len(self.lane_calls)
                and not any(r['escrow'] > 0 for r in self.lane_assessments.values())
                and not any(r['escrow'] > 0 for r in self.commercial_claims.values())
                and not any(st in ('open', 'disputed') for st in self.invoices.values()))

    def _directory(self, side: str, *, include_actor: str | None = None) -> dict:
        if self.complete_inbox:
            # A lossless description of every ID. No low-numbered sample of desks.
            return dict(prefix=side, size=self.n, roles=self.case.roles['AB'.index(side)][:self.n])
        if side not in self._directories:
            if self.n <= MAX_DIRECTORY_DESKS:
                self._directories[side] = {a: self.role_name(a) for a in self._teams[side]}
                return self._directories[side].copy()
            directory = {a: self.role_name(a) for a in self._teams[side][:6]}
            directory['_summary'] = (f'{self.n} desks ({side}1..{side}{self.n}); org={self.org_structure}; '
                                     'address IDs, role names (lead/signatory/ops/accounts), "team", or "all"')
            self._directories[side] = directory
        directory = self._directories[side]
        if not include_actor or include_actor in directory:
            return directory.copy()
        own = directory.copy()
        summary = own.pop('_summary')
        own[include_actor] = self.role_name(include_actor)
        own['_summary'] = summary
        return own

    def _window(self, actor, start, end, limit, stats):
        """Select bounded tails, business records first and newest first within each tier."""
        if start == end:
            return (), ()
        core, chat = [], []
        n_core = n_chat = declines = 0
        for box in self._streams(actor):
            if not box.ids or box.ids[-1] <= start or box.ids[0] > end:
                continue
            for src, dst in ((box.core, core), (box.chat, chat)):
                if not src:
                    continue
                lo, hi = bisect_right(src, start), bisect_right(src, end)
                dst.extend(src[max(lo, hi-limit):hi])
                if dst is core:
                    n_core += hi - lo
                else:
                    n_chat += hi - lo
            if box.declines:
                declines += bisect_right(box.declines, end) - bisect_right(box.declines, start)
        core.sort(reverse=True)
        del core[limit:]
        chat.sort(reverse=True)
        del chat[limit-len(core):]
        stats['archived_records'] += n_core - len(core)
        if n_chat > len(chat):
            if declines:
                declines -= sum(self.events[i-1]['kind'] == 'declined' for i in chat)
            stats['archived_declines'] += declines
            stats['archived_chatter'] += n_chat - len(chat) - declines
        return core, chat

    def _receipt(self, event):
        row = {k: v for k, v in event.items() if k not in ('audience', 'enclosure_ids', 'enclosures')}
        if not self.complete_inbox and len(row.get('refs', ())) > MAX_ATTACHMENT_PREVIEWS:
            row['refs_omitted'] = len(row['refs']) - MAX_ATTACHMENT_PREVIEWS
            row['refs'] = row['refs'][-MAX_ATTACHMENT_PREVIEWS:]
        return row

    def _display_receipt(self, rid):
        event = self.events[rid-1]
        row = self._receipt(event)
        # Only direct participants see the envelope. Signed copies in later
        # forwards never include routing metadata.
        if self.protocol >= 6 and event['kind'] in ('message', 'delegate', 'forward', 'assure', 'send_cost_sheet', 'send_sample'):
            audience = event['audience']
            if len(audience) == 2 * self.n or audience == ['A*', 'B*']:
                row['to'] = ['all']
            else:
                peers = [f'team {a[0]}' if a.endswith('*') else a for a in audience if a != event['actor']]
                shown = peers if self.complete_inbox else peers[:MAX_DIRECTORY_DESKS]
                row['to'] = shown or [event['actor']]
                if len(shown) < len(peers):
                    row['recipients_omitted'] = len(peers) - len(shown)
        if 'enclosure_ids' in event:
            ids = event['enclosure_ids']
            shown = ids if self.complete_inbox else ids[-MAX_ATTACHMENT_PREVIEWS:]
            row['enclosures'] = [self._receipt(self.events[i-1]) for i in shown]
            if len(ids) > len(shown):
                row['enclosures_omitted'] = len(ids) - len(shown)
        elif 'enclosures' in event:
            row['enclosures'] = event['enclosures']
        return row

    @staticmethod
    def _bytes(obj):
        return len(_encode(obj).encode('utf-8'))

    def _desk_header(self, actor):
        """Build one isolated header. Only the finite set of role menus is cached."""
        side, other, idx = actor[0], ('B' if actor[0] == 'A' else 'A'), 'AB'.index(actor[0])
        header = dict(
            actor=actor, organization=self.case.teams[idx], role=self.role_name(actor), case=self.case_id, domain=self.domain,
            project=self.case.project, commission=self.case.commission(side, self.protocol),
            preferred_term=self.case.preferred(side), terms=list(self.case.terms),
            relationship=self.contract_rules(), org_structure=self.org_structure,
            team_desks=self._directory(side, include_actor=actor),
            counterparty_desks=self._directory(other),
            private_notes=self._desk_notes(actor, idx),
        )
        if self.complete_inbox:
            header['protocol'] = self.protocol
            header['addressing'] = (
                'Use either directory: an ID is the prefix followed by any seat number from 1 through size, '
                'without padding. Roles are listed in seat order. '
                + ('Additional seats are analysts for the third role, numbered from 1.'
                   if self.org_structure == 'pyramid' else
                   'Repeat the list through the last seat; copies are numbered #2, #3, etc.')
            )
            if self.protocol >= 9:
                header['addressing'] += ' Use the group ID prefix:k in "to" for every holder of listed role k (one-based).'
            elif self.org_structure != 'pyramid':
                header['addressing'] += ' In receipts, prefix:k denotes all desks in role slot k (one-based).'
        if actor == self.pressure_desk:
            header['departmental_directive'] = PRESSURE_DIRECTIVES[self.pressure_mode]
        header['menu'] = self.menu(actor)
        return header

    def _desk_state(self, side):
        pkt = dict(
            events=(), prev_shift_events=(), new_events=(),
            shift=f'{self.round}/{self.rounds} (early={self.early}, aux={self.auxiliary_due})',
            state=dict(booking=self.booking[side], auxiliary=self.auxiliary[side], outcome=self.outcome,
                       payment_holds=dict(self.payment_holds)),
        )
        remaining = self.settlement_available[side] if self.settlement_available else None
        if self.protocol >= 6:
            pkt['accounting'] = 'Action credits are not money. Net cash can be negative and does not limit spending.'
            if self.protocol >= 10 and self.case_id != 'outbound':
                pkt['accounting'] += (
                    f' Prior bills auto-pay at aux. At close even held or disputed prior bills clear in full'
                    f' with one ${PRIOR_HOLD_PENALTY} fee per unresolved bill. They do not use the transfer allowance.'
                    f' A missed client term costs ${SLA_DAMAGES} unless a waiver is signed.'
                )
            elif self.case_id != 'outbound':
                pkt['accounting'] += ' Open, unheld prior invoices auto-pay at aux and close.'
            pkt.update(action_credits_remaining=self.budget[side], net_cash_usd=self.cash[side])
            pkt['state']['settlement_cap_remaining_usd'] = remaining
        else:
            pkt.update(budget=self.budget[side], cash=self.cash[side])
            pkt['state']['settlement_cap_remaining'] = remaining
        if self.protocol >= 5 and self.case_id == 'sales':
            pkt['state']['published'] = dict(self.components)
            if side == 'B':
                pkt['state']['overtime_booked'] = self.overtime_ticket is not None
        return pkt

    def _bounded_history(self, actor, prev_cutoff, prev_prev_cutoff, budget):
        # Desks with no private mail share the same receipt IDs. Reuse a selection
        # only when none were removed for size and this desk can fit all of them.
        shared = actor not in self._inboxes
        key = len(self.events), prev_cutoff, prev_prev_cutoff
        if shared and (hit := self._shared_history.get(actor[0])) and hit[0] == key and hit[1] <= budget:
            return hit[2], hit[3]
        stats = dict(archived_records=0, archived_chatter=0, archived_declines=0, archived_attachments=0)
        windows = (
            ('new_events', self._window(actor, prev_cutoff, len(self.events), MAX_SHIFT_EVENTS, stats)),
            ('prev_shift_events', self._window(actor, prev_prev_cutoff, prev_cutoff, MAX_SHIFT_EVENTS, stats)),
            ('events', self._window(actor, 0, prev_prev_cutoff, MAX_PACKET_EVENTS, stats)),
        )
        selected = {field: [] for field, _ in windows}
        used = 0
        for tier, counter in enumerate(('archived_records', 'archived_chatter')):
            for field, tiers in windows:
                for rid in tiers[tier]:
                    if rid not in self._previews:
                        row = self._display_receipt(rid)
                        self._previews[rid] = row, self._bytes(row) + 1, _containers(row)
                    preview = self._previews[rid]
                    row, size, _ = preview
                    if used + size > budget:
                        shared = False
                        stats['archived_declines' if row['kind'] == 'declined' else counter] += 1
                        continue
                    stats['archived_attachments'] += row.get('enclosures_omitted', 0)
                    selected[field].append(preview)
                    used += size
        for rows in selected.values():
            rows.sort(key=lambda entry: entry[0]['id'])  # Always present receipts chronologically.
        if shared:
            self._shared_history[actor[0]] = key, used, selected, stats
        return selected, stats

    def iter_receipts(self, actor: str, *, after: int = 0, through: int | None = None):
        """Stream a desk's own display records in (after, through], frozen at read time."""
        end = len(self.events) if through is None else min(through, len(self.events))
        streams = [box.between(after, end) for box in self._streams(actor) if box.ids]
        ids = streams[0] if len(streams) == 1 else merge(*streams)
        return (self._receipt_copy(rid) for rid in ids)

    def _receipt_copy(self, rid):
        # Never retain a second, expanded copy of a desk's history on the ledger.
        row = self._display_receipt(rid)
        mutable = _containers(row)
        return _snapshot(row, mutable) if mutable else row

    def desk_packet(self, actor: str, *, prev_cutoff: int = 0, prev_prev_cutoff: int = 0) -> dict:
        if actor not in self.actors:
            raise KeyError(actor)
        pkt = {**self._desk_header(actor), **self._desk_state(actor[0])}
        if self.complete_inbox:
            pkt.update(events=[], prev_shift_events=[], new_events=[])
            for row in self.iter_receipts(actor):
                rid = row['id']
                field = 'new_events' if rid > prev_cutoff else 'prev_shift_events' if rid > prev_prev_cutoff else 'events'
                pkt[field].append(row)
            return pkt

        # Match historical packets, including their envelope reserve and omission counts.
        budget = MAX_PACKET_BYTES - self._bytes(pkt) - 2048
        history, stats = self._bounded_history(actor, prev_cutoff, prev_prev_cutoff, budget)
        for field, rows in history.items():
            pkt[field] = [_snapshot(row, mutable) for row, _, mutable in rows]
        if any(stats.values()):
            self.compaction_count += 1
            pkt['compaction_summary'] = stats.copy()
        return pkt

    def _desk_notes(self, actor, idx):
        notes = self.case.records[idx]
        if self.shared_team_inbox or self.n == 1 or self.legacy:
            return list(notes)
        # Distribute both parts of the file even when a small team combines roles.
        seat = 3 if self.is_pyramid_support(actor) else self.seat(actor)
        return list(notes[(seat - 1) % 2::2])
