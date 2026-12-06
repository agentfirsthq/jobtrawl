"""Skill extractor: a curated vocabulary of technologies and tools matched in
job text. Board tags mix stacks with categories ("sales", "software
engineering"), so skills come from title + tags + description instead."""

import re

# Display name -> pattern (matched case-insensitively between word edges).
# Ambiguous words carry guards: "react to", "excel at", "go to market",
# "spring" the season, JavaScript inside "java".
SKILLS: dict[str, str] = {
    "Python": r"python",
    "JavaScript": r"javascript|ecmascript|es6",
    "TypeScript": r"typescript",
    "Java": r"java(?!\s*script)",
    "Kotlin": r"kotlin",
    "Scala": r"scala",
    "Go": r"golang|go(?=\s*(?:/|,|\)|developer|engineer|services|microservices))|(?<=in )go(?=[\s.,;])",
    "Rust": r"rust(?!\s+belt)",
    "C++": r"c\+\+|cpp",
    "C#": r"c#|c-sharp|csharp",
    ".NET": r"\.net(?:\s+core)?|dotnet|asp\.net",
    "PHP": r"php",
    "Ruby": r"ruby(?!\s+on\s+rails)",
    "Rails": r"ruby\s+on\s+rails|rails|ror",
    "Swift": r"swift(?:ui)?(?!\s+(?:code|transfer|payments?|network))",
    "Elixir": r"elixir",
    "Solidity": r"solidity",
    "SQL": r"sql",
    "React": r"react(?:\.?js)?(?!\s+native)(?!\s+(?:to|quickly|fast)\b)",
    "React Native": r"react\s+native",
    "Next.js": r"next\.?js",
    "Vue": r"vue(?:\.?js)?",
    "Angular": r"angular(?:\.?js)?",
    "Svelte": r"svelte(?:kit)?",
    "Node.js": r"node\.?js|nodejs",
    "Django": r"django",
    "Flask": r"flask",
    "FastAPI": r"fastapi",
    "Spring Boot": r"spring\s*boot|spring\s+framework",
    "Laravel": r"laravel",
    "Symfony": r"symfony",
    "GraphQL": r"graphql",
    "HTML/CSS": r"html5?|css3?",
    "Tailwind": r"tailwind(?:\s*css)?",
    "Flutter": r"flutter",
    "iOS": r"ios",
    "Android": r"android",
    "PostgreSQL": r"postgres(?:ql)?",
    "MySQL": r"mysql",
    "MongoDB": r"mongo(?:db)?",
    "Redis": r"redis",
    "Elasticsearch": r"elastic\s*search|opensearch",
    "Kafka": r"kafka",
    "Spark": r"apache\s+spark|pyspark|spark(?=\s*(?:/|,|sql|streaming))",
    "Airflow": r"airflow",
    "dbt": r"dbt(?!\s+(?:therap|skills))",
    "Snowflake": r"snowflake",
    "BigQuery": r"bigquery",
    "AWS": r"aws|amazon\s+web\s+services",
    "GCP": r"gcp|google\s+cloud",
    "Azure": r"azure",
    "Kubernetes": r"kubernetes|k8s",
    "Docker": r"docker",
    "Terraform": r"terraform",
    "Linux": r"linux",
    "CI/CD": r"ci\s*/\s*cd",
    "PyTorch": r"pytorch",
    "TensorFlow": r"tensorflow",
    "LLMs": r"llms?|large\s+language\s+models?",
    "Machine learning": r"machine\s+learning",
    "Figma": r"figma",
    "Salesforce": r"salesforce",
    "HubSpot": r"hubspot",
    "Jira": r"jira",
    "Tableau": r"tableau",
    "Power BI": r"power\s*bi",
    "Looker": r"looker",
    "Excel": r"(?:ms\s+|microsoft\s+)?excel(?!\s+(?:in|at)\b)",
    "Google Analytics": r"google\s+analytics|ga4",
    "SEO": r"seo",
    "Shopify": r"shopify",
    "WordPress": r"wordpress",
    "Magento": r"magento",
    "QuickBooks": r"quickbooks",
    "SAP": r"sap",
    "Zendesk": r"zendesk",
}

_NAMES = list(SKILLS)
# One alternation, one pass over the text: a regex per skill would rescan
# every description ~80 times. Each skill is the only capturing group of its
# branch, so the match's group index names the skill. Edges treat + and # as
# word characters: "sql" never matches inside "nosql", "c#" never inside "c##".
# The shared left edge sits outside the alternation, so positions inside a
# word fail once instead of once per skill (~20x faster on long descriptions).
_PATTERN = re.compile(
    "(?<![\\w+#])(?:" + "|".join(f"((?:{p})(?![\\w+#]))" for p in SKILLS.values()) + ")",
    re.IGNORECASE,
)
_TAG = re.compile(r"<[^>]+>")


def skill_text(tags) -> str:
    """Board tags as extractor input, minus jobtrawl's own `via:` / `q:` / `tz:` markers."""
    return " ".join(t for t in map(str, tags) if ":" not in t)


def extract_skills(*texts: str) -> list[str]:
    """Skills named in any of `texts`, in vocabulary order."""
    text = _TAG.sub(" ", " \n ".join(t for t in texts if t))
    found = {m.lastindex for m in _PATTERN.finditer(text) if m.lastindex}
    return [_NAMES[i - 1] for i in sorted(found)]
