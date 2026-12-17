"""ASR (Zipformer tieng Viet qua sherpa-onnx, hoac Whisper MLX) va TTS (VieNeu / edge-tts / macOS say)."""
import asyncio
import os
import logging
import re
import tempfile
import wave
from pathlib import Path
import threading
import time

import edge_tts
import numpy as np

from .audio import pcm_to_float, mp3_to_pcm

log = logging.getLogger("speech")
_lock = threading.Lock()   # MLX: moi luc 1 lan nhan dang

# Whisper hay "bia" cau khi gap im lang/tieng on (dac biet tieng Viet)
HALLUCINATIONS = re.compile(
    r"(subscribe|ghi[eề]n m[iì] g[oõ]|đăng ký kênh|like và|cảm ơn các bạn đã theo dõi|"
    r"hẹn gặp lại các bạn|thanks for watching|phụ đề|字幕|订阅|點贊|点赞|ご視聴|チャンネル登録|明镜)", re.I)


REC_DIR = Path(__file__).resolve().parents[2] / "data" / "recordings"


def _save_recording(pcm: bytes, rms: float, text: str, status: str):
    """Giu 300 cau gan nhat de nghe lai khi nhan dang sai."""
    try:
        REC_DIR.mkdir(parents=True, exist_ok=True)
        name = REC_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{status}-rms{rms:.3f}.wav"
        with wave.open(str(name), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
        name.with_suffix(".txt").write_text(text, encoding="utf-8")
        for old in sorted(REC_DIR.glob("*.wav"))[:-300]:
            old.unlink(missing_ok=True)
            old.with_suffix(".txt").unlink(missing_ok=True)
    except Exception:
        log.exception("Khong luu duoc ban ghi")


# Zipformer tieng Viet (sherpa-onnx, k2-fsa): hoc tren nhieu nghin gio tieng Viet, CPU, ~0.05s/cau,
# KHONG "bia" cau nhu Whisper khi gap tieng on. Model id: "sherpa:zipformer-vi".
ZIPFORMER_REPO = "csukuangfj/sherpa-onnx-zipformer-vi-2025-04-20"
# Gipformer 1.5 (G-Group AI Lab, MIT, 2026): Zipformer 68M, manh voi giong noi tu nhien/am thanh kem.
# Thu tren 70 ban ghi tu loa: nghe cau hoi thoai dung hon nhung hay "bia" chu khi chi co tieng on
# -> dung lam ban nghe chinh, model cu lam cong chan tieng on + ban nghe thu hai cho LLM.
GIPFORMER_REPO = "g-group-ai-lab/gipformer1.5-68M-rnnt"
_zip = None
_gip = None


def _zipformer():
    global _zip
    if _zip is None:
        import sherpa_onnx
        from huggingface_hub import snapshot_download
        d = snapshot_download(ZIPFORMER_REPO)
        _zip = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=f"{d}/encoder-epoch-12-avg-8.onnx", decoder=f"{d}/decoder-epoch-12-avg-8.onnx",
            joiner=f"{d}/joiner-epoch-12-avg-8.onnx", tokens=f"{d}/tokens.txt",
            num_threads=4, decoding_method="modified_beam_search")
    return _zip


def _gipformer():
    global _gip
    if _gip is None:
        import sherpa_onnx
        from huggingface_hub import snapshot_download
        d = snapshot_download(GIPFORMER_REPO, allow_patterns=["encoder.onnx", "decoder.onnx", "joiner.onnx",
                                                               "tokens.txt", "bpe.model", "README.md"])
        _gip = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=f"{d}/encoder.onnx", decoder=f"{d}/decoder.onnx", joiner=f"{d}/joiner.onnx",
            tokens=f"{d}/tokens.txt", num_threads=4, decoding_method="modified_beam_search")
    return _gip


def _decode(rec, audio: np.ndarray) -> str:
    st = rec.create_stream()
    st.accept_waveform(16000, audio)
    rec.decode_stream(st)
    return st.result.text.strip().lower()     # model tra chu IN HOA, khong dau cau


