import unittest

from benchmarks.demo_acceptance import run


class DemoAcceptanceTests(unittest.TestCase):
    def test_integrated_private_demo(self):
        result = run(3)
        self.assertEqual(result["accepted_reminders"], 2)
        self.assertEqual(result["restarts"], 3)
        self.assertEqual(result["ledger_rows"], result["updates_submitted"]-1)
        self.assertGreater(result["transport_calls"], result["updates_submitted"])
        self.assertGreater(result["closed_state_bytes"], 0)

    def test_invalid_profiles(self):
        for value in (0, True, 10001):
            with self.assertRaises(ValueError):
                run(value)
