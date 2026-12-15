import time
from types import SimpleNamespace

import pytest

from app.main import render
from app.monitoring import system


@pytest.mark.parametrize("before,after,elapsed,expected", [
    (100, 500, 2, 200), (4, 4, 1, 0), (5, 2, 1, None),
    (None, 2, 1, None), (4, None, 1, None), (2, 3, 0, None),
])
def test_rate(before, after, elapsed, expected):
    assert system.rate(before, after, elapsed) == expected


def test_host_sample():
    collector = system.Collector()
    time.sleep(0.5)
    sample = collector.sample()
    assert 0 <= sample["cpu"] <= 100
    assert len(sample["cores"]) == system.psutil.cpu_count()
    assert all(0 <= value <= 100 for value in sample["cores"])
    assert any(usage and usage.total > 0 for part, usage in sample["partitions"])
    assert 0 <= sample["memory"].available <= sample["memory"].total
    assert 0 <= sample["disk"].free <= sample["disk"].total
    assert sample["network"].bytes_sent >= 0
    assert sample["upload"] >= 0 and sample["download"] >= 0


def test_denied_access(monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError()
    for name in ["cpu_percent", "virtual_memory", "disk_usage", "net_io_counters",
                 "disk_partitions", "disk_io_counters"]:
        monkeypatch.setattr(system.psutil, name, denied)
    sample = system.Collector().sample()
    assert all(sample[key] is None for key in ("cpu", "cores", "partitions", "disk",
               "disk_read", "disk_write", "network", "memory", "upload", "download"))
    assert "Mounted volumes\nunavailable" in render(sample)


def test_disk_rate_recovers_after_missing_counter(monkeypatch):
    def counters(read, write):
        return SimpleNamespace(read_bytes=read, write_bytes=write)
    readings = iter([counters(100, 400), counters(500, 600), None,
                     counters(20, 30), counters(40, 90)])
    monkeypatch.setattr(system.psutil, "disk_io_counters", lambda **kw: next(readings))
    ticks = iter([0, 0, 2, 2, 4, 4, 6, 6, 8, 8])
    monkeypatch.setattr(system, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    collector = system.Collector()
    for expected in [(200, 100), (None, None), (None, None), (10, 30)]:
        sample = collector.sample()
        assert (sample["disk_read"], sample["disk_write"]) == expected


def test_unreadable_partition_keeps_healthy_volume(monkeypatch):
    collector = system.Collector()
    parts = [SimpleNamespace(mountpoint=path, fstype="NTFS")
             for path in [collector.volume, "missing-drive"]]
    def usage(path):
        if path == "missing-drive":
            raise PermissionError()
        return SimpleNamespace(free=2**30, total=2**31)
    monkeypatch.setattr(system.psutil, "disk_partitions", lambda: parts)
    monkeypatch.setattr(system.psutil, "disk_usage", usage)
    output = render(collector.sample())
    assert "1.0 GiB free / 2.0 GiB total" in output
    assert "missing-drive  NTFS  unavailable free / unavailable total" in output
