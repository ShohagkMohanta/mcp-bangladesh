import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from common import CONNECTION_ERRORS

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPERS = ["rivers", "weather", "air", "dghs", "catalog", "notices", "economy", "power"]
FILES = [
    "rivers_live.json", "weather_live.json", "air_quality.json", "dengue_live.json",
    "gov_notices.json", "economy_live.json", "power_grid.json"
]
MAX_AGE_HOURS = 72
# government sites can stay down for days
MAX_DOWN_HOURS = 14 * 24

def data_age():
    for name in FILES:
        try:
            with open(os.path.join(HERE, "..", "data", name), "r", encoding="utf-8") as f:
                parts = json.load(f).get("parts", {})
        except (OSError, ValueError):
            parts = {}
        for part, info in parts.items() or [("all", {"updated_at": None, "error": "no data"})]:
            hours = None
            if info["updated_at"]:
                then = datetime.strptime(info["updated_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                hours = round((datetime.now(timezone.utc) - then).total_seconds() / 3600, 1)
            yield name, part, hours, info["error"]

def run():
    for name in SCRAPERS:
        print(f"--- {name}", flush=True)
        try:
            code = subprocess.run([sys.executable, os.path.join(HERE, f"{name}.py")], timeout=420).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        if code not in (0, 1):
            print(f"::error::{name}.py crashed ({code})")

    lines = ["| file | part | hours since last fetch | error |", "| --- | --- | --- | --- |"]
    lines += [f"| {name} | {part} | {hours} | {error or ''} |" for name, part, hours, error in data_age()]
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

def check():
    failed = 0
    for name, part, hours, error in data_age():
        # river bulletins are rare in winter
        if name == "rivers_live.json" or (hours is not None and hours <= MAX_AGE_HOURS):
            continue
        down = re.search(CONNECTION_ERRORS + r"|returned 5\d\d", error or "")
        ok = down and hours is not None and hours <= MAX_DOWN_HOURS
        print(f"::{'warning' if ok else 'error'}::{name} {part} has no new data for {hours} hours ({error})")
        failed = failed or not ok
    return failed

if __name__ == "__main__":
    sys.exit(check() if "--check" in sys.argv else run())
