# Firmware loa XiaoZhi MZ01-C3-LCD

> Phần này **không bắt buộc** và chỉ dành cho board MZ01-C3-LCD (ESP32-C3 + VB6824). Robo ESP32-S3 không dùng.
> Nạp sai có thể làm board mất tiếng hoặc không khởi động. Hãy sao lưu toàn bộ flash trước.

## Phần cứng (đã xác định bằng dịch ngược firmware gốc v1.8.14)

Loa do hãng "zuowei" làm, dựa trên mã nguồn mở của Doit
([SmartArduino/DOIT_AI](https://github.com/SmartArduino/DOIT_AI), MIT). Chân cắm trùng khớp
board `doit-ai-02-kit-lcd`:

| Bộ phận | GPIO |
|---|---|
| Nút BOOT / tăng âm / giảm âm | 9 / 8 / 7 |
| Chip âm thanh VB6824: UART TX / RX (2 Mbit/s, khung `0x55AA`) | 20 / 10 |
| Màn ST7789 240×240: MOSI / CLK / DC / RST / CS / đèn nền | 1 / 3 / 0 / 2 / 12 / 5 |
| Báo sạc (mức 1 = đang sạc) / đo áp pin (ADC1 kênh 4) / giữ nguồn (mức 1 = giữ) | 21 / 4 / 13 |

Thông số nguồn đọc từ lớp `PowerManager` của hãng: áp tại chân ADC 680 mV = pin đầy, 557 mV = cạn
(atten 12 dB, có hiệu chỉnh); pin ≤ 2% mà không sạc → nhả chân giữ nguồn để tự tắt; không dùng
60 giây → giảm sáng màn hình, 30 phút → tắt máy.

Bảng phân vùng 8 MB của loa trùng `DOIT_AI/partitions/v1/8m.csv`
(nvs 0x9000, otadata 0xd000, model 0x10000, ota_0 0x100000, ota_1 0x480000).

Câu đánh thức "你好小智" nằm trong chip VB6824, firmware không đổi được.

## Cài công cụ

```sh
brew install cmake ninja dfu-util ccache
git clone -b v5.5.1 --depth 1 --recursive --shallow-submodules https://github.com/espressif/esp-idf.git ~/esp/esp-idf
# Python 3.10 của python.org thiếu chứng chỉ SSL -> dùng Python 3.13 của Homebrew
mkdir -p ~/esp/pybin && ln -sf /opt/homebrew/bin/python3.13 ~/esp/pybin/python3
PATH=~/esp/pybin:$PATH ~/esp/esp-idf/install.sh esp32c3
```

Mỗi lần mở terminal mới: `PATH=~/esp/pybin:$PATH . ~/esp/esp-idf/export.sh`

## Firmware riêng: board `mz01-c3-lcd`

Kho này chỉ giữ phần tự viết, trong `mz01-c3-lcd/`. Lấy mã nguồn DOIT_AI (đúng commit `cc183ec`) và ghép
phần đó vào bằng:

```sh
./firmware/setup_mz01.sh
```

Sau đó mở `DOIT_AI/main/boards/mz01-c3-lcd/sdkconfig.defaults.board`, đổi `TEN-MAY-CHU` trong `CONFIG_OTA_URL`
thành tên máy chạy server (xem bằng lệnh `scutil --get LocalHostName`).

Các file nằm trong `DOIT_AI/main/boards/mz01-c3-lcd/`:

- `mz01-c3-lcd.cc`: nút bấm, màn hình, VB6824, giữ nguồn ngay khi khởi động, giảm sáng hoặc tắt khi không dùng.
- `power_manager.h`: báo sạc, mức pin, tự tắt khi pin cạn (viết lại theo thông số của hãng).
- `font_vi_16_4.c`: font Be Vietnam Pro 16 px, đủ chữ tiếng Việt (giấy phép OFL, xem `fonts/`), dùng PuHui
  (chữ Hán, kana) làm font dự phòng để hiện tiếng Trung và tiếng Nhật. Tạo lại bằng `fonts/make_font_vi.sh`.
- `sdkconfig.defaults.board`: ngôn ngữ vi-VN, OTA trỏ về Mac, chặn tự nạp firmware.

Phần đã sửa ngoài thư mục board:

- `main/assets/vi-VN/`: chuỗi giao diện và âm báo tiếng Việt. Tạo lại âm báo bằng
  `server/tools/make_firmware_sounds_vi.py`.
- `main/Kconfig.projbuild`, `main/CMakeLists.txt`: thêm board, ngôn ngữ `LANGUAGE_VI_VN`, tùy chọn
  `DISABLE_FIRMWARE_UPGRADE`.
- `main/ota.cc`: khi bật `DISABLE_FIRMWARE_UPGRADE`, bỏ qua mục `firmware` trong phản hồi OTA,
  kể cả khi có `force`.

OTA mặc định là `http://TEN-MAY-CHU.local:8000/xiaozhi/ota/`. Loa tìm Mac theo tên
mDNS nên không phụ thuộc IP. Mạng chặn multicast hoặc cách ly máy khách thì không dùng được.
Nếu NVS của loa đã có `ota_url` (cài qua trang cấu hình WiFi), firmware dùng giá trị đó trước.

## Biên dịch

```sh
cd firmware/DOIT_AI
idf.py -B build-mz01 -DSDKCONFIG=build-mz01/sdkconfig \
  -DSDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.defaults.esp32c3;main/boards/mz01-c3-lcd/sdkconfig.defaults.board" \
  -DIDF_TARGET=esp32c3 build
```

Kết quả: `build-mz01/xiaozhi.bin`, 3.1 MB (ô OTA còn trống 11%).

Đổi sdkconfig.defaults.board thì xóa `build-mz01/sdkconfig` trước khi build lại.

## Nạp — CHỈ vào ota_1

KHÔNG dùng `idf.py flash` hay lệnh gợi ý cuối bản build: chúng ghi đè bootloader, bảng phân vùng và
vùng `model`. Chỉ ghi app vào ô OTA còn trống bằng `server/tools/flash_firmware_vi.py`
(firmware gốc giữ nguyên ở `ota_0`, quay lại bằng lệnh `rollback`).

## Việc còn lại

1. Nạp thử vào `ota_1` và kiểm tra trên loa: âm thanh, đánh thức, nút bấm, mức pin, tự tắt.
2. Thiết kế màn hình (giờ, thời tiết, trạng thái đèn/quạt, radio).
