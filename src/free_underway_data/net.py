import csv
import io
import time
import urllib.parse

import requests

from .errors import ProductError


HTTP_TIMEOUT = (10, 60)        # connect, read: a dead server must not hold the run for minutes

class Net:
    """Counts downloaded bytes, retries 5xx and timeouts, treats 404 as 'no data'.

    A host that could not be reached at all is not tried again in the same run (the run is not held up by a dead server)."""

    def __init__(self, sleep=time.sleep, retries=3):
        self.bytes = 0
        self.sleep = sleep
        self.retries = retries
        self.dead_hosts = set()
        self.redirects = []            # (requested host, final host) once per pair, for a source that has moved

    def get(self, url):
        host = urllib.parse.urlparse(url).netloc
        if host in self.dead_hosts:
            raise ProductError(f'{host} did not answer earlier in this run')
        last = None
        for attempt in range(self.retries):
            try:
                r = requests.get(url, timeout=HTTP_TIMEOUT)
            except requests.RequestException as e:
                last = f'{type(e).__name__}: {str(e)[:120]}'
                if isinstance(e, (requests.ConnectionError, requests.Timeout)) and attempt >= 1:
                    self.dead_hosts.add(host)
                    break
            else:
                self._note_redirect(host, r)
                if r.status_code == 200:
                    self.bytes += len(r.content)
                    return r
                if r.status_code in (400, 404):
                    # ERDDAP answers 404 for a query with no matching rows; 400 for a bad query.
                    raise ProductError(f'HTTP {r.status_code} from {url[:120]}: {r.text.strip()[:200]}')
                last = f'HTTP {r.status_code}'
            if attempt + 1 < self.retries:
                self.sleep(2 * (2 ** attempt))
        raise ProductError(f'{host}: {last}')

    def _note_redirect(self, host, r):
        """A redirect to another host is followed, never refused, but recorded so the run can say the source may have moved."""
        if not getattr(r, 'history', None):
            return
        final = urllib.parse.urlparse(r.url).netloc
        if final and final != host and (host, final) not in self.redirects:
            self.redirects.append((host, final))


def erddap_value(value):
    """A value that came from a remote server, safe to put into a query: & = " and spaces cannot add or change a constraint.
    erddap_url leaves the %XX of such a value alone."""
    return urllib.parse.quote(str(value), safe='')


def erddap_url(base, dataset, kind, query):
    # Tomcat rejects raw [ ] < > and quotes in the query, so they are percent-encoded; commas and parentheses stay.
    # % stays too: a value from remote data is quoted with erddap_value where it is put into the query, and no other part holds a %.
    return f'{base}/{kind}/{dataset}.csv?' + urllib.parse.quote(query, safe='=&,:()-._%')


def parse_erddap_csv(text):
    """(columns, units, rows) from an ERDDAP .csv answer: two header lines (names, units), NaN/empty as None."""
    reader = csv.reader(io.StringIO(text))
    try:
        columns = next(reader)
        units = next(reader)
    except StopIteration:
        raise ProductError('ERDDAP answer has no header')
    rows = []
    for cells in reader:
        if len(cells) != len(columns):
            continue
        rows.append({c: (None if v in ('', 'NaN') else v) for c, v in zip(columns, cells)})
    return columns, dict(zip(columns, units)), rows
