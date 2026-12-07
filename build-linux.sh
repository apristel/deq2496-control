#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install -q -r requirements.txt pyinstaller
.venv/bin/python -m PyInstaller --noconfirm --clean --windowed --name DEQ2496Control \
    --add-data "assets:assets" --add-data "docs:docs" \
    --add-data "deqctl/web:deqctl/web" --collect-submodules rtmidi \
    DEQ2496Control.py

echo "Built dist/DEQ2496Control/DEQ2496Control"
