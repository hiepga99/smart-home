import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.intents import parse  # noqa: E402
from app.mqtt_bridge import expected  # noqa: E402


def cmds(t):
    return parse(t).commands


def test_basic():
    assert cmds("Bật đèn") == [("light", "on")]
    assert cmds("tắt quạt đi") == [("fan", "off")]
    assert cmds("mở cửa") == [("door", "open")]
    assert cmds("đóng cửa lại") == [("door", "close")]


def test_multi():
    assert cmds("bật đèn và quạt") == [("light", "on"), ("fan", "on")]
    assert cmds("bật đèn, tắt quạt") == [("light", "on"), ("fan", "off")]
    assert cmds("đèn bật lên") == [("light", "on")]


def test_all_not_confused_with_tat():
    assert cmds("tắt tất cả") == [("all", "off")]
    assert cmds("bật hết") == [("all", "on")]


def test_door_auto_and_status():
    assert cmds("cửa tự động") == [("door", "auto")]
    assert parse("trạng thái nhà thế nào").status
    assert cmds("hôm nay trời đẹp quá") == [] and not parse("hôm nay trời đẹp quá").status


def test_unaccented_typing():
    assert cmds("bat den") == [("light", "on")]
    assert cmds("tat het") == [("all", "off")]


def test_background_talk_is_not_a_command():
    # cau noi chuyen trong lop ma loa nghe lot (da tung lam "bat tat ca")
    assert cmds("Cảm ơn đội số mười sẽ nói lại câu hỏi như vậy hết cho các thế hệ "
                "tức là như đang nói rằng là trong bài báo thì là đang đọc") == []
    assert cmds("cảm ơn bạn nhé") == []
    assert cmds("đến nhà của mình đi") == []
    assert cmds("bất ngờ quá") == []
    assert cmds("tắt máy tính rồi mới đi ăn cơm với các bạn trong lớp nhé") == []


def test_expected():
    assert expected("light", "toggle", {"light": "on"}) == {"light": "off"}
    assert expected("all", "off", {}) == {"light": "off", "fan": "off"}
    assert expected("door", "close", {}) == {"door": "closed"}


def test_cjk_detect():
    from app.xiaozhi.brain import CJK
    assert CJK.search("Gà nói với售票员")
    assert not CJK.search("Gà nói với người bán vé: tôi muốn về nhà.")