# Ngoai tieng Viet, nhan them tieng Trung va tieng Nhat: Whisper chi dung de DOAN NGON NGU (~0.15s);
# chi khi chac chan la zh/ja moi lay ban chep cua Whisper (tieng Viet van do Zipformer lo, khong bi bia cau).
WHISPER_REPO = "mlx-community/whisper-large-v3-turbo"
FOREIGN_LANGS = ("zh", "ja", "en", "th")
# Che do tieng Anh: quay lai tieng Viet de hon (cau Viet ngan hay bi Whisper doan nham la tieng Anh)
FORCE_VI_PROB_BY_LANG = {"en": 0.5, "th": 0.5}
FOREIGN_MIN_PROB = 0.6


def _detect_language(audio: np.ndarray) -> dict[str, float]:
    import mlx.core as mx
    from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim
    from mlx_whisper.transcribe import ModelHolder
    m = ModelHolder.get_model(WHISPER_REPO, mx.float16)
    mel = log_mel_spectrogram(audio, n_mels=m.dims.n_mels, padding=N_SAMPLES)
    _, probs = m.detect_language(pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16))
    return probs


FOREIGN_MIN_REL = 0.75        # ty le trong 3 tieng vi/zh/ja de doi sang zh/ja
FORCE_VI_PROB = 0.95
# Cau noi that gan robo: rms >= ~0.07; tieng on/TV/tieng vong bi nghe nham chi 0.01-0.03
MIN_SPEECH_RMS = float(os.getenv("MIN_SPEECH_RMS", "0.04"))
SHORT_FOREIGN_S, SHORT_FOREIGN_PROB = 1.6, 0.9   # cau ngan hon 1.6s: can >= 90% moi doi ngon ngu
# Ten goi robo o dau cau ("Quyên ơi, bật đèn") -> bo di; chi goi ten -> coi nhu khong noi gi
WAKE_PREFIX = re.compile(r"^\s*(quyên|quyền|quyến|quyển|quên|khuyên|huyền|uyên|queen)\s*(ơi|ời|ởi|ới|nơi|à|oi)\b[\s,.!?]*", re.I)          # o che do tieng Trung/Nhat: chi quay ve tieng Viet khi chac chan


# Tu tieng Viet rat hay gap: cau Viet that (vd "bạn biết số pi trong toán học không") co nhieu tu nay,
# con tieng Trung/Nhat bi model Viet chep ra thuong la chu vo nghia ("ủa sảnh thuận hòa quang")
VI_COMMON = set("""không có là của và với cho được này đó kia gì nào sao thì mà nhưng nếu vì để đi rồi
nữa lại cũng vẫn đang sẽ đã vừa bạn tôi mình em anh chị con ông bà nó họ chúng ta biết muốn nói hỏi
nghe xem làm đọc kể hát mở bật tắt bao nhiêu mấy số trong ngoài trên dưới
nghìn tiếng việt bài hôm nay mai giờ phút ngày đâu ai thế vậy ạ nhé
đây đấy cái những các nhiều ít rất quá thôi""".split())


def vi_common_words(text: str) -> int:
    return len(set(text.lower().split()) & VI_COMMON)   # dem tu khac nhau ("của anh của anh" = 2)


