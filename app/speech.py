import io
import json
import uuid
import wave
from array import array
from urllib.request import Request

from .engines import HTTP, MODELS

IT_TERMS = ("Техническое собеседование. Python, SQL, PostgreSQL, Redis, Docker, HTTP, "
            "API, REST, Git, Java, Kubernetes, Linux, LEFT JOIN, INNER JOIN, "
            "идемпотентность, индексы, транзакции, микросервисы.")


def pcm_frames(audio):
    with wave.open(io.BytesIO(audio), "rb") as wav:
        if wav.getparams()[:3] != (1, 2, 16000):
            raise ValueError("Expected mono, 16-bit, 16 kHz")
        return wav.readframes(wav.getnframes())


class RussianSpeech:
    """Local Russian speech model. Import dependencies only when requested."""
    def __init__(self):
        import onnx_asr
        import onnxruntime as ort

        folder = MODELS / "gigaam-v4"
        if not (folder / "v4_rnnt_encoder.int8.onnx").is_file():
            raise FileNotFoundError(folder)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.model = onnx_asr.load_model(
            "gigaam-v4-e2e-rnnt", path=folder, quantization="int8",
            providers=["CPUExecutionProvider"], sess_options=options)

    def recognize(self, audio):
        import numpy as np

        samples = np.frombuffer(pcm_frames(audio), dtype="<i2").astype(np.float32)
        if samples.size == 0 or np.max(np.abs(samples)) <= 100:
            return ""
        return self.model.recognize(samples / 32768, sample_rate=16000).strip()


def recognize(url, audio, prompt=""):
    """Return a single Russian utterance from a 16 kHz PCM WAV in memory."""
    samples = array("h", pcm_frames(audio))
    if not any(abs(n) > 100 for n in samples):
        return ""
    boundary = uuid.uuid4().hex
    fields = {"language": "ru", "response_format": "json", "temperature": "0.0",
              "temperature_inc": "0", "prompt": prompt}
    if len(samples) > 168000:  # Automatic turns can exceed the short manual context.
        fields["audio_ctx"] = "0"
    data = b"".join(
        (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n').encode()
        for name, value in fields.items()
    )
    data += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="question.wav"'
             '\r\nContent-Type: audio/wav\r\n\r\n').encode()
    data += audio + f"\r\n--{boundary}--\r\n".encode()
    req = Request(url + "/inference", data,
                  {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with HTTP.open(req, timeout=60) as resp:
        return json.load(resp)["text"].strip()
