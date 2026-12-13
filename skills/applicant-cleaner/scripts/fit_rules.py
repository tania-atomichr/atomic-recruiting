"""THE APPLICANT CLEANER'S RULES. Pure functions: no Teamtailor, no network, no model.

The applicant version of the sourcing app's list cleaner. It takes out only a SURE No, cheaply and
before anyone or the ATS's AI reads them, on what applicants already told us:
  * their jobs over the last 4 years (titles and companies, from Teamtailor's CV summary),
  * where they live (their answer to "Where are you based?", never the profile's country field,
    which applicants fill with anything), against the role's market,
  * their pay ask, their English self-rating and their availability (the application answers),
  * how long they have worked (CV dates),
  * and whether this client's search already turned them down at screening or later.

Anyone unclear stays for applicant-tiering, which scores the soft cases (big company, freelance,
a nearby country, a recent switch). A rule fires only on a fact it can read.

It is NOT about fake or real (that is applicant-spam-scan).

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
                        r"intern|associate|coordinator|administrator|strategist|recruiter|accountant|advis[oe]r|lecturer|"
                        r"instructor|teacher|professor|"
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
    m = re.search(r"(?:Current|Last|Latest|Most recent) role:\s*([^\n/]+)", text, re.I)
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


MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                       "nov", "dec"), 1)}
SUMMARY_ROLE = re.compile(rf"(?P<title>[^\u00b7\n]{{2,90}}?)\s*\u00b7\s*(?P<company>[^\n]{{1,80}}?),\s*"
                          rf"(?P<start>{DATE})\s*(?:-|\u2013|\u2014|to|until)\s*(?:(?P<end>{DATE})|{OPEN_END})", re.I)


def month_of(text: str, end: bool = False) -> Optional[tuple]:
    """(year, month) of a CV date ("March 2022", "03/2022", "2022"). A bare year is January as a start and
    December as an end. None when it cannot be read."""
    t = fold(text)
    y = re.search(r"(\d{4})", t)
    if not y:
        return None
    m = re.match(r"([a-z]{3})", t)
    if m and m.group(1) in MONTHS:
        return int(y.group(1)), MONTHS[m.group(1)]
    m = re.match(r"(\d{1,2})\s*/", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(y.group(1)), int(m.group(1))
    return int(y.group(1)), 12 if end else 1


DEGREE = re.compile(r"^\s*(?:bachelor|master|licenciatura|maestr[ií]a|ingenier[ií]a en|degree|diploma|mba\b|"
                    r"ph\.?d|doctorate|b\.?sc?\b|m\.?sc?\b|b\.?a\.? |associate'?s degree)", re.I)


def study_from_summary(html: str, today: Optional[date] = None) -> list:
    """Dated study on the CV summary (a degree or program line), as [{start, end}]: time studying fills a gap in
    the work history, but it is never a job or an employer."""
    now = today or date.today()
    out = []
    for part in re.split(r"\n|;", summary_text(html)):
        part = re.sub(r"^\s*[A-Za-z ]{0,30}:\s*", "", part.strip())
        m = SUMMARY_ROLE.search(part)
        if not m or not (DEGREE.search(m.group("title")) or STUDY.search(m.group("title"))):
            continue
        start = month_of(m.group("start"))
        end = month_of(m.group("end"), end=True) if m.group("end") else (now.year, now.month)
        if start and end and start <= end:
            out.append({"start": start, "end": end})
    return out


STUDY = re.compile(r"\b(?:exchange program|academic|student|studies|study abroad|bootcamp)\b", re.I)


def roles_from_summary(html: str, today: Optional[date] = None) -> list:
    """Every dated job in Teamtailor's CV summary ("Title \u00b7 Company, Month YYYY \u2013 Present"), newest
    first: [{title, company, start, end}], start and end as (year, month). [] when none can be read."""
    now = today or date.today()
    out = []
    for part in re.split(r"\n|;|\s/\s(?=[^/\n;]*\u00b7)", summary_text(html)):
        part = re.sub(r"^\s*[A-Za-z ]{0,30}:\s*", "", part.strip())
        m = SUMMARY_ROLE.search(part)
        if not m:
            continue
        start = month_of(m.group("start"))
        end = month_of(m.group("end"), end=True) if m.group("end") else (now.year, now.month)
        if not start or not end or start > end:
            continue
        if DEGREE.search(m.group("title")) or STUDY.search(m.group("title")):
            continue                                   # education, not a job
        out.append({"title": m.group("title").strip(" ,."), "company": m.group("company").strip(" ,."),
                    "start": start, "end": end})
    return sorted(out, key=lambda r: r["start"], reverse=True)


def recent_roles(roles: list, years: int = 4, today: Optional[date] = None, study: list = ()) -> list:
    """The jobs in the last `years` years, but only when they cover that whole time (the oldest one starts
    on or before its first month). Time studying covers a gap before the first job, but is never a job.
    [] otherwise: the cleaner cannot be sure, so the person stays."""
    now = today or date.today()
    since = (now.year - years, now.month)
    inside = [r for r in roles if r["end"] >= since]
    if not inside:
        return []
    first = min(r["start"] for r in inside)
    for st in sorted(study, key=lambda x: x["end"], reverse=True):
        # a study period that ends close to (within a year before) the first job extends the covered time back
        if st["end"] >= since and st["start"] < first and (first[0] * 12 + first[1]) - (st["end"][0] * 12 + st["end"][1]) <= 12:
            first = min(first, st["start"])
    if first > since:
        return []
    return inside


def roles_since(roles: list, years: int = 5, today: Optional[date] = None) -> list:
    """Every job that ran at any time in the last `years` years, whether or not they cover that whole time
    (for counting employers: a count from part of the time is still a sure count)."""
    now = today or date.today()
    since = (now.year - years, now.month)
    return [r for r in roles if r["end"] >= since]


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


# Major cities, for an answer that names a city and no country ("Milano"). A name shared by big cities in two
# countries (Guadalajara, Valencia, Córdoba, Santiago, Mérida, León, San José...) is left out: it can't place
# anyone for sure. US cities are in US_CITIES (with their state).
WORLD_CITIES = {
    "MX": ("ciudad de mexico", "mexico city", "cdmx", "monterrey", "puebla", "tijuana", "queretaro", "santiago de queretaro",
           "aguascalientes", "chihuahua", "ciudad juarez", "hermosillo", "culiacan", "morelia", "toluca", "cancun",
           "zapopan", "san luis potosi", "saltillo", "torreon", "mexicali", "veracruz", "xalapa", "oaxaca", "tuxtla gutierrez",
           "villahermosa", "acapulco", "mazatlan", "durango", "zacatecas", "colima", "tepic", "pachuca", "cuernavaca",
           "tlaxcala", "campeche", "chetumal", "la paz, bcs", "ensenada", "san pedro garza garcia", "apodaca",
           "guadalupe, nuevo leon", "naucalpan", "atizapan", "ecatepec", "tlalnepantla", "celaya", "irapuato"),
    "AR": ("buenos aires", "caba", "rosario", "mendoza", "mar del plata", "la plata", "tucuman", "salta", "neuquen"),
    "BR": ("sao paulo", "rio de janeiro", "belo horizonte", "brasilia", "curitiba", "porto alegre", "recife",
           "salvador, ba", "fortaleza", "florianopolis", "campinas", "manaus", "goiania"),
    "CO": ("bogota", "medellin", "cali", "barranquilla", "cartagena", "bucaramanga", "pereira", "manizales"),
    "CL": ("valparaiso", "vina del mar", "concepcion, chile", "antofagasta"),
    "PE": ("lima", "arequipa", "cusco", "trujillo, peru"),
    "EC": ("quito", "guayaquil", "cuenca, ecuador"), "UY": ("montevideo",), "PY": ("asuncion",),
    "BO": ("la paz, bolivia", "santa cruz de la sierra", "cochabamba"), "VE": ("caracas", "maracaibo"),
    "GT": ("guatemala city", "ciudad de guatemala"), "HN": ("tegucigalpa", "san pedro sula"),
    "SV": ("san salvador",), "NI": ("managua",), "CR": ("san jose, costa rica", "heredia", "alajuela"),
    "PA": ("panama city", "ciudad de panama"), "DO": ("santo domingo", "santiago de los caballeros"),
    "CU": ("havana", "la habana"), "JM": ("kingston, jamaica",),
    "CA": ("toronto", "montreal", "vancouver", "calgary", "ottawa", "edmonton", "winnipeg", "quebec city", "mississauga",
           "halifax", "victoria, bc"),
    "ES": ("madrid", "barcelona", "sevilla", "seville", "bilbao", "malaga", "zaragoza", "alicante", "palma de mallorca"),
    "IT": ("milano", "milan", "roma", "rome", "torino", "turin", "napoli", "naples", "firenze", "florence", "bologna",
           "genova", "genoa", "venezia", "venice", "verona", "padova", "padua", "bari", "palermo"),
    "FR": ("paris", "lyon", "marseille", "toulouse", "bordeaux", "lille", "nantes"),
    "DE": ("berlin", "munich", "munchen", "hamburg", "frankfurt", "cologne", "koln", "stuttgart", "dusseldorf"),
    "PT": ("lisbon", "lisboa", "porto"), "NL": ("amsterdam", "rotterdam", "the hague", "utrecht", "eindhoven"),
    "BE": ("brussels", "bruxelles", "antwerp"), "CH": ("zurich", "geneva", "geneve", "basel", "lausanne"),
    "AT": ("vienna", "wien"), "IE": ("dublin, ireland", "cork"), "PL": ("warsaw", "warszawa", "krakow", "wroclaw", "gdansk"),
    "CZ": ("prague", "praha", "brno"), "HU": ("budapest",), "RO": ("bucharest", "cluj-napoca", "cluj"),
    "BG": ("sofia",), "RS": ("belgrade", "novi sad"), "GR": ("athens", "thessaloniki"), "UA": ("kyiv", "kiev", "lviv", "kharkiv", "odesa", "odessa"),
    "SE": ("stockholm", "gothenburg"), "NO": ("oslo",), "DK": ("copenhagen",), "FI": ("helsinki",),
    "GB": ("manchester", "birmingham, uk", "edinburgh", "glasgow", "bristol", "leeds", "liverpool"),
    "TR": ("istanbul", "ankara", "izmir"), "IL": ("tel aviv", "jerusalem", "haifa"), "AE": ("abu dhabi",),
    "IN": ("bangalore", "bengaluru", "mumbai", "new delhi", "delhi", "hyderabad", "chennai", "pune", "kolkata", "noida",
           "gurgaon", "gurugram", "ahmedabad", "jaipur", "kochi"),
    "PK": ("karachi", "lahore", "islamabad"), "BD": ("dhaka",), "NG": ("lagos", "abuja"), "KE": ("nairobi",),
    "EG": ("cairo",), "ZA": ("johannesburg", "cape town", "durban", "pretoria"),
    "PH": ("manila", "cebu", "quezon city", "makati", "davao"), "VN": ("hanoi", "ho chi minh"), "ID": ("jakarta", "bali"),
    "SG": (), "JP": ("tokyo", "osaka"), "KR": ("seoul", "busan"), "CN": ("beijing", "shanghai", "shenzhen"),
    "AU": ("sydney", "melbourne", "brisbane", "perth", "adelaide"), "NZ": ("auckland", "wellington"),
}
CITY_COUNTRY = {c: code for code, names in WORLD_CITIES.items() for c in names}
# Phone country codes, for when nothing else places someone. +1 is left out: it is the US, Canada and much of the
# Caribbean, so it can't place anyone for sure.
PHONE_CODES = {"52": "MX", "54": "AR", "55": "BR", "57": "CO", "56": "CL", "51": "PE", "593": "EC", "598": "UY",
               "595": "PY", "591": "BO", "58": "VE", "502": "GT", "504": "HN", "503": "SV", "505": "NI", "506": "CR",
               "507": "PA", "53": "CU", "34": "ES", "39": "IT", "33": "FR", "49": "DE", "351": "PT", "31": "NL",
               "32": "BE", "41": "CH", "43": "AT", "353": "IE", "44": "GB", "48": "PL", "420": "CZ", "36": "HU",
               "40": "RO", "359": "BG", "381": "RS", "30": "GR", "380": "UA", "46": "SE", "47": "NO", "45": "DK",
               "358": "FI", "90": "TR", "972": "IL", "971": "AE", "966": "SA", "91": "IN", "92": "PK", "880": "BD",
               "234": "NG", "254": "KE", "233": "GH", "20": "EG", "27": "ZA", "212": "MA", "63": "PH", "84": "VN",
               "62": "ID", "65": "SG", "60": "MY", "66": "TH", "81": "JP", "82": "KR", "86": "CN", "886": "TW",
               "852": "HK", "61": "AU", "64": "NZ", "7": "RU", "375": "BY", "374": "AM", "995": "GE"}


def country_from_phone(phone: str) -> Optional[str]:
    """The country a phone number's international code names, or None (no "+", +1, or a code not listed)."""
    m = re.match(r"\s*(?:\+|00)\s*(\d{1,3})", str(phone or ""))
    if not m:
        return None
    digits = re.sub(r"\D", "", str(phone))
    for n in (3, 2, 1):
        if digits[:n] in PHONE_CODES:
            return PHONE_CODES[digits[:n]]
    return None


