"""Server Smart Home: MQTT bridge + Telegram bot + Web dashboard (co dieu khien giong noi).

Chay:  uvicorn app.main:api --host 0.0.0.0 --port 8000
"""
import asyncio
import re
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import telegram_bot
from .assistant import handle_text, run_command, status_text
from .config import cfg
from .mqtt_bridge import MqttBridge
from .xiaozhi import routes as xiaozhi
from .xiaozhi import speech
from .xiaozhi.brain import Brain
from .xiaozhi.console import lan_ip, registry, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("server")

bridge = MqttBridge(cfg)
xiaozhi.bridge = bridge


async def _warm_llm():
    """Nap san model LLM vao RAM (va giu mai) de cau hoi dau tien khong phai cho ~7s."""
    import ollama
    from .xiaozhi import gemini
    if gemini.is_gemini(settings.ollama_model):
        logging.getLogger("brain").info("LLM qua API: %s", settings.ollama_model)
        return
    try:
        await ollama.AsyncClient().generate(model=settings.ollama_model, prompt="", keep_alive=-1)
        logging.getLogger("brain").info("LLM san sang: %s", settings.ollama_model)
    except Exception as e:
        logging.getLogger("brain").warning("Khong nap san duoc LLM: %s", e)


@asynccontextmanager
async def lifespan(_: FastAPI):
    bridge.start(asyncio.get_running_loop())
    # Tai san Whisper o nen de cau noi dau tien khong phai cho
    asyncio.get_running_loop().run_in_executor(None, speech.warmup, settings.whisper_model)
    if settings.tts_voice.startswith("vieneu:"):
        asyncio.get_running_loop().run_in_executor(None, speech.vieneu_load)
    asyncio.create_task(_warm_llm())
    tg = None
    if cfg.telegram_token:
        tg = telegram_bot.build(cfg, bridge)
        await tg.initialize()
        await tg.start()
        await tg.updater.start_polling(drop_pending_updates=True)
        log.info("Telegram bot dang chay. Chat ID duoc phep: %s", cfg.allowed_chat_ids or "(chua co)")
    else:
        log.warning("Chua co TELEGRAM_TOKEN -> chi chay web dashboard")
    if not cfg.web_token:
        log.warning("WEB_TOKEN trong -> web KHONG co mat khau!")
    yield
    if tg:
        await tg.updater.stop()
        await tg.stop()
        await tg.shutdown()
    bridge.stop()


api = FastAPI(title="Smart Home AIoT", lifespan=lifespan)
api.include_router(xiaozhi.router)
STATIC = Path(__file__).parent / "static"
api.mount("/static", StaticFiles(directory=STATIC), name="static")   # three.js, ban do 3D


def check_token(token: str) -> bool:
    return not cfg.web_token or secrets.compare_digest(token or "", cfg.web_token)


def auth(x_token: str = Header(default="")):
    if not check_token(x_token):
        raise HTTPException(401, "Sai token")


class Cmd(BaseModel):
    device: str
    state: str


class Text(BaseModel):
    text: str


@api.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@api.get("/api/state", dependencies=[Depends(auth)])
def get_state():
    return bridge.snapshot() | {"summary": status_text(bridge)}


@api.post("/api/cmd", dependencies=[Depends(auth)])
async def post_cmd(c: Cmd):
    if c.device not in {"light", "fan", "all", "door"}:
        raise HTTPException(400, "device khong hop le")
    return {"reply": await run_command(bridge, c.device, c.state)}


@api.post("/api/text", dependencies=[Depends(auth)])
async def post_text(t: Text):
    return {"reply": await handle_text(bridge, t.text)}


# ===================== CONSOLE (giong xiaozhi.me) =====================
console_brain = Brain(bridge, settings)   # dung cho o "chat thu" tren web


@api.get("/console")
def console_page():
    return FileResponse(STATIC / "console.html")


async def ollama_models() -> list[str]:
    """Model chon duoc tren Console: Gemini (API, neu co khoa) + cac model Ollama tren Mac."""
    from .xiaozhi import gemini
    api = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.5-flash"] if gemini.api_key() else []
    try:
        import ollama
        r = await ollama.AsyncClient().list()
        return api + [m.model for m in r.models]
    except Exception:
        return api


@api.get("/api/console/overview", dependencies=[Depends(auth)])
async def console_overview():
    base = f"http://{lan_ip()}:{cfg.port}"
    return {
        "ota_url": f"{base}/xiaozhi/ota/",
        "ws_url": cfg.xiaozhi_ws_url or f"ws://{lan_ip()}:{cfg.port}/xiaozhi/v1/",
        "devices": sorted(registry.devices.values(), key=lambda d: -d["last_seen"]),
        "settings": settings.__dict__,
        "personas": __import__("app.xiaozhi.personas", fromlist=["public_list"]).public_list(),
        "voices": speech.VOICES_VI,
        "voice_labels": {v: speech.voice_label(v) for v in speech.VOICES_VI},
        "models": await ollama_models(),
        "home": bridge.snapshot() | {"summary": status_text(bridge)},
        "mqtt": {"host": cfg.mqtt_host, "topic": cfg.topic},
        "telegram": bool(cfg.telegram_token),
    }


