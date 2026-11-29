#!/bin/zsh
# Daily encrypted backup + pruning. Schedule with deploy/com.medimitra.backup.plist (see docs/HOSTING.md).
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/python -m app.admin backup
.venv/bin/python -m app.admin prune
