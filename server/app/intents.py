"""Hieu cau lenh tieng Viet (go phim hoac giong noi) -> danh sach lenh cho ESP32.

Vi du: "bật đèn", "tắt quạt", "bật đèn và quạt", "bật đèn, tắt quạt",
"tắt hết", "mở cửa", "cửa tự động", "trạng thái nhà".

Day la "duong tat" (khong qua AI) nen phai CHAT: loa trong phong dong nguoi se nghe lot
ca cau noi chuyen xung quanh. Vi vay:
  - Cau CO DAU thi so khop dung chu co dau: "cảm ơn" != "on", "của" != "cửa", "đến" != "đèn".
    Chi cau KHONG DAU (go nhanh tren Telegram: "bat den") moi so khop khong dau.
  - Dong tu va thiet bi phai dung gan nhau (<= 3 tu).
  - Cau dai (> 12 tu) khong di duong tat -> de AI quyet dinh.
"""
import re
import unicodedata
from dataclasses import dataclass, field

MAX_WORDS = 12
NEAR = 3

# (co dau, khong dau)
DEVICES = {"light": ({"đèn"}, {"den", "light"}),
           "fan": ({"quạt"}, {"quat", "fan"}),
           "door": ({"cửa"}, {"cua", "door"})}
ON = ({"bật", "mở"}, {"bat", "mo"})
OFF = ({"tắt", "đóng", "ngắt"}, {"tat", "dong", "ngat"})
ALL_RE = (r"\b(tất cả|toàn bộ|mọi thứ|hết)\b", r"\b(tat ca|toan bo|moi thu|het)\b")
AUTO_RE = (r"\b(tự động)\b", r"\b(tu dong|auto)\b")
TOGGLE_RE = (r"\b(đổi|đảo)\b", r"\b(doi|dao|toggle)\b")
STATUS_RE = re.compile(r"\b(trang thai|status|kiem tra|the nao|ra sao|dang bat|dang tat|tinh hinh)\b")

NAMES = {"light": "đèn", "fan": "quạt", "door": "cửa", "all": "tất cả thiết bị"}


@dataclass
class Intent:
    commands: list[tuple[str, str]] = field(default_factory=list)
    status: bool = False


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _clean(text: str) -> str:
    s = unicodedata.normalize("NFC", text.lower())
    s = re.sub(r"[^\w ]", " ", s)
    s = " ".join(s.split())
    return re.sub(r"\b(turn on)\b", "bật", re.sub(r"\b(turn off)\b", "tắt", s))


def normalize(text: str) -> str:
    """Ban khong dau (dung cho nhan dien cau hoi trang thai)."""
    return strip_accents(_clean(text))


def parse(text: str, max_words: int = MAX_WORDS) -> Intent:
    s = _clean(text)
    k = 1 if strip_accents(s) == s else 0          # 0: co dau, 1: khong dau
    s = re.sub(ALL_RE[k], "ALL", s)
    s = re.sub(AUTO_RE[k], "AUTO", s)
    tokens = s.split()
    intent = Intent()
    if not tokens or len(tokens) > max_words:
        return intent

    devwords = {w: dev for dev, forms in DEVICES.items() for w in forms[k]}
    devwords["ALL"] = "all"

    if "AUTO" in tokens and any(devwords.get(t) == "door" for t in tokens):
        intent.commands.append(("door", "auto"))
        return intent

    def emit(dev: str, act: str):
        st = ("open" if act == "on" else "close") if dev == "door" else act
        if (dev, st) not in intent.commands:
            intent.commands.append((dev, st))

    action, action_at, pending = None, -99, []     # pending: [(thiet bi, vi tri)] truoc dong tu
    for i, tok in enumerate(tokens):
        if tok in ON[k] or tok in OFF[k]:
            action, action_at = ("on" if tok in ON[k] else "off"), i
            for dev, at in pending:
                if i - at <= NEAR:                  # "đèn bật lên"
                    emit(dev, action)
            pending = []
        elif tok in devwords:
            dev = devwords[tok]
            if action and i - action_at <= NEAR + len(intent.commands):   # "bật đèn và quạt"
                emit(dev, action)
                action_at = i
            else:
                pending.append((dev, i))

    if not intent.commands and pending and re.search(TOGGLE_RE[k], s):     # "đèn đổi"
        intent.commands = [(d, "toggle") for d, _ in pending if d != "door"]

    if not intent.commands and STATUS_RE.search(strip_accents(s)):
        intent.status = True
    return intent


def describe(device: str, state: str) -> str:
    verb = {"on": "Bật", "off": "Tắt", "toggle": "Đảo trạng thái", "open": "Mở",
            "close": "Đóng", "auto": "Chuyển sang tự động:"}.get(state, state)
    return f"{verb} {NAMES.get(device, device)}"
