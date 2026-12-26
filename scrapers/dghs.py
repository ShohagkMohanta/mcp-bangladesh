import io
import re
import sys
from datetime import date, datetime
from difflib import SequenceMatcher
from urllib.parse import unquote, urljoin, urlparse
import pdfplumber
from bs4 import BeautifulSoup
from common import DHAKA_TZ, Dataset, ScrapeError, find_dates, get, iso_date, short_error, to_int, warn

ROOT_URL = "https://dghs.gov.bd"

DENGUE_INDEX_URLS = [
    "https://dghs.gov.bd/pages/miscellaneous-infos?filters=%7B%22miscellaneous_info_type%22%3A%226a9cf0471fa8cd87d1f50227%22%7D",
    "https://dghs.gov.bd/views/latest-news?page=1&page_size=10",
]

MEASLES_INDEX_URLS = [
    "https://dghs.gov.bd/pages/press-releases",
    "https://dghs.gov.bd/views/latest-news?page=1&page_size=10",
]

IGNORE_URLS = [
    "new_acr", "csc.dghs", "286d104ce01942429e716d6f9c425cdf",
    "/2024/12/", "old.dghs.gov.bd", "2016_11_2015", "guide%20book"
]

DIVISIONS = {
    "Dhaka": "ঢাকা", "Mymensingh": "ময়মনসিংহ", "Chattogram": "চট্টগ্রাম", "Khulna": "খুলনা",
    "Rajshahi": "রাজশাহী", "Rangpur": "রংপুর", "Barishal": "বরিশাল", "Sylhet": "সিলেট"
}

DENGUE_COLUMNS = [
    "new_cases_24h", "new_deaths_24h", "total_admitted", "total_deaths", "total_discharged", "currently_admitted"
]

MEASLES_COLUMNS = [
    "new_suspected_24h", "new_suspected_deaths_24h", "new_confirmed_24h", "new_confirmed_deaths_24h",
    "admitted_24h", "discharged_24h", "total_suspected", "total_suspected_deaths",
    "total_confirmed", "total_confirmed_deaths", "total_admitted", "total_discharged"
]

DISTRICT_SERIALS = {
    1: ("Dhaka", "Dhaka"), 2: ("Faridpur", "Dhaka"), 3: ("Faridpur", "Dhaka"),
    4: ("Gazipur", "Dhaka"), 5: ("Gazipur", "Dhaka"), 6: ("Gopalganj", "Dhaka"),
    7: ("Kishoreganj", "Dhaka"), 8: ("Kishoreganj", "Dhaka"), 9: ("Madaripur", "Dhaka"),
    10: ("Manikganj", "Dhaka"), 11: ("Manikganj", "Dhaka"), 12: ("Munshiganj", "Dhaka"),
    13: ("Narayanganj", "Dhaka"), 14: ("Narsingdi", "Dhaka"), 15: ("Rajbari", "Dhaka"),
    16: ("Shariatpur", "Dhaka"), 17: ("Tangail", "Dhaka"), 18: ("Tangail", "Dhaka"),
    19: ("Mymensingh", "Mymensingh"), 20: ("Jamalpur", "Mymensingh"),
    21: ("Sherpur", "Mymensingh"), 22: ("Netrokona", "Mymensingh"),
    24: ("Chattogram", "Chattogram"), 35: ("Chattogram", "Chattogram"),
    25: ("Cox's Bazar", "Chattogram"), 26: ("Rangamati", "Chattogram"),
    27: ("Khagrachhari", "Chattogram"), 28: ("Bandarban", "Chattogram"),
    29: ("Feni", "Chattogram"), 33: ("Noakhali", "Chattogram"),
    30: ("Cumilla", "Chattogram"), 36: ("Cumilla", "Chattogram"),
    31: ("Chandpur", "Chattogram"), 32: ("Lakshmipur", "Chattogram"),
    34: ("Brahmanbaria", "Chattogram"), 37: ("Khulna", "Khulna"),
    38: ("Bagerhat", "Khulna"), 39: ("Satkhira", "Khulna"), 40: ("Jashore", "Khulna"),
    41: ("Jhenaidah", "Khulna"), 42: ("Magura", "Khulna"), 43: ("Narail", "Khulna"),
    44: ("Kushtia", "Khulna"), 45: ("Chuadanga", "Khulna"), 46: ("Meherpur", "Khulna"),
    48: ("Rajshahi", "Rajshahi"), 49: ("Chapainawabganj", "Rajshahi"),
    50: ("Naogaon", "Rajshahi"), 51: ("Natore", "Rajshahi"), 52: ("Joypurhat", "Rajshahi"),
    53: ("Bogura", "Rajshahi"), 54: ("Sirajganj", "Rajshahi"), 55: ("Pabna", "Rajshahi"),
    59: ("Rangpur", "Rangpur"), 60: ("Lalmonirhat", "Rangpur"), 61: ("Kurigram", "Rangpur"),
    62: ("Nilphamari", "Rangpur"), 63: ("Dinajpur", "Rangpur"), 64: ("Gaibandha", "Rangpur"),
    65: ("Thakurgaon", "Rangpur"), 66: ("Panchagarh", "Rangpur"),
    69: ("Barishal", "Barishal"), 70: ("Patuakhali", "Barishal"), 71: ("Patuakhali", "Barishal"),
    72: ("Bhola", "Barishal"), 73: ("Pirojpur", "Barishal"), 74: ("Barguna", "Barishal"),
    75: ("Jhalokati", "Barishal"), 77: ("Sylhet", "Sylhet"), 78: ("Sunamganj", "Sylhet"),
    79: ("Habiganj", "Sylhet"), 80: ("Moulvibazar", "Sylhet")
}

