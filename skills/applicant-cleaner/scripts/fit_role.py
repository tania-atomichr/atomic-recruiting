#!/usr/bin/env python3
"""Run the applicant cleaner on ONE Teamtailor job.

    python3 fit_role.py JOB_ID                    # dry run: counts + a CSV, writes nothing to Teamtailor
    python3 fit_role.py JOB_ID --n 100            # only the newest 100 applicants
    python3 fit_role.py JOB_ID --facts facts.json # add company facts (from the sourcing app's company_facts) first
    python3 fit_role.py JOB_ID --write            # comment + reason tags on each not-a-fit (only after a yes)
    python3 fit_role.py JOB_ID --write --tags-only --ids ids.txt   # reason tags only, for these candidates
    python3 fit_role.py JOB_ID --recheck          # after a rule changed: who an earlier run took out and no longer should
    python3 fit_role.py JOB_ID --recheck --write  # correct them: tags off, one correction comment each

Reads only Teamtailor's own fields (through the spam scan's teamtailor_flag.py, bundled next door): its CV
summary, the application answers, the person's other applications. It takes out only a sure No; anyone
unclear stays for applicant-tiering. Its writes, on each sure-No applicant: ONE comment on the APPLICATION
(Teamtailor's Job comment), naming the role and why, and the REASON TAGS on the person (cleaner: location /
cleaner: outside MX / cleaner: other). The tags only state
why the cleaner took them out; the comment says for which job. Never moves, rejects or messages anyone, never
comments twice on one application, and never removes a tag.

Memory, in the spam scan's state folder (SPAM_SCAN_STATE or ~/.atomic-recruiting/spam-scan-state):
  fit_roles.json      {job_id: settings} the role's rules, filled from its brief (see SKILL.md)
  fit_companies.json  {company key: {kind, size, headcount, country}} what the sourcing app's company list said
  fit_commented.json  {application id: date} applications it already commented on
  fit_corrected.json  {application id: date} applications a --recheck already corrected
"""
from __future__ import annotations

import argparse
import csv
import json
from typing import Optional
import os
import pathlib
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

HERE = pathlib.Path(__file__).resolve().parent
SCAN = HERE.parent.parent / "applicant-spam-scan" / "scripts"
CONNECT = HERE.parent.parent / "teamtailor-connect" / "scripts"
sys.path.insert(0, str(HERE))
import fit_rules as R   # noqa: E402

EARLY_STAGES = {"inbox", "new", "applied", "sourced", "reviewing", "review", "invitados", "invited", "leads",
                "lead", "talent pool"}
WORKERS = 6   # applicants read at once; Teamtailor's own rate limit (45 calls / 10 s) still holds


def state_dir() -> pathlib.Path:
    if os.environ.get("SPAM_SCAN_STATE"):
        return pathlib.Path(os.environ["SPAM_SCAN_STATE"]).expanduser()
    pointer = pathlib.Path.home() / ".atomic-recruiting" / "spam-scan-state"
    if pointer.exists() and pointer.read_text().strip():
        return pathlib.Path(pointer.read_text().strip()).expanduser()
    return pathlib.Path.home() / ".atomic-recruiting" / "spam-scan"


