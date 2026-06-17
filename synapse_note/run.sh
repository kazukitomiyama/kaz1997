#!/usr/bin/env bash
# Synapse Note 起動スクリプト
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"

echo "🌌 Synapse Note を起動します → http://localhost:${PORT}"
exec python -m uvicorn backend.app:app --host 0.0.0.0 --port "${PORT}" --reload
