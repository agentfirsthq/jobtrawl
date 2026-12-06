"""Rule-based scoring: 0-100 per job, deterministic, no LLM calls."""

import re
import sqlite3
from datetime import UTC, datetime

_AI_CORE_RE = re.compile(
    r"\b(ai|a\.i|artificial intelligence|machine learning|ml|llm|deep learning|"
    r"nlp|computer vision|reinforcement learning|genai|generative ai|"
    r"foundation model|transformer|diffusion|embedding|"
    r"data scientist|applied scientist|research engineer|ml ops|mlops)\b",
    re.IGNORECASE,
)
_AI_TOOLS_RE = re.compile(
    r"\b(claude\s*code|openai\s*codex|cursor|github\s*copilot|copilot|"
    r"windsurf|aider|continue|tabnine|warp\s*agent|"
    r"agentic\s*(coding|dev|engineer)|llm\s*agent|"
    r"langchain|llamaindex|vector\s*(db|store)|pinecone|weaviate|chroma|"
    r"anthropic|openai\s*api|hugging\s*?face|vllm)\b",
    re.IGNORECASE,
)
_SR_DEV_RE = re.compile(
    r"\b(software\s*engineer|senior|staff|principal|lead|"
    r"backend|frontend|full[- ]?stack|devops|sre|"
    r"site\s*reliability|platform\s*engineer|architect)\b",
    re.IGNORECASE,
)
_PYTHON_RE = re.compile(r"\b(python|pytorch|tensorflow|fastapi|django|jax|numpy|pandas)\b", re.IGNORECASE)
_BIG_CO_RE = re.compile(
    r"\b(google|alphabet|microsoft|amazon|aws|meta|facebook|apple|netflix|"
    r"oracle|sap|ibm|salesforce|deloitte|accenture|capgemini|atos|cognizant|"
    r"luxoft\s*dxc|tcs|infosys|wipro|ericsson|nokia|siemens|bosch|"
    r"jpmorgan|morgan\s*stanley|goldman|bloomberg|barclays|hsbc|deutsche\s*bank|"
    r"booking\.com|spotify\b|stripe\b)\b",
    re.IGNORECASE,
)

_EU_COUNTRIES = {
    "Sweden",
    "Germany",
    "France",
    "UK",
    "Netherlands",
    "Spain",
    "Poland",
    "Czechia",
    "Belgium",
    "Switzerland",
    "Ireland",
    "Portugal",
    "Denmark",
    "Finland",
    "Norway",
}

_BATCH_SIZE = 500


def heuristic_score(row) -> tuple[int, str]:
    title = row["title"] or ""
    company = row["company"] or ""
    tags = row["tags"] or ""
    desc = (row["description"] or "")[:1500]
    blob = f"{title} {tags} {desc}"

    score = 35
    reasons: list[str] = []

    if _AI_CORE_RE.search(title):
        score += 30
        reasons.append("AI/ML core (title)")
    elif _AI_CORE_RE.search(blob):
        score += 15
        reasons.append("AI/ML (description)")

    if _AI_TOOLS_RE.search(blob):
        score += 20
        reasons.append("AI-coding tools / agentic stack")
    if _SR_DEV_RE.search(title):
        score += 8
        reasons.append("senior/staff dev role")
    if _PYTHON_RE.search(blob):
        score += 5
        reasons.append("Python/PyTorch stack")

    rt = row["remote_type"]
    if rt == "fully_remote":
        score += 12
        reasons.append("fully remote")
    elif rt == "hybrid":
        score += 4

    if row["us_only"]:
        score -= 50
        reasons.append("US-only (blocker)")
    if _BIG_CO_RE.search(company) or _BIG_CO_RE.search(blob[:200]):
        score -= 12
        reasons.append("big-corp (target = startup)")

    if row["country"] in {"USA", "India"} and not row["us_only"]:
        score -= 8
        reasons.append("non-EU region")
    elif row["country"] in _EU_COUNTRIES:
        score += 2
    if row["country"] == "Worldwide":
        score += 3

    score = max(0, min(100, score))
    reason = "; ".join(reasons[:4]) or "generic dev role"
    return score, reason


def score_heuristic(db_path: str, *, limit: int = 0) -> dict:
    conn = sqlite3.connect(db_path)
    try:
        conn.row_factory = sqlite3.Row
        q = (
            "SELECT dedup_hash, title, company, tags, description, "
            "remote_type, us_only, country FROM jobs WHERE scored_at IS NULL "
            "ORDER BY COALESCE(posted_at, scraped_at) DESC"
        )
        if limit:
            q += f" LIMIT {int(limit)}"
        rows = conn.execute(q).fetchall()
        bands = {"<40": 0, "40-69": 0, "70-89": 0, "90+": 0}
        now = datetime.now(UTC).isoformat(timespec="seconds")
        updates = []
        for r in rows:
            s, why = heuristic_score(r)
            updates.append((s, why, now, r["dedup_hash"]))
            band = "90+" if s >= 90 else "70-89" if s >= 70 else "40-69" if s >= 40 else "<40"
            bands[band] += 1
        conn.executemany(
            "UPDATE jobs SET score = ?, score_reason = ?, scored_at = ? WHERE dedup_hash = ?",
            updates,
        )
        conn.commit()
    finally:
        conn.close()
    return {"total": len(rows), "by_band": bands}