def place_with_fallbacks(place: dict, profile_country: str = "", phone: str = "") -> dict:
    """Where they live when the location answer names no country: the city in the answer (read_place already
    tried it), then Teamtailor's own profile location (filled from the resume or the apply form), then the
    phone's country code. `source` says which one placed them; country None means nobody could place them."""
    out = dict(place)
    if out.get("country"):
        out.setdefault("source", "location answer")
        return out
    code = str(profile_country or "").strip().upper()
    if code in UTC or code in COUNTRIES:
        out.update(country=code, source="Teamtailor profile location")
    elif country_from_phone(phone):
        out.update(country=country_from_phone(phone), source="phone country code")
    else:
        out["source"] = ""
    if out.get("source") and out["country"] != "US":
        out["state"] = out["metro"] = None
    if out.get("source"):
        out["text"] = f"{out.get('text') or 'no location answer'}; {out['country']} from the {out['source']}"[:80]
    return out


def read_place(answer: str) -> dict:
    """{country, state, metro, text}: what the answer says, or None for each part it does not say."""
    # Where they live now: a move they plan ("relocating to Mexico", "me mudo a ...") is not where they live.
    a = re.split(r"\b(?:relocat\w*|moving to|planning to move|mudandome|me mudo|me voy a mudar)\b", fold(answer))[0]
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
    if out["country"] is None:
        # A city with no country ("Milano"): place it from the list of major cities.
        city = has(sorted(CITY_COUNTRY, key=len, reverse=True), a)
        if city:
            out["country"] = CITY_COUNTRY[city]
    if out["country"] and out["country"] != "US":
        out["state"] = out["metro"] = None if out["country"] != "US" else out["state"]
    return out


def place_of(answer: str, cv_text: str = "") -> dict:
    """Where they live comes from the "Where are you based?" answer ONLY (the user's rule). The CV is never
    read for place: it fills in nothing, and nothing from it reaches a note."""
    return read_place(answer)


# The role's market is a country or a region from its brief. A region name stands for these countries.
REGIONS = {
    "LATAM": ("MX", "GT", "HN", "SV", "NI", "CR", "PA", "CO", "VE", "EC", "PE", "BO", "BR", "PY", "UY", "AR", "CL",
              "DO", "PR", "CU"),
    "NORTH AMERICA": ("US", "CA", "MX"),
    "CENTRAL AMERICA": ("GT", "HN", "SV", "NI", "CR", "PA"),
    "SOUTH AMERICA": ("CO", "VE", "EC", "PE", "BO", "BR", "PY", "UY", "AR", "CL"),
    "EUROPE": ("GB", "IE", "PT", "ES", "FR", "BE", "NL", "DE", "CH", "AT", "IT", "DK", "NO", "SE", "FI", "PL", "CZ",
               "HU", "RO", "BG", "RS", "GR", "UA"),
}
def market_countries(rule: dict) -> set:
    """The countries in the role's market: its `market` (country codes or region names) and, from older
    settings, its `countries`."""
    return _codes(list(rule.get("market") or []) + list(rule.get("countries") or []))


# Each country's usual hours from UTC (lowest, highest) and its part of the world. "Nearby" means the same
# part of the world and at most an hour apart: about one flight away, working the same hours. The same rule
# for every role: no list is typed per role.
UTC = {"US": (-8, -5, "AM"), "CA": (-8, -3.5, "AM"), "MX": (-6, -6, "AM"), "GT": (-6, -6, "AM"),
       "HN": (-6, -6, "AM"), "SV": (-6, -6, "AM"), "NI": (-6, -6, "AM"), "CR": (-6, -6, "AM"), "PA": (-5, -5, "AM"),
       "CO": (-5, -5, "AM"), "EC": (-5, -5, "AM"), "PE": (-5, -5, "AM"), "CU": (-5, -5, "AM"), "JM": (-5, -5, "AM"),
       "VE": (-4, -4, "AM"), "BO": (-4, -4, "AM"), "DO": (-4, -4, "AM"), "PR": (-4, -4, "AM"), "PY": (-3, -3, "AM"),
       "CL": (-4, -3, "AM"), "AR": (-3, -3, "AM"), "UY": (-3, -3, "AM"), "BR": (-3, -3, "AM"),
       "GB": (0, 0, "EU"), "IE": (0, 0, "EU"), "PT": (0, 0, "EU"), "MA": (1, 1, "EU"), "ES": (1, 1, "EU"),
       "FR": (1, 1, "EU"), "BE": (1, 1, "EU"), "NL": (1, 1, "EU"), "DE": (1, 1, "EU"), "CH": (1, 1, "EU"),
       "AT": (1, 1, "EU"), "IT": (1, 1, "EU"), "DK": (1, 1, "EU"), "NO": (1, 1, "EU"), "SE": (1, 1, "EU"),
       "PL": (1, 1, "EU"), "CZ": (1, 1, "EU"), "HU": (1, 1, "EU"), "RS": (1, 1, "EU"), "NG": (1, 1, "EU"),
       "FI": (2, 2, "EU"), "RO": (2, 2, "EU"), "BG": (2, 2, "EU"), "GR": (2, 2, "EU"), "UA": (2, 2, "EU"),
       "EG": (2, 2, "EU"), "ZA": (2, 2, "EU"), "IL": (2, 2, "EU"), "TR": (3, 3, "EU"), "BY": (3, 3, "EU"),
       "RU": (2, 12, "EU"), "KE": (3, 3, "EU"), "UG": (3, 3, "EU"), "ET": (3, 3, "EU"), "SA": (3, 3, "EU"),
       "AE": (4, 4, "EU"), "AM": (4, 4, "EU"), "GE": (4, 4, "EU"), "AZ": (4, 4, "EU"), "GH": (0, 0, "EU"),
       "PK": (5, 5, "AS"), "IN": (5.5, 5.5, "AS"), "LK": (5.5, 5.5, "AS"), "NP": (5.75, 5.75, "AS"),
       "KZ": (5, 6, "AS"), "BD": (6, 6, "AS"), "TH": (7, 7, "AS"), "VN": (7, 7, "AS"), "ID": (7, 9, "AS"),
       "CN": (8, 8, "AS"), "SG": (8, 8, "AS"), "MY": (8, 8, "AS"), "PH": (8, 8, "AS"), "TW": (8, 8, "AS"),
       "HK": (8, 8, "AS"), "JP": (9, 9, "AS"), "KR": (9, 9, "AS"), "AU": (8, 10, "AS"), "NZ": (12, 12, "AS")}


