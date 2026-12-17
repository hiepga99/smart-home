import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _ids(raw: str) -> set[int]:
    return {int(x) for x in raw.replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()}


@dataclass
class Config:
    mqtt_host: str = os.getenv("MQTT_HOST", "broker.emqx.io")
    mqtt_port: int = int(os.getenv("MQTT_PORT", "8883"))
    mqtt_tls: bool = os.getenv("MQTT_TLS", "1") == "1"
    mqtt_user: str = os.getenv("MQTT_USER", "")
    mqtt_pass: str = os.getenv("MQTT_PASS", "")
    home_id: str = os.getenv("HOME_ID", "home-demo")
    telegram_token: str = os.getenv("TELEGRAM_TOKEN", "")
    allowed_chat_ids: set[int] = field(default_factory=lambda: _ids(os.getenv("ALLOWED_CHAT_IDS", "")))
    web_token: str = os.getenv("WEB_TOKEN", "")
    port: int = int(os.getenv("PORT", "8000"))
    xiaozhi_token: str = os.getenv("XIAOZHI_TOKEN", "")
    xiaozhi_ws_url: str = os.getenv("XIAOZHI_WS_URL", "")
    whisper_model: str = os.getenv("WHISPER_MODEL", "mlx-community/whisper-large-v3-turbo")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen3.6:35b-a3b")
    tts_voice: str = os.getenv("TTS_VOICE", "vi-VN-HoaiMyNeural")
    assistant_name: str = os.getenv("ASSISTANT_NAME", "Tiểu Trí")

    @property
    def topic(self) -> str:
        return f"aiot/{self.home_id}"


cfg = Config()
