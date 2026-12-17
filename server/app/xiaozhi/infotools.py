"""Cong cu tra cuu cho tro ly (tham khao tinh nang robot VuiTV): thoi tiet, khong khi, tin tuc,
gia vang, ty gia, lich am. Nguon mien phi, khong can API key:
  - Open-Meteo (thoi tiet, chat luong khong khi, tim toa do thanh pho)
  - VnExpress RSS (tin tuc)
  - SJC (gia vang), Vietcombank (ty gia - toi da 1 lan/5 phut nen co cache)
  - Lich am Viet Nam: thuat toan Ho Ngoc Duc, mui gio +7 (tu tinh, khong can mang)
Moi ham tra ve cau tieng Viet ngan, de doc thanh tieng.
"""
import logging
import math
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime

import httpx

log = logging.getLogger("infotools")
UA = {"User-Agent": "Mozilla/5.0 (smart-home course project)"}
_cache: dict[str, tuple[float, object]] = {}


async def _get(url: str, ttl: float = 600, params: dict | None = None):
    key = url + repr(sorted((params or {}).items()))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    async with httpx.AsyncClient(timeout=8, headers=UA, follow_redirects=True) as c:
        r = await c.get(url, params=params)
        r.raise_for_status()
        data = r.json() if "json" in r.headers.get("content-type", "") else r.text
    _cache[key] = (time.time(), data)
    return data


# ---------------- Thoi tiet
WMO = {0: "trời quang", 1: "nắng, ít mây", 2: "có mây", 3: "nhiều mây", 45: "sương mù", 48: "sương mù",
       51: "mưa phùn nhẹ", 53: "mưa phùn", 55: "mưa phùn dày", 61: "mưa nhỏ", 63: "mưa vừa", 65: "mưa to",
       66: "mưa lạnh", 67: "mưa lạnh to", 71: "tuyết nhẹ", 73: "tuyết", 75: "tuyết dày", 80: "mưa rào nhẹ",
       81: "mưa rào", 82: "mưa rào rất to", 95: "dông", 96: "dông kèm mưa đá", 99: "dông mạnh kèm mưa đá"}


async def _locate(city: str) -> tuple[str, float, float]:
    city = (city or "Hà Nội").strip()
    for name in (city, re.sub(r"^(thành phố|tp\.?|tỉnh)\s+", "", city, flags=re.I)):
        d = await _get("https://geocoding-api.open-meteo.com/v1/search", 86400,
                       {"name": name, "count": 5, "language": "vi"})
        res = d.get("results") or []
        vn = [r for r in res if r.get("country_code") == "VN"] or res
        if vn:
            r = vn[0]
            return r["name"], r["latitude"], r["longitude"]
    raise LookupError(city)