def is_nearby(country: str, market: set) -> bool:
    """A country outside the market but close to it: the same part of the world and at most an hour apart
    (for a Mexico role: the US, Canada, Central America, Colombia, Ecuador, Peru). The same for every role."""
    if not country or country in market or country not in UTC:
        return False
    lo, hi, part = UTC[country]
    for m in market:
        if m in UTC and UTC[m][2] == part:
            mlo, mhi, _ = UTC[m]
            if max(lo, mlo) - min(hi, mhi) <= 1:
                return True
    return False


def _codes(names) -> set:
    out = set()
    for m in names:
        key = str(m).strip().upper()
        out.update(REGIONS.get(key, (key,)))
    return out


def place_reason(place: dict, rule: dict) -> Optional[str]:
    """The reason they live outside where the role hires, or None (in, nearby, or cannot tell).
    rule = {"market": ["MX"] or ["LATAM"], "exclude_states": ["CA"], "exclude_metros": [...]}
    Someone nearby (is_nearby) is judged with the rest of their profile in judge().""" 
    if not rule:
        return None
    market = market_countries(rule)
    c = place.get("country")
    if c and market and c not in market and not is_nearby(c, market):
        return f"lives outside this role's market ({place['text']})"
    if place.get("state") and place["state"] in [s.upper() for s in rule.get("exclude_states") or []]:
        return f"lives in a state this client cannot hire in ({place['text']})"
    if place.get("metro") and place["metro"] in [m.lower() for m in rule.get("exclude_metros") or []]:
        return f"lives in a metro area this role leaves out ({place['text']})"
    return None


# ── pay ask, from the compensation answer ─────────────────────────────────────────────────────
CURRENCIES = (("USD", r"usd|us\$|u\$s|us dollars?|dollars?|d[oó]lares"), ("MXN", r"mxn|mx\$|pesos mexicanos"),
              ("EUR", r"eur|euros?|€"), ("GBP", r"gbp|£|pounds?"), ("COP", r"cop|pesos colombianos"),
              ("BRL", r"brl|r\$|reais"), ("ARS", r"ars|pesos argentinos"), ("CAD", r"cad|ca\$|canadian dollars?"))
PERIODS = (("month", r"month|monthly|/\s*mo\b|mensual\w*|al mes|por mes|/\s*mes"),
           ("year", r"year|yearly|annual\w*|/\s*yr|p\.?a\.?|anual\w*|al a[nñ]o|por a[nñ]o"),
           ("hour", r"hour|hourly|/\s*hr?\b|por hora"))
PER_YEAR = {"month": 12, "year": 1}
OPEN_PAY = re.compile(r"negoti|negocia|flexible|open\b|depend|a convenir|abiert", re.I)


def _one(table, text: str) -> Optional[str]:
    found = {name for name, rx in table if re.search(r"(?<![a-z])(?:" + rx + r")(?![a-z])", text, re.I)}
    if "CAD" in found:
        found.discard("USD")             # "Canadian dollars" says dollars too
    return found.pop() if len(found) == 1 else None


def read_pay(answer: str, question: str = "") -> Optional[dict]:
    """{low, currency, period} from a pay answer, or None when any part cannot be read for sure.
    A range counts at its low end. Currency and period come from the answer, else from the question
    ("Expected monthly salary in USD?"). A bare "$" or "pesos" is not a currency: it is skipped."""
    a = fold(answer)
    if not a or OPEN_PAY.search(a):
        return None
    nums = []
    for m in re.finditer(r"(\d{1,3}(?:[,.]\d{3})+|\d+(?:\.\d+)?)\s*(k|mil)?(?![a-z0-9])", a):
        raw = m.group(1)
        v = float(re.sub(r"[,.]", "", raw)) if re.fullmatch(r"\d{1,3}(?:[,.]\d{3})+", raw) else float(raw)
        nums.append(v * 1000 if m.group(2) else v)
    if not nums or len(nums) > 2:
        return None
    cur = _one(CURRENCIES, a) or _one(CURRENCIES, fold(question))
    per = _one(PERIODS, a) or _one(PERIODS, fold(question))
    if not cur or not per:
        return None
    return {"low": min(nums), "currency": cur, "period": per}


def pay_reason(answer: str, question: str, rule: Optional[dict]) -> Optional[str]:
    """Out when the pay ask is more than 30% over the top of the brief's range, in the same currency.
    Skipped with no range, another currency, or a period that cannot be matched (hourly vs monthly)."""
    if not rule or not rule.get("max") or not rule.get("currency") or not rule.get("period"):
        return None
    low = pay_ask_in_range_terms(answer, question, rule)
    if low is not None and low > float(rule["max"]) * 1.3:
        return f"asks for {answer.strip()[:40]}, more than 30% over the top of this role's range"
    return None


def pay_ask_in_range_terms(answer: str, question: str, rule: Optional[dict]) -> Optional[float]:
    """The low end of their pay ask in the range's own currency and period, or None when it can't be
    compared for sure (no range, another currency, hourly against monthly, an open answer)."""
    if not rule or not rule.get("max") or not rule.get("currency") or not rule.get("period"):
        return None
    ask = read_pay(answer, question)
    if not ask or ask["currency"] != str(rule["currency"]).upper():
        return None
    per, low = str(rule["period"]).lower(), ask["low"]
    if ask["period"] != per:
        if ask["period"] not in PER_YEAR or per not in PER_YEAR:
            return None
        low = low * PER_YEAR[ask["period"]] / PER_YEAR[per]
    return low


# ── English, from every signal: rating answers, the CV, the level field ──────────────────────────────────────────────────────
STRONG_ENGLISH = re.compile(r"english\W{0,3}(?:\w+\W{1,3}){0,3}(?:advanced|fluent|fluency|native|bilingual|"
                            r"proficient|proficiency|c1|c2|full professional)|(?:advanced|fluent|native|bilingual|"
                            r"proficient|c1|c2)\W{1,3}(?:\w+\W{1,3}){0,2}english|ingl[eé]s\W{0,3}(?:avanzado|fluido|"
                            r"nativo|biling[uü]e)", re.I)
UPPER_ENGLISH = re.compile(r"upper[\s-]?intermediate|\bb2\s*\+", re.I)
ENGLISH_COUNTRIES = {"US", "GB", "CA", "AU", "IE", "NZ"}


def english_rating(answer: str, question: str = "") -> Optional[float]:
    """Their English self-rating out of 10, or None. Read only on a scale of 10, said in the answer
    ("7/10") or the question ("On a scale of 1 to 10..."). A 0 means they didn't answer: None."""
    a = fold(answer)
    r = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:/|out of|de|of)\s*10\b", a)
    if m:
        r = float(m.group(1))
    elif re.search(r"\b10\b", fold(question)):
        nums = re.findall(r"\d+(?:\.\d+)?", a)
        if len(nums) == 1 and float(nums[0]) <= 10:
            r = float(nums[0])
    # 0 is what the form keeps when the question was left unanswered (the scale starts at 1): no answer.
    return r if r else None


WEAK_ENGLISH = re.compile(r"english\W{0,3}(?:\w+\W{1,3}){0,3}(?:basic|beginner|elementary|limited|"
                          r"(?<!upper.)(?<!upper)intermediate|a1|a2|b1)\b|\b(?:basic|beginner|elementary|limited|"
                          r"(?<!upper.)(?<!upper)intermediate|a1|a2|b1)\W{1,3}(?:\w+\W{1,3}){0,2}english|"
                          r"ingl[eé]s\W{0,3}(?:b[aá]sico|intermedio|principiante|elemental)", re.I)


def english_ratings(person: dict) -> list:
    """Every English self-rating that reads, from every application answer that asks about English (this
    job's form and the general form). A bare number on a question with no scale is read as 1 to 10. A 0 is
    no answer."""
    pairs = [(person.get("english") or "", person.get("english_q") or "")] + list(person.get("english_more") or [])
    out = []
    for ans, q in pairs:
        r = english_rating(ans, q)
        if r is None and re.fullmatch(r"\s*\d+(?:\.\d+)?\s*", ans or "") and 0 < float(ans) <= 10:
            r = float(ans)
        if r is not None:
            out.append(r)
    return out


BASIC_ENGLISH = re.compile(r"english\W{0,3}(?:\w+\W{1,3}){0,3}(?:basic|beginner|elementary|a1|a2)\b|"
                           r"\b(?:basic|beginner|elementary|a1|a2)\W{1,3}(?:\w+\W{1,3}){0,2}english|"
                           r"ingl[eé]s\W{0,3}(?:b[aá]sico|principiante|elemental)", re.I)


