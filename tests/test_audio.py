import io
import unittest
import wave
from unittest.mock import patch

from app.audio import Loopback, Microphone, Output, microphones
from app.buffer import FRAME, MAX_FRAMES, RecentAudio
from app.engines import LOCAL


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.b = RecentAudio()

    def feed(self, begin, count, value):
        for i in range(count):
            self.b.add(value.to_bytes(2, "little") * FRAME, begin + i / 50)

    def test_silence_click_expiry(self):
        self.feed(0, 100, 0)
        self.feed(2, 1, 3000)
        self.assertIsNone(self.b.question(2.1))
        self.feed(2.1, 40, 35)
        self.assertTrue(self.b.question(3))
        self.assertIsNone(self.b.question(10))
        self.assertEqual(self.b.level(14), 0)
        self.assertFalse(self.b.frames)

    def test_break_between_questions(self):
        self.feed(0, 35, 10000)
        self.feed(0.7, 85, 0)
        self.feed(2.4, 30, 8000)
        self.feed(3, 25, 0)
        self.feed(3.5, 25, 7500)
        with wave.open(io.BytesIO(self.b.question(4))) as wav:
            self.assertEqual(wav.getparams()[:3], (1, 2, 16000))
            self.assertEqual(wav.getnframes(), 88 * FRAME)

    def test_bounded_and_clear(self):
        self.feed(0, 1100, 900)
        self.assertEqual(len(self.b.frames), MAX_FRAMES)
        self.b.clear()
        self.assertIsNone(self.b.question(22))


class LoopbackTests(unittest.TestCase):
    @patch("app.audio.pa.PyAudio")
    def test_microphone_has_a_separate_buffer_and_no_fallback(self, factory):
        source = Loopback()
        api = source.api
        api.get_host_api_info_by_type.return_value = {"index": 2, "defaultInputDevice": 1}
        api.get_device_count.return_value = 2
        api.get_device_info_by_index.side_effect = lambda i: {
            "hostApi": 2, "name": str(i), "isLoopbackDevice": i == 0,
            "maxInputChannels": 1, "defaultSampleRate": 48000}
        self.assertEqual(microphones(api), [Microphone("1", 1, 1, 48000)])
        source.start(Output("Speaker", 0, None, 1, 48000))
        self.assertEqual(api.open.call_count, 1)
        with self.assertRaises(ValueError):
            source.start_mic(Microphone("0", 0, 1, 48000))
        source.start_mic(microphones(api)[0])
        self.assertEqual(api.open.call_args.kwargs["input_device_index"], 1)
        receive = api.open.call_args.kwargs["stream_callback"]
        for _ in range(14):
            receive(b"\x10\x20" * 960, 960, {}, 0)
        self.assertTrue(source.mic_buffer.question())
        self.assertIsNone(source.buffer.question())
        source.stop()
        self.assertFalse(source.mic_active())
        self.assertIsNone(source.mic_buffer.question())
        source.close()

    @patch("app.audio.pa.PyAudio")
    def test_microphone_is_rejected(self, factory):
        source = Loopback()
        source.api.get_device_info_by_index.return_value = {"isLoopbackDevice": False}
        with self.assertRaises(ValueError):
            source.start(Output("Not a speaker", 1, None, 1, 48000))
        source.api.open.assert_not_called()
        source.close()

    @patch("app.audio.pa.PyAudio")
    def test_packet_roundtrip(self, factory):
        for rate in (48000, 96000):
            audio = Loopback()
            device = Output("Simulated", 5, 6, 2, rate)
            audio.start(device)
            receive = audio.api.open.call_args.kwargs["stream_callback"]
            audio.play_example(device, LOCAL / "audio/04.wav")
            play = audio.api.open.call_args.kwargs["stream_callback"]
            for _ in range(300):
                block, done = play(None, rate // 50, {}, 0)
                receive(block, rate // 50, {}, 0)
                if done:
                    break
            clip = audio.buffer.question()
            self.assertIsNotNone(clip)
            with wave.open(io.BytesIO(clip)) as wav:
                self.assertAlmostEqual(wav.getnframes() / 16000, 4.95, delta=.25)
            audio.stop()
            self.assertIsNone(audio.buffer.question())
            audio.close()
