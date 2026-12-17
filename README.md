# Smart Home AIoT: robo trợ lý tiếng Việt

Nói chuyện với robo để bật tắt đèn, quạt, nghe nhạc, hỏi thời tiết, đặt báo thức hoặc bảo robo nhảy múa. Phần AI chạy trên máy Mac của bạn. Điều khiển được bằng giọng nói, trang web và Telegram.

```
 Robo (ESP32-S3)  ──Wi-Fi / WebSocket──►  Máy Mac (server)  ──Internet / MQTT──►  ESP32 đèn, quạt
 micro, loa, màn hình, bánh xe            nghe → hiểu → nói                       LED hoặc relay, LCD
```

## Cần có gì

| | Bắt buộc? | Ghi chú |
|---|---|---|
| Máy Mac chip Apple (M1 trở lên), đã có [Homebrew](https://brew.sh) | Có | RAM từ 16 GB, trống khoảng 15 GB ổ cứng. Windows và Linux chưa hỗ trợ |
| Mạch ESP32 cho đèn, quạt | Không | Chưa có thì dùng [mạch giả lập](docs/CAI_DAT.md#chua-co-phan-cung) |
| Robo chạy firmware tương thích XiaoZhi | Không | Đã dùng với robo ESP32-S3 (VuiTV) và loa MZ01-C3. Chưa có thì trò chuyện trên trang web |

## Cài nhanh

```bash
git clone https://github.com/hiepga99/smart-home.git
cd smart-home
./setup.sh      # cài công cụ, thư viện, tải model AI (~4,7 GB)
./run.sh        # chạy server
```

Lần chạy đầu server còn tải thêm model nghe và nói (vài GB), nên phải đợi vài phút.

Mở http://localhost:8000/console và nhập mã đăng nhập, xem bằng lệnh:

```bash
grep WEB_TOKEN server/.env
```

Vào mục **🎙️ Chat thử**, gõ "một năm có bao nhiêu tháng". Robo trả lời được là server đã chạy.

## Tài liệu

1. [**Hướng dẫn cài đặt**](docs/CAI_DAT.md): server, mạch đèn quạt, robo, Telegram
2. [**Hướng dẫn sử dụng**](docs/SU_DUNG.md): các câu lệnh, trang quản lý, xử lý sự cố
3. Sơ đồ (tải về rồi mở bằng trình duyệt): [hệ thống](docs/so-do-he-thong.html), [mạch đèn quạt](docs/so_do_mach.html), [mạch robo](docs/so_do_mach_robo.html)
4. [Firmware riêng cho loa MZ01-C3](firmware/README.md): nâng cao, không bắt buộc

## Trong kho có gì

```
setup.sh, run.sh     cài đặt và chạy server
server/app/          server: web, MQTT, Telegram
server/app/xiaozhi/  robo: nghe, hiểu, nói, nhạc, nhảy, nhắc việc
server/tools/        công cụ thử nghiệm (mạch giả, robo giả)
server/tests/        kiểm thử tự động
esp32/smart_home/    chương trình cho mạch ESP32 đèn, quạt
wokwi/               mô phỏng mạch ESP32 trên wokwi.com
firmware/            firmware riêng cho loa MZ01-C3
docs/                tài liệu và sơ đồ
```

## Bảo mật

- `server/.env`, `esp32/smart_home/config.h` và `server/data/` chứa mật khẩu và dữ liệu riêng. Git đã bỏ qua chúng, **đừng đưa lên mạng**.
- Server lưu tối đa 300 câu ghi âm gần nhất trong `server/data/recordings/` để kiểm tra lỗi nghe. Xóa thư mục này lúc nào cũng được.
- Mặc định lệnh đèn quạt đi qua máy chủ MQTT công cộng `broker.emqx.io`: ai biết `HOME_ID` là điều khiển được. Dùng lâu dài thì nên chuyển sang [broker riêng](docs/CAI_DAT.md#dung-broker-rieng).
- Đèn, quạt 220V: chỉ đóng ngắt qua relay và nhờ người biết về điện lắp.

## Giấy phép

Mã nguồn theo giấy phép [MIT](LICENSE): được dùng, sửa và chia sẻ tự do, chỉ cần giữ lại thông báo bản quyền.

Các phần của bên khác giữ giấy phép riêng: three.js (MIT), font Be Vietnam Pro ([OFL](firmware/fonts/OFL.txt)), [DOIT_AI](https://github.com/SmartArduino/DOIT_AI) (MIT, phần sửa đổi trong `firmware/mz01-c3-lcd/`). Các model AI tải về khi cài có điều khoản của từng nhà phát hành. Đây là đồ án học tập, không liên kết với XiaoZhi, VuiTV hay Doit.
