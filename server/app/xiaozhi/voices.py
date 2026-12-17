"""Doi giong doc (VieNeu: 25 giong Bac/Trung/Nam, nam/nu, tu nhien/ke chuyen/tin tuc) va toc do doc.

LLM goi tool set_voice -> luu vao settings.json (giu sau khi khoi dong lai).
Trong mot cau tra loi, LLM con co the chen "[[Tên giọng]]" dau cau de rieng cau do doc bang giong khac
(nhan vat mien Nam/Trung trong truyen) - xem speech.synthesize.
"""
import random

from . import speech
from .music import _norm

REGIONS = {"bac": "Bắc", "trung": "Trung", "nam": "Nam", "hue": "Trung", "sai gon": "Nam", "ha noi": "Bắc"}
STYLES = {"tu nhien": "tu_nhien", "ke chuyen": "doc_truyen", "doc truyen": "doc_truyen", "tin tuc": "tin_tuc"}


def catalog() -> str:
    """Danh sach giong gon theo vung, cho LLM biet ten giong."""
    out = []
    for region in ("Bắc", "Trung", "Nam"):
        names = [f"{n} ({'nữ' if i['gender'] == 'female' else 'nam'}, {speech.STYLE_VI.get(i['style'], '')})"
                 for n, i in speech.VIENEU_PRESETS.items() if i["region"] == region]
        out.append(f"Miền {region}: " + ", ".join(names))
    return "; ".join(out)


def pick(region="", gender="", style="", name="", current="") -> str | None:
    if name:
        return speech.find_voice(name)
    r = REGIONS.get(_norm(region).removeprefix("mien ").strip(), "") if region else ""
    g = {"nu": "female", "con gai": "female", "nam": "male", "con trai": "male"}.get(_norm(gender), "") if gender else ""
    st = STYLES.get(_norm(style), "") if style else ""
    cands = [n for n, i in speech.VIENEU_PRESETS.items()
             if (not r or i["region"] == r) and (not g or i["gender"] == g) and (not st or i["style"] == st)]
    if not st:   # khong noi phong cach -> uu tien giong tu nhien
        cands = [n for n in cands if speech.VIENEU_PRESETS[n]["style"] == "tu_nhien"] or cands
    others = [n for n in cands if f"vieneu:{n}" != current] or cands   # "doi giong khac" -> khong lay lai giong cu
    return random.choice(others) if others else None


TOOL = {"type": "function", "function": {
    "name": "set_voice",
    "description": "Đổi giọng đọc của robo trợ lý (giọng miền Bắc/Trung/Nam, nam/nữ, giọng kể chuyện/tin tức, hoặc tên giọng) "
                   "và/hoặc tốc độ đọc (nói nhanh hơn, chậm hơn). Giữ cho các câu sau. Danh sách giọng: " + catalog(),
    "parameters": {"type": "object", "properties": {
        "region": {"type": "string", "enum": ["Bắc", "Trung", "Nam"], "description": "Giọng miền nào"},
        "gender": {"type": "string", "enum": ["nam", "nữ"]},
        "style": {"type": "string", "enum": ["tự nhiên", "kể chuyện", "tin tức"]},
        "name": {"type": "string", "description": "Tên giọng cụ thể trong danh sách, vd 'Thái Sơn'"},
        "speed": {"type": "number", "description": "Tốc độ đọc tuyệt đối 0.6-1.6 (1 = bình thường)"},
        "speed_change": {"type": "string", "enum": ["nhanh hơn", "chậm hơn", "bình thường"],
                         "description": "Người dùng nhắc tới tốc độ (nhanh/chậm/tốc độ bình thường) thì PHẢI điền"}}}}}


def run(args: dict, settings) -> str:
    changes, msg = {}, []
    if any(args.get(k) for k in ("region", "gender", "style", "name")):
        v = pick(args.get("region") or "", args.get("gender") or "", args.get("style") or "",
                 args.get("name") or "", settings.tts_voice)
        if not v:
            return "Không có giọng nào khớp yêu cầu. Các giọng hiện có: " + catalog()
        changes["tts_voice"] = f"vieneu:{v}"
        msg.append(f"giọng {v} ({speech.VIENEU_PRESETS[v]['description']})")
    try:
        speed = float(settings.tts_speed)
    except ValueError:
        speed = 1.0
    if args.get("speed"):
        speed = float(args["speed"])
    elif args.get("speed_change") == "nhanh hơn":
        speed += 0.15
    elif args.get("speed_change") == "chậm hơn":
        speed -= 0.15
    elif args.get("speed_change") == "bình thường":
        speed = 1.0
    if args.get("speed") or args.get("speed_change"):
        speed = round(max(0.6, min(1.6, speed)), 2)
        changes["tts_speed"] = str(speed)
        msg.append(f"tốc độ {speed} lần" + (" (giới hạn)" if speed in (0.6, 1.6) else ""))
    if not changes:
        cur = settings.tts_voice.removeprefix("vieneu:")
        return f"Đang dùng giọng {cur}, tốc độ {settings.tts_speed}. Các giọng: " + catalog()
    settings.update(changes)
    if changes.get("tts_voice"):
        speech.vieneu_load_async()
    return ("Đã đổi " + ", ".join(msg) + ". Câu trả lời này sẽ đọc bằng giọng mới: nói một câu ngắn giới thiệu "
            "giọng mới cho người dùng nghe thử (đúng chất vùng miền nếu có).")
