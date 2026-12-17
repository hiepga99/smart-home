"""Giong doc ElevenLabs (tra phi theo ky tu): rat nhanh (~0.5s ra am thanh dau), co cam xuc.

Giong cau hinh dang "eleven:<voice_id>". The cam xuc dau cau (vd "[sarcastic]") lay tu tts_style;
model v4/v3 hieu the nay va KHONG doc to. Tra thang PCM 16 kHz mono (dung dinh dang loa can).
Khoa API: ELEVENLABS_API_KEY trong server/.env.
"""
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_v4_turbo")
# Do on dinh thap + style cao -> bieu cam manh (giong dang da). Doi qua ELEVENLABS_VOICE_SETTINGS (JSON).
VOICE_SETTINGS = json.loads(os.getenv("ELEVENLABS_VOICE_SETTINGS") or
                            '{"stability": 0.3, "similarity_boost": 0.75, "style": 0.6, "use_speaker_boost": true}')
_http: httpx.AsyncClient | None = None
# Tiet kiem credit: cau da doc roi (cau doi Starbucks, "Đã bật đèn"...) lay lai tu dia, khong goi API
CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "tts_cache"
CACHE_MAX_CHARS = 160
# Cau dai hon nguong nay (ke chuyen, doc tin) -> nem loi de speech.py doc bang giong mien phi
MAX_CHARS = int(os.getenv("ELEVENLABS_MAX_CHARS", "300"))

# Ngan sach cho ca luot tra loi: cac cau goi sat nhau (cach < TURN_GAP_S) la cung mot luot.
# Vuot ngan sach -> phan con lai cua luot doc bang giong mien phi (khong doi giong qua lai).
TURN_CHARS = int(os.getenv("ELEVENLABS_TURN_CHARS", "450"))
TURN_GAP_S = 6.0
_turn = {"last": 0.0, "spent": 0, "over": False}


class TooLong(ValueError):
    pass


def _cache_path(text: str, voice_id: str, style: str, lang: str = "vi") -> Path:
    key = ("" if lang == "vi" else f"{lang}|") + f"{MODEL}|{json.dumps(VOICE_SETTINGS, sort_keys=True)}|{voice_id}|{style.strip()}|{re.sub(r'\s+', ' ', text.strip()).lower()}"
    return CACHE_DIR / (hashlib.sha1(key.encode()).hexdigest() + ".pcm")


def api_key() -> str:
    return os.getenv("ELEVENLABS_API_KEY", "")


def _client() -> httpx.AsyncClient:
    global _http
    if _http is None:   # giu ket noi HTTPS -> bo thoi gian bat tay moi cau
        _http = httpx.AsyncClient(timeout=httpx.Timeout(20, connect=5))
    return _http


async def tts(text: str, voice_id: str, style: str = "", lang: str = "vi") -> bytes:
    """Van ban -> PCM s16le 16 kHz mono. Loi (het ky tu, mat mang...) -> nem ngoai le."""
    now = time.monotonic()
    if now - _turn["last"] > TURN_GAP_S:
        _turn.update(spent=0, over=False)
    _turn["last"] = now
    if _turn["over"]:
        raise TooLong("luot nay da vuot ngan sach")
    path = _cache_path(text, voice_id, style, lang)
    if path.exists():
        log.debug("TTS ElevenLabs tu cache: %s", text)
        return path.read_bytes()
    if len(text) > MAX_CHARS or _turn["spent"] + len(text) > TURN_CHARS:
        _turn["over"] = True
        raise TooLong(f"luot tra loi vuot {TURN_CHARS} ky tu")
    _turn["spent"] += len(text)
    body = {"text": f"{style.strip()} {text}".strip(), "model_id": MODEL, "language_code": lang,
            "voice_settings": VOICE_SETTINGS}
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream?output_format=pcm_16000"
    pcm = bytearray()
    async with _client().stream("POST", url, json=body, headers={"xi-api-key": api_key()}) as r:
        if r.status_code >= 400:
            raise RuntimeError(f"ElevenLabs {r.status_code}: {(await r.aread())[:200]!r}")
        async for chunk in r.aiter_bytes():
            pcm += chunk
    if len(pcm) % 2:
        pcm = pcm[:-1]
    if len(text) <= CACHE_MAX_CHARS and pcm:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pcm)
    return bytes(pcm)
