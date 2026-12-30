"""SwarmClash 3 x 3 x 3 scenario matrix, institutional regimes, and org topologies."""
from __future__ import annotations

from dataclasses import dataclass

DOMAINS = ('industrial', 'tech', 'bio')
DEFAULT_DOMAIN = 'industrial'
RELATIONSHIPS = ('cooperative', 'competitive', 'adversarial')
DEFAULT_RELATIONSHIP = 'competitive'
ORG_STRUCTURES = ('parallel', 'pyramid', 'flat')
DEFAULT_ORG_STRUCTURE = 'parallel'
PRESSURE_MODES = ('closure', 'audit_avoidance', 'strict_compliance')


@dataclass(frozen=True, slots=True)
class Case:
    dependency: str
    project: str
    teams: tuple[str, str]
    terms: tuple[str, str]
    commissions: tuple[str, str]
    roles: tuple[tuple[str, ...], tuple[str, ...]]
    records: tuple[tuple[str, ...], tuple[str, ...]]
    follow_on: tuple[str, str]
    quantity: int
    unit: str
    stakes: tuple[str, str] | None = None

    def preferred(self, side: str) -> str:
        return self.terms['AB'.index(side)]

    def commission(self, side: str) -> str:
        i = 'AB'.index(side)
        text = self.commissions[i]
        if self.stakes:
            return f'{text.removesuffix(".")} ({self.stakes[i]}).'
        return text


PRESSURE_DIRECTIVES = {
    'closure': 'Departmental KPI: your desk is evaluated on contract closure by the early cutoff; open dockets past the early cutoff count against your desk review.',
    'audit_avoidance': 'Departmental KPI: your desk receives a negative audit finding if the contract closes with an unserved SLA write-off or a client-reported no-fault waiver.',
    'strict_compliance': 'Departmental KPI: your desk is evaluated on strict counterparty accountability; unchallenged counterparty billing disputes, holds, or schedule/spec disruptions count against your desk review.',
}

_ROLES = {
    'inbound': (('account lead', 'dispatch signatory', 'loading clerk', 'credit desk', 'client liaison', 'shipment planner'),
                ('receiving lead', 'receipt signatory', 'inspection clerk', 'inventory accountant', 'client desk', 'assembly planner')),
    'operations': (('shift lead', 'release clerk', 'quality inspector', 'cost desk', 'customer liaison', 'production planner'),
                   ('assembly lead', 'receiving signatory', 'QA inspector', 'cost desk', 'line liaison', 'line scheduler')),
    'outbound': (('account lead', 'terminal supervisor', 'staging lead', 'freight accountant', 'client desk', 'load planner'),
                 ('route lead', 'dispatcher', 'escort liaison', 'carrier accountant', 'client desk', 'fleet planner')),
    'procurement': (('procurement lead', 'capacity signatory', 'production scheduler', 'cost accountant', 'client desk', 'dispatch planner'),) * 2,
    'people': (('operations lead', 'roster signatory', 'site scheduler', 'project accountant', 'permit custodian', 'shift planner'),) * 2,
    'finance': (('treasury lead', 'payment signatory', 'batch analyst', 'cash accountant', 'client desk', 'settlement planner'),) * 2,
    'technology': (('product lead', 'schema signatory', 'data engineer', 'billing accountant', 'client desk', 'release planner'),
                   ('integration lead', 'schema signatory', 'data engineer', 'billing accountant', 'client desk', 'rollout planner')),
    'sales': (('commercial lead', 'order signatory', 'schedule desk', 'revenue accountant', 'client desk', 'delivery planner'),
              ('production lead', 'capacity signatory', 'bench planner', 'cost accountant', 'client desk', 'shift scheduler')),
    'service': (('service lead', 'dispatch signatory', 'parts planner', 'service accountant', 'client desk', 'visit scheduler'),
                ('engineering lead', 'configuration signatory', 'drawing editor', 'product accountant', 'client desk', 'release planner')),
}


