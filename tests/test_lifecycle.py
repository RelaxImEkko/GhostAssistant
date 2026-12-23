"""Accelerated replay on a synthetic fixture. No live devices or model servers."""
import unittest

from app.buffer import FRAME, MAX_FRAMES, RecentAudio
from app.engines import AUDIO
from app.questions import Dialogue, SPOKEN_LIMIT
from app.segments import Segmenter
from app.session import Session, Transcriber
from app.speech import pcm_frames


class LifecycleTests(unittest.TestCase):
    def test_45_virtual_minutes_of_audio_and_request_replacement(self):
        buffer, segmenter = RecentAudio(), Segmenter()
        speech = pcm_frames((AUDIO / "00.wav").read_bytes())
        frames = [speech[i:i+2*FRAME] for i in range(0, len(speech), 2*FRAME)]
        silence = bytes(2*FRAME)
        session = Session()
        queue = Transcriber(session)
        dialogue = Dialogue()
        turns = 0
        for minute in range(45):
            # One prerecorded question each minute, delivered in 100 ms batches.
            for index in range(60 * 50):
                now = minute * 60 + index / 50
                sample = frames[index] if index < len(frames) else silence
                buffer.add(sample.ljust(2*FRAME, b"\0"), now)
                if index % 5 == 4:
                    for start, end, audio in segmenter.feed(buffer.drain(), now):
                        turns += 1
                        queue.enqueue(start, end, audio, True)
                        group = dialogue.hear(end, "Чем отличается файл от папки?")
                        self.assertIsNotNone(group)
                        session.replace(group)
                        for k in range(3):
                            dialogue.hear(end + 1 + k, f"Тестовая фраза {k}", microphone=True)
            self.assertLessEqual(len(buffer.frames), MAX_FRAMES)
            self.assertLessEqual(len(dialogue.spoken), SPOKEN_LIMIT)
            self.assertLessEqual(len(queue.queue), 8)
            if minute in (10, 25, 35):
                queue.clear()
                buffer.clear()
                segmenter.reset()
                dialogue.clear()
                session.replace()
                self.assertIsNone(session.pending)
                self.assertFalse(queue.queue)
        self.assertEqual(turns, 45)
        self.assertEqual(len(dialogue.spoken), SPOKEN_LIMIT)
        queue.stop()
        session.stop()
        self.assertFalse(queue.queue)
        self.assertIsNone(session.pending)
