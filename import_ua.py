"""Merge regional UA research into the site files.

Eligible jobs are active and Officially Verified, UA Signatory Verified,
or Third-Party Verified, with a source URL and both locals named.
Member-login and unverified leads stay in the region files and are not shown.
"""
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESEARCH = ROOT / "ua-research"
ALLOWED = {"Officially Verified", "UA Signatory Verified", "Third-Party Verified"}
REGIONS = [
    "northeast.json",
    "southeast.json",
    "midwest.json",
    "south.json",
    "plains.json",
    "west.json",
    "projects.json",
    "manpower.json",
    "toolbox.json",
    "aggregators.json",
]


def load(name):
    path = RESEARCH / name
    empty = {"locals": [], "jobs": [], "unverifiedLeads": [], "sourcesStillNeeded": []}
    if not path.exists():
        return empty
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print(f"skipped unreadable {name}")
        return empty


def manpower_number(job):
    match = re.search(r"ua-mp-(\d+)", job.get("id") or "")
    return match.group(1) if match else ""


def norm_class(name):
    text = (name or "").strip().lower()
    if text.startswith("journeyman "):
        text = text[len("journeyman "):]
    return text


def key(job):
    classes = ",".join(sorted(norm_class(item) for item in (job.get("classifications") or [])))
    base = "|".join(
        (job.get(field) or "").strip().lower()
        for field in ("contractor", "project", "city", "state")
    ) + "|" + classes
    if national_posting(job):
        return base + "|" + (manpower_number(job) or job.get("id") or "")
    wage = job.get("baseWage")
    needed = job.get("workersNeeded")
    wage_part = str(wage) if isinstance(wage, (int, float)) and not isinstance(wage, bool) else ""
    needed_part = str(needed) if isinstance(needed, int) and not isinstance(needed, bool) else ""
    duration = ""
    if str(job.get("id") or "").startswith("ua-525-travel"):
        duration = "|" + (job.get("duration") or "").strip().lower()
    return base + "|" + wage_part + "|" + needed_part + duration


def local_469_keys():
    path = ROOT / "jobs.json"
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    keys = set()
    for job in data.get("jobs", []):
        keys.add(
            "|".join(
                [
                    (job.get("employer") or "").strip().lower(),
                    (job.get("site") or "").strip().lower(),
                    (job.get("city") or "").strip().lower(),
                    (job.get("state") or "AZ").strip().lower(),
                    (job.get("jobClass") or "").strip().lower(),
                ]
            )
        )
    return keys


def blank_num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def place_key(city, state):
    return f"{(city or '').strip().lower()}|{(state or '').strip().upper()}"


def load_places():
    path = RESEARCH / "places.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print("skipped unreadable places.json")
        return {}


PLACES = load_places()


def place_pin(job):
    city = (job.get("city") or "").strip()
    state = (job.get("state") or "").strip()
    hit = PLACES.get(place_key(city, state))
    if not hit:
        reason = "Nationwide listing. This place could not be put on the map."
        if not city and not state:
            reason = "Nationwide listing. The posting did not list a city or state."
        return None, None, False, reason
    if city:
        where = f"{city}, {state}".strip().strip(",")
        reason = f"Pin is the center of {where}. The posting did not list a street."
    else:
        where = hit.get("matched") or state
        reason = f"Pin is the center of {where}. The posting did not list a city."
    return hit["lat"], hit["lng"], True, reason


