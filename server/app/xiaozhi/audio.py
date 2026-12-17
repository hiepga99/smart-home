"""Opus encode/decode, VAD, va khung nhi phan theo giao thuc XiaoZhi (v1/v2/v3)."""
import asyncio
import ctypes.util
import logging
import struct

import numpy as np
import webrtcvad

# opuslib tim libopus bang ctypes; tren Mac Homebrew nam o /opt/homebrew/lib
_find = ctypes.util.find_library
ctypes.util.find_library = lambda n: (
    _find(n) or ("/opt/homebrew/lib/libopus.dylib" if n == "opus" else None))
import opuslib  # noqa: E402

ctypes.util.find_library = _find

log = logging.getLogger("audio")
SAMPLE_RATE = 16000
FRAME_MS = 60
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000   # 960


class OpusCodec:
    def __init__(self):
        self.dec = opuslib.Decoder(SAMPLE_RATE, 1)
        self.enc = opuslib.Encoder(SAMPLE_RATE, 1, opuslib.APPLICATION_VOIP)

    def decode(self, packet: bytes) -> bytes:
        # frame_size la so mau TOI DA: cho phep goi 20-120ms tu cac firmware khac nhau
        return self.dec.decode(packet, FRAME_SAMPLES * 2)

    def encode_pcm(self, pcm: bytes) -> list[bytes]:
        """PCM s16le 16k mono -> danh sach goi Opus 60ms."""
        step = FRAME_SAMPLES * 2
        out = []
        for i in range(0, len(pcm), step):
            chunk = pcm[i:i + step]
            if len(chunk) < step:
                chunk += b"\x00" * (step - len(chunk))
            out.append(self.enc.encode(chunk, FRAME_SAMPLES))
        return out


# ---------- khung nhi phan (Protocol-Version header)
def unpack(version: int, data: bytes) -> tuple[int, bytes]:
    """-> (type, payload). type 0 = audio opus."""
    if version == 2 and len(data) >= 16:
        _, typ, _, _, size = struct.unpack(">HHIII", data[:16])
        return typ, data[16:16 + size]
    if version == 3 and len(data) >= 4:
        typ, _, size = struct.unpack(">BBH", data[:4])
        return typ, data[4:4 + size]
    return 0, data


def pack(version: int, payload: bytes, ts_ms: int = 0) -> bytes:
    if version == 2:
        return struct.pack(">HHIII", 2, 0, 0, ts_ms, len(payload)) + payload
    if version == 3:
        return struct.pack(">BBH", 0, 0, len(payload)) + payload
    return payload


