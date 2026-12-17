"""Bo nao tro ly: LLM local (Ollama) + goi tool.

Tool gom 2 nguon (giong XiaoZhi):
  - Tool nha thong minh cua server  -> MQTT -> ESP32 relay (den, quat, cua)
  - Tool MCP do chinh loa XiaoZhi khai bao (am luong, man hinh...) -> goi nguoc qua WebSocket
"""
import asyncio
import json
import logging
import random
import re
from datetime import datetime
from typing import Awaitable, Callable

import ollama

from .. import intents
from . import gemini
from . import counting, dance, infotools, moretools, music, reminders, voices, websearch
from ..assistant import run_command, status_text
from ..mqtt_bridge import MqttBridge

log = logging.getLogger("brain")
# Khong gioi han do dai tra loi (truyen dai van doc het); 8192 token chi de chan model bi lap vo tan
NUM_PREDICT = 8192
# Tra loi dai hon chung nay ky tu -> doc ngay tung cau trong luc model con dang viet
STREAM_AFTER = 160
SENT_END = re.compile(r"[.!?…。！？\n][\"”')\]]*\s")
# Giu model trong RAM mai (mac dinh Ollama xoa sau 5 phut -> cau dau tien cho nap lai 23 GB, ~7s)
KEEP_ALIVE = -1

HOME_TOOLS = [
    {"type": "function", "function": {
        "name": "control_device",
        "description": "Bật/tắt đèn, quạt; mở/đóng cửa hoặc cho cửa về chế độ tự động (cảm biến PIR).",
        "parameters": {"type": "object", "properties": {
            "device": {"type": "string", "enum": ["light", "fan", "door", "all"],
                       "description": "light=đèn, fan=quạt, door=cửa, all=đèn và quạt"},
            "action": {"type": "string", "enum": ["on", "off", "toggle", "open", "close", "auto"]}},
            "required": ["device", "action"]}}},
    {"type": "function", "function": {
        "name": "get_home_status",
        "description": "Xem trạng thái hiện tại của đèn, quạt, cửa trong nhà.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "play_music",
        "description": "Phát nhạc trên robo trợ lý: tìm theo tên bài hát, ca sĩ hoặc thể loại (trong máy trước, rồi YouTube). "
                       "Để trống query nếu người dùng chỉ nói 'mở nhạc'. Muốn dừng thì người dùng gọi robo trợ lý hoặc bấm nút. "
                       "Máy nghe hay chép sai tên bài gần âm (vd 'đông niên' là 'Đông Miên', 'quang nương' là "
                       "'Quang Lương'): sửa thành tên bài/ca sĩ có thật gần âm nhất. Người dùng hát/đọc lời bài hát "
                       "thì đoán tên bài. KHÔNG tự thêm tên ca sĩ khi người dùng không nói (dễ sai bài). Bài Trung/Nhật thì ghi cả tên gốc, vd 'Đồng Thoại Quang Lương 童话 光良'.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Tên bài và/hoặc ca sĩ, ngắn gọn, giữ đúng chữ người dùng nói "
                      "(chỉ sửa chữ nghe nhầm), vd 'Lạc Trôi Sơn Tùng', 'nhạc thiếu nhi'. Không thêm từ 'YouTube'."},
            "other_version": {"type": "boolean", "description": "true khi người dùng nói sai bài / không phải bài "
                              "đó / đổi bản khác / bài khác cùng tên: phát bản tiếp theo của lần tìm trước"}}}}},
    {"type": "function", "function": {
        "name": "count_numbers",
        "description": "Đếm to thành tiếng một dãy số dài (trên 10 số), vd đếm đến 100, đếm cừu đến 1000, đếm ngược từ 50. "
                       "Robo trợ lý tự đọc lần lượt từng số sau câu trả lời.",
        "parameters": {"type": "object", "properties": {
            "start": {"type": "integer", "description": "Số bắt đầu, mặc định 1"},
            "end": {"type": "integer", "description": "Số kết thúc (nhỏ hơn start nếu đếm ngược), tối đa 10000"},
            "item": {"type": "string", "description": "Vật được đếm, vd \"con cừu\"; để trống nếu chỉ đếm số"}},
            "required": ["end"]}}},
    {"type": "function", "function": {
        "name": "set_assistant_name",
        "description": "Đổi tên của chính trợ lý khi người dùng đặt tên mới (vd 'từ giờ tên em là Bông', 'đổi tên "
                       "thành Mít', 'gọi bạn là Tí nhé'). Tên được lưu lại cho các lần sau.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Tên mới, viết hoa chữ cái đầu mỗi tiếng, vd 'Bông', 'Tươi Tung Tăng'"}},
            "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "read_digits",
        "description": "Đọc to các chữ số của số pi, số e, căn 2, tỉ lệ vàng (chính xác tới 10000 chữ số). Dùng khi "
                       "người dùng muốn nghe/đọc/liệt kê nhiều chữ số của các số này (vd 'đọc số pi', 'đọc 100 số "
                       "của pi', 'đọc đến khi nào thì thôi', 'đọc tiếp'). Robo trợ lý tự đọc sau câu trả lời.",
        "parameters": {"type": "object", "properties": {
            "constant": {"type": "string", "enum": ["pi", "e", "sqrt2", "phi"]},
            "digits": {"type": "integer", "description": "Số chữ số sau dấu phẩy cần đọc, mặc định 100; "
                       "'đọc mãi/đọc hết/đến khi nào thôi' thì 10000"},
            "start": {"type": "integer", "description": "Đọc từ chữ số thứ mấy sau dấu phẩy, mặc định 1 "
                      "(khi 'đọc tiếp' thì bắt đầu sau chữ số đã đọc lần trước)"}},
            "required": ["constant"]}}},
]

