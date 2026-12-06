"""Heuristic country extraction from free-form location strings."""

import re

from jobtrawl.detect.region import detect_region_restriction

_COUNTRY_NAMES = {
    "uk": "UK",
    "u.k.": "UK",
    "gb": "UK",
    "england": "UK",
    "united kingdom": "UK",
    "great britain": "UK",
    "scotland": "UK",
    "wales": "UK",
    "us": "USA",
    "u.s.": "USA",
    "u.s.a.": "USA",
    "usa": "USA",
    "united states": "USA",
    "de": "Germany",
    "germany": "Germany",
    "deutschland": "Germany",
    "fr": "France",
    "france": "France",
    "es": "Spain",
    "spain": "Spain",
    "españa": "Spain",
    "espana": "Spain",
    "it": "Italy",
    "italy": "Italy",
    "italia": "Italy",
    "nl": "Netherlands",
    "netherlands": "Netherlands",
    "nederland": "Netherlands",
    "the netherlands": "Netherlands",
    "be": "Belgium",
    "belgium": "Belgium",
    "belgië": "Belgium",
    "belgie": "Belgium",
    "se": "Sweden",
    "sweden": "Sweden",
    "sverige": "Sweden",
    "no": "Norway",
    "norway": "Norway",
    "norge": "Norway",
    "dk": "Denmark",
    "denmark": "Denmark",
    "danmark": "Denmark",
    "fi": "Finland",
    "finland": "Finland",
    "suomi": "Finland",
    "ch": "Switzerland",
    "switzerland": "Switzerland",
    "schweiz": "Switzerland",
    "suisse": "Switzerland",
    "at": "Austria",
    "austria": "Austria",
    "österreich": "Austria",
    "osterreich": "Austria",
    "pl": "Poland",
    "poland": "Poland",
    "polska": "Poland",
    "cz": "Czechia",
    "czech republic": "Czechia",
    "czechia": "Czechia",
    "česko": "Czechia",
    "hu": "Hungary",
    "hungary": "Hungary",
    "magyarország": "Hungary",
    "pt": "Portugal",
    "portugal": "Portugal",
    "ie": "Ireland",
    "ireland": "Ireland",
    "ca": "Canada",
    "canada": "Canada",
    "in": "India",
    "india": "India",
    # "new mexico" goes before "mexico": the substring pass takes the first key that matches.
    "new mexico": "USA",
    "mexico": "Mexico",
    "méxico": "Mexico",
    "brazil": "Brazil",
    "brasil": "Brazil",
    "japan": "Japan",
    "singapore": "Singapore",
    "australia": "Australia",
    "new zealand": "New Zealand",
    "israel": "Israel",
    "romania": "Romania",
    "ukraine": "Ukraine",
    "estonia": "Estonia",
    "lithuania": "Lithuania",
    "latvia": "Latvia",
    "greece": "Greece",
    "bulgaria": "Bulgaria",
    "croatia": "Croatia",
    "slovakia": "Slovakia",
    "serbia": "Serbia",
    "argentina": "Argentina",
    "colombia": "Colombia",
    "chile": "Chile",
    "thailand": "Thailand",
    "vietnam": "Vietnam",
    "costa rica": "Costa Rica",
    "philippines": "Philippines",
    "uae": "United Arab Emirates",
    "united arab emirates": "United Arab Emirates",
    "remote - us": "USA",
    "remote us": "USA",
}

