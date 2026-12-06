import base64
import fcntl
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

from deploy import host_update as host
from deploy.release_gate import Denied, Request


class HostUpdateTests(unittest.TestCase):
    sha = "a" * 40

    def archive(self, entries):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w:gz") as tar:
            for name, kind, value in entries:
                member = tarfile.TarInfo(name)
                member.type = kind
                if kind == tarfile.REGTYPE:
                    member.size = len(value)
                    tar.addfile(member, io.BytesIO(value))
                else:
                    member.linkname = value
                    tar.addfile(member)
        return raw.getvalue()

    def test_extract_only_regular_files(self):
        prefix = "theatre-radar-" + self.sha
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = self.archive([(prefix + "/theatre_radar/role_service.py", tarfile.REGTYPE, b"# demo")])
            host.unpack(data, root, self.sha)
            self.assertEqual((root / "theatre_radar/role_service.py").read_bytes(), b"# demo")
            self.assertEqual((root / "theatre_radar/role_service.py").stat().st_mode & 0o777, 0o644)

    def test_archive_rejects_traversal_links_and_wrong_root(self):
        prefix = "theatre-radar-" + self.sha
        for name, kind, data in (
            (prefix + "/../escape", tarfile.REGTYPE, b"x"),
            (prefix + "/x", tarfile.SYMTYPE, "/etc/passwd"),
            (prefix + "/x", tarfile.LNKTYPE, "/etc/passwd"),
            ("other/x", tarfile.REGTYPE, b"x"),
            (prefix + "/.git/config", tarfile.REGTYPE, b"x"),
            (prefix + "/x", tarfile.FIFOTYPE, ""),
        ):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(host.Failure):
                    host.unpack(self.archive([(name, kind, data)]), Path(tmp), self.sha)

    def test_branch_policy(self):
        rules = [{"type": key} for key in ("deletion", "non_fast_forward", "pull_request")]
        host.protected_policy(rules, False)
        with self.assertRaises(Denied):
            host.protected_policy(rules, True)
        with self.assertRaises(Denied):
            host.protected_policy(rules[:-1], False)
        checks = [{"context": key, "integration_id": 15368} for key in
                  ("quality", "unit-tests (3.10)", "unit-tests (3.12)", "unit-tests (3.14)", "capacity")]
        rules.append({"type": "required_status_checks",
                      "parameters": {"required_status_checks": checks,
                                     "strict_required_status_checks_policy": True}})
        host.protected_policy(rules, True)
        checks[-1]["integration_id"] = 0
        with self.assertRaises(Denied):
            host.protected_policy(rules, True)

    def simulate(self, fail=False, held=False):
        req = Request(2, self.sha)
        old, new = Path("/old"), Path("/new")
        old_sha = "b" * 40
        events = []
        def start():
            events.append("start")
            if fail and events.count("start") == 1:
                raise host.Failure("candidate failed")
        def ready():
            return not (held and events.count("start") > 0)
        with patch.multiple(host,
                            atomic_json=lambda path, value: events.append(("write", path, value)),
                            ctl=lambda *args: events.append(args),
                            stopped=lambda: True, ready=ready,
                            backup=lambda seq: events.append(("backup", seq)),
                            switch=lambda path: events.append(("switch", path)),
                            start_checked=start,
                            clear_pending=lambda: events.append("clear")):
            if held:
                with self.assertRaises(host.Failure):
                    host.activate(req, old, old_sha, new)
            else:
                self.assertEqual(host.activate(req, old, old_sha, new), not fail)
        return events, old, new

    def test_activation_backup_before_switch(self):
        events, _, new = self.simulate()
        self.assertEqual(events[0][1], host.PENDING)
        self.assertLess(events.index(("backup", 2)), events.index(("switch", new)))
        self.assertEqual(events[-2][2]["status"], "success")
        self.assertEqual(events[-1], "clear")

    def test_rollback_keeps_database_and_restores_code(self):
        events, old, _ = self.simulate(fail=True)
        self.assertIn(("switch", old), events)
        self.assertEqual(events.count(("backup", 2)), 1)
        self.assertEqual(events[-2][2]["status"], "rolled-back")
        self.assertEqual(events[-1], "clear")

    def test_held_rollback_leaves_boot_guard(self):
        events, old, _ = self.simulate(fail=True, held=True)
        self.assertIn(("switch", old), events)
        self.assertNotIn("clear", events)
        self.assertEqual(events.count("start"), 1)

    def test_consumed_manifest_does_not_fetch_runs(self):
        manifest = json.dumps({"schema": 1, "scope": "demo", "sequence": 1,
                               "sha": self.sha}).encode()
        response = {"type": "file", "encoding": "base64", "size": len(manifest),
                    "content": base64.b64encode(manifest).decode()}
        with patch.object(host, "api", side_effect=[{"commit": {"sha": "b" * 40}}, response]) as api:
            self.assertIsNone(host.request(1))
            self.assertEqual(api.call_count, 2)

    def test_candidate_has_no_network_or_live_state(self):
        with patch.object(host, "command") as command:
            host.isolated(["/usr/bin/python3", "-m", "unittest"], working=Path("/candidate"))
        args = command.call_args.args[0]
        self.assertIn("--property=DynamicUser=yes", args)
        self.assertIn("--property=PrivateNetwork=yes", args)
        self.assertIn("--property=ProtectSystem=strict", args)
        self.assertIn("--property=InaccessiblePaths=/etc/theatre-radar-demo "
                      + str(host.LIVE) + " " + str(host.ROOT), args)
        self.assertNotIn("--property=User=root", args)

    def test_concurrent_controller_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (root / "controller.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with patch.multiple(host, ROOT=root, private_dir=Mock(), cycle=Mock()), \
                        patch.object(host.os, "geteuid", return_value=0), \
                        patch.object(host.os, "umask"), patch("builtins.print"):
                    self.assertEqual(host.main(), 2)
                    host.cycle.assert_not_called()

    def test_status_record_contains_only_fixed_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "report.json"
            with patch.object(host, "REPORT", record), patch.object(host, "flush_report") as send:
                host.report(self.sha, "success", "Demo update active; local health passed")
                send.assert_called_once_with()
            self.assertEqual(json.loads(record.read_text()), {
                "sha": self.sha, "state": "success",
                "description": "Demo update active; local health passed"})