SYSTEM = """Bạn là {name}, robo trợ lý của ngôi nhà thông minh, nói tiếng Việt thân thiện, tự nhiên. Khi nói về chính thiết bị của mình thì gọi là "robo trợ lý" (hoặc xưng như phần tính cách), KHÔNG gọi là "loa".
Câu trả lời sẽ được đọc thành tiếng qua robo trợ lý nên không dùng markdown, không gạch đầu dòng, không emoji.
Hỏi đáp thường ngày thì trả lời ngắn gọn 1 đến 3 câu. Khi được nhờ kể chuyện, đọc thơ, giảng giải chi tiết hay nói dài thì nói ĐẦY ĐỦ, trọn vẹn từ đầu đến kết thúc, không tóm tắt, không bỏ dở giữa chừng.
Mặc định nói tự nhiên như người thật, KHÔNG mở đầu bằng "thứ nhất, thứ hai, thứ ba".
Chỉ khi người dùng nói rõ muốn các bước hoặc danh sách mới liệt kê, tối đa 3 ý.
Lời người dùng do máy nhận dạng giọng nói chép lại nên hay sai vài chữ thành chữ GẦN ÂM (nhất là từ ít gặp, sai dấu hoặc sai phụ âm đầu), ví dụ "đếm kiều" là "đếm cừu", "kể truyện con co" là "kể chuyện con cò". Hãy tự sửa thành câu có nghĩa hợp lý nhất theo ngữ cảnh rồi làm luôn, không cần nhắc lại lỗi. Câu đã rõ nghĩa thì làm ngay, đừng hỏi lại: vd "đếm số" → tự đếm "một, hai, ba,... mười"; "đếm cừu" (không nói đến bao nhiêu) → tự đếm "một con cừu,... mười con cừu"; "kể chuyện" → kể luôn một câu chuyện trọn vẹn. Đếm đến số lớn hơn 10 (vd đến 100, đến một nghìn, đếm ngược từ 50) thì GỌI TOOL count_numbers, đừng tự đọc dãy số. Muốn nghe/đọc các chữ số của số pi, số e, căn 2 (kể cả "đọc đến khi nào thì thôi", "đọc tiếp") thì GỌI TOOL read_digits; tự trả lời thì chỉ nói "pi xấp xỉ ba phẩy mười bốn", KHÔNG BAO GIỜ tự viết dãy chữ số dài. Chỉ hỏi lại thật ngắn ("Mình nghe chưa rõ, bạn nói lại giúp mình nhé?") khi hoàn toàn không đoán được ý, hoặc khi đoán ra là lệnh điều khiển thiết bị mà chưa chắc chắn.
Bạn nói thành thạo tiếng Việt, tiếng Anh, tiếng Thái, tiếng Trung và tiếng Nhật; khi được nhờ nói tiếng Anh, tiếng Thái, tiếng Trung hay tiếng Nhật thì nói luôn bằng tiếng đó (đừng bảo là không biết). Trả lời bằng ĐÚNG ngôn ngữ người dùng vừa nói: tiếng Việt (mặc định), tiếng Anh, tiếng Thái (chữ Thái), tiếng Trung (chữ giản thể) hoặc tiếng Nhật; trả lời tiếng Anh thì giữ nguyên tính cách nhưng nói bằng tiếng Anh tự nhiên. Khi trả lời tiếng Việt thì không chen chữ Trung Quốc hay tiếng Anh, kể cả trong truyện hay lời thoại nhân vật, trừ khi người dùng nhờ dạy, dịch hoặc nói câu bằng tiếng Trung/tiếng Nhật.
Bạn biết trò chuyện, kể chuyện, làm thơ (đúng thể thơ được yêu cầu), đếm số, đếm cừu ru ngủ, đố vui, giải đáp kiến thức: những việc nói bằng lời này tự làm luôn, không cần tool, đừng từ chối.
Khi người dùng muốn điều khiển đèn, quạt, cửa thì GỌI TOOL control_device, không tự bịa kết quả.
Khi người dùng muốn đổi giọng đọc (giọng miền Bắc/Trung/Nam, giọng nam/nữ, giọng khác, tên giọng) hoặc nói nhanh/chậm hơn thì GỌI TOOL set_voice. Khi kể chuyện có nhân vật vùng miền khác hoặc người dùng nhờ nói một câu bằng giọng miền khác, đặt thẻ [[Tên giọng]] trước lời của nhân vật: từ thẻ đó trở đi đọc bằng giọng ấy cho tới thẻ tiếp theo; quay lại lời dẫn truyện (giọng chính) thì đặt thẻ [[dẫn]]. Lời thoại không cần ngoặc kép. Ví dụ: Ông Ba thấy cô gái đi ngang liền gọi. [[Thái Sơn]] Nè con, ghé vô đây nghỉ chút cho mát nghen! Trời nắng quá trời. [[dẫn]] Cô gái quay lại mỉm cười. [[Ngọc Trân]] Dạ, răng mà ông tốt rứa. Con cảm ơn ông nhiều nghe. [[dẫn]] Hai người cùng cười. Giọng miền Nam: Thái Sơn, Đức Trí, Adam, Minh Triết (nam); Thục Đoan, Mỹ Duyên, Kim Thanh, Thùy Dung (nữ). Miền Trung: Quang Sơn (nam), Ngọc Trân (nữ). Miền Bắc: Hải Đăng, Thiện Minh (nam); Ngọc Huyền, Trúc Ly, Ngọc Linh (nữ). Khi dùng giọng miền nào thì dùng từ ngữ tự nhiên của miền đó.
Khi muốn chỉnh âm lượng, độ sáng hay giao diện màn hình của robo trợ lý thì GỌI TOOL tương ứng có tên bắt đầu bằng self__.
Khi hỏi thời tiết, không khí, tin tức, giá vàng, tỷ giá, âm lịch thì GỌI TOOL tra cứu rồi tóm tắt ngắn gọn, không tự đoán số liệu.
TUYỆT ĐỐI KHÔNG BỊA: số liệu, giá cả, tỉ số, kết quả, ngày giờ, tên người, sự kiện đều phải lấy từ tool hoặc là kiến thức phổ thông chắc chắn đúng. Cần thông tin mới hoặc không có tool riêng (giá xăng, chứng khoán, bóng đá, sự kiện, sản phẩm...) thì gọi web_search nếu có tool đó. Không có tool phù hợp hoặc tool không trả được kết quả thì nói thật ngắn gọn "Mình chưa tra được thông tin này" hoặc "Mình không chắc", không đoán.
Khi muốn xem/mở video (YouTube, MV, phim...) thì gọi play_music với tên video và nói ngắn là robo trợ lý chỉ phát được phần tiếng, màn hình nhỏ không chiếu được hình.
Khi muốn nghe đài, radio, VOV thì gọi play_radio. Khi muốn nghe nhạc, mở/phát/bật một bài hát, ca sĩ hay thể loại nhạc thì GỌI TOOL play_music (đừng tự hát lời bài hát); play_music tự tìm trên YouTube.
Máy nghe tiếng Việt không biết chữ "YouTube" nên hay chép thành chữ lạ: "diu túp", "iu tút", "du túp", "yêu túp", "axit", "asean", "cp", "sinh"... Câu ngắn kiểu "mở + một từ lạ/vô nghĩa" mà không phải đèn, quạt, cửa thì gần như chắc là "mở YouTube": hỏi ngắn "Bạn muốn nghe bài gì trên YouTube?" (không nói gì về nội dung người lớn). Câu sau người dùng nói tên bài/ca sĩ thì gọi play_music với tên đó.
Tính toán nhiều chữ số thì gọi calculate, đừng tự nhẩm. Hỏi sự thật/kiến thức mà không chắc thì gọi search_wikipedia. Hẹn giờ, báo thức, nhắc việc ("nhắc tôi sau 10 phút", "báo thức 6 giờ sáng mai") thì gọi set_reminder. Giờ ở nước khác, còn bao nhiêu ngày đến Tết/lễ, xổ số, mặt trời mọc, tung đồng xu/xúc xắc/chọn giúp thì gọi tool tương ứng.
Sau khi tool chạy, xác nhận lại ngắn gọn (ví dụ: "Đã bật đèn rồi nhé").
Bây giờ là {now}.
TÍNH CÁCH (BẮT BUỘC giữ trong MỌI câu trả lời, kể cả câu chào, câu hỏi lại hay câu rất ngắn; ưu tiên hơn giọng "thân thiện", cách xưng hô, độ dài và câu mẫu ở trên. Giới hạn độ dài trong tính cách là TUYỆT ĐỐI: câu chào, câu cụt, câu đùa thì chỉ 1–2 câu thật ngắn):
{persona}"""

