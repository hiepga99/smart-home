# Hướng dẫn cài đặt

Làm lần lượt: **server → mạch đèn quạt → robo**. Mỗi phần chạy được rồi mới sang phần sau.

## 1. Server trên máy Mac

```bash
./setup.sh
```

Lệnh này cài các công cụ cần thiết, tạo mã bí mật riêng cho bạn và tải model AI. Chạy lại bao nhiêu lần cũng được, cấu hình đã có không bị ghi đè.

```bash
./run.sh
```

Giữ cửa sổ này mở khi sử dụng, bấm `Ctrl+C` để dừng. Nếu macOS hỏi có cho phép kết nối mạng không thì chọn **Cho phép**, nếu không robo sẽ không kết nối được.

Mở http://localhost:8000/console, nhập mã `WEB_TOKEN` trong `server/.env`, rồi thử ở mục **🎙️ Chat thử**.

> Câu hỏi đầu tiên có thể mất 10–30 giây vì AI phải nạp phần hướng dẫn. Các câu sau nhanh hơn nhiều.

### Chọn bộ não AI

Đổi trong trang quản lý: **🧠 Cấu hình trợ lý → Model LLM**.

| Model | Phù hợp | Cách cài |
|---|---|---|
| `qwen2.5:7b` (mặc định) | Máy 16 GB RAM, miễn phí | `setup.sh` đã tải |
| `qwen3.6:35b-a3b` | Máy từ 48 GB RAM, hiểu tốt hơn, miễn phí | `ollama pull qwen3.6:35b-a3b` (23 GB) |
| Gemini | Máy yếu, hoặc muốn trả lời nhanh. Có thể mất phí, câu hỏi được gửi tới Google | Điền `GEMINI_API_KEY` trong `server/.env`, chạy lại server |

Chỉ dùng Gemini thì cài bằng `./setup.sh --no-model` để khỏi tải model.

### Khóa tùy chọn trong `server/.env`

Để trống thì chỉ thiếu đúng tính năng đó. Sửa xong phải chạy lại server.

