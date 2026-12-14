# Design Role Radar

A personal shortlist for design management and leadership roles that are remote from Oregon or located in Portland, Oregon. It prioritizes design systems, target companies, and Portland roles. The board links out to source listings and saves bookmarks in the current browser.

## Run

Use Python 3.10 or later. Run `python collect.py`, then `python -m http.server --directory site 8090` and visit `http://localhost:8090`. No packages or API keys are required for the built-in feeds.

The public site is deployed by the **Refresh and publish job radar** GitHub Actions workflow. It runs daily at 14:23 UTC (6:23 a.m. PST or 7:23 a.m. PDT), on relevant changes to main, and on manual dispatch. GitHub Pages uses GitHub Actions as its publishing source.

## Coverage

- Direct feeds include Airbnb, Pinterest, Anthropic (Claude), Calm, Nintendo, Coinbase, OpenAI, Discord, Perplexity, A24, Figma, Notion, Remotive and We Work Remotely. See `site/sources.json` for the full watchlist and source types. Attribution links to the original job board listing.
- Additional public web searches can feed `site/web-results.json`. The catalog identifies manual links and which sources were checked. LinkedIn and Indeed are available as remote and Portland search links. This collector does not scrape either board.
- Stale jobs from temporarily unavailable feeds are labeled and disappear after three days without verification. Public search results expire after two days without a fresh verification.
- Remote roles need explicit U.S., worldwide, Oregon, or North American eligibility in the recorded location. Oregon exclusions in a posting take precedence. Portland, Maine and hybrid-only listings outside Portland are excluded. Source postings are authoritative for state and timezone restrictions.

## Supplemental search format

`site/web-results.json` accepts a `sources` array with `id` (matching `site/sources.json`) and ISO timestamp `checked`, and a `jobs` array with `sourceId`, `title`, `company`, `location`, and HTTPS `url`. Optional `summary` and `posted` fields help classification and provenance. Record the verified work arrangement and eligibility in `location`, for example `Remote · United States` or `Hybrid · Portland, OR`. Use current posting URLs and record only checks that actually occurred.
