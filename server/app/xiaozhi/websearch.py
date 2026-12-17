"""Tim kiem web cho tro ly qua API chinh thuc (cac trang tim kiem chan robot nen khong cao truc tiep).

Dat MOT trong hai khoa trong server/.env:
  TAVILY_API_KEY=tvly-...   https://tavily.com  (mien phi 1000 lan/thang, khong can the; danh cho AI, co tom tat)
  BRAVE_API_KEY=...         https://brave.com/search/api  (goi mien phi, can dang ky)
Khong co khoa -> tool web_search khong duoc bat, tro ly noi that la chua tra duoc.
"""
import logging
import os

import re

import httpx

log = logging.getLogger("websearch")
MAX_CHARS = 3000   # gioi han noi dung dua cho LLM (nhanh, khong lan man)
# Hoi thong tin "hien tai" -> chi lay bai bao trong tuan (tranh tron gia cu voi gia moi)
FRESH = re.compile(r"hôm nay|hiện nay|hiện tại|bây giờ|mới nhất|gần đây|tối nay|sáng nay|hôm qua|tuần này|"
                   r"giá|tỉ số|tỷ số|kết quả|lịch thi đấu|cổ phiếu|chứng khoán", re.I)


def provider() -> str | None:
    if os.getenv("TAVILY_API_KEY"):
        return "tavily"
    if os.getenv("BRAVE_API_KEY"):
        return "brave"
    return None


async def _tavily_call(body: dict) -> dict:
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post("https://api.tavily.com/search",
                         headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"}, json=body)
        r.raise_for_status()
        return r.json()


async def _tavily(query: str) -> str:
    body = {"query": query, "max_results": 5, "search_depth": "basic", "include_answer": True, "topic": "general"}
    d = None
    if FRESH.search(query):   # bai bao trong 7 ngay, co ngay dang
        d = await _tavily_call({**body, "topic": "news", "time_range": "week"})
        if not d.get("results"):
            d = None
    if d is None:
        d = await _tavily_call(body)
    parts = [f"Tóm tắt tự động (có thể lẫn tin cũ): {d['answer']}"] if d.get("answer") else []
    for x in d.get("results", []):
        when = f" [đăng {x['published_date'][:16]}]" if x.get("published_date") else ""
        parts.append(f"- {x.get('title', '')}{when}: {x.get('content', '')}")
    return "\n".join(parts)


async def _brave(query: str) -> str:
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get("https://api.search.brave.com/res/v1/web/search",
                        headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"], "Accept": "application/json"},
                        params={"q": query, "count": 5, "country": "VN", "search_lang": "vi", "extra_snippets": "true"})
        r.raise_for_status()
        d = r.json()
    out = []
    for x in d.get("web", {}).get("results", []):
        extra = " ".join(x.get("extra_snippets") or [])
        out.append(f"- {x.get('title', '')} ({x.get('url', '')}): {x.get('description', '')} {extra}")
    return "\n".join(out)


async def search(query: str) -> str:
    p = provider()
    if p is None:
        return "Chưa cài khoá API tìm kiếm web nên chưa tra được."
    try:
        text = await (_tavily(query) if p == "tavily" else _brave(query))
    except Exception as e:
        log.warning("Tim web loi (%s): %s", p, e)
        return f"Tìm kiếm web bị lỗi ({type(e).__name__}), chưa tra được."
    if not text.strip():
        return f"Không tìm thấy kết quả nào cho '{query}'."
    log.info("Tim web (%s): %s -> %d ky tu", p, query, len(text))
    return ("Kết quả tìm kiếm web. Chỉ dùng thông tin có ở đây; các nguồn mâu thuẫn thì tin bài có ngày đăng MỚI NHẤT "
            "và nói rõ thời điểm; trả lời ngắn gọn 1-3 câu, không liệt kê, không đọc đường link:\n" + text[:MAX_CHARS])


TOOL = {"type": "function", "function": {
    "name": "web_search",
    "description": "Tìm kiếm trên internet thông tin mới hoặc không có tool riêng: giá xăng, chứng khoán, "
                   "tỉ số bóng đá, sự kiện, sản phẩm, địa điểm, tin mới nhất...",
    "parameters": {"type": "object", "properties": {
        "query": {"type": "string", "description": "Câu tìm kiếm ngắn gọn bằng tiếng Việt, vd 'giá xăng RON 95 hôm nay'"}},
        "required": ["query"]}}}
