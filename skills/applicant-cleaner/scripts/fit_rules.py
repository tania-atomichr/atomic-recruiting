"""THE APPLICANT FIT FILTER'S RULES. Pure functions: no Teamtailor, no network, no model.

The applicant version of the sourcing app's list cleaner: take out, cheaply and before anyone or the
ATS's AI reads them, applicants who are CLEARLY not a fit on what they already told us:
  * their current job (title and company, from the CV),
  * where they live (their answer to "Where are you based?", never the profile's country field,
    which applicants fill with anything),
  * how long they have worked (CV dates), what they want (the availability answer),
  * and whether this client's search already turned them down at screening or later.

It is NOT about fake or real (that is applicant-spam-scan). Anything unclear leaves the person
alone: a rule fires only on a fact it can read.

Every rule reads its settings from one dict per role (see `role_settings` in fit_role.py and
the SKILL.md), filled from the role's brief, never typed per search by the admin.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Optional

NOTE_OPENER = "Not a fit for this role on first read"   # one comment on the APPLICATION; no tags, ever


def fold(s) -> str:
    t = unicodedata.normalize("NFKD", str(s or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("’", "'")
    return " ".join(t.lower().split())


def has(words, text: str) -> str:
    """The first of `words` found in `text` as a whole word or phrase, or ""."""
    for w in words:
        if w and re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text):
            return w
    return ""


# ── the current job, from CV text ─────────────────────────────────────────────────────────────
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE = rf"(?:{MONTH}\s*,?\s*'?\d{{2,4}}|\d{{1,2}}\s*/\s*\d{{2,4}}|\d{{4}})"
OPEN_END = r"(?:present|current|currently|now|today|ongoing|to date)"
OPEN_RANGE = re.compile(rf"({DATE})\s*(?:-|–|—|to|until)\s*{OPEN_END}", re.I)
ANY_RANGE = re.compile(rf"({DATE})\s*(?:-|–|—|to|until)\s*(?:({DATE})|{OPEN_END})", re.I)
# "Software Engineer at Jabil, August 2025 - Present" (Teamtailor's own parsed CV text reads like this)
AT_LINE = re.compile(rf"^(?P<title>[^|•]{{2,90}}?)\s+(?:at|@)\s+(?P<company>[^,|•]{{2,80}}?)\s*[,|·•–—-]\s*{DATE}", re.I)
SECTION = re.compile(r"^(?:work |professional |relevant |employment )?(?:experience|employment|work history|"
                     r"career history|professional background)\s*:?$", re.I)
NOT_A_JOB = re.compile(r"volunteer|mentor\b|open[- ]source|hackathon|bootcamp|teaching assistant|"
                       r"\b(?:b\.?s\.?|m\.?s\.?|bachelor|master|ph\.?d|degree|university|college|school|"
                       r"certificat\w*|coursework|gpa)\b", re.I)
EDUCATION = re.compile(r"\b(?:university|college|school|bachelor|master|b\.?sc?\b|m\.?sc?\b|ph\.?d|degree|"
                       r"education|coursework|gpa|graduated|institute of technology)\b", re.I)
PLACE_ONLY = re.compile(r"^(?i:remote|hybrid|on[- ]?site)?[\s,|-]*(?:[A-Z][A-Za-z .'-]+,\s*[A-Z]{2}\b|remote|hybrid)"
                        r"[\s,|()-]*(?:usa?|united states)?[\s)]*$")


def _spaced_header(line: str) -> bool:
    """'E X PE RI ENCE', 'P ROFESSIONAL E XPERIENCE': a section header a PDF split into letters."""
    squashed = re.sub(r"[^a-z]", "", line.lower())
    return bool(re.fullmatch(r"(?:work|professional|relevant)?(?:experience|employment|workhistory)", squashed))


def _junk(line: str) -> bool:
    """A line that cannot hold a title or an employer: a header, a skills list, a place, a sentence."""
    l = line.strip(" |,;:-–—·•()")
    if len(l) < 2 or len(l) > 90 or SECTION.match(l) or _spaced_header(l):
        return True
    if re.match(r"^[•●▪◦*\-–]", line.strip()):
        return True
    if l.endswith(",") or line.strip().endswith(",") or l.count(",") >= 3:
        return True                      # "Git, Docker, AWS," is a skills list
    if PLACE_ONLY.match(l) or re.fullmatch(r"(?:remote|hybrid|on[- ]?site)", l, re.I):
        return True
    if l.endswith(".") and (len(l.split()) > 6 or l[:1].islower()):
        return True                      # a sentence or its tail
    if l[:1].islower() and len(l.split()) <= 3:
        return True                      # "systems." "responsiveness"
    if re.fullmatch(r"(?i)(?:date|dates|timeframe|period|duration|location|title|company|role|position|employer|"
                    r"present|current|skills|technologies|tech stack|stack|tools)s?:?", l):
        return True
    if re.fullmatch(r"(?i)[A-Za-z .'-]+,\s*(?:usa?|united states)", l) or re.fullmatch(r"(?i)(?:usa?|united states)", l):
        return True                      # "Texas, USA"
    return False


def _parts(text: str) -> list:
    return [p.strip(" ,;:-–—·•()") for p in re.split(r"\s+[|·•–—]\s+|\s*\|\s*|\s+-\s+", text) if p.strip(" ,;:-–—·•()")]


HEADER_PREFIX = re.compile(r"^\W*(?:work |professional |relevant )?(?:experience|employment history|work history)\W+", re.I)


def current_job(text: str) -> dict:
    """{title, company, line} of the job with an open end date nearest the top of the experience part.
    Empty strings when no current job can be read (the person is then left alone)."""
    lines = [" ".join(l.split()) for l in (text or "").splitlines()]
    lines = [HEADER_PREFIX.sub("", l) if not _spaced_header(l) and not SECTION.match(l) else l for l in lines]
    lines = [l for l in lines if l]
    start = next((i for i, l in enumerate(lines) if (SECTION.match(l) or _spaced_header(l)) and len(l) < 40), 0)
    for i in range(start, len(lines)):
        line = lines[i]
        m = AT_LINE.match(line)
        if m and OPEN_RANGE.search(line) and not NOT_A_JOB.search(line):
            return {"title": m.group("title").strip(), "company": m.group("company").strip(), "line": line[:200]}
        m = OPEN_RANGE.search(line)
        if not m or NOT_A_JOB.search(line):
            continue
        rest = (line[:m.start()] + " " + line[m.end():]).strip(" |,;:-–—·•()")
        near = [p for p in _parts(rest) if not _junk(p)] if len(re.sub(r"[^A-Za-z]", "", rest)) >= 3 else []
        j = i - 1
        while j >= max(start, i - 3) and len(near) < 2:
            if _junk(lines[j]) or ANY_RANGE.search(lines[j]):
                if ANY_RANGE.search(lines[j]) or SECTION.match(lines[j]) or _spaced_header(lines[j]):
                    break
                j -= 1
                continue
            near = [p for p in _parts(lines[j]) if not _junk(p)] + near
            j -= 1
        k = i + 1
        while len(near) < 2 and k < min(len(lines), i + 3):
            if not _junk(lines[k]) and not ANY_RANGE.search(lines[k]):
                near += [p for p in _parts(lines[k]) if not _junk(p)]
            k += 1
        if not near:
            continue
        title, company = _split(near)
        return {"title": title, "company": company, "line": " | ".join(near)[:200]}
    return {"title": "", "company": "", "line": ""}


TITLE_HINT = re.compile(r"\b(engineer\w*|developer|programmer|architect|manager|director|lead|head|chief|cto|ceo|"
                        r"founder|owner|analyst|designer|specialist|consultant|scientist|officer|president|vp|"
                        r"intern|associate|coordinator|administrator|strategist|recruiter|accountant|"
                        r"representative|executive|sre|devops|swe|staff|principal|senior|junior|sr\.?|jr\.?)\b", re.I)


def _split(parts: list) -> tuple:
    """(title, company) from the pieces near a dated line."""
    for p in parts:
        m = re.match(r"(.+?)\s+(?:at|@)\s+(.+)", p)
        if m and TITLE_HINT.search(m.group(1)):
            return m.group(1).strip(), m.group(2).strip()
    if len(parts) == 1:
        p = parts[0]
        m = re.match(r"(.+?)\s+(?:at|@)\s+(.+)", p)
        if m:
            return m.group(1).strip(), m.group(2).strip()
        if "," in p:
            a, b = [x.strip() for x in p.split(",", 1)]
            return (a, b) if TITLE_HINT.search(a) else (b, a) if TITLE_HINT.search(b) else (p, "")
        return (p, "") if TITLE_HINT.search(p) else ("", p)
    titled = [p for p in parts if TITLE_HINT.search(p)]
    title = titled[0] if titled else parts[0]
    company = next((p for p in parts if p is not title and not TITLE_HINT.search(p)), "")
    if not company:
        company = next((p for p in parts if p is not title), "")
    return title, company


def current_from_summary(html: str) -> dict:
    """Teamtailor's own CV summary ("Current role: Title \u00b7 Company, Month YYYY \u2013 Present / ...").
    Only that exact shape is used; any other text in the field (a recruiter's summary) is ignored."""
    empty = {"title": "", "company": "", "line": ""}
    text = re.sub(r"<[^>]+>", "\n", html or "")
    text = text.replace("&amp;", "&").replace("&nbsp;", " ")
    m = re.search(r"Current role:\s*([^\n/]+)", text)
    if not m or "\u00b7" not in m.group(1):
        return empty
    line = m.group(1).strip()
    title, rest = line.split("\u00b7", 1)
    company = re.split(r",\s*(?:[A-Z][a-z]+\s+)?\d{4}", rest, maxsplit=1)[0].strip(" ,.")
    title = title.strip(" ,.")
    if not title or not company:
        return empty
    return {"title": title, "company": company, "line": line[:160]}


def summary_text(html: str) -> str:
    """Teamtailor's CV summary as plain lines (its role lines carry the dates years_worked reads)."""
    text = re.sub(r"<[^>]+>", "\n", html or "")
    return text.replace("&amp;", "&").replace("&nbsp;", " ")


def years_worked(text: str, today: Optional[date] = None) -> Optional[int]:
    """Whole years since the first job on the CV (education lines skipped). None when fewer than two
    dated jobs can be read: too little to judge."""
    year = (today or date.today()).year
    starts = []
    for line in (text or "").splitlines():
        if EDUCATION.search(line):
            continue
        for m in ANY_RANGE.finditer(line):
            y = re.search(r"(\d{4}|\d{2})\s*$", m.group(1))
            if not y:
                continue
            v = int(y.group(1))
            v = v + 2000 if v < 100 and v <= year % 100 else (v + 1900 if v < 100 else v)
            if 1965 <= v <= year:
                starts.append(v)
    if len(starts) < 2:
        return None
    return year - min(starts)


# ── where they live, from the "Where are you based?" answer ───────────────────────────────────
US_STATES = {"alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
             "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA",
             "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
             "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD", "massachusetts": "MA",
             "michigan": "MI", "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT",
             "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM",
             "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
             "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
             "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
             "virginia": "VA", "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
             "district of columbia": "DC"}
ABBR = {v.lower(): v for v in US_STATES.values()}
# Cities big enough that a bare name means the US one. With their state, so a state rule applies.
US_CITIES = {"new york city": "NY", "nyc": "NY", "manhattan": "NY", "brooklyn": "NY", "queens": "NY", "bronx": "NY",
             "los angeles": "CA", "san francisco": "CA", "san diego": "CA", "san jose": "CA", "sacramento": "CA",
             "oakland": "CA", "irvine": "CA", "palo alto": "CA", "mountain view": "CA", "sunnyvale": "CA",
             "santa clara": "CA", "cupertino": "CA", "fremont": "CA", "berkeley": "CA", "pasadena": "CA",
             "santa monica": "CA", "long beach": "CA", "fresno": "CA", "menlo park": "CA", "redwood city": "CA",
             "san mateo": "CA", "san bruno": "CA", "torrance": "CA", "daly city": "CA", "hayward": "CA",
             "milpitas": "CA", "los gatos": "CA", "walnut creek": "CA", "pleasanton": "CA", "san ramon": "CA",
             "dublin, ca": "CA", "burlingame": "CA", "south san francisco": "CA", "foster city": "CA",
             "culver city": "CA", "burbank": "CA", "glendale, ca": "CA", "anaheim": "CA", "riverside": "CA",
             "huntington beach": "CA", "newport beach": "CA", "costa mesa": "CA", "carlsbad": "CA",
             "santa barbara": "CA", "santa cruz": "CA", "chula vista": "CA", "bakersfield": "CA",
             "stockton": "CA", "modesto": "CA", "roseville": "CA", "davis, ca": "CA", "bay area": "CA", "silicon valley": "CA", "socal": "CA", "norcal": "CA",
             "seattle": "WA", "bellevue": "WA", "redmond": "WA", "kirkland": "WA", "tacoma": "WA", "spokane": "WA",
             "boston": "MA", "somerville": "MA", "chicago": "IL", "houston": "TX", "dallas": "TX", "austin": "TX",
             "san antonio": "TX", "fort worth": "TX", "plano": "TX", "el paso": "TX", "amarillo": "TX",
             "phoenix": "AZ", "scottsdale": "AZ", "tempe": "AZ", "tucson": "AZ", "denver": "CO", "boulder": "CO",
             "atlanta": "GA", "miami": "FL", "orlando": "FL", "tampa": "FL", "jacksonville": "FL",
             "charlotte": "NC", "raleigh": "NC", "durham": "NC", "nashville": "TN", "memphis": "TN",
             "detroit": "MI", "minneapolis": "MN", "st. louis": "MO", "saint louis": "MO", "kansas city": "MO",
             "columbus": "OH", "cleveland": "OH", "cincinnati": "OH", "indianapolis": "IN", "milwaukee": "WI",
             "pittsburgh": "PA", "philadelphia": "PA", "baltimore": "MD", "portland": "OR", "salt lake city": "UT",
             "las vegas": "NV", "omaha": "NE", "des moines": "IA", "louisville": "KY", "new orleans": "LA",
             "oklahoma city": "OK", "albuquerque": "NM", "boise": "ID", "issaquah": "WA", "jersey city": "NJ",
             "hoboken": "NJ", "arlington, va": "VA", "alexandria, va": "VA", "bethesda": "MD"}
# The big coastal metros a role can leave out, by name. A rule names them by key.
METROS = {
    "new york": ("new york city", "nyc", "manhattan", "brooklyn", "queens", "bronx", "staten island", "jersey city",
                 "hoboken", "newark", "long island", "long island city", "levittown", "yonkers", "white plains",
                 "new rochelle", "stamford", "greenwich", "parsippany", "edison", "paterson", "hackensack",
                 "montclair", "morristown", "new york, ny", "new york ny"),
    "seattle": ("seattle", "bellevue", "redmond", "kirkland", "issaquah", "sammamish", "renton", "kent, wa",
                "bothell", "everett", "tacoma", "lynnwood", "shoreline", "north bend", "normandy park", "burien",
                "federal way", "mercer island", "woodinville", "puyallup"),
    "boston": ("boston", "cambridge, ma", "cambridge ma", "somerville", "andover", "waltham", "newton, ma",
               "quincy, ma", "brookline", "framingham", "lowell", "burlington, ma", "woburn", "lexington, ma",
               "medford, ma", "malden", "needham", "wellesley", "natick"),
    "washington dc": ("washington, dc", "washington dc", "washington d.c", "dc metro", "arlington, va", "alexandria, va",
                      "bethesda", "tysons", "mclean", "reston", "herndon", "fairfax", "falls church", "vienna, va",
                      "silver spring", "rockville", "gaithersburg", "derwood", "germantown, md", "college park",
                      "ashburn", "leesburg", "chantilly", "annandale", "springfield, va", "woodbridge, va",
                      "potomac", "chevy chase", "bowie", "laurel, md"),
    "san francisco": ("san francisco", "bay area", "silicon valley", "oakland", "san jose", "palo alto", "san bruno"),
    "los angeles": ("los angeles", "santa monica", "pasadena", "culver city", "torrance"),
}
COUNTRIES = {
    "US": ("usa", "u.s.a", "u.s.", "united states", "united states of america", "us", "america"),
    "CA": ("canada",), "MX": ("mexico", "méxico"), "BR": ("brazil", "brasil"), "AR": ("argentina",),
    "CO": ("colombia",), "CL": ("chile",), "PE": ("peru", "perú"), "UY": ("uruguay",), "VE": ("venezuela",),
    "EC": ("ecuador",), "BO": ("bolivia",), "PY": ("paraguay",), "CR": ("costa rica",), "PA": ("panama",),
    "GT": ("guatemala",), "HN": ("honduras",), "SV": ("el salvador",), "NI": ("nicaragua",),
    "DO": ("dominican republic", "republica dominicana", "república dominicana"), "PR": ("puerto rico",),
    "CU": ("cuba",), "JM": ("jamaica",),
    "IN": ("india",), "PK": ("pakistan",), "BD": ("bangladesh",), "LK": ("sri lanka",), "NP": ("nepal",),
    "NG": ("nigeria",), "KE": ("kenya",), "GH": ("ghana",), "EG": ("egypt",), "ZA": ("south africa",),
    "MA": ("morocco",), "ET": ("ethiopia",), "UG": ("uganda",),
    "PH": ("philippines",), "VN": ("vietnam",), "ID": ("indonesia",), "CN": ("china",), "JP": ("japan",),
    "KR": ("korea", "south korea"), "SG": ("singapore",), "MY": ("malaysia",), "TH": ("thailand",),
    "TW": ("taiwan",), "HK": ("hong kong",),
    "UA": ("ukraine",), "RU": ("russia",), "BY": ("belarus",), "PL": ("poland",), "RO": ("romania",),
    "RS": ("serbia",), "BG": ("bulgaria",), "HU": ("hungary",), "CZ": ("czech republic", "czechia"),
    "DE": ("germany",), "FR": ("france",), "ES": ("spain",), "PT": ("portugal",), "IT": ("italy",),
    "NL": ("netherlands",), "BE": ("belgium",), "CH": ("switzerland",), "AT": ("austria",),
    "GB": ("united kingdom", "uk", "england", "scotland", "wales", "london"), "IE": ("ireland",),
    "SE": ("sweden",), "NO": ("norway",), "DK": ("denmark",), "FI": ("finland",), "GR": ("greece",),
    "TR": ("turkey", "türkiye"), "IL": ("israel",), "AE": ("uae", "united arab emirates", "dubai"),
    "SA": ("saudi arabia",), "AU": ("australia",), "NZ": ("new zealand",),
    "AM": ("armenia",), "GE": ("georgia (country)",), "KZ": ("kazakhstan",), "AZ": ("azerbaijan",),
}


def read_place(answer: str) -> dict:
    """{country, state, metro, text}: what the answer says, or None for each part it does not say."""
    a = fold(answer)
    out = {"country": None, "state": None, "metro": None, "text": (answer or "").strip()[:80]}
    if not a or len(re.sub(r"[^a-z]", "", a)) < 2:
        return out
    for metro, names in METROS.items():
        if has(names, a):
            out["metro"] = metro
            break
    if out["metro"] is None and re.fullmatch(r"new york(?:,? (?:ny|usa?|united states))?", a):
        out["metro"] = "new york"       # "New York" with nothing else means the city
    for name, ab in US_STATES.items():
        if has([name], a) and not (name == "georgia" and has(["georgia (country)", "tbilisi"], a)) \
                and not (name == "washington" and has(["washington dc", "washington, dc", "washington d.c"], a)):
            out["state"] = ab
            break
    if not out["state"]:
        m = re.search(r",\s*([a-z]{2})\b", a) or re.search(r"\b([a-z]{2})\s*,?\s*(?:usa?|united states)\b", a)
        if m and m.group(1) in ABBR:
            out["state"] = ABBR[m.group(1)]
    if not out["state"]:
        city = has(US_CITIES, a)
        if city:
            out["state"] = US_CITIES[city]
    if out["metro"] in ("washington dc",):
        out["state"] = out["state"] if out["state"] in ("VA", "MD") else "DC"
    for code, names in COUNTRIES.items():
        if code == "US":
            continue
        if has(names, a):
            out["country"] = code
            break
    if out["country"] is None and (out["state"] or has(COUNTRIES["US"], a)):
        out["country"] = "US"
    if out["country"] and out["country"] != "US":
        out["state"] = out["metro"] = None if out["country"] != "US" else out["state"]
    return out


def place_of(answer: str, cv_text: str = "") -> dict:
    """Where they live comes from the "Where are you based?" answer ONLY (the user's rule). The CV is never
    read for place: it fills in nothing, and nothing from it reaches a note."""
    return read_place(answer)


def place_reason(place: dict, rule: dict) -> Optional[str]:
    """The reason they live outside where the role hires, or None (in, or cannot tell).
    rule = {"countries": ["US"], "exclude_states": ["CA"], "exclude_metros": ["new york", ...]}"""
    if not rule:
        return None
    countries = [c.upper() for c in rule.get("countries") or []]
    if place.get("country") and countries and place["country"] not in countries:
        return f"lives outside where this role hires ({place['text']})"
    if place.get("state") and place["state"] in [s.upper() for s in rule.get("exclude_states") or []]:
        return f"lives in a state this client cannot hire in ({place['text']})"
    if place.get("metro") and place["metro"] in [m.lower() for m in rule.get("exclude_metros") or []]:
        return f"lives in a metro area this role leaves out ({place['text']})"
    return None


# ── availability ──────────────────────────────────────────────────────────────────────────────
FULL_TIME = re.compile(r"full[\s-]?time|\bft\b|40\s*(?:hours|hrs|h)\b|tiempo completo", re.I)
ONLY_HOURLY = re.compile(r"\b(?:hourly|per hour|part[\s-]?time|freelance|project[\s-]?based|by the hour|"
                         r"(?:10|15|20|25|30)\s*(?:hours|hrs|h)\s*(?:a|per|/)?\s*week|medio tiempo)\b", re.I)
ONLY_LEAD = re.compile(r"\b(?:only|just)\b[^.]{0,30}\b(?:leadership|management|manager|director|cto|head of|executive)\b|"
                       r"\b(?:leadership|management|director|executive|cto)\s+(?:roles?|positions?)\s+only\b", re.I)


def availability_reason(answer: str, full_time_role: bool) -> Optional[str]:
    """On a full-time role: out when the answer asks only for hourly or part-time work, or only for a
    leadership role. Open to full-time (or both) stays."""
    a = (answer or "").strip()
    if not a or not full_time_role:
        return None
    if ONLY_LEAD.search(a):
        return f"wants a leadership role only (“{a[:60]}”)"
    if ONLY_HOURLY.search(a) and not FULL_TIME.search(a):
        return f"wants hourly or part-time work only (“{a[:60]}”)"
    return None


# ── title, level and company ──────────────────────────────────────────────────────────────────
FAMILIES = {
    "software engineering": r"software|engineer\w*|developer|programmer|swe|full[\s-]?stack|front[\s-]?end|"
                            r"back[\s-]?end|devops|sre|site reliability|architect|ios|android|mobile|platform|"
                            r"tech(?:nical)? lead|member of technical staff|mts|coder|machine learning|ml\b|ai\b",
    "product": r"product (?:manager|owner|lead|specialist|ops|operations|analyst)|program manager|"
               r"project manager|implementation|qa|quality|tester|business analyst",
    "design": r"design\w*|ux|ui\b|user experience|product designer",
    "marketing": r"marketing|marketer|growth|seo|sem|paid (?:media|social|ads|search)|media buyer|"
                 r"performance|ads? specialist|campaign|content|brand|social media|creative strateg",
    "recruiting": r"recruit\w*|sourc\w*|talent|people partner|hr\b|human resources",
    "accounting": r"accountant|accounting|cpa|bookkeep\w*|controller|tax|audit\w*|finance|financial analyst",
    "sales": r"sales|account executive|business development|bdr|sdr|account manager|customer success",
    "data": r"data|analytics|analyst|scientist|bi\b|business intelligence",
    "support": r"support|customer service|customer experience|help ?desk",
}
TOO_SENIOR = re.compile(r"\b(?:vp|vice president|director|cto|cio|chief|head of|svp|evp|president)\b", re.I)
TOO_JUNIOR = re.compile(r"\b(?:intern|internship|junior|jr\.?|entry[\s-]level|trainee|apprentice|student|"
                        r"graduate assistant|research assistant|teaching assistant)\b", re.I)
FOUNDER = re.compile(r"\b(?:founder|co-?founder|cofounder|owner|ceo|fundador\w*|due[ñn]o)\b", re.I)
NOT_FOUNDER = re.compile(r"\b(?:product|process|service|platform|data|feature|technical|tech|project|business process)"
                         r"\s+owners?\b|\b(?:to|for|of)\s+(?:the\s+)?ceo\b", re.I)
FREELANCE = re.compile(r"\b(?:freelance\w*|self[\s-]?employed|independent (?:consultant|contractor|developer)|"
                       r"independiente|aut[oó]nomo|upwork|fiverr)\b", re.I)
FREELANCE_COMPANY = re.compile(r"^(?:freelance\w*|self[\s-]?employed|independent(?: projects?| work| consulting)?|"
                               r"personal projects?|side projects?|various clients|multiple clients|contract|"
                               r"contractor|consulting|confidential|stealth(?: startup)?|[a-z0-9-]*builds?[a-z0-9-]*\.(?:com|io|dev))$", re.I)
STAFFING = re.compile(r"\b(?:staffing|recruit\w*|headhunt\w*|talent solutions|robert half|randstad|adecco|"
                      r"teksystems|insight global|kforce|aerotek|toptal|turing|andela|revelo|crossover|"
                      r"x-team|gun\.io|upwork|fiverr|manpower|kelly services|hays|michael page)\b", re.I)
ENTERPRISE = ("google", "alphabet", "amazon", "amazon web services", "aws", "meta", "facebook", "instagram",
              "whatsapp", "apple", "microsoft", "linkedin", "github", "netflix", "oracle", "ibm", "intel", "cisco",
              "salesforce", "adobe", "nvidia", "uber", "airbnb", "twitter", "x corp", "paypal", "ebay",
              "walmart", "target", "costco", "kroger", "jpmorgan", "jp morgan", "jpmorgan chase", "chase",
              "bank of america", "wells fargo", "citi", "citibank", "citigroup", "goldman sachs", "morgan stanley",
              "capital one", "american express", "visa", "mastercard", "deloitte", "accenture", "pwc", "kpmg",
              "ernst & young", "ey", "mckinsey", "boston consulting group", "bcg", "bain", "boeing",
              "lockheed martin", "raytheon", "northrop grumman", "general dynamics", "general electric", "ge",
              "general motors", "ford", "tesla", "spacex", "spotify", "atlassian", "notion", "stripe", "shopify",
              "intuit", "vmware", "broadcom", "dell", "hp", "hewlett packard", "hpe", "qualcomm", "sap",
              "servicenow", "workday", "snowflake", "databricks", "doordash", "lyft", "instacart", "expedia",
              "booking.com", "robinhood", "coinbase", "block", "square", "twilio", "dropbox", "pinterest", "snap",
              "bytedance", "tiktok", "openai", "anthropic", "samsung", "sony", "siemens", "honeywell", "3m",
              "pfizer", "johnson & johnson", "merck", "abbvie", "unitedhealth", "unitedhealth group", "optum",
              "humana", "cvs", "cvs health", "anthem", "elevance", "kaiser permanente", "cigna", "aetna",
              "verizon", "at&t", "t-mobile", "comcast", "charter", "disney", "warner bros", "state farm",
              "allstate", "progressive", "geico", "usaa", "liberty mutual", "nike", "starbucks", "mcdonald's",
              "home depot", "lowe's", "best buy", "fedex", "ups", "delta", "united airlines", "american airlines",
              "fidelity", "vanguard", "charles schwab", "bloomberg", "exelon", "jabil", "tata consultancy services",
              "infosys", "wipro", "cognizant", "capgemini", "hcl", "tech mahindra", "epam")
BIG_HEADCOUNT = ("10001+", "10,001+", "5001-10000", "5,001-10,000", "10001", "10000+")
OUTSOURCING = re.compile(r"outsourc|consultanc|consulting|software factory|services firm|it services|"
                         r"nearshore|offshore|body ?shop|staff augmentation|development agency|dev shop", re.I)


def company_key(name: str) -> str:
    c = fold(re.split(r"\s[|·]\s|\|", str(name or ""))[0])
    c = re.sub(r"\(.*?\)", " ", c)
    c = re.sub(r"\b(?:inc|llc|ltd|l\.l\.c|corp|corporation|co|company|group|plc|gmbh|s\.a|sa|limited)\b\.?", " ", c)
    return " ".join(re.sub(r"[^a-z0-9&.' -]", " ", c).split()).strip(" ,.-")


def company_size(company: str, facts: dict) -> tuple:
    """(size, kind, source): the company's size word and kind from the saved facts (the sourcing app's company
    list, kept in fit_companies.json), else from the built-in big-company list. Empty when unknown."""
    k = company_key(company)
    if not k:
        return "", "", ""
    f = facts.get(k) or {}
    size, kind = (f.get("size") or "").lower(), f.get("kind") or ""
    if not size and str(f.get("headcount") or "").replace(" ", "") in BIG_HEADCOUNT:
        size = "enterprise"
    if size or kind:
        return size, kind, "company list"
    if k in ENTERPRISE or has(ENTERPRISE, k) and len(k.split()) <= 4:
        return "enterprise", "", "big-company list"
    return "", "", ""


def family_of(text: str) -> set:
    return {name for name, rx in FAMILIES.items() if re.search(r"\b(?:" + rx + r")", text or "", re.I)}


def judge(person: dict, s: dict, facts: Optional[dict] = None) -> list:
    """The reasons this applicant is clearly not a fit, in plain words. [] = stays.
    person: {title, company, line, years, place (read_place), availability, rejected_before}
    s (role settings): {family, senior, min_years, full_time, client_names, place, small_company,
                        outsourcing_out}"""
    facts = facts or {}
    title, company = person.get("title") or "", person.get("company") or ""
    out = []
    if title or company:
        whole = f"{title} | {company}"
        if FREELANCE.search(whole) or FREELANCE_COMPANY.match(fold(company)):
            out.append(f"works for themselves now ({(title or company)[:60]})")
        elif FOUNDER.search(NOT_FOUNDER.sub(" ", title)):
            out.append(f"founder or owner of their own company ({title[:60]})")
        if company and has([fold(n) for n in s.get("client_names") or []], fold(company)):
            out.append(f"works at the client ({company[:40]})")
        if company and STAFFING.search(company):
            out.append(f"works at a staffing firm or talent marketplace ({company[:40]})")
        if title and TOO_SENIOR.search(title) and not s.get("senior_ok"):
            out.append(f"too senior for this seat ({title[:60]})")
        if title and s.get("senior") and TOO_JUNIOR.search(title):
            out.append(f"too junior for a senior seat ({title[:60]})")
        fam = s.get("family")
        if title and fam and not (family_of(title) & set([fam] + list(s.get("family_also") or []))) \
                and not FOUNDER.search(title) and not FREELANCE.search(title) and TITLE_HINT.search(title):
            out.append(f"current job is a different line of work ({title[:60]})")
        size, kind, src = company_size(company, facts)
        if size == "enterprise" and s.get("small_company"):
            out.append(f"works at a big company ({company[:40]}); this role is a small startup team")
        if kind and s.get("outsourcing_out") and OUTSOURCING.search(kind):
            out.append(f"works at an outsourcing or consulting firm ({company[:40]})")
    yrs = person.get("years")
    if yrs is not None and s.get("min_years") and yrs < int(s["min_years"]):
        out.append(f"about {yrs} years of work on the CV; this seat needs {s['min_years']}+")
    pr = place_reason(person.get("place") or {}, s.get("place") or {})
    if pr:
        out.append(pr)
    av = availability_reason(person.get("availability") or "", bool(s.get("full_time")))
    if av:
        out.append(av)
    if person.get("rejected_before"):
        out.append(person["rejected_before"])
    return out


# The reason tags: facts about WHY the cleaner took someone out, never a verdict on the person.
# Teamtailor keeps tags on the person, so each starts with "cleaner:" and the comment on the
# application says which job.
TAG_BIG_COMPANY = "cleaner: big company"
TAG_LOCATION = "cleaner: location"
TAG_OTHER = "cleaner: other"
REASON_TAGS_PREFIX = "cleaner: "


def outside_tag(rule: Optional[dict] = None) -> str:
    countries = [c.upper() for c in ((rule or {}).get("countries") or [])]
    return f"cleaner: outside {countries[0]}" if len(countries) == 1 else "cleaner: outside country"


def reason_tags(reasons: list, place_rule: Optional[dict] = None) -> list:
    """The reason tags for a not-a-fit applicant's reasons: big company, location (an excluded state
    or metro), outside the hiring country, or other (everything else). [] when they stay."""
    tags = set()
    for r in reasons:
        if r.startswith("works at a big company"):
            tags.add(TAG_BIG_COMPANY)
        elif r.startswith("lives outside where this role hires"):
            tags.add(outside_tag(place_rule))
        elif r.startswith(("lives in a state this client cannot hire in", "lives in a metro area this role leaves out")):
            tags.add(TAG_LOCATION)
        else:
            tags.add(TAG_OTHER)
    return sorted(tags)


def note_text(reasons: list, job_title: str = "") -> str:
    role = f" ({job_title.strip()[:80]})" if job_title and job_title.strip() else ""
    return (f"{NOTE_OPENER}{role}: " + "; ".join(reasons) + ". "
            "Rules only (title, company, place, years, availability), no AI. "
            "About this application only: their other applications are not touched.")