def clean_bn(text):
    if not text:
        return ""
    s = str(text)
    s = s.replace("\u09ac\u09bc", "র").replace("\u09af\u09bc", "য়")
    s = s.replace("\u09a1\u09bc", "ড়").replace("\u09a2\u09bc", "ঢ়")
    s = s.replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", s).strip()

def bn_consonants(text):
    if not text:
        return ""
    s = clean_bn(text)
    s = s.replace("ড়", "ড").replace("ঢ়", "ঢ").replace("য়", "য")
    s = s.replace("ণ", "ন").replace("ষ", "স").replace("শ", "স")
    s = s.replace("ৎ", "ত").replace("ং", "ঙ").replace("ঈ", "ই").replace("ঊ", "উ")
    stripped = re.sub(r"[^অ-ঔক-হ]", "", s)
    return re.sub(r"(.)\1+", r"\1", stripped)

def bulletin_date(text):
    today = datetime.now(DHAKA_TZ).date().isoformat()
    dates = [d for d in find_dates(text) if d <= today]
    if not dates:
        return None
    title, published = dates[0], dates[-1]
    # in january the title can still have the old year
    if title[:4] != published[:4] and title[5:7] == published[5:7]:
        return published[:4] + title[4:]
    return title

def valid_link(href):
    if not href or "javascript" in href.lower() or href.strip() == "#":
        return False
    if any(b in href.lower() for b in IGNORE_URLS):
        return False
    path = urlparse(href).path.rstrip("/")
    if any(p in path for p in ["/pages/press-releases/", "/pages/news/", "/pages/miscellaneous-infos/"]):
        return True
    return path.lower().endswith(".pdf")

def download_pdf_bytes(url):
    if not url or any(b in url.lower() for b in IGNORE_URLS):
        return None
    try:
        raw = get(url).content
        if raw.startswith(b"%PDF"):
            return raw
    except Exception as e:
        print(f"pdf fetch skipped on {url} -> {short_error(e)}")
    return None

def extract_pdf_links(html, base):
    links = []
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["iframe", "embed", "object", "a"]):
        ref = tag.get("src") or tag.get("href") or tag.get("data")
        if ref and ".pdf" in ref.lower():
            full = urljoin(base, ref.strip())
            if full not in links:
                links.append(full)
    for m in re.findall(r'https?://[^\s"\'<>\\]+\.pdf', html, flags=re.IGNORECASE):
        if m not in links:
            links.append(m)
    return links

def resolve_detail_pdf(url, skip_pdfs, default_date):
    try:
        if url.lower().endswith(".pdf"):
            raw = download_pdf_bytes(url)
            return (url, default_date, raw) if raw else (None, "", None)
        html = get(url).text
        found = [
            u for u in extract_pdf_links(html, ROOT_URL)
            if u.lower() not in skip_pdfs and not any(b in u.lower() for b in IGNORE_URLS)
        ]
        year = datetime.now(DHAKA_TZ).year
        recent = [u for u in found if f"/{year}/" in u or f"/{year - 1}/" in u]
        for candidate in recent + [u for u in found if u not in recent]:
            raw = download_pdf_bytes(candidate)
            if raw:
                return (candidate, default_date or iso_date(html), raw)
    except Exception as e:
        print(f"detail lookup error -> {short_error(e)}")
    return (None, "", None)

