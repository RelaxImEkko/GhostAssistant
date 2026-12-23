import threading
from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass

from PySide6.QtCore import QThread, Signal

from .answers import (CONTEXT_INSTRUCTIONS, DETAILS, INSTRUCTIONS, OUTLINE, REFERENCE_INSTRUCTIONS,
                      SERIES_INSTRUCTIONS, stream_answer)
from .engines import AUDIO, HOME, answer_engine, speech_engine
from .grounding import Evidence
from .phrasing import compose
from .profile import Profile
from .questions import QuestionGroup, question_parts
from .speech import IT_TERMS, RussianSpeech, recognize
from .tasks import ScreenTask, TASK_INSTRUCTIONS, TASK_TOKENS
from .vision import ScreenFrame, analyze, vision_engine


@dataclass(frozen=True)
class SpokenQuestion:
    audio: bytes
    context: str


class Session(QThread):
    """Keep the models warm. While one request runs only the newest may wait."""
    status = Signal(str)
    ready = Signal()
    failed = Signal(str)
    update = Signal(int, str, str)

    def __init__(self):
        super().__init__()
        self.shutdown = threading.Event()
        self.changed = threading.Condition()
        self.current = 0
        self.detailed = True
        self.vision_stack = ExitStack()
        self.vision_server = None
        self.pending = None
        self.processes = []
        self.russian = None
        self.stt_url = None
        self.speech_lock = threading.Lock()

    def replace(self, content=None, *, use_russian=False, profile=Profile()):
        with self.changed:
            self.current += 1
            self.pending = (self.current, content, use_russian, profile) if content else None
            self.changed.notify()
            return self.current

    def stop(self):
        self.shutdown.set()
        self.replace()
        vision = self.vision_server
        if vision and vision[1].poll() is None:
            vision[1].terminate()
        for proc in self.processes.copy():
            if proc.poll() is None:
                proc.terminate()

    def run(self):
        try:
            self.status.emit("Загрузка GigaAM…")
            warmup = AUDIO / "00.wav"
            try:
                self.russian = RussianSpeech()
                if warmup.is_file():
                    self.russian.recognize(warmup.read_bytes())
            except Exception:
                # The existing Whisper installation also works without ONNX.
                self.russian = None
            if self.shutdown.is_set():
                return
            self.status.emit("Загрузка Whisper…")
            with speech_engine("small", audio_ctx=576, shutdown=self.shutdown) as (stt, wp, _):
                self.processes = [wp]
                self.status.emit("Загрузка Qwen…")
                with answer_engine(self.shutdown) as (llm, lp, _):
                    self.processes.append(lp)
                    if self.shutdown.is_set():
                        return
                    self.status.emit("Прогрев моделей…")
                    if warmup.is_file():
                        recognize(stt, warmup.read_bytes(), IT_TERMS)
                    for _ in stream_answer(llm, "Привет", max_tokens=4):
                        if self.shutdown.is_set():
                            return
                    self.stt_url = stt
                    self.ready.emit()
                    self.listen(stt, llm)
        except Exception as exc:
            if not self.shutdown.is_set():
                if isinstance(exc, FileNotFoundError):
                    self.failed.emit(f"Нет файла модели или движка. Проверьте папку {HOME}.")
                else:
                    self.failed.emit("Не удалось запустить модели. Закройте другие копии и повторите.")
        finally:
            self.vision_stack.close()
            self.vision_server = None
            self.stt_url = None
            self.russian = None
            self.processes = []

    def vision_url(self):
        if self.vision_server and self.vision_server[1].poll() is None:
            return self.vision_server[0]
        self.vision_stack.close()
        self.vision_server = self.vision_stack.enter_context(vision_engine(self.shutdown))
        return self.vision_server[0]

    def listen(self, stt, llm):
        while not self.shutdown.is_set():
            with self.changed:
                self.changed.wait_for(lambda: self.pending or self.shutdown.is_set(), timeout=1)
                if self.shutdown.is_set():
                    break
                if any(p.poll() is not None for p in self.processes):
                    raise RuntimeError("Engine stopped")
                if not self.pending:
                    continue
                ident, content, use_russian, profile = self.pending
                self.pending = None
            try:
                self.respond(ident, content, stt, llm, use_russian, profile)
            except Exception:
                if ident == self.current:
                    self.update.emit(ident, "error", "Ошибка обработки. Повторите запрос или сократите вопрос.")
            finally:
                del content, profile

    def transcribe(self, audio, use_russian, stt=None):
        with self.speech_lock:
            if use_russian and self.russian is not None:
                return self.russian.recognize(audio)
            return recognize(stt or self.stt_url, audio, IT_TERMS)

    def respond(self, ident, content, stt, llm, use_russian=False, profile=Profile()):
        if isinstance(content, ScreenFrame):
            analyze(self, ident, content, llm)
            return
        if isinstance(content, ScreenTask):
            if ident != self.current:
                return
            for _, piece in stream_answer(llm, content.prompt, instructions=TASK_INSTRUCTIONS, max_tokens=TASK_TOKENS):
                if ident != self.current:
                    return
                self.update.emit(ident, "piece", piece)
            if ident == self.current:
                self.update.emit(ident, "done", "")
            return
        context = ""
        if isinstance(content, SpokenQuestion):
            context, content = content.context, content.audio
        if isinstance(content, bytes):
            content = self.transcribe(content, use_russian, stt)
            if ident != self.current:
                return
            if not content:
                self.update.emit(ident, "error", "Речь не распознана. Проверьте устройство и громкость.")
                return
            self.update.emit(ident, "question", content)
        group = content if isinstance(content, QuestionGroup) else QuestionGroup(question_parts(content), context)
        evidence = Evidence(profile)
        grounded = evidence.series(group.parts)
        if ident != self.current:
            return
        if grounded and all(grounded):
            self.update.emit(ident, "piece", compose(grounded))
        elif any(grounded):
            for i, (part, fact) in enumerate(zip(group.parts, grounded), 1):
                if ident != self.current:
                    return
                if len(group.parts) > 1:
                    prefix = "\n\n" if i > 1 else ""
                    self.update.emit(ident, "piece", f"{prefix}{i}. ")
                if fact:
                    self.update.emit(ident, "piece", compose([fact]))
                else:
                    sub = QuestionGroup((part,), (group.context + "\n" + "\n".join(group.parts[:i-1]))[-850:])
                    self.explain(ident, llm, sub, evidence, brief=True)
        else:
            self.explain(ident, llm, group, evidence)
        if ident == self.current:
            self.update.emit(ident, "done", "")

    def explain(self, ident, llm, group, evidence, brief=False):
        multiple = len(group.parts) > 1
        outline = self.detailed and not brief
        instructions = OUTLINE if outline else INSTRUCTIONS
        if multiple:
            instructions = SERIES_INSTRUCTIONS
        suffix = CONTEXT_INSTRUCTIONS if "Кандидат — " in group.context else ""
        suffix += REFERENCE_INSTRUCTIONS
        reference = evidence.reference(group.text)
        prompt = group.prompt
        if reference:
            prompt += "\n\nМатериалы для справки\n" + reference
        limit = min(640, 120 * len(group.parts)) if multiple else (200 if outline else 160)
        sections = [("", instructions, limit)]
        if outline:
            sections.extend(DETAILS)
        notes = ""
        for header, guide, budget in sections:
            if ident != self.current:
                return
            first = True
            extra = "\n\nУже показанные тезисы для связности ответа\n" + notes[:520] if notes else ""
            response = stream_answer(llm, prompt + extra, instructions=guide + suffix, max_tokens=budget)
            for _, piece in response:
                if ident != self.current:
                    return
                if not header:
                    notes += piece
                if first and header:
                    piece = piece.lstrip()
                    if not piece:
                        continue
                    piece = "\n\n" + header + "\n" + piece
                first = False
                self.update.emit(ident, "piece", piece)
            if first:
                break