_CITIES = {
    # Poland
    "warszawa": "Poland",
    "warsaw": "Poland",
    "wrocław": "Poland",
    "wroclaw": "Poland",
    "kraków": "Poland",
    "krakow": "Poland",
    "gdańsk": "Poland",
    "gdansk": "Poland",
    "gdynia": "Poland",
    "katowice": "Poland",
    "poznań": "Poland",
    "poznan": "Poland",
    "łódź": "Poland",
    "lodz": "Poland",
    "lublin": "Poland",
    "bydgoszcz": "Poland",
    "szczecin": "Poland",
    "rzeszów": "Poland",
    "rzeszow": "Poland",
    "gliwice": "Poland",
    "białystok": "Poland",
    "bialystok": "Poland",
    # Germany
    "berlin": "Germany",
    "münchen": "Germany",
    "muenchen": "Germany",
    "munich": "Germany",
    "hamburg": "Germany",
    "frankfurt": "Germany",
    "köln": "Germany",
    "koeln": "Germany",
    "cologne": "Germany",
    "stuttgart": "Germany",
    "düsseldorf": "Germany",
    "duesseldorf": "Germany",
    "leipzig": "Germany",
    "dresden": "Germany",
    "nürnberg": "Germany",
    "nuremberg": "Germany",
    "karlsruhe": "Germany",
    "hannover": "Germany",
    "bremen": "Germany",
    "heidelberg": "Germany",
    # France
    "paris": "France",
    "lyon": "France",
    "marseille": "France",
    "lille": "France",
    "toulouse": "France",
    "nantes": "France",
    "bordeaux": "France",
    "strasbourg": "France",
    "montpellier": "France",
    "pantin": "France",
    # Netherlands
    "amsterdam": "Netherlands",
    "rotterdam": "Netherlands",
    "the hague": "Netherlands",
    "delft": "Netherlands",
    "den haag": "Netherlands",
    "utrecht": "Netherlands",
    "eindhoven": "Netherlands",
    # Sweden
    "stockholm": "Sweden",
    "göteborg": "Sweden",
    "goteborg": "Sweden",
    "gothenburg": "Sweden",
    "malmö": "Sweden",
    "malmo": "Sweden",
    "uppsala": "Sweden",
    "lund": "Sweden",
    "solna": "Sweden",
    "sundsvall": "Sweden",
    "linköping": "Sweden",
    "umeå": "Sweden",
    # UK
    "london": "UK",
    "manchester": "UK",
    "edinburgh": "UK",
    "birmingham": "UK",
    "leeds": "UK",
    "bristol": "UK",
    "glasgow": "UK",
    "cambridge": "UK",
    "oxford": "UK",
    "liverpool": "UK",
    "belfast": "UK",
    "cardiff": "UK",
    # Hungary / Czechia / Austria
    "budapest": "Hungary",
    "szeged": "Hungary",
    "pécs": "Hungary",
    "pecs": "Hungary",
    "debrecen": "Hungary",
    "miskolc": "Hungary",
    "prague": "Czechia",
    "praha": "Czechia",
    "brno": "Czechia",
    "ostrava": "Czechia",
    "vienna": "Austria",
    "wien": "Austria",
    "graz": "Austria",
    "salzburg": "Austria",
    # Switzerland / Ireland / Portugal
    "zurich": "Switzerland",
    "zürich": "Switzerland",
    "geneva": "Switzerland",
    "genève": "Switzerland",
    "geneve": "Switzerland",
    "bern": "Switzerland",
    "basel": "Switzerland",
    "lausanne": "Switzerland",
    "nyon": "Switzerland",
    "zug": "Switzerland",
    "dublin": "Ireland",
    "cork": "Ireland",
    "lisbon": "Portugal",
    "lisboa": "Portugal",
    "porto": "Portugal",
    # Belgium / Spain / Italy
    "brussels": "Belgium",
    "bruxelles": "Belgium",
    "antwerp": "Belgium",
    "antwerpen": "Belgium",
    "ghent": "Belgium",
    "gent": "Belgium",
    "zaventem": "Belgium",
    "madrid": "Spain",
    "barcelona": "Spain",
    "valencia": "Spain",
    "sevilla": "Spain",
    "seville": "Spain",
    "bilbao": "Spain",
    "málaga": "Spain",
    "malaga": "Spain",
    "rome": "Italy",
    "roma": "Italy",
    "milan": "Italy",
    "milano": "Italy",
    "torino": "Italy",
    "turin": "Italy",
    "napoli": "Italy",
    "naples": "Italy",
    # Nordics (non-SE)
    "oslo": "Norway",
    "bergen": "Norway",
    "copenhagen": "Denmark",
    "københavn": "Denmark",
    "aarhus": "Denmark",
    "helsinki": "Finland",
    "tampere": "Finland",
    # US (major cities to flag US-leaning remote postings)
    "new york": "USA",
    "san francisco": "USA",
    "los angeles": "USA",
    "chicago": "USA",
    "toronto": "Canada",
    "montreal": "Canada",
    "montréal": "Canada",
    "seattle": "USA",
    "austin": "USA",
    "boston": "USA",
    "miami": "USA",
    "denver": "USA",
}

