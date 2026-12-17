"""Gia lap loa XiaoZhi: goi OTA, ket noi WebSocket, "noi" mot cau, luu cau tra loi ra WAV.

  .venv/bin/python tools/xiaozhi_client.py "bật đèn và quạt giúp mình"
  .venv/bin/python tools/xiaozhi_client.py --wav cau_hoi.wav

Cau hoi duoc tao bang edge-tts (giong nam) neu khong dua file WAV.
"""
import argparse
import asyncio
import json
import subprocess
import sys
import time
import wave
from pathlib import Path

import httpx
import numpy as np
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.xiaozhi.audio import FRAME_MS, FRAME_SAMPLES, OpusCodec  # noqa: E402
from app.xiaozhi.speech import near_loudness  # noqa: E402


async def make_question(text: str) -> bytes:
    from app.xiaozhi.speech import synthesize   # co san thu lai + giong du phong
    pcm = await synthesize(text, "vi-VN-NamMinhNeural")
    if not pcm:
        sys.exit("Khong tao duoc cau hoi bang edge-tts (mang/dich vu loi), thu lai sau")
    return pcm


def load_wav(path: str) -> bytes:
    return subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "s16le", "-ar", "16000",
                           "-ac", "1", "pipe:1"], capture_output=True, check=True).stdout


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?", default="bật đèn giúp mình")
    ap.add_argument("--wav")
    ap.add_argument("--server", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default="reply.wav")
    ap.add_argument("--stay", type=float, default=0,
                    help="nghe tiep N giay sau cau tra loi (vd thu radio) roi gui abort")
    a = ap.parse_args()

    headers = {"Device-Id": "aa:bb:cc:dd:ee:ff", "Client-Id": "00000000-0000-4000-8000-000000000001",
               "User-Agent": "fake-xiaozhi/1.0.0", "Content-Type": "application/json"}
    ota = httpx.post(f"{a.server}/xiaozhi/ota/", headers=headers,
                     json={"application": {"version": "1.0.0"}}).json()
    print("OTA ->", json.dumps(ota, ensure_ascii=False))
    ws_cfg = ota["websocket"]

    pcm = load_wav(a.wav) if a.wav else await make_question(a.text)
    # Tang am cho bang nguoi noi sat robo, neu khong server bo qua vi tuong nguoi o xa (near_voice)
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    x = np.clip(x * 0.55 / max(near_loudness(x), 1e-3), -0.98, 0.98)
    pcm = (x * 32767).astype(np.int16).tobytes()
    pcm += b"\x00" * (16000 * 2 * 2)   # 2s im lang de VAD biet da noi xong
    codec = OpusCodec()
    frames = [codec.enc.encode(pcm[i:i + FRAME_SAMPLES * 2], FRAME_SAMPLES)
              for i in range(0, len(pcm) - FRAME_SAMPLES * 2 + 1, FRAME_SAMPLES * 2)]

    hdr = {"Authorization": f"Bearer {ws_cfg['token']}", "Protocol-Version": "1",
           "Device-Id": headers["Device-Id"], "Client-Id": headers["Client-Id"]}
    reply_pcm = bytearray()
    timing = {"sent": 0.0, "first_audio": 0.0}
    async with websockets.connect(ws_cfg["url"], additional_headers=hdr, max_size=None) as ws:
        await ws.send(json.dumps({"type": "hello", "version": 1, "transport": "websocket",
                                  "features": {"mcp": True},
                                  "audio_params": {"format": "opus", "sample_rate": 16000,
                                                   "channels": 1, "frame_duration": 60}}))
        hello = json.loads(await ws.recv())
        sid = hello["session_id"]
        print("HELLO <-", hello)

        async def reader():
            async for m in ws:
                if isinstance(m, bytes):
                    if not timing["first_audio"]:
                        timing["first_audio"] = time.perf_counter()
                    reply_pcm.extend(codec.dec.decode(m, FRAME_SAMPLES))
                    continue
                d = json.loads(m)
                if d["type"] == "mcp":   # gia lap loa co 1 tool am luong
                    p = d["payload"]
                    res = ({"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                            "serverInfo": {"name": "fake", "version": "1"}} if p["method"] == "initialize" else
                           {"tools": [{"name": "self.audio_speaker.set_volume",
                                       "description": "Đặt âm lượng loa (0-100)",
                                       "inputSchema": {"type": "object", "properties": {
                                           "volume": {"type": "integer"}}, "required": ["volume"]}}]}
                           if p["method"] == "tools/list" else
                           {"content": [{"type": "text", "text": "true"}], "isError": False})
                    if p["method"] == "tools/call":
                        print("   MCP tools/call:", p["params"])
                    await ws.send(json.dumps({"session_id": sid, "type": "mcp",
                                              "payload": {"jsonrpc": "2.0", "id": p["id"], "result": res}}))
                    continue
                print("<-", json.dumps(d, ensure_ascii=False))
                if d["type"] == "tts" and d["state"] == "stop":
                    if not a.stay or timing.get("aborted"):
                        return
                    if not timing.get("stay_from"):
                        timing["stay_from"] = time.perf_counter()
                        timing["stay_pcm"] = len(reply_pcm)

        async def stopper():   # --stay: sau N giay gui abort (giong nguoi dung goi loa de dung)
            while not timing.get("stay_from"):
                await asyncio.sleep(0.2)
            await asyncio.sleep(a.stay)
            got = (len(reply_pcm) - timing["stay_pcm"]) / 32000
            print(f"Sau cau tra loi nhan them {got:.1f}s am thanh trong {a.stay:.0f}s -> gui abort")
            timing["aborted"] = True
            await ws.send(json.dumps({"session_id": sid, "type": "abort"}))

        task = asyncio.create_task(reader())
        if a.stay:
            asyncio.create_task(stopper())
        await asyncio.sleep(0.5)
        t0 = time.perf_counter()
        await ws.send(json.dumps({"session_id": sid, "type": "listen", "state": "start", "mode": "auto"}))
        speech_end = t0 + (len(frames) - 2000 // FRAME_MS) * FRAME_MS / 1000   # bo 2s im lang dem cuoi
        for f in frames:
            await ws.send(f)
            await asyncio.sleep(FRAME_MS / 1000)
        await asyncio.wait_for(task, 120)
        if timing["first_audio"]:
            print(f"Do tre: noi xong -> nghe tieng dau tien = {timing['first_audio'] - speech_end:.1f}s "
                  f"(gom ~0.8s VAD cho im lang)")

    with wave.open(a.out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(reply_pcm)
    print(f"Da luu cau tra loi: {a.out} ({len(reply_pcm) / 32000:.1f}s)")


asyncio.run(main())
