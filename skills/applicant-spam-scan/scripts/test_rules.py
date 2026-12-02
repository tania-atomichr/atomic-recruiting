#!/usr/bin/env python3
"""Offline checks of the scan's rules (no Teamtailor access needed):  python3 test_rules.py"""
import os, sys, tempfile, pathlib

os.environ.setdefault("TEAMTAILOR_API_KEY", "test")
os.chdir(tempfile.mkdtemp(prefix="spam-scan-test-"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import teamtailor_flag as t

PEOPLE, PATCHES, NOTES = {}, [], []


def person(cid, first, last, tags=(), **attrs):
    a = {"first-name": first, "last-name": last, "tags": list(tags), "email": f"{first}.{last}@example.org".lower(),
         "created-at": "2026-11-20T10:00:00+00:00", "city": "", "phone": "", "linkedin-url": "",
         "original-resume": None, "picture": None}
    a.update(attrs)
    PEOPLE[str(cid)] = {"id": str(cid), "type": "candidates", "attributes": a}


FIELD_VALUES = {"6": "dana.delta@example.org"}   # what the "Blocklist original email" field holds
JOB = {"body": ""}        # the job post the fake API serves
ANSWERS = {}              # candidate id -> [(question id, question title, answer)]
CAME_FROM = {}            # candidate id -> where Teamtailor says the application came from
CVS = {}                  # resume url -> file bytes
APPLIED = {}              # candidate id -> when THIS application was sent (default: when the profile was made)
FILTER_IGNORED = [False]  # True = the candidate list hands back everybody, whatever email was asked for


def fake_get(path, params=None):
    if path == "/v1/custom-fields":
        return {"data": [{"id": "900", "attributes": {"name": "Blocklist original email"}}], "links": {}}
    if path.endswith("/custom-field-values"):
        cid = path.split("/")[3]
        return {"data": [{"attributes": {"value": FIELD_VALUES[cid]},
                          "relationships": {"custom-field": {"data": {"id": "900"}}}}] if cid in FIELD_VALUES else []}
    if path == "/v1/candidates":
        want = str((params or {}).get("filter[email]") or "").lower()
        return {"data": [p for p in PEOPLE.values()
                         if FILTER_IGNORED[0] or (p["attributes"].get("email") or "").lower() == want]}
    if path.startswith("/v1/candidates/") and path.endswith("/answers"):
        rows = ANSWERS.get(path.split("/")[3], [])
        return {"data": [{"attributes": {"answer": a}, "relationships": {"question": {"data": {"id": q}}}}
                         for q, _, a in rows],
                "included": [{"id": q, "type": "questions", "attributes": {"title": title}} for q, title, _ in rows]}
    if path.startswith("/v1/candidates/") and path.endswith("/uploads"):
        return {"data": []}
    if path.startswith("/v1/candidates/"):
        return {"data": PEOPLE[path.rsplit("/", 1)[-1]]}
    if path.startswith("/v1/jobs/"):
        return {"data": {"attributes": {"title": "Engineer", "body": JOB["body"], "pitch": ""}}, "included": []}
    if path == "/v1/job-applications":
        if (params or {}).get("page[number]", 1) > 1:
            return {"data": []}
        apps = [{"id": f"a{c}", "attributes": {"created-at": APPLIED.get(c, p["attributes"]["created-at"]),
                                               "referring-site": CAME_FROM.get(c)},
                 "relationships": {"candidate": {"data": {"id": c}}}} for c, p in PEOPLE.items()]
        return {"data": apps, "included": list(PEOPLE.values()), "links": {}}
    if path == "/v1/users":
        return {"data": [{"id": "1"}]}
    raise AssertionError(path)


def fake_patch(path, payload):
    cid = path.rsplit("/", 1)[-1]
    PATCHES.append((cid, payload["data"]["attributes"]))
    PEOPLE[cid]["attributes"].update(payload["data"]["attributes"])
    return {}


t.api_get, t.api_patch = fake_get, fake_patch
t.api_post = lambda path, payload: NOTES.append(payload) or {}
REAL_ADD_NOTE = t.add_note   # kept for the one-note-per-person checks at the end
t.add_note = lambda cid, body: NOTES.append((cid, body))
t.download_url = lambda url: CVS.get(url)
t.JOB_ID, t.SCAN_ALL, t.RESET_SINCE, t.DRY_RUN, t.WRITE_NOTES = 1, False, None, False, True


def tags(cid):
    """The scan's codes for the verdict tags on a person (whatever name the tag carries).
    Fact tags are left out here: see facts()."""
    return t._tag_codes(PEOPLE[str(cid)]["attributes"]["tags"]) - set(t.FACT_TAGS)


def facts(cid):
    """The fact tags on a person, as a recruiter sees them."""
    return set(PEOPLE[str(cid)]["attributes"]["tags"]) & set(t.FACT_TAGS)


def names(cid):
    """The tag names exactly as a recruiter sees them in Teamtailor (verdicts and a person's own tags)."""
    return set(PEOPLE[str(cid)]["attributes"]["tags"]) - set(t.FACT_TAGS)


def passed(cid):
    """Passed the scan: the run says so, and the person carries no scan tag at all."""
    return verdict(cid) in ("cv-clean", "cv-verified") and not tags(cid) & t.ALL_DONE_TAGS


def verdict(cid):
    """What the scan decided in this run, tag or no tag."""
    return t._RUN["final"].get(str(cid))


def check(label, ok):
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        check.failed = True
check.failed = False

# 1. LinkedIn code -> join date (the six confirmed points, and estimates between them)
made = lambda code: t._month_label(t._linkedin_made(f"https://www.linkedin.com/in/some-one-{code}"))
check("LinkedIn: confirmed point 3a9 = 2026-01", made("0a1b2c3a9") == "2026-01")
check("LinkedIn: 444 lands in autumn 2026", made("0a1b2c444") in ("2026-09", "2026-10"))
check("LinkedIn: 415 lands in mid 2026", made("9f8e7d415") in ("2026-06", "2026-07", "2026-08"))
check("LinkedIn: 172 = 2018", made("0a1b2c172").startswith("2018"))
check("LinkedIn: custom link has no date", t._linkedin_made("https://www.linkedin.com/in/jane-doe/") == 0)
f = t.fake_identity_checks
recent = lambda url, when: any(h.startswith("recent_linkedin") for h in f(
    {"first-name": "A", "last-name": "B", "linkedin-url": url}, "", "", when))
check("recent LinkedIn flagged when applying 2 months later",
      recent("https://www.linkedin.com/in/jane-doe-0a1b2c444", "2026-11-30T00:00:00+00:00"))
check("same profile is NOT recent two years later",
      not recent("https://www.linkedin.com/in/jane-doe-0a1b2c444", "2028-11-30T00:00:00+00:00"))
check("2019 profile never flagged", not recent("https://www.linkedin.com/in/x-y-0a1b2c196", "2026-11-30T00:00:00+00:00"))
check("future code (5xx) is flagged, so the rule does not go stale",
      recent("https://www.linkedin.com/in/x-y-0a1b2c512", "2027-06-01T00:00:00+00:00"))

# 2. A run over one job: ring, blocklist, safelist
ADDR = dict(address="100 Example Ave", zip="99999-0001", city="Sampletown")
person(1, "Alex", "Alpha", ["cv-verified"], **ADDR)
person(2, "Blake", "Bravo", ["cv-verified"], **ADDR)
person(3, "Casey", "Charlie", ["cv-clean"], address="100 Example Avenue", zip="99999", city="Sampletown")
person(4, "Maria", "Lopez", ["cv-verified"], address="12 Oak St", zip="78701", city="Austin")
person(5, "Pedro", "Lopez", ["cv-clean"], address="12 Oak Street", zip="78701", city="Austin")   # same family name
person(6, "Dana", "Delta", ["blocklist", "spam-likely"], email="blocked-6@blocklist.invalid", phone="+1 202 867 5309")
person(7, "Brand", "New", [], phone="(202) 867-5309")                     # comes back with the blocked phone
person(8, "Real", "Person", ["safelist", "spam-likely"], **ADDR)          # a person cleared them
person(9, "Solo", "Applicant", [], address="99 Pine Rd", zip="10001", city="New York")
person(10, "Erin", "Echo", ["blocklist"], email="erin.echo@example.net", phone="+1 303 555 8642")   # newly blocklisted
person(11, "Other", "Name", [], email="Erin.Echo+jobs@example.net")       # comes back with that email
person(12, "Fay", "Foxtrot", [], address="7 Hidden Ln", zip="88888", city="Nowhere")   # on the older blocklist
person(13, "Gil", "Golf", [], address="7 Hidden Lane", zip="88888", city="Nowhere")   # same street as Fay
t._IDENTITY_INDEX.clear()
# Memory written by the older scanner: a separate blocklist file and address keys with no town.
t._IDENTITY_INDEX["_addresses"] = {"1 old st": [["50", "x"], ["51", "y"], ["52", "z"]]}
t._IDENTITY_INDEX["_tt_addresses"] = {"1 old st|99999": [["50", "x"]]}
t.LEGACY_BLOCKLIST_FILE.write_text('{"people": {"12": {"name": "Fay Foxtrot", "email": "fay@example.com", '
                                   '"phone": "", "linkedin": "", "address": "7 hidden ln", "noted": true}}}')
PEOPLE["12"]["attributes"].update(email="blocked-12@blocklist.invalid", unsubscribed=True)
FIELD_VALUES["12"] = "fay@example.com"
PEOPLE["12"]["attributes"]["tags"] = ["blocklist"]
t._migrate_index()
check("migration: older blocklist person carried over", t._IDENTITY_INDEX["_blocklist"]["12"]["email"] == "fay@example.com")
check("migration: town-less address keys dropped", "1 old st" not in t._IDENTITY_INDEX["_addresses"]
      and "_tt_addresses" not in t._IDENTITY_INDEX)
t.main()
check("ring: both cv-verified members are now spam-likely", "spam-likely" in tags(1) and "spam-likely" in tags(2))
check("ring: the cv-clean member is spam-likely", "spam-likely" in tags(3))
check("ring: scan tags replaced, not piled up", "cv-verified" not in tags(1))
check("ring: the tag a recruiter sees reads 'Likely fake', and the old pass tag is gone",
      names(1) == {"Likely fake"} and names(3) == {"Likely fake"})
check("ring note names the other members", any("Blake Bravo" in str(n) for n in NOTES))
check("safelisted person at the ring address is untouched", tags(8) == {"safelist", "spam-likely"})
check("same family name at one address is not flagged", not (tags(4) | tags(5)) & t.SPAM_TAGS)
check("blocklisted person is untouched", tags(6) == {"blocklist", "spam-likely"})
check("returning phone number of a blocklisted person = spam-likely", "spam-likely" in tags(7))
check("note names the blocklisted person", any("blocklisted candidate 6" in str(n) for n in NOTES))
check("lone address is not flagged", not tags(9) & t.SPAM_TAGS)
report = "\n".join(t.rule_scorecard())
check("report counts the verdicts", "3 on the blocklist, 1 on the safelist" in report)
check("summary line written", "rings 1" in pathlib.Path(t.SUMMARY_FILE).read_text())
_before = sum(t._RUN["tags"].values())
t._record(990001, "spam-suspicious", ["shared_address (x)"])
t._record(990001, "spam-likely", ["address_ring (x)"])   # the ring sweep records a member a second time
check("summary counts each person once, ring members included",
      sum(t._RUN["tags"].values()) == _before + 1 and t._RUN["final"]["990001"] == "spam-likely")
t._RULE_HITS.pop("990001", None); t._RUN["tags"]["spam-likely"] -= 1; t._RUN["final"].pop("990001")

check("new blocklist: real email kept in the field", any(isinstance(n, dict) and
      n["data"]["attributes"].get("value") == "erin.echo@example.net" for n in NOTES))
check("new blocklist: email swapped and unsubscribed",
      PEOPLE["10"]["attributes"]["email"] == "blocked-10@blocklist.invalid" and PEOPLE["10"]["attributes"].get("unsubscribed"))
check("new blocklist: remembered under the ORIGINAL email", t._IDENTITY_INDEX["_blocklist"]["10"]["email"] == "erin.echo@example.net")
check("already-swapped person: original read back from the field", t._IDENTITY_INDEX["_blocklist"]["6"]["email"] == "dana.delta@example.org")
check("already-swapped person: email not swapped twice", PEOPLE["6"]["attributes"]["email"] == "blocked-6@blocklist.invalid")
check("returning email (gmail-style variant) of a blocklisted person = spam-likely", "spam-likely" in tags(11))
check("older-list person: address learned on refresh, then matches", "spam-likely" in tags(13))
check("older-list person already silenced: no second note",
      not any(isinstance(n, tuple) and n[0] == "12" for n in NOTES))
check("blocklisted people are not tagged by the scan", tags(10) == {"blocklist"} and tags(12) == {"blocklist"})

# 3. Second run: nothing new, so nothing is written again
before = len(PATCHES)
t._VERDICTS_SEEN.clear(); t._RUN.update(tags={}, final={}, matched=set(), rings=set(), blocklisted=0, matches=0)
t.main()
check("second run writes nothing", len(PATCHES) == before)

# 3b. Street keys
ak = t._address_keys
check("street suffix 'Loop' is read", ak({"address": "1833 Sample Loop", "zip": "78728-4001", "city": "Austin"})
      == ["1833 sample loop|78728", "1833 sample loop|austin"])
check("any suffix in the address field", ak({"address": "12 Odd Bnd Apt 4", "zip": "12345"}) == ["12 odd bnd|12345"])
check("no house number, no key", ak({"address": "PO Box Lane", "zip": "12345"}) == [])
check("CV text still needs a street word", ak({}, "Call me at 555 1234 any time 90210") == [])

check("unusual suffix, no zip field: no crash, town key", ak({"address": "12 Odd Bnd", "city": "Sampletown"})
      == ["12 odd bnd|sampletown"])
check("unusual suffix: zip read after the comma, never the house number",
      ak({"address": "12345 Odd Bnd, Sampletown 54321"}) == ["12345 odd bnd|54321"])

# 4. Tag ladder
it = t.identity_tag
check("one weak sign alone tags nobody", it(["no_linkedin (x)"]) == "")
check("no LinkedIn never lifts to spam-likely", it(["no_linkedin (x)", "work_alias_email (x)"]) == "spam-suspicious")
check("one medium sign = spam-suspicious", it(["recent_linkedin (x)"]) == "spam-suspicious")
check("two signs = spam-likely", it(["recent_linkedin (x)", "pasted_answer (x)"]) == "spam-likely")
check("a ring is strong", it(["address_ring (x)"]) == "spam-likely")
check("a blocklist match is strong", it(["blocklist_match (x)"]) == "spam-likely")

# Address field that is only a number never joins people
check("a bare number in the address field is not an address",
      t._address_keys({"address": "123", "city": "Sampletown"}) == [])
check("a street with an unusual suffix still counts",
      t._address_keys({"address": "1833 Example Bend", "zip": "99999"}) != [])
check("rings file lists the ring", "100 Example Ave" in pathlib.Path(t.RINGS_FILE).read_text())

# One broken record never stops a run
_real_seed = t._seed_address
t._seed_address = lambda c: 1 / 0
t._VERDICTS_SEEN.clear()
try:
    t.main(); survived = True
except Exception:
    survived = False
t._seed_address = _real_seed
check("a record that cannot be read does not stop the run", survived)

# 5. The five checks of 2026-12-01 (every person, phrase and job post below is made up)
import io, zipfile


def docx(author, text):
    """A small Word file: written by `author`, edited for an hour, a year before applying."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>" + text
                   + "</w:t></w:r></w:p></w:body></w:document>")
        z.writestr("docProps/core.xml",
                   '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                   'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/">'
                   f"<dc:creator>{author}</dc:creator><cp:lastModifiedBy>{author}</cp:lastModifiedBy>"
                   "<dcterms:created>2025-10-01T10:00:00Z</dcterms:created>"
                   "<dcterms:modified>2025-10-02T10:00:00Z</dcterms:modified></cp:coreProperties>")
        z.writestr("docProps/app.xml",
                   '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
                   "<Application>Microsoft Office Word</Application><TotalTime>60</TotalTime></Properties>")
    return buf.getvalue()


JOB["body"] = ("<p>We keep tide and weather stations running for small harbours.</p><ul>"
               "<li>Fix dropped or duplicated sensor readings at their root cause</li>"
               "<li>Speed up reports over an archive of 40M+ weather station records</li>"
               "<li>Build the tide-table planner, with a manual override for wrong forecasts</li>"
               "<li>Help decide which parts of the old scheduler become separate workers, and in what order</li>"
               "<li>5+ years building production web applications in Python or TypeScript</li>"
               "<li>Strong communication skills in English</li></ul>")
t._JOB_INFO.clear()
lines = t._job_info(2)["lines"]
check("job post: only lines with words of their own are kept (general requirement lines are not)",
      len(lines) == 5 and not any("Python" in ln or "English" in ln for _, ln in lines))
OWN_CV = ("Senior software engineer with eight years of experience building web applications in TypeScript and "
          "React for retail and logistics companies. At Northwind Parcel I led the checkout rewrite, cut page load "
          "from four seconds to one, and moved the order service from a single database to a queue with retries. "
          "At Lakeside Books I built the inventory importer, wrote the nightly reconciliation job, and trained two "
          "junior developers. Earlier I maintained a booking site for a chain of dental clinics and added online "
          "payments. I enjoy pairing, clear pull requests and measuring before optimising. ") * 2
RETOLD_CV = OWN_CV + ("At Harbour Example Co I fixed dropped and duplicated sensor readings at the root cause. "
                      "I sped up reports over an archive of 40M+ weather station records. "
                      "I built a tide-table planner with a manual override for wrong forecasts. ")
CV_B = ("Backend developer, six years, mostly Python and Django for a travel agency group. I own the fare cache, "
        "which answers ninety percent of searches without calling the airline, and the refund flow that finance "
        "signs off every Friday. Before that I spent two years at a university library moving the catalogue from "
        "a mainframe export to PostgreSQL and writing the search page students use today. I mentor interns, keep "
        "the runbook current and take my turn on call. Side projects include a bus timetable bot for my town and "
        "a small tool that turns bank statements into spreadsheets for my family's bakery. ") * 2
CV_C = ("Full stack engineer. Nine years across three startups in health scheduling, food delivery and language "
        "learning, working in TypeScript, Node and Vue. Highlights: rebuilt the appointment calendar so clinics "
        "could book across time zones; introduced feature flags and halved the number of rollbacks; led the move "
        "of courier tracking from polling to websockets; wrote the lesson recommender that lifted weekly active "
        "learners by a fifth. I care about small pull requests, honest estimates and dashboards that people "
        "actually read. Speaker at two local meetups about accessibility in forms and tables. ") * 2
CV_D = ("Software engineer with a background in physics. Five years building data pipelines in Python and Airflow "
        "for an insurance broker, then three years on a React claims portal used by four hundred adjusters. I "
        "designed the document classifier that routes scanned letters, replaced a nightly batch with hourly "
        "increments, and wrote the style guide the front end team still follows. Comfortable talking to "
        "underwriters and auditors. Outside work I maintain an open source library for reading old spreadsheet "
        "formats and coach a school robotics club on Saturdays during term time. ") * 2
echo = lambda cv: t._post_echoes(t._words(cv), lines)
check("a CV about the person's own work echoes no line of the post", echo(OWN_CV) == [])
check("a CV that retells three lines of the post as past work is caught", len(echo(RETOLD_CV)) == 3)
check("reworded and reordered lines still count",
      len(echo(OWN_CV + "Root-cause fixes for duplicated, dropped readings from sensors.")) == 1)
rt = lambda cid, cv: t.resume_text_checks(str(cid), "X", 2, "2026-11-20T10:00:00+00:00", cv)
three = OWN_CV + ("I fixed dropped and duplicated sensor readings at the root cause, sped up reports over an archive "
                  "of 40M+ weather station records, and shipped a tide table planner with manual override for wrong forecasts.")
check("three retold lines = the medium sign", [h.split(" ")[0] for h in rt(901, three)] == ["cv_echoes_job_post"])
check("a CV rewritten around the post never makes spam-likely by itself", it(rt(901, three)) == "spam-suspicious")
two = OWN_CV + "I fixed dropped and duplicated sensor readings at the root cause and sped up reports over an archive of 40M+ weather station records."
check("one or two retold lines tag nobody (watched only)", rt(902, two) == [] and "cv_echo_few" in t._OBSERVED.get("902", []))
check("word-for-word copying and retelling count as one sign, not two",
      [h.split(" ")[0] for h in rt(903, RETOLD_CV)] == ["resume_copies_job_post"])

leak = lambda s: bool(t.AI_LEAK_RE.search(t._plain(s)))
check("bot phrase with an accent is caught", leak("That is not established in my current résumé materials."))
check("bot phrase: cannot confirm from my records", leak("I cannot confirm that detail from my records."))
check("a person saying their resume leaves something out is not a bot",
      not leak("My resume does not mention it, but I also ran the on-call rota for a year."))
Q1, Q2 = "What is your main language, framework and version today?", "Which AI coding tools do you use every week?"
ANSWERS["904"] = [("q1", "⌖ " + Q1, "TypeScript with React 18. " + Q2 + " Mostly an editor assistant."),
                  ("q2", "⌖ " + Q2, "An editor assistant.")]
check("an answer that contains another question is caught",
      any(h.startswith("question_in_answer") for h in t.answer_checks("904", 2)))
ANSWERS["905"] = [("q1", "⌖ " + Q1, "TypeScript with React 18."), ("q2", "⌖ " + Q2, "An editor assistant.")]
check("ordinary answers raise nothing", t.answer_checks("905", 2) == [])
Q3 = "What did you last ship to real users?"
era = lambda cid, *texts: (ANSWERS.__setitem__(str(cid), [(f"q{i}", "⌖ " + q, a) for i, (q, a) in enumerate(zip((Q1, Q2, Q3), texts), 1)]
                                                          + [("q9", "What drew you to this role?", "The product.")]),
                           [h for h in t.answer_checks(str(cid), 2) if h.startswith("empty_role_answers")])[1]
check("empty role answers: a dot, n/a and a blank in every role question is the sign",
      era(906, ".", "n/a", "") == ['empty_role_answers (all 3 role questions left empty: ".", "n/a", blank)']
      and era(906, "-", "N/A", "yes") != [] and era(906, ",..", "none", "Not applicable.") != [])
check("empty role answers: one real answer among them is nothing",
      era(906, ".", "n/a", "A tide table importer in Go.") == [] and era(906, "Rust", "Zed", "CLI") == [])
check("empty role answers: a short real answer is an answer (length alone is never empty)",
      era(906, "SQL", "GA4", "AWS") == [] and era(906, "Go", "C#", "R") == [] and era(906, "PHP", "JS", "C++") == []
      and era(906, ".", "n/a", "SQL") == [])
check("empty role answers: one stray character, a repeated letter or a bare number is no answer to what or which",
      era(906, "x", "xx", "...") != [] and era(906, "a", "-", "NA") != [] and era(906, "No", "3", "3") != []
      and era(906, "3", "React 18", "3") == [])
ANSWERS["909"] = [("q1", "⌖ How many years have you run production databases?", "3"),
                  ("q2", "⌖ " + Q2, "."), ("q3", "⌖ " + Q3, "n/a")]
check("empty role answers: a number is a real answer to a question that asks how many",
      not any(h.startswith("empty_role_answers") for h in t.answer_checks("909", 2)))
check("empty role answers: yes to a question that asks what, which or how is no answer",
      era(906, "yes", "Yes.", "no") != [])
ANSWERS["907"] = [("q1", "⌖ Have you run a production database migration?", "Yes"),
                  ("q2", "⌖ " + Q2, "."), ("q3", "⌖ " + Q3, "n/a")]
ANSWERS["908"] = [("q1", "⌖ Have you run a production database migration?", "."),
                  ("q2", "⌖ " + Q2, "."), ("q3", "⌖ " + Q3, "n/a")]
check("empty role answers: yes to a yes/no role question is a real answer",
      not any(h.startswith("empty_role_answers") for h in t.answer_checks("907", 2))
      and any(h.startswith("empty_role_answers") for h in t.answer_checks("908", 2)))
ANSWERS["906"] = [("q1", "⌖ " + Q1, "."), ("q9", "What drew you to this role?", ".")]
check("empty role answers: a form with one role question, or none, is nothing",
      not any(h.startswith("empty_role_answers") for h in t.answer_checks("906", 2))
      and not any(h.startswith("empty_role_answers") for h in t.answer_checks("no-answers-at-all", 2)))
check("empty role answers: watched only, and one of the small signs",
      "empty_role_answers" in t.OBSERVE_KINDS
      and not ({"empty_role_answers"} & (t.WEAK_KINDS | t.SOFT_KINDS | t.STRONG_KINDS | t.TOOL_MADE_KINDS))
      and t.small_signs(["empty_role_answers", "month_day_email"]) == ["email ends in a month and a day", "role questions left empty"])
ANSWERS.pop("906")

t._LAST_STACK["906"] = "Java 17 with Spring Boot 3"
check("answer says Java, CV is all TypeScript = contradiction",
      any(h.startswith("answer_contradicts_cv") for h in t.stack_checks("906", OWN_CV)))
t._LAST_STACK["906"] = "TypeScript 5 with React and Next.js"
check("answer matches the CV = nothing (a framework the CV leaves out is fine)", t.stack_checks("906", OWN_CV) == [])
t._LAST_STACK["906"] = "Python, but I have also used Java in the past"
check("a second language in passing is not a contradiction",
      t.stack_checks("906", OWN_CV + " Python scripts for reporting.") == [])
t._LAST_STACK["906"] = "Go 1.22 with Gin"
check("Go the language is read by its capital letter",
      any("Go" in h for h in t.stack_checks("906", OWN_CV + " I like to go hiking.")))
check("a CV with no technology in it (badly read file) says nothing",
      t.stack_checks("906", "lorem ipsum dolor sit amet " * 60) == [])

ps = lambda phone, **a: [h.split(" ")[0] for h in t.phone_state_check(dict(a, phone=phone))]
check("Florida phone, Washington address = soft sign",
      ps("+1 407 555 0142", address="9 Sample St, Seattle, WA 98101") == ["phone_other_state"])
check("phone from the state next door is ordinary", ps("+1 503 555 0142", address="9 Sample St, Seattle, WA 98101") == [])
check("same state = nothing", ps("(206) 555-0142", address="9 Sample St, Seattle, WA 98101") == [])
check("Kansas City, MO is Missouri", ps("816 555 0142", location="Kansas City, MO") == [])
check("not a US address = nothing", ps("+1 407 555 0142", **{"country-code": "CA"}, location="Toronto, ON") == []
      and ps("+1 407 555 0142", location="Toronto, ON, CA") == [])
check("not a US phone = nothing", ps("+52 55 1234 5678", location="Austin, Texas") == [])
check("no state known = nothing", ps("+1 407 555 0142", city="Springfield") == [])
check("phone from another state is watched only: it never tags", "phone_other_state" in t.OBSERVE_KINDS
      and "phone_other_state" not in t.WEAK_KINDS | t.SOFT_KINDS | t.STRONG_KINDS)
check("no LinkedIn never lifts to spam-likely", it(["no_linkedin (x)", "recent_linkedin (x)"]) == "spam-suspicious")

ma = t.mass_apply_tag
check("mass-apply site + only tool-made signs = auto-apply",
      ma("spam-likely", ["bot_tool_detected (x)", "ai_answer_leak (x)"], "jobright.ai") == "auto-apply")
check("mass-apply site + an identity sign keeps the spam tag",
      ma("spam-likely", ["bot_tool_detected (x)", "recent_linkedin (x)"], "jobright.ai") == "spam-likely"
      and ma("spam-likely", ["pasted_answer (x)", "ai_answer_leak (x)"], "easyhired.co") == "spam-likely")
check("only tool-made signs = auto-apply from any source",
      ma("spam-suspicious", ["bot_tool_detected (x)"], "google.com") == "auto-apply"
      and ma("spam-likely", ["jit_generation (x)", "ai_answer_leak (x)", "no_linkedin (x)"], "") == "auto-apply")
check("past work copied from our job post keeps the spam tag, from any source",
      ma("spam-suspicious", ["cv_echoes_job_post (x)"], "jobright.ai") == "spam-suspicious"
      and ma("spam-likely", ["jd_echo_answer (x)", "jit_generation (x)"], "") == "spam-likely"
      and ma("spam-suspicious", ["resume_copies_job_post (x)", "no_linkedin (x)"], "google.com") == "spam-suspicious")
check("a fake-person sign keeps the spam tag from any source",
      ma("spam-likely", ["ai_answer_leak (x)", "shared_phone (x)"], "") == "spam-likely"
      and ma("spam-likely", ["bot_tool_detected (x)", "near_identical_resume (x)"], "google.com") == "spam-likely"
      and ma("spam-likely", ["address_ring (x)"], "") == "spam-likely")
t.TOOL_MADE_ANY_SOURCE = False
check("setting off: tool-made signs from anywhere else keep the spam tag",
      ma("spam-suspicious", ["bot_tool_detected (x)"], "google.com") == "spam-suspicious"
      and ma("spam-suspicious", ["bot_tool_detected (x)"], "") == "spam-suspicious"
      and ma("spam-likely", ["bot_tool_detected (x)", "ai_answer_leak (x)"], "jobright.ai") == "auto-apply")
t.TOOL_MADE_ANY_SOURCE = True
check("the log says why: the site, or tool-made only",
      t._tool_reason("jobs.jobright.ai").startswith("mass_apply_source") and t._tool_reason("").startswith("tool_made_only")
      and t._tool_reason("google.com").startswith("tool_made_only"))
check("bot phrase: the tool's own framing left in",
      bool(t.AI_LEAK_RE.search("Suggested answer, if accurate: I led the migration."))
      and not t.AI_LEAK_RE.search("My manager suggested answers to the team's questions."))
check("clean people from a mass-apply site stay clean", ma("cv-clean", [], "jobright.ai") == "cv-clean")
check("source is read from the application",
      t.source_host({"attributes": {"referring-url": "https://www.jobright.ai/jobs/info/1?x=1"}}, {}) == "jobright.ai")

# A whole run over these people
person(20, "Rae", "Retold", [], **{"original-resume": "cv20"}); CVS["cv20"] = docx("Rae Retold", RETOLD_CV)
person(21, "Toby", "Tool", [], **{"original-resume": "cv21"}); CVS["cv21"] = docx("Toby Tool", CV_B)
person(22, "Dee", "Direct", [], **{"original-resume": "cv22"}); CVS["cv22"] = docx("Dee Direct", CV_C)
person(23, "Olly", "Own", [], **{"original-resume": "cv23"}); CVS["cv23"] = docx("Olly Own", CV_D)
person(24, "Flo", "Rida", [], phone="+1 407 234 5678", address="9 Sample St, Seattle, WA 98101",
       **{"original-resume": "cv24", "linkedin-url": "https://www.linkedin.com/in/flo-rida-example"})
CVS["cv24"] = docx("Flo Rida", ("Platform engineer, seven years, at a regional bank and then a grocery chain. I run the payments "
                                "gateway on Kotlin and Postgres, wrote the card tokenisation service, and cut failed settlements by "
                                "two thirds by adding idempotency keys. At the grocer I owned store pricing sync across nine hundred "
                                "shops, replaced a nightly FTP drop with change streams, and built the price label printing queue. "
                                "I write postmortems people read, keep alerts quiet enough to trust, and teach an evening class on "
                                "databases at a community college twice a year. Hobbies are sailing dinghies and repairing radios. ") * 2)
BOT = "That detail is not established in my current résumé materials."
ANSWERS["21"] = [("q1", "⌖ " + Q1, BOT)]
ANSWERS["22"] = [("q1", "⌖ " + Q1, BOT + " ")]
ANSWERS["23"] = [("q1", "⌖ " + Q1, "TypeScript with React 18.")]
CAME_FROM.update({"21": "jobright.ai", "23": "jobright.ai"})
t._VERDICTS_SEEN.clear(); t._RUN.update(tags={}, final={}, matched=set(), rings=set(), blocklisted=0, matches=0)
t._JOB_INFO.clear(); NOTES.clear()
t.main()
check("run: CV retold from the job post, nothing else = possibly fake, not auto-apply", tags(20) == {"spam-suspicious"})
check("run: phone from another state is recorded, tags nobody", passed(24)
      and "phone_other_state" in pathlib.Path(t.RULE_HITS_FILE).read_text())
check("run: bot answers from a mass-apply site = auto-apply, not spam", tags(21) == {"auto-apply"})
check("run: the auto-apply note names the site", any(n[0] == "21" and "jobright.ai" in n[1] for n in NOTES if isinstance(n, tuple)))
check("run: the same bot answers with no such source = auto-apply too", tags(22) == {"auto-apply"})
check("run: that note names the signs, claims no site",
      any(n[0] == "22" and "applied with a tool" in n[1] and "ai_answer_leak" in n[1] and "jobright" not in n[1]
          for n in NOTES if isinstance(n, tuple)))
check("run: an ordinary applicant from a mass-apply site is clean", passed(23))
check("run: the report lists the retold lines", "weather station records" in pathlib.Path(t.RULE_REPORT_FILE).read_text())

# A match with another applicant is a fake-person sign: it takes the spam tag back from auto-apply.
person(25, "Pat", "Partner", [], phone="+1 312 234 9876")
person(26, "Sam", "Service", ["auto-apply"], email="sam.service@mail.topcandidate.example", phone="+1 646 234 1122")
PEOPLE["22"]["attributes"]["phone"] = "+1 312 234 9876"
t._IDENTITY_INDEX[t.re.sub(r"\D", "", "+1 312 234 9876")[-9:]] = [["22", "dee direct"]]
t._IDENTITY_INDEX[t.re.sub(r"\D", "", "+1 646 234 1122")[-9:]] = [["26", "sam service"]]
t.identity_checks("25", dict(PEOPLE["25"]["attributes"], _id="25"))
check("auto-apply from tool-made signs + a shared phone later = spam tag back", tags(22) == {"spam-suspicious"})
person(27, "Quinn", "Other", [], phone="+1 646 234 1122")
t.identity_checks("27", dict(PEOPLE["27"]["attributes"], _id="27"))
check("auto-apply from an apply-service email is left alone", tags(26) == {"auto-apply"})

# A default author name (what a CV builder or an unset laptop writes) proves nothing about the person.
import datetime as _dt
_old = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=40)
meta = lambda author, creator="Some CV Builder": {"author": author, "creator": creator, "creation_date_dt": _old}
check("verified: a default author name is not a match (old file alone = clean)",
      t.score_tag(meta("NullObject"), []) == "cv-clean" and t.score_tag(meta("Administrator"), []) == "cv-clean")
check("verified: a real author name on an old file still verifies", t.score_tag(meta("Olly Own"), []) == "cv-verified")
check("verified: default author + old file + Word is verified, and the note does not claim an author match",
      t.score_tag(meta("user", "Microsoft Word"), []) == "cv-verified"
      and "author matches" not in t._build_note("cv-verified", dict(meta("user", "Microsoft Word"), producer="", hidden_text_count=0), [], "Olly Own", "2026-11-20T10:00:00+00:00").lower())

# CV memory: the same person comes back with a different work history.
def cv(head, jobs, tail):
    """A CV as lines of text: header lines, job lines, then enough ordinary sentences to count as a CV."""
    return "\n".join(head + jobs + [f"{tail} Kept release {i} on time and explained each change to the people who use it." for i in range(22)])
paras = lambda text: text.replace("\n", "</w:t></w:r></w:p><w:p><w:r><w:t>")
HEAD = ["Nora Nowhere", "Tulsa, OK | nora.nowhere@example.org", "Experience"]
OLD = cv(HEAD, ["QA Engineer at Lanternfish Labs, May 2022 - Present", "Wrote the test plans.",
                "Pelican Freight", "Test Analyst", "07/2019 – 04/2022", "Education",
                "B.S. Mathematics, Sample State University, 2012 - 2016"], "Harbour work.")
check("CV memory: job lines are read in three layouts",
      [j[:2] for j in t.cv_jobs(OLD)] == [[2022, 9999], [2019, 2022], [2012, 2016]]
      and t.cv_jobs(OLD)[0][2] == "QA Engineer at Lanternfish Labs" and t.cv_jobs(OLD)[1][2] == "Pelican Freight | Test Analyst")
check("CV memory: the home town is read from the top", t._cv_place(OLD) == "tulsa, ok")
hc = t.cv_history_check
t.CV_HISTORY_MODE = "tag"
check("CV memory: the first CV is only remembered", hc("40", 1, "2026-10-31T10:00:00Z", OLD) == [] and len(t._CV_HISTORY["40"]) == 1)
check("CV memory: the same file again is nothing", hc("40", 2, "2026-11-05T10:00:00Z", OLD) == [] and len(t._CV_HISTORY["40"]) == 1)
REWORDED = OLD.replace("Wrote the test plans.", "Owned the test plans and halved the flaky checks.").replace("QA Engineer at", "Senior QA Engineer at")
check("CV memory: rewording and a seniority word are nothing", hc("40", 2, "2026-11-10T10:00:00Z", REWORDED) == [])
RETOLD = cv(["Nora Nowhere", "Tulsa, OK | nora.nowhere@example.org", "Work Experience"],
            ["Senior Software Engineer at Lanternfish Labs, May 2022 - Present", "Built the services.",
             "Software Engineer | Pelican Freight | 2019 - 2022", "Education",
             "B.S. Mathematics, Sample State University, 2012 - 2016"], "Harbour work.")
hit = hc("40", 3, "2026-11-26T10:00:00Z", RETOLD)
check("CV memory: another kind of job for the same years is a sign, with before and after",
      len(hit) == 1 and hit[0].startswith("cv_history_changed (since 2026-11-10") and "QA Engineer at Lanternfish Labs" in hit[0]
      and "Senior Software Engineer at Lanternfish Labs" in hit[0] and "Test Analyst" in hit[0])
check("CV memory: it is a fake-person sign, never a tool-made one", "cv_history_changed" not in t.TOOL_MADE_KINDS)
check("CV memory: a re-scan of the same new file gives the same sign again (a re-tag never loses it)",
      hc("40", 3, "2026-11-26T10:00:00Z", RETOLD) == hit and len(t._CV_HISTORY["40"]) == 3)
t.DRY_RUN = True
check("CV memory: a dry run compares but remembers nothing",
      len(hc("40", 4, "2026-12-01T10:00:00Z", RETOLD.replace("Tulsa, OK", "Boise, ID"))) == 0 and len(t._CV_HISTORY["40"]) == 3
      and hc("45", 1, "2026-12-01T10:00:00Z", OLD) == [] and "45" not in t._CV_HISTORY)
t.DRY_RUN = False
hc("41", 1, "2026-10-01T10:00:00Z", OLD.replace("Nora", "Ned"))
GONE = OLD.replace("Nora", "Ned").replace("Pelican Freight", "Quillfeather Bank")
hit = hc("41", 2, "2026-11-01T10:00:00Z", GONE)
check("CV memory: an employer gone from the same years is a sign",
      len(hit) == 1 and "Pelican Freight" in hit[0] and "Quillfeather Bank" in hit[0])
DEV = OLD.replace("Nora", "Nell").replace("QA Engineer at", "Software Engineer at").replace("Test Analyst", "Backend Developer")
hc("42", 1, "2026-10-01T10:00:00Z", DEV)
check("CV memory: a developer who now says machine learning engineer is ordinary tailoring",
      hc("42", 2, "2026-11-01T10:00:00Z", DEV.replace("Software Engineer at", "Machine Learning Engineer at")) == [])
t._OBSERVED.clear()
check("CV memory: a new home town alone is watched, never a sign",
      hc("42", 3, "2026-11-20T10:00:00Z", DEV.replace("Tulsa, OK", "Reno, NV")) == [] and "cv_place_changed" in t._OBSERVED["42"])
check("CV memory: only the last few CVs are kept", len(t._CV_HISTORY["40"]) <= t.CV_HISTORY_KEEP)

# A whole run: watched only by default (nobody tagged), a medium sign once it is switched on.
def returns(cid, first, own_words):
    """A made-up person whose earlier CV is remembered, back with a retold one."""
    person(cid, first, "Watched", [], **{"original-resume": f"cv{cid}"})
    mine = lambda text: (text.replace("Nora Nowhere", f"{first} Watched")
                         .replace("on time and explained each change to the people who use it", own_words))
    t._CV_HISTORY.pop(str(cid), None)
    hc(str(cid), 1, "2026-10-31T10:00:00Z", mine(OLD))
    CVS[f"cv{cid}"] = docx(f"{first} Watched", paras(mine(RETOLD)))
def rerun(mode, only):
    t.CV_HISTORY_MODE = mode
    for c in list(PEOPLE):   # a person's safelist tag makes the scan leave everybody else alone
        mine = set(PEOPLE[c]["attributes"]["tags"]) - {"safelist"}
        PEOPLE[c]["attributes"]["tags"] = sorted(mine if c == str(only) else mine | {"safelist"})
    t._VERDICTS_SEEN.clear(); t._RUN.update(tags={}, final={}, matched=set(), rings=set(), blocklisted=0, matches=0)
    t._CV_CHANGES.clear(); NOTES.clear()
    t.main()
returns(43, "Wren", "moving through the canal locks before the tide turned each evening")
rerun("report", 43)
check("run: a changed work history is listed in the report and tags nobody while it is watched",
      passed(43)
      and "CVs that changed since the person's last application (watched only" in pathlib.Path(t.RULE_REPORT_FILE).read_text()
      and "[43] cv_history_changed" in pathlib.Path(t.RULE_REPORT_FILE).read_text())
check("run: the CV memory is saved", '"43"' in pathlib.Path(t.CV_HISTORY_FILE).read_text())
returns(44, "Wade", "under budget while the orchard crews picked pears beside the railway")
rerun("tag", 44)
check("run: switched on, a changed work history alone = spam-suspicious, with the change in the note",
      tags(44) == {"spam-suspicious"} and any(n[0] == "44" and "cv_history_changed" in n[1] and "QA Engineer" in n[1]
                                              for n in NOTES if isinstance(n, tuple)))
t.CV_HISTORY_MODE = "report"

# Notes a person can read: the verdict and main reason first, one plain line per reason,
# what to do, and the rule names only in the last line.
note = t.flag_note("spam-likely", ["no_linkedin (no LinkedIn link given)",
                                   "address_ring (12 harbor rd: 3 applicants under different names, "
                                   "with Blake Bravo [14], Casey Cove [15])"])
body, last = note.rsplit("\n", 1)
check("note: opens with the verdict and the main reason in plain words",
      note.startswith("🚩 Likely fake: one street address used under several names\n"))
check("note: the heaviest reason is the first line, and names the other people",
      body.split("\n")[1] == "• 12 Harbor Rd is the street address of 3 applicants under different names, "
                              "with Blake Bravo [14], Casey Cove [15].")
check("note: a soft sign reads as a sentence", "• No LinkedIn link on the application." in body)
check("note: says what to do, with the tag names a recruiter sees",
      "What to do: check before contacting." in body and "add the tag Safelist" in body and "add the tag Blocklist" in body)
check("note: an older profile's tag is named as Teamtailor shows it, not by the scan's code",
      t.plain_reason("earlier_flag (same email as their older profile 700, which is tagged spam-likely: wrong author)")
      .endswith("which is tagged Likely fake: wrong author."))
check("note: rule names appear only in the last line",
      last == "(checks: address_ring, no_linkedin)" and "_" not in body)
note = t.flag_note("auto-apply", ["jit_generation (file_date='D:2026', applied='2026', delta=0.2h)",
                                  "tool_made_only (every sign is one an apply tool leaves)"], "jobright.ai")
check("note: an apply-tool note names the site and never calls the person fake",
      "jobright.ai" in note and "created less than an hour before" in note and "fake identity was found" in note
      and "tool_made_only" not in note and "Likely fake" not in note)
check("note: hours read as days",
      t.plain_reason("near_identical_resume (87% the same text as candidate 14, both applied to this job within 72h)")
      == "The CV is 87% the same text as candidate 14, both applied to this job within 3 days.")
check("note: a rule with no plain wording yet still reads as words",
      "• Odd new rule: something." in t.flag_note("spam-suspicious", ["odd_new_rule (something)"]))
check("note: every opening the scan writes is recognised as its own",
      all(t.is_scan_note(t.flag_note(tag, ["no_linkedin (x)"])) for tag in ("spam-likely", "spam-suspicious", "auto-apply"))
      and t.is_scan_note(t._build_note("cv-clean", {"file_type": "pdf"}, [], "Nora Nowhere", ""))
      and t.is_scan_note(t._build_note("cv-verified", {"file_type": "pdf"}, [], "Nora Nowhere", "")))

# One scan note per person: after a new note, the scan's older notes go; a person's notes stay.
STORE, DELETED, NEXT_ID, OWNER = {}, [], [900], {}
def notes_get(path, params=None):
    if path == "/v1/notes":
        rows = STORE.get(str(params["filter[candidate]"]), [])
        page = rows[(params["page[number]"] - 1) * 30:params["page[number]"] * 30]
        return {"data": [{"id": i, "attributes": {"created-at": at, "note": b, "candidate-id": int(OWNER.get(i, params["filter[candidate]"]))}}
                         for i, at, b in page]}
    return fake_get(path, params)
def notes_post(path, payload):
    cid = str(payload["data"]["relationships"]["candidate"]["data"]["id"])
    NEXT_ID[0] += 1
    STORE.setdefault(cid, []).append((str(NEXT_ID[0]), "2026-12-01T09:00:00Z", payload["data"]["attributes"]["note"]))
    return {}
def notes_delete(path):
    DELETED.append(path.rsplit("/", 1)[-1])
    for rows in STORE.values():
        rows[:] = [r for r in rows if r[0] != DELETED[-1]]
t.api_get, t.api_post, t.api_delete = notes_get, notes_post, notes_delete
STORE["50"] = [("1", "2026-11-03T10:00:00Z", "✅ Resume passed automated screening — no suspicious signals found."),
               ("2", "2026-11-03T15:00:00Z", "<p>liked the testing background, asks 140k</p>"),
               ("3", "2026-11-27T10:00:00Z", "🟡 One flag on this one — probably fine, but worth a glance."),
               ("4", "2026-11-30T10:00:00Z", "🚩 Flagged by the applicant identity and answer checks: no_linkedin_link"),
               ("5", "2026-11-30T11:00:00Z", "⛔ Blocklisted (tagged 'blocklist'): unsubscribed from all emails."),
               ("6", "2026-11-30T12:00:00Z", "🚨 a colleague's own warning, not the scan's wording")]
STORE["51"] = [("70", "2026-11-03T10:00:00Z", "🚩 Flagged by the applicant identity checks: x"),
               ("71", "2026-11-04T10:00:00Z", "🚩 Flagged by the applicant identity checks: y"),
               ("72", "2026-11-05T10:00:00Z", "🚩 Flagged by the applicant identity checks: z")]
OWNER.update({"70": 999, "71": 999})   # the list hands back two notes that belong to somebody else
check("notes: a note that belongs to another person is never counted or removed",
      t.clean_notes(["51"], write=True) == (0, 0) and not DELETED)
check("notes: a dry count names the older scan notes and removes nothing",
      t.clean_notes(["50"], write=False) == (1, 2) and not DELETED)
REAL_ADD_NOTE("50", t.flag_note("spam-likely", ["no_linkedin (no LinkedIn link given)"]))
left = [r[0] for r in STORE["50"]]
check("notes: after a new note the scan's older notes are gone", sorted(DELETED) == ["1", "3", "4"])
check("notes: what people wrote and the blocklist record stay", {"2", "5", "6"} <= set(left) and len(left) == 4)
check("notes: the newest scan note is the one kept", t.is_scan_note(STORE["50"][-1][2]) and "Likely fake" in STORE["50"][-1][2])
DELETED.clear()
REAL_ADD_NOTE("50", "⛔ Blocklisted (tagged 'blocklist'): unsubscribed from all emails.")
check("notes: a blocklist record removes nothing", not DELETED)
t.KEEP_ONE_NOTE = False
REAL_ADD_NOTE("50", t.flag_note("spam-suspicious", ["no_linkedin (x)"]))
check("notes: switched off, nothing is ever removed", not DELETED)
t.KEEP_ONE_NOTE = True
check("notes: the one-off clean-up keeps the newest and removes the rest", t.clean_notes(["50"], write=True) == (1, 1)
      and sum(t.is_scan_note(r[2]) for r in STORE["50"]) == 1 and "Possibly fake" in STORE["50"][-1][2])
def boom(path): raise RuntimeError("no delete")
t.api_delete = boom
REAL_ADD_NOTE("50", t.flag_note("spam-likely", ["no_linkedin (x)"]))
check("notes: a failed removal never loses the new note", "Likely fake" in STORE["50"][-1][2])
t.api_get, t.api_delete = fake_get, notes_delete
t.api_post = lambda path, payload: NOTES.append(payload) or {}

# Refresh mode: a re-scan writes the note again even when the tag stays, never for a person's tag.
person(60, "Rory", "Refresh", tags=["spam-likely"]); person(61, "Sage", "Safe", tags=["spam-likely", "safelist"])
t.REFRESH_NOTES = False
check("refresh off: an unchanged tag writes no new note", t._add_tag("60", "spam-likely") is False)
t.REFRESH_NOTES = True
check("refresh on: an unchanged tag gets its note again", t._add_tag("60", "spam-likely") is True)
check("refresh on: a person's safelist tag still stops everything", t._add_tag("61", "spam-likely") is False)
t.REFRESH_NOTES = False

# ── A flag follows the person: what was decided on an older profile of the same email ──
def only(*cids):
    """Run the scan over these people alone (everybody else is put aside and brought back)."""
    saved = dict(PEOPLE)
    for c in list(PEOPLE):
        if c not in {str(x) for x in cids}:
            PEOPLE.pop(c)
    t._VERDICTS_SEEN.clear(); t._RUN.update(tags={}, final={}, matched=set(), rings=set(), blocklisted=0, matches=0, small={})
    t._SAME_PERSON.clear(); t._JOB_INFO.clear(); NOTES.clear()
    t.main()
    for c, p_ in saved.items():
        PEOPLE.setdefault(c, p_)
t.api_get = notes_get
PLAIN_CV = ("Harbour engineer for nine years. I keep the pilot boats' radios and charts in order, wrote the berth "
            "booking pages in Elixir, and taught two apprentices to read a tide gauge without trusting it blindly. "
            "Before that I repaired fishing sonar on the quay and kept the parts ledger for a small chandlery. ") * 3
person(700, "Una", "Older", ["spam-suspicious"], email="una.same@example.org",
       **{"linkedin-url": "https://www.linkedin.com/in/una-example"})
person(701, "Una", "Older", [], email="Una.Same@example.org",
       **{"original-resume": "cv701", "linkedin-url": "https://www.linkedin.com/in/una-example"})
CVS["cv701"] = docx("Una Older", PLAIN_CV)
STORE["700"] = [("800", "2026-10-02T10:00:00Z", "🟡 One flag on this one — probably fine, but worth a glance.\n\n"
                 "⚠️ Wrong author\nResume was authored by \"Somebody Else\", not by the applicant.")]
ef = lambda cid: t.earlier_flag_checks(str(cid), "Una Older", PEOPLE[str(cid)]["attributes"])
t._SAME_PERSON.clear()
check("carry: a flag on an older profile of the same email follows the person",
      ef(701) == ["earlier_flag (same email as their older profile 700, which is tagged spam-suspicious: wrong author)"])
check("carry: a flag never travels from a newer profile back to an older one", ef(700) == [])
check("carry: alone it means possibly fake", it(ef(701)) == "spam-suspicious"
      and it(ef(701) + ["no_linkedin (x)"]) == "spam-suspicious" and it(ef(701) + ["shared_phone (x)"]) == "spam-likely")
check("carry: it is a fake-person sign, never auto-apply", ma("spam-suspicious", ef(701), "jobright.ai") == "spam-suspicious")
STORE["700"] = [("801", "2026-12-01T10:00:00Z", t.flag_note("spam-likely", ["address_ring (9 Sample St is the street address of 3 applicants)", "no_linkedin (x)"]))]
PEOPLE["700"]["attributes"]["tags"] = ["spam-likely"]; t._SAME_PERSON.clear()
check("carry: the reason is read from today's note wording too",
      ef(701) == ["earlier_flag (same email as their older profile 700, which is tagged spam-likely: "
                  "one street address used under several names)"])
STORE["700"] = [("802", "2026-12-01T10:00:00Z", t.flag_note("spam-suspicious", ["earlier_flag (same email as their older profile 699)", "no_linkedin (x)"]))]
t._SAME_PERSON.clear()
check("carry: a flag that was itself only carried is not carried again", ef(701) == [])
STORE["700"] = []; t._SAME_PERSON.clear()
check("carry: an older flag with no note still follows, without a reason",
      ef(701) == ["earlier_flag (same email as their older profile 700, which is tagged spam-likely)"])
FILTER_IGNORED[0] = True; t._SAME_PERSON.clear()
person(699, "Stranger", "Flagged", ["spam-likely"], email="stranger.flagged@example.org")
check("carry: if Teamtailor ignored the email filter, a stranger's flag never comes back",
      [h for h in ef(701) if "699" in h] == [] and "700" in ef(701)[0])
FILTER_IGNORED[0] = False; PEOPLE.pop("699"); t._SAME_PERSON.clear()
PEOPLE["700"]["attributes"]["tags"] = ["cv-clean", "safelist"]
check("carry: a person's safelist on the older profile follows too", ef(701) == ["safelisted_before (same email as their older profile 700)"])
t._SAME_PERSON.clear(); PEOPLE["700"]["attributes"]["tags"] = ["blocklist"]
check("carry: a person's blocklist on the older profile is a strong sign",
      ef(701)[0].startswith("blocklist_match (same email as blocklisted candidate 700") and it(ef(701)) == "spam-likely")
t._SAME_PERSON.clear(); PEOPLE["700"]["attributes"]["tags"] = ["spam-suspicious"]; t.CARRY_FLAGS = False
check("carry: switched off, each profile is judged by itself", ef(701) == [])
t.CARRY_FLAGS = True
# the same person by name and phone, remembered by the scan
person(702, "Ned", "Number", ["spam-likely"], phone="+1 206 555 7788")
person(703, "Ned", "Number", [], email="ned.other@example.org", phone="(206) 555-7788")
t._IDENTITY_INDEX[t._phone_key("+1 206 555 7788")] = [["702", "ned number"], ["703", "ned number"]]
t._SAME_PERSON.clear()
check("carry: the same name and phone counts as the same person",
      t.earlier_flag_checks("703", "Ned Number", PEOPLE["703"]["attributes"])[0].startswith(
          "earlier_flag (same name and phone as their older profile 702"))
t._IDENTITY_INDEX.pop(t._phone_key("+1 206 555 7788")); PEOPLE.pop("702"); PEOPLE.pop("703")
# whole runs
STORE["700"] = [("803", "2026-10-02T10:00:00Z", "🟡 One flag on this one — probably fine, but worth a glance.\n\n⚠️ Wrong author\nx")]
t.add_note = lambda cid, body: NOTES.append((cid, body))
only(700, 701)
check("run: the new profile of a flagged person is tagged possibly fake", tags(701) == {"spam-suspicious"})
check("run: its note names the older profile and why", any(
    n[0] == "701" and "Possibly fake" in n[1] and "older profile 700" in n[1] and "wrong author" in n[1]
    and "(checks: earlier_flag)" in n[1] for n in NOTES if isinstance(n, tuple)))
check("run: the older profile is left as it was", tags(700) == {"spam-suspicious"})
person(704, "Sol", "Cleared", ["safelist"], email="sol.same@example.org")
person(705, "Sol", "Cleared", [], email="sol.same@example.org", **{"original-resume": "cv701"})   # no LinkedIn link either
only(704, 705)
check("run: the new profile of a safelisted person passes, and the note says a person confirmed them",
      passed(705) and any(n[0] == "705" and "confirmed this applicant as real" in n[1]
                                        and "older profile 704" in n[1] and t.is_scan_note(n[1])
                                        for n in NOTES if isinstance(n, tuple)))
for c in ("700", "701", "704", "705"):
    PEOPLE.pop(c)

# ── BUG fixed: the CV's date is compared with THIS application, not with the day the profile was made ──
def _docx_made(author, text, made):
    """The same small Word file, made at the given moment."""
    raw = docx(author, text); buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.namelist():
            data = src.read(item)
            if item == "docProps/core.xml":
                data = data.replace(b"2025-10-01T10:00:00Z", made.encode()).replace(b"2025-10-02T10:00:00Z", made.encode())
            dst.writestr(item, data)
    return buf.getvalue()
person(710, "Rhea", "Returning", [], **{"created-at": "2026-07-23T11:00:00+00:00", "original-resume": "cv710",
                                        "linkedin-url": "https://www.linkedin.com/in/rhea-example"})
APPLIED["710"] = "2026-11-30T09:00:00+00:00"
CVS["cv710"] = _docx_made("Rhea Returning", PLAIN_CV, "2026-11-30T07:00:00Z")
only(710)
check("returning applicant: a CV made the day they applied is seen (it was compared with the profile's first day)",
      "jit_generation" in (t._RULE_HITS.get("710") or {}).get("kinds", []))
check("returning applicant: the note shows the day of this application",
      any(n[0] == "710" and "Nov 30, 2026" in n[1] and "Jul 23" not in n[1] for n in NOTES if isinstance(n, tuple)))
PEOPLE.pop("710"); APPLIED.clear()

# ── Answers that claim our own job post as the applicant's shipped work ──
JOB["body"] = ("<ul><li>It also turns pantry photos into bakery stock reports with AI</li>"
               "<li>You use AI tools like Claude Code, Cursor and Copilot every single day</li>"
               "<li>Fix dropped or duplicated sensor readings at their root cause</li>"
               "<li>Build AI features on the shelf-to-order tool, with a safe fallback for wrong output</li>"
               "<li>Own features from the first product conversation through release and fixes after launch</li></ul>")
QA = "⌖ What is the last AI-powered feature you shipped to real users?"
QB = "⌖ Which AI tools do you use in your daily engineering work?"
def answers_of(cid, rows):
    person(cid, "Ann", "Swer", []); ANSWERS[str(cid)] = rows; t._JOB_INFO.clear()
    return [h for h in t.answer_checks(str(cid), 1) if h.startswith("jd_echo_answer")]
check("answers: our own product claimed as shipped work is caught with no phrase list",
      len(answers_of(720, [("qa", QA, "I shipped a pantry-photo-to-stock-report feature using a speech to text "
                                      "service and an LLM, with a fallback when confidence was low.")])) == 1)
check("answers: naming the tools the post names proves nothing",
      answers_of(721, [("qb", QB, "I use Claude Code, Cursor and Copilot every single day for tests, refactors and reviews.")]) == [])
check("answers: 'what drew you' may quote the post",
      answers_of(722, [("qc", "✪ What drew you to this role?",
                        "The AI work that turns pantry photos into bakery stock reports is what I want to build next.")]) == [])
check("answers: saying they have not done it is honest, not a claim",
      answers_of(723, [("qa", QA, "I have not shipped one yet; turning pantry photos into stock reports with AI is new to me.")]) == [])
check("answers: general AI wording shared with the post is not a claim",
      answers_of(724, [("qa", QA, "An LLM-based clinical report drafting feature on the OpenAI API, with a safe fallback "
                                  "to templates when the model output was wrong or confidence was low.")]) == [])
check("answers: how-we-work wording shared with the post is not a claim",
      answers_of(725, [("qa", QA, "A claims classifier. I owned the feature from the first product conversation through "
                                  "release and the fixes after launch.")]) == [])
check("answers: the post's own coined term claimed as shipped work is caught",
      len(answers_of(726, [("qa", QA, "I shipped an AI\u2011powered shelf\u2011to\u2011order feature with the OpenAI API and RAG.")])) == 1
      and t._post_compounds("<li>our shelf-to-order tool, built end-to-end by a full-stack team</li>") == ["shelf-to-order"])
long_answer = ("I use Copilot for scaffolding and tests, ChatGPT for debugging, and a few other things every day. "
               "The last one I shipped was a shelf-to-order feature for a grocer, with the OpenAI API behind it.")
check("answers: the note quotes the words around the claim, not the start of the answer",
      "shelf-to-order feature for a grocer" in "".join(answers_of(728, [("qa", QA, long_answer)]))
      and "; " not in "".join(answers_of(728, [("qa", QA, long_answer)])))
check("answers: most of a line's product words must come back, not just some",
      answers_of(727, [("qa", QA, "I built a tool that makes monthly stock reports from warehouse photos with GPT-4.")]) == [])
for c in ("720", "721", "722", "723", "724", "725", "726", "727", "728"):
    PEOPLE.pop(c); ANSWERS.pop(c)

# ── Small signs: counted, never tagging by themselves ──
ic = lambda first, last, email: [h.split(" ")[0] for h in t.identity_checks("999", {"first-name": first, "last-name": last, "email": email})]
check("small signs: Outlook mail is watched only", "outlook_mail" in ic("Pat", "Plain", "pat.plain@outlook.com")
      and "outlook_mail" in ic("Pat", "Plain", "pat@hotmail.co.uk") and "outlook_mail" not in ic("Pat", "Plain", "pat@gmail.com")
      and "outlook_mail" in t.OBSERVE_KINDS)
check("small signs: the person's own name with 'dev' glued on is a second inbox",
      "glued_alias_email" in ic("Cal", "Carrow", "cal.carrowdev@gmail.com") and "glued_alias_email" in t.OBSERVE_KINDS)
check("small signs: a surname that ends in 'dev' is a name, not an alias",
      "glued_alias_email" not in ic("Amit", "Sachdev", "amit.sachdev@gmail.com")
      and "glued_alias_email" not in ic("Amit", "Sachdev", "asachdev@gmail.com")
      and "glued_alias_email" not in ic("Pat", "Plain", "webdev@gmail.com"))
check("small signs: digits on the end of an email count whether two or seven",
      "digit_email" in ic("Pat", "Plain", "pat.plain91@gmail.com") and "digit_email" in ic("Pat", "Plain", "p4410077@gmail.com")
      and "digit_email" not in ic("Pat", "Plain", "pat.plain@gmail.com") and "digit_email" not in ic("Pat", "Plain", "pat7@gmail.com"))
check("an email at a service that sends applications for people is tool, not pass",
      "apply_service_domain" in ic("Pat", "Plain", "pat@ourjobflows.example")
      and t.identity_tag(["apply_service_domain (ourjobflows.example)"]) == t.AUTO_APPLY_TAG)
check("small signs: a salary answer is read as a yearly amount",
      (t._yearly_ask("150000"), t._yearly_ask("$128,000 – $251,000"), t._yearly_ask("150k"), t._yearly_ask("165"),
       t._yearly_ask("$13,000 to $16,000 per month"), t._yearly_ask("11000"), t._yearly_ask("$80/hour"), t._yearly_ask("negotiable"))
      == (150000, 128000, 150000, 165000, 156000, 132000, 166400, 0))
CV_TOP = "Gus Gull\ngus@example.org | +1 555 010 9999\nGarland, Texas, US\n\nSummary\n"
t._LAST_PAY["730"], t._LAST_PLACE["730"] = "150000", "Garland"
got = t.cv_small_signs("730", {"state": "MI", "city": "Boyne City"},
                       CV_TOP + "Work Experience\nSenior Software Engineer at Google, May 2025 - Present\nBuilt things.\n")
check("small signs: the CV says one state, the address another",
      any(h == "places_disagree (the CV says Texas; the address is in Michigan)" for h in got))
check("small signs: a famous employer now, with a low ask", any(h.startswith("famous_low_ask (current job at Google") for h in got))
t._LAST_PAY["730"] = "320000"
check("small signs: the same employer with a high ask is nothing",
      not any(h.startswith("famous_low_ask") for h in t.cv_small_signs(
          "730", {"state": "TX"}, CV_TOP + "Senior Software Engineer at Google, May 2025 - Present\n")))
t._LAST_PAY["730"] = "150000"
check("small signs: a famous employer in the past, or a tool in the job title, is nothing",
      not any(h.startswith("famous_low_ask") for h in t.cv_small_signs(
          "730", {"state": "TX"}, CV_TOP + "Senior Software Engineer at Google, May 2019 - June 2022\n"
                                           "Google Cloud Engineer at Smallco, July 2022 - Present\n")))
check("small signs: 'at Amazon Ads' names the employer; 'Google Cloud Engineer' still names a tool",
      any(h.startswith("famous_low_ask (current job at Amazon") for h in t.cv_small_signs(
          "730", {"state": "TX"}, CV_TOP + "Senior Software Engineer at Amazon Ads, May 2025 - Present\n"))
      and not any(h.startswith("famous_low_ask") for h in t.cv_small_signs(
          "730", {"state": "TX"}, CV_TOP + "Google Cloud Engineer | Smallco, July 2022 - Present\n"))
      and any(h.startswith("famous_low_ask (current job at Amazon") for h in t.cv_small_signs(
          "730", {"state": "TX"}, CV_TOP + "Amazon Ads – Software Engineer (AI/ML) WA\nMay 2024 - Present\n")))
LOW_PLACE = "\n\n\nSummary:\nVic Vale\nSenior Software Engineer\nNew York, USA | vic@example.org | +1 555 010 1234\n"
check("small signs: the CV's place line is found below a heading and blank lines",
      any(h == "places_disagree (the CV says New York; the address is in Florida)"
          for h in t.cv_small_signs("730", {"state": "FL", "city": "Delray Beach"}, LOW_PLACE + "Engineer with ten years.\n")))
check("small signs: a state named in the summary's prose is not the CV's place",
      t._state_of_cv("\n\n\nSummary:\nVic Vale\nSenior Software Engineer\n" + "I built billing systems for clients across Texas and "
                     "beyond, working with distributed teams and shipping weekly for six years in a row.\n") == "")
check("small signs: the CV's own place line wins over a job line further down",
      t._state_of_cv("Moe Mills\nSenior Engineer\nHillsboro, MO\nmoe@example.org\n\nExperience\n"
                     "Staff Engineer, Tidewater Systems, Jan 2019 - Present, San Diego, CA\n") == "MO"
      and t._state_of_cv("Moe Mills\n\n\n\n\nExperience\nStaff Engineer, Tidewater Systems, Jan 2019 - Present, San Diego, CA\n") == "")
check("small signs: 'MD' at the start of a name is not Maryland",
      t._state_of_cv("Senior Software Engineer\nMD Rahim Uddin\nmd.rahim@example.org\n") == "")
check("small signs: neighbouring states do not disagree",
      not any(h.startswith("places_disagree") for h in t.cv_small_signs(
          "730", {"state": "NJ"}, "Gus Gull\nNew York, NY\n\nSummary\n")))
check("small signs: counted once per kind of sign",
      t.small_signs(["no_linkedin", "phone_other_state", "cv_echoes_job_post", "jd_echo_answer", "author_mismatch"])
      == ["no LinkedIn link", "phone from another state", "our job post retold as past work"])
check("small signs: by themselves they tag nobody",
      it(["no_linkedin (x)"]) == "" and not ({"outlook_mail", "places_disagree", "famous_low_ask", "glued_alias_email"}
                                             & (t.WEAK_KINDS | t.SOFT_KINDS | t.STRONG_KINDS)))
# ── Good signs: came from LinkedIn with a LinkedIn that is not new, or a photo ──
check("good sign: the LinkedIn source is recognised, look-alikes are not",
      t.came_from_linkedin("linkedin") and t.came_from_linkedin("linkedin.com") and t.came_from_linkedin("ca.linkedin.com")
      and t.came_from_linkedin(t.source_host({"attributes": {"referring-site": "LinkedIn"}}, {}))
      and not t.came_from_linkedin("notlinkedin.com") and not t.came_from_linkedin("jobright.ai") and not t.came_from_linkedin(""))
check("good sign: it switches the small signs off",
      t.small_signs(["no_linkedin", "phone_other_state", "outlook_mail", "from_linkedin"]) == []
      and t.small_signs(["digit_email", "outlook_mail", "has_photo"]) == []
      and len(t.small_signs(["no_linkedin", "phone_other_state", "outlook_mail"])) == 3)
fic = lambda **a: [h.split(" ")[0] for h in t.fake_identity_checks(dict({"first-name": "Lin", "last-name": "Kedin",
                                                                         "email": "lin.kedin@example.org"}, **a))]
check("good sign: a LinkedIn sign-in id counts as having LinkedIn",
      "no_linkedin" in fic() and "no_linkedin" not in fic(**{"linkedin-uid": "AbCdEf1234"})
      and "no_linkedin" not in fic(**{"linkedin-uid": "https://www.linkedin.com/in/lin-kedin"}))
person(740, "Lin", "Kedin", [], email="lin.kedin.work@gmail.com")
person(741, "Lou", "Kedout", [], email="lou.kedout.work@gmail.com")
CAME_FROM["740"] = "LinkedIn"
only(740, 741)
check("run: no LinkedIn link plus a weak sign is possibly fake when they did not come from LinkedIn",
      tags(741) == {"spam-suspicious"})
check("run: the same person who came from LinkedIn is not flagged for it", not (tags(740) & {"spam-suspicious", "spam-likely"}))
person(742, "Lee", "Kedring", [], email="lee.kedring@example.org", phone="+1 212 555 0142")
CAME_FROM["742"] = "LinkedIn"
only(742)
check("run: a strong sign still counts for someone who came from LinkedIn", tags(742) == {"spam-likely"})
for c in ("740", "741", "742"):
    PEOPLE.pop(c); CAME_FROM.pop(c, None)

# ── The line: this many small signs at once on someone who would otherwise pass ──
CV_750 = ("Lighthouse keeper turned engineer. Eleven years on the lamp rota software for a coastal trust, in Erlang, "
          "with a tide table importer and a foghorn scheduler that survived two winters without a restart. ") * 4
CV_751 = ("Quarry weighbridge systems for a decade: ticket printers, axle sensors and the ledger that reconciles each "
          "lorry against the day's blasting plan, written in Pascal and later ported to Go by me alone. ") * 4
CV_752 = ("Ferry timetable planner for nine years. I wrote the crossing solver in OCaml, the crew roster checker, and "
          "the page that tells islanders when the last boat really leaves, storms included. ") * 4
person(750, "Sam", "Fourway", [], email="sam.fourway0412@outlook.com", phone="+1 407 555 2010",
       address="11 Ropewalk Rd, Seattle, WA 98101", **{"original-resume": "cv750"})
person(751, "Tess", "Twoway", [], email="tess.twoway0412@gmail.com", **{"original-resume": "cv751"})
person(752, "Lia", "Linked", [], email="lia.linked0412@outlook.com", phone="+1 407 555 2020",
       address="12 Tannery Row, Seattle, WA 98101", **{"original-resume": "cv752"})
for c, n, cv in ((750, "Sam Fourway", CV_750), (751, "Tess Twoway", CV_751), (752, "Lia Linked", CV_752)):
    CVS[f"cv{c}"] = docx(n, cv)
CAME_FROM["752"] = "LinkedIn"
only(750, 751, 752)
check("line: several small signs at once on someone who would pass = possibly fake", tags(750) == {"spam-suspicious"})
check("line: the note lists the small signs in plain words", any(
    n[0] == "750" and "Possibly fake" in n[1] and "several small signs at once" in n[1]
    and "no LinkedIn link, phone from another state, Outlook or Hotmail email, email ends in a month and a day" in n[1]
    and "(checks: small_signs_add_up)" in n[1] for n in NOTES if isinstance(n, tuple)))
check("line: two small signs still pass", passed(751)
      and t._RULE_HITS["751"]["small"] == 2)
check("line: it is three", t.SMALL_SIGNS_LINE == 3 and t._RULE_HITS["750"]["small"] == 4)
check("line: the same signs on someone who came from LinkedIn still pass", passed(752))
person(754, "Dot", "Dotter", [], email="dot.dotter0412@gmail.com", **{"original-resume": "cv754"})
person(755, "Lin", "Dotlink", [], email="lin.dotlink0412@gmail.com", **{"original-resume": "cv755"})
CVS["cv754"] = docx("Dot Dotter", CV_751.replace("Pascal", "Modula").replace("lorry", "wagon").replace("Quarry", "Gravel pit"))
CVS["cv755"] = docx("Lin Dotlink", CV_752.replace("OCaml", "Haskell").replace("islanders", "villagers").replace("Ferry", "Tram"))
for c in ("754", "755"):
    ANSWERS[c] = [("q1", "⌖ " + Q1, "."), ("q2", "⌖ " + Q2, "n/a"), ("q3", "⌖ What did you last ship?", ".")]
CAME_FROM["755"] = "LinkedIn"
only(754, 755)
check("line: two small signs plus empty role answers = possibly fake, with the sign named in the note",
      tags(754) == {"spam-suspicious"} and t._RULE_HITS["754"]["small"] == 3 and any(
          n[0] == "754" and "no LinkedIn link, email ends in a month and a day, role questions left empty" in n[1]
          for n in NOTES if isinstance(n, tuple)))
check("line: empty role answers do not count for someone who came from LinkedIn", passed(755))
for c in ("754", "755"):
    PEOPLE.pop(c); CAME_FROM.pop(c, None); ANSWERS.pop(c, None)
t.SMALL_SIGNS_LINE = 0
person(753, "Cy", "Counted", [], email="cy.counted0412@outlook.com", phone="+1 407 555 2030",
       address="13 Saltpan Way, Seattle, WA 98101", **{"original-resume": "cv753"})
CVS["cv753"] = docx("Cy Counted", CV_750.replace("Erlang", "Ada").replace("foghorn", "beacon").replace("lamp rota", "buoy log"))
only(753)
check("line: set to 0 it only counts", passed(753) and t._RULE_HITS["753"]["small"] == 4)
t.SMALL_SIGNS_LINE = 3
for c in ("750", "751", "752", "753"):
    PEOPLE.pop(c); CAME_FROM.pop(c, None)

t._RUN.update(final={"1": "cv-clean", "2": "spam-likely", "3": "cv-clean"},
              small={"1": ["a", "b", "c"], "2": ["a"], "3": []})
rep = "\n".join(t._small_signs_report())
check("small signs: the run report shows the spread per tag and who passed with three or more",
      "cv-clean + cv-verified             1     0     0     1" in rep and "[1] 3: a; b; c" in rep
      and "spam-likely + spam-suspicious      0     1" in rep)
t.api_get = fake_get

# ── Tag names: what a recruiter sees in Teamtailor ──
_force, _refresh = t.FORCE_REPROCESS, t.REFRESH_NOTES
t.REFRESH_NOTES = False
person(800, "Nel", "Newname", tags=["english ok"])
t.FORCE_REPROCESS = False
got = [t._add_tag("800", t.SPAM_SUSPICIOUS_TAG)]
check("names: a new flag is written in plain words and other tags are left alone",
      got == [True] and names(800) == {"english ok", "Possibly fake"})
t.FORCE_REPROCESS = True
got = [t._add_tag("800", t.AUTO_APPLY_TAG), names(800), t._add_tag("800", t.CV_NO_RESUME_TAG), names(800)]
check("names: a rescan swaps the scan's tag, one at a time",
      got == [True, {"english ok", "Auto-applied"}, True, {"english ok", "No CV"}])
person(801, "Odd", "Oldname", tags=["spam-likely", "good portfolio"])
person(802, "Pia", "Passed", tags=["cv-clean", "unparseable", "good portfolio"])
person(803, "Quin", "Quiet", tags=["CV-Verified"])
check("names: tags written under the old names still count as scanned",
      all(t.already_processed(PEOPLE[c]) for c in ("801", "802", "803")) and tags(801) == {"spam-likely", "good portfolio"})
got = [t._add_tag("801", t.SPAM_LIKELY_TAG), names(801)]
check("names: a rescan renames an old tag in place, with no new note for the same verdict",
      got == [False, {"Likely fake", "good portfolio"}])
_n = len(PATCHES)
got = [t._add_tag("802", t.CV_CLEAN_TAG), names(802), t._add_tag("803", t.CV_CLEAN_TAG), names(803)]
check("names: someone who passes carries no scan tag (old pass tags come off, a person's tags stay)",
      got == [False, {"good portfolio"}, True, set()])
t._TAG_BEFORE["802"] = t.CV_CLEAN_TAG
_n = len(PATCHES)
check("names: a pass that still passes is not written to again and gets no second note",
      t._add_tag("802", t.CV_CLEAN_TAG) is False and len(PATCHES) == _n)
t._TAG_BEFORE["802"] = t.SPAM_SUSPICIOUS_TAG
person(804, "Rae", "Fresh")
check("names: a first pass, or a pass after a flag, is a new verdict (the note is written)",
      t._add_tag("804", t.CV_CLEAN_TAG) is True and names(804) == set() and not t.already_processed(PEOPLE["804"]))
person(805, "Sol", "Human", tags=["Blocklist", "Likely fake"]); person(806, "Tam", "Human", tags=["Safelist"])
check("names: Blocklist and Safelist protect a person under either spelling",
      t.human_checked(PEOPLE["805"]) and t.human_checked(PEOPLE["806"]) and t._add_tag("805", t.CV_CLEAN_TAG) is False
      and names(805) == {"Blocklist", "Likely fake"})
check("names: every tag the scan writes is short, and fit is never one of them",
      all(len(n.split()) <= 2 for n in t.TAG_NAMES.values()) and not any("fit" in n.lower() for n in t.TAG_NAMES.values()))
t.FORCE_REPROCESS, t.REFRESH_NOTES = _force, _refresh
for c in ("800", "801", "802", "803", "804", "805", "806"):
    PEOPLE.pop(c)

# ── A whole-database run stops at the cap instead of reading everyone again ──
for c, (first, last) in {"810": ("Una", "Umber"), "811": ("Vic", "Vale"), "812": ("Wyn", "Wold"), "813": ("Xan", "Xyst")}.items():
    person(c, first, last, **{"linkedin-url": f"https://www.linkedin.com/in/{first.lower()}-{last.lower()}"})
_job, _all, _cap, _iter = t.JOB_ID, t.SCAN_ALL, t.MAX_NEW_PER_RUN, t.iter_all_candidates
t.JOB_ID, t.SCAN_ALL, t.MAX_NEW_PER_RUN = None, True, 2
t.iter_all_candidates = lambda: (({"id": f"a{c}", "attributes": {}}, PEOPLE[c]) for c in ("810", "811", "812", "813"))
t.main()
check("cap: a whole-database run stops after the cap and touches nobody else",
      [names(c) for c in ("810", "811", "812", "813")] == [{"No CV"}, {"No CV"}, set(), set()]
      and verdict(812) is None and verdict(813) is None)
t.JOB_ID, t.SCAN_ALL, t.MAX_NEW_PER_RUN, t.iter_all_candidates = _job, _all, _cap, _iter
for c in ("810", "811", "812", "813"):
    PEOPLE.pop(c)

# ── Three more small signs (counted; three at once on someone who would pass = possibly fake),
#    and a monthly pay ask, which is read but counts for nothing ──
check("small signs: pay asked per month is read, yearly and hourly asks are not",
      t._monthly_ask("$8,000 per month") and t._monthly_ask("8000-10000") and t._monthly_ask("9k monthly")
      and not t._monthly_ask("$120k") and not t._monthly_ask("$60/hr") and not t._monthly_ask("150,000 a year")
      and not t._monthly_ask("140k, from 2027") and not t._monthly_ask("10k per month, 120k per year")
      and not t._monthly_ask("negotiable") and not t._monthly_ask(""))
check("small signs: an email with nothing of the name in it",
      t._email_without_name("skyforge99@gmail.com", "Ada Marsh") and not t._email_without_name("a.marsh@gmail.com", "Ada Marsh")
      and not t._email_without_name("hello@adamarsh.dev", "Ada Marsh") and not t._email_without_name("zz@gmail.com", "Ada Marsh")
      and not t._email_without_name("skyforge@gmail.com", "Li Wu"))
sis = lambda cid, **a: [h.split(" ")[0] for h in t.small_identity_signs(
    str(cid), dict({"first-name": "Ada", "last-name": "Marsh", "email": "ada.marsh0619@gmail.com"}, **a))]
check("small signs: the email and the LinkedIn link end in different numbers",
      sis(830, **{"linkedin-url": "https://www.linkedin.com/in/ada-marsh92"}) == ["handle_digits_differ"]
      and sis(830, **{"linkedin-url": "https://www.linkedin.com/in/ada-marsh19/"}) == []
      and sis(830, **{"linkedin-url": "https://www.linkedin.com/in/ada-marsh-5b343a31"}) == []
      and sis(830, **{"linkedin-url": "https://www.linkedin.com/in/ada-marshall92"}) == ["handle_digits_differ"]
      and sis(830, **{"linkedin-url": "https://www.linkedin.com/in/ada-marsh"}) == [])
t._LAST_PLACES["830"] = ["Austin, TX", "Portland, Oregon"]
got = t.small_identity_signs("830", {"first-name": "Ada", "last-name": "Marsh", "email": "ada.marsh@gmail.com"})
check("small signs: two applications that name states far apart",
      got == ["earlier_other_place (one application says Texas; another says Oregon)"])
t._LAST_PLACES["830"] = ["Austin, TX", "Austin, Texas"]
same = sis(830, email="ada.marsh@gmail.com")
t._LAST_PLACES["830"] = ["Austin, TX", "Tulsa, OK"]
near = sis(830, email="ada.marsh@gmail.com")
t._LAST_PLACES["830"] = ["Austin, TX"]
one = sis(830, email="ada.marsh@gmail.com", address="4 Mill Lane, Portland, OR 97201")
check("small signs: the same state, a neighbouring state or a single application is not that sign",
      same == [] and near == [] and one == [])
t._LAST_PLACES.pop("830")
check("small signs: the new ones are counted, and two place signs count once",
      t.small_signs(["monthly_ask", "email_without_name", "handle_digits_differ"])
      == ["email and LinkedIn link end in different numbers"]
      and t.small_signs(["places_disagree", "earlier_other_place"]) == ["the places disagree"]
      and not ({"monthly_ask", "email_without_name", "handle_digits_differ", "earlier_other_place"}
               & (t.WEAK_KINDS | t.SOFT_KINDS | t.STRONG_KINDS)))
CV_831 = ("Canal lock engineer for twelve years. I wrote the sluice timing service in Nim, the barge queue board, and "
          "the winter drain-down checklist the whole flight of locks still follows, ice or no ice. ") * 4
CV_832 = ("Observatory dome control for a decade: the shutter interlocks, the weather veto, and the queue that lets "
          "students book the small telescope, written in Fortran and later in Rust by a team of two. ") * 4
person(831, "Quinn", "Harbor", [], email="quinnharbordev0619@gmail.com",
       **{"original-resume": "cv831", "linkedin-url": "https://www.linkedin.com/in/quinn-harbor92"})
person(832, "Rhea", "Tarn", [], email="rhea.tarn0619@gmail.com",
       **{"original-resume": "cv832", "linkedin-url": "https://www.linkedin.com/in/rhea-tarn92"})
CVS["cv831"] = docx("Quinn Harbor", CV_831); CVS["cv832"] = docx("Rhea Tarn", CV_832)
ANSWERS["831"] = [("qp", "✪ What are your salary expectations?", "$9,000 per month")]
ANSWERS["832"] = [("qp", "✪ What are your salary expectations?", "$150,000 a year")]
only(831, 832)
check("line: three of the new small signs at once = possibly fake, each named in the note",
      tags(831) == {"spam-suspicious"} and any(
          n[0] == "831" and "pay asked per month" not in n[1] and "email ends in a month and a day" in n[1]
          and "email looks like a second inbox for applying" in n[1]
          and "email and LinkedIn link end in different numbers" in n[1] for n in NOTES if isinstance(n, tuple))
      and "monthly_ask" in t._RULE_HITS["831"]["kinds"])
check("line: one or two of them still pass", passed(832) and 1 <= t._RULE_HITS["832"]["small"] <= 2)
check("line: the email signs are the three shapes; plain digits and an email unlike the name count for nothing",
      t.small_signs(["digit_email", "email_without_name"]) == []
      and t.small_signs(["job_word_email", "work_alias_email", "glued_alias_email"]) == ["email looks like a second inbox for applying"]
      and t.small_signs(["month_day_email", "forwarding_email", "digit_email"])
      == ["email ends in a month and a day", "email is on a forwarding inbox"]
      and {"digit_email", "email_without_name"} <= t.OBSERVE_KINDS)
for c in ("831", "832"):
    PEOPLE.pop(c); ANSWERS.pop(c)

# ── Role answers that share long phrases with another applicant of the same job ──
QS = "⌖ Tell us about the hardest outage you fixed."
SHARED = ("the replica lag alarm fired at four in the morning and I traced it to a vacuum job that someone had "
          "pinned to the primary during the last migration")
CV_840 = ("Tide mill restorer turned programmer. Nine years on the sluice ledger for a milling cooperative, in Lua, "
          "with a grain moisture logger and a stone-dressing rota nobody has had to fix since. ") * 4
CV_841 = ("Signal box software for eleven years: the lever frame simulator, the token exchange audit and the timetable "
          "diff that tells a signaller what changed overnight, written in Ada and kept by me. ") * 4
CV_842 = ("Glasshouse climate control for eight years. I wrote the vent scheduler in Kotlin, the frost alarm, and the "
          "misting planner that the growers trust more than the forecast. ") * 4
CV_843 = ("Bell foundry tuning software for seven years: the partials analyser in Julia, the lathe cut planner and the "
          "catalogue of every bell we recast, kept accurate by me alone. ") * 4
def four(base):
    """Four made-up applicants: two share a long passage, one writes their own words, and one
    shares the passage but carries a strong sign of their own."""
    rows = ((base, "Ada", "Marsh", CV_840), (base + 1, "Ben", "Quill", CV_841),
            (base + 2, "Cleo", "Fenn", CV_842), (base + 3, "Dov", "Hale", CV_843))
    for c, first, last, cv_ in rows:
        person(c, first, last, [], email=f"{first}.{last}{base}@gmail.com".lower(),
               **{"original-resume": f"cv{c}", "linkedin-url": f"https://www.linkedin.com/in/{first}-{last}-{base}".lower()})
        CVS[f"cv{c}"] = docx(f"{first} {last}", cv_.replace("years", f"years ({base})"))
    ANSWERS[str(base)] = [("qs", QS, f"A weekend one, ticket {base}: " + SHARED + ". We moved it to a replica the same day.")]
    ANSWERS[str(base + 1)] = [("qs", QS, f"Last spring, ticket {base + 1}, " + SHARED + ", so I rewrote the runbook afterwards.")]
    ANSWERS[str(base + 2)] = [("qs", QS, f"Ticket {base + 2}: a certificate expired on the ingest gateway on a holiday and I rotated it by hand from a train.")]
    ANSWERS[str(base + 3)] = [("qs", QS, f"It was ticket {base + 3}, when " + SHARED + ". Nothing more to add.")]
    PEOPLE[str(base + 3)]["attributes"]["phone"] = "+1 212 555 0143"      # a strong sign of its own
    return [base, base + 1, base + 2, base + 3]
def gone(ids):
    for c in ids:
        PEOPLE.pop(str(c)); ANSWERS.pop(str(c))
t._ANSWER_RUNS.clear()
only(*four(840))
check("shared answers: two people who passed and share long phrases are both possibly fake",
      tags(840) == {"spam-suspicious"} and tags(841) == {"spam-suspicious"}
      and "shared_answer_phrases" in t._RULE_HITS["840"]["kinds"] and "shared_answer_phrases" in t._RULE_HITS["841"]["kinds"])
check("shared answers: the note says so in plain words and names the other applicant",
      any(n[0] == "840" and "Possibly fake" in n[1] and "role answers share long phrases with another applicant" in n[1]
          and "candidate 84" in n[1] and "(checks: shared_answer_phrases)" in n[1] for n in NOTES if isinstance(n, tuple)))
check("shared answers: someone with their own words passes, someone already tagged keeps their tag",
      passed(842) and tags(843) == {"spam-likely"})
check("shared answers: the fact is stated on everyone it is true for, tagged or not",
      "Copied or AI text" in facts(840) and "Copied or AI text" in facts(841) and "Copied or AI text" in facts(843)
      and "Copied or AI text" not in facts(842))
store = {str(i): [1, 2, 3, 4, 5] for i in range(900, 912)}
store["950"] = [1, 2, 3, 4, 5, 6]; store["951"] = [6, 7]
t._ANSWER_RUNS["77"] = store
check("shared answers: a phrase many applicants use counts for nothing",
      t._shared_answer_match("950", 77) == ("951", [6]) and t._shared_answer_match("900", 77) == ("", []))
t._remember_answer_runs("960", 78, {"qs": "tell us about the hardest outage you fixed it was a long night indeed"}, {"qs": QS})
check("shared answers: the words of the question itself are never kept",
      not any("hardest outage you fixed" in w for w in t._ANSWER_RUN_WORDS["960"].values())
      and any("a long night indeed" in w for w in t._ANSWER_RUN_WORDS["960"].values()))
person(845, "Eve", "Lund", [], email="eve.lund@gmail.com",
       **{"original-resume": "cv845", "linkedin-url": "https://www.linkedin.com/in/eve-lund"})
CVS["cv845"] = docx("Eve Lund", CV_831.replace("Nim", "Zig").replace("barge", "narrowboat").replace("Canal lock", "Weir"))
ANSWERS["845"] = [("qs", QS, "Mine was similar: a certificate expired on the ingest gateway on a holiday and I rotated it by hand from a train, twice.")]
only(842, 845)
check("shared answers: a later applicant who shares with someone passed on an earlier run flags both",
      tags(845) == {"spam-suspicious"} and tags(842) == {"spam-suspicious"})
gone([840, 841, 842, 843, 845]); t._ANSWER_RUNS["1"] = {}
_n, t.DRY_RUN = len(PATCHES), True
only(*four(850))
t.DRY_RUN = False
check("shared answers: a dry run reports them and writes nothing",
      verdict(850) == "spam-suspicious" and verdict(851) == "spam-suspicious" and passed(852)
      and "shared_answer_phrases" in t._RULE_HITS["850"]["kinds"]
      and len(PATCHES) == _n and tags(850) == set())
gone([850, 851, 852, 853]); t._ANSWER_RUNS["1"] = {}
t.SHARED_RUNS_LINE = 0
only(*four(860))
check("shared answers: set to 0 the check is off", passed(860) and passed(861) and passed(862))
t.SHARED_RUNS_LINE = 5
gone([860, 861, 862, 863])

# ── Fact tags: each sign stated as a plain fact, beside the verdict (never instead of it) ──
check("facts: the kinds found become short plain tags, in a fixed order, each once",
      t.fact_tags(["outlook_mail", "earlier_other_place", "month_day_email", "no_linkedin", "places_disagree", "has_photo"])
      == ["No LinkedIn", "Outlook email", "Odd email", "Places disagree"] and t.fact_tags([]) == []
      and t.fact_tags(["job_word_email", "forwarding_email", "phone_other_state", "empty_role_answers", "ai_answer_leak",
                       "jd_echo_answer", "shared_answer_phrases", "shared_phone", "shared_linkedin", "monthly_ask"])
      == ["Odd email", "Places disagree", "Empty answers", "Copied or AI text", "Shared details"] and len(t.FACT_TAGS) == 9
      and t.fact_tags(["ai_answer_leak"]) == ["Copied or AI text"]
      and all(len(n.split()) <= 4 for n in t.FACT_TAGS) and not any("fake" in n.lower() or "fit" in n.lower() for n in t.FACT_TAGS)
      and not set(n.lower() for n in t.FACT_TAGS) & set(n.lower() for n in t.TAG_NAMES.values()))
person(870, "Gil", "Pike", [], email="gil.pike0412@outlook.com",
       **{"original-resume": "cv870", "linkedin-url": "https://www.linkedin.com/in/gil-pike-0a1b2c172"})
person(871, "Hana", "Reed", ["good portfolio"], email="hana.reed@gmail.com",
       **{"original-resume": "cv871", "linkedin-url": "https://www.linkedin.com/in/hana-reed-0a1b2c444"})
CVS["cv870"] = docx("Gil Pike", CV_831.replace("Nim", "Crystal").replace("barge", "ferry").replace("Canal lock", "Harbour crane"))
CVS["cv871"] = docx("Hana Reed", CV_832.replace("Fortran", "COBOL").replace("telescope", "radio dish").replace("Observatory", "Planetarium"))
only(870, 871)
check("facts: someone who passes carries their facts and no verdict tag",
      passed(870) and facts(870) == {"Outlook email", "Odd email", "Old LinkedIn"})
check("facts: a flagged person carries the verdict and the facts, and a recruiter's own tag stays",
      tags(871) == {"spam-suspicious", "good portfolio"} and facts(871) == {"New LinkedIn"})
person(872, "Ivo", "Sands", ["Outlook email", "good portfolio"])
t._RULE_HITS["872"] = {"tag": "cv-clean", "kinds": ["month_day_email"]}
t._add_tag("872", t.CV_CLEAN_TAG)
check("facts: on a re-check a fact that is no longer true comes off and the new one goes on",
      set(PEOPLE["872"]["attributes"]["tags"]) == {"Odd email", "good portfolio"})
person(873, "Jo", "Vale", ["Safelist", "Outlook email"])
t._RULE_HITS["873"] = {"tag": "cv-clean", "kinds": ["month_day_email"]}
t._add_tag("873", t.CV_CLEAN_TAG); t._set_fact_tags("873")
check("facts: someone a person marked Safelist is never touched",
      set(PEOPLE["873"]["attributes"]["tags"]) == {"Safelist", "Outlook email"})

# ── Odd email: three shapes only (job word, forwarding inbox, month and day on the end) ──
shapes = lambda name, email: [h.split(" ")[0] for h in t.email_shape_facts(email, name)]
check("odd email: plain digits, an email unlike the name and unlike numbers are not the fact",
      t.fact_tags(["digit_email", "email_without_name", "handle_digits_differ"]) == []
      and shapes("Cal Carrow", "cal.carrow77@gmail.com") == [] and shapes("Cal Carrow", "skyforge@gmail.com") == []
      and shapes("Cal Carrow", "cal.carrow1990@gmail.com") == [] and shapes("Cal Carrow", "cal.carrow@gmail.com") == [])
check("odd email: the three shapes are watched only, so they never tag anyone",
      {"job_word_email", "forwarding_email", "month_day_email"} <= t.OBSERVE_KINDS
      and {"job_word_email", "forwarding_email", "month_day_email"} <= t.FACT_TAGS["Odd email"]
      and "job_word_email" in ic("Cal", "Carrow", "cal.carrowdev@gmail.com"))
check("odd email: a job word beside the person's own name or initials, or job words alone",
      shapes("Cal Carrow", "cal.carrowdev@gmail.com") == ["job_word_email"]
      and shapes("Cal Carrow", "cal.carrow.work@outlook.com") == ["job_word_email"]
      and shapes("Cal Carrow", "swe.calcarrow@gmail.com") == ["job_word_email"]
      and shapes("Cal Carrow", "ccdev@gmail.com") == ["job_word_email"]
      and shapes("Calvin Carrow", "calcdev@gmail.com") == ["job_word_email"]
      and shapes("Cal Carrow", "thecoder@gmail.com") == ["job_word_email"]
      and shapes("Cal Carrow", "calcarrowai@outlook.com") == ["job_word_email"])
check("odd email: letters that could be a name are never read as a job word",
      shapes("Amit Sachdev", "asachdev@gmail.com") == [] and shapes("Amit Sachdev", "amit.sachdev@gmail.com") == []
      and shapes("Dev Marsh", "dev.marsh@gmail.com") == [] and shapes("Devlin Marsh", "dev.marsh@gmail.com") == []
      and shapes("Ada Marsh", "ada.dev.marsh@gmail.com") == [] and shapes("Ada Marsh", "sukhdev@gmail.com") == []
      and shapes("Ada Marsh", "adasudev@gmail.com") == [] and shapes("Ai Marsh", "ai.marsh@gmail.com") == []
      and shapes("Ada Marsh", "ada.ai@gmail.com") == [] and shapes("Ada Marsh", "adamarshkai@gmail.com") == []
      and shapes("Ada Workman", "ada.workman@gmail.com") == [] and shapes("Ada Engel", "a.eng@gmail.com") == [])
check("odd email: four digits on the end that read as a month and a day",
      shapes("Cal Carrow", "cal.carrow0412@gmail.com") == ["month_day_email"]
      and shapes("Cal Carrow", "calcarrow1231@outlook.com") == ["month_day_email"]
      and shapes("Cal Carrow", "cal.carrow1332@gmail.com") == [] and shapes("Cal Carrow", "cal.carrow412@gmail.com") == []
      and shapes("Cal Carrow", "cal.carrow20412@gmail.com") == [] and shapes("Cal Carrow", "cal.carrow2004@gmail.com") == [])
check("odd email: a forwarding inbox on a made-up domain, never a real provider, a school or a company",
      shapes("Cal Carrow", "cal.carrow.qzj@plonkyard.com") == ["forwarding_email"]
      and shapes("Cal Carrow", "cal.carrow.qzj@greenbarn.example") == ["forwarding_email"]
      and shapes("Cal Carrow", "cal@ourjobinbox.example") == ["forwarding_email"]
      and shapes("Cal Carrow", "cal.carrow@fastmail.com") == [] and shapes("Cal Carrow", "cal@mail.riverton.edu") == []
      and shapes("Cal Carrow", "cal@carrowstudio.example") == [] and shapes("Sam Lee", "sam.lee@greenbarn.example") == []
      and shapes("Cal Carrow", "cal.carrow@hotmail.co.uk") == [] and shapes("Cal Carrow", "x@blocklist.invalid") == [])
person(874, "Kit", "Moss", ["Possibly fake"])
t._RULE_HITS["874"] = {"tag": "spam-suspicious", "kinds": ["recent_linkedin", "outlook_mail"]}
got = t._add_tag("874", t.SPAM_SUSPICIOUS_TAG)
check("facts: the same verdict again writes no new note, only the facts",
      got is False and names(874) == {"Possibly fake"} and facts(874) == {"New LinkedIn", "Outlook email"})
t.FACT_TAGS_ON = False
person(875, "Lux", "Dunn", [])
t._RULE_HITS["875"] = {"tag": "spam-suspicious", "kinds": ["recent_linkedin", "outlook_mail"]}
t._add_tag("875", t.SPAM_SUSPICIOUS_TAG)
check("facts: switched off, only the verdict is written", set(PEOPLE["875"]["attributes"]["tags"]) == {"Possibly fake"})
t.FACT_TAGS_ON = True
rep = "\n".join(t._fact_tags_report())
check("facts: the run report counts each fact", "Outlook email" in rep and "people with 0, 1, 2, 3, 4, 5+ facts:" in rep)
for c in ("870", "871", "872", "873", "874", "875"):
    PEOPLE.pop(c)
# Shared details: the same phone, LinkedIn link or email as an applicant with another name
CV_880 = CV_840.replace("Lua", "Tcl").replace("grain", "barley").replace("Tide mill", "Windmill")
CV_881 = CV_841.replace("Ada", "Eiffel").replace("signaller", "dispatcher").replace("Signal box", "Tram depot")
CV_882 = CV_842.replace("Kotlin", "Scala").replace("growers", "gardeners").replace("Glasshouse", "Orangery")
for c, first, last, cv_ in ((880, "Mara", "Voss", CV_880), (881, "Nico", "Brandt", CV_881), (882, "Mara", "Voss", CV_882)):
    person(c, first, last, [], email=f"{first}.{last}{c}@gmail.com".lower(),
           **{"original-resume": f"cv{c}", "linkedin-url": "https://www.linkedin.com/in/shared-link-880"})
    CVS[f"cv{c}"] = docx(f"{first} {last}", cv_)
PEOPLE["882"]["attributes"]["linkedin-url"] = "https://www.linkedin.com/in/mara-voss-other"
person(883, "Mara", "Voss", [], email="mara.voss883@gmail.com",
       **{"original-resume": "cv883", "linkedin-url": "https://www.linkedin.com/in/mara-voss-other"})
CVS["cv883"] = docx("Mara Voss", CV_843.replace("Julia", "Octave").replace("bell", "gong").replace("Bell foundry", "Gong works"))
only(880, 881, 882, 883)
check("facts: one LinkedIn link under two names is stated on both, and neither is tagged for it alone",
      "Shared details" in facts(880) and "Shared details" in facts(881) and passed(880) and passed(881))
check("facts: a second profile of the same person is not shared details",
      "Shared details" not in facts(882) and "Shared details" not in facts(883))
for c in ("880", "881", "882", "883"):
    PEOPLE.pop(c)

# ── More tool leftovers in answers (the tool answered from the CV, or left a blank to fill in) ──
leak = lambda text: bool(t.AI_LEAK_RE.search(t._plain(text)))
check("answers: what a tool says when the CV does not hold the answer is a leftover",
      all(leak(x) for x in (
          "TypeScript and React. Version numbers aren’t specified in my background.",
          "The model or API isn’t listed in my background.",
          "I don’t have the specific framework versions listed in my records.",
          "My résumé doesn’t identify a specific AI-powered feature shipped to real users.",
          "My background doesn’t specify which AI tools I use daily.",
          "Python [version], FastAPI [version].",
          "I use assistants such as [confirm your actual tools] for tests.",
          "Built on a realtime API. Before you submit, check two things.")))
check("answers: a person's own plain words are not a leftover",
      not any(leak(x) for x in (
          "Python 3.12 and FastAPI 0.115. I do not remember the exact React minor version.",
          "I have not shipped an AI feature to real users yet.",
          "We used an internal model; I can share details on a call.",
          "TypeScript 5 [strict mode] with React 18.",
          "TypeScript, Node.js and React; versions not specified.",
          "My experience is mostly backend: Go services and Postgres.")))

sys.exit(1 if check.failed else 0)
