import io
import unittest
import wave
from unittest.mock import patch

from app.speech import recognize
from bench.prepare import audio_path, questions
from bench.run import check_silence, reply, simulate_input


class BenchChecks(unittest.TestCase):
    def test_set(self):
        prompts = questions()
        self.assertEqual(len(prompts), 11)
        self.assertEqual(len(set(prompts)), 11)
        for i in range(len(prompts)):
            path = audio_path(i)
            data = simulate_input(path, paced=False)
            with wave.open(io.BytesIO(data), "rb") as wav:
                self.assertEqual(wav.getparams()[:3], (1, 2, 16000))
                self.assertGreater(wav.getnframes(), 16000)
            self.assertEqual(data, path.read_bytes())

    @patch("app.speech.HTTP.open")
    def test_silence_does_not_invoke_model(self, request):
        check_silence("http://127.0.0.1")
        request.assert_not_called()

    def test_invalid_audio(self):
        wrong = io.BytesIO()
        with wave.open(wrong, "wb") as w:
            w.setparams((2, 2, 48000, 0, "NONE", ""))
            w.writeframes(bytes(1024))
        with self.assertRaises(ValueError):
            recognize("http://127.0.0.1", wrong.getvalue())

    def test_timing_includes_speech(self):
        stream = [(21.5, "Версия 3."), (21.9, "13."), (22.5, " Ещё.")]
        with patch("bench.run.stream_answer", return_value=stream):
            metrics = reply("unused", "test", 20.0)
        self.assertEqual(metrics["first_token"], 1.5)
        self.assertEqual(metrics["sentence_times"], [1.9, 2.5])
        self.assertEqual(metrics["complete"], 2.5)


if __name__ == "__main__":
    unittest.main()
