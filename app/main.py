"""Run with python -m app.main."""
import argparse
import math
import platform
import time

from app.monitoring.system import Collector
from app.monitoring.processes import ProcessCollector, select_rows


def display(value, unit, scale=1):
    return "unavailable" if value is None else f"{value / scale:,.1f} {unit}"


def render(sample):
    memory, disk, net = (sample[key] for key in ("memory", "disk", "network"))
    def field(record, name, unit="GiB", scale=2**30):
        return display(getattr(record, name, None), unit, scale)
    cores = [f"CPU{i} {value:.1f}%" for i, value in enumerate(sample["cores"] or [])]
    core_rows = ["  ".join(cores[i:i + 4]) for i in range(0, len(cores), 4)]
    volumes = sample["partitions"]
    volume_rows = []
    for part, usage in volumes or []:
        volume_rows.append(f"  {part.mountpoint}  {part.fstype or 'unknown filesystem'}  "
                           f"{field(usage, 'free')} free / {field(usage, 'total')} total")
    if disk and not any(part.mountpoint == sample["volume"] for part, _ in volumes or []):
        volume_rows.append(f"  {sample['volume']}  system volume  "
                           f"{field(disk, 'free')} free / {field(disk, 'total')} total")
        if volumes is None:
            volume_rows.append("  Partition list unavailable")
    return "\n".join([
        f"[{time.strftime('%H:%M:%S')}] CPU  {display(sample['cpu'], '%')}",
        "Logical processors",
        *(core_rows or ["unavailable"]),
        f"RAM       {field(memory, 'available')} available / {field(memory, 'total')} total",
        "Mounted volumes",
        *(volume_rows or ["unavailable" if volumes is None else "none reported"]),
        f"Disk I/O  read {display(sample['disk_read'], 'KiB/s', 1024)}   write {display(sample['disk_write'], 'KiB/s', 1024)}",
        f"Network   up {display(sample['upload'], 'KiB/s', 1024)}   down {display(sample['download'], 'KiB/s', 1024)}",
        f"Counters  {field(net, 'bytes_sent', 'MiB', 2**20)} sent / {field(net, 'bytes_recv', 'MiB', 2**20)} received",
    ])


def render_processes(rows, search, sort, limit):
    matches = select_rows(rows, search, sort)
    visible = matches[:limit]
    lines = [f"[{time.strftime('%H:%M:%S')}] Processes  {len(visible)} shown / {len(matches)} matched",
             f"{'PID':>7}  {'CPU %':>8}  {'RAM MiB':>10}  NAME"]
    for row in visible:
        cpu = "n/a" if row.cpu is None else f"{row.cpu:.1f}"
        memory = "n/a" if row.memory is None else f"{row.memory / 2**20:.1f}"
        name = row.name or "unavailable"
        lines.append(f"{row.pid:7}  {cpu:>8}  {memory:>10}  {name}")
    if not matches:
        lines.append("No matching processes")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="SystemScope terminal monitor")
    parser.add_argument("view", choices=("system", "processes"), nargs="?", default="system")
    parser.add_argument("--search", default="", help="process name substring or exact PID")
    parser.add_argument("--sort", choices=("pid", "name", "cpu", "memory"), default="cpu")
    parser.add_argument("--limit", type=int, help="maximum process rows per sample (default: all)")
    parser.add_argument("--interval", type=float, default=2, help="seconds between samples (0.5 to 3600)")
    parser.add_argument("--count", type=int, help="stop after this many samples")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if not math.isfinite(args.interval) or not 0.5 <= args.interval <= 3600:
        parser.error("--interval must be between 0.5 and 3600 seconds")
    if args.count is not None and args.count < 1:
        parser.error("--count must be positive")
    print(f"SystemScope | {platform.system()} {platform.version()} | Ctrl+C to stop", flush=True)
    try:
        if args.view == "processes":
            collector = ProcessCollector()
            collector.sample()
        else:
            collector = Collector()
        count = 0
        while args.count is None or count < args.count:
            time.sleep(args.interval)
            sample = collector.sample()
            if args.view == "processes":
                print(render_processes(sample, args.search, args.sort, args.limit), flush=True)
            else:
                print(render(sample), flush=True)
            count += 1
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