def _foreign_asr(audio: np.ndarray, prefer: str = "vi", vi_words: int = 99, vi_text: str = "") -> str | None:
    """Tra ve ban chep neu cau noi la tieng Trung/Nhat, nguoc lai None.
    Chi so 3 tieng loa ho tro (vi/zh/ja): cau Nhat ngan nhu "konnichiwa" Whisper hay doan la tieng
    Tay Ban Nha, nhung trong 3 tieng nay van nghieng ro ve tieng Nhat."""
    common = vi_common_words(vi_text)
    if prefer == "vi" and common >= 2:
        return None   # ro la tieng Viet -> bo buoc doan ngon ngu bang Whisper (~0.3s)
    try:
        probs = _detect_language(audio)
    except Exception:
        log.exception("Khong doan duoc ngon ngu")
        return None
    if common >= 4 or (prefer == "vi" and common >= 3 and vi_words >= 5 and common >= 0.5 * vi_words):
        log.info("Giu tieng Viet (%d tu thong dung): %s", common, vi_text)
        return None
    if prefer in FOREIGN_LANGS:
        # Che do tieng Trung/Nhat (nguoi dung da nho doi): nghe moi cau bang tieng do (giong Viet noi
        # tieng Trung Whisper hay doan la tieng Viet/Anh), tru cau chac chan la tieng Viet
        if probs.get("vi", 0.0) >= FORCE_VI_PROB_BY_LANG.get(prefer, FORCE_VI_PROB):
            return None
        if prefer in ("en", "th") and common >= 2:
            return None
        lang, p, rel = prefer, probs.get(prefer, 0.0), 1.0
    else:
        lang = None
    if lang is None:
        sub = {k: probs.get(k, 0.0) for k in ("vi", *FOREIGN_LANGS)}
        total = sum(sub.values()) or 1.0
        lang = max(FOREIGN_LANGS, key=lambda k: sub[k])
        p, rel = sub[lang], sub[lang] / total
        # Theo ty le chi khi Zipformer nghe ra >= 2 tu (tieng "À", tieng on -> 1 tu -> khong doi ngon ngu)
        if not ((p >= FOREIGN_MIN_PROB and p > sub["vi"]) or (rel >= FOREIGN_MIN_REL and vi_words >= 2)):
            return None
        # Cau ngan (vd goi "Quyên ơi") rat hay bi doan nham la tieng Trung -> chi doi khi that chac
        if len(audio) < 16000 * SHORT_FOREIGN_S and p < SHORT_FOREIGN_PROB:
            log.info("Cau ngan %.1fs, %s chi %.2f -> giu tieng Viet", len(audio) / 16000, lang, p)
            return None
    import mlx_whisper
    r = mlx_whisper.transcribe(audio, path_or_hf_repo=WHISPER_REPO, language=lang,
                               condition_on_previous_text=False, temperature=0.0,
                               initial_prompt="以下是普通话的句子。" if lang == "zh" else None)
    log.info("Ngon ngu %s (p %.2f, ti le %.2f, uu tien %s)", lang, p, rel, prefer)
    # Whisper hay lap vo tan ("你会说你会说...", "好多多多...") -> gop doan lap con 1 lan
    text = re.sub(r"(.{1,8}?)\1{2,}", r"\1", r.get("text", "").strip())
    per_s = {"en": 20, "th": 18}.get(lang, 8)   # Anh ~15, Thai ~14 ky tu/giay; Trung/Nhat ~8 chu/giay
    return text[: int(len(audio) / 16000 * per_s) + 4]


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _asr(audio: np.ndarray, model: str, prefer: str = "vi") -> tuple[str, str]:
    """-> (ban nghe chinh, ban nghe khac hoac "")."""
    if model.startswith("sherpa:"):
        old = _decode(_zipformer(), audio)
        foreign = _foreign_asr(audio, prefer, len(old.split()), old)
        if foreign is not None:
            return foreign, ""
        if not old:
            return "", ""     # model cu khong nghe ra chu nao -> tieng on (Gipformer hay bia chu o day)
        gip = _decode(_gipformer(), audio) or old
        return _cap(gip), (_cap(old) if old != gip else "")
    import mlx_whisper
    r = mlx_whisper.transcribe(audio, path_or_hf_repo=model, language="vi",
                               condition_on_previous_text=False, temperature=0.0)
    return r.get("text", "").strip(), ""


def near_loudness(audio) -> float:
    """Muc to cua phan to nhat trong cau (p90 nang luong khung 30ms): khong bi pha loang boi khoang lang."""
    n = len(audio) // 480 * 480
    if n == 0:
        return 0.0
    e = np.sqrt((audio[:n].reshape(-1, 480) ** 2).mean(1))
    return float(np.percentile(e, 90))


def near_threshold() -> float:
    try:
        from .console import settings
        return max(0.0, min(0.9, float(settings.near_voice or 0)))
    except Exception:
        return 0.0


def _transcribe(pcm: bytes, model: str, save: bool = True, prefer: str = "vi") -> str:
    return _transcribe_alt(pcm, model, save, prefer)[0]


