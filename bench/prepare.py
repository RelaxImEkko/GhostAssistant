"""Generate the Russian test set offline. No microphone or speakers."""
import json
import re
import subprocess
import wave
from array import array
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / ".local" / "audio"
WARMUP = "Чем отличается файл от папки?"
# The Russian Windows voice needs phonetic spelling for English words.
PRONUNCIATION = {
    "HTTP": "эйч ти ти пи", "LEFT JOIN": "лефт джойн", "INNER JOIN": "иннер джойн",
    "PostgreSQL": "постгрес кью эль", "Python": "пайтоне", "Docker": "докер",
    "API": "эй пи ай", "401": "четыреста один", "403": "четыреста три",
}


def questions():
    text = (ROOT / "TEST.md").read_text(encoding="utf-8").split("## 2.")[0]
    rows = re.findall(r"^\| (\d+) \| ([^|]+?) \|", text, re.M)
    if [int(n) for n, _ in rows] != list(range(1, 11)):
        raise ValueError("Expected ten questions in TEST.md")
    return [WARMUP] + [q for _, q in rows]


def spoken(text):
    for token, reading in PRONUNCIATION.items():
        text = text.replace(token, reading)
    return text


def audio_path(index):
    return AUDIO / f"{index:02}.wav"


def synthesize(phrases=None, folder=AUDIO):
    folder.mkdir(exist_ok=True, parents=True)
    script = r"""
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Speech
    $voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $voice.SelectVoice('Microsoft Irina Desktop')
    $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
        16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $texts = [Console]::In.ReadToEnd() | ConvertFrom-Json
    try {
        for ($i=0; $i -lt $texts.Length; $i++) {
            $voice.SetOutputToWaveFile((Join-Path $PWD ('{0:00}.wav' -f $i)), $format)
            $voice.Speak($texts[$i])
            $voice.SetOutputToNull()
        }
    } finally { $voice.Dispose() }
    """
    if phrases is None:
        phrases = [spoken(q) for q in questions()]
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                   input=json.dumps(phrases).encode("ascii"), cwd=folder, check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    for i in range(len(phrases)):
        path = folder / f"{i:02}.wav"
        with wave.open(str(path), "rb") as wav:
            assert wav.getparams()[:3] == (1, 2, 16000)
            pcm = array("h", wav.readframes(wav.getnframes()))
        # Keep at most 40 ms of the synthesized silence after the last sound.
        end = next(j for j in reversed(range(len(pcm))) if abs(pcm[j]) > 120)
        pcm = pcm[:end + 641]
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(pcm.tobytes())
        print(path.name, round(len(pcm)/16000, 2), "s")


if __name__ == "__main__":
    synthesize()
