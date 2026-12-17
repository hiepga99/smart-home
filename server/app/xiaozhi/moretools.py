"""Them tool cho tro ly (mien phi, khong can API key):
  - calculate      : may tinh (LLM hay tinh sai so lon)
  - wikipedia      : tra cuu kien thuc tu Wikipedia tieng Viet
  - world_time     : gio hien tai o thanh pho/nuoc khac
  - countdown      : con bao nhieu ngay nua den Tet, Trung thu, Giang sinh, mot ngay bat ky
  - lottery        : ket qua xo so mien Bac (xskt.com.vn RSS)
  - sun_times      : gio mat troi moc / lan (Open-Meteo)
  - random_pick    : tung dong xu, do xuc xac, chon so / chon giup ngau nhien
Moi ham tra ve cau tieng Viet ngan, de doc thanh tieng.
"""
import ast
import logging
import math
import operator
import random
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .infotools import _fn, _get, solar_to_lunar

log = logging.getLogger("moretools")
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


# ---------------- May tinh
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"sqrt": math.sqrt, "can": math.sqrt, "abs": abs, "round": round, "log": math.log10, "ln": math.log,
          "sin": lambda x: math.sin(math.radians(x)), "cos": lambda x: math.cos(math.radians(x)),
          "tan": lambda x: math.tan(math.radians(x)), "pi": math.pi}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(b) > 1000:
            raise ValueError("số mũ quá lớn")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    if isinstance(node, ast.Name) and node.id == "pi":
        return math.pi
    raise ValueError("biểu thức không hợp lệ")


def _fmt(x: float) -> str:
    if isinstance(x, float) and x.is_integer() and abs(x) < 1e15:
        x = int(x)
    if isinstance(x, int):
        return f"{x:,}".replace(",", ".")
    s = f"{x:,.4f}".rstrip("0").rstrip(".")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")   # kieu Viet: 1.234,5


async def calculate(expression: str) -> str:
    expr = expression.replace("×", "*").replace("x", "*").replace("÷", "/").replace("^", "**").replace(":", "/")
    expr = re.sub(r"(\d),(\d)", r"\1.\2", expr)        # 2,5 -> 2.5
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expr)
    try:
        return f"{expression} = {_fmt(_eval(ast.parse(expr, mode='eval')))}"
    except ZeroDivisionError:
        return "Không chia được cho số không."
    except Exception as e:
        return f"Không tính được biểu thức này ({e})."


# ---------------- Wikipedia
WIKI_UA = {"User-Agent": "SmartHomeCourseProject/1.0 (student project; voice assistant)"}


async def wikipedia(query: str) -> str:
    import httpx
    async with httpx.AsyncClient(timeout=8, headers=WIKI_UA) as c:
        r = await c.get("https://vi.wikipedia.org/w/api.php", params={
            "action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": 1})
        hits = r.json().get("query", {}).get("search", [])
        if not hits:
            return f"Wikipedia không có bài nào về {query}."
        title = hits[0]["title"]
        r = await c.get("https://vi.wikipedia.org/api/rest_v1/page/summary/" + title.replace(" ", "_"))
        text = r.json().get("extract", "")
    text = re.sub(r"\s*\([^)]*\)", "", text)            # bo phan trong ngoac (phien am, nam sinh...)
    sents = re.split(r"(?<=[.!?])\s+", text)
    return f"Theo Wikipedia, bài {title}: " + " ".join(sents[:4])


# ---------------- Gio the gioi
async def world_time(place: str) -> str:
    data = await _get("https://geocoding-api.open-meteo.com/v1/search", ttl=86400,
                      params={"name": place, "count": 1, "language": "vi"})
    res = (data or {}).get("results") or []
    if not res or not res[0].get("timezone"):
        return f"Không tìm thấy nơi nào tên {place}."
    p = res[0]
    now = datetime.now(ZoneInfo(p["timezone"]))
    diff = (now.utcoffset() - datetime.now(VN_TZ).utcoffset()).total_seconds() / 3600
    rel = "cùng giờ Việt Nam" if diff == 0 else (
        f"{'sớm' if diff > 0 else 'muộn'} hơn Việt Nam {_fmt(abs(diff))} tiếng")
    return (f"Bây giờ ở {p['name']}, {p.get('country', '')} là {now.hour} giờ {now.minute} phút, "
            f"ngày {now.day} tháng {now.month}, {rel}.")


# ---------------- Dem ngay
def _lunar_to_solar(lday: int, lmonth: int, after: date) -> date:
    d = after
    for _ in range(400):
        dd, mm, _yy, leap = solar_to_lunar(d)
        if dd == lday and mm == lmonth and not leap:
            return d
        d += timedelta(days=1)
    raise ValueError("không đổi được ngày âm")


