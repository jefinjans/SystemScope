"""Launch the desktop monitor with python -m app.desktop."""
import argparse
import math
import sys
from pathlib import Path
import sqlite3
import time
from collections import deque
from threading import Event

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QThread, Signal, Slot, QStandardPaths
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMainWindow, QTableView, QVBoxLayout, QWidget, QPushButton)
import pyqtgraph as pg

from app.monitoring.processes import ProcessCollector, select_rows
from app.monitoring.system import Collector
from app.monitoring.gpu import GpuMonitor
from app.analytics_view import Analytics
from app.history import Store, Rules, extract


class Sampler(QThread):
    ready = Signal(object, object, float)
    failed = Signal(str)
    notice = Signal(str)

    def __init__(self, interval, store, settings):
        super().__init__()
        self.interval = interval
        self.store = store
        self.settings = settings
        self.stopping = Event()
        self.consumed = Event()
        self.consumed.set()

    def run(self):
        writer = None
        gpu = None
        try:
            rules = Rules()
            system = Collector()
            gpu = GpuMonitor()
            processes = ProcessCollector()
            processes.sample()
            while not self.stopping.wait(self.interval):
                if not self.consumed.is_set():
                    continue
                metrics = system.sample()
                metrics["gpu"], metrics["vram"] = gpu.sample()
                timestamp = time.monotonic()
                stamp = time.time()
                rows = processes.sample()
                try:
                    if writer is None:
                        self.store.initialize()
                        writer = self.store.open_writer()
                    values = extract(metrics)
                    events = rules.evaluate(values, timestamp, self.settings)
                    self.store.record(stamp, values, events, writer)
                    self.notice.emit("Alert: " + ", ".join(sorted(rules.active)) if rules.active else "")
                except (sqlite3.Error, OSError) as exc:
                    rules = Rules()
                    if writer is not None:
                        writer.close()
                        writer = None
                    self.notice.emit(f"History unavailable · {exc}")
                self.consumed.clear()
                self.ready.emit(metrics, rows, timestamp)
        except Exception as exc:
            self.failed.emit(f"Sampling stopped • {exc}")
        finally:
            if gpu is not None:
                gpu.close()
            if writer is not None:
                writer.close()


class ProcessModel(QAbstractTableModel):
    headers = ("PID", "Process", "CPU %", "RAM MiB")

    def __init__(self):
        super().__init__()
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.headers[section]

    def data(self, index, role):
        if not index.isValid() or role != Qt.DisplayRole:
            return None
        row = self.rows[index.row()]
        column = index.column()
        if column == 0:
            return str(row.pid)
        if column == 1:
            return row.name or "Unavailable"
        if column == 2:
            return format_number(row.cpu)
        return format_number(row.memory, 2**20)

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


def format_number(value, scale=1):
    return "—" if value is None else f"{value / scale:,.1f}"


