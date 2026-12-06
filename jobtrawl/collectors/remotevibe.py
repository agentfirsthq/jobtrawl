"""Remote Vibe Coding Jobs (remotevibecodingjobs.com) — open JSON API.

Endpoints used:
  /api/jobs?limit=N&offset=M     — list, omits the description field
  /api/jobs/{id}                 — detail, returns description + requirements

The list endpoint strips description (probably for payload size), so
fetch_detail() follows up per row — the pipeline only asks for rows that
are new to the DB. Without the full text our scorer can't see the tool
stack, US-only restrictions, EU friendliness, salary hints, etc.

Each job carries an upstream `source` field (linkedin, greenhouse,
google_jobs, jobicy, arbeitnow, remoteok, etc.) — most rows are
re-aggregates of boards we already collect, but the dedup_hash collapses
them and the unique additions (direct postings, LinkedIn coverage) surface.
"""

from jobtrawl.collectors.base import BaseCollector, log
from jobtrawl.models import NormalizedJob, RemoteType, parse_date

API = "https://remotevibecodingjobs.com/api/jobs"
_PER_PAGE = 100


class RemoteVibeCollector(BaseCollector):
    name = "remotevibe"
    rate_limit_seconds = 0.8
    supports_details = True

    def __init__(self) -> None:
        super().__init__()
        self._id_index: dict[str, str] | None = None

    def collect(self, config: dict) -> list[NormalizedJob]:
        cap = config.get("limits", {}).get("remotevibe_max", 200)
        return [self._normalize(it) for it in self._list(cap)]

    def _list(self, cap: int) -> list[dict]:
        items: list[dict] = []
        offset = 0
        while offset < cap:
            d = self.fetch(f"{API}?limit={_PER_PAGE}&offset={offset}").json()
            batch = d.get("jobs") or []
            items.extend(batch)
            if not d.get("has_more") or not batch:
                break
            offset += _PER_PAGE
        return items

    def _normalize(self, it: dict) -> NormalizedJob:
        # board's tags + upstream source — distinguishes their "vibe-coding"
        # tag from the upstream board it came from
        upstream = it.get("source") or ""
        tags = list(it.get("vibe_tags") or []) + list(it.get("tech_stack") or [])
        if upstream:
            tags.append(f"via:{upstream}")
        loc = (it.get("location") or "").lower()
        if any(w in loc for w in ("remote", "anywhere", "worldwide", "global")):
            rt = RemoteType.FULLY_REMOTE
        else:
            rt = RemoteType.UNKNOWN
        return NormalizedJob(
            external_id=self.make_external_id(self.name, str(it.get("id", ""))),
            source=self.name,
            title=(it.get("title") or "").strip(),
            company=(it.get("company") or "").strip(),
            url=it.get("apply_url") or "",
            description=it.get("description", "") or "",
            location=it.get("location") or "",
            remote_type=rt,
            seniority=it.get("experience_level") or "unknown",
            job_type=it.get("job_type") or "unknown",
            salary_min=it.get("salary_min"),
            salary_max=it.get("salary_max"),
            tags=list(dict.fromkeys(tags)),
            posted_at=parse_date(it.get("posted_at") or it.get("created_at")),
            language_hint="en",  # board operates in English only
            raw=it,
        )

    def _board_id(self, job: NormalizedJob) -> str | None:
        """Board id for a job: from raw (fresh collect) or by re-listing the
        board and matching external ids (backfill of stored rows)."""
        if job.raw.get("id"):
            return str(job.raw["id"])
        if self._id_index is None:
            self._id_index = {
                self.make_external_id(self.name, str(it.get("id", ""))): str(it["id"])
                for it in self._list(500)
                if it.get("id")
            }
            log.info("%s: indexed %d board ids for detail lookup", self.name, len(self._id_index))
        return self._id_index.get(job.external_id)

    def fetch_detail(self, job: NormalizedJob) -> bool:
        board_id = self._board_id(job)
        if not board_id:
            return False
        d = self.fetch(f"{API}/{board_id}").json()
        d = d.get("job", d) if isinstance(d, dict) else {}
        desc = (d.get("description") or "").strip()
        req = d.get("requirements")
        if isinstance(req, list):
            req = "\n".join(f"- {r}" for r in req if r)
        req = (req or "").strip()
        if not desc and not req:
            return False
        job.description = desc + (f"\n\nRequirements:\n{req}" if req else "")
        return True
