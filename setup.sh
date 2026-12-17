#!/bin/bash
# Cai dat server tren Mac Apple Silicon. Chay lai bao nhieu lan cung duoc: khong ghi de cau hinh da co.
#   ./setup.sh              cai day du (co tai model AI ~4.7 GB)
#   ./setup.sh --no-model   bo qua buoc tai model (dung Gemini, hoac tu tai sau)
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
die() { printf '\033[1;31mLoi: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ] || die "Bo cai nay chi ho tro Mac chip Apple (M1 tro len)."
command -v brew >/dev/null || die "Chua co Homebrew. Cai theo huong dan tai https://brew.sh roi chay lai."

say "Cong cu he thong (Homebrew)"
for f in python@3.13 ffmpeg opus ollama; do
  brew list --formula "$f" >/dev/null 2>&1 || brew install "$f"
done

say "Thu vien Python (lan dau mat vai phut)"
[ -x server/.venv/bin/python ] || "$(brew --prefix python@3.13)/bin/python3.13" -m venv server/.venv
server/.venv/bin/python -m pip install -q --upgrade pip
server/.venv/bin/python -m pip install -q -r server/requirements.txt -c server/constraints.txt

say "File cau hinh"
server/.venv/bin/python - <<'PY'
import re, secrets
from pathlib import Path

def put(text, key, value):
    return re.sub(rf"(?m)^{key}=.*$", f"{key}={value}", text)

env = Path("server/.env")
if env.exists():
    print("  giu nguyen server/.env")
else:
    t = Path("server/.env.example").read_text(encoding="utf-8")
    t = put(t, "HOME_ID", "home-" + secrets.token_hex(4))
    t = put(t, "WEB_TOKEN", secrets.token_urlsafe(12))
    t = put(t, "XIAOZHI_TOKEN", "xz-" + secrets.token_hex(8))
    env.touch(mode=0o600)
    env.write_text(t, encoding="utf-8")
    print("  da tao server/.env")

home = re.search(r"(?m)^HOME_ID=(.*)$", env.read_text(encoding="utf-8")).group(1).strip()
for d in ("esp32/smart_home", "wokwi"):
    cfg = Path(d, "config.h")
    if cfg.exists():
        print(f"  giu nguyen {cfg}")
        continue
    t = Path(d, "config.example.h").read_text(encoding="utf-8")
    cfg.write_text(t.replace("home-doi-ma-nay", home), encoding="utf-8")
    print(f"  da tao {cfg}")
PY

if [ "${1:-}" != "--no-model" ]; then
  MODEL=$(sed -n 's/^OLLAMA_MODEL=//p' server/.env)
  say "Model AI: $MODEL"
  if ! curl -fs http://127.0.0.1:11434/api/version >/dev/null; then
    brew services start ollama
    for _ in $(seq 1 30); do curl -fs http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
  fi
  ollama pull "$MODEL"
fi

say "Xong! Chay server bang: ./run.sh"
