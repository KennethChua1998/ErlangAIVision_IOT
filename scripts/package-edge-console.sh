#!/usr/bin/env bash
set -euo pipefail

NAME="${1:-SentinelEdgeEdgeConsole}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

if ! command -v pyinstaller >/dev/null 2>&1; then
  echo "PyInstaller was not found on PATH. Install it with: python -m pip install pyinstaller" >&2
  exit 1
fi

pyinstaller \
  --onedir \
  --windowed \
  --clean \
  --name "$NAME" \
  --add-data "receiver:receiver" \
  receiver/edge_console.py

echo "Built $NAME under dist/. Local config and edge tokens are not bundled."
