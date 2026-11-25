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
    --paper-input "$@"
