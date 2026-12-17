#!/bin/bash
# Chay server. Dung: Ctrl+C
set -euo pipefail
cd "$(dirname "$0")/server"
[ -x .venv/bin/python ] && [ -f .env ] || { echo "Chua cai dat. Hay chay ./setup.sh truoc." >&2; exit 1; }
get() { sed -n "s/^$1=//p" .env | tail -1; }
PORT=$(get PORT); PORT=${PORT:-8000}
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Cong $PORT dang co chuong trinh khac dung (co the server da chay roi)." >&2; exit 1
fi
echo "Trang quan ly : http://localhost:$PORT/console"
echo "Ma dang nhap  : dong WEB_TOKEN trong server/.env"
exec .venv/bin/python -m app.main