async def weather(city: str = "Hà Nội") -> str:
    try:
        name, lat, lon = await _locate(city)
    except LookupError:
        return f"Mình không tìm thấy địa điểm {city}."
    d = await _get("https://api.open-meteo.com/v1/forecast", 600, {
        "latitude": lat, "longitude": lon, "timezone": "Asia/Bangkok", "forecast_days": 2,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"})
    cur, day = d["current"], d["daily"]
    now = (f"{name} bây giờ {WMO.get(cur['weather_code'], 'thời tiết bình thường')}, "
           f"{round(cur['temperature_2m'])} độ, cảm giác như {round(cur['apparent_temperature'])} độ, "
           f"độ ẩm {cur['relative_humidity_2m']} phần trăm.")
    days = []
    for i, label in ((0, "Hôm nay"), (1, "Ngày mai")):
        days.append(f"{label} {WMO.get(day['weather_code'][i], '')}, từ {round(day['temperature_2m_min'][i])} "
                    f"đến {round(day['temperature_2m_max'][i])} độ, khả năng mưa "
                    f"{day['precipitation_probability_max'][i] or 0} phần trăm.")
    return " ".join([now, *days])


async def air_quality(city: str = "Hà Nội") -> str:
    try:
        name, lat, lon = await _locate(city)
    except LookupError:
        return f"Mình không tìm thấy địa điểm {city}."
    d = await _get("https://air-quality-api.open-meteo.com/v1/air-quality", 1800,
                   {"latitude": lat, "longitude": lon, "current": "pm2_5,us_aqi"})
    aqi, pm = d["current"]["us_aqi"], d["current"]["pm2_5"]
    level = ("tốt" if aqi <= 50 else "trung bình" if aqi <= 100 else "kém, nhóm nhạy cảm nên hạn chế ra ngoài"
             if aqi <= 150 else "xấu, nên đeo khẩu trang" if aqi <= 200 else "rất xấu, nên ở trong nhà")
    return f"Chất lượng không khí ở {name}: chỉ số AQI {round(aqi)}, mức {level}. Bụi mịn PM2.5 {round(pm)} microgam trên mét khối."


# ---------------- Tin tuc
NEWS_FEEDS = {"mới nhất": "tin-moi-nhat", "thời sự": "thoi-su", "thế giới": "the-gioi",
              "kinh doanh": "kinh-doanh", "thể thao": "the-thao", "công nghệ": "so-hoa",
              "giải trí": "giai-tri", "giáo dục": "giao-duc", "sức khỏe": "suc-khoe"}


async def news(topic: str = "mới nhất", count: int = 3) -> str:
    slug = NEWS_FEEDS.get((topic or "mới nhất").lower().strip(), "tin-moi-nhat")
    xml = await _get(f"https://vnexpress.net/rss/{slug}.rss", 600)
    items = ET.fromstring(xml).findall("./channel/item")[:max(1, min(int(count or 3), 5))]
    titles = [re.sub(r"\s+", " ", (it.findtext("title") or "")).strip().rstrip(".") for it in items]
    if not titles:
        return "Hiện mình chưa lấy được tin tức."
    return f"Tin {topic} từ VnExpress: " + ". ".join(titles) + "."


# ---------------- Gia vang, ty gia
def _trieu(v: float) -> str:
    """138000000 -> '138 triệu', 138500000 -> '138 triệu 500 nghìn'."""
    tr, ng = int(v // 1_000_000), int(v % 1_000_000 // 1000)
    return f"{tr} triệu" + (f" {ng} nghìn" if ng else "")


async def gold_price() -> str:
    d = await _get("https://sjc.com.vn/GoldPrice/Services/PriceService.ashx", 600)
    rows = d.get("data") or []
    out = []
    for want in ("Vàng SJC 1L", "Vàng nhẫn SJC"):
        r = next((x for x in rows if x.get("TypeName", "").startswith(want)), None)
        if r:
            out.append(f"{r['TypeName'].split(',')[0]} mua vào {_trieu(r['BuyValue'])}, "
                       f"bán ra {_trieu(r['SellValue'])} đồng một lượng")
    if not out:
        return "Hiện mình chưa lấy được giá vàng."
    m = re.match(r"(\d+):(\d+) (\d+)/(\d+)", d.get("latestDate", ""))
    when = f" lúc {int(m[1])} giờ {int(m[2])} phút ngày {int(m[3])} tháng {int(m[4])}" if m else ""
    return f"Giá vàng SJC{when}: " + ". ".join(out) + "."


CURRENCY_NAMES = {"USD": "đô la Mỹ", "EUR": "euro", "JPY": "yên Nhật", "CNY": "nhân dân tệ", "KRW": "won Hàn Quốc",
                  "GBP": "bảng Anh", "AUD": "đô la Úc", "SGD": "đô la Singapore", "THB": "bạt Thái"}


async def exchange_rate(currency: str = "USD") -> str:
    code = (currency or "USD").upper().strip()
    code = {"ĐÔ": "USD", "DOLLAR": "USD", "ĐÔ LA": "USD", "YÊN": "JPY", "TỆ": "CNY", "WON": "KRW"}.get(code, code)
    xml = await _get("https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx", 600)
    root = ET.fromstring(xml)
    for e in root.findall("Exrate"):
        if e.get("CurrencyCode") == code:
            buy, sell = e.get("Transfer") or e.get("Buy"), e.get("Sell")
            name = CURRENCY_NAMES.get(code, code)
            return f"Tỷ giá Vietcombank: một {name} mua vào {buy.split('.')[0].replace(',', '.')} đồng, bán ra {sell.split('.')[0].replace(',', '.')} đồng."
    return f"Vietcombank không niêm yết tỷ giá {code}."


# ---------------- Lich am (Ho Ngoc Duc, mui gio +7)
TZ = 7.0


def _jd(dd, mm, yy):
    a = (14 - mm) // 12
    y, m = yy + 4800 - a, mm + 12 * a - 3
    jd = dd + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045
    if jd < 2299161:
        jd = dd + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083
    return jd


def _new_moon(k):
    T = k / 1236.85
    T2, T3 = T * T, T * T * T
    dr = math.pi / 180
    Jd1 = 2415020.75933 + 29.53058868 * k + 0.0001178 * T2 - 0.000000155 * T3
    Jd1 += 0.00033 * math.sin((166.56 + 132.87 * T - 0.009173 * T2) * dr)
    M = 359.2242 + 29.10535608 * k - 0.0000333 * T2 - 0.00000347 * T3
    Mpr = 306.0253 + 385.81691806 * k + 0.0107306 * T2 + 0.00001236 * T3
    F = 21.2964 + 390.67050646 * k - 0.0016528 * T2 - 0.00000239 * T3
    C1 = (0.1734 - 0.000393 * T) * math.sin(M * dr) + 0.0021 * math.sin(2 * dr * M)
    C1 += -0.4068 * math.sin(Mpr * dr) + 0.0161 * math.sin(dr * 2 * Mpr) - 0.0004 * math.sin(dr * 3 * Mpr)
    C1 += 0.0104 * math.sin(dr * 2 * F) - 0.0051 * math.sin(dr * (M + Mpr)) - 0.0074 * math.sin(dr * (M - Mpr))
    C1 += 0.0004 * math.sin(dr * (2 * F + M)) - 0.0004 * math.sin(dr * (2 * F - M))
    C1 += -0.0006 * math.sin(dr * (2 * F + Mpr)) + 0.0010 * math.sin(dr * (2 * F - Mpr))
    C1 += 0.0005 * math.sin(dr * (2 * Mpr + M))
    deltat = (0.001 + 0.000839 * T + 0.0002261 * T2 - 0.00000845 * T3 - 0.000000081 * T * T3) if T < -11 \
        else (-0.000278 + 0.000265 * T + 0.000262 * T2)
    return Jd1 + C1 - deltat


def _sun_long(jdn):
    T = (jdn - 2451545.0) / 36525
    T2 = T * T
    dr = math.pi / 180
    M = 357.52910 + 35999.05030 * T - 0.0001559 * T2 - 0.00000048 * T * T2
    L0 = 280.46645 + 36000.76983 * T + 0.0003032 * T2
    DL = (1.914600 - 0.004817 * T - 0.000014 * T2) * math.sin(dr * M)
    DL += (0.019993 - 0.000101 * T) * math.sin(dr * 2 * M) + 0.000290 * math.sin(dr * 3 * M)
    L = (L0 + DL) * dr
    L -= math.pi * 2 * int(L / (math.pi * 2))
    return L


def _nm_day(k):
    return int(_new_moon(k) + 0.5 + TZ / 24)


def _sun_seg(jd):
    return int(_sun_long(jd - 0.5 - TZ / 24) / math.pi * 6)


def _month11(yy):
    off = _jd(31, 12, yy) - 2415021
    k = int(off / 29.530588853)
    nm = _nm_day(k)
    return _nm_day(k - 1) if _sun_seg(nm) >= 9 else nm


def _leap_offset(a11):
    k = int((a11 - 2415021.076998695) / 29.530588853 + 0.5)
    last, i = 0, 1
    arc = _sun_seg(_nm_day(k + i))
    while True:
        last = arc
        i += 1
        arc = _sun_seg(_nm_day(k + i))
        if arc == last or i >= 14:
            break
    return i - 1


def solar_to_lunar(d: date) -> tuple[int, int, int, bool]:
    day_number = _jd(d.day, d.month, d.year)
    k = int((day_number - 2415021.076998695) / 29.530588853)
    month_start = _nm_day(k + 1)
    if month_start > day_number:
        month_start = _nm_day(k)
    a11 = _month11(d.year)
    b11 = a11
    if a11 >= month_start:
        ly = d.year
        a11 = _month11(d.year - 1)
    else:
        ly = d.year + 1
        b11 = _month11(d.year + 1)
    lday = day_number - month_start + 1
    diff = int((month_start - a11) / 29)
    leap, lmonth = False, diff + 11
    if b11 - a11 > 365:
        lo = _leap_offset(a11)
        if diff >= lo:
            lmonth = diff + 10
            leap = diff == lo
    if lmonth > 12:
        lmonth -= 12
    if lmonth >= 11 and diff < 4:
        ly -= 1
    return lday, lmonth, ly, leap


CAN = ["Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý"]
CHI = ["Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi"]


async def lunar_date(day: str = "") -> str:
    d = date.today()
    if day:
        m = re.search(r"(\d{1,2})\D+(\d{1,2})(?:\D+(\d{4}))?", day)
        if m:
            d = date(int(m.group(3) or d.year), int(m.group(2)), int(m.group(1)))
    ld, lm, ly, leap = solar_to_lunar(d)
    year_name = f"{CAN[(ly + 6) % 10]} {CHI[(ly + 8) % 12]}"
    return (f"Ngày {d.day} tháng {d.month} năm {d.year} dương lịch là ngày {ld} tháng {lm}"
            f"{' nhuận' if leap else ''} năm {year_name} âm lịch.")


# ---------------- Radio VOV (luong chinh thuc lay tu trinh phat vov.vn/player)
RADIO = {"VOV1": "vov1", "VOV2": "vov2", "VOV3": "vov3", "VOV4": "vov4", "VOV5": "vov5",
         "VOV24/7": "vov24_7", "VOV Giao thông": "giao_thong_ha_noi"}


def radio_url(station: str) -> tuple[str, str] | None:
    key = re.sub(r"[^a-z0-9]", "", (station or "VOV1").lower().replace("giao thông", "gt").replace("giao thong", "gt"))
    for name, slug in RADIO.items():
        n = re.sub(r"[^a-z0-9]", "", name.lower().replace("giao thông", "gt"))
        if key in (n, slug.replace("_", ""), n.replace("vov", "")) or (key.endswith("gt") and "gt" in n):
            return name, f"https://audio-lss.vov.vn/live/{slug}.m3u8"
    return None


# ---------------- Khai bao cho LLM (Ollama tool calling)
def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


CITY = {"city": {"type": "string", "description": "Tên tỉnh/thành phố ở Việt Nam, mặc định Hà Nội"}}
INFO_TOOLS = [
    _fn("get_weather", "Xem thời tiết hiện tại và dự báo hôm nay, ngày mai của một thành phố.", CITY),
    _fn("get_air_quality", "Xem chất lượng không khí (AQI, bụi mịn PM2.5) của một thành phố.", CITY),
    _fn("get_news", "Đọc các tin tức mới nhất từ báo VnExpress.", {
        "topic": {"type": "string", "enum": list(NEWS_FEEDS), "description": "Chủ đề tin"},
        "count": {"type": "integer", "description": "Số tin, 1 đến 5"}}),
    _fn("get_gold_price", "Xem giá vàng SJC hôm nay (mua vào, bán ra)."),
    _fn("get_exchange_rate", "Xem tỷ giá ngoại tệ so với đồng Việt Nam tại Vietcombank.", {
        "currency": {"type": "string", "description": "Mã ngoại tệ: USD, EUR, JPY, CNY, KRW..."}}),
    _fn("get_lunar_date", "Đổi ngày dương lịch sang âm lịch Việt Nam (mặc định hôm nay).", {
        "day": {"type": "string", "description": "Ngày dương lịch dạng ngày/tháng/năm, để trống là hôm nay"}}),
    _fn("play_radio", "Mở đài phát thanh VOV trực tiếp trên robo trợ lý. Muốn dừng thì người dùng gọi robo trợ lý.", {
        "station": {"type": "string", "enum": list(RADIO), "description": "Kênh, mặc định VOV1"}}),
]

_HANDLERS = {"get_weather": weather, "get_air_quality": air_quality, "get_news": news,
             "get_gold_price": gold_price, "get_exchange_rate": exchange_rate, "get_lunar_date": lunar_date}


async def run(name: str, args: dict) -> str | None:
    """Chay cong cu tra cuu; tra None neu khong phai cong cu cua module nay."""
    fn = _HANDLERS.get(name)
    if not fn:
        return None
    try:
        return await fn(**{k: v for k, v in (args or {}).items() if v not in (None, "")})
    except TypeError:
        return await fn()
    except Exception as e:
        log.warning("Tool %s loi: %s", name, e)
        return "Hiện mình chưa lấy được thông tin này, bạn thử lại sau nhé."
