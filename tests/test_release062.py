import unittest
from unittest.mock import patch
from PySide6.QtGui import QImage

from app.answers import explanation_plan
from app.grounding import Evidence
from app.profile import Profile
from app.questions import Dialogue, QuestionGroup, coding_task, question_parts
from app.session import Session
from app.speech import refine_terms
from app.vision import ScreenFrame

PROJECT = ("Теперь поговорим о тебе. Расскажи о самом сложном проекте из своего опыта. "
           "С какими технологическими трудностями ты сталкивался и как их решал.")
TASK = ("You are given two non-empty linked lists representing two non-negative integers. "
        "The digits are stored in reverse order, and each of their nodes contains a single digit. "
        "Add the two numbers and return the sum as a linked list.")
SCREEN = ("LeetCode\n2. Add Two Numbers\nPython3\n" + TASK +
          "\nExample 1:\nInput: l1 = [2,4,3], l2 = [5,6,4]\nOutput: [7,0,8]\n"
          "class Solution:\n    def addTwoNumbers(self, l1, l2):")
QUERY = ("Есть таблица invoices с полями id, client_id, price и paid_at. "
         "Напиши SQL-запрос для подсчёта сумм по клиентам.")
VALID = "SELECT i.client_id, SUM(i.price) AS total FROM invoices i GROUP BY i.client_id ORDER BY total;"


