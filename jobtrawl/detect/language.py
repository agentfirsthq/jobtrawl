"""Statistical language detection, tuned for filtering non-English postings."""

import re

# Hard non-English signals in job titles. These job-board gender-notation
# suffixes are extremely strong markers and short titles hit them constantly.
_NON_EN_MARKERS = [
    (re.compile(r"\(?\bF/H\b\)?|\(?\bH/F\b\)?", re.IGNORECASE), "fr"),  # French
    (re.compile(r"\(?\bM/W/[DX]\b\)?|\(?\b[WM]/M/D\b\)?|\(?\bW/M\b\)?", re.IGNORECASE), "de"),  # German
    (re.compile(r"\(?\bK/M\b\)?|\(?\bM/K\b\)?", re.IGNORECASE), "pl"),  # Polish
    (re.compile(r"\(?\bH/M\b\)?|\(?\bM/H\b\)?(?!\w)", re.IGNORECASE), "es"),  # Spanish
]
# Diacritics that almost never appear in English postings.
_NON_EN_DIACRITICS = re.compile(
    "["
    "éèêëàâäçíìîïóòôöúùûüÿñœÉÈÊËÀÂÄÇÍÌÎÏÓÒÔÖÚÙÛÜŸÑŒ"  # FR/ES/IT/PT
    "äöüßÄÖÜẞ"  # DE
    "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ"  # PL
    "åøæÅØÆ"  # Scandinavian
    "]"
)


def detect_language(title: str, description: str, min_confidence: float = 0.5) -> str:
    """Detect dominant language (ISO-639-1). Biased toward declaring non-English
    on weak signals because the consumer is a filter that drops non-English.

    Layers (first match wins):
    1. Explicit gender-notation markers in title (F/H = fr, m/w/d = de, k/m = pl, h/m = es).
    2. A title with no description and no non-English diacritics is 'en'.
    3. langdetect over combined title + description, confidence ≥ min_confidence.
    4. Diacritics break ties — if top guess is non-en with prob ≥ 0.35 AND any
       non-English diacritic is in the text, accept that language.
    5. Default: 'en'.
    """
    title = (title or "").strip()
    desc = (description or "").strip()

    for pat, lang in _NON_EN_MARKERS:
        if pat.search(title):
            return lang

    # langdetect guesses wildly on a few title words ("DevOps Engineer" -> nl), so
    # a bare title counts as non-English only with diacritics to back it up.
    if not desc and not _NON_EN_DIACRITICS.search(title):
        return "en"

    combined = re.sub(r"<[^>]+>", " ", f"{title}. {desc}")
    combined = re.sub(r"\s+", " ", combined).strip()[:1500]
    if len(combined) < 10:
        return "en"

    try:
        from langdetect import DetectorFactory, detect_langs

        DetectorFactory.seed = 0
        guesses = detect_langs(combined)
    except Exception:
        return "en"

    if not guesses:
        return "en"

    top = guesses[0]
    if top.lang == "en":
        return "en"
    if top.prob >= min_confidence:
        return top.lang
    if top.prob >= 0.35 and _NON_EN_DIACRITICS.search(combined):
        return top.lang
    return "en"
