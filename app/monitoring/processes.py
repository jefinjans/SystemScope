"""Read one process snapshot per interval."""
from dataclasses import dataclass
import platform
import sys
import struct
from time import monotonic

import psutil

from app.monitoring.system import rate


@dataclass
class ProcessRow:
    pid: int
    name: str | None
    cpu: float | None
    memory: int | None


class ProcessCollector:
    def __init__(self, native=True):
        self.previous = {}
        self.snapshot = None
        if native and sys.platform == "win32" and struct.calcsize("P") == 8 and platform.machine().upper() == "AMD64":
            from app.monitoring.windows_snapshot import WindowsSnapshot
            try:
                self.snapshot = WindowsSnapshot()
            except (AttributeError, OSError):
                pass

    def portable_read(self):
        for pid in psutil.pids():
            try:
                process = psutil.Process(pid)
                info = process.as_dict(attrs=["name", "create_time", "cpu_times", "memory_info"],
                                       ad_value=None)
            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                yield pid, None, None, None, None
                continue
            times = info["cpu_times"]
            total = None if times is None else times.user + times.system
            yield pid, info["name"], info["create_time"], total, getattr(info["memory_info"], "rss", None)

    def sample(self):
        if self.snapshot is not None:
            try:
                readings = self.snapshot.read()
            except (ValueError, OSError):
                self.snapshot = None
                self.previous.clear()
        if self.snapshot is None:
            readings = self.portable_read()
        current = {}
        rows = []
        timestamp = monotonic() if self.snapshot else None
        for pid, name, created, total, rss in readings:
            cpu = None
            # PID 0 represents idle time on Windows.
            if pid and total is not None and created is not None:
                identity = (pid, created)
                now = timestamp if timestamp is not None else monotonic()
                if identity in self.previous:
                    before, started = self.previous[identity]
                    fraction = rate(before, total, now - started)
                    if fraction is not None:
                        cpu = 100 * fraction
                current[identity] = (total, now)
            rows.append(ProcessRow(pid, name, cpu, rss))
        self.previous = current
        return rows


def select_rows(rows, search, sort):
    query = search.strip().casefold()
    if query.isdecimal():
        matches = [row for row in rows if query == str(row.pid)]
    else:
        matches = [row for row in rows if query in (row.name or "").casefold()]
    def key(row):
        value = getattr(row, sort)
        if value is not None:
            if sort in ("memory", "cpu"):
                value = -value
            elif sort == "name":
                value = value.casefold()
        return value is None, value, row.pid
    return sorted(matches, key=key)
