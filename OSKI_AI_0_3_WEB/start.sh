#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python3 -m venv .venv 2>/dev/null || true
source .venv/bin/activate
pip install -r requirements.txt
if [ -z "${OSKI_PASSWORD:-}" ]; then
  echo "USTAW HASLO: export OSKI_PASSWORD='TwojeMocneHaslo'"
  exit 1
fi
exec gunicorn --workers 1 --threads 8 --timeout 1900 --bind "0.0.0.0:${PORT:-8000}" app:app
