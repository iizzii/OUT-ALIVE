"""Accurate country-to-region lookup, flag palettes, crisp vector flags, and global-relevance filter."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageDraw

RegionTag = Literal["MIDDLE EAST", "EUROPE", "ASIA", "OCEANIA", "AMERICAS", "AFRICA", "GLOBAL"]

REGION_COLORS: dict[str, str] = {
    "MIDDLE EAST": "#EF4444",
    "EUROPE": "#3B82F6",
    "ASIA": "#F59E0B",
    "OCEANIA": "#14B8A6",
    "AMERICAS": "#10B981",
    "AFRICA": "#A855F7",
    "GLOBAL": "#06B6D4",
}


@dataclass(frozen=True)
class CountryInfo:
    iso2: str
    iso3: str
    name: str
    region: RegionTag
    flag_primary: str
    flag_secondary: str
    flag_tertiary: str
    flag_style: str  # h3, v3, h2, v2, sa, pk, es, au, nz, gb, us, jp, kr, cn, in, il, tr, ca, br, za, ch, ua, generic
    lat: float
    lon: float
    aliases: tuple[str, ...]


COUNTRIES: tuple[CountryInfo, ...] = (
    # ── OCEANIA (strictly separate from ASIA!) ──────────────────────────────
    CountryInfo(
        "AU", "AUS", "Australia", "OCEANIA", "#012169", "#E4002B", "#FFFFFF", "au", -25.3, 133.8,
        ("australia", "australian", "australians", "canberra", "sydney", "melbourne", "brisbane",
         "perth", "adelaide", "victoria", "victorian", "queensland", "new south wales", "tasmania",
         "albanese", "anthony albanese"),
    ),
    CountryInfo(
        "NZ", "NZL", "New Zealand", "OCEANIA", "#00247D", "#CC142B", "#FFFFFF", "nz", -40.9, 174.9,
        ("new zealand", "zealand", "auckland", "wellington", "christchurch", "kiwi", "luxon"),
    ),
    CountryInfo(
        "PG", "PNG", "Papua New Guinea", "OCEANIA", "#CE1126", "#000000", "#FCD116", "h2", -6.3, 143.9,
        ("papua new guinea", "port moresby"),
    ),
    CountryInfo(
        "FJ", "FJI", "Fiji", "OCEANIA", "#68BFE5", "#012169", "#CE1126", "au", -17.7, 178.1,
        ("fiji", "fijian", "suva"),
    ),

    # ── MIDDLE EAST ─────────────────────────────────────────────────────────
    CountryInfo(
        "SA", "SAU", "Saudi Arabia", "MIDDLE EAST", "#006C35", "#FFFFFF", "#004B24", "sa", 23.9, 45.1,
        ("saudi arabia", "saudi", "saudis", "riyadh", "jeddah", "mecca", "medina", "aramco", "mbs", "mohammed bin salman"),
    ),
    CountryInfo(
        "IL", "ISR", "Israel", "MIDDLE EAST", "#0038B8", "#FFFFFF", "#0038B8", "il", 31.0, 34.9,
        ("israel", "israeli", "israelis", "jerusalem", "tel aviv", "netanyahu", "idf", "knesset"),
    ),
    CountryInfo(
        "PS", "PSE", "Palestine", "MIDDLE EAST", "#007A3D", "#CE1126", "#000000", "h3", 31.9, 35.2,
        ("palestine", "palestinian", "palestinians", "gaza", "rafah", "west bank", "ramallah", "hamas"),
    ),
    CountryInfo(
        "IR", "IRN", "Iran", "MIDDLE EAST", "#239F40", "#FFFFFF", "#DA0000", "h3", 32.4, 53.7,
        ("iran", "iranian", "iranians", "tehran", "hormuz", "isfahan", "khamenei", "pezeshkian", "irgc"),
    ),
    CountryInfo(
        "YE", "YEM", "Yemen", "MIDDLE EAST", "#CE1126", "#FFFFFF", "#000000", "h3", 15.6, 48.5,
        ("yemen", "yemeni", "sanaa", "aden", "houthi", "houthis", "red sea"),
    ),
    CountryInfo(
        "LB", "LBN", "Lebanon", "MIDDLE EAST", "#ED1C24", "#FFFFFF", "#00A651", "h3", 33.9, 35.9,
        ("lebanon", "lebanese", "beirut", "hezbollah"),
    ),
    CountryInfo(
        "SY", "SYR", "Syria", "MIDDLE EAST", "#CE1126", "#FFFFFF", "#000000", "h3", 34.8, 39.0,
        ("syria", "syrian", "damascus", "aleppo"),
    ),
    CountryInfo(
        "IQ", "IRQ", "Iraq", "MIDDLE EAST", "#CE1126", "#FFFFFF", "#000000", "h3", 33.2, 43.7,
        ("iraq", "iraqi", "baghdad", "basra", "erbil", "mosul"),
    ),
    CountryInfo(
        "AE", "ARE", "UAE", "MIDDLE EAST", "#00732F", "#FFFFFF", "#FF0000", "h3", 23.4, 53.8,
        ("united arab emirates", "uae", "dubai", "abu dhabi", "emirati"),
    ),
    CountryInfo(
        "QA", "QAT", "Qatar", "MIDDLE EAST", "#8A1538", "#FFFFFF", "#8A1538", "v2", 25.3, 51.2,
        ("qatar", "qatari", "doha"),
    ),
    CountryInfo(
        "JO", "JOR", "Jordan", "MIDDLE EAST", "#007A3D", "#FFFFFF", "#CE1126", "h3", 30.6, 36.2,
        ("jordan", "jordanian", "amman"),
    ),
    CountryInfo(
        "TR", "TUR", "Turkey", "MIDDLE EAST", "#E30A17", "#FFFFFF", "#E30A17", "tr", 39.0, 35.2,
        ("turkey", "turkiye", "türkiye", "turkish", "ankara", "istanbul", "erdogan", "erdoğan"),
    ),
    CountryInfo(
        "EG", "EGY", "Egypt", "MIDDLE EAST", "#CE1126", "#FFFFFF", "#000000", "h3", 26.8, 30.8,
        ("egypt", "egyptian", "cairo", "suez", "alexandria", "sinai"),
    ),
    CountryInfo(
        "OM", "OMN", "Oman", "MIDDLE EAST", "#DB161B", "#FFFFFF", "#008000", "h3", 21.5, 55.9,
        ("oman", "omani", "muscat"),
    ),
    CountryInfo(
        "KW", "KWT", "Kuwait", "MIDDLE EAST", "#007A3D", "#FFFFFF", "#CE1126", "h3", 29.3, 47.5,
        ("kuwait", "kuwaiti"),
    ),
    CountryInfo(
        "BH", "BHR", "Bahrain", "MIDDLE EAST", "#CE1126", "#FFFFFF", "#CE1126", "v2", 26.0, 50.6,
        ("bahrain", "manama"),
    ),

    # ── EUROPE ──────────────────────────────────────────────────────────────
    CountryInfo(
        "ES", "ESP", "Spain", "EUROPE", "#AA151B", "#F1BF00", "#AA151B", "es", 40.5, -3.7,
        ("spain", "spanish", "madrid", "barcelona", "catalonia", "seville", "valencia", "sanchez", "sánchez"),
    ),
    CountryInfo(
        "UA", "UKR", "Ukraine", "EUROPE", "#0057B7", "#FFD700", "#0057B7", "ua", 48.4, 31.2,
        ("ukraine", "ukrainian", "ukrainians", "kyiv", "kiev", "kharkiv", "odesa", "odessa", "donbas", "crimea", "zelensky", "zelenskyy"),
    ),
    CountryInfo(
        "RU", "RUS", "Russia", "EUROPE", "#FFFFFF", "#0039A6", "#D52B1E", "h3", 61.5, 95.0,
        ("russia", "russian", "russians", "moscow", "kremlin", "putin", "siberia", "st petersburg"),
    ),
    CountryInfo(
        "GB", "GBR", "United Kingdom", "EUROPE", "#012169", "#C8102E", "#FFFFFF", "gb", 55.4, -3.4,
        ("united kingdom", "britain", "british", "england", "scotland", "wales", "london", "westminster", "downing street", "starmer", "uk"),
    ),
    CountryInfo(
        "FR", "FRA", "France", "EUROPE", "#002395", "#FFFFFF", "#ED2939", "v3", 46.2, 2.2,
        ("france", "french", "paris", "macron", "elysee", "lyon", "marseille"),
    ),
    CountryInfo(
        "DE", "DEU", "Germany", "EUROPE", "#000000", "#DD0000", "#FFCE00", "h3", 51.2, 10.5,
        ("germany", "german", "germans", "berlin", "frankfurt", "munich", "bundestag", "scholz", "merz"),
    ),
    CountryInfo(
        "IT", "ITA", "Italy", "EUROPE", "#009246", "#FFFFFF", "#CE2B37", "v3", 41.9, 12.6,
        ("italy", "italian", "rome", "milan", "meloni", "venice"),
    ),
    CountryInfo(
        "PL", "POL", "Poland", "EUROPE", "#FFFFFF", "#DC143C", "#FFFFFF", "h2", 51.9, 19.1,
        ("poland", "polish", "warsaw", "krakow", "tusk"),
    ),
    CountryInfo(
        "NL", "NLD", "Netherlands", "EUROPE", "#AE1C28", "#FFFFFF", "#21468B", "h3", 52.1, 5.3,
        ("netherlands", "dutch", "amsterdam", "the hague", "rotterdam"),
    ),
    CountryInfo(
        "BE", "BEL", "Belgium", "EUROPE", "#000000", "#FDDA24", "#EF3340", "v3", 50.5, 4.5,
        ("belgium", "belgian", "brussels", "antwerp"),
    ),
    CountryInfo(
        "CH", "CHE", "Switzerland", "EUROPE", "#D52B1E", "#FFFFFF", "#D52B1E", "ch", 46.8, 8.2,
        ("switzerland", "swiss", "geneva", "zurich", "bern", "davos"),
    ),
    CountryInfo(
        "SE", "SWE", "Sweden", "EUROPE", "#006AA7", "#FECC00", "#006AA7", "nordic", 60.1, 18.6,
        ("sweden", "swedish", "stockholm"),
    ),
    CountryInfo(
        "NO", "NOR", "Norway", "EUROPE", "#BA0C2F", "#00205B", "#FFFFFF", "nordic", 60.5, 8.5,
        ("norway", "norwegian", "oslo"),
    ),
    CountryInfo(
        "FI", "FIN", "Finland", "EUROPE", "#FFFFFF", "#003580", "#FFFFFF", "nordic", 61.9, 25.7,
        ("finland", "finnish", "helsinki"),
    ),
    CountryInfo(
        "DK", "DNK", "Denmark", "EUROPE", "#C8102E", "#FFFFFF", "#C8102E", "nordic", 56.3, 9.5,
        ("denmark", "danish", "copenhagen", "greenland"),
    ),
    CountryInfo(
        "IE", "IRL", "Ireland", "EUROPE", "#169B62", "#FFFFFF", "#FF883E", "v3", 53.4, -8.2,
        ("ireland", "irish", "dublin"),
    ),
    CountryInfo(
        "PT", "PRT", "Portugal", "EUROPE", "#006600", "#FF0000", "#FFCC00", "v2", 39.4, -8.2,
        ("portugal", "portuguese", "lisbon"),
    ),
    CountryInfo(
        "GR", "GRC", "Greece", "EUROPE", "#0D5EAF", "#FFFFFF", "#0D5EAF", "h2", 39.1, 21.8,
        ("greece", "greek", "athens"),
    ),
    CountryInfo(
        "HU", "HUN", "Hungary", "EUROPE", "#CD2A3E", "#FFFFFF", "#436F4D", "h3", 47.2, 19.5,
        ("hungary", "hungarian", "budapest", "orban", "orbán"),
    ),
    CountryInfo(
        "AT", "AUT", "Austria", "EUROPE", "#ED2939", "#FFFFFF", "#ED2939", "h3", 47.5, 14.6,
        ("austria", "austrian", "vienna"),
    ),
    CountryInfo(
        "CZ", "CZE", "Czechia", "EUROPE", "#FFFFFF", "#D7141A", "#11457E", "h2", 49.8, 15.5,
        ("czechia", "czech republic", "czech", "prague"),
    ),
    CountryInfo(
        "RO", "ROU", "Romania", "EUROPE", "#002B7F", "#FCD116", "#CE1126", "v3", 45.9, 25.0,
        ("romania", "romanian", "bucharest"),
    ),
    CountryInfo(
        "RS", "SRB", "Serbia", "EUROPE", "#C6363C", "#0C4076", "#FFFFFF", "h3", 44.0, 21.0,
        ("serbia", "serbian", "belgrade"),
    ),
    CountryInfo(
        "BY", "BLR", "Belarus", "EUROPE", "#C8313E", "#4AA657", "#FFFFFF", "h2", 53.7, 27.9,
        ("belarus", "belarusian", "minsk", "lukashenko"),
    ),

    # ── ASIA ────────────────────────────────────────────────────────────────
    CountryInfo(
        "PK", "PAK", "Pakistan", "ASIA", "#01411C", "#FFFFFF", "#01411C", "pk", 30.4, 69.3,
        ("pakistan", "pakistani", "pakistanis", "islamabad", "karachi", "lahore", "rawalpindi", "peshawar"),
    ),
    CountryInfo(
        "IN", "IND", "India", "ASIA", "#FF9933", "#FFFFFF", "#138808", "in", 20.6, 79.0,
        ("india", "indian", "indians", "new delhi", "delhi", "mumbai", "bengaluru", "bangalore", "chennai", "kolkata", "modi"),
    ),
    CountryInfo(
        "CN", "CHN", "China", "ASIA", "#DE2910", "#FFDE00", "#DE2910", "cn", 35.9, 104.2,
        ("china", "chinese", "beijing", "shanghai", "shenzhen", "hong kong", "xi jinping", "south china sea"),
    ),
    CountryInfo(
        "JP", "JPN", "Japan", "ASIA", "#FFFFFF", "#BC002D", "#FFFFFF", "jp", 36.2, 138.3,
        ("japan", "japanese", "tokyo", "osaka", "kyoto", "okinawa", "ishiba"),
    ),
    CountryInfo(
        "KR", "KOR", "South Korea", "ASIA", "#FFFFFF", "#CD2E3A", "#0047A0", "kr", 35.9, 127.8,
        ("south korea", "south korean", "seoul", "busan", "korean"),
    ),
    CountryInfo(
        "KP", "PRK", "North Korea", "ASIA", "#024FA2", "#ED1C27", "#FFFFFF", "h3", 40.3, 127.5,
        ("north korea", "north korean", "pyongyang", "kim jong un"),
    ),
    CountryInfo(
        "TW", "TWN", "Taiwan", "ASIA", "#FE0000", "#000095", "#FFFFFF", "cn", 23.7, 121.0,
        ("taiwan", "taiwanese", "taipei", "tsmc"),
    ),
    CountryInfo(
        "ID", "IDN", "Indonesia", "ASIA", "#CE1126", "#FFFFFF", "#CE1126", "h2", -0.8, 113.9,
        ("indonesia", "indonesian", "jakarta", "bali", "prabowo"),
    ),
    CountryInfo(
        "PH", "PHL", "Philippines", "ASIA", "#0038A8", "#CE1126", "#FCD116", "h2", 12.9, 121.8,
        ("philippines", "philippine", "filipino", "manila", "marcos"),
    ),
    CountryInfo(
        "VN", "VNM", "Vietnam", "ASIA", "#DA251D", "#FFFF00", "#DA251D", "cn", 14.1, 108.3,
        ("vietnam", "vietnamese", "hanoi", "ho chi minh"),
    ),
    CountryInfo(
        "TH", "THA", "Thailand", "ASIA", "#A51931", "#F4F5F8", "#2D2A4A", "h3", 15.9, 100.9,
        ("thailand", "thai", "bangkok"),
    ),
    CountryInfo(
        "SG", "SGP", "Singapore", "ASIA", "#EF3340", "#FFFFFF", "#EF3340", "h2", 1.35, 103.8,
        ("singapore", "singaporean"),
    ),
    CountryInfo(
        "MY", "MYS", "Malaysia", "ASIA", "#CC0001", "#010066", "#FFCC00", "us", 4.2, 101.9,
        ("malaysia", "malaysian", "kuala lumpur"),
    ),
    CountryInfo(
        "BD", "BGD", "Bangladesh", "ASIA", "#006A4E", "#F42A41", "#006A4E", "jp", 23.7, 90.4,
        ("bangladesh", "bangladeshi", "dhaka"),
    ),
    CountryInfo(
        "AF", "AFG", "Afghanistan", "ASIA", "#000000", "#D32011", "#007A36", "v3", 33.9, 67.7,
        ("afghanistan", "afghan", "kabul", "taliban"),
    ),
    CountryInfo(
        "MM", "MMR", "Myanmar", "ASIA", "#FECB00", "#34B233", "#EA2839", "h3", 21.9, 96.0,
        ("myanmar", "burma", "yangon", "naypyidaw"),
    ),
    CountryInfo(
        "LK", "LKA", "Sri Lanka", "ASIA", "#8D153A", "#FFBE29", "#00534E", "v3", 7.9, 80.8,
        ("sri lanka", "colombo"),
    ),
    CountryInfo(
        "KZ", "KAZ", "Kazakhstan", "ASIA", "#00AFCA", "#FEC50C", "#00AFCA", "sa", 48.0, 66.9,
        ("kazakhstan", "astana", "almaty"),
    ),

    # ── AMERICAS ────────────────────────────────────────────────────────────
    CountryInfo(
        "US", "USA", "United States", "AMERICAS", "#0A3161", "#B31942", "#FFFFFF", "us", 39.8, -98.6,
        ("united states", "u.s.", "us", "usa", "america", "american", "washington", "white house",
         "pentagon", "congress", "senate", "wall street", "federal reserve", "trump", "biden",
         "new york", "california", "texas", "florida"),
    ),
    CountryInfo(
        "CA", "CAN", "Canada", "AMERICAS", "#FF0000", "#FFFFFF", "#FF0000", "ca", 56.1, -106.3,
        ("canada", "canadian", "ottawa", "toronto", "vancouver", "montreal", "quebec", "carney", "trudeau"),
    ),
    CountryInfo(
        "MX", "MEX", "Mexico", "AMERICAS", "#006847", "#FFFFFF", "#CE1126", "v3", 23.6, -102.6,
        ("mexico", "mexican", "mexico city", "sheinbaum"),
    ),
    CountryInfo(
        "BR", "BRA", "Brazil", "AMERICAS", "#009C3B", "#FFDF00", "#002776", "br", -14.2, -51.9,
        ("brazil", "brazilian", "brasilia", "rio de janeiro", "sao paulo", "lula"),
    ),
    CountryInfo(
        "AR", "ARG", "Argentina", "AMERICAS", "#74ACDF", "#FFFFFF", "#F6B40E", "h3", -38.4, -63.6,
        ("argentina", "argentine", "buenos aires", "milei", "falkland", "falklands"),
    ),
    CountryInfo(
        "CO", "COL", "Colombia", "AMERICAS", "#FCD116", "#003893", "#CE1126", "h3", 4.6, -74.3,
        ("colombia", "colombian", "bogota"),
    ),
    CountryInfo(
        "CL", "CHL", "Chile", "AMERICAS", "#0039A6", "#FFFFFF", "#D52B1E", "h2", -35.7, -71.5,
        ("chile", "chilean", "santiago"),
    ),
    CountryInfo(
        "VE", "VEN", "Venezuela", "AMERICAS", "#FFCC00", "#00247D", "#CF142B", "h3", 6.4, -66.6,
        ("venezuela", "venezuelan", "caracas", "maduro"),
    ),
    CountryInfo(
        "PE", "PER", "Peru", "AMERICAS", "#D91023", "#FFFFFF", "#D91023", "v3", -9.2, -75.0,
        ("peru", "peruvian", "lima"),
    ),
    CountryInfo(
        "CU", "CUB", "Cuba", "AMERICAS", "#002A8F", "#FFFFFF", "#CF142B", "us", 21.5, -77.8,
        ("cuba", "cuban", "havana"),
    ),
    CountryInfo(
        "HT", "HTI", "Haiti", "AMERICAS", "#00209F", "#D21034", "#FFFFFF", "h2", 19.0, -72.3,
        ("haiti", "haitian", "port-au-prince"),
    ),
    CountryInfo(
        "PA", "PAN", "Panama", "AMERICAS", "#FFFFFF", "#005293", "#D21034", "h2", 8.5, -80.8,
        ("panama", "panama canal"),
    ),

    # ── AFRICA ──────────────────────────────────────────────────────────────
    CountryInfo(
        "ZA", "ZAF", "South Africa", "AFRICA", "#007A4D", "#FFB612", "#DE3831", "za", -30.6, 22.9,
        ("south africa", "south african", "johannesburg", "cape town", "pretoria", "ramaphosa"),
    ),
    CountryInfo(
        "NG", "NGA", "Nigeria", "AFRICA", "#008751", "#FFFFFF", "#008751", "v3", 9.1, 8.7,
        ("nigeria", "nigerian", "lagos", "abuja", "tinubu"),
    ),
    CountryInfo(
        "KE", "KEN", "Kenya", "AFRICA", "#000000", "#BB0000", "#006600", "h3", -0.02, 37.9,
        ("kenya", "kenyan", "nairobi", "ruto"),
    ),
    CountryInfo(
        "SD", "SDN", "Sudan", "AFRICA", "#D21034", "#FFFFFF", "#007229", "h3", 12.9, 30.2,
        ("sudan", "sudanese", "khartoum", "darfur"),
    ),
    CountryInfo(
        "ET", "ETH", "Ethiopia", "AFRICA", "#078930", "#FCDD09", "#DA121A", "h3", 9.1, 40.5,
        ("ethiopia", "ethiopian", "addis ababa"),
    ),
    CountryInfo(
        "CD", "COD", "DR Congo", "AFRICA", "#007FFF", "#F7D618", "#CE1021", "h2", -4.0, 21.8,
        ("dr congo", "democratic republic of congo", "congo", "kinshasa", "goma"),
    ),
    CountryInfo(
        "MA", "MAR", "Morocco", "AFRICA", "#C1272D", "#006233", "#C1272D", "tr", 31.8, -7.1,
        ("morocco", "moroccan", "rabat", "casablanca"),
    ),
    CountryInfo(
        "DZ", "DZA", "Algeria", "AFRICA", "#006233", "#FFFFFF", "#D21034", "v2", 28.0, 1.7,
        ("algeria", "algerian", "algiers"),
    ),
    CountryInfo(
        "LY", "LBY", "Libya", "AFRICA", "#E70013", "#000000", "#239E46", "h3", 26.3, 17.2,
        ("libya", "libyan", "tripoli", "benghazi"),
    ),
    CountryInfo(
        "SO", "SOM", "Somalia", "AFRICA", "#4189DD", "#FFFFFF", "#4189DD", "sa", 5.2, 46.2,
        ("somalia", "somali", "mogadishu"),
    ),
    CountryInfo(
        "GH", "GHA", "Ghana", "AFRICA", "#CF0921", "#FCD20F", "#006B3F", "h3", 7.9, -1.0,
        ("ghana", "ghanaian", "accra"),
    ),
    CountryInfo(
        "TN", "TUN", "Tunisia", "AFRICA", "#E70013", "#FFFFFF", "#E70013", "tr", 33.9, 9.5,
        ("tunisia", "tunisian", "tunis"),
    ),
    CountryInfo(
        "TZ", "TZA", "Tanzania", "AFRICA", "#1EB53A", "#00A3DD", "#FCD116", "h2", -6.4, 34.9,
        ("tanzania", "tanzanian", "dodoma", "dar es salaam"),
    ),
    CountryInfo(
        "UG", "UGA", "Uganda", "AFRICA", "#000000", "#FCDC04", "#D90000", "h3", 1.4, 32.3,
        ("uganda", "ugandan", "kampala"),
    ),
    CountryInfo(
        "ML", "MLI", "Mali", "AFRICA", "#14B53A", "#FCD116", "#CE1126", "v3", 17.6, -4.0,
        ("mali", "malian", "bamako", "sahel"),
    ),
    CountryInfo(
        "SN", "SEN", "Senegal", "AFRICA", "#00853F", "#FDEF42", "#E31B23", "v3", 14.5, -14.5,
        ("senegal", "senegalese", "dakar"),
    ),
)

COUNTRY_BY_ISO2: dict[str, CountryInfo] = {c.iso2: c for c in COUNTRIES}
COUNTRY_BY_ISO3: dict[str, CountryInfo] = {c.iso3: c for c in COUNTRIES}
COUNTRY_BY_NAME: dict[str, CountryInfo] = {c.name.lower(): c for c in COUNTRIES}

# Short acronyms MUST match case-sensitively so English pronoun "us" never triggers United States!
_CASE_SENSITIVE_ALIASES: frozenset[str] = frozenset({"us", "usa", "uk", "uae", "mbs", "idf"})

# Explicit bilateral geopolitical flashpoints where a territory name implies two sovereign actors
_BILATERAL_DISPUTES: tuple[tuple[re.Pattern[str], tuple[str, str], RegionTag], ...] = (
    (re.compile(r"\bfalklands?\b|\bmalvinas\b", re.IGNORECASE), ("AR", "GB"), "AMERICAS"),
    (re.compile(r"\bgaza\b|\bwest bank\b|\brafah\b", re.IGNORECASE), ("PS", "IL"), "MIDDLE EAST"),
    (re.compile(r"\btaiwan strait\b", re.IGNORECASE), ("TW", "CN"), "ASIA"),
    (re.compile(r"\bkashmir\b", re.IGNORECASE), ("IN", "PK"), "ASIA"),
)

# Precompiled alias patterns sorted longest-first for crisp whole-word matching
_ALIAS_PATTERNS: list[tuple[re.Pattern[str], CountryInfo]] = []
for _c in COUNTRIES:
    for _alias in sorted(_c.aliases, key=len, reverse=True):
        if _alias.lower() in _CASE_SENSITIVE_ALIASES:
            _pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(_alias.upper())}(?![A-Za-z0-9])")
        else:
            _pat = re.compile(rf"(?<![a-z0-9]){re.escape(_alias)}(?![a-z0-9])", flags=re.IGNORECASE)
        _ALIAS_PATTERNS.append((_pat, _c))

_FALLBACK_REGION_TERMS: tuple[tuple[RegionTag, tuple[str, ...]], ...] = (
    ("OCEANIA", ("oceania", "pacific islands", "australasia", "tasman")),
    ("MIDDLE EAST", ("middle east", "gulf states", "levant", "arab league", "persian gulf")),
    ("EUROPE", ("europe", "european union", "nato", "eurozone", "schengen", "balkans", "eu ")),
    ("ASIA", ("asia", "asian", "asean", "indo-pacific", "himalaya")),
    ("AMERICAS", ("latin america", "south america", "north america", "caribbean", "mercosur")),
    ("AFRICA", ("africa", "african union", "sub-saharan", "sahel", "horn of africa")),
)

# Domestic party-strategy / state-opposition columns that are NEVER global headline news (unless multi-wire)
_DOMESTIC_PARTY_COLUMN_MARKERS: tuple[str, ...] = (
    "urged to copy", "playbook to defeat", "party playbook", "defeat federal labor",
    "victorian liberals", "victorian labor", "victoria entering", "state opposition",
    "internal caucus", "leadership spill", "party strategy", "polling bounce", "backbench",
)

# Sub-national / parochial / fluff indicators for global-relevance filtering
_LOCAL_POLITICS_MARKERS: tuple[str, ...] = (
    "state election", "state parliament", "city council", "mayor race", "school board",
    "local council", "state premier", "queensland labor", "nsw government", "county board",
    "suburb", "municipal", "by-election", "byelection", "councillor", "borough", "provincial assembly",
)

_NON_NEWS_FLUFF_MARKERS: tuple[str, ...] = (
    "on sale", "gift guide", "best deals", "promo code", "discount", "review:",
    "shopping", "horoscope", "recipe", "crossword", "wordle", "quiz:", "podcast:",
    "watch:", "listen:", "best movies", "box office", "celebrity", "opinion:", "analysis:",
)

_INTERNATIONAL_STAKES_MARKERS: tuple[str, ...] = (
    "troops", "military", "defense", "defence", "nato", "united nations", "un ", "sanction",
    "tariff", "treaty", "ceasefire", "nuclear", "diplomat", "missile", "drone", "airstrike",
    "attack", "war", "summit", "bilateral", "trade", "oil", "gas", "energy", "semiconductor",
    "central bank", "imf", "wto", "inflation", "recession", "billion", "trillion",
    "national election", "general election", "president", "prime minister", "border", "refugee",
    "earthquake", "hurricane", "typhoon", "climate", "tribunal", "supreme court", "drilling",
)


def get_country(code_or_name: str) -> CountryInfo | None:
    raw = str(code_or_name or "").strip()
    if not raw:
        return None
    up = raw.upper()
    if up in COUNTRY_BY_ISO2:
        return COUNTRY_BY_ISO2[up]
    if up in COUNTRY_BY_ISO3:
        return COUNTRY_BY_ISO3[up]
    return COUNTRY_BY_NAME.get(raw.lower())


def _scan_country_mentions(text: str) -> list[tuple[int, int, CountryInfo]]:
    """Return ``[(hit_count, first_pos, CountryInfo), ...]`` sorted by salience."""
    blob = str(text or "")
    if not blob.strip():
        return []
    found: dict[str, tuple[int, int, CountryInfo]] = {}
    for pat, info in _ALIAS_PATTERNS:
        matches = list(pat.finditer(blob))
        if not matches:
            continue
        fpos = matches[0].start()
        if info.iso2 not in found:
            found[info.iso2] = (len(matches), fpos, info)
        else:
            prev_n, prev_pos, _ = found[info.iso2]
            found[info.iso2] = (prev_n + len(matches), min(prev_pos, fpos), info)
    return sorted(found.values(), key=lambda x: (x[1], -x[0]))


def extract_story_countries(
    headline: str,
    context: str = "",
    max_countries: int = 2,
) -> list[CountryInfo]:
    """Extract up to *max_countries* geopolitical actors, strictly prioritizing headline actors first."""
    h_text = str(headline or "").strip()
    c_text = str(context or "").strip()

    # 1. Check explicit bilateral geopolitical flashpoints in headline first (e.g. Falklands -> AR + GB)
    selected: list[CountryInfo] = []
    seen_iso: set[str] = set()

    def _add(info: CountryInfo | None) -> None:
        if info is not None and info.iso2 not in seen_iso and len(selected) < max_countries:
            selected.append(info)
            seen_iso.add(info.iso2)

    # First capture every country explicitly named in the headline in reading order
    h_mentions = _scan_country_mentions(h_text)
    for _cnt, _pos, info in h_mentions:
        _add(info)

    # Pair recognized bilateral disputes (e.g., Falkland Islands -> Argentina + United Kingdom, NEVER US)
    for pat, (iso_a, iso_b), _reg in _BILATERAL_DISPUTES:
        if pat.search(h_text):
            _add(get_country(iso_a))
            _add(get_country(iso_b))

    # If headline already gave us all geopolitical actors (2+), LOCK them — never let body text override!
    if len(selected) >= max_countries:
        return selected[:max_countries]

    # Otherwise supplement from context ONLY when mentioned clearly (>= 2 hits if headline already has 1 actor)
    if c_text:
        c_mentions = _scan_country_mentions(c_text)
        min_hits = 2 if selected else 1
        for cnt, _pos, info in sorted(c_mentions, key=lambda x: (-x[0], x[1])):
            if cnt < min_hits:
                continue
            _add(info)
            if len(selected) >= max_countries:
                break

    return selected[:max_countries]


def infer_region_and_countries(headline: str, context: str = "") -> tuple[RegionTag, list[str]]:
    """Return accurate ``(region_tag, [iso2, ...])`` strictly grounded in headline geopolitical actors."""
    h_text = str(headline or "")
    c_text = str(context or "")
    countries = extract_story_countries(h_text, c_text, max_countries=2)
    if countries:
        # Check bilateral dispute primary region first (e.g. Falklands AR+GB -> AMERICAS, Gaza PS+IL -> MIDDLE EAST)
        for pat, _pair, dispute_reg in _BILATERAL_DISPUTES:
            if pat.search(h_text):
                return dispute_reg, [c.iso2 for c in countries]
        # For cross-region bilateral military/diplomatic deployments (e.g. Pakistan troops to Saudi Arabia),
        # preserve BOTH countries cleanly while using the active theater region
        if len(countries) >= 2 and countries[0].region == "ASIA" and countries[1].region == "MIDDLE EAST":
            return countries[1].region, [countries[0].iso2, countries[1].iso2]
        return countries[0].region, [c.iso2 for c in countries]

    low = f" {h_text.lower()} {c_text.lower()} "
    for reg, terms in _FALLBACK_REGION_TERMS:
        if any(t in low for t in terms):
            return reg, []
    return "GLOBAL", []


def is_minor_local_story(headline: str, summary: str, source_count: int = 1) -> bool:
    """Return True if a story is domestic party-strategy, sub-national politics, or non-news fluff."""
    blob = f" {str(headline or '').lower()} {str(summary or '').lower()} "
    if any(m in blob for m in _NON_NEWS_FLUFF_MARKERS):
        return True
    if source_count < 2 and any(m in blob for m in _DOMESTIC_PARTY_COLUMN_MARKERS):
        return True
    has_local = any(m in blob for m in _LOCAL_POLITICS_MARKERS)
    if not has_local:
        return False
    if source_count >= 2:
        return False
    has_global_stakes = any(m in blob for m in _INTERNATIONAL_STAKES_MARKERS)
    return not has_global_stakes


def validate_country_region(iso2: str, region_tag: str) -> bool:
    """Verify that *iso2* legitimately belongs to *region_tag* (prevents AU->ASIA bugs)."""
    info = get_country(iso2)
    if info is None:
        return True
    return info.region == str(region_tag or "").strip().upper()


def _hex_rgb(hex_str: str) -> tuple[int, int, int]:
    s = str(hex_str or "#3B82F6").strip().lstrip("#")
    if len(s) != 6:
        return (59, 130, 246)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def render_flag_icon(iso2: str, width: int = 44, height: int = 30) -> Image.Image:
    """Render a crisp, deterministic vector national flag icon (RGBA) with subtle studio border."""
    info = get_country(iso2)
    img = Image.new("RGBA", (width, height), (18, 28, 48, 255))
    draw = ImageDraw.Draw(img)

    if info is None:
        # Clean stylized globe badge for GLOBAL multilateral stories
        draw.rectangle([0, 0, width, height], fill=(14, 52, 92, 255))
        cx, cy = width // 2, height // 2
        r = min(width, height) // 3
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(120, 220, 255, 255), width=2)
        draw.line([(cx - r, cy), (cx + r, cy)], fill=(120, 220, 255, 220), width=1)
        draw.line([(cx, cy - r), (cx, cy + r)], fill=(120, 220, 255, 220), width=1)
        draw.rectangle([0, 0, width - 1, height - 1], outline=(255, 255, 255, 160), width=1)
        return img

    c1 = _hex_rgb(info.flag_primary)
    c2 = _hex_rgb(info.flag_secondary)
    c3 = _hex_rgb(info.flag_tertiary)
    st = info.flag_style
    w, h = width, height

    if st == "h3":
        h1, h2 = h // 3, (2 * h) // 3
        draw.rectangle([0, 0, w, h1], fill=(*c1, 255))
        draw.rectangle([0, h1, w, h2], fill=(*c2, 255))
        draw.rectangle([0, h2, w, h], fill=(*c3, 255))
    elif st == "v3":
        w1, w2 = w // 3, (2 * w) // 3
        draw.rectangle([0, 0, w1, h], fill=(*c1, 255))
        draw.rectangle([w1, 0, w2, h], fill=(*c2, 255))
        draw.rectangle([w2, 0, w, h], fill=(*c3, 255))
    elif st in ("h2", "ua"):
        draw.rectangle([0, 0, w, h // 2], fill=(*c1, 255))
        draw.rectangle([0, h // 2, w, h], fill=(*c2, 255))
    elif st == "v2":
        draw.rectangle([0, 0, w // 3, h], fill=(*c2, 255))
        draw.rectangle([w // 3, 0, w, h], fill=(*c1, 255))
    elif st == "es":
        # Authentic 1:2:1 Spanish proportions + crest mark
        b = max(4, h // 4)
        draw.rectangle([0, 0, w, b], fill=(*c1, 255))
        draw.rectangle([0, b, w, h - b], fill=(*c2, 255))
        draw.rectangle([0, h - b, w, h], fill=(*c1, 255))
        draw.rectangle([w // 4 - 3, h // 2 - 4, w // 4 + 3, h // 2 + 4], fill=(*c1, 255))
    elif st == "sa":
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        draw.rectangle([w // 5, h // 2 - 4, (4 * w) // 5, h // 2 - 1], fill=(*c2, 255))
        draw.line([(w // 4, h // 2 + 4), ((3 * w) // 4, h // 2 + 4)], fill=(*c2, 255), width=2)
    elif st == "pk":
        sw = max(6, w // 4)
        draw.rectangle([0, 0, sw, h], fill=(*c2, 255))
        draw.rectangle([sw, 0, w, h], fill=(*c1, 255))
        cx, cy = sw + (w - sw) // 2, h // 2
        r = max(4, h // 4)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*c2, 255))
        draw.ellipse([cx - r + 3, cy - r - 1, cx + r + 3, cy + r - 1], fill=(*c1, 255))
        draw.ellipse([cx + 2, cy - 4, cx + 6, cy], fill=(*c2, 255))
    elif st == "in":
        h1, h2 = h // 3, (2 * h) // 3
        draw.rectangle([0, 0, w, h1], fill=(*c1, 255))
        draw.rectangle([0, h1, w, h2], fill=(*c2, 255))
        draw.rectangle([0, h2, w, h], fill=(*c3, 255))
        r = max(3, (h2 - h1) // 2 - 1)
        draw.ellipse([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r], outline=(0, 0, 128, 255), width=2)
    elif st == "jp":
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        r = max(5, h // 3 - 1)
        draw.ellipse([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r], fill=(*c2, 255))
    elif st == "kr":
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        r = max(5, h // 3 - 1)
        draw.pieslice([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r], 180, 360, fill=(*c2, 255))
        draw.pieslice([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r], 0, 180, fill=(*c3, 255))
    elif st == "cn":
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        draw.ellipse([5, 5, 13, 13], fill=(*c2, 255))
        draw.ellipse([15, 3, 18, 6], fill=(*c2, 255))
        draw.ellipse([17, 8, 20, 11], fill=(*c2, 255))
        draw.ellipse([15, 13, 18, 16], fill=(*c2, 255))
    elif st == "us":
        stripe_h = max(2, h // 7)
        for i in range(8):
            col = c2 if i % 2 == 0 else c3
            draw.rectangle([0, i * stripe_h, w, (i + 1) * stripe_h], fill=(*col, 255))
        draw.rectangle([0, 0, w // 2, h // 2 + 2], fill=(*c1, 255))
        for sy in range(3, h // 2, 5):
            for sx in range(4, w // 2 - 2, 6):
                draw.point((sx, sy), fill=(255, 255, 255, 255))
    elif st in ("gb", "au", "nz"):
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        if st == "gb":
            draw.line([(0, 0), (w, h)], fill=(255, 255, 255, 255), width=5)
            draw.line([(w, 0), (0, h)], fill=(255, 255, 255, 255), width=5)
            draw.line([(0, 0), (w, h)], fill=(*c2, 255), width=2)
            draw.line([(w, 0), (0, h)], fill=(*c2, 255), width=2)
            draw.rectangle([w // 2 - 4, 0, w // 2 + 4, h], fill=(255, 255, 255, 255))
            draw.rectangle([0, h // 2 - 4, w, h // 2 + 4], fill=(255, 255, 255, 255))
            draw.rectangle([w // 2 - 2, 0, w // 2 + 2, h], fill=(*c2, 255))
            draw.rectangle([0, h // 2 - 2, w, h // 2 + 2], fill=(*c2, 255))
        else:
            cw, ch = w // 2, h // 2
            draw.line([(0, 0), (cw, ch)], fill=(255, 255, 255, 255), width=3)
            draw.line([(cw, 0), (0, ch)], fill=(255, 255, 255, 255), width=3)
            draw.rectangle([cw // 2 - 2, 0, cw // 2 + 2, ch], fill=(255, 255, 255, 255))
            draw.rectangle([0, ch // 2 - 2, cw, ch // 2 + 2], fill=(255, 255, 255, 255))
            draw.rectangle([cw // 2 - 1, 0, cw // 2 + 1, ch], fill=(*c2, 255))
            draw.rectangle([0, ch // 2 - 1, cw, ch // 2 + 1], fill=(*c2, 255))
            star_col = (255, 255, 255, 255) if st == "au" else (*c2, 255)
            for sx, sy in ((int(w * 0.75), int(h * 0.28)), (int(w * 0.66), int(h * 0.50)), (int(w * 0.84), int(h * 0.48)), (int(w * 0.75), int(h * 0.76))):
                draw.ellipse([sx - 2, sy - 2, sx + 2, sy + 2], fill=star_col)
    elif st == "il":
        draw.rectangle([0, 0, w, h], fill=(*c2, 255))
        draw.rectangle([0, 3, w, 7], fill=(*c1, 255))
        draw.rectangle([0, h - 7, w, h - 3], fill=(*c1, 255))
        cx, cy = w // 2, h // 2
        draw.polygon([(cx, cy - 5), (cx - 5, cy + 3), (cx + 5, cy + 3)], outline=(*c1, 255))
        draw.polygon([(cx, cy + 5), (cx - 5, cy - 3), (cx + 5, cy - 3)], outline=(*c1, 255))
    elif st == "tr":
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        cx, cy = int(w * 0.42), h // 2
        r = max(5, h // 4)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*c2, 255))
        draw.ellipse([cx - r + 3, cy - r + 1, cx + r + 3, cy + r - 1], fill=(*c1, 255))
        draw.ellipse([cx + r + 2, cy - 2, cx + r + 6, cy + 2], fill=(*c2, 255))
    elif st == "ca":
        w1 = w // 4
        draw.rectangle([0, 0, w1, h], fill=(*c1, 255))
        draw.rectangle([w1, 0, w - w1, h], fill=(*c2, 255))
        draw.rectangle([w - w1, 0, w, h], fill=(*c1, 255))
        cx, cy = w // 2, h // 2
        draw.polygon([(cx, cy - 6), (cx - 5, cy + 1), (cx, cy + 5), (cx + 5, cy + 1)], fill=(*c1, 255))
    elif st == "br":
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        draw.polygon([(w // 2, 4), (w - 5, h // 2), (w // 2, h - 4), (5, h // 2)], fill=(*c2, 255))
        r = max(4, h // 5)
        draw.ellipse([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r], fill=(*c3, 255))
    elif st == "za":
        draw.rectangle([0, 0, w, h // 2], fill=(*c3, 255))
        draw.rectangle([0, h // 2, w, h], fill=(0, 35, 149, 255))
        draw.polygon([(0, 0), (w // 2, h // 2), (0, h)], fill=(0, 0, 0, 255))
        draw.line([(0, 2), (w // 2, h // 2), (w, h // 2)], fill=(*c1, 255), width=5)
        draw.line([(0, h - 2), (w // 2, h // 2)], fill=(*c1, 255), width=5)
    elif st == "ch":
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        cx, cy = w // 2, h // 2
        draw.rectangle([cx - 3, cy - 8, cx + 3, cy + 8], fill=(*c2, 255))
        draw.rectangle([cx - 8, cy - 3, cx + 8, cy + 3], fill=(*c2, 255))
    elif st == "nordic":
        draw.rectangle([0, 0, w, h], fill=(*c1, 255))
        cx = int(w * 0.36)
        draw.rectangle([cx - 3, 0, cx + 3, h], fill=(*c2, 255))
        draw.rectangle([0, h // 2 - 3, w, h // 2 + 3], fill=(*c2, 255))
    else:
        draw.rectangle([0, 0, w, h // 2], fill=(*c1, 255))
        draw.rectangle([0, h // 2, w, h], fill=(*c2, 255))

    draw.rectangle([0, 0, w - 1, height - 1], outline=(255, 255, 255, 160), width=1)
    return img