HOLIDAYS = {   # ten -> (ngay, thang, am lich?)
    "tết": (1, 1, True), "tết nguyên đán": (1, 1, True), "tết âm lịch": (1, 1, True),
    "rằm tháng giêng": (15, 1, True), "giỗ tổ hùng vương": (10, 3, True), "phật đản": (15, 4, True),
    "tết đoan ngọ": (5, 5, True), "vu lan": (15, 7, True), "trung thu": (15, 8, True),
    "ông công ông táo": (23, 12, True), "tết dương lịch": (1, 1, False), "năm mới": (1, 1, False),
    "valentine": (14, 2, False), "quốc tế phụ nữ": (8, 3, False), "8/3": (8, 3, False),
    "giải phóng miền nam": (30, 4, False), "30/4": (30, 4, False), "quốc tế lao động": (1, 5, False),
    "quốc tế thiếu nhi": (1, 6, False), "quốc khánh": (2, 9, False), "2/9": (2, 9, False),
    "phụ nữ việt nam": (20, 10, False), "20/10": (20, 10, False), "nhà giáo việt nam": (20, 11, False),
    "20/11": (20, 11, False), "giáng sinh": (25, 12, False), "noel": (25, 12, False),
}


async def countdown(event: str) -> str:
    today = datetime.now(VN_TZ).date()
    key = event.lower().strip()
    target, name = None, event
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?", key)
    if m:
        d, mo, y = int(m[1]), int(m[2]), int(m[3] or today.year)
        target = date(y, mo, d)
        if not m[3] and target < today:
            target = date(y + 1, mo, d)
        name = f"ngày {d} tháng {mo}"
    else:
        hit = next((k for k in sorted(HOLIDAYS, key=len, reverse=True) if k in key), None)
        if not hit:
            return f"Mình chưa biết ngày {event}. Bạn nói ngày tháng cụ thể giúp mình nhé."
        d, mo, lunar = HOLIDAYS[hit]
        if lunar:
            target = _lunar_to_solar(d, mo, today)
        else:
            target = date(today.year, mo, d)
            if target < today:
                target = date(today.year + 1, mo, d)
        name = hit
    days = (target - today).days
    when = f"ngày {target.day} tháng {target.month} năm {target.year} dương lịch"
    if days == 0:
        return f"Hôm nay chính là {name}!"
    if days < 0:
        return f"{name} đã qua {-days} ngày rồi ({when})."
    return f"Còn {days} ngày nữa là đến {name}, tức {when}."


# ---------------- Xo so
async def lottery(day: str = "") -> str:
    xml = await _get("https://xskt.com.vn/rss-feed/mien-bac-xsmb.rss", ttl=600)
    items = ET.fromstring(xml).findall(".//item")
    if not items:
        return "Chưa lấy được kết quả xổ số."
    pick = items[0]
    if day:
        m = re.search(r"(\d{1,2})[/-](\d{1,2})", day)
        if m:
            want = f"{int(m[1]):02d}/{int(m[2]):02d}"
            pick = next((it for it in items if want in it.findtext("title", "")), None)
            if pick is None:
                return f"Không có kết quả ngày {day} (chỉ có khoảng một tuần gần nhất)."
    title = pick.findtext("title", "").strip()
    lines = [ln.strip() for ln in pick.findtext("description", "").splitlines() if ln.strip()]
    db = next((ln.split(":", 1)[1].strip() for ln in lines if ln.startswith("ĐB")), "?")
    g1 = next((ln.split(":", 1)[1].strip() for ln in lines if ln.startswith("1:")), "?")
    g7 = next((ln.split(":", 1)[1].strip() for ln in lines if ln.startswith("7:")), "")
    m = re.search(r"NGÀY (\d+)/(\d+)", title)
    ngay = f"ngày {int(m[1])} tháng {int(m[2])}" if m else title.lower()
    say = lambda s: " ".join(s.replace(" - ", ", ").replace("", " ").split())   # doc tung chu so
    out = f"Xổ số miền Bắc {ngay}: giải đặc biệt {say(db)}. Giải nhất {say(g1)}."
    if g7:
        out += f" Giải bảy: {g7.replace(' - ', ', ')}."
    return out + " Toàn bộ kết quả: " + "; ".join(lines)


