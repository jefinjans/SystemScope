"""Run from the project root with python -m tools.profile_dashboard."""
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil


def dashboard(folder):
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import QApplication
    from app.desktop import Dashboard, Store, ProcessCollector

    times = {"scan": [], "write": []}
    def instrument(method, key):
        def measured(*args, **kwargs):
            start = time.perf_counter()
            result = method(*args, **kwargs)
            times[key].append(1000 * (time.perf_counter() - start))
            return result
        return measured
    ProcessCollector.sample = instrument(ProcessCollector.sample, "scan")
    Store.record = instrument(Store.record, "write")
    app = QApplication([])
    window = Dashboard(1, Store(folder / "benchmark.sqlite"))
    window.show()
    timer = QTimer()
    timer.setTimerType(Qt.PreciseTimer)
    last = time.perf_counter()
    gaps = []
    def tick():
        nonlocal last
        now = time.perf_counter()
        gaps.append(max(0, 1000 * (now - last) - 20))
        last = now
    timer.timeout.connect(tick)
    timer.start(20)
    def sample(*args):
        n = len(window.history)
        if n == 2:
            for values in times.values():
                values.clear()
            gaps.clear()
            print(os.getpid(), flush=True)
        if n == 10:
            print(json.dumps({"scan_ms": statistics.median(times["scan"]),
                              "write_ms": statistics.median(times["write"]),
                              "delay_p95_ms": statistics.quantiles(gaps, n=100)[94],
                              "delay_max_ms": max(gaps), "rows": len(window.rows)}), flush=True)
            window.close()
    window.worker.ready.connect(sample)
    QTimer.singleShot(90000, window.close)
    app.exec()


def observe():
    with tempfile.TemporaryDirectory() as temp, subprocess.Popen(
        [sys.executable, "-m", "tools.profile_dashboard", temp], stdout=subprocess.PIPE, text=True
    ) as child:
        target = psutil.Process(int(child.stdout.readline()))
        def cpu():
            values = target.cpu_times()
            return values.user + values.system
        start_cpu = cpu()
        start = time.perf_counter()
        memory = []
        # Read the completion line independently so both counters are sampled before exit.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(1) as pool:
            done = pool.submit(child.stdout.readline)
            while not done.done():
                memory.append(target.memory_info().rss / 2**20)
                last_cpu = cpu()
                last = time.perf_counter()
                time.sleep(0.05)
            result = json.loads(done.result())
        elapsed = last - start
        result.update(seconds=elapsed, cpu_pct=100*(last_cpu-start_cpu)/elapsed,
                      median_rss_mib=statistics.median(memory), max_rss_mib=max(memory))
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        dashboard(Path(sys.argv[1]))
    else:
        observe()
