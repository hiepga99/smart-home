#!/bin/sh
# Tao font tieng Viet 16px cho loa (LVGL), dung PuHui (chu Han + kana) lam font du phong.
set -e
cd "$(dirname "$0")"
OUT=../DOIT_AI/main/boards/mz01-c3-lcd/font_vi_16_4.c
npx -y lv_font_conv@1.5.2 --force-fast-kern-format --no-compress --no-prefilter \
  --font BeVietnamPro-Medium.ttf -r 0x20-0x7E -r 0xA0-0xFF -r 0x1EA0-0x1EF9 \
  --symbols "ĂăĐđĨĩŨũƠơƯư–—‘’“”…•·°×÷€" \
  --format lvgl --lv-include lvgl.h --bpp 4 --size 16 -o "$OUT"
python3 - "$OUT" <<'PY'
import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
s = s.replace('/*Initialize a public general font descriptor*/',
              '/*Chu khong co trong font nay (chu Han, kana) -> lay tu PuHui*/\n'
              'LV_FONT_DECLARE(font_puhui_16_4);\n\n/*Initialize a public general font descriptor*/', 1)
s = s.replace('    .dsc = &font_dsc ', '#if LVGL_VERSION_MAJOR >= 8\n    .fallback = &font_puhui_16_4,\n#endif\n    .dsc = &font_dsc ', 1)
assert s.count('font_puhui_16_4') == 2
open(p, "w", encoding="utf-8").write(s)
PY
echo "Da tao $OUT"
