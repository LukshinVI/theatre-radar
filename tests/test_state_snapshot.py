from contextlib import closing
import io
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from deploy import state_snapshot as helper


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "demo.sqlite"
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("PRAGMA user_version=13;"
                             "CREATE TABLE enrollment_runtime(singleton INTEGER, phase TEXT);"
                             "INSERT INTO enrollment_runtime VALUES(1,'ready');"
                             "CREATE TABLE sale_reminders(phase TEXT);"
                             "INSERT INTO sale_reminders VALUES('sent');")
            db.commit()
        self.db.chmod(0o600)
        self.addCleanup(patch.stopall)
        patch.object(helper, "LIVE", self.root).start()
        if os.geteuid() == 0:
            self.skipTest("snapshot requires an unprivileged user")

    def change(self, sql):
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript(sql)
            db.commit()

    def test_backup_is_consistent_without_rewinding_live_state(self):
        output = io.BytesIO()
        text = io.TextIOWrapper(output, encoding="utf-8")
        with patch.object(helper.sys, "stdout", text):
            helper.inspect("backup")
        text.flush()
        snapshot = self.root / "copy.sqlite"
        snapshot.write_bytes(output.getvalue())
        with closing(sqlite3.connect(snapshot)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (13,))
            self.assertEqual(db.execute("SELECT phase FROM sale_reminders").fetchone(), ("sent",))
        self.change("UPDATE sale_reminders SET phase='uncertain'")
        with closing(sqlite3.connect(snapshot)) as db:
            self.assertEqual(db.execute("SELECT phase FROM sale_reminders").fetchone(), ("sent",))

    def test_held_or_incompatible_state_rejected(self):
        self.change("UPDATE enrollment_runtime SET phase='held'")
        with self.assertRaises(ValueError):
            helper.inspect("probe")
        self.change("UPDATE enrollment_runtime SET phase='ready'; PRAGMA user_version=14")
        with self.assertRaises(ValueError):
            helper.inspect("probe")

    def test_sending_row_prevents_backup(self):
        self.change("UPDATE sale_reminders SET phase='sending'")
        with self.assertRaises(ValueError):
            helper.inspect("backup")
