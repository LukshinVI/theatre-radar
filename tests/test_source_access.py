import unittest
from unittest.mock import patch

from theatre_radar import diagnostics
from theatre_radar.source_access import Access, require_live_access, state, states


class AccessTests(unittest.TestCase):
    def test_all_known_and_unknown_sources_denied(self):
        for source in (*diagnostics.SOURCES, "maly-ubs", "afisha", "unknown", ""):
            with self.subTest(source=source):
                with self.assertRaises(PermissionError):
                    require_live_access(source)
        self.assertEqual(state("maly-ubs"), Access.AWAITING_PERMISSION)
        self.assertEqual(state("unknown"), Access.DISABLED)
        self.assertEqual(dict(states())["maly"], Access.AWAITING_PERMISSION)

    def test_real_probe_never_reaches_network_setup(self):
        with patch("theatre_radar.diagnostics.getproxies") as proxy, \
             patch("theatre_radar.diagnostics.build_opener") as opener:
            for source in diagnostics.SOURCES:
                report = diagnostics.probe(source)
                self.assertEqual(report["transport"], "ACCESS_HOLD")
                self.assertEqual(report["inventory"], "UNKNOWN")
            proxy.assert_not_called()
            opener.assert_not_called()
