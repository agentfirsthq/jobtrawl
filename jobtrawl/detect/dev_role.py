"""Dev-role classifier: include/exclude regex over title + tags."""

import re

# Bounded by "not a letter" instead of \b so "Developer_DAP" and "Engineers" still match.
_DEV_INCLUDE = re.compile(
    r"(?<![^\W\d_])("
    r"engineers?|developers?|programmers?|coder|"
    r"programist(?:a|ka|ki)|in[zż]ynier(?:ka)?\s+oprogramowania|tech\s+lead|"
    r"swe|sre|sde|devops|"
    r"backend|back[- ]?end|frontend|front[- ]?end|full[- ]?stack|"
    r"architect|architecture|"
    r"platform|infrastructure|infra|cloud|kubernetes|"
    r"data\s+(scientist|engineer|analyst|architect)|"
    r"ml\s+(engineer|scientist|ops)|"
    r"machine\s+learning|deep\s+learning|"
    r"ai\s+(engineer|scientist|researcher|developer)|"
    r"applied\s+(scientist|ai|ml)|"
    r"research\s+engineer|"
    r"llm|nlp|computer\s+vision|"
    r"sysadmin|database|dba|"
    r"firmware|embedded|kernel|compiler|"
    r"security\s+engineer|cybersecurity\s+engineer|"
    r"site\s+reliability|"
    r"qa\s+automation\s+engineer"
    r")(?![^\W\d_])",
    re.IGNORECASE,
)

_DEV_EXCLUDE = re.compile(
    r"\b("
    # Design
    r"designer|design[\s-]?(lead|director|head)|ux(?:/ui)?\b|ui/ux|graphic|motion|"
    r"product\s+designer|"
    # QA / test
    r"qa\b|quality\s+assurance|tester\b|test\s+(automation|lead|engineer|manager)|"
    # Management (non-engineering)
    r"product\s+manager|project\s+manager|program\s+manager|scrum\s+master|agile\s+coach|"
    r"delivery\s+manager|"
    # Sales / BD / CS
    r"sales\b|account\s+executive|business\s+development|bdr|sdr|"
    r"customer\s+success|customer\s+experience|"
    # HR / talent
    r"recruit(?:er|ing|ment)?\b|talent\s+(acquisition|partner)|hr\b|people\s+ops|"
    # Legal / finance / accounting
    r"lawyer|legal\s+counsel|paralegal|attorney|"
    r"accountant|accounting|comptable|controller|bookkeep|"
    # Marketing / content / support
    r"marketing|content\s+(manager|writer|strateg)|copywriter|seo\b|community\s+manager|"
    r"social\s+media|"
    r"customer\s+support|helpdesk|help\s+desk|technical\s+support\s+specialist|"
    # Other non-eng
    r"\bintern\b|werkstudent|praktikum|"
    r"administrator(?!\s+\(linux|database)|"
    r"facility|janitor|driver|electrician|kitchen|chef|nurse|cashier|"
    # Non-software engineering / ops roles that still say "engineer" or
    # ride in on a company-level AI tag
    r"electrical|mechanical|civil\s+engineer|structural\s+engineer|chemical\s+engineer|"
    r"process\s+engineer|hvac|maintenance\s+(engineer|technician)|field\s+(service|engineer)|"
    r"service\s+technician|underwrit|actuar|operations\s+manager|office\s+manager|"
    r"receptionist|warehouse|bakery"
    r")\b",
    re.IGNORECASE,
)


def is_dev_role(title: str, tags: list[str] | None = None) -> bool:
    """True if the job title looks like a software-development / AI-engineering
    role. Exclude wins over include (e.g., 'QA Engineer' → drop).

    Tags only help a vague title in: boards tag dev jobs with "ui/ux", "sales" or
    "qa" for the product area, so excluding on tags dropped real developer roles.
    """
    title = title or ""
    if _DEV_EXCLUDE.search(title):
        return False
    return bool(_DEV_INCLUDE.search(title + " " + " ".join(tags or [])))