def _transcribe_alt(pcm: bytes, model: str, save: bool = True, prefer: str = "vi") -> tuple[str, str]:
    audio = pcm_to_float(pcm)
    rms = float(np.sqrt(np.mean(audio ** 2))) if len(audio) else 0.0
    if len(audio) < 16000 * 0.3 or rms < MIN_SPEECH_RMS:
        if rms >= 0.005:
            log.info("Bo doan qua nho (rms %.3f, %.1fs) -> tieng on / tieng vong", rms, len(audio) / 16000)
        return "", ""   # qua ngan hoac qua nho
    loud = near_loudness(audio)
    need = near_threshold() if save else 0.0
    if loud < need:
        log.info("Bo cau nguoi o xa (to %.2f < %.2f, %.1fs)", loud, need, len(audio) / 16000)
        _save_recording(pcm, rms, f"(bo: to {loud:.2f})", "xa")
        return "", ""
    with _lock:
        text, alt = _asr(audio, model, prefer)
    if HALLUCINATIONS.search(text):
        log.info("Bo cau ao giac: %s (rms %.3f, %.1fs)", text, rms, len(audio) / 16000)
        if save:
            _save_recording(pcm, rms, text, "aogiac")
        return "", ""
    stripped = WAKE_PREFIX.sub("", text)
    if stripped != text:
        log.info("Bo ten goi o dau cau: %s", text)
        text = _cap(stripped.strip())
        if not re.search(r"\w", text):
            return "", ""
    log.info("ASR rms %.3f, to %.2f, %.1fs%s", rms, loud, len(audio) / 16000, f" (ban nghe khac: {alt})" if alt else "")
    if save:
        _save_recording(pcm, rms, text + (f"\n# khac: {alt}" if alt else ""), "ok")
    return text, alt


async def transcribe(pcm: bytes, model: str, prefer: str = "vi") -> str:
    """prefer: ngon ngu dang noi chuyen ('vi'/'zh'/'ja') -> de nhan cau ngan cua tieng do hon."""
    return await asyncio.to_thread(_transcribe, pcm, model, True, prefer)


async def transcribe_alt(pcm: bytes, model: str, prefer: str = "vi") -> tuple[str, str]:
    """Nhu transcribe nhung tra them ban nghe cua model thu hai (rong neu giong het)."""
    return await asyncio.to_thread(_transcribe_alt, pcm, model, True, prefer)


def warmup(model: str):
    """Tai model lan dau (~1.6GB) de lan noi dau tien khong bi cham."""
    try:
        _transcribe(b"\x00\x10" * 16000, model, save=False)
        log.info("ASR san sang: %s", model)
    except Exception:
        log.exception("Khong tai duoc model nhan dang giong noi")


# Giong doc:
#   "vieneu:<ten>" = VieNeu-TTS v3 chay local tren Mac (tu nhien, ~0.2x thoi gian thuc tren M2 Max)
#   "vi-VN-..."    = edge-tts cua Microsoft (online, co luc treo)
#   "say:Linh"     = giong macOS (offline, kem tu nhien) -> du phong cuoi cung
def _vieneu_presets() -> dict[str, dict]:
    """Ten giong VieNeu -> {gender, region (Bắc/Trung/Nam), style, description} (doc tu goi vieneu)."""
    import json
    try:
        import importlib.util
        root = Path(importlib.util.find_spec("vieneu").origin).parent
        data = json.loads((root / "assets" / "voices_v3_turbo.json").read_text(encoding="utf-8"))["presets"]
        return {k: {f: v.get(f, "") for f in ("gender", "region", "style", "description")} for k, v in data.items()}
    except Exception:
        return {"Ngọc Huyền": {"gender": "female", "region": "Bắc", "style": "tu_nhien",
                               "description": "Nữ · Bắc · Giọng đọc tự nhiên"}}


VIENEU_PRESETS = _vieneu_presets()
VIENEU_VOICES = list(VIENEU_PRESETS)
STYLE_VI = {"tu_nhien": "tự nhiên", "doc_truyen": "kể chuyện", "tin_tuc": "tin tức"}


def voice_label(v: str) -> str:
    info = VIENEU_PRESETS.get(v.removeprefix("vieneu:"))
    return f"{v[7:]} ({info['description']})" if v.startswith("vieneu:") and info else v


def find_voice(name: str) -> str | None:
    """Ten giong nguoi dung/LLM noi (khong can dau) -> ten giong VieNeu dung."""
    from .music import _norm
    n = _norm(name)
    if n in ("dan", "dan truyen", "ke", "chinh", "mac dinh", "nguoi ke"):
        return None
    # dung ten, hoac khop tron tu (vd "thai son"), khong khop mot phan chu ("dan" != "Hải Đăng")
    return next((v for v in VIENEU_VOICES if _norm(v) == n), None) or \
        next((v for v in VIENEU_VOICES if len(n) >= 4 and f" {n} " in f" {_norm(v)} "), None)


# LLM chen "[[Tên giọng]]" dau cau de doc cau do bang giong khac (vd nhan vat mien Nam trong truyen)
VOICE_TAG = re.compile(r"\[\[\s*([^\[\]]{1,30}?)\s*\]\]\s*")