# "Cambridge, MA" / "Austin, TX": a trailing US state code beats the city map
# (Cambridge is also in the UK).
_US_STATES = {
    "al",
    "ak",
    "az",
    "ar",
    "ca",
    "co",
    "ct",
    "de",
    "fl",
    "ga",
    "hi",
    "id",
    "il",
    "in",
    "ia",
    "ks",
    "ky",
    "la",
    "me",
    "md",
    "ma",
    "mi",
    "mn",
    "ms",
    "mo",
    "mt",
    "ne",
    "nv",
    "nh",
    "nj",
    "nm",
    "ny",
    "nc",
    "nd",
    "oh",
    "ok",
    "or",
    "pa",
    "ri",
    "sc",
    "sd",
    "tn",
    "tx",
    "ut",
    "vt",
    "va",
    "wa",
    "wv",
    "wi",
    "wy",
    "dc",
}

# Regions a location may name instead of a country ("LATAM", "Europe, Israel").
_REGIONS = {
    "europe": "Europe",
    "eu": "Europe",
    "european union": "Europe",
    "emea": "EMEA",
    "latam": "Latin America",
    "latin america": "Latin America",
    "south america": "Latin America",
    "north america": "North America",
    "americas": "North America",
    "apac": "APAC",
    "asia pacific": "APAC",
    "asia-pacific": "APAC",
}

# "US Only" → "us", "Remote (UK)" → "uk", "Remote - LATAM" → "latam".
_DECOR_RE = re.compile(r"\b(?:only|remote|fully remote|100% remote)\b|[()\[\]]|\s[-–—]\s|^[-–—]|[-–—]$")


def _clean(part: str) -> str:
    return re.sub(r"\s+", " ", _DECOR_RE.sub(" ", part)).strip(" -–—:/")


_WORLDWIDE_TOKENS = {
    "remote",
    "worldwide",
    "anywhere",
    "anywhere in the world",
    "global",
    "globally",
    "remote-first",
}


def detect_country(location: str) -> str:
    """Heuristic country extraction. City > country-name > worldwide > unknown.

    Order matters: prefer matching a city/country in any comma-piece over a
    fallback 'remote/worldwide' substring, so a posting like 'Remote, Warszawa'
    correctly resolves to Poland rather than Worldwide.
    """
    if not location:
        return "Unknown"
    parts = [p.strip().lower() for p in location.split(",") if p.strip()]
    if not parts:
        return "Unknown"
    parts = [c for p in parts for c in dict.fromkeys((p, _clean(p))) if c]
    if not parts:
        return "Worldwide" if location.strip().lower() in _WORLDWIDE_TOKENS else "Unknown"
    # "Foster City, CA": a US state code goes before the country map, where "ca" is Canada.
    if len(parts) >= 2 and parts[-1] in _US_STATES and parts[-1] not in ("in", "de", "or", "me"):
        return "USA"
    if len(parts) >= 2 and parts[1] in _US_STATES and parts[1] not in ("in", "de", "or", "me"):
        return "USA"
    for p in parts:
        if p in _COUNTRY_NAMES:
            return _COUNTRY_NAMES[p]
    for p in parts:
        if p in _CITIES:
            return _CITIES[p]
    whole = location.lower()
    for key, name in _COUNTRY_NAMES.items():
        if len(key) > 3 and key in whole:
            return name
    for key, name in _CITIES.items():
        if len(key) > 3 and key in whole:
            return name
    for p in parts:
        if p in _REGIONS:
            return _REGIONS[p]
    if all(p in _WORLDWIDE_TOKENS for p in parts):
        return "Worldwide"
    return "Unknown"


def detect_job_country(title: str | None, location: str | None, description: str | None) -> str:
    """Country from the location, or the hiring region the posting states when
    the location says only "Remote" / "Anywhere" or nothing we recognise."""
    country = detect_country(location or "")
    if country in ("Worldwide", "Unknown"):
        country = detect_region_restriction(title, description) or country
    return country
