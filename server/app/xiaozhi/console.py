"""Console quan ly (giong xiaozhi.me): thiet bi, cau hinh tro ly, lich su hoi thoai, chat thu.

Cau hinh tro ly luu o server/data/settings.json, sua tren web la ap dung ngay cho luot noi tiep theo.
"""
import json
import socket
import time
from collections import deque
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from ..config import cfg

DATA = Path(__file__).resolve().parents[2] / "data"
SETTINGS_FILE = DATA / "settings.json"


@dataclass
class Settings:
    assistant_name: str = cfg.assistant_name
    persona: str = ("Bạn vui vẻ, hay khen ngợi, xưng 'mình' và gọi người dùng là 'bạn'. "
                    "Có thể trò chuyện, kể chuyện, giải đáp kiến thức ngắn gọn.")
    tts_voice: str = "vieneu:Ngọc Huyền"
    ollama_model: str = cfg.ollama_model
    # "sherpa:zipformer-vi" (chuyen tieng Viet, nhanh, khong bia cau) hoac repo Whisper MLX
    whisper_model: str = "sherpa:zipformer-vi"
    tts_speed: str = "1.0"     # toc do doc 0.6 - 1.6 (LLM chinh duoc khi nguoi dung bao "nói nhanh/chậm hơn")
    # "off": tra loi xong 1 cau thi loa ve cho, phai goi wake word lai (hop phong dong nguoi)
    # "on" : tra loi xong loa nghe tiep (tro chuyen lien tuc)
    continuous_chat: str = "off"
    # Cau noi them sau khi lam xong lenh nhanh (bat/tat thiet bi...), nhieu cau cach nhau boi "|" -> chon ngau nhien
    task_quips: str = ""
    quip_rate: float = 0.3     # ti le cau tra loi co cau "tinh cach" (vd doi Starbucks): 0..1
    wake_replies: str = ""     # cau dap ngay khi goi wake word, cach nhau "|"; trong = im lang cho nghe
    # Giong Gemini ("gemini:<Ten>"): the cam xuc dat dau moi cau, vd "[sarcastic] [annoyed]"
    tts_style: str = ""
    # Loc theo do to: muc to cua doan to nhat trong cau (p90 khung 30ms). Nguoi noi sat robo ~0.5-0.65,
    # nguoi noi chuyen xa hon thuong < 0.35. "0" = tat loc
    near_voice: str = "0.35"
    persona_preset: str = ""   # id trong personas.PRESETS; chon -> doi persona/quips/wake/tts_style/quip_rate

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        if SETTINGS_FILE.exists():
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            for f in fields(cls):
                if isinstance(data.get(f.name), str):
                    setattr(s, f.name, data[f.name])
                elif f.name == "quip_rate" and isinstance(data.get(f.name), (int, float)):
                    s.quip_rate = float(data[f.name])
        return s

    def apply_preset(self, preset_id: str) -> bool:
        from .personas import FIELDS, PRESETS
        p = PRESETS.get(preset_id)
        if not p:
            return False
        for k in FIELDS:
            setattr(self, k, p[k])
        self.persona_preset = preset_id
        return True

    def update(self, data: dict):
        if data.get("persona_preset"):
            self.apply_preset(str(data["persona_preset"]))
            data = {k: v for k, v in data.items() if k not in ("persona", "task_quips", "wake_replies", "tts_style", "quip_rate", "persona_preset")}
        if "quip_rate" in data:
            try:
                self.quip_rate = min(1.0, max(0.0, float(data["quip_rate"])))
            except (TypeError, ValueError):
                pass
        if isinstance(data.get("persona"), str) and data["persona"].strip():
            self.persona_preset = ""   # tu sua persona -> khong con dung preset
        for f in fields(self):
            if f.name in ("quip_rate", "persona_preset"):
                continue
            v = data.get(f.name)
            if isinstance(v, str) and v.strip():
                setattr(self, f.name, v.strip()[:4000])
        DATA.mkdir(exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")


class Registry:
    """Thiet bi XiaoZhi da goi OTA / dang ket noi, va lich su hoi thoai gan day."""

    def __init__(self):
        self.devices: dict[str, dict] = {}
        self.turns: deque = deque(maxlen=200)

    def _dev(self, device_id: str) -> dict:
        return self.devices.setdefault(device_id, {
            "device_id": device_id, "online": False, "ip": "", "firmware": "", "board": "",
            "protocol": None, "audio": None, "tools": [], "last_seen": 0, "connected_at": 0, "turns": 0})

    def ota_seen(self, device_id: str, ip: str, user_agent: str, body: dict):
        d = self._dev(device_id or "unknown")
        app = body.get("application", {}) if isinstance(body, dict) else {}
        board = body.get("board", {}) if isinstance(body, dict) else {}
        d.update(ip=ip, firmware=app.get("version", d["firmware"]),
                 board=board.get("type") or (user_agent or "").split("/")[0] or d["board"],
                 last_seen=time.time())

    def session_open(self, device_id: str, ip: str, proto: int):
        self._dev(device_id).update(online=True, ip=ip, protocol=proto,
                                    connected_at=time.time(), last_seen=time.time())

    def session_hello(self, device_id: str, hello: dict):
        self._dev(device_id)["audio"] = hello.get("audio_params")

    def session_close(self, device_id: str):
        self._dev(device_id).update(online=False, last_seen=time.time())

    def set_tools(self, device_id: str, tools: list[dict]):
        self._dev(device_id)["tools"] = [{"name": t["name"], "description": t.get("description", "")}
                                         for t in tools]

    def log_turn(self, device_id: str, user: str, reply: str, asr_s: float = 0, total_s: float = 0):
        self.turns.append({"time": time.time(), "device_id": device_id, "user": user, "reply": reply,
                           "asr_s": round(asr_s, 2), "total_s": round(total_s, 2)})
        if device_id in self.devices:
            self.devices[device_id]["turns"] += 1
            self.devices[device_id]["last_seen"] = time.time()


def lan_ip() -> str:
    """IP LAN cua may chay server (de dien OTA URL cho loa)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


settings = Settings.load()
registry = Registry()
