import re
import threading
from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass
from itertools import takewhile

from PySide6.QtCore import QThread, Signal

from .answers import (CONTEXT_INSTRUCTIONS, EXAMPLE_INSTRUCTIONS, INSTRUCTIONS, REFERENCE_INSTRUCTIONS,
                      SERIES_INSTRUCTIONS, STORY_INSTRUCTIONS, explanation_plan, stream_answer, without_echo)
from .directives import DirectRequest, direct_request
from .engines import AUDIO, DEFAULT_MODEL, HOME, answer_engine, speech_engine
from .grounding import ADVERSE, Evidence
from .phrasing import compose
from .profile import Profile
from .prose import Prose
from .questions import QuestionGroup, code_followup, coding_task, question_parts, sql_assignment, task_conditions
from .speech import HYBRID, IT_TERMS, RussianSpeech, contextual_terms, recognize, recover_table, refine_terms
from .tasks import ScreenTask, TASK_INSTRUCTIONS, TASK_TOKENS
from .validation import constraints, solution_issue
from .vision import ScreenFrame, analyze, vision_engine


@dataclass(frozen=True)
class SpokenQuestion:
    audio: bytes
    context: str
    task: str = ""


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
        self.requested_model = DEFAULT_MODEL
        self.active_model = None
        self.model_warning = ""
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
                if warmup.is_file():
                    recognize(stt, warmup.read_bytes(), IT_TERMS)
                self.stt_url = stt
                self.serve_models(stt, wp)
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

    def switch_model(self, model_id):
        with self.changed:
            self.model_warning = ""
            self.requested_model = model_id
            self.changed.notify()

    def serve_models(self, stt, wp):
        # Keep speech running, but release all VRAM from the previous LLM first.
        fallback = DEFAULT_MODEL
        while not self.shutdown.is_set():
            model = self.requested_model
            self.status.emit("Загрузка модели ответов…")
            try:
                with answer_engine(self.shutdown, model) as (llm, lp, _):
                    self.processes = [wp, lp]
                    self.status.emit("Прогрев модели…")
                    for _ in stream_answer(llm, "Привет", max_tokens=4):
                        if self.shutdown.is_set():
                            return
                    self.active_model = fallback = model
                    self.ready.emit()
                    self.listen(stt, llm)
            except Exception:
                if self.shutdown.is_set() or model == fallback:
                    raise
                self.model_warning = "Не удалось загрузить модель. Восстановлена предыдущая."
                self.requested_model = fallback
            finally:
                self.processes = [wp]

    def vision_url(self):
        if self.vision_server and self.vision_server[1].poll() is None:
            return self.vision_server[0]
        self.vision_stack.close()
        self.vision_server = self.vision_stack.enter_context(vision_engine(self.shutdown))
        return self.vision_server[0]

    def listen(self, stt, llm):
        while not self.shutdown.is_set():
            with self.changed:
                self.changed.wait_for(lambda: self.pending or self.shutdown.is_set()
                                      or self.requested_model != self.active_model, timeout=1)
                if self.shutdown.is_set() or self.requested_model != self.active_model:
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
            def whisper():
                raw = recognize(stt or self.stt_url, audio, IT_TERMS)
                return contextual_terms(raw) if use_russian == HYBRID else raw

            if not use_russian or self.russian is None:
                return whisper()
            if use_russian != HYBRID:
                return self.russian.recognize(audio)
            try:
                text = self.russian.recognize(audio)
            except Exception:
                return whisper()
            if not text:
                return whisper()
            text = recover_table(text, audio, self.russian.recognize)
            return refine_terms(text, whisper)

    def respond(self, ident, content, stt, llm, use_russian=False, profile=Profile()):
        if isinstance(content, ScreenFrame):
            analyze(self, ident, content, llm)
            return
        if isinstance(content, str):
            content = direct_request(content) or content
        if isinstance(content, (ScreenTask, DirectRequest)):
            self.run_task(ident, content, llm)
            return
        context = ""
        prior_task = ""
        if isinstance(content, SpokenQuestion):
            prior_task = content.task
            context, content = content.context, content.audio
        if isinstance(content, bytes):
            content = self.transcribe(content, use_russian, stt)
            if ident != self.current:
                return
            if not content:
                self.update.emit(ident, "error", "Речь не распознана. Проверьте устройство и громкость.")
                return
            self.update.emit(ident, "question", content)
            if prior_task and code_followup(content):
                content = QuestionGroup((prior_task, content))
        group = content if isinstance(content, QuestionGroup) else QuestionGroup(question_parts(content), context)
        # Spoken conditions may precede the task in a separate turn. Never
        # forward microphone turns or résumé data to the code generator.
        conditions = task_conditions(group.context)
        if coding_task(group.text, conditions):
            prompt = QuestionGroup(group.parts, conditions).prompt
            if len(group.parts) > 1 and code_followup(group.parts[-1]):
                prompt = (QuestionGroup(group.parts[:-1], conditions).prompt
                          + "\n\nУточнение к той же задаче\n" + group.parts[-1]
                          + "\nДай только итоговое решение. Замени изменённые условия последним "
                            "уточнением, сохрани остальные. Исходный вариант не показывай.")
            self.run_task(ident, DirectRequest(prompt), llm)
            return
        evidence = Evidence(profile)
        story = evidence.project_story(group.parts)
        grounded = [story] if story else evidence.series(group.parts)
        if ident != self.current:
            return
        prose = Prose(lambda kind, text: self.update.emit(ident, kind, text))
        if story and story.needs_example:
            self.illustrate(ident, llm, group, group.text, prose, story=True)
        elif grounded and all(fact and not fact.needs_example for fact in grounded):
            self.update.emit(ident, "piece", compose(grounded))
        elif any(grounded):
            for i, (part, fact) in enumerate(zip(group.parts, grounded), 1):
                if ident != self.current:
                    return
                if len(group.parts) > 1:
                    prefix = "\n\n" if i > 1 else ""
                    prose.write(f"{prefix}{i}. ")
                if fact and fact.needs_example:
                    self.illustrate(ident, llm, group, part, prose)
                elif fact:
                    prose.write(compose([fact]))
                else:
                    sub = QuestionGroup((part,), (group.context + "\n" + "\n".join(group.parts[:i-1]))[-850:])
                    self.explain(ident, llm, sub, evidence, prose, brief=True)
        else:
            self.explain(ident, llm, group, evidence, prose)
        if ident == self.current:
            self.update.emit(ident, "done", "")

    def run_task(self, ident, content, llm):
        if ident != self.current:
            return
        if isinstance(content, DirectRequest):
            instructions, budget = content.instructions, 900
        else:
            instructions, budget = TASK_INSTRUCTIONS, TASK_TOKENS
        self.generate_result(ident, llm, content.prompt, content.text, instructions, budget, stream_answer)

    def generate_result(self, ident, llm, prompt, question, instructions, budget, generate, *, require_code=False):
        """Keep streaming, but replace a missing solution once, on the same page."""
        required = require_code or coding_task(question)
        sql = required and (sql_assignment(question) or bool(re.search(r"\bsql\b", question, re.I)))
        issue = ""
        if required:
            instructions += constraints(question, sql)
        for attempt in range(2):
            if ident != self.current or self.shutdown.is_set():
                return
            if attempt:
                self.update.emit(ident, "retry", "")
                language = "sql" if sql else " с названием языка"
                instructions += (f" Исправь ошибку прошлой попытки. {issue} "
                                 f"Обязателен один законченный блок ```{language} с решением. "
                                 "Начни сразу с кода. Проверь синтаксис. Не заменяй код пересказом.")
            output = Prose(lambda kind, text: self.update.emit(ident, kind, text))
            for _, piece in generate(llm, prompt, instructions=instructions, max_tokens=budget,
                                     on_limit=output.limit):
                if ident != self.current or self.shutdown.is_set():
                    return
                output.write(piece)
            if ident != self.current or self.shutdown.is_set():
                return
            answer = output.visible
            issue = solution_issue(answer, question, sql) if required else ""
            if required and output.limited and ("\x60\x60\x60" not in answer or answer.count("\x60\x60\x60")%2):
                issue = "Решение оборвалось. Напиши компактный код без комментариев."
            if issue:
                continue
            if answer.strip():
                if required and answer.count("\x60\x60\x60") == 2:
                    tail = answer.rindex("\x60\x60\x60")+3
                    if answer[tail:].strip():
                        output.finish_section(tail)
                self.update.emit(ident, "done", "")
            else:
                self.update.emit(ident, "error", "Пустой ответ модели. Попробуйте уточнить запрос.")
            return
        self.update.emit(ident, "retry", "")
        self.update.emit(ident, "error", "Код не прошёл проверку за две попытки. " + issue)

    def illustrate(self, ident, llm, group, question, prose, story=False):
        """Keep generated examples in the reply only, never in the candidate's facts."""
        # ASR may omit "промпт" from questions about supplying examples to an LLM.
        topic = group.prompt.lower()
        if ("пример" in topic and ADVERSE.search(topic)
                and any(term in topic for term in ("модел", "промпт", "промт", "llm", "gpt"))):
            hint = ("Тема: few-shot prompting. Примеры в промпте языковой модели могут смещать ответ "
                    "к одной категории. Покажи, как модель ошибётся на конкретном новом сообщении, "
                    "и предложи сравнить результаты с примерами и без них.")
            group = QuestionGroup(group.parts, group.context + "\n" + hint)
        prompt = group.prompt
        if len(group.parts) > 1 and question != group.text:
            prompt += "\n\nПример нужен для этого вопроса\n" + question
        prose.write("**Гипотетический пример**\n\n")
        start = len(prose.visible)
        guide = STORY_INSTRUCTIONS if story else EXAMPLE_INSTRUCTIONS
        received = False
        for _, piece in stream_answer(llm, prompt[-2100:], instructions=guide, max_tokens=390, on_limit=prose.limit):
            if ident != self.current:
                return
            if piece.strip():
                received = True
            prose.write(piece)
        if ident != self.current:
            return
        prose.finish_section(start)
        if not received and ident == self.current:
            prose.write("Я бы воспроизвёл ситуацию на небольшом тесте, сравнил "
                             "исходный вариант с изменённым и разобрал, где именно возникла ошибка.")

    def explain(self, ident, llm, group, evidence, prose, brief=False):
        multiple = len(group.parts) > 1
        suffix = CONTEXT_INSTRUCTIONS if "Кандидат — " in group.context else ""
        reference = evidence.reference(group.text)
        prompt = group.prompt
        if reference:
            suffix += REFERENCE_INSTRUCTIONS
            prompt += "\n\nМатериалы для справки\n" + reference
        outline, details, facts = explanation_plan(group)
        if facts:
            prompt += "\n\nОпорные факты\n" + facts
        if self.detailed and not brief:
            sections = [("", outline, min(480, max(310, 80 * len(group.parts)))),
                        ("## Подробный ответ", details, 740)]
        elif multiple:
            sections = [("", SERIES_INSTRUCTIONS, min(640, 120 * len(group.parts)))]
        else:
            sections = [("", INSTRUCTIONS, 260)]
        notes = ""
        for header, guide, budget in sections:
            if ident != self.current:
                return
            first = True
            start = len(prose.visible)
            extra = "\n\nУже показанные тезисы для связности ответа\n" + notes[:520] if notes else ""
            response = stream_answer(llm, prompt + extra, instructions=guide + suffix, max_tokens=budget,
                                     on_limit=prose.limit)
            active = takewhile(lambda _: ident == self.current, response)
            fragments = (piece for _, piece in active)
            for piece in without_echo(fragments, group.text, header):
                if ident != self.current:
                    return
                if first and header:
                    piece = piece.lstrip()
                    if not piece:
                        continue
                    piece = "\n\n" + header + "\n" + piece
                first = False
                prose.write(piece)
            if first:
                break
            if ident != self.current:
                return
            notes = prose.finish_section(start)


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
