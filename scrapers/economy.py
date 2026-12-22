import re
import sys
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from common import Dataset, get, iso_date, number

FX_URL = "https://www.bb.org.bd/en/index.php/econdata/rfrexrate"
INFLATION_URL = "https://www.bb.org.bd/en/index.php/econdata/inflation"
TCB_URL = "https://tcb.gov.bd/pages/daily-rmps"

def rows(html, tag="td"):
    for tr in BeautifulSoup(html, "html.parser").find_all("tr"):
        yield tr, [c.get_text(" ", strip=True) for c in tr.find_all(tag)]

def parse_fx(html):
    rates = []
    for _, cols in rows(html):
        if len(cols) >= 3 and iso_date(cols[0]) and number(cols[1]):
            rates.append({
                "date": iso_date(cols[0]),
                "rate_11am_bdt": number(cols[1]),
                "rate_5pm_bdt": number(cols[2])
            })
    return rates[:5]

def parse_inflation(html):
    months = next((cols for _, cols in rows(html, "th") if len(cols) >= 3), [])
    metrics = []
    for _, cols in rows(html):
        if len(cols) >= 3 and re.search("Point|Average", cols[0]) and number(cols[1]) is not None:
            metrics.append({
                "metric": cols[0],
                "latest_month": months[1] if len(months) > 1 else None,
                "latest_pct": number(cols[1]),
                "previous_month": months[2] if len(months) > 2 else None,
                "previous_pct": number(cols[2])
            })
    return metrics

def parse_tcb(html):
    reports = []
    for tr, cols in rows(html):
        day = iso_date(" ".join(cols)) if len(cols) >= 2 else None
        if not day:
            continue
        links = [a["href"].strip() for a in tr.find_all("a", href=True) if not a["href"].startswith("javascript")]
        reports.append({
            "date": day,
            "title": "Dhaka Daily Retail Market Price Bulletin (TCB)",
            "url": urljoin(TCB_URL, links[0]) if links else TCB_URL
        })
    return reports[:5]

def main():
    ds = Dataset(
        "economy_live.json",
        sources=["Bangladesh Bank (bb.org.bd)", "Trading Corporation of Bangladesh (tcb.gov.bd)"]
    )
    fields = {}
    for name, url, parse in [
        ("usd_bdt_reference_rates", FX_URL, parse_fx),
        ("cpi_inflation", INFLATION_URL, parse_inflation),
        ("tcb_daily_price_reports", TCB_URL, parse_tcb)
    ]:
        fields[name] = ds.part(name, lambda: parse(get(url).text), lambda old: old.get(name, []))
    return ds.save(**fields)

if __name__ == "__main__":
    sys.exit(main())
