"""Dem so dai (vd "dem cuu den 1000"): server tu sinh loi dem thay vi bat LLM viet hang nghin chu.

Doc bang chu tieng Viet ("hai mươi mốt", "một trăm linh năm") de giong doc khong doc sai so.
Session doc lan luot tung cau (moi cau 10 so), dung khi nguoi dung goi loa / bam nut.
"""
from collections.abc import Iterator

MAX_COUNT = 10000
DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _under_100(n: int) -> str:
    if n < 10:
        return DIGITS[n]
    tens, unit = divmod(n, 10)
    head = "mười" if tens == 1 else DIGITS[tens] + " mươi"
    if unit == 0:
        return head
    if unit == 1:
        tail = "một" if tens == 1 else "mốt"
    elif unit == 5:
        tail = "lăm"
    elif unit == 4 and tens > 1:
        tail = "tư"
    else:
        tail = DIGITS[unit]
    return f"{head} {tail}"


def _under_1000(n: int, full: bool) -> str:
    """full=True: bat buoc doc hang tram (vd 1005 -> 'không trăm linh năm')."""
    h, r = divmod(n, 100)
    if h == 0 and not full:
        return _under_100(r)
    s = DIGITS[h] + " trăm"
    if r == 0:
        return s
    return s + (" linh " + DIGITS[r] if r < 10 else " " + _under_100(r))


def vi_number(n: int) -> str:
    if n < 0:
        return "âm " + vi_number(-n)
    if n < 1000:
        return _under_1000(n, False)
    th, r = divmod(n, 1000)
    s = _under_1000(th, False) + " nghìn"
    return s if r == 0 else s + " " + _under_1000(r, True)


def count_sentences(start: int, end: int, item: str = "", per: int = 10) -> Iterator[str]:
    """Sinh tung cau: 'Một con cừu, hai con cừu, ... mười con cừu.' (dem nguoc neu start > end)."""
    step = 1 if end >= start else -1
    item = item.strip()
    if item:
        per = min(per, 5)   # "chín trăm chín mươi chín con cừu" dai -> cau ngan hon cho giong doc
    words = []
    for n in range(start, end + step, step):
        words.append(vi_number(n) + (" " + item if item else ""))
        if len(words) == per:
            yield _cap(", ".join(words) + ".")
            words = []
    if words:
        yield _cap(", ".join(words) + ".")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def clamp(start, end) -> tuple[int, int]:
    def num(x, default):
        try:
            return max(-MAX_COUNT, min(MAX_COUNT, int(x)))
        except (TypeError, ValueError):
            return default
    return num(start, 1), num(end, 10)


# ---------------- doc chu so cua hang so toan hoc (pi, e...) - tinh chinh xac bang mpmath, khong de LLM tu nho
CONSTANTS = {"pi": ("Số pi", "pi"), "e": ("Số e", "e"), "sqrt2": ("Căn hai", "sqrt(2)"),
             "phi": ("Tỉ lệ vàng", "phi")}
MAX_DIGITS = 10000


def constant_digits(name: str, n: int) -> str:
    """-> chuoi chu so sau dau phay (n chu so), vd pi, 5 -> '14159'."""
    import mpmath
    expr = CONSTANTS[name][1]
    mpmath.mp.dps = n + 20
    val = {"pi": mpmath.pi, "e": mpmath.e, "sqrt(2)": mpmath.sqrt(2), "phi": mpmath.phi}[expr]
    s = mpmath.nstr(+val, n + 15, strip_zeros=False)
    return s.split(".")[1][:n]


def digit_sentences(name: str, digits: int = 100, start: int = 1, per: int = 10) -> Iterator[str]:
    """Doc tung nhom 5 chu so, moi cau `per` nhom (vd 'Một bốn một năm chín, hai sáu năm ba năm.')."""
    title, _ = CONSTANTS[name]
    end = min(MAX_DIGITS, start + digits - 1)
    ds = constant_digits(name, end)[start - 1:]
    whole = {"pi": "ba", "e": "hai", "sqrt2": "một", "phi": "một"}[name]
    if start == 1:
        yield f"{title} bằng {whole} phẩy."
    groups = [" ".join(DIGITS[int(c)] for c in ds[i:i + 5]) for i in range(0, len(ds), 5)]
    for i in range(0, len(groups), per):
        yield _cap(", ".join(groups[i:i + per])) + "."
    yield f"Hết {end} chữ số sau dấu phẩy."
