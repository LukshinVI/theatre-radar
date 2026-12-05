import io
import unittest
from email.message import Message
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from theatre_radar.diagnostics import BODY_LIMIT, NoRedirect, main, probe


class Response(io.BytesIO):
    status = 200


class DiagnosticTests(unittest.TestCase):
    def test_success_is_not_inventory(self):
        opener = Mock()
        opener.open.return_value = Response(b'<html>Tickets</html>')
        report = probe('lenkom', opener=opener)
        self.assertEqual(report['transport'], 'OK')
        self.assertEqual(report['inventory'], 'UNKNOWN')
        self.assertEqual(opener.open.call_count, 1)
        self.assertEqual(opener.open.call_args.kwargs['timeout'], 10)

    def test_body_limit(self):
        opener = Mock()
        opener.open.return_value = Response(b'x' * (BODY_LIMIT + 10))
        report = probe('lenkom', opener=opener)
        self.assertEqual(report['transport'], 'BODY_LIMIT')
        self.assertEqual(report['bytes_read'], BODY_LIMIT + 1)

    def test_http_errors(self):
        for code, expected in ((302, 'REDIRECT'), (403, 'BLOCKED'),
                               (429, 'RATE_LIMITED'), (500, 'HTTP_ERROR')):
            headers = Message()
            headers['Retry-After'] = '60'
            opener = Mock()
            opener.open.side_effect = HTTPError('https://example.invalid', code, '', headers, io.BytesIO())
            report = probe('maly', opener=opener)
            self.assertEqual(report['transport'], expected)
            self.assertEqual(report['inventory'], 'UNKNOWN')
            self.assertEqual(report['retry_after_seconds'], 60)
            self.assertEqual(opener.open.call_count, 1)

    def test_network_failure_does_not_leak_details(self):
        opener = Mock()
        opener.open.side_effect = URLError('private detail')
        report = probe('maly', opener=opener)
        self.assertEqual(report['transport'], 'ERROR')
        self.assertEqual(report['inventory'], 'UNKNOWN')
        self.assertNotIn('private detail', str(report))

    def test_classified_network_errors(self):
        import socket
        import ssl
        for reason, expected in ((socket.gaierror(-3, "private"), "DNS_ERROR"),
                                 (ssl.SSLError("private"), "TLS_ERROR"),
                                 (TimeoutError("private"), "TIMEOUT")):
            with self.subTest(expected=expected):
                opener = Mock()
                opener.open.side_effect = URLError(reason)
                result = probe("lenkom", opener=opener)
                self.assertEqual(result["transport"], expected)
                self.assertEqual(result["inventory"], "UNKNOWN")
                self.assertNotIn("private", str(result))

    def test_truncated_response_is_classified(self):
        from http.client import IncompleteRead
        opener = Mock()
        opener.open.side_effect = IncompleteRead(b"private")
        result = probe("lenkom", opener=opener)
        self.assertEqual(result["transport"], "ERROR")
        self.assertEqual(result["inventory"], "UNKNOWN")
        self.assertNotIn("private", str(result))

    def test_cli_requires_explicit_live_flag(self):
        with patch("sys.argv", ["diagnostics", "--source", "lenkom"]), \
             patch("theatre_radar.diagnostics.probe") as mocked, \
             patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit):
            main()
        mocked.assert_not_called()

    def test_cli_explicit_live_invokes_once(self):
        with patch("sys.argv", ["diagnostics", "--source", "lenkom", "--live"]), \
             patch("theatre_radar.diagnostics.probe", return_value={"inventory": "UNKNOWN"}) as mocked, \
             patch("sys.stdout", new_callable=io.StringIO) as output:
            main()
        mocked.assert_called_once_with("lenkom")
        self.assertIn("UNKNOWN", output.getvalue())

    def test_no_redirect_handler(self):
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.invalid"))

    def test_environment_proxy_stops_before_transport(self):
        with patch("theatre_radar.diagnostics.require_live_access"), \
             patch("theatre_radar.diagnostics.getproxies",
                   return_value={"https": "http://secret:password@example.invalid:8080"}), \
             patch("theatre_radar.diagnostics.build_opener") as build:
            report = probe("lenkom")
        build.assert_not_called()
        self.assertEqual(report["transport"], "PROXY_CONFIGURED")
        self.assertEqual(report["inventory"], "UNKNOWN")
        self.assertNotIn("secret", str(report))
        self.assertNotIn("password", str(report))

    def test_no_proxy_uses_explicit_direct_handler(self):
        with patch("theatre_radar.diagnostics.require_live_access"), \
             patch("theatre_radar.diagnostics.getproxies", return_value={"no": "localhost"}), \
             patch("theatre_radar.diagnostics.build_opener") as build:
            build.return_value.open.return_value = Response(b"ok")
            report = probe("lenkom")
        proxy, redirect = build.call_args.args
        self.assertEqual(proxy.proxies, {})
        self.assertIsInstance(redirect, NoRedirect)
        self.assertEqual(report["transport"], "OK")