| Dòng | Để làm gì |
|---|---|
| `TELEGRAM_TOKEN`, `ALLOWED_CHAT_IDS` | Điều khiển qua Telegram ([phần 4](#4-telegram-tùy-chọn)) |
| `TAVILY_API_KEY` hoặc `BRAVE_API_KEY` | Tìm kiếm web |
| `GEMINI_API_KEY` | AI của Google |
| `ELEVENLABS_API_KEY` | Giọng đọc ElevenLabs |

<a id="chua-co-phan-cung"></a>
### Chưa có phần cứng?

Khi server đang chạy, mở một cửa sổ Terminal khác:

```bash
cd server
.venv/bin/python tools/fake_esp32.py                          # mạch đèn quạt giả, để chạy
.venv/bin/python tools/xiaozhi_client.py "bật đèn giúp mình"  # robo giả (cửa sổ thứ ba)
```

Câu trả lời của robo giả được lưu vào `server/reply.wav`.

## 2. Mạch ESP32 cho đèn và quạt

**Cần:** ESP32 DevKit, 2 LED, 2 điện trở 220Ω, màn hình LCD 1602 loại I2C (tùy chọn). Muốn điều khiển đèn quạt thật thì thay LED bằng module relay.

| Chân ESP32 | Nối tới |
|---|---|
| GPIO 25 | Điện trở → LED đèn → GND |
| GPIO 26 | Điện trở → LED quạt → GND |
| GPIO 16 / 17 | SDA / SCL của LCD |
| 5V, GND | VCC, GND của LCD |

Hình vẽ: [so_do_mach.html](so_do_mach.html).

**Nạp chương trình:**

1. Mở `esp32/smart_home/config.h` (do `setup.sh` tạo), điền `WIFI_SSID` và `WIFI_PASS`. ESP32 chỉ dùng được Wi-Fi **2.4 GHz**. Dòng `HOME_ID` đã khớp với server, không cần sửa.
2. Dùng relay kích mức thấp (đèn sáng ngược với lệnh) thì đổi `RELAY_ACTIVE_LOW` thành `1`.
3. Cắm ESP32 vào máy rồi chạy:

```bash
brew install arduino-cli
arduino-cli config init
arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core update-index
arduino-cli core install esp32:esp32
arduino-cli lib install PubSubClient ArduinoJson "LiquidCrystal I2C"

arduino-cli board list      # xem tên cổng, ví dụ /dev/cu.usbserial-0001
arduino-cli compile --fqbn esp32:esp32:esp32 esp32/smart_home
arduino-cli upload --fqbn esp32:esp32:esp32 -p /dev/cu.usbserial-0001 esp32/smart_home
```

Dùng Arduino IDE cũng được: mở `esp32/smart_home/smart_home.ino`, cài 3 thư viện trên, chọn board **ESP32 Dev Module** rồi bấm Upload.

**Kiểm tra:** LCD hiện `NET:OK`. Mở http://localhost:8000 và bấm nút đèn, LED phải sáng.

Muốn mô phỏng thay vì lắp thật: tạo dự án ESP32 trên [wokwi.com](https://wokwi.com) rồi chép các file trong `wokwi/` vào (dùng `config.h`, không phải `config.example.h`).

## 3. Robo

Robo phải đang chạy firmware tương thích **XiaoZhi**. Không cần nạp lại firmware, chỉ cần cho robo biết Wi-Fi và địa chỉ server.

> **Máy Mac và robo phải ở cùng một mạng Wi-Fi 2.4 GHz.** Wi-Fi khách (guest) ở công ty, quán cà phê thường chặn các máy nhìn thấy nhau nên không dùng được.

### Cách A: qua cáp USB

1. Cắm robo vào Mac bằng cáp USB-C **có truyền dữ liệu**. Nếu macOS hỏi về phụ kiện thì chọn **Cho phép**.
2. Mở trang quản lý → **📶 Cài đặt robo trợ lý (USB)** → **🔍 Đọc robo trợ lý**.
3. Nhập tên và mật khẩu Wi-Fi, giữ nguyên OTA URL, bấm **⚡ Ghi vào robo trợ lý**.

Server tự sao lưu cấu hình cũ trước khi ghi. Cần quay lại thì bấm khôi phục ở cuối trang.

### Cách B: qua Wi-Fi của robo

1. Khi không vào được Wi-Fi cũ, robo tự phát Wi-Fi tên `Xiaozhi-xxxx`. Kết nối điện thoại vào đó và mở http://192.168.4.1.
2. Chọn Wi-Fi cùng mạng với Mac và nhập mật khẩu.
3. Mở **Advanced / 高级选项**, dán **OTA URL** lấy ở mục **🔗 Kết nối robo trợ lý** trên trang quản lý. Lưu và khởi động lại robo.

**Kiểm tra:** gọi câu đánh thức của robo, rồi mở mục **📟 Thiết bị**: robo phải hiện đang kết nối. Câu đánh thức nằm trong firmware nên mỗi loại robo một khác, ví dụ "Hi, Lily" hoặc "你好小智" (nỉ hảo xiao trừ).

> Robo ghi nhớ địa chỉ IP của Mac. Nếu IP đổi thì phải cài lại. Nên vào router đặt IP cố định cho máy Mac (DHCP reservation).

## 4. Telegram (tùy chọn)

Điều khiển đèn quạt từ bất cứ đâu, server ở nhà vẫn phải bật.

1. Nhắn [@BotFather](https://t.me/BotFather) lệnh `/newbot`, chép mã nhận được vào `TELEGRAM_TOKEN` trong `server/.env`.
2. Chạy lại server, gửi `/start` cho bot của bạn. Bot trả về Chat ID.
3. Điền số đó vào `ALLOWED_CHAT_IDS` (nhiều người thì cách nhau dấu phẩy) và chạy lại server.

<a id="dung-broker-rieng"></a>
## 5. Dùng broker riêng (nên làm nếu dùng lâu dài)

1. Tạo tài khoản miễn phí ở [HiveMQ Cloud](https://www.hivemq.com/mqtt-cloud-broker/) hoặc dịch vụ MQTT khác, lấy địa chỉ, tên và mật khẩu.
2. Điền `MQTT_HOST`, `MQTT_USER`, `MQTT_PASS` **giống nhau** ở cả `server/.env` và `esp32/smart_home/config.h`.
3. Nạp lại ESP32 và chạy lại server.

## Cập nhật

```bash
git pull
./setup.sh --no-model
./run.sh
```

Riêng nhạc YouTube hay cần bản mới của công cụ tải:

```bash
server/.venv/bin/python -m pip install -U yt-dlp
```