class Transcriber(QThread):
    """Keep listening during generation. A comment must not interrupt an answer."""
    result = Signal(int, float, float, str, bool)
    own_result = Signal(int, float, str, bool)

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.changed = threading.Condition()
        self.queue = deque(maxlen=8)
        self.closed = False
        self.serial = 0
        self.discarded = 0
        self.mic_discarded = 0

    def enqueue(self, started, stamp, audio, use_russian, *, microphone=False):
        with self.changed:
            self.serial += 1
            self.queue.append((self.serial, started, stamp, audio, use_russian, microphone))
            self.changed.notify()
            return self.serial

    def clear(self):
        with self.changed:
            self.discarded = self.serial
            self.queue.clear()

    def clear_mic(self):
        with self.changed:
            self.mic_discarded = self.serial
            self.queue = deque((item for item in self.queue if not item[-1]), maxlen=self.queue.maxlen)

    def stop(self):
        with self.changed:
            self.closed = True
            self.queue.clear()
            self.changed.notify()

    def run(self):
        while True:
            with self.changed:
                self.changed.wait_for(lambda: self.queue or self.closed)
                if self.closed:
                    return
                serial, started, stamp, audio, use_russian, microphone = self.queue.popleft()
            try:
                text = self.session.transcribe(audio, use_russian)
                failed = False
            except Exception:
                text, failed = "", True
            finally:
                del audio
            if microphone:
                self.own_result.emit(serial, stamp, text, failed)
            else:
                self.result.emit(serial, started, stamp, text, failed)
            del text