def iter_bulletins(index_urls, terms, exclude=None, limit=5):
    exclude = [e.lower() for e in (exclude or [])]
    yielded = 0
    seen_pdfs = set()
    errors = []

    for idx_url in index_urls:
        try:
            soup = BeautifulSoup(get(idx_url).text, "html.parser")
            nav_pdfs = set()
            for nav in soup.find_all(["header", "nav", "footer"]):
                for a in nav.find_all("a", href=True):
                    if ".pdf" in a["href"].lower():
                        nav_pdfs.add(urljoin(ROOT_URL, a["href"].strip()).lower())

            seen = set()
            # dghs sometimes moves an old release to the top of the list
            rows = sorted(soup.find_all("tr"), key=lambda tr: bulletin_date(tr.get_text(" ")) or "", reverse=True)
            for tr in rows:
                txt = tr.get_text(" ", strip=True)
                txt_low = txt.lower()
                if exclude and any(e in txt_low for e in exclude):
                    continue
                if not any(t in txt_low for t in terms):
                    continue
                r_date = bulletin_date(txt)
                pdfs, details = [], []
                for a in tr.find_all("a", href=True):
                    href = a["href"].strip()
                    if ".pdf" in href.lower() and not any(b in href.lower() for b in IGNORE_URLS):
                        full = urljoin(ROOT_URL, href)
                        if full not in pdfs:
                            pdfs.append(full)
                    elif valid_link(href):
                        full = urljoin(ROOT_URL, href)
                        if full not in details:
                            details.append(full)

                row_done = False
                for p in pdfs:
                    if p.lower() in seen_pdfs:
                        row_done = True
                        break
                    raw = download_pdf_bytes(p)
                    if raw:
                        seen_pdfs.add(p.lower())
                        yielded += 1
                        yield (p, r_date, raw)
                        row_done = True
                        if yielded >= limit:
                            return
                        break

                if row_done:
                    continue

                for d in details:
                    seen.add(d)
                    p_url, p_date, raw = resolve_detail_pdf(d, nav_pdfs, r_date)
                    if p_url and raw:
                        if p_url.lower() not in seen_pdfs:
                            seen_pdfs.add(p_url.lower())
                            yielded += 1
                            yield (p_url, p_date, raw)
                            if yielded >= limit:
                                return
                        break

            for a in soup.find_all("a", href=True):
                txt = a.get_text(" ", strip=True)
                href = a["href"].strip()
                decoded = unquote(href)
                combined = f"{txt} {decoded}".lower()
                if exclude and any(e in combined for e in exclude):
                    continue
                if not any(t in combined for t in terms):
                    continue
                if not valid_link(href):
                    continue
                full = urljoin(ROOT_URL, href)
                if full in seen:
                    continue
                seen.add(full)
                r_date = bulletin_date(txt) or bulletin_date(decoded)
                p_url, p_date, raw = resolve_detail_pdf(full, nav_pdfs, r_date)
                if p_url and raw and p_url.lower() not in seen_pdfs:
                    seen_pdfs.add(p_url.lower())
                    yielded += 1
                    yield (p_url, p_date, raw)
                    if yielded >= limit:
                        return
        except Exception as e:
            warn(f"dghs index error -> {short_error(e)}")
            errors.append(e)

    if len(errors) == len(index_urls):
        raise errors[-1]

def match_divisions(rows):
    names = {**DIVISIONS, "Total": "মোট"}
    scores = []
    for i, (label, _) in enumerate(rows):
        key = re.sub(r".?ভগ$", "", bn_consonants(label))
        for name, bangla in names.items():
            scores.append((SequenceMatcher(None, key, bn_consonants(bangla)).ratio(), i, name))
    found, used = {}, set()
    for score, i, name in sorted(scores, reverse=True):
        if score >= 0.5 and name not in found and i not in used:
            found[name] = rows[i][1]
            used.add(i)
    names_left = [n for n in names if n not in found]
    rows_left = [i for i in range(len(rows)) if i not in used]
    if len(names_left) == len(rows_left) == 1:
        found[names_left[0]] = rows[rows_left[0]][1]
    return found

