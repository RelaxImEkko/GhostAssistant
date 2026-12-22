"""Sample RSS of both engines and total GPU memory on this Windows machine."""
import ctypes
import subprocess
from threading import Event, Thread


class Counters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                ("peak", ctypes.c_size_t), ("working_set", ctypes.c_size_t),
                ("rest", ctypes.c_size_t * 6)]


def rss(proc):
    handle = ctypes.c_void_p(proc._handle)
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        raise ctypes.WinError()
    return counters.working_set


class Memory:
    def __init__(self, *processes):
        self.processes = processes
        self.peak_ram = self.peak_gpu = 0
        self.stop = Event()
        self.worker = Thread(target=self.sample, daemon=True)

    def sample(self):
        while not self.stop.is_set():
            used = sum(rss(proc) for proc in self.processes)
            self.peak_ram = max(self.peak_ram, round(used / 2**20))
            result = subprocess.check_output(
                ["nvidia-smi", "--id=0", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                creationflags=subprocess.CREATE_NO_WINDOW, timeout=5)
            self.peak_gpu = max(self.peak_gpu, int(result.strip()))
            self.stop.wait(0.75)

    def __enter__(self):
        self.worker.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.worker.join()
