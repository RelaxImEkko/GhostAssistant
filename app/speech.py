import audioop
import io
import json
import re
import uuid
import wave
from array import array
from urllib.request import Request

from .engines import HTTP, MODELS
from .buffer import FRAME, as_wav

IT_TERMS = ("Техническое собеседование. Python, SQL, PostgreSQL, Redis, Docker, HTTP, "
            "API, REST, Git, Java, Kubernetes, Linux, LEFT JOIN, INNER JOIN, "
            "идемпотентность, индексы, транзакции, микросервисы.")

HYBRID = "hybrid"

# A phonetic match only requests a second opinion. It never authorizes a
# replacement on its own. Match phrases before their individual words.
_JOIN = r"д?ж[ао][йи]н"
_SQL = r"(?:эс\s*кью\s*эл[ь]?|сиквел|ск[ью]+л|с[кq]\s*[уu]?\s*л)"
_API = r"(?:апи|эй\s*пи\s*ай|ап)"
_SPOKEN = {
    "LEFT JOIN": rf"(?:ле[вф]т?|left)\s*{_JOIN}|лефт(?:\s+join)?",
    "INNER JOIN": rf"(?:ин+ер|inner)\s*{_JOIN}|ин+ер\s+join",
    "RIGHT JOIN": rf"(?:райт|right)\s*{_JOIN}",
    "FULL JOIN": rf"(?:фулл?|full)\s*{_JOIN}",
    "JOIN": _JOIN,
    "PostgreSQL": rf"постгре[сз]+(?:\s*(?:{_SQL}|кью\s*эль?|ql|sql))?",
    "MySQL": rf"май\s*{_SQL}",
    "SQL": _SQL,
    "REST API": rf"(?:рест|rest)\s*{_API}",
    "API": r"(?:апи|эй\s*пи\s*ай)",
    "HTTP": r"(?:эйч|аш)\s*ти\s*ти\s*пи",
    "Redis": r"редис[ае]?",
    "Kubernetes": r"куберн[еи]т[ие][сз]",
    "Docker": r"докер(?:а|е|ом)?",
    "Python": r"п[аи]й?тон(?:а|е|ом)?",
    "JavaScript": r"джава\s*скрипт",
    "TypeScript": r"тайп\s*скрипт",
    "Java": r"джав[аеу]",
    "Git": r"гит(?:а|е|ом)?",
    "Linux": r"линукс(?:а|е|ом)?",
    "React": r"ре[аэ]кт(?:а|е|ом)?",
    "Kafka": r"кафк[аиуе]",
    "FastAPI": rf"фаст\s*{_API}",
}
_NAMES = tuple(_SPOKEN)
_CANDIDATES = re.compile(r"\b(?:" + "|".join(f"({p})" for p in _SPOKEN.values()) + r")\b", re.I)


def contextual_terms(text):
    """Resolve ambiguous sounds only in a supporting technical context."""
    def replace(pattern, value):
        nonlocal text
        text = re.sub(pattern, value, text, flags=re.I)

    if re.search(r"архитектур|языков\w* модел|дообучен|генераци\w* с поиском", text, re.I):
        replace(r"\b(?:ра[гк]|рэг|рэк)[ -]*(?=архитектур)", "RAG-")
        replace(r"\b(?:раг|рэг)\b", "RAG")
    if re.search(r"векторн\w* (?:баз|бд|поиск)|поиск\w* по документ|семантическ\w* поиск", text, re.I):
        replace(r"\b(?:э[мн]бе[нд]+инг|[эе]мбендинг|[эе]мбединг)(\w*)\b", r"эмбеддинг\1")
        replace(r"\b(что такое|зачем нужны) (?:энд|эмбен|эмбэн)(?=[?., ]|$)", r"\1 эмбеддинги")
    if re.search(r"\b(?:http|rest|рест|метод\w*|api)\b", text, re.I):
        replace(r"\b(?:под|пут|пуд|put)(\s*(?:и|или|от|,|с)\s*)(?:патч|пач|patch)\b", r"PUT\1PATCH")
        replace(r"\bрест\b", "REST")
    if re.search(r"докер|docker|контейнер|кластер|оркестрац", text, re.I):
        replace(r"\b(?:к[иу]берн[еи]т+[еи][сз]|kibernetes)\b", "Kubernetes")
    replace(r"\b(?:э[мн]бендинг|ембендинг)(\w*)\b", r"эмбеддинг\1")
    replace(r"\bpostgres\s+sql\b", "PostgreSQL")
    replace(r"\b(?:full|фулл?)\s+(?:over|outer|овер|аутер)\s+(?:join|д?ж[ао][йи]н)\b", "FULL OUTER JOIN")
    if re.search(r"\b(?:запрос\w*|таблиц\w*|баз\w* данн\w*|полями)\b", text, re.I):
        replace(r"\b(?:се?кью(?:ри|эл[ь]?)?|си[кг]вел|си кью эл[ь]?|эс кью эл[ь]?)\s*(?=запрос)", "SQL-")
        if re.search(r"таблиц\w*.+пол(?:я|ями)|\b(?:sql|select)\b", text, re.I):
            replace(r"(\bтаблиц\w*\s+)ордер(?:с|з)?\b", r"\1orders")
            replace(r"\b(?:юзер|user)[ _-]*(?:айди|ай ди|id)\b", "user_id")
            replace(r"\b(?:айди|ай ди)\b", "id")
            replace(r"\bамау(?:н)?т\b", "amount")
            replace(r"\b(?:кр[ие]йт(?:ед|ид)?|created)[ _-]+(?:эт|ат|at)(?:ни(?=\s+SQL))?\b", "created_at")
    return text