def read_divisions(pages, columns):
    best = {}
    for page in pages:
        for table in page.extract_tables():
            rows = []
            for row in table:
                cells = [c for c in row if c]
                label, nums = cells[:-len(columns)], [to_int(c) for c in cells[-len(columns):]]
                # serial and name, a longer row is from another table
                if len(label) in (1, 2) and None not in nums:
                    rows.append((" ".join(label), nums))
            found = match_divisions(rows)
            if len(found) > len(best):
                best = found
    missing = [d for d in [*DIVISIONS, "Total"] if d not in best]
    if missing:
        raise ScrapeError(f"division table not found, missing {', '.join(missing)}")
    for i, total in enumerate(best["Total"]):
        added = sum(best[d][i] for d in DIVISIONS)
        if abs(added - total) > max(2, total * 0.01):
            raise ScrapeError(f"{columns[i]}: divisions add up to {added}, bulletin says {total}")
    return {d: dict(zip(columns, best[d])) for d in DIVISIONS}

def read_districts(pages):
    totals, city, country, current = {}, None, None, None
    for page in pages:
        for table in page.extract_tables():
            for row in table:
                nums = [to_int(c) for c in row[-7:]]
                if len(row) != 11 or None in nums:
                    continue
                if row[2] is None:
                    city, country = city or nums, nums
                    continue
                # medical college rows have no serial, they belong to the district above
                serial = to_int(row[1])
                if serial and serial not in DISTRICT_SERIALS:
                    raise ScrapeError(f"unknown district serial {serial}")
                current = DISTRICT_SERIALS.get(serial, current)
                totals[current] = [a + b for a, b in zip(totals.get(current, [0] * 7), nums)]

    if len(totals) != 64 or not city:
        raise ScrapeError(f"found {len(totals)} of 64 districts")
    for i, key in ((3, "total_admitted"), (4, "total_deaths")):
        compare(key, sum(n[i] for n in [city, *totals.values()]), country[i])

    def stats(nums):
        return {
            "new_cases_24h": nums[2],
            "currently_admitted": nums[6],
            "total_admitted": nums[3],
            "total_deaths": nums[4],
            "total_discharged": nums[5]
        }

    return {
        "dhaka_city": stats(city),
        "districts": [{"district": d, "division": v, **stats(nums)} for (d, v), nums in totals.items()]
    }

def compare(label, added, official):
    if abs(added - official) > max(2, official * 0.005):
        raise ScrapeError(f"{label}: districts add up to {added}, bulletin says {official}")

def add_up(data):
    divisions = {}
    for name in DIVISIONS:
        rows = [d for d in data["districts"] if d["division"] == name]
        if name == "Dhaka":
            rows.append(data["dhaka_city"])
        divisions[name] = {key: sum(r[key] for r in rows) for key in data["dhaka_city"]}
    return divisions

def check_districts(data, divisions):
    added = add_up(data)
    for div in divisions:
        name = div["division"]
        for key in ("total_admitted", "total_deaths"):
            compare(f"{name} {key}", added[name][key], div[key])

def as_list(divisions):
    return [{"division": name, **stats} for name, stats in divisions.items()]

def scrape_dengue():
    for pdf_url, row_date, pdf_bytes in iter_bulletins(DENGUE_INDEX_URLS, ["ডেঙ্গু", "ডেংগু", "dengue"]):
        print(f"checking dengue pdf -> {pdf_url}")
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            measles = is_measles_pdf(pdf)
        if not measles:
            return parse_dengue(pdf_bytes, pdf_url, row_date)
        # dghs put the measles file under the dengue title on 24-12-2026
        print("skipped -> measles bulletin")
    raise ScrapeError("no dengue bulletin found")

