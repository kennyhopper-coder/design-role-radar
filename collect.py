"""Refresh the static board from public ATS feeds and explicitly verified web results."""
import concurrent.futures
import datetime as dt
import hashlib
from email.utils import parsedate_to_datetime
import html
import json
import re
import urllib.request
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree

SITE = Path(__file__).resolve().parent / "site"
SOURCES = json.loads((SITE / "sources.json").read_text())
TITLE = re.compile(
    r"\b(?:head|director|manager|vp|vice president)\b.{0,46}\b(?:design(?:er)?s?|ux|user experience)\b"
    r"|\b(?:design(?:er)?s?|ux|user experience)\b.{0,34}\b(?:director|manager|leadership|vp|vice president)\b",
    re.I,
)
UNRELATED = re.compile(
    r"\b(?:design program manager|design project manager|design operations|design verification|"
    r"design engineering|graphic design manager|interior design|instructional design|"
    r"organizational design|chip design|design and construction|design & construction|"
    r"manager of design projects|technical program manager|product manager|product management)\b",
    re.I,
)
PORTLAND = re.compile(r"\bPortland,?\s*(?:OR\b|Oregon\b)|\bPortland\s+metro\b", re.I)
REMOTE_US = re.compile(
    r"\b(?:United States|U\.?S\.?A?\b|US Only|North America|Worldwide|Anywhere|Oregon|"
    r"West Coast|Pacific time|Americas)\b", re.I
)
EXCLUSION = re.compile(
    r"(?:exclud(?:e[sd]?|ing)|except(?: for)?|not eligible in|cannot hire in|not hire in)"
    r"[^.\n]{0,160}\bOregon\b", re.I
)
TOPICS = {
    "Design systems": r"design systems?|design tokens|component librar",
    "Product & UX": r"product design|user experience|\bux\b|experience design|interaction design",
    "Music & instruments": r"\b(?:music|audio|musicians?|synthesizers?|sound design|roland|bandcamp|spotify)\b",
    "Mental health & wellness": r"mental health|wellness|wellbeing|meditation|headspace|therapy",
    "Art & creativity": r"creative tools|illustration|visual arts|art direction|creator tools|creative software",
    "Lifestyle & commerce": r"e.?commerce|retail|lifestyle|marketplace|consumer products|outdoor",
}


def request(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Design Role Radar/1.0"})
    with urllib.request.urlopen(req, timeout=22) as response:
        data = response.read(12_000_001)
    if len(data) > 12_000_000:
        raise ValueError("Response exceeded the size limit")
    return data


def plain(value):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value or "")).split())


def canonical(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return ""
    query = [(k, v) for k, v in parse_qsl(parts.query) if
             k.lower() not in {"gh_src", "source", "ref", "trackingid", "trk"} and not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), urlencode(query), ""))


def work_mode(location, description):
    if PORTLAND.search(location):
        return "Portland"
    if re.search(r"\b(?:hybrid|on[ -]?site|in[ -]office)\b", location, re.I) or EXCLUSION.search(description):
        return ""
    if not re.search(r"\bremote\b", location, re.I):
        return ""
    return "Remote" if REMOTE_US.search(location) else ""


def make_job(source, title, company, location, url, description, now, posted=""):
    title, company, location = map(plain, (title, company, location))
    if not title or not company or not TITLE.search(title) or UNRELATED.search(title):
        return None
    desc = plain(description)
    url, mode = canonical(url), work_mode(location, desc)
    if not url or not mode:
        return None
    byline = re.sub(r"\s*\(Claude\)$", "", company, flags=re.I)
    watched = source.get("watch", False) or any(
        item.get("watch") and byline.casefold() in {item["name"].casefold(), "anthropic" if item["id"] == "anthropic" else ""}
        for item in SOURCES
    )
    topics = [label for label, pattern in TOPICS.items() if re.search(pattern, f"{title} {company} {desc}", re.I)]
    if not topics:
        topics = ["Design leadership"]
    return {
        "id": hashlib.sha256(url.encode()).hexdigest()[:18], "title": title, "company": company,
        "location": location, "mode": mode, "url": url, "source": source["name"],
        "sourceId": source["id"], "watch": watched, "topics": topics,
        "score": 4 * watched + 5 * ("Design systems" in topics) + 2 * (mode == "Portland") + min(3, len(topics)),
        "verified": now, "posted": posted[:10],
    }


