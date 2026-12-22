import re
import sys
from bs4 import BeautifulSoup
from common import Dataset, ScrapeError, get, iso_date, number

URL = "https://misc.bpdb.gov.bd/daily-generation"
COLUMNS = ["installed_mw", "derated_mw", "forecast_day_mw", "forecast_evening_mw", "day_peak_mw", "evening_peak_mw"]
IMPORTS = re.compile(r"import|interconnector|nepal|adani", re.I)

def parse_generation(html):
    plants, maintenance, national, report_date = [], [], None, None
    for table in BeautifulSoup(html, "html.parser").find_all("table"):
        zone = table.find("tr").get_text(" ", strip=True) if table.find("tr") else ""
        dates = [iso_date(th.get_text()) for th in table.find_all("th") if iso_date(th.get_text())]
        if len(dates) == 3:
            report_date = dates[1]

        for tr in table.find_all("tr"):
            cols = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
            if cols and cols[0].startswith("Total All Zone"):
                national = dict(zip(["installed_mw", "derated_mw", "day_peak_mw", "evening_peak_mw"], map(number, cols[1:5])))
            if len(cols) != 11 or not re.match(r"^\d+\.?$", cols[0]):
                continue
            if "maintenance" in zone.lower():
                maintenance.append(cols[1])
                continue
            plant = {"plant_name": cols[1], "zone": zone, **dict(zip(COLUMNS, map(number, cols[3:9])))}
            if IMPORTS.search(cols[1]):
                plant["import"] = True
            plants.append(plant)

    if not plants or not national or not report_date:
        raise ScrapeError("bpdb page has no generation tables")
    for key in ("day_peak_mw", "evening_peak_mw"):
        added = sum(p[key] or 0 for p in plants)
        if abs(added - national[key]) > national[key] * 0.01:
            raise ScrapeError(f"{key}: plants add up to {added:.0f}, bpdb total is {national[key]:.0f}")
    return {
        "report_date": report_date,
        "national": national,
        "total_plants": len(plants),
        "plants": plants,
        "under_maintenance": maintenance
    }

def main():
    ds = Dataset(
        "power_grid.json",
        source="Bangladesh Power Development Board (BPDB)",
        note="day_peak_mw and evening_peak_mw are actual generation on report_date."
    )
    keys = ["report_date", "national", "total_plants", "plants", "under_maintenance"]
    data = ds.part("generation", lambda: parse_generation(get(URL).text), lambda old: {k: old.get(k) for k in keys})
    return ds.save(**data)

if __name__ == "__main__":
    sys.exit(main())
