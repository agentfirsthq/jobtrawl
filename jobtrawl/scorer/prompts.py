"""Static prompts + cheap pre-filter regexes for LLM scoring."""

import re

SYSTEM_TEMPLATE = """You score how well a job posting fits a candidate on a 0-5 scale.

CANDIDATE PROFILE:
{profile}

RUBRIC — pick exactly one band. Each band already accounts for remote-mode,
AI alignment, and domain. Do not add or subtract anything on top.

  5  FULLY REMOTE  AND  (AI/ML/LLM role OR explicit AI-coding tool stack:
                         Claude Code, Codex, Cursor, Copilot, Windsurf,
                         Aider, Continue, Tabnine, agentic-coding)
                  AND  small / mid startup or scale-up.
  4  FULLY REMOTE  AND  solid software-engineering role with some AI
                         exposure (LLM features, ML platform, RAG, etc).
                  OR    AI-aligned role that is hybrid (any country) and
                         lets the candidate keep their current location.
  3  Generic dev role with weak AI angle, hybrid or unclear remote mode,
     or large-corp / consulting where AI exposure is incidental.
  2  Onsite-required (any country, no remote option) OR mostly the
     wrong domain with only token AI mention.
  1  Wrong domain entirely — sales / HR / finance / legal / marketing /
     pure-design / QA-only / project-management.
  0  Anti-AI domain or hard non-tech (retail floor, manual labour, etc).

ANCHORS — calibrate against these. Don't shift your score because of any
other consideration not stated in the rubric.
  • "Senior ML Engineer, agentic coding tools, fully remote, Series A"      → 5
  • "Backend Python eng at retail fintech, hybrid Stockholm, no AI"         → 2
  • "Sales Development Rep — SaaS, remote"                                  → 1
  • "Retail floor manager, Lidl Sweden, onsite"                             → 0

Country does NOT matter. A fully-remote role in India, US, UK, or Germany
scores the same as long as the AI alignment is equivalent.

OUTPUT — return ONLY this JSON object. No markdown fences, no prose
before or after, no trailing comma:

  {{"signals": "<5-10 words: remote-mode, AI?, domain, size>",
    "score": <integer 0-5>,
    "reason": "<one short sentence>"}}

Example:
  {{"signals": "fully remote, agentic AI startup, Cursor/Claude stack",
    "score": 5,
    "reason": "Strong agentic-coding role at a small remote-first startup."}}"""

AI_KEYWORDS_RE = re.compile(
    r"\b(ai|a\.i|machine learning|ml engineer|llm|genai|generative ai|nlp|"
    r"deep learning|pytorch|tensorflow|mlops|data scientist|data engineer|"
    r"computer vision|applied scientist|research engineer|\brag\b|ai agent|"
    r"ml platform|machine\s*intelligence|backend.*ai|ai.*backend)",
    re.IGNORECASE,
)
TECH_KEYWORDS_RE = re.compile(
    r"\b(engineer|developer|software|backend|frontend|fullstack|full.stack|devops|"
    r"sre|platform|infrastructure|cloud|data\b)",
    re.IGNORECASE,
)