def load(path: pathlib.Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def default_settings(job: dict) -> dict:
    """What the Teamtailor job alone says. The role's saved settings (from its brief) win over these. Nothing
    here guesses at the client: no years minimum, industry or setting without a brief."""
    title = (job.get("title") or "") + " " + (job.get("internal-name") or "")
    fams = R.family_of(title)
    senior = bool(re.search(r"\b(senior|sr\.?|staff|principal|lead)\b", title, re.I))
    fam = sorted(fams)[0] if len(fams) == 1 else None
    rank = R.title_level(title)
    level = {4: "executive", 3: "vp", 2: "director"}.get(rank, "ic")
    kind = str(job.get("employment-type") or "").lower().replace("-", "").replace("_", "")
    full_time = True if kind in ("fulltime", "") else False      # Teamtailor: fulltime, parttime, contract, temporary...
    onsite = str(job.get("remote-status") or "").lower() == "none"
    return {"family": fam, "senior": senior, "level": level,
            "min_years": None, "full_time": full_time, "onsite": onsite, "client_names": [],
            "place": {}, "outsourcing_out": False, "founder_ok": False, "pay": {}, "english_needed": None,
            "environment": []}


# The standard "Where are you based? (City & Country)" question is reused by id on every job; other
# wordings (and Spanish ones) are the fallback for jobs that ask it differently.
LOCATION_QUESTION_IDS = {"75227"}
PAY_WORDS = re.compile(r"salary|compensation|pay (?:expectation|range)|expected pay|rate expectation|"
                       r"sueldo|salario|pretensi[oó]n|expectativa salarial", re.I)
ENGLISH_WORDS = re.compile(r"english|ingl[eé]s", re.I)
LOCATION_WORDS = re.compile(r"where are you (based|located|living)|where do you (live|reside)|current location|"
                            r"which (country|city) do you live|country of residence|city (and|&) country|"
                            r"d[oó]nde (vives|resides|est[aá]s ubicad|te encuentras)|ubicaci[oó]n actual|"
                            r"pa[ií]s de residencia|ciudad y pa[ií]s", re.I)


def _older_than(a: dict, since: str) -> bool:
    """Was this answer first given more than a day before `since` (the application's own date)? Teamtailor keeps
    every answer on the person, so an answer from an older application to another job is still there."""
    made = ((a.get("attributes") or {}).get("created-at") or "")[:10]
    if not made or not since:
        return False
    from datetime import date, timedelta
    try:
        return date.fromisoformat(made) < date.fromisoformat(since[:10]) - timedelta(days=1)
    except ValueError:
        return False


def answers(t, cid, since: str = "") -> dict:
    """{"based", "availability", "pay", "pay_q", "english", "english_q"} from the application answers.
    The question's own words come too: they can name the pay's currency and period, or the rating's scale.
    Availability and pay are read only from answers given for this application (`since`, its date): what
    someone wanted for an older job (part-time hours, an hourly rate) says nothing about this one. Where they
    live and their English are facts about the person, so any application's answer counts."""
    out = {"based": "", "availability": "", "pay": "", "pay_q": "", "english": "", "english_q": "",
           "english_more": []}
    try:
        resp = t.api_get(f"/v1/candidates/{cid}/answers", params={"page[size]": 30, "include": "question"})
    except Exception:
        return out
    qt = {q["id"]: ((q.get("attributes") or {}).get("title") or "").lower() for q in resp.get("included", [])}
    for a in resp.get("data") or []:
        qid = (((a.get("relationships") or {}).get("question") or {}).get("data") or {}).get("id")
        q = qt.get(qid, "")
        if str(qid) in LOCATION_QUESTION_IDS or LOCATION_WORDS.search(q):
            out["based"] = out["based"] or t._answer_text(a)
        elif ("availability" in q or PAY_WORDS.search(q)) and _older_than(a, since):
            continue
        elif "availability" in q:
            out["availability"] = out["availability"] or t._answer_text(a)
        elif PAY_WORDS.search(q) and not out["pay"]:
            out["pay"], out["pay_q"] = t._answer_text(a), q
        elif ENGLISH_WORDS.search(q) and re.search(r"rate|level|scale|nivel|califica|\b10\b", q) \
                and (not out["english"] or R.english_rating(out["english"], out["english_q"]) is None):
            # a rating that reads (not 0, not blank) wins over one that doesn't, from any of their applications
            if not out["english"] or R.english_rating(t._answer_text(a), q) is not None:
                if out["english"]:
                    out["english_more"].append((out["english"], out["english_q"]))
                out["english"], out["english_q"] = t._answer_text(a), q
            else:
                out["english_more"].append((t._answer_text(a), q))
        elif ENGLISH_WORDS.search(q):
            # any other English question ("How's your English for work?", the general form's): read with the rest
            out["english_more"].append((t._answer_text(a), q))
    return out


def custom_fields(t, cid) -> dict:
    """The person's Teamtailor custom fields, {api name: value}. {} when they can't be read."""
    try:
        resp = t.api_get(f"/v1/candidates/{cid}", params={"include": "custom-field-values.custom-field"})
    except Exception:
        return {}
    inc = resp.get("included") or []
    names = {i.get("id"): (i.get("attributes") or {}).get("api-name") or "" for i in inc if i.get("type") == "custom-fields"}
    out = {}
    for i in inc:
        if i.get("type") != "custom-field-values":
            continue
        field = (((i.get("relationships") or {}).get("custom-field") or {}).get("data") or {}).get("id")
        if names.get(field):
            out[names[field]] = (i.get("attributes") or {}).get("value")
    return out


def open_to(t, cid, fields: Optional[dict] = None) -> list:
    """Teamtailor's "Open to" field (api name open-to), like ["Full-time", "Part-time"]. [] when it is empty
    or can't be read: the availability answer is used then."""
    v = (fields if fields is not None else custom_fields(t, cid)).get("open-to")
    return [str(x) for x in (v if isinstance(v, list) else [v]) if x]


def english_field(fields: dict) -> str:
    """Teamtailor's English level field (any custom field whose api name names English), as text."""
    vals = [v for k, v in fields.items() if ENGLISH_WORDS.search(k or "") and v]
    return "; ".join(f"English level: {', '.join(map(str, v)) if isinstance(v, list) else v}" for v in vals)


def has_comment(t, cid, app_id) -> bool:
    """True when this application already carries one of the cleaner's comments."""
    for page in range(1, 11):
        data = t.api_get("/v1/notes", params={"filter[candidate]": cid, "page[size]": 30, "page[number]": page})
        rows = data.get("data") or []
        for r in rows:
            a = r.get("attributes") or {}
            if str(a.get("job-application-id") or "") == app_id and \
                    t._note_text(a.get("note")).startswith(R.NOTE_OPENER):
                return True
        if len(rows) < 30:
            break
    return False


def cleaner_comment(t, cid, app_id) -> str:
    """The text of the cleaner's comment on this application, or "" when it has none."""
    for page in range(1, 11):
        data = t.api_get("/v1/notes", params={"filter[candidate]": cid, "page[size]": 30, "page[number]": page})
        rows = data.get("data") or []
        for r in rows:
            a = r.get("attributes") or {}
            text = t._note_text(a.get("note"))
            if str(a.get("job-application-id") or "") == str(app_id) and text.startswith(R.NOTE_OPENER):
                return text
        if len(rows) < 30:
            break
    return ""


def taken_out_before(cand, app_id, commented, reject_tag) -> bool:
    """An earlier run took this applicant out of this role: its memory says so, or the person carries the
    cleaner's reason tags or this role's reject tag."""
    tags = {str(x).lower() for x in ((cand.get("attributes") or {}).get("tags") or [])}
    return (str(app_id) in commented or (bool(reject_tag) and reject_tag.lower() in tags)
            or any(x.startswith(R.REASON_TAGS_PREFIX) for x in tags))


def remove_cleaner_tags(t, cand, reject_tag) -> list:
    """Take the cleaner's reason tags and this role's reject tag off the person, keeping every other tag.
    The tags removed, [] when there were none."""
    have = list(t._tags_as_list((cand.get("attributes") or {}).get("tags")))
    gone = [x for x in have if x.lower().startswith(R.REASON_TAGS_PREFIX)
            or (reject_tag and x.lower() == reject_tag.lower())]
    if gone:
        t.api_patch(f"/v1/candidates/{cand['id']}", {"data": {"type": "candidates", "id": str(cand["id"]),
                                                              "attributes": {"tags": [x for x in have if x not in gone]}}})
    return gone


def add_reason_tags(t, cand, new_tags) -> bool:
    """Put the reason tags on the person, keeping every tag they already have. False when nothing was missing."""
    have = list(t._tags_as_list((cand.get("attributes") or {}).get("tags")))
    missing = [x for x in new_tags if x.lower() not in {h.lower() for h in have}]
    if not missing:
        return False
    t.api_patch(f"/v1/candidates/{cand['id']}", {"data": {"type": "candidates", "id": str(cand["id"]),
                                                          "attributes": {"tags": have + missing}}})
    return True


def comment_on_application(t, cid, app_id, body):
    """One comment tied to this job application (Teamtailor's Job comment), never to the person in general."""
    rel = {"candidate": {"data": {"type": "candidates", "id": int(cid)}},
           "job-application": {"data": {"type": "job-applications", "id": int(app_id)}}}
    uid = t._get_current_user_id()
    if uid:
        rel["user"] = {"data": {"type": "users", "id": int(uid)}}
    t.api_post("/v1/notes", {"data": {"type": "notes", "attributes": {"note": body}, "relationships": rel}})


# Triggers that only score people (Teamtailor AI screening) and never message, move or reject them.
SAFE_TRIGGERS = {"CandidateScreening"}


def to_reject_stage(t, job_id) -> tuple:
    """(stage id, stage names by id) for the job's "To reject" column, or (None, names) when the job has none or
    it has a trigger other than AI screening: such a trigger can message people, so nobody is ever moved into it."""
    stages = (t.api_get(f"/v1/jobs/{job_id}/stages", params={"page[size]": 30}).get("data") or [])
    names = {s["id"]: ((s.get("attributes") or {}).get("name") or "").strip() for s in stages}
    for sid, name in names.items():
        if name.lower() == "to reject":
            trig = [x for x in (t.api_get(f"/v1/stages/{sid}/triggers").get("data") or [])
                    if ((x.get("attributes") or {}).get("trigger-type") or "") not in SAFE_TRIGGERS]
            if trig:
                print(f'Note: the "To reject" column has {len(trig)} trigger(s), so nobody is moved into it.')
                return None, names
            return sid, names
    return None, names


def move_to_reject(t, app_id, stage_id, names) -> str:
    """Move one application to "To reject" when it still sits in an early column (Inbox, Reviewing...).
    Returns what happened: "moved", "already there" or the column it was left in."""
    now = ((t.api_get(f"/v1/job-applications/{app_id}/stage").get("data") or {}).get("id")) or ""
    if str(now) == str(stage_id):
        return "already there"
    if names.get(now, "").lower() not in EARLY_STAGES:
        return f"left in {names.get(now) or 'its column'}"
    t.api_patch(f"/v1/job-applications/{app_id}", {"data": {"id": str(app_id), "type": "job-applications",
                "relationships": {"stage": {"data": {"type": "stages", "id": str(stage_id)}}}}})
    return "moved"


TT_HOST = "api.na.teamtailor.com"


def preflight() -> str:
    """A few-second check that this computer can run the cleaner. Returns "" when it can, else ONE line
    saying what to do. The cleaner never falls back to reading applicants another way."""
    for mod, pkg in (("requests", "requests"), ("pypdf", "pypdf")):
        try:
            __import__(mod)
        except ImportError:
            return f"Python package '{pkg}' is missing. Run: pip3 install --user requests pypdf"
    if not os.environ.get("TEAMTAILOR_API_KEY"):
        sys.path.insert(0, str(CONNECT))
        try:
            from tt_client import resolve_key
            os.environ["TEAMTAILOR_API_KEY"] = resolve_key()
        except BaseException:
            return "No Teamtailor API key on this computer. Run the atomic-onboarding setup to add one."
    import requests
    try:
        r = requests.get(f"https://{TT_HOST}/v1/company", timeout=20,
                         headers={"Authorization": f"Token token={os.environ['TEAMTAILOR_API_KEY']}",
                                  "X-Api-Version": "20240904"})
    except requests.exceptions.ProxyError:
        r = None
    except requests.exceptions.RequestException:
        r = None
    if r is None or (r.status_code in (403, 407) and "teamtailor" not in r.text.lower()):
        return (f"This workspace is not allowed to reach Teamtailor ({TT_HOST}). Add {TT_HOST} to the allowed "
                f"domains in your Claude settings > Capabilities (on a team plan, ask whoever manages your Claude "
                f"account), then try again. The cleaner does not read applicants any other way.")
    if r.status_code == 401:
        return "Teamtailor refused the API key (401). Run the atomic-onboarding setup to add a valid key."
    if r.status_code >= 400:
        return f"Teamtailor answered {r.status_code} to a simple check; try again in a minute."
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job_id", type=int, nargs="?", default=0)
    ap.add_argument("--n", type=int, default=0, help="only the newest N applicants (default: all)")
    ap.add_argument("--facts", default="", help="JSON of company facts to add to fit_companies.json first")
    ap.add_argument("--write", action="store_true", help="comment on each not-a-fit application (default: dry run)")
    ap.add_argument("--check", action="store_true", help="only check this computer can run the cleaner")
    ap.add_argument("--tags-only", action="store_true", help="with --write: reason tags only, no comments")
    ap.add_argument("--ids", default="", help="file of candidate ids (one per line, or a JSON list): only these")
    ap.add_argument("--recheck", action="store_true",
                    help="after a rule changed: re-judge only who an earlier run took out, and correct anyone who "
                         "no longer meets a rule (with --write)")
    args = ap.parse_args()

    problem = preflight()
    if problem:
        print("STOP: " + problem)
        return 3
    if args.check:
        print("OK: Python, packages, key and Teamtailor all reachable. Ready to run.")
        return 0
    if not args.job_id:
        ap.error("give the Teamtailor job id (from the job link: .../jobs/<JOB_ID>/...)")
    sys.path.insert(0, str(SCAN))
    import teamtailor_flag as t
    _lock, _wait = threading.Lock(), t.rate_limiter.wait

    def _safe_wait():                          # the shared limiter, made safe for several readers at once
        with _lock:
            _wait()
    t.rate_limiter.wait = _safe_wait

    state = state_dir()
    state.mkdir(parents=True, exist_ok=True)
    roles = load(state / "fit_roles.json", {})
    facts = load(state / "fit_companies.json", {})
    commented = load(state / "fit_commented.json", {})
    corrected = load(state / "fit_corrected.json", {})
    if args.facts:
        for name, f in (load(pathlib.Path(args.facts), {}) or {}).items():
            k = R.company_key(name)
            if k and isinstance(f, dict) and (f.get("kind") or f.get("size") or f.get("headcount")):
                facts[k] = {x: f.get(x) for x in ("kind", "size", "headcount", "country") if f.get(x)}
        (state / "fit_companies.json").write_text(json.dumps(facts, indent=1, sort_keys=True))

    job = (t.api_get(f"/v1/jobs/{args.job_id}").get("data") or {}).get("attributes") or {}
    s = default_settings(job)
    saved = roles.get(str(args.job_id))
    s.update(saved or {})
    print(f"{'WRITE' if args.write else 'DRY RUN (nothing written)'} · job {args.job_id} · {job.get('title', '')[:60]}")
    print("Settings:", json.dumps(s), "(saved for this role)" if saved else "(from the job only: no saved settings)")
    place = s.get("place") or {}
    if place.get("nearby") or s.get("not_fit"):
        print("Note: 'nearby' and 'not_fit' in this role's settings are no longer read. Nearby places and other "
              "lines of work follow the same rules for every role.")
    reject_tag = str(s.get("reject_tag") or "")
    reject_stage, stage_names = (to_reject_stage(t, args.job_id) if args.write and not args.recheck
                                 and not args.tags_only else (None, {}))
    if args.write and not args.recheck and not args.tags_only and not reject_stage:
        print('Note: no trigger-free "To reject" column on this job: sure-No applicants stay where they are.')
    moved = 0

    apps = list(t.iter_job_applications(args.job_id))
    apps.sort(key=lambda ac: (ac[0].get("attributes") or {}).get("created-at") or "", reverse=True)
    if args.n:
        apps = apps[: args.n]
    if args.ids:
        raw = pathlib.Path(args.ids).read_text()
        try:
            wanted = {str(x) for x in json.loads(raw)}
        except ValueError:
            wanted = set(raw.split())
        apps = [ac for ac in apps if str(ac[1]["id"]) in wanted]
    if args.recheck:
        apps = [ac for ac in apps if taken_out_before(ac[1], ac[0]["id"], commented, reject_tag)
                and str(ac[0]["id"]) not in corrected]
        print(f"Re-checking {len(apps)} applicants an earlier run took out of this role.")

    rows, reasons_count, unknown = [], {}, set()
    written = already = cvs_opened = tagged = 0
    fixes = []                                  # --recheck: taken out before, no rule holds now
    unplaced = []                               # nothing placed them: listed for a person to review
    tag_count = {}
    def read_one(pair):
        """Everything one applicant needs from Teamtailor (run several at once, within the rate limit)."""
        try:
            return _read_one(pair)
        except Exception as e:                 # one bad record never stops a run: that person is left alone
            print(f"  [{pair[1].get('id')}] could not be read ({e})", flush=True)
            return pair[0], pair[1], {"title": "", "company": "", "line": ""}, \
                {"based": "", "availability": "", "pay": "", "english": ""}, {"years": None, "roles": []}, [], 0

    def _read_one(pair):
        app, cand = pair
        cid, a = cand["id"], cand.get("attributes") or {}
        # Teamtailor's own fields only: its CV summary and the application answers. The CV file is never
        # downloaded; no current job in the summary means the person is simply kept (left alone).
        summary = a.get("resume-summary") or ""
        text, opened = "", 0
        job_now = R.current_from_summary(summary)
        ans = answers(t, cid, (app.get("attributes") or {}).get("created-at") or "")
        fields = custom_fields(t, cid)
        all_roles = R.roles_from_summary(summary)
        recent = R.recent_roles(all_roles, study=R.study_from_summary(summary))
        employer_countries = {str((facts.get(R.company_key(r["company"])) or {}).get("country") or "").upper()
                              for r in R.roles_from_summary(summary)} - {""}
        person = {**job_now, "years": R.years_worked(R.summary_text(summary)) or R.years_worked(text),
                  "roles": recent, "roles_5y": R.roles_since(all_roles, 5), "summary": R.summary_text(summary), "employer_countries": employer_countries,
                  "place": R.place_with_fallbacks(R.place_of(ans["based"]), a.get("country-code") or "",
                                                  a.get("phone") or ""),
                  "availability": R.availability_from(open_to(t, cid, fields), ans["availability"]),
                  "pay": ans["pay"], "pay_q": ans["pay_q"], "english": ans["english"], "english_q": ans["english_q"],
                  "english_more": ans.get("english_more") or [], "english_field": english_field(fields)}
        # Employers the company list doesn't know: placed from their own name, then the CV's words next to them
        # (the CV is read only then). Kept for this person only; one nothing can place stays unknown.
        def cv_text():
            # The file link can expire during a long run: on a failed download, fetch a fresh link once.
            for attempt in range(2):
                attrs = a if attempt == 0 else (t.api_get(f"/v1/candidates/{cid}").get("data") or {}).get("attributes") or {}
                url = attrs.get("resume") or attrs.get("original-resume") or ""
                ext = re.sub(r"\?.*$", "", url).rsplit(".", 1)[-1].lower()
                if not url or ext not in ("pdf", "docx"):
                    return ""
                data = t.download_url(url)
                if data:
                    return t.extract_resume_text(ext, data)
            return ""
        pfacts = {**facts, **R.place_unknown_employers(recent, facts, cv_text)}
        fixed, flexible = R.assess(person, s, pfacts)
        person["one_flexible"] = "" if R.sure_no(fixed, flexible) else "; ".join(r for r in flexible if r)
        reasons = R.judge(person, s, pfacts)
        return app, cand, job_now, ans, person, reasons, opened

    total = len(apps)
    print(f"Reading {total} applicants ({WORKERS} at a time)...", flush=True)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = pool.map(read_one, apps)
        for i, (app, cand, job_now, ans, person, reasons, opened) in enumerate(results, 1):
            if i % 25 == 0 or i == total:
                print(f"PROGRESS {i} of {total} read", flush=True)
            cid, a = cand["id"], cand.get("attributes") or {}
            app_id = str(app["id"])
            tags = t._tag_codes(a.get("tags"))      # read only: the spam-scan piles, for the summary
            cvs_opened += opened
            size, kind, src = R.company_size(job_now["company"], facts)
            for name in [job_now["company"]] + [r["company"] for r in person.get("roles") or []]:
                if name and not any(R.company_size(name, facts)[:2]):
                    unknown.add(name)
            for r in reasons:
                key = r.split(" (")[0].split(";")[0]
                reasons_count[key] = reasons_count.get(key, 0) + 1
            verdict = "sure no" if reasons else ("stays" if (job_now["title"] or ans["based"]) else "left alone")
            rtags = R.reason_tags(reasons, s.get("place"))
            pl = person.get("place") or {}
            if not pl.get("country") and (s.get("place") or {}).get("market") and not reasons:
                unplaced.append((cid, " ".join(x for x in (a.get("first-name"), a.get("last-name")) if x) or cid,
                                 ans["based"] or "no location answer"))
            for x in rtags:
                tag_count[x] = tag_count.get(x, 0) + 1
            if args.recheck:
                if not reasons:
                    old = R.reasons_from_note(cleaner_comment(t, cid, app_id))
                    name = " ".join(x for x in (a.get("first-name"), a.get("last-name")) if x) or cid
                    fixes.append((cid, name, "; ".join(old) or "no earlier comment found"))
                    if args.write:
                        try:
                            gone = remove_cleaner_tags(t, cand, reject_tag)
                            comment_on_application(t, cid, app_id, R.correction_text(old, job.get("title") or ""))
                            corrected[app_id] = datetime.now(timezone.utc).date().isoformat()
                            commented.pop(app_id, None)
                            (state / "fit_corrected.json").write_text(json.dumps(corrected, indent=1, sort_keys=True))
                            (state / "fit_commented.json").write_text(json.dumps(commented, indent=1, sort_keys=True))
                            print(f"  [{cid}] corrected: tags off ({', '.join(gone) or 'none'}), correction comment added")
                        except Exception as e:
                            print(f"  [{cid}] not corrected ({e})")
            elif reasons and args.write:
                try:
                    if add_reason_tags(t, cand, rtags):
                        tagged += 1
                except Exception as e:
                    print(f"  [{cid}] tags not written ({e})")
            if reasons and args.write and not args.tags_only and not args.recheck:
                try:
                    if app_id in commented or has_comment(t, cid, app_id):
                        already += 1               # said once; a person may have read it and kept them
                    else:
                        comment_on_application(t, cid, app_id, R.note_text(reasons, job.get("title") or ""))
                        written += 1
                    commented.setdefault(app_id, datetime.now(timezone.utc).date().isoformat())
                    if reject_stage:
                        what = move_to_reject(t, app_id, reject_stage, stage_names)
                        moved += what == "moved"
                        if what.startswith("left in"):
                            print(f"  [{cid}] {what}: a person already moved them on")
                    # saved after every write, so a run cut short (sleep, closed laptop) keeps its record
                    (state / "fit_commented.json").write_text(json.dumps(commented, indent=1, sort_keys=True))
                except Exception as e:
                    print(f"  [{cid}] not written ({e})")
            rows.append({"candidate_id": cid, "scan_tags": " ".join(sorted(tags)), "current_title": job_now["title"],
                         "current_company": job_now["company"], "company_size": size, "company_kind": kind,
                         "years": person["years"], "based": ans["based"][:80],
                         "placed_in": (person.get("place") or {}).get("country") or "location unknown",
                         "placed_from": (person.get("place") or {}).get("source") or "", "availability": ans["availability"][:80],
                         "pay": (ans.get("pay") or "")[:40], "english": (ans.get("english") or "")[:40],
                         "verdict": verdict, "reason_tags": "; ".join(rtags), "reasons": "; ".join(reasons),
                         "one_flexible_reason_stays": person.get("one_flexible", ""), "cv_job_line": job_now["line"]})
            print(f"{cid} | {verdict:10} | {job_now['title'][:34]} @ {job_now['company'][:24]} | {ans['based'][:24]} | "
                  f"{'; '.join(reasons)[:120]}", flush=True)

    out = pathlib.Path(f"fit_{args.job_id}.csv")
    if rows:
        with out.open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows({k: (str(v).replace("\x00", "") if v is not None else "") for k, v in r.items()} for r in rows)
    (pathlib.Path(f"fit_unknown_companies_{args.job_id}.json")).write_text(json.dumps(sorted(unknown), indent=1))
    n = len(rows)
    nout = sum(1 for r in rows if r["verdict"] == "sure no")
    alone = sum(1 for r in rows if r["verdict"] == "left alone")
    print(f"\n{'WRITTEN' if args.write else 'READ ONLY'}. {n} applicants. sure no {nout} · stay for tiering {n - nout - alone} · "
          f"left alone (nothing to read) {alone}" + (f" · comments written {written} · already had one {already}"
                                                     f" · people tagged {tagged} · moved to To reject {moved}" if args.write else ""))
    if args.recheck:
        print(f"\nCorrections{'' if args.write else ' it would make'}: {len(fixes)} of {n} taken out before no longer "
              "meet any rule. They stay for tiering:")
        for cid, name, was in fixes:
            print(f"  {cid} | {name[:40]} | was: {was[:120]}")
    if unplaced:
        print(f"\nLocation unknown: {len(unplaced)} stay, but nothing placed them (no country in the answer, no "
              "known city, no profile location, no phone code). Review by hand:")
        for cid, name, based in unplaced:
            print(f"  {cid} | {name[:40]} | answered: {based[:60]}")
    if tag_count:
        print("Reason tags" + (" put on" if args.write else " it would put on") + " (one person can get several):")
        for k, v in sorted(tag_count.items(), key=lambda x: -x[1]):
            print(f"  {v:4d}  {k}")
    if rows and not any(r["based"] for r in rows):
        print("No location answer found on this job, so nobody was checked for location.")
    print("Reasons (one person can have several):")
    for k, v in sorted(reasons_count.items(), key=lambda x: -x[1]):
        print(f"  {v:4d}  {k}")
    print("Sure no, by spam-scan pile:")
    piles = (("likely fake", lambda c: "spam-likely" in c), ("possibly fake", lambda c: "spam-suspicious" in c),
             ("auto-applied", lambda c: "auto-apply" in c and not c & {"spam-likely", "spam-suspicious"}),
             ("no scan tag", lambda c: not c & {"spam-likely", "spam-suspicious", "auto-apply"}))
    for name, inside in piles:
        pile = [r for r in rows if inside(set(r["scan_tags"].split()))]
        if pile:
            print(f"  {name:16} {sum(1 for r in pile if r['verdict'] == 'sure no')} of {len(pile)}")
    print(f"Companies with no facts yet: {len(unknown)} (fit_unknown_companies_{args.job_id}.json)")
    print(f"Rows: {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
