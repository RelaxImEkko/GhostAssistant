import json
import time
from urllib.request import Request

from .engines import HTTP, SESSION_KEY

INSTRUCTIONS = (
    "Ты опытный инженер и наставник. Помоги кандидату подготовиться к собеседованию. "
    "Дай точный ответ на русском языке в двух-трёх простых предложениях. Начни с сути. "
    "Для технической задачи назови решение и его ограничения, проверь пример. "
    "Для вопроса о прошлом опыте предложи структуру ответа, без вымышленных фактов. "
    "В расшифровке речи возможны опечатки в названиях терминов."
)
BASELINE = (
    "You are a senior engineer helping a candidate practice for an interview. "
    "Answer in Russian in two short sentences, no preamble. Start with the direct answer. "
    "Be precise, check examples and mention important limitations. For personal questions "
    "give a structure for the candidate to fill in, never invent personal details. "
    "The question may contain speech recognition errors. Ask for clarification if unclear."
)


def stream_answer(url, text, instructions=INSTRUCTIONS, max_tokens=160):
    """Yield visible answer fragments and their monotonic timestamps."""
    data = {
        "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": text}],
        "stream": True, "temperature": 0.0, "seed": 42, "max_tokens": max_tokens,
        "cache_prompt": False,
    }
    request = Request(url + "/v1/chat/completions", json.dumps(data).encode(),
                      {"Content-Type": "application/json", "Authorization": "Bearer " + SESSION_KEY})
    with HTTP.open(request, timeout=90) as response:
        for line in response:
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if payload == b"[DONE]":
                break
            part = json.loads(payload)
            if "error" in part:
                raise RuntimeError(part["error"])
            if choices := part.get("choices"):
                delta = choices[0]["delta"].get("content")
                if delta:
                    yield time.perf_counter(), delta
