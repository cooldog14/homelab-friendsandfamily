"""STT ASGI body cap rejects declared and chunked oversized uploads."""
import asyncio
import sys
import unittest
from pathlib import Path

STT = Path(__file__).resolve().parents[2] / "stacks/apps/config/stt"
sys.path.insert(0, str(STT))
from bodylimit import MaxBodySize  # noqa: E402


class Echo:
    def __init__(self, catch=False) -> None:
        self.called = False
        self.catch = catch

    async def __call__(self, scope, receive, send) -> None:
        self.called = True
        try:
            body = b""
            while True:
                message = await receive()
                if message["type"] != "http.request":
                    break
                body += message.get("body", b"")
                if not message.get("more_body"):
                    break
        except Exception:
            if not self.catch:
                raise
            await send({"type": "http.response.start", "status": 400, "headers": []})
            await send({"type": "http.response.body", "body": b"parse error"})
            return
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": body})


def run(app, headers, chunks):
    sent = []

    async def receive():
        if chunks:
            body = chunks.pop(0)
            return {"type": "http.request", "body": body, "more_body": bool(chunks)}
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "headers": headers}
    asyncio.run(app(scope, receive, send))
    return sent


class BodyLimitTests(unittest.TestCase):
    def test_content_length_over_limit_is_rejected_before_app(self):
        app = Echo()
        sent = run(MaxBodySize(app, 4), [(b"content-length", b"5")], [])
        self.assertFalse(app.called)
        self.assertEqual(sent[0]["status"], 413)

    def test_chunked_body_over_limit_is_rejected(self):
        app = Echo()
        sent = run(MaxBodySize(app, 4), [], [b"abc", b"de"])
        self.assertEqual(sent[0]["status"], 413)

    def test_413_survives_form_parser_exception_conversion(self):
        app = Echo(catch=True)
        sent = run(MaxBodySize(app, 4), [], [b"abc", b"de"])
        self.assertEqual([item["status"] for item in sent if item["type"] == "http.response.start"], [413])

    def test_body_at_limit_passes(self):
        app = Echo()
        sent = run(MaxBodySize(app, 4), [], [b"abcd"])
        self.assertTrue(app.called)
        self.assertEqual(sent[0]["status"], 200)
        self.assertEqual(sent[1]["body"], b"abcd")


if __name__ == "__main__":
    unittest.main()
