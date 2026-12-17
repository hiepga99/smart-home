"""Endpoint tuong thich firmware xiaozhi-esp32:
  POST /xiaozhi/ota/   -> thiet bi goi luc khoi dong, server tra dia chi WebSocket + token
  WS   /xiaozhi/v1/    -> phien hoi thoai giong noi
"""
import logging
import secrets
import time
from datetime import datetime

from fastapi import APIRouter, Request, WebSocket

from ..config import cfg
from .brain import Brain
from .console import registry, settings
from .session import Session

log = logging.getLogger("xiaozhi")
router = APIRouter()
bridge = None   # gan tu main.py


def ws_url_for(request: Request) -> str:
    if cfg.xiaozhi_ws_url:
        return cfg.xiaozhi_ws_url
    scheme = "wss" if (request.headers.get("x-forwarded-proto") or request.url.scheme) == "https" else "ws"
    return f"{scheme}://{request.headers.get('host', request.url.netloc)}/xiaozhi/v1/"


@router.api_route("/xiaozhi/ota/", methods=["GET", "POST"])
async def ota(request: Request):
    body = {}
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            pass
    app = body.get("application", {}) if isinstance(body, dict) else {}
    registry.ota_seen(request.headers.get("device-id", ""), request.client.host if request.client else "",
                      request.headers.get("user-agent", ""), body)
    log.info("OTA tu %s (%s, fw %s)", request.headers.get("device-id"),
             request.headers.get("user-agent"), app.get("version"))
    return {
        # Khong tra "mqtt" -> firmware chon WebSocket
        "websocket": {"url": ws_url_for(request), "token": cfg.xiaozhi_token},
        "server_time": {"timestamp": int(time.time() * 1000),
                        "timezone_offset": int(datetime.now().astimezone().utcoffset().total_seconds() // 60)},
        # Giu nguyen firmware dang chay (url rong = khong cap nhat)
        "firmware": {"version": app.get("version", "0.0.0"), "url": ""},
    }


@router.post("/xiaozhi/ota/activate")
async def activate():
    return {"message": "Device activated", "device_id": 1}


@router.websocket("/xiaozhi/v1/")
async def xiaozhi_ws(ws: WebSocket):
    h = ws.headers
    token = h.get("authorization", "").removeprefix("Bearer ").strip() or ws.query_params.get("token", "")
    if cfg.xiaozhi_token and not secrets.compare_digest(token, cfg.xiaozhi_token):
        log.warning("Tu choi thiet bi %s: sai token", h.get("device-id"))
        await ws.close(code=4401)
        return
    device_id = h.get("device-id") or ws.query_params.get("device-id", "unknown")
    try:
        proto = int(h.get("protocol-version", "1"))
    except ValueError:
        proto = 1
    await ws.accept()
    log.info("Loa XiaoZhi ket noi: %s (protocol v%d)", device_id, proto)
    brain = Brain(bridge, settings)
    brain.device_id = device_id
    registry.session_open(device_id, ws.client.host if ws.client else "", proto)
    try:
        await Session(ws, brain, settings, device_id, proto).run()
    except Exception as e:
        log.info("Phien %s ket thuc: %s", device_id, type(e).__name__)
    finally:
        registry.session_close(device_id)
    log.info("Loa XiaoZhi ngat ket noi: %s", device_id)
