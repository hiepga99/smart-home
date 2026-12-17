"""Tao cau nhac tieng Viet (VieNeu-TTS) thay cho file am thanh tieng Trung trong firmware loa.

Moi file Ogg/Opus moi phai <= kich thuoc file goc (offset co dinh trong firmware), cung dinh dang
goc: Opus mono 16 kHz, khung 60 ms (SILK WB). Neu qua lon thi giam bitrate, roi noi nhanh hon.

Chay:  .venv/bin/python tools/make_prompts_vi.py <app_goc.bin> <thu_muc_ra>
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.xiaozhi import speech  # noqa: E402

VOICE = "Ngọc Huyền"

# offset file Ogg trong firmware : cau tieng Viet (cau goc tieng Trung de doi chieu)
PROMPTS = {
    0x26624: "Không.",            # 0
    0x26bc6: "Một.",              # 1
    0x27197: "Hai.",              # 2
    0x2767d: "Ba.",               # 3
    0x27c60: "Bốn.",              # 4
    0x282c6: "Năm.",              # 5
    0x288b2: "Sáu.",              # 6
    0x28e8e: "Bảy.",              # 7
    0x29506: "Tám.",              # 8
    0x29acb: "Chín.",             # 9
    0x2a05c: "Hãy vào trang quản lý để thêm thiết bị, rồi nhập mã xác nhận.",  # 请登录到控制面板添加设备…
    0x2c132: "Hãy lắp thẻ sim.",                       # 请插入SIM卡
    0x2cf08: "Không vào được mạng, hãy kiểm tra thẻ sim.",  # 无法接入网络…
    0x2e967: "Dạ, mình đây.",                              # 我在 (dap lai khi goi)
    0x2ee57: "Chế độ nâng cấp, mã máy là",             # 升级模式 设备码
    0x2fbc2: "Đang nâng cấp hệ thống.",                # 正在升级系统
    0x306e5: "Vào chế độ cài oai phai.",               # 进入配网模式
    0x3133c: "Đã có mạng.",                            # 已联网
    0x31879: "Hãy kết nối mạng.",                      # 请联网
    0x31e21: "Tắt máy.",                               # 关机
    0x3231f: "Đã bật máy.",                            # 已开机
    0x328d9: "Cho phép ngắt lời bất cứ lúc nào.",                        # 切换到实时打断
    0x334d0: "Gọi tên để ngắt lời.",                  # 切换到唤醒词打断
}


def ogg_size_at(fw: bytes, off: int) -> int:
    """Kich thuoc file Ogg goc bat dau tai off (doc tung page)."""
    i, first = off, True
    while fw[i:i + 4] == b"OggS" and (first or not fw[i + 5] & 2):
        nseg = fw[i + 26]
        i += 27 + nseg + sum(fw[i + 27:i + 27 + nseg])
        first = False
    return i - off


def trim(pcm: np.ndarray, sr=16000) -> np.ndarray:
    """Cat im lang dau/cuoi, chua lai 40 ms."""
    loud = np.where(np.abs(pcm) > 0.02)[0]
    if not len(loud):
        return pcm
    pad = int(0.04 * sr)
    return pcm[max(0, loud[0] - pad):loud[-1] + pad]


def encode(wav: Path, out: Path, kbps: int, tempo: float):
    af = f"atempo={tempo}" if tempo != 1 else "anull"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-af", af,
                    "-ar", "16000", "-ac", "1", "-c:a", "libopus", "-b:a", f"{kbps}k",
                    "-application", "voip", "-frame_duration", "60", "-vbr", "on",
                    "-map_metadata", "-1", "-fflags", "+bitexact", str(out)], check=True)


def main(fw_path: str, out_dir: str):
    fw = open(fw_path, "rb").read()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    for off, text in PROMPTS.items():
        cap = ogg_size_at(fw, off)
        pcm = np.frombuffer(speech._vieneu_pcm(text, VOICE), dtype=np.int16).astype(np.float32) / 32768
        wav = tmp / f"{off:x}.wav"
        sf.write(wav, trim(pcm), 16000)
        dst = out / f"{off:#x}.ogg"
        for tempo in (1.0, 1.1, 1.2):
            for kbps in (16, 14, 12, 10, 8):
                encode(wav, dst, kbps, tempo)
                if dst.stat().st_size <= cap:
                    break
            if dst.stat().st_size <= cap:
                break
        size = dst.stat().st_size
        assert size <= cap, f"{text}: {size} > {cap} byte"
        print(f"{off:#x} {size:5d}/{cap:5d} B  {kbps}kbps x{tempo}  {text}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
