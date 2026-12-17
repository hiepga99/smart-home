"""Mot phien ket noi WebSocket voi loa XiaoZhi.

Luong:  hello -> (MCP initialize + tools/list) -> listen start -> Opus
        -> VAD cat cau -> Whisper (stt) -> Brain/LLM (+tool) -> edge-tts -> Opus ve loa (tts start/sentence_start/stop)
"""
import asyncio
import itertools
import random
import json
import logging
import re
import time
import uuid

import numpy as np

from fastapi import WebSocket

from . import counting, reminders, speech
from .audio import FRAME_MS, FRAME_SAMPLES, OpusCodec, Vad, pack, unpack
from .brain import EMOTIONS, Brain, pick_emotion, tool_result_text
from .console import registry

log = logging.getLogger("xiaozhi")
# Cau chi co tu dem -> thuong la tieng vong cuoi cau tra loi cua loa
# Hoi thoai lien tuc: tra loi xong ma khong ai noi tiep trong ngan nay giay -> loa ve trang thai cho
CONTINUOUS_IDLE_S = 10.0


def _beep() -> bytes:
    """Tieng bip bao thuc: 3 tieng 880 Hz ngan (PCM 16 kHz)."""
    t = np.arange(int(16000 * 0.15)) / 16000
    tone = 0.5 * np.sin(2 * np.pi * 880 * t) * np.hanning(len(t))
    gap = np.zeros(int(16000 * 0.1))
    pcm = np.concatenate([tone, gap] * 3 + [np.zeros(int(16000 * 0.3))])
    return (pcm * 32767).astype(np.int16).tobytes()


BEEP = _beep()
# Ngon ngu dang noi chuyen cua tung loa (vi/zh/ja), nho qua cac lan ket noi lai trong LANG_KEEP_S giay
LANG_KEEP_S = 600
_device_lang: dict[str, tuple[str, float]] = {}
FILLER = re.compile(r"[\s.,!?…]*(nhé|nha|ạ|à|ừ|ừm|ờ|ơ|vâng|dạ|ok|okay|rồi|hả|hử|uh|um)[\s.,!?…]*")


