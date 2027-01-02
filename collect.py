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
SEARCH_TITLES = json.loads((SITE / "search-titles.json").read_text())
TARGET_TITLES = re.compile(
    r"^(?:" + "|".join(re.escape(title).replace(r"\ of\ ", r"(?:\s+of\s+|[,\s:/–—-]+)") for title in SEARCH_TITLES)
    + r")\b",
    re.I,
)
DESIGN_ENGINEERING_TITLE = re.compile(r"^director(?:\s+of\s+|[,\s:/–—-]+)design engineering\b", re.I)
TITLE = re.compile(
    r"\b(?:head|director|manager|vp|vice president)\b.{0,46}\b(?:design(?:er)?s?|ux|user experience)\b"
    r"|\b(?:design(?:er)?s?|ux|user experience)\b.{0,34}\b(?:director|manager|leadership|vp|vice president)\b",
    re.I,
)
UNRELATED = re.compile(
    r"\b(?:design program manager|design project manager|design operations|design verification|"
    r"design engineering|graphic design manager|interior design|instructional design|"
    r"organizational design|chip design|design and construction|design & construction|"
    r"manager of design projects|technical program manager|product marketing manager|product manager|product management)\b",
    re.I,
)
SYSTEM_TITLE = re.compile(r"\b(?:design[- ]systems?|component librar(?:y|ies)|design tokens?|pattern librar(?:y|ies))\b", re.I)
SYSTEM_SUBJECT = r"(?:design[- ]systems?|component librar(?:y|ies)|design tokens?|pattern librar(?:y|ies))"
SYSTEM_RESPONSIBILITIES = re.compile(
    r"\b(?:own|lead|steward|architect|build|maintain|evolve|define|scale|govern|develop|operate|manage|drive)"
    r"(?:s|ing|ed)?\s+(?:and (?:extend|maintain|evolve|contribute to)\s+)?"
    r"(?:(?:our|the|a|an|their|reusable|shared|existing|company-wide|web|brand|internal|"
    r"product|global|core|implementation of)\s+){0,6}" + SYSTEM_SUBJECT
    + r"\b|\b(?:steward|owner|lead) of [^.!?]{0,70}\bsystem\b",
    re.I,
)
SYSTEM_RELATED_TITLE = re.compile(r"\b(?:design(?:er|ers)?|front[- ]?end|ui|ux|product manager|product management)\b", re.I)
REMOTE_DESCRIPTION = re.compile(r"\bremotely\s+(?:in|from|within)\s+(?:the\s+)?(?:United States|U\.S\.|US\b)", re.I)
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
        data = response.read(32_000_001)
    if len(data) > 32_000_000:
        raise ValueError("Response exceeded the size limit")
    return data


def plain(value):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(value or "")).split())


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
    listed_remote = re.search(r"\bremote\b", location, re.I) and REMOTE_US.search(location)
    return "Remote" if listed_remote or REMOTE_DESCRIPTION.search(description) else ""


