"""Explicit Linux launcher for the enrolled administrator/recipient demo."""
import argparse
import os
from pathlib import Path

from theatre_radar.demo_service import load_config, locked_state, run_loop, shutdown_event
from theatre_radar.enrollment import Enrollment
from theatre_radar.enrolled_runner import EnrolledRunner, EnrolledTransport
from theatre_radar.storage import Store


def build_runner(store, config):
    policy = Enrollment(store, config.bot_id, config.owner)
    transport = EnrolledTransport(config.token, policy)
    return EnrolledRunner(store, config.targets, config.bot_id, config.owner, transport)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Enrolled private demo; ticket polling disabled")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--state-dir", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="check local configuration without network")
    mode.add_argument("--run-telegram-demo", action="store_true", help="enable enrolled Telegram UI only")
    args = parser.parse_args(argv)
    previous = os.umask(0o077)
    try:
        if os.geteuid() == 0:
            raise ValueError("dedicated unprivileged user required")
        config = load_config(args.config, identity_key="admin")
        with locked_state(args.state_dir) as db_path:
            store = Store(db_path)
            try:
                runner = build_runner(store, config)
                if args.check:
                    phase = runner.status()[2]
                    print("Local enrolled demo state: " + phase + "; ticket polling disabled")
                    return 0 if phase == "ready" else 2
                with shutdown_event() as stop:
                    return run_loop(runner, stop)
            finally:
                store.close()
    except Exception:
        print("Enrolled demo configuration, state or runtime unavailable.")
        return 2
    finally:
        os.umask(previous)


if __name__ == "__main__":
    raise SystemExit(main())
