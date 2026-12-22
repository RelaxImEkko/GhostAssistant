"""Short-lived mono PCM buffer. Times use the same monotonic clock as capture."""
import audioop
import io
import threading
import time
import wave
from collections import deque

RATE = 16000
FRAME = RATE // 50  # 20 ms
MAX_FRAMES = 520
MIN_RMS = 15


class RecentAudio:
    def __init__(self):
        self.lock = threading.Lock()
        self.frames = deque(maxlen=MAX_FRAMES)
        self.unread = deque(maxlen=MAX_FRAMES)

    def clear(self):
        with self.lock:
            self.frames.clear()
            self.unread.clear()

    def drain(self):
        """Return each capture frame to the endpoint detector at most once."""
        with self.lock:
            batch = list(self.unread)
            self.unread.clear()
        return batch

    def add(self, pcm, now=None):
        stamp = time.monotonic() if now is None else now
        energy = audioop.rms(pcm, 2)
        with self.lock:
            frame = (stamp, energy, pcm)
            self.frames.append(frame)
            self.unread.append(frame)

    def level(self, now=None):
        stamp = time.monotonic() if now is None else now
        with self.lock:
            while self.frames and self.frames[0][0] < stamp - MAX_FRAMES / 50:
                self.frames.popleft()
            return max((rms for t, rms, _ in reversed(self.frames) if t > stamp - .12), default=0)

    def question(self, now=None):
        """Return the last connected utterance, or None for silence/short clicks."""
        stamp = time.monotonic() if now is None else now
        with self.lock:
            frames = list(self.frames)
        start = end = None
        voiced = 0
        for i in range(len(frames) - 1, -1, -1):
            t, rms, _ = frames[i]
            if stamp - t > MAX_FRAMES / 50:
                break
            if rms < MIN_RMS:
                continue
            if start is not None and (frames[start][0] - t > 1.3 or start - i > 65):
                break
            if end is None:
                if stamp - t > 7:
                    return None
                end = i
            start = i
            voiced += 1
        if voiced < 9:
            return None
        clip = b"".join(f[2] for f in frames[max(0, start - 8):end + 9])
        return as_wav(clip)


def as_wav(clip):
    peak = audioop.max(clip, 2)
    if peak < 6000:
        clip = audioop.mul(clip, 2, min(32, 12000 / max(peak, 1)))
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(clip)
    return output.getvalue()