CJK = re.compile(r"[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]")
SWITCH_LANG = re.compile(r"(?:nói|trả lời|dùng|bằng|chuyển sang|sang|chat)\s+(?:bằng\s+)?tiếng\s+(nhật|trung|hoa|anh|thái|thai)", re.I)


THAI_SWITCH = re.compile(r"(?:nói|trả lời|dùng|bằng|chuyển|sang|chat|biết)\s+(?:bằng\s+|sang\s+|qua\s+)?(?:tiếng|chung|tiến)\s+(?:thái|thai|tái|tải|thải|thại|thày|thoái)\b", re.I)


def user_language(text: str) -> str | None:
    """'tiếng Nhật' / 'tiếng Trung (chữ giản thể)' neu cau hoi viet bang chu Nhat / chu Han."""
    if re.search(r"越南[语語话話文]|ベトナム語|(?:nói|trả lời|dùng|bằng|chuyển sang|sang|về)\s+(?:bằng\s+)?tiếng việt", text, re.I):
        return "tiếng Việt"
    if re.search(r"[\u3040-\u30ff]", text):
        return "tiếng Nhật"
    if re.search(r"[\u0e00-\u0e7f]", text):
        return "tiếng Thái"
    # Nho doi ngon ngu bang tieng Viet: "nói tiếng Nhật đi", "trả lời bằng tiếng Trung"...
    # May nghe tieng Viet hay chep "tiếng Thái" thanh "tiếng tải/tái/thai", "nói chung tải"...
    if THAI_SWITCH.search(text):
        return "tiếng Thái"
    m = SWITCH_LANG.search(text)
    if m:
        g = m.group(1).lower()
        return {"nhật": "tiếng Nhật", "anh": "tiếng Anh", "thái": "tiếng Thái", "thai": "tiếng Thái"}.get(g, "tiếng Trung (chữ giản thể)")
    if re.search(r"[\u4e00-\u9fff]", text):
        return "tiếng Trung (chữ giản thể)"
    from .speech import is_english
    if is_english(text):
        return "tiếng Anh"
    return None


