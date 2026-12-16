import os
import time
from threading import Event

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QApplication

from app import desktop


def spin_until(predicate, timeout=15):
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    timer.start(20)
    QTimer.singleShot(int(timeout * 1000), loop, loop.quit)
    loop.exec()
    assert predicate()


def test_live_dashboard(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    from app import analytics_view
    from PySide6.QtCore import QSettings
    settings_path = str(tmp_path / "thresholds.ini")
    monkeypatch.setattr(analytics_view, "QSettings", lambda *args: QSettings(settings_path, QSettings.IniFormat))
    window = desktop.Dashboard(0.5, desktop.Store(tmp_path / "live.sqlite"))
    window.analytics.fields["memory"].setValue(0)
    window.analytics.apply()
    assert QSettings(settings_path, QSettings.IniFormat).value("memory", type=int) == 0
    window.show()
    try:
        spin_until(lambda: len(window.history) >= 2)
        assert all(window.values[i].text() != "Unavailable" for i in (0, 1, 3, 4))
        assert all(len(curve.getData()[0]) >= 2 for curve in window.curves)
        window.freeze.click()
        frozen_rows = window.shown_rows
        samples = len(window.history)
        spin_until(lambda: len(window.history) > samples)
        assert window.shown_rows is frozen_rows
        window.freeze.click()
        assert window.shown_rows is window.rows
        assert window.history.maxlen == 120
        window.search.setText(str(os.getpid()))
        assert window.model.rowCount() == 1
        index = window.model.index(0, 0)
        assert window.model.data(index, Qt.DisplayRole) == str(os.getpid())
        assert not window.model.flags(index) & Qt.ItemIsEditable
        window.search.clear()
        window.sort.setCurrentText("Memory")
        memory = [r.memory for r in window.model.rows if r.memory is not None]
        assert memory == sorted(memory, reverse=True)
        assert not window.grab().isNull()
        window.open_history()
        view = window.analytics
        spin_until(lambda: view.task is None)
        assert len(view.curve.getData()[0]) >= 2
        assert "Memory" in window.alert.text()
        assert view.events.count() >= 1
        report = tmp_path / "report.html"
        from app.analytics_view import QFileDialog
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(report), "HTML"))
        view.export()
        spin_until(lambda: view.task is None)
        assert "Review the largest working sets" in report.read_text(encoding="utf-8")
    finally:
        window.close()
        spin_until(lambda: not window.isVisible() and not window.worker.isRunning())


def test_input_during_slow_scan(monkeypatch):
    app = QApplication.instance() or QApplication([])
    scanning = Event()
    release = Event()
    def slow_sample(self):
        scanning.set()
        release.wait(5)
        return []
    monkeypatch.setattr(desktop.ProcessCollector, "sample", slow_sample)
    window = desktop.Dashboard(0.5)
    window.show()
    try:
        spin_until(scanning.is_set)
        started = time.monotonic()
        QTimer.singleShot(50, lambda: window.search.setText("python"))
        spin_until(lambda: window.search.text() == "python", 2)
        assert time.monotonic() - started < 2
        assert window.worker.isRunning()
    finally:
        window.close()
        release.set()
        spin_until(lambda: not window.isVisible() and not window.worker.isRunning())
