"""Trusted offline state inspection, executed only as the demo account."""
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import sys
import tempfile

LIVE = Path("/var/lib/theatre-radar-demo")
MAX = 64 * 1024**2
SCHEMA = 13


def inspect(mode):
    if os.geteuid() == 0:
        raise ValueError("unprivileged helper required")
    for path in (LIVE, LIVE / "demo.sqlite"):
        info = path.lstat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("invalid private state")
        if path == LIVE and not stat.S_ISDIR(info.st_mode):
            raise ValueError("invalid state directory")
        if path != LIVE and not stat.S_ISREG(info.st_mode):
            raise ValueError("invalid database")
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            info = (LIVE / ("demo.sqlite" + suffix)).lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("invalid database sidecar")
    with closing(sqlite3.connect("file:" + str(LIVE / "demo.sqlite") + "?mode=ro", uri=True, timeout=5)) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        phase = db.execute("SELECT phase FROM enrollment_runtime WHERE singleton=1").fetchone()
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        size = db.execute("PRAGMA page_size").fetchone()[0]
        if version != SCHEMA or phase != ("ready",) or pages * size > MAX:
            raise ValueError("database held, incompatible or too large")
        if mode == "probe":
            sys.stdout.write("ready\n")
            return
        if mode != "backup":
            raise ValueError("unknown mode")
        if db.execute("SELECT count(*) FROM sale_reminders WHERE phase='sending'").fetchone()[0]:
            raise ValueError("unfinished delivery")
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / "snapshot.sqlite"
            with closing(sqlite3.connect(snapshot)) as out:
                db.backup(out)
                if out.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("invalid snapshot")
            if snapshot.stat().st_size > MAX:
                raise ValueError("snapshot too large")
            with snapshot.open("rb") as stream:
                shutil.copyfileobj(stream, sys.stdout.buffer)


if __name__ == "__main__":
    try:
        inspect(sys.argv[1])
    except Exception:
        sys.exit(2)
