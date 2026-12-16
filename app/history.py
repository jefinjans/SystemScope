"""SQLite sampling history, alert rules and range summaries."""
import html
import os
import sqlite3
import tempfile
from contextlib import closing, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

METRICS = {
    "cpu": "CPU (%)", "memory": "Memory (%)", "upload": "Upload (B/s)",
    "download": "Download (B/s)", "disk_read": "Disk read (B/s)",
    "disk_write": "Disk write (B/s)", "free": "System volume free (%)",
    "gpu": "GPU (%)",
}


@dataclass(frozen=True)
class Thresholds:
    cpu: int = 90
    seconds: int = 30
    memory: int = 90
    free: int = 10


class Rules:
    def __init__(self):
        self.settings = None
        self.since = None
        self.active = set()

    def evaluate(self, values, now, settings):
        if settings != self.settings:
            self.settings = settings
            self.since = None
            self.active.clear()
        cpu, memory, free = (values[k] for k in ("cpu", "memory", "free"))
        triggered = {}
        if cpu is not None and cpu >= settings.cpu:
            if self.since is None:
                self.since = now
            if now - self.since >= settings.seconds:
                triggered["CPU"] = f"CPU at or above {settings.cpu}% for {settings.seconds}s. Check CPU-sorted processes."
        else:
            self.since = None
        if memory is not None and memory >= settings.memory:
            triggered["Memory"] = f"RAM at {memory:.1f}% (threshold {settings.memory}%). Review the largest working sets."
        if free is not None and free <= settings.free:
            triggered["Storage"] = f"System volume has {free:.1f}% free (threshold {settings.free}%). Review large files."
        new = [message for key, message in triggered.items() if key not in self.active]
        self.active = set(triggered)
        return new


def extract(sample):
    disk = sample["disk"]
    return {**{key: sample[key] for key in ("cpu", "upload", "download", "disk_read", "disk_write")},
            "memory": getattr(sample["memory"], "percent", None),
            "gpu": sample.get("gpu"),
            "free": 100 * disk.free / disk.total if disk and disk.total else None}


class Store:
    def __init__(self, path, days=7, limit=100000):
        if days < 1 or limit < 1:
            raise ValueError("Retention limits must be positive")
        self.path = Path(path)
        self.days = days
        self.limit = limit

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS samples (
                    id INTEGER PRIMARY KEY, stamp REAL NOT NULL, cpu REAL, memory REAL,
                    upload REAL, download REAL, disk_read REAL, disk_write REAL, free REAL);
                CREATE INDEX IF NOT EXISTS sample_time ON samples(stamp);
                CREATE TABLE IF NOT EXISTS events (
                    sample_id INTEGER REFERENCES samples(id) ON DELETE CASCADE, message TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS event_sample ON events(sample_id);
            """)
            with db:
                db.execute("BEGIN IMMEDIATE")
                columns = {row[1] for row in db.execute("PRAGMA table_info(samples)")}
                if "gpu" not in columns:
                    db.execute("ALTER TABLE samples ADD COLUMN gpu REAL")

    def open_writer(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def record(self, stamp, values, events, connection=None):
        with (nullcontext(connection) if connection is not None else closing(self.open_writer())) as db, db:
            columns = ("stamp", *METRICS)
            placeholders = ",".join("?" for _ in columns)
            row = db.execute(f"INSERT INTO samples({','.join(columns)}) VALUES({placeholders})",
                             (stamp, *(values.get(key) for key in METRICS))).lastrowid
            db.executemany("INSERT INTO events VALUES (?,?)", [(row, event) for event in events])
            db.execute("DELETE FROM samples WHERE stamp < ?", (stamp - self.days * 86400,))
            db.execute("DELETE FROM samples WHERE id <= ?", (row - self.limit,))

    def summary(self, start, end, metric):
        if metric not in METRICS or end <= start:
            raise ValueError("Invalid history range or metric")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN")
            window = " FROM samples WHERE stamp BETWEEN ? AND ?"
            first, last, *stats = db.execute("SELECT min(stamp),max(stamp),count(*)," + ",".join(
                f"avg({k}),max({k})" for k in METRICS) + window, (start, end)).fetchone()
            width = max((last - first) / 600, 0.001) if first is not None else 1
            points = db.execute(f"SELECT avg(stamp),avg({metric})" + window +
                                " GROUP BY cast((stamp-?)/? AS INTEGER) ORDER BY 1",
                                (start, end, first, width)).fetchall()
            events = db.execute("""SELECT stamp,message FROM events JOIN samples ON samples.id=events.sample_id
                                   WHERE stamp BETWEEN ? AND ? ORDER BY stamp DESC""", (start, end)).fetchall()
        return tuple(stats), points, events


def utc(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def write_report(path, start, end, stats, events):
    path = Path(path)
    rows = []
    for i, label in enumerate(METRICS.values()):
        cells = ["Unavailable" if x is None else f"{x:,.2f}" for x in stats[1+2*i:3+2*i]]
        rows.append(f"<tr><td>{label}</td><td>{cells[0]}</td><td>{cells[1]}</td></tr>")
    items = "".join(f"<li>{utc(t)} — {html.escape(msg)}</li>" for t, msg in events)
    body = f"""<!doctype html><meta charset="utf-8"><title>SystemScope report</title>
<style>body{{font:16px system-ui;max-width:56rem;margin:3rem auto}}td,th{{padding:.4rem;text-align:left}}</style>
<h1>SystemScope performance report</h1><p>{utc(start)} to {utc(end)}</p><p>{stats[0]} samples</p>
<table><tr><th>Metric</th><th>Sample mean</th><th>Maximum</th></tr>{''.join(rows)}</table>
<h2>Alert events ({len(events)})</h2><ul>{items}</ul>"""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temporary = Path(temp.name)
    try:
        temporary.write_text(body, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