# Other languages a CV lists next to English. A level word belongs to the language it sits with, so
# "Spanish · native; English · B1" is B1 English, never native English.
OTHER_LANGUAGES = re.compile(r"\b(?:spanish|espa[nñ]ol|castellano|portuguese|portugu[eé]s|french|franc[eé]s|"
                             r"german|alem[aá]n|italian|italiano|chinese|mandarin|japanese|korean|russian|arabic|"
                             r"hindi|dutch|catalan|catal[aá]n|hebrew|turkish|polish|ukrainian|tagalog|"
                             r"filipino|vietnamese|swedish|norwegian|danish|greek|romanian)\b", re.I)
ENGLISH_WORD = re.compile(r"\b(?:english|ingl[eé]s)\b", re.I)


def english_parts(text: str) -> str:
    """Only the parts of `text` about English: each line or list entry (split at ; | • and new lines) that
    names English, cut where another language starts before or after it. "" when none names English."""
    out = []
    for seg in re.split(r"[;|\n•]+", text or ""):
        for m in ENGLISH_WORD.finditer(seg):
            before = [o.end() for o in OTHER_LANGUAGES.finditer(seg, 0, m.start())]
            after = OTHER_LANGUAGES.search(seg, m.end())
            lo = before[-1] if before else 0
            hi = after.start() if after else len(seg)
            # a comma just before the other language ends this one's entry ("English C1, Spanish native")
            piece = seg[lo:hi]
            if before:
                cut = re.search(r"[,/]\s*", piece)
                piece = piece[cut.end():] if cut and cut.start() < (m.start() - lo) else piece
                # "Spanish — native English — intermediate": the other language is written "Language — level",
                # so what follows it is its own level. English's entry starts at the word English.
                if re.match(r"\s*[—–\-:·(]", seg[lo:]):
                    piece = seg[m.start():hi]
            out.append(piece.strip(" ,/·-"))
    return " | ".join(dict.fromkeys(p for p in out if p))


def english_min(s: dict) -> int:
    """The self-rating out of 10 the role's English needs (`english_min` in its settings, from the brief). 8 by
    default: a role that needs strong English. A role that needs only working English sets a lower number."""
    try:
        return max(1, min(10, int(s.get("english_min") or 8)))
    except (TypeError, ValueError):
        return 8


def english_reason(answer: str, question: str, needed: bool, cv_text: str = "",
                   employer_countries: Optional[set] = None, person: Optional[dict] = None,
                   need: int = 8) -> Optional[str]:
    """Out when the role needs English and every English signal that reads points low: a self-rating of 7 or
    lower on any form, or B1 or below in the CV's English line or Teamtailor's English level field, and
    nothing points to strong English (a rating of 8 or more, advanced or fluent English in the CV or the
    field, an employer in an English-speaking country). Skipped when the role does not need English or no
    signal reads."""
    if not needed:
        return None
    p = dict(person or {})
    p.setdefault("english", answer)
    p.setdefault("english_q", question)
    ratings = english_ratings(p)
    # Only what is said about English: a level next to another language (Spanish native) is not English's.
    levels = " | ".join(x for x in (english_parts(cv_text or ""), english_parts(p.get("english_field") or "")) if x)
    # Upper-intermediate (B2+) is enough English too (the skill's rule); `levels` holds only what is about English.
    low_r = [r for r in ratings if r < need]
    # On a strong-English role, intermediate or B1 is low. On a working-English role, only basic or A1-A2 is.
    weak_level = (WEAK_ENGLISH if need >= 8 else BASIC_ENGLISH).search(levels)
    written_strong = STRONG_ENGLISH.search(levels) or UPPER_ENGLISH.search(levels) or \
        (set(employer_countries or ()) & ENGLISH_COUNTRIES)
    # A level written on the CV or the profile ("English: intermediate", B1) is more exact than a self-rating, so
    # a high self-rating doesn't outweigh a low written level. Only written proof of strong English does.
    strong = written_strong or (any(r >= need for r in ratings) and not weak_level)
    if strong or not (low_r or weak_level):
        return None
    said = []
    if low_r:
        said.append("rates their English " + " and ".join(f"{r:g}/10" for r in dict.fromkeys(low_r)))
    if weak_level:
        said.append(f"lists English as {weak_level.group(0).strip()[:30]}")
    return f"{' and '.join(said)}, and nothing shows strong English"


# ── availability ──────────────────────────────────────────────────────────────────────────────
FULL_TIME = re.compile(r"full[\s-]?time|\bft\b|40\s*(?:hours|hrs|h)\b|tiempo completo|"
                       r"\b(?:both|either|any|all of them|ambos|ambas|cualquiera)\b", re.I)   # "both" offers full-time too
ONLY_HOURLY = re.compile(r"\b(?:hourly|per hour|part[\s-]?time|freelance|project[\s-]?based|by the hour|"
                         r"(?:10|15|20|25|30)\s*(?:hours|hrs|h)\s*(?:a|per|/)?\s*week|medio tiempo)\b", re.I)
ONLY_LEAD = re.compile(r"\b(?:only|just)\b[^.]{0,30}\b(?:leadership|management|manager|director|cto|head of|executive)\b|"
                       r"\b(?:leadership|management|director|executive|cto)\s+(?:roles?|positions?)\s+only\b", re.I)


def availability_from(open_to, answer: str = "") -> str:
    """What they're open to, as plain words: Teamtailor's "Open to" field when it is filled (a list like
    ["Full-time", "Part-time"]), else the availability answer. Underscores read as spaces ("full_time and
    part_time" is "full time and part time")."""
    if isinstance(open_to, str):
        open_to = [open_to]
    picked = ", ".join(str(v) for v in (open_to or []) if str(v).strip())
    return re.sub(r"_+", " ", picked or str(answer or "")).strip()


def availability_reason(answer: str, full_time_role: bool, leadership_role: bool = False) -> Optional[str]:
    """On a full-time role: out when the answer asks only for hourly or part-time work, or only for a
    leadership role (unless the role is one). Open to full-time (or both) stays."""
    a = availability_from(None, answer)
    if not a or not full_time_role:
        return None
    if ONLY_LEAD.search(a) and not leadership_role:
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
               r"project manager|implementation|business analyst",
    "design": r"design\w*|ux|ui\b|user experience|product designer",
    "marketing": r"marketing|marketer|growth|seo|sem|paid (?:media|social|ads|search)|media buyer|"
                 r"performance|ads? specialist|campaign|content|brand|social media|creative strateg",
    "recruiting": r"recruit\w*|sourc\w*|talent|people partner|hr\b|human resources",
    "accounting": r"accountant|accounting|cpa|bookkeep\w*|controller|tax|audit\w*|finance|financial analyst",
    "sales": r"sales|account executive|business development|bdr|sdr|account manager|customer success",
    "data": r"data|analytics|analyst|scientist|bi\b|business intelligence",
    "support": r"support|customer services?|customer experience|help ?desk",
    "operations": r"operations (?:coordinator|specialist|assistant|associate|manager|analyst|lead)|scheduling|"
                  r"scheduler|dispatch\w*|administrative|admin assistant|office (?:manager|administrator|coordinator)|"
                  r"executive assistant|virtual assistant|personal assistant|back office",
}
TOO_SENIOR = re.compile(r"\b(?:vp|vice president|director|cto|cio|chief|head of|svp|evp|president)\b", re.I)
# How high a title sits, and the role's own level (`level` in its settings, from the brief): ic 0, manager 1,
# director 2, vp 3, executive 4. "Manager" alone never ranks a person (an Account Manager is hands-on).
LEVELS = {"ic": 0, "manager": 1, "director": 2, "vp": 3, "executive": 4}
LEVEL_WORDS = ((4, r"\bchief\b|\bc[teoifm]o\b|(?<!vice )\bpresident\b"), (3, r"\bvp\b|vice president|\bsvp\b|\bevp\b"),
               (2, r"\bdirector\b|\bhead of\b"))


def title_level(title: str) -> int:
    """How high a title sits: 4 C-level, 3 VP, 2 director or head of, 0 anything else."""
    for rank, rx in LEVEL_WORDS:
        if re.search(rx, title or "", re.I):
            return rank
    return 0


def role_level(s: dict) -> int:
    """The role's own level from its brief (`level`), 0 (hands-on) when the brief doesn't say."""
    return LEVELS.get(str(s.get("level") or "ic").strip().lower(), 0)
TOO_JUNIOR = re.compile(r"\b(?:intern|internship|junior|jr\.?|entry[\s-]level|trainee|apprentice|student|"
                        r"graduate assistant|research assistant|teaching assistant)\b", re.I)
FOUNDER = re.compile(r"\b(?:founder|co-?founder|cofounder|owner|ceo|fundador\w*|due[ñn]o)\b", re.I)
NOT_FOUNDER = re.compile(r"\b(?:product|process|service|platform|data|feature|technical|tech|project|business process)"
                         r"\s+owners?\b|\b(?:to|for|of)\s+(?:the\s+)?ceo\b", re.I)
FREELANCE = re.compile(r"\b(?:freelance\w*|self[\s-]?employed|independent (?:consultant|contractor|developer)|"
                       r"independiente|aut[oó]nomo|upwork|fiverr)\b", re.I)
FREELANCE_COMPANY = re.compile(r"^(?:freelance\w*|self(?:[\s-]?employed)?|independent(?: projects?| work| consulting)?|"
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
                         r"nearshore|offshore|body ?shop|staff augmentation|development agency|dev shop|"
                         r"software (?:house|studio|development (?:company|firm|services|agency|partner))|"
                         r"custom software|software services|builds? (?:web and mobile )?apps for clients", re.I)
