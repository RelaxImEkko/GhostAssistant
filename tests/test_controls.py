import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent, QEnterEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QScrollArea

from app.hotkeys import DEFAULTS, Hotkeys
from app.main import Assistant
from app.profile import Profile
from app.profile_view import ProfileDialog
from app.session import Session


def enter(widget):
    pt = QPointF(5, 6)
    QApplication.sendEvent(widget, QEnterEvent(pt, pt, pt))


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = folder / 'keys.txt'
        self.enterContext(patch('app.controls.LOCAL', folder))
        self.enterContext(patch('app.hotkeys.PREFS', self.file))
        self.register = self.enterContext(patch('app.hotkeys.REGISTER', return_value=True))
        self.enterContext(patch('app.hotkeys.UNREGISTER'))
        self.enterContext(patch('app.main.load_profile', return_value=Profile()))
        self.enterContext(patch('app.main.outputs', return_value=[]))
        self.enterContext(patch('app.main.Loopback'))
        self.enterContext(patch('app.microphone.microphones', return_value=[]))
        self.enterContext(patch.object(Session, 'start'))
        self.w = Assistant()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.auto_height = False
        self.w.resize(520, 300)
        self.w.show()
        self.w.on_ready()
        self.addCleanup(self.w.close)
        self.app.processEvents()

    def test_model_pickers_fit_in_settings(self):
        w = self.w
        w.show_settings()
        for width in (520, 912):
            w.resize(width, 535)
            self.app.processEvents()
            page = w.settings.pages.currentWidget().viewport()
            for combo in (w.generator, w.recognizer):
                self.assertLessEqual(combo.mapTo(page, combo.rect().topRight()).x(), page.width())

    def test_model_choices_persist_after_successful_switch(self):
        w = self.w
        w.worker.russian = object()
        w.recognizer.setCurrentIndex(2)
        w.on_ready()
        self.assertEqual(w.recognizer.currentData(), "hybrid")
        self.assertEqual(w.generator.currentData(), "instruct-2507")
        if w.generator.findData("qwen3") < 0:
            w.generator.addItem("Qwen3 4B", "qwen3")
        w.chat.begin("История")
        w.generator.setCurrentIndex(w.generator.findData("qwen3"))
        self.assertFalse(w.loaded)
        self.assertEqual(w.worker.requested_model, "qwen3")
        self.assertNotEqual(w.quick.prefs.value("generator"), "qwen3")
        w.worker.active_model = "qwen3"
        w.on_ready()
        self.assertEqual(w.quick.prefs.value("generator"), "qwen3")
        self.assertEqual(w.chat.question, "История")
        w.recognizer.setCurrentIndex(0)
        self.assertEqual(w.quick.prefs.value("speech"), "giga")

    def test_cleaned_answer_updates_text_and_history_in_place(self):
        w = self.w
        w.question.setPlainText("Что такое индекс?")
        w.by_text()
        w.received(w.ident, "piece", "Индекс ускоряет поиск.\n- **Повтор")
        w.received(w.ident, "revise", "Индекс ускоряет поиск.")
        w.received(w.ident, "piece", "\n\n## Пример\nПоиск по почте.")
        w.received(w.ident, "done", "")
        self.assertEqual(len(w.chat.pages),1)
        self.assertNotIn("Повтор", w.chat.answer)
        self.assertIn("Поиск по почте.", w.chat.items[-1].body.toPlainText())

    def test_typed_request_preserves_source_and_copy_code(self):
        w = self.w
        w.voice.active = True
        w.dialogue.hear(1, "Я работал в компании Альфа.", microphone=True)
        source = "Напиши правильный код\n\ndef inc(x):\nreturn x+1"
        w.question.setPlainText(source)
        QTest.keyClick(w.question, Qt.Key_Return, Qt.ControlModifier)
        self.assertTrue(w.solving)
        self.assertEqual(w.worker.pending[1].prompt, source)
        self.assertEqual(w.worker.pending[3], Profile())
        self.assertEqual(w.chat.question, source)
        code = "def inc(x):\n    return x + 1"
        w.received(w.ident, "piece", f"```python\n{code}\n```\nИсправлены отступы.")
        w.received(w.ident, "done", "")
        self.assertFalse(w.solving)
        message = w.chat.items[-1]
        self.assertFalse(message.copy_code.isHidden())
        self.assertIn(code, message.body.toPlainText())
        with patch("app.main.QApplication") as app:
            message.copy_code.click()
            app.clipboard.return_value.setText.assert_called_once_with(code)
        w.chat.items[0].action.click()
        self.assertEqual(w.question.toPlainText(), source)

    def test_plain_code_from_model_keeps_indentation_on_screen_and_clipboard(self):
        w = self.w
        w.question.setPlainText("Исправь код на Python")
        w.by_text()
        code = ("class Solution:\n    def plus(self, xs):\n        total = 0\n"
                "        for x in xs:\n            total += x\n        return total")
        for chunk in (code[:7], code[7:]):
            w.received(w.ident, "piece", chunk)
        w.received(w.ident, "done", "")
        message = w.chat.items[-1]
        self.assertEqual(message.body.toPlainText(), code)
        self.assertTrue(message.copy_code.isVisible())
        with patch("app.main.QApplication") as app:
            message.copy_code.click()
            app.clipboard.return_value.setText.assert_called_once_with(code)

    def test_read_question_without_editing_and_retry_in_place(self):
        w = self.w
        w.chat.begin("Что такое RAG?")
        w.chat.append("Ответ")
        w.question.setPlainText("Черновик")
        w.show_question.click()
        self.app.processEvents()
        self.assertTrue(w.chat.items[0].isVisible())
        self.assertTrue(w.chat.items[0].body.isReadOnly())
        self.assertEqual(w.question.toPlainText(), "Черновик")
        w.chat.begin("Новая задача")
        self.assertFalse(w.show_question.isChecked())
        self.assertTrue(w.chat.items[2].isHidden())
        w.submit("Новая задача")
        w.received(w.ident, "piece", "Лишний текст")
        w.received(w.ident, "retry", "")
        w.received(w.ident, "piece", "SELECT id FROM users")
        w.received(w.ident, "done", "")
        self.assertEqual(w.chat.answer, "SELECT id FROM users")
        self.assertEqual(len(w.chat.pages), 2)
        w.previous.click()
        w.show_question.click()
        self.assertTrue(w.chat.items[0].isVisible())
        w.chat.clear()
        self.assertFalse(w.show_question.isVisible())

    def test_typed_code_clarification_keeps_its_condition(self):
        w = self.w
        w.chat.begin("Расскажи о проекте.")
        w.chat.append("Проект")
        w.chat.begin("Составьте SQL-запрос для выборки из orders.")
        w.chat.append("Описание")
        w.question.setPlainText("А где же сам SQL-запрос?")
        w.by_text()
        request = w.worker.pending[1]
        self.assertIn("orders", request.prompt)
        self.assertNotIn("проекте", request.prompt)
        self.assertEqual(w.chat.question, "А где же сам SQL-запрос?")

    def test_full_question_visible_when_expanded_at_narrow_width(self):
        w = self.w
        w.chat.begin("Какие заказы выберет запрос? " * 11)
        w.chat.append("Ответ")
        w.show_question.click()
        QTest.qWait(70)
        self.assertEqual(w.chat.items[0].body.verticalScrollBar().maximum(), 0)
        self.assertEqual(w.chat.items[0].body.horizontalScrollBar().maximum(), 0)

    def test_long_request_takes_no_space_above_the_answer(self):
        w = self.w
        text = "Сократи этот текст\n" + "\n".join(f"Строка {i}" for i in range(40))
        w.question.setPlainText(text)
        w.by_text()
        self.app.processEvents()
        w.received(w.ident, "piece", "Сорок строк.")
        w.received(w.ident, "done", "")
        for _ in range(3):
            self.app.processEvents()
        bar = w.chat.verticalScrollBar()
        self.assertEqual(bar.maximum(), 0)
        self.assertEqual(w.chat.items[-1].y(), 0)
        self.assertTrue(w.chat.items[0].isHidden())
        self.assertEqual(w.chat.question, text)

    def test_question_stays_hidden_during_follow_up_and_history_navigation(self):
        w = self.w
        w.chat.begin("Что такое индекс?")
        self.assertTrue(w.chat.items[0].isHidden())
        w.chat.append("Структура данных")
        query = "Что такое индекс? Когда он бесполезен?"
        w.chat.begin(query, extend=True)
        self.assertTrue(w.chat.items[0].isHidden())
        w.chat.append("Индекс ускоряет поиск.")
        w.chat.begin("Новая тема")
        w.chat.append("Другой ответ")
        w.previous.click()
        w.chat.set_size(18)
        self.app.processEvents()
        self.assertTrue(w.chat.items[0].isHidden())
        self.assertTrue(w.chat.items[1].isVisible())
        self.assertEqual(w.chat.items[1].y(), 0)
        self.assertTrue(w.chat.items[0].action.isVisible())
        w.chat.items[0].action.click()
        self.assertEqual(w.question.toPlainText(), query)

    def test_edits_use_selected_answer_only_when_requested(self):
        w = self.w
        w.chat.begin("Письмо")
        w.chat.append("Рад знакомству!")
        w.chat.begin("Другая тема")
        w.chat.append("Пример кода")
        w.chat.go(0)
        w.question.setPlainText("Переведи предыдущий ответ на английский")
        w.by_text()
        prompt = w.worker.pending[1].prompt
        self.assertIn("Рад знакомству!", prompt)
        self.assertNotIn("Пример кода", prompt)
        w.chat.go(0)
        w.question.setPlainText("Переведи на английский фразу «Привет»")
        w.by_text()
        self.assertNotIn("Рад знакомству!", w.worker.pending[1].prompt)

    def test_quick_panel_and_toolbar(self):
        w = self.w
        original = w.geometry()
        enter(w.menu_button)
        w.menu_button.click()
        self.app.processEvents()
        self.assertEqual(w.quick.findChild(QScrollArea).verticalScrollBar().maximum(), 0)
        self.assertTrue(w.quick.quit.isVisible())
        self.assertEqual(w.quick.grab().toImage().pixelColor(12, 72).name(), "#303030")
        self.assertEqual(w.geometry(), original)
        w.dismiss()
        self.app.processEvents()
        self.assertFalse(w.menu_button.hasFocus())
        self.assertFalse(w.menu_button.hover_layer.isVisible())

    def test_switch_only_animates_track_and_sliders_never_tint(self):
        w = self.w
        w.toggle_menu()
        for widget in (w.quick.opacity, w.quick.font_size, w.auto, w.knowledge):
            enter(widget)
            self.assertFalse(hasattr(widget, 'hover_layer'))
        self.assertEqual(w.auto.glow.endValue(), 1)
        self.app.sendEvent(w.auto, QEvent(QEvent.Leave))
        self.assertEqual(w.auto.glow.endValue(), 0)

    def test_profile_buttons_and_close(self):
        dlg = ProfileDialog(Profile(), (), self.w, path=self.file)
        self.addCleanup(dlg.close)
        dlg.setAttribute(Qt.WA_DontShowOnScreen)
        dlg.show()
        self.assertTrue(dlg.windowFlags() & Qt.FramelessWindowHint)
        for i, button in enumerate(dlg.sections.buttons()):
            button.click()
            self.assertEqual(dlg.tabs.currentIndex(), i)
            enter(button)
            self.app.sendEvent(button, QEvent(QEvent.Leave))
            button.hover_layer.fade.setCurrentTime(180)
            self.assertFalse(button.hover_layer.isVisible())
        dlg.dismiss.click()
        self.assertFalse(dlg.isVisible())

    def test_device_popup(self):
        self.w.toggle_menu()
        combo = self.w.devices
        combo.addItems(['Гарнитура (fifine Headset)', 'Колонки'])
        popup = combo.view().window()
        popup.setAttribute(Qt.WA_DontShowOnScreen)
        combo.showPopup()
        self.addCleanup(combo.hidePopup)
        self.app.processEvents()
        self.assertGreater(popup.width(), combo.width())
        self.assertGreater(popup.y(), combo.mapToGlobal(combo.rect().bottomLeft()).y())
        self.assertTrue(popup.testAttribute(Qt.WA_TranslucentBackground))
        image = popup.grab().toImage()
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        self.assertEqual(image.pixelColor(image.width()//2, 4).name(), "#303030")
        self.assertLess(combo.view().font().pixelSize(), 14)
        self.assertGreaterEqual(combo.view().sizeHintForRow(0), 30)

    def test_footer(self):
        w = self.w
        w.chat.begin('Вопрос')
        w.chat.append('Ответ')
        self.app.processEvents()
        self.assertTrue(w.question.placeholderText().startswith("Введите запрос вручную..."))
        self.assertFalse(w.previous.icon().isNull())
        self.assertLess(w.counter.x() - w.previous.geometry().right(), 12)
        self.assertLess(w.next_page.x() - w.counter.geometry().right(), 12)
        self.assertLess(abs(w.counter.geometry().center().x() - w.bottom.width()/2), 3)
        self.assertLess(w.chat.items[0].action.mapTo(w.bottom, w.chat.items[0].action.rect().topLeft()).x(), 15)

    def editor(self):
        w = self.w
        w.show_settings()
        w.settings.group.button(2).click()
        return w.settings.bindings

    def test_change_local_shortcut_persist_and_reset(self):
        rows = self.editor()
        self.assertEqual(len(rows), 13)
        rows['submit'].click()
        QTest.keyClick(rows['submit'], Qt.Key_J, Qt.ControlModifier)
        self.assertIn('Ctrl+J', self.w.question.placeholderText())
        self.assertIn('Ctrl+J', self.file.read_text('utf-8'))
        self.w.dismiss()
        self.w.question.setPlainText('Проверка')
        QTest.keyClick(self.w.question, Qt.Key_Return, Qt.ControlModifier)
        self.assertFalse(self.w.chat.question)
        QTest.keyClick(self.w.question, Qt.Key_J, Qt.ControlModifier)
        self.assertEqual(self.w.chat.question, 'Проверка')
        self.editor()
        self.w.keys.click()
        self.assertIn('Ctrl+Enter', self.w.question.placeholderText())

    def test_global_conflict_escape_and_persistence(self):
        rows = self.editor()
        b = rows['global_screen']
        b.click()
        QTest.keyClick(b, Qt.Key_Escape)
        self.assertFalse(self.w.settings.isHidden())
        self.assertFalse(self.file.exists())
        b.click()
        QTest.keyClick(b, Qt.Key_Left, Qt.ControlModifier)
        self.assertFalse(self.file.exists())
        self.register.side_effect = lambda handle, ident, mods, key: key != 75
        b.click()
        QTest.keyClick(b, Qt.Key_K, Qt.AltModifier | Qt.ControlModifier)
        self.assertFalse(self.file.exists())
        self.assertIn(104, self.w.hotkeys.bound)
        b.click()
        QTest.keyClick(b, Qt.Key_J, Qt.AltModifier | Qt.ControlModifier)
        self.assertEqual(self.w.hotkeys.names[3], 'Ctrl+Alt+J')
        self.assertIn('Ctrl+Alt+J', self.w.screen_task.toolTip())
        self.assertEqual(self.file.read_text('utf-8').splitlines()[3], 'Ctrl+Alt+J')

    def test_every_row_can_be_changed_and_reloaded(self):
        rows = self.editor()
        for i, button in enumerate(rows.values()):
            button.click()
            QTest.keyClick(button, Qt.Key(Qt.Key_A + i), Qt.ControlModifier | Qt.ShiftModifier)
        second = Hotkeys(self.w, (print,) * 4)
        self.addCleanup(second.clear)
        for i, name in enumerate(rows):
            self.assertEqual(second.values[name], 'Ctrl+Shift+' + chr(65+i))
        self.w.keys.click()
        self.assertEqual(self.w.hotkeys.values, DEFAULTS)

    def test_russian_layout_uses_physical_key(self):
        row = self.editor()['submit']
        row.click()
        self.app.sendEvent(row, QKeyEvent(QEvent.KeyPress, ord("О"), Qt.ControlModifier, 0, 74, 0, "о"))
        self.assertEqual(self.w.bindings['submit'], 'Ctrl+J')

    def test_failed_registration_retains_previous_and_no_binding_is_safe(self):
        self.editor()
        self.register.side_effect = lambda handle, ident, mods, key: ident != 102
        self.w.keys.click()
        self.assertEqual(self.w.hotkeys.names[1], "Только кнопка")
        error = self.w.hotkeys.update('global_pause', 'Ctrl+Alt+J')
        self.assertTrue(error)
        self.assertNotIn(102, self.w.hotkeys.bound)
        self.assertFalse(self.file.exists())

    def test_conflicts_temporarily_change_active_shortcuts_and_recover(self):
        w = self.w
        self.register.side_effect = lambda handle, ident, mods, key: not (mods & 2)
        w.refresh_shortcuts()
        for key in ('submit', 'screen', 'previous', 'next', 'up', 'down', 'pause', 'menu'):
            self.assertNotEqual(w.bindings[key], DEFAULTS[key])
        self.assertIn("Alt+Enter", w.question.placeholderText())
        self.assertEqual(w.hotkeys.values, DEFAULTS)
        self.assertFalse(self.file.exists())
        w.question.setPlainText('Проверка')
        QTest.keyClick(w.question, Qt.Key_Return, Qt.AltModifier)
        self.assertEqual(w.chat.question, 'Проверка')
        self.register.return_value = True
        self.register.side_effect = None
        w.refresh_shortcuts()
        self.assertEqual(w.bindings, DEFAULTS)
        self.assertIn('Ctrl+Enter', w.question.placeholderText())

    def test_context_menu_does_not_stack_hover_layers(self):
        w = self.w
        w.chat.begin('Вопрос')
        w.chat.append('Ответ')
        for widget in (w.question, w.chat.items[-1].body):
            widget.selectAll()
            widget.setAttribute(Qt.WA_DontShowOnScreen)
            event = QContextMenuEvent(QContextMenuEvent.Mouse, widget.rect().center(), widget.mapToGlobal(widget.rect().center()))
            widget.contextMenuEvent(event)
            menu = widget.findChild(QMenu)
            self.assertIsNotNone(menu)
            self.assertTrue(any("Копировать" in act.text() for act in menu.actions()))
            for act in menu.actions():
                if act.isEnabled() and not act.isSeparator():
                    menu.setActiveAction(act)
                    pt = QPointF(menu.actionGeometry(act).center())
                    self.app.sendEvent(menu, QEnterEvent(pt, pt, pt))
                    self.assertFalse(hasattr(menu, 'hover_layer'))
            menu.close()

    def test_right_click_top_bar_actions(self):
        w = self.w
        position = w.menu_button.geometry().center()
        w.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, position, w.mapToGlobal(position)))
        menu = w.findChild(QMenu, "windowActions")
        self.assertIsNotNone(menu)
        self.assertEqual([a.text() for a in menu.actions()], ['Свернуть', 'Закрыть'])
        menu.close()
