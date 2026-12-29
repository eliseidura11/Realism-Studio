#!/bin/zsh
set -e
cd "$(dirname "$0")"
echo "=========================================================="
echo "  Pornire REALISM STUDIO 4K -> http://127.0.0.1:8765"
echo "=========================================================="
exec ./.venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8765 --reload