# A services firm: it does work for other companies' products instead of running its own. On a brief for a
# product company (`services_out`), a career at these is the wrong setting, even when the work is software.
SERVICES = re.compile(OUTSOURCING.pattern + r"|services agency|digital services|systems? integrat|"
                      r"professional services|\bagency\b|staffing|\bbpo\b", re.I)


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


# The industry and work setting a role's brief asks for, read from the brief in the role read and saved in the
# role's settings:
#   `environment`: words that name the kinds of company the work happens in. "software" stands for every way
#     the company list names a software or tech company. Any other word is matched as written, at the start of
#     a word ("call center" also matches "call centers"). For a call-center role a call center is the match.
#   `company_sizes`: the company sizes the brief's setting fits, in the company list's words (startup,
#     scale-up, mid-size, enterprise). A small SaaS seat is startup, scale-up, mid-size: an enterprise vendor
#     like SAP or Microsoft is tech, but a different setting. Empty means any size.
# Nothing here is typed per role: every target comes from that role's brief.
ENVIRONMENT_PRESETS = {
    "software": r"software|saas|tech\w*|internet|platform|\bapps?\b|digital|\bit\b|cloud|data|\bai\b|cyber|startup|"
                r"marketplace|e-?commerce|online|web|mobile|gaming|nearshore|offshore|dev(?:elopment)? shop|"
                r"systems integrat",
    "marketing agency": r"(?:marketing|advertising|ad|creative|digital|media|branding|brand|pr|public relations|growth|"
                        r"performance|seo|social media|content|influencer)\W+(?:\w+\W+)?(?:agency|agencies|studio|"
                        r"firm|shop)|\bagency\b",
    "call center": r"call cent|contact cent|\bbpo\b|business process outsourc|customer (?:service|support|"
                   r"experience|care) (?:outsourc|provider|center|centre)|telemarket|answering service",
    "finance": r"bank|banking|financ|fintech|insurance|insurer|invest|wealth|asset management|credit|lending|"
               r"brokerage|capital|accounting firm|audit",
    "staffing": r"staffing|recruit|talent|headhunt|executive search|employment agency|hr services|rpo\b",
    "healthcare": r"health|hospital|clinic|medical|pharma|biotech|\bcare\b|dental|wellness",
    "real estate": r"real estate|property|properties|realty|housing|home services|inspection",
}


def _size_word(x: str) -> str:
    return re.sub(r"[^a-z]", "", (x or "").lower())


def environment_target(s: dict) -> tuple:
    """(kind words, sizes) the role's brief asks for. Older settings: `needs_tech_company` means software, and
    `industries_ok` adds the industries the brief also asks for."""
    words = list(s.get("environment") or [])
    if not words and s.get("needs_tech_company"):
        words = ["software"]
    if words:
        words += [w for w in s.get("industries_ok") or [] if w]
    words = list(dict.fromkeys(str(w).strip().lower() for w in words if str(w).strip()))
    sizes = [_size_word(x) for x in s.get("company_sizes") or [] if _size_word(x)]
    return words, sizes, bool(s.get("services_out"))


def outside_environment(company: str, facts: dict, target: tuple) -> Optional[str]:
    """Why an employer is outside the role's target ("kind" or "kind, size"), "" when it fits, None when the
    company list doesn't know enough to tell. Only the company list counts: the candidate's own wording and the
    built-in big-company list never do."""
    words, sizes = target[0], [_size_word(x) for x in target[1]]
    services_out = len(target) > 2 and bool(target[2])
    # A kind the brief itself names (a marketing agency client) is never a services firm held against them.
    own_kinds = [w for w in words if w != "software"]
    size, kind, source = company_size(company, facts)
    if source == "big-company list" and sizes and "enterprise" not in sizes:
        # The built-in list holds only very large companies, so its size is sure: on a small-company setting
        # (a startup or scale-up seat) a Microsoft or a Capital One is a different environment.
        return "a large enterprise"
    if source != "company list":
        # The one case a name can speak: on a product-company brief, an employer the list doesn't know whose
        # name says it is a consultancy or outsourcing firm ("IT consulting firm", "Acme Consulting").
        if services_out and SERVICES.search(company or "") and not in_environment(company or "", own_kinds):
            return "a consultancy or services firm, by its name"
        return None
    k_out = bool(kind and words and not in_environment(kind, words))
    if services_out and kind and SERVICES.search(kind) and not in_environment(kind, own_kinds):
        k_out = True               # software work, but at a services firm: not a product company's setting
    s_out = bool(size and sizes and _size_word(size) not in sizes)
    if k_out or s_out:
        return ", ".join(x for x in (kind[:30], size if s_out else "") if x)
    return ""          # fits, as far as the list shows (a fact it doesn't hold is never against them)


def in_environment(kind: str, words: list) -> bool:
    """Does an employer's kind fall in the role's target kinds?"""
    k = fold(kind)
    for w in words:
        rx = ENVIRONMENT_PRESETS.get(w)
        if rx and re.search(rx, kind or "", re.I):
            return True
        if not rx and re.search(r"(?<![a-z0-9])" + re.escape(fold(w)), k):
            return True
    return False


OTHER_PROFESSION = re.compile(r"\b(?:nurse|teacher|professor|tutor|lawyer|attorney|paralegal|chef|cook|driver|"
                              r"cashier|waiter|waitress|barista|bartender|mechanic|electrician|plumber|pharmacist|"
                              r"physician|doctor|dentist|therapist|psychologist|veterinarian|pilot|"
                              r"flight attendant|receptionist|warehouse|store manager|retail|security guard|translator|interpreter)\b", re.I)
# A title whose only job word is one of these can sit next to many kinds of work, so it never proves another
# profession on its own ("Operations Analyst" for a product role is unclear: tiering judges it).
GENERIC_TITLE = re.compile(r"\b(?:analyst|specialist|consultant|advis[oe]r|coordinator|associate|administrator|officer|"
                           r"executive|representative)\b", re.I)


# Lines of work the cleaner knows by name, each with the words that name it in a title. Same for every role:
# nothing is typed per role. A title's line of work comes from its MAIN part (before any comma, dash or
# bracket) and its job noun: side words never decide it.
PROFESSIONS = {
    "qa": r"qa|quality assurance|quality engineer|tester|test engineer|testing",
    "engineering": r"engineer\w*|developer|programmer|coder|software development",
    "design": r"designer|design",
    "marketing": FAMILIES["marketing"],
    "sales": FAMILIES["sales"],
    "recruiting": FAMILIES["recruiting"],
    "accounting": FAMILIES["accounting"],
    "data": r"data (?:analyst|engineer|scientist)|data science|analytics|business intelligence|bi analyst",
    "support": FAMILIES["support"] + r"|member service\w*",
    "translation": r"translat\w*|interpret\w*|locali[sz]\w*",
    "hospitality": r"restaurant|hotel|hospitality|chef|cook|waiter|waitress|server|bartender|barista",
    "healthcare": r"nurse|physician|doctor|dentist|therapist|pharmacist|medical|clinical|caregiver",
    "teaching": r"teacher|tutor|professor|instructor|lecturer",
    "legal": r"lawyer|attorney|paralegal|legal counsel",
    "operations": FAMILIES["operations"] + r"|executive (?:\w+ )?assistant|operations consultant|"
                  r"operations (?:executive|supervisor|director)|office assistant|administrative \w+",
    "finance": r"financ\w*|investment\w*|wealth|banker|banking|broker\w*|insurance|underwrit\w*|"
               r"credit analyst|loan officer|actuar\w*|portfolio manager|trader",
}
# A role's family also takes the lines of work that are its own under another name (an accounting role takes
# finance titles). Any other line the brief names as a path in goes in
# `family_also` and counts as the role's own work too.
# A side duty is not the role's own work: QA stays another line of work on a product role.
FAMILY_LINES = {"software engineering": {"engineering"}, "accounting": {"finance"}, "finance": {"accounting"}}


def own_lines(families: set) -> set:
    """Every line of work that counts as the role's own: its families, their other names, and the paths in."""
    out = {fold(f) for f in families if f}
    for f in list(out):
        out |= FAMILY_LINES.get(f, set())
    return out


# Side words after these marks only say where or on what the person did their job ("Software Engineer,
# Program Operations" is an engineer): the title's main line of work is the part before them.
SIDE_WORDS = re.compile(r"\s*(?:,|\||\(|:|\s[-\u2013\u2014]\s|\s/\s)\s*")


def main_part(title: str) -> str:
    """The title's main line of work: the part before any comma, dash, bar or bracket."""
    return SIDE_WORDS.split(str(title or "").strip(), 1)[0].strip()


def lines_of(title: str) -> set:
    """The lines of work a title's MAIN part names, from the professions the cleaner knows. Empty when it
    names none the cleaner knows (then no rule can be sure about it)."""
    main = main_part(title)
    out = {k for k, rx in PROFESSIONS.items() if re.search(r"\b(?:" + rx + r")\b", main, re.I)}
    m = OTHER_PROFESSION.search(main)
    if m:
        out.add(fold(m.group(0)))
    return out


# Other words for a family's own name in a title ("Chief Operating Officer" is operations work).
FAMILY_NAME_WORDS = {"operations": r"\boperat(?:ions?|ing|ional)\b|\bops\b|\bcoo\b", "product": r"\bproduct\b",
                     "marketing": r"\bmarket(?:ing|er)\b", "sales": r"\bsales\b|\bselling\b",
                     "accounting": r"\baccount(?:ing|ant)\b", "design": r"\bdesign(?:er)?\b",
                     "recruiting": r"\brecruit\w*", "support": r"\bsupport\b"}
