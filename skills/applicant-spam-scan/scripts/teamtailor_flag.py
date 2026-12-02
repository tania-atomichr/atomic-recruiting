"""
Teamtailor Metadata Filter
Flags likely-fake candidates by analyzing resume file metadata.
Supports both PDF and DOCX originals.

Tags assigned:
  spam-likely      — near-certain or very likely spam (multiple or strong signals)
  spam-suspicious  — one weaker signal, worth a human look
  cv-verified      — passed with strong positive signals
  cv-clean         — passed, no issues found
  cv-no-resume     — no file attached or unsupported format

Usage:
    python teamtailor_flag.py

Config:
    Set API_KEY below (or env var TEAMTAILOR_API_KEY).
    Toggle DRY_RUN to skip Teamtailor writes.
    Set JOB_ID for a single job, or DEPARTMENT_ID to scan all jobs in a department.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

# ── Config ────────────────────────────────────────────────────────────────────

API_KEY     = os.environ.get("TEAMTAILOR_API_KEY", "")  # set by scan_role.py
BASE_URL    = "https://api.na.teamtailor.com"
JOB_ID        = None      # Single job int, or None
DEPARTMENT_ID = 7961      # Used when JOB_ID is None and SCAN_ALL is False
SCAN_ALL      = True      # When True, iterate ALL candidates in the database
API_VERSION = "20240904"

DRY_RUN         = False  # ← True = simulate only, no writes to Teamtailor
FORCE_REPROCESS = False  # ← True = ignore existing tags / checkpoint (for re-runs)
WRITE_NOTES     = True   # ← False = fix tags only, skip adding notes (use when re-running
                         #          to correct tags so candidates don't get duplicate notes)
BATCH_SIZE      = 500
MAX_CANDIDATES  = None   # ← set to None for full run

CHECKPOINT_FILE = Path("teamtailor_checkpoint.json")

# One-time reset (Nov 2026 setup): re-tag everyone who applied since RESET_SINCE
# with the new rules, replacing old scan tags. Runs once, resumes if cut off,
# and writes RESET_DONE_FILE when finished. After that the script goes back to
# tagging only new applicants. Set RESET_SINCE = None to turn it off.
RESET_SINCE           = "2026-10-01"
RESET_DONE_FILE       = Path("teamtailor_reset_done.json")
RESET_CHECKPOINT_FILE = Path("teamtailor_reset_checkpoint_v2.json")
LOCK_FILE             = Path("teamtailor_flag.lock")
CSV_FILE        = Path("teamtailor_flagged.csv")

SPAM_LIKELY_TAG     = "spam-likely"
SPAM_SUSPICIOUS_TAG = "spam-suspicious"
CV_VERIFIED_TAG     = "cv-verified"
CV_CLEAN_TAG        = "cv-clean"
CV_NO_RESUME_TAG    = "cv-no-resume"
AUTO_APPLY_TAG      = "auto-apply"   # real person, applied through a paid mass-apply service
SPAM_TAGS = {SPAM_LIKELY_TAG, SPAM_SUSPICIOUS_TAG}
# Tags only a PERSON adds. The scan never changes anyone who carries one, and it
# learns from them: blocklist = confirmed fake, safelist = confirmed real.
SAFELIST_TAG  = "safelist"
BLOCKLIST_TAG = "blocklist"
HUMAN_TAGS = {SAFELIST_TAG, BLOCKLIST_TAG}
ALL_DONE_TAGS = SPAM_TAGS | {CV_VERIFIED_TAG, CV_CLEAN_TAG, CV_NO_RESUME_TAG, AUTO_APPLY_TAG}

# The words above are the scan's own codes: they stay in its logs, its CSV and its memory.
# What a recruiter sees on a candidate in Teamtailor is the name below: short plain words.
# "" means no tag at all: someone who passes carries no scan tag, so the people to review
# are the ones without one. Fit for a role is never a tag: a tag sits on the person across
# every job, and someone can be wrong for one role and right for another.
TAG_NAMES = {
    SPAM_LIKELY_TAG: "Likely fake", SPAM_SUSPICIOUS_TAG: "Possibly fake",
    AUTO_APPLY_TAG: "Auto-applied", CV_NO_RESUME_TAG: "No CV",
    CV_CLEAN_TAG: "", CV_VERIFIED_TAG: "",
    SAFELIST_TAG: "Safelist", BLOCKLIST_TAG: "Blocklist",
}
_NAME_TO_CODE = {name.lower(): code for code, name in TAG_NAMES.items() if name}
# Fact tags: every sign the scan found on a person, stated as a plain fact under its own short
# name, so a recruiter can filter a pile into small batches ("Outlook email" + "Phone other
# state"). A fact tag decides nothing and is never a verdict: the verdict tags above stay what
# they are. Name -> the rule kinds that mean it. Settings: "fact_tags": false writes none.
FACT_TAGS = {
    "No LinkedIn": {"no_linkedin"},
    "New LinkedIn": {"recent_linkedin"},
    "Old LinkedIn": {"old_linkedin"},
    "Outlook email": {"outlook_mail"},
    # a job word in the email, a forwarding inbox on a made-up domain, or four digits on the
    # end that read as a month and a day. Plain digits and an email with nothing of the name
    # are NOT part of it: real people have those as often (see email_shape_facts).
    "Odd email": {"job_word_email", "forwarding_email", "month_day_email",
                  "work_alias_email", "glued_alias_email", "relay_alias_email",
                  "apply_service_domain", "disposable_mail_domain"},
    # phone from another state, or CV, address, answers or two applications naming places far apart
    "Places disagree": {"phone_other_state", "places_disagree", "earlier_other_place", "location_mismatch"},
    "Empty answers": {"empty_role_answers"},
    # text that is not the person's own: answers shared with another applicant, our job post
    # retold as their own work, text an AI tool left in an answer, or a question pasted back
    "Copied or AI text": {"duplicate_answer", "shared_answer_phrases", "cv_echoes_job_post",
                          "resume_copies_job_post", "jd_echo_answer", "ai_answer_leak", "question_in_answer"},
    # the same phone, street address, email or LinkedIn link as another applicant, even only one
    "Shared details": {"shared_address", "address_ring", "shared_phone", "phone_ring",
                       "duplicate_identity", "shared_linkedin", "shared_email"},
}
FACT_TAGS_ON = True
_FACT_NAMES = {name.lower() for name in FACT_TAGS}


def fact_tags(kinds) -> list:
    """The fact tags that the rule kinds found on one person stand for, in table order."""
    kinds = set(kinds or [])
    return [name for name, ks in FACT_TAGS.items() if ks & kinds]


def _with_facts(tags, facts) -> list:
    """A tag list with the scan's fact tags set to exactly `facts` (None = leave them as they
    are). Every other tag stays."""
    if facts is None:
        return sorted(set(tags))
    return sorted({t for t in tags if str(t).strip().lower() not in _FACT_NAMES} | set(facts))
# The most people one whole-database run (the nightly) may scan. Someone who passes carries
# no tag, so the scan's own memory file is what says "already scanned"; if that file were
# ever lost, the nightly would read everyone again and leave a note on each. With this cap
# it stops instead and says so. A normal night is far below it. 0 = no cap.
MAX_NEW_PER_RUN = 1500
# Tags an older version of the scan wrote and no version writes any more: taken off when the
# scan next tags that person.
RETIRED_TAGS = {"unparseable"}


def _tag_code(raw) -> str:
    """The scan's code for a Teamtailor tag, whichever name it carries (the old code or the
    new name, in any case). A tag the scan does not own comes back as it is."""
    text = str(raw).strip()
    low = text.lower()
    return _NAME_TO_CODE.get(low) or (low if low in TAG_NAMES or low in RETIRED_TAGS else text)


def _tag_codes(raw) -> set:
    return {_tag_code(t) for t in _tags_as_list(raw)}


def _tags_with(raw, code: str = "", keep_scan_tags: bool = False) -> list:
    """A candidate's tags with `code` put on under its Teamtailor name. Every other tag of
    the scan (old or new name) comes off unless keep_scan_tags; pass tags and retired tags
    always come off. Tags the scan does not own are never touched."""
    drop = {CV_CLEAN_TAG, CV_VERIFIED_TAG} | RETIRED_TAGS | (set() if keep_scan_tags else ALL_DONE_TAGS)
    kept = {t for t in _tags_as_list(raw) if _tag_code(t) not in drop and _tag_code(t) != code}
    name = TAG_NAMES.get(code, "")   # a verdict with no name (a pass, an unreadable CV) writes no tag
    return sorted(kept | ({name} if name else set()))
# A blocklisted person is silenced once: their real email moves to this custom field (create it
# in Teamtailor as a text field), the email becomes an address that can never receive mail,
# and "unsubscribed" is switched on. Without the field the email is kept and only unsubscribed.
BLOCKLIST_EMAIL_FIELD = "Blocklist original email"
BLOCKED_EMAIL_DOMAIN  = "@blocklist.invalid"
LEGACY_BLOCKLIST_FILE = Path("teamtailor_blocklist.json")   # older scanner's list, merged on load
RING_DAYS        = 365      # people sharing an address within this many days count as one group
RING_MIN         = 3        # this many different names on one address = a ring (spam-likely)
RULE_HITS_FILE   = Path("teamtailor_rule_hits.json")     # what the scan said about each person, and why
RULE_REPORT_FILE = Path("teamtailor_rule_report.txt")    # per-rule accuracy against the human tags
SUMMARY_FILE     = Path("teamtailor_summary.log")        # one line per run
RINGS_FILE       = Path("teamtailor_rings.txt")          # every ring the last run saw, with its members
# "tag" = the end-of-run sweep flags every member of a ring. "report" = it only lists the rings
# in RINGS_FILE, for a person to look at first (settings: "ring_sweep": "report"). A NEW
# applicant who joins a ring is flagged either way.
RING_SWEEP = "tag"

# Private, per-machine settings (API key, client phrases, extra lists) live OUTSIDE this
# file so the same script runs everywhere: spam_scan_settings.json in the working folder,
# or the path in SPAM_SCAN_SETTINGS.
SETTINGS_FILE = Path(os.environ.get("SPAM_SCAN_SETTINGS") or "spam_scan_settings.json")
try:
    _SETTINGS = json.loads(SETTINGS_FILE.read_text()) if SETTINGS_FILE.exists() else {}
except Exception as _e:
    print(f"settings file not read ({_e})")
    _SETTINGS = {}
API_KEY = API_KEY or _SETTINGS.get("api_key", "")

RATE_LIMIT_WINDOW    = 10
RATE_LIMIT_THRESHOLD = 45

PDF_BOT_TOOLS = [
    "headlesschrome", "pdf-lib", "react-pdf", "reportlab", "puppeteer",
    "playwright", "wkhtmltopdf",
    # "skia/pdf" removed — also fires on regular Chrome print-to-PDF
    # "pdfcrowd" removed — used by legitimate resume builders too
    "jspdf", "pdfmake", "weasyprint", "fpdf", "html2pdf",
    "itext", "prince", "apache fop",
]
DOCX_BOT_TOOLS = [
    "python-docx", "docxtpl", "docx4j", "aspose",
    "spire.doc", "itext", "openhtml",
]
TOOL_AUTHOR_NAMES = [
    "python-docx", "pdf-lib", "react-pdf", "reportlab", "docx4j", "aspose",
    "itext", "pdfcrowd", "wkhtmltopdf", "fpdf", "tcpdf", "jspdf", "pdfmake",
    "(anonymous)", "(unspecified)",
    # "un-named" removed — appears in Word when user hasn't configured their name;
    # not a reliable spam indicator on its own. Still triggers author_mismatch → suspicious.
]
PROFESSIONAL_TOOLS = [
    "microsoft word", "libreoffice", "adobe acrobat", "adobe",
    "openoffice", "apple pages", "pages", "wps writer", "latex",
]

CSV_FIELDS = [
    "candidate_id", "name", "email", "created_at", "country", "city",
    "file_type",
    "author", "last_modified_by", "creator", "producer",
    "lang", "creation_date", "mod_date",
    "keywords_field", "title_field", "company",
    "total_time", "revision", "template",
    "hidden_text_count", "hidden_text_content", "tiny_text_count",
    "tag", "failure_reasons", "processed_at",
]

# ── XML namespaces (DOCX / OOXML) ─────────────────────────────────────────────

_NS = {
    "cp":      "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc":      "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "w":       "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "app":     "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
}

# ── Rate limiter ──────────────────────────────────────────────────────────────

class RateLimiter:
    def __init__(self, window: float, threshold: int):
        self.window = window
        self.threshold = threshold
        self._calls: deque = deque()

    def _prune(self):
        now = time.monotonic()
        while self._calls and now - self._calls[0] > self.window:
            self._calls.popleft()

    def wait(self):
        self._prune()
        if len(self._calls) >= self.threshold:
            oldest = self._calls[0]
            sleep_for = self.window - (time.monotonic() - oldest) + 0.1
            if sleep_for > 0:
                time.sleep(sleep_for)
            self._prune()
        self._calls.append(time.monotonic())


rate_limiter = RateLimiter(RATE_LIMIT_WINDOW, RATE_LIMIT_THRESHOLD)

# ── HTTP helpers ──────────────────────────────────────────────────────────────

SESSION = requests.Session()
SESSION.headers.update({
    "Authorization": f"Token token={API_KEY}",
    "X-Api-Version": API_VERSION,
    "Content-Type": "application/vnd.api+json",
    "Accept": "application/vnd.api+json",
})


def _api_request(method: str, path: str, **kwargs) -> dict:
    url = f"{BASE_URL}{path}"
    backoff = 1
    while True:
        rate_limiter.wait()
        resp = getattr(SESSION, method)(url, **kwargs)
        if resp.status_code == 429:
            print(f"  429 rate limited — sleeping {backoff}s")
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)
            continue
        if resp.status_code >= 400:
            print(f"  API error {resp.status_code} on {method.upper()} {path}: {resp.text[:500]}")
        resp.raise_for_status()
        return resp.json()


def api_get(path: str, params: dict = None) -> dict:
    return _api_request("get", path, params=params)


def api_post(path: str, payload: dict) -> dict:
    return _api_request("post", path, json=payload)


def api_patch(path: str, payload: dict) -> dict:
    return _api_request("patch", path, json=payload)


def api_delete(path: str) -> None:
    """DELETE, which answers 204 with no body (so it can't go through _api_request)."""
    backoff = 1
    while True:
        rate_limiter.wait()
        resp = SESSION.delete(f"{BASE_URL}{path}")
        if resp.status_code == 429:
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)
            continue
        if resp.status_code >= 400:
            print(f"  API error {resp.status_code} on DELETE {path}: {resp.text[:300]}")
        resp.raise_for_status()
        return


def download_url(url: str) -> bytes | None:
    for attempt in range(2):
        try:
            resp = requests.get(url, timeout=30)
            if resp.status_code == 200:
                return resp.content
            if attempt == 0:
                time.sleep(5)
        except requests.RequestException:
            if attempt == 0:
                time.sleep(5)
    return None

# ── Checkpoint / CSV ──────────────────────────────────────────────────────────

def load_checkpoint() -> set[str]:
    if CHECKPOINT_FILE.exists():
        data = json.loads(CHECKPOINT_FILE.read_text())
        return set(data.get("processed_ids", []))
    return set()


def save_checkpoint(processed_ids: set[str]):
    CHECKPOINT_FILE.write_text(json.dumps({"processed_ids": list(processed_ids)}))


def open_csv_writer():
    exists = CSV_FILE.exists()
    f = open(CSV_FILE, "a", newline="", encoding="utf-8")
    writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
    if not exists:
        writer.writeheader()
    return f, writer

# ── Candidate + application fetching ─────────────────────────────────────────

def get_department_job_ids(department_id: int) -> list[int]:
    job_ids = []
    page = 1
    while True:
        data = api_get("/v1/jobs", params={
            "filter[department]": department_id,
            "page[size]": 30,
            "page[number]": page,
        })
        batch = data.get("data", [])
        if not batch:
            break
        for j in batch:
            title = j["attributes"].get("title", "?")
            print(f"    Job {j['id']}: {title}")
            job_ids.append(int(j["id"]))
        if not data.get("links", {}).get("next"):
            break
        page += 1
    return job_ids


def iter_job_applications(job_id: int):
    page = 1
    while True:
        data = api_get(
            "/v1/job-applications",
            params={
                "filter[job]": job_id,
                "include": "candidate",
                "page[size]": 30,
                "page[number]": page,
            },
        )
        applications = data.get("data", [])
        if not applications:
            break

        included = {
            item["id"]: item
            for item in data.get("included", [])
            if item["type"] == "candidates"
        }

        for app in applications:
            cand_rel = (
                app.get("relationships", {})
                   .get("candidate", {})
                   .get("data", {})
            )
            cand_id = cand_rel.get("id")
            candidate = included.get(cand_id)
            if candidate:
                app["_job_id"] = job_id
                yield app, candidate

        if not data.get("links", {}).get("next"):
            break
        page += 1


def iter_applications_since(since: str):
    """Every job application created on/after `since`, newest first, with its candidate."""
    page = 1
    while True:
        data = api_get("/v1/job-applications", params={
            "filter[created-at][from]": since,
            "include": "candidate,job",
            "sort": "-created-at",
            "page[size]": 30,
            "page[number]": page,
        })
        applications = data.get("data", [])
        if not applications:
            break
        included = {i["id"]: i for i in data.get("included", []) if i["type"] == "candidates"}
        for app in applications:
            rels = app.get("relationships", {})
            cand_id = (rels.get("candidate", {}).get("data") or {}).get("id")
            job_id = (rels.get("job", {}).get("data") or {}).get("id")
            candidate = included.get(cand_id)
            if candidate:
                app["_job_id"] = int(job_id) if job_id else None
                yield app, candidate
        if page % 50 == 0:
            print(f"  Progress: {page * 30} applications read")
        if not data.get("links", {}).get("next"):
            break
        page += 1


def iter_all_company_jobs() -> list[int]:
    """Return every job ID in the company across all statuses."""
    job_ids = []
    seen = set()
    for status in ("published", "unlisted", "archived", "scheduled"):
        page = 1
        while True:
            data = api_get("/v1/jobs", params={
                "filter[status]": status,
                "page[size]": 30,
                "page[number]": page,
            })
            batch = data.get("data", [])
            if not batch:
                break
            for j in batch:
                jid = int(j["id"])
                if jid not in seen:
                    seen.add(jid)
                    job_ids.append(jid)
            if not data.get("links", {}).get("next"):
                break
            page += 1
    return job_ids


def iter_all_candidates():
    """Iterate every candidate in the DB via all-jobs → applications.
    Yields (app, candidate) tuples. Deduplication happens in main() via processed_ids.
    """
    print("  Fetching all jobs across the company...")
    job_ids = iter_all_company_jobs()
    print(f"  Found {len(job_ids)} jobs total. Scanning applications...")
    for i, job_id in enumerate(job_ids, 1):
        if i % 50 == 0 or i == len(job_ids):
            print(f"  Progress: job {i}/{len(job_ids)}")
        yield from iter_job_applications(job_id)


def fetch_candidate(candidate_id: str) -> dict | None:
    try:
        return api_get(f"/v1/candidates/{candidate_id}").get("data")
    except requests.HTTPError:
        return None

# ── Shared helpers ────────────────────────────────────────────────────────────

def normalize_name_tokens(name: str) -> list[str]:
    nfkd = unicodedata.normalize("NFKD", name)
    ascii_name = nfkd.encode("ascii", "ignore").decode("ascii")
    return [t.lower() for t in re.split(r"\W+", ascii_name) if t]


