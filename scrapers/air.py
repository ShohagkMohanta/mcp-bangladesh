import sys
from common import Dataset, ScrapeError, get

CITIES = [
    {"city": "Dhaka", "division": "Dhaka", "lat": 23.8103, "lon": 90.4125},
    {"city": "Narayanganj", "division": "Dhaka", "lat": 23.6238, "lon": 90.5000},
    {"city": "Gazipur", "division": "Dhaka", "lat": 23.9999, "lon": 90.4203},
    {"city": "Chattogram", "division": "Chattogram", "lat": 22.3569, "lon": 91.7832},
    {"city": "Rajshahi", "division": "Rajshahi", "lat": 24.3745, "lon": 88.6042},
    {"city": "Bogura", "division": "Rajshahi", "lat": 24.8481, "lon": 89.3730},
    {"city": "Naogaon", "division": "Rajshahi", "lat": 24.7936, "lon": 88.9318},
    {"city": "Sylhet", "division": "Sylhet", "lat": 24.8949, "lon": 91.8687},
    {"city": "Khulna", "division": "Khulna", "lat": 22.8456, "lon": 89.5403},
    {"city": "Barishal", "division": "Barishal", "lat": 22.7010, "lon": 90.3535},
    {"city": "Rangpur", "division": "Rangpur", "lat": 25.7439, "lon": 89.2752},
    {"city": "Mymensingh", "division": "Mymensingh", "lat": 24.7471, "lon": 90.4203},
    {"city": "Cumilla", "division": "Chattogram", "lat": 23.4607, "lon": 91.1809}
]

def aqi_category(val):
    if val is None:
        return "Unknown"
    if val <= 50:
        return "Good"
    if val <= 100:
        return "Moderate"
    if val <= 150:
        return "Unhealthy for Sensitive Groups"
    if val <= 200:
        return "Unhealthy"
    if val <= 300:
        return "Very Unhealthy"
    return "Hazardous"

def fetch_aqi():
    lats = ",".join(str(c["lat"]) for c in CITIES)
    lons = ",".join(str(c["lon"]) for c in CITIES)
    url = (
        f"https://air-quality-api.open-meteo.com/v1/air-quality?"
        f"latitude={lats}&longitude={lons}"
        f"&current=us_aqi,pm2_5,pm10,carbon_monoxide,nitrogen_dioxide,ozone"
        f"&timezone=Asia%2FDhaka"
    )

    data = get(url).json()
    if len(data) != len(CITIES):
        raise ScrapeError(f"open-meteo returned {len(data)} of {len(CITIES)} cities")

    rows = []
    for c, item in zip(CITIES, data):
        curr = item["current"]
        rows.append({
            "city": c["city"],
            "division": c["division"],
            "us_aqi": curr["us_aqi"],
            "category": aqi_category(curr["us_aqi"]),
            "pm2_5_ugm3": curr["pm2_5"],
            "pm10_ugm3": curr["pm10"],
            "no2_ugm3": curr["nitrogen_dioxide"],
            "o3_ugm3": curr["ozone"]
        })
    return {"observed_at": data[0]["current"]["time"] + "+06:00", "cities": rows}

def main():
    ds = Dataset("air_quality.json", source="Open-Meteo (CAMS air quality model)")
    air = ds.part("air_quality", fetch_aqi, lambda old: {k: old.get(k) for k in ("observed_at", "cities")})
    return ds.save(total_cities=len(air["cities"] or []), **air)

if __name__ == "__main__":
    sys.exit(main())
