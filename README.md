# jobtrawl: self-hosted remote job aggregator and scraper

**Find remote developer jobs without opening thirty tabs.** jobtrawl collects postings from remote job boards, regional boards and company career pages, drops duplicates and noise, and keeps one SQLite table you can browse, filter, diff and subscribe to. See it running at [agenticjobs.dev](https://agenticjobs.dev).

![Jobs list filtered to fully remote roles](docs/screenshots/jobs.webp)

- **28 sources** out of the box: remote boards (RemoteOK, Remotive, We Work Remotely, Himalayas, Working Nomads, Jobgether, Workable…), regional boards in Poland, Germany, Sweden and France, Hacker News "Who is hiring", Telegram channels, and LinkedIn / Indeed / Glassdoor through JobSpy.
- **Company career pages** on 11 ATS platforms (Greenhouse, Lever, Ashby, Workable, Workday…). Import a list of remote-first companies in one command and follow every open role they post.
- **One row per job.** A listing cross-posted to five boards is stored once.
- **Only what matters.** Non-developer roles, stale postings and languages you don't read are dropped before anything is fetched in full.
- **Skills, not categories.** Every job gets the technologies it names (Python, Kubernetes, React…) detected from its title, tags and description, so you can filter by stack (`skill=` in the JSON API and MCP).
- **Know what changed.** Every run records what is new, what disappeared and what was closed or reposted, and flags likely ghost jobs.
- **Read it anywhere:** web UI, CLI, RSS, JSON API, MCP server for AI agents, or Python.

## Contents

- [Quick start](#quick-start)
- [Set it up for your search](#set-it-up-for-your-search)
- [Sources](#sources)
- [Follow companies directly](#follow-companies-directly)
- [Reading the results](#reading-the-results)
- [Ghost jobs](#ghost-jobs)
- [More](#more): scoring, Telegram push, proxy, adding a source

## Quick start

### Docker

```bash
docker build -t jobtrawl .
docker run --rm -v jobtrawl:/data jobtrawl collect          # one run
docker run -d -p 8787:8787 -v jobtrawl:/data jobtrawl       # web UI on http://localhost:8787
```

Or start both at once: `docker compose up -d` runs the web UI and a collector that refreshes every 6 hours into the same volume.

The image uses `config/config.example.yaml`. To use your own config, mount it: `-v ./config/config.yaml:/app/config/config.yaml:ro`. Add JobSpy (LinkedIn, Indeed, Glassdoor) with `--build-arg EXTRAS=jobspy`.

### pip

```bash
git clone https://github.com/agentfirsthq/jobtrawl && cd jobtrawl
python -m venv .venv && . .venv/bin/activate
pip install -e .                 # extra: [jobspy] LinkedIn / Indeed / Glassdoor
cp config/config.example.yaml config/config.yaml
jobtrawl collect
jobtrawl serve                   # http://127.0.0.1:8787
```

Jobs go to `./data/jobs.db`. Change it with `--db` or `DB_PATH`.

A run prints one line per source, so a broken board is visible immediately:

```text
$ jobtrawl collect
  remoteok         99 jobs  1.1s
  hirify           89 jobs  9.7s
  ats              7954 jobs (1 warnings)  94.6s
  justjoin         200 jobs  0.8s
  vibehackers      1500 jobs  21.9s
  workable_search  640 jobs  17.0s
  …
run 5: seen 11336, new 1072, gone 53, reposts 0
```

## Set it up for your search

Everything lives in `config/config.yaml`. The parts you will want to change:

```yaml
remote:
  country: Poland                 # where you can legally work; empty = every remote job
  keywords: [software engineer, developer, machine learning]

filter:
  dev_only: true                  # drop designers, sales, HR, recruiters…
  max_age_days: 30                # drop older postings and prune them from the database (ATS boards: open postings are kept)
  keep_languages: [en]            # ISO 639-1 codes; [] keeps every language

sources:
  remoteok: true
  justjoin: true                  # Polish boards; turn off the regions you don't need
  jobspy: false                   # needs the [jobspy] extra
  # …one switch per source

ats_files: [config/ats_boards.yaml]   # company boards from `jobtrawl ats import`
```

`remote.country` and `remote.keywords` go to the boards that can filter on the server (Workable, Jobgether, Himalayas and others), so they return jobs open to your country instead of US-only roles. Every job also gets a detected `country`, `remote_type` (`fully_remote`, `hybrid`, `onsite`) and a `us_only` flag, so you can filter the rest after collection.

`limits.*` caps how many jobs each source returns per run. Telegram channels are listed in `config/telegram_channels.txt`. Secrets (bot tokens, LLM keys) go in `.env`; see [.env.example](.env.example).

## Sources

| Kind | Sources |
|---|---|
| Remote boards | RemoteOK, Remotive, We Work Remotely, Himalayas, Jobicy, Working Nomads, Remote Yeah, Jobspresso, 4 Day Week, Arc, Jobgether, Workable search, Arbeitnow |
| AI and agentic roles | RemoteVibe, VibeHackers, Hirify |
| Regional | Poland: Just Join IT, RocketJobs, No Fluff Jobs, Bulldogjob, theprotocol · Germany: StepStone · Sweden: JobTech · France and Europe: Welcome to the Jungle |
| Communities | Hacker News "Who is hiring", Telegram channels |
| Big boards | LinkedIn, Indeed, Glassdoor, Google Jobs through [JobSpy](https://github.com/speedyapply/JobSpy) (optional) |
| Company career pages | Greenhouse, Lever, Ashby, Workable, Recruitee, Personio, Teamtailor, Breezy, Rippling, SmartRecruiters, Workday |

Endpoints, auth and quirks of each one are in [docs/sources.md](docs/sources.md).

## Follow companies directly

Job boards show a slice of the market. Company career pages show every open role, and they say when a role closes. jobtrawl reads the public job APIs behind 11 ATS platforms.

### Import a list of companies

```bash
jobtrawl ats import remoteintech --region worldwide,europe   # remote-first companies from remoteintech/remote-jobs
jobtrawl ats import my_companies.txt                          # one careers URL or company name per line
```

```text
$ jobtrawl ats import remoteintech
368 companies -> 188 boards, 217 unresolved
118 boards have open jobs
wrote config/ats_boards.yaml; list it under `ats_files:` in config.yaml
```

A company resolves from its careers URL when that URL is on a supported ATS, and otherwise by name against [Stapply](https://stapply.ai)'s public index of ATS boards (`--no-index` skips the index). Boards with no open jobs are dropped (`--no-verify` keeps them). `--unresolved file.txt` writes the companies nothing matched. A name match can point at a different company with the same name, so read the file before you follow it.

### Add boards by hand

```yaml
ats:
  greenhouse: [anthropic, vercel]
  ashby: [openai]
  smartrecruiters:
    - {board: BoschGroup, search: software engineer}   # narrow a big board
  workday:
    - https://salesforce.wd12.myworkdayjobs.com/External_Career_Site
```

| Platform | Board value |
|---|---|
| Greenhouse, Lever, Ashby, Workable, Recruitee, Personio, Breezy, Rippling | company slug from the careers URL |
| Teamtailor | slug, or a custom career domain such as `careers.example.com` |
| SmartRecruiters | company id, optionally with `search` |
| Workday | the career site URL |

Don't know the slug? `jobtrawl ats find "Hugging Face"` tries every platform. `jobtrawl ats verify` checks every configured board. One failing board is logged and the rest go on. Paged boards (SmartRecruiters, Workday) stop at `limits.ats_max_per_board`.

## Reading the results

### Web UI

`jobtrawl serve` opens a web UI on port 8787: search, filters by country, remote mode, source and age, the job page, source health and an RSS link. Filters live in the URL, so a filtered view can be bookmarked.

| Job page | Source health |
|---|---|
| ![Job page with salary, dates and description](docs/screenshots/job.webp) | ![Latest run: new and gone jobs, then status per source](docs/screenshots/health.webp) |

The job page shows salary, when the posting was first and last seen, and its ghost signals. The health page shows how many jobs each source returned over the last runs, the last error, and what changed in the latest run.

### CLI

| Command | What it does |
|---|---|
| `jobtrawl collect` | Run the enabled sources and store new jobs. `--notify` pushes new jobs to Telegram. |
| `jobtrawl diff` | Jobs new in the latest run and jobs that disappeared. `--run N` for an older run, `--json` for scripts. |
| `jobtrawl export --format csv --out jobs.csv` | Export with filters: `--q`, `--country DE`, `--remote fully_remote`, `--source`, `--days`, `--new-only`, `--hide-ghost`. |
| `jobtrawl rss --days 3 --out feed.xml` | RSS of newly seen jobs, with the same filters. |
| `jobtrawl health` | Status of each source over the last 10 runs. `--strict` exits 1 if any source is not ok, for cron. |
| `jobtrawl check-live` | Open stored posting pages and mark the ones that say they are closed. |
| `jobtrawl ats import \| find \| verify` | Manage company boards, see above. |
| `jobtrawl score` | Score jobs against your profile, see [Scoring](#scoring). |
| `jobtrawl serve` | Web UI, JSON API and RSS. |
| `jobtrawl mcp` | MCP server over stdio. |

```text
$ jobtrawl health
source           status     last typical  history / last error
ats              degraded   7954    3193  workday/https://basecamp.wd1.myworkdayjobs.com/ECMC: _RateLimited: 429 …
bulldogjob       ok          150     150  0 0 150
hirify           ok           89      89  89
justjoin         ok          200     200  200 200 200
…
```

### RSS

`/feed.xml` on the server takes the same filters as the UI: `http://localhost:8787/feed.xml?q=python&country=Germany&remote=fully_remote`. Point a feed reader at it and new matches arrive on their own.

### JSON API

- `GET /api/jobs?q=&country=&remote=&source=&skill=&days=&hide_ghost=1&sort=new|score&limit=&offset=`
- `GET /api/jobs/<id>`
- `GET /api/stats`, `GET /api/health`, `GET /api/diff?run=`

### MCP

Let an AI agent search your job database:

```bash
pip install -e .
claude mcp add jobtrawl -- jobtrawl --db /path/to/jobs.db mcp
```

Tools: `search_jobs`, `get_job`, `new_jobs` (the diff of a run), `source_health`, `stats`.

### Python

No config file needed:

```python
from jobtrawl import collect, sources

jobs = collect(
    ["remoteok", "remotive", "hn"],
    ats={"greenhouse": ["anthropic"], "ashby": ["openai"]},
    keep_languages=["en"],
    max_age_days=14,
)
for job in jobs:
    print(job.title, job.company, job.country, job.url)

sources()  # every collector name
```

`collect()` returns the jobs new to `db_path`. With the default `":memory:"` that is everything that passes the filters; with a file path, only what is new since the last call. Other parameters: `dev_only`, `proxy`, and `config` (any `config.yaml` setting as a dict).

## Ghost jobs

Some postings stay up long after the role is filled, or get reposted to look fresh. jobtrawl tracks every posting across runs and flags reasons for doubt:

| Signal | Meaning |
|---|---|
| `closed` | the company's ATS board or `check-live` says it is closed |
| `reposted` | it came back after closing, or its posted date jumped forward a week or more |
| `long_open` | still listed 45+ days after it was posted |

A posting missing from an ATS board that answered is **closed**, because ATS boards list every open job. A posting missing from a job board is only **gone**: it may have scrolled out of the board's result window. A source that failed marks nothing.

`--hide-ghost` in the CLI and the "Hide ghost signals" toggle in the UI drop reposted and long-open postings.

## More

### How a run works

1. All enabled sources run in parallel; each has its own HTTP client and rate limit.
2. Duplicates across boards are merged (`sha256(title|company)`).
3. Cheap filters run on list data: developer roles only, age, language.
4. Full descriptions are fetched only for rows new to the database, sources in parallel, at most `limits.detail_max_per_source` per source. A source that keeps answering 429 is skipped for the rest of the run.
5. Country, region, remote mode, US-only restrictions, salary and language are detected.
6. New rows are stored, and the run records what was seen, gone, closed and reposted.

### Scoring

```bash
jobtrawl score                         # rule-based, instant, offline
jobtrawl score --mode llm --limit 50   # LLM; needs LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
```

LLM scoring reads your profile from `config/candidate_profile.md`; start from `config/candidate_profile.example.md`. Sort by score in the UI or with `sort=score` in the API.

### Telegram push

`jobtrawl collect --notify` sends jobs not yet pushed to `TELEGRAM_CHAT_ID` through `TELEGRAM_BOT_TOKEN`.

### Proxy

Set `proxy: http://user:pass@host:port` in the config, `JOBTRAWL_PROXY`, or `--proxy`. Every collector and `check-live` use it. SOCKS needs `pip install "httpx[socks]"`.

### Adding a source

1. Subclass `BaseCollector` in `jobtrawl/collectors/<name>.py` and implement `collect(config) -> list[NormalizedJob]`. Use `self.fetch(url)`: it handles rate limits, retries and the proxy.
2. Register it in `COLLECTORS` in `jobtrawl/pipeline.py`.
3. Add `sources.<name>: true` to the config.

If `collect()` raises, the error is recorded for `jobtrawl health` and the run goes on. Set `supports_details = True` and implement `fetch_detail(job)` if the list endpoint omits descriptions.

### Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
cd web && npm ci && npm run dev        # UI on :5173, proxies /api to jobtrawl serve on :8787
```

`npm run mock` in `web/` serves fixture data on :8787, so the UI runs without a database. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Built by agentfirsthq. Browse the hosted version at [agenticjobs.dev](https://agenticjobs.dev).
