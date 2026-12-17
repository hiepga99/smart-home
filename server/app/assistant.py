"""Tro ly: nhan cau noi/van ban -> ra lenh -> tra loi tieng Viet. Dung chung cho Telegram va Web."""
import asyncio

from . import intents
from .mqtt_bridge import MqttBridge

ON_OFF = {"on": "BẬT", "off": "TẮT"}


def status_text(b: MqttBridge) -> str:
    if not b.connected:
        return "⚠️ Server chưa kết nối được MQTT broker."
    if not b.is_online():
        return "🔌 ESP32 đang offline (mất điện hoặc mất WiFi)."
    s = b.state
    lines = [f"💡 Đèn: {ON_OFF.get(s.get('light'), '?')}",
             f"🌀 Quạt: {ON_OFF.get(s.get('fan'), '?')}"]
    if "door" in s:   # board co module cua PIR
        door = "mở" if s["door"] == "open" else "đóng"
        mode = "tự động (PIR)" if s.get("door_mode") == "auto" else "điều khiển tay"
        lines.append(f"🚪 Cửa: {door} — {mode}")
    lines.append(f"📶 WiFi: {s.get('rssi', '?')} dBm")
    return "\n".join(lines)


async def run_command(b: MqttBridge, device: str, state: str) -> str:
    label = intents.describe(device, state)
    if device == "door" and b.is_online() and "door" not in b.state:
        return "🚪 Nhà này chưa lắp module cửa."
    if not b.is_online():
        b.send(device, state)
        return f"⏳ {label}: đã gửi nhưng ESP32 đang offline."
    ok = await b.command(device, state)
    return f"✅ {label}" if ok else f"⚠️ {label}: ESP32 chưa xác nhận."


async def handle_text(b: MqttBridge, text: str) -> str:
    it = intents.parse(text)
    if it.commands:
        replies = await asyncio.gather(*(run_command(b, d, s) for d, s in it.commands))
        return "\n".join(replies)
    if it.status:
        return status_text(b)
    return ("🤔 Mình chưa hiểu. Thử: “bật đèn”, “tắt quạt”, “bật đèn và quạt”, "
            "“tắt hết”, “mở cửa”, “cửa tự động”, “trạng thái”.")
