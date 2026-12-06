#!/usr/bin/env bash
# macOS/Linux counterpart of start_desk.ps1. Usage: ./tools/start_desk.sh [port]
set -euo pipefail
cd "$(dirname "$0")/.."
exec "${PYTHON:-python3.12}" -B local_demo.py --port "${1:-8765}" \
  --state-dir "${XDG_STATE_HOME:-$HOME/.local/state}/HotelArrivalDesk"
