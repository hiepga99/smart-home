"""Tao am bao tieng Viet (.p3) cho firmware tu bien dich (firmware/DOIT_AI/main/assets/vi-VN).

.p3 = chuoi goi [type 1B][0 1B][do dai 2B big-endian][Opus 16 kHz mono 60 ms].
Giong VieNeu (cung giong tro ly), chay offline tren Mac.

    .venv/bin/python tools/make_firmware_sounds_vi.py [ten_giong]
"""
import struct
import sys
from pathlib import Path

import numpy as np
import opuslib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.xiaozhi.speech import _vieneu_pcm  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "firmware/DOIT_AI/main/assets/vi-VN"
FRAME = 960   # 60 ms o 16 kHz

SOUNDS = {
    "0": "Không.", "1": "Một.", "2": "Hai.", "3": "Ba.", "4": "Bốn.",
    "5": "Năm.", "6": "Sáu.", "7": "Bảy.", "8": "Tám.", "9": "Chín.",
    "welcome": "Xin chào bạn!",
    "activation": "Hãy vào trang quản lý để thêm thiết bị, rồi nhập mã xác nhận.",
    "err_pin": "Hãy lắp thẻ sim.",
    "err_reg": "Không vào được mạng, hãy kiểm tra thẻ sim.",
    "start_ota": "Chế độ nâng cấp, mã máy là",
    "upgrade": "Đang cập nhật hệ thống.",
    "wificonfig": "Vào chế độ cài đặt oai phai. Hãy dùng điện thoại kết nối vào loa.",
}


def to_p3(pcm: np.ndarray) -> bytes:
    pcm = pcm.astype(np.float32)
    peak = float(np.max(np.abs(pcm))) or 1.0
    pcm = pcm / peak * 0.89                                   # dinh ~ -1 dBFS
    lead = np.zeros(int(16000 * 0.08), np.float32)            # dem dau cho bo giai ma
    pcm = np.concatenate([lead, pcm, np.zeros(FRAME, np.float32)])
    pcm = np.pad(pcm, (0, (-len(pcm)) % FRAME))
    s16 = (np.clip(pcm, -1, 1) * 32767).astype(np.int16)
    enc = opuslib.Encoder(16000, 1, opuslib.APPLICATION_AUDIO)
    out = bytearray()
    for i in range(0, len(s16), FRAME):
        pkt = enc.encode(s16[i:i + FRAME].tobytes(), FRAME)
        out += struct.pack(">BBH", 0, 0, len(pkt)) + pkt
    return bytes(out)


def main():
    voice = sys.argv[1] if len(sys.argv) > 1 else "Ngọc Huyền"
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in SOUNDS.items():
        pcm = np.frombuffer(_vieneu_pcm(text, voice), np.int16).astype(np.float32) / 32768
        data = to_p3(pcm)
        (OUT / f"{name}.p3").write_bytes(data)
        print(f"{name:11s} {len(pcm) / 16000:4.1f}s {len(data):6d} B  {text}")


if __name__ == "__main__":
    main()
