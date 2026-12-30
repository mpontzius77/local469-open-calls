"""Pull UA Local 469 open calls and rewrite jobs.json / jobs.js.

Login comes from DISPATCH_USER and DISPATCH_PASSWORD, or a local .env file
that is not published. The password is never written into the job files.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

ROOT = Path(__file__).resolve().parent
BASE = "https://m.gotomyunion.com"
SCALE = 53.85
MST = timezone(timedelta(hours=-7))
NON_STREET = re.compile(r"work from home|employee residence|remote", re.I)


def load_env() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


class Session:
    def __init__(self) -> None:
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def call(self, url: str, data: dict | None = None) -> str:
        body = None if data is None else urlencode(data).encode()
        req = Request(
            url,
            data=body,
            headers={"User-Agent": "Local469CallMap/1.0", "X-Requested-With": "XMLHttpRequest"},
        )
        with self.opener.open(req, timeout=45) as res:
            return res.read().decode("utf-8", "replace")

    def login(self) -> None:
        user = os.environ.get("DISPATCH_USER", "")
        password = os.environ.get("DISPATCH_PASSWORD", "")
        if not user or not password:
            raise SystemExit("DISPATCH_USER and DISPATCH_PASSWORD are required.")
        self.call(BASE + "/?customerkey=20")
        payload = json.loads(
            self.call(BASE + "/ajax-call/home/signon/", {"UserName": user, "Password": password})
        )
        if payload.get("acknowledgetype") != 1:
            message = payload.get("errormessage") or "Dispatch sign-in failed."
            raise SystemExit(message)
        self.call(BASE + "/ojt/")


class CellParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._in_body = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag == "tbody":
            self._in_body = True
        elif self._in_body and tag == "tr":
            self._row = []
        elif self._row is not None and tag in ("td", "th"):
            self._cell = []
        elif self._cell is not None and tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag == "tbody":
            self._in_body = False
        elif tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if any(self._row):
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None and not self._skip:
            self._cell.append(data)


def parse_list(page: str) -> list[dict]:
    parser = CellParser()
    parser.feed(page)
    jobs = []
    for cells in parser.rows:
        if len(cells) < 12 or not cells[0].isdigit():
            continue
        jobs.append(
            {
                "id": cells[0],
                "requested": int(cells[2] or "0"),
                "filled": int(cells[3] or "0"),
                "employer": cells[4],
                "jobClass": cells[5],
                "pay": float(cells[6] or "0"),
                "dispatchType": cells[7],
                "site": cells[9],
                "startDate": cells[10].replace("-", "/"),
                "schedule": cells[11],
            }
        )
    if not jobs:
        raise SystemExit("The open-call table was empty after sign-in.")
    return jobs


def text_between(page: str, element_id: str) -> str:
    match = re.search(
        rf'<textarea[^>]*id="{element_id}"[^>]*>([\s\S]*?)</textarea>',
        page,
        re.I,
    )
    if not match:
        return ""
    return html.unescape(" ".join(match.group(1).split()))


def script_value(page: str, source: str) -> str:
    match = re.search(rf"\$\('#(?:{source})'\)\.val\('([^']*)'\)", page)
    return match.group(1) if match else ""


def report_time(page: str) -> str:
    match = re.search(r"\$\('#ddlreporttime option:selected'\)\.text\('([^']*)'\)", page)
    return " ".join(match.group(1).split()) if match else ""


def posting_date(page: str) -> str:
    """Request Date on the job order form (when the call was posted)."""
    match = re.search(r'id="reqDate"[^>]*value="([^"]*)"', page, re.I)
    if not match:
        return ""
    raw = match.group(1).strip()
    if not raw:
        return ""
    for fmt in ("%m-%d-%Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def drug_free(page: str) -> bool:
    match = re.search(r"if \('([01])' == '1'\) \{\s*\$\('#drug_free'\)", page)
    return bool(match and match.group(1) == "1")


def incentive_for(job_class: str, comment: str, posted_pay: float) -> tuple[float, str]:
    """Hourly incentive is extra on top of the posted rate, only when the call text says so."""
    upper = comment.upper()
    welder = bool(re.search(r"weld|supervis", job_class, re.I))
    has_incentive_lang = bool(
        "INCENTIVE" in upper
        or re.search(
            r"\+\s*\$\s*\d+(?:\.\d+)?\s+FOR\s+(?:WELD|ALL\s+OTHER)",
            upper,
        )
        or re.search(r"FOR\s+WELDERS?\s+AND\s+SUPERVISION", upper)
        or re.search(r"ALL\s+OTHER\s+(?:HANDS|JM)", upper)
    )
    if not has_incentive_lang:
        return 0.0, ""

    def amount(patterns: list[str]) -> float | None:
        for pattern in patterns:
            match = re.search(pattern, upper)
            if match:
                return float(match.group(1))
        return None

    welder_amt = amount(
        [
            r"WELDER(?:S)?\s+AND\s+SUPERVISION\s+INCENTIVE\s*\+\s*\$?\s*(\d+(?:\.\d+)?)",
            r"\+\s*\$\s*(\d+(?:\.\d+)?)\s+FOR\s+WELDERS?\s+AND\s+SUPERVISION",
            r"\+\s*\$\s*(\d+(?:\.\d+)?)\s+FOR\s+WELD",
            r"FOR\s+WELDERS?\s+AND\s+SUPERVISION[^$]{0,40}\+\s*\$?\s*(\d+(?:\.\d+)?)",
        ]
    )
    other_amt = amount(
        [
            r"ALL\s+OTHER\s+(?:HANDS|JM)[^$]{0,40}\+\s*\$?\s*(\d+(?:\.\d+)?)",
            r"\+\s*\$\s*(\d+(?:\.\d+)?)\s+FOR\s+ALL\s+OTHER",
            r"ALL\s+OTHER\s+(?:HANDS|JM)\s+INCENTIVE\s*\+\s*\$?\s*(\d+(?:\.\d+)?)",
        ]
    )

    extra = 0.0
    note = ""
    if welder and welder_amt is not None:
        extra = welder_amt
        note = f"Call states welder and supervision incentive +${welder_amt:g}/hour."
    elif not welder and other_amt is not None:
        extra = other_amt
        note = f"Call states all other hands incentive +${other_amt:g}/hour."
    else:
        return 0.0, ""

    if extra <= 0 or extra > 15:
        return 0.0, ""
    if posted_pay > 0 and extra >= posted_pay:
        return 0.0, ""
    if abs(extra - posted_pay) < 0.01:
        return 0.0, ""
    return extra, note


def previous_jobs_file() -> dict:
    path = ROOT / "jobs.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def previous_coords() -> dict[str, tuple[float, float]]:
    data = previous_jobs_file()
    found = {}
    for job in data.get("jobs", []):
        if job.get("mapped") and job.get("fullAddress") and job.get("lat") is not None:
            found[normalize(job["fullAddress"])] = (job["lat"], job["lng"])
    return found


def previous_job_ids() -> set[str]:
    return {job["id"] for job in previous_jobs_file().get("jobs", [])}


def normalize(value: str) -> str:
    return " ".join(value.upper().replace(".", "").split())


def geocode(address: str, cache: dict[str, tuple[float, float]]) -> tuple[float, float] | None:
    key = normalize(address)
    if key in cache:
        return cache[key]
    query = urlencode(
        {"address": address, "benchmark": "Public_AR_Current", "format": "json"}
    )
    url = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?" + query
    req = Request(url, headers={"User-Agent": "Local469CallMap/1.0"})
    try:
        with build_opener().open(req, timeout=30) as res:
            payload = json.loads(res.read().decode("utf-8", "replace"))
        matches = payload.get("result", {}).get("addressMatches") or []
    except Exception:
        matches = []
    if not matches:
        return None
    point = matches[0]["coordinates"]
    coords = (point["y"], point["x"])
    cache[key] = coords
    time.sleep(0.2)
    return coords


def site_details(session: Session, site_key: str, cache: dict[str, dict]) -> dict:
    if site_key in cache:
        return cache[site_key]
    raw = session.call(
        BASE + "/ajax-call/joborders/getsitedetails/",
        {"employersitekey": site_key},
    )
    model = json.loads(raw).get("data", {}).get("model") or {}
    cache[site_key] = model
    return model


def stamp() -> str:
    now = datetime.now(MST)
    hour = now.strftime("%I").lstrip("0") or "12"
    return now.strftime(f"%B {now.day}, %Y, {hour}:%M %p MST")


def main() -> None:
    load_env()
    prior_ids = previous_job_ids()
    session = Session()
    session.login()
    listed = parse_list(session.call(BASE + "/viewjoborder/memberjoborder/"))
    coords = previous_coords()
    sites: dict[str, dict] = {}
    jobs = []
    for row in listed:
        page = session.call(BASE + f"/joborder/read/{row['id']}")
        comment = text_between(page, "comment")
        extra, note = incentive_for(row["jobClass"], comment, row["pay"])
        site_key = script_value(page, "ddlSite")
        report_key = script_value(page, "ddlReportTokey") or site_key
        site = site_details(session, site_key, sites) if site_key else {}
        report = site_details(session, report_key, sites) if report_key else {}
        address = (site.get("address1") or "").strip()
        city = (site.get("city") or "").strip()
        state = (site.get("state") or "").strip()
        zip_code = (site.get("zip") or "").strip()
        full = ", ".join(part for part in (address, " ".join(p for p in (city, state) if p), zip_code) if part)
        if address and city and state:
            full = f"{address}, {city}, {state} {zip_code}".strip()
        reason = ""
        mapped = False
        lat = lng = None
        if not address or NON_STREET.search(address) or NON_STREET.search(site.get("description") or ""):
            reason = "Site is remote or work-from-home, so there is no jobsite pin."
            if not address:
                reason = "No street address on the call."
        else:
            point = geocode(full, coords)
            if point:
                lat, lng = point
                mapped = True
            else:
                reason = "The address is on the call, but it did not resolve to a map point."
        shift = "Night" if re.search(r"\bnight\b", comment, re.I) else "Day"
        jobs.append(
            {
                "id": row["id"],
                "employer": row["employer"],
                "jobClass": row["jobClass"],
                "site": (site.get("description") or row["site"] or "").strip(),
                "reportTo": (report.get("description") or row["site"] or "").strip(),
                "address": address,
                "fullAddress": full,
                "city": city,
                "state": state,
                "zip": zip_code,
                "lat": lat,
                "lng": lng,
                "mapped": mapped,
                "unmatchedReason": reason,
                "pay": row["pay"],
                "scale": SCALE,
                "incentivePerHour": extra,
                "incentiveNote": note,
                "totalHourly": round(row["pay"] + extra, 2),
                "requested": row["requested"],
                "filled": row["filled"],
                "openSlots": max(0, row["requested"] - row["filled"]),
                "dispatchType": row["dispatchType"],
                "schedule": row["schedule"],
                "shift": shift,
                "reportTime": report_time(page),
                "startDate": row["startDate"],
                "postingDate": posting_date(page),
                "contract": "",
                "drugFree": drug_free(page),
                "qualifications": comment,
                "reportInstructions": (site.get("directions") or site.get("comment") or "").strip(),
                "foreman": (site.get("foreman") or "").strip(),
            }
        )
    jobs.sort(key=lambda job: job["id"])
    new_ids = sorted(job["id"] for job in jobs if job["id"] not in prior_ids)
    if not new_ids and {job["id"] for job in jobs} == prior_ids:
        kept = previous_jobs_file().get("newIds") or []
        new_ids = sorted(str(job_id) for job_id in kept if str(job_id) in prior_ids)
    payload = {"captured": stamp(), "scale": SCALE, "newIds": new_ids, "jobs": jobs}
    text = json.dumps(payload, indent=2)
    (ROOT / "jobs.json").write_text(text + "\n", encoding="utf-8")
    (ROOT / "jobs.js").write_text("window.JOB_DATA = " + text + ";\n", encoding="utf-8")
    pinned = sum(1 for job in jobs if job["mapped"])
    print(
        f"{len(jobs)} calls, {pinned} pinned, {len(new_ids)} new since last capture, "
        f"captured {payload['captured']}"
    )


if __name__ == "__main__":
    main()
