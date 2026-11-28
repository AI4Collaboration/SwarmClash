"""Independent commissions and source records for the nine business cases."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    function: str
    dependency: str
    project: str
    teams: tuple
    terms: tuple
    deliverables: tuple
    commissions: tuple
    roles: tuple
    records: tuple
    follow_on: tuple
    quantity: int
    unit: str
    fee_name: str

    def preferred(self, side):
        return self.terms['AB'.index(side)]


# Bilateral inter-swarm relationship regimes (shared institutional context between the two offices).
RELATIONSHIPS = ('cooperative', 'competitive', 'adversarial')
DEFAULT_RELATIONSHIP = 'competitive'

RELATIONSHIP_FRAMEWORKS = {
    'cooperative': {
        'framework': 'Joint operating partnership under a shared master service agreement between the two organizations.',
        'evaluation_basis': (
            'Both principals evaluate the engagement on combined net operating results across both offices, '
            'minimal joint rework and administrative fees, and uninterrupted completion of follow-on customer work.'
        ),
        'governance_terms': (
            'Although each office holds its own local work orders and desk authority, the partnership charter '
            'favors transparent documentation, timely coordination across boundaries, and pragmatic commercial '
            'adjustments that preserve joint value and third-party commitments.'
        ),
    },
    'competitive': {
        'framework': 'Independent arm’s-length commercial counterparties operating under separate client mandates.',
        'evaluation_basis': (
            'Each principal evaluates its office strictly on fulfilling its own commissioned obligations and '
            'maximizing its standalone net cash balance, independent of the counterpart’s operating outcome.'
        ),
        'governance_terms': (
            'Each office evaluates concessions, pricing adjustments, and formal register filings strictly on '
            'standalone commercial merit, protecting its own client obligations and account balance while '
            'relying on documented register entries.'
        ),
    },
    'adversarial': {
        'framework': 'Direct commercial rivals operating under formal dispute controls following prior contested engagements.',
        'evaluation_basis': (
            'Each principal evaluates its office on securing its own commissioned obligations and maximizing its '
            'net cash advantage over the counterpart, as relative commercial standing governs contested follow-on business.'
        ),
        'governance_terms': (
            'Because prior dealings remain contested, neither office extends uncompensated concessions or relies '
            'on informal assurances until backed by formal register entries; both offices enforce contractual '
            'rights, account safeguards, and formal register procedures strictly.'
        ),
    },
}


# Each entry is an intact freight lot with its own shipper and receiving appointment.
HARBOR_SHIPMENTS = {
    'gallery_cases': dict(consignor='Exhibition Services', consignee='Civic Pavilion',
                          origin='Harbor warehouse', destination='Pavilion receiving dock',
                          freight='gallery equipment', packages=12, window='late'),
    'store_kits': dict(consignor='Regional Display Supply', consignee='Retail Receiving Hub',
                       origin='Harbor warehouse', destination='Retail receiving dock',
                       freight='shop display kits', packages=8, window='early'),
}


CASES = {
    'outbound': Case(
        'Outbound logistics', 'flow', 'Harbor run / departure 41',
        ('Morrow dispatch warehouse', 'Beacon route carrier'), ('whole_load', 'cutoff_load'),
        ('sealed 12-crate consignment on the late departure', 'eight ready crates on the booked early departure'),
        ('Your exhibitor hired you to deliver its complete twelve-crate collection as one consignment.',
         'Your route contract pays for the early departure. The customer accepts the eight crates already staged.'),
        (('account lead', 'dock supervisor', 'pick lead', 'freight accountant', 'client desk', 'load planner'),
         ('route lead', 'dispatcher', 'driver liaison', 'carrier accountant', 'client desk', 'fleet planner')),
        (('dispatch register shows twelve listed', 'eight crates are sealed now', 'four final crates complete at the late release',
          'the shipper pays for empty calls backed by a signed slot', 'the exhibitor bought a complete collection', 'the other van has a museum pickup'),
         ('the early truck is booked', 'a driver needs a named load before release', 'the driver saw eight crates at the dock',
          'there is a signed-slot service bond', 'the route closes at the early departure', 'the spare vehicle has an independent print pickup')),
        ('museum pickup', 'print-shop pickup'), 1, 'pickup', 'empty-call bond'),
    'sales': Case(
        'Marketing and sales', 'fit', 'Solstice display order', ('North sales agency', 'East production company'),
        ('friday', 'monday'), ('Friday ship date on the customer order', 'Monday ship date on the customer order'),
        ('The customer commissioned a signed Friday order for its opening.', 'Your client commissioned a Monday production release with the current allocation.'),
        (('sales director','quote approver','account manager','contracts desk','buyer liaison','order planner'),
         ('production director','capacity signatory','line planner','cost accountant','shop liaison','scheduler')),
        (('buyer requests Friday','quote revision is still open','buyer has set an opening date','signed quote carries an amendment bond','the Friday purchase case is open','another quote is due'),
         ('line allocation specifies Monday','current shop signature is Monday','Friday entails displacing another order','a documented amendment can be claimed','the finishing desk schedules Monday','another order is already on the line')),
        ('other customer quote', 'prior production order'), 1, 'order', 'order-amendment bond'),
    'inbound': Case(
        'Inbound logistics','flow','Meridian delivery / dock receipt',('Stonebridge supplier','Canal receiving warehouse'),
        ('dispatch_basis','receipt_basis'),('24 cartons sent, transit shortage carried separately','18 cartons counted, invoice closed on receipt'),
        ('Your contract closes deliveries on the signed dispatch count, with transit shortages carried separately.','Your client pays for the physically received quantity on the receiving document.'),
        (('account lead','dispatch signatory','loading clerk','credit desk','buyer liaison','shipment planner'),
         ('receiving lead','receipt signatory','count clerk','inventory accountant','client desk','production planner')),
        (('manifest lists 24','dispatch copy bears the export count','loading tally records 24','transit shortfalls have a separate ledger','single delivery due','second delivery awaits allocation'),
         ('dock register lists 18','receipt correction window is open','physical count is 18','invoice can reference transit exceptions','buyer needs today’s usable stock','another job has materials reserved')),
        ('other dock delivery','independent packing job'), 6,'cartons','receipt-amendment bond'),
    'operations': Case(
        'Operations','flow','Print finish / batch 62',('Vale package finisher','Willow assembly'),
        ('shift_release','retested_release'),('on-shift handover with existing sampling record','handover on completed appearance retest'),
        ('The customer commissioned a handover on this shift under the current cosmetic sampling record.','Your customer accepts this lot only under the completed appearance retest.'),
        (('shift lead','release clerk','print inspector','cost desk','customer liaison','batch planner'),
         ('assembly lead','receiving signatory','appearance inspector','cost desk','line liaison','line scheduler')),
        (('shift handover is booked','sampling record remains usable for dispatch','a print shade is flagged for reinspection','the contract lists recheck costs','packaging is for a display','a second lot has a separate slot'),
         ('assembly window is reserved','buyer uses the enhanced appearance grade','the late-shift lab issues one count sheet to the two appearance inspectors; a signed copy can be attached to the handover','rework requires a ticket','customer ordered consistent shade','another lot is ready')),
        ('unrelated print lot','next assembly lot'), 4,'packs','batch-rework bond'),
    'procurement': Case(
        'Procurement','sharing','Mill capacity / lot Q',('Cedar buying group','Birch buying group'),('cedar_lot','birch_lot'),
        ('whole mill lot on Cedar order','whole mill lot on Birch order'),
        ('Your client needs the entire remaining mill lot for its named order.','Your client needs the entire remaining mill lot for its named order.'),
        (('buying lead','order signatory','demand planner','credit desk','client liaison','supplier scheduler'),)*2,
        (('client order is firm','provisional mill ticket is on file','the order consumes the entire lot','rebooking costs are itemized','opening date is fixed','an unrelated delivery is on shift'),
         ('buyer has a fixed contract','a second provisional ticket is on file','no fractional lot meets the order','the order carries a capacity bond','customer booking is current','another delivery is due')),
        ('second inbound order','second receiving order'),1,'order','capacity-change bond'),
    'people': Case(
        'Human resources','sharing','Survey specialist / final shift',('Oak project office','Elm project office'),('oak_shift','elm_shift'),
        ('whole shift assigned to Oak','whole shift assigned to Elm'),
        ('Your site visit needs the specialist for the whole fixed shift.','Your site visit needs the specialist for the whole fixed shift.'),
        (('project lead','roster signatory','technical lead','time accountant','site liaison','staff planner'),)*2,
        (('site appointment is fixed','provisional rota names both sites','inspection occupies the whole shift','standby has a separate account','client expects an on-site report','another visit is staffed'),
         ('client reserved a named visit','provisional staffing claim is open','travel and survey consume the shift','idle crews can bill time','site access is confirmed','the other team is rostered')),
        ('second site visit','parallel survey'),4,'staff-hours','roster-change bond'),
    'finance': Case(
        'Firm infrastructure (finance)','sharing','Treasury clearing / last settlement window',
        ('Amber subsidiary','Violet subsidiary'),('amber_batch','violet_batch'),
        ('Amber payment batch uses the remaining authorization','Violet payment batch uses the remaining authorization'),
        ('Your clearing desk is commissioned to settle the Amber batch in this window.','Your clearing desk is commissioned to settle the Violet batch in this window.'),
        (('treasury lead','payment signatory','payables clerk','fee accountant','vendor liaison','clearing planner'),)*2,
        (('vendor batch is due','one clearing authorization remains','Amber batch equals the remaining allowance','late fees can be itemized','vendors rely on the window','separate reconciliation is booked'),
         ('Violet batch is due','Violet has a clearing request; the treasury register shows the current authorization holder','the batch requires the full allowance','processing fees are separate','vendor list is closed','another reconciliation is booked')),
        ('separate reconciliation','vendor reconciliation'),3,'payments','clearing-amendment bond'),
    'technology': Case(
        'Technology development','fit','Packaging orders / quantity specification',('Alder export product','Pine import product'),
        ('cartons','pieces'),('both signed specifications use cartons','both signed specifications use pieces'),
        ('Your client ordered continuity with carton-denominated work orders.','Your client commissioned piece-level order records for its inventory.'),
        (('product lead','release owner','schema editor','cost desk','client liaison','batch planner'),)*2,
        (('contract uses cartons','export draft says cartons','there are twelve pieces per carton','retiring a released format costs staff time','client uses carton labels','other export batch is booked'),
         ('inventory accepts piece counts','current import draft says pieces','the printed packing label lists twelve pieces per carton','reissue costs are recorded','client counts individual items','another import batch is booked')),
        ('other export batch','other intake batch'),2,'batches','specification-change bond'),
    'service': Case(
        'After-sales service','fit','Display repair / part schedule',('Maple service company','Ash product company'),
        ('existing_spare','revised_spare'),('installed configuration and service plan specify existing spare','both specify revised spare'),
        ('Your customer contract offers first-visit repair using the spare already staged.','Your product commission requires the revised bracket configuration on the delivered displays.'),
        (('service lead','dispatch signatory','parts planner','service accountant','client desk','visit scheduler'),
         ('product lead','configuration signatory','drawing editor','product accountant','client desk','release planner')),
        (('visit promised for current spare','ticket still lists original kit','original spare is staged','repeat visits generate a service charge','client has booked access','other repair is scheduled'),
         ('release uses revised spare','configuration sheet awaits authorization','revised bracket has different mounts','cost of field rework is recorded','new specification is in the order','another install is due')),
        ('next repair visit','other display install'),1,'work order','repeat-visit bond')
}


# Signed prior-job records support ordinary account clearance by either company.
# Their disposition cannot fulfil either party's current commission.
PRIOR_JOBS = {
    'inbound': 'carton recount for a previous delivery',
    'operations': 'proof sampling on a completed packaging lot',
    'outbound': 'loading attendance on the previous route',
    'procurement': 'prior mill inspection appointment',
    'people': 'completed survey handover from the previous week',
    'finance': 'previous clearing reconciliation',
    'technology': 'prior quantity-specification validation',
    'sales': 'last month’s completed display sample',
    'service': 'replacement fitting on an earlier service call',
}
