import os
import subprocess
import sys
from types import SimpleNamespace
import pytest

from app.main import render_processes
from app.monitoring import processes as procs


def test_measurement_and_pid_reuse(monkeypatch):
    info = dict(name="test", create_time=1, cpu_times=SimpleNamespace(user=3, system=1),
                memory_info=SimpleNamespace(rss=1024))
    monkeypatch.setattr(procs.psutil, "pids", lambda: [12])
    monkeypatch.setattr(procs.psutil, "Process", lambda pid: SimpleNamespace(as_dict=lambda **kw: info))
    monkeypatch.setattr(procs, "monotonic", iter([2, 4, 6]).__next__)
    collector = procs.ProcessCollector(native=False)
    assert collector.sample()[0].cpu is None
    info["cpu_times"].user += 3
    assert collector.sample() == [procs.ProcessRow(12, "test", 150, 1024)]
    info.update(create_time=5, memory_info=None)
    assert collector.sample() == [procs.ProcessRow(12, "test", None, None)]
    assert list(collector.previous) == [(12, 5)]


def test_exit_and_denial_during_inspection(monkeypatch):
    monkeypatch.setattr(procs.psutil, "pids", lambda: [11, 12])
    def inspect(pid):
        def read(**kwargs):
            raise (procs.psutil.NoSuchProcess if pid == 11 else procs.psutil.AccessDenied)(pid)
        return SimpleNamespace(as_dict=read)
    monkeypatch.setattr(procs.psutil, "Process", inspect)
    assert procs.ProcessCollector(native=False).sample() == [procs.ProcessRow(12, None, None, None)]


def test_selection_and_display():
    rows = [procs.ProcessRow(31, "Alpha", 20, 5), procs.ProcessRow(3, "beta", 3, 200),
            procs.ProcessRow(4, None, None, None)]
    for sort, order in [("cpu", [31, 3, 4]), ("memory", [3, 31, 4]),
                        ("name", [31, 3, 4]), ("pid", [3, 4, 31])]:
        assert [r.pid for r in procs.select_rows(rows, "", sort)] == order
    assert procs.select_rows(rows, "ALP", "pid") == rows[:1]
    assert procs.select_rows(rows, "3", "pid") == rows[1:2]
    assert "1 shown / 3 matched" in render_processes(rows, "", "memory", 1)
    assert "No matching processes" in render_processes(rows, "missing", "cpu", None)


def test_live_child_exit():
    collector = procs.ProcessCollector()
    with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                          stdin=subprocess.PIPE) as child:
        try:
            first = {r.pid: r for r in collector.sample()}
            assert first[child.pid].memory > 0
        finally:
            child.communicate(input=b"", timeout=10)
    second = {r.pid: r for r in collector.sample()}
    assert child.pid not in second
    assert second[os.getpid()].cpu >= 0


def test_windows_snapshot_matches_idle_child():
    collector = procs.ProcessCollector()
    if collector.snapshot is None:
        pytest.skip("Windows x64 process snapshot required")
    script = "import sys; print('ready', flush=True); sys.stdin.read()"
    with subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as child:
        try:
            assert child.stdout.readline().strip() == b"ready"
            # A Windows venv launcher may spawn the actual interpreter as a child.
            ps = procs.psutil.Process(child.pid)
            pid = ps.pid
            before = ps.memory_info().rss
            readings = {item[0]: item for item in collector.snapshot.read()}
            _, name, created, total, rss = readings[pid]
            after = ps.memory_info().rss
            assert name.casefold() == ps.name().casefold()
            assert min(before, after) - 65536 <= rss <= max(before, after) + 65536
            assert abs(created / 1e7 - 11644473600 - ps.create_time()) < 0.1
            times = ps.cpu_times()
            assert abs(total - times.user - times.system) < 0.1
        finally:
            child.communicate(input=b"", timeout=10)


def test_snapshot_failure_switches_to_portable():
    collector = procs.ProcessCollector()
    def unavailable():
        raise OSError("query unavailable")
    collector.snapshot = SimpleNamespace(read=unavailable)
    sample = {row.pid: row for row in collector.sample()}
    assert collector.snapshot is None
    assert sample[os.getpid()].memory > 0
