"""An interactive smoke test on local samples or typed questions."""
from time import perf_counter

from app.answers import stream_answer
from app.engines import answer_engine, speech_engine
from app.speech import IT_TERMS, recognize
from bench.prepare import audio_path, questions


def main():
    cases = questions()
    print("Локальная проверка   /   Whisper Small + Qwen 4B")
    print("Загрузка моделей. Микрофон выключен.", flush=True)
    with answer_engine() as (llm, _, _), speech_engine("small", audio_ctx=576) as (stt, _, _):
        warmup = recognize(stt, audio_path(0).read_bytes(), IT_TERMS)
        list(stream_answer(llm, warmup))
        for i, question in enumerate(cases[1:], 1):
            print(f"{i:2}  {question}")
        print("\nУкажи номер готовой записи или введи свой вопрос текстом.")
        print("Пустая строка завершит тест. Ответы модели могут содержать ошибки.")
        while True:
            try:
                choice = input("\nНомер или вопрос > ").strip()
            except EOFError:
                return
            if not choice:
                return
            start = perf_counter()
            if choice.isdecimal():
                if len(choice) > 2 or not 1 <= int(choice) < len(cases):
                    print("Выбери запись от 1 до 10.")
                    continue
                question = recognize(stt, audio_path(int(choice)).read_bytes(), IT_TERMS)
                print("Распознано за %.2f с" % (perf_counter() - start))
                print(question)
                if not question:
                    continue
            else:
                question = choice
            print()
            for _, delta in stream_answer(llm, question):
                print(delta, end="", flush=True)
            print("\n\nПолный ответ за %.2f с" % (perf_counter() - start))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
