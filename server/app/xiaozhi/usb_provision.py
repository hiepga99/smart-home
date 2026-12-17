"""Cai dat loa XiaoZhi qua USB: doc / ghi WiFi + dia chi server vao NVS, khong can nap lai firmware.

Chi ghi phan vung NVS (cau hinh). Firmware (driver VB6824, LCD...) giu nguyen.
Truoc moi lan ghi deu sao luu NVS cu vao server/data/backups/ de khoi phuc duoc.
"""
import base64
import csv
import hashlib
import io
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import serial
from serial.tools import list_ports

DATA = Path(__file__).resolve().parents[2] / "data"
BACKUPS = DATA / "backups"
_lock = threading.Lock()

# Namespace bo qua khi tao lai NVS: cache driver WiFi/PHY (tu tao lai) va MQTT cua server chinh thuc
DROP_NS = {"nvs.net80211", "phy", "mqtt"}
SECRET_KEYS = re.compile(r"pass|token|psk|pswd", re.I)
INT_TYPES = {0x01: "u8", 0x02: "u16", 0x04: "u32", 0x08: "u64",
             0x11: "i8", 0x12: "i16", 0x14: "i32", 0x18: "i64"}


class ProvisionError(Exception):
    pass


# ----------------------------------------------------------------- serial / esptool
def find_port() -> str | None:
    for p in list_ports.comports():
        if p.vid == 0x303A or "usbmodem" in p.device or "usbserial" in p.device:
            if "Bluetooth" not in p.device:
                return p.device
    return None


