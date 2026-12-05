# Sources

Catalogue of the 20+ collectors currently shipping in `jobtrawl/collectors/`.
Useful when debugging an existing collector or wiring up a new one.

Access legend: **API** = public JSON · **RSS** = feed · **SCRAPE** = HTML
parse · **LIB** = third-party wrapper.

## Tier 1 — global remote aggregators

| Source            | Access | Endpoint                                                                | Auth | Notes                                                                          |
| ----------------- | ------ | ----------------------------------------------------------------------- | ---- | ------------------------------------------------------------------------------ |
| Hacker News       | API    | `hn.algolia.com/api/v1/search?query=who is hiring&tags=story` → comments | no   | Founder-posted, often not on LinkedIn. Plain-text comments — parsed per row.   |
| RemoteOK          | API    | `remoteok.com/api`                                                      | no   | First element is a legend stub — skip it.                                      |
| Remotive          | API    | `remotive.com/api/remote-jobs?category=software-dev`                    | no   | Category + keyword filters.                                                    |
| Himalayas         | API    | `himalayas.app/api`                                                     | no   | Filters by country, seniority, time-zone — handy for EU-remote.                |
| Jobicy            | API    | `jobicy.com/api/v2/remote-jobs`                                         | no   | Industry + geo + tag filters.                                                  |
| Arbeitnow         | API    | `arbeitnow.com/api/job-board-api`                                       | no   | EU-leaning, remote-tagged.                                                     |
| We Work Remotely  | RSS    | `weworkremotely.com/categories/remote-programming-jobs.rss`             | no   | One feed per category. Configurable in `config.yaml > limits.wwr_feeds`.       |
| Workable search   | API    | `jobs.workable.com/api/v1/jobs?query=&workplace=remote&location=`       | no   | Every company on Workable. One query per `remote.keywords`; `remote.country` narrows it. |
| Jobgether         | API    | `jobgether.com/api/v1/jobs?keyword=&remoteType=full-remote&locations=` | no   | Remote-only aggregator; each job lists the countries it hires from.            |
| Arc.dev           | HTML   | listing pages, embedded Next.js data                                    | no   | Remote dev jobs with required countries and time zones.                        |
| Working Nomads    | API    | `workingnomads.com/jobsapi/_search?q=category_name:Development`         | no   | Elasticsearch behind the site; `locations` says who may apply.                 |
| 4 Day Week        | API    | `4dayweek.io/api/v2/jobs?category=engineering&work_arrangement=remote`  | no   | Four-day-week employers; `remote.country` filters server-side.                 |
| RemoteYeah        | RSS    | `remoteyeah.com` RSS feed                                               | no   | Locations, skills and seniority parsed from the item body.                     |
| Jobspresso        | RSS    | `jobspresso.co` job feed                                                | no   | Small, hand-curated; mixed roles, `filter.dev_only` drops non-dev ones.        |

## Tier 2 — ATS boards (per company)

All return JSON without auth. Configure the company list in
`config/config.yaml > ats`, or generate it with `jobtrawl ats import`, which
resolves company lists (remoteintech/remote-jobs, or your own file) through
their careers URLs and [Stapply](https://storage.stapply.ai/jobs/v1/companies.csv)'s
public index of ATS boards.

| Source     | Endpoint                                                                       | Notes                                                |
| ---------- | ------------------------------------------------------------------------------ | ---------------------------------------------------- |
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`                 | Most widely-used ATS for mid-size companies.         |
| Lever      | `api.lever.co/v0/postings/{company}?mode=json`                                 | Filters: team, department, location, level.          |
| Ashby      | `api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true`         | Cleanest salary data; popular with early startups.   |

## Tier 3 — ATS aggregator

| Source            | Access | Notes                                                                          |
| ----------------- | ------ | ------------------------------------------------------------------------------ |

## Tier 4 — regional boards

Reverse-engineered closed APIs — same JSON the site's own frontend calls.

| Source         | Region        | Notes                                                                                    |
| -------------- | ------------- | ---------------------------------------------------------------------------------------- |
| JustJoin.it    | Poland        | Group One backend. Pagination is `from` + `itemsCount`, not a cursor.                    |
| RocketJobs     | Poland        | Shares the JustJoin / Group One backend.                                                 |
| NoFluffJobs    | Poland        | Public JSON.                                                                             |
| Bulldogjob     | Poland        | Remote listing pages (embedded Next.js data) + JobPosting JSON-LD per job.               |
| TheProtocol    | Poland        | CSRF double-submit: GET `/csrf-token` sets `XSRF-TOKEN` cookie, then mirror it as a header. |
| WTTJ           | EU (FR-heavy) | Algolia index — direct query with embedded API key.                                      |
| StepStone      | DACH          | Server-rendered HTML with embedded JSON. **Drop `br` from `Accept-Encoding`** — `httpx` does not decode Brotli. |
| JobTech        | Sweden        | Platsbanken open API (`jobsearch.api.jobtechdev.se`). Local-only postings.                |

## Tier 4½ — vibe-coding / agentic-AI boards

A new genre of board emerged in 2025–2026 around AI-assisted development.

| Source            | Access | Notes                                                                                |
| ----------------- | ------ | ------------------------------------------------------------------------------------ |
| RemoteVibe        | API    | `remotevibecodingjobs.com/api/jobs`. Open JSON. ~1900 listings, but ~99% are re-aggregates of LinkedIn / Google for Jobs / Greenhouse / Jobicy. Exposes upstream `source` per row → we tag it as `via:<source>` and let the dedup_hash collapse cross-board duplicates. |
| VibeHackers       | API    | `vibehackers.io/api/jobs`. Open JSON. ~1340 listings. Indeed-scrape across 6 countries (US, IN, DE, CA, GB, AU) with "vibe coding" (and a few adjacent terms) as the search query. Each row includes an LLM-generated `aiSummary.short_description` — we prepend it to the description so heuristic scoring sees the AI angle. Loose Indeed matching → dev_only filter drops ~50%. |
| Hirify            | API    | `api.hirify.me/api/vacancies?search=`. Open JSON, RU + EN aggregator (~99K listings). We query ~10 AI-coding keywords per run and fetch each hit's detail. |

## Tier 5 — width via wrappers

| Source            | Access | Notes                                                                                |
| ----------------- | ------ | ------------------------------------------------------------------------------------ |
| JobSpy            | LIB    | `python-jobspy`. Indeed / LinkedIn / Glassdoor / Google in one call. Configure searches in `config.yaml > jobspy.searches`. LinkedIn rate-limits to ~10 pages/IP. |

## Curated streams

| Source            | Access | Notes                                                                                |
| ----------------- | ------ | ------------------------------------------------------------------------------------ |
| Telegram channels | SCRAPE | Public channels via the web preview. Configure handles in `config/telegram_channels.txt` — one per line, comments with `#`. |

## Adding a new source

1. Subclass `BaseCollector` in `jobtrawl/collectors/your_source.py`.
2. Implement `collect(self, config) -> list[NormalizedJob]`.
3. Register it in `COLLECTORS` (`jobtrawl/pipeline.py`) and add a `sources.your_source: true` toggle to your `config/config.yaml` and `config/config.example.yaml`.

The base class handles error isolation (a thrown exception inside your
`collect()` returns `[]` and logs — it won't abort the run) and HTTP retries
via `tenacity`. You only own the source-specific shape.