SENIORITY_WORDS = re.compile(r"\b(?:senior|sr\.?|junior|jr\.?|lead|principal|staff|chief|head|associate|assistant|"
                             r"trainee|intern|i{1,3}|iv|v|level \d+|l\d)\b", re.I)


def profession_key(title: str) -> str:
    """The profession a title names when it is none the cleaner knows: its main part without seniority words
    ("Senior Claims Adjuster" -> "claims adjuster"), so two jobs in the same unlisted profession match."""
    return " ".join(SENIORITY_WORDS.sub(" ", fold(main_part(title))).split())


def lines_or_profession(title: str) -> set:
    """The lines of work a title names, or its own profession when it names none the cleaner knows."""
    return lines_of(title) or ({profession_key(title)} if profession_key(title) else set())


def own_work(title: str, families: set) -> bool:
    """The role's own work under any name: its family, that family's other names, or a path in the brief
    names (`family_also`, a known line or plain words such as "implementation")."""
    main = main_part(title) or title
    if family_of(main) & families or lines_of(main) & own_lines(families):
        return True
    # The family named in the title ("Head of Operations" on an ops seat), unless the title's job noun is
    # another profession's ("Product/Systems Tester" tests the product: QA work, not product work).
    head = re.findall(r"[A-Za-z]+", main)[-1:] or [""]
    other_head = bool(lines_of(head[0]) - own_lines(families)) if head[0] else False
    if not other_head and (has([fold(f) for f in families], fold(main)) or any(
            re.search(FAMILY_NAME_WORDS[f], main, re.I) for f in map(fold, families) if f in FAMILY_NAME_WORDS)):
        return True
    free = [f for f in families if fold(f) not in FAMILIES and fold(f) not in PROFESSIONS]
    return bool(free and has([fold(f) for f in free], fold(main)))


def clearly_other_work(title: str, families: set) -> bool:
    """A title that names another line of work: not founder or freelance work (tiering judges those), and
    its main part names none of the role's own kinds of work ("Implementation Engineer" on a role that
    takes implementation stays) and is a profession we know is different or a job word that isn't generic."""
    founder = FOUNDER.search(title) and not re.search(r"\bassistant\b|\bto the\b|\bsupport(?:ing)? the\b", title, re.I)
    if not title or not profession_key(title) or founder or FREELANCE.search(title):
        return False
    if own_work(title, families):
        return False                       # the role's own work, under any name (a translator for a translation role)
    # Anything else is another profession, named or not ("Senior Claims Adjuster", "Operations Analyst"): a
    # title the cleaner has no name for is not a reason to keep someone.
    return True


# What doing a family's work looks like in a CV's own words, whatever the title says. Phrases another line of
# work rarely uses (a tester writes "requirements" and "release", not "user research" or "roadmap").
OWN_ACTIVITY = {
    "product": r"user research|product discovery|\bdiscovery\b|prototyp\w*|roadmap|shipped (?:\w+ )?features|"
               r"product features|onboarding|activation|product growth|product strategy|product design|"
               r"product[- ]and[- ]|product[- ]building|product management|backlog priorit\w*|\bprds?\b|"
               r"user interviews|interviews with users|retention experiments|feature (?:launch|adoption)",
    "design": r"user flows|wireframe\w*|prototyp\w*|design system|usability test\w*|figma|interaction design",
    "data": r"sql|dashboards?|data model\w*|etl|looker|tableau|power bi|a/b test\w*",
    "support": r"tickets?|customer issues|help ?desk|zendesk|intercom|escalations?",
    "marketing": r"campaigns?|seo|paid (?:media|ads|social)|content calendar|email marketing|lead gen\w*",
    "sales": r"quota|pipeline|closed[- ]won|prospect\w*|cold (?:calls|outreach)|\bdeals?\b",
    "recruiting": r"sourc\w+ candidates|full[- ]cycle recruit\w*|hiring managers|screening calls|\bats\b",
    "operations": r"scheduling|dispatch\w*|process improvement|vendor management|logistics",
}


def own_work_shown(text: str, families: set, need: int = 3) -> list:
    """The role's own work, in the CV's own words: distinct activity phrases of the role's families. `need` or
    more of them means the person does the work under another title, so a title alone can't take them out."""
    found = []
    for f in map(fold, families):
        rx = OWN_ACTIVITY.get(f)
        if rx:
            for m in re.finditer(rx, fold(text or "")):
                w = m.group(0)
                if w not in found:
                    found.append(w)
    return found if len(found) >= need else []


def other_work_here(r: dict, families: set) -> bool:
    """Is this job another line of work? A path into the role (project management, implementation...) done at
    an employer outside the role's setting (`off_setting`, marked from the company facts) is not the brief's
    path: the brief asks for it in its own setting. A title naming the family itself still counts as the work."""
    if clearly_other_work(r["title"], families):
        return True
    if not r.get("off_setting"):
        return False
    main = main_part(r["title"]) or r["title"]
    return not any(re.search(FAMILY_NAME_WORDS[f], main, re.I) for f in map(fold, families) if f in FAMILY_NAME_WORDS)


NEIGHBOUR_CAREER = {"qa", "support"}
# QA moved toward the product: writing the requirements, not only testing them.
REQUIREMENTS_WORK = re.compile(r"writ\w* (?:the )?(?:\w+ )?requirements|requirements? (?:documents?|gathering|writing)|"
                               r"acceptance criteria|user stories|functional spec\w*|business rules|\bprds?\b|"
                               r"product definition|specifications", re.I)


def line_of_work_reason(roles: list, families: set, today: Optional[date] = None) -> Optional[str]:
    """Out only when the whole recent career is in ONE other line of work: every job in the last 4 years is
    another profession, and all of them share that profession (a performance test engineer the whole time).
    A path into the role held at an employer outside the role's setting (project management at an
    outsourcing firm) is neither the role's work nor a different career, so it is set aside for the shared
    line. A recent switch, two jobs at once where one is the role's kind of work, or a mix of other jobs, stays."""
    if not roles or not families:
        return None
    if not all(other_work_here(r, families) for r in roles):
        return None
    core = [r for r in roles if clearly_other_work(r["title"], families)] or roles
    lines = [lines_or_profession(r["title"]) for r in core]
    shared = set.intersection(*lines) - own_lines(families)
    if not shared:
        return None
    titles = ", ".join(dict.fromkeys(r["title"] for r in core))
    order = list(PROFESSIONS)
    line = sorted(shared, key=lambda x: (order.index(x) if x in order else len(order), x))[0]
    return f"every job in the last 4 years is in another line of work ({line}): {titles[:80]}"


def environment_reason(roles: list, facts: dict, target: tuple) -> Optional[str]:
    """A fixed reason: EVERY employer in the last 4 years is known and outside the industry or setting the
    role's brief asks for (`target`, from environment_target): a kind the brief doesn't ask for, or a size its
    setting doesn't fit. Judged by what the company list says, never by the candidate's wording. An unknown
    employer keeps them, and freelance or self-employed work is left out."""
    if not roles or not (target[0] or target[1] or (len(target) > 2 and target[2])):
        return None
    roles = [r for r in roles if not (FREELANCE.search(f"{r['title']} | {r['company']}") or
                                      FREELANCE_COMPANY.match(company_key(r["company"]) or ""))]
    if not roles:
        return None
    seen, out_roles, unknown = [], [], []
    for r in roles:
        if not (r.get("company") or "").strip():
            continue                                   # a blank employer places nothing and saves nobody
        why = outside_environment(r["company"], facts, target)
        if why == "":
            return None                                # an employer in the target: they stay
        if why is None:
            unknown.append(r)
            continue
        out_roles.append(r)
        seen.append(f"{r['company'][:30]}: {why}")
    if not out_roles:
        return None
    # An employer nothing could place keeps them only for years no off-setting job covers: an unknown side job
    # alongside a known off-setting one saves nobody.
    for u in unknown:
        if not any(_overlap(u, o) for o in out_roles):
            return None
    return f"every employer in the last 4 years is outside this role's industry or setting ({', '.join(dict.fromkeys(seen))[:120]})"


def _overlap(a: dict, b: dict) -> bool:
    """Do two dated jobs share any month? A job with no dates overlaps everything."""
    if not (a.get("start") and b.get("start")):
        return True
    return a["start"] <= (b.get("end") or (9999, 12)) and b["start"] <= (a.get("end") or (9999, 12))


