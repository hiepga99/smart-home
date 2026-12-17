"""Viet hoa giao dien firmware loa XiaoZhi (MZ01-C3, v1.8.14) bang cach thay chuoi trong file .bin.

Khong build lai firmware (ban goc xiaozhi-esp32 khong co driver VB6824 -> mat tieng).
Chi thay cac chuoi giao dien tieng Trung bang tieng Viet co cung (hoac it hon) so byte,
roi tinh lai checksum + SHA256 cua image ESP32 de bootloader chap nhan.

Chay:  .venv/bin/python tools/patch_firmware_vi.py app_goc.bin app_vi.bin [thu_muc_am_thanh]
  thu_muc_am_thanh: cac file <offset>.ogg do tools/make_prompts_vi.py tao (cau nhac tieng Viet).
"""
import hashlib
import struct
import sys
from pathlib import Path

from make_prompts_vi import ogg_size_at

# offset trong file .bin : (chuoi goc, chuoi moi). Font chinh cua firmware co du dau tieng Viet.
PATCHES = {
    0x622c: ("正在初始化...", "Đang mở máy..."),
    0x6240: ("电量低，请充电", "Pin yếu, hãy sạc"),
    0x68cc: ("正在寻找可用服务", "Đang tìm máy chủ..."),
    0x695c: ("无法连接服务，请稍后再试", "Không kết nối được máy chủ"),
    0x69ec: ("发送失败，请检查网络", "Lỗi gửi, kiểm tra mạng"),
    0x6c68: ("等待响应超时", "Chờ quá lâu"),
    0x7c34: ("AEC 关闭", "AEC: tắt"),
    0x7c40: ("AEC 开启", "AEC: bật"),
    0x7cbc: ("激活设备", "Kích hoạt"),
    0x7ccc: ("待命", "Chờ"),
    0x7cf8: ("连接中...", "Nối..."),
    0x7d08: ("聆听中...", "Hãy nói..."),
    0x7d18: ("说话中...", "Nói..."),
    0x7fc0: ("检查新版本...", "Xem bản mới..."),
    0x8014: ("检查新版本失败，将在 %d 秒后重试：%s", "Lỗi kiểm tra, thử lại sau %d giây: %s"),
    0x8048: ("错误", "Lỗi"),
    0x80a0: ("正在升级系统...", "Đang cập nhật..."),
    0x80b8: ("OTA 升级", "Nâng cấp"),
    0x80c8: ("新版本 ", "Có bản "),
    0x813c: ("升级失败", "Lỗi OTA"),
    0x8230: ("版本 ", "Bản "),
    0x82a8: ("\n设备码:", "\nMã máy:"),
    0x82b4: ("升级模式", "Chế độ OTA"),
    0x82c4: ("登录服务器...", "Vào máy chủ..."),
    0x9950: ("扫描 Wi-Fi...", "Quét Wi-Fi..."),
    0x996c: ("进入配网模式...", "Cài đặt Wi-Fi..."),
    0x9a3c: ("连接 ", "Nối "),
    0x9a44: ("已连接 ", "Đã vào "),
    0x9a58: ("手机连接热点 ", "Kết nối Wi-Fi "),
    0x9a6c: ("，浏览器访问 ", ", rồi mở trang "),
    0x9a84: ("配网模式", "Cài Wi-Fi"),
    0x9d30: ("最大音量", "Âm tối đa"),
    0x9d40: ("已静音", "Im lặng"),
    0x9d60: ("开始配网", "Cài Wi-Fi"),
    0xa560: ("音量 ", "Âm: "),
    0xa900: ("提醒", "Chú ý"),
}


def _ascii_tail(o: bytes) -> bytes:
    """Phan ASCII o cuoi chuoi (sau ky tu UTF-8 nhieu byte cuoi cung)."""
    i = len(o)
    while i and o[i - 1] < 0x80:
        i -= 1
    return o[i:]


def image_layout(b: bytes):
    """Tra ve (vi tri byte checksum, co hash SHA256 khong)."""
    assert b[0] == 0xE9, "khong phai image ESP32"
    nseg = b[1]
    hash_appended = b[23] == 1
    pos = 24
    for _ in range(nseg):
        _addr, ln = struct.unpack_from("<II", b, pos)
        pos += 8 + ln
    pos += 15 - (pos % 16)      # checksum nam o byte cuoi cua khoi 16 byte
    return pos, hash_appended


def fix_footer(b: bytearray) -> int:
    nseg = b[1]
    pos, chk = 24, 0xEF
    for _ in range(nseg):
        _addr, ln = struct.unpack_from("<II", b, pos)
        for x in b[pos + 8:pos + 8 + ln]:
            chk ^= x
        pos += 8 + ln
    cpos, hashed = image_layout(b)
    b[cpos] = chk
    end = cpos + 1
    if hashed:
        b[end:end + 32] = hashlib.sha256(b[:end]).digest()
        end += 32
    return end


def patch(src: bytes, sounds_dir: str | None = None) -> bytes:
    b = bytearray(src)
    for f in sorted(Path(sounds_dir).glob("0x*.ogg")) if sounds_dir else []:
        off, data = int(f.stem, 16), f.read_bytes()
        cap = ogg_size_at(src, off)
        assert cap > 0 and len(data) <= cap, f"{f.name}: {len(data)} > {cap} byte"
        # Firmware biet do dai file goc; phan du dien 0 -> bo doc Ogg khong thay "OggS" nua thi dung
        b[off:off + cap] = data + b"\0" * (cap - len(data))
    for off, (old, new) in PATCHES.items():
        o, n = old.encode(), new.encode()
        assert b[off:off + len(o) + 1] == o + b"\0", f"{off:#x}: chuoi goc khong khop"
        # Linker gop chuoi co duoi giong nhau: code khac co the tro vao DUOI cua chuoi goc
        # (vd "%s", "...", " "). Phai giu duoi ASCII do o DUNG dia chi cu -> chuoi moi dai dung
        # bang chuoi goc, ket thuc bang cung duoi; thieu thi dem dau cach o dau.
        tail = _ascii_tail(o)
        if tail:
            assert n.endswith(tail), f"{off:#x}: '{new}' phai ket thuc bang {tail!r}"
            assert len(n) <= len(o), f"{off:#x}: '{new}' dai {len(n)} > {len(o)} byte"
            n = b" " * (len(o) - len(n)) + n
            b[off:off + len(o)] = n
        else:
            cap = len(o)
            while b[off + cap + 1] == 0:   # cho trong (byte 0 dem) sau chuoi goc
                cap += 1
            assert len(n) <= cap, f"{off:#x}: '{new}' dai {len(n)} > {cap} byte"
            b[off:off + cap + 1] = n + b"\0" * (cap + 1 - len(n))
    end = fix_footer(b)
    return bytes(b[:end])


if __name__ == "__main__":
    src = open(sys.argv[1], "rb").read()
    sounds = sys.argv[3] if len(sys.argv) > 3 else None
    out = patch(src, sounds)
    open(sys.argv[2], "wb").write(out)
    n = len(list(Path(sounds).glob("0x*.ogg"))) if sounds else 0
    print(f"Da viet hoa {len(PATCHES)} chuoi + {n} cau nhac -> {sys.argv[2]} ({len(out)} byte)")