# ---------- VAD: phat hien bat dau / ket thuc cau noi
class Vad:
    """Cat cau noi cua NGUOI DUNG GAN ROBO, bo tieng noi chuyen xung quanh.

    - Bat dau cau: >=100ms tieng noi to hon han muc on nen (on nen tu hoc khi im lang).
    - Trong cau: bam theo do to giong nguoi dung (dinh, giam cham). Tieng noi xa/nho hon
      giong nguoi dung qua NEAR_RATIO (~ -10 dB) duoc coi nhu im lang -> nguoi dung ngung noi
      la cat cau, du xung quanh van co nguoi noi chuyen.
    - Nho do to giong nguoi dung qua cac cau: tieng nho hon nhieu (nguoi o xa) khong mo cau moi.
    - Bo phan duoi im lang/tieng xa o cuoi cau truoc khi dua cho may nghe (STT).
    """
    NEAR_RATIO = 0.4          # tieng < 40% do to giong nguoi dung (~ -8 dB) -> khong tinh la dang noi
    PEAK_DECAY = 0.996        # moi khung 20ms (~ -1.7 dB/giay)

    def __init__(self, aggressiveness: int = 3, end_silence_ms: int = 550, max_ms: int = 8000):
        self.vad = webrtcvad.Vad(aggressiveness)
        self.end_frames = end_silence_ms // 20
        self.max_frames = max_ms // 20
        self.reset()

    noise_rms = 0.0   # muc on nen (hoc dan, giu qua cac lan reset)
    user_peak = 0.0   # do to giong nguoi dung o cac cau truoc (giu qua cac lan reset)
    noise_buf = b""   # ~1s tieng on nen gan nhat (de loc nhieu cau noi)

    @staticmethod
    def _rms(frame: bytes) -> float:
        a = np.frombuffer(frame, dtype=np.int16).astype(np.float32) / 32768.0
        return float(np.sqrt(np.mean(a * a))) if a.size else 0.0

    def reset(self):
        self.buf = bytearray()
        self.loud = 0        # so khung tieng noi gan (cua nguoi dung)
        self.speaking = False
        self.silence = 0
        self.voiced = 0
        self.frames = 0
        self.peak = 0.0      # do to giong nguoi dung trong cau hien tai
        self.last_near = 0   # so byte cua buf tinh den khung "gan" cuoi cung

    def push(self, pcm: bytes) -> bytes | None:
        """Them PCM (60ms). Tra ve ca cau noi khi nguoi dung noi xong, nguoc lai None."""
        for i in range(0, len(pcm) - 639, 640):         # 20ms = 320 mau = 640 byte
            frame = pcm[i:i + 640]
            rms = self._rms(frame)
            # Mic co AGC -> on nen bi khuech dai; chi coi la "noi" khi to hon han muc on
            loud_enough = rms > max(0.01, self.noise_rms * 3)
            speech = loud_enough and self.vad.is_speech(frame, SAMPLE_RATE)
            if not self.speaking and not speech:
                self.noise_rms = rms if not self.noise_rms else 0.98 * self.noise_rms + 0.02 * rms
                Vad.noise_buf = (Vad.noise_buf + frame)[-640 * 50:]
            if self.speaking:
                self.peak *= self.PEAK_DECAY
                near = speech and rms >= self.peak * self.NEAR_RATIO
                if near:
                    self.peak = max(self.peak, rms)
                self.buf += frame
                self.frames += 1
                self.loud += near
                self.silence = 0 if near else self.silence + 1
                if near:
                    self.last_near = len(self.buf)
                if self.silence >= self.end_frames or self.frames >= self.max_frames:
                    return self.finish()
            elif speech and rms >= Vad.user_peak * self.NEAR_RATIO * 0.8:   # tieng xa khong mo cau moi
                self.voiced += 1
                self.loud += 1
                self.peak = max(self.peak, rms)
                self.buf += frame
                if self.voiced >= 5:        # >=100ms co tieng -> bat dau cau
                    self.speaking = True
                    self.last_near = len(self.buf)
            else:
                self.voiced = 0
                self.loud = 0
                self.peak = 0.0
                self.buf = self.buf[-640 * 10:]   # giu 200ms dem dau cau
        return None

    def finish(self) -> bytes | None:
        # Can it nhat 0.3s tieng noi gan, neu khong coi la tieng on
        audio = None
        if self.speaking and self.loud >= 15:
            end = min(len(self.buf), self.last_near + 640 * 15)   # giu 300ms sau tieng cuoi
            audio = denoise(bytes(self.buf[:end]), Vad.noise_buf)
            Vad.user_peak = self.peak if not Vad.user_peak else 0.6 * Vad.user_peak + 0.4 * self.peak
        self.reset()
        return audio


def denoise(pcm: bytes, noise: bytes = b"", strength: float = 1.6, floor: float = 0.12) -> bytes:
    """Loc nhieu nen (quat, dieu hoa, xe...) bang tru pho: hoc pho tieng on luc im lang roi giam
    cac tan so ma tieng on chiem uu the; cat tieng u duoi 90 Hz. Loi -> tra nguyen ban."""
    try:
        from scipy.ndimage import uniform_filter1d
        from scipy.signal import istft, stft
        x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        if x.size < 1024:
            return pcm
        kw = dict(fs=SAMPLE_RATE, nperseg=512, noverlap=384)
        f, _, z = stft(x, **kw)
        mag = np.abs(z)
        n = np.frombuffer(noise, dtype=np.int16).astype(np.float32)
        if n.size >= SAMPLE_RATE // 2:
            nmag = np.abs(stft(n, **kw)[2]).mean(axis=1)
        else:                                   # chua co mau on -> lay muc thap cua chinh cau noi
            nmag = np.percentile(mag, 15, axis=1)
        gain = np.clip(1.0 - strength * nmag[:, None] / (mag + 1e-6), floor, 1.0)
        gain = uniform_filter1d(gain, 3, axis=1)   # muot theo thoi gian -> it tieng "lep bep"
        gain[f < 90] = 0.05
        y = istft(z * gain, **kw)[1][:x.size]
        return np.clip(y, -32768, 32767).astype(np.int16).tobytes()
    except Exception:
        log.exception("Loc nhieu loi")
        return pcm


async def mp3_to_pcm(mp3: bytes) -> bytes:
    """MP3 (edge-tts) -> PCM s16le 16k mono bang ffmpeg."""
    p = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-f", "s16le",
        "-ar", str(SAMPLE_RATE), "-ac", "1", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    out, _ = await p.communicate(mp3)
    return out


def pcm_to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