@api.get("/api/console/turns", dependencies=[Depends(auth)])
def console_turns():
    return list(registry.turns)[-100:][::-1]


@api.put("/api/console/settings", dependencies=[Depends(auth)])
def console_settings(data: dict):
    settings.update(data)
    return settings.__dict__


@api.post("/api/console/chat", dependencies=[Depends(auth)])
async def console_chat(t: Text):
    import base64
    import io
    import time as _t
    import wave
    t0 = _t.perf_counter()
    reply = speech.clean_for_speech(await console_brain.reply(t.text))
    total = _t.perf_counter() - t0
    registry.log_turn("web-console", t.text, reply, 0, total)
    pcm = await speech.synthesize(reply, settings.tts_voice) if reply else b""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
    return {"reply": reply, "seconds": round(total, 2),
            "audio": base64.b64encode(buf.getvalue()).decode() if pcm else None}


@api.post("/api/console/chat/reset", dependencies=[Depends(auth)])
def console_chat_reset():
    console_brain.history.clear()
    return {"ok": True}


class DeviceTool(BaseModel):
    device_id: str
    name: str
    arguments: dict = {}


@api.post("/api/console/device-tool", dependencies=[Depends(auth)])
async def console_device_tool(t: DeviceTool):
    """Goi truc tiep mot tool MCP cua robo dang ket noi (de kiem tra phan cung)."""
    from .xiaozhi import reminders
    if t.name in Brain.BLOCKED_TOOLS:
        raise HTTPException(403, "Lệnh này bị chặn để bảo vệ firmware của robo.")
    session = reminders._sessions.get(t.device_id)
    if session is None:
        raise HTTPException(409, "Robo chưa mở kênh kết nối. Hãy gọi từ đánh thức trước.")
    try:
        return {"result": await session.call_device_tool(t.name, t.arguments)}
    except asyncio.TimeoutError:
        raise HTTPException(504, "Robo không trả lời.")


# ---------- Cai dat loa qua USB (nhap WiFi tren web, ghi vao loa)
from .xiaozhi import usb_provision as usb  # noqa: E402


class UsbProvision(BaseModel):
    ssid: str
    password: str = ""
    ota_url: str
    drop_official: bool = True
    only_this_wifi: bool = True   # quen cac WiFi cu de loa khong tu nhay sang mang khac


def _usb_call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except usb.ProvisionError as e:
        raise HTTPException(400, str(e))
    except Exception as e:   # loi serial/esptool
        log.exception("USB")
        raise HTTPException(500, f"{type(e).__name__}: {e}")


@api.get("/api/console/usb", dependencies=[Depends(auth)])
async def usb_info():
    return await asyncio.to_thread(_usb_call, usb.device_info)


@api.post("/api/console/usb/provision", dependencies=[Depends(auth)])
async def usb_provision_ep(b: UsbProvision):
    ws_url = re.sub(r"^http", "ws", b.ota_url.split("/xiaozhi/")[0]) + "/xiaozhi/v1/"
    import time as _t
    t0 = _t.time()
    r = await asyncio.to_thread(_usb_call, usb.provision, b.ssid.strip(), b.password, b.ota_url.strip(),
                                ws_url, cfg.xiaozhi_token, b.drop_official, b.only_this_wifi)
    # Bang chung chac chan nhat: loa da goi OTA toi chinh server nay sau khi ghi
    r["status"]["ota_checked"] = any(d["last_seen"] > t0 and re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", d["device_id"].lower())
                                     for d in registry.devices.values())
    return r


@api.get("/api/console/usb/backups", dependencies=[Depends(auth)])
def usb_backups():
    return usb.list_backups()


@api.post("/api/console/usb/restore", dependencies=[Depends(auth)])
async def usb_restore(data: dict):
    return await asyncio.to_thread(_usb_call, usb.restore, str(data.get("name", "")))


@api.websocket("/ws")
async def ws(sock: WebSocket, token: str = ""):
    if not check_token(token):
        await sock.close(code=4401)
        return
    await sock.accept()
    q = bridge.subscribe()
    try:
        await sock.send_json(bridge.snapshot())
        while True:
            await sock.send_json(await q.get())
    except (WebSocketDisconnect, RuntimeError):
        pass  # trinh duyet da dong
    finally:
        bridge.unsubscribe(q)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(api, host="0.0.0.0", port=cfg.port)
