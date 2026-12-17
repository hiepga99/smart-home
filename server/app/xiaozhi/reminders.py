"""Hen gio / bao thuc / nhac viec cho loa.

Server khong tu danh thuc loa duoc khi loa da ngat ket noi, nen:
  - Con loi nhac trong KEEP_OPEN_S giay toi -> giu ket noi (khong tu dong ve trang thai cho)
  - Den gio ma loa dang ket noi -> ngat cau dang noi, keu "bip" va doc loi nhac
  - Den gio ma robo trợ lý da ngat -> doc lai ngay khi robo trợ lý ket noi lan sau ("Lúc 7 giờ có lời nhắc ...")
Luu trong bo nho: khoi dong lai server la mat cac loi nhac chua den gio.
"""
import asyncio
import itertools
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

log = logging.getLogger("reminders")
KEEP_OPEN_S = 15 * 60
MAX_PER_DEVICE = 20
_ids = itertools.count(1)


@dataclass
class Reminder:
    id: int
    device_id: str
    due: datetime
    text: str
    task: asyncio.Task | None = field(default=None, repr=False)


_pending: dict[str, list[Reminder]] = {}
_missed: dict[str, list[Reminder]] = {}
_sessions: dict[str, object] = {}       # device_id -> Session dang ket noi


def attach(device_id: str, session):
    _sessions[device_id] = session


def detach(device_id: str, session):
    if _sessions.get(device_id) is session:
        del _sessions[device_id]


def pending(device_id: str) -> list[Reminder]:
    return sorted(_pending.get(device_id, []), key=lambda r: r.due)


def due_within(device_id: str, seconds: float) -> bool:
    limit = datetime.now() + timedelta(seconds=seconds)
    return any(r.due <= limit for r in _pending.get(device_id, []))


def take_missed(device_id: str) -> list[Reminder]:
    return _missed.pop(device_id, [])


def say_time(t: datetime) -> str:
    now = datetime.now()
    day = "" if t.date() == now.date() else (" ngày mai" if t.date() == (now + timedelta(days=1)).date()
                                            else f" ngày {t.day} tháng {t.month}")
    return f"{t.hour} giờ" + (f" {t.minute} phút" if t.minute else "") + day


def add(device_id: str, due: datetime, text: str) -> Reminder:
    lst = _pending.setdefault(device_id, [])
    if len(lst) >= MAX_PER_DEVICE:
        raise ValueError(f"đã có {MAX_PER_DEVICE} lời nhắc, hãy xoá bớt")
    r = Reminder(next(_ids), device_id, due, text)
    r.task = asyncio.create_task(_wait_and_fire(r))
    lst.append(r)
    log.info("[%s] Hen %s: %s", device_id, due.strftime("%d/%m %H:%M:%S"), text)
    return r


def cancel(device_id: str, which: str = "all") -> int:
    lst = pending(device_id)
    if which not in ("", "all"):
        if which.isdigit() and 1 <= int(which) <= len(lst):
            lst = [lst[int(which) - 1]]
        else:   # theo noi dung
            lst = [r for r in lst if which.lower() in r.text.lower()]
    for r in lst:
        r.task.cancel()
        _pending[device_id].remove(r)
    return len(lst)


async def _wait_and_fire(r: Reminder):
    await asyncio.sleep(max(0.0, (r.due - datetime.now()).total_seconds()))
    _pending[r.device_id].remove(r)
    session = _sessions.get(r.device_id)
    log.info("[%s] Den gio: %s (loa %s)", r.device_id, r.text, "dang ket noi" if session else "da ngat")
    if session is not None:
        session.announce(f"Đến giờ rồi! {r.text}")
    else:
        _missed.setdefault(r.device_id, []).append(r)


# ---------------- tool cho LLM
def parse_due(minutes=None, seconds=None, at_time: str = "", day: str = "") -> datetime:
    now = datetime.now()
    if at_time:
        m = re.match(r"(\d{1,2})(?:[:hg ]+(\d{1,2}))?", at_time.strip().lower())
        if not m:
            raise ValueError(f"không hiểu giờ '{at_time}'")
        due = now.replace(hour=int(m[1]) % 24, minute=int(m[2] or 0), second=0, microsecond=0)
        if day in ("mai", "ngày mai", "tomorrow"):
            due += timedelta(days=1)
        elif due <= now:
            due += timedelta(days=1)          # "7 giờ" da qua -> 7 giờ sang mai
        return due
    total = float(minutes or 0) * 60 + float(seconds or 0)
    if total <= 0:
        raise ValueError("cần số phút/giây hoặc giờ cụ thể")
    return now + timedelta(seconds=total)


TOOLS = [
    {"type": "function", "function": {
        "name": "set_reminder",
        "description": "Hẹn giờ, đặt báo thức hoặc nhắc việc: sau một số phút/giây, hoặc vào giờ cụ thể. "
                       "Đến giờ robo trợ lý kêu và đọc lời nhắc.",
        "parameters": {"type": "object", "properties": {
            "minutes": {"type": "number", "description": "Sau bao nhiêu phút (vd 5, 0.5, 90)"},
            "seconds": {"type": "number", "description": "Sau bao nhiêu giây"},
            "at_time": {"type": "string", "description": "Giờ cụ thể dạng HH:MM 24 giờ, vd '06:30', '21:00'"},
            "day": {"type": "string", "description": "'mai' nếu là ngày mai, để trống là hôm nay"},
            "message": {"type": "string", "description": "Nội dung nhắc, vd 'tắt bếp', 'uống thuốc'. Báo thức thì 'Dậy thôi'"}},
            "required": ["message"]}}},
    {"type": "function", "function": {
        "name": "list_reminders",
        "description": "Xem các lời nhắc / hẹn giờ / báo thức đang chờ.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "cancel_reminder",
        "description": "Huỷ lời nhắc / hẹn giờ / báo thức.",
        "parameters": {"type": "object", "properties": {
            "which": {"type": "string", "description": "'all' để huỷ hết, số thứ tự (1, 2...) hoặc một từ trong nội dung"}}}}},
]


async def run(name: str, args: dict, device_id: str) -> str | None:
    if name == "set_reminder":
        try:
            due = parse_due(args.get("minutes"), args.get("seconds"), args.get("at_time") or "", args.get("day") or "")
            r = add(device_id, due, str(args.get("message") or "Hết giờ"))
        except ValueError as e:
            return f"Chưa đặt được: {e}."
        left = (r.due - datetime.now()).total_seconds()
        rel = (f"sau {round(left)} giây" if left < 90 else f"sau {round(left / 60)} phút" if left < 5400
               else f"lúc {say_time(r.due)}")
        note = "" if left <= KEEP_OPEN_S else (" Lưu ý: nếu lúc đó robo trợ lý đang nghỉ thì robo trợ lý sẽ nhắc khi được gọi lần sau.")
        return f"Đã đặt nhắc '{r.text}' {rel} (lúc {say_time(r.due)}).{note}"
    if name == "list_reminders":
        lst = pending(device_id)
        if not lst:
            return "Không có lời nhắc nào."
        return f"Có {len(lst)} lời nhắc: " + "; ".join(f"{i}. {r.text} lúc {say_time(r.due)}" for i, r in enumerate(lst, 1))
    if name == "cancel_reminder":
        n = cancel(device_id, str(args.get("which") or "all"))
        return f"Đã huỷ {n} lời nhắc." if n else "Không có lời nhắc nào khớp để huỷ."
    return None