# What a company does, from its own name or the CV's words next to it, when the company list doesn't know it.
# The earliest match near the name wins. Plain kind words, so the role's target reads them like the list's.
KIND_WORDS = (
    ("software services firm", r"software (?:house|studio|factory|development (?:company|firm|services|agency|"
                               r"partner))|custom software|nearshore|staff augmentation|dev shop|"
                               r"(?:software|digital|app) studio building|builds? (?:\w+ )?(?:apps|software) for clients"),
    ("in-house systems at a company in another business", r"internal (?:systems|tools?|platforms?)\b|\bits (?:own )?erp\b|"
                               r"in-house (?:\w+ ){0,4}(?:tool|system|platform)"),
    ("software company", r"\bsaas\b|software (?:company|startup|platform)|"
                         r"tech(?:nology)? (?:company|startup)|\bapp for\b|mobile app company|"
                         r"(?:procurement|e-?commerce|enterprise|b2b|cloud|digital|online|recruitment|hr|fintech|"
                         r"payments?|marketplace) (?:software |saas )?platform\b|"
                         r"(?:digital|tech|software|saas|ai|app|online|platform) (?:\w+ )?startup\b|"
                         r"(?:companies|customers|users) (?:using|on) the (?:platform|app|product)"),
    ("radio station", r"\bradio\b|\bestaci[oó]n de radio\b|\b\d{2,3}\.\d ?fm\b"),
    ("dubbing studio", r"\bdubbing\b|\bdoblaje\b|voice[- ]?over studio"),
    ("audio production studio", r"audio production|sound (?:design )?studio|recording studio|music production|"
                                r"post-?production|producci[oó]n (?:de )?audio|estudio de (?:grabaci[oó]n|audio|sonido)"),
    ("marketing agency", r"(?:marketing|advertising|ad|digital|creative|branding|media) agency|"
                         r"agencia (?:de )?(?:marketing|publicidad|medios)"),
    ("promotional products company", r"promotional (?:products|merchandise|items)|art[ií]culos promocionales|"
                                     r"custom(?:ized)? (?:pens|merchandise|printed products)"),
    ("consultancy", r"\bconsult(?:ing|ancy) (?:firm|company)\b|\bconsultor[ií]a\b|\boutsourcing\b|"
                    r"implementations? (?:and \w+ )?(?:\w+ )?for (?:enterprise |its |our )?clients|"
                    r"\bfor the client\b|\bclient: |\bfor clients\b"),
    ("manufacturer", r"\bmanufactur\w*|\bfabricante\b|\bindustrial (?:company|manufacturer)\b|"
                     r"(?:[\w-]+ )?equipment (?:company|manufacturer|maker|supplier)\b"),
    ("bank", r"\bbank\b|\bbanco\b|\bbanking\b"),
    ("university", r"\buniversity\b|\buniversidad\b|\bcollege\b"),
    ("hospital", r"\bhospital\b|\bclinic\b|\bcl[ií]nica\b"),
    ("insurance company", r"\binsurance\b|\baseguradora\b|\bclaims (?:services|company)\b"),
    ("call center", r"call cent(?:er|re)|contact cent(?:er|re)|\bbpo\b"),
    ("government agency", r"\bgovernment\b|\bgobierno\b|\bministry\b|\bsecretar[ií]a\b"),
)


def kind_from_text(text: str, anchor: int = 0) -> str:
    """The kind of company `text` says (a company's name, or the CV's words around it), "" when it says none.
    The kind words closest to `anchor` (where the company's name sits) win; after the name beats before it."""
    best = None
    for kind, rx in KIND_WORDS:
        for m in re.finditer(rx, text or "", re.I):
            d = m.start() - anchor if m.start() >= anchor else (anchor - m.end()) * 2 + 1
            if best is None or d < best[0]:
                best = (d, kind)
    return best[1] if best else ""


CONTEXT_BEFORE = 60


def cv_context(company: str, cv_text: str, width: int = 220) -> list:
    """The CV's words right around each mention of an employer (its name or its first distinctive word), each
    with the name CONTEXT_BEFORE characters in (or less, at the start of the CV)."""
    if not company or not cv_text:
        return []
    key = company_key(company)
    words = [w for w in re.findall(r"[a-z0-9]{4,}", key) if w not in ("company", "group", "services", "solutions")]
    needles = [re.escape(key)] + ([re.escape(words[0])] if words else [])
    text, out = fold(cv_text), []
    for n in needles:
        for m in re.finditer(r"(?<![a-z0-9])" + n, text):
            lo = max(0, m.start() - CONTEXT_BEFORE)
            w = text[lo: m.end() + width]
            # Names after "clients including / such as" are the clients, not the employer (a hospital client
            # doesn't make a consultancy a hospital).
            cut = re.search(r"(?:clients?|customers?|brands?)(?: \w+){0,2} (?:including|such as|like)\b",
                            w[m.start() - lo:])
            if cut:
                w = w[: m.start() - lo + cut.end()]
            # Stop at the next job: the next date range after the name starts another employer's entry.
            nxt = re.search(r"\b(?:19|20)\d{2}\s*[-–—]\s*(?:(?:19|20)\d{2}|present|actual|current)",
                            w[m.end() - lo + 25:])
            if nxt:
                w = w[: m.end() - lo + 25 + nxt.start()]
            out.append((w, m.start() - lo))
        if out:
            break
    return out[:3]


def place_unknown_employers(roles: list, facts: dict, cv_text_fn=None) -> dict:
    """{company key: {"kind": ...}} for each employer in `roles` the company list doesn't know, placed from its
    own name first, then the CV's words next to it (`cv_text_fn()` reads the CV only when a name says nothing).
    An employer neither can place is left out: it stays unknown."""
    extra, cv = {}, None
    for r in roles:
        c = r.get("company") or ""
        k = company_key(c)
        if not k or k in extra or company_size(c, facts)[2] == "company list":
            continue
        kind = kind_from_text(c)
        src = "its name"
        if not kind and cv_text_fn:
            cv = cv_text_fn() if cv is None else cv
            kind = next((k for k in (kind_from_text(w, at) for w, at in cv_context(c, cv or "")) if k), "")
            src = "the CV"
        if kind:
            extra[k] = {"kind": f"{kind} (from {src})"}
    return extra


# ── nearby but not perfect ────────────────────────────────────────────────────────────────────
NEARBY_NOT_PERFECT = "nearby but not perfect"
OPEN_TO_SIDE_WORK = re.compile(r"\b(?:hourly|per hour|part[\s-]?time|freelance\w*|project[\s-]?based|by the hour|"
                               r"contract\w*|medio tiempo|por proyecto)\b", re.I)
CONTRACT_JOB = re.compile(r"\b(?:contract|contractor|contracted|fixed[\s-]?term)\b", re.I)


def is_nearby_only(place: dict, rule: dict) -> bool:
    """They live near the role's market but outside it (is_nearby)."""
    c = (place or {}).get("country")
    market = market_countries(rule or {})
    return bool(c and market and is_nearby(c, market))


def employers_in(roles: list) -> list:
    return list(dict.fromkeys(company_key(r["company"]) for r in roles if company_key(r["company"])))


def not_perfect_signs(person: dict, s: dict, facts: Optional[dict] = None, skip=()) -> list:
    """For someone nearby but outside the market, Tania only looks at a perfect fit. Every imperfect sign the
    rules can read, in plain words. [] = no sign. Unknown facts are never a sign. `skip` leaves out what
    the general rules already said (an employer, the pay ask, English), so nothing counts twice."""
    facts = facts or {}
    signs = []
    roles = person.get("roles") or []
    if s.get("full_time"):
        # Part-time, hourly, freelance or contract work is only a sign on a full-time role.
        av = availability_from(None, person.get("availability") or "")
        if OPEN_TO_SIDE_WORK.search(av) and not FULL_TIME.search(av):
            signs.append(f"wants part-time, hourly or freelance work only (“{av[:50]}”)")
        side = [r for r in roles if FREELANCE.search(f"{r['title']} | {r['company']}") or
                FREELANCE_COMPANY.match(company_key(r["company"]) or "") or CONTRACT_JOB.search(r["title"])]
        if side:
            signs.append(f"freelance or contract work in the last 4 years ({side[0]['title'][:40]})")
    if "line" not in skip:
        fams = set(([s["family"]] if s.get("family") else []) + list(s.get("family_also") or []))
        latest = max((r["start"] for r in roles if r.get("start")), default=None)
        now = [r for r in roles if r.get("start") == latest or (r.get("end") and latest and r["end"] >= latest)]
        other = [r for r in now if fams and clearly_other_work(r["title"], fams)]
        if other and not any(own_work(r["title"], fams) for r in now) and \
                not own_work_shown(person.get("summary") or "", fams):
            signs.append(f"work in another line of work in the last 4 years ({other[0]['title'][:40]})")
    if "employer" not in skip:
        target = environment_target(s)
        companies = list(dict.fromkeys([person.get("company") or ""] + [r["company"] for r in roles]))
        for c in companies:
            if not c:
                continue
            size, kind, _ = company_size(c, facts)
            if (STAFFING.search(c) or (kind and OUTSOURCING.search(kind))) and not in_target(c, kind, s):
                signs.append(f"an employer that is a consultancy or outsourcing firm ({c[:40]})")
                break
            if outside_environment(c, facts, target):
                signs.append(f"an employer outside this role's industry or setting ({c[:40]})")
                break
    if s.get("english_needed") and "english" not in skip:
        rs = english_ratings(person)
        r = max(rs) if rs else None
        need = english_min(s)
        bar = 9 if need >= 8 else need           # nearby on a strong-English role: 9 or more is perfect
        if r is not None and r < bar:
            signs.append(f"rates their English {r:g}/10")
    low = pay_ask_in_range_terms(person.get("pay") or "", person.get("pay_q") or "", s.get("pay"))
    if "pay" not in skip and low is not None and low > float((s.get("pay") or {})["max"]):
        signs.append(f"asks for {(person.get('pay') or '').strip()[:40]}, above this role's range")
    return signs


def in_target(company: str, kind: str, s: dict) -> bool:
    """Is this employer the kind of company the role's brief asks for? A staffing firm on a recruiting role, a
    BPO on a call-center role. Then working there is never held against them."""
    # The broad software target never excuses a consultancy: only a target that names that kind of firm does.
    words = [w for w in environment_target(s)[0] if w != "software"]
    fams = {fold(f) for f in [s.get("family")] + list(s.get("family_also") or []) if f}
    if "recruiting" in fams and STAFFING.search(company or ""):
        return True
    return bool(words) and (in_environment(kind or "", words) or
                            (STAFFING.search(company or "") and in_environment("staffing recruiting firm", words)))