def strip_voice_tags(text: str) -> str:
    return VOICE_TAG.sub("", text)


def tts_speed() -> float:
    """Toc do doc (cai dat tren web / LLM chinh): 0.6 - 1.6."""
    try:
        from .console import settings
        return max(0.6, min(1.6, float(settings.tts_speed)))
    except Exception:
        return 1.0


async def _change_speed(pcm: bytes, speed: float) -> bytes:
    """Doi toc do, giu cao do (ffmpeg atempo)."""
    if abs(speed - 1.0) < 0.03 or not pcm:
        return pcm
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "pipe:0",
        "-filter:a", f"atempo={speed:.2f}", "-f", "s16le", "-ar", "16000", "-ac", "1", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    out, _ = await proc.communicate(pcm)
    return out or pcm
VOICES_VI = [f"vieneu:{v}" for v in VIENEU_VOICES] + ["vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural", "say:Linh"]

_vieneu = None
_vieneu_lock = threading.Lock()


def vieneu_load():
    """Nap VieNeu-TTS (lan dau tai model ~ vai tram MB). Goi o nen luc khoi dong."""
    global _vieneu
    with _vieneu_lock:
        if _vieneu is None:
            from vieneu import Vieneu
            t = time.time()
            _vieneu = Vieneu()
            log.info("VieNeu-TTS san sang (%.0fs)", time.time() - t)
    return _vieneu


def vieneu_load_async():
    """Doi sang giong VieNeu khi dang dung giong khac -> nap model o nen (lan dau ~ vai giay)."""
    if _vieneu is None:
        threading.Thread(target=vieneu_load, daemon=True).start()


def _vieneu_pcm(text: str, voice: str) -> bytes:
    import soxr
    tts = vieneu_load()
    with _vieneu_lock:   # 1 luong suy luan tai 1 thoi diem
        audio = tts.infer(text, voice=voice)
    audio = soxr.resample(np.asarray(audio, dtype=np.float32), 48000, 16000)
    return (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
_bad_until: dict[str, float] = {}   # giong edge-tts vua loi -> tam tranh 2 phut
TTS_TIMEOUT_S = 4.0


async def _edge(text: str, voice: str) -> bytes:
    mp3 = bytearray()
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            mp3 += chunk["data"]
    return bytes(mp3)


async def _say(text: str, voice: str = "Linh") -> bytes:
    """macOS 'say' -> PCM 16k mono."""
    with tempfile.TemporaryDirectory() as d:
        aiff = f"{d}/tts.aiff"
        p = await asyncio.create_subprocess_exec("say", "-v", voice, "-o", aiff, "--", text)
        await p.wait()
        with open(aiff, "rb") as f:
            return await mp3_to_pcm(f.read())   # ffmpeg doc duoc ca aiff


KANA = re.compile(r"[\u3040-\u30ff]")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
# Giong cho cau tieng Trung/Nhat: edge-tts (tu nhien, can mang), loi thi giong macOS offline
CJK_VOICES = {"ja": ("ja-JP-NanamiNeural", "Kyoko"), "zh": ("zh-CN-XiaoxiaoNeural", "Tingting")}


# Chu cai co dau tieng Viet (khong co trong tieng Anh)
VI_MARKS = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)
EN_COMMON = set("""the a an is are was were be to of and in on at for with you your i my me it this that
what how do does can could will would please hello hi hey thanks thank yes no not what's it's i'm
tell turn light lights time weather today play music song story joke good morning night""".split())


