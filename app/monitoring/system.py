"""Read host counters on one sampling thread."""
import os
import time
from pathlib import Path

import psutil


def optional(read):
    try:
        return read()
    except (psutil.Error, OSError, NotImplementedError):
        return None


def rate(before, after, seconds):
    if before is None or after is None or seconds <= 0 or after < before:
        return None
    return (after - before) / seconds


class Collector:
    def __init__(self):
        self.volume = Path(os.environ.get("SystemRoot", "/")).resolve().anchor
        optional(lambda: psutil.cpu_percent(interval=None))
        optional(lambda: psutil.cpu_percent(interval=None, percpu=True))
        self.disk_previous = optional(lambda: psutil.disk_io_counters(nowrap=False))
        self.disk_timestamp = time.monotonic()
        self.previous = optional(psutil.net_io_counters)
        self.timestamp = time.monotonic()

    def sample(self):
        network = optional(psutil.net_io_counters)
        now = time.monotonic()
        elapsed = now - self.timestamp
        previous = self.previous
        self.previous, self.timestamp = network, now
        disk_io = optional(lambda: psutil.disk_io_counters(nowrap=False))
        disk_now = time.monotonic()
        disk_elapsed = disk_now - self.disk_timestamp
        disk_previous = self.disk_previous
        self.disk_previous, self.disk_timestamp = disk_io, disk_now
        partitions = optional(psutil.disk_partitions)
        system_usage = optional(lambda: psutil.disk_usage(self.volume))
        volumes = None
        if partitions is not None:
            volumes = []
            for part in partitions:
                usage = system_usage if part.mountpoint == self.volume else optional(
                    lambda: psutil.disk_usage(part.mountpoint))
                volumes.append((part, usage))
        return {
            "cores": optional(lambda: psutil.cpu_percent(interval=None, percpu=True)),
            "partitions": volumes,
            "disk_read": rate(getattr(disk_previous, "read_bytes", None),
                              getattr(disk_io, "read_bytes", None), disk_elapsed),
            "disk_write": rate(getattr(disk_previous, "write_bytes", None),
                               getattr(disk_io, "write_bytes", None), disk_elapsed),
            "cpu": optional(lambda: psutil.cpu_percent(interval=None)),
            "memory": optional(psutil.virtual_memory),
            "volume": self.volume,
            "disk": system_usage,
            "network": network,
            "upload": rate(getattr(previous, "bytes_sent", None),
                           getattr(network, "bytes_sent", None), elapsed),
            "download": rate(getattr(previous, "bytes_recv", None),
                             getattr(network, "bytes_recv", None), elapsed),
        }
