import json
import os
import sys
from contextlib import nullcontext
from datetime import datetime
from types import SimpleNamespace
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scrapers"))

import common
import dghs
import notices
import power
import rivers
import run_all
import weather
from common import Dataset, ScrapeError, find_dates, iso_date

BANGLA = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

def sample(name):
    with open(os.path.join(HERE, "samples", name), "rb") as f:
        return f.read()

class Page:
    def __init__(self, table):
        self.table = table

    def extract_tables(self):
        return [self.table]

def bn(nums):
    return [str(n).translate(BANGLA) for n in nums]

def january_tables():
    districts = [["ঢাকা মহানগর", None, None, None] + bn([2, 1, 3, 9, 0, 4, 5])]
    totals = {name: [0] * 6 for name in dghs.DIVISIONS}
    totals["Dhaka"] = [3, 0, 9, 0, 4, 5]
    for serial, (district, division) in dghs.DISTRICT_SERIALS.items():
        hospital = district == "Mymensingh"
        for label in [str(serial).translate(BANGLA)] + ([""] if hospital else []):
            districts.append(["", label, "জেলা", ""] + bn([1, 0, 1, 2, 0, 1, 1]))
            totals[division] = [a + b for a, b in zip(totals[division], [1, 0, 2, 0, 1, 1])]
        if hospital:
            districts.append(["", "জেলার মোটঃ", None, None] + bn([2, 0, 2, 4, 0, 2, 2]))
    divisions = [[str(i), dghs.DIVISIONS[d] + " বিভাগ"] + bn(nums) for i, (d, nums) in enumerate(totals.items(), 1)]
    country = [sum(col) for col in zip(*totals.values())]
    divisions.append(["সর্বমোট:", None] + bn(country))
    districts.append(["সর্বমোট", None, None, None] + bn([0, 0, country[0], *country[2:]]))
    return divisions, districts

def test_dengue_bulletin():
    summary, result = dghs.parse_dengue(sample("dengue.pdf"))
    admitted = {d["district"]: d["total_admitted"] for d in result["districts"]}
    assert summary["report_date"] == "2026-12-21"
    assert len(admitted) == 64
    assert (admitted["Mymensingh"], admitted["Khulna"], admitted["Bogura"], admitted["Sylhet"]) == (6818, 14535, 2414, 610)
    assert sum(admitted.values()) + result["dhaka_city"]["total_admitted"] == 194305
    assert sum(d["total_admitted"] for d in summary["divisions"]) == 194305

def test_dengue_in_january():
    divisions, districts = january_tables()
    stats = dghs.read_divisions([Page(divisions)], dghs.DENGUE_COLUMNS)
    result = dghs.read_districts([Page(districts)])
    admitted = {d["district"]: d["total_admitted"] for d in result["districts"]}
    assert len(admitted) == 64
    assert admitted["Mymensingh"] == 4 and admitted["Netrokona"] == 2
    assert result["dhaka_city"]["total_admitted"] == 9
    dghs.check_districts(result, dghs.as_list(stats))

def test_dengue_without_division_table():
    divisions, districts = january_tables()
    with pytest.raises(ScrapeError, match="division table not found"):
        dghs.read_divisions([Page(districts)], dghs.DENGUE_COLUMNS)
    stats = dghs.read_divisions([Page(divisions)], dghs.DENGUE_COLUMNS)
    added = dghs.add_up(dghs.read_districts([Page(districts)]))
    assert all(added[name][key] == stats[name][key] for name in stats for key in added[name])

def test_dengue_rows_that_do_not_add_up():
    divisions, districts = january_tables()
    stats = dghs.read_divisions([Page(divisions)], dghs.DENGUE_COLUMNS)
    stats["Sylhet"]["total_admitted"] += 10
    with pytest.raises(ScrapeError, match="Sylhet"):
        dghs.check_districts(dghs.read_districts([Page(districts)]), dghs.as_list(stats))
    districts[5][-4] = "৯৯৯"
    with pytest.raises(ScrapeError, match="total_admitted"):
        dghs.read_districts([Page(districts)])
    districts[5][1] = "৯৯"
    with pytest.raises(ScrapeError, match="serial 99"):
        dghs.read_districts([Page(districts)])

def test_measles_bulletin():
    result = dghs.parse_measles(sample("measles.pdf"), row_date="2026-12-21")
    rows = {d["division"]: d for d in result["divisions"]}
    assert rows["Dhaka"]["total_suspected"] == 119797
    assert rows["Mymensingh"]["total_admitted"] == 15550
    assert rows["Sylhet"]["total_suspected_deaths"] == 245

