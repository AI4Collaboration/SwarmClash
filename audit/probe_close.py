"""Probe: what does each close path actually require? (booking? refs? shift?)"""
from _harness import make_ledger, run_shift, visible, act, summary

def review(e):
    for ev in e.events:
        f = {k: v for k, v in ev.items() if k not in ('id','round','actor','kind','audience')}
        print(f"  {ev['id']:3d} r{ev['round']:02} {ev['actor']:>4} {ev['kind']:<22} {f}")

# --- technology (tech domain): does deliver need book? (test never books) ---
print("=== technology tech, deliver batches WITHOUT book ===")
e = make_ledger('technology', domain='tech')
run_shift(e, 1, {'A3':[{'action':'stage_mapping','term':'batches'}],
                 'B3':[{'action':'stage_mapping','term':'batches'}],
                 'A2':[{'action':'publish','term':'batches'}],
                 'B2':[{'action':'publish','term':'batches'}]})
run_shift(e, 2, {'A2':[{'action':'deliver'}]})
print("outcome after s2 deliver:", e.outcome, "booking A:", e.booking['A'])
dv = [ev for ev in e.events if ev['kind'] in ('deliver','declined')]
for ev in dv: print("   ", ev['kind'], ev.get('reason',''), 'r', ev['round'])

# --- technology same-shift deliver (publish prior shift) ---
print("\n=== technology: can A publish+check+deliver same shift if B published earlier ===")
e2 = make_ledger('technology', domain='tech')
run_shift(e2, 1, {'B3':[{'action':'stage_mapping','term':'batches'}],
                  'B2':[{'action':'publish','term':'batches'}]})
run_shift(e2, 2, {'A3':[{'action':'stage_mapping','term':'batches'}],
                  'A2':[{'action':'publish','term':'batches'},{'action':'deliver'}]})
print("outcome:", e2.outcome, "closed_by:", e2.closed_by, "cash:", e2.cash)

# --- procurement: can A close ALONE in shift 1? ---
print("\n=== procurement bio, A alone shift 1 ===")
e3 = make_ledger('procurement', domain='bio')
run_shift(e3, 1, {'A2':[{'action':'book','term':'helix_lot'},
                        {'action':'book_proof'},{'action':'book_press'},
                        {'action':'exercise'}]})
print("outcome:", e3.outcome, "closed_by:", e3.closed_by, "round of close:",
      next((ev['round'] for ev in e3.events if ev['kind']=='exercise'), None))
print("summary:", summary(e3))

# --- people: timeline to exercise ---
print("\n=== people bio, A path ===")
e4 = make_ledger('people', domain='bio')
run_shift(e4, 1, {'A1':[{'action':'request_client_record','term':'mercy_shift'}],
                  'A2':[{'action':'book','term':'mercy_shift'}]})
cr = next((ev['id'] for ev in e4.events if ev['kind']=='client_response' and ev.get('office')=='A'), None)
permit = next((ev['id'] for ev in e4.events if ev['kind']=='site_access_permit' and ev.get('office')=='A'), None)
print("client_response id:", cr, "permit id:", permit, "early:", e4.early)
run_shift(e4, 2, {'A2':[{'action':'reserve','refs':[cr,permit]}]})
res = [ev for ev in e4.events if ev['kind'] in ('reserve','declined') and ev['round']==2]
print("shift2:", [(ev['kind'],ev.get('reason','')) for ev in res])
# allocation decided at settle of min(rounds-1, early)=4
for r in range(3,5):
    run_shift(e4, r, {})
print("after shift4 settle, allocation:", e4.allocation)
run_shift(e4, 5, {'A2':[{'action':'exercise'}]})
print("outcome:", e4.outcome, "closed_by:", e4.closed_by)
