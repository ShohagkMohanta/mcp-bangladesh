import io
import json
import os
import re
import sys
from datetime import datetime, timedelta
import pdfplumber
import requests
from bs4 import BeautifulSoup
from common import DHAKA_TZ, HEADERS, Dataset, ScrapeError, get, number, short_error

SITE_URL = "http://old.ffwc.gov.bd/"
DRY_SEASON_URL = "https://api.ffwc.gov.bd/assets/uploads/fdry.pdf"
BAMIS_URL = "https://www.bamis.gov.bd/res/public/ffwc/{}.pdf"

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "river_stations.json"), "r", encoding="utf-8") as f:
    STATIONS = json.load(f)

def squeeze(name):
    return re.sub(r"[^a-z]", "", name.lower())

NAMES = {squeeze(n): s["station"] for s in STATIONS for n in [s["station"], *s.get("aliases", [])]}

def find_station(text):
    text = squeeze(text)
    matches = [n for n in NAMES if text.endswith(n)]
    if not matches:
        print(f"unknown river station {text}")
        return None
    return NAMES[max(matches, key=len)]

def reading(time, level, danger=None):
    return {"recorded_at": time.isoformat(timespec="minutes"), "water_level_m": level, "danger_level_m": danger}

def read_site(html):
    readings = {}
    for box in BeautifulSoup(html, "html.parser").select("div.tooltip"):
        text = box.get_text("\n")
        name = re.search(r"Station Name:\s*(.+)", text)
        level = re.search(r"(?<!Highest )Water Level:\s*(-?[\d.]+)\s*mMSL", text)
        time = re.search(r"Recorded At:\s*(\d\d-\w{3}-\d{4} \d\d:\d\d)", text)
        station = find_station(name[1]) if name else None
        # 0.00 on the site means no reading
        if station and level and time and number(level[1]):
            when = datetime.strptime(time[1], "%d-%b-%Y %H:%M").replace(tzinfo=DHAKA_TZ)
            readings[station] = reading(when, number(level[1]))
    return readings

def read_bulletin(pdf_bytes):
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    issued = re.search(r"(?:AS ON|DATE OF ISSUE OF BULLETIN :) (\d\d-\d\d-\d{4}) (?:AT|Time:) (\d\d:\d\d)", text)
    if not issued:
        raise ScrapeError("river bulletin has no date")
    time = datetime.strptime(f"{issued[1]} {issued[2]}", "%d-%m-%Y %H:%M").replace(tzinfo=DHAKA_TZ)

    readings = {}
    for line in re.split(r"RAINFALL SITUATION (?:FOR .+ )?AS ON|DAILY RAINFALL", text)[0].split("\n"):
        weekly = re.match(r"\d+\. (.+?) ((?:(?:-|-?\d+\.\d+) ){7})", line)
        if weekly:
            station = find_station(weekly[1])
            for days, value in enumerate(reversed(weekly[2].split())):
                if station and number(value) is not None:
                    readings[station] = reading(time - timedelta(days=days), number(value))
                    break
            continue
        daily = re.match(r"\d+ (.+?) (?:-|\d+\.\d+) .*?(-?\d+\.\d+) (?:[+-]? ?\d+|-) ([+-]? ?\d+|-)$", line)
        if daily:
            station = find_station(daily[1])
            level, gap = number(daily[2]), number(daily[3].replace(" ", "").replace("+", ""))
            if station:
                readings[station] = reading(time, level, round(level - gap / 100, 2) if gap is not None else None)
    return readings

def read_forecast(pdf_bytes):
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        issued = re.search(r"Forecast as on (\d+ \w+), (\d{4})", pdf.pages[0].extract_text())
        rows = [row for page in pdf.pages for table in page.extract_tables() for row in table]
    if not issued:
        raise ScrapeError("river forecast has no date")
    time = datetime.strptime(f"{issued[1]} {issued[2]} 09:00", "%d %B %Y %H:%M").replace(tzinfo=DHAKA_TZ)

    readings = {}
    for row in rows:
        if len(row) > 5 and re.match(r"\*?\d+$", row[0] or "") and number(row[4]) is not None:
            station = find_station(row[1])
            if station:
                readings[station] = reading(time, number(row[4]))
    return readings

def fetch_readings():
    try:
        r = requests.get(SITE_URL, headers=HEADERS, timeout=(8, 30))
        r.raise_for_status()
        found = read_site(r.text)
        if found:
            print(f"ffwc site: {len(found)} stations")
            return [found]
    except requests.exceptions.RequestException as e:
        print(f"ffwc site skipped -> {short_error(e)}")
    bulletins = []
    for url, read in (
        (DRY_SEASON_URL, read_bulletin),
        (BAMIS_URL.format("fbull"), read_bulletin),
        (BAMIS_URL.format("ffb"), read_bulletin),
        (BAMIS_URL.format("ffc5"), read_forecast)
    ):
        name = url.split("/")[-1]
        try:
            bulletins.append(read(get(url).content))
            print(f"{name}: {len(bulletins[-1])} stations")
        except Exception as e:
            print(f"{name} skipped -> {short_error(e)}")
    return bulletins

def build(station, last, now):
    level = last.get("water_level_m")
    danger = last.get("danger_level_m") or station["danger_level_m"]
    margin = round(danger - level, 2) if danger is not None and level is not None else None
    # ffwc bulletins are daily from april to october, weekly in winter
    max_days = 2 if 4 <= now.month <= 10 else 8
    if level is None:
        status = "NO_DATA"
    elif now - datetime.fromisoformat(last["recorded_at"]) > timedelta(days=max_days):
        status = "OLD_READING"
    elif margin is None:
        status = "NO_DANGER_LEVEL"
    elif margin <= 0:
        status = "ABOVE_DANGER"
    else:
        status = "WARNING" if margin <= 0.5 else "NORMAL"
    return {
        "river": station["river"],
        "station": station["station"],
        "basin": station["basin"],
        "district": station["district"],
        "danger_level_m": danger,
        "water_level_m": level,
        "margin_m": margin,
        "recorded_at": last.get("recorded_at"),
        "status": status
    }

def main():
    now = datetime.now(DHAKA_TZ)
    ds = Dataset(
        "rivers_live.json",
        source="FFWC / BWDB",
        live_page="https://ffwc.gov.bd/app/observed-water-level",
        note="Levels are from FFWC's public bulletins, so check recorded_at. FFWC publishes daily in the flood season and weekly in winter."
    )
    last = {s["station"]: s for s in ds.old.get("stations", []) if s["recorded_at"]}

    def update():
        found = fetch_readings()
        if not found:
            raise ScrapeError("no river source could be read")
        for readings in found:
            for station, new in readings.items():
                if station not in last or new["recorded_at"] > last[station]["recorded_at"]:
                    last[station] = new
        newest = max((s["recorded_at"] for s in last.values()), default="")
        if newest < (now - timedelta(days=15)).isoformat():
            raise ScrapeError(f"no river readings since {newest[:10]}")
        return newest

    newest = ds.part("readings", update, lambda old: old.get("latest_reading"))
    stations = [build(s, last.get(s["station"], {}), now) for s in STATIONS]
    return ds.save(latest_reading=newest, total_stations=len(stations), stations=stations)

if __name__ == "__main__":
    sys.exit(main())
