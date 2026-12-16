"""Read Windows GPU performance counters on the sampling thread."""
import ctypes as ct
from collections import defaultdict
import math
import sys


class CounterValue(ct.Structure):
    _fields_ = [("status", ct.c_uint32), ("value", ct.c_double)]


class CounterItem(ct.Structure):
    _fields_ = [("name", ct.c_wchar_p), ("reading", CounterValue)]


def busiest_engine(readings):
    totals = defaultdict(float)
    for name, value in readings:
        # Each process contributes a separate counter to a physical GPU engine.
        engine = name.partition("_luid_")[2].split("#", 1)[0]
        if engine and value >= 0 and math.isfinite(value):
            totals[engine] += value
    return min(max(totals.values()), 100.0) if totals else None


class GpuMonitor:
    def __init__(self):
        self.query = ct.c_void_p()
        self.counters = {}
        if sys.platform != "win32":
            return
        pdh = ct.WinDLL("pdh")
        handle = ct.c_void_p
        integer = ct.c_uint32
        pointer = ct.POINTER
        for name, args in (
            ("PdhOpenQueryW", [ct.c_wchar_p, ct.c_size_t, pointer(handle)]),
            ("PdhAddEnglishCounterW", [handle, ct.c_wchar_p, ct.c_size_t, pointer(handle)]),
            ("PdhCollectQueryData", [handle]),
            ("PdhGetFormattedCounterArrayW", [handle, integer, pointer(integer), pointer(integer), handle]),
            ("PdhCloseQuery", [handle]),
        ):
            function = getattr(pdh, name)
            function.argtypes = args
            function.restype = integer
        self.pdh = pdh
        if pdh.PdhOpenQueryW(None, 0, ct.byref(self.query)):
            return
        for key, path in (
            ("gpu", r"\GPU Engine(*)\Utilization Percentage"),
            ("vram", r"\GPU Adapter Memory(*)\Dedicated Usage"),
        ):
            counter = handle()
            if not pdh.PdhAddEnglishCounterW(self.query, path, 0, ct.byref(counter)):
                self.counters[key] = counter
        if self.counters:
            pdh.PdhCollectQueryData(self.query)

    def readings(self, key):
        counter = self.counters.get(key)
        if counter is None:
            return []
        size, count = ct.c_uint32(), ct.c_uint32()
        read = self.pdh.PdhGetFormattedCounterArrayW
        if read(counter, 0x8200, ct.byref(size), ct.byref(count), None) != 0x800007D2:
            return []
        buffer = ct.create_string_buffer(size.value)
        if read(counter, 0x8200, ct.byref(size), ct.byref(count), buffer):
            return []
        return [(item.name, item.reading.value)
                for item in (CounterItem * count.value).from_buffer(buffer)
                if item.name and item.reading.status in (0, 1)]

    def sample(self):
        if not self.counters or self.pdh.PdhCollectQueryData(self.query):
            return None, None
        dedicated = [value for name, value in self.readings("vram")
                     if name.startswith("luid_") and value >= 0 and math.isfinite(value)]
        return busiest_engine(self.readings("gpu")), sum(dedicated) if dedicated else None

    def close(self):
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
            self.query = ct.c_void_p()
            self.counters.clear()
