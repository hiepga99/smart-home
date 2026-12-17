"""Phat nhac tren loa.

Nguon 1: thu muc nhac tren Mac (server/data/music, mp3/m4a/flac/wav/ogg...) - khong ton mang.
Nguon 2: tim tren YouTube (yt-dlp, chi lay luong am thanh, chat luong thap cho nhe mang).
Session phat bang ffmpeg -> PCM 16 kHz -> Opus (giong phat radio).
"""
import asyncio
import logging
import random
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("music")
MUSIC_DIR = Path(__file__).resolve().parents[2] / "data" / "music"
AUDIO_EXT = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma"}
MAX_TRACKS = 50          # phat ngau nhien ca thu muc: toi da 50 bai
YT_MAX_S = 20 * 60       # uu tien video <= 20 phut (tranh ban "1 tieng" khi chi hoi 1 bai)


class YoutubeBlocked(Exception):
    """YouTube doi xac minh "khong phai robot" (thuong do IP mang 4G) - thu ban khac cung vo ich."""


@dataclass
class Track:
    title: str
    url: str                                   # duong dan file hoac URL luong am thanh
    headers: dict = field(default_factory=dict)
    icon: str = "🎵"


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[\W_]+", " ", s).strip()   # giu chu Trung/Nhat (ten bai 童话...)


def local_files() -> list[Path]:
    if not MUSIC_DIR.exists():
        return []
    return sorted(p for p in MUSIC_DIR.rglob("*") if p.suffix.lower() in AUDIO_EXT)


def find_local(query: str) -> list[Track]:
    """Khop ten file (khong dau). query rong / 'nhac' chung chung -> ca thu muc, tron ngau nhien."""
    files = local_files()
    words = [w for w in _norm(query).split() if w not in {"nhac", "bai", "hat", "cho", "toi", "nghe", "mot", "di"}]
    if not words:
        random.shuffle(files)
        return [Track(p.stem, str(p)) for p in files[:MAX_TRACKS]]
    scored = []
    for p in files:
        name = _norm(str(p.relative_to(MUSIC_DIR)))
        hit = sum(w in name.split() for w in words)
        if hit >= max(1, (len(words) + 1) // 2):      # khop it nhat mot nua so tu
            scored.append((hit, p))
    scored.sort(key=lambda x: -x[0])
    return [Track(p.stem, str(p)) for _, p in scored[:MAX_TRACKS]]


# Ban "lech" so voi bai goc: chi chon khi nguoi dung hoi dung kieu do
VARIANTS = ["speed up", "sped up", "slowed", "remix", "nightcore", "8d", "karaoke", "kara", "beat", "instrumental",
            "cover", "live", "reaction", "tiktok", "lofi", "mashup", "loop", "1 hour", "1 gio", "tong hop", "lien khuc",
            "playlist", "nonstop", "full album", "review", "tap ", "phim", "hoc hat"]
GOOD = ["official", "mv", "audio", "lyric", "vietsub", "pinyin", "topic", "music video", "loi bai hat"]


def _sim(a: str, b: str) -> float:
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a, b).ratio()


def _score(e: dict, q: str, rank: int) -> float:
    """Diem 1 ket qua: khop ten (khong dau, chiu duoc nghe nham 1-2 chu), uu tien ban goc, do dai bai hat."""
    title = _norm(f"{e.get('title') or ''} {e.get('channel') or ''}")
    words = [w for w in q.split() if len(w) > 1 or not w.isascii()]
    tw = title.split()
    # moi tu trong cau hoi: khop dung = 1, gan giong (dong nien ~ dong mien) = 0.6
    hit = sum(1 if w in tw or (not w.isascii() and w in title) else
              0.6 if any(_sim(w, t) >= 0.75 for t in tw) else 0 for w in words)
    s = 3 * hit / max(1, len(words)) - 0.25 * rank
    s += sum(-1.5 for v in VARIANTS if f" {v}" in f" {title} " and v not in q)
    s += 0.4 * any(g in title for g in GOOD)
    d = e.get("duration") or 0
    s += 0.5 if 90 <= d <= 600 else -0.5 if d > YT_MAX_S or 0 < d < 60 else 0
    return s


def _youtube(query: str, n: int = 4) -> list[Track]:
    """Tim 10 ket qua, cham diem, tra ve n ban tot nhat (ban dau phat, cac ban sau de 'doi ban khac')."""
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "format": "bestaudio[abr<=80]/bestaudio/best"}   # ~0.6 MB/phut, nhe cho 4G
    q = _norm(query)
    with yt_dlp.YoutubeDL(opts) as ydl:
        found = ydl.extract_info(f"ytsearch10:{query}", download=False, process=False)
        entries = [e for e in (found or {}).get("entries") or [] if e and e.get("id")]
        ranked = sorted(enumerate(entries), key=lambda x: -_score(x[1], q, x[0]))
        for i, e in ranked[:3]:
            log.info("YouTube '%s' -> %.2f %s", query, _score(e, q, i), e.get("title"))
        out = []
        for _, e in ranked[:n]:
            out.append(Track(e.get("title") or query, e.get("url") or f"https://www.youtube.com/watch?v={e['id']}"))
    return out


def resolve(t: Track) -> Track:
    """Lay link luong am thanh ngay truoc khi phat (link YouTube het han sau vai gio)."""
    if not t.url.startswith("https://www.youtube.com/") and "youtube.com/watch" not in t.url:
        return t
    import yt_dlp
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True,
                           "format": "bestaudio[abr<=80]/bestaudio/best"}) as ydl:
        info = ydl.extract_info(t.url, download=False)
    return Track(info.get("title") or t.title, info["url"], info.get("http_headers") or {}, t.icon)


async def find(query: str) -> tuple[list[Track], str]:
    """-> (danh sach bai, nguon). Uu tien nhac trong may, khong co moi tim YouTube."""
    tracks = find_local(query)
    if tracks:
        return tracks, "local"
    if not _norm(query) or _norm(query) in {"nhac", "bai hat"}:
        query = "nhạc Việt nhẹ nhàng thư giãn"
    try:
        found = await asyncio.wait_for(asyncio.to_thread(_youtube, query), timeout=25)
    except Exception as e:
        log.warning("Tim YouTube loi (%s): %s", query, e)
        return [], "error"
    if not found:
        return [], "none"
    try:
        first = await play_first(found)
    except YoutubeBlocked:
        return [], "blocked"
    return ([first] + found, "youtube") if first else ([], "error")


async def play_first(cands: list[Track]) -> Track | None:
    """Lay link phat cua ban dau tien dung duoc (video loi -> thu ban sau). Bi chan -> YoutubeBlocked. Xoa cac ban da thu."""
    while cands:
        t = cands.pop(0)
        try:
            return await asyncio.wait_for(asyncio.to_thread(resolve, t), timeout=25)
        except Exception as e:
            log.warning("Khong lay duoc link '%s': %s", t.title, str(e)[:120])
            if "not a bot" in str(e):
                raise YoutubeBlocked from e
    return None
