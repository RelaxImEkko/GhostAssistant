"""Split the playback stream into utterances, including when WASAPI stops callbacks."""
from collections import deque

import webrtcvad

from .buffer import MIN_RMS, RATE, as_wav


class Segmenter:
    def __init__(self, silence=.55):
        self.silence = silence
        self.reset()

    def reset(self):
        self.vad = webrtcvad.Vad(2)
        self.preroll = deque(maxlen=10)
        self.frames = deque(maxlen=25 * 50)
        self.voiced = 0
        self.started = None
        self.last = None

    @property
    def speaking(self):
        return self.voiced >= 9

    def finish(self, now, result):
        if self.last is None or now - self.last < self.silence:
            return
        if self.speaking:
            result.append((self.started, self.last, as_wav(b"".join(self.frames))))
        self.reset()

    def feed(self, frames, now):
        result = []
        for stamp, rms, pcm in frames:
            self.finish(stamp, result)
            voice = self.vad.is_speech(pcm, RATE) and rms >= MIN_RMS
            if self.last is None:
                if not voice:
                    self.preroll.append(pcm)
                    continue
                self.frames.extend(self.preroll)
                self.preroll.clear()
                self.started = stamp
            if voice:
                self.last = stamp
                self.voiced += 1
            self.frames.append(pcm)
        self.finish(now, result)
        return result
