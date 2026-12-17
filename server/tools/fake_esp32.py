"""Gia lap ESP32 relay (den/quat/cua) qua MQTT - de test server khi chua cam board.
Chay:  .venv/bin/python tools/fake_esp32.py
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import certifi  # noqa: E402
import paho.mqtt.client as mqtt  # noqa: E402

from app.config import cfg  # noqa: E402

T = cfg.topic
state = {"light": "off", "fan": "off", "door": "closed", "door_mode": "auto", "rssi": -55, "uptime": 0}
t0 = time.time()


def publish(c):
    state["uptime"] = int(time.time() - t0)
    c.publish(f"{T}/state", json.dumps(state), qos=1, retain=True)


def flip(v):
    return "off" if v == "on" else "on"


def on_connect(c, u, f, rc, p=None):
    print("FAKE ESP32 online, topic", T)
    c.publish(f"{T}/online", "1", qos=1, retain=True)
    c.subscribe(f"{T}/cmd", qos=1)
    publish(c)


def on_message(c, u, msg):
    d = json.loads(msg.payload)
    dev, st = d.get("device"), d.get("state")
    for k in ("light", "fan"):
        if dev in (k, "all"):
            state[k] = flip(state[k]) if st == "toggle" else st if st in ("on", "off") else state[k]
    if dev == "door":
        if st == "auto":
            state["door_mode"] = "auto"
        else:
            state["door_mode"] = "manual"
            state["door"] = "open" if st in ("open", "on") else "closed"
    print("CMD", dev, st, "->", {k: state[k] for k in ("light", "fan", "door", "door_mode")})
    publish(c)


c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fake-esp32-{cfg.home_id}")
if cfg.mqtt_user:
    c.username_pw_set(cfg.mqtt_user, cfg.mqtt_pass)
if cfg.mqtt_tls:
    c.tls_set(ca_certs=certifi.where())
c.will_set(f"{T}/online", "0", qos=1, retain=True)
c.on_connect, c.on_message = on_connect, on_message
c.connect(cfg.mqtt_host, cfg.mqtt_port, 30)
c.loop_start()
while True:          # heartbeat 30s, giong firmware that
    time.sleep(30)
    publish(c)
