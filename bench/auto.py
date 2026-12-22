"""Exercise automatic detection on local, synthetic recordings without playback."""
import re
import wave

from app.buffer import FRAME, RecentAudio
from app.questions import Dialogue
from app.segments import Segmenter
from app.speech import RussianSpeech
from .prepare import AUDIO, ROOT, audio_path, synthesize

NEUTRAL = AUDIO.parent / "neutral"


def clips():
    line = next(s for s in (ROOT / "TEST.md").read_text(encoding="utf-8").splitlines()
                if s.startswith("**Автоматический запуск."))
    statements = re.findall("«([^»]+)»", line)
    assert len(statements) == 10
    synthesize([s + "." for s in statements], NEUTRAL)
    for i in range(10):
        yield False, NEUTRAL / f"{i:02}.wav"
        yield True, audio_path(i + 1)


def frames(path):
    with wave.open(str(path), "rb") as wav:
        assert wav.getparams()[:3] == (1, 2, 16000)
        while frame := wav.readframes(FRAME):
            yield frame.ljust(2 * FRAME, b"\0")


def main():
    model = RussianSpeech()
    dialogue = Dialogue()
    audio = RecentAudio()
    detector = Segmenter()
    now = 0
    hits = false = extra = 0
    for question, path in clips():
        count = 0
        words = []
        turns = []
        for frame in frames(path):
            audio.add(frame, now)
            now += .02
            turns.extend(detector.feed(audio.drain(), now))
        now += 1
        turns.extend(detector.feed([], now))
        for started, stamp, wav in turns:
            text = model.recognize(wav)
            count += dialogue.hear(stamp, text, started=started) is not None
            words.append(text)
        if question:
            hits += count > 0
            extra += max(0, count - 1)
        else:
            false += count
        print(path.name, count, " | ".join(words))
    print(f"Detected {hits}/10, false triggers {false}/10, duplicates {extra}")
    if hits < 8 or false > 1 or extra:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
