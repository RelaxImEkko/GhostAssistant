import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from app.grounding import Evidence
from app.imports import ImportProblem, read_document
from app.profile import Profile, load_profile, save_profile
from app.profile_view import ProfileDialog
from app.questions import Dialogue, QuestionGroup
from app.session import Session


CV = "Учебный проект — каталог книг на Python и SQLite. Написал импорт CSV и пять тестов."


class ImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_txt_docx_and_pdf(self):
        text = self.dir / "тест.txt"
        for encoding in ("utf-8-sig", "cp1251", "utf-16"):
            text.write_text(CV, encoding=encoding)
            self.assertEqual(read_document(text), CV)
        document = self.dir / "тест.docx"
        with zipfile.ZipFile(document, "w") as archive:
            archive.writestr("word/document.xml", '<w:document xmlns:w="urn:test"><w:body>'
                             '<w:p><w:r><w:t>Аналитик </w:t></w:r><w:r><w:t>данных</w:t></w:r></w:p>'
                             '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>SQLite</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                             '</w:body></w:document>')
        self.assertEqual(read_document(document), "Аналитик данных\nSQLite")
        pdf = self.dir / "пример.pdf"
        writer = QPdfWriter(str(pdf))
        painter = QPainter(writer)
        painter.drawText(100, 250, "Аналитик данных")
        writer.newPage()
        painter.drawText(100, 250, "Python SQLite")
        painter.end()
        del writer
        result = read_document(pdf)
        self.assertIn("Аналитик", result)
        self.assertIn("SQLite", result)

    def test_empty_scan_and_broken_files(self):
        for filename in ("resume.txt", "resume.docx", "resume.doc"):
            path = self.dir / filename
            path.touch()
            with self.assertRaises(ImportProblem):
                read_document(path)
        pdf = self.dir / "scan.pdf"
        writer = QPdfWriter(str(pdf))
        painter = QPainter(writer)
        painter.drawRect(20, 20, 150, 100)
        painter.end()
        del writer
        with self.assertRaisesRegex(ImportProblem, "скана"):
            read_document(pdf)

    def test_storage_opt_in_never_saves_microphone(self):
        target = self.dir / "profile.json"
        profile = Profile(CV, "Вакансия", ("Мои личные слова",))
        save_profile(profile, False, target)
        self.assertFalse(target.exists())
        save_profile(profile, True, target)
        self.assertEqual(load_profile(target), Profile(CV, "Вакансия"))
        self.assertNotIn("личные слова", target.read_text(encoding="utf-8"))
        save_profile(profile, False, target)
        self.assertFalse(target.exists())

    def test_preview_edit_apply_delete(self):
        source = self.dir / "резюме.txt"
        source.write_text(CV, encoding="utf-8")
        target = self.dir / "profile.json"
        editor = ProfileDialog(Profile(), ("У нас 8 человек.",), path=target)
        editor.setAttribute(Qt.WA_DontShowOnScreen)
        editor.show()
        self.addCleanup(editor.close)
        editor.read(source)
        deadline = time.monotonic() + 8
        while editor.reader is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.005)
        self.assertIsNone(editor.reader)
        self.assertEqual(editor.resume.toPlainText(), CV)
        self.assertFalse(editor.profile.resume)
        editor.resume.insertPlainText("Проект. ")
        editor.words.setPlainText("У нас 9 человек.")
        editor.remember.setChecked(True)
        editor.apply.click()
        self.assertIn("Проект. ", load_profile(target).resume)
        self.assertEqual(editor.edited, ["У нас 9 человек."])
        self.assertEqual(source.read_text(encoding="utf-8"), CV)
        editor.reset.click()
        editor.commit()
        self.assertFalse(target.exists())


