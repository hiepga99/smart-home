"""Google Gemini qua API (tra phi, nhanh): LLM co goi tool + giong doc co cam xuc.

- GeminiClient.chat(...) bat chuoc ollama.AsyncClient.chat(...) (stream va khong stream) de Brain
  dung chung mot logic goi tool. Dung endpoint tuong thich OpenAI cua Gemini.
- tts(text, voice, style) -> PCM 16 kHz mono cho loa. Phong cach doc dat bang the cam xuc dau cau
  (vd "[sarcastic] [annoyed]"): model TTS ban lite khong doc to the nay, con cau huong dan bang loi
  ("Đọc bằng giọng...") thi bi doc to nen khong dung.

Khoa API: GEMINI_API_KEY trong server/.env.
"""
import base64
import json
import logging
import os
from types import SimpleNamespace

import httpx
import numpy as np

log = logging.getLogger("gemini")

BASE = "https://generativelanguage.googleapis.com/v1beta"
MAX_TOKENS = 600   # loa: tra loi ngan; truyen dai/doc bao van du cho vai doan
# Thu lan luot; model bao het han muc (429) thi bo qua 10 phut
TTS_MODELS = [m for m in os.getenv("GEMINI_TTS_MODELS", "gemini-3.8-flash-lite-tts,gemini-3.1-flash-tts-preview").split(",") if m]
_tts_skip: dict[str, float] = {}
_http: httpx.AsyncClient | None = None


def api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "")


def is_gemini(model: str) -> bool:
    return (model or "").startswith("gemini")


def _client() -> httpx.AsyncClient:
    global _http
    if _http is None:   # giu ket noi HTTPS mo san -> bo bot thoi gian bat tay moi luot
        _http = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5))
    return _http


# ---------------------------------------------------------------- LLM
class _ToolCall:
    """Giong ollama Message.ToolCall: .function.name, .function.arguments (dict), .model_dump()."""

    def __init__(self, call_id: str, name: str, arguments: dict, extra: dict | None = None):
        self.id = call_id
        self.function = SimpleNamespace(name=name, arguments=arguments)
        self.extra = extra   # Gemini 3: chua thought_signature, PHAI gui lai nguyen ven o luot sau

    def model_dump(self) -> dict:
        d = {"id": self.id, "function": {"name": self.function.name, "arguments": self.function.arguments}}
        if self.extra:
            d["extra_content"] = self.extra
        return d


def _part(content: str = "", tool_calls=None):
    return SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls))


