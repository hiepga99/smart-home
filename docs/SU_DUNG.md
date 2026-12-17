# Hướng dẫn sử dụng

## Mỗi lần dùng

1. Cho Mac vào đúng Wi-Fi đã cài cho robo.
2. Chạy `./run.sh`.
3. Bật robo, gọi câu đánh thức, đợi robo đáp rồi nói yêu cầu.

Nói cách robo khoảng dưới 1 mét và rõ tiếng. Muốn ngắt khi robo đang nói hoặc phát nhạc thì gọi lại câu đánh thức.

## Nói gì với robo

| Việc | Ví dụ |
|---|---|
| Đèn, quạt | "Bật đèn", "Tắt quạt", "Bật đèn và quạt", "Tắt hết", "Nhà đang thế nào" |
| Nhạc, đài | "Mở bài Lạc Trôi", "Bài khác", "Mở đài VOV1" |
| Nhảy múa (robo có bánh xe) | "Nhảy đi", "Nhảy xoay tròn", "Nhảy zíc zắc", "Nhảy ăn mừng", "Nhảy theo nhạc", "Quẩy lên", "Dừng nhảy" |
| Tin tức, tra cứu | "Thời tiết Đà Nẵng", "Tin mới nhất", "Giá vàng hôm nay", "Tỷ giá đô la", "Kết quả xổ số" |
| Nhắc việc | "Nhắc tôi tắt bếp sau 10 phút", "Báo thức 6 giờ sáng mai", "Hủy hết lời nhắc" |
| Lịch, tính toán | "Hôm nay bao nhiêu âm", "Còn mấy ngày đến Tết", "Một nghìn hai trăm nhân 56" |
| Giải trí | "Kể chuyện cười", "Đếm cừu", "Đọc số pi", "Tung đồng xu" |
| Đổi robo | "Đổi giọng miền Nam", "Nói chậm lại", "Từ giờ tên em là Bông", "Đổi nhân vật sang quản gia" |
| Ngoại ngữ | "Nói tiếng Anh đi" (có Anh, Trung, Nhật, Thái) |

⚠️ **Robo có bánh xe thì đặt dưới sàn và rút cáp USB trước khi bảo nhảy.** Robo không tự tránh mép bàn.

**Nhạc:** robo tìm trong thư mục `server/data/music/` trước, không có mới tìm trên YouTube. YouTube đôi khi chặn, nên khi cần chắc chắn (ví dụ thuyết trình) hãy chép sẵn file MP3 vào đó.

## Trang quản lý: http://localhost:8000/console

| Mục | Dùng để |
|---|---|
| 📊 Tổng quan | Xem robo, ESP32 và AI có đang hoạt động không |
| 🏠 Bản đồ 3D | Xem và bấm bật tắt đèn quạt trên mô hình ngôi nhà |
| 📟 Thiết bị | Xem robo đang kết nối |
| 📶 Cài đặt robo trợ lý (USB) | Đổi Wi-Fi, địa chỉ server cho robo |
| 🔗 Kết nối robo trợ lý | Lấy OTA URL để cài robo không cần cáp |
| 🧠 Cấu hình trợ lý | Đổi tên, tính cách, giọng đọc, tốc độ, model AI. Có tác dụng ngay |
| 💬 Lịch sử | Xem robo đã nghe và trả lời gì |
| 🎙️ Chat thử | Nói chuyện trên web, không cần robo |

Bảng nút bấm đơn giản cho điện thoại: `http://<IP-máy-Mac>:8000` (điện thoại cùng Wi-Fi).

**Hội thoại liên tục** (trong Cấu hình trợ lý): *Bật* thì robo nghe tiếp sau khi trả lời. *Tắt* thì mỗi câu phải gọi lại, hợp với chỗ đông người.

## Telegram

Gửi `/start` để hiện nút bấm, gõ "bật đèn", hoặc gửi tin nhắn thoại (Google chuyển thành chữ).

## Xử lý sự cố

Xem mục **📊 Tổng quan** và cửa sổ đang chạy server trước, phần lớn lỗi hiện ở đó.

| Hiện tượng | Cách xử lý |
|---|---|
| `Cong 8000 dang co chuong trinh khac dung` | Server đã chạy ở cửa sổ khác. Dừng cửa sổ đó, hoặc đổi `PORT` trong `server/.env` |
| Trang web báo sai mã | Chép lại `WEB_TOKEN` trong `server/.env` |
| Robo không kết nối | Kiểm tra Mac và robo cùng Wi-Fi, tường lửa macOS cho phép Python. So IP ở mục **🔗 Kết nối robo trợ lý** với lúc cài: nếu đã đổi thì cài lại robo |
| Không đọc được robo qua USB | Đổi cáp có truyền dữ liệu, mở khóa máy rồi cắm lại, chọn Cho phép khi macOS hỏi |
| Robo nghe nhưng không trả lời | Nói gần và to hơn, hoặc giảm **Lọc theo độ to** trong Cấu hình trợ lý |
| Robo tự trả lời người xung quanh | Tăng **Lọc theo độ to**, tắt **Hội thoại liên tục** |
| Robo hay nghe sai | Xem câu robo nghe được ở mục **💬 Lịch sử** |
| Báo "ESP32 đang offline" | Kiểm tra nguồn, Wi-Fi 2.4 GHz, và `HOME_ID` phải giống nhau ở `server/.env` và `config.h` |
| ESP32 hiện `NET:--` | Mở Serial Monitor tốc độ 115200. `WiFi: CHUA` là sai tên hoặc mật khẩu Wi-Fi. `loi rc=-2` là chưa tới được broker, đợi vài lần thử lại |
| LCD không hiện chữ | Vặn biến trở phía sau. Vẫn không được thì đổi `0x27` thành `0x3F` trong `smart_home.ino` |
| Đèn sáng ngược với lệnh | Đổi `RELAY_ACTIVE_LOW` trong `config.h` rồi nạp lại |
| "YouTube đang chặn" | Đợi vài phút, cập nhật `yt-dlp` (xem cuối [hướng dẫn cài đặt](CAI_DAT.md#cập-nhật)), hoặc dùng file MP3 |
| Trả lời rất chậm | Đổi model nhẹ hơn hoặc Gemini, tắt các ứng dụng AI khác đang chạy |