# ---------------- Mat troi moc / lan
async def sun_times(city: str = "Hà Nội") -> str:
    from .infotools import _locate
    name, lat, lon = await _locate(city)
    data = await _get("https://api.open-meteo.com/v1/forecast", ttl=3600, params={
        "latitude": lat, "longitude": lon, "daily": "sunrise,sunset,daylight_duration",
        "timezone": "auto", "forecast_days": 1})
    d = data["daily"]
    rise, sset = (datetime.fromisoformat(d[k][0]) for k in ("sunrise", "sunset"))
    hours = d["daylight_duration"][0] / 3600
    return (f"Ở {name} hôm nay mặt trời mọc lúc {rise.hour} giờ {rise.minute} phút, lặn lúc "
            f"{sset.hour} giờ {sset.minute} phút, ngày dài khoảng {_fmt(round(hours, 1))} tiếng.")


# ---------------- Ngau nhien
async def random_pick(kind: str = "coin", options: str = "", low: int = 1, high: int = 100) -> str:
    if kind == "coin":
        return "Tung đồng xu: " + random.choice(["mặt sấp", "mặt ngửa"]) + "."
    if kind == "dice":
        return f"Đổ xúc xắc: ra {random.randint(1, 6)} chấm."
    if kind == "number":
        lo, hi = sorted((int(low), int(high)))
        return f"Số ngẫu nhiên từ {lo} đến {hi}: {random.randint(lo, hi)}."
    choices = [c.strip() for c in re.split(r",|;|\bhay\b|\bhoặc\b", options) if c.strip()]
    if len(choices) < 2:
        return "Cần ít nhất hai lựa chọn để chọn giúp."
    return f"Mình chọn ngẫu nhiên: {random.choice(choices)}."


CITY = {"city": {"type": "string", "description": "Tên thành phố, mặc định Hà Nội"}}
MORE_TOOLS = [
    _fn("calculate", "Máy tính: tính chính xác một biểu thức số (cộng trừ nhân chia, %, lũy thừa ^, sqrt). "
        "Dùng cho mọi phép tính nhiều chữ số thay vì tự nhẩm.", {
            "expression": {"type": "string", "description": "Biểu thức bằng ký hiệu toán, vd '1234*56', '15% * 2000000', 'sqrt(2)'"}},
        ["expression"]),
    _fn("search_wikipedia", "Tra cứu kiến thức (người nổi tiếng, địa danh, lịch sử, khoa học...) trên Wikipedia tiếng Việt. "
        "Dùng khi không chắc chắn về sự thật hoặc số liệu.", {
            "query": {"type": "string", "description": "Chủ đề cần tra, vd 'Vịnh Hạ Long'"}}, ["query"]),
    _fn("get_world_time", "Xem giờ hiện tại ở một thành phố hoặc nước khác.", {
        "place": {"type": "string", "description": "Thành phố/nước, vd 'Tokyo', 'New York', 'Paris'"}}, ["place"]),
    _fn("count_days_until", "Tính còn bao nhiêu ngày nữa đến Tết, Trung thu, Giáng sinh, 30/4, 20/11... hoặc một ngày dương lịch.", {
        "event": {"type": "string", "description": "Tên dịp lễ (vd 'tết', 'trung thu', 'giáng sinh') hoặc ngày dạng ngày/tháng[/năm]"}},
        ["event"]),
    _fn("get_lottery", "Xem kết quả xổ số miền Bắc (mặc định kỳ mới nhất).", {
        "day": {"type": "string", "description": "Ngày dạng ngày/tháng, để trống là kỳ mới nhất"}}),
    _fn("get_sun_times", "Xem giờ mặt trời mọc, lặn hôm nay.", CITY),
    _fn("random_pick", "Tung đồng xu, đổ xúc xắc, chọn số ngẫu nhiên, hoặc chọn giúp ngẫu nhiên giữa các lựa chọn.", {
        "kind": {"type": "string", "enum": ["coin", "dice", "number", "choice"]},
        "options": {"type": "string", "description": "Các lựa chọn ngăn cách bằng dấu phẩy (khi kind=choice)"},
        "low": {"type": "integer"}, "high": {"type": "integer"}}, ["kind"]),
]

_HANDLERS = {"calculate": calculate, "search_wikipedia": wikipedia, "get_world_time": world_time,
             "count_days_until": countdown, "get_lottery": lottery, "get_sun_times": sun_times,
             "random_pick": random_pick}


async def run(name: str, args: dict) -> str | None:
    fn = _HANDLERS.get(name)
    if fn is None:
        return None
    try:
        return await fn(**{k: v for k, v in args.items() if v not in (None, "")})
    except TypeError as e:
        return f"Thiếu thông tin cho {name}: {e}"
    except Exception as e:
        log.warning("Tool %s loi: %s", name, e)
        return f"Không lấy được dữ liệu lúc này ({type(e).__name__})."
