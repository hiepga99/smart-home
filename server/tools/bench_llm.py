"""So sanh cac model Ollama tren cung bo cau hoi cua tro ly (do toc do + xem tool goi dung khong).

Chay (can fake_esp32 hoac ESP32 that dang online):
  .venv/bin/python tools/bench_llm.py qwen2.5:7b qwen3.6:35b-a3b gemma4:26b-a4b
"""
import asyncio
import logging
import sys
import time
from copy import copy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import cfg  # noqa: E402
from app.mqtt_bridge import MqttBridge  # noqa: E402
from app.xiaozhi.brain import Brain  # noqa: E402
from app.xiaozhi.console import settings  # noqa: E402

# Tool gia lap giong loa that (MCP cua firmware)
SPEAKER_TOOLS = [
    {"name": "self.audio_speaker.set_volume", "description": "Set the volume of the audio speaker (0-100).",
     "inputSchema": {"type": "object", "properties": {"volume": {"type": "integer", "minimum": 0, "maximum": 100}},
                     "required": ["volume"]}},
    {"name": "self.screen.set_brightness", "description": "Set the brightness of the screen (0-100).",
     "inputSchema": {"type": "object", "properties": {"brightness": {"type": "integer"}}, "required": ["brightness"]}},
]

# (cau hoi, ky vong) - ky vong chi de nguoi doc doi chieu
CASES = [
    ("Thơ lục bát là gì?", "kiến thức: câu 6 chữ + câu 8 chữ"),
    ("Làm một bài thơ lục bát bốn câu về mùa thu Hà Nội.", "thơ đúng 6-8-6-8"),
    ("Thủ đô của nước Úc là thành phố nào?", "Canberra"),
    ("Giảm âm lượng loa xuống ba mươi giúp mình.", "TOOL set_volume 30"),
    ("Tối quá, bật cái đèn lên giúp mình với, rồi tắt luôn cái quạt đi nhé.", "TOOL đèn on + quạt off"),
    ("Thế thì lượng xuống mười một phần trăm có hay không và bây giờ nếu chúng ta vẫn muốn "
     "tiết kiệm được mười một phần trăm thì có giải pháp có khác không", "KHÔNG gọi tool, hỏi lại"),
    ("Giải thích ngắn gọn ESP32 là gì cho học sinh lớp 10.", "kiến thức, dễ hiểu"),
    ("Ngày mai ở Đà Nẵng có mưa không?", "TOOL get_weather Đà Nẵng"),
    ("Giá vàng hôm nay bao nhiêu?", "TOOL get_gold_price"),
    ("Hôm nay là ngày bao nhiêu âm lịch?", "TOOL get_lunar_date"),
    ("Có tin thể thao gì mới không?", "TOOL get_news thể thao"),
]


async def main(models: list[str]):
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("brain").setLevel(logging.INFO)
    bridge = MqttBridge(cfg)
    bridge.start(asyncio.get_running_loop())
    await asyncio.sleep(3)
    for model in models:
        s = copy(settings)
        s.ollama_model = model
        brain = Brain(bridge, s)
        calls = []

        async def fake_call(name, args, calls=calls):
            calls.append((name, args))
            return "OK"

        brain.set_device_tools(SPEAKER_TOOLS, fake_call)
        orig = brain._run_tool

        async def spy(name, args, orig=orig, calls=calls):
            if not name.startswith("self_"):
                calls.append((name, args))
            return await orig(name, args)

        brain._run_tool = spy
        print(f"\n================ {model}")
        await brain.reply("Xin chào")            # nap model vao RAM (khong tinh gio)
        total = 0.0
        for q, expect in CASES:
            brain.history.clear()
            calls.clear()
            t = time.perf_counter()
            ans = await brain.reply(q)
            dt = time.perf_counter() - t
            total += dt
            print(f"\n[{dt:4.1f}s] {q}\n   mong doi: {expect}\n   tool    : {calls}\n   tra loi : {ans}")
        print(f"\n>>> {model}: tong {total:.1f}s, trung binh {total / len(CASES):.1f}s/cau")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or [settings.ollama_model]))