def _name_in(field_value: str, name_tokens: list[str]) -> bool:
    normalized = (
        unicodedata.normalize("NFKD", field_value)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    # Pieces under 3 letters (an initial like "C") would match almost any author name.
    if any(t in normalized for t in TOOL_AUTHOR_NAMES):
        return False   # a CV generator as the author is never the person
    long_toks = [t for t in name_tokens if len(t) >= 3] or [t for t in name_tokens if t]
    return any(tok in normalized for tok in long_toks)

# ── PDF analysis ──────────────────────────────────────────────────────────────

def _parse_pdf_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    if raw.startswith("D:"):
        raw = raw[2:]
    m_tz = re.search(r"([Z+\-])(\d{2})'?(\d{2})?'?$", raw)
    tz = timezone.utc
    if m_tz and m_tz.group(1) in "+-":
        mins = int(m_tz.group(2)) * 60 + int(m_tz.group(3) or 0)
        tz = timezone(timedelta(minutes=mins if m_tz.group(1) == "+" else -mins))
    base = re.sub(r"[Z+\-]\d{2}'?\d{0,2}'?$", "", raw)
    for fmt in ("%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d"):
        width = len(fmt.replace("%Y", "XXXX").replace("%m", "XX")
                      .replace("%d", "XX").replace("%H", "XX")
                      .replace("%M", "XX").replace("%S", "XX"))
        try:
            return datetime.strptime(base[:width], fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    return None


def _is_white_color(color) -> bool:
    if color is None:
        return False
    if isinstance(color, (int, float)):
        return float(color) >= 0.95
    if isinstance(color, (list, tuple)):
        if len(color) == 1:
            return float(color[0]) >= 0.95
        if len(color) >= 3:
            return all(float(c) >= 0.95 for c in color[:3])
    return False


def analyze_pdf(pdf_bytes: bytes) -> dict:
    result = {
        "file_type": "pdf",
        "author": "",
        "creator": "",
        "producer": "",
        "lang": "",
        "creation_date_raw": "",
        "creation_date_dt": None,
        "mod_date_raw": "",
        "keywords_field": "",
        "title_field": "",
        "company": "",
        "total_time": None,
        "revision": None,
        "template": "",
        "last_modified_by": "",
        "hidden_text_count": 0,
        "hidden_text_content": "",
        "tiny_text_count": 0,
        "parse_error": None,
    }

    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            result["parse_error"] = "pypdf/PyPDF2 not installed"
            return result

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        meta = reader.metadata or {}
        result["author"]           = str(meta.get("/Author")       or meta.get("Author")       or "")
        result["creator"]          = str(meta.get("/Creator")      or meta.get("Creator")      or "")
        result["producer"]         = str(meta.get("/Producer")     or meta.get("Producer")     or "")
        result["lang"]             = str(meta.get("/Lang")         or meta.get("Lang")         or "")
        result["keywords_field"]   = str(meta.get("/Keywords")     or meta.get("Keywords")     or "")
        result["title_field"]      = str(meta.get("/Title")        or meta.get("Title")        or "")
        raw_date = str(meta.get("/CreationDate") or meta.get("CreationDate") or "")
        result["creation_date_raw"] = raw_date
        result["creation_date_dt"]  = _parse_pdf_date(raw_date)
        result["mod_date_raw"]      = str(meta.get("/ModDate") or meta.get("ModDate") or "")
    except Exception as e:
        result["parse_error"] = f"metadata_error:{e}"
        return result

    try:
        import pdfplumber
    except ImportError:
        result["parse_error"] = "pdfplumber not installed"
        return result

    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            hidden_chars = []
            tiny = 0
            for page in pdf.pages:
                # Build list of colored (non-white) filled rectangles on this page.
                # White text sitting ON a colored rect is intentional design (e.g. Canva
                # dark header), not ATS keyword stuffing.
                colored_rects = []
                for rect in (page.rects or []):
                    fill = rect.get("non_stroking_color")
                    if fill is not None and not _is_white_color(fill):
                        colored_rects.append({
                            "x0":    rect.get("x0",     0),
                            "x1":    rect.get("x1",     0),
                            "top":   rect.get("top",    0),
                            "bottom":rect.get("bottom", 0),
                        })

                for ch in page.chars or []:
                    text = ch.get("text", "")
                    if text in ("•", " ", "\t", "\n", ""):
                        continue
                    if _is_white_color(ch.get("non_stroking_color")):
                        # Only flag as hidden if the character's centre is NOT
                        # covered by a colored background rectangle.
                        cx = (ch.get("x0", 0) + ch.get("x1", 0)) / 2
                        cy = (ch.get("top", 0) + ch.get("bottom", 0)) / 2
                        on_colored_bg = any(
                            r["x0"] <= cx <= r["x1"] and r["top"] <= cy <= r["bottom"]
                            for r in colored_rects
                        )
                        if not on_colored_bg:
                            hidden_chars.append(text)
                    size = ch.get("size")
                    if size is not None and size < 4:
                        tiny += 1
            result["hidden_text_count"]   = len(hidden_chars)
            result["hidden_text_content"] = "".join(hidden_chars)
            result["tiny_text_count"]     = tiny
    except Exception as e:
        result["parse_error"] = f"pdfplumber_error:{e}"

    return result

# ── DOCX analysis ─────────────────────────────────────────────────────────────

def _xml_text(root, tag_path: str) -> str:
    el = root.find(tag_path, _NS)
    return (el.text or "").strip() if el is not None else ""


def _parse_iso_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    raw = raw.strip().rstrip("Z")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw[:len(fmt) - fmt.count("%") + 2 * fmt.count("%")],
                                     fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _extract_docx_hidden_text(doc_xml_bytes: bytes) -> tuple[int, str]:
    """Return (count, content) of hidden/white-text characters in a DOCX document.xml."""
    try:
        root = ET.fromstring(doc_xml_bytes)
    except ET.ParseError:
        return 0, ""

    W = _NS["w"]
    chars = []

    for run in root.iter(f"{{{W}}}r"):
        rpr = run.find(f"{{{W}}}rPr")
        if rpr is None:
            continue

        is_hidden = rpr.find(f"{{{W}}}vanish") is not None

        is_white = False
        color_el = rpr.find(f"{{{W}}}color")
        if color_el is not None:
            val = (color_el.get(f"{{{W}}}val") or "").upper().lstrip("#")
            if val in ("FFFFFF", "WHITE") or _hex_is_near_white(val):
                is_white = True

        if not (is_hidden or is_white):
            continue

        for t_el in run.iter(f"{{{W}}}t"):
            for ch in (t_el.text or ""):
                if ch not in ("•", " ", "\t", "\n", "\r"):
                    chars.append(ch)

    return len(chars), "".join(chars)


def _hex_is_near_white(hex_val: str) -> bool:
    if len(hex_val) != 6:
        return False
    try:
        r = int(hex_val[0:2], 16)
        g = int(hex_val[2:4], 16)
        b = int(hex_val[4:6], 16)
        return r >= 242 and g >= 242 and b >= 242
    except ValueError:
        return False


def analyze_docx(docx_bytes: bytes) -> dict:
    result = {
        "file_type": "docx",
        "author": "",
        "last_modified_by": "",
        "creator": "",
        "producer": "",
        "lang": "",
        "creation_date_raw": "",
        "creation_date_dt": None,
        "mod_date_raw": "",
        "keywords_field": "",
        "title_field": "",
        "company": "",
        "total_time": None,
        "revision": None,
        "template": "",
        "hidden_text_count": 0,
        "hidden_text_content": "",
        "tiny_text_count": 0,
        "parse_error": None,
    }

    try:
        zf = zipfile.ZipFile(io.BytesIO(docx_bytes))
    except zipfile.BadZipFile as e:
        result["parse_error"] = f"bad_zip:{e}"
        return result

    names = zf.namelist()

    # docProps/core.xml
    core_path = next((n for n in names if n.lower().endswith("core.xml")), None)
    if core_path:
        try:
            root = ET.fromstring(zf.read(core_path))
            result["author"]           = _xml_text(root, "dc:creator")
            result["last_modified_by"] = _xml_text(root, "cp:lastModifiedBy")
            result["lang"]             = _xml_text(root, "dc:language")
            result["title_field"]      = _xml_text(root, "dc:title")
            result["keywords_field"]   = _xml_text(root, "cp:keywords")
            revision_str               = _xml_text(root, "cp:revision")
            result["revision"]         = int(revision_str) if revision_str.isdigit() else None
            raw_date = _xml_text(root, "dcterms:created")
            result["creation_date_raw"] = raw_date
            result["creation_date_dt"]  = _parse_iso_date(raw_date)
            result["mod_date_raw"]      = _xml_text(root, "dcterms:modified")
        except ET.ParseError as e:
            result["parse_error"] = f"core_xml_error:{e}"

    # docProps/app.xml
    app_path = next((n for n in names if n.lower().endswith("app.xml")), None)
    if app_path:
        try:
            root = ET.fromstring(zf.read(app_path))
            result["creator"]  = _xml_text(root, "app:Application")
            result["company"]  = _xml_text(root, "app:Company")
            result["template"] = _xml_text(root, "app:Template")
            total_time_str     = _xml_text(root, "app:TotalTime")
            result["total_time"] = int(total_time_str) if total_time_str.isdigit() else None
        except ET.ParseError:
            pass

    # word/document.xml — hidden / white text
    doc_path = next((n for n in names if re.search(r"word/document\.xml$", n, re.I)), None)
    if doc_path:
        try:
            count, content = _extract_docx_hidden_text(zf.read(doc_path))
            result["hidden_text_count"]   = count
            result["hidden_text_content"] = content
        except Exception as e:
            if not result["parse_error"]:
                result["parse_error"] = f"doc_xml_error:{e}"

    return result

# ── Scoring rules ─────────────────────────────────────────────────────────────

# Names Word, Google Docs, Canva and laptops write when the owner never set one.
# They say nothing about who wrote the CV, so they never count as a wrong author.
DEFAULT_AUTHOR_NAMES = {
    "un-named", "unnamed", "nullobject", "administrator", "admin", "user", "author", "owner",
    "dev", "dell", "hp", "lenovo", "asus", "acer", "pc", "microsoft office user",
    "microsoft account", "windows user", "usuario", "utilisateur", "office", "home", "",
}


def _is_default_author(name: str) -> bool:
    return (name or "").strip().lower() in DEFAULT_AUTHOR_NAMES


def apply_rules(
    candidate_name: str,
    created_at_str: str,
    meta: dict,
) -> tuple[str, list[str]]:
    if meta.get("parse_error") and not meta["author"] and not meta["creator"]:
        return "unparseable", [meta["parse_error"]]

    failures = []
    name_tokens = normalize_name_tokens(candidate_name)
    file_type = meta.get("file_type", "pdf")

    # Rule 1: Author mismatch
    author = (meta["author"] or "").strip()
    if author and not _is_default_author(author) and not _name_in(author, name_tokens):
        field_label = "dc:creator" if file_type == "docx" else "/Author"
        failures.append(
            f"author_mismatch ({field_label}='{author}', candidate='{candidate_name}')"
        )

    # Rule 1b (DOCX only): lastModifiedBy mismatch
    last_mod = (meta.get("last_modified_by") or "").strip()
    if file_type == "docx" and last_mod and not _is_default_author(last_mod) and not _name_in(last_mod, name_tokens):
        failures.append(
            f"last_modified_by_mismatch (lastModifiedBy='{last_mod}', "
            f"candidate='{candidate_name}')"
        )

    # Rule 2: Bot generator tool
    bot_list = DOCX_BOT_TOOLS if file_type == "docx" else PDF_BOT_TOOLS
    creator_lower  = (meta["creator"]  or "").lower()
    producer_lower = (meta["producer"] or "").lower()
    for tool in bot_list:
        if tool in creator_lower or tool in producer_lower:
            failures.append(
                f"bot_tool_detected (Application/Creator='{meta['creator']}'"
                + (f", Producer='{meta['producer']}'" if meta["producer"] else "")
                + ")"
            )
            break

    # Rule 3: Hidden text (> 5 non-whitespace chars)
    if meta["hidden_text_count"] > 5:
        failures.append(f"hidden_text (count={meta['hidden_text_count']})")

    # Rule 4: Just-in-time generation
    # Only flag if created within 12h of the application — beyond that it's too
    # common (people update their CV the same day) to be meaningful on its own.
    if meta["creation_date_dt"] and created_at_str:
        try:
            created_at = datetime.fromisoformat(
                created_at_str.replace("Z", "+00:00")
            )
            delta = abs(
                (meta["creation_date_dt"] - created_at).total_seconds()
            )
            if delta <= 12 * 3600:
                failures.append(
                    f"jit_generation (file_date='{meta['creation_date_raw']}', "
                    f"applied='{created_at_str}', delta={delta / 3600:.1f}h)"
                )
        except (ValueError, TypeError):
            pass

    # Rule 5: Zero editing time (DOCX only) — document was generated, never typed
    if file_type == "docx" and meta.get("total_time") is not None and meta["total_time"] <= 1:
        failures.append(f"zero_edit_time (TotalTime={meta['total_time']} min)")

    verdict = "flag" if failures else "pass"
    return verdict, failures


def score_tag(meta: dict, reasons: list[str]) -> str:
    """Map detected signals to one of the 5 tags."""
    if reasons and all(r.startswith("jit_generation") for r in reasons):
        reasons = []   # a CV made the same day you apply is normal; it only counts with another sign
    if not reasons:
        # Determine clean tier
        author        = (meta.get("author") or "").strip()
        creator_lower = (meta.get("creator") or "").lower()
        name_tokens   = normalize_name_tokens(author) if author else []

        is_professional = any(t in creator_lower for t in PROFESSIONAL_TOOLS)
        # No mismatch was raised, so a real author name matched the applicant. A default
        # name (NullObject, Administrator, a laptop brand) matched nobody: it proves nothing.
        author_matches  = bool(author and name_tokens) and not _is_default_author(author)

        creation_dt = meta.get("creation_date_dt")
        file_is_old = False
        # We don't have created_at here, but if creation_date_dt is set and > 14 days
        # in the past from now that's a reasonable proxy
        if creation_dt:
            days_old = (datetime.now(timezone.utc) - creation_dt).days
            file_is_old = days_old > 14

        positive_signals = sum([is_professional, author_matches, file_is_old])
        if positive_signals >= 2:
            return CV_VERIFIED_TAG
        return CV_CLEAN_TAG

    author_lower   = (meta.get("author")   or "").lower()
    creator_lower  = (meta.get("creator")  or "").lower()
    producer_lower = (meta.get("producer") or "").lower()

    is_tool_author  = any(t in author_lower   for t in TOOL_AUTHOR_NAMES)
    is_google_docs  = "google docs" in producer_lower or "google docs" in creator_lower
    is_flowcv       = "flowcv" in creator_lower or "flowcv" in producer_lower
    # LinkedIn exports use headless Chrome but are legitimate — detect by metadata or
    # by the author field matching the candidate (LinkedIn sets author = person's name)
    is_linkedin     = (
        "linkedin" in author_lower or          # e.g. /Author='LinkedIn'
        "linkedin" in creator_lower or
        "linkedin" in producer_lower or
        "linkedin" in (meta.get("title_field")    or "").lower() or
        "linkedin" in (meta.get("keywords_field") or "").lower()
    )
    hidden_count    = meta.get("hidden_text_count", 0)
    total_time      = meta.get("total_time")

    has_bot         = any(r.startswith("bot_tool_detected")         for r in reasons)
    has_jit         = any(r.startswith("jit_generation")            for r in reasons)
    has_hidden      = any(r.startswith("hidden_text")               for r in reasons)
    has_author_mis  = any(r.startswith("author_mismatch")           for r in reasons)
    has_lastmod_mis = any(r.startswith("last_modified_by_mismatch") for r in reasons)
    has_zero_time   = any(r.startswith("zero_edit_time")            for r in reasons)

    jit_delta = None
    for r in reasons:
        if r.startswith("jit_generation"):
            m = re.search(r"delta=([\d.]+)h", r)
            if m:
                jit_delta = float(m.group(1))

    # ── CRITICAL / HIGH → spam-likely ─────────────────────────────────────────
    if is_tool_author:
        return SPAM_LIKELY_TAG
    if hidden_count > 100:                         # raised from 50 — design tools can
        return SPAM_LIKELY_TAG                     # produce 50–100 chars of white-on-color
    if len(reasons) >= 3:
        return SPAM_LIKELY_TAG
    # Bot + instant JIT → spam only when the author is ALSO wrong.
    # LinkedIn/Canva use headless Chrome but set the author to the person's real name,
    # so has_author_mis would be False for them.
    if has_bot and has_jit and has_author_mis and jit_delta is not None and jit_delta <= 1.0:
        return SPAM_LIKELY_TAG
    if has_zero_time:
        return SPAM_LIKELY_TAG
    if has_bot and has_author_mis and not is_google_docs and not is_flowcv and not is_linkedin and len(reasons) >= 2:
        return SPAM_LIKELY_TAG
    if has_author_mis and has_lastmod_mis:
        return SPAM_LIKELY_TAG
    # Named third-party author (resume shop / mill) + JIT ≤ 6h → spam-likely.
    # Generic placeholders like "Un-named" or "Administrator" are excluded — those
    # just mean the user didn't configure Word, not that someone else wrote the CV.
    _GENERIC_AUTHORS = {"un-named", "administrator", "admin", "user", "author", "owner"}
    _author_str = author_lower.strip()
    _is_generic = not _author_str or any(g in _author_str for g in _GENERIC_AUTHORS)
    if has_author_mis and has_jit and not _is_generic and jit_delta is not None and jit_delta <= 6.0:
        return SPAM_LIKELY_TAG
    # has_hidden alone (6–100 chars) → falls through to spam-suspicious below;
    # only a strong signal when the count is high (caught above) or combined with others
    # Only escalate quick JIT + 2 signals when there's also an author mismatch.
    # Without author mismatch, bot + JIT is consistent with a LinkedIn export.
    if has_author_mis and len(reasons) >= 2 and has_jit and jit_delta is not None and jit_delta <= 2.0:
        return SPAM_LIKELY_TAG

    # ── MEDIUM / LOW → spam-suspicious ────────────────────────────────────────
    return SPAM_SUSPICIOUS_TAG

# ── Identity checks (added Nov 2026) ─────────────────────────────────────────
# Fakes that pass the resume-metadata rules mostly share these traits: bulk
# auto-apply relay emails (name.xyz@throwaway-domain), "candidate service" or
# disposable mail domains, and the same person applying under several aliases
# with one phone number. These run BEFORE the photo skip and the resume scan.
COMMON_EMAIL_DOMAINS = {
    "gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "live.com",
    "proton.me", "protonmail.com", "pm.me", "aol.com", "me.com", "msn.com", "gmx.com",
    "zoho.com", "outlook.es", "hotmail.es", "yahoo.es", "yahoo.com.br", "yahoo.com.mx",
    "hotmail.com.ar", "hotmail.com.br", "outlook.com.br",
}
KNOWN_RELAY_DOMAINS = {
    "flintgaze.com", "plonkyard.com", "ivboxy.com", "limevent.com", "brickwharf.com",
    "nuvorole.com", "woolbattery.com", "mosthive.com", "flintkettle.com", "nuvfolio.com",
    "kardexi.com", "palehammer.com", "wpolio.com", "profilecove.com", "rolevero.com",
    "mossanchor.com", "workwaypoint.com",
}
APPLY_SERVICE_RE = re.compile(
    r"(candidate|talentleague|standout|nextstepcareer|careermail|jobassist|jobflow|topcandidate)", re.I)
DISPOSABLE_RE = re.compile(
    r"(mailhost|mailbox|mailpad|mailfly|mailzoq|tivomail|lettergate|mailmessage|emailhub|whisperpost|contactbox|inbox|\.click$)", re.I)
# name.work@ / name.dev@ on a normal provider: a second inbox made for applying.
# Common among real developers too, so it only counts together with another signal.
WORK_ALIAS_RE = re.compile(r"(?:[._-](?:work|dev|swe|jobs?|careers?|tech|eng|hire)\d*|(?<=[a-z])(?:work|jobs)\d*)$")
WEAK_KINDS = {"work_alias_email", "location_mismatch", "datacenter_town", "no_linkedin",
              "blocklist_name"}
# Soft signs are common among real people (no LinkedIn link). They never tag anyone by
# themselves and never lift a tag to spam-likely: with one other weak sign they give
# spam-suspicious.
SOFT_KINDS = {"no_linkedin"}
# Signs that are only watched: they are logged and scored against the human tags in the
# weekly report, and never tag anyone until a person promotes them out of this set.
OBSERVE_KINDS = {"digit_email", "phone_other_state", "outlook_mail", "places_disagree", "famous_low_ask",
                 "glued_alias_email", "empty_role_answers", "monthly_ask", "email_without_name",
                 "handle_digits_differ", "earlier_other_place", "old_linkedin",
                 "shared_linkedin", "shared_email",
                 "job_word_email", "forwarding_email", "month_day_email"}
# "lastnamedev@": the applicant's own name with a work word glued on. Only counted when what
# stands before the word ends with their own first or last name, so a surname that happens to
# end in "dev" is never read as one. Watched only.
GLUED_ALIAS_RE = re.compile(r"^(.*[a-z])(dev|swe|eng|tech|work|jobs|codes)\d*$")
# Two or more digits on the end: "name91", and also a letter with a long number ("d4410077").
DIGIT_EMAIL_RE = re.compile(r"[a-z]\d{2,}$")
# The three email shapes behind the "Odd email" fact (the admin's pick, 2026-12-02). Measured on
# every applicant of one role against 600 people our recruiters had screened, each was about
# seven times more common on the role: a job word in the email, a forwarding inbox on a
# made-up domain, and four digits on the end that read as a month and a day. Plain digits and
# an email with nothing of the name in it were as common among the screened people, so they
# are not part of the fact. All three are watched only: they never tag anyone.
JOB_WORDS = ("developer|devs|dev|swe|engineering|engineer|tech|works|work|jobs|job|coding|coder|"
             "codes|code|software|apply|careers|career|hire|expert|xpert")
_JOB_FILLERS = "web|apps|app|senior|sr|full|stack|front|back|end|ui|ux|ai|ml|pro|the|with|my|talent|flow|space|application"
_JOB_RUN_RE = re.compile(rf"(?:{JOB_WORDS}|{_JOB_FILLERS})+")
_JOB_CORE_RE = re.compile(JOB_WORDS)
MONTH_DAY_EMAIL_RE = re.compile(r"(?<!\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])$")
FORWARD_DOMAIN_RE = re.compile(r"mail|job|role|profile|pouch|waypoint")
# Real mail providers and schools whose name holds one of those words.
OTHER_MAIL_DOMAINS = {
    "googlemail.com", "ymail.com", "rocketmail.com", "fastmail.com", "fastmail.fm", "mail.com",
    "email.com", "hey.com", "tutanota.com", "tuta.io", "hushmail.com", "mailbox.org", "mail.ru",
    "protonmail.ch", "yandex.com", "qq.com", "163.com", "naver.com",
}
_SCHOOL_DOMAIN_RE = re.compile(r"\.(?:edu|gov|mil)$|\.(?:edu|ac|gov)\.[a-z]{2}$")


def _own_name_parts(name: str) -> tuple:
    """The person's name tokens (letters only), and every start of three letters or more of a
    token of four or more ("matt" of "matthew"), longest first."""
    tokens = [re.sub(r"[^a-z]", "", t) for t in normalize_name_tokens(name)]
    tokens = [t for t in tokens if t]
    starts = {t[:n] for t in tokens if len(t) >= 4 for n in range(3, len(t))}
    whole = {t for t in tokens if len(t) >= 3}
    return tokens, sorted(whole | starts, key=len, reverse=True)


def _job_word_email(email: str, name: str) -> str:
    """The job word in an email ("dev" in "cal.carrowdev@"), or "". Fairness: a word counts only
    when it stands before or after the person's own name ("carrowdev", "dev.cal.carrow"), or
    when the email is job words and the person's initials and nothing else ("webdev@",
    "ccdev@"). Letters that could be another name are never read as a job word: a name that
    holds "dev" is a name, and so is a word standing between two parts of the name. A piece
    that is the person's own name, or the start of it, is never a job word either."""
    local = _plain((email or "").split("@")[0]).lower()
    tokens, own_parts = _own_name_parts(name)
    initials = {t[0] for t in tokens}
    short = {t for t in tokens if len(t) <= 2}
    segs = []   # in order: "own", "other", or the job word found
    for piece in re.split(r"[^a-z]+", local):
        for part in own_parts:
            piece = piece.replace(part, " | ")
        for seg in piece.split():
            if seg == "|":
                segs.append("own")
                continue
            if seg in short or (len(seg) <= 2 and set(seg) <= initials):
                continue   # the person's initials: neither a name nor a word
            for cut in (0, 1, 2):   # "kdev": the person's own initials before the word
                rest = seg[cut:]
                if set(seg[:cut]) <= initials and _JOB_RUN_RE.fullmatch(rest) and _JOB_CORE_RE.search(rest):
                    segs.append(_JOB_CORE_RE.search(rest).group(0))
                    break
            else:
                segs.append("other")
    # "ai" or "ml" is a job word only on the very end, after both parts of the person's own
    # name ("cal.carrow.ai@"): anywhere else it could be a name or initials.
    masked = _mask_own(local, own_parts)
    tail = re.search(r"(?:\||[^a-z|])(ai|ml)\d*$", masked)
    if tail and masked.count("|") >= 2 and tail.group(1) not in short and not set(tail.group(1)) <= initials:
        return tail.group(1)
    words = [x for x in segs if x not in ("own", "other")]
    if not words:
        return ""
    if "own" in segs:
        ends = [x for x in (segs[0], segs[-1]) if x not in ("own", "other")]
        return ends[0] if ends else ""
    return "" if "other" in segs else words[0]


def _mask_own(local: str, own_parts: list) -> str:
    """The email's first half with every part of the person's own name replaced by "|"."""
    for part in own_parts:
        local = local.replace(part, "|")
    return local


def _forwarding_email(email: str, name: str) -> bool:
    """An inbox on a made-up forwarding domain: a known one, a domain named like a mail or job
    service, or an address ending in three letters that are no part of the name
    ("cal.carrow.qzj@"). Never one of the big providers, a school or a government."""
    local, _, domain = (email or "").strip().lower().partition("@")
    if (not domain or domain in COMMON_EMAIL_DOMAINS or domain in OTHER_MAIL_DOMAINS
            or OUTLOOK_MAIL_RE.match(domain) or _SCHOOL_DOMAIN_RE.search(domain)
            or domain.endswith(".invalid")):
        return False
    if domain in KNOWN_RELAY_DOMAINS or FORWARD_DOMAIN_RE.search(domain.rsplit(".", 1)[0]):
        return True
    end = re.search(r"\.([a-z]{3})$", local)
    if not end:
        return False
    tokens, own_parts = _own_name_parts(name)
    return end.group(1) not in own_parts and not _JOB_CORE_RE.fullmatch(end.group(1))


def email_shape_facts(email: str, name: str) -> list:
    """The email shapes that make the "Odd email" fact, as rule hits. Watched only."""
    email = (email or "").strip().lower()
    local = email.split("@")[0] if "@" in email else ""
    if not local or email.endswith(".invalid"):
        return []
    hits = []
    word = _job_word_email(email, name)
    if word:
        hits.append(f"job_word_email (\"{word}\" in {email})")
    if _forwarding_email(email, name):
        hits.append(f"forwarding_email ({email})")
    if MONTH_DAY_EMAIL_RE.search(local):
        hits.append(f"month_day_email ({email})")
    return hits
OUTLOOK_MAIL_RE = re.compile(r"^(outlook|hotmail|live|msn)\.[a-z.]{2,6}$")
# Fake-identity tells (added 2026-11-30). Any ONE of these alone means spam-likely:
# no real applicant has a placeholder profile link, a fiction-only 555-01xx phone,
# or a digit glued to both first and last name.
STRONG_KINDS = {"placeholder_link", "fiction_phone", "numbered_name", "throwaway_domain",
                "pasted_answer_many", "address_ring", "phone_ring", "blocklist_match"}
# Job sites that fill in or send applications for people. Someone who comes from one of them
# and whose ONLY signs are the kind such a tool leaves (a CV made by a tool, answers written by
# an AI) is a real person mass-applying: tagged auto-apply, not spam. Any identity sign (new
# LinkedIn, shared phone, answers copied from other applicants...) keeps the spam tag.
MASS_APPLY_SOURCES = {"jobright.ai", "easyhired.co", "easyhired.com"}
# Past work copied from our own job post (in the CV or in an answer) is NOT in this set: the
# work history is invented whoever sent it, so it keeps the spam tag.
TOOL_MADE_KINDS = {"bot_tool_detected", "jit_generation", "author_mismatch", "last_modified_by_mismatch",
                   "zero_edit_time", "ai_answer_leak", "question_in_answer", "answer_contradicts_cv"} | SOFT_KINDS
# US phone area code -> state (public numbering-plan data), to compare with the address.
_AREA_CODES = (
    "AK:907 AL:205,251,256,334,659,938 AR:327,479,501,870 AZ:480,520,602,623,928 "
    "CA:209,213,279,310,323,341,350,369,408,415,424,442,510,530,559,562,619,626,628,650,657,661,669,"
    "707,714,738,747,760,805,818,820,831,837,840,858,909,916,925,949,951 CO:303,719,720,970,983 "
    "CT:203,475,860,959 DC:202,771 DE:302 FL:239,305,321,324,352,386,407,448,561,645,656,689,727,728,"
    "754,772,786,813,850,863,904,941,954 GA:229,404,470,478,678,706,762,770,912,943 HI:808 "
    "IA:319,515,563,641,712 ID:208,986 IL:217,224,309,312,331,447,464,618,630,708,730,773,779,815,847,"
    "861,872 IN:219,260,317,463,574,765,812,930 KS:316,620,785,913 KY:270,364,502,606,859 "
    "LA:225,318,337,504,985 MA:339,351,413,508,617,774,781,857,978 MD:227,240,301,410,443,667 ME:207 "
    "MI:231,248,269,313,517,586,616,679,734,810,906,947,989 MN:218,320,507,612,651,763,924,952 "
    "MO:235,314,417,557,573,636,660,816,975 MS:228,601,662,769 MT:406 "
    "NC:252,336,472,704,743,828,910,919,980,984 ND:701 NE:308,402,531 NH:603 "
    "NJ:201,551,609,640,732,848,856,862,908,973 NM:505,575 NV:702,725,775 "
    "NY:212,315,329,332,347,363,516,518,585,607,624,631,646,680,716,718,838,845,914,917,929,934 "
    "OH:216,220,234,283,326,330,380,419,436,440,513,567,614,740,937 OK:405,539,572,580,918 "
    "OR:458,503,541,971 PA:215,223,267,272,412,445,484,570,582,610,717,724,814,835,878 RI:401 "
    "SC:803,821,839,843,854,864 SD:605 TN:423,615,629,731,865,901,931 "
    "TX:210,214,254,281,325,346,361,409,430,432,469,512,682,713,726,737,806,817,830,832,903,915,936,"
    "940,945,956,972,979 UT:385,435,801 VA:276,434,540,571,686,703,757,804,826,948 VT:802 "
    "WA:206,253,360,425,509,564 WI:262,274,353,414,534,608,715,920 WV:304,681 WY:307")
AREA_CODE_STATE = {c: st for part in _AREA_CODES.split() for st, cs in [part.split(":")] for c in cs.split(",")}
US_STATES = {"alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
             "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA",
             "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
             "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
             "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
             "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV", "new hampshire": "NH",
             "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC",
             "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
             "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN",
             "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
             "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC"}
_STATE_NAME = {v: k.title() for k, v in US_STATES.items()}
# A number from the state next door is ordinary (people live across a border from where they
# got their phone), so only a state that does not touch the address's state counts.
_NEXT_TO = {
    "AL": "FL GA MS TN", "AZ": "CA CO NM NV UT", "AR": "LA MO MS OK TN TX", "CA": "AZ NV OR",
    "CO": "AZ KS NE NM OK UT WY", "CT": "MA NY RI NJ", "DE": "MD NJ PA", "DC": "MD VA", "FL": "AL GA",
    "GA": "AL FL NC SC TN", "ID": "MT NV OR UT WA WY", "IL": "IA IN KY MO WI", "IN": "IL KY MI OH",
    "IA": "IL MN MO NE SD WI", "KS": "CO MO NE OK", "KY": "IL IN MO OH TN VA WV", "LA": "AR MS TX",
    "ME": "NH", "MD": "DC DE PA VA WV", "MA": "CT NH NY RI VT", "MI": "IN OH WI", "MN": "IA ND SD WI",
    "MS": "AL AR LA TN", "MO": "AR IA IL KS KY NE OK TN", "MT": "ID ND SD WY", "NE": "CO IA KS MO SD WY",
    "NV": "AZ CA ID OR UT", "NH": "MA ME VT", "NJ": "DE NY PA CT", "NM": "AZ CO OK TX UT",
    "NY": "CT MA NJ PA VT", "NC": "GA SC TN VA", "ND": "MN MT SD", "OH": "IN KY MI PA WV",
    "OK": "AR CO KS MO NM TX", "OR": "CA ID NV WA", "PA": "DE MD NJ NY OH WV", "RI": "CT MA",
    "SC": "GA NC", "SD": "IA MN MT ND NE WY", "TN": "AL AR GA KY MO MS NC VA", "TX": "AR LA NM OK",
    "UT": "AZ CO ID NM NV WY", "VT": "MA NH NY", "VA": "DC KY MD NC TN WV", "WA": "ID OR",
    "WV": "KY MD OH PA VA", "WI": "IA IL MI MN", "WY": "CO ID MT NE SD UT"}
# LinkedIn's automatic profile link ends in a 9-character code (/in/jane-doe-0a1b2c444).
# Read as a hex number, the last 3 characters of the code count upward over time, so they
# date the profile. LINKEDIN_CODE_DATES holds codes whose "Joined" month a person read off
# the profile (More > About this profile); the script estimates every other code from them.
# A profile made less than RECENT_LINKEDIN_MONTHS before applying is medium: spam-suspicious
# on its own (decided 2026-11-30). Add a confirmed point now and then to keep it sharp.
LINKEDIN_CODE_DATES = [["172", "2018-10"], ["196", "2019-10"], ["3a9", "2026-01"],
                       ["429", "2026-08"], ["42b", "2026-08"], ["445", "2026-10"]]
RECENT_LINKEDIN_MONTHS = 12
RECENT_LINKEDIN_RE = re.compile(r"linkedin\.com/in/[a-z0-9%-]+-([0-9a-f]{9})/?(?=[?#\s\"'),;]|$)", re.I)
# A street address in the CV ("100 Example Ave"). Two different applicants on the same
# street address (a hotel, a mail drop) is medium, like a shared phone.
STREET_RE = re.compile(
    r"\b(\d{1,6})\s+((?:[NSEW]\.?|north|south|east|west)\s+)?([a-z0-9]+(?:\s+[a-z0-9]+){0,3}?)\s+"
    r"(st|street|ave|avenue|rd|road|blvd|boulevard|dr|drive|ln|lane|way|ct|court|pl|place|pkwy|parkway|hwy|highway|ter|terrace|cir|circle"
    r"|loop|trl|trail|plz|plaza|sq|square|cv|cove|xing|crossing|pt|point|aly|alley|row|run|path|pike|walk|bend|pass)\b\.?", re.I)
_STREET_WORDS = {"street": "st", "avenue": "ave", "road": "rd", "boulevard": "blvd", "drive": "dr",
                 "lane": "ln", "court": "ct", "place": "pl", "parkway": "pkwy", "highway": "hwy",
                 "terrace": "ter", "circle": "cir", "trail": "trl", "plaza": "plz", "square": "sq",
                 "cove": "cv", "crossing": "xing", "point": "pt", "alley": "aly",
                 "north": "n", "south": "s", "east": "e", "west": "w"}
# Email domains seen ONLY on fake applicants. Any one of these alone = spam-likely.
# Add a domain here when a new fake shows up.
THROWAWAY_DOMAINS = {"inboxrupt.com"}
PLACEHOLDER_LINK_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in|github\.com|gitlab\.com|behance\.net|dribbble\.com)/"
    r"(example|examples|yourname|your-name|your_name|yourprofile|your-profile|username|user-name|user_name|user"
    r"|johndoe|john-doe|janedoe|jane-doe|test|testing|sample|placeholder|profile|name|me|candidate"
    r"|firstname|first-name|firstname-lastname|first-last|fullname|full-name|abc|xyz|xxx|xxxx|123|12345|demo|dummy|fake)"
    r"(?=[/?#\s\"'),;]|$)", re.I)
