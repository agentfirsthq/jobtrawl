"""Turn company lists into ATS boards for the `ats:` config.

A company resolves from its careers URL when that URL is on a known ATS, and
otherwise by name against Stapply's public index of ATS boards
(https://storage.stapply.ai/jobs/v1/<platform>/companies.csv).
"""

import csv
import io
import re
import tarfile
from urllib.parse import unquote, urlparse

import httpx
import yaml

from jobtrawl.collectors.ats import slug_candidates
from jobtrawl.collectors.ats.platforms import LISTERS, Board, workday_parts

REMOTEINTECH = "https://codeload.github.com/remoteintech/remote-jobs/tar.gz/HEAD"
STAPPLY = "https://storage.stapply.ai/jobs/v1/{platform}/companies.csv"

# EU-hosted Greenhouse and Lever boards use other APIs, so their hosts don't match.
_PATTERNS = [
    ("greenhouse", re.compile(r"^(?:job-)?boards\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)")),
    ("lever", re.compile(r"^jobs\.lever\.co/([\w.-]+)")),
    ("ashby", re.compile(r"^jobs\.ashbyhq\.com/([^/?#]+)")),
    ("workable", re.compile(r"^apply\.workable\.com/([\w-]+)")),
    ("workable", re.compile(r"^(?!apply\.|www\.|jobs\.)([\w-]+)\.workable\.com")),
    ("recruitee", re.compile(r"^([\w-]+)\.recruitee\.com")),
    ("personio", re.compile(r"^([\w-]+)\.jobs\.personio\.(?:com|de)")),
    ("teamtailor", re.compile(r"^([\w-]+)\.teamtailor\.com")),
    ("breezy", re.compile(r"^([\w-]+)\.breezy\.hr")),
    ("rippling", re.compile(r"^ats\.rippling\.com/([\w-]+)")),
    ("smartrecruiters", re.compile(r"^(?:careers|jobs)\.smartrecruiters\.com/([\w-]+)")),
]


def board_from_url(url: str) -> Board | None:
    url = (url or "").strip()
    if "myworkdayjobs.com" in url:
        try:
            host, _, site = workday_parts(url)
        except ValueError:
            return None
        return Board("workday", f"https://{host}/{site}")
    u = urlparse(url if "://" in url else f"https://{url}")
    target = u.netloc.lower().removeprefix("www.") + u.path + (f"?{u.query}" if u.query else "")
    for platform, pattern in _PATTERNS:
        if m := pattern.match(target):
            return Board(platform, unquote(m.group(1)))
    return None


def _front_matter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    try:
        return yaml.safe_load(text.split("---", 2)[1]) or {}
    except yaml.YAMLError:
        return {}


def remoteintech(client: httpx.Client, regions: set[str] | None = None,
                 policies: set[str] | None = None) -> list[dict]:
    """Companies from remoteintech/remote-jobs: [{name, careers_url}]."""
    data = client.get(REMOTEINTECH, follow_redirects=True).raise_for_status().content
    out = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar:
            if not (member.isfile() and "/src/companies/" in member.name and member.name.endswith(".md")):
                continue
            meta = _front_matter(tar.extractfile(member).read().decode("utf-8", "replace"))
            if regions and meta.get("region") not in regions:
                continue
            if policies and meta.get("remote_policy") not in policies:
                continue
            if meta.get("title"):
                out.append({"name": str(meta["title"]), "careers_url": meta.get("careers_url") or ""})
    return out


def from_lines(text: str) -> list[dict]:
    """One company per line: a careers URL or a name. `#` starts a comment."""
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            is_url = "://" in line or re.match(r"^[\w-]+(\.[\w-]+)+/", line)
            out.append({"name": "" if is_url else line, "careers_url": line if is_url else ""})
    return out


def _key(name: str) -> str:
    cands = slug_candidates(name)
    return cands[0] if cands else ""


def stapply_index(client: httpx.Client) -> dict[str, list[Board]]:
    """Normalised company name -> boards, across every platform jobtrawl reads."""
    index: dict[str, list[Board]] = {}
    for platform in LISTERS:
        resp = client.get(STAPPLY.format(platform=platform), follow_redirects=True)
        if resp.status_code != 200:
            continue
        for row in csv.DictReader(io.StringIO(resp.text)):
            board = board_from_url(row.get("url") or "")
            key = _key(row.get("name") or "")
            if board and key:
                index.setdefault(key, []).append(board)
    return index


def resolve(companies: list[dict], index: dict[str, list[Board]] | None) -> tuple[list[Board], list[str]]:
    """Boards for the companies, and the names nothing matched."""
    boards, unresolved = [], []
    for c in companies:
        if board := board_from_url(c["careers_url"]):
            boards.append(board)
        elif index and c["name"] and (hits := index.get(_key(c["name"]))):
            boards += hits
        else:
            unresolved.append(c["name"] or c["careers_url"])
    return list(dict.fromkeys(boards)), unresolved


def to_ats_yaml(boards: list[Board]) -> str:
    grouped: dict[str, list[str]] = {}
    for b in boards:
        grouped.setdefault(b.platform, []).append(b.slug)
    return yaml.safe_dump({p: sorted(set(s)) for p, s in sorted(grouped.items())}, sort_keys=False)