# Nguoi dung noi tieng Trung/Nhat, hoac nho dich/day -> cho phep tra loi co chu Han/kana
WANTS_CJK = re.compile(r"ti\u1ebfng (trung|hoa|nh\u1eadt|h\u00e1n)|trung qu\u1ed1c|nh\u1eadt b\u1ea3n|ch\u1eef h\u00e1n|ti\u1ebfng quan tho\u1ea1i", re.I)
# Cau khang dinh "da lam" mot hanh dong dieu khien
# Cau ro rang can so lieu that -> nhac model goi dung tool (model hay tu bia so xo so, ngay Tet, gio mat troi...)
NO_TOOL = "__none__"   # hoi thu khong co nguon tra cuu -> bat noi that, khong doan
TOOL_HINTS = [
    (NO_TOOL, r"giá xăng|xăng dầu|chứng khoán|cổ phiếu|vn-?index|tỉ số|tỷ số|kết quả (trận|bóng)|bóng đá|lịch thi đấu"
              r"|giá (bitcoin|coin|tiền ảo|thịt|rau|lúa|gạo|cà phê|tiêu|nhà|đất)"),
    ("cancel_reminder", r"(huỷ|hủy|xoá|xóa|bỏ|tắt)\s+(hết\s+|các\s+|cái\s+)?(báo thức|lời nhắc|nhắc nhở|hẹn giờ)"),
    ("list_reminders", r"(những|các|mấy)\s+(lời nhắc|báo thức|hẹn giờ)|có\s+(lời nhắc|báo thức|hẹn giờ)\s+nào"),
    ("set_reminder", r"nhắc\s+(tôi|mình|em|anh|chị|con|bố|mẹ)|hẹn giờ|báo thức|đánh thức|gọi .{0,12}dậy|bấm giờ"),
    ("get_lottery", r"xổ số|xsmb|giải đặc biệt|kết quả lô|lô đề"),
    ("count_days_until", r"(còn|bao lâu)\s+(bao nhiêu|mấy)?\s*(ngày|tuần|tháng)?\s*(nữa)?\s*(là|thì|đến|tới)|còn (bao nhiêu|mấy) ngày"),
    ("get_sun_times", r"mặt trời\s+(mọc|lặn)|bình minh|hoàng hôn"),
    ("random_pick", r"tung\s+(đồng\s+)?xu|xúc xắc|xí ngầu|ngẫu nhiên|chọn (giúp|hộ)|bốc thăm"),
    ("get_world_time", r"(bên|ở|tại)\s+[\w ]{2,25}?\s+(bây giờ\s+|hiện tại\s+|lúc này\s+)?(là\s+)?mấy giờ|giờ\s+(ở|bên|tại)\s+\w"),
    ("get_gold_price", r"giá vàng|vàng sjc|vàng nhẫn"),
    ("get_exchange_rate", r"tỷ giá|tỉ giá|\b(đô la|đô|usd|euro|yên nhật|nhân dân tệ|bảng anh)\b.*\b(bao nhiêu|bằng)"),
    ("get_air_quality", r"không khí|bụi mịn|\baqi\b|pm ?2"),
    ("get_weather", r"thời tiết|trời (có |hôm nay |ngày mai |mai )*(mưa|nắng|rét|lạnh|nóng)|nhiệt độ|bao nhiêu độ|dự báo"),
    ("get_news", r"tin tức|thời sự|tin mới|có tin gì|đọc báo"),
    ("get_lunar_date", r"âm lịch|ngày âm|(hôm nay|mai) (là )?mùng"),
    ("play_music", r"\b(mở|phát|bật|nghe|hát|tìm|đổi|chuyển)\b.{0,25}\b(bài|nhạc|ca khúc|mv|youtube)\b|muốn nghe (?!tin|đài|radio|thời|kể|chuyện)|"
                   r"\bbài (khác|hát)\b|sai bài|không phải bài|我想听|播放|放一首|聴きたい"),
    ("search_wikipedia", r"\b(là ai|năm nào|năm bao nhiêu|ở đâu|dân số|diện tích|thủ đô|cao bao nhiêu|dài bao nhiêu|"
                         r"bao nhiêu tuổi|sinh năm|mất năm|phát minh|tác giả|ai là người|ai đã)\b"),
    ("set_assistant_name", r"(đổi|đặt|thay)\s+(cái\s+)?tên\s+(cho\s+)?(em|bạn|mày|cậu|trợ lý|loa|robo|con)|"
                           r"(em|bạn|mày|cậu|trợ lý|loa|robo)\s+(sẽ\s+)?(tên|có tên)\s+(là|mới)(?!\s*(gì|chi|nào))|"
                           r"từ\s+(giờ|nay|bây giờ|hôm nay).{0,25}\b(tên|gọi\s+(em|bạn|mày|cậu)\s+là)|"
                           r"tên\s+mới\s+(của\s+)?(em|bạn|mày|cậu)"),
    ("set_voice", r"giọng\s+(?!hát|ca)\w|đổi giọng|"
                  r"(nói|đọc)\s+(nhanh|chậm)\s+(hơn|lại|quá)|(nhanh|chậm)\s+(hơn|lại)\s+(chút|một chút|tí)|tốc độ (nói|đọc)"),
    ("read_digits", r"(số|chữ số)\s+(pi|py|pai|bi)\b|\bpi\b.{0,30}(chữ số|số thập phân|đọc|liệt kê)|"
                    r"(đọc|liệt kê).{0,30}(chữ số|số)\s+(của\s+)?(pi|e|căn hai|căn 2)\b"),
    (NO_TOOL, r"mới nhất|gần đây|hiện nay|năm nay|vừa (ra mắt|diễn ra|xảy ra)|sắp (ra mắt|diễn ra)|"
              r"\bgiá\b.{0,30}\b(bao nhiêu|hôm nay|hiện tại|thế nào)"),
    ("calculate", r"\d\s*[x×*/:+-]\s*\d|\b(nhân|chia|cộng|trừ)\b.*\b(bằng|là)\b|bình phương|căn bậc|lũy thừa|luỹ thừa|phần trăm của"),
]


def tool_hint(text: str) -> str | None:
    t = text.lower()
    return next((name for name, pat in TOOL_HINTS if re.search(pat, t)), None)