def recover_table(text, audio, recognize_again):
    """If the lead-in swallowed a table name, re-read only the words after its pause."""
    if not re.search(r"\bтаблиц[аеуы]\s+с полями\b",text,re.I):
        return text
    try:
        pcm = pcm_frames(audio)
        size = 2*FRAME
        energy = [audioop.rms(pcm[i:i+size],2) for i in range(0,len(pcm),size)]
        quiet = max(25, max(energy,default=0)*.035)
        run = 0
        for i, level in enumerate(energy[:min(165,max(0,len(energy)-55))]):
            if level < quiet:
                run += 1
                continue
            if run >= 10 and i - run >= 10:
                # Vary the amount of silence before the phrase only if the first
                # reading still lacks a usable identifier (e.g. a SQL keyword).
                pause = i - run
                for start in ((pause + i) // 2, pause):
                    clip = as_wav(pcm[start*size:])
                    result = refine_terms(text, lambda: contextual_terms(recognize_again(clip)))
                    if not re.search(r"\bтаблиц[аеуы]\s+с полями\b", result, re.I):
                        return result
                return text
            run = 0
    except (wave.Error, EOFError, ValueError):
        pass
    return text


def refine_terms(text, second_pass):
    """Keep GigaAM's wording, punctuation and numbers, even on a noisy retry."""
    text = contextual_terms(text)
    candidates = list(_CANDIDATES.finditer(text))
    # A dangling preposition in a database question can indicate a missing
    # name. Require Whisper to confirm both the noun and the product.
    gap = re.search(r"\b(индекс|запрос|таблиц)\w* (?:в|для) (?=как\w* |что |чем |зачем )", text, re.I)
    missing_table = re.search(r"\bтаблиц[аеуы]\s+(?=с полями\b)", text, re.I)
    if not candidates and not gap and not missing_table:
        return text
    try:
        other = second_pass()
    except Exception:
        return text
    if not other or re.search(r"\b(\w+)(?:[\s,]+\1){2}\b", other, re.I):
        return text
    if missing_table:
        # Accept a missing identifier only when the second transcript corroborates the schema.
        table = re.search(r"\bтаблиц[аеуы]\s+([a-z_]\w*)\s+с полями\b", other, re.I)
        if table and table[1].casefold() not in {"order","select","group","user","table","from"}:
            def identifiers(value):
                return set(re.findall(r"\b[a-z_][a-z0-9_]*\b", value.lower()))
            if len(identifiers(text[missing_table.end():]) & identifiers(other[table.end():])) >= 2:
                text = text[:missing_table.end()] + table[1] + " " + text[missing_table.end():]
                candidates = list(_CANDIDATES.finditer(text))
    if gap:
        product = re.search(rf"\b{gap[1]}\w* (?:в|для) (PostgreSQL|MySQL|SQLite|MongoDB|ClickHouse|Redis)\b",
                            other, re.I)
        if product:
            end = gap.end()
            text = text[:end] + product[1] + "? " + text[end].upper() + text[end+1:]
            candidates = list(_CANDIDATES.finditer(text))
    pieces, offset, confirmed = [], 0, {}
    for match in candidates:
        name = _NAMES[match.lastindex - 1]
        # A Latin spelling already present in both transcripts proves nothing
        # about an additional ambiguous Russian word.
        if name not in confirmed:
            pattern = re.compile(rf"\b{re.escape(name)}\b", re.I)
            confirmed[name] = len(pattern.findall(other)) - len(pattern.findall(text))
        if confirmed[name] <= 0:
            continue
        confirmed[name] -= 1
        pieces.extend((text[offset:match.start()], name))
        offset = match.end()
    return "".join(pieces) + text[offset:]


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