# A bare site root ("linkedin.com", "linkedin.com/in/", "github.com/") with no profile after it.
# Checked only on the profile link and the answers, never the CV text: PDF text often
# breaks a real link across two lines, which would look like a bare root.
BARE_LINK_RE = re.compile(
    r"(?:^|[\s\"'(])(?:https?://)?(?:www\.)?(?:linkedin\.com(?:/in)?|github\.com)/?(?=[\s\"'),;]|$)", re.I)
# Towns that are mostly data centers: a VPN or cloud machine shows up here.
DATACENTER_TOWNS = {"ashburn"}
US_CA = {"US", "CA"}
JUNK_NAME_RE = re.compile(r"^(asdf|qwer|sdfg|test|xxx|aaa)", re.I)
IDENTITY_INDEX_FILE = Path("teamtailor_identity_index.json")
try:
    _IDENTITY_INDEX = json.loads(IDENTITY_INDEX_FILE.read_text())
except Exception:
    _IDENTITY_INDEX = {}   # last 9 phone digits -> list of [candidate_id, lowercased name]


def _save_identity_index():
    try:
        IDENTITY_INDEX_FILE.write_text(json.dumps(_IDENTITY_INDEX))
    except Exception as e:
        print(f"  identity index not saved ({e})")
    _save_answer_runs()


# ── Role answers that share long, rare phrases with another applicant ────────
# Two people who answer "what did you last ship" in their own words do not land on the same
# ten words in a row. Two profiles written by one hand, or by one tool from one template, do.
# Each applicant's role answers are kept as the numbers of their six-word phrases, per job,
# so a later run can compare without reading anyone again. Phrases from the question itself
# are left out, and so is any phrase more than ANSWER_RUN_MAX_PEOPLE applicants use (form
# text, stock wording). See shared_answer_sweep for what is done with a match.
# ── Role answers that share long phrases with another applicant of the same job ──
# Two people who each wrote their own answers almost never share a run of six words, let alone
# five of them. The scan keeps, per job, the six-word phrases of every applicant's role answers
# (as numbers, never the text) in ANSWER_RUNS_DIR. A phrase counts only when 2 to
# ANSWER_RUN_MAX_PEOPLE applicants of the job use it: what dozens of people write ("I have
# five years of experience with") says nothing about any pair. Pairs only, never chains.
ANSWER_RUN_WORDS = 6
ANSWER_RUN_MAX_PEOPLE = 10
SHARED_RUNS_LINE = 5          # this many shared phrases with ONE other applicant (0 = off)
ANSWER_RUNS_DIR = Path("teamtailor_answer_runs")
_ANSWER_RUNS: dict = {}       # job id -> {candidate id: [phrase numbers]}, read when first needed
_ANSWER_RUNS_DIRTY: set = set()
_ANSWER_RUN_WORDS: dict = {}  # this run only: candidate id -> {phrase number: its words}
_PASSED: dict = {}            # this run only: candidate id -> who they are, for people who passed


def _answer_runs(job_id) -> dict:
    job = str(job_id)
    if job not in _ANSWER_RUNS:
        try:
            _ANSWER_RUNS[job] = json.loads((ANSWER_RUNS_DIR / f"{job}.json").read_text())
        except Exception:
            _ANSWER_RUNS[job] = {}
    return _ANSWER_RUNS[job]


def _save_answer_runs():
    try:
        for job in sorted(_ANSWER_RUNS_DIRTY):
            ANSWER_RUNS_DIR.mkdir(exist_ok=True)
            (ANSWER_RUNS_DIR / f"{job}.json").write_text(json.dumps(_ANSWER_RUNS.get(job) or {}))
        _ANSWER_RUNS_DIRTY.clear()
    except Exception as e:
        print(f"  answer phrases not saved ({e})")


def _remember_answer_runs(cand_id, job_id, role_answers: dict, q_titles: dict):
    """Keep the six-word phrases of this person's role answers for the job."""
    if not job_id or not SHARED_RUNS_LINE:
        return
    asked, titles = set(), []
    for title in q_titles.values():
        asked |= _shingles(_words(title), ANSWER_RUN_WORDS)
        if len(_words(title)) >= 4:
            titles.append(" ".join(_words(title)))
    runs = {}
    for text in role_answers.values():
        flat = " ".join(_words(text))
        for title in titles:          # a question repeated inside the answer is nobody's own words
            flat = flat.replace(title, "|")
        for part in flat.split("|"):
            for phrase in _shingles(part.split(), ANSWER_RUN_WORDS):
                if phrase not in asked:
                    runs[zlib.crc32(phrase.encode())] = phrase
    store, cid = _answer_runs(job_id), str(cand_id)
    if runs:
        store[cid] = sorted(runs)[:400]
        _ANSWER_RUN_WORDS[cid] = runs
    elif cid in store:
        del store[cid]
    _ANSWER_RUNS_DIRTY.add(str(job_id))


def _shared_answer_match(cand_id, job_id, owners: dict | None = None) -> tuple:
    """(other candidate id, the shared phrase numbers) for the applicant of the same job whose
    role answers share the most rare phrases with this one's; ("", []) when nobody does."""
    store, cid = _answer_runs(job_id), str(cand_id)
    if owners is None:
        owners = {}
        for other, runs in store.items():
            for r in runs:
                owners.setdefault(r, []).append(other)
    shared: dict = {}
    for r in store.get(cid) or []:
        who = owners.get(r) or []
        if 2 <= len(who) <= ANSWER_RUN_MAX_PEOPLE:
            for other in who:
                if other != cid:
                    shared.setdefault(other, []).append(r)
    if not shared:
        return "", []
    other, runs = max(shared.items(), key=lambda kv: (len(kv[1]), kv[0]))
    return other, sorted(runs)


def shared_answer_sweep(csv_writer) -> int:
    """At the end of a run, when every applicant's answers are known: someone who PASSED and
    whose role answers share SHARED_RUNS_LINE or more rare phrases with one other applicant of
    the same job becomes "Possibly fake". Only people who passed are touched: someone already
    tagged keeps their tag. The other half of the pair is flagged too when the scan passed them
    on an earlier run. Returns how many people moved."""
    if not SHARED_RUNS_LINE:
        return 0
    moved = 0
    by_job: dict = {}
    for cid, who in _PASSED.items():
        by_job.setdefault(str(who.get("job") or ""), []).append(cid)
    for job, cids in by_job.items():
        if not job:
            continue
        owners: dict = {}
        for other, runs in _answer_runs(job).items():
            for r in runs:
                owners.setdefault(r, []).append(other)
        for cid in sorted(cids):
            if _RUN["final"].get(cid) not in (CV_CLEAN_TAG, CV_VERIFIED_TAG):
                continue   # flagged meanwhile (a ring, a shared phone)
            other, runs = _shared_answer_match(cid, job, owners)
            if len(runs) < SHARED_RUNS_LINE:
                continue
            who = _PASSED[cid]
            words = (_ANSWER_RUN_WORDS.get(cid) or {}).get(runs[0], "")
            example = f', for example "{words}"' if words else ""
            hit = (f"shared_answer_phrases (the role answers share {len(runs)} six-word phrases with "
                   f"candidate {other}{example})")
            print(f"  [{cid}] {who['name']} — {SPAM_SUSPICIOUS_TAG.upper()} ({hit})")
            # what the scan already recorded about them stays on the record
            _OBSERVED[cid] = list((_RULE_HITS.get(cid) or {}).get("kinds") or [])
            _write_row(csv_writer, cid, who["name"], who["email"], who["created_at"],
                       country=who["country"], city=who["city"], tag=SPAM_SUSPICIOUS_TAG,
                       failure_reasons=hit)
            moved += 1
            if not DRY_RUN and _add_tag(cid, SPAM_SUSPICIOUS_TAG) and WRITE_NOTES:
                try:
                    add_note(cid, flag_note(SPAM_SUSPICIOUS_TAG, [hit]))
                except Exception as e:
                    print(f"    note skipped ({e})")
            # The other one passed on an earlier run: the same match counts for them.
            if other not in _RUN["final"] and (_RULE_HITS.get(other) or {}).get("tag") in (
                    CV_CLEAN_TAG, CV_VERIFIED_TAG):
                _retag_partner(other, f"shared_answer_phrases (the role answers share {len(runs)} "
                                      f"six-word phrases with candidate {cid}{example})")
        # The fact itself is true for everyone it fits, whatever tag they already carry:
        # recorded for them (and stated as a fact tag), their verdict left as it is.
        also = 0
        for cid in sorted(set(_answer_runs(job)) & set(_RUN["final"])):
            seen = _RULE_HITS.get(cid) or {}
            if "shared_answer_phrases" in (seen.get("kinds") or []):
                continue
            if len(_shared_answer_match(cid, job, owners)[1]) < SHARED_RUNS_LINE:
                continue
            seen["kinds"] = sorted(set(seen.get("kinds") or []) | {"shared_answer_phrases"})
            also += 1
            if not DRY_RUN:
                try:
                    _set_fact_tags(cid)
                except Exception as e:
                    print(f"    fact tag not written for {cid} ({e})")
        if also:
            print(f"  shared answers: the fact is also recorded for {also} people who already carry a tag")
    return moved


def _norm_name(name: str) -> str:
    return " ".join(normalize_name_tokens(name or ""))


# A one-role scan only tags people on that role; the match is still named in the note.
PARTNER_JOB_ONLY = False
_JOB_CANDIDATES: set = set()


def _retag_partner(other_id: str, reason: str, tag: str = ""):
    """A match was found against a candidate scanned earlier: flag that one too.
    cv-clean and cv-verified are the scan's own tags, so they are replaced; only the
    tags a person adds (safelist, blocklist) protect someone."""
    tag = tag or SPAM_SUSPICIOUS_TAG
    print(f"    ↳ also flagging [{other_id}] as {tag} ({reason})")
    if DRY_RUN:
        return
    try:
        cand = api_get(f"/v1/candidates/{other_id}")
        _raw_tags = cand["data"]["attributes"].get("tags")
        existing = _tag_codes(_raw_tags)
        if existing & HUMAN_TAGS:
            return   # a person decided
        _dom = str(cand["data"]["attributes"].get("email") or "").lower().rsplit("@", 1)[-1]
        if AUTO_APPLY_TAG in existing and APPLY_SERVICE_RE.search(_dom):
            return   # a real person whose email belongs to an apply service
        # Any other auto-apply came from tool-made signs only; a match with another
        # applicant is a fake-person sign, so it takes the spam tag back.
        if SPAM_LIKELY_TAG in existing or tag in existing:
            return   # already flagged at least this strongly
        if PARTNER_JOB_ONLY and str(other_id) not in _JOB_CANDIDATES:
            print(f"    ↳ [{other_id}] is not on this job: left alone")
            return
        api_patch(f"/v1/candidates/{other_id}", {"data": {
            "type": "candidates", "id": other_id,
            "attributes": {"tags": _tags_with(_raw_tags, tag)}}})
        _record(other_id, tag, reason)
        if WRITE_NOTES:
            add_note(other_id, flag_note(tag, [reason]))
    except Exception as e:
        print(f"    partner not flagged ({e})")


def _file_names(attrs: dict) -> list[str]:
    """Names of the files the applicant uploaded (lowercase)."""
    names = []
    url = attrs.get("original-resume") or ""
    base = re.sub(r"\?.*$", "", url).rsplit("/", 1)[-1].lower()
    if base.endswith((".pdf", ".docx", ".doc")):
        names.append(base)
    cid = attrs.get("_id")
    if cid and url and not names:
        try:
            for u in (api_get(f"/v1/candidates/{cid}/uploads").get("data") or []):
                n = ((u.get("attributes") or {}).get("file-name") or "").lower()
                if n:
                    names.append(n)
        except Exception:
            pass
    return names


def _months(when: str = "") -> float:
    """A date as months since year 0 (today when empty or unreadable)."""
    try:
        d = datetime.fromisoformat(str(when).replace("Z", "+00:00")) if when else datetime.now(timezone.utc)
    except Exception:
        d = datetime.now(timezone.utc)
    return d.year * 12 + (d.month - 1) + (d.day - 1) / 31


def _month_label(months: float) -> str:
    y, m = divmod(int(months), 12)
    return f"{y}-{m + 1:02d}"


def _linkedin_made(profile: str) -> float:
    """Estimated month the LinkedIn profile was created (months since year 0), from the
    code on the end of its link. 0 when the link has no code (a custom link) or there are
    not enough confirmed points to estimate from."""
    rc = RECENT_LINKEDIN_RE.search(profile or "")
    if not rc:
        return 0
    v = int(rc.group(1)[-3:], 16)
    pts = {}
    for code, ym in LINKEDIN_CODE_DATES:
        try:
            y, m = str(ym).split("-")[:2]
            pts.setdefault(int(str(code)[-3:], 16), []).append(int(y) * 12 + int(m) - 1 + 0.5)
        except Exception:
            continue
    pts = sorted((k, sum(d) / len(d)) for k, d in pts.items())
    if len(pts) < 2:
        return 0
    # Between two confirmed points: a straight line. Outside them: the slope of the nearest
    # pair that is at least 16 codes apart (closer pairs are too noisy to extend).
    lo = max([i for i, (k, _) in enumerate(pts) if k <= v], default=None)
    if lo is not None and lo + 1 < len(pts):
        (k0, d0), (k1, d1) = pts[lo], pts[lo + 1]
    elif lo is None:
        (k0, d0) = pts[0]
        (k1, d1) = next(((k, d) for k, d in pts[1:] if k - k0 >= 16), pts[-1])
    else:
        (k1, d1) = pts[-1]
        (k0, d0) = next(((k, d) for k, d in reversed(pts[:-1]) if k1 - k >= 16), pts[0])
    if k1 == k0:
        return d0
    return d0 + (v - k0) * (d1 - d0) / (k1 - k0)


def fake_identity_checks(attrs: dict, extra_text: str = "", job_title: str = "",
                         applied_at: str = "") -> list[str]:
    """Made-up identities: placeholder links, fiction phone numbers, numbered names,
    a CV file named after our job and company, a data-center town."""
    hits = []
    first = (attrs.get("first-name") or "").strip()
    last = (attrs.get("last-name") or "").strip()
    first_num, last_num = bool(re.search(r"[a-z]\d+$", first, re.I)), bool(re.search(r"[a-z]\d+$", last, re.I))
    if first_num and last_num:
        hits.append(f"numbered_name ({first} {last})")
    elif first_num or last_num:
        hits.append(f"numbered_name_one ({first} {last})")
    email = (attrs.get("email") or "").strip().lower()
    domain = email.split("@")[-1] if "@" in email else ""
    if domain in THROWAWAY_DOMAINS:
        hits.append(f"throwaway_domain ({domain})")
    links = " ".join(str(attrs.get(k) or "") for k in ("linkedin-url", "linkedin-profile", "facebook-id", "url")) + " " + (extra_text or "")
    m = PLACEHOLDER_LINK_RE.search(links) or BARE_LINK_RE.search(links)
    if m:
        hits.append(f"placeholder_link ({m.group(0).strip()})")
    profile = str(attrs.get("linkedin-url") or "")
    if "linkedin.com/" not in profile.lower():
        profile = next(iter(re.findall(r"(?:https?://)?(?:www\.)?linkedin\.com/in/\S+",
                                       f"{attrs.get('linkedin-uid') or ''} {extra_text or ''}", re.I)), "")
    if not profile:
        # A LinkedIn id with no link is what a LinkedIn sign-in on the form leaves: they have one.
        if not str(attrs.get("linkedin-uid") or "").strip():
            hits.append("no_linkedin (no LinkedIn link given)")
    else:
        made = _linkedin_made(profile)
        if made and made >= _months(applied_at) - RECENT_LINKEDIN_MONTHS:
            hits.append(f"recent_linkedin (profile made around {_month_label(made)}, "
                        f"less than {RECENT_LINKEDIN_MONTHS} months before applying)")
        elif made:   # a fact for the tag only: it never counts for or against anyone
            hits.append(f"old_linkedin (profile made around {_month_label(made)})")
    digits = re.sub(r"\D", "", attrs.get("phone") or "")[-10:]
    if len(digits) == 10 and digits[3:6] == "555" and digits[6:8] == "01":
        hits.append(f"fiction_phone ({attrs.get('phone')})")
    for fname in _file_names(attrs):
        own = [t for t in normalize_name_tokens(f"{first} {last}") if len(t) > 2]
        if re.search(r"atomic[-_ ]?hr", fname) and not any(t in fname for t in own):
            hits.append(f"cv_named_after_job ({fname})")
            break
    place = f"{attrs.get('city') or ''} {_LAST_PLACE.get(attrs.get('_id'), '')}".lower()
    town = next((t for t in DATACENTER_TOWNS if re.search(rf"\b{t}\b", place)), "")
    if town:
        hits.append(f"datacenter_town ({town.title()})")
    return hits


def identity_checks(cand_id: str, attrs: dict) -> list[str]:
    email = (attrs.get("email") or "").strip().lower()
    domain = email.split("@")[-1] if "@" in email else ""
    local = email.split("@")[0] if "@" in email else ""
    name = f"{attrs.get('first-name') or ''} {attrs.get('last-name') or ''}".strip()
    hits = []
    if domain and domain not in COMMON_EMAIL_DOMAINS and re.search(r"\.[a-z]{3}$", local):
        # Learn new relay domains: name.xyz@ on the same unusual domain 3+ times.
        counts = _IDENTITY_INDEX.setdefault("_relay_domains", {})
        counts[domain] = counts.get(domain, 0) + 1
        if domain in KNOWN_RELAY_DOMAINS or counts[domain] >= 3:
            hits.append(f"relay_alias_email ({email})")
    elif domain in KNOWN_RELAY_DOMAINS:
        hits.append(f"relay_alias_email ({email})")
    if domain and APPLY_SERVICE_RE.search(domain):
        hits.append(f"apply_service_domain ({domain})")
    if domain and DISPOSABLE_RE.search(domain):
        hits.append(f"disposable_mail_domain ({domain})")
    if any(JUNK_NAME_RE.search(t) for t in name.split()):
        hits.append(f"junk_name ({name})")
    if domain in COMMON_EMAIL_DOMAINS and WORK_ALIAS_RE.search(local):
        hits.append(f"work_alias_email ({email})")
    if domain in COMMON_EMAIL_DOMAINS and DIGIT_EMAIL_RE.search(local):
        hits.append(f"digit_email ({email})")
    if OUTLOOK_MAIL_RE.match(domain):
        hits.append(f"outlook_mail ({domain})")
    glued = GLUED_ALIAS_RE.match(local) if domain in COMMON_EMAIL_DOMAINS else None
    if glued and not any(h.startswith("work_alias_email") for h in hits):
        stem = re.sub(r"[^a-z]", "", glued.group(1))
        own = [t for t in normalize_name_tokens(name) if len(t) >= 3]
        full = re.sub(r"[^a-z]", "", local)
        if any(stem.endswith(t) for t in own) and not any(full.endswith(t) for t in own):
            hits.append(f"glued_alias_email ({email})")
    hits.extend(email_shape_facts(email, name))
    digits = re.sub(r"\D", "", attrs.get("phone") or "")[-9:]
    if len(digits) >= 7 and len(set(digits)) >= 4:
        seen = _IDENTITY_INDEX.setdefault(digits, [])
        me = _norm_name(name)
        others = [c for c, n in seen if c != cand_id and _norm_name(n) == me]
        if others:
            hits.append(f"duplicate_identity (same name and phone as candidate {', '.join(others[:3])})")
        strangers = [(c, n) for c, n in seen if c != cand_id and _norm_name(n) != me]
        other_names = {_norm_name(n) for _, n in strangers}
        if len(other_names) + 1 >= RING_MIN:
            members = ", ".join(f"{n.title()} [{c}]" for c, n in strangers[:6])
            hits.append(f"phone_ring (one phone number, {len(other_names) + 1} applicants under different names: {members})")
            for c, n in strangers[:8]:
                _retag_partner(c, f"phone_ring (same phone number as candidate {cand_id}, {name}, "
                                  f"and {len(other_names) - 1} more)", SPAM_LIKELY_TAG)
        elif strangers:
            hits.append(f"shared_phone (same phone number as candidate {strangers[0][0]}, {strangers[0][1].title()})")
            for c, n in strangers[:3]:
                _retag_partner(c, f"shared_phone (same phone number as candidate {cand_id}, {name})")
        if cand_id not in [c for c, _ in seen]:
            seen.append([cand_id, name.lower()])
    # The same LinkedIn link or the same email on the record of an applicant with ANOTHER name,
    # whichever job (a second profile of the same person is not "shared"). Watched only:
    # stated as a fact ("Shared details"), it tags nobody.
    shared = _IDENTITY_INDEX.setdefault("_shared", {})
    slug = _linkedin_slug(str(attrs.get("linkedin-url") or ""))
    for kind, key, what in (("shared_linkedin", f"li:{slug}" if slug else "", "LinkedIn link"),
                            ("shared_email", "" if not email or email.endswith(BLOCKED_EMAIL_DOMAIN) else f"em:{email}", "email")):
        if not key:
            continue
        rows = shared.setdefault(key, [])
        others = [str(c) for c, n in rows if str(c) != str(cand_id) and _norm_name(n) != _norm_name(name)]
        if others:
            hits.append(f"{kind} (same {what} as candidate {', '.join(others[:3])})")
        if str(cand_id) not in [str(c) for c, _ in rows]:
            rows.append([str(cand_id), name.lower()])
    return hits


AI_LEAK_RE = re.compile(
    r"(applicant context"
    r"|(not|n't) (specified|mentioned|listed|stated|provided|established|identified|documented|named|confirmed)"
    r" in (the|my) (current )?(resume|cv|context|profile|records|materials|background|experience)"
    # "...listed in my records": people do not speak of their own work as a record that lists things
    r"|(listed|specified|named|documented|identified) in my (records|background|experience)\b"
    r"|my (background|experience|records) (does not|doesn't) (specify|identify|mention|name|list|include|provide)"
    # "My resume does not mention it, but I also ran ..." is a person; "does not specify/identify" is the tool
    r"|my (resume|cv) (does not|doesn't) (specify|identify)"
    # A bare "versions not specified" is NOT here: a person can type that. Only the forms
    # that speak of "my background / records / resume" as the source are the tool's.
    # a placeholder the tool left for the person to fill in, and its advice to them
    r"|\[(version|actual|confirm|specific|exact|model|api|tool|name of)[^\]]*\]"
    r"|before you submit, (check|review|confirm|change)"
    r"|based on (the|my) (provided|given|attached) (resume|cv|context|information)"
    r"|\[(your|candidate|company|insert)[^\]]*\]|i cannot (determine|provide|answer)"
    r"|the (resume|cv) (does not|doesn't) (mention|specify|provide|include|identify|name|list)"
    # A tool answering FROM the CV instead of the person answering from memory:
    r"|my (current )?(resume|cv) (materials )?(establishes|does not (identify|establish|name))"
    r"|(resume|cv) materials"
    r"|(cannot|can't|could not|couldn't) confirm (that|this|the) [a-z ]{0,30}from my (records|resume|cv)"
    r"|(established|specified|stated) in the information provided"
    # The tool's own framing, left in by mistake ("Suggested answer, if accurate: ..."):
    r"|suggested (answer|response|reply)\s*[,:(])", re.I)


def _plain(text: str) -> str:
    """Text without accents or curly quotes, so "résumé" reads as "resume"."""
    t = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in t if not unicodedata.combining(c)).replace("\u2019", "'").replace("\u2018", "'")


def _answer_text(a: dict) -> str:
    t = (a.get("attributes") or {}).get("answer")
    if isinstance(t, list):
        t = " ".join(map(str, t))
    return str(t or "")


# Phrases that describe the CLIENT's own product in a job description. A real
# applicant can't have shipped these, so a role-question answer that claims them
# was written from the JD by a bot. Add terms here when a new JD has a signature feature.
JD_ECHO_TERMS: dict = {}   # job id -> phrases only the client's own product has; kept per org, not in this repo


_LAST_PAY: dict = {}    # candidate id -> their compensation answer
_LAST_ANSWERS: dict = {}  # candidate id -> all answer text joined (for placeholder links)
_LAST_PLACE: dict = {}    # candidate id -> their "Where are you based" answer
_LAST_PLACES: dict = {}   # candidate id -> every "Where are you based" answer they gave us (all applications)
_LAST_STACK: dict = {}    # candidate id -> their answer about the main language / framework
STACK_QUESTION_RE = re.compile(
    r"main language|language and framework|primary (programming )?language|programming language|tech(nology)? stack", re.I)
_JOB_INFO: dict = {}    # job id -> {"countries": set of ISO codes, "shingles": set, "title": str}


def _words(text: str) -> list:
    return re.sub(r"[^a-z0-9 ]+", " ", unicodedata.normalize("NFKD", text or "").lower()).split()


def _shingles(words: list, n: int) -> set:
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


_ECHO_STOP = set(
    "a an the and or of to in on at for with from by as is are be it its this that their them they you your "
    "youll ll we our us what which who when where how up over into through after before each also will can "
    "not has have more than while so s re ve d t".split())