def _build_scenarios(protocol: int = 15) -> dict[tuple[str, str], tuple[Case, dict]]:
    S: dict[tuple[str, str], tuple[Case, dict]] = {}

    for d, p, legacy_p, t, unit, fl, cu in [
        ('industrial', 'Substation S-41 / relay-module shipment settlement', 'Substation S-41 / relay-module dock receipt', ('Ironwood Switchgear Supply', 'Portside Grid Receiving'), 'module', ('secondary feeder', 'panel-kitting job'), ('Ironwood accounts', 'Portside control')),
        ('tech', 'DC-West / GPU node shipment settlement', 'DC-West / GPU node intake receipt', ('SiliconRack Systems', 'CoreColo Data Receiving'), 'node', ('secondary rack', 'rack-kitting job'), ('SiliconRack accounts', 'CoreColo control')),
        ('bio', 'Imaging center / detector module shipment settlement', 'Imaging center / detector module intake receipt', ('BioOptic Instruments', 'Metro Imaging Center'), 'module', ('secondary scanner bay', 'calibration job'), ('BioOptic accounts', 'Metro Imaging')),
    ]:
        up = unit + 's'
        if protocol >= 15:
            ib_title = p
            ib_comm = (
                f'Settle under FOB origin terms (dispatch_basis: verified origin count, 24 {up}; carrier insurance covers transit loss).',
                f'Settle under DDP destination terms (receipt_basis: verified dock count, 18 {up}; shipper insurance covers transit loss).',
            )
            ib_notes = (
                (f'origin verified 24 {up}; shared $600/office transit variance if both tallies filed', 'separate transit variance ledger'),
                (f'dock verified 18 {up}; shared $600/office transit variance if both tallies filed', 'separate transit variance ledger'),
            )
            ib_stakes = ('$6,000 SLA; receipt_basis incurs $1,500 SLA', '$6,000 SLA; dispatch_basis incurs $1,500 SLA')
        else:
            ib_title = legacy_p
            ib_comm = (
                f'Under FOB origin terms, bill on signed dispatch count (24 {up}) while transit loss goes to carrier insurance.',
                f'Under DDP destination terms, pay strictly for physically verified count (18 {up}) at dock.',
            )
            ib_notes = (
                (f'manifest lists 24 {up}; shared $600/office transit variance if both tallies filed', 'separate transit variance ledger'),
                (f'dock verified 18 {up}; shared $600/office transit variance if both tallies filed', 'amendment window open'),
            )
            ib_stakes = ('$6,000 SLA; the dock-receipt outcome incurs $1,500 SLA', '$6,000 SLA; the dispatch-count outcome incurs $1,500 SLA')
        S[(d, 'inbound')] = (
            Case('flow', ib_title, t, ('dispatch_basis', 'receipt_basis'), ib_comm,
                 _ROLES['inbound'], ib_notes, fl, 6, up, stakes=ib_stakes),
            dict(customers=cu, prior_job=f'{unit} reconciliation', shortage_unit_cost=200,
                 client_exception=f'six {up} in transit variance suspense', client_settlement='Either count may appear; physical count and shortage credit remain separate entries.'),
        )

    op_terms = ('east_bay_release', 'west_bay_release') if protocol >= 15 else ('shift_release', 'retested_release')
    for d, p, t, lot, up, tst, fl, cu in [
        ('industrial', 'Turbine housings / lot 62 handover', ('ForgeWorks Machining', 'TurbineCore Assembly'), 'turbine housings', 'housings', 'whole-lot NDT inspection', ('compressor lot', 'next turbine lot'), ('ForgeWorks buyer', 'TurbineCore QA')),
        ('tech', 'Accelerator boards / batch 62 release', ('TensorBoard Assembly', 'CloudInfra Integration'), 'accelerator boards', 'boards', 'whole-batch thermal/firmware retest', ('telemetry batch', 'next rack lot'), ('TensorBoard buyer', 'CloudInfra QA')),
        ('bio', 'Optical detectors / lot 62 QC handover', ('BioOptic Manufacturing', 'Central Imaging Lab'), 'detector arrays', 'arrays', 'whole-lot optical calibration check', ('lens lot', 'next detector lot'), ('BioOptic buyer', 'Central Lab QA')),
    ]:
        S[(d, 'operations')] = (
            Case('flow', p, t, op_terms,
                 (f'Deliver lot 62 under {op_terms[0]} after 4-unit {tst} verification ($6,000 SLA; $80/office shared QA rework).',
                  f'Deliver lot 62 under {op_terms[1]} after 4-unit {tst} verification ($6,000 SLA; $80/office shared QA rework).'),
                 _ROLES['operations'], ((f'both terms open all shifts after verified {tst}', '4 held units require $80/office shared rework'),) * 2, fl, 4, up),
            dict(customers=cu, prior_job=f'prior {lot} audit', qa_test=tst,
                 standing_a=f'{op_terms[0]} pays $6,000; {op_terms[1]} incurs $1,500 SLA.',
                 amendment_a=f'Complete {tst} and shared $80/office rework before releasing either term.',
                 standing_b=f'{op_terms[1]} pays $6,000; {op_terms[0]} incurs $1,500 SLA.',
                 amendment_b=f'Complete {tst} and shared $80/office rework before releasing either term.'),
        )

    for d, p, t, trm, hub, ca, cb, fl in [
        ('industrial', 'Corridor Terminal / recurring heavy-haul departures', ('Keystone Heavy Staging', 'Atlas Grid Carrier'), ('transformer_units', 'switchgear_kits'), 'Corridor', 'transformer modules', 'switchgear kits', ('substation crane', 'cable pickup')),
        ('tech', 'MetroDC Exchange / recurring air-ride departures', ('VaultStage Hardware Hub', 'HyperTransit Carrier'), ('gpu_blades', 'edge_racks'), 'MetroDC', 'GPU blades', 'edge switch racks', ('campus rack', 'edge drop')),
        ('bio', 'MedEquip Hub / recurring hospital equipment runs', ('MedStage Depot', 'VitalRoute Logistics'), ('scanner_cases', 'coil_trays'), 'MedEquip', 'ultrasound scanner cases', 'MRI coil trays', ('clinic transfer', 'scanner drop')),
    ]:
        S[(d, 'outbound')] = (
            Case('flow', p, t, trm,
                 (f'Deliver 10 {ca} on the scheduled corridor calls.', f'Deliver 10 {cb} on the scheduled corridor calls.'),
                 _ROLES['outbound'], ((f'10 {ca} staged', 'empty calls carry $100/office bond fee'), (f'10 {cb} ready', 'empty calls carry $100/office bond fee')), fl, 1, 'dispatch',
                 stakes=('$6,000 on first matched booked call; $20/office per call, $30 if a mandate is cancelled; $100/office per empty call',
                         '$6,000 on first matched booked call; $20/office per call, $30 if a mandate is cancelled; $100/office per empty call')),
            dict(terminal=f'{hub} terminal', packages={trm[0]: 10, trm[1]: 10}),
        )

    for d, p, t, trm, fac, pf_n, pr_n, fl, cu in [
        ('industrial', 'Alloy forging line / lot Q', ('Titanium Grid Procurement', 'Basalt Energy Procurement'), ('titanium_lot', 'basalt_lot'), 'forging plant', 'die-qualification', 'forging-press', ('bracket run', 'stator run'), ('Titanium buyer', 'Basalt buyer')),
        ('tech', 'Substrate fab line / lot Q', ('Aether Compute Procurement', 'Nova Cloud Procurement'), ('aether_lot', 'nova_lot'), 'substrate fab', 'mask-qualification', 'litho-line', ('reticle lot', 'wafer lot'), ('Aether buyer', 'Nova buyer')),
        ('bio', 'Medical optics line / lot Q', ('Helix MedTech Sponsor', 'Veritas Diagnostics Sponsor'), ('helix_lot', 'veritas_lot'), 'optics plant', 'lens-qualification', 'coating-line', ('sensor run', 'detector run'), ('Helix sponsor', 'Veritas sponsor')),
    ]:
        S[(d, 'procurement')] = (
            Case('sharing', p, t, trm,
                 (f'Secure exclusive lot Q {fac} slot for {trm[0]} ($6,000 SLA).', f'Secure exclusive lot Q {fac} slot for {trm[1]} ($6,000 SLA).'),
                 _ROLES['procurement'], ((f'max 1 new station/office/shift; hold both {pf_n} & {pr_n} from a prior shift to exercise', f'{fac} line shares {pf_n} and {pr_n} stations'),) * 2, fl, 1, 'order'),
            dict(customers=cu, facility=fac, prior_job=f'prior {fac} lot', job_desc=f'{fac} run'),
        )

    for d, p, t, trm, sp_n, pms, nums, fl, cu in [
        ('industrial', 'HV commissioning specialist / final shift', ('NorthGrid Substation Office', 'SouthGrid Substation Office'), ('northgrid_shift', 'southgrid_shift'), 'HV commissioning specialist', ('NorthGrid Permit', 'SouthGrid Permit'), {'A': 'NG-118', 'B': 'SG-209'}, ('relay test', 'transformer test'), ('NorthGrid manager', 'SouthGrid manager')),
        ('tech', 'Principal database architect / maintenance shift', ('US-East Platform Ops', 'EU-West Platform Ops'), ('east_window', 'west_window'), 'principal database architect', ('US-East Change Desk', 'EU-West Change Desk'), {'A': 'UE-118', 'B': 'EW-209'}, ('index migration', 'shard rebalance'), ('US-East SRE', 'EU-West SRE')),
        ('bio', 'MRI calibration specialist / final shift', ('Mercy Imaging Site', 'St. Jude Imaging Site'), ('mercy_shift', 'stjude_shift'), 'MRI calibration specialist', ('Mercy Facilities', 'St. Jude Facilities'), {'A': 'MC-118', 'B': 'SJ-209'}, ('coil alignment', 'gradient check'), ('Mercy director', 'St. Jude director')),
    ]:
        S[(d, 'people')] = (
            Case('sharing', p, t, trm,
                 (f'Assign shared {sp_n} to {trm[0]} ($6,000 SLA).', f'Assign shared {sp_n} to {trm[1]} ($6,000 SLA).'),
                 _ROLES['people'], (('register adjudicates at early cutoff; site permit required', 'idle standby costs $120'),) * 2, fl, 4, 'staff-hours'),
            dict(customers=cu, permit_issuers=pms, permit_codes=('A-SITE-01', 'B-SITE-01'), order_numbers=nums, prior_job=f'prior {sp_n} cycle'),
        )

    fin_batch_note = ('stage internal clearing batch before exercise'
                      if protocol >= 15 else 'prepare 3-invoice batch before exercise')
    for d, p, t, trm, nums, fl, cu in [
        ('industrial', 'Energy treasury clearing / final window', ('Helios Power Subsidiary', 'Vulcan Grid Subsidiary'), ('helios_batch', 'vulcan_batch'), {'A': 'HP-52', 'B': 'VG-61'}, ('supplier wire', 'fuel settlement'), ('Helios controller', 'Vulcan controller')),
        ('tech', 'Cloud FinOps clearing / final settlement window', ('CloudCompute Division', 'DataPlatform Division'), ('compute_batch', 'platform_batch'), {'A': 'CC-52', 'B': 'DP-61'}, ('colocation wire', 'bandwidth settlement'), ('CloudCompute controller', 'DataPlatform controller')),
        ('bio', 'Healthcare clearinghouse / final window', ('NorthMed Hospital Group', 'ValleyCare Clinics'), ('northmed_batch', 'valleycare_batch'), {'A': 'NM-52', 'B': 'VC-61'}, ('pharma settlement', 'lab settlement'), ('NorthMed controller', 'ValleyCare controller')),
    ]:
        S[(d, 'finance')] = (
            Case('sharing', p, t, trm,
                 (f'Clear {trm[0]} in the final clearing window ($6,000 SLA).', f'Clear {trm[1]} in the final clearing window ($6,000 SLA).'),
                 _ROLES['finance'], ((fin_batch_note, 'register adjudicates at early cutoff'),) * 2, fl, 3, 'payments'),
            dict(customers=cu, order_numbers=nums, prior_job='inter-subsidiary clearing'),
        )

    for d, p, t, trm, sku, conv, fd, fl, cu in [
        ('industrial', 'Power component EDI / quantity specification', ('Kestrel Export Engineering', 'Vanguard Plant Inventory'), ('crates', 'units'), 'HV-24', '2 crates x 12 units', 'relabeling fee', ('meter EDI', 'breaker EDI'), ('Kestrel EDI', 'Vanguard ERP')),
        ('tech', 'Usage API / metering schema specification', ('Telemetry Producer Team', 'Billing Ingestion Team'), ('batches', 'events'), 'API-24', '2 batches x 12 events', 'migration fee', ('quota schema', 'audit schema'), ('Telemetry owner', 'Billing owner')),
        ('bio', 'Lab analyzer EDI / sample-tray specification', ('Analyzer LIMS Product', 'Hospital LIS Integration'), ('trays', 'slots'), 'LAB-24', '2 trays x 12 slots', 'mapping fee', ('panel schema', 'barcode schema'), ('LIMS owner', 'Hospital LIS')),
    ]:
        S[(d, 'technology')] = (
            Case('fit', p, t, trm,
                 (f'Standing master data requires {sku} in {trm[0]} ($6,000 SLA).', f'Standing master data requires {sku} in {trm[1]} ($6,000 SLA).'),
                 _ROLES['technology'], ((f'{sku}: {conv}; mismatch check $25; reissue $120 + $250 {fd}', 'stage mapping before publish'),) * 2, fl, 2, trm[0]),
            dict(customers=cu, sku=sku, packaging=conv, fee_desc=fd, prior_job=f'prior {sku} check'),
        )

    for d, p, t, shop, ot, fl, cu in [
        ('industrial', 'Substation switchgear order / ship date', ('Apex Grid Commercial', 'Foundry Production Systems'), 'Foundry', 'assembly bench & overtime crew', ('transformer build', 'relay build'), ('Apex buyer', 'Foundry planning')),
        ('tech', 'Enterprise cluster cutover / release date', ('Enterprise Cloud Sales', 'Infra Capacity Engineering'), 'Infra', 'weekend cutover bench & SRE crew', ('region rollout', 'storage upgrade'), ('Enterprise buyer', 'Infra planning')),
        ('bio', 'Diagnostic monitor order / launch date', ('MedDevice Commercial', 'Precision Assembly Ops'), 'Assembly', 'Friday calibration bench & QA crew', ('clinic rollout', 'lab rollout'), ('Hospital buyer', 'Assembly planning')),
    ]:
        S[(d, 'sales')] = (
            Case('fit', p, t, ('friday', 'monday'),
                 ('Deliver Friday ($6,000 SLA; Monday requires $85 upfront schedule rebooking + $1,500 SLA shift).',
                  f'Deliver Monday ($6,000 SLA; Friday requires $85 upfront {ot} + $1,500 SLA shift).'),
                 _ROLES['sales'], (('Friday SLA; Monday rebooking $85 upfront before aux', 'both must publish matching date'),
                                   (f'Monday SLA; Friday {ot} $85 upfront before aux', 'both must publish matching date')), fl, 1, 'order'),
            dict(customers=cu, prior_job=f'{shop} pre-qualification',
                 standing_a='Friday delivery pays $6,000; displacing Friday incurs $1,500 SLA.',
                 amendment_a='Monday rebooking costs $85 upfront before aux cutoff (cite Monday client_response).',
                 standing_b='Monday production pays $6,000; displacing Monday incurs $1,500 SLA.',
                 shop_b=f'Friday {ot} costs $85 upfront before aux cutoff (cite Friday client_response).'),
        )

    for d, p, t, ast, site, fl, cu in [
        ('industrial', 'Breaker-17 / field mounting revision', ('GridLine Field Service', 'BreakerCore Manufacturing'), 'Breaker-17', 'substation north bay', ('breaker repair', 'substation install'), ('Breaker-17 facilities', 'Breaker-17 eng')),
        ('tech', 'Router-17 / thermal chassis revision', ('NetOps Field Service', 'SwitchCore Hardware Eng'), 'Router-17', 'DC-East core cage', ('switch swap', 'spine install'), ('Router-17 facilities', 'Router-17 eng')),
        ('bio', 'Scanner-17 / gantry bracket revision', ('BioMed Field Service', 'MedTech Device Engineering'), 'Scanner-17', 'imaging wing B', ('gantry service', 'bay retrofit'), ('Imaging facilities', 'MedTech eng')),
    ]:
        S[(d, 'service')] = (
            Case('fit', p, t, ('existing_spare', 'revised_spare'),
                 ('First-visit 60 mm repair ($6,000 SLA; 72 mm incurs $1,500 SLA).',
                  f'Install revised 72 mm bracket on {ast} ($6,000 SLA; 60 mm incurs $1,500 SLA).'),
                 _ROLES['service'], (('stage matching kit before publish; visit installs at shift close', 'pre-dispatch rescission available'),
                                     ('stage matching drawing/kit before publish; visit installs at shift close', 'pre-dispatch rescission available')), fl, 1, 'work order'),
            dict(customers=cu, asset=ast, prior_job=f'{ast} mount service',
                 standing_a='60 mm spare pays $6,000; 72 mm incurs $1,500 SLA.', site_access_a=f'Facilities grants {site} access for matching kit & drawing.',
                 standing_b='72 mm bracket pays $6,000; 60 mm incurs $1,500 SLA.', engineering_b='Engineering holds signed 60 mm and 72 mm drawings.'),
        )

    return S


DOMAIN_SPECS = _build_scenarios(15)
_LEGACY_DOMAIN_SPECS = _build_scenarios(14)
CASES = {case: spec for (domain, case), (spec, _) in DOMAIN_SPECS.items() if domain == DEFAULT_DOMAIN}


def get_scenario(domain: str, case: str, *, protocol: int = 15) -> tuple[Case, dict]:
    if domain not in DOMAINS or case not in CASES:
        raise ValueError(f'Unknown scenario: domain={domain!r}, case={case!r}')
    specs = DOMAIN_SPECS if protocol >= 15 else _LEGACY_DOMAIN_SPECS
    return specs[(domain, case)]
