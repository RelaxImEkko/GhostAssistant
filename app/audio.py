"""WASAPI output capture only. No default input or microphone fallback."""
import audioop
import wave
from dataclasses import dataclass

import pyaudiowpatch as pa

from .buffer import FRAME, RATE, RecentAudio


@dataclass(frozen=True)
class Output:
    name: str
    loopback: int
    playback: int | None
    channels: int
    rate: int


def outputs(api):
    host = api.get_host_api_info_by_type(pa.paWASAPI)
    speakers = {}
    for i in range(api.get_device_count()):
        info = api.get_device_info_by_index(i)
        if info["hostApi"] == host["index"] and info["maxOutputChannels"]:
            speakers[info["name"]] = i
    devices = []
    for info in api.get_loopback_device_info_generator():
        if not info["isLoopbackDevice"] or info["hostApi"] != host["index"]:
            continue
        name = info["name"].removesuffix(" [Loopback]")
        devices.append(Output(name, info["index"], speakers.get(name),
                              info["maxInputChannels"], int(info["defaultSampleRate"])))
    return sorted(devices, key=lambda x: x.playback != host["defaultOutputDevice"])


class Loopback:
    def __init__(self):
        self.api = pa.PyAudio()
        self.buffer = RecentAudio()
        self.stream = self.player = None

    def start(self, device):
        self.stop()
        info = self.api.get_device_info_by_index(device.loopback)
        if not info["isLoopbackDevice"] or device.channels not in (1, 2):
            raise ValueError("Выберите стереовыход WASAPI.")
        pending = bytearray()
        state = None

        def capture(data, count, timing, flags):
            nonlocal state
            if data:
                if device.channels == 2:
                    data = audioop.tomono(data, 2, .5, .5)
                chunk, state = audioop.ratecv(data, 2, 1, device.rate, RATE, state)
                pending.extend(chunk)
                while len(pending) >= FRAME * 2:
                    self.buffer.add(bytes(pending[:FRAME * 2]))
                    del pending[:FRAME * 2]
            return None, pa.paContinue

        self.stream = self.api.open(
            format=pa.paInt16, channels=device.channels, rate=device.rate,
            input=True, input_device_index=device.loopback, frames_per_buffer=device.rate // 50,
            stream_callback=capture)

    def active(self):
        return self.stream is not None and self.stream.is_active()

    def play_example(self, device, file):
        if not self.active() or device.playback is None:
            raise ValueError("Для теста выберите доступный выход.")
        with wave.open(str(file), "rb") as source:
            if source.getparams()[:3] != (1, 2, RATE):
                raise ValueError("Нужна запись 16 кГц.")
            raw = source.readframes(source.getnframes())
        # Bound the peak of the sample itself. Leave Windows volume untouched.
        raw = audioop.mul(raw, 2, min(.25, 1800 / max(1, audioop.max(raw, 2))))
        data, _ = audioop.ratecv(raw, 2, 1, RATE, device.rate, None)
        if device.channels == 2:
            data = audioop.tostereo(data, 2, 1, 1)
        offset = 0

        def playback(_, count, timing, flags):
            nonlocal offset
            n = count * device.channels * 2
            piece = data[offset:offset+n]
            offset += n
            return piece, pa.paComplete if offset >= len(data) else pa.paContinue

        self.player = self.api.open(
            format=pa.paInt16, channels=device.channels, rate=device.rate,
            output=True, output_device_index=device.playback, frames_per_buffer=device.rate // 50,
            stream_callback=playback)

    def stop(self):
        try:
            player, self.player = self.player, None
            stream, self.stream = self.stream, None
            try:
                if player:
                    player.close()
            finally:
                if stream:
                    stream.close()
        finally:
            self.buffer.clear()

    def close(self):
        try:
            self.stop()
        finally:
            self.api.terminate()