def _esptool(port: str, *args: str, timeout=120) -> str:
    r = subprocess.run([sys.executable, "-m", "esptool", "--port", port, *args],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise ProvisionError((r.stdout + r.stderr).strip().splitlines()[-1])
    return r.stdout


def _read(port: str, offset: int, size: int) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        f = f"{d}/dump.bin"
        _esptool(port, "read-flash", hex(offset), hex(size), f)
        return Path(f).read_bytes()


def partitions(port: str) -> dict[str, tuple[int, int]]:
    pt = _read(port, 0x8000, 0xC00)
    out = {}
    for i in range(0, len(pt), 32):
        e = pt[i:i + 32]
        if e[:2] != b"\xaa\x50":
            break
        _, _, off, size = struct.unpack("<BBII", e[2:12])
        out[e[12:28].split(b"\0")[0].decode()] = (off, size)
    return out


# ----------------------------------------------------------------- NVS
def parse_nvs(d: bytes) -> list[dict]:
    """Doc cac muc NVS (ban 2). Tra ve [{ns, key, type, value}] voi value la int/str/bytes."""
    ns_names, items, blobs = {0: ""}, [], {}
    for p in range(0, len(d), 4096):
        page = d[p:p + 4096]
        if struct.unpack("<I", page[:4])[0] in (0xFFFFFFFF, 0):   # trang trong / dang xoa
            continue
        bitmap = page[32:64]
        i = 0
        while i < 126:
            state = (bitmap[i // 4] >> ((i % 4) * 2)) & 3
            e = page[64 + i * 32:64 + i * 32 + 32]
            if state != 2:   # 2 = da ghi (3 = trong, 0 = da xoa)
                i += 1
                continue
            ns, typ, span, chunk = e[0], e[1], max(e[2], 1), e[3]
            key = e[8:24].split(b"\0")[0].decode(errors="replace")
            data = e[24:32]
            body = page[64 + (i + 1) * 32:64 + (i + span) * 32]
            if ns == 0 and typ == 0x01:
                ns_names[data[0]] = key
            elif typ in INT_TYPES:
                n = int(INT_TYPES[typ][1:]) // 8
                items.append({"ns": ns, "key": key, "type": INT_TYPES[typ],
                              "value": int.from_bytes(data[:n], "little", signed=INT_TYPES[typ][0] == "i")})
            elif typ == 0x21:   # string
                size = struct.unpack("<H", data[:2])[0]
                items.append({"ns": ns, "key": key, "type": "string",
                              "value": body[:size].rstrip(b"\0").decode(errors="replace")})
            elif typ == 0x42:   # blob data (co the nhieu khuc)
                size = struct.unpack("<H", data[:2])[0]
                blobs.setdefault((ns, key), {})[chunk] = body[:size]
            elif typ == 0x41:   # blob cu (v1)
                size = struct.unpack("<H", data[:2])[0]
                items.append({"ns": ns, "key": key, "type": "blob", "value": body[:size]})
            i += span
    for (ns, key), chunks in blobs.items():
        items.append({"ns": ns, "key": key, "type": "blob",
                      "value": b"".join(chunks[c] for c in sorted(chunks))})
    for it in items:
        it["ns"] = ns_names.get(it["ns"], str(it["ns"]))
    return items


def build_nvs(items: list[dict], size: int) -> bytes:
    """Tao anh NVS moi tu danh sach muc (dung esp-idf-nvs-partition-gen)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["key", "type", "encoding", "value"])
    by_ns: dict[str, list[dict]] = {}
    for it in items:
        by_ns.setdefault(it["ns"], []).append(it)
    for ns, rows in by_ns.items():
        w.writerow([ns, "namespace", "", ""])
        for it in rows:
            if it["type"] == "string":
                w.writerow([it["key"], "data", "string", it["value"]])
            elif it["type"] == "blob":
                w.writerow([it["key"], "data", "base64", base64.b64encode(it["value"]).decode()])
            else:
                w.writerow([it["key"], "data", it["type"], str(it["value"])])
    with tempfile.TemporaryDirectory() as d:
        Path(f"{d}/in.csv").write_text(buf.getvalue(), encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "esp_idf_nvs_partition_gen", "generate",
                            f"{d}/in.csv", f"{d}/out.bin", hex(size)], capture_output=True, text=True)
        if r.returncode != 0:
            raise ProvisionError("Tao NVS loi: " + (r.stderr or r.stdout)[-300:])
        return Path(f"{d}/out.bin").read_bytes()


def _get(items, ns, key, default=None):
    return next((it["value"] for it in items if it["ns"] == ns and it["key"] == key), default)


def summarize(items: list[dict]) -> dict:
    """Thong tin an toan de hien thi (khong co mat khau)."""
    wifis = []
    for suffix in [""] + [str(i) for i in range(1, 10)]:
        ssid = _get(items, "wifi", "ssid" + suffix)
        if ssid:
            wifis.append(ssid)
    return {
        "wifi": wifis,
        "ota_url": _get(items, "wifi", "ota_url", ""),
        "websocket_url": _get(items, "websocket", "url", ""),
        "uses_official_mqtt": any(it["ns"] == "mqtt" for it in items),
        "volume": _get(items, "audio", "output_volume"),
        "uuid": _get(items, "board", "uuid", ""),
    }


# ----------------------------------------------------------------- boot log
def boot_log(port: str, seconds: float = 25) -> list[str]:
    """Reset loa va doc log khoi dong (bo dong chua mat khau / token)."""
    p = serial.Serial()
    p.port, p.baudrate, p.timeout = port, 115200, 0.2
    p.dtr = p.rts = False
    p.open()
    p.rts = True
    time.sleep(0.1)
    p.rts = False
    buf, end = b"", time.time() + seconds
    while time.time() < end:
        try:
            buf += p.read(4096)
        except serial.SerialException:
            time.sleep(0.3)
            try:
                p.close()
                p.open()
            except Exception:
                pass
    p.close()
    text = re.sub(r"\x1b\[[0-9;]*m", "", buf.decode(errors="replace"))
    return [ln for ln in text.splitlines() if ln.strip() and not SECRET_KEYS.search(ln)]


def analyze_log(lines: list[str]) -> dict:
    joined = "\n".join(lines)
    return {
        "wifi_connected": bool(re.search(r"Connected to|Got IP|got ip|IP:|sta ip", joined)),
        "wifi_scanning": "Wait for next scan" in joined,
        "ota_checked": bool(re.search(r"Current version|Check version|ota", joined, re.I)),
        "firmware": (re.search(r"App version:\s*(\S+)", joined) or [None, ""])[1],
        "board": (re.search(r"SKU=(\S+)", joined) or [None, ""])[1],
    }


# ----------------------------------------------------------------- API chinh
def device_info() -> dict:
    with _lock:
        port = find_port()
        if not port:
            raise ProvisionError("Không thấy robo trợ lý trên cổng USB. Cắm cáp USB-C (cáp có truyền dữ liệu) vào Mac.")
        out = _esptool(port, "flash-id", timeout=60)
        chip = (re.search(r"Detected chip type\.*\s*(.+)|Chip type:\s*(.+)", out) or [None, None])
        mac = (re.search(r"MAC:\s*([0-9a-f:]{17})", out) or [None, ""])[1]
        parts = partitions(port)
        if "nvs" not in parts:
            raise ProvisionError("Không tìm thấy phân vùng NVS trên robo trợ lý.")
        items = parse_nvs(_read(port, *parts["nvs"]))
        head = _read(port, parts.get("ota_0", (0x10000, 0))[0], 0x100)
        version = head[0x30:0x50].split(b"\0")[0].decode(errors="ignore")
        project = head[0x50:0x70].split(b"\0")[0].decode(errors="ignore")
        return {"port": port, "chip": (chip[1] or chip[2] or "").strip(), "mac": mac,
                "firmware": f"{project} {version}".strip(), **summarize(items)}


def provision(ssid: str, password: str, ota_url: str, ws_url: str, ws_token: str,
              drop_official: bool = True, only_this_wifi: bool = True, log_seconds: float = 30) -> dict:
    if not ssid or len(ssid) > 32 or len(password) > 64:
        raise ProvisionError("Tên WiFi 1-32 ký tự, mật khẩu tối đa 64 ký tự.")
    with _lock:
        port = find_port()
        if not port:
            raise ProvisionError("Không thấy robo trợ lý trên cổng USB.")
        off, size = partitions(port)["nvs"]
        old = _read(port, off, size)
        items = parse_nvs(old)
        mac = _get(items, "board", "uuid", "") or "loa"

        BACKUPS.mkdir(parents=True, exist_ok=True)
        backup = BACKUPS / f"nvs-{time.strftime('%Y%m%d-%H%M%S')}-{mac[:8]}.bin"
        backup.write_bytes(old)

        # De trong mat khau ma WiFi nay da luu -> giu mat khau cu
        if not password:
            for suffix in [""] + [str(i) for i in range(1, 10)]:
                if _get(items, "wifi", "ssid" + suffix) == ssid:
                    password = _get(items, "wifi", "password" + suffix, "") or ""
                    break
        # WiFi: mang moi thanh mang chinh, cac mang cu lui xuong (toi da 5)
        old_wifi = []
        for suffix in [""] + [str(i) for i in range(1, 10)]:
            s = _get(items, "wifi", "ssid" + suffix)
            if s and s != ssid:
                old_wifi.append((s, _get(items, "wifi", "password" + suffix, "")))
        wifi_list = [(ssid, password)] + ([] if only_this_wifi else old_wifi[:4])

        drop = set(DROP_NS) if drop_official else DROP_NS - {"mqtt"}
        keep = [it for it in items if it["ns"] not in drop and not (
            it["ns"] == "wifi" and re.fullmatch(r"(ssid|password)\d*|ota_url", it["key"])) and not (
            it["ns"] == "websocket" and it["key"] in ("url", "token"))]
        for i, (s, pw) in enumerate(wifi_list):
            suf = "" if i == 0 else str(i)
            keep += [{"ns": "wifi", "key": "ssid" + suf, "type": "string", "value": s},
                     {"ns": "wifi", "key": "password" + suf, "type": "string", "value": pw or ""}]
        keep += [{"ns": "wifi", "key": "ota_url", "type": "string", "value": ota_url},
                 {"ns": "websocket", "key": "url", "type": "string", "value": ws_url},
                 {"ns": "websocket", "key": "token", "type": "string", "value": ws_token}]

        new = build_nvs(keep, size)
        check = summarize(parse_nvs(new))
        if check["wifi"][:1] != [ssid] or check["ota_url"] != ota_url:
            raise ProvisionError("Kiểm tra ảnh NVS mới thất bại, chưa ghi gì vào robo trợ lý.")

        with tempfile.TemporaryDirectory() as d:
            Path(f"{d}/nvs.bin").write_bytes(new)
            _esptool(port, "write-flash", hex(off), f"{d}/nvs.bin")
        if hashlib.sha256(_read(port, off, size)).digest() != hashlib.sha256(new).digest():
            raise ProvisionError(f"Đọc lại không khớp! Khôi phục bằng bản sao lưu {backup.name}.")

        lines = boot_log(port, log_seconds)
        return {"backup": backup.name, "written": check, "log": lines[-80:], "status": analyze_log(lines)}


def restore(name: str) -> dict:
    path = BACKUPS / Path(name).name
    if not path.exists():
        raise ProvisionError("Không có bản sao lưu này.")
    with _lock:
        port = find_port()
        if not port:
            raise ProvisionError("Không thấy robo trợ lý trên cổng USB.")
        off, size = partitions(port)["nvs"]
        data = path.read_bytes()
        if len(data) != size:
            raise ProvisionError("Kích thước bản sao lưu không khớp phân vùng NVS.")
        _esptool(port, "write-flash", hex(off), str(path))
        lines = boot_log(port, 15)
        return {"restored": path.name, "log": lines[-40:]}


def list_backups() -> list[str]:
    return sorted((p.name for p in BACKUPS.glob("nvs-*.bin")), reverse=True) if BACKUPS.exists() else []
