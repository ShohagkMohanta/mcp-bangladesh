import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
import requests
import urllib3
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

sys.stdout.reconfigure(line_buffering=True)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

SCHEMA = 2
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DHAKA_TZ = timezone(timedelta(hours=6))
DIGIT_MAP = str.maketrans("০১২৩৪৫৬৭৮৯०१२३४५६७८९٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "0123456789" * 4)
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

# government hosts with broken certificate chains
BAD_CERT_HOSTS = (".gov.bd", ".bb.org.bd", ".oraclecloud15.com")
unverified = set()

CONNECTION_ERRORS = r"timed out|refused|reset by peer|unreachable|closed connection|not known"

class ScrapeError(Exception):
    pass

def make_client():
    s = requests.Session()
    s.headers.update(HEADERS)
    retry = Retry(
        total=2, connect=2, read=1, status=2, other=0, backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504], raise_on_status=False
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    return s

CLIENT = make_client()

def warn(text):
    print(f"::warning::{text}" if os.environ.get("GITHUB_ACTIONS") else f"warning: {text}")

def get(url, timeout=(10, 30)):
    host = urlparse(url).hostname
    try:
        r = CLIENT.get(url, timeout=timeout, verify=host not in unverified)
    except requests.exceptions.SSLError:
        if not host.endswith(BAD_CERT_HOSTS):
            raise
        unverified.add(host)
        print(f"{host} has a bad certificate, reading it unverified")
        r = CLIENT.get(url, timeout=timeout, verify=False)
    r.raise_for_status()
    # bangladesh bank sometimes sends a bot check page with status 200
    if b"bobcmn" in r.content[:2000]:
        raise ScrapeError(f"{host} sent a bot check page")
    return r

def short_error(e):
    if isinstance(e, requests.exceptions.HTTPError):
        return f"{urlparse(e.response.url).hostname} returned {e.response.status_code}"
    if isinstance(e, requests.exceptions.RequestException) and e.request:
        reason = re.search(CONNECTION_ERRORS, str(e))
        return f"{urlparse(e.request.url).hostname} {reason[0] if reason else type(e).__name__}"
    return str(e)[:200] or type(e).__name__

def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def find_dates(text):
    s = str(text or "").translate(DIGIT_MAP)
    found = [(d, m, y) for y, m, d in re.findall(r"(?<!\d)(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", s)]
    found += re.findall(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](20\d\d|\d\d)(?!\d)", s)
    found += re.findall(r"(?<!\d)(\d{1,2})[ -]([A-Za-z]{3,9})\.?,?[ -](20\d\d)(?!\d)", s)
    dates = []
    for d, m, y in found:
        try:
            month = int(m) if m.isdigit() else MONTHS.index(m[:3].lower()) + 1
            dates.append(date(2000 + int(y) % 100, month, int(d)).isoformat())
        except ValueError:
            continue
    return dates

def iso_date(text):
    return next(iter(find_dates(text)), None)

def number(text):
    s = str(text or "").translate(DIGIT_MAP).replace(",", "").replace("%", "").strip()
    return float(s) if re.fullmatch(r"-?(\d+\.?\d*|\.\d+)", s) else None

def to_int(text):
    n = number(text)
    return int(n) if n is not None else None

def write_json(filename, data):
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, filename)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(path + ".tmp", path)

class Dataset:
    def __init__(self, filename, **info):
        self.filename = filename
        self.info = info
        self.parts = {}
        self.old = {}
        try:
            with open(os.path.join(DATA_DIR, filename), "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("schema") == SCHEMA:
                self.old = data
        except (OSError, ValueError):
            pass

    def part(self, name, fetch, fallback):
        try:
            value = fetch()
            if not value:
                raise ScrapeError("no data found")
            self.parts[name] = {"updated_at": now_utc(), "stale": False, "error": None}
            return value
        except Exception as e:
            last = self.old.get("parts", {}).get(name, {}).get("updated_at")
            self.parts[name] = {"updated_at": last, "stale": True, "error": short_error(e)}
            warn(f"{self.filename} {name}: {short_error(e)}, " + (f"keeping data from {last}" if last else "no earlier data"))
            return fallback(self.old)

    def save(self, **fields):
        times = [p["updated_at"] for p in self.parts.values()]
        errors = [f"{name}: {p['error']}" for name, p in self.parts.items() if p["stale"]]
        write_json(self.filename, {
            "schema": SCHEMA,
            "updated_at": None if None in times else min(times),
            "checked_at": now_utc(),
            "stale": bool(errors),
            "error": "; ".join(errors) or None,
            **self.info,
            **fields,
            "parts": self.parts
        })
        print(f"saved {self.filename}: {len(times) - len(errors)} of {len(times)} parts updated")
        return 1 if errors else 0