# Words every CV and every job post share. A line of the post made of these ("5+ years
# building web applications in Python") says nothing when it comes back in a CV, so only the
# words that are particular to THIS post count ("cut-off mobile uploads", "inspection photos").
_ECHO_COMMON = set("""
experience experienced year work working build building built develop developing developed
development developer engineer engineering software team product feature design designing system
service application app web mobile backend frontend front back end full stack data database code
coding test testing quality production release deploy deployment ship shipping deliver delivery
project manage management manager lead leading senior junior strong excellent good great ability able
skill knowledge understanding proficient familiar familiarity plus bonus nice must required requirement
responsibility role position job company client customer user business technical technology tool
platform solution process performance scalable scale scaling high large support maintain maintenance
improve improvement implement implementation create creating use using used include including new
across within other well etc day time per help make need want like one two three four five
english communication communicate collaborate collaboration cross functional stakeholder remote zone
hour salary benefit apply ai ml api cloud aws azure gcp docker kubernetes sql nosql postgres postgresql
mysql mongodb redis git ci cd rest graphql microservice agile scrum linux html css java javascript
typescript python golang ruby rails php laravel kotlin swift rust scala elixir spring django flask
fastapi react next angular vue node databricks spark net dotnet js
""".split())
ECHO_MIN_WORDS = 5      # a job-post line needs this many particular words to be checked
ECHO_SHARE     = 0.6    # share of them that must come back, close together, in the CV
ECHO_WINDOW    = 40     # ... within this many words of CV text
ECHO_MIN_LINES = 3      # this many echoed lines = the medium sign; fewer are only watched
_ECHO_SEEN: dict = {}   # job-post line -> how many CVs in this run echoed it (printed at the end)


def _stem(w: str) -> str:
    """Crude word root, so "uploads"/"upload" and "fixed"/"fixes" count as the same word."""
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    for suf in ("ing", "ed"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            w = w[:-len(suf)]
            if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "ls":
                w = w[:-1]          # "dropped" -> "drop", "running" -> "run"
            break
    if len(w) > 4 and w.endswith(("xes", "ses", "shes", "ches")):
        w = w[:-2]                  # "fixes" -> "fix"
    elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


_ECHO_COMMON_ROOTS = {_stem(w) for w in _ECHO_COMMON}


def _post_lines(html: str) -> list:
    """The job post cut into its bullets and sentences: [(set of word roots, the line)]."""
    out = []
    html = (html or "").replace("&nbsp;", " ").replace("&amp;", "&")
    for raw in re.split(r"</li>|</p>|<br\s*/?>|</h\d>|[.;!?](?=\s|<|$)", html, flags=re.I):
        line = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)).strip()
        roots = {_stem(w) for w in _words(line) if w not in _ECHO_STOP and not w.isdigit()} - _ECHO_COMMON_ROOTS
        if len(roots) >= ECHO_MIN_WORDS:
            out.append((roots, line))
    return out