class GroundingTests(unittest.TestCase):
    def test_unknown_experience_is_not_taken_from_job_ad(self):
        profile = Profile(CV, "5 лет коммерческого опыта, Kubernetes, команда из 10 человек. 5000 RPS.")
        for question in ("Сколько лет коммерческого опыта у вас есть?", "Руководили ли вы командой?",
                         "Какая была нагрузка в продакшене?", "Вы работали с Kubernetes?",
                         "Сколько человек было в команде?", "Сколько месяцев длился проект?",
                         "Назовите вашу зарплату.", "Как звали вашего работодателя?"):
            answer = Evidence(profile).personal(question)
            self.assertTrue(answer and answer.startswith("Нет подтверждённых данных"), (question, answer))

    def test_resume_and_spoken_evidence(self):
        evidence = Evidence(Profile(CV, spoken=("В команде было 17 человек, а проект длился 8 месяцев.",)))
        self.assertIn("SQLite", evidence.personal("Расскажите о вашем последнем проекте."))
        self.assertIn("пять тестов", evidence.personal("Опишите ваши обязанности."))
        self.assertIn("17 человек", evidence.personal("Сколько человек было в команде?"))
        self.assertIn("8 месяцев", evidence.personal("Сколько месяцев длился проект?"))
        self.assertIsNone(evidence.personal("Чем отличается SQL от NoSQL?"))

    def test_conflict_and_latest_spoken_value(self):
        profile = Profile("Команда из 5 человек.", spoken=("Нас было 3 человека.", "Нас было 7 человек."))
        reply = Evidence(profile).personal("Сколько человек было в команде?")
        self.assertIn("7 человек", reply)
        self.assertIn("5 человек", reply)
        self.assertNotIn("3 человека", reply)
        self.assertIn("расходятся", reply)

    def test_equal_counts_and_technical_discussion(self):
        profile = Profile("Команда из 7 человек.", spoken=("Нас было семь человек.",))
        evidence = Evidence(profile)
        self.assertNotIn("расходятся", evidence.personal("Какого размера была ваша команда?"))
        self.assertIsNone(evidence.personal("Как бы вы тестировали приложение?"))
        self.assertIn("Нет подтверждённых", evidence.personal("Как вы тестировали приложение?"))

    def test_selection_does_not_expose_contacts_or_unrelated_requirements(self):
        profile = Profile("test@example.com\n+7 999 111 22 33\n" + CV, "Нужен администратор Kubernetes")
        facts = Evidence(profile)
        result = facts.personal("Расскажите о себе")
        self.assertIn("SQLite", result)
        self.assertNotIn("@", result)
        self.assertNotIn("999", result)
        self.assertNotIn("Kubernetes", result)
        self.assertIn("только требования", facts.reference("Как работает Kubernetes?"))

    def test_facts_outlive_context_and_edits_preserve_new_speech(self):
        d = Dialogue()
        d.hear(2, "У нас было 8 человек.", microphone=True)
        edited_at = d.spoken_count
        d.hear(5, "Проект длился 6 месяцев.", microphone=True)
        d.expire(210)
        d.hear(220, "Следующий вопрос.")
        d.replace_spoken(["У нас было 9 человек."], edited_at)
        self.assertEqual(list(d.spoken), ["У нас было 9 человек.", "Проект длился 6 месяцев."])
        self.assertFalse(d.turns)

    def test_only_technical_part_uses_generator(self):
        worker = Session()
        events = []
        worker.update.connect(lambda *args: events.append(args))
        content = QuestionGroup(("Сколько человек было в команде?", "Что такое SQLite?"),
                                "Собеседник — У вас было 45 человек.")
        req = worker.replace(content, profile=Profile(CV))
        with patch("app.session.stream_answer", return_value=[(0, "Описание SQLite")]) as answer:
            worker.respond(req, content, "", "", profile=Profile(CV))
        answer.assert_called_once()
        result = "".join(text for _, kind, text in events if kind == "piece")
        self.assertNotIn("45", result)
        self.assertIn("1. Нет подтверждённых данных", result)
        self.assertIn("2. Описание SQLite", result)
        self.assertIn("каталог книг", answer.call_args.args[1])
