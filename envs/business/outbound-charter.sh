#!/bin/sh
# Qualify for the sole operating concession on four Harbor departures.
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
    --lane-calls 2 5 8 11 --dispatch-cycle --distinct-consignments \
    --volume-contract --funded-freight --dispatch-rota --dispatch-claims --operator-indemnity \
    --space-exchange --standing-clearances --exclusive-award --staggered-offices \
    --consolidated-calls --operating-concession --first-delivery-tiebreak
