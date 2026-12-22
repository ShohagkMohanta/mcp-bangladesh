import io
import re
import sys
from datetime import datetime, timedelta
import pdfplumber
from catalog import DIVISIONS_AND_DISTRICTS
from common import DHAKA_TZ, Dataset, ScrapeError, get, iso_date, number

BMD_URL = "https://www.bamis.gov.bd/res/public/weather_table/pdf/{}.pdf"

LOCATIONS = [
    {"district": "Dhaka", "division": "Dhaka", "lat": 23.8103, "lon": 90.4125},
    {"district": "Chattogram", "division": "Chattogram", "lat": 22.3569, "lon": 91.7832},
    {"district": "Rajshahi", "division": "Rajshahi", "lat": 24.3745, "lon": 88.6042},
    {"district": "Bogura", "division": "Rajshahi", "lat": 24.8481, "lon": 89.3730},
    {"district": "Naogaon", "division": "Rajshahi", "lat": 24.7936, "lon": 88.9318},
    {"district": "Sylhet", "division": "Sylhet", "lat": 24.8949, "lon": 91.8687},
    {"district": "Sunamganj", "division": "Sylhet", "lat": 25.0658, "lon": 91.3950},
    {"district": "Khulna", "division": "Khulna", "lat": 22.8456, "lon": 89.5403},
    {"district": "Barishal", "division": "Barishal", "lat": 22.7010, "lon": 90.3535},
    {"district": "Rangpur", "division": "Rangpur", "lat": 25.7439, "lon": 89.2752},
    {"district": "Kurigram", "division": "Rangpur", "lat": 25.8054, "lon": 89.6362},
    {"district": "Mymensingh", "division": "Mymensingh", "lat": 24.7471, "lon": 90.4203},
    {"district": "Cumilla", "division": "Chattogram", "lat": 23.4607, "lon": 91.1809},
    {"district": "Feni", "division": "Chattogram", "lat": 23.0159, "lon": 91.3976},
    {"district": "Cox's Bazar", "division": "Chattogram", "lat": 21.4272, "lon": 92.0058}
]

BMD_STATION_DISTRICTS = {
    "Gopalgonj": "Gopalganj", "Nikli": "Kishoreganj", "Aricha": "Manikganj", "Ishurdi": "Pabna",
    "Badalgachhi": "Naogaon", "Tarash": "Sirajganj", "Baghabari": "Sirajganj", "Sayedpur": "Nilphamari",
    "Dimla": "Nilphamari", "Tetulia": "Panchagarh", "Rajarhat": "Kurigram", "Srimangal": "Moulvibazar",
    "M.Court": "Noakhali", "Hatiya": "Noakhali", "Sandwip": "Chattogram", "Sitakunda": "Chattogram",
    "Ambagan": "Chattogram", "Kutubdia": "Cox's Bazar", "Teknaf": "Cox's Bazar", "Ramgati": "Lakshmipur",
    "Mongla": "Bagerhat", "Kumarkhali": "Kushtia", "Koyra": "Khulna", "Khepupara": "Patuakhali"
}

DIVISION_OF = {d: division for division, districts in DIVISIONS_AND_DISTRICTS.items() for d in districts}

def fetch_weather():
    lats = ",".join(str(loc["lat"]) for loc in LOCATIONS)
    lons = ",".join(str(loc["lon"]) for loc in LOCATIONS)

    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={lats}&longitude={lons}"
        f"&current=temperature_2m,relative_humidity_2m,precipitation,rain,wind_speed_10m"
        f"&daily=precipitation_sum,temperature_2m_max,temperature_2m_min"
        f"&timezone=Asia%2FDhaka&forecast_days=1"
    )

    payload = get(url).json()
    if len(payload) != len(LOCATIONS):
        raise ScrapeError(f"open-meteo returned {len(payload)} of {len(LOCATIONS)} districts")

    results = []
    for loc, item in zip(LOCATIONS, payload):
        curr = item["current"]
        daily = item["daily"]
        results.append({
            "district": loc["district"],
            "division": loc["division"],
            "temp_c": curr["temperature_2m"],
            "humidity_pct": curr["relative_humidity_2m"],
            "current_rain_mm": curr["rain"],
            "wind_kmh": curr["wind_speed_10m"],
            "today_max_c": daily["temperature_2m_max"][0],
            "today_min_c": daily["temperature_2m_min"][0],
            "today_rain_sum_mm": daily["precipitation_sum"][0]
        })
    return {"observed_at": payload[0]["current"]["time"] + "+06:00", "districts": results}

def parse_bmd(pdf_bytes):
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        day = re.search(r"Date: ?(\S+)", pdf.pages[0].extract_text())
        row = pdf.pages[1].extract_tables()[0][1]

    stations = []
    for block in (row[1:5], row[6:10]):
        cols = [cell.split("\n") for cell in block]
        if len({len(c) for c in cols}) != 1:
            raise ScrapeError("bmd table columns do not line up")
        for name, rain, high, low in zip(*cols):
            name = name.strip().replace("’", "'")
            district = BMD_STATION_DISTRICTS.get(name, name)
            stations.append({
                "station": name,
                "district": district,
                "division": DIVISION_OF.get(district),
                "rain_24h_mm": 0 if rain.strip().lower() == "trace" else number(rain),
                "max_c_yesterday": number(high),
                "min_c_today": number(low)
            })
    if len(stations) < 30:
        raise ScrapeError(f"only {len(stations)} bmd stations found")
    return {"bmd_report_date": iso_date(day[1]) if day else None, "bmd_stations": stations}

def fetch_bmd():
    today = datetime.now(DHAKA_TZ).date()
    for day in (today, today - timedelta(days=1)):
        pdf_bytes = get(BMD_URL.format(day)).content
        if pdf_bytes.startswith(b"%PDF"):
            return parse_bmd(pdf_bytes)
    raise ScrapeError("no bmd station table for today or yesterday")

def main():
    ds = Dataset(
        "weather_live.json",
        source="Open-Meteo (districts), Bangladesh Meteorological Department (bmd_stations)",
        note="BMD rain is for the 24 hours up to 6 AM on bmd_report_date."
    )
    weather = ds.part("open_meteo", fetch_weather, lambda old: {k: old.get(k) for k in ("observed_at", "districts")})
    bmd = ds.part("bmd", fetch_bmd, lambda old: {k: old.get(k) for k in ("bmd_report_date", "bmd_stations")})
    return ds.save(total_districts=len(weather["districts"] or []), **weather, **bmd)

if __name__ == "__main__":
    sys.exit(main())