def to_site(job):
    wage = blank_num(job.get("baseWage"))
    hours = blank_num(job.get("weeklyHours"))
    classes = [c for c in job.get("classifications") or [] if c]
    title = job.get("title") or (classes[0] if classes else "UA call")
    lat, lng, mapped, reason = place_pin(job)
    return {
        "id": job.get("id") or "",
        "employer": job.get("contractor") or "",
        "jobClass": title,
        "classifications": classes,
        "site": job.get("project") or "",
        "projectDescription": job.get("projectDescription") or "",
        "projectTags": job.get("projectTags") or [],
        "reportTo": "",
        "address": "",
        "fullAddress": ", ".join(part for part in [job.get("city") or "", job.get("state") or ""] if part),
        "city": job.get("city") or "",
        "state": job.get("state") or "",
        "zip": "",
        "lat": lat,
        "lng": lng,
        "mapped": mapped,
        "unmatchedReason": reason,
        "pay": wage or 0,
        "scale": None,
        "incentivePerHour": blank_num(job.get("shiftDifferential")) or 0,
        "incentiveNote": "",
        "totalHourly": wage or 0,
        "requested": job.get("workersNeeded") if isinstance(job.get("workersNeeded"), int) else 0,
        "filled": 0,
        "openSlots": job.get("workersNeeded") if isinstance(job.get("workersNeeded"), int) else 0,
        "dispatchType": "",
        "schedule": job.get("schedule") or "",
        "shift": job.get("shift") or "",
        "reportTime": "",
        "startDate": job.get("startDate") or "",
        "contract": "",
        "drugFree": False,
        "qualifications": job.get("projectDescription") or "",
        "reportInstructions": job.get("applicationInstructions") or "",
        "foreman": "",
        "nationwide": True,
        "originatingLocal": str(job.get("originatingLocal") or ("UA National Manpower" if national_posting(job) else "")),
        "jurisdictionLocal": str(job.get("jurisdictionLocal") or ""),
        "otRate": blank_num(job.get("otRate")),
        "dtRate": blank_num(job.get("dtRate")),
        "perDiem": blank_num(job.get("perDiem")),
        "perDiemPeriod": job.get("perDiemPeriod") or "",
        "lodging": job.get("lodging") or "",
        "travel": job.get("travel") or "",
        "bonuses": job.get("bonuses") or "",
        "weeklyHours": hours,
        "weekends": job.get("weekends") or "",
        "duration": job.get("duration") or "",
        "contact": job.get("contact") or "",
        "sourceUrls": job.get("sourceUrls") or [],
        "postingDate": job.get("postingDate") or "",
        "lastVerified": job.get("lastVerified") or "",
        "listingStatus": job.get("status") or "",
        "verification": job.get("verification") or "",
        "listedTotalCompensation": blank_num(job.get("listedTotalCompensation")),
    }


def leaf_urls(job):
    urls = set()
    for url in job.get("sourceUrls") or []:
        if not url:
            continue
        urls.add(url.rstrip("/").lower().replace("://www.", "://"))
    leaves = set()
    for url in urls:
        if any(other != url and other.startswith(url) for other in urls):
            continue
        leaves.add(url)
    return leaves


def separate_posting(previous, job):
    same_title = (previous.get("title") or "").strip().lower() == (job.get("title") or "").strip().lower()
    if same_title:
        return False
    previous_urls = leaf_urls(previous)
    job_urls = leaf_urls(job)
    def unnamed(item):
        return not any((item.get(field) or "").strip() for field in ("contractor", "project", "city"))
    if previous_urls & job_urls:
        return unnamed(previous) and unnamed(job)
    if previous_urls != job_urls and not (job_urls <= previous_urls or previous_urls <= job_urls):
        return True
    return unnamed(previous) and unnamed(job)


def national_posting(job):
    return any("ua.org/manpower-postings" in (url or "") for url in (job.get("sourceUrls") or []))


def manpower_table_copy(job):
    urls = [url or "" for url in (job.get("sourceUrls") or [])]
    if not urls or not any("ua.org/manpower-postings" in url for url in urls):
        return False
    return all("ua.org/" in url for url in urls)


def eligible(job):
    if job.get("status") != "active":
        return False
    if job.get("verification") not in ALLOWED:
        return False
    if not job.get("sourceUrls"):
        return False
    originating = str(job.get("originatingLocal") or "").strip()
    jurisdiction = str(job.get("jurisdictionLocal") or "").strip()
    if not (originating and jurisdiction):
        official_local = originating.isdigit() and job.get("verification") == "Officially Verified"
        official_national = national_posting(job) and job.get("verification") == "Officially Verified"
        if not (official_local or official_national):
            return False
    if originating == "469" and str(job.get("state") or "").upper() == "AZ":
        return False
    return True