def postings(source):
    kind = source["kind"]
    if kind == "greenhouse":
        data = json.loads(request(f"https://boards-api.greenhouse.io/v1/boards/{source['board']}/jobs?content=true"))
        for item in data["jobs"]:
            yield item["title"], source["name"], item["location"]["name"], item["absolute_url"], item.get("content", ""), ""
    elif kind == "ashby":
        data = json.loads(request(f"https://api.ashbyhq.com/posting-api/job-board/{source['board']}"))
        for item in data["jobs"]:
            if not item.get("isListed", True):
                continue
            mode = item.get("workplaceType") or ""
            locations = [item["location"], *[x["location"] for x in item.get("secondaryLocations", [])]]
            where = " · ".join(filter(None, [mode, *locations]))
            yield item["title"], source["name"], where, item["jobUrl"], item.get("descriptionPlain", ""), item.get("publishedAt", "")
    elif kind == "remotive":
        data = json.loads(request("https://remotive.com/api/remote-jobs?category=design"))
        for item in data["jobs"]:
            region = item.get("candidate_required_location", "")
            yield item["title"], item["company_name"], f"Remote · {region}", item["url"], item.get("description", ""), item.get("publication_date", "")
    elif kind == "rss":
        root = ElementTree.fromstring(request("https://weworkremotely.com/categories/remote-design-jobs.rss"))
        channel = root.find("channel")
        if channel is None:
            raise ValueError("RSS channel missing")
        for item in channel.findall("item"):
            title = item.findtext("title") or ""
            company, sep, title = title.partition(": ")
            region = item.findtext("region") or ""
            expires = item.findtext("expires_at")
            if expires and parsedate_to_datetime(expires) <= dt.datetime.now(dt.timezone.utc):
                continue
            published = item.findtext("pubDate")
            posted = parsedate_to_datetime(published).date().isoformat() if published else ""
            if sep and region:
                yield title, company, f"Remote · {region}", item.findtext("link") or "", item.findtext("description") or "", posted


def refresh_source(source, previous, now):
    try:
        jobs = [job for row in postings(source)
                if (job := make_job(source, *row[:-1], now=now, posted=row[-1]))]
    except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError) as exc:
        print(f"{source['name']}: {exc}")
        threshold = dt.datetime.fromisoformat(now) - dt.timedelta(days=3)
        jobs = [dict(job, stale=True) for job in previous
                if job["sourceId"] == source["id"] and dt.datetime.fromisoformat(job["verified"]) >= threshold]
        return jobs, {"state": "unavailable", "count": len(jobs)}
    print(f"{source['name']}: {len(jobs)} eligible openings")
    return jobs, {"state": "checked", "count": len(jobs), "checked": now}


def main():
    target = SITE / "jobs.json"
    previous = json.loads(target.read_text()).get("jobs", []) if target.exists() else []
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    automatic = [source for source in SOURCES if source["kind"] != "web"]
    statuses, matches = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for source, (jobs, status) in zip(automatic, pool.map(lambda source: refresh_source(source, previous, now), automatic)):
            statuses[source["id"]] = status
            matches.extend(jobs)
    # Backup listings are validated by a separate, dated public-web search.
    supplemental = SITE / "web-results.json"
    if supplemental.exists():
        snapshot = json.loads(supplemental.read_text())
        cutoff = dt.datetime.fromisoformat(now) - dt.timedelta(days=2)
        for item in snapshot.get("sources", []):
            if item["id"] in {source["id"] for source in SOURCES if source["kind"] == "web"} and dt.datetime.fromisoformat(item["checked"]) >= cutoff:
                statuses[item["id"]] = {"state": "web checked", "checked": item["checked"], "count": 0}
        by_id = {source["id"]: source for source in SOURCES}
        for item in snapshot.get("jobs", []):
            source = by_id.get(item["sourceId"])
            if source and source["id"] in statuses and statuses[source["id"]]["state"] == "web checked":
                verified = statuses[source["id"]]["checked"]
                job = make_job(source, item["title"], item["company"], item["location"], item["url"], item.get("summary", ""), verified, item.get("posted", ""))
                if job:
                    statuses[source["id"]]["count"] += 1
                    matches.append(job)
    def preference(job):
        return (bool(job.get("stale")), SOURCES_BY_ID[job["sourceId"]]["kind"] in {"rss", "remotive"}, -job["score"])
    unique, signatures = {}, set()
    for job in sorted(matches, key=preference):
        key = tuple(re.sub(r"[^a-z0-9]", "", job[k].casefold()).removesuffix("claude") for k in ("company", "title"))
        if job["id"] not in unique and key not in signatures:
            unique[job["id"]] = job
            signatures.add(key)
    output = {"updated": now, "sources": statuses, "jobs": sorted(unique.values(), key=lambda j: (-j["score"], j["company"], j["title"]))}
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(target)


SOURCES_BY_ID = {source["id"]: source for source in SOURCES}
if __name__ == "__main__":
    main()
