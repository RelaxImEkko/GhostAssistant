import unittest
from unittest.mock import patch

from app.session import Session


class SessionChecks(unittest.TestCase):
    def setUp(self):
        self.worker = Session()
        self.events = []
        self.worker.update.connect(lambda *args: self.events.append(args))

    def test_latest_wins(self):
        self.worker.replace("first")
        ident = self.worker.replace("second")
        self.assertEqual(self.worker.pending, (ident, "second"))
        self.worker.replace()
        self.assertIsNone(self.worker.pending)

    def test_cancel_during_stream(self):
        def delayed(*_):
            yield 1, "first"
            self.worker.replace()
            yield 2, "stale"
        request = self.worker.replace("hi")
        with patch("app.session.stream_answer", delayed):
            self.worker.respond(request, "hi", "", "")
        self.assertEqual(self.events, [(request, "piece", "first")])

    def test_stale_transcript_is_not_sent(self):
        def supersede(*_):
            self.worker.replace("new")
            return "old"
        request = self.worker.replace(b"audio")
        with patch("app.session.recognize", supersede), patch("app.session.stream_answer") as generate:
            self.worker.respond(request, b"audio", "", "")
        generate.assert_not_called()
        self.assertFalse(self.events)