def _to_openai(messages: list[dict]) -> list[dict]:
    """Tin nhan kieu Ollama -> kieu OpenAI (tool_calls co id, arguments la chuoi JSON, tool co tool_call_id)."""
    out, pending = [], []   # pending: [(id, ten tool)] cua luot assistant gan nhat, chua co ket qua
    for i, m in enumerate(messages):
        role = m.get("role")
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for j, tc in enumerate(m["tool_calls"]):
                fn = tc.get("function", {})
                cid = tc.get("id") or f"call_{i}_{j}"
                args = fn.get("arguments", {})
                call = {"id": cid, "type": "function",
                        "function": {"name": fn.get("name", ""),
                                     "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)}}
                if tc.get("extra_content"):
                    call["extra_content"] = tc["extra_content"]
                calls.append(call)
                pending.append((cid, fn.get("name", "")))
            out.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        elif role == "tool":
            name = m.get("tool_name", "")
            idx = next((k for k, (_, n) in enumerate(pending) if n == name), 0 if pending else None)
            cid = pending.pop(idx)[0] if idx is not None else f"call_{i}"
            out.append({"role": "tool", "tool_call_id": cid, "content": str(m.get("content", ""))})
        elif role == "system" and out:
            # Gemini (cong OpenAI) coi tin he thong sau cung nhu chi dan chinh -> quen tinh cach o tin dau.
            # Ghi chu he thong giua hoi thoai -> chuyen thanh loi nhac kem theo, giu tinh cach.
            out.append({"role": "user", "content": f"(Ghi chú của hệ thống, không phải lời người dùng; trả lời "
                        f"vẫn giữ ĐÚNG tính cách đã mô tả) {m.get('content') or ''}"})
        else:
            out.append({"role": role, "content": m.get("content") or ""})
    return out


class GeminiClient:
    async def chat(self, model: str, messages: list[dict], tools=None, stream: bool = False,
                   options: dict | None = None, **_ignored):
        body = {"model": model, "messages": _to_openai(messages), "stream": stream,
                "reasoning_effort": "minimal",   # tat "suy nghi" -> tra loi ngay
                "temperature": (options or {}).get("temperature", 0.3)}
        if tools:
            body["tools"] = tools
        if (options or {}).get("num_predict"):
            body["max_tokens"] = min(int(options["num_predict"]), MAX_TOKENS)
        headers = {"Authorization": f"Bearer {api_key()}"}
        url = f"{BASE}/openai/chat/completions"
        if not stream:
            r = await _client().post(url, json=body, headers=headers)
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
            calls = [_ToolCall(tc.get("id", ""), tc["function"]["name"], json.loads(tc["function"].get("arguments") or "{}"),
                               tc.get("extra_content")) for tc in msg.get("tool_calls") or []]
            return _part(msg.get("content") or "", calls or None)
        return self._stream(url, body, headers)

    async def _stream(self, url: str, body: dict, headers: dict):
        calls: dict[int, dict] = {}
        async with _client().stream("POST", url, json=body, headers=headers) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"Gemini {r.status_code}: {(await r.aread())[:300]!r}")
            async for line in r.aiter_lines():
                if not line.startswith("data:") or line.strip() == "data: [DONE]":
                    continue
                for ch in json.loads(line[5:]).get("choices", []):
                    d = ch.get("delta") or {}
                    for tc in d.get("tool_calls") or []:
                        c = calls.setdefault(tc.get("index", len(calls)), {"id": "", "name": "", "args": "", "extra": None})
                        c["id"] = tc.get("id") or c["id"]
                        c["extra"] = tc.get("extra_content") or c["extra"]
                        fn = tc.get("function") or {}
                        c["name"] += fn.get("name") or ""
                        c["args"] += fn.get("arguments") or ""
                    if d.get("content"):
                        yield _part(d["content"])
        if calls:
            out = []
            for k in sorted(calls):
                c = calls[k]
                try:
                    args = json.loads(c["args"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                out.append(_ToolCall(c["id"] or f"call_{k}", c["name"], args, c["extra"]))
            yield _part("", out)


# ---------------------------------------------------------------- TTS
async def tts(text: str, voice: str = "Leda", style: str = "") -> bytes:
    """Van ban -> PCM s16le 16 kHz mono. Moi model deu loi -> nem ngoai le (ben goi dung giong du phong)."""
    import time
    err = None
    for model in TTS_MODELS:
        if _tts_skip.get(model, 0) > time.monotonic():
            continue
        try:
            return await _tts(model, text, voice, style)
        except RuntimeError as e:
            err = e
            if " 429" in str(e):
                _tts_skip[model] = time.monotonic() + 600
                log.warning("%s het han muc -> thu model khac", model)
            else:
                log.warning("%s loi: %s", model, str(e)[:120])
    raise err or RuntimeError("Khong co model TTS nao dung duoc")


async def _tts(model: str, text: str, voice: str, style: str) -> bytes:
    prompt = f"{style.strip()} {text}".strip()
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    url = f"{BASE}/models/{model}:streamGenerateContent?alt=sse"
    pcm = bytearray()
    async with _client().stream("POST", url, json=body, headers={"x-goog-api-key": api_key()}) as r:
        if r.status_code >= 400:
            raise RuntimeError(f"Gemini TTS {r.status_code}: {(await r.aread())[:300]!r}")
        async for line in r.aiter_lines():
            if not line.startswith("data:"):
                continue
            for c in json.loads(line[5:]).get("candidates", []):
                for p in c.get("content", {}).get("parts", []):
                    if "inlineData" in p:
                        pcm += base64.b64decode(p["inlineData"]["data"])
    if not pcm:
        raise RuntimeError("Gemini TTS khong tra am thanh")
    if pcm[:4] == b"RIFF":          # mot so model tra WAV -> bo header 44 byte
        pcm = pcm[44:]
    from scipy.signal import resample_poly
    x = np.frombuffer(bytes(pcm), dtype=np.int16).astype(np.float32)
    y = resample_poly(x, 2, 3)      # 24 kHz -> 16 kHz
    return np.clip(y, -32768, 32767).astype(np.int16).tobytes()
