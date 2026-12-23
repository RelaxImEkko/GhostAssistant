import unittest
from unittest.mock import patch

from app.grounding import Evidence
from app.profile import Profile
from app.questions import QuestionGroup
from app.session import Session


FEED = "Разработал с нуля ленту заказов на Vue."
QUESTIONS = ("Какую ленту вы разработали с нуля?", "И сколько недель заняла первая версия?")


class PersonalReplies(unittest.TestCase):
    def reply(self, profile, *parts, context=""):
        worker = Session()
        events = []
        worker.update.connect(lambda *args: events.append(args))
        question = QuestionGroup(parts, context)
        ident = worker.replace(question, profile=profile)
        with patch("app.session.stream_answer") as generate:
            worker.respond(ident, question, "", "", profile=profile)
        generate.assert_not_called()
        self.assertEqual(events[-1], (ident, "done", ""))
        return "".join(text for _, kind, text in events if kind == "piece")

    def test_interview_combines_answers_without_echoing_noisy_asr_or_job_title(self):
        cv = "Frontend-разработчик · Vue, HTML, JavaScript\n" + FEED
        words = ("Okay.", "Разрабатывал с нуля ленту заказов на Vue Фронтенд разработчик я.",
                 "Разработка 1-й версии заняла 9 недель.")
        expected = "Я с нуля разработал ленту заказов на Vue. На первую версию ушло 9 недель."
        self.assertEqual(self.reply(Profile(cv, spoken=words), *QUESTIONS), expected)

    def test_partial_answer_leaves_an_unconfirmed_detail_out(self):
        profile = Profile(FEED, "Первая версия заняла 11 недель.")
        answer = self.reply(profile, *QUESTIONS, context="Собеседник — У вас ушло 6 недель?")
        self.assertTrue(answer.startswith("Я с нуля разработал"))
        self.assertIn("Нет подтверждённых данных", answer)
        self.assertIn("первой версии", answer)
        self.assertNotRegex(answer, r"\d")

    def test_intro_and_personal_contribution(self):
        profile = Profile("Почта: test@example.com\nУчебный проект — каталог книг на Python и SQLite. "
                          "Написал импорт CSV и пять тестов.", spoken=("Ну, я ещё добавил поиск.",))
        answer = self.reply(profile, "Расскажите о себе.")
        self.assertIn("Мой учебный проект — каталог книг на Python и SQLite.", answer)
        self.assertIn("Я написал импорт CSV и пять тестов", answer)
        self.assertIn("добавил поиск", answer)
        self.assertNotRegex(answer, "из резюме|Вы сказали|@|Ну,|\\n")

    def test_team_and_duration_keep_their_subjects(self):
        profile = Profile(spoken=("В команде было 17 человек, а проект длился 8 месяцев.",))
        answer = self.reply(profile, "Сколько человек было в команде?", "А сколько длился проект?")
        self.assertEqual(answer, "У нас в команде было 17 человек, а сам проект длился 8 месяцев.")

    def test_preserve_negation_team_work_and_qualifications(self):
        profile = Profile("С Kubernetes я не работал.\nМы сделали сервис на Python.\n"
                          "Помогала с тестированием API в учебном проекте.")
        self.assertIn("не работал", self.reply(profile, "Вы работали с Kubernetes?"))
        self.assertEqual(self.reply(profile, "Что вы сделали на Python?"), "Мы сделали сервис на Python.")
        self.assertIn("Я помогала с тестированием API в учебном проекте.",
                      self.reply(profile, "Что вы делали с API?"))

    def test_duration_conflict_not_masked_by_same_version_number(self):
        profile = Profile("Разработка 1-й версии заняла 6 недель.",
                          spoken=("Разработка 1-й версии заняла 9 недель.",))
        answer = self.reply(profile, QUESTIONS[1])
        self.assertIn("расходятся", answer)
        self.assertIn("6 недель", answer)
        self.assertIn("9 недель", answer)
        self.assertNotIn("ушло", answer)

    def test_personal_follow_up_and_different_project(self):
        evidence = Evidence(Profile("Проект на Java длился 2 месяца.",
                                    spoken=("Разработка заняла три недели.",)))
        self.assertIn("три недели", evidence.personal("А сколько времени это заняло?"))
        self.assertIn("Нет подтверждённых", evidence.personal("Сколько длился ваш проект на Go?"))
        self.assertIsNone(evidence.personal("Как работает сборщик мусора в Go?"))

    def test_avoid_turning_employer_requirements_or_hypotheticals_into_claims(self):
        profile = Profile("Желаемая должность: руководитель команды.\n"
                          "Если бы я руководил командой, я бы нанял 5 человек.",
                          "Мы ищем руководителя команды.")
        self.assertIn("Нет подтверждённых", self.reply(profile, "Вы руководили командой?"))

    def test_pdf_headers_roles_wrapped_lines_and_unrelated_actors(self):
        cv = ("Frontend-разработчик · Vue, HTML, JavaScript\n"
              "Проектирую базы данных и API, настраиваю приложения\nна Linux. "
              "Вместе с коллегой создал сайт агентства.\n"
              "КЛЮЧЕВЫЕ НАВЫКИ\nИнфраструктура Linux, Docker Compose, Nginx\n"
              "ОПЫТ РАБОТЫ\nFrontend-разработчик · Компания 01.2025 – 12.2025\n"
              "Личный вклад\n" + FEED + " Руководитель видел комментарии и мог менять их\n"
              "цвет. Создал Docker-образ для тестирования сайта.\n"
              "Ускорил загрузку товаров в каталоге за счёт нового индекса в SQLite и оптимизации\n"
              "SQL-запроса с выборкой по 30 товаров.\nРабота в команде")
        profile = Profile(cv, spoken=("Разрабатывал с нуля ленту заказов на Vue Фронтенд разработчик я.",
                                      "Разработка первой версии заняла 9 недель."))
        intro = self.reply(profile, "Расскажите о себе")
        self.assertEqual(intro.count("frontend-разработчик"), 1)
        self.assertIn("на Linux.", intro)
        self.assertNotRegex(intro, "разработчик я|Компания|2025|НАВЫКИ|9 недель")
        self.assertNotIn("9 недель", self.reply(profile, "Какие у вас были обязанности?"))
        self.assertIn("Нет подтверждённых", self.reply(profile, "Вы руководили командой?"))
        self.assertIn("выборкой по 30 товаров", self.reply(profile, "Как вы ускорили загрузку товаров?"))
        self.assertEqual(self.reply(profile, "Что вы делали на Vue?"), "Я с нуля разработал ленту заказов на Vue.")
        self.assertIn("Я создал Docker-образ", self.reply(profile, "Как вы работали с Docker?"))
        self.assertNotIn("ленту", self.reply(profile, "Какой у вас стек?"))

    def test_spoken_negation_never_upgraded_to_positive_action(self):
        cv = "Работал с Docker."
        profile = Profile(cv, spoken=("Я не работал с Docker.",))
        self.assertIn("расходятся", self.reply(profile, "Вы работали с Docker?"))
        self.assertIn("расходятся", self.reply(profile, "Расскажите о вашем опыте с Docker."))

    def test_factual_link_preserves_team_subject_and_contents(self):
        self.assertEqual(self.reply(Profile("Команда из 5 человек внедрила сервис."),
                                    "Сколько человек было в команде?"), "Команда из 5 человек внедрила сервис.")
        self.assertEqual(self.reply(Profile("Разработали сервис на Python."), "Вы работали с Python?"),
                         "Мы разработали сервис на Python.")

    def test_no_assumption_of_production_or_leadership_from_keywords(self):
        profile = Profile("Учебный проект на Go. Помогал руководителю с отчётами.\n"
                          "Руководитель согласовывал платежи.")
        self.assertIn("Нет подтверждённых", self.reply(profile, "Вы руководили командой?"))
        self.assertIn("Нет подтверждённых", self.reply(profile, "Вы использовали Go в продакшене?"))

    def test_bare_metrics_and_nominal_tasks_sound_spoken(self):
        profile = Profile("Разработка REST API на Python.\nНавыки: SQL, Git.",
                          spoken=("Четыре недели.",))
        self.assertEqual(self.reply(profile, "Что вы делали на Python?"),
                         "В мои задачи входила разработка REST API на Python.")
        self.assertEqual(self.reply(profile, "Сколько недель заняла разработка?"),
                         "На это ушло четыре недели.")

    def test_explicit_actor_and_spoken_correction_take_priority_over_an_inference(self):
        cv = "Написал API мой коллега, а я проверял документацию."
        self.assertNotIn("Я написал", self.reply(Profile(cv), "Что вы делали с API?"))
        self.assertEqual(self.reply(Profile("Я разработчик."), "Расскажите о себе."), "Я разработчик.")
        profile = Profile("Работал с Python.", spoken=("С Python я работал только на учебном проекте.",))
        answer = self.reply(profile, "Вы работали с Python?")
        self.assertIn("только на учебном проекте", answer)
        self.assertEqual(answer.count("Python"), 1)

    def test_dont_attach_other_project_to_a_specific_question(self):
        profile = Profile("Разработал сайт на Python.", spoken=("Создал приложение на Java.",
                                                                  "Разработка заняла четыре недели."))
        self.assertNotIn("недели", self.reply(profile, "Что вы разработали?"))
        self.assertIn("Нет подтверждённых", self.reply(profile, "Какую ленту вы разработали с нуля?"))
        self.assertIn("Нет подтверждённых", self.reply(profile, "Что вы делали с Кафкой?"))

    def test_negative_and_uncertain_speech_do_not_turn_into_claims(self):
        profile = Profile("Учебный проект на Go.", spoken=("Я не помню, сколько недель это заняло.",))
        self.assertIn("Нет подтверждённых", self.reply(profile, "А сколько это заняло времени?"))
        self.assertIn("Нет подтверждённых", self.reply(profile, "Как вы справились с конфликтом в команде?"))

    def test_followups_need_evidence_for_the_specific_request(self):
        cv = "Работал с Python в учебном проекте. Проект на Go длился 3 месяца."
        for question in ("В чём была сложность?", "А какой был результат?", "Почему вы выбрали Python?",
                         "У вас есть опыт работы с распределёнными системами?",
                         "Сколько недель заняла первая версия?", "За сколько вы сделали первую версию?",
                         "Сколько лет у вас опыта с Python?"):
            with self.subTest(question=question):
                self.assertIn("Нет подтверждённых", self.reply(Profile(cv), question))
        profile = Profile(cv, spoken=("Выбрал Python, потому что уже знал его.",))
        self.assertIn("Я выбрал Python, потому что уже знал его.", self.reply(profile, "Почему выбрали Python?"))
        self.assertIn("учебном", self.reply(profile, "Расскажите о своём опыте с Питоном."))

    def test_personal_question_preserves_project_and_not_unrelated_measurement(self):
        cv = "Разработал сервис на Python. Проект на Go длился 3 месяца."
        answer = self.reply(Profile(cv), "Что вы разработали на Python?", "А сколько длился этот проект?")
        self.assertIn("Я разработал сервис на Python.", answer)
        self.assertIn("Нет подтверждённых", answer)
        self.assertNotIn("3 месяца", answer)
        profile = Profile("Разработал сервис на Python.", spoken=("Проект длился 3 месяца.",))
        answer = self.reply(profile, "Что вы разработали на Python?", "А сколько длился этот проект?")
        self.assertIn("3 месяца", answer)

    def test_prevent_false_positive_on_a_job_requirement_and_unrelated_tech(self):
        profile = Profile("Я работал с Python. В команде было 5 человек.",
                          "Знание Kafka обязательно.", ("У нас в команде было 5 человек.",))
        self.assertIn("Нет подтверждённых", self.reply(profile, "Вы работали с Кафкой?"))
        self.assertIn("Нет подтверждённых", self.reply(profile, "Использовали ли вы Кафку?"))
        self.assertEqual(self.reply(profile, "Вы работали с Python?"), "Я работал с Python.")
