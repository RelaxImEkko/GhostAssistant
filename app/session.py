import threading

from PySide6.QtCore import QThread, Signal

from .answers import stream_answer
from .engines import LOCAL, answer_engine, speech_engine
from .speech import IT_TERMS, RussianSpeech, recognize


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
        self.pending = None
        self.processes = []
        self.russian = None

    def replace(self, content=None, *, use_russian=False):
        with self.changed:
            self.current += 1
            self.pending = (self.current, content, use_russian) if content else None
            self.changed.notify()
            return self.current

    def stop(self):
        self.shutdown.set()
        self.replace()
        for proc in self.processes.copy():
            if proc.poll() is None:
                proc.terminate()

    def run(self):
        try:
            self.status.emit("Загрузка GigaAM…")
            warmup = LOCAL / "audio/00.wav"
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
                    self.ready.emit()
                    self.listen(stt, llm)
        except Exception as exc:
            if not self.shutdown.is_set():
                if isinstance(exc, FileNotFoundError):
                    self.failed.emit("Нет файла модели или движка. Проверьте D:\\InterviewAssistant.")
                else:
                    self.failed.emit("Не удалось запустить модели. Закройте другие копии и повторите.")
        finally:
            self.russian = None
            self.processes = []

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
                ident, content, use_russian = self.pending
                self.pending = None
            try:
                self.respond(ident, content, stt, llm, use_russian)
            except Exception:
                if ident == self.current:
                    self.update.emit(ident, "error", "Ошибка обработки. Повторите запрос или сократите вопрос.")
            finally:
                del content

    def respond(self, ident, content, stt, llm, use_russian=False):
        if isinstance(content, bytes):
            if use_russian and self.russian is not None:
                content = self.russian.recognize(content)
            else:
                content = recognize(stt, content, IT_TERMS)
            if ident != self.current:
                return
            if not content:
                self.update.emit(ident, "error", "Речь не распознана. Проверьте устройство и громкость.")
                return
            self.update.emit(ident, "question", content)
        for _, piece in stream_answer(llm, content):
            if ident != self.current:
                return
            self.update.emit(ident, "piece", piece)
        if ident == self.current:
            self.update.emit(ident, "done", "")
