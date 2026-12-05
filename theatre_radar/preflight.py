"""Read-only Linux host resource report; no service inspection or network traffic."""
import json
import os
from pathlib import Path
import shutil
import sys


def memory_kib(text: str) -> dict:
    values = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key in ("MemTotal", "MemAvailable"):
            fields = value.split()
            if len(fields) == 2 and fields[0].isdigit() and fields[1] == "kB":
                values[key] = int(fields[0])
    return {"total_kib": values.get("MemTotal"),
            "available_kib": values.get("MemAvailable")}


def report(path: Path = Path(".")) -> dict:
    try:
        memory = memory_kib(Path("/proc/meminfo").read_text())
    except OSError:
        memory = {"total_kib": None, "available_kib": None}
    disk = shutil.disk_usage(path)
    try:
        cpus = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cpus = os.cpu_count()
    try:
        load = list(os.getloadavg())
    except (AttributeError, OSError):
        load = None
    return {"python": ".".join(map(str, sys.version_info[:3])),
            "visible_logical_cpus": cpus,
            "load_average": load,
            "memory": memory,
            "disk_free_bytes": disk.free,
            "notes": "Point-in-time host visibility; not a cgroup quota or capacity certification."}


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