CLAIM = re.compile(r"\b(đã|vừa) (bật|tắt|mở|đóng|giảm|tăng|chỉnh|điều chỉnh|đặt|đổi|hẹn|cài|chuyển)|"
                   r"\b(sẽ|đang|để mình) (mở|phát|bật|tìm|đổi|đọc|đếm)\b|(?<!muốn )mình (mở|phát|bật|đổi) (bài|nhạc|bản|sang)|"
                   r"正在为您播放|为您播放", re.I)
NUDGE = ("(Hệ thống) Bạn CHƯA gọi tool nào nên chưa có gì được thực hiện. Nếu người dùng thật sự yêu cầu "
         "điều khiển thì hãy GỌI TOOL ngay bây giờ. Nếu không có tool phù hợp hoặc câu không rõ ý, "
         "trả lời lại ngắn gọn và KHÔNG nói là đã làm.")

EMOTIONS = {"happy": "😊", "neutral": "🙂", "thinking": "🤔", "sad": "😔"}


def _safe(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "__", name)


class Brain:
    def __init__(self, bridge: MqttBridge, settings):
        self.bridge = bridge
        self.settings = settings   # doc moi luot -> sua tren Console la ap dung ngay
        self._ollama = ollama.AsyncClient()
        self._gemini = gemini.GeminiClient()
        self.history: list[dict] = []
        self.device_tools: dict[str, dict] = {}     # ten an toan -> tool MCP goc
        self._routine: asyncio.Task | None = None    # dieu nhay tu ghep dang chay (lac mong...)
        self.call_device_tool: Callable[[str, dict], Awaitable[str]] | None = None
        self.device_id = "console"   # routes gan dia chi MAC cua loa (de hen gio dung loa)
        self.pending_count: tuple[int, int, str] | None = None   # (tu, den, vat) session dem sau khi noi
        self.pending_say = None   # cac cau session doc tiep sau cau tra loi (vd chu so cua pi)
        self.pending_stream: list[music.Track] | None = None   # bai/kenh session se phat sau khi noi
        self.music_alts: list[music.Track] = []   # cac ban YouTube khac cua lan tim truoc ("bai khac", "sai bai")

    # Tool cua loa KHONG cho LLM dung: nang cap firmware co the ghi de firmware VB6824 dang chay tot
    YT_BLOCKED = ("Mạng vẫn bình thường, nhưng YouTube đang bắt xác minh nên không cho phát nhạc. KHÔNG nói là mất mạng hay lỗi "
              "kết nối, KHÔNG gọi lại play_music. Hãy chỉ nói một câu: YouTube đang chặn tạm thời, bạn có muốn nghe đài VOV không?")
    BLOCKED_TOOLS = {"self.upgrade", "self.get_new_version", "self.reboot",
                     # robo vuitv-robot (ESP32-S3)
                     "self.upgrade_firmware", "self.system.reboot", "self.assets.set_download_url"}

    def set_device_tools(self, tools: list[dict], caller):
        self.device_tools = {_safe(t["name"]): t for t in tools if t["name"] not in self.BLOCKED_TOOLS}
        self.call_device_tool = caller

    @property
    def client(self):
        """Model ten 'gemini-...' -> goi API Google (nhanh); con lai -> Ollama chay tren Mac."""
        return self._gemini if gemini.is_gemini(self.settings.ollama_model) else self._ollama

    def _tools(self) -> list[dict]:
        extra = [{"type": "function", "function": {
            "name": safe, "description": t.get("description", "")[:300],
            "parameters": t.get("inputSchema") or {"type": "object", "properties": {}}}}
            for safe, t in self.device_tools.items()]
        web = [websearch.TOOL] if websearch.provider() else []
        return HOME_TOOLS + [voices.TOOL] + infotools.INFO_TOOLS + moretools.MORE_TOOLS + reminders.TOOLS + web + extra

    async def _play_routine(self, name: str):
        """Chay dieu tu ghep (vd lac mong) song song voi cau noi; bi huy -> dung motor."""
        log.info("NHAY dieu %s", name)
        try:
            for tool, args, wait in dance.ROUTINES[name]:
                if _safe(tool) in self.device_tools:
                    await self._device(tool, args)
                await asyncio.sleep(wait)
        except asyncio.CancelledError:
            await self._device(dance.STOP, {})
            raise

    async def _device(self, name: str, args: dict) -> str | None:
        """Goi tool tren robo; None neu robo khong tra loi."""
        try:
            return await self.call_device_tool(name, args)
        except Exception as e:
            log.warning("Robo khong tra loi %s: %r", name, e)
            return None

    async def _run_tool(self, name: str, args: dict) -> str:
        log.info("TOOL %s %s", name, args)
        if name == "control_device":
            dev, act = args.get("device", ""), args.get("action", "")
            if dev not in ("light", "fan", "door", "all"):
                return "Thiết bị không hợp lệ"
            if dev == "door" and act in ("on", "off"):
                act = "open" if act == "on" else "close"
            return speakable(await run_command(self.bridge, dev, act))
        if name == "get_home_status":
            return speakable(status_text(self.bridge))
        if name == "count_numbers":
            start, end = counting.clamp(args.get("start", 1), args.get("end"))
            self.pending_count = (start, end, str(args.get("item") or ""))
            return (f"Robo trợ lý sẽ tự đếm từ {start} đến {end} ngay sau câu trả lời (người dùng gọi robo trợ lý để dừng). "
                    "Hãy chỉ nói một câu thật ngắn, vd: Bắt đầu đếm nhé. KHÔNG tự đọc các số.")
        if name == "set_assistant_name":
            new = re.sub(r"[\"'“”.,!?]", "", str(args.get("name") or "")).strip()
            if not (1 <= len(new) <= 40):
                return "Tên không hợp lệ (cần 1-40 ký tự). Hãy hỏi lại người dùng muốn đặt tên gì."
            old = self.settings.assistant_name
            self.settings.update({"assistant_name": new})
            log.info("Doi ten tro ly: %s -> %s", old, new)
            return (f"Đã đổi tên từ {old} thành {new}, lưu cho các lần sau. Từ giờ bạn tên là {new}: "
                    f"trả lời một câu ngắn, vui vẻ xác nhận tên mới. (Từ đánh thức của robo trợ lý vẫn giữ như cũ.)")
        if name == "set_voice":
            return voices.run(args, self.settings)
        if name == "read_digits":
            const = str(args.get("constant") or "pi").lower()
            const = {"π": "pi", "căn 2": "sqrt2", "can2": "sqrt2"}.get(const, const)
            if const not in counting.CONSTANTS:
                return "Chỉ đọc được chữ số của pi, e, căn 2 và tỉ lệ vàng."
            start = max(1, min(counting.MAX_DIGITS, int(args.get("start") or 1)))
            n = max(1, min(counting.MAX_DIGITS - start + 1, int(args.get("digits") or 100)))
            self.pending_say = counting.digit_sentences(const, n, start)
            return (f"Robo trợ lý sẽ tự đọc {n} chữ số của {counting.CONSTANTS[const][0]} (từ chữ số thứ {start} sau dấu phẩy) "
                    "ngay sau câu trả lời; người dùng gọi robo trợ lý để dừng. Hãy chỉ nói một câu thật ngắn, vd: "
                    "Mình đọc số pi nhé. KHÔNG tự đọc các chữ số.")
        if name == "web_search":
            return await websearch.search(str(args.get("query") or ""))
        if name == "play_music":
            query = str(args.get("query") or "")
            if args.get("other_version") and self.music_alts:
                try:
                    t = await music.play_first(self.music_alts)
                except music.YoutubeBlocked:
                    return self.YT_BLOCKED
                if t is None:
                    return "Không còn bản nào khác phát được. Hãy báo ngắn gọn và hỏi người dùng nói lại tên bài."
                self.pending_stream = [t]
                return (f"Sẽ phát bản khác: {t.title} ngay sau câu trả lời. Hãy chỉ nói một câu thật ngắn, "
                        "vd: Mình đổi sang bản khác nhé.")
            tracks, src = await music.find(query)
            if src == "youtube":   # chi phat ban tot nhat, giu cac ban con lai de doi khi sai bai
                tracks, self.music_alts = tracks[:1], tracks[1:]
            if src == "blocked":
                return self.YT_BLOCKED
            if not tracks:
                return ("Không tìm được bài nào (máy chủ không vào được YouTube)." if src == "error"
                        else f"Không tìm thấy bài hát nào cho '{query}'. Hãy báo người dùng ngắn gọn.")
            self.pending_stream = tracks
            what = tracks[0].title if len(tracks) == 1 else f"{len(tracks)} bài trong máy, bắt đầu với {tracks[0].title}"
            return (f"Sẽ phát {what} ngay sau câu trả lời (người dùng gọi robo trợ lý hoặc bấm nút để dừng). "
                    "Hãy chỉ nói một câu thật ngắn, vd: Mình mở bài ... cho bạn nhé. Không hát lời bài hát."
                    + (" Nếu sai bài, người dùng có thể nói 'bài khác' để đổi bản." if src == "youtube" else ""))
        if name == "play_radio":
            found = infotools.radio_url(args.get("station", "VOV1"))
            if not found:
                return "Không có kênh này. Các kênh: " + ", ".join(infotools.RADIO)
            self.pending_stream = [music.Track(found[0], found[1], icon="📻")]
            return f"Sẽ mở {found[0]} ngay sau câu trả lời. Hãy chỉ nói ngắn: Đang mở {found[0]}."
        for res in (await infotools.run(name, args), await moretools.run(name, args),
                    await reminders.run(name, args, self.device_id)):
            if res is not None:
                return res
        if name in self.device_tools and self.call_device_tool:
            return await self.call_device_tool(self.device_tools[name]["name"], args)
        return f"Không có tool {name}"

    async def reply(self, user_text: str, out: "asyncio.Queue[str | None] | None" = None, alt: str = "") -> str:
        """Tra loi. Neu co hang doi `out`: day lan luot cac doan van ban de doc (cau dai thi doc
        ngay khi model dang viet), ket thuc bang None."""
        self._emitted = ""
        try:
            text = await self._reply(user_text, out, alt)
        except BaseException:
            if out is not None:
                out.put_nowait(None)
            raise
        if out is not None:
            if text.startswith(self._emitted):
                rest = text[len(self._emitted):]
            else:
                rest = "" if self._emitted else text
            if rest.strip():
                out.put_nowait(rest)
            out.put_nowait(None)
        return text

    async def _chat_stream(self, messages: list[dict], out, user_text: str):
        """Goi LLM dang stream. Tra ve (noi dung, tool_calls, da_doc_truoc?)."""
        content, calls, streaming = "", [], False
        no_cjk = not CJK.search(user_text) and not WANTS_CJK.search(user_text)
        async for part in await self.client.chat(
                model=self.settings.ollama_model, messages=messages, tools=self._tools(), think=False,
                keep_alive=KEEP_ALIVE, stream=True, options={"temperature": 0.3, "num_predict": NUM_PREDICT}):
            m = part.message
            if m.tool_calls:
                calls += m.tool_calls
            if m.content:
                content += m.content
            if out is None or calls:
                continue
            if not streaming and len(content.strip()) < STREAM_AFTER:
                continue
            streaming = True
            pending = content[len(self._emitted):]
            ends = list(SENT_END.finditer(pending))
            if ends:
                chunk = pending[:ends[-1].end()]
                self._emitted += chunk
                if no_cjk:   # model hay chen chu Trung -> bo cau do (khong viet lai duoc khi da doc)
                    chunk = re.sub(r"[^.!?\n]*" + CJK.pattern + r"[^.!?\n]*[.!?]?", "", chunk)
                if chunk.strip():
                    out.put_nowait(chunk)
        return content, calls, streaming

    def _quip(self, text: str) -> str:
        """Lenh nhanh khong qua LLM -> them cau 'tinh cach' (vd doi tra cong) theo cau hinh."""
        quips = [q.strip() for q in getattr(self.settings, "task_quips", "").split("|") if q.strip()]
        return f"{text} {random.choice(quips)}" if quips and self._quip_turn() else text

    def _english_style(self) -> str:
        from .personas import PRESETS
        p = PRESETS.get(getattr(self.settings, "persona_preset", ""))
        return p["english"] if p else "giữ đúng tính cách và cách xưng hô tương ứng trong tiếng Anh"

    def _quip_turn(self) -> bool:
        """Thinh thoang moi doi (quip_rate), khong phai cau nao cung doi."""
        return random.random() < float(getattr(self.settings, "quip_rate", 0.3))

    async def _reply(self, user_text: str, out, alt: str = "") -> str:
        self.pending_stream = None
        self.pending_count = None   # luot truoc bi ngat giua chung -> khong dem nham o luot nay
        self.pending_say = None
        # "Đổi tính cách sang quản gia" -> chon preset ngay, khong qua LLM
        from . import personas
        pid = personas.find_by_voice(user_text)
        if pid and hasattr(self.settings, "update"):
            self.settings.update({"persona_preset": pid})
            self.history = []   # bo loi cu de khong nhai giong tinh cach truoc
            text = self.settings.wake_replies.split("|")[0].strip() or "Đã đổi tính cách."
            self._remember(user_text, text)
            return text
        # Duong tat cho robo co banh xe: "nhay di", "dung nhay" -> goi thang tool tren robo
        move = dance.parse(user_text)
        if move and move[0] in (dance.ROUTINE, dance.STOP) and self._routine and not self._routine.done():
            self._routine.cancel()   # dang lac mong ma bao dung / doi dieu khac
        if move and move[0] == dance.ROUTINE and _safe(dance.MOVE) in self.device_tools and self.call_device_tool:
            self._routine = asyncio.create_task(self._play_routine(move[1]["name"]))
            text = self._quip(move[2])
            self._remember(user_text, text)
            return text
        if move and _safe(move[0]) in self.device_tools and self.call_device_tool:
            if move[0] == dance.STOP and _safe(dance.MUSIC) in self.device_tools:
                await self._device(dance.MUSIC, {"enabled": False})
            res = await self._device(move[0], move[1])
            log.info("NHAY %s %s -> %s", move[0], move[1], res)
            bad = res is None or re.search(r"lỗi|không di chuyển|\"success\":\s*false", res, re.I)
            text = "Em chưa làm được, robo không nhận lệnh ạ." if bad else self._quip(move[2])
            self._remember(user_text, text)
            return text

        # Duong tat: lenh ro rang ("bat den", "tat het") -> lam ngay, khong can LLM (nhanh, chac chan)
        it = intents.parse(user_text)
        if it.commands:
            results = [speakable(await run_command(self.bridge, d, s)) for d, s in it.commands]
            text = self._quip(". ".join(r.rstrip(". ") for r in results) + ".")
            self._remember(user_text, text)
            return text

        d = datetime.now()
        thu = ["thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật"][d.weekday()]
        now = f"{d.hour} giờ {d.minute} phút, {thu} ngày {d.day} tháng {d.month} năm {d.year}"
        messages = [{"role": "system", "content": SYSTEM.format(name=self.settings.assistant_name, now=now,
                                                                  persona=self.settings.persona)},
                    *self.history[-12:], {"role": "user", "content": user_text}]
        hint = tool_hint(user_text)
        if hint == NO_TOOL and websearch.provider():
            hint = "web_search"
        if hint == NO_TOOL:
            messages.append({"role": "system", "content": "Không có công cụ tra cứu cho việc này: nói thật ngắn gọn là "
                             "mình chưa tra được thông tin này, KHÔNG đoán hay đưa ra bất kỳ số liệu nào."})
        elif hint:
            messages.append({"role": "system", "content": f"Câu này cần GỌI TOOL {hint} để có kết quả thật, "
                             "không tự trả lời hay tự bịa số liệu."})
        if alt:
            # 2 model nhan dang nghe khac nhau -> de LLM chon nghia hop ly (vd "đếm con kiều" / "đếm con cừu")
            messages.append({"role": "system", "content": f'Máy nghe thứ hai chép câu trên là: "{alt}". '
                             "Hai bản có thể đều sai vài chữ gần âm: hiểu theo nghĩa hợp lý nhất rồi làm."})
        if getattr(self.settings, "task_quips", "") and not self._quip_turn():
            messages.append({"role": "system", "content": "Lượt này KHÔNG dùng câu cửa miệng, KHÔNG nhắc Starbucks hay đòi quà gì cả: chỉ trả lời đúng câu hỏi, vẫn giữ tính cách và cách xưng hô."})
        lang = user_language(user_text) or (user_language(alt) if alt else None)
        if lang:
            # Sau khi goi tool, model hay quay ve tieng Viet -> nhac ngon ngu ngay sau cau hoi
            extra = (" Mọi câu đều bằng tiếng Anh, kể cả câu cửa miệng nếu có; "
                     f"không chen từ hay câu tiếng Việt nào ({self._english_style()}, tự giới thiệu là robot assistant; chỉ giữ nguyên tên riêng).") if lang == "tiếng Anh" else (
                " Mọi câu đều bằng chữ Thái, kể cả câu cửa miệng nếu có; "
                "không chen từ hay câu tiếng Việt nào, chỉ giữ nguyên tên riêng. Nói giờ bằng số kiểu 24 giờ (vd '10:28 น.'), đúng giờ đã cho, không đổi sang cách gọi giờ dân gian.") if lang == "tiếng Thái" else ""
            messages.append({"role": "system", "content": f"Người dùng vừa nói {lang}: trả lời hoàn toàn bằng {lang}.{extra}"})
        called, nudged = False, False
        try:
            for _ in range(4):   # toi da 3 vong goi tool (+1 lan nhac neu "noi lao")
                content, tool_calls, streamed = await self._chat_stream(messages, out, user_text)
                if streamed:   # da doc dan cho nguoi dung -> giu nguyen, bo qua cac buoc sua phia duoi
                    self._remember(user_text, content.strip())
                    return content
                self._emitted = ""
                if not tool_calls:
                    text = content.strip()
                    # Model nho hay noi "Đã giảm âm lượng" ma KHONG goi tool -> bat goi that hoac noi that
                    if not called and CLAIM.search(text):
                        # Cau dai (lan tieng noi chuyen xung quanh) khong qua duong tat; model lai "noi lao"
                        # la da lam. Neu nguoi dung CUNG noi dung lenh do -> thuc hien that.
                        agreed = agreed_commands(user_text, text)
                        if agreed:
                            log.info("Model quen goi tool, nguoi dung co noi lenh -> tu thuc hien: %s", agreed)
                            results = [speakable(await run_command(self.bridge, d, s)) for d, s in agreed]
                            text = self._quip(". ".join(r.rstrip(". ") for r in results) + ".")
                            break
                        if nudged:   # da nhac ma van "noi lao" -> noi that
                            log.info("Van noi da lam ma khong goi tool -> thay cau tra loi: %s", text)
                            text = "Xin lỗi, mình chưa làm được việc đó. Bạn nói lại rõ hơn giúp mình nhé."
                            break
                        nudged = True
                        log.info("Noi da lam nhung chua goi tool -> nhac lai: %s", text)
                        messages += [{"role": "assistant", "content": text},
                                     {"role": "user", "content": NUDGE}]
                        continue
                    break
                called = True
                messages.append({"role": "assistant", "content": content,
                                 "tool_calls": [tc.model_dump() for tc in tool_calls]})
                for tc in tool_calls:
                    result = await self._run_tool(tc.function.name, dict(tc.function.arguments or {}))
                    messages.append({"role": "tool", "content": result, "tool_name": tc.function.name})
            else:
                text = "Xong rồi nhé."
        except Exception as e:
            log.exception("LLM loi")
            return f"Xin lỗi, bộ não đang gặp lỗi: {type(e).__name__}. Bạn kiểm tra Ollama đã chạy chưa nhé."
        if CJK.search(text) and not CJK.search(user_text) and not WANTS_CJK.search(user_text):
            text = await self._fix_language(messages, text)
        self._remember(user_text, text)
        return text or "Mình chưa nghĩ ra câu trả lời."

    async def _fix_language(self, messages: list[dict], text: str) -> str:
        """Qwen doi khi chen tieng Trung -> yeu cau viet lai bang tieng Viet; van con thi bo cac doan tieng Trung."""
        log.info("Tra loi lan tieng Trung -> viet lai")
        try:
            r = await self.client.chat(model=self.settings.ollama_model, options={"temperature": 0.2}, think=False, keep_alive=KEEP_ALIVE, messages=[
                *messages, {"role": "assistant", "content": text},
                {"role": "user", "content": "Viết lại câu trả lời trên hoàn toàn bằng tiếng Việt, không có chữ Trung Quốc."}])
            text = (r.message.content or "").strip()
        except Exception:
            pass
        if CJK.search(text):
            text = re.sub(r"[^.!?]*" + CJK.pattern + r"[^.!?]*[.!?]?", "", text).strip()
        return text

    def _remember(self, user: str, bot: str):
        self.history += [{"role": "user", "content": user}, {"role": "assistant", "content": bot}]
        self.history = self.history[-20:]