def is_english(text: str) -> bool:
    """Cau tieng Anh: chu Latin khong dau tieng Viet, co >= 2 tu tieng Anh thong dung (hoac 1 neu cau ngan)."""
    if CJK_ANY.search(text):
        return False
    tokens = re.findall(r"[^\W\d_]+'?[a-z]*", text.lower())
    vi = sum(1 for w in tokens if VI_MARKS.search(w))      # cho phep chen 1-2 tu Viet ("cưng")
    words = [w for w in tokens if not VI_MARKS.search(w)]
    if not words or vi > max(1, len(tokens) // 4):
        return False
    hits = sum(1 for w in words if w in EN_COMMON)
    return hits >= 2 or (hits >= 1 and len(words) <= 3 and vi == 0)


CJK_ANY = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")


def script_of(text: str) -> str:
    """'ja' / 'zh' neu cau chu yeu la chu Nhat / chu Han, 'en' neu la cau tieng Anh, nguoc lai 'vi'."""
    letters = [c for c in text if c.isalpha()]
    if letters and sum(1 for c in letters if THAI.match(c)) / len(letters) >= 0.3:
        return "th"
    cjk = sum(1 for c in letters if HAN.match(c) or KANA.match(c))
    if not letters or cjk / len(letters) < 0.3:
        return "en" if is_english(text) else "vi"
    return "ja" if KANA.search(text) else "zh"


async def _synthesize_cjk(text: str, lang: str) -> bytes:
    edge, mac = CJK_VOICES[lang]
    if _bad_until.get(edge, 0) < time.monotonic():
        try:
            mp3 = await asyncio.wait_for(_edge(text, edge), TTS_TIMEOUT_S)
            if mp3:
                return await mp3_to_pcm(mp3)
        except Exception as e:
            _bad_until[edge] = time.monotonic() + 120
            log.warning("TTS %s loi (%s) -> giong macOS %s", edge, type(e).__name__, mac)
    return await _say(text, mac)


# Doan lien tiep chu Han/kana (ke ca dau cau CJK, dau cach) trong mot cau
CJK_RUN = re.compile(r"([0-9.,:%]*[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff](?:[\u3000-\u303f\u3040-\u30ff"
                     r"\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef\s]|[0-9.,:%]+(?=[\u3040-\u30ff\u3400-\u9fff]))*)")


async def synthesize(text: str, voice: str) -> bytes:
    """Nhu _synthesize, them: "[[Tên giọng]]" dau cau -> doc cau do bang giong VieNeu khac; toc do doc."""
    m = VOICE_TAG.match(text)
    if m:
        v = find_voice(m[1])
        voice = f"vieneu:{v}" if v else voice
    text = strip_voice_tags(text)
    if not re.search(r"\w", text):
        return b""
    pcm = await _synthesize(text, voice)
    return await _change_speed(pcm, tts_speed()) if script_of(text) == "vi" else pcm


async def _synthesize(text: str, voice: str) -> bytes:
    """Cau thuan tieng Viet -> giong Viet; co chu Han/kana -> tach doan, moi doan doc bang giong
    cua ngon ngu do (vd "Câu 你好 nghĩa là xin chào")."""
    lang = script_of(text)
    if lang in FOREIGN_TTS:
        return await _synthesize_foreign(text, voice, lang)
    if not CJK_RUN.search(text):
        return await _synthesize_vi(text, voice)
    if lang != "vi":
        # Cau chu yeu tieng Trung/Nhat -> doc ca cau bang giong do (ke ca so: "气温31度")
        return await _synthesize_cjk(text, lang)
    cjk_lang = "ja" if KANA.search(text) else "zh"
    out = bytearray()
    for i, part in enumerate(CJK_RUN.split(text)):
        part = part.strip(" ,;:-")
        if not re.search(r"\w", part):
            continue
        out += await (_synthesize_cjk(part, cjk_lang) if i % 2 else _synthesize_vi(part, voice))
    log.debug("TTS %s: %s", lang, text)
    return bytes(out)


THAI = re.compile(r"[\u0e00-\u0e7f]")
# Giong tieng Anh / Thai: edge-tts, loi thi macOS offline
FOREIGN_TTS = {"en": ("en-US-AvaNeural", "Samantha"), "th": ("th-TH-PremwadeeNeural", "Kanya")}


async def _synthesize_foreign(text: str, voice: str, lang: str) -> bytes:
    """Cau tieng Anh/Thai: giong ElevenLabs dang dung (doc dung tieng do), loi thi edge-tts / macOS."""
    if voice.startswith("eleven:"):
        from . import eleven
        try:
            from .console import settings
            style = getattr(settings, "tts_style", "")
        except Exception:
            style = ""
        try:
            return await eleven.tts(text, voice.split(":", 1)[1], style, lang=lang)
        except Exception as e:
            log.info("ElevenLabs %s khong dung duoc (%s) -> edge-tts", lang, str(e)[:120])
    edge, mac = FOREIGN_TTS[lang]
    if _bad_until.get(edge, 0) < time.monotonic():
        try:
            mp3 = await asyncio.wait_for(_edge(text, edge), TTS_TIMEOUT_S)
            if mp3:
                return await mp3_to_pcm(mp3)
        except Exception as e:
            _bad_until[edge] = time.monotonic() + 120
            log.warning("TTS %s loi (%s) -> giong macOS %s", edge, type(e).__name__, mac)
    return await _say(text, mac)


async def _synthesize_vi(text: str, voice: str) -> bytes:
    """Van ban -> PCM 16k mono.
    edge-tts (online, giong hay) co luc treo -> gioi han 6s, giong loi thi tranh 2 phut;
    neu moi giong online deu loi thi dung ngay macOS 'Linh' (offline) de loa khong bao gio im lang."""
    if voice.startswith("say:"):
        return await _say(text, voice[4:])
    if voice.startswith(("gemini:", "eleven:")):
        from . import eleven, gemini
        try:
            from .console import settings
            style = getattr(settings, "tts_style", "")
        except Exception:
            style = ""
        provider, name = voice.split(":", 1)
        try:
            return await (gemini.tts(text, name, style) if provider == "gemini" else eleven.tts(text, name, style))
        except eleven.TooLong as e:
            log.info("Cau dai (%s) -> doc bang giong mien phi de tiet kiem credit", e)
            voice = "vi-VN-HoaiMyNeural"
        except Exception as e:
            log.warning("TTS %s loi (%s) -> dung giong edge-tts", provider, str(e)[:160])
            voice = "vi-VN-HoaiMyNeural"
    if voice.startswith("vieneu:"):
        try:
            return await asyncio.to_thread(_vieneu_pcm, text, voice[7:])
        except Exception:
            log.exception("VieNeu-TTS loi -> dung giong macOS Linh")
            return await _say(text)
    now = time.monotonic()
    # Chi thu giong da chon (toi da 4s); loi thi sang ngay Linh thay vi doi them giong online khac
    for v in [voice] if _bad_until.get(voice, 0) < now else []:
        try:
            mp3 = await asyncio.wait_for(_edge(text, v), TTS_TIMEOUT_S)
            if mp3:
                _bad_until.pop(v, None)
                return await mp3_to_pcm(mp3)
        except Exception as e:
            _bad_until[v] = time.monotonic() + 120
            log.warning("TTS %s loi (%s) -> doi giong", v, type(e).__name__)
    log.info("edge-tts khong dung duoc -> dung giong macOS Linh (offline)")
    try:
        return await _say(text)
    except Exception:
        log.exception("TTS that bai: %s", text)
        return b""


def split_sentences(text: str) -> list[str]:
    """Cat cau de doc tung cau (giam do tre, co phu de theo cau)."""
    parts = re.split(r"(?<=[。！？])\s*|(?<=[.!?…\n])\s+|\s*(?=\[\[)", text.strip())   # tach ca truoc the [[giọng]]
    return [p.strip() for p in parts if re.search(r"\w", p)]


def split_first(sentence: str) -> list[str]:
    """Cau dau dai -> tach o dau phay som nhat de robo cat tieng ngay (phan sau tong hop song song)."""
    if len(sentence) < 45:
        return [sentence]
    m = re.search(r"[,;:]\s", sentence[8:60])
    if not m:
        return [sentence]
    cut = 8 + m.end()
    return [sentence[:cut].strip(), sentence[cut:].strip()]


def clean_for_speech(text: str) -> str:
    text = re.sub(r"(?m)^\s*(?:[-•*]|\d+[.)])\s+", "", text)   # gach dau dong / danh so
    text = re.sub(r"\s+-\s+(?=[\"“A-ZÀ-Ỹ])", ". ", text)       # "- " giua cau -> ngat cau
    text = re.sub(r"[*_#`>|]", "", text)                       # markdown
    text = re.sub(r"(?<![:;,.!?…])[ \t]*\n+", ". ", text.strip())   # xuong dong (tho) -> ngat cau
    text = re.sub(r"([:;,.!?…])\.(\s)", r"\1\2", text)         # bo dau cham thua sau dau cau
    text = re.sub(r"[\U0001F000-\U0001FFFF☀-➿️]", "", text)   # emoji
    # day chu so dai (vd LLM tu viet 3,14159265...) -> doc tung chu so, toi da 30 so
    text = re.sub(r"\d{9,}", lambda m: " ".join(m[0][:30]) + (" và còn nữa" if len(m[0]) > 30 else ""), text)
    return re.sub(r"\s+", " ", text).strip()