class Session:
    def __init__(self, ws: WebSocket, brain: Brain, cfg, device_id: str, proto: int):
        self.ws, self.brain, self.cfg = ws, brain, cfg
        self.device_id = device_id
        self.proto = proto
        self.sid = str(uuid.uuid4())
        self.codec = OpusCodec()
        self.vad = Vad()
        self.mode = "auto"
        self.listening = False
        self.manual_buf = bytearray()
        self.speaking_task: asyncio.Task | None = None
        self.idle_task: asyncio.Task | None = None
        lang, t = _device_lang.get(device_id, ("vi", 0.0))
        self.lang = lang if time.monotonic() - t < LANG_KEEP_S else "vi"   # zh/ja -> nghe bang tieng do
        self.mcp_ids = itertools.count(1)
        self.mcp_waiting: dict[int, asyncio.Future] = {}
        self.send_lock = asyncio.Lock()
        self.mute_until = 0.0   # bo qua mic ngay sau khi loa noi xong (tranh nghe lai tieng vong cua chinh minh)

    # ---------- gui
    async def send_json(self, obj: dict):
        obj.setdefault("session_id", self.sid)
        async with self.send_lock:
            await self.ws.send_text(json.dumps(obj, ensure_ascii=False))

    async def send_audio(self, packet: bytes):
        async with self.send_lock:
            await self.ws.send_bytes(pack(self.proto, packet, int(time.time() * 1000) & 0xFFFFFFFF))

    # ---------- MCP (server la client, loa la MCP server)
    async def mcp_request(self, method: str, params: dict | None = None, timeout=8.0) -> dict:
        rid = next(self.mcp_ids)
        fut = asyncio.get_running_loop().create_future()
        self.mcp_waiting[rid] = fut
        payload = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            payload["params"] = params
        await self.send_json({"type": "mcp", "payload": payload})
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self.mcp_waiting.pop(rid, None)

    async def mcp_setup(self):
        try:
            await self.mcp_request("initialize", {
                "protocolVersion": "2024-11-05", "capabilities": {},
                "clientInfo": {"name": "aiot-smart-home", "version": "1.0"}})
            tools, cursor = [], None
            while True:
                r = await self.mcp_request("tools/list", {"cursor": cursor} if cursor else {})
                res = r.get("result", {})
                tools += res.get("tools", [])
                cursor = res.get("nextCursor")
                if not cursor:
                    break
            self.brain.set_device_tools(tools, self.call_device_tool)
            registry.set_tools(self.device_id, tools)
            log.info("[%s] MCP tools cua loa: %s", self.device_id, [t["name"] for t in tools])
        except Exception as e:
            log.warning("[%s] MCP khong san sang (%s) - chi dung tool nha thong minh", self.device_id, e)

    async def call_device_tool(self, name: str, args: dict) -> str:
        r = await self.mcp_request("tools/call", {"name": name, "arguments": args})
        if "error" in r:
            return f"Lỗi: {r['error'].get('message')}"
        return tool_result_text(r.get("result", {}))

    # ---------- vong lap chinh
    async def run(self):
        reminders.attach(self.device_id, self)
        try:
            await self._loop()
        finally:
            reminders.detach(self.device_id, self)

    async def _loop(self):
        while True:
            msg = await self.ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                await self.on_audio(msg["bytes"])
            elif msg.get("text"):
                try:
                    data = json.loads(msg["text"])
                except json.JSONDecodeError:
                    continue
                await self.on_json(data)
        if self.speaking_task:
            self.speaking_task.cancel()
        self.cancel_idle()

    async def on_json(self, d: dict):
        t = d.get("type")
        if t == "hello":
            log.info("[%s] hello: audio=%s features=%s", self.device_id, d.get("audio_params"), d.get("features"))
            registry.session_hello(self.device_id, d)
            await self.send_json({"type": "hello", "transport": "websocket", "session_id": self.sid,
                                  "audio_params": {"format": "opus", "sample_rate": 16000,
                                                   "channels": 1, "frame_duration": FRAME_MS}})
            if d.get("features", {}).get("mcp"):
                asyncio.create_task(self.mcp_setup())
            missed = reminders.take_missed(self.device_id)
            if missed:   # den gio luc loa dang nghi -> nhac ngay khi loa ket noi lai
                text = " ".join(f"Lúc {reminders.say_time(r.due)} có lời nhắc: {r.text}." for r in missed)
                asyncio.get_running_loop().call_later(1.5, self.announce, text)
        elif t == "listen":
            state = d.get("state")
            if state == "start":
                self.cancel_idle()
                self.mode = d.get("mode", "auto")
                self.listening = True
                self.vad.reset()
                self.manual_buf.clear()
            elif state == "stop":
                self.listening = False
                if self.mode == "manual" and self.manual_buf:
                    pcm = bytes(self.manual_buf)
                    self.manual_buf.clear()
                    self.start_turn(pcm)
            elif state == "detect":
                # Wake word ("Hi ESP"...) -> ngat cau dang noi, chao ngan
                self.cancel_idle()
                self.interrupt()
                log.info("[%s] wake word: %s", self.device_id, d.get("text"))
                replies = [r.strip() for r in getattr(self.cfg, "wake_replies", "").split("|") if r.strip()]
                if replies:   # dap ngay theo tinh cach (cau ngan, da luu cache giong -> gan nhu tuc thi)
                    self.speaking_task = asyncio.create_task(self.speak(random.choice(replies)))
        elif t == "abort":
            self.interrupt()
        elif t == "mcp":
            p = d.get("payload", {})
            fut = self.mcp_waiting.get(p.get("id"))
            if fut and not fut.done():
                fut.set_result(p)

    async def on_audio(self, data: bytes):
        typ, payload = unpack(self.proto, data)
        if typ != 0 or not self.listening or self.is_speaking() or time.monotonic() < self.mute_until:
            return   # bo am thanh khi loa dang noi / vua noi xong (tranh tu nghe chinh minh)
        try:
            pcm = self.codec.decode(payload)
        except Exception:
            return
        if self.mode == "manual":
            self.manual_buf += pcm
            return
        utterance = self.vad.push(pcm)
        if utterance:
            self.start_turn(utterance)

    # ---------- mot luot hoi-dap
    def is_speaking(self) -> bool:
        return bool(self.speaking_task and not self.speaking_task.done())

    def interrupt(self):
        if self.is_speaking():
            self.speaking_task.cancel()

    def cancel_idle(self):
        if self.idle_task and not self.idle_task.done():
            self.idle_task.cancel()
        self.idle_task = None

    async def close_if_idle(self):
        """Hoi thoai lien tuc: het CONTINUOUS_IDLE_S giay ma khong ai noi -> dong kenh, loa ve cho
        (tranh nghe mai tieng on xung quanh)."""
        await asyncio.sleep(CONTINUOUS_IDLE_S)
        # Dang co nguoi noi / dang tra loi -> cho them (cau that se goi start_turn va huy task nay;
        # tieng on bi VAD bo qua thi het "speaking" va ta dong kenh nhu binh thuong)
        # con loi nhac sap den gio -> giu ket noi (loa da ngat thi server khong goi day duoc)
        while self.vad.speaking or self.is_speaking() or reminders.due_within(self.device_id, reminders.KEEP_OPEN_S):
            await asyncio.sleep(1.0)
        log.info("[%s] %.0fs khong ai noi -> loa ve trang thai cho", self.device_id, CONTINUOUS_IDLE_S)
        await self.ws.close()

    def announce(self, text: str):
        """Doc loi nhac / bao thuc: ngat moi thu dang phat, keu bip roi doc."""
        self.cancel_idle()
        self.interrupt()
        self.speaking_task = asyncio.create_task(self._announce(text))

    async def _announce(self, text: str):
        try:
            await self.send_json({"type": "tts", "state": "start"})
            await self.send_json({"type": "tts", "state": "sentence_start", "text": "⏰ " + text})
            for _ in range(2):
                await self.stream_pcm(BEEP)
            await self.speak(text)
            if getattr(self.cfg, "continuous_chat", "on") != "off":
                self.idle_task = asyncio.create_task(self.close_if_idle())
        except asyncio.CancelledError:
            try:
                await self.send_json({"type": "tts", "state": "stop"})
            except Exception:
                pass
            raise
        except Exception:
            log.exception("Loi doc loi nhac")

    def start_turn(self, pcm: bytes):
        self.cancel_idle()
        self.interrupt()
        self.speaking_task = asyncio.create_task(self.turn(pcm))

    async def turn(self, pcm: bytes):
        t0 = time.perf_counter()
        try:
            text, alt = await speech.transcribe_alt(pcm, self.cfg.whisper_model, self.lang)
            if not text or FILLER.fullmatch(text.strip().lower()):
                if text:
                    log.info("[%s] Bo tu dem / tieng vong: %s", self.device_id, text)
                return
            asr_s = time.perf_counter() - t0
            log.info("[%s] Nguoi dung: %s (ASR %.1fs)", self.device_id, text, asr_s)
            await self.send_json({"type": "stt", "text": text})
            await self.send_json({"type": "llm", "emotion": "thinking", "text": EMOTIONS["thinking"]})

            # Bo nao day dan tung doan vao hang doi -> doc ngay (truyen dai khong phai cho viet xong)
            chunks: asyncio.Queue = asyncio.Queue()
            reply_task = asyncio.create_task(self.brain.reply(text, chunks, alt=alt))
            first = [True]
            said = [False]   # da doc cau dau chua (cau dau dai -> tach o dau phay de cat tieng som)

            async def sentences():
                while (chunk := await chunks.get()) is not None:
                    if first[0]:
                        first[0] = False
                        log.info("[%s] Bat dau doc sau %.1fs", self.device_id, time.perf_counter() - t0)
                        emo = pick_emotion(chunk)
                        await self.send_json({"type": "llm", "emotion": emo, "text": EMOTIONS[emo]})
                    for sentence in speech.split_sentences(speech.clean_for_speech(chunk)):
                        if not said[0]:
                            said[0] = True
                            for part in speech.split_first(sentence):
                                yield part
                        else:
                            yield sentence

            try:
                await self.speak_sentences(sentences())
                answer = speech.clean_for_speech(await reply_task)
            finally:
                reply_task.cancel()
            self.lang = speech.script_of(answer)
            _device_lang[self.device_id] = (self.lang, time.monotonic())
            log.info("[%s] Tro ly: %s (tong %.1fs)", self.device_id, answer, time.perf_counter() - t0)
            registry.log_turn(self.device_id, text, answer, asr_s, time.perf_counter() - t0)
            if self.brain.pending_count:
                start, end, item = self.brain.pending_count
                self.brain.pending_count = None
                log.info("[%s] Dem tu %d den %d %s", self.device_id, start, end, item)
                await self.speak_sentences(counting.count_sentences(start, end, item))
            if self.brain.pending_say:
                sentences, self.brain.pending_say = self.brain.pending_say, None
                await self.speak_sentences(sentences)
            if self.brain.pending_stream:
                tracks, self.brain.pending_stream = self.brain.pending_stream, None
                for track in tracks:   # danh sach phat: het bai nay sang bai sau (goi loa -> dung ca danh sach)
                    await self.play_stream(track.title, track.url, headers=track.headers, icon=track.icon)
            if getattr(self.cfg, "continuous_chat", "on") == "off":
                # Dong kenh am thanh -> loa ve trang thai cho, can goi wake word cho cau sau
                await asyncio.sleep(1.0)
                log.info("[%s] Xong 1 luot -> loa ve trang thai cho (hoi thoai lien tuc: tat)", self.device_id)
                await self.ws.close()
            else:
                self.idle_task = asyncio.create_task(self.close_if_idle())
        except asyncio.CancelledError:
            try:   # loa co the da tu ngat ket noi truoc -> bo qua loi gui
                await self.send_json({"type": "tts", "state": "stop"})
            except Exception:
                pass
            raise
        except Exception:
            log.exception("Loi xu ly luot noi")

    async def speak(self, text: str):
        await self.speak_sentences(speech.split_sentences(text) or [text])

    async def speak_sentences(self, sentences):
        """Doc lan luot. sentences: list, generator (vd dem den 1000) hoac async generator
        (cau tu LLM dang viet). Tong hop truoc toi da 2 cau trong luc dang phat."""
        started = False
        ready: asyncio.Queue = asyncio.Queue(maxsize=2)

        tag = ""   # the [[Tên giọng]] dang hieu luc: giu cho cac cau sau toi khi gap the moi ([[dẫn]] = giong chinh)

        async def synth(sentence: str):
            nonlocal tag
            m = speech.VOICE_TAG.match(sentence)
            if m:
                tag = m[0] if speech.find_voice(m[1]) else ""
            elif tag:
                sentence = tag + sentence
            await ready.put((sentence, await speech.synthesize(sentence, self.cfg.tts_voice)))

        async def produce():
            if hasattr(sentences, "__aiter__"):
                async for sentence in sentences:
                    await synth(sentence)
            else:
                for sentence in sentences:
                    await synth(sentence)
            await ready.put(None)

        producer = asyncio.create_task(produce())
        try:
            while True:
                getter = asyncio.ensure_future(ready.get())
                await asyncio.wait({getter, producer}, return_when=asyncio.FIRST_COMPLETED)
                if not getter.done():
                    getter.cancel()
                    producer.result()   # loi tong hop giong -> nem ra; xong binh thuong thi da co None
                    continue
                item = getter.result()
                if item is None:
                    break
                sentence, pcm = item
                if not started:   # bao loa "dang noi" khi co cau dau tien (khong phai luc LLM con nghi)
                    started = True
                    await self.send_json({"type": "tts", "state": "start"})
                await self.send_json({"type": "tts", "state": "sentence_start",
                                     "text": speech.strip_voice_tags(sentence)})
                await self.stream_pcm(pcm)
        finally:
            producer.cancel()
        if not started:
            await self.send_json({"type": "tts", "state": "start"})
        await self.send_json({"type": "tts", "state": "stop"})
        self.mute_until = time.monotonic() + 0.9
        self.vad.reset()

    async def play_stream(self, name: str, url: str, max_s: int = 1800, headers: dict | None = None, icon: str = "📻"):
        """Phat radio / nhac (URL hoac file trong may): ffmpeg giai ma -> PCM 16k -> Opus, theo nhip thoi gian thuc.
        Dung khi nguoi dung goi loa (abort/detect -> huy task) hoac sau max_s giay."""
        log.info("[%s] Phat %s %s", self.device_id, icon, name)
        net = []
        if url.startswith("http"):
            net = ["-reconnect", "1", "-reconnect_streamed", "1", "-rw_timeout", "15000000"]
            if headers:
                net += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-loglevel", "error", *net, "-i", url, "-t", str(max_s), "-vn", "-af", "volume=0.8",
            "-f", "s16le", "-ar", "16000", "-ac", "1", "-",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        step = FRAME_SAMPLES * 2
        await self.send_json({"type": "tts", "state": "start"})
        await self.send_json({"type": "tts", "state": "sentence_start", "text": f"{icon} {name}"})
        start, sent = time.perf_counter(), 0
        try:
            while True:
                chunk = await proc.stdout.readexactly(step)
                await self.send_audio(self.codec.encode_pcm(chunk)[0])
                sent += 1
                ahead = (sent - 10) * FRAME_MS / 1000 - (time.perf_counter() - start)
                if ahead > 0:
                    await asyncio.sleep(ahead)
        except asyncio.IncompleteReadError:
            pass                                   # het luong / het max_s
        finally:
            if proc.returncode is None:
                proc.kill()
            log.info("[%s] Dung %s sau %ds", self.device_id, name, int(time.perf_counter() - start))
        await self.send_json({"type": "tts", "state": "stop"})
        self.mute_until = time.monotonic() + 0.9
        self.vad.reset()

    async def stream_pcm(self, pcm: bytes):
        """Gui Opus theo nhip thoi gian thuc (gui truoc 5 goi lam dem)."""
        packets = self.codec.encode_pcm(pcm)
        start = time.perf_counter()
        for i, p in enumerate(packets):
            await self.send_audio(p)
            ahead = (i - 5) * FRAME_MS / 1000 - (time.perf_counter() - start)
            if ahead > 0:
                await asyncio.sleep(ahead)
        # cho phat het truoc khi bao cau tiep theo
        remain = len(packets) * FRAME_MS / 1000 - (time.perf_counter() - start)
        if remain > 0:
            await asyncio.sleep(remain)