def main():
    seen = {}
    seen_ids = set()
    active = []
    history = []
    locals_by_number = {}
    leads = []
    needed = []
    for name in REGIONS:
        packet = load(name)
        for local in packet.get("locals") or []:
            number = str(local.get("local") or "").strip()
            if number:
                locals_by_number[number] = local
        leads.extend(packet.get("unverifiedLeads") or [])
        needed.extend(packet.get("sourcesStillNeeded") or [])
        for job in packet.get("jobs") or []:
            if name != "manpower.json" and (
                manpower_table_copy(job)
                or (national_posting(job) and not str(job.get("originatingLocal") or "").strip())
            ):
                continue
            if job.get("status") in {"filled", "expired", "canceled"}:
                history.append(job)
                continue
            if not eligible(job):
                leads.append({
                    "contractor": job.get("contractor") or "",
                    "project": job.get("project") or "",
                    "city": job.get("city") or "",
                    "state": job.get("state") or "",
                    "sourceUrl": (job.get("sourceUrls") or [""])[0],
                    "reason": job.get("verification") or "missing source or local",
                })
                continue
            marker = key(job)
            job_id = job.get("id") or ""
            if job_id and job_id in seen_ids:
                continue
            if marker in seen and not separate_posting(seen[marker], job):
                continue
            if marker in seen:
                marker = marker + "|" + job_id
                if marker in seen:
                    continue
            seen[marker] = job
            if job_id:
                seen_ids.add(job_id)
            active.append(to_site(job))

    hall_keys = local_469_keys()
    active = [
        job for job in active
        if "|".join([
            job["employer"].lower(),
            job["site"].lower(),
            job["city"].lower(),
            job["state"].lower(),
            job["jobClass"].lower(),
        ]) not in hall_keys
    ]
    payload = {"updated": date.today().isoformat(), "jobs": active}
    text = json.dumps(payload, indent=2)
    (ROOT / "ua-jobs.json").write_text(text + "\n", encoding="utf-8")
    (ROOT / "ua-jobs.js").write_text("window.UA_JOBS = " + text + ";\n", encoding="utf-8")
    (ROOT / "ua-history.json").write_text(json.dumps({"jobs": history}, indent=2) + "\n", encoding="utf-8")
    (RESEARCH / "locals.json").write_text(
        json.dumps({"locals": list(locals_by_number.values())}, indent=2) + "\n",
        encoding="utf-8",
    )
    by_state = {}
    by_trade = {}
    by_project = {}
    for job in active:
        by_state[job["state"]] = by_state.get(job["state"], 0) + 1
        for trade in job["classifications"] or [job["jobClass"]]:
            by_trade[trade] = by_trade.get(trade, 0) + 1
        for tag in job["projectTags"]:
            by_project[tag] = by_project.get(tag, 0) + 1
    login_locals = [item["local"] for item in locals_by_number.values() if item.get("loginRequired")]
    contact_locals = [item["local"] for item in locals_by_number.values() if item.get("contactRequired")]
    print(f"locals researched: {len(locals_by_number)}")
    print(f"verified active jobs: {len(active)}")
    print(f"historical jobs: {len(history)}")
    print(f"unverified leads: {len(leads)}")
    print(f"sources still needed: {len(needed)}")
    print(f"login-restricted locals: {len(login_locals)}")
    print(f"contact-required locals: {len(contact_locals)}")
    print("by state:", json.dumps(dict(sorted(by_state.items()))))
    print("by trade:", json.dumps(dict(sorted(by_trade.items()))))
    print("by project:", json.dumps(dict(sorted(by_project.items()))))


if __name__ == "__main__":
    main()