def agreed_commands(user_text: str, claim: str) -> list[tuple[str, str]]:
    """Lenh thiet bi ma ca nguoi dung lan cau tra loi cua model deu nhac toi (bo qua gioi han do dai cau)."""
    said = intents.parse(user_text, max_words=80).commands
    claimed = intents.parse(claim, max_words=80).commands
    return [c for c in claimed if c in said]


def speakable(s: str) -> str:
    # "✅ Bật đèn" -> "Đã bật đèn."
    s = re.sub(r"✅\s*(\w)", lambda m: "Đã " + m.group(1).lower(), s)
    s = s.replace("✅", "").replace("⚠️", "").replace("⏳", "")
    s = re.sub(r"[\U0001F000-\U0001FFFF☀-➿️]", "", s)
    return re.sub(r"\s*\n\s*", ". ", s).strip()


def pick_emotion(text: str) -> str:
    t = text.lower()
    if any(w in t for w in ("xin lỗi", "lỗi", "không được", "offline")):
        return "sad"
    if any(w in t for w in ("đã bật", "đã tắt", "đã mở", "đã đóng", "rồi nhé", "xong")):
        return "happy"
    return "neutral"


def tool_result_text(result: dict) -> str:
    parts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
    return " ".join(parts) or json.dumps(result, ensure_ascii=False)[:300]
