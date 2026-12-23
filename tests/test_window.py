import ctypes
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from app.audio import Microphone, Output
from app.buffer import RecentAudio
from app.hotkeys import Hotkeys, WM_HOTKEY
from app.main import Assistant
from app.session import Session, SpokenQuestion
from bench.auto import frames
from bench.prepare import audio_path


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch.object(Session, "start"))
        self.enterContext(patch("app.main.Loopback"))
        self.enterContext(patch("app.microphone.microphones", return_value=[
            Microphone("Мой микрофон", 4, 1, 48000)]))
        self.enterContext(patch("app.main.outputs", return_value=[
            Output("Наушники", 20, 1, 2, 48000), Output("Колонки", 21, 2, 2, 96000)]))
        self.w = Assistant()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.w.on_ready()
        self.w.audio.buffer.level.return_value = 0
        self.w.audio.mic_buffer = RecentAudio()
        # Match the live timer's clock even when an event loop tick lands mid-test.
        self.start_time = time.monotonic() - 10
        self.addCleanup(self.w.close)

    def hotkey(self, ident):
        handle = ctypes.c_void_p(int(self.w.winId()))
        self.assertIn(ident, self.w.hotkeys.bound)
        self.assertTrue(ctypes.windll.user32.PostMessageW(handle, WM_HOTKEY, ident, 0))
        QTest.qWait(45)

    def listen_to(self, stamp, text):
        with patch.object(self.w.worker, "transcribe", return_value=text):
            end = self.start_time + stamp
            self.w.recognizing = self.w.transcriber.enqueue(end - .8, end, b"wav", False)
            self.wait_for_transcription()

    def wait_for_transcription(self):
        deadline = time.monotonic() + 2
        while self.w.recognizing is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.005)
        self.assertIsNone(self.w.recognizing)

    def test_end_of_playback_triggers_without_keypress(self):
        w = self.w
        w.audio.buffer = RecentAudio()
        w.listen.click()
        recording = list(frames(audio_path(0)))
        start = time.monotonic() - 1.2 - len(recording) * .02
        for i, frame in enumerate(recording):
            w.audio.buffer.add(frame, start + i * .02)
        with patch.object(w.worker, "transcribe", return_value="Чем отличается файл от папки?") as stt:
            w.tick()
            self.wait_for_transcription()
            w.tick()
            stt.assert_called_once()
        self.assertEqual(w.worker.pending[1].text, "Чем отличается файл от папки?")
        self.assertTrue(w.automatic_request)
        self.assertTrue(w.busy)

    def test_microphone_utterance_cannot_start_or_interrupt_reply(self):
        w = self.w
        self.assertIsNone(w.microphones.currentData())
        w.listen.click()
        w.audio.start_mic.assert_not_called()
        w.microphones.setCurrentIndex(1)
        w.audio.start_mic.assert_called_once()
        self.listen_to(1, "Что вы использовали на проекте?")
        ident = w.ident
        w.received(ident, "piece", "Ранее начатая подсказка")
        recording = list(frames(audio_path(0)))
        start = time.monotonic() - 1.2 - len(recording) * .02
        for i, frame in enumerate(recording):
            w.audio.mic_buffer.add(frame, start + i * .02)
        with patch.object(w.worker, "transcribe", return_value="Как настроить Redis?") as stt:
            w.tick()
            deadline = time.monotonic() + 2
            while w.voice.last is None and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.005)
            stt.assert_called_once()
        self.assertIsNotNone(w.voice.last)
        self.assertEqual(w.ident, ident)
        self.assertEqual(w.chat.answer, "Ранее начатая подсказка")
        self.assertEqual(len(w.chat.items), 2)
        self.assertTrue(w.busy)
        w.received(ident, "done", "")
        self.listen_to(9, "Почему именно он?")
        group = w.worker.pending[1]
        self.assertEqual(group.parts, ("Почему именно он?",))
        self.assertIn("Кандидат — Как настроить Redis?", group.context)
        self.assertNotIn("Redis", w.chat.question)
        self.assertEqual(len(w.chat.items), 3)
        w.listen.click()
        self.assertFalse(w.voice.active)
        self.assertFalse(w.dialogue.turns)
        self.assertEqual(len(w.chat.items), 3)
        w.stop.click()
        self.assertFalse(w.chat.items)

    def test_profile_and_own_answers_reach_every_input_path(self):
        from app.profile import Profile
        w = self.w
        w.profile = Profile("Разработчик. В команде 9 человек.")
        w.microphones.setCurrentIndex(1)
        w.listen.click()
        w.voice.heard(1, time.monotonic(), "Проект длился 8 месяцев.", False)
        self.listen_to(3, "Сколько месяцев длился проект?")
        snapshot = w.worker.pending[3]
        self.assertEqual(snapshot.resume, w.profile.resume)
        self.assertEqual(snapshot.spoken, ("Проект длился 8 месяцев.",))
        w.audio.buffer.question.return_value = b"wav"
        w.ask.click()
        self.assertEqual(w.worker.pending[3], snapshot)
        w.question.setPlainText("Сколько человек было в команде?")
        w.submit_line()
        self.assertEqual(w.worker.pending[3], snapshot)
        w.stop.click()
        self.assertFalse(w.dialogue.spoken)
        self.assertEqual(w.profile.resume, snapshot.resume)

    def test_spoken_answer_updates_the_next_reply_in_chat(self):
        from app.profile import Profile
        w = self.w
        w.profile = Profile("Создал с нуля каталог книг на Python.")
        w.microphones.setCurrentIndex(1)
        w.listen.click()

        def ask():
            w.question.setPlainText("Что вы создали на Python? Сколько недель заняла первая версия?")
            w.submit_line()
            ident, question, _, profile = w.worker.pending
            w.worker.respond(ident, question, "", "", profile=profile)
            self.assertFalse(w.busy)
            return w.chat.answer

        self.assertIn("Нет подтверждённых данных", ask())
        w.voice.heard(1, time.monotonic(), "Разработка первой версии заняла три недели.", False)
        self.assertEqual(len(w.chat.items), 2)
        self.assertEqual(ask(), "Я с нуля создал каталог книг на Python. На первую версию ушло три недели.")
        self.assertEqual(len(w.chat.items), 4)
        self.assertIn("Нет подтверждённых данных", w.chat.items[1].body.toPlainText())

    def test_microphone_error_keeps_playback_and_blocks_late_results(self):
        w = self.w
        w.microphones.setCurrentIndex(1)
        w.audio.start_mic.assert_not_called()
        w.listen.click()
        w.audio.mic_active.return_value = False
        w.tick()
        self.assertTrue(w.live)
        self.assertFalse(w.voice.active)
        self.assertIsNone(w.microphones.currentData())
        w.voice.heard(20, time.monotonic(), "Что такое SQL?", False)
        self.assertFalse(w.dialogue.turns)
        self.assertIsNone(w.worker.pending)
        w.audio.start_mic.side_effect = OSError()
        w.microphones.setCurrentIndex(1)
        self.assertTrue(w.live)
        self.assertFalse(w.voice.active)
        self.assertIn("недоступен", w.note.text())

    def test_demo_never_opens_microphone(self):
        w = self.w
        w.microphones.setCurrentIndex(1)
        w.demo.click()
        self.assertTrue(w.testing)
        w.audio.start_mic.assert_not_called()
        w.cancel.click()
        self.assertFalse(w.live)

    def test_late_mic_result_is_ignored_even_after_reenable(self):
        w = self.w
        w.microphones.setCurrentIndex(1)
        w.listen.click()
        serial = w.transcriber.enqueue(1, 2, b"wav", True, microphone=True)
        w.microphones.setCurrentIndex(0)
        w.microphones.setCurrentIndex(1)
        self.assertTrue(w.voice.active)
        w.voice.heard(serial, time.monotonic(), "Первый сеанс.", False)
        self.assertFalse(w.dialogue.turns)
        self.assertFalse(w.chat.items)

    def test_mute_and_manual_audio_context(self):
        w = self.w
        w.auto.click()
        w.microphones.setCurrentIndex(1)
        w.listen.click()
        w.voice.heard(1, time.monotonic(), "Я использую Redis.", False)
        self.assertIsNone(w.worker.pending)
        w.audio.buffer.question.return_value = b"question"
        w.ask.click()
        self.assertIsInstance(w.worker.pending[1], SpokenQuestion)
        self.assertIn("Redis", w.worker.pending[1].context)
        w.microphones.setCurrentIndex(0)
        self.assertFalse(w.voice.active)
        w.audio.stop_mic.assert_called()
        self.assertFalse(w.dialogue.turns)
        w.ask.click()
        self.assertEqual(w.worker.pending[1], b"question")

    def test_history_edit_copy_scroll_and_streaming(self):
        w = self.w
        for i in range(6):
            w.question.setPlainText(f"Вопрос номер {i}")
            w.submit_line()
            w.received(w.ident, "piece", "Ответ ")
            w.received(w.ident, "piece", str(i))
            w.received(w.ident, "done", "")
        for _ in range(6):
            self.app.processEvents()
        self.assertEqual(len(w.chat.items), 12)
        self.assertEqual(w.chat.items[1].body.toPlainText(), "Ответ 0")
        self.assertEqual(w.chat.answer, "Ответ 5")
        self.assertTrue(w.chat.items[0].isHidden())
        self.assertTrue(w.chat.items[-1].isVisible())
        self.assertEqual(w.counter.text(), "6/6")
        scroll = w.chat.verticalScrollBar()
        self.assertEqual(scroll.value(), 0)
        w.previous.click()
        self.assertEqual(w.counter.text(), "5/6")
        w.chat.go(0)
        self.assertFalse(w.previous.isEnabled())
        self.assertTrue(w.chat.items[0].isHidden())
        self.assertTrue(w.chat.items[0].action.isVisible())
        w.chat.items[0].action.click()
        self.assertEqual(w.question.toPlainText(), "Вопрос номер 0")
        with patch("app.main.QApplication") as app:
            w.chat.items[1].action.click()
            app.clipboard.return_value.setText.assert_called_once_with("Ответ 0")
        w.chat.begin("Длинный вопрос " * 20)
        w.chat.append("Один очень длинный ответ со словами. " * 20)
        for _ in range(6):
            self.app.processEvents()
        self.assertEqual(scroll.value(), 0)
        self.assertFalse(w.chat.items[-1].body.verticalScrollBar().maximum())
        w.stop.click()
        self.assertFalse(w.chat.items)

    def test_paging_during_generation_keeps_stream_on_its_own_page(self):
        w = self.w
        w.chat.begin("Первый")
        w.chat.append("Раз")
        w.chat.begin("Второй")
        w.chat.append("- **Два**")
        w.previous.click()
        w.chat.append("\n\n## Подробный ответ\nТри <b>текст</b>")
        self.assertEqual(w.counter.text(), "1/2")
        self.assertEqual(w.chat.items[1].body.toPlainText(), "Раз")
        self.assertTrue(w.chat.items[-1].isHidden())
        w.next_page.click()
        self.assertEqual(w.counter.text(), "2/2")
        self.assertIn("• Два", w.chat.items[-1].body.toPlainText())
        self.assertNotIn("**", w.chat.items[-1].body.toPlainText())
        self.assertIn("<b>текст</b>", w.chat.items[-1].body.toPlainText())
        self.assertFalse(w.next_page.isEnabled())
        w.chat.begin("Второй с уточнением", extend=True)
        self.assertEqual(w.counter.text(), "2/2")
        self.assertFalse(w.chat.answer)
        w.chat.clear()
        self.assertEqual(w.counter.text(), "0/0")

    def test_compact_toolbar_and_menu(self):
        w = self.w
        for width in (540, 912):
            w.resize(width, 535)
            self.app.processEvents()
            self.assertLess(w.ask.geometry().right(), w.screen_task.x())
            self.assertFalse(hasattr(w, "manual"))
            self.assertEqual(w.question.width(), w.chat.width())
            self.assertTrue(w.windowFlags() & Qt.WindowStaysOnTopHint)
            self.assertFalse(w.devices.isVisible())
            w.menu_button.click()
            self.app.processEvents()
            self.assertTrue(w.devices.isVisible())
            w.quick.open_settings.click()
            w.settings.group.button(1).click()
            self.app.processEvents()
            self.assertTrue(w.resume_button.isVisible())
            w.settings.dismiss.click()
        w.question.setPlainText("Что такое SQL?")
        QTest.keyClick(w.question, Qt.Key_Return)
        self.assertFalse(w.chat.question)
        self.assertIn("\n", w.question.toPlainText())
        QTest.keyClick(w.question, Qt.Key_Return, Qt.ControlModifier)
        self.assertEqual(w.chat.question, "Что такое SQL?")

    def test_empty_input_allows_history_navigation_after_typing(self):
        w = self.w
        w.chat.begin("Первый")
        w.chat.append("Один")
        w.chat.begin("Второй")
        w.chat.append("Два")
        w.question.setFocus()
        QTest.keyClick(w.question, Qt.Key_Left, Qt.ControlModifier)
        self.assertEqual(w.counter.text(), "1/2")
        QTest.keyClick(w.question, Qt.Key_Right, Qt.ControlModifier)
        self.assertEqual(w.counter.text(), "2/2")
        w.question.setPlainText("Мой черновик")
        QTest.keyClick(w.question, Qt.Key_Left, Qt.ControlModifier)
        self.assertEqual(w.counter.text(), "2/2")

    def test_quick_settings_apply_to_new_requests(self):
        from app.profile import Profile
        w = self.w
        w.profile = Profile("Знаю SQL")
        w.knowledge.click()
        w.prompt_style.setCurrentIndex(1)
        w.question.setPlainText("Как работает JOIN?")
        w.submit_line()
        self.assertEqual(w.worker.pending[3], Profile())
        self.assertFalse(w.worker.detailed)
        self.assertEqual(w.profile.resume, "Знаю SQL")
        w.knowledge.click()
        w.prompt_style.setCurrentIndex(0)
        self.assertTrue(w.worker.detailed)

    def test_extra_screen_fragment_keeps_only_corrected_text(self):
        from app.selection import TaskEditor
        from app.tasks import ScreenTask
        w = self.w
        editor = TaskEditor(None, w, task=ScreenTask("Первая часть", "Python"), multi=True)
        editor.text.setPlainText("Первая часть с правкой")
        editor.more.click()
        self.assertEqual(editor.result(), editor.ADD)
        self.assertEqual(editor.task, ScreenTask("Первая часть с правкой", "Python"))
        self.assertTrue(editor.image.isNull())
        self.assertFalse(editor.text.toPlainText())
        editor.deleteLater()

    def test_transcription_error_does_not_clear_previous_answer(self):
        self.w.listen.click()
        self.w.chat.begin("Первый вопрос")
        self.w.chat.append("Предыдущий ответ")
        with patch.object(self.w.worker, "transcribe", side_effect=ValueError):
            self.w.recognizing = self.w.transcriber.enqueue(1, 3, b"wav", False)
            self.wait_for_transcription()
        self.assertIn("Не удалось распознать", self.w.note.text())
        self.assertEqual(self.w.chat.answer, "Предыдущий ответ")
        self.listen_to(7, "Как это сделать?")
        self.assertEqual(self.w.chat.question, "Как это сделать?")

    def test_auto_answer_and_follow_up(self):
        w = self.w
        self.assertTrue(w.auto.isChecked())
        self.assertFalse(w.live)
        w.listen.click()
        self.listen_to(1, "На прошлом проекте вы не уложились в срок.")
        self.assertIsNone(w.worker.pending)
        self.listen_to(3, "Что вы сделали бы в такой ситуации?")
        self.assertIn("не уложились", w.worker.pending[1].prompt)
        self.assertEqual(w.chat.question, "Что вы сделали бы в такой ситуации?")
        first = w.ident
        w.received(first, "piece", "Оценю задержку.")
        self.listen_to(5, "Хорошо, спасибо.")
        self.listen_to(7, "Что вы сделали бы в такой ситуации?")
        self.assertEqual(first, w.ident)
        self.assertEqual(w.chat.answer, "Оценю задержку.")
        self.listen_to(9, "А в чём минус?")
        self.assertIn("в такой ситуации", w.worker.pending[1].prompt)
        self.assertTrue(w.worker.pending[1].prompt.endswith("А в чём минус?"))
        self.assertGreater(w.ident, first)
        w.received(first, "piece", "late")
        self.assertFalse(w.chat.answer)
        w.listen.click()
        self.assertFalse(w.busy)
        self.assertFalse(w.dialogue.turns)
        self.assertIsNone(w.worker.pending)

    def test_manual_edit_survives_automatic_transcription(self):
        self.w.listen.click()
        self.w.question.insertPlainText("Моя правка")
        self.listen_to(2, "Расскажите о себе")
        self.assertEqual(self.w.question.toPlainText(), "Моя правка")
        self.assertIsNone(self.w.worker.pending)
        self.w.submit_line()
        self.w.received(self.w.ident, "done", "")
        self.listen_to(5, "Зачем нужен Docker?")
        self.assertEqual(self.w.chat.question, "Зачем нужен Docker?")

    def test_wait_for_continuation_then_submit_once(self):
        w = self.w
        w.listen.click()
        w.poll.stop()
        end = time.monotonic() - .6
        w.heard(1, end - 2, end, "Что такое индекс?", False)
        self.assertIsNotNone(w.waiting)
        self.assertIsNone(w.worker.pending)
        w.segments.started = end + .8
        w.send_when_quiet(end + 1.5)
        self.assertIsNone(w.worker.pending)
        w.segments.reset()
        w.recognizing = 2
        w.send_when_quiet(end + 5)
        self.assertIsNone(w.worker.pending)
        w.heard(2, end + .8, end + 5, "Чем он полезен? А в чём минус?", False)
        self.assertIsNone(w.worker.pending)
        w.send_when_quiet(end + 6.1)
        w.send_when_quiet(end + 7)
        self.assertEqual(w.ident, 1)
        self.assertEqual(len(w.chat.items), 1)
        self.assertEqual(w.chat.question.splitlines(),
                         ["Что такое индекс?", "Чем он полезен?", "А в чём минус?"])
        self.assertEqual(w.worker.pending[1].text, w.chat.question)

    def test_series_replaces_partial_and_completed_answer(self):
        w = self.w
        w.listen.click()
        self.listen_to(1, "Что такое кэш?")
        first = w.ident
        w.received(first, "piece", "Старая подсказка")
        self.listen_to(4, "Где он хранится?")
        w.received(first, "done", "")
        self.assertTrue(w.busy)
        self.assertEqual(len(w.worker.pending[1].parts), 2)
        w.received(w.ident, "piece", "Два ответа")
        w.received(w.ident, "done", "")
        self.listen_to(8, "А когда его очищают?")
        self.assertEqual(w.worker.pending[1].parts, ("Что такое кэш?", "Где он хранится?", "А когда его очищают?"))
        self.assertEqual(len(w.chat.items), 3)
        self.assertEqual(w.chat.items[1].body.toPlainText(), "Два ответа")
        self.assertEqual(w.chat.answer, "")
        w.cancel.click()
        self.listen_to(9, "Почему?")
        self.assertEqual(w.worker.pending[1].parts, ("Почему?",))

    def test_cancel_or_pause_before_answer(self):
        w = self.w
        w.listen.click()
        for i, button in enumerate((w.cancel, w.auto, w.listen), 1):
            now = time.monotonic()
            w.heard(i, now - 1, now, "Что такое кэш?", False)
            self.assertIsNotNone(w.waiting)
            button.click()
            w.send_when_quiet(now + 4)
            self.assertIsNone(w.waiting)
            self.assertIsNone(w.worker.pending)
            self.assertIsNone(w.dialogue.series)
            if not w.auto.isChecked():
                w.auto.click()

    def test_pending_speech_cannot_cross_user_actions(self):
        w = self.w
        w.listen.click()
        for action in (w.listen, w.cancel, w.auto, w.ask, w.stop):
            serial = w.transcriber.enqueue(0, 1, b"wav", False)
            w.recognizing = serial
            w.enable_actions()
            action.click()
            if not w.live:
                w.listen.click()
            if not w.auto.isChecked():
                w.auto.click()
            w.heard(serial, 0, 1, "Как это работает?", False)
            self.assertFalse(w.chat.question)
            self.assertFalse(w.dialogue.turns)

    def test_switch_to_manual(self):
        self.w.listen.click()
        self.w.auto.click()
        with patch.object(self.w.segments, "feed") as feed:
            self.w.tick()
            feed.assert_not_called()
        self.w.audio.buffer.question.return_value = b"speech"
        self.w.ask.click()
        self.assertEqual(self.w.worker.pending[1], b"speech")

    def test_hotkeys_and_supersession(self):
        self.assertFalse(self.w.live)
        self.hotkey(102)
        self.assertTrue(self.w.live)
        self.w.audio.buffer.question.return_value = b"wav"
        self.hotkey(101)
        first = self.w.ident
        self.assertTrue(self.w.busy)
        self.hotkey(101)
        self.assertGreater(self.w.ident, first)
        self.w.received(first, "piece", "old")
        self.assertFalse(self.w.chat.answer)
        second = self.w.ident
        self.hotkey(103)
        self.w.received(second, "piece", "stale")
        self.assertFalse(self.w.busy)
        self.assertFalse(self.w.chat.answer)
        self.hotkey(102)
        self.assertFalse(self.w.live)

    def test_device_change_silence_disconnect(self):
        self.w.listen.click()
        self.w.audio.buffer.question.return_value = None
        self.w.ask.click()
        self.assertIn("Нет недавней речи", self.w.note.text())
        self.w.devices.setCurrentIndex(1)
        self.assertFalse(self.w.live)
        self.w.audio.stop.assert_called()
        self.w.listen.click()
        self.w.audio.active.return_value = False
        self.w.tick()
        self.assertFalse(self.w.live)
        self.assertIn("недоступен", self.w.note.text())

    def test_manual_edit_and_clear(self):
        self.w.question.setPlainText("Правка")
        QTest.keyClick(self.w.question, Qt.Key_Return, Qt.ControlModifier)
        self.assertEqual(self.w.worker.pending[1], "Правка")
        self.w.received(self.w.ident, "piece", "<b>plain text</b>")
        self.w.received(self.w.ident, "done", "")
        self.assertEqual(self.w.chat.answer, "<b>plain text</b>")
        self.w.stop.click()
        self.assertFalse(self.w.chat.items)
        self.assertFalse(self.w.question.toPlainText())

    def test_press_during_word_collects_the_ending(self):
        self.w.listen.click()
        self.w.audio.buffer.level.return_value = 1200
        self.w.audio.buffer.question.return_value = b"cut"
        self.w.ask.click()
        self.assertIsNone(self.w.worker.pending)
        self.w.audio.buffer.question.return_value = b"full"
        QTest.qWait(300)
        self.assertEqual(self.w.worker.pending[1], b"full")

    def test_mode_is_fixed_at_submission(self):
        self.assertFalse(self.w.recognizer.currentData())  # GigaAM unavailable at startup
        self.w.worker.russian = object()
        self.w.recognizer.setCurrentIndex(0)
        self.w.on_ready()
        self.w.send_audio(b"speech")
        self.w.recognizer.setCurrentIndex(1)
        self.assertTrue(self.w.worker.pending[2])
        self.w.send_audio(b"technical")
        self.assertFalse(self.w.worker.pending[2])

    def test_tail_cancelled_by_pause_and_manual_input(self):
        self.w.listen.click()
        self.w.audio.buffer.level.return_value = 100
        self.w.ask.click()
        self.w.listen.click()
        self.assertFalse(self.w.busy)
        self.assertFalse(self.w.tail.isActive())
        self.w.listen.click()
        self.w.ask.click()
        self.w.question.setPlainText("Новый вопрос")
        self.w.submit_line()
        QTest.qWait(300)
        self.assertEqual(self.w.worker.pending[1], "Новый вопрос")
        self.w.audio.buffer.question.assert_not_called()

    def test_conflict_uses_other_keys(self):
        other = Hotkeys(QWidget(), (print, print, print, print))
        try:
            self.assertTrue(other.conflict)
            self.assertTrue(set(other.names).isdisjoint(self.w.hotkeys.names))
        finally:
            other.clear()

    def test_screen_hotkey_cancel_and_following_voice(self):
        w = self.w
        w.listen.click()
        with patch.object(w.capture, "start") as start:
            self.hotkey(104)
            start.assert_called_once()
            self.listen_to(3, "Что такое SQL?")
            self.assertFalse(w.worker.pending)
            w.captured(None)
        self.assertTrue(w.live)
        self.listen_to(5, "Что такое Python?")
        self.assertIn("Python", w.worker.pending[1].text)

    def test_full_frame_is_submitted_without_a_dialog(self):
        from PySide6.QtGui import QImage
        from app.vision import ScreenFrame
        w = self.w
        w.question.setPlainText("Несвязанный черновик")
        with patch.object(w.capture, "start"):
            w.by_screen()
        image = QImage(500, 300, QImage.Format_RGB32)
        image.fill(Qt.white)
        w.captured(image)
        self.assertIsInstance(w.worker.pending[1], ScreenFrame)
        self.assertTrue(w.solving)
        self.assertFalse(w.reviewing)
        self.assertEqual(w.question.toPlainText(), "Несвязанный черновик")
        self.assertNotIn("черновик", w.chat.question)
        self.assertFalse(hasattr(w.chat.items[0].task, "image"))
        self.assertTrue(w.chat.items[0].isHidden())
        w.received(w.ident, "piece", "Текст **ответа**")
        w.received(w.ident, "done", "")
        self.assertEqual(w.chat.items[-1].body.toPlainText(), "Текст ответа")

    def test_task_stays_in_chat_and_cannot_be_replaced_by_autoanswer(self):
        from app.tasks import ScreenTask
        from app.profile import Profile
        w = self.w
        w.profile = Profile("Профиль")
        w.listen.click()
        task = ScreenTask("Как найти минимум списка?")
        w.solve_task(task)
        ident = w.ident
        self.assertEqual(w.worker.pending[3], Profile())
        self.listen_to(4, "Какой у вас опыт?")
        self.assertEqual(w.ident, ident)
        w.received(ident, "piece", "Код\n```py\nmin(nums)\n```")
        w.received(ident, "done", "")
        self.assertEqual(w.chat.items[0].task, task)
        self.assertTrue(w.chat.items[-1].copy_code.isVisible())
        self.assertFalse(w.chat.items[-1].body.document().findBlockByNumber(1).isVisible())
        self.listen_to(6, "Что такое HTTP?")
        self.assertGreater(w.ident, ident)
        self.assertEqual(w.worker.pending[3], w.profile)
        self.assertNotIn(task.text, w.worker.pending[1].prompt)
