# Design Role Radar

A shortlist for design systems roles at any level, in any location, across design, engineering and adjacent functions. The same feed includes other design leadership roles that are remote from Oregon or based in Portland, Oregon. It includes a targeted employer watchlist and sorts every view newest first. The board links out to source listings and saves bookmarks in the current browser.

## Run

Use Python 3.10 or later. Run `python collect.py`, then `python -m http.server --directory site 8090` and visit `http://localhost:8090`. No packages or API keys are required for the built-in feeds.

The public site is deployed by the **Refresh and publish job radar** GitHub Actions workflow. It runs daily at 14:23 UTC (6:23 a.m. PST or 7:23 a.m. PDT), on relevant changes to main, and on manual dispatch. GitHub Pages uses GitHub Actions as its publishing source.

## Coverage

- See `site/sources.json` for the company watchlist, areas of interest and source types. `site/search-titles.json` lists the leadership titles targeted in both the collector and the daily public-web search. Listings link to the original job posting.
- The 20 ranked employers appear first in the source catalog. The **Top 20 employers** view filters to these companies without changing newest-first ordering. Roles are ordered by the verified posting date when available, otherwise by the first date the radar tracked the opening (`firstSeen`); rechecks preserve this date. For existing undated roles at migration, the last known verification date is used as the initial tracking date. The web search uses each company's `focus` for targeted queries and verifies the product or team when `product` is specified.
- Additional public web searches can feed `site/web-results.json`. Verified public web results from any catalog source join the main feed alongside direct postings. The catalog shows which sources were checked. LinkedIn and Indeed are available as remote and Portland search links. This collector does not scrape either board.
- Stale jobs from temporarily unavailable feeds are labeled and disappear after three days without verification. Public search results expire after two days without a fresh verification.
- Location filters restrict general design leadership roles. Design systems roles stay in the main feed regardless of location and are marked Other or unconfirmed when Portland or Oregon-eligible remote status cannot be verified. Remote eligibility comes from explicit posting information. Oregon exclusions in a posting take precedence. Portland, Maine and hybrid-only listings outside Portland are excluded. Source postings are authoritative for state and timezone restrictions.

## Supplemental search format

`site/web-results.json` accepts a `sources` array with `id` (matching `site/sources.json`) and ISO timestamp `checked`, and a `jobs` array with `sourceId`, `title`, `company`, `location`, and HTTPS `url`. Optional `summary` and `posted` fields help classification and provenance. Use `posted` only for a verified original publication date (ISO YYYY-MM-DD); omit it when unknown, not the date of today's check. Record the verified work arrangement and eligibility in `location`, for example `Remote · United States` or `Hybrid · Portland, OR`. Use current posting URLs and record only checks that actually occurred.
