import re
import sys
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from common import Dataset, ScrapeError, get, iso_date

AGENCIES = [
    {"code": "DSHE", "name": "Directorate of Secondary & Higher Education", "url": "https://dshe.gov.bd/pages/notices"},
    {"code": "SHED", "name": "Ministry of Education (SHED)", "url": "https://shed.gov.bd/pages/notices"},
    {"code": "MOF", "name": "Ministry of Finance", "url": "https://mof.gov.bd/pages/notices"},
    {"code": "BPSC", "name": "Bangladesh Public Service Commission", "url": "https://bpsc.gov.bd/pages/notices"},
    {"code": "PLANDIV", "name": "Planning Division", "url": "https://plandiv.gov.bd/pages/notices"},
    {"code": "DPE", "name": "Directorate of Primary Education", "url": "https://dpe.gov.bd/pages/notices"}
]

# leave orders print the officer's passport number in the title
PASSPORT_AFTER_WORD = re.compile(
    r"((?:passport|পাসপোর্ট)\s*(?:no|number|নং|নম্বর)?\s*[.:\-–]*\s*)[A-Za-z\u0980-\u09e5]{0,3}[\s\-–]*[0-9০-৯]{5,10}", re.I
)
PASSPORT_NUMBER = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,2}[\s\-–]*[0-9০-৯]{7,8}(?![0-9০-৯])")

def hide_passport(title):
    title = PASSPORT_AFTER_WORD.sub(r"\1[removed]", title)
    return PASSPORT_NUMBER.sub("[removed]", title)

def parse_notices(html, agency):
    items = []
    for tr in BeautifulSoup(html, "html.parser").find_all("tr"):
        cols = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
        dates = [iso_date(c) for c in cols if len(c) <= 30 and iso_date(c)]
        titles = [c for c in cols if len(c) > 12 and c not in ["দেখুন", "ডাউনলোড", "কার্যকলাপ", "প্রকাশের তারিখ"]]
        if not dates or not titles:
            continue

        link = agency["url"]
        for a in tr.find_all("a", href=True):
            href = a["href"].strip()
            if href and not href.startswith("javascript"):
                link = urljoin(agency["url"], href)
                break

        title = re.sub(r"\s+", " ", max(titles, key=len))
        items.append({
            "agency_code": agency["code"],
            "agency_name": agency["name"],
            "title": hide_passport(title)[:600],
            "published_date": dates[-1],
            "url": link
        })
        if len(items) >= 8:
            break
    if not items:
        raise ScrapeError(f"no notices on {agency['url']}")
    return items

def main():
    ds = Dataset("gov_notices.json", source="Notice boards of DSHE, SHED, MOF, BPSC, PLANDIV and DPE")
    all_notices = []
    for ag in AGENCIES:
        all_notices += ds.part(
            ag["code"],
            lambda: parse_notices(get(ag["url"]).text, ag),
            lambda old: [n for n in old.get("notices", []) if n["agency_code"] == ag["code"]]
        )
    return ds.save(total_agencies=len(AGENCIES), total_notices=len(all_notices), notices=all_notices)

if __name__ == "__main__":
    sys.exit(main())
