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


def fake_get(path, params=None):
    if path.startswith("/v1/candidates/") and path.endswith("/answers"):
        return {"data": [], "included": []}
    if path.startswith("/v1/candidates/") and path.endswith("/uploads"):
        return {"data": []}
    if path.startswith("/v1/candidates/"):
        return {"data": PEOPLE[path.rsplit("/", 1)[-1]]}
    if path.startswith("/v1/jobs/"):
        return {"data": {"attributes": {"title": "Engineer", "body": "", "pitch": ""}}, "included": []}
    if path == "/v1/job-applications":
        if (params or {}).get("page[number]", 1) > 1:
            return {"data": []}
        apps = [{"id": f"a{c}", "attributes": {"created-at": p["attributes"]["created-at"]},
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
t.add_note = lambda cid, body: NOTES.append((cid, body))
t.JOB_ID, t.SCAN_ALL, t.RESET_SINCE, t.DRY_RUN, t.WRITE_NOTES = 1, False, None, False, True


def tags(cid):
    return set(PEOPLE[str(cid)]["attributes"]["tags"])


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
t._IDENTITY_INDEX.clear()
t.main()
check("ring: both cv-verified members are now spam-likely", "spam-likely" in tags(1) and "spam-likely" in tags(2))
check("ring: the cv-clean member is spam-likely", "spam-likely" in tags(3))
check("ring: scan tags replaced, not piled up", "cv-verified" not in tags(1))
check("ring note names the other members", any("Blake Bravo" in str(n) for n in NOTES))
check("safelisted person at the ring address is untouched", tags(8) == {"safelist", "spam-likely"})
check("same family name at one address is not flagged", not (tags(4) | tags(5)) & t.SPAM_TAGS)
check("blocklisted person is untouched", tags(6) == {"blocklist", "spam-likely"})
check("returning phone number of a blocklisted person = spam-likely", "spam-likely" in tags(7))
check("note names the blocklisted person", any("blocklisted candidate 6" in str(n) for n in NOTES))
check("lone address is not flagged", not tags(9) & t.SPAM_TAGS)
report = "\n".join(t.rule_scorecard())
check("report counts the verdicts", "1 on the blocklist, 1 on the safelist" in report)
check("summary line written", "rings 1" in pathlib.Path(t.SUMMARY_FILE).read_text())

# 3. Second run: nothing new, so nothing is written again
before = len(PATCHES)
t._VERDICTS_SEEN.clear(); t._RUN.update(tags={}, rings=set(), blocklisted=0, matches=0)
t.main()
check("second run writes nothing", len(PATCHES) == before)

# 4. Tag ladder
it = t.identity_tag
check("one weak sign alone tags nobody", it(["no_linkedin (x)"]) == "")
check("no LinkedIn never lifts to spam-likely", it(["no_linkedin (x)", "work_alias_email (x)"]) == "spam-suspicious")
check("one medium sign = spam-suspicious", it(["recent_linkedin (x)"]) == "spam-suspicious")
check("two signs = spam-likely", it(["recent_linkedin (x)", "pasted_answer (x)"]) == "spam-likely")
check("a ring is strong", it(["address_ring (x)"]) == "spam-likely")
check("a blocklist match is strong", it(["blocklist_match (x)"]) == "spam-likely")

sys.exit(1 if check.failed else 0)
