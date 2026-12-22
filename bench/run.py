"""Reproduce the local benchmark from the interview-assistant directory."""
import argparse
import io
import json
import re
import statistics
import time
import wave
from time import perf_counter as clock

from app.answers import BASELINE, INSTRUCTIONS, stream_answer
from app.engines import LOCAL, answer_engine, speech_engine
from app.speech import IT_TERMS, recognize
from bench.memory import Memory
from bench.prepare import audio_path, questions


def simulate_input(path, paced):
    """Deliver 20 ms frames to a memory buffer, without using a sound device."""
    data = io.BytesIO()
    with wave.open(str(path), "rb") as src, wave.open(data, "wb") as target:
        target.setparams(src.getparams())
        if src.getnframes() > 10.5 * 16000:
            raise ValueError("Speech exceeds test window. Increase audio_ctx first.")
        start = clock()
        while chunk := src.readframes(320):
            if paced:
                time.sleep(max(0, start + src.tell() / src.getframerate() - clock()))
            target.writeframesraw(chunk)
    return data.getvalue()


def reply(url, text, start, instructions=INSTRUCTIONS):
    tokens = []
    answer = ""
    for now, delta in stream_answer(url, text, instructions):
        answer += delta
        tokens.append((len(answer), round(now - start, 3)))
    if not tokens:
        raise ValueError("Empty model response")
    # Keep offsets for a human review when the opening words are filler.
    ends = [m.end() for m in re.finditer(r'[.!?](?=\s|$)', answer)]
    times = [next(t for n, t in tokens if n >= end) for end in ends]
    return {"answer": answer, "first_token": tokens[0][1], "complete": tokens[-1][1],
            "sentence_times": times, "first_sentence": times[0] if times else tokens[-1][1]}


def check_silence(url):
    silent = io.BytesIO()
    with wave.open(silent, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(32000))
    if recognize(url, silent.getvalue(), IT_TERMS):
        raise AssertionError("Unexpected output on silence")


def run(sizes, paced=True, instructions=INSTRUCTIONS):
    qs = questions()
    out = LOCAL / ("initial" if instructions == BASELINE else "measurements")
    out.mkdir(exist_ok=True, parents=True)
    with answer_engine() as (llm, llm_proc, llm_start):
        print("Qwen loaded", llm_start, flush=True)
        reference = []
        for size in sizes:
            with speech_engine(size, audio_ctx=576) as (stt, stt_proc, stt_start):
                info = {"model": size, "ctx": 576, "realtime_input": paced, "terms": IT_TERMS,
                        "instructions": instructions, "llama_start": llm_start,
                        "whisper_start": stt_start, "rows": []}
                with Memory(llm_proc, stt_proc) as memory:
                    check_silence(stt)
                    warm = clock()
                    prompt = recognize(stt, audio_path(0).read_bytes(), IT_TERMS)
                    reply(llm, prompt, warm, instructions)
                    info["warmup"] = round(clock() - warm, 3)
                    print(size, "loaded", stt_start, "warmup", info["warmup"], flush=True)
                    if not reference:
                        for i, question in enumerate(qs[1:], 1):
                            baseline = reply(llm, question, clock(), instructions)
                            reference.append(baseline)
                            print("text", i, baseline["first_sentence"], flush=True)
                    for i, question in enumerate(qs[1:], 1):
                        audio = simulate_input(audio_path(i), paced)
                        start = clock()
                        transcript = recognize(stt, audio, IT_TERMS)
                        speech_time = round(clock() - start, 3)
                        voice = reply(llm, transcript, start, instructions) if transcript else None
                        row = {"id": i, "question": question, "transcript": transcript,
                               "speech": speech_time, "text": reference[i-1], "voice": voice}
                        info["rows"].append(row)
                        print(size, i, speech_time, voice and voice["first_sentence"], transcript,
                              flush=True)
                        info.update(ram_mib=memory.peak_ram, gpu_mib=memory.peak_gpu)
                        (out / f"{size}.json").write_text(
                            json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
                times = [r["voice"]["first_sentence"] for r in info["rows"] if r["voice"]]
                print(size, "median", statistics.median(times) if times else "-",
                      "max", max(times, default="-"), "n", len(times), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", choices=("base", "small", "both"), default="both")
    parser.add_argument("--fast", action="store_true", help="skip real-time replay interval")
    parser.add_argument("--baseline", action="store_true", help="use the original English instructions")
    args = parser.parse_args()
    run(("base", "small") if args.size == "both" else (args.size,), not args.fast,
        BASELINE if args.baseline else INSTRUCTIONS)