class Dashboard(QMainWindow):
    def __init__(self, interval=2, store=None):
        super().__init__()
        self.setWindowTitle("SystemScope")
        self.resize(1120, 810)
        panel = QWidget()
        self.setCentralWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(QLabel("SystemScope", objectName="title"))
        header.addStretch()
        directory = Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)) / "SystemScope"
        self.analytics = Analytics(store or Store(directory / "history.sqlite3"), self)
        history_button = QPushButton("History and alerts")
        history_button.clicked.connect(self.open_history)
        header.addWidget(history_button)
        self.alert = QLabel()
        self.alert.setStyleSheet("color: #ffd787")
        header.addWidget(self.alert)
        self.status = QLabel("Collecting baseline…", objectName="status")
        header.addWidget(self.status)
        layout.addLayout(header)
        grid = QGridLayout()
        layout.addLayout(grid)
        self.values = []
        self.details = []
        for i, label in enumerate(("CPU", "Memory", "GPU", "Disk read", "Download")):
            card = QFrame(objectName="card")
            box = QVBoxLayout(card)
            box.addWidget(QLabel(label))
            value = QLabel("—", objectName="metric")
            box.addWidget(value)
            self.values.append(value)
            detail = QLabel("Waiting for sample", objectName="detail")
            box.addWidget(detail)
            self.details.append(detail)
            grid.setColumnStretch(i, 1)
            grid.addWidget(card, 0, i)
        self.details[2].setToolTip("GPU load is the busiest engine across adapters. Dedicated memory is summed across adapters.")
        self.history = deque(maxlen=120)
        self.started = time.monotonic()
        charts = QHBoxLayout()
        layout.addLayout(charts, 2)
        self.curves = []
        for title, color in (("CPU utilization", "#39dfbc"), ("Memory utilization", "#8db3ff"),
                             ("GPU utilization", "#d2a6ff")):
            plot = pg.PlotWidget(background="#142235", title=title)
            plot.setLabel("left", "%")
            plot.setLabel("bottom", "Elapsed seconds")
            plot.setYRange(0, 100, padding=0)
            plot.showGrid(y=True, alpha=0.2)
            plot.setMouseEnabled(x=False, y=False)
            self.curves.append(plot.plot(pen=pg.mkPen(color, width=2), symbol="o",
                                         symbolSize=3, symbolBrush=color))
            charts.addWidget(plot)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.count = QLabel("Processes")
        controls.addWidget(self.count)
        controls.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name or PID")
        self.search.setClearButtonEnabled(True)
        controls.addWidget(self.search)
        controls.addWidget(QLabel("Sort by"))
        self.sort = QComboBox()
        for title, key in (("CPU", "cpu"), ("Memory", "memory"), ("Name", "name"), ("PID", "pid")):
            self.sort.addItem(title, key)
        controls.addWidget(self.sort)
        self.freeze = QPushButton("Freeze list")
        self.freeze.setCheckable(True)
        self.freeze.setToolTip("Pause process rows while charts and recording continue")
        self.freeze.toggled.connect(self.toggle_processes)
        controls.addWidget(self.freeze)
        self.rows = []
        self.shown_rows = self.rows
        self.model = ProcessModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        layout.addWidget(self.table, 3)
        self.setStyleSheet("""
            QWidget { background: #101c2b; color: #dfebf7; font: 10pt 'Segoe UI'; }
            QLabel#title { font: bold 22pt 'Segoe UI'; }
            QFrame#card, QFrame#card QLabel { background: #1e3248; border-radius: 9px; }
            QLabel#metric { color: #e8f8ff; font: bold 21pt 'Segoe UI'; }
            QLabel#detail, QLabel#status { color: #afc5dc; font-size: 9pt; }
            QPushButton, QLineEdit, QComboBox { background: #233950; border: 1px solid #47637c;
                                                border-radius: 6px; padding: 7px 10px; }
            QPushButton:hover, QPushButton:checked { background: #375776; }
            QHeaderView::section { background: #233950; padding: 6px; border: 0; }
            QTableView { alternate-background-color: #152638; selection-background-color: #375776; }
        """)
        self.search.textChanged.connect(self.refresh_rows)
        self.sort.currentIndexChanged.connect(self.refresh_rows)
        self.worker = Sampler(interval, self.analytics.store, self.analytics.thresholds())
        self.analytics.changed.connect(self.set_thresholds)
        self.worker.notice.connect(self.alert.setText)
        self.worker.ready.connect(self.update_sample)
        self.worker.failed.connect(self.status.setText)
        self.worker.finished.connect(self.finish_close)
        self.closing = False
        self.worker.start()

    def open_history(self):
        self.analytics.show()
        self.analytics.raise_()
        self.analytics.load()

    def set_thresholds(self, settings):
        self.worker.settings = settings

    def toggle_processes(self, frozen):
        self.freeze.setText("Resume list" if frozen else "Freeze list")
        if not frozen:
            self.shown_rows = self.rows
        self.refresh_rows()

    @Slot()
    def refresh_rows(self):
        matches = select_rows(self.shown_rows, self.search.text(), self.sort.currentData())
        self.model.replace(matches)
        self.count.setText(f"Processes  ·  {len(matches)} / {len(self.shown_rows)}")

    @Slot(object, object, float)
    def update_sample(self, sample, rows, timestamp):
        cpu = sample["cpu"]
        memory = getattr(sample["memory"], "percent", None)
        gpu = sample.get("gpu")
        values = (cpu, memory, gpu, sample["disk_read"], sample["download"])
        for i, (label, value) in enumerate(zip(self.values, values)):
            label.setText("Unavailable" if value is None else
                          f"{format_number(value)}%" if i < 3 else f"{format_number(value, 2**20)} MiB/s")
        mem = getattr(sample["memory"], "available", None)
        details = (f"{len(sample['cores'] or [])} logical processors",
                   f"{format_number(mem, 2**30)} GiB available",
                   f"{format_number(sample.get('vram'), 2**30)} GiB dedicated in use",
                   f"Write {format_number(sample['disk_write'], 2**20)} MiB/s",
                   f"Upload {format_number(sample['upload'], 2**20)} MiB/s")
        for label, detail in zip(self.details, details):
            label.setText(detail)
        self.history.append((timestamp - self.started, cpu, memory, gpu))
        for i, curve in enumerate(self.curves, 1):
            curve.setData([point[0] for point in self.history],
                          [math.nan if point[i] is None else point[i] for point in self.history],
                          connect="finite")
        self.rows = rows
        if not self.freeze.isChecked():
            self.shown_rows = rows
            self.refresh_rows()
        self.status.setText(time.strftime("Updated %H:%M:%S"))
        self.worker.consumed.set()

    def closeEvent(self, event):
        if self.worker.isRunning():
            self.closing = True
            self.worker.stopping.set()
            self.status.setText("Finishing current sample…")
            event.ignore()
        else:
            self.analytics.close()
            self.analytics.pool.shutdown(wait=False)
            event.accept()

    @Slot()
    def finish_close(self):
        if self.closing:
            self.close()


def main():
    parser = argparse.ArgumentParser(description="SystemScope desktop dashboard")
    parser.add_argument("--interval", type=float, default=2)
    parser.add_argument("--database", type=Path, help="SQLite history file (default: per-user app data)")
    args = parser.parse_args()
    if not 0.5 <= args.interval <= 3600:
        parser.error("--interval must be between 0.5 and 3600 seconds")
    app = QApplication(sys.argv[:1])
    window = Dashboard(args.interval, Store(args.database) if args.database else None)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
