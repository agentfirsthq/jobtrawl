"""Score jobs against the candidate profile.

Public API:
  - score_heuristic: rule-based 0-100, no network, instant.
  - score_jobs:      LLM-based scoring (slow, rate-limited, optional).
"""

from jobtrawl.scorer.heuristic import heuristic_score, score_heuristic
from jobtrawl.scorer.llm import score_jobs

__all__ = ["heuristic_score", "score_heuristic", "score_jobs"]
