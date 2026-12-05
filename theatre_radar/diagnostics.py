"""One-shot connectivity probe; never interprets a page as ticket inventory."""
import argparse
import json
import socket
import ssl
import time
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener, getproxies

from theatre_radar.source_access import require_live_access

SOURCES = {
    'lenkom': 'https://lenkom.ru/shows/yunona-i-avos',
    'mos-widget': 'https://tickets-external.mos.ru/widget/wv2/ticket-selection?agentId=museum141_notmos&eventId=68564&performanceId=60587506&system_name=lenkom',
    'maly': 'https://www.maly.ru/checkout/select-date?performance_id=511',
    'vakhtangov': 'https://vakhtangov.ru/show/onegin/',
    'bolshoi': 'https://bolshoi.ru/',
    'yandex': 'https://afisha.yandex.ru/moscow/musical/iunona-i-avos-lenkom',
    'ticketland': 'https://external-api.ticketland.ru/?lang=en',
}
BODY_LIMIT = 2_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe(source: str, *, opener=None) -> dict:
    url = SOURCES[source]
    report = {'source': source, 'checked_at': datetime.now(timezone.utc).isoformat(),
              'inventory': 'UNKNOWN'}
    wall, cpu = time.monotonic(), time.process_time()
    if opener is None:
        try:
            require_live_access(source)
        except PermissionError:
            report.update(transport='ACCESS_HOLD', wall_ms=0, cpu_ms=0)
            return report
        # Do not silently use or bypass an environment-configured proxy.
        if any(value for kind, value in getproxies().items() if kind != 'no'):
            report.update(transport='PROXY_CONFIGURED', wall_ms=0, cpu_ms=0)
            return report
        opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        request = Request(url, headers={'User-Agent': 'TheatreRadar/0.1 (connectivity diagnostic)'})
        with opener.open(request, timeout=10) as response:
            body = response.read(BODY_LIMIT + 1)
            report.update(http_status=response.status, bytes_read=len(body),
                          transport='BODY_LIMIT' if len(body) > BODY_LIMIT else 'OK')
    except HTTPError as exc:
        code = exc.code
        status = ('BLOCKED' if code in (401, 403) else 'RATE_LIMITED' if code == 429
                  else 'REDIRECT' if 300 <= code < 400 else 'HTTP_ERROR')
        report.update(http_status=code, transport=status)
        retry = exc.headers.get('Retry-After') if exc.headers else None
        if retry and retry.isascii() and retry.isdecimal() and len(retry) <= 10:
            report['retry_after_seconds'] = int(retry)
        exc.close()
    except (URLError, OSError, HTTPException) as exc:
        reason = exc.reason if isinstance(exc, URLError) else exc
        category = ('DNS_ERROR' if isinstance(reason, socket.gaierror)
                    else 'TLS_ERROR' if isinstance(reason, ssl.SSLError)
                    else 'TIMEOUT' if isinstance(reason, TimeoutError)
                    else 'ERROR')
        report.update(transport=category, error_type=type(reason).__name__)
    report.update(wall_ms=round((time.monotonic() - wall) * 1000, 3),
                  cpu_ms=round((time.process_time() - cpu) * 1000, 3))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--source', choices=SOURCES, required=True)
    args = parser.parse_args()
    if not args.live:
        parser.error('explicit --live required; verify source rules before running')
    print(json.dumps(probe(args.source), indent=2))


if __name__ == '__main__':
    main()
