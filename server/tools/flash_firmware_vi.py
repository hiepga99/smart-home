"""Nap firmware tieng Viet vao o OTA con trong cua loa, GIU NGUYEN firmware goc o o dang chay.

  .venv/bin/python tools/flash_firmware_vi.py flash      # nap data/firmware/app_vi_v1.8.14.bin
  .venv/bin/python tools/flash_firmware_vi.py flash ../firmware/DOIT_AI/build-mz01/xiaozhi.bin
                                                         # nap firmware tu bien dich
  .venv/bin/python tools/flash_firmware_vi.py rollback   # quay ve firmware goc (tieng Trung)
  .venv/bin/python tools/flash_firmware_vi.py status     # loa dang khoi dong tu o nao

An toan:
  - Chi ghi vao o OTA KHONG dang chay + vung otadata (8 KB) -> firmware goc con nguyen.
  - otadata cu duoc sao luu vao data/backups/otadata-*.bin truoc khi ghi.
  - esptool tu kiem tra lai (MD5) sau khi ghi.
"""
import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.xiaozhi import usb_provision as up  # noqa: E402

FW = up.DATA / "firmware"
BASE = FW / "app_goc_v1.8.14.bin"
VI = FW / "app_vi_v1.8.14.bin"
OTADATA = 0xD000
SLOTS = {0: 0x100000, 1: 0x480000}    # ota_0, ota_1 (bang phan vung cua MZ01-C3)
SLOT_SIZE = 0x380000
VALID = 2                              # ESP_OTA_IMG_VALID


def entries(od: bytes):
    """2 muc otadata -> [(seq, state)] (seq=None neu muc trong/hong)."""
    out = []
    for i in (0, 0x1000):
        seq, state, crc = struct.unpack_from("<I", od, i)[0], *struct.unpack_from("<II", od, i + 24)
        ok = seq != 0xFFFFFFFF and crc == zlib.crc32(struct.pack("<I", seq), 0xFFFFFFFF)
        out.append((seq if ok else None, state))
    return out


def running_slot(od: bytes) -> tuple[int, int]:
    """(o dang khoi dong, seq lon nhat)."""
    seqs = [s for s, _ in entries(od) if s is not None]
    if not seqs:
        return 0, 0
    top = max(seqs)
    return (top - 1) % 2, top


def make_entry(seq: int) -> bytes:
    e = struct.pack("<I", seq) + b"\xff" * 20 + struct.pack("<I", VALID)
    return e + struct.pack("<I", zlib.crc32(struct.pack("<I", seq), 0xFFFFFFFF))


def otadata_for(od: bytes, target_slot: int) -> bytes:
    """Ghi muc moi (seq tang dan) vao sector KHONG chua seq lon nhat -> bootloader chon target_slot."""
    _, top = running_slot(od)
    seq = top + 1
    while (seq - 1) % 2 != target_slot:
        seq += 1
    ents = entries(od)
    sector = 0 if (ents[0][0] or 0) <= (ents[1][0] or 0) else 1
    new = bytearray(od)
    new[sector * 0x1000:(sector + 1) * 0x1000] = make_entry(seq) + b"\xff" * (0x1000 - 32)
    return bytes(new)


def write(port: str, offset: int, data: bytes, name: str):
    path = FW / f"_{name}.bin"
    path.write_bytes(data)
    print(f"  ghi {name} @ {offset:#x} ({len(data)} byte)...")
    up._esptool(port, "--after", "no-reset", "write-flash", hex(offset), str(path), timeout=600)


def main(cmd: str, image: Path = VI):
    port = up.find_port()
    if not port:
        sys.exit("Khong thay loa qua USB.")
    od = up._read(port, OTADATA, 0x2000)
    slot, _ = running_slot(od)
    print(f"Loa ({port}) dang khoi dong tu ota_{slot}")
    if cmd == "status":
        return

    up.BACKUPS.mkdir(parents=True, exist_ok=True)
    bk = up.BACKUPS / f"otadata-{time.strftime('%Y%m%d-%H%M%S')}.bin"
    bk.write_bytes(od)
    print(f"  da sao luu otadata -> {bk.name}")

    if cmd == "rollback":
        # o con lai chua firmware goc (luc nap luon giu nguyen o do)
        if slot == 0 and up._read(port, SLOTS[0], 4096) == BASE.read_bytes()[:4096]:
            print("  loa da chay firmware goc o ota_0, khong can doi")
            return
        write(port, OTADATA, otadata_for(od, 1 - slot), "otadata")
    elif cmd == "flash":
        base, img = BASE.read_bytes(), image.read_bytes()
        assert img[0] == 0xE9 and len(img) <= SLOT_SIZE, f"{image} khong phai app ESP32 vua o OTA"
        # Tim o dang chua firmware GOC (so 4 KB cuoi firmware goc, co SHA256) -> ghi vao o CON LAI
        tail = len(base) - 4096
        orig = [k for k, addr in SLOTS.items() if up._read(port, addr + tail, 4096) == base[tail:]]
        if not orig:
            sys.exit("Khong o nao chua firmware goc v1.8.14 -> dung lai, khong ghi gi.")
        target = 1 - orig[0]
        print(f"  firmware goc nam o ota_{orig[0]} (giu nguyen), ghi {image.name} vao ota_{target}")
        write(port, SLOTS[target], img, f"ota_{target}")
        write(port, OTADATA, otadata_for(od, target), "otadata")
    else:
        sys.exit(__doc__)

    od2 = up._read(port, OTADATA, 0x2000)
    print(f"Xong. Lan khoi dong toi loa se chay ota_{running_slot(od2)[0]}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "", Path(sys.argv[2]) if len(sys.argv) > 2 else VI)