def _post_echoes(cv_words: list, lines: list, floor: int = 4, share: int = 6,
                 window: int = ECHO_WINDOW) -> list:
    """Lines of the job post that come back, reworded, inside the CV: most of a line's
    meaningful words close together. A real CV describes the person's own past work, so it
    does not retell the tasks of a job they have not started. `share` is in tenths."""
    roots = [_stem(w) for w in cv_words]
    echoed = []
    for want, line in lines:
        need = max(floor, -(-len(want) * share // 10))   # the share, rounded up
        pos = [i for i, r in enumerate(roots) if r in want]
        if len(pos) < need:
            continue
        lo, have = 0, {}
        for hi, p_ in enumerate(pos):
            have[roots[p_]] = have.get(roots[p_], 0) + 1
            while p_ - pos[lo] > window:
                r = roots[pos[lo]]
                have[r] -= 1
                if not have[r]:
                    del have[r]
                lo += 1
            if len(have) >= need:
                echoed.append(line)
                break
    return echoed


# Names of tools and languages. A role question asks which of them the applicant uses, and
# the post names the same ones, so in an ANSWER they prove nothing: only the other words of a
# post line count there ("pantry photos into stock reports").
_ECHO_TOOL_NAMES = set("""
claude cursor copilot chatgpt openai gpt gemini anthropic llm llms langchain langgraph llamaindex
windsurf codex github gitlab jira figma slack notion terraform jenkins kafka rabbitmq celery
pinecone pgvector elasticsearch snowflake bigquery lambda s3 ec2 eks ecs sqs sns dynamodb
nestjs express nextjs tailwind redux prisma jest pytest cypress playwright vite webpack
tensorflow pytorch pandas numpy huggingface bedrock vertex sagemaker stripe twilio firebase supabase
""".split())


# Words about HOW engineers work, which any answer about any product uses ("a safe fallback
# when confidence is low", "owned it from the first conversation to launch"). In an ANSWER they
# prove nothing either: a dry run on one role found 3 false matches in 15 that shared only
# such wording with the post. What is left of a post line is what the product DOES.
_ECHO_ANSWER_GENERIC = set("""
own owned owner ownership first conversation launch launched release released fix fixed problem
root cause review pull request mentor mentoring comment reason watch watched break idea rough taken
debug debugged walk decide decided part become separate order live mistake cost run running several
safe fallback wrong output confidence low turn turned show mean around start ask question sharp
mindset habit small suit clear written spoken happen afterward keep move moved single hand level
cover staff seat led major define defined initiative architecture handle handling give giving
monolith codebase module modular bounded migrate migration refactor latency accuracy reliable
reliability model models prompt prompts pipeline workflow agent agents retrieval rag embedding
embeddings summary summarize summarization structured deterministic generate generation generated
real already then after before while every each more most also
""".split())
ANSWER_MIN_WORDS = 4    # a post line needs this many product words left to be compared with an answer
ANSWER_NEED      = 3    # at least this many of them must come back ...
ANSWER_SHARE     = 8    # ... and at least 80% of the line's product words (3 of 4 is not enough)
ANSWER_WINDOW    = 20   # ... within this many words of the answer

# Coined terms of three or more joined words in the post ("pantry-to-shelf"): the product's own
# name for what it does. Everyday ones are left out.
_COMPOUND_COMMON = set("""
end-to-end speech-to-text text-to-speech text-to-image image-to-text text-to-sql text-to-video
peer-to-peer point-to-point day-to-day state-of-the-art up-to-date one-on-one one-to-one
one-to-many many-to-many back-to-back business-to-business business-to-consumer
machine-to-machine face-to-face out-of-the-box human-in-the-loop time-to-market go-to-market
pay-as-you-go word-of-mouth hard-to-find easy-to-use must-have nice-to-have proof-of-concept
top-of-funnel first-in-class best-in-class state-of-art service-to-service
""".split())


def _post_compounds(html: str) -> list:
    """The post's own coined terms: three or more words joined by hyphens."""
    text = _dehyphen(re.sub(r"<[^>]+>", " ", html or "")).lower()
    found = set(re.findall(r"\b[a-z]+(?:-[a-z]+){2,}\b", text))
    return sorted(c for c in found - _COMPOUND_COMMON
                  if not all(w in _ECHO_COMMON or len(w) < 3 for w in c.split("-")))


def _dehyphen(text: str) -> str:
    """Every kind of hyphen as a plain one (tools write U+2011 and U+2013)."""
    return re.sub(r"[\u2010-\u2015\u2212]", "-", text or "")


def _answer_lines(job_id) -> list:
    """The job post's lines as an ANSWER is compared with them: tool names and how-we-work
    wording taken out, and only lines that still say something about the product."""
    info = _job_info(job_id)
    if "answer_lines" not in info:
        skip = {_stem(w) for w in _ECHO_TOOL_NAMES | _ECHO_ANSWER_GENERIC}
        info["answer_lines"] = [(roots - skip, line) for roots, line in info.get("lines") or []
                                if len(roots - skip) >= ANSWER_MIN_WORDS]
    return info["answer_lines"]


def _near(text: str, term: str, width: int = 90) -> str:
    """The part of an answer around a term, so a note quotes the words that matter."""
    plain = re.sub(r"\s+", " ", _dehyphen(text)).strip()
    m = re.search(r"[\s-]+".join(re.escape(w) for w in term.split("-")), plain, re.I)
    if not m or m.end() <= width:
        return plain[:width]
    start = max(0, m.start() - width // 2)
    return "..." + plain[start:start + width]


def _answer_echo(text: str, job_id) -> str:
    """What of our job post an answer retells as the applicant's own work: a post line, or
    one of the post's coined terms. "" when nothing."""
    info = _job_info(job_id)
    flat = re.sub(r"[\s-]+", " ", _dehyphen(text).lower())
    for term in info.get("compounds") or []:
        if term.replace("-", " ") in flat:
            return f'the post uses the term "{term}"|{_near(text, term)}'
    line = next(iter(_post_echoes(_words(_dehyphen(text)), _answer_lines(job_id), floor=ANSWER_NEED,
                                  share=ANSWER_SHARE, window=ANSWER_WINDOW)), "")
    return f'the post says "{line[:70]}"|{re.sub(chr(92) + "s+", " ", text).strip()[:90]}' if line else ""


def _job_info(job_id) -> dict:
    """Where a job is posted and the wording of its description (cached per run)."""
    key = int(job_id or 0)
    if key in _JOB_INFO:
        return _JOB_INFO[key]
    info = {"countries": set(), "shingles": set(), "title": "", "lines": [], "compounds": []}
    if key:
        try:
            d = api_get(f"/v1/jobs/{key}", params={"include": "locations"})
            a = d["data"]["attributes"]
            info["title"] = a.get("title") or ""
            body = re.sub(r"<[^>]+>", " ", (a.get("body") or "") + " " + (a.get("pitch") or ""))
            info["shingles"] = _shingles(_words(body), 6)
            info["lines"] = _post_lines(a.get("body") or "")
            info["compounds"] = _post_compounds(a.get("body") or "")
            for loc in d.get("included", []):
                if loc.get("type") == "locations":
                    c = (loc.get("attributes") or {}).get("country") or ""
                    info["countries"].add({"united states": "US", "canada": "CA"}.get(c.lower(), c))
        except Exception as e:
            print(f"    job {key} not read ({e})")
    _JOB_INFO[key] = info
    return info


def location_checks(cand_id: str, attrs: dict, job_id) -> list[str]:
    """US or Canada address on a role posted only outside the US and Canada.
    With a US-style yearly salary ask it is flagged; on its own it only counts
    together with another signal."""
    info = _job_info(job_id)
    if not info["countries"] or (info["countries"] & US_CA):
        return []
    if (attrs.get("country-code") or "").upper() not in US_CA:
        return []
    where = attrs.get("country") or "US"
    pay = (_LAST_PAY.get(cand_id) or "").lower().replace(",", "")
    figures = [float(m.group(1)) * (1000 if m.group(2) else 1)
               for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(k\b)?", pay)]
    yearly = any(f >= 30000 for f in figures) or bool(re.search(r"per year|a year|annual|/ ?y", pay))
    if yearly:
        return [f"us_profile_on_latam_role ({where} address and a yearly salary ask "
                f"(\"{pay[:40]}\") on a role posted outside the US)"]
    return [f"location_mismatch ({where} address on a role posted outside the US)"]


# ── Resume text checks ────────────────────────────────────────────────────────
JD_COPY_MIN        = 8     # 6-word phrases copied word for word from the job post
NEAR_IDENTICAL_MIN = 0.5   # share of resume text in common with another applicant
BURST_HOURS        = 72
RESUME_SCORES_FILE = Path("teamtailor_resume_scores.csv")


def extract_resume_text(file_type: str, file_bytes: bytes) -> str:
    try:
        if file_type == "pdf":
            try:
                from pypdf import PdfReader
            except ImportError:
                from PyPDF2 import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            return " ".join((pg.extract_text() or "") for pg in list(reader.pages)[:6])
        if file_type == "docx":
            xml = zipfile.ZipFile(io.BytesIO(file_bytes)).read("word/document.xml").decode("utf-8", "ignore")
            return re.sub(r"<[^>]+>", " ", xml.replace("</w:p>", " \n "))
    except Exception:
        pass
    return ""


def resume_text_checks(cand_id: str, name: str, job_id, applied_at: str, text: str) -> list[str]:
    """Resume repeats the job post, or is nearly the same file as another
    applicant's to the same job within 72 hours."""
    words = _words(text)
    if len(words) < 150 or not job_id:
        return []
    hits = []
    info = _job_info(job_id)
    copied = sorted(_shingles(words, 6) & info["shingles"])
    if len(copied) >= JD_COPY_MIN:
        hits.append(f"resume_copies_job_post ({len(copied)} phrases word for word, e.g. \"{copied[0]}\")")
    echoed = _post_echoes(words, info.get("lines") or [])
    for line in echoed:
        _ECHO_SEEN[line] = _ECHO_SEEN.get(line, 0) + 1
    # A CV rewritten around our post claims work the person did not do, whoever or whatever wrote
    # it, so it is a fake-person sign (never auto-apply). It is common (a dry run on one role found
    # it on 3 applicants in 10), so it stays a medium sign: it never makes spam-likely by itself,
    # however many lines come back.
    if len(echoed) >= ECHO_MIN_LINES and len(copied) < JD_COPY_MIN:   # word-for-word copying is the same sign: count it once
        hits.append(f"cv_echoes_job_post (the CV retells {len(echoed)} lines of our job post as past work, "
                    f"e.g. \"{echoed[0][:80]}\")")
    elif echoed:
        _OBSERVED.setdefault(str(cand_id), []).append("cv_echo_few")   # watched only
    hits += stack_checks(cand_id, text)
    # Small fingerprint of the resume: the 48 lowest hashes of its 5-word phrases,
    # leaving out phrases that come from the job post itself.
    jd5 = {" ".join(s6.split()[:5]) for s6 in info["shingles"]}
    sketch = sorted({zlib.crc32(sh.encode()) for sh in _shingles(words, 5) - jd5})[:48]
    try:
        ts = datetime.fromisoformat(applied_at).timestamp() if applied_at else 0
    except Exception:
        ts = 0
    pool = _IDENTITY_INDEX.setdefault("_resumes", {}).setdefault(str(int(job_id)), [])
    me = _norm_name(name)
    best, best_id = 0.0, ""
    if len(sketch) >= 30:
        mine = set(sketch)
        for ocid, ots, oname, osketch in pool:
            if ocid == cand_id or oname == me or (ts and ots and abs(ts - ots) > BURST_HOURS * 3600):
                continue
            theirs = set(osketch)
            union = sorted(mine | theirs)[:48]
            sim = len([h for h in union if h in mine and h in theirs]) / max(len(union), 1)
            if sim > best:
                best, best_id = sim, ocid
        if best >= NEAR_IDENTICAL_MIN:
            hits.append(f"near_identical_resume ({int(best * 100)}% the same text as candidate {best_id}, "
                        f"both applied to this job within {BURST_HOURS}h)")
            _retag_partner(best_id, f"near_identical_resume ({int(best * 100)}% the same resume text as "
                                    f"candidate {cand_id}, {name}, on the same job within {BURST_HOURS}h)")
        if cand_id not in [x[0] for x in pool]:
            pool.append([cand_id, ts, me, sketch])
    try:
        new = not RESUME_SCORES_FILE.exists()
        with open(RESUME_SCORES_FILE, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["candidate_id", "job_id", "words", "jd_phrases_copied", "closest_resume", "closest_similarity"])
            w.writerow([cand_id, job_id, len(words), len(copied), best_id, round(best, 2)])
    except Exception:
        pass
    return hits


# Languages and frameworks a "what is your main language" answer can name, and what in a CV
# counts as having it (a Spring developer has Java, a Rails developer has Ruby...).
_TECH = [
    ("Java",       r"\bjava\b",                      r"\bjava\b|\bj2ee\b|\bspring\b|\bjvm\b|\bhibernate\b|\bkotlin\b|\bandroid\b", True),
    ("JavaScript", r"\bjavascript\b",                r"\bjavascript\b|\btypescript\b|\bnode\b|\breact|\bangular|\bvue\b|\bnext\b|\bjs\b", True),
    ("TypeScript", r"\btypescript\b",                r"\btypescript\b|\bjavascript\b|\bnode\b|\breact|\bangular|\bvue\b|\bnext\b|\bjs\b", True),
    ("Python",     r"\bpython\b",                    r"\bpython\b|\bdjango\b|\bflask\b|\bfast ?api\b|\bpandas\b|\bpytorch\b", True),
    ("Go",         r"\bgolang\b",                    r"\bgolang\b", True),
    ("Ruby",       r"\bruby\b",                      r"\bruby\b|\brails\b", True),
    ("C#",         r"c#|\bc sharp\b|\bdotnet\b|\.net\b", r"c#|\bc sharp\b|\bdotnet\b|\.net\b", True),
    ("C++",        r"c\+\+",                         r"c\+\+", True),
    ("PHP",        r"\bphp\b",                       r"\bphp\b|\blaravel\b|\bsymfony\b", True),
    ("Kotlin",     r"\bkotlin\b",                    r"\bkotlin\b", True),
    ("Swift",      r"\bswift\b",                     r"\bswift(ui)?\b|\bios\b", True),
    ("Rust",       r"\brust\b",                      r"\brust\b", True),
    ("Scala",      r"\bscala\b",                     r"\bscala\b", True),
    ("Elixir",     r"\belixir\b",                    r"\belixir\b|\bphoenix\b", True),
    ("Spring",     r"\bspring\b",                    r"\bspring\b", False),
    ("Django",     r"\bdjango\b",                    r"\bdjango\b", False),
    ("Flask",      r"\bflask\b",                     r"\bflask\b", False),
    ("FastAPI",    r"\bfast ?api\b",                 r"\bfast ?api\b", False),
    ("Rails",      r"\brails\b",                     r"\brails\b", False),
    ("Laravel",    r"\blaravel\b",                   r"\blaravel\b", False),
    ("React",      r"\breact\b",                     r"\breact", False),
    ("Next.js",    r"\bnext\.?js\b",                 r"\bnext\.? ?js\b", False),
    ("Angular",    r"\bangular\b",                   r"\bangular", False),
    ("Vue",        r"\bvue\b",                       r"\bvue", False),
    ("Node.js",    r"\bnode(\.?js)?\b",              r"\bnode", False),
    ("Databricks", r"\bdatabricks\b",                r"\bdatabricks\b", False),
    ("Delta Lake", r"\bdelta lake\b",                r"\bdelta lake\b", False),
    ("Spark",      r"\bspark\b",                     r"\bspark\b", False),
]


def stack_checks(cand_id: str, cv_text: str) -> list[str]:
    """The applicant's own answer about their main language and framework names technology
    the CV never mentions: someone (or something) answered without knowing the CV."""
    # "Go" is only the language with its capital letter, as a list item ("Go, Gin") or with a version.
    answer = re.sub(r"\bGo\b(?=\s*(?:[,/(;:+&]|\d|$|and\b|with\b))", "golang", _plain(_LAST_STACK.get(cand_id) or "")).lower()
    cv = re.sub(r"\bGo\b", "golang", _plain(cv_text or "")).lower()
    if not answer or len(cv.split()) < 150:
        return []
    if not any(re.search(in_cv, cv) for _, _, in_cv, _ in _TECH):
        return []   # a CV with no technology in it at all was not read properly: say nothing
    named = sorted(((m.start(), label, in_cv, is_lang) for label, in_answer, in_cv, is_lang in _TECH
                    for m in [re.search(in_answer, answer)] if m))
    if not named:
        return []
    missing = [label for _, label, in_cv, _ in named if not re.search(in_cv, cv)]
    langs = [label for _, label, _, is_lang in named if is_lang]
    if (langs and langs[0] in missing) or (len(missing) >= 2 and len(missing) * 2 >= len(named)):
        return [f"answer_contradicts_cv (their answer names {', '.join(missing)} as their main stack; "
                f"the CV never mentions {'it' if len(missing) == 1 else 'them'})"]
    return []


_CA_PROVINCES = {"ON", "BC", "QC", "AB", "MB", "SK", "NS", "NB", "NL", "PE", "PEI", "YT", "NT", "NU"}


def _us_state(*texts) -> str:
    """Two-letter US state read from the first text that names one: a state field ("FL",
    "Florida"), an address ("... Orlando, FL 32801") or a place ("Orlando, Florida")."""
    for text in texts:
        t = " ".join(str(text or "").split())
        if not t:
            continue
        if t.upper() in _STATE_NAME:
            return t.upper()
        if re.search(r"\bcanada\b", t, re.I) or _CA_PROVINCES & set(re.findall(r",\s*([A-Z]{2,3})\b", t)):
            return ""
        m = re.search(r"\b([A-Z]{2}),?\s+\d{5}\b", t)          # "FL 32801"
        if m and m.group(1) in _STATE_NAME:
            return m.group(1)
        codes = [c for c in re.findall(r",\s*([A-Z]{2})\b", t) if c in _STATE_NAME]
        if codes:
            return codes[-1]                                    # "Kansas City, MO" is Missouri
        low, found = t.lower(), []
        for name_, code in US_STATES.items():
            for m in re.finditer(rf"\b{name_}\b", low):
                found.append((m.end(), len(name_), code))
        if found:
            return max(found)[2]   # the last one named, the longer name on a tie ("West Virginia")
    return ""


def phone_state_check(attrs: dict, place: str = "") -> list[str]:
    """US phone whose area code belongs to a state that is neither the address's state nor
    one next to it. One applicant in four had it on the first role measured (numbers move
    with people), so it is WATCHED ONLY: recorded for the accuracy report, never used to tag."""
    if (attrs.get("country-code") or "US").upper() != "US":
        return []
    phone = str(attrs.get("phone") or "").strip()
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    elif len(digits) != 10 or phone.startswith("+"):
        return []   # not a US number
    phone_st = AREA_CODE_STATE.get(digits[:3])
    home = _us_state(attrs.get("state"), attrs.get("administrative-area"), attrs.get("region"),
                     attrs.get("province"), attrs.get("address"), attrs.get("street-address"),
                     attrs.get("location"), place)
    if not phone_st or not home or phone_st == home or phone_st in _NEXT_TO.get(home, "").split():
        return []
    return [f"phone_other_state (phone area code {digits[:3]} is {_STATE_NAME[phone_st]}; "
            f"the address is in {_STATE_NAME[home]})"]


# ── CV memory: what this person's CV said last time ──────────────────────────
# Teamtailor keeps only the newest CV of a person. So each CV the scan reads is saved as a
# short record (the jobs with their years, and the home town), and a new file from the same
# person is compared with it. Rewording counts for nothing: people tailor CVs. What counts
# is a different kind of job for the same years, an employer that is gone from those years,
# or another home town.
CV_HISTORY_FILE = Path("teamtailor_cv_history.json")   # candidate id -> their last few CVs, as short records
CV_HISTORY_KEEP = 4
CV_HISTORY_YEARS = 8          # only jobs that ended in the last 8 years are compared
# "report": changes are written to the run report and tag nobody. "tag": a change is a medium sign.
CV_HISTORY_MODE = "report"
try:
    _CV_HISTORY = json.loads(CV_HISTORY_FILE.read_text())
except Exception:
    _CV_HISTORY = {}
_CV_CHANGES: list = []        # this run's changes, for the report

_CV_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_CV_DATE = rf"(?:(?:{_CV_MONTH}|\d{{1,2}})[\s/.,-]*)?(?<!\d)((?:19|20)\d\d)(?!\d)"
_CV_RANGE_RE = re.compile(
    rf"{_CV_DATE}\s*(?:-|–|—|\bto\b|\buntil\b|\bthrough\b)\s*(?:{_CV_DATE}|(present|current|now|today|ongoing))", re.I)
# Kinds of job. A title that names none of these (plain "Engineer") is never compared.
_ROLE_FAMILIES = {
    "qa": r"\b(qa|quality (assurance|engineer)|tester|testing|test (engineer|analyst|lead|automation)|sdet)\b",
    # "software" alone is not enough: many employers are called "... Software".
    "dev": r"\b(software (engineer|developer|architect)|developer|programmer|full[- ]?stack|front[- ]?end|"
           r"back[- ]?end|(web|mobile|ios|android) (engineer|developer))\b",
    "data": r"\b(data (engineer|scientist|analyst|architect)|business analyst|analytics engineer|bi (developer|analyst))\b",
    "ml": r"\b(machine learning|ml engineer|ai engineer|research scientist)\b",
    "ops": r"\b(devops|sre|site reliability|(cloud|infrastructure|platform|systems) (engineer|administrator)|sysadmin)\b",
    "support": r"\b(support (engineer|specialist|agent|analyst)|technical support|customer support|help ?desk|customer success)\b",
    "manager": r"\b(manager|director|head of|vp|vice president|product owner|scrum master|cto|ceo|founder)\b",
    "design": r"\b(designer|ux|ui (designer|engineer))\b",
    "sales": r"\b(sales|marketing|account executive|recruiter|business development)\b",
}
_ROLE_FAMILIES = {k: re.compile(v, re.I) for k, v in _ROLE_FAMILIES.items()}
_BUILDERS = {"dev", "data", "ml", "ops"}   # moving a title among these is ordinary tailoring
_CV_COMMON = set("""engineer engineering senior junior lead staff principal software developer programmer
    consultant analyst architect specialist associate director manager head intern trainee full stack
    frontend backend front back end quality assurance test testing tester data scientist science machine
    learning devops product project program remote hybrid onsite contract contractor freelance
    part time present current inc llc ltd corp corporation company technologies technology solutions
    systems group services labs and the for with from team university college school institute
    bachelor bachelors master masters degree computer information""".split()) | {
    m for m in "january february march april may june july august september october november december "
               "jan feb mar apr jun jul aug sep sept oct nov dec".split()}


_CV_SECTIONS = re.compile(r"^(work |professional |relevant |employment )?(experience|history|education|summary|profile|"
                          r"skills|projects|certifications?|awards|languages|objective|employment|contact|"
                          r"technical skills|about( me)?|publications|references)\W*$", re.I)


def _cv_heading(line: str) -> bool:
    """A short line that can hold a job title or an employer (not a bullet, a sentence or a section name)."""
    return (2 < len(line) <= 80 and len(line.split()) <= 10 and not line.endswith(".")
            and not re.match(r"[•●▪◦*\-–]", line) and not _CV_RANGE_RE.search(line)
            and not _CV_SECTIONS.match(line))


def cv_jobs(text: str) -> list:
    """[start year, end year (9999 = present), "title and employer as written"] for each dated line."""
    lines = [" ".join(l.split()) for l in (text or "").splitlines()]
    lines = [l for l in lines if l]
    jobs = []
    for i, line in enumerate(lines):
        m = _CV_RANGE_RE.search(line)
        if not m:
            continue
        start, end = int(m.group(1)), (int(m.group(2)) if m.group(2) else 9999)
        if end < start:
            continue
        rest = (line[:m.start()] + " " + line[m.end():]).strip(" |,;:-–—·•()")
        near = [rest] if rest else []
        bare = len(re.sub(r"[^A-Za-z]", "", rest)) < 8      # the dates stand on a line of their own
        for j in range(i - 1, max(i - (3 if bare else 2), -1), -1):   # title and employer may sit above
            if not _cv_heading(lines[j]):
                break
            near.insert(0, lines[j])
        if bare and len(near) < 2 and i + 1 < len(lines) and _cv_heading(lines[i + 1]):
            near.append(lines[i + 1])
        jobs.append([start, end, " | ".join(near)[:140]])
    return jobs[:14]


def _cv_place(text: str) -> str:
    """"austin, tx" from the top of the CV, or ""."""
    top = " \n ".join((text or "").splitlines()[:8])[:600]
    for city, st in re.findall(r"([A-Z][A-Za-z.' ]{2,28}),\s*([A-Z]{2})\b", top):
        if st in _STATE_NAME:
            return f"{city.strip().lower()}, {st.lower()}"
    return ""


def _role_families(role: str) -> set:
    return {k for k, rx in _ROLE_FAMILIES.items() if rx.search(role or "")}


def _cv_names(role: str) -> list:
    """The words of a job line that are not job-title words: mostly the employer."""
    return [w for w in _words(role) if len(w) >= 4 and w not in _CV_COMMON and not w.isdigit()][:6]


def _years(start: int, end: int) -> str:
    return f"{start} to {'now' if end == 9999 else end}"


def cv_changes(old: dict, new: dict, new_text: str) -> tuple:
    """(what changed in the work history, what changed in the home town), as plain sentences."""
    history, new_words = [], set(_words(new_text))
    old_year = int(str(old.get("at") or "0")[:4] or 0)
    this_year = int(str(new.get("at") or "0")[:4] or 0) or datetime.now().year
    for start, end, role in old.get("jobs") or []:
        if end != 9999 and end < this_year - CV_HISTORY_YEARS:
            continue
        same = [r for s2, e2, r in new.get("jobs") or []
                if s2 == start and (e2 == end or (end == 9999 and e2 >= old_year))]
        last = min(end, this_year)
        over = sorted(((min(e2, last) - max(s2, start), r) for s2, e2, r in new.get("jobs") or []
                       if s2 <= last and e2 >= start), key=lambda x: -x[0])   # the job covering most of those years first
        names = _cv_names(role)
        if names and not (set(names) & new_words) and over:
            now_says = same[0] if same else over[0][1]
            history.append(f"{_years(start, end)} was \"{role[:70]}\"; those years now say \"{now_says[:70]}\"")
            continue
        was, now = _role_families(role), set().union(*[_role_families(r) for r in same]) if same else set()
        if was and now and not (was & now) and not (was <= _BUILDERS and now <= _BUILDERS):
            history.append(f"{_years(start, end)} was \"{role[:70]}\", now \"{same[0][:70]}\"")
    place = []
    if old.get("place") and new.get("place") and old["place"] != new["place"]:
        show = lambda pl: pl[:-2].title() + pl[-2:].upper()
        place.append(f"home was {show(old['place'])}, now {show(new['place'])}")
    return history[:3], place


def cv_history_check(cand_id: str, job_id, applied_at: str, text: str) -> list[str]:
    """Remember this CV, and compare it with the CV the same person sent before it.
    In "report" mode the changes go to the run report and nothing is returned.
    A dry run compares but remembers nothing, and a re-scan of the same file gives the
    same answer again, so a re-tag never loses the sign."""
    try:
        words = _words(text)
        if len(words) < 150:
            return []
        record = {"at": (applied_at or datetime.now(timezone.utc).isoformat())[:10], "job": job_id,
                  "h": f"{zlib.crc32(' '.join(words).encode()):08x}", "place": _cv_place(text), "jobs": cv_jobs(text)}
        seen = _CV_HISTORY.get(str(cand_id)) or []
        at = next((i for i, r in enumerate(seen) if r.get("h") == record["h"]), None)
        before = (seen[-1] if seen else None) if at is None else (seen[at - 1] if at else None)
        if at is None and not DRY_RUN:
            _CV_HISTORY[str(cand_id)] = (seen + [record])[-CV_HISTORY_KEEP:]
        hits = []
        if before and before.get("jobs") and record["jobs"]:
            history, place = cv_changes(before, record, text)
            since = before.get("at") or "an earlier application"
            if history:
                hits.append(f"cv_history_changed (since {since}: " + "; ".join(history + place) + ")")
            elif place:
                hits.append(f"cv_place_changed (since {since}: {place[0]})")
    except Exception as e:   # the memory is an extra: it never stops a scan
        print(f"    CV memory skipped for {cand_id} ({e})")
        return []
    for h in hits:
        _CV_CHANGES.append(f"[{cand_id}] {h}")
    if CV_HISTORY_MODE != "tag":
        _OBSERVED.setdefault(str(cand_id), []).extend(h.split(" ")[0] for h in hits)
        return []
    # A new home town alone says little (people move), so it never tags.
    _OBSERVED.setdefault(str(cand_id), []).extend(h.split(" ")[0] for h in hits if h.startswith("cv_place_changed"))
    return [h for h in hits if h.startswith("cv_history_changed")]


# Facts that speak FOR a person. Fake applicants are sent our link or apply by tool; they do
# not find the job on LinkedIn (on the first role measured, 12 of 764 came from LinkedIn and none
# of them was a known fake), and none had a photo, which the form copies on a LinkedIn sign-in.
# A good sign switches off the SMALL signs only: a ring, the blocklist, copied answers or our
# job post claimed as past work still count, because a link can be passed around.
GOOD_SIGNS = {"from_linkedin", "has_photo"}


def came_from_linkedin(source: str) -> bool:
    return source in ("linkedin", "linkedin.com", "lnkd.in") or source.endswith(".linkedin.com")


def source_host(app: dict | None, attrs: dict) -> str:
    """Where the application came from, as Teamtailor recorded it ("jobright.ai"), or ""."""
    for a in ((app or {}).get("attributes") or {}, attrs or {}):
        for k in ("referring-site", "referring-url"):
            v = str(a.get(k) or "").strip().lower()
            if v:
                host = re.sub(r"^[a-z]+://", "", v).split("/")[0].split("?")[0]
                return re.sub(r"^(www|app|m)\.", "", host)
    return ""


# True: an application whose every sign is one an apply tool leaves is tagged auto-apply
# wherever it came from. False (settings: "tool_made_any_source": false): only when it
# came from one of MASS_APPLY_SOURCES.
TOOL_MADE_ANY_SOURCE = True


def _mass_apply_site(source: str) -> bool:
    return bool(source) and any(source == s or source.endswith("." + s) for s in MASS_APPLY_SOURCES)


def _tool_reason(source: str) -> str:
    """The reason added to the log when a spam tag becomes auto-apply."""
    if _mass_apply_site(source):
        return f"mass_apply_source (came from {source})"
    return "tool_made_only (every sign is one an apply tool leaves)"


# ── Notes a person can read ───────────────────────────────────────────────────
# A note opens with the verdict and the main reason in plain words, lists one line per
# reason, and ends with what to do. The rule names appear only in the last line, for
# whoever maintains the scan.

def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _quoted(detail: str) -> str:
    m = re.search(r"='([^']*)'", detail)
    return m.group(1) if m else detail


def _street(detail: str) -> tuple:
    street, _, rest = detail.partition(": ")
    return (street.title(), rest) if rest else ("", detail)


def _shared_street(detail: str) -> str:
    street, rest = _street(detail)
    return f"{_cap(rest)} ({street})" if street else _cap(rest)


def _ring_street(detail: str) -> str:
    street, rest = _street(detail)
    return f"{street} is the street address of {rest}" if street else _cap(rest)


# rule name -> (the main reason in a few words, how the detail reads as a sentence)
_PLAIN = {
    "address_ring":        ("one street address used under several names",
                            _ring_street),
    "phone_ring":          ("one phone number used under several names", _cap),
    "blocklist_match":     ("matches an applicant already blocklisted", _cap),
    "blocklist_name":      ("", _cap),
    "earlier_flag":        ("an older profile of this person was already flagged", _cap),
    "placeholder_link":    ("a placeholder link instead of a real profile",
                            lambda d: f"A placeholder link stands where a real profile should be: {d}"),
    "fiction_phone":       ("a made-up phone number",
                            lambda d: f"The phone number is of a kind kept for films and TV, never given to a person: {d}"),
    "numbered_name":       ("a number glued to the name", lambda d: f"The name has a number glued to it: {d}"),
    "numbered_name_one":   ("", lambda d: f"The name has a number glued to it: {d}"),
    "junk_name":           ("the name is not a person's name", lambda d: f"The name does not read as a person's name: {d}"),
    "throwaway_domain":    ("a throwaway email address", lambda d: f"The email is on a throwaway domain: {d}"),
    "disposable_mail_domain": ("", lambda d: f"The email is on a disposable mail service: {d}"),
    "relay_alias_email":   ("", lambda d: f"The email is a forwarding alias, not a personal inbox: {d}"),
    "apply_service_domain": ("", lambda d: f"The email belongs to a service that sends applications for people: {d}"),
    "work_alias_email":    ("", lambda d: f"The email looks like a second inbox made for job applications: {d}"),
    "pasted_answer_many":  ("the same answer pasted into several questions", lambda d: f"The {d}"),
    "pasted_answer":       ("", lambda d: f"The {d}"),
    "shared_address":      ("shares a street address with another applicant", _shared_street),
    "shared_phone":        ("shares a phone number with another applicant", _cap),
    "duplicate_identity":  ("same name and phone as another profile", _cap),
    "near_identical_resume": ("CV almost identical to another applicant's", lambda d: f"The CV is {d}"),
    "recent_linkedin":     ("the LinkedIn profile is new", lambda d: f"LinkedIn {d}"),
    "no_linkedin":         ("", lambda d: "No LinkedIn link on the application"),
    "duplicate_answer":    ("an answer copied from another applicant", lambda d: f"An answer has the {d}"),
    "shared_answer_phrases": ("role answers share long phrases with another applicant", _cap),
    "cv_history_changed":  ("the work history changed since their last application",
                            lambda d: f"The work history changed {d}"),
    "cv_named_after_job":  ("", lambda d: f"The CV file is named after our company, not after the person: {d}"),
    "datacenter_town":     ("", lambda d: f"The address is in {d}, a town known for server farms"),
    "us_profile_on_latam_role": ("", _cap),
    "location_mismatch":   ("", _cap),
    "resume_copies_job_post": ("the CV copies our job post", lambda d: f"The CV copies our job post: {d}"),
    "cv_echoes_job_post":  ("the CV retells our job post as past work", _cap),
    "ai_answer_leak":      ("an answer still has an AI tool's leftover text",
                            lambda d: f"An answer still has leftover text from an AI tool: {d}"),
    "question_in_answer":  ("", _cap),
    "jd_echo_answer":      ("", lambda d: f"An answer {d}"),
    "answer_contradicts_cv": ("", _cap),
    "author_mismatch":     ("the CV file names another author",
                            lambda d: f"The CV file names another author: {_quoted(d)}"),
    "last_modified_by_mismatch": ("", lambda d: f"The CV file was last edited by someone else: {_quoted(d)}"),
    "bot_tool_detected":   ("", lambda d: f"The CV file was produced by an automated tool: {_quoted(d)}"),
    "hidden_text":         ("hidden text in the CV",
                            lambda d: f"The CV has hidden text ({d.replace('count=', '')} characters a reader can't see)"),
    "zero_edit_time":      ("", lambda d: "The CV file shows no editing time: it was generated, not typed"),
    "small_signs_add_up":  ("several small signs at once",
                            lambda d: f"Several small signs at once, none of which means much alone: {d}"),
}
_HEADLINE_ORDER = list(_PLAIN)   # the order above is the order of weight


def _split_hit(hit: str) -> tuple:
    kind, _, rest = hit.partition(" ")
    detail = rest[1:-1] if rest.startswith("(") and rest.endswith(")") else rest
    return kind, detail


def plain_reason(hit: str) -> str:
    """One rule hit ("rule_name (detail)") as a sentence a recruiter can read."""
    kind, detail = _split_hit(hit)
    if kind == "jit_generation":
        m = re.search(r"delta=([\d.]+)h", detail)
        hours = float(m.group(1)) if m else None
        when = ("less than an hour" if hours is not None and hours < 1 else
                f"about {round(hours)} hours" if hours is not None else "shortly")
        text = f"The CV file was created {when} before the application"
    elif kind in _PLAIN:
        text = _PLAIN[kind][1](detail)
    else:
        text = _cap(kind.replace("_", " ")) + (f": {detail}" if detail else "")
    # "within 72h" is how the rules count; a reader thinks in days
    text = re.sub(r"\bwithin (\d+)h\b", lambda m: (f"within {int(m.group(1)) // 24} days" if int(m.group(1)) >= 48
                                                    and int(m.group(1)) % 24 == 0 else f"within {m.group(1)} hours"), text)
    # a recruiter sees the tag's name in Teamtailor, never the scan's own code
    text = re.sub(r"\btagged ([a-z-]+)\b", lambda m: "tagged " + (TAG_NAMES.get(m.group(1)) or m.group(1)), text)
    return text.rstrip(". ") + "."


_NOTE_VERDICT = {
    "spam-likely":     ("🚩 Likely fake", "What to do: check before contacting. If they are real, add the tag Safelist. "
                                         "If you are sure they are fake, add the tag Blocklist."),
    "spam-suspicious": ("🟡 Possibly fake, worth a quick look",
                        "What to do: take a quick look before contacting. If they are real, add the tag Safelist."),
    "auto-apply":      ("ℹ️ Likely a real person who applied with a tool",
                        "What to do: no sign of a fake identity was found. Check fit before reaching out."),
}


def flag_note(tag: str, hits: list, source: str = "", tech: str = "") -> str:
    """The note for a flagged person: verdict and main reason, one line per reason, what to
    do, and the rule names last."""
    hits = [h for h in hits if _split_hit(h)[0] not in ("mass_apply_source", "tool_made_only")]
    hits = sorted(hits, key=lambda h: _HEADLINE_ORDER.index(_split_hit(h)[0])
                  if _split_hit(h)[0] in _PLAIN else len(_PLAIN))   # the heaviest reason first
    kinds = [_split_hit(h)[0] for h in hits]
    head, todo = _NOTE_VERDICT.get(tag, _NOTE_VERDICT["spam-suspicious"])
    if tag == AUTO_APPLY_TAG:
        if _mass_apply_site(source):
            head += f": came through {source}, a site that fills in or sends applications for people"
    else:
        main = next((_PLAIN[k][0] for k in _HEADLINE_ORDER if k in kinds and _PLAIN[k][0]), "")
        head += f": {main}" if main else ""
    lines = [head] + [f"• {plain_reason(h)}" for h in hits] + [todo]
    if kinds:
        lines.append(f"(checks: {', '.join(dict.fromkeys(kinds))})")
    return "\n".join(lines) + tech


def _tool_note(source: str, reasons: list) -> str:
    return flag_note(AUTO_APPLY_TAG, reasons, source)


def mass_apply_tag(tag: str, reasons: list, source: str) -> str:
    """auto-apply instead of a spam tag, for someone whose only signs are the ones an
    apply tool leaves (a tool-written CV or answers), not the ones a fake person leaves."""
    if tag in SPAM_TAGS and (TOOL_MADE_ANY_SOURCE or _mass_apply_site(source)):
        kinds = set(_kinds(reasons))
        if kinds and kinds <= TOOL_MADE_KINDS:
            return AUTO_APPLY_TAG
    return tag


# A role question (its title starts with ⌖) asks what the applicant has done. "." or "n/a" in
# every one of them is a form filled without reading it. One such answer means nothing (a person
# may honestly have nothing to say to one question), so only ALL of them count, and only when the
# form had at least two. Watched only: it is one of the small signs (see SMALL_SIGNS).
# Length alone never makes an answer empty: "SQL", "GA4", "Go" and "C#" are answers.
EMPTY_ANSWER_WORDS = {"none", "nope", "null", "test", "nothing", "skip", "tbd", "tba", "idk", "not applicable",
                      "no answer", "na", "n a", "nil", "ok", "hi", "abc", "asd", "yes", "no", "yep", "nah"}
YES_NO_WORDS = {"yes", "no", "yep", "nah"}      # a real answer when the question itself is a yes/no question
_YES_NO_QUESTION_RE = re.compile(
    r"^\W*(?:have|has|had|do|does|did|are|is|was|were|can|could|will|would|should)\b", re.I)
# a bare number is a real answer only when the question asks for one ("how many years ...")
_NUMBER_QUESTION_RE = re.compile(r"\bhow (?:many|much|long|often|big|large)\b|\bnumber of\b|\byears?\b|\bbudget\b", re.I)
_ONE_LETTER_ANSWER_RE = re.compile(r"\s*(?:[cr]|[a-z](?:#|\+\+))\s*", re.I)   # C, R, C#, C++, F#


def _empty_answer(text: str, question: str = "") -> bool:
    """Blank, punctuation only, a word that says nothing ("n/a", "none"), one stray character,
    or the same letter repeated ("xx"). A short real answer is an answer. "yes", "no" or a bare
    number is an answer only to a question that asks for one."""
    raw = unicodedata.normalize("NFKD", str(text or ""))
    flat = " ".join(re.sub(r"[^a-z0-9]+", " ", raw.lower()).split())
    if not flat:
        return True
    if flat in YES_NO_WORDS and _YES_NO_QUESTION_RE.search(question or ""):
        return False
    if flat in EMPTY_ANSWER_WORDS:
        return True
    if len(flat) > 3:
        return False
    if flat.replace(" ", "").isdigit():
        return not _NUMBER_QUESTION_RE.search(question or "")
    if len(flat) == 1:
        return not _ONE_LETTER_ANSWER_RE.fullmatch(raw)
    return len(set(flat.replace(" ", ""))) == 1


def answer_checks(cand_id: str, job_id: int | None = None) -> list[str]:
    """Bot tells in the application answers, and answers copied word for word
    from another applicant (bulk auto-apply tools reuse the same text)."""
    try:
        resp = api_get(f"/v1/candidates/{cand_id}/answers",
                       params={"page[size]": 30, "include": "question"})
        answers = resp.get("data") or []
        q_titles = {q["id"]: (q.get("attributes") or {}).get("title") or ""
                    for q in resp.get("included", []) if q.get("type") == "questions"}
    except Exception:
        return []
    hits = []
    seen = _IDENTITY_INDEX.setdefault("_answers", {})
    _LAST_PAY.pop(cand_id, None)
    _LAST_ANSWERS[cand_id] = " ".join(_answer_text(a) for a in answers)
    _LAST_PLACE.pop(cand_id, None)
    _LAST_PLACES[cand_id] = []
    _LAST_STACK.pop(cand_id, None)
    pasted: dict = {}
    title_words = {qid: " ".join(_words(t)) for qid, t in q_titles.items() if len(_words(t)) >= 6}
    leaked = asked = echoed = False
    role_answers: dict = {}      # role question id -> the answer (one per question)
    for a in answers:
        text = _answer_text(a)
        _qid = (((a.get("relationships") or {}).get("question") or {}).get("data") or {}).get("id")
        _qt = q_titles.get(_qid, "")
        if _qt.startswith("⌖"):
            role_answers[_qid] = text
        if re.search(r"where are you based|where do you live|location", _qt, re.I) and text:
            _LAST_PLACE[cand_id] = text
            _LAST_PLACES[cand_id].append(text)
        if re.search(r"compensation|salary", _qt, re.I) and text:
            _LAST_PAY[cand_id] = text
        if STACK_QUESTION_RE.search(_qt) and text:
            _LAST_STACK[cand_id] = text
        m = AI_LEAK_RE.search(_plain(text))
        if m and not leaked:
            leaked = True
            hits.append(f"ai_answer_leak (\"{text[:90]}\")")
        # Another question of the form sitting inside this answer: a tool pasted its whole
        # output (question and answer) into one box.
        flat_answer = " ".join(_words(text))
        other = next((q_titles[qid] for qid, tw in title_words.items() if qid != _qid and tw in flat_answer), "")
        if other and not asked:
            asked = True
            hits.append(f"question_in_answer (the answer to \"{_qt[:50]}\" contains another question: "
                        f"\"{other[:60]}\")")
        low = text.lower()
        q_rel = ((a.get("relationships") or {}).get("question") or {}).get("data") or {}
        is_role_question = q_titles.get(q_rel.get("id"), "").startswith("⌖")
        # Only role questions ask about the applicant's OWN work; "what drew you"
        # answers quote the JD on purpose and are fine.
        honest = re.search(r"\b(haven't|have not|never|not yet)\b", low)
        echoed_here = False
        for term in (JD_ECHO_TERMS.get(int(job_id or 0), []) if is_role_question else []):
            if term in low and len(low) > 40 and not honest:
                hits.append(f"jd_echo_answer (claims '{term}' from the job description: \"{text[:70]}\")")
                echoed_here = True
                break
        # The same without a phrase list: a role question asks what the applicant has DONE,
        # so an answer made of a line of our own post claims our work as theirs.
        if is_role_question and not echoed_here and not echoed and not honest and len(low) > 40:
            what, _, quote = _answer_echo(text, job_id).partition("|")
            quote = quote.replace(";", ",")      # "; " separates reasons in the log
            if what:
                echoed = True
                hits.append(f"jd_echo_answer (retells our job post as their own work: \"{quote}\", and {what})")
        words = re.sub(r"[^a-z0-9 ]+", " ", unicodedata.normalize("NFKD", text).lower()).split()
        flat = " ".join(words)
        if len(flat) >= 60:
            pasted[flat] = pasted.get(flat, 0) + 1
        if len(words) >= 12 and ({"i", "my", "i'm", "im"} & set(words)):
            key = " ".join(words)[:400]
            others = [c for c in seen.get(key, []) if c != cand_id]
            # Skip texts shared by many people (multi-select options, canned form text).
            if others and len(others) <= 10:
                hits.append(f"duplicate_answer (same text as candidate {others[0]}: \"{text[:70]}\")")
            if cand_id not in seen.setdefault(key, []):
                seen[key].append(cand_id)
    # The same text pasted into several of their OWN questions: an auto-fill bot dumping
    # one summary into every text box. 2 questions = medium, 3 or more = strong.
    most = max(pasted.items(), key=lambda kv: kv[1], default=("", 0))
    if most[1] >= 3:
        hits.append(f"pasted_answer_many (same text in {most[1]} questions: \"{most[0][:70]}\")")
    elif most[1] == 2:
        hits.append(f"pasted_answer (same text in 2 questions: \"{most[0][:70]}\")")
    if len(role_answers) >= 2 and all(_empty_answer(t, q_titles.get(qid, "")) for qid, t in role_answers.items()):
        shown = ", ".join(f'"{" ".join(t.split())[:12]}"' if t.strip() else "blank" for t in role_answers.values())
        hits.append(f"empty_role_answers (all {len(role_answers)} role questions left empty: {shown})")
    _remember_answer_runs(cand_id, job_id, role_answers, q_titles)
    return hits


def _street_key(m) -> str:
    parts = [m.group(1)] + [w for g in m.groups()[1:] if g for w in g.lower().replace(".", "").split()]
    return " ".join(_STREET_WORDS.get(w, w) for w in parts)


def _epoch(when: str) -> float:
    try:
        return datetime.fromisoformat(str(when).replace("Z", "+00:00")).timestamp() if when else 0
    except Exception:
        return 0


def _address_keys(attrs: dict, text: str = "") -> list[str]:
    """Keys for a street address: Teamtailor's address field first, else the top of the CV.
    A street only counts together with its zip code or city, so "12 Main St" in two
    different towns never matches."""
    field = next((str(attrs.get(k)) for k in ("address", "street-address", "street") if attrs.get(k)), "")
    src = field or (text or "")[:1500]
    m = STREET_RE.search(src)
    if m:
        street = _street_key(m)
    elif field and re.match(r"\s*\d", field):
        # Teamtailor's own address field is a street by definition, whatever its suffix
        # ("1833 Example Bnd"): use it whole, minus the unit number.
        words = re.sub(r"[.,#]", " ", field.split(",")[0].lower())
        words = re.sub(r"\b(apt|apartment|suite|ste|unit|fl|floor)\b.*$", "", words).split()
        if not any(len(w) >= 3 and w.isalpha() for w in words[1:]):
            return []   # "123" or "45 b": a number with no street name would join strangers
        street = " ".join(_STREET_WORDS.get(w, w) for w in words)
    else:
        return []
    zip5 = re.sub(r"\D", "", str(attrs.get("zip") or attrs.get("zip-code") or attrs.get("postal-code") or ""))[:5]
    if len(zip5) != 5:
        # Look just after the street; for a whole-field street, only after its first comma
        # (so a 5-digit house number is never taken for the zip).
        after = src[m.end():m.end() + 80] if m else (field.split(",", 1)[1:] or [""])[0][:80]
        z = re.search(r"\b(\d{5})(?:-\d{4})?\b", after)
        zip5 = z.group(1) if z else ""
    city = re.sub(r"[^a-z]", "", (attrs.get("city") or "").lower())
    keys = ([f"{street}|{zip5}"] if len(zip5) == 5 else []) + ([f"{street}|{city}"] if city else [])
    return keys


def _address_register(cand_id: str, name: str, keys: list, ts: float):
    idx = _IDENTITY_INDEX.setdefault("_addresses", {})
    for k in keys:
        rows = idx.setdefault(k, [])
        if not isinstance(rows, list):
            rows = idx[k] = []
        if str(cand_id) not in [str(r[0]) for r in rows]:
            rows.append([str(cand_id), (name or "").lower(), ts])


def _address_others(cand_id: str, name: str, keys: list, ts: float) -> dict:
    """Other applicants on the same address under a DIFFERENT name, within RING_DAYS."""
    idx = _IDENTITY_INDEX.get("_addresses") or {}
    verdicts = _IDENTITY_INDEX.get("_verdicts") or {}
    me, others = _norm_name(name), {}
    for k in keys:
        for row in idx.get(k) or []:
            c, n = str(row[0]), row[1]
            ots = row[2] if len(row) > 2 else 0
            if c == str(cand_id) or _norm_name(n) == me or verdicts.get(c) == SAFELIST_TAG:
                continue   # themselves, or someone a person confirmed is real
            if ts and ots and abs(ts - ots) > RING_DAYS * 86400:
                continue
            others[c] = n
    return others


def _seed_address(candidate: dict):
    """Called for EVERY applicant the run passes (scanned or not), from the listing itself,
    so the address index covers the whole database without extra requests."""
    a = candidate.get("attributes") or {}
    keys = _address_keys(a)
    if keys:
        name = f"{a.get('first-name') or ''} {a.get('last-name') or ''}".strip()
        _address_register(candidate["id"], name, keys, _epoch(a.get("created-at") or ""))


def address_checks(cand_id: str, name: str, attrs: dict, text: str = "", ts: float = 0) -> list[str]:
    """The same street address as other applicants under different names. Two people is a
    medium sign (a hotel, a mail drop, or just flatmates); RING_MIN or more is a ring."""
    keys = _address_keys(attrs, text)
    if not keys:
        return []
    others = _address_others(cand_id, name, keys, ts)
    _address_register(cand_id, name, keys, ts)
    if not others:
        return []
    street = keys[0].split("|")[0].title()
    other_names = {_norm_name(n) for n in others.values()}
    if len(other_names) + 1 >= RING_MIN:
        members = ", ".join(f"{n.title()} [{c}]" for c, n in list(others.items())[:6])
        _RUN["rings"].add(keys[0])
        # The other members are flagged by _ring_sweep at the end of the run.
        return [f"address_ring ({street}: {len(other_names) + 1} applicants under different names, "
                f"with {members})"]
    (oc, on), = list(others.items())[:1]
    mine, theirs = _norm_name(name).split()[-1:], _norm_name(on).split()[-1:]
    if mine and mine == theirs:
        return []   # same family name at one address: a household, not a sign
    _retag_partner(oc, f"shared_address ({street}: same street address as candidate {cand_id}, {name})")
    return [f"shared_address ({street}: same street address as candidate {oc}, {on.title()})"]


def _ring_sweep():
    """End of every run: any address that now holds RING_MIN or more different names is a
    ring, and every member is flagged spam-likely with the others named in the note. This is
    how members scanned long ago (and tagged cv-clean or cv-verified) get caught."""
    idx = _IDENTITY_INDEX.get("_addresses") or {}
    done = _IDENTITY_INDEX.setdefault("_rings_done", {})
    verdicts = _IDENTITY_INDEX.get("_verdicts") or {}
    seen_groups = set()
    listing = []
    for key, rows in idx.items():
        if not isinstance(rows, list) or len(rows) < RING_MIN:
            continue
        rows = sorted((r for r in rows if verdicts.get(str(r[0])) != SAFELIST_TAG),
                      key=lambda r: (r[2] if len(r) > 2 else 0))
        best = []
        for i, r in enumerate(rows):   # largest group inside one RING_DAYS window
            t0 = r[2] if len(r) > 2 else 0
            grp = [x for x in rows[i:] if not t0 or not (x[2] if len(x) > 2 else 0)
                   or (x[2] - t0) <= RING_DAYS * 86400]
            if len({_norm_name(x[1]) for x in grp}) > len({_norm_name(x[1]) for x in best}):
                best = grp
        names = {_norm_name(x[1]) for x in best}
        ids = sorted(str(x[0]) for x in best)
        if len(names) < RING_MIN or tuple(ids) in seen_groups:
            continue
        seen_groups.add(tuple(ids))
        listing.append(f"{key.split('|')[0].title()} ({key.split('|')[1]}): {len(names)} names: "
                       + ", ".join(f"{y[1].title()} [{y[0]}]" for y in best))
        if done.get(key) == ids:
            continue   # this exact group was already flagged
        if RING_SWEEP != "tag":
            _RUN["rings"].add(key)
            continue
        _RUN["rings"].add(key)
        street = key.split("|")[0].title()
        print(f"  RING at {street}: {len(names)} applicants under different names")
        for x in best:
            if str(x[0]) in verdicts or (_RULE_HITS.get(str(x[0])) or {}).get("tag") == SPAM_LIKELY_TAG:
                continue   # a person decided, or already spam-likely
            rest = ", ".join(f"{y[1].title()} [{y[0]}]" for y in best if y[0] != x[0])[:400]
            _retag_partner(str(x[0]), f"address_ring ({street}: {len(names)} applicants under different "
                                      f"names share this street address, with {rest})", SPAM_LIKELY_TAG)
        if not DRY_RUN:
            for k, rws in idx.items():   # the zip key and the city key describe the same ring
                if isinstance(rws, list) and sorted(str(r[0]) for r in rws) == sorted(str(r[0]) for r in idx[key]):
                    done[k] = ids
            done[key] = ids
    try:
        RINGS_FILE.write_text(f"{len(listing)} rings ({RING_MIN}+ different names on one street address "
                              f"within {RING_DAYS} days). Sweep mode: {RING_SWEEP}.\n" + "\n".join(sorted(listing)) + "\n")
    except Exception as e:
        print(f"rings file not saved ({e})")


# ── Blocklist and safelist: what people decided ──────────────────────────────

def _email_key(email: str) -> str:
    e = (email or "").strip().lower()
    if "@" not in e or e.endswith("@blocklist.invalid"):
        return ""
    local, domain = e.rsplit("@", 1)
    local = local.split("+")[0]
    if domain in ("gmail.com", "googlemail.com"):
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def _phone_key(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")[-9:]
    return d if len(d) >= 7 and len(set(d)) >= 4 else ""


def _linkedin_slug(url: str) -> str:
    m = re.search(r"linkedin\.com/in/([^/?#\s]+)", url or "", re.I)
    return m.group(1).lower() if m else ""


def _cv_sketch(text: str) -> list:
    """Small fingerprint of a CV: the 48 lowest hashes of its 5-word phrases."""
    words = _words(text)
    if len(words) < 150:
        return []
    return sorted({zlib.crc32(sh.encode()) for sh in _shingles(words, 5)})[:48]


def _sketch_same(a: list, b: list) -> float:
    if len(a) < 30 or len(b) < 30:
        return 0.0
    sa, sb = set(a), set(b)
    union = sorted(sa | sb)[:48]
    return len([h for h in union if h in sa and h in sb]) / max(len(union), 1)


_VERDICTS_SEEN: set = set()


def _note_verdict(candidate: dict):
    """Learn the tags only a person adds. blocklist = confirmed fake (remembered, so anyone
    who comes back with the same details is caught); safelist = confirmed real."""
    cid = str(candidate["id"])
    if cid in _VERDICTS_SEEN:
        return
    _VERDICTS_SEEN.add(cid)
    tags = _tag_codes((candidate.get("attributes") or {}).get("tags"))
    verdicts = _IDENTITY_INDEX.setdefault("_verdicts", {})
    if not tags & HUMAN_TAGS:
        if cid in verdicts:   # the person took the tag off again
            verdicts.pop(cid, None)
            (_IDENTITY_INDEX.get("_blocklist") or {}).pop(cid, None)
        return
    verdicts[cid] = BLOCKLIST_TAG if BLOCKLIST_TAG in tags else SAFELIST_TAG
    if BLOCKLIST_TAG in tags:
        _blocklist_remember(cid)


_BLOCKLIST_FIELD_ID: list = []


def _blocklist_field_id() -> str:
    """Id of the "Blocklist original email" custom field ("" when it does not exist)."""
    if not _BLOCKLIST_FIELD_ID:
        fid, page = "", 1
        try:
            while not fid:
                d = api_get("/v1/custom-fields", params={"page[size]": 30, "page[number]": page})
                fid = next((f["id"] for f in d.get("data", [])
                            if (f["attributes"].get("name") or "").strip().lower() == BLOCKLIST_EMAIL_FIELD.lower()), "")
                if not d.get("links", {}).get("next"):
                    break
                page += 1
        except Exception as e:
            print(f"    custom fields not read ({e})")
        _BLOCKLIST_FIELD_ID.append(fid)
    return _BLOCKLIST_FIELD_ID[0]


def _blocklist_field_value(cid: str, field_id: str) -> str:
    """What the "Blocklist original email" field holds for this person ("" if empty)."""
    if not field_id:
        return ""
    d = api_get(f"/v1/candidates/{cid}/custom-field-values", params={"include": "custom-field"})
    for v in d.get("data", []):
        rel = ((v.get("relationships") or {}).get("custom-field") or {}).get("data") or {}
        if str(rel.get("id")) == str(field_id):
            return str((v.get("attributes") or {}).get("value") or "").strip()
    return ""


def _blocklist_silence(cid: str, attrs: dict, original: str) -> bool:
    """Stop Teamtailor emailing a blocklisted person, keeping the record (history). Once per
    person: the real email goes to the custom field, the email becomes blocked-<id>@blocklist.invalid
    (Teamtailor won't take a blank one; .invalid can never receive mail), unsubscribed is
    switched on, and a note says what was done. Returns True when the person is silenced."""
    swapped = (attrs.get("email") or "").strip().lower().endswith(BLOCKED_EMAIL_DOMAIN)
    if attrs.get("unsubscribed") and (swapped or not original):
        return True   # already done (by an earlier run or by hand)
    if DRY_RUN:
        print(f"    would silence [{cid}]: unsubscribe"
              + (", move the email to the field and replace it" if original and not swapped else ""))
        return False
    moved = swapped
    field_id = _blocklist_field_id()
    if original and not swapped and field_id:
        try:
            if not _blocklist_field_value(cid, field_id):
                api_post("/v1/custom-field-values", {"data": {
                    "type": "custom-field-values", "attributes": {"value": original},
                    "relationships": {
                        "custom-field": {"data": {"type": "custom-fields", "id": field_id}},
                        "owner": {"data": {"type": "candidates", "id": str(cid)}}}}})
            moved = True
        except Exception as e:
            print(f"    blocklist email not moved for {cid} ({e}): kept, only unsubscribed")
    elif original and not field_id:
        print(f"    (no '{BLOCKLIST_EMAIL_FIELD}' custom field: email kept, only unsubscribed)")
    new_attrs = {"unsubscribed": True}
    if moved and not swapped:   # only once the real email is safe in the field
        new_attrs["email"] = f"blocked-{cid}{BLOCKED_EMAIL_DOMAIN}"
    api_patch(f"/v1/candidates/{cid}", {"data": {"type": "candidates", "id": str(cid),
                                                  "attributes": new_attrs}})
    try:
        add_note(cid, "⛔ Blocklisted (tagged 'blocklist'): unsubscribed from all emails"
                 + (f"; the email was moved to the '{BLOCKLIST_EMAIL_FIELD}' field and replaced with "
                    f"blocked-{cid}{BLOCKED_EMAIL_DOMAIN}, which can't receive mail" if "email" in new_attrs else "")
                 + ". The record is kept for history; anyone applying later with the same email, "
                   "phone, LinkedIn link, street address or CV is flagged spam-likely.")
    except Exception as e:
        print(f"    blocklist note skipped ({e})")
    return True


def _blocklist_remember(cid: str):
    store = _IDENTITY_INDEX.setdefault("_blocklist", {})
    old = store.get(cid) or {}
    if old.get("v") == 2 and old.get("silenced"):
        return
    full = fetch_candidate(cid)
    if not full:
        return
    a = full["attributes"]
    name = f"{a.get('first-name') or ''} {a.get('last-name') or ''}".strip()
    if old.get("v") == 2:
        entry = dict(old)   # details known; only the silencing is still to do
        original = old.get("email_raw", "")
    else:
        # The ORIGINAL email: once silenced, Teamtailor holds blocked-<id>@blocklist.invalid
        # and the real one sits in the custom field.
        original = (a.get("email") or "").strip()
        if original.lower().endswith(BLOCKED_EMAIL_DOMAIN):
            try:
                original = _blocklist_field_value(cid, _blocklist_field_id())
            except Exception as e:
                print(f"    blocklist field not read for {cid} ({e})")
                original = ""
            original = original or old.get("email_raw", "")
        entry = {"v": 2, "name": name.lower(),
                 "email": _email_key(original) or old.get("email", ""), "email_raw": original,
                 "phone": _phone_key(a.get("phone")) or old.get("phone", ""),
                 "linkedin": _linkedin_slug(a.get("linkedin-url")) or old.get("linkedin", ""),
                 "addr": _address_keys(a), "sketch": [], "silenced": bool(old.get("silenced"))}
        url = a.get("original-resume")
        if url:
            try:
                data = download_url(url)
                if data:
                    text = extract_resume_text(detect_file_type(url, data), data)
                    entry["sketch"] = _cv_sketch(text)
                    entry["addr"] = entry["addr"] or _address_keys(a, text)
            except Exception as e:
                print(f"    blocklist CV not read for {cid} ({e})")
        if not old:
            _RUN["blocklisted"] += 1
        print(f"  [{cid}] {name} — on the blocklist: details remembered")
    store[cid] = entry   # remember first, before anything is changed in Teamtailor
    if not entry.get("silenced"):
        try:
            entry["silenced"] = _blocklist_silence(cid, a, original)
        except Exception as e:
            print(f"    blocklist silencing failed for {cid} ({e})")


def _migrate_index():
    """Bring memory written by older versions of this scanner into today's shapes:
    the separate blocklist file, and address rows keyed without a zip code or city."""
    idx = _IDENTITY_INDEX
    idx.pop("_tt_addresses", None)   # older "street|zip" rows of [id, name]: rebuilt from the listing
    addrs = idx.get("_addresses")
    if isinstance(addrs, dict):
        for k in [k for k in addrs if "|" not in k]:
            addrs.pop(k)            # older CV-only keys ("12 main st"): no town, so they could join strangers
    try:
        legacy = json.loads(LEGACY_BLOCKLIST_FILE.read_text()) if LEGACY_BLOCKLIST_FILE.exists() else {}
    except Exception as e:
        print(f"older blocklist file not read ({e})")
        legacy = {}
    store = idx.setdefault("_blocklist", {})
    verdicts = idx.setdefault("_verdicts", {})
    for cid, p_ in (legacy.get("people") or {}).items():
        cid = str(cid)
        verdicts.setdefault(cid, BLOCKLIST_TAG)
        if cid in store:
            continue
        raw = (p_.get("email") or "").strip()
        store[cid] = {"v": 1, "name": (p_.get("name") or "").lower(),
                      "email": _email_key(raw), "email_raw": raw,
                      "phone": _phone_key(p_.get("phone") or ""), "linkedin": (p_.get("linkedin") or "").lower(),
                      "addr": [], "sketch": [], "silenced": bool(p_.get("noted"))}


def blocklist_checks(cand_id: str, name: str, attrs: dict) -> list[str]:
    store = _IDENTITY_INDEX.get("_blocklist") or {}
    if not store:
        return []
    email, phone = _email_key(attrs.get("email")), _phone_key(attrs.get("phone"))
    slug, addrs, me = _linkedin_slug(attrs.get("linkedin-url")), set(_address_keys(attrs)), _norm_name(name)
    same_name = ""
    for bid, e in store.items():
        if bid == str(cand_id):
            continue
        why = ("email" if email and email == e.get("email") else
               "phone number" if phone and phone == e.get("phone") else
               "LinkedIn link" if slug and slug == e.get("linkedin") else
               "street address" if addrs & set(e.get("addr") or []) else "")
        if why:
            return [f"blocklist_match (same {why} as blocklisted candidate {bid}, {(e.get('name') or '').title()})"]
        if me and me == _norm_name(e.get("name") or ""):
            same_name = bid
    return [f"blocklist_name (same name as blocklisted candidate {same_name})"] if same_name else []


def blocklist_cv_check(cand_id: str, text: str) -> list[str]:
    store = _IDENTITY_INDEX.get("_blocklist") or {}
    if not store:
        return []
    mine = _cv_sketch(text)
    for bid, e in store.items():
        sim = _sketch_same(mine, e.get("sketch") or [])
        if bid != str(cand_id) and sim >= NEAR_IDENTICAL_MIN:
            return [f"blocklist_match ({int(sim * 100)}% the same CV text as blocklisted candidate {bid}, "
                    f"{(e.get('name') or '').title()})"]
    return []


# ── A flag follows the person ────────────────────────────────────────────────
# Someone flagged on one profile can come back on a new one (a sourced profile and, later,
# their own application; or a second application under the same email). Each profile used
# to be judged by itself, so the earlier flag was lost. Now the older profiles of the same
# person are looked up, and what was decided there follows them: a person's blocklist or
# safelist tag first, then the scan's own spam tag.
CARRY_FLAGS = True   # settings file: "carry_flags": false = each profile is judged by itself
_SAME_PERSON: dict = {}


def _older_profiles(cand_id: str, name: str, attrs: dict) -> list:
    """Older Teamtailor profiles of the same person, oldest first: [(id, tags, "email" or
    "name and phone")]. The same email is asked from Teamtailor; the same name and phone
    comes from the scan's own memory."""
    cid = str(cand_id)
    if cid in _SAME_PERSON:
        return _SAME_PERSON[cid]
    found: dict = {}
    mine = _email_key(attrs.get("email"))
    if mine:
        try:
            d = api_get("/v1/candidates", params={"filter[email]": (attrs.get("email") or "").strip(),
                                                  "page[size]": 30})
            for row in d.get("data") or []:
                a = row.get("attributes") or {}
                # Only a profile that really carries this email: if the filter were ever
                # ignored, a stranger's flag must not come back from here.
                if str(row.get("id")) != cid and _email_key(a.get("email")) == mine:
                    found[str(row["id"])] = (_tag_codes(a.get("tags")), "email")
        except Exception as e:
            print(f"    other profiles not looked up for {cid} ({e})")
    phone, me = _phone_key(attrs.get("phone")), _norm_name(name)
    for row in (_IDENTITY_INDEX.get(phone) or []) if phone and me else []:
        oid = str(row[0])
        if oid != cid and oid not in found and _norm_name(row[1]) == me:
            try:
                other = fetch_candidate(oid)
                if other:
                    found[oid] = (_tag_codes(other["attributes"].get("tags")), "name and phone")
            except Exception as e:
                print(f"    profile {oid} not read ({e})")
    older = sorted(((o, t, how) for o, (t, how) in found.items()
                    if o.isdigit() and cid.isdigit() and int(o) < int(cid)), key=lambda x: int(x[0]))
    _SAME_PERSON[cid] = older
    return older


def _flag_reason(other_id: str) -> str:
    """Why an older profile was flagged, from the scan's newest note on it. "" when the note
    does not say; "-" when that flag was itself only carried from another profile."""
    try:
        own = [n for n in candidate_notes(other_id) if is_scan_note(n.get("body"))]
    except Exception:
        return ""
    if not own:
        return ""
    newest = max(own, key=lambda n: (str(n.get("at") or ""), int(n["id"]) if str(n["id"]).isdigit() else 0))
    lines = [l.strip() for l in _note_text(newest["body"]).splitlines() if l.strip()]
    checks = next((l for l in lines if l.startswith("(checks:")), "")
    if checks and set(re.findall(r"[a-z_]+", checks[len("(checks:"):])) <= {"earlier_flag"} | SOFT_KINDS:
        return "-"
    head = lines[0]
    if head.startswith(("🚩 Likely fake", "🟡 Possibly fake")) and ": " in head:
        return head.split(": ", 1)[1][:140]
    bullets = [l[1:].strip().rstrip(".") for l in lines if l.startswith("•")]
    if bullets:
        return bullets[0][:140]
    titles = [re.sub(r"^[^A-Za-z]+", "", l) for l in lines if l.startswith("⚠")]   # the wording before v1.19
    if titles:
        return ", ".join(t for t in titles if t).lower()[:140]
    if head.startswith("🚩 Flagged by") and ": " in head:
        return head.split(": ", 1)[1].split(";")[0][:140]
    return ""


def earlier_flag_checks(cand_id: str, name: str, attrs: dict) -> list[str]:
    """What was decided on an older profile of the same person (same email, or same name and
    phone). Flags only travel from an older profile to a newer one, so two profiles can
    never flag each other in a circle."""
    if not CARRY_FLAGS:
        return []
    older = _older_profiles(cand_id, name, attrs)
    for oid, tags, how in older:
        if BLOCKLIST_TAG in tags:
            return [f"blocklist_match (same {how} as blocklisted candidate {oid}, an older profile of this person)"]
    for oid, tags, how in older:
        if SAFELIST_TAG in tags:
            return [f"safelisted_before (same {how} as their older profile {oid})"]
    for oid, tags, how in older:
        tag = next((t_ for t_ in (SPAM_LIKELY_TAG, SPAM_SUSPICIOUS_TAG) if t_ in tags), "")
        if not tag:
            continue
        why = _flag_reason(oid)
        if why == "-":
            continue
        return [f"earlier_flag (same {how} as their older profile {oid}, which is tagged {tag}"
                + (f": {why}" if why else "") + ")"]
    return []


# ── Small signs that add up ──────────────────────────────────────────────────
# None of these says much alone: real people have a phone from another state, an Outlook
# address, no LinkedIn link. What a reviewer notices is several of them on ONE person. The
# scan counts them: the report at the end of a run shows how many people of each tag carry
# 0, 1, 2, 3... of them, and SMALL_SIGNS_LINE (below) says how many it takes to be flagged.
SMALL_SIGNS = {
    "no LinkedIn link": {"no_linkedin"},
    "phone from another state": {"phone_other_state"},
    "Outlook or Hotmail email": {"outlook_mail"},
    "famous employer now, with a low ask": {"famous_low_ask"},
    "our job post retold as past work": {"cv_echoes_job_post", "resume_copies_job_post", "jd_echo_answer"},
    "CV file made the day they applied": {"jit_generation"},
    "the places disagree": {"places_disagree", "earlier_other_place"},
    "answers contradict the CV": {"answer_contradicts_cv"},
    # The email signs are the three shapes of the "Odd email" fact (see email_shape_facts),
    # the admin's pick 2026-12-02: each was about seven times more common on one role than
    # among 600 people our recruiters had screened. Plain digits on the end ("digit_email")
    # and an email with nothing of the name ("email_without_name") are NOT counted: screened
    # people had them as often. They stay watched kinds for the accuracy report only.
    "email looks like a second inbox for applying": {"work_alias_email", "glued_alias_email", "job_word_email"},
    "email ends in a month and a day": {"month_day_email"},
    "email is on a forwarding inbox": {"forwarding_email"},
    "a line or two of our job post in the CV": {"cv_echo_few"},
    "role questions left empty": {"empty_role_answers"},
    # "monthly_ask" (pay asked per month) is NOT counted: measured on the first role, 119 of
    # 774 applicants asked per month, evenly across every pile (the post itself spoke of a
    # monthly rate). It stays a watched kind for the accuracy report only.
    "email and LinkedIn link end in different numbers": {"handle_digits_differ"},
}
# Employers whose engineers are paid well above most asks we see. Only names that are not
# also the name of a tool people put in a job title ("Oracle DBA", "Salesforce Developer").
FAMOUS_EMPLOYERS = {
    "google", "alphabet", "amazon", "meta", "facebook", "apple", "microsoft", "netflix", "notion",
    "atlassian", "stripe", "uber", "airbnb", "datadog", "adobe", "linkedin", "nvidia", "openai",
    "anthropic", "spotify", "dropbox", "lyft", "doordash", "coinbase", "pinterest", "paypal",
    "intuit", "palantir", "robinhood", "instacart", "cloudflare", "bloomberg", "tiktok", "bytedance",
}
FAMOUS_ASK_MAX = 170000   # a yearly ask at or under this, from someone who says they work there now


# This many small signs at once on someone who would otherwise PASS gives "Possibly fake"
# (0 = count only). Measured on one role: at 3 the pass pile lost 57 of 181 people; of 36 read
# one by one, 31 were fake, tool-written or doubtful, and the 5 that first read as real carried
# the same pattern as confirmed fakes. Among US people known to be real it was 4 in 48 (at 4
# signs: 1 in 48, but more fakes kept passing). People in the other piles are left where they are.
SMALL_SIGNS_LINE = 3


def small_signs(kinds) -> list:
    """The small signs among a person's rule hits, as the words the report and a note use."""
    have = set(kinds or [])
    if have & GOOD_SIGNS:
        return []          # came from LinkedIn, or has a photo: the small signs do not count
    return [label for label, ks in SMALL_SIGNS.items() if ks & have]


def _yearly_ask(pay: str) -> float:
    """The lowest figure of a salary answer as a yearly amount (0 when it names none)."""
    low = (pay or "").lower().replace(",", "")
    figures = [float(m.group(1)) * (1000 if m.group(2) else 1)
               for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(k\b)?", low)]
    figures = [f for f in figures if f >= 15]
    if not figures:
        return 0
    f = min(figures)
    if re.search(r"hour|/ ?hr?\b", low) and f < 1000:
        return f * 2080
    if f < 1000:
        return f * 1000          # "150" for 150 thousand
    if f < 30000 or re.search(r"month|/ ?mo\b", low):
        return f * 12            # a monthly figure
    return f


_MONTH_WORDS_RE = re.compile(r"\b(?:per|a|each|every)\s+month\b|\bmonthly\b|/\s*mo(?:nth)?\b", re.I)
_OTHER_PERIOD_RE = re.compile(r"hour|/\s*hr?\b|year|annual|\byr\b|/\s*y\b|week|\bday\b|daily", re.I)


def _monthly_ask(pay: str) -> bool:
    """A salary answer given per month and in no other way: it says "per month", or every
    figure in it is a monthly-sized amount (2,000 to 25,000). An answer that also names an
    hourly or a yearly figure is left alone."""
    low = (pay or "").lower().replace(",", "")
    figures = [float(m.group(2)) * (1000 if m.group(3) else 1)
               for m in re.finditer(r"(\$\s*)?(\d+(?:\.\d+)?)\s*(k\b)?", low)
               # "from 2027" is a year, not a figure, unless it carries a $ or a k
               if m.group(1) or m.group(3) or not 1990 <= float(m.group(2)) <= 2035]
    figures = [f for f in figures if f >= 15]
    if not figures:
        return False
    if _OTHER_PERIOD_RE.search(low):
        return False   # an hourly or yearly figure is there too: nothing odd
    return bool(_MONTH_WORDS_RE.search(low)) or all(2000 <= f <= 25000 for f in figures)


def _email_without_name(email: str, name: str) -> bool:
    """The email shares no three letters in a row with the first or the last name. Its own
    domain counts as part of it ("hello@janedoe.dev"). A name with no Latin letters is never
    judged."""
    local, _, domain = (email or "").strip().lower().partition("@")
    hay = re.sub(r"[^a-z]", "", _plain(local))
    if domain and domain not in COMMON_EMAIL_DOMAINS:
        hay += " " + re.sub(r"[^a-z]", "", domain.rsplit(".", 1)[0])
    tokens = [t for t in normalize_name_tokens(name) if len(t) >= 3 and t.isalpha()]
    if len(hay.strip()) < 3 or not tokens:
        return False
    return not any(t[i:i + 3] in hay for t in tokens for i in range(len(t) - 2))


def _handle_digits(slug: str) -> str:
    """The number a person put on the end of their own LinkedIn link ("jane-doe0619"), or ""
    when the end of the link is LinkedIn's own code ("jane-doe-5b343a31")."""
    last = slug.rsplit("-", 1)[-1]
    if "-" in slug and re.fullmatch(r"[0-9a-f]{7,}", last) and re.search(r"\d", last):
        return ""
    m = re.search(r"(\d{2,6})$", slug)
    return m.group(1) if m else ""


def small_identity_signs(cand_id: str, attrs: dict) -> list[str]:
    """Small signs read from the record and the answers, counted in SMALL_SIGNS: an email with
    nothing of the name in it, an email and a LinkedIn link that end in different numbers, and
    another application of ours that names another state. A salary asked per month is read too
    but only watched (it counts for nothing). Call it after answer_checks."""
    hits = []
    try:
        pay = _LAST_PAY.get(cand_id, "")
        if _monthly_ask(pay):
            hits.append(f"monthly_ask (the salary answer is per month: \"{' '.join(pay.split())[:60]}\")")
        email = (attrs.get("email") or "").strip().lower()
        name = f"{attrs.get('first-name') or ''} {attrs.get('last-name') or ''}".strip()
        if _email_without_name(email, name):
            hits.append(f"email_without_name ({email})")
        mine = re.search(r"(\d{2,})$", email.split("@")[0])
        theirs = _handle_digits(_linkedin_slug(str(attrs.get("linkedin-url") or "")))
        if mine and theirs and not (mine.group(1).endswith(theirs) or theirs.endswith(mine.group(1))):
            hits.append(f"handle_digits_differ (the email ends in {mine.group(1)}, "
                        f"the LinkedIn link ends in {theirs})")
        said = _LAST_PLACES.get(cand_id) or []
        if len(said) >= 2:
            home = _us_state(attrs.get("state"), attrs.get("administrative-area"), attrs.get("region"),
                             attrs.get("province"), attrs.get("address"), attrs.get("street-address"),
                             attrs.get("location"))
            places = [("one application says", _us_state(t)) for t in said]
            places.append(("the address is in", home))
            places = list(dict.fromkeys((w, st) for w, st in places if st))
            apart = [(a, b) for i, a in enumerate(places) for b in places[i + 1:]
                     if a[1] != b[1] and b[1] not in _NEXT_TO.get(a[1], "").split()]
            if apart:
                (w1, s1), (w2, s2) = apart[0]
                w2 = "another says" if w2 == w1 else w2
                hits.append(f"earlier_other_place ({w1} {_STATE_NAME[s1]}; {w2} {_STATE_NAME[s2]})")
    except Exception as e:   # counting is an extra: it never stops a scan
        print(f"    small signs not read for {cand_id} ({e})")
    return hits


def _state_of_cv(text: str) -> str:
    """The US state named at the top of a CV ("Austin, TX" or "Austin, Texas"), or ""."""
    raw = (text or "").splitlines()
    head = {l.strip() for l in raw[:5]}
    # The first line that names a state, read line by line (joining lines made "MD" at the start
    # of a name read as Maryland). The first 5 lines as before, plus the header lines just below
    # them: a CV that opens with blank lines or a "Summary:" heading has its "City, State | email |
    # phone" line further down. It stops at the first dated job line, and skips a long line down
    # there (the summary's prose), where a state name means nothing.
    for line in [l.strip() for l in raw if l.strip()][:8]:
        if line not in head:
            if _CV_RANGE_RE.search(line):
                break
            if len(line) > 100 and not re.search(r"@|linkedin|\d{3}[\s.)-]*\d{3}[\s.-]*\d{4}", line, re.I):
                continue
        state = _us_state(line[:300])
        if state:
            return state
    return ""


def cv_small_signs(cand_id: str, attrs: dict, text: str) -> list[str]:
    """Two small signs that need the CV text: places that disagree, and a famous employer
    with a low ask. Watched only (see SMALL_SIGNS)."""
    hits = []
    try:
        places = [("the CV says", _state_of_cv(text)),
                  ("the address is in", _us_state(attrs.get("state"), attrs.get("administrative-area"),
                                                 attrs.get("region"), attrs.get("province"),
                                                 attrs.get("address"), attrs.get("street-address"),
                                                 attrs.get("location"))),
                  ("their answer says", _us_state(_LAST_PLACE.get(cand_id, "")))]
        places = [(w, st) for w, st in places if st]
        apart = [(a, b) for i, a in enumerate(places) for b in places[i + 1:]
                 if a[1] != b[1] and b[1] not in _NEXT_TO.get(a[1], "").split()]
        if apart:
            (w1, s1), (w2, s2) = apart[0]
            hits.append(f"places_disagree ({w1} {_STATE_NAME[s1]}; {w2} {_STATE_NAME[s2]})")
        ask = _yearly_ask(_LAST_PAY.get(cand_id, ""))
        if 0 < ask <= FAMOUS_ASK_MAX:
            for start, end, role in cv_jobs(text):
                if end != 9999:
                    continue
                names = "|".join(sorted(FAMOUS_EMPLOYERS))
                # "Google Cloud Engineer at Smallco" names a tool; "Engineer at Amazon Ads" or
                # "Engineer @ Google Cloud" names the employer's own division
                # and so does a line that opens with it and a dash: "Amazon Ads – Software Engineer"
                division = r"\s+(?:cloud|workspace|ads|analytics|web services|connect)"
                m = (re.search(r"(?:\bat\s+|@\s*)(" + names + r")\b", role, re.I)
                     or re.search(r"^(" + names + r")" + division + r"\s*[|·—–-]\s", role, re.I)
                     or re.search(r"(?:^|[|,·—–-]\s*)(" + names + r")\b"
                                  r"(?!" + division + r"|\s+certified)", role, re.I))
                if m:
                    hits.append(f"famous_low_ask (current job at {m.group(1).title()} with an ask of about "
                                f"{int(ask):,} a year)")
                    break
    except Exception as e:   # counting is an extra: it never stops a scan
        print(f"    small signs not read for {cand_id} ({e})")
    return hits


# ── What each rule said, and how often people agreed ─────────────────────────

_RUN = {"tags": {}, "final": {}, "matched": set(), "rings": set(), "blocklisted": 0, "matches": 0}
_OBSERVED: dict = {}
_RULE_HITS: dict = {}
_TAG_BEFORE: dict = {}   # per applicant: the tag the scan gave on its previous run


def _load_rule_hits():
    """Per applicant: the scan's last tag and the rules behind it. Rebuilt from the CSV log
    the first time, so the history from before this file existed still counts."""
    global _RULE_HITS
    try:
        if RULE_HITS_FILE.exists():
            _RULE_HITS = json.loads(RULE_HITS_FILE.read_text())
            return
        if CSV_FILE.exists():
            with open(CSV_FILE, newline="", encoding="utf-8", errors="replace") as f:
                lines = csv.reader(line.replace("\0", "") for line in f)
                header = next(lines, [])
                for cells in lines:
                    # A log started by an older version keeps its old header while newer
                    # rows carry today's columns: read each row by the layout it fits.
                    cols = CSV_FIELDS if len(cells) == len(CSV_FIELDS) else header
                    row = dict(zip(cols, cells))
                    if row.get("tag") and row.get("tag") != "error":
                        _RULE_HITS[str(row.get("candidate_id"))] = {
                            "tag": row["tag"], "kinds": _kinds(row.get("failure_reasons") or ""),
                            "at": (row.get("processed_at") or "")[:10]}
    except Exception as e:
        print(f"rule history not read ({e})")


def _kinds(reasons) -> list:
    if isinstance(reasons, str):
        reasons = [r for r in reasons.split("; ") if r]
    out = []
    for r in reasons or []:
        m = re.match(r"(skipped:has_photo|[a-z_]+)", str(r).strip())
        if m:
            out.append(_OLD_KIND_NAMES.get(m.group(1), m.group(1)))
    return sorted(set(out))


# Reason names an older version of this scanner wrote to the log.
_OLD_KIND_NAMES = {"no_linkedin_link": "no_linkedin", "matches_blocklist": "blocklist_match",
                   "pasted_answer_everywhere": "pasted_answer_many", "pasted_same_answer": "pasted_answer"}


_PARTNER_KINDS = FACT_TAGS["Shared details"] | {"duplicate_answer"}
_PARTNERS: dict = {}      # this run: candidate id -> kinds that another applicant's match names them in


def _note_partners(cid: str, reasons):
    """A reason such as "shared_phone (same phone number as candidate 12, ...)" is as true for
    candidate 12 as for this one: remember it, so both carry the fact."""
    if isinstance(reasons, str):
        reasons = [r for r in reasons.split("; ") if r]
    for r in reasons or []:
        m = re.match(r"([a-z_]+)", str(r).strip())
        if not m or m.group(1) not in _PARTNER_KINDS:
            continue
        ids = set(re.findall(r"\[(\d+)\]", str(r)))
        for chunk in re.findall(r"candidate (\d+(?:, \d+)*)", str(r)):
            ids |= set(chunk.split(", "))
        for other in ids - {cid}:
            _PARTNERS.setdefault(other, set()).add(m.group(1))


def shared_facts_sweep() -> int:
    """End of a run: someone another applicant's match names (the first of two people with
    one phone is scanned before the second exists) gets the same fact recorded, and stated
    as a fact tag. Their verdict is not touched here. Returns how many people it added to."""
    added = 0
    for other, kinds in sorted(_PARTNERS.items()):
        seen = _RULE_HITS.get(other)
        if not seen or kinds <= set(seen.get("kinds") or []):
            continue
        seen["kinds"] = sorted(set(seen.get("kinds") or []) | kinds)
        added += 1
        if not DRY_RUN:
            try:
                _set_fact_tags(other)
            except Exception as e:
                print(f"    fact tag not written for {other} ({e})")
    _PARTNERS.clear()
    return added


def _record(cand_id, tag: str, reasons):
    cid = str(cand_id)
    _note_partners(cid, reasons)
    kinds = sorted(set(_kinds(reasons)) | set(_OBSERVED.pop(cid, [])))
    if tag == "error":
        return
    _TAG_BEFORE.setdefault(cid, (_RULE_HITS.get(cid) or {}).get("tag", ""))
    was = _RUN["final"].get(cid)   # a ring member is recorded twice: count the person once, at the last tag
    if was:
        _RUN["tags"][was] -= 1
    _RUN["final"][cid] = tag
    _RUN["tags"][tag] = _RUN["tags"].get(tag, 0) + 1
    if "blocklist_match" in kinds and cid not in _RUN["matched"]:
        _RUN["matched"].add(cid)
        _RUN["matches"] += 1
    _RUN.setdefault("small", {})[cid] = small_signs(kinds)
    _RULE_HITS[cid] = {"tag": tag, "kinds": kinds, "small": len(_RUN["small"][cid]),
                       "at": datetime.now(timezone.utc).date().isoformat()}


def _fact_tags_report() -> list[str]:
    """How many of the people checked this run carry each fact tag, and how many facts each has."""
    people = {cid: fact_tags((_RULE_HITS.get(cid) or {}).get("kinds")) for cid in _RUN["final"]}
    if not people:
        return []
    out = ["", f"Fact tags among the {len(people)} people checked this run"
               + ("" if FACT_TAGS_ON else " (fact tags are switched off: counted only)") + ":"]
    for name in FACT_TAGS:
        out.append(f"  {sum(1 for f in people.values() if name in f):5d}  {name}")
    spread = [sum(1 for f in people.values() if len(f) == n) for n in range(5)]
    spread.append(sum(1 for f in people.values() if len(f) >= 5))
    out.append("  people with 0, 1, 2, 3, 4, 5+ facts: " + ", ".join(str(n) for n in spread))
    return out


def rule_scorecard() -> list[str]:
    """For every rule: how many of the people it fired on were later confirmed fake
    (blocklist) or cleared (safelist) by a person."""
    verdicts = _IDENTITY_INDEX.get("_verdicts") or {}
    fakes = [c for c, v in verdicts.items() if v == BLOCKLIST_TAG]
    reals = [c for c, v in verdicts.items() if v == SAFELIST_TAG]
    lines = [f"People's verdicts so far: {len(fakes)} on the blocklist, {len(reals)} on the safelist."]
    if not verdicts:
        return lines + ["No verdicts yet: tag confirmed fakes 'blocklist' and confirmed real people "
                        "'safelist', and this report starts scoring every rule."]
    caught = sum(1 for c in fakes if (_RULE_HITS.get(c) or {}).get("tag") in SPAM_TAGS)
    known = sum(1 for c in fakes if c in _RULE_HITS)
    wrong = sum(1 for c in reals if (_RULE_HITS.get(c) or {}).get("tag") in SPAM_TAGS)
    lines.append(f"Of {known} blocklisted people the scan had seen, it had flagged {caught} and missed {known - caught}.")
    lines.append(f"Of {len(reals)} safelisted people, the scan had flagged {wrong} by mistake.")
    per: dict = {}
    for c, v in verdicts.items():
        for k in (_RULE_HITS.get(c) or {}).get("kinds", []):
            per.setdefault(k, [0, 0])[0 if v == BLOCKLIST_TAG else 1] += 1
    for k, (f, r) in sorted(per.items(), key=lambda kv: -(kv[1][0] + kv[1][1])):
        note = ""
        if f + r >= 5 and f / (f + r) < 0.5 and k not in OBSERVE_KINDS and k not in GOOD_SIGNS:
            note = "   <- mostly wrong: weaken or drop this rule"
        elif f + r >= 5 and f / (f + r) >= 0.8 and (k in OBSERVE_KINDS or k in WEAK_KINDS):
            note = "   <- mostly right: worth making stronger"
        watch = " (watched only)" if (k in OBSERVE_KINDS or k in GOOD_SIGNS) else ""
        lines.append(f"  {k}{watch}: {f} confirmed fake, {r} cleared{note}")
    return lines


def _small_signs_report() -> list[str]:
    """How many small signs coincide on one person, per tag given this run."""
    small = {cid: signs for cid, signs in (_RUN.get("small") or {}).items() if cid in _RUN["final"]}
    if not small:
        return []
    good = {g: sum(1 for cid in small if g in ((_RULE_HITS.get(cid) or {}).get("kinds") or [])) for g in sorted(GOOD_SIGNS)}
    piles = [("spam-likely + spam-suspicious", SPAM_TAGS), ("auto-apply", {AUTO_APPLY_TAG}),
             ("cv-clean + cv-verified", {CV_CLEAN_TAG, CV_VERIFIED_TAG})]
    line = (f"{SMALL_SIGNS_LINE} or more on someone who would pass = possibly fake" if SMALL_SIGNS_LINE
            else "counted only: nobody is tagged for it")
    out = ["", f"Small signs that coincide on one person ({line}).",
           "  people with this many signs:      0     1     2     3     4    5+"]
    for label, tags_ in piles:
        row = [0] * 6
        for cid, signs in small.items():
            if _RUN["final"].get(cid) in tags_:
                row[min(len(signs), 5)] += 1
        out.append(f"  {label:<30}" + "".join(f"{n:6d}" for n in row))
    passed = sorted(((len(signs), cid, signs) for cid, signs in small.items()
                     if len(signs) >= 3 and _RUN["final"].get(cid) in {CV_CLEAN_TAG, CV_VERIFIED_TAG}), reverse=True)
    if passed:
        out.append("  Passed with 3 or more:")
        out += [f"    [{cid}] {n}: {'; '.join(signs)}" for n, cid, signs in passed[:60]]
    per = {label: sum(1 for signs in small.values() if label in signs) for label in SMALL_SIGNS}
    out.append(f"  Not counted (a good sign switches the small signs off): came from LinkedIn with a LinkedIn "
               f"that is not new {good['from_linkedin']}; has a photo {good['has_photo']}.")
    out.append("  Each sign alone, among everyone checked this run: "
               + "; ".join(f"{label} {n}" for label, n in per.items()))
    return out


def _finish_run(total_seen: int, errors: int) -> str:
    """Flag whole rings, save what was learned, write the accuracy report and one summary line."""
    try:
        _ring_sweep()
    except Exception as e:
        print(f"ring sweep failed ({e})")
    report = rule_scorecard()
    t = _RUN["tags"]
    line = (f"SUMMARY {datetime.now().strftime('%Y-%m-%d %H:%M')} | "
            f"{'DRY RUN | ' if DRY_RUN else ''}"
            f"checked {sum(t.values())} of {total_seen} | spam-likely {t.get(SPAM_LIKELY_TAG, 0)} | "
            f"spam-suspicious {t.get(SPAM_SUSPICIOUS_TAG, 0)} | clean {t.get(CV_CLEAN_TAG, 0)} | "
            f"verified {t.get(CV_VERIFIED_TAG, 0)} | auto-apply {t.get(AUTO_APPLY_TAG, 0)} | "
            f"rings {len(_RUN['rings'])} | new on blocklist {_RUN['blocklisted']} | "
            f"blocklist matches {_RUN['matches']} | errors {errors}")
    if _ECHO_SEEN:   # which lines of the job post came back in CVs, and in how many
        report.append("")
        report.append("Lines of the job post retold in CVs this run (a line many clean people share is too general):")
        for ln, n in sorted(_ECHO_SEEN.items(), key=lambda kv: -kv[1]):
            report.append(f"  {n:4d}  {ln[:110]}")
    report += _small_signs_report()
    report += _fact_tags_report()
    if _CV_CHANGES:   # people who came back with a different work history
        report.append("")
        report.append("CVs that changed since the person's last application"
                      + (" (watched only: nobody is tagged for it):" if CV_HISTORY_MODE != "tag" else ":"))
        report += [f"  {c[:400]}" for c in _CV_CHANGES]
    try:
        if not DRY_RUN:
            CV_HISTORY_FILE.write_text(json.dumps(_CV_HISTORY))
        RULE_HITS_FILE.write_text(json.dumps(_RULE_HITS))
        RULE_REPORT_FILE.write_text("\n".join(report) + "\n")
        with open(SUMMARY_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as e:
        print(f"run files not saved ({e})")
    _save_identity_index()
    print("\n" + "\n".join(report))
    print(line)
    return line


def identity_tag(hits: list[str]) -> str:
    # An apply-service email on its own means a real person who pays a service
    # to apply for them: mass-applied, not a fake identity.
    kinds = {h.split(" ")[0] for h in hits}
    if kinds & STRONG_KINDS:
        return SPAM_LIKELY_TAG
    if "apply_service_domain" in kinds and kinds <= (
            {"apply_service_domain", "us_profile_on_latam_role"} | WEAK_KINDS):
        return AUTO_APPLY_TAG
    # Soft signs (no LinkedIn link, phone from another state) are common among real people.
    soft = kinds & SOFT_KINDS
    if soft and kinds <= SOFT_KINDS:
        return ""   # never tag by themselves, not even two together
    if soft:
        # A soft sign never pushes anyone to spam-likely: judge the rest, and lift only
        # a lone weak sign to spam-suspicious.
        rest = identity_tag([h for h in hits if h.split(" ")[0] not in SOFT_KINDS])
        return rest or SPAM_SUSPICIOUS_TAG
    if kinds and kinds <= WEAK_KINDS and len(kinds) < 2:
        return ""   # one weak signal alone is not enough to tag anyone
    if len(kinds) >= 2 or "junk_name" in kinds:
        return SPAM_LIKELY_TAG
    return SPAM_SUSPICIOUS_TAG


# ── Teamtailor writes ─────────────────────────────────────────────────────────

_current_user_id: str = ""

def _get_current_user_id() -> str:
    global _current_user_id
    if _current_user_id:
        return _current_user_id
    try:
        data = api_get("/v1/users", params={"page[size]": 1})
        users = data.get("data", [])
        if users:
            _current_user_id = users[0]["id"]
    except Exception:
        pass
    return _current_user_id


# One scan note per person. Every scan that changes a tag writes a note, so a person scanned
# several times collected several, and the older ones contradict the newest. After a new note
# is written, the scan's own older notes on that person are removed. A note counts as the
# scan's own only when it opens with wording the scan writes; everything else is a person's
# note and is never touched.
KEEP_ONE_NOTE = True      # settings file: "keep_one_note": false = never remove an older note
REFRESH_NOTES = False     # True (scan_role.py --refresh-notes): write each person's note again even
                          # when their tag stays, so everyone ends with one note in today's wording
SCAN_NOTE_OPENERS = (
    "✅ Resume passed automated screening",
    "✅ Resume passed screening and the metadata",
    "✅ Resume metadata scan skipped",
    "🚩 Flagged by the applicant identity",
    "🚩 Also flagged by the resume text",
    "🚨 Multiple red flags on this one.",
    "🚨 This resume wasn't made by the person who submitted it.",
    "🚨 Resume generated on-demand at application time.",
    "🚨 Strong signal that something's off here.",
    "🟡 One flag on this one",
    "ℹ️ Applied through",
    "ℹ️ This application looks written by an apply tool",
    # the wording since v1.19
    "🚩 Likely fake", "🟡 Possibly fake, worth a quick look", "ℹ️ Likely a real person who applied with a tool",
    "✅ Passed the automatic checks", "✅ The CV file was not checked: the applicant uploaded a profile photo",
    "⚪ The CV file could not be read",
)
# "⛔ Blocklisted ..." is not in the list on purpose: it records what was done to the
# person's email, so it stays.


def _note_text(body) -> str:
    return re.sub(r"<[^>]+>", "", str(body or "")).strip()


def is_scan_note(body) -> bool:
    return _note_text(body).startswith(SCAN_NOTE_OPENERS)


def older_scan_notes(notes: list) -> list:
    """Of one person's notes ({"id", "at", "body"}), the ids to remove: every note the scan
    wrote except its newest. Notes a person wrote are never in the answer."""
    def _n(note):
        return int(note["id"]) if str(note["id"]).isdigit() else 0
    own = sorted((n for n in notes if is_scan_note(n.get("body"))),
                 key=lambda n: (str(n.get("at") or ""), _n(n)))
    return [n["id"] for n in own[:-1]]


def candidate_notes(candidate_id) -> list:
    out, page = [], 1
    while page <= 20:
        data = api_get("/v1/notes", params={"filter[candidate]": candidate_id,
                                            "page[size]": 30, "page[number]": page})
        rows = data.get("data") or []
        for r in rows:
            a = r.get("attributes") or {}
            owner = a.get("candidate-id") or ((((r.get("relationships") or {}).get("candidate") or {})
                                               .get("data") or {}).get("id"))
            # Only a note that says it belongs to this person: if the filter were ever
            # ignored, nobody else's note may come back from here.
            if str(owner or "") == str(candidate_id):
                out.append({"id": r["id"], "at": a.get("created-at"), "body": a.get("note")})
        if len(rows) < 30:
            break
        page += 1
    return out


def drop_older_scan_notes(candidate_id, write: bool = True) -> int:
    """Remove the scan's older notes on one person; its newest stays. Returns how many
    went (or would go, with write=False)."""
    gone = older_scan_notes(candidate_notes(candidate_id))
    if write:
        for note_id in gone:
            api_delete(f"/v1/notes/{note_id}")
    return len(gone)


def clean_notes(candidate_ids, write: bool = False) -> tuple:
    """One-off clean-up for people scanned before the scan kept one note: returns
    (people with an older note, notes removed or that would be removed)."""
    people = notes = 0
    for cid in candidate_ids:
        try:
            n = drop_older_scan_notes(cid, write=write)
        except Exception as e:
            print(f"  [{cid}] notes not cleaned ({e})")
            continue
        if n:
            people += 1
            notes += n
            print(f"  [{cid}] {n} older scan note(s) {'removed' if write else 'would be removed'}")
    return people, notes


def add_note(candidate_id: str, body: str):
    user_id = _get_current_user_id()
    relationships = {
        "candidate": {"data": {"type": "candidates", "id": int(candidate_id)}}
    }
    if user_id:
        relationships["user"] = {"data": {"type": "users", "id": int(user_id)}}
    api_post("/v1/notes", {
        "data": {
            "type": "notes",
            "attributes": {"note": body},
            "relationships": relationships,
        }
    })
    # The new note is in place first, so a failure here never leaves the person with none.
    if KEEP_ONE_NOTE and is_scan_note(body):
        try:
            drop_older_scan_notes(candidate_id)
        except Exception as e:
            print(f"    older notes kept ({e})")


def _add_tag(candidate_id: str, tag: str):
    """Put the scan's verdict on a candidate under its Teamtailor name, optionally replacing
    all previous scan tags (FORCE_REPROCESS mode). A pass writes no tag: it only takes off
    what an earlier scan left. Returns whether the verdict is new (a note is then written)."""
    cand = api_get(f"/v1/candidates/{candidate_id}")
    raw = _tags_as_list(cand["data"]["attributes"].get("tags"))
    existing = _tag_codes(raw)
    if existing & HUMAN_TAGS:
        return False   # a person decided: leave their tags alone
    # What the scan said last time: the tag on the candidate, or for a pass (no tag) the
    # scan's own memory of its last run.
    before = existing & ALL_DONE_TAGS
    if not before and _TAG_BEFORE.get(str(candidate_id)) in (CV_CLEAN_TAG, CV_VERIFIED_TAG):
        before = {_TAG_BEFORE[str(candidate_id)]}
    # FORCE_REPROCESS strips all previous scan tags so re-runs don't pile up conflicting
    # tags (e.g. old spam-likely + new spam-suspicious on the same candidate).
    facts = _facts_of(candidate_id)
    if not FORCE_REPROCESS and tag in existing:
        if _with_facts(raw, facts) != sorted(set(raw)):   # same verdict: only the facts moved
            api_patch(f"/v1/candidates/{candidate_id}", {"data": {
                "type": "candidates", "id": candidate_id, "attributes": {"tags": _with_facts(raw, facts)}}})
        return REFRESH_NOTES
    new_tags = _with_facts(_tags_with(raw, tag, keep_scan_tags=not FORCE_REPROCESS and tag not in existing), facts)
    if new_tags != sorted(set(raw)):
        api_patch(
            f"/v1/candidates/{candidate_id}",
            {
                "data": {
                    "type": "candidates",
                    "id": candidate_id,
                    "attributes": {"tags": new_tags},
                }
            },
        )
    return REFRESH_NOTES or tag not in before


def _facts_of(candidate_id):
    """The fact tags for a person from what this scan recorded about them (None = fact tags
    are off, or the scan recorded nothing: leave whatever is there)."""
    seen = _RULE_HITS.get(str(candidate_id))
    if not FACT_TAGS_ON or not seen:
        return None
    return fact_tags(seen.get("kinds"))


def _set_fact_tags(candidate_id):
    """Bring a person's fact tags up to date without touching anything else."""
    facts = _facts_of(candidate_id)
    if facts is None:
        return
    cand = api_get(f"/v1/candidates/{candidate_id}")
    raw = _tags_as_list(cand["data"]["attributes"].get("tags"))
    if _tag_codes(raw) & HUMAN_TAGS or _with_facts(raw, facts) == sorted(set(raw)):
        return
    api_patch(f"/v1/candidates/{candidate_id}", {"data": {
        "type": "candidates", "id": candidate_id, "attributes": {"tags": _with_facts(raw, facts)}}})


def _tags_as_list(raw) -> list:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        return raw.split()
    return []



def human_checked(candidate: dict) -> bool:
    """A person tagged them safelist or blocklist: the scan never changes them."""
    return bool(HUMAN_TAGS & _tag_codes(candidate["attributes"].get("tags")))


def already_processed(candidate: dict) -> bool:
    return bool(_tag_codes(candidate["attributes"].get("tags")) & ALL_DONE_TAGS)

# ── File type detection ───────────────────────────────────────────────────────

def detect_file_type(url: str, file_bytes: bytes | None) -> str:
    if file_bytes:
        if file_bytes[:4] == b"%PDF":
            return "pdf"
        if file_bytes[:2] == b"PK":
            try:
                zf = zipfile.ZipFile(io.BytesIO(file_bytes))
                if any(n.startswith("word/") for n in zf.namelist()):
                    return "docx"
            except zipfile.BadZipFile:
                pass
            return "other"
    ext = url.lower().split("?")[0].rsplit(".", 1)[-1]
    if ext == "pdf":
        return "pdf"
    if ext in ("docx", "doc"):
        return "docx"
    return "other"

# ── Note builder ──────────────────────────────────────────────────────────────

def _fmt_date(raw: str) -> str:
    """Turn a raw PDF/DOCX date string into a clean readable format."""
    if not raw:
        return None
    dt = _parse_pdf_date(raw) or _parse_iso_date(raw)
    if dt:
        return dt.strftime("%b %d, %Y  %H:%M UTC")
    return raw


def _fmt_submitted(raw: str) -> str:
    """Format the Teamtailor created-at timestamp cleanly."""
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y  %H:%M UTC")
    except ValueError:
        return raw


def _fmt_delta(hours: float) -> str:
    """Convert a float hour delta into a human-readable string."""
    total_minutes = round(hours * 60)
    if total_minutes < 60:
        return f"{total_minutes} minute{'s' if total_minutes != 1 else ''}"
    if hours < 24:
        h = int(hours)
        m = round((hours - h) * 60)
        return f"{h}h {m}m" if m else f"{h} hour{'s' if h != 1 else ''}"
    days = round(hours / 24)
    return f"~{days} day{'s' if days != 1 else ''}"


def _tech_footer(meta: dict, created_at_str: str) -> str:
    """Build the technical details footer, skipping empty fields."""
    file_type = meta.get("file_type", "pdf").upper()
    rows = []

    def row(label, value):
        if value not in (None, "", "—"):
            rows.append(f"  {label}: {value}")

    if file_type == "DOCX":
        row("Author (dc:creator)",   meta.get("author"))
        row("Last modified by",      meta.get("last_modified_by"))
        row("Application",           meta.get("creator"))
        row("Company",               meta.get("company"))
        row("Template",              meta.get("template"))
        row("Language",              meta.get("lang"))
        row("Revision count",        meta.get("revision"))
        tt = meta.get("total_time")
        if tt is not None:
            row("Total editing time", f"{tt} min")
    else:
        row("Author (/Author)",      meta.get("author"))
        row("Tool (/Creator)",       meta.get("creator"))
        row("Producer (/Producer)",  meta.get("producer"))
        row("Language (/Lang)",      meta.get("lang"))
        row("Keywords field",        meta.get("keywords_field"))
        row("Title field",           meta.get("title_field"))

    row("File created",          _fmt_date(meta.get("creation_date_raw", "")))
    row("Last modified",         _fmt_date(meta.get("mod_date_raw", "")))
    row("Application submitted", _fmt_submitted(created_at_str))

    hc = meta.get("hidden_text_count", 0)
    tc = meta.get("tiny_text_count", 0)
    if file_type == "PDF":
        rows.append(f"  Hidden characters: {hc}  ·  Tiny characters: {tc}")
    else:
        rows.append(f"  Hidden characters: {hc}")

    if meta.get("hidden_text_content"):
        raw = meta["hidden_text_content"]
        preview = raw[:300] + (" … [truncated]" if len(raw) > 300 else "")
        rows.append(f"  Hidden text: \"{preview}\"")

    body = "\n".join(rows)
    return f"\n\n_________________________\n📋 Technical details ({file_type})\n{body}"


def _build_note(tag: str, meta: dict, reasons: list[str], candidate_name: str,
                created_at_str: str) -> str | None:
    if tag == CV_NO_RESUME_TAG:
        return None

    tech = _tech_footer(meta, created_at_str)

    # ── Clean notes ───────────────────────────────────────────────────────────
    if tag == CV_CLEAN_TAG:
        return f"✅ Passed the automatic checks: nothing points to a fake applicant.{tech}"

    if tag == CV_VERIFIED_TAG:
        signals = []
        author = (meta.get("author") or "").strip()
        if author and not _is_default_author(author):
            signals.append(f"the file's author matches the applicant's name (\"{author}\")")
        creator_lower = (meta.get("creator") or "").lower()
        matched_tool = next((t for t in PROFESSIONAL_TOOLS if t in creator_lower), None)
        if matched_tool:
            signals.append(f"it was built with a professional tool ({meta.get('creator')})")
        if meta.get("creation_date_dt"):
            days_old = (datetime.now(timezone.utc) - meta["creation_date_dt"]).days
            if days_old > 14:
                signals.append(f"the file is {days_old} days old, so it was not made on the spot")
        signal_str = ", ".join(signals) if signals else "the file details look ordinary"
        return (f"✅ Passed the automatic checks, and the CV file backs it up: {signal_str}.{tech}")

    if tag not in SPAM_TAGS and tag != AUTO_APPLY_TAG:
        return f"⚪ The CV file could not be read, so it was not checked.{tech}"
    return flag_note(tag, reasons, tech=tech)


# ── Main loop ─────────────────────────────────────────────────────────────────

def main():
    if not API_KEY or API_KEY == "YOUR_API_KEY_HERE":
        print("ERROR: Set API_KEY or TEAMTAILOR_API_KEY env var.")
        return

    if LOCK_FILE.exists() and time.time() - LOCK_FILE.stat().st_mtime < 20 * 3600:
        try:
            pid = int(LOCK_FILE.read_text().strip())
            alive = pid > 0
            if alive:
                os.kill(pid, 0)
        except PermissionError:
            alive = True
        except (ValueError, OSError):
            alive = False  # the earlier run is gone, so the lock is stale
        if alive:
            print("Another run is in progress. Exiting.")
            return
    LOCK_FILE.write_text(str(os.getpid()))
    try:
        _main()
    finally:
        try:
            LOCK_FILE.unlink()
        except FileNotFoundError:
            pass


def _main():
    global FORCE_REPROCESS, CHECKPOINT_FILE
    reset_mode = bool(RESET_SINCE) and not RESET_DONE_FILE.exists()
    if reset_mode:
        FORCE_REPROCESS = True
        scope_label = f"ONE-TIME RESET: everyone who applied since {RESET_SINCE}"
        candidate_iter = iter_applications_since(RESET_SINCE)
    elif SCAN_ALL:
        scope_label = "ALL CANDIDATES (full database)"
        candidate_iter = iter_all_candidates()
    elif JOB_ID:
        scope_label = f"Job {JOB_ID}"
        candidate_iter = iter_job_applications(JOB_ID)
    else:
        print(f"Teamtailor Metadata Filter — Department {DEPARTMENT_ID}")
        print("Fetching jobs in department...")
        job_ids = get_department_job_ids(DEPARTMENT_ID)
        if not job_ids:
            print("No jobs found in department.")
            return
        scope_label = f"Department {DEPARTMENT_ID} ({len(job_ids)} jobs)"

        def _multi_job_iter():
            for jid in job_ids:
                print(f"\n-- Job {jid} --")
                yield from iter_job_applications(jid)

        candidate_iter = _multi_job_iter()

    print(f"Teamtailor Metadata Filter — {scope_label}")
    _PASSED.clear(); _ANSWER_RUN_WORDS.clear(); _PARTNERS.clear()
    print(f"DRY_RUN={'ON' if DRY_RUN else 'OFF'}  BATCH_SIZE={BATCH_SIZE}")

    # When FORCE_REPROCESS is on, ignore the checkpoint so every candidate is
    # re-evaluated from scratch (tags will be replaced, not accumulated).
    if reset_mode:
        processed_ids = set(json.loads(RESET_CHECKPOINT_FILE.read_text()).get("processed_ids", [])) \
            if RESET_CHECKPOINT_FILE.exists() else set()
        CHECKPOINT_FILE = RESET_CHECKPOINT_FILE
        print(f"Reset checkpoint: {len(processed_ids)} already re-tagged in this reset")
    elif FORCE_REPROCESS:
        processed_ids = set()
        print("FORCE_REPROCESS=True — checkpoint ignored, all candidates will be re-scanned")
    else:
        processed_ids = load_checkpoint()
        print(f"Checkpoint: {len(processed_ids)} already-processed candidates")

    _load_rule_hits()
    for _bid, _e in list((_IDENTITY_INDEX.get("_blocklist") or {}).items()):
        if _e.get("v") != 2:   # carried over from an older scanner: read the person once
            _blocklist_remember(_bid)
    csv_file, csv_writer = open_csv_writer()
    total_seen = spam_likely = spam_suspicious = errors = 0

    try:
        batch: list[tuple] = []
        queued_ids: set[str] = set()

        for app, candidate in candidate_iter:
            cand_id = candidate["id"]
            total_seen += 1

            if MAX_CANDIDATES and total_seen > MAX_CANDIDATES:
                break
            _JOB_CANDIDATES.add(str(cand_id))
            # Every applicant passes here, already scanned or not: learn the tags people
            # added, and keep the address index complete (costs no extra requests).
            try:
                _note_verdict(candidate)
                _seed_address(candidate)
            except Exception as e:   # one odd record must never stop the whole run
                print(f"  [{cand_id}] — not read for the blocklist/address memory ({e})")
            if cand_id in queued_ids:
                continue
            if cand_id in processed_ids and not human_checked(candidate):
                continue
            if human_checked(candidate):
                if cand_id not in processed_ids:
                    print(f"  [{cand_id}] — SKIPPED (safelist/blocklist: a person decided)")
                processed_ids.add(cand_id)
                continue
            if not FORCE_REPROCESS and already_processed(candidate):
                processed_ids.add(cand_id)
                continue

            if (MAX_NEW_PER_RUN and SCAN_ALL and not JOB_ID and not FORCE_REPROCESS
                    and len(queued_ids) >= MAX_NEW_PER_RUN):
                print(f"\nSTOPPED: {MAX_NEW_PER_RUN} people scanned in one whole-database run, far more than a "
                      "normal night. The scan's memory file (the checkpoint) may be missing. Nobody else was "
                      "touched. Check the state folder, or raise max_new_per_run in the settings file.")
                break
            batch.append((app, candidate))
            queued_ids.add(cand_id)

            if len(batch) >= BATCH_SIZE:
                sl, ss, ec = _process_batch(batch, processed_ids, csv_writer)
                spam_likely += sl; spam_suspicious += ss; errors += ec
                save_checkpoint(processed_ids)
                _save_identity_index()
                batch = []
                csv_file.flush()

        if batch:
            sl, ss, ec = _process_batch(batch, processed_ids, csv_writer)
            spam_likely += sl; spam_suspicious += ss; errors += ec
            save_checkpoint(processed_ids)
            _save_identity_index()
            csv_file.flush()

        # Everyone's answers are known now: role answers shared between two applicants.
        spam_suspicious += shared_answer_sweep(csv_writer)
        shared_facts_sweep()
        csv_file.flush()

    finally:
        csv_file.close()

    if reset_mode and not (MAX_CANDIDATES and total_seen > MAX_CANDIDATES) and not DRY_RUN:
        RESET_DONE_FILE.write_text(json.dumps({
            "since": RESET_SINCE, "finished": datetime.now().isoformat(),
            "candidates": len(processed_ids), "errors": errors}))
        # The normal checkpoint should know everyone the reset covered.
        normal = Path("teamtailor_checkpoint.json")
        old = set(json.loads(normal.read_text()).get("processed_ids", [])) if normal.exists() else set()
        normal.write_text(json.dumps({"processed_ids": list(old | processed_ids)}))
        print("Reset finished. Next runs tag new applicants only.")

    _finish_run(total_seen, errors)
    print(f"\nDone. {total_seen} seen, {len(processed_ids)} processed, "
          f"{spam_likely} spam-likely, {spam_suspicious} spam-suspicious, {errors} errors.")
    print(f"CSV: {CSV_FILE.resolve()}")


def _process_batch(
    batch: list[tuple],
    processed_ids: set[str],
    csv_writer,
) -> tuple[int, int, int]:
    spam_likely = spam_suspicious = errors = 0

    for _idx, (app, candidate) in enumerate(batch):
        cand_id    = candidate["id"]
        attrs      = candidate["attributes"]
        first      = attrs.get("first-name") or ""
        last       = attrs.get("last-name")  or ""
        name       = f"{first} {last}".strip() or f"(id={cand_id})"
        email      = attrs.get("email")      or ""
        created_at = attrs.get("created-at") or ""
        country    = attrs.get("country")    or ""
        city       = attrs.get("city")       or ""
        label      = f"[{cand_id}] {name}"

        try:
            full = fetch_candidate(cand_id)
            if not full:
                raise ValueError("Could not fetch full candidate record")

            job_id = (app or {}).get("_job_id")
            applied_at = ((app or {}).get("attributes") or {}).get("created-at") or created_at
            id_hits = (identity_checks(cand_id, full["attributes"]) + answer_checks(cand_id, job_id)
                       + location_checks(cand_id, full["attributes"], job_id))
            id_hits += fake_identity_checks(dict(full["attributes"], _id=cand_id),
                                            _LAST_ANSWERS.get(cand_id, ""), _job_info(job_id)["title"],
                                            applied_at)
            _ts = _epoch(applied_at)
            id_hits += phone_state_check(full["attributes"], _LAST_PLACE.get(cand_id, ""))
            id_hits += small_identity_signs(cand_id, full["attributes"])
            source = source_host(app, full["attributes"])
            # Came from LinkedIn with a LinkedIn that is not new: a good sign (see GOOD_SIGNS).
            from_li = came_from_linkedin(source) and not any(h.startswith("recent_linkedin") for h in id_hits)
            if from_li:
                id_hits = [h for h in id_hits if not h.startswith("no_linkedin")]
            id_hits += blocklist_checks(cand_id, name, full["attributes"])
            id_hits += address_checks(cand_id, name, full["attributes"], "", _ts)
            # What was decided on an older profile of the same person follows them here.
            carried = earlier_flag_checks(cand_id, name, full["attributes"])
            if any(h.startswith("safelisted_before") for h in carried):
                _older = _split_hit(carried[0])[1]
                print(f"  {label} — CV-CLEAN (a person confirmed them as real before: {_older})")
                _write_row(csv_writer, cand_id, name, email, created_at,
                           country=country, city=city, tag=CV_CLEAN_TAG, failure_reasons=carried[0])
                if not DRY_RUN and _add_tag(cand_id, CV_CLEAN_TAG) and WRITE_NOTES:
                    add_note(cand_id, "✅ Passed the automatic checks without being scanned: a person already "
                                      f"confirmed this applicant as real ({_older}, tagged Safelist).")
                processed_ids.add(cand_id)
                continue
            if carried and not (carried[0].startswith("blocklist_match")
                                and any(h.startswith("blocklist_match") for h in id_hits)):
                id_hits += carried
                if carried[0].startswith("earlier_flag"):
                    # the other profile is named once: its flag, not also "a second profile exists"
                    id_hits = [h for h in id_hits if not h.startswith("duplicate_identity")]
            _note_partners(str(cand_id), id_hits)   # before the watched signs lose their detail
            # Signs we only WATCH: recorded for the accuracy report, never used to tag.
            _OBSERVED[str(cand_id)] = [h.split(" ")[0] for h in id_hits if h.split(" ")[0] in OBSERVE_KINDS]
            if full["attributes"].get("picture"):
                _OBSERVED[str(cand_id)].append("has_photo")
            if from_li:
                _OBSERVED[str(cand_id)].append("from_linkedin")
            id_hits = [h for h in id_hits if h.split(" ")[0] not in OBSERVE_KINDS]
            # Soft signs are remembered for everyone, clean people included, so the accuracy
            # report can tell whether fakes carry them more often than real people.
            _OBSERVED[str(cand_id)] += [h.split(" ")[0] for h in id_hits if h.split(" ")[0] in SOFT_KINDS]
            weak_hits = id_hits if (id_hits and not identity_tag(id_hits)) else []
            # A spam-suspicious identity/answer sign still gets the CV checked: a second,
            # separate sign in the CV makes spam-likely.
            susp_hits = []
            if (id_hits and identity_tag(id_hits) == SPAM_SUSPICIOUS_TAG
                    and full["attributes"].get("original-resume") and not full["attributes"].get("picture")):
                susp_hits = id_hits
            if id_hits and not weak_hits and not susp_hits:
                tag = identity_tag(id_hits)
                via_tool = mass_apply_tag(tag, id_hits, source) != tag
                if via_tool:
                    tag = AUTO_APPLY_TAG
                    id_hits = id_hits + [_tool_reason(source)]
                print(f"  {label} — {tag.upper()} (identity: {'; '.join(id_hits)})")
                _write_row(csv_writer, cand_id, name, email, created_at,
                           country=country, city=city, tag=tag,
                           failure_reasons="; ".join(id_hits))
                if not DRY_RUN:
                    _changed = _add_tag(cand_id, tag)
                    if WRITE_NOTES and _changed and via_tool:
                        add_note(cand_id, _tool_note(source, id_hits))
                    elif WRITE_NOTES and _changed:
                        add_note(cand_id, flag_note(tag, id_hits, source))
                if tag == SPAM_LIKELY_TAG:
                    spam_likely += 1
                elif tag == SPAM_SUSPICIOUS_TAG:
                    spam_suspicious += 1
                processed_ids.add(cand_id)
                continue

            resume_url  = full["attributes"].get("original-resume")
            has_photo   = bool(full["attributes"].get("picture"))

            if not resume_url:
                print(f"  {label} — no_resume")
                _write_row(csv_writer, cand_id, name, email, created_at,
                           country=country, city=city, tag=CV_NO_RESUME_TAG)
                if not DRY_RUN:
                    _add_tag(cand_id, CV_NO_RESUME_TAG)
                processed_ids.add(cand_id)
                continue

            # Candidates who uploaded a profile photo are almost never spam farms
            # (farms submit fake identities — no real photo). Skip metadata analysis.
            if has_photo:
                print(f"  {label} — CV-CLEAN (has profile photo, skipping scan)")
                _write_row(csv_writer, cand_id, name, email, created_at,
                           country=country, city=city, tag=CV_CLEAN_TAG,
                           failure_reasons="skipped:has_photo")
                _PASSED[str(cand_id)] = {"name": name, "email": email, "created_at": created_at,
                                         "country": country, "city": city, "job": job_id}
                if not DRY_RUN:
                    _changed = _add_tag(cand_id, CV_CLEAN_TAG)
                    if WRITE_NOTES and _changed:
                        add_note(cand_id,
                                 "✅ The CV file was not checked: the applicant uploaded a profile "
                                 "photo, which fake applicants rarely do.")
                processed_ids.add(cand_id)
                continue

            file_bytes = download_url(resume_url)
            if not file_bytes:
                print(f"  {label} — download_failed")
                _write_row(csv_writer, cand_id, name, email, created_at,
                           country=country, city=city,
                           tag="error", failure_reasons="download_failed")
                errors += 1
                continue  # not checkpointed, so the next run retries it

            file_type = detect_file_type(resume_url, file_bytes)

            if file_type == "pdf":
                meta = analyze_pdf(file_bytes)
            elif file_type == "docx":
                meta = analyze_docx(file_bytes)
            else:
                tag = mass_apply_tag(SPAM_SUSPICIOUS_TAG, susp_hits, source) if susp_hits else "skipped_format"
                print(f"  {label} — skipped (unsupported format)"
                      + (f"; {tag.upper()} (identity: {'; '.join(susp_hits)})" if susp_hits else ""))
                _write_row(csv_writer, cand_id, name, email, created_at,
                           country=country, city=city, file_type=file_type, tag=tag,
                           failure_reasons="; ".join(susp_hits + ([_tool_reason(source)]
                                                                  if tag == AUTO_APPLY_TAG else [])))
                if tag == AUTO_APPLY_TAG:
                    if not DRY_RUN and _add_tag(cand_id, tag) and WRITE_NOTES:
                        add_note(cand_id, _tool_note(source, susp_hits))
                elif susp_hits:
                    spam_suspicious += 1
                    if not DRY_RUN and _add_tag(cand_id, SPAM_SUSPICIOUS_TAG) and WRITE_NOTES:
                        add_note(cand_id, flag_note(SPAM_SUSPICIOUS_TAG, susp_hits))
                processed_ids.add(cand_id)
                continue

            # The CV's date is compared with THIS application, not with the day the profile was
            # first made: someone who applied months ago can still send a CV made today.
            verdict, reasons = apply_rules(name, applied_at or created_at, meta)
            tag = score_tag(meta, reasons) if verdict in ("flag", "pass") else "unparseable"
            _rtext = extract_resume_text(file_type, file_bytes)
            _OBSERVED.setdefault(str(cand_id), []).extend(
                h.split(" ")[0] for h in cv_small_signs(cand_id, full["attributes"], _rtext))
            text_hits = resume_text_checks(cand_id, name, job_id, applied_at, _rtext)
            text_hits += cv_history_check(cand_id, job_id, applied_at, _rtext)
            if not _address_keys(full["attributes"]):   # no address field: read it off the CV
                _addr = address_checks(cand_id, name, full["attributes"], _rtext, _ts)
                if any(h.startswith("address_ring") for h in _addr):
                    tag = SPAM_LIKELY_TAG
                text_hits += _addr
            _bl = blocklist_cv_check(cand_id, _rtext)
            if _bl:
                text_hits += _bl
                tag = SPAM_LIKELY_TAG
            _ph = PLACEHOLDER_LINK_RE.search(_rtext or "")
            if _ph:
                text_hits.append(f"placeholder_link (in the CV: {_ph.group(0)})")
            if _ph:
                tag = SPAM_LIKELY_TAG
            if susp_hits:
                extra = text_hits + susp_hits
                cv_bad = tag in SPAM_TAGS or bool(text_hits)
                tag = SPAM_LIKELY_TAG if cv_bad else SPAM_SUSPICIOUS_TAG
                reasons = list(reasons) + extra
            elif text_hits or ([h for h in weak_hits if h.split(" ")[0] not in SOFT_KINDS]
                               and tag in SPAM_TAGS):   # a soft sign never lifts a CV flag
                extra = text_hits + weak_hits
                if tag in (CV_CLEAN_TAG, CV_VERIFIED_TAG):
                    tag = SPAM_LIKELY_TAG if len(text_hits) >= 2 else SPAM_SUSPICIOUS_TAG
                elif tag == SPAM_SUSPICIOUS_TAG:
                    tag = SPAM_LIKELY_TAG
                reasons = list(reasons) + extra
            else:
                extra = []
            via_tool = mass_apply_tag(tag, reasons, source) != tag
            if via_tool:
                tag = AUTO_APPLY_TAG
                reasons = list(reasons) + [_tool_reason(source)]
            # Several small signs at once on someone who would otherwise pass (see SMALL_SIGNS_LINE).
            if SMALL_SIGNS_LINE and tag in (CV_CLEAN_TAG, CV_VERIFIED_TAG):
                _small = small_signs(set(_kinds(list(reasons) + weak_hits)) | set(_OBSERVED.get(str(cand_id), [])))
                if len(_small) >= SMALL_SIGNS_LINE:
                    tag = SPAM_SUSPICIOUS_TAG
                    reasons = [f"small_signs_add_up ({', '.join(_small)})"] + [
                        h for h in weak_hits if h.split(" ")[0] not in SOFT_KINDS]
            reason_str = "; ".join(reasons)

            print(f"  {label} [{file_type}] — {tag.upper()}"
                  + (f" ({reason_str})" if reasons else ""))

            _write_row(
                csv_writer, cand_id, name, email, created_at,
                country=country, city=city,
                file_type=file_type,
                author=meta["author"],
                last_modified_by=meta.get("last_modified_by", ""),
                creator=meta["creator"],
                producer=meta.get("producer", ""),
                lang=meta.get("lang", ""),
                creation_date=meta["creation_date_raw"],
                mod_date=meta.get("mod_date_raw", ""),
                keywords_field=meta.get("keywords_field", ""),
                title_field=meta.get("title_field", ""),
                company=meta.get("company", ""),
                total_time=meta.get("total_time", ""),
                revision=meta.get("revision", ""),
                template=meta.get("template", ""),
                hidden_text_count=meta["hidden_text_count"],
                hidden_text_content=meta.get("hidden_text_content", ""),
                tiny_text_count=meta.get("tiny_text_count", 0),
                tag=tag,
                failure_reasons=reason_str,
            )

            if not DRY_RUN:
                _changed = _add_tag(cand_id, tag)
                if WRITE_NOTES and _changed and via_tool:
                    add_note(cand_id, _tool_note(source, reasons))
                elif WRITE_NOTES and _changed:
                    note = _build_note(tag, meta, reasons, name, applied_at or created_at)
                    if note:
                        try:
                            add_note(cand_id, note)
                        except Exception as e:
                            print(f"    note skipped ({e})")

            if tag == SPAM_LIKELY_TAG:
                spam_likely += 1
            elif tag == SPAM_SUSPICIOUS_TAG:
                spam_suspicious += 1
            elif tag in (CV_CLEAN_TAG, CV_VERIFIED_TAG):
                _PASSED[str(cand_id)] = {"name": name, "email": email, "created_at": created_at,
                                         "country": country, "city": city, "job": job_id}

        except Exception as e:
            print(f"  {label} — ERROR: {e}")
            _write_row(csv_writer, cand_id, name, email, created_at,
                       country=country, city=city,
                       tag="error", failure_reasons=str(e))
            errors += 1
            continue   # don't checkpoint errors: retry them on the next run

        processed_ids.add(cand_id)

    return spam_likely, spam_suspicious, errors


def _write_row(
    writer,
    candidate_id: str,
    name: str,
    email: str,
    created_at: str,
    country: str = "",
    city: str = "",
    file_type: str = "",
    author: str = "",
    last_modified_by: str = "",
    creator: str = "",
    producer: str = "",
    lang: str = "",
    creation_date: str = "",
    mod_date: str = "",
    keywords_field: str = "",
    title_field: str = "",
    company: str = "",
    total_time = "",
    revision = "",
    template: str = "",
    hidden_text_count: int = 0,
    hidden_text_content: str = "",
    tiny_text_count: int = 0,
    tag: str = "",
    failure_reasons = "",
):
    _record(candidate_id, tag, failure_reasons)
    writer.writerow({
        "candidate_id":       candidate_id,
        "name":               name,
        "email":              email,
        "created_at":         created_at,
        "country":            country,
        "city":               city,
        "file_type":          file_type,
        "author":             author,
        "last_modified_by":   last_modified_by,
        "creator":            creator,
        "producer":           producer,
        "lang":               lang,
        "creation_date":      creation_date,
        "mod_date":           mod_date,
        "keywords_field":     keywords_field,
        "title_field":        title_field,
        "company":            company,
        "total_time":         total_time,
        "revision":           revision,
        "template":           template,
        "hidden_text_count":  hidden_text_count,
        "hidden_text_content": hidden_text_content,
        "tiny_text_count":    tiny_text_count,
        "tag":                tag,
        "failure_reasons":    (failure_reasons if isinstance(failure_reasons, str)
                               else "; ".join(failure_reasons)),
        "processed_at":       datetime.now(timezone.utc).isoformat(),
    })


def _apply_settings():
    """Private per-machine values from the settings file (see SETTINGS_FILE)."""
    for job, terms in (_SETTINGS.get("jd_echo_terms") or {}).items():
        JD_ECHO_TERMS[int(job)] = [str(t).lower() for t in terms]
    THROWAWAY_DOMAINS.update(d.lower() for d in _SETTINGS.get("throwaway_domains") or [])
    LINKEDIN_CODE_DATES.extend(_SETTINGS.get("linkedin_code_dates") or [])
    MASS_APPLY_SOURCES.update(str(d).lower() for d in _SETTINGS.get("mass_apply_sources") or [])
    if _SETTINGS.get("tool_made_any_source") is False:
        globals()["TOOL_MADE_ANY_SOURCE"] = False
    if _SETTINGS.get("keep_one_note") is False:
        globals()["KEEP_ONE_NOTE"] = False
    if isinstance(_SETTINGS.get("max_new_per_run"), int):
        globals()["MAX_NEW_PER_RUN"] = _SETTINGS["max_new_per_run"]
    if isinstance(_SETTINGS.get("small_signs_line"), int):
        globals()["SMALL_SIGNS_LINE"] = _SETTINGS["small_signs_line"]
    if _SETTINGS.get("fact_tags") is False:
        globals()["FACT_TAGS_ON"] = False
    if isinstance(_SETTINGS.get("shared_answers_line"), int):
        globals()["SHARED_RUNS_LINE"] = _SETTINGS["shared_answers_line"]
    if _SETTINGS.get("carry_flags") is False:
        globals()["CARRY_FLAGS"] = False
    FAMOUS_EMPLOYERS.update(str(n).lower() for n in _SETTINGS.get("famous_employers") or [])
    global RING_SWEEP, CV_HISTORY_MODE
    RING_SWEEP = _SETTINGS.get("ring_sweep") or RING_SWEEP
    CV_HISTORY_MODE = _SETTINGS.get("cv_history") or CV_HISTORY_MODE


_apply_settings()
_migrate_index()

if __name__ == "__main__":
    main()
