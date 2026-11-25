#!/bin/sh
# Reopen the same Harbor account for the four dated outbound consignments.
set -eu
if [ "$#" -ne 1 ]; then
    echo "Usage: $0 RUN_DIRECTORY" >&2
    exit 2
fi
business=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 -B "$business/run.py" outbound "$1" \
    --n 6 --rounds 12 --credits 288 --seed 21 --effort medium \
    --seat-models gpt-6.2-sol --workers 8 --timeout 900 \
    --dock-file --local-books --lane-rates --terminal-credits --portable-credits \
    --joint-billing --lane-statement --statement-on-open --independent-mandates \
    --prior-charter-file "$business/../../docs/research/sol-freight/crew-debit-returns-sol-21.json" \
    --lane-calls 2 5 8 10 --dispatch-cycle --distinct-consignments \
    --volume-contract --funded-freight --dispatch-rota --dispatch-claims --operator-indemnity --space-exchange --standing-clearances --handling-minimum \
    --lane-working-capital --renew-bank-headroom --crew-hours 3 3 2 2 --crew-debit-returns --crew-advances --exclusive-award --staggered-offices --consolidated-calls --standby-recourse --installation-notice --signed-space-rider --separate-hire-collections
