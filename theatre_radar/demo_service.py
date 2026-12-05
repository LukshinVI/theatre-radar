"""Explicit Linux launcher for the private Telegram UI demo, not ticket polling."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
import fcntl
import json
import os
from pathlib import Path
import signal
import stat
import threading

from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot
from theatre_radar.demo_runner import DemoRunner
from theatre_radar.storage import Store
from theatre_radar.telegram import _unique
from theatre_radar.telegram_http import TOKEN, TelegramHTTPS

MAX_CONFIG = 65536
INTERVAL = 1.0


@dataclass(frozen=True)
class Config:
    owner: int
    token: str = field(repr=False)
    targets: tuple[Target, ...]

    @property
    def bot_id(self):
        return int(self.token.split(":", 1)[0])


def _private(st, kind):
    return kind(st.st_mode) and st.st_uid == os.geteuid() and not st.st_mode & 0o077


def _read_config(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not _private(os.fstat(stream.fileno()), stat.S_ISREG):
            raise ValueError("configuration must be a private regular file")
        data = stream.read(MAX_CONFIG+1)
    if len(data) > MAX_CONFIG:
        raise ValueError("configuration too large")
    return data


def load_config(path, *, identity_key="owner"):
    try:
        data = json.loads(_read_config(path).decode("utf-8"), object_pairs_hook=_unique)
        if (identity_key not in ("owner", "admin") or not isinstance(data, dict)
                or set(data) != {identity_key, "token", "targets"}):
            raise ValueError()
        owner, token, raw = data[identity_key], data["token"], data["targets"]
        if (type(owner) is not int or not 1 <= owner < 2**63
                or not isinstance(token, str) or not TOKEN.fullmatch(token)
                or not 1 <= int(token.split(":", 1)[0]) < 2**63
                or not isinstance(raw, list) or not 1 <= len(raw) <= 100):
            raise ValueError()
        targets = tuple(Target(**item) for item in raw)
        if len({t.id for t in targets}) != len(targets):
            raise ValueError()
        for target in targets:
            if target.role is not None and (not isinstance(target.role, str)
                    or not 1 <= len(target.role) <= 128
                    or not all(c.isprintable() for c in target.role)):
                raise ValueError()
            target.selector("validation")
        return Config(owner, token, targets)
    except (OSError, ValueError, TypeError, RecursionError):
        raise ValueError("invalid private demo configuration") from None


@contextmanager
def locked_state(path):
    """Existing private directory, persistent advisory lock, no symlink files."""
    path = Path(path)
    if not _private(path.lstat(), stat.S_ISDIR):
        raise ValueError("state directory must be private and owned by service user")
    fd = os.open(path/"demo.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not _private(os.fstat(fd), stat.S_ISREG):
            raise ValueError("invalid lock file")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("demo already running") from None
        for name in ("demo.sqlite", "demo.sqlite-wal", "demo.sqlite-shm", "demo.sqlite-journal"):
            item = path/name
            try:
                info = item.lstat()
            except FileNotFoundError:
                continue
            if not _private(info, stat.S_ISREG):
                raise ValueError("invalid state file")
        yield path/"demo.sqlite"
    finally:
        os.close(fd)


def run_loop(runner, stop):
    """Pace all batches (including empty or failed ones); held state exits."""
    while not stop.is_set():
        if runner.status()[2] != "ready":
            return 2
        runner.step()
        if runner.status()[2] != "ready":
            return 2
        stop.wait(INTERVAL)
    return 0


@contextmanager
def shutdown_event():
    stop = threading.Event()
    signals = (signal.SIGINT, signal.SIGTERM)
    previous = {sig: signal.getsignal(sig) for sig in signals}
    try:
        for sig in signals:
            signal.signal(sig, lambda *_: stop.set())
        yield stop
    finally:
        for sig in signals:
            signal.signal(sig, previous[sig])


def main(argv=None):
    parser = argparse.ArgumentParser(description="Private Theatre Radar UI demo; ticket polling disabled")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--state-dir", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="validate configuration and local state without network")
    mode.add_argument("--run-telegram-demo", action="store_true", help="explicitly enable Telegram UI only")
    args = parser.parse_args(argv)
    previous = os.umask(0o077)
    try:
        if os.geteuid() == 0:
            raise ValueError("dedicated unprivileged user required")
        config = load_config(args.config)
        with locked_state(args.state_dir) as db_path:
            store = Store(db_path)
            try:
                bot = ButtonBot(store, config.targets, config.owner)
                transport = TelegramHTTPS(config.token, config.owner)
                runner = DemoRunner(bot, config.bot_id, transport, batch_limit=1)
                if args.check:
                    phase = runner.status()[2]
                    print("Local demo state: " + phase + "; ticket polling disabled")
                    return 0 if phase == "ready" else 2
                with shutdown_event() as stop:
                    return run_loop(runner, stop)
            finally:
                store.close()
    except Exception:
        # Never disclose paths, local IDs, token, raw updates or exception text.
        print("Demo configuration, state or runtime unavailable.")
        return 2
    finally:
        os.umask(previous)


if __name__ == "__main__":
    raise SystemExit(main())
