"""History range selection, alert settings and report export."""
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import QSettings, QTimer, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QListWidget, QPushButton, QSpinBox, QVBoxLayout)

from app.history import METRICS, Thresholds, utc, write_report


class Analytics(QDialog):
    changed = Signal(object)

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.setWindowTitle("SystemScope · History and alerts")
        self.resize(760, 700)
        self.store = store
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.task = None
        self.settings = QSettings("SystemScope", "Alerts")
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.period = QComboBox()
        for label, seconds in (("Last hour", 3600), ("Last day", 86400), ("Last week", 604800)):
            self.period.addItem(label, seconds)
        self.metric = QComboBox()
        for key, label in METRICS.items():
            self.metric.addItem(label, key)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(lambda: self.load())
        export = QPushButton("Export HTML report…")
        export.clicked.connect(self.export)
        self.controls = [self.period, self.metric, refresh, export]
        for widget in self.controls:
            controls.addWidget(widget)
        layout.addLayout(controls)
        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()}, background="#142235")
        self.curve = self.plot.plot(pen="#34d3bc", symbol="o", symbolSize=3)
        layout.addWidget(self.plot)
        self.status = QLabel()
        layout.addWidget(self.status)
        layout.addWidget(QLabel("Alert events · newest first"))
        self.events = QListWidget()
        layout.addWidget(self.events)
        form = QFormLayout()
        self.fields = {}
        for key, title, maximum in (("cpu", "CPU threshold (%)", 100), ("seconds", "CPU duration (s)", 3600),
                                    ("memory", "RAM threshold (%)", 100), ("free", "Free space threshold (%)", 100)):
            field = QSpinBox()
            field.setRange(0, maximum)
            field.setValue(self.settings.value(key, getattr(Thresholds(), key), type=int))
            self.fields[key] = field
            form.addRow(title, field)
        layout.addLayout(form)
        apply = QPushButton("Apply alert thresholds")
        apply.clicked.connect(self.apply)
        layout.addWidget(apply)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.complete)
        self.period.currentIndexChanged.connect(lambda: self.load())
        self.metric.currentIndexChanged.connect(lambda: self.load())

    def thresholds(self):
        return Thresholds(**{key: field.value() for key, field in self.fields.items()})

    def apply(self):
        for key, field in self.fields.items():
            self.settings.setValue(key, field.value())
        self.changed.emit(self.thresholds())
        self.status.setText("Alert thresholds saved")

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save performance report", "systemscope-report.html", "HTML (*.html)")
        if path:
            if Path(path).suffix.lower() != ".html":
                self.status.setText("Choose a filename ending in .html")
                return
            self.load(path)

    def load(self, path=None):
        if self.task is not None:
            return
        for widget in self.controls:
            widget.setEnabled(False)
        self.status.setText("Reading history…")
        end = time.time()
        start = end - self.period.currentData()
        metric = self.metric.currentData()
        def read():
            self.store.initialize()
            stats, points, events = self.store.summary(start, end, metric)
            if path:
                write_report(path, start, end, stats, events)
            return stats[0], points, events[:100], len(events)
        self.path = path
        self.task = self.pool.submit(read)
        self.timer.start()

    def complete(self):
        if not self.task.done():
            return
        self.timer.stop()
        try:
            count, points, events, total = self.task.result()
            self.curve.setData([t for t, _ in points], [math.nan if v is None else v for _, v in points],
                               connect="finite")
            self.plot.setLabel("left", self.metric.currentText())
            self.events.clear()
            self.events.addItems([f"{utc(t)}  {message}" for t, message in events])
            status = f"{count} samples · {len(events)} of {total} events"
            self.status.setText(f"Saved {self.path} · {status}" if self.path else status)
        except Exception as exc:
            self.status.setText(f"History unavailable · {exc}")
        finally:
            self.task = None
            for widget in self.controls:
                widget.setEnabled(True)
