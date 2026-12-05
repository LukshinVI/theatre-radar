import unittest
from unittest.mock import patch

from theatre_radar.preflight import memory_kib, report


class PreflightTests(unittest.TestCase):
    def test_memory_fields(self):
        self.assertEqual(memory_kib("MemTotal: 1000 kB\nMemAvailable: 600 kB\nSwapTotal: 5 kB"),
                         {"total_kib": 1000, "available_kib": 600})

    def test_unknown_memory_not_zero(self):
        self.assertEqual(memory_kib("MemTotal: invalid\nMemAvailable: 5 MB"),
                         {"total_kib": None, "available_kib": None})

    def test_report_contains_no_host_identity(self):
        result = report()
        self.assertEqual(set(result), {"python", "visible_logical_cpus", "load_average",
                                        "memory", "disk_free_bytes", "notes"})
        self.assertGreaterEqual(result["disk_free_bytes"], 0)

    def test_unavailable_os_metrics_are_explicit(self):
        with patch("theatre_radar.preflight.Path.read_text", side_effect=OSError), \
             patch("theatre_radar.preflight.os.sched_getaffinity", side_effect=OSError), \
             patch("theatre_radar.preflight.os.cpu_count", return_value=None), \
             patch("theatre_radar.preflight.os.getloadavg", side_effect=OSError):
            result = report()
        self.assertIsNone(result["visible_logical_cpus"])
        self.assertIsNone(result["load_average"])
        self.assertEqual(result["memory"], {"total_kib": None, "available_kib": None})