def job_changes_reason(roles_5y: list) -> Optional[str]:
    """More than 3 employers in the last 5 years (freelance and self-employed work not counted)."""
    jobs = [r for r in roles_5y or [] if not (FREELANCE.search(f"{r['title']} | {r['company']}") or
                                              FREELANCE_COMPANY.match(company_key(r["company"]) or ""))]
    n = len(employers_in(jobs))
    return f"{n} employers in the last 5 years" if n > 3 else None


# Fixed reasons can't change for this role: one is enough for a sure No. Flexible reasons could change or be
# outweighed by a strong profile: one alone keeps the person for tiering, two or more together are a sure No.
# The same split for every role.
def assess(person: dict, s: dict, facts: Optional[dict] = None) -> tuple:
    """(fixed, flexible): every reason that fired, in plain words, split by kind.
    person: {title, company, roles (recent_roles), roles_5y (roles_since), years, place (read_place),
             availability, pay, pay_q, english, english_q, summary, employer_countries}
    s (role settings, all read from the brief): {family, family_also, senior, min_years, full_time,
             client_names, place, pay, english_needed, environment, outsourcing_out,
             founder_ok}"""
    facts = facts or {}
    title, company = person.get("title") or "", person.get("company") or ""
    families = set(([s["family"]] if s.get("family") else []) + list(s.get("family_also") or []))
    fixed, flexible = [], []
    roles = person.get("roles") or []
    # fixed
    target = environment_target(s)
    marked = [{**r, "off_setting": bool(outside_environment(r.get("company") or "", facts, target))} for r in roles]
    lw = line_of_work_reason(marked, families)
    if lw and own_work_shown(person.get("summary") or "", families):
        lw = None          # another title, but the CV shows the role's own work: tiering reads it
    if lw and re.search(r"\(qa\)", lw) and \
            len(set(m.group(0).lower() for m in REQUIREMENTS_WORK.finditer(person.get("summary") or ""))) >= 2:
        lw = None          # a tester who moved toward requirements: the brief's way in, tiering reads it
    if lw:
        fixed.append(lw)
    place = person.get("place") or {}
    pr = place_reason(place, s.get("place") or {})
    if not pr and s.get("onsite") and is_nearby_only(place, s.get("place") or {}):
        # On-site: living next door to the market is still living outside it.
        pr = f"lives outside this role's market ({(place.get('text') or '')[:60]}), and the role is on-site"
    if pr:
        fixed.append(pr)
    leadership = role_level(s) >= 1
    av = availability_reason(person.get("availability") or "", bool(s.get("full_time")), leadership)
    if av:
        fixed.append(av)
    en = english_reason(person.get("english") or "", person.get("english_q") or "", bool(s.get("english_needed")),
                        person.get("summary") or "", person.get("employer_countries"), person, english_min(s))
    if en:
        fixed.append(en)
    # A totally different industry or environment: fixed (judged by what the employers do).
    env = environment_reason(roles, facts, environment_target(s))
    if env:
        fixed.append(env)
    else:
        # Where they work NOW is the setting they're used to: a current job outside the role's setting (a big
        # bank, for a small SaaS seat) is one flexible reason, even when earlier employers fit.
        now = [r for r in roles if r.get("start") == max((x["start"] for x in roles), default=None)]
        for r in now:
            if FREELANCE.search(f"{r['title']} | {r['company']}") or FREELANCE_COMPANY.match(company_key(r["company"]) or ""):
                continue
            why = outside_environment(r.get("company") or "", facts, environment_target(s))
            if why:
                flexible.append(f"works now at an employer outside this role's setting ({r['company'][:30]}: {why[:40]})")
                break
    if company and has([fold(n) for n in s.get("client_names") or []], fold(company)):
        fixed.append(f"works at the client ({company[:40]})")
    # flexible
    if title or company:
        # Only the CURRENT title: a past founder with a regular job now stays. A brief that names founder or
        # startup-builder background as a plus sets founder_ok.
        size, kind, src = company_size(company, facts)
        # Running their own business only counts against them on a full-time seat (a part-time or freelance
        # role suits people who run their own).
        if FOUNDER.search(NOT_FOUNDER.sub(" ", title)) and not FREELANCE.search(f"{title} | {company}") \
                and not s.get("founder_ok") and s.get("full_time"):
            flexible.append(f"founder or owner of their own company ({title[:60]})")
        if company and STAFFING.search(company) and not in_target(company, kind, s):
            flexible.append(f"works at a staffing firm or talent marketplace ({company[:40]})")
        if title and not s.get("senior_ok") and title_level(title) - role_level(s) >= 2:
            flexible.append(f"too senior for this seat ({title[:60]})")
        if title and (s.get("senior") or leadership) and TOO_JUNIOR.search(title):
            flexible.append(f"too junior for this seat ({title[:60]})")
        if kind and s.get("outsourcing_out") and OUTSOURCING.search(kind) and not in_target(company, kind, s):
            flexible.append(f"works at an outsourcing or consulting firm ({company[:40]})")
    yrs = person.get("years")
    if yrs is not None and s.get("min_years") and yrs < int(s["min_years"]):
        flexible.append(f"about {yrs} years of work on the CV; this seat needs {s['min_years']}+")
    jc = job_changes_reason(person.get("roles_5y") or []) if s.get("full_time") else None
    if jc:
        flexible.append(jc)
    pay = pay_reason(person.get("pay") or "", person.get("pay_q") or "", s.get("pay"))
    if pay:
        flexible.append(pay)
    if not pr and not s.get("onsite") and is_nearby_only(place, s.get("place") or {}):
        skip = {k for k, hit in (("employer", env), ("pay", pay), ("english", en), ("line", lw)) if hit}
        signs = not_perfect_signs(person, s, facts, skip)
        where = place.get("text") or "a nearby place"
        flexible.append(f"{NEARBY_NOT_PERFECT} (lives in {where[:40]}, outside the market): " + ", ".join(signs)
                        if signs else f"lives in {where[:40]}, near but outside the market")
        flexible.extend([""] * len(signs))   # each sign counts as one more flexible reason
    return fixed, flexible


def sure_no(fixed: list, flexible: list) -> bool:
    """One fixed reason, or two or more flexible reasons together."""
    return bool(fixed) or len(flexible) >= 2


def judge(person: dict, s: dict, facts: Optional[dict] = None) -> list:
    """Every reason this applicant is a sure No, in plain words, or [] when they stay for tiering (no reason,
    or only one flexible reason)."""
    fixed, flexible = assess(person, s, facts)
    return [r for r in fixed + flexible if r] if sure_no(fixed, flexible) else []


# The reason tags: facts about WHY the cleaner took someone out, never a verdict on the person.
# Teamtailor keeps tags on the person, so each starts with "cleaner:" and the comment on the
# application says which job.
TAG_LOCATION = "cleaner: location"
TAG_OTHER = "cleaner: other"
REASON_TAGS_PREFIX = "cleaner: "


def outside_tag(rule: Optional[dict] = None) -> str:
    names = [str(c).upper() for c in list((rule or {}).get("market") or []) + list((rule or {}).get("countries") or [])]
    names = list(dict.fromkeys(names))
    return f"cleaner: outside {names[0]}" if len(names) == 1 else "cleaner: outside market"


def reason_tags(reasons: list, place_rule: Optional[dict] = None) -> list:
    """The reason tags for a sure-No applicant's reasons: location (an excluded state or metro), outside
    the role's market, or other (everything else). [] when they stay."""
    tags = set()
    for r in reasons:
        if r.startswith("lives outside this role's market"):
            tags.add(outside_tag(place_rule))
        elif r.startswith(("lives in a state this client cannot hire in", "lives in a metro area this role leaves out")):
            tags.add(TAG_LOCATION)
        else:
            tags.add(TAG_OTHER)
    return sorted(tags)


def note_text(reasons: list, job_title: str = "") -> str:
    role = f" ({job_title.strip()[:80]})" if job_title and job_title.strip() else ""
    return (f"{NOTE_OPENER}{role}: " + "; ".join(reasons) + ". "
            "Rules only (jobs, place, years, pay, English, availability), no AI. "
            "About this application only: their other applications are not touched.")


CORRECTION_OPENER = "Correction: not an easy reject for this role"
# Where one reason ends and the next starts in a comment ("...; lives outside..."). A reason can hold its own
# "; " ("about 2 years of work on the CV; this seat needs 4+"), so only a known opener starts a new one.
REASON_SPLIT = re.compile(r";\s+(?=founder |works at |too |every job |every employer |no software |about \d|\d+ employers |lives |"
                          r"asks for |rates their |lists English |wants |turned down |current job |nearby but not perfect)")


def reasons_from_note(text: str) -> list:
    """The reasons an earlier cleaner comment gave, read back from its text. [] when it isn't one."""
    t = re.sub(r"<[^>]+>", "", str(text or "")).strip()
    if not t.startswith(NOTE_OPENER):
        return []
    body = t[len(NOTE_OPENER):]
    body = re.sub(r"^\s*\([^)]*\)", "", body).lstrip(" :")
    body = body.split(". Rules only", 1)[0]
    return [r.strip() for r in REASON_SPLIT.split(body) if r.strip()]


def correction_text(old_reasons: list, job_title: str = "") -> str:
    """The comment for someone an earlier run took out who no longer meets any rule, after a rule changed."""
    role = f" ({job_title.strip()[:80]})" if job_title and job_title.strip() else ""
    was = "; ".join(old_reasons) if old_reasons else "the earlier cleaner comment"
    return (f"{CORRECTION_OPENER}{role}. A rule changed after the first run, and this no longer holds: {was}. "
            "They stay for tiering. Rules only, no AI. About this application only.")
