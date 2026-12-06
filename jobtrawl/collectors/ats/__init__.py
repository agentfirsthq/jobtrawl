"""ATS collector: follows the company boards listed under `ats:` in config.

    ats:
      greenhouse: [anthropic, vercel]
      workable: [huggingface]
      smartrecruiters:
        - {board: BoschGroup, search: software engineer}
      workday:
        - https://salesforce.wd12.myworkdayjobs.com/External_Career_Site

`jobtrawl ats find <company>` discovers which platform and slug a company uses;
`jobtrawl ats verify` checks every configured board.
"""

import logging
from concurrent.futures import ThreadPoolExecutor

import yaml

from jobtrawl.collectors.ats.platforms import DETAILERS, LISTERS, SLUG_PLATFORMS, Board
from jobtrawl.collectors.base import BaseCollector
from jobtrawl.models import NormalizedJob

log = logging.getLogger("collector")


def _ats_sections(config: dict) -> list[dict]:
    """`ats:` plus every file in `ats_files:` (same shape, e.g. from `jobtrawl ats import`)."""
    sections = [config.get("ats") or {}]
    for path in config.get("ats_files") or []:
        try:
            with open(path) as f:
                sections.append(yaml.safe_load(f) or {})
        except FileNotFoundError:
            log.warning("ats_files: %s not found", path)
    return sections


def boards_from_config(config: dict) -> list[Board]:
    out = []
    pairs = [(p, e) for section in _ats_sections(config) for p, e in section.items()]
    for platform, entries in pairs:
        if platform not in LISTERS:
            log.warning("ats: unknown platform %r (known: %s)", platform, ", ".join(LISTERS))
            continue
        for e in entries or []:
            if isinstance(e, dict):
                out.append(Board(platform, str(e.get("board") or e.get("slug")), e.get("search") or ""))
            else:
                out.append(Board(platform, str(e)))
    return list(dict.fromkeys(out))


class ATSCollector(BaseCollector):
    name = "ats"
    rate_limit_seconds = 0.5
    supports_details = True

    def __init__(self) -> None:
        super().__init__()
        # Boards that answered this run. A posting missing from a board that
        # answered is closed; one missing from a board that failed is unknown.
        self.ok_boards: set[tuple[str, str]] = set()

    def collect(self, config: dict) -> list[NormalizedJob]:
        cap = int((config.get("limits") or {}).get("ats_max_per_board", 200))
        jobs: list[NormalizedJob] = []
        for board in boards_from_config(config):
            try:
                got = self.list_board(board, cap)
            except Exception as exc:  # one bad board must not stop the rest
                msg = f"{board.platform}/{board.slug}: {type(exc).__name__}: {exc}"[:300]
                self.warnings.append(msg)
                log.warning("ats: %s", msg)
                continue
            self.ok_boards.add((f"ats:{board.platform}", board.slug))
            jobs += got
        return jobs

    def list_board(self, board: Board, cap: int = 200) -> list[NormalizedJob]:
        fn = LISTERS[board.platform]
        if board.platform in ("smartrecruiters", "workday"):
            return fn(self, board, cap)
        return fn(self, board)

    def fetch_detail(self, job: NormalizedJob) -> bool:
        fn = DETAILERS.get((job.raw or {}).get("platform", ""))
        return fn(self, job) if fn else False

    def enrich(self, jobs: list[NormalizedJob], config: dict) -> int:
        return super().enrich([j for j in jobs if (j.raw or {}).get("platform") in DETAILERS], config)


def verify(boards: list[Board], proxy: str | None = None) -> list[dict]:
    """Probe each board; status is ok, empty, or error with the reason."""

    def one(board: Board) -> dict:
        c = ATSCollector()
        c.proxy = proxy
        c.rate_limit_seconds = 0
        try:
            n = len(c.list_board(board, cap=100))
            return {"platform": board.platform, "board": board.slug, "status": "ok" if n else "empty", "jobs": n}
        except Exception as exc:
            return {
                "platform": board.platform,
                "board": board.slug,
                "status": "error",
                "jobs": 0,
                "error": _short_error(exc),
            }
        finally:
            if c._client is not None:
                c._client.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(one, boards))


def slug_candidates(company: str) -> list[str]:
    base = company.strip().lower()
    for suffix in (" inc", " inc.", " gmbh", " ltd", " ab", " bv", " sas", " llc"):
        base = base.removesuffix(suffix)
    words = [w for w in "".join(ch if ch.isalnum() else " " for ch in base).split() if w]
    cands = ["".join(words), "-".join(words), "_".join(words), company.strip()]
    return list(dict.fromkeys(c for c in cands if c))


def find(company: str, proxy: str | None = None) -> list[dict]:
    """Try every slug-based platform with slug guesses; return boards with jobs."""
    boards = [Board(p, s) for p in SLUG_PLATFORMS for s in slug_candidates(company)]
    hits = [r for r in verify(boards, proxy) if r["status"] == "ok"]
    seen, out = set(), []
    for r in hits:  # one hit per platform; guesses can resolve to the same board
        if r["platform"] not in seen:
            seen.add(r["platform"])
            out.append(r)
    return out


def _short_error(exc: Exception) -> str:
    resp = getattr(exc, "response", None)
    if resp is not None:
        return f"HTTP {resp.status_code}"
    return f"{type(exc).__name__}: {exc}"[:160]