def make_job(source, title, company, location, url, description, now, posted=""):
    title, company, location = map(plain, (title, company, location))
    desc = plain(description)
    systems = bool(SYSTEM_TITLE.search(title) or (
        SYSTEM_RELATED_TITLE.search(title) and re.search(SYSTEM_SUBJECT, desc, re.I)
        and SYSTEM_RESPONSIBILITIES.search(desc)
    ))
    target_title = TARGET_TITLES.search(title)
    leadership_title = DESIGN_ENGINEERING_TITLE.sub("", title, count=1) if target_title else title
    leadership = (target_title or TITLE.search(title)) and not UNRELATED.search(leadership_title)
    url, mode = canonical(url), work_mode(location, desc)
    if not title or not company or not url or not (systems or (leadership and mode)):
        return None
    byline = re.sub(r"\s*\(Claude\)$", "", company, flags=re.I)
    watched = source.get("watch", False) or any(
        item.get("watch") and byline.casefold() in {item["name"].casefold(), "anthropic" if item["id"] == "anthropic" else ""}
        for item in SOURCES
    )
    topics = [label for label, pattern in TOPICS.items() if re.search(pattern, f"{title} {company} {desc}", re.I)]
    if systems and "Design systems" not in topics:
        topics.insert(0, "Design systems")
    elif not systems and "Design systems" in topics:
        topics.remove("Design systems")
    if not topics:
        topics = ["Design leadership"]
    return {
        "id": hashlib.sha256(url.encode()).hexdigest()[:18], "title": title, "company": company,
        "location": location or "Location unconfirmed", "mode": mode or "Other", "url": url, "source": source["name"],
        "sourceId": source["id"], "watch": watched, "topics": topics,
        "score": 4 * watched + 14 * systems + 2 * (mode == "Portland") + min(3, len(topics)),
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


def valid_date(value):
    """Return an ISO calendar date, or an empty string if no date is known."""
    try:
        return dt.date.fromisoformat((value or "")[:10]).isoformat()
    except (TypeError, ValueError):
        return ""


def with_recency(job, prior, now):
    """Preserve the first observed date and any verified posting date across scans."""
    job["firstSeen"] = prior.get("firstSeen") or prior.get("verified") or now
    job["posted"] = valid_date(job.get("posted")) or valid_date(prior.get("posted"))
    return job


def display_order(job):
    # Do not use verification time: rechecking an old opening must not make it new.
    day = valid_date(job.get("posted")) or valid_date(job.get("firstSeen"))
    ordinal = dt.date.fromisoformat(day).toordinal() if day else 0
    return (-ordinal, job["company"].casefold(), job["title"].casefold(), job["id"])


def main():
    target = SITE / "jobs.json"
    previous = json.loads(target.read_text()).get("jobs", []) if target.exists() else []
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    previous_by_id = {job["id"]: job for job in previous}
    automatic = [source for source in SOURCES if source["kind"] != "web"]
    statuses, matches = {}, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for source, (jobs, status) in zip(automatic, pool.map(lambda source: refresh_source(source, previous, now), automatic)):
            statuses[source["id"]] = status
            matches.extend(jobs)
    # Merge independently verified web results into the same candidate list as feeds.
    supplemental = SITE / "web-results.json"
    if supplemental.exists():
        snapshot = json.loads(supplemental.read_text())
        cutoff = dt.datetime.fromisoformat(now) - dt.timedelta(days=2)
        by_id = {source["id"]: source for source in SOURCES}
        web_checks = {
            item["id"]: item["checked"] for item in snapshot.get("sources", [])
            if item["id"] in by_id and dt.datetime.fromisoformat(item["checked"]) >= cutoff
        }
        for source_id, checked in web_checks.items():
            if statuses.get(source_id, {}).get("state") != "checked":
                statuses[source_id] = {"state": "web checked", "checked": checked, "count": 0}
        for item in snapshot.get("jobs", []):
            source_id = item["sourceId"]
            if source_id not in web_checks:
                continue
            job = make_job(by_id[source_id], item["title"], item["company"], item["location"], item["url"],
                           item.get("summary", ""), web_checks[source_id], item.get("posted", ""))
            if job:
                job["webVerified"] = True
                if statuses[source_id]["state"] == "web checked":
                    statuses[source_id]["count"] += 1
                matches.append(job)

    def preference(job):
        return (bool(job.get("stale")), bool(job.get("webVerified")), SOURCES_BY_ID[job["sourceId"]]["kind"] in {"rss", "remotive"}, -job["score"])
    unique, signatures = {}, set()
    for job in sorted(matches, key=preference):
        key = tuple(re.sub(r"[^a-z0-9]", "", job[k].casefold()).removesuffix("claude") for k in ("company", "title"))
        if job["mode"] == "Other":
            key += (job["location"].casefold(),)
        if job["id"] in unique:
            # Direct feeds may omit publication dates; keep a verified web date.
            if not valid_date(unique[job["id"]].get("posted")):
                unique[job["id"]]["posted"] = valid_date(job.get("posted"))
        elif key not in signatures:
            unique[job["id"]] = job
            signatures.add(key)
    for job in unique.values():
        with_recency(job, previous_by_id.get(job["id"], {}), now)
        rank = SOURCES_BY_ID[job["sourceId"]].get("priorityRank")
        if rank is None:
            company = re.sub(r"\s*\(Claude\)$", "", job["company"], flags=re.I).casefold()
            rank = PRIORITY_BY_COMPANY.get(company)
        if rank is not None:
            job["priorityRank"] = rank
            job["watch"] = True

    output = {"updated": now, "sources": statuses, "jobs": sorted(unique.values(), key=display_order)}
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(target)


SOURCES_BY_ID = {source["id"]: source for source in SOURCES}
PRIORITY_BY_COMPANY = {
    re.sub(r"\s*\(Claude\)$", "", source["name"], flags=re.I).casefold(): source["priorityRank"]
    for source in SOURCES if "priorityRank" in source
}
if __name__ == "__main__":
    main()