def parse_dengue(pdf_bytes, pdf_url="", row_date=""):
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        today = datetime.now(DHAKA_TZ).date().isoformat()
        dates = [row_date, *find_dates(pdf.pages[0].extract_text())]
        try:
            districts = read_districts(pdf.pages)
        except Exception as e:
            districts = e
        try:
            divisions = read_divisions(pdf.pages, DENGUE_COLUMNS)
        except ScrapeError:
            # bulletins before 26-10-2026 have no division table
            if isinstance(districts, Exception):
                raise
            divisions = add_up(districts)

    for name, d in divisions.items():
        patients = d["total_deaths"] + d["total_discharged"] + d["currently_admitted"]
        if abs(patients - d["total_admitted"]) > max(10, d["total_admitted"] * 0.01):
            raise ScrapeError(f"{name}: {patients} patients, bulletin says {d['total_admitted']}")

    return {
        "report_date": max((d for d in dates if d and d <= today), default=None),
        "pdf_url": pdf_url,
        "divisions": as_list(divisions)
    }, districts

def is_measles_pdf(pdf):
    if not pdf.pages:
        return False
    sample = "\n".join((p.extract_text() or "") for p in pdf.pages[:2])
    norm = clean_bn(sample)
    low = norm.lower()
    cons = bn_consonants(norm)
    if "ডঙগ" in cons or "dengue" in low:
        return False
    if re.search(r"(?:^|[^অ-ঔক-হ\u09be-\u09cd])হাম(?:$|[^অ-ঔক-হ\u09be-\u09cd])", norm):
        return True
    markers = ["হমসঙকরনত", "হমরগ", "সনদহজনকহম", "নসচতহম"]
    return any(m in cons for m in markers) or "measles" in low

def parse_measles(pdf_bytes, pdf_url="", row_date="", old=None):
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        if not is_measles_pdf(pdf):
            raise ScrapeError("not a measles bulletin")
        divisions = read_divisions(pdf.pages, MEASLES_COLUMNS)

    old = old or {}
    if old.get("report_date") and row_date:
        days = (date.fromisoformat(row_date) - date.fromisoformat(old["report_date"])).days
        if days < 0:
            raise ScrapeError(f"bulletin of {row_date} is older than the saved one")
        # dghs printed the names in the wrong order on 19-12-2026
        before = {d["division"]: d["total_suspected"] for d in old["divisions"]}
        now = {name: d["total_suspected"] for name, d in divisions.items()}
        lower = [n for n in now if now[n] < before[n] * 0.98]
        moved = [n for n in now if min(before, key=lambda b: abs(before[b] - now[n])) != n]
        if 0 < len(lower) < 8 and len(moved) > 1 and days <= 3:
            raise ScrapeError(f"division names look swapped: {', '.join(moved)}")
    return {"report_date": row_date or None, "pdf_url": pdf_url, "divisions": as_list(divisions)}

def scrape_measles(old=None):
    error = "no measles bulletin found"
    candidates = iter_bulletins(
        MEASLES_INDEX_URLS,
        ["হাম", "measles", "প্রেস রিলিজ", "প্রেস-রিলিজ"],
        exclude=["ডেঙ্গু", "ডেংগু", "dengue"],
        limit=6
    )
    for pdf_url, row_date, pdf_bytes in candidates:
        print(f"checking measles pdf -> {pdf_url}")
        try:
            return parse_measles(pdf_bytes, pdf_url, row_date, old)
        except Exception as e:
            error = short_error(e)
            print(f"skipped -> {error}")
    raise ScrapeError(error)

def main():
    ds = Dataset("dengue_live.json", source="DGHS HEOC & Control Room")
    old = ds.old.get("dengue", {})
    district_keys = ["districts_report_date", "dhaka_city", "districts"]
    districts = None

    def dengue():
        nonlocal districts
        summary, found = scrape_dengue()
        if (summary["report_date"] or "") < (old.get("report_date") or ""):
            raise ScrapeError(f"newest bulletin found is from {summary['report_date']}")
        districts = found
        return summary

    def dengue_districts():
        if ds.parts["dengue"]["stale"]:
            raise ScrapeError(ds.parts["dengue"]["error"])
        if isinstance(districts, Exception):
            raise districts
        check_districts(districts, summary["divisions"])
        return {"districts_report_date": summary["report_date"], **districts}

    summary = ds.part("dengue", dengue, lambda _: {k: v for k, v in old.items() if k not in district_keys})
    rows = ds.part("districts", dengue_districts, lambda _: {k: old.get(k) for k in district_keys})
    measles = ds.part("measles", lambda: scrape_measles(ds.old.get("measles")), lambda prev: prev.get("measles", {}))
    return ds.save(dengue={**summary, **rows}, measles=measles)

if __name__ == "__main__":
    sys.exit(main())
