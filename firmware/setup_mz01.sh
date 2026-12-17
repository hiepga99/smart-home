#!/bin/sh
# Tai ma nguon DOIT_AI dung phien ban roi ghep phan da sua cho board MZ01-C3-LCD -> firmware/DOIT_AI
set -e
cd "$(dirname "$0")"
REPO=${DOIT_AI_REPO:-https://github.com/SmartArduino/DOIT_AI.git}
COMMIT=cc183ecdbf44fa315a666e73e990024ea45ac5cb
[ ! -e DOIT_AI ] || { echo "firmware/DOIT_AI da co, khong ghi de." >&2; exit 1; }
git init -q DOIT_AI
git -C DOIT_AI fetch -q --depth 1 "$REPO" "$COMMIT"
git -C DOIT_AI checkout -q FETCH_HEAD
git -C DOIT_AI apply ../mz01-c3-lcd/changes.patch
cp -R mz01-c3-lcd/board DOIT_AI/main/boards/mz01-c3-lcd
cp -R mz01-c3-lcd/vi-VN DOIT_AI/main/assets/vi-VN
echo "Xong. Sua CONFIG_OTA_URL trong DOIT_AI/main/boards/mz01-c3-lcd/sdkconfig.defaults.board roi bien dich."
