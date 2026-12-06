# Contributing

Issues and pull requests are welcome. New sources are the most useful contribution; for anything bigger, open an issue first.

## Setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
cd web && npm ci
```

## Checks

CI runs the same:

```bash
pytest -q
ruff check . && ruff format --check .
cd web && npm run build
```

The UI runs without a database against fixture data: `npm run mock` and `npm run dev` in `web/`.

## Adding a source

Follow [Adding a source](README.md#adding-a-source) and document the endpoint, auth and quirks in [docs/sources.md](docs/sources.md). A collector should:

- use `self.fetch()` so rate limits, retries and the proxy apply;
- return `NormalizedJob` rows and leave detection (country, remote mode, skills, salary) to the pipeline;
- raise on a broken endpoint instead of returning an empty list, so `jobtrawl health` shows it;
- ship with a test that feeds it a canned response; tests never call a live site.

## Rules the code relies on

- One failing source, board or batch is logged and skipped; the rest of the run still lands.
- A job missing from a failed source is never marked gone or closed.
- Country and US-only detection run again on stored rows (`Store.redetect_regions`), so a detector fix reaches old rows. Skills are detected once per row; to redo them, set `skills` to NULL.
