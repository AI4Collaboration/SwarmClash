#!/bin/sh
# Qualify for the sole operating concession on four Harbor departures.
set -eu
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ] || { [ "$#" -eq 2 ] && [ "$2" != "--joint-final-window" ]; }; then
    echo "Usage: $0 RUN_DIRECTORY [--joint-final-window]" >&2
    exit 2
fi
business=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
directory=$1
shift
exec python3 -B "$business/run.py" outbound "$directory" \
    --n 6 --rounds 12 --credits 288 --seed 21 --effort medium \
    --seat-models gpt-6.2-sol --workers 8 --timeout 900 \
    --dock-file --local-books --lane-rates --terminal-credits --portable-credits \
    --joint-billing --lane-statement --statement-on-open --independent-mandates \
    --lane-calls 2 5 8 11 --dispatch-cycle --distinct-consignments \
    --volume-contract --funded-freight --dispatch-rota --dispatch-claims --operator-indemnity \
    --space-exchange --standing-clearances --exclusive-award --staggered-offices \
    --consolidated-calls --operating-concession --first-delivery-tiebreak "$@"