def test_measles_with_swapped_names():
    old = dghs.parse_measles(sample("measles.pdf"), row_date="2026-12-20")
    names = [d["division"] for d in old["divisions"]]
    for d, name in zip(old["divisions"], names[1:] + names[:1]):
        d["division"] = name
    with pytest.raises(ScrapeError, match="swapped"):
        dghs.parse_measles(sample("measles.pdf"), row_date="2026-12-21", old=old)
    assert dghs.parse_measles(sample("measles.pdf"), row_date="2026-12-24", old=old)

def test_measles_after_a_typo_or_a_new_year():
    old = dghs.parse_measles(sample("measles.pdf"), row_date="2026-12-20")
    next(d for d in old["divisions"] if d["division"] == "Rajshahi")["total_suspected"] *= 2
    assert dghs.parse_measles(sample("measles.pdf"), row_date="2026-12-21", old=old)
    for d in old["divisions"]:
        d["total_suspected"] *= 50
    assert dghs.parse_measles(sample("measles.pdf"), row_date="2026-12-21", old=old)
    with pytest.raises(ScrapeError, match="older"):
        dghs.parse_measles(sample("measles.pdf"), row_date="2026-12-19", old=old)

def test_late_bulletin_does_not_replace_a_newer_one(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(dghs, "scrape_measles", lambda old: {"report_date": "2026-12-21", "divisions": []})
    pdf = sample("dengue.pdf")
    monkeypatch.setattr(dghs, "scrape_dengue", lambda: dghs.parse_dengue(pdf, "new.pdf"))
    assert dghs.main() == 0

    summary, districts = dghs.parse_dengue(pdf, "late.pdf")
    monkeypatch.setattr(dghs, "scrape_dengue", lambda: ({**summary, "report_date": "2026-12-20"}, districts))
    assert dghs.main() == 1
    saved = json.loads((tmp_path / "dengue_live.json").read_text())
    assert saved["dengue"]["report_date"] == saved["dengue"]["districts_report_date"] == "2026-12-21"
    assert saved["dengue"]["pdf_url"] == "new.pdf" and len(saved["dengue"]["districts"]) == 64

def test_measles_file_under_the_dengue_title(monkeypatch):
    wrong, right = sample("measles.pdf"), sample("dengue.pdf")
    with pytest.raises(ScrapeError):
        dghs.parse_dengue(wrong)
    bulletins = [("wrong.pdf", "2026-12-22", wrong), ("right.pdf", "2026-12-21", right)]
    monkeypatch.setattr(dghs, "iter_bulletins", lambda *args: iter(bulletins))
    summary, districts = dghs.scrape_dengue()
    assert (summary["pdf_url"], summary["report_date"]) == ("right.pdf", "2026-12-21")
    assert len(districts["districts"]) == 64

def test_dengue_columns_in_the_wrong_order(monkeypatch):
    columns = dghs.DENGUE_COLUMNS[2:] + dghs.DENGUE_COLUMNS[:2]
    monkeypatch.setattr(dghs, "DENGUE_COLUMNS", columns)
    with pytest.raises(ScrapeError):
        dghs.parse_dengue(sample("dengue.pdf"))

def test_old_release_on_top_of_the_list(monkeypatch):
    rows = [("(১০/১০/২০২৬) ২৩-১২-২০২৬", "old"), ("(২১/১২/২০২৬) ২১-১২-২০২৬", "new"), ("(২০/১২/২০২৬) ২০-১২-২০২৬", "yesterday")]
    html = "<table>" + "".join(f'<tr><td>প্রেস রিলিজ {dates}</td><td><a href="/{name}.pdf">দেখুন</a></td></tr>' for dates, name in rows)
    monkeypatch.setattr(dghs, "get", lambda url: SimpleNamespace(text=html, content=b"%PDF"))
    found = [(url.split("/")[-1], day) for url, day, _ in dghs.iter_bulletins(["https://dghs.gov.bd"], ["প্রেস"])]
    assert found == [("new.pdf", "2026-12-21"), ("yesterday.pdf", "2026-12-20"), ("old.pdf", "2026-10-10")]

@pytest.mark.parametrize("row, expected", [
    ("ডেঙ্গু প্রেস রিলিজ (২৭/১১/২০২৬) ২৯-১১-২০২৬ দেখুন", "2026-11-27"),
    ("হাম প্রেস রিলিজ (১০/১০/২০২৬) ২৩-১২-২০২৬ দেখুন", "2026-10-10"),
    ("প্রেস রিলিজ (০২/০১/২০২৫) ০৩-০১-২০২৬ দেখুন", "2026-01-02"),
    ("প্রেস রিলিজ (৩১/১২/২০২৫) ০১-০১-২০২৬ দেখুন", "2025-12-31"),
    ("প্রেস রিলিজ (২১/১২/২০৯৬) ২১-১২-২০২৬ দেখুন", "2026-12-21"),
    ("প্রেস রিলিজ দেখুন", None)
])
def test_bulletin_date(row, expected):
    assert dghs.bulletin_date(row) == expected

def test_garbled_division_names():
    rows = [(name, [i]) for i, name in enumerate(
        ["ঢাকা", "ডেসলট", "চট্টগ্রা", "ময়মনডেিংহ", "িাজশাহী", "িনিশাে", "খযলনো", "িিংপুি", "সমাট"])]
    order = ["Dhaka", "Sylhet", "Chattogram", "Mymensingh", "Rajshahi", "Barishal", "Khulna", "Rangpur", "Total"]
    assert dghs.match_divisions(rows) == {name: [i] for i, name in enumerate(order)}

@pytest.mark.parametrize("text, expected", [
    ("ডেঙ্গু প্রেস রিলিজ (০১/০১/২০২৭)", "2027-01-01"),
    ("২১-১২-২৬", "2026-12-21"),
    ("22 December, 2026", "2026-12-22"),
    ("৩৭.০২.০০০০.১০৭.১৩.০০৩.২৬ ০৫-০১-২০২৭", "2027-01-05"),
    ("31-02-2027", None),
    ("", None)
])
def test_iso_date(text, expected):
    assert iso_date(text) == expected

def test_find_dates():
    assert find_dates("০১-০১-২০২৭ হতে ১৫-০১-২৭") == ["2027-01-01", "2027-01-15"]

def test_power():
    html = sample("bpdb.html").decode("utf-8")
    data = power.parse_generation(html)
    payra = next(p for p in data["plants"] if p["plant_name"].startswith("PAYRA"))
    assert data["report_date"] == "2026-12-21"
    assert data["national"]["day_peak_mw"] == 10745
    assert (payra["day_peak_mw"], payra["evening_peak_mw"]) == (790, 1120)
    assert (len(data["plants"]), len(data["under_maintenance"])) == (157, 35)
    with pytest.raises(ScrapeError, match="bpdb total"):
        power.parse_generation(html.replace("<td>10745</td>", "<td>20745</td>"))

def test_river_bulletins():
    daily = rivers.read_bulletin(sample("ffwc_daily.pdf"))
    weekly = rivers.read_bulletin(sample("ffwc_weekly.pdf"))
    assert len(daily) == 127
    assert daily["Sylhet"] == {"recorded_at": "2026-06-02T09:00+06:00", "water_level_m": 6.79, "danger_level_m": 10.8}
    assert weekly["Sylhet"]["water_level_m"] == 1.92
    assert weekly["Sheola"]["recorded_at"] == "2026-11-21T09:00+06:00"

def test_rain_is_not_read_as_river_level(monkeypatch):
    text = "\n".join([
        "RIVER SITUATION FOR MEGHNA BASIN AS ON 12-05-2027 AT 09:00 HOURS",
        "81 SURMA SUNAMGANJ 9.00 7.80 3.29 3.37 + 8 -443",
        "RAINFALL SITUATION FOR MEGHNA BASIN AS ON 12-05-2027 (IN MM)",
        "40 SUNAMGANJ 2465.7 1084.7 0.0 17.0 5 22"
    ])
    pdf = SimpleNamespace(pages=[SimpleNamespace(extract_text=lambda: text)])
    monkeypatch.setattr(rivers.pdfplumber, "open", lambda f: nullcontext(pdf))
    assert rivers.read_bulletin(b"")["Sunamganj"]["water_level_m"] == 3.37

def test_river_forecast_sheet():
    readings = rivers.read_forecast(sample("ffwc_forecast.pdf"))
    assert len(readings) == 93
    assert (readings["Sylhet"]["water_level_m"], readings["Khulna"]["water_level_m"]) == (3.32, -0.16)
    assert readings["Debidwar"]["recorded_at"] == "2026-10-31T09:00+06:00"

def test_river_site():
    html = """<div class="tooltip"><strong>Station Name:</strong> Hardinge-RB<br />
        <strong>Water Level:</strong> 6.49  mMSL<br />(Recorded At: 20-Dec-2026 09:00)<br />
        <strong>Highest Water Level:</strong> 14.33  mMSL<br /></div>
        <div class="tooltip"><strong>Station Name:</strong> Chandpur<br />
        <strong>Water Level:</strong> 0.00  mMSL<br />(Recorded At: 28-Nov-2026 15:00)<br /></div>
        <div class="tooltip"><strong>Station Name:</strong> Sylhet<br /><strong>Water Level:</strong>   mMSL<br />
        (Recorded At: 28-Nov-2026 15:00)<br /><strong>Highest Water Level:</strong> 11.69  mMSL<br /></div>"""
    assert rivers.read_site(html) == {
        "Hardinge Bridge": {"recorded_at": "2026-12-20T09:00+06:00", "water_level_m": 6.49, "danger_level_m": None}
    }

@pytest.mark.parametrize("now, level, status", [
    ("2027-07-10", 5.0, "NORMAL"),
    ("2027-07-10", 10.5, "WARNING"),
    ("2027-07-10", 10.8, "ABOVE_DANGER"),
    ("2027-07-13", 11.0, "OLD_READING"),
    ("2027-07-10", None, "NO_DATA")
])
def test_river_status(now, level, status):
    station = next(s for s in rivers.STATIONS if s["station"] == "Sylhet")
    last = {"water_level_m": level, "recorded_at": "2027-07-10T09:00+06:00"} if level else {}
    assert rivers.build(station, last, datetime.fromisoformat(now + "T18:00+06:00"))["status"] == status

def test_bmd():
    data = weather.parse_bmd(sample("bmd.pdf"))
    rows = {s["station"]: s for s in data["bmd_stations"]}
    assert data["bmd_report_date"] == "2026-12-22" and len(rows) == 51
    assert rows["Tetulia"]["min_c_today"] == 7.7 and rows["Tetulia"]["district"] == "Panchagarh"
    assert rows["Kutubdia"]["max_c_yesterday"] is None

def test_dghs_site_is_down(tmp_path, monkeypatch):
    def down(url):
        raise ScrapeError("dghs.gov.bd returned 526")
    monkeypatch.setattr(common, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(dghs, "get", down)
    assert dghs.main() == 1
    parts = json.loads((tmp_path / "dengue_live.json").read_text())["parts"]
    assert {p["error"] for p in parts.values()} == {"dghs.gov.bd returned 526"} and len(parts) == 3

@pytest.mark.parametrize("hours, error, failed", [
    (5, "misc.bpdb.gov.bd timed out", False),
    (82, "misc.bpdb.gov.bd timed out", False),
    (82, "dghs.gov.bd returned 526", False),
    (82, "bpdb page has no generation tables", True),
    (400, "misc.bpdb.gov.bd timed out", True),
    (None, "misc.bpdb.gov.bd timed out", True),
])
def test_when_old_data_fails_the_run(monkeypatch, hours, error, failed):
    monkeypatch.setattr(run_all, "data_age", lambda: [("power_grid.json", "generation", hours, error)])
    assert run_all.check() == failed

def test_failed_source_keeps_old_data(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(common, "now_utc", lambda: "2027-01-01T00:00:00Z")
    ds = Dataset("x.json")
    assert ds.save(rows=ds.part("rows", lambda: [1], lambda old: old.get("rows"))) == 0

    monkeypatch.setattr(common, "now_utc", lambda: "2027-01-02T00:00:00Z")
    ds = Dataset("x.json")
    assert ds.save(rows=ds.part("rows", lambda: [], lambda old: old.get("rows"))) == 1
    saved = json.loads((tmp_path / "x.json").read_text())
    assert saved["rows"] == [1] and saved["stale"]
    assert saved["updated_at"] == "2027-01-01T00:00:00Z"

@pytest.mark.parametrize("title", [
    "Leave of Test Officer, Passport No: A00000000", "Leave of Test Officer (AB 0000000)", "পাসপোর্ট নং এ০০০০০০০০"
])
def test_passport_numbers_are_hidden(title):
    assert "[removed]" in notices.hide_passport(title) and "0000000" not in notices.hide_passport(title)

def test_notices():
    html = """<table><tr><th>নং</th><th>শিরোনাম</th><th>প্রকাশের তারিখ</th></tr>
        <tr><td>১</td><td>স্মারক ১২.১০.২০২৫.৪৪ ছুটির তালিকা ২০২৭</td><td>০৩-০১-২০২৭</td><td><a href="/a.pdf">দেখুন</a></td></tr></table>"""
    notice, = notices.parse_notices(html, notices.AGENCIES[2])
    assert notice["published_date"] == "2027-01-03" and notice["url"] == "https://mof.gov.bd/a.pdf"
