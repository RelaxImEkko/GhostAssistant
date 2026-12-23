"""Regression cases for spoken IT interviews, with no live devices or recordings."""
import unittest
from unittest.mock import Mock, patch

from app.answers import explanation_plan
from app.profile import Profile
from app.questions import Dialogue, QuestionGroup, coding_task, expects_answer, question_parts
from app.session import Session
from app.speech import refine_terms


SCHEMA = "Есть таблица orders с полями id, user_id, amount и created_at."
SQL = SCHEMA + " Напиши SQL-запрос для пяти пользователей с наибольшей суммой заказов за 30 дней. Минимум три заказа."
FOLLOW = "А где же сам SQL-запрос?"
PROJECT = "Расскажи о самом сложном проекте из своего опыта. С какими технологиями ты работал? С какими проблемами столкнулся?"


class Interview(unittest.TestCase):
    def collect(self, task, responses, profile=Profile()):
        worker = Session()
        events = []
        worker.update.connect(lambda i, k, v: events.append((k, v)))
        with patch("app.session.stream_answer", side_effect=[[(0, r)] for r in responses]) as mock:
            worker.respond(worker.replace(task), task, "", "local", profile=profile)
        return events, mock

    def test_domain_specific_speech(self):
        for phrase, terms in (
            ("Что такое рак-архитектура и чем она отличается от дообучения?", ["RAG"]),
            ("А что такое именно рак архитектура?", ["RAG"]),
            ("Чем отличаются методы под и патч в REST API?", ["PUT", "PATCH"]),
            ("Для чего нужны Докер и Кибернеттис?", ["Docker", "Kubernetes"]),
            ("Чем отличается inner join от full over JOIN?", ["FULL OUTER JOIN"]),
            ("Что такое энд? Как с их помощью реализовать поиск по документам в векторной базе данных?", ["эмбеддинг"]),
            ("Таблица ордер с полями айди юзер айди амаут и крейт этни секью запрос за 30 дней.", ["orders", "user_id", "amount", "created_at", "SQL", "30"]),
            ("Где же сам секьюри запрос?", ["SQL"]),
        ):
            with self.subTest(phrase=phrase):
                result = refine_terms(phrase, lambda: "Docker")
                for term in terms:
                    self.assertIn(term.casefold(), result.casefold())
        for phrase in ("Мы не обсуждали рак.", "Рак живёт в реке.", "Книга лежит под столом.", "Установили патч вчера.", "Исполнить ордер надо завтра."):
            retry = Mock()
            self.assertEqual(refine_terms(phrase, retry), phrase)
            retry.assert_not_called()

    def test_dropped_database_needs_matching_audio_evidence(self):
        phrase = "Что такое индекс в каким образом он ускоряет выполнение запросов?"
        whisper = Mock(return_value="Что такое индексы в PostgreSQL? Каким образом он ускоряет запросы?")
        result = refine_terms(phrase, whisper)
        self.assertIn("индекс в PostgreSQL", result)
        self.assertIn("выполнение запросов", result)
        whisper.assert_called_once()
        for value in ("Другой запрос в PostgreSQL", "Что такое индексы в системе?", ""):
            self.assertEqual(refine_terms(phrase, lambda: value), phrase)

    def test_follow_up_only_receives_latest_task(self):
        for follow in (FOLLOW, "Где же сам SQL запрос?", "Покажи сам код", "А можно без подзапроса?"):
            d = Dialogue()
            d.hear(5, PROJECT)
            d.hear(25, "Напишите функцию на Python.")
            d.hear(50, SQL)
            g = d.hear(64, follow)
            self.assertIsNotNone(g)
            self.assertIn("orders", g.prompt)
            self.assertIn("Минимум три", g.prompt)
            self.assertNotIn("Python", g.prompt)
            self.assertNotIn("проекте", g.prompt)
            self.assertTrue(coding_task(g.text, g.context), follow)
            self.assertNotIn("orders", d.hear(65, "Следующий вопрос. Что такое кэш?").prompt)

    def test_change_sql_window_after_pause(self):
        for follow in ("А теперь за 14 дней.", "А если взять последние 14 дней?",
                       "А теперь перепиши тот же запрос за 14 дней.",
                       "А как изменится запрос за последние 14 дней?"):
            d = Dialogue()
            if follow.endswith("."):
                self.assertIsNone(d.hear(1, follow))
            d.hear(5, SQL)
            g = d.hear(25, follow)
            self.assertIsNotNone(g, follow)
            self.assertIn("orders", g.text)
            self.assertIn("14 дней", g.text)
            self.assertTrue(coding_task(g.text))
            _, mock = self.collect(g, ["SELECT id FROM orders;"])
            self.assertIn("только итоговое решение", mock.call_args.args[1])

    def test_sql_assignment_even_if_verb_was_dropped(self):
        text = SCHEMA + " SQL запрос, который выведет покупателей за последние 14 дней."
        self.assertTrue(expects_answer(text))
        self.assertTrue(coding_task(text))
        self.assertTrue(coding_task("Составьте запрос для выборки из таблицы customers."))
        for theory in ("Чем отличается SQL от NoSQL?", "Что делает этот SQL-запрос?", "Почему запрос выполняется медленно?", "Расскажи про таблицы и запросы."):
            self.assertFalse(coding_task(theory))

    def test_no_unrelated_questions_in_followup(self):
        d = Dialogue()
        d.hear(1, "Что такое JOIN?")
        d.hear(15, "Как работает RAG?")
        g = d.hear(30, "А когда его стоит использовать?")
        self.assertIn("RAG", g.prompt)
        self.assertNotIn("JOIN", g.prompt)

    def test_explicit_transition_keeps_new_constraints_only(self):
        d = Dialogue()
        d.hear(2, "Напиши на Python функцию для разворота списка.")
        group = d.hear(13, "Хорошо, а теперь есть таблица payments. Напиши SQL запрос для подсчёта строк.", started=2.8)
        self.assertNotIn("Python", group.prompt)
        self.assertIn("payments", d.hear(30, "А можно через подзапрос?").prompt)

    def test_hybrid_fallback_uses_terminology(self):
        worker = Session()
        with patch("app.session.recognize", return_value="Что такое рак-архитектура?"):
            self.assertIn("RAG", worker.transcribe(b"abc", "hybrid", "stt"))

    def test_comparison_and_knowledge(self):
        group = QuestionGroup(question_parts("Что такое REST API, какие основные принципы REST и чем отличаются PUT и PATCH?"))
        outline, detail, facts = explanation_plan(group)
        self.assertIn("PUT", outline)
        self.assertIn("PATCH", detail)
        self.assertIn("принципы REST", detail)
        self.assertIn("REST", facts)
        self.assertNotIn("SOAP", outline + detail + facts)
        for q, key in (("Как работает RAG?", "поиск"), ("Что такое эмбеддинг?", "вектор"),
                       ("Что такое индекс в PostgreSQL?", "B-tree"), ("Для чего нужен Kubernetes?", "Pod")):
            self.assertIn(key.lower(), explanation_plan(QuestionGroup((q,)))[2].lower())

    def test_missing_personal_project_gets_one_hypothetical_story(self):
        for phrase in (PROJECT, "Какой самый сложный проект был у тебя?", "Расскажите о сложном проекте и трудностях."):
            events, gen = self.collect(QuestionGroup(question_parts(phrase)), ["Допустим, сервис перегружен."] * 4)
            self.assertEqual(gen.call_count, 1)
            self.assertEqual(str(events).count("Гипотетический пример"), 1)
            self.assertNotIn("Нет подтверждённых", str(events))
        events, gen = self.collect("Сколько месяцев длился проект?", [])
        self.assertFalse(gen.called)
        self.assertIn("Нет подтверждённых", str(events))

    def test_technical_claims_have_limits(self):
        _, details, _ = explanation_plan(QuestionGroup(("Что такое индекс в PostgreSQL?",)))
        self.assertIn("EXPLAIN ANALYZE", details)
        self.assertIn("без чисел", details)
        _, details, facts = explanation_plan(QuestionGroup(("Что такое RAG-архитектура?",)))
        self.assertIn("не исключает галлюцинации", facts)
        self.assertIn("модель может ошибиться", details)
        self.assertIn("генерацию ответа", details)

    def test_project_uses_real_details_before_an_example(self):
        profile = Profile("Проект — каталог книг на SQLite.\nРазработал поиск по автору.",
                          spoken=("Я настроил индекс для поиска книг.",))
        events, gen = self.collect(QuestionGroup(question_parts(PROJECT)), [], profile)
        self.assertIn("SQLite", str(events))
        self.assertIn("индекс", str(events))
        self.assertNotIn("Гипотетический", str(events))
        self.assertFalse(gen.called)

    def test_code_retry_and_rejection(self):
        valid = "```sql\nSELECT user_id, SUM(amount) FROM orders GROUP BY user_id;\n```"
        events, gen = self.collect(SQL, ["Следует сделать выборку.", valid])
        self.assertEqual(gen.call_count, 2)
        self.assertIn("orders", gen.call_args.args[1])
        self.assertIn(("retry", ""), events)
        self.assertEqual(events[-2:], [("piece", valid), ("done", "")])
        for bad in ("Из таблицы выберем клиентов.", "```sql\nЗдесь запрос\n```", "```sql\nSELECT id FROM"):
            events, gen = self.collect(SQL, [bad, bad])
            self.assertEqual(gen.call_count, 2)
            self.assertEqual(events[-1][0], "error")
        events, gen = self.collect("Напиши функцию на Python для суммы.", ["```python\ndef f(:\n```", "def f(a, b):\n    return a+b"])
        self.assertEqual(gen.call_count, 2)
        self.assertEqual(events[-1][0], "done")

    def test_explicit_code_vs_explanation(self):
        events, mock = self.collect("Напиши код на SQL для выборки из orders.",
                                    ["```python\nprint(0)\n```", "select * from orders;"])
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(events[-1][0], "done")
        for request in ("Напиши объяснение без кода на Python.", "Напиши инструкцию по установке Python."):
            events, mock = self.collect(request, ["Инструкция"])
            self.assertEqual(mock.call_count, 1)
            self.assertEqual(events[-1][0], "done")

    def test_strict_code_guard_and_no_false_activation(self):
        from app.tasks import has_solution
        self.assertFalse(has_solution("```python\ndef unfinished():\n    pass\n```"))
        self.assertFalse(has_solution("```sql\nSELECT SUM(amount FROM orders;\n```", sql=True))
        self.assertFalse(expects_answer("SQL."))
        self.assertFalse(coding_task("Что делает SQL запрос, который выбирает данные из users?"))
        self.assertTrue(coding_task("Покажите реализацию сортировки слиянием на Python."))
