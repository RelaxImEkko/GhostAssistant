import io
import json
import uuid
import wave
from array import array
from urllib.request import Request

from .engines import HTTP

IT_TERMS = ("Техническое собеседование. Python, SQL, PostgreSQL, Redis, Docker, HTTP, "
            "API, REST, Git, Java, Kubernetes, Linux, LEFT JOIN, INNER JOIN, "
            "идемпотентность, индексы, транзакции, микросервисы.")


def recognize(url, audio, prompt=""):
    """Return a single Russian utterance from a 16 kHz PCM WAV in memory."""
    with wave.open(io.BytesIO(audio), "rb") as wav:
        if wav.getparams()[:3] != (1, 2, 16000):
            raise ValueError("Expected mono, 16-bit, 16 kHz")
        samples = array("h", wav.readframes(wav.getnframes()))
        if not any(abs(n) > 100 for n in samples):
            return ""
    boundary = uuid.uuid4().hex
    fields = {"language": "ru", "response_format": "json", "temperature": "0.0",
              "temperature_inc": "0", "prompt": prompt}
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
