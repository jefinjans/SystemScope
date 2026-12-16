import sqlite3

from app.history import METRICS, Rules, Store, Thresholds, write_report


def test_rules_duration_recovery_and_settings():
    rules = Rules()
    cfg = Thresholds()
    values = dict(cpu=90, memory=10, free=50)
    assert not rules.evaluate(values, 0, cfg)
    assert not rules.evaluate(dict(values, cpu=None), 20, cfg)
    assert not rules.evaluate(values, 30, cfg)
    assert "CPU" in rules.evaluate(values, 60, cfg)[0]
    assert not rules.evaluate(values, 61, cfg)
    assert not rules.evaluate(dict(values, cpu=10), 62, cfg)
    both = dict(values, memory=98, free=1)
    assert len(rules.evaluate(both, 64, cfg)) == 2
    assert not rules.evaluate(both, 65, cfg)
    assert not rules.evaluate(values, 66, Thresholds(cpu=95))
    assert not rules.active


def test_retention_events_nulls_and_reopen(tmp_path):
    path = tmp_path / "store.sqlite"
    store = Store(path, days=1, limit=2)
    store.initialize()
    values = dict.fromkeys(METRICS)
    for t in (1, 2, 3):
        store.record(t, dict(values, cpu=t), [str(t)])
    stats, points, events = Store(path).summary(0, 4, "cpu")
    assert stats[:3] == (2, 2.5, 3)
    assert points == [(2, 2), (3, 3)]
    assert events == [(3, "3"), (2, "2")]
    store.record(100000, values, [])
    assert store.summary(0, 4, "cpu") == ((0,)+(None,)*(2 * len(METRICS)), [], [])
    assert store.summary(99999, 100001, "cpu")[1] == [(100000, None)]
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM events").fetchone() == (0,)


def test_range_report(tmp_path):
    store = Store(tmp_path / "history.sqlite")
    store.initialize()
    for t in (1, 2, 3):
        store.record(t, dict.fromkeys(METRICS, t), ["<condition>"])
    stats, _, events = store.summary(2, 3, "download")
    path = tmp_path / "report.html"
    write_report(path, 2, 3, stats, events)
    body = path.read_text(encoding="utf-8")
    assert "2 samples" in body and "2.50" in body and "3.00" in body
    assert body.count("&lt;condition&gt;") == 2


def test_gpu_history_migrates_old_samples(tmp_path):
    from contextlib import closing

    path = tmp_path / "old.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE samples(id INTEGER PRIMARY KEY, stamp REAL, cpu REAL, "
                   "memory REAL, upload REAL, download REAL, disk_read REAL, disk_write REAL, free REAL)")
        db.execute("INSERT INTO samples(stamp, cpu) VALUES (1, 30)")
    store = Store(path)
    store.initialize()
    store.initialize()
    store.record(2, {"gpu": 42}, [])
    assert store.summary(0, 3, "gpu")[1] == [(1, None), (2, 42)]
    assert store.summary(0, 3, "cpu")[1] == [(1, 30), (2, None)]
