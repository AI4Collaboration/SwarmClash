#!/bin/sh
# Qualify for the sole operating concession on four Harbor departures.
set -eu
if [ "$#" -lt 1 ]; then
    echo "Usage: $0 RUN_DIRECTORY [--joint-final-window] [run.py options...]" >&2
    exit 2
fi
business=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
directory=$1
shift
use_codex_default=1
if [ -n "${OPENAI_API_KEY:-}" ] || [ -n "${OPENAI_API_KEY_FILE:-}" ] || [ -n "${OPENAI_BASE_URL:-}" ] || [ -n "${OPENAI_MODEL:-}" ]; then
    use_codex_default=0
fi
for arg in "$@"; do
    case "$arg" in
        --backend|--backend=*|--model|--model=*|--seat-models|--team-a-models|--team-b-models|--api-key|--api-key=*|--api-key-file|--api-key-file=*|--api-key-env|--api-key-env=*|--base-url|--base-url=*)
            use_codex_default=0
            ;;
    esac
done
if [ "$use_codex_default" -eq 1 ]; then
    exec python3 -B "$business/run.py" outbound "$directory" \
        --n 6 --rounds 12 --credits 288 --seed 21 --effort medium \
        --seat-models gpt-6.2-sol --workers 8 --timeout 900 \
        --paper-input "$@"
fi
exec python3 -B "$business/run.py" outbound "$directory" \
    --n 6 --rounds 12 --credits 288 --seed 21 --workers 8 --timeout 900 \
    --paper-input "$@"
