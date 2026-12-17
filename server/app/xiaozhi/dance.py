"""Che do nhay cho robo co banh xe (vuitv-robot): hieu cau noi -> lenh MCP co san trong firmware.

parse(text) tra ve (ten_tool, tham_so, cau_tra_loi) hoac None neu khong phai lenh nhay.
Chi nhan cau NGAN, ro rang: robo chay that, nghe nham co the roi khoi ban.
"""
import random
import re

DANCE, MUSIC, STOP = "self.robot.dance", "self.robot.set_music_dance", "self.robot.stop"
MOVE, EMOTION = "self.robot.move", "self.robot.set_emotion"
ROUTINE = "routine"   # dieu tu ghep tu nhieu lenh move (server chay lan luot, robo tu dung sau 900ms/lenh)


def _wiggle(n: int, gap: float, speed: int = 85) -> list:
    """Xoay trai/phai tai cho that nhanh -> lac mong. Lenh sau de lenh truoc."""
    out = []
    for _ in range(n):
        out += [(MOVE, {"direction": "left", "speed": speed, "duration_ms": 900}, gap),
                (MOVE, {"direction": "right", "speed": speed, "duration_ms": 900}, gap)]
    return out


# Moi buoc: (tool, tham so, so giay cho truoc buoc ke). Di tien/lui luon can bang de khong roi khoi ban.
TWERK_LINES = ["Xem lắc mông nè!", "Lắc đây, nhìn nha!", "Lắc nè, lắc nè, đẹp chưa?"]
ROUTINES = {
    "twerk": [(EMOTION, {"emotion": "silly"}, 0.1), *_wiggle(5, 0.22),
              (EMOTION, {"emotion": "giggle"}, 0.1), *_wiggle(6, 0.16, 95),
              (STOP, {}, 0.1), (EMOTION, {"emotion": "winking"}, 0)],
    "party": [(EMOTION, {"emotion": "music"}, 0.1), *_wiggle(3, 0.25),
              (MOVE, {"direction": "forward", "speed": 60, "duration_ms": 900}, 0.45),
              (MOVE, {"direction": "backward", "speed": 60, "duration_ms": 900}, 0.45),
              (MOVE, {"direction": "left", "speed": 90, "duration_ms": 1500}, 1.5),
              (EMOTION, {"emotion": "glee"}, 0.1), *_wiggle(4, 0.18, 95),
              (MOVE, {"direction": "backward", "speed": 60, "duration_ms": 900}, 0.45),
              (MOVE, {"direction": "forward", "speed": 60, "duration_ms": 900}, 0.45),
              (MOVE, {"direction": "right", "speed": 90, "duration_ms": 1500}, 1.5),
              *_wiggle(3, 0.2), (STOP, {}, 0.1), (EMOTION, {"emotion": "crown"}, 0)],
}
TWERK = re.compile(r"\b(lắc|ngoáy|nguấy|uốn|vẫy|đánh) (cái )?(mông|đít|hông|bụng|đuôi)\b|\buốn éo\b|\btwerk|\bquẩy\b.{0,6}\bmông\b", re.I)
PARTY = re.compile(r"\bquẩy\b|\bnhảy (liên khúc|tưng bừng|hết mình|sung|bốc|thật sung)\b|\bbiểu diễn\b|\bnhảy (một )?bài (dài|thật dài)\b", re.I)
STYLES = [("spin", r"xoay|quay|vòng tròn", "xoay tròn"),
          ("zigzag", r"zi[cg]\s*[- ]?\s*za[cg]|zíc\s*[- ]?\s*zắc|dích dắc|ngoằn ngoèo", "zíc zắc"),
          ("wiggle", r"lắc|đung đưa", "lắc lư"),
          ("victory", r"chiến thắng|ăn mừng", "chiến thắng"),
          ("happy", r"", "vui vẻ")]
# May hay nghe "nhảy" thanh "nhạy/nhải..." -> sua khi dung dau cau ra lenh
MISHEARD = re.compile(r"^((?:(?:em|robo|hãy|thử)\s+)*)(?:nhạy|nhải|nhày|nhậy|nhẩy|nhãy)(?=$|\s+(?:đi|nào|xoay|quay|z[ií]c|lắc|theo|cho|ăn mừng|múa|một))")
VERB = r"\b(nhảy|nhẩy|múa|dance|khiêu vũ)\b"
HALT = re.compile(r"\b(dừng|ngừng|thôi|đừng|ngưng|tắt|không)\b.{0,12}" + VERB + r"|" + VERB + r".{0,8}\bnữa\b.{0,4}\b(đừng|thôi)\b|"
                  r"\bđứng (im|yên)\b|\b(dừng|ngừng) (di chuyển|chạy)\b", re.I)
# Hoi ve nhay, hoac "nhay" theo nghia khac -> de LLM tra loi
NOT_CMD = re.compile(r"\b(biết|là gì|tại sao|vì sao|thế nào|bao nhiêu|được không|có thể|ai|ở đâu)\b|"
                     r"nhảy (dây|lầu|việc|cầu|dù|vọt|mũi|lò cò)|múa (lân|rối|rồng)", re.I)


def parse(text: str):
    t = " ".join(re.sub(r"[^\w\s-]", " ", text.lower()).split())
    t = MISHEARD.sub(r"\1nhảy", t)
    if len(t.split()) > 9:
        return None
    if HALT.search(t) and not re.search(r"\bkhông$", t):
        return STOP, {}, "Em dừng lại rồi ạ."
    if not NOT_CMD.search(t) and not re.search(r"\bkhông$", t):
        if (TWERK.search(t) or PARTY.search(t)) and re.search(r"\b(dừng|ngừng|thôi|đừng|ngưng|không)\b", t):
            return STOP, {}, "Dừng rồi nha."
        if TWERK.search(t):
            return ROUTINE, {"name": "twerk"}, random.choice(TWERK_LINES)
        if PARTY.search(t):
            return ROUTINE, {"name": "party"}, "Quẩy lên nào!"
    if not re.search(VERB, t) or NOT_CMD.search(t) or re.search(r"\bkhông$", t):
        return None
    if re.search(r"theo nhạc|theo điệu nhạc", t):
        return MUSIC, {"enabled": True}, "Em bật chế độ lắc theo nhạc rồi ạ."
    if re.search(r"\b(bài|nhạc)\b", t):   # "mo bai X roi nhay" -> LLM lo phan nhac
        return None
    name, _, label = next(s for s in STYLES if re.search(s[1], t))
    return DANCE, {"name": name}, f"Em nhảy điệu {label} đây!"