class Regression(unittest.TestCase):
    def setUp(self):
        self.worker = Session()
        self.events = []
        self.worker.update.connect(lambda i,k,v: self.events.append((k,v)))

    def respond(self, q, answers):
        self.events.clear()
        with patch("app.session.stream_answer", side_effect=[[(0,s)] for s in answers]) as gen:
            self.worker.respond(self.worker.replace(q), q, "", "local")
        return gen

    def test_project_group_and_evidence(self):
        for verb in ["решал", "решали", "решил", "преодолел", "справился с ними"]:
            parts = question_parts(PROJECT.replace("решал", verb))
            story = Evidence(Profile()).project_story(parts)
            self.assertTrue(story and story.needs_example, parts)
        gen = self.respond(QuestionGroup(question_parts(PROJECT)), ["Допустим, задача решена."] * 4)
        self.assertEqual(gen.call_count, 1)
        self.assertIn("STAR", gen.call_args.kwargs["instructions"])
        self.assertNotIn("Нет подтверждённых", str(self.events))
        self.assertIn("Гипотетический пример", str(self.events))
        story = Evidence(Profile("Проект — поиск книг.\nРазработал индекс.", spoken=("Я настроил кеш.",))).project_story(question_parts(PROJECT))
        self.assertFalse(story.needs_example)
        self.assertIn("кеш", str(story.facts))
        self.assertIsNone(Evidence(Profile()).project_story(("Расскажи о сложном проекте.", "Как работает Redis?")))

    def test_spoken_correction(self):
        d = Dialogue()
        d.hear(5, "Что такое эмбеддинг? Как его используют?")
        g = d.hear(20, "Точнее, как с его помощью искать по базе документов.", started=7)
        self.assertIsNotNone(g)
        self.assertIn("эмбеддинг",g.text)
        self.assertIn("документов",g.text)
        self.assertIsNone(d.hear(21,"Точнее, я уже уточнил."))
        self.assertIsNone(d.hear(22,"Точнее, как это работает?",microphone=True))
        self.assertNotIn("эмбеддинг",d.hear(23,"Следующий вопрос. Что такое TCP?").text)

    def test_sql_name_recovery(self):
        bad = "Есть таблица с полями id, sku, cost."
        self.assertIn("таблица sales с",refine_terms(bad,lambda:"Есть таблица sales с полями id, sku, cost."))
        self.assertEqual(refine_terms(bad,lambda:"Таблица orders с полями created_at, currency."),bad)
        self.assertEqual(refine_terms("Docker и Kibernetes", lambda:""),"Docker и Kubernetes")

    def test_table_after_a_pause(self):
        from app.buffer import as_wav
        from unittest.mock import Mock
        words = b"\x10\x08" * 16000
        clip = as_wav(words + bytes(12800) + words*3)
        self.worker.russian = Mock()
        self.worker.russian.recognize.side_effect = [
            "И ещё задача. Есть таблица с полями id, sku, cost.",
            "Есть таблица products с полями id, sku и cost."]
        with patch("app.session.recognize", return_value=""):
            result = self.worker.transcribe(clip,"hybrid","local")
        self.assertIn("таблица products с полями id, sku, cost",result)
        self.worker.russian.recognize.side_effect = [
            "Есть таблица с полями id, sku, cost.",
            "Есть таблица Order с полями id, sku, cost.",
            "Есть таблица inventory с полями id, sku, cost."]
        with patch("app.session.recognize", return_value=""):
            result = self.worker.transcribe(clip,"hybrid","local")
        self.assertIn("таблица inventory",result)

    def test_exercise_classification(self):
        for task in [TASK, "Given a string s, return the length of its longest unique substring.",
                     "Дан массив чисел. Верните максимальную сумму подмассива.",
                     "Given a binary tree, find its depth."]:
            self.assertTrue(coding_task(task),task)
        for task in ["What is a linked list?", "What does this function print?", "Что выведет код?",
                     "Given a list of clients, explain the role of a business analyst."]:
            self.assertFalse(coding_task(task))

    def test_screen_fast_path(self):
        img=QImage(16,16,QImage.Format_RGB32)
        img.fill(0)
        frame=ScreenFrame(img)
        code="class Solution:\n    def addTwoNumbers(self, l1, l2):\n        return l1"
        with patch("app.vision.read_text",return_value=SCREEN), patch.object(self.worker,"vision_url") as slow, \
                patch("app.vision.stream_answer",side_effect=[[(0,"342 + 465 = 807")],[(0,code)]]) as gen:
            self.worker.respond(self.worker.replace(frame),frame,"","local")
        slow.assert_not_called()
        self.assertIn("Python",str(gen.call_args_list[0]))
        self.assertIn("addTwoNumbers",str(gen.call_args_list[0]))
        self.assertIn(("retry",""),self.events)
        self.assertEqual(self.events[-1],("done",""))
        self.assertTrue(frame.image.isNull())

    def test_verify_sql(self):
        for wrong in [VALID.replace("i.price","i.amount"),VALID.replace("invoices","users"),
                      "SELECT client_id FROM invoices WHERE paid > CURRENT_DATE - INTERVAL '30 days';"]:
            gen=self.respond(QUERY,[wrong,VALID])
            self.assertEqual(gen.call_count,2)
            self.assertIn("paid_at",gen.call_args.kwargs["instructions"])
            self.assertEqual(self.events[-1],("done",""))
        self.respond(QUERY,["SELECT paid FROM invoices;"]*2)
        self.assertEqual(self.events[-1][0],"error")
        self.assertIn("paid",self.events[-1][1])
        for valid in [VALID,"WITH x AS (SELECT id FROM invoices) SELECT id FROM x;",
                      "SELECT paid_at FROM invoices WHERE paid_at > CURRENT_DATE - INTERVAL '7 days';"]:
            self.assertEqual(self.respond(QUERY,[valid,valid]).call_count,1,valid)

    def test_python_names(self):
        q = "Допиши функцию на Python\ndef inc(x):"
        good="def inc(x):\n    return x + 1"
        for bad in ["def inc(x):\n    return y + 1", "def add(x):\n    return x + 1",
                    "def inc(n):\n    return n + 1", "class Solution:\n    pass"]:
            gen=self.respond(q,[bad,good])
            self.assertEqual(gen.call_count,2,bad)
            self.assertEqual(self.events[-1],("done",""))

    def test_reference(self):
        for q,term in [("Процессы и потоки в Python","GIL"),("Очередь сообщений RabbitMQ","ack"),
                       ("Что такое N+1 в ORM","JOIN"),("Как работает TCP","UDP"),
                       ("Docker и Kubernetes","образ"),("Что такое REST API","PATCH"),
                       ("Нормализация базы данных","таблиц")]:
            _,details,facts = explanation_plan(QuestionGroup((q,)))
            self.assertIn(term,facts)
            self.assertIn("пример",details)
            self.assertIn("например",facts.lower())

    def test_project_keeps_result_and_avoids_mixing_roles(self):
        cv = ("Проект — поиск книг.\nПроблема — медленная выдача.\n"
              "Разработал полнотекстовый индекс.\nРезультат — выдача стала быстрее.\n"
              "Проект — оплата билетов.\nНастроил Stripe.")
        q = QuestionGroup(question_parts(PROJECT))
        with patch("app.session.stream_answer") as generate:
            self.worker.respond(self.worker.replace(q), q, "", "local", profile=Profile(cv))
            generate.assert_not_called()
        answer = "".join(s for k,s in self.events if k=="piece")
        for word in ("книг", "медленная", "индекс", "быстрее"):
            self.assertIn(word,answer)
        self.assertNotIn("Stripe",answer)
        self.assertNotIn("билетов",answer)

    def test_programming_text_keeps_input_and_language(self):
        from app.vision import programming_text
        screen = SCREEN.replace("self, l1, l2","se1f, 11, 12") + "\nInput: limit = 11, cap = 12"
        result = programming_text(screen)
        self.assertIn("self, l1, l2",result)
        self.assertIn("limit = 11,",result)
        self.assertIn("JavaScript",programming_text("JavaScript\nGiven a string s, return the last digit."))

    def test_stream_repairs_cut_off_prose(self):
        def partial(*args,**kwargs):
            yield 1,"**Обзор**\n- Один тезис.\n- Один тезис.\n- **Незавершённый"
            kwargs["on_limit"]()
        with patch("app.session.stream_answer",side_effect=partial):
            self.worker.detailed = False
            q = "Что такое кэш?"
            self.worker.respond(self.worker.replace(q),q,"","local")
        self.assertIn(("revise","**Обзор**\n- Один тезис."),self.events)

    def test_stack_constraints(self):
        intro, details, facts = explanation_plan(QuestionGroup(("Для чего нужны Docker и Kubernetes?",)))
        self.assertIn("образ",intro)
        self.assertIn("HPA",intro)
        self.assertIn("HPA",details)
        intro, details, _ = explanation_plan(QuestionGroup(("Чем asyncio отличается от многопоточности?",)))
        self.assertIn("один рабочий поток",intro)
        self.assertIn("поток цикла",details)

    def test_incomplete_sql_declaration_is_not_a_complete_schema(self):
        from app.validation import schemas
        self.assertEqual(schemas("Таблица orders с полями id, user id, amount и created at."),{})
        self.assertEqual(schemas("Есть таблица sales с полями id, sku, cost."),{"sales":["id","sku","cost"]})

    def test_ocr_missing_leetcode_code_is_rejected(self):
        from app.validation import solution_issue
        task = "LeetCode. Используй класс Solution.\n" + TASK
        self.assertTrue(solution_issue("def solve():\n    return [7,0,8]", task, False))
        self.assertTrue(solution_issue("class Solution:\n    def addTwoNumbers(self,l1,l2):\n        pass",task,False))

    def test_python_undefined_names_and_sql_aliases(self):
        from app.validation import solution_issue
        self.assertFalse(solution_issue("def f(xs):\n    return [x+1 for x in xs]", "Python",False))
        self.assertTrue(solution_issue("def f(xs):\n    return [x+1 for x in ys]", "Python",False))
        task = "Напиши запрос SQL. Таблица a(id, owner), таблица b(id, name)."
        self.assertFalse(solution_issue("SELECT b.name FROM a JOIN b ON a.owner=b.id", task, True))
        self.assertTrue(solution_issue("SELECT a.name FROM a JOIN b ON a.owner=b.id", task, True))

    def test_finish_and_deduplicate(self):
        from app.prose import polish
        s = ("**Тема**\n- API использует **кэш** для чтения.\n- API использует кэш для чтения\n"
             "- **Позволяет эффективно\n\n## Подробный ответ\nТекст завершён. Включил Prometheus и")
        result = polish(s)
        self.assertEqual(result.count("для чтения"),1)
        self.assertNotIn("эффективно", result)
        self.assertTrue(result.endswith("Текст завершён."))
        self.assertEqual(polish("Он выбрал **индекс** и проверил план. Затем настроил", True),
                         "Он выбрал **индекс** и проверил план.")
        self.assertIn("**кэш**",result)

    def test_code_explanation_ends_cleanly(self):
        def finish(*args, **kwargs):
            yield 1, "\x60\x60\x60python\ndef f(x):\n    return x ** 2\n\x60\x60\x60\nКвадрат числа. Время и"
            kwargs["on_limit"]()
        q = "Напиши функцию на Python для квадрата числа."
        with patch("app.session.stream_answer", side_effect=finish):
            self.worker.respond(self.worker.replace(q),q,"","local")
        self.assertEqual(self.events[-1],("done",""))
        self.assertEqual(self.events[-2][0],"revise")
        self.assertIn("x ** 2", self.events[-2][1])
        self.assertTrue(self.events[-2][1].endswith("Квадрат числа."))

    def test_preserve_negative_and_code(self):
        from app.prose import polish
        self.assertEqual(polish("**Темы**\n- Потоки быстрее\n- Потоки не быстрее"),
                         "**Темы**\n- Потоки быстрее\n- Потоки не быстрее")
        self.assertEqual(polish("Готово.\n```python\nx = 2 ** 3\n```"), "Готово.\n```python\nx = 2 ** 3\n```")
