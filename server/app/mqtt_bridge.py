"""Cau noi MQTT giua server va ESP32 (paho chay thread rieng, chuyen su kien vao asyncio)."""
import asyncio
import json
import logging
import secrets
import time

import certifi
import paho.mqtt.client as mqtt

from .config import Config

log = logging.getLogger("mqtt")


def expected(device: str, state: str, cur: dict) -> dict:
    """Trang thai ESP32 phai bao ve sau khi lam lenh (de xac nhan)."""
    def flip(v):
        return "off" if v == "on" else "on"
    if device in ("light", "fan"):
        return {device: flip(cur.get(device)) if state == "toggle" else state}
    if device == "all":
        return {"light": state, "fan": state} if state in ("on", "off") else {}
    if device == "door":
        if state == "auto":
            return {"door_mode": "auto"}
        return {"door": "open" if state == "open" else "closed"}
    return {}


class MqttBridge:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.state: dict = {}
        self.online = False
        self.connected = False
        self.updated_at = 0.0
        self._loop: asyncio.AbstractEventLoop | None = None
        self._listeners: set[asyncio.Queue] = set()

        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                        client_id=f"server-{cfg.home_id}-{secrets.token_hex(3)}")
        if cfg.mqtt_user:
            c.username_pw_set(cfg.mqtt_user, cfg.mqtt_pass)
        if cfg.mqtt_tls:
            c.tls_set(ca_certs=certifi.where())
        c.on_connect = self._on_connect
        c.on_disconnect = self._on_disconnect
        c.on_message = self._on_message
        c.reconnect_delay_set(1, 30)
        self.client = c

    # ---------- vong doi
    def start(self, loop: asyncio.AbstractEventLoop):
        self._loop = loop
        self.client.connect_async(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=30)
        self.client.loop_start()

    def stop(self):
        self.client.loop_stop()
        self.client.disconnect()

    # ---------- callback (thread paho)
    def _on_connect(self, client, userdata, flags, rc, props=None):
        self.connected = not rc.is_failure
        log.info("MQTT connect %s -> %s", self.cfg.mqtt_host, rc)
        if self.connected:
            client.subscribe(f"{self.cfg.topic}/state", qos=1)
            client.subscribe(f"{self.cfg.topic}/online", qos=1)
            self.send("ping", "")   # hoi ESP32 trang thai moi nhat
        self._notify()

    def _on_disconnect(self, client, userdata, flags, rc, props=None):
        self.connected = False
        log.warning("MQTT mat ket noi: %s", rc)
        self._notify()

    def _on_message(self, client, userdata, msg):
        payload = msg.payload.decode(errors="ignore")
        if msg.topic.endswith("/online"):
            self.online = payload == "1"
        elif msg.topic.endswith("/state"):
            try:
                self.state = json.loads(payload)
                self.online = True
                self.updated_at = time.time()
            except json.JSONDecodeError:
                return
        self._notify()

    def _notify(self):
        if not self._loop:
            return
        snap = self.snapshot()
        for q in list(self._listeners):
            self._loop.call_soon_threadsafe(q.put_nowait, snap)

    # ---------- API cho bot / web
    STALE_S = 75   # board C3 (XiaoZhi) khong co LWT -> coi la offline neu im lang qua 75s

    def is_online(self) -> bool:
        if not self.online:
            return False
        return not self.updated_at or time.time() - self.updated_at < self.STALE_S

    def snapshot(self) -> dict:
        return {"state": self.state, "online": self.is_online(),
                "broker": self.connected, "updated_at": self.updated_at}

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._listeners.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue):
        self._listeners.discard(q)

    def send(self, device: str, state: str):
        body = json.dumps({"device": device, "state": state})
        self.client.publish(f"{self.cfg.topic}/cmd", body, qos=1)

    async def command(self, device: str, state: str, timeout: float = 5.0) -> bool:
        """Gui lenh va doi ESP32 bao lai trang thai khop. True = da xac nhan."""
        want = expected(device, state, self.state)
        q = self.subscribe()
        try:
            self.send(device, state)
            if not want:
                return True
            end = asyncio.get_running_loop().time() + timeout
            while True:
                if all(self.state.get(k) == v for k, v in want.items()):
                    return True
                left = end - asyncio.get_running_loop().time()
                if left <= 0:
                    return False
                try:
                    await asyncio.wait_for(q.get(), left)
                except asyncio.TimeoutError:
                    return False
        finally:
            self.unsubscribe(q)
