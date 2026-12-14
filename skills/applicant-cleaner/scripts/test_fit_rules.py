"""Tests for the applicant fit filter's rules. Made-up people and companies only (public repo).

    python3 -m pytest -q test_fit_rules.py
"""
from datetime import date

import fit_rules as R

ROLE = {"family": "software engineering", "senior": True, "min_years": 4, "full_time": True,
        "client_names": ["Inspecto"], "small_company": True, "outsourcing_out": False,
        "place": {"countries": ["US"], "exclude_states": ["CA"],
                  "exclude_metros": ["new york", "seattle", "boston", "washington dc"]}}
TODAY = date(2026, 12, 1)


def person(title="Senior Software Engineer", company="Smallco", based="Austin, TX", years=8, availability="Full time",
           rejected="", roles=None, **more):
    return {"title": title, "company": company, "years": years, "place": R.read_place(based),
            "availability": availability, "rejected_before": rejected, "roles": roles or [], **more}


def role(title, company, start, end=(2026, 12)):
    return {"title": title, "company": company, "start": start, "end": end}


# ── the current job ───────────────────────────────────────────────────────────────────────────

def test_teamtailor_style_line():
    j = R.current_job("Jo Doe\nWork Experience\nSoftware Engineer at Bigbox, August 2025 - Present\nDid things.\n"
                      "Data Engineer at Other, March 2020 - July 2023")
    assert (j["title"], j["company"]) == ("Software Engineer", "Bigbox")


def test_title_and_company_on_lines_above_the_dates():
    j = R.current_job("EXPERIENCE\nAcme Robotics\nSenior Backend Engineer\nJan 2022 – Present\n• Built things.")
    assert (j["title"], j["company"]) == ("Senior Backend Engineer", "Acme Robotics")


def test_pipe_line():
    j = R.current_job("Widgetly | Co-founder & Chief Technology Officer | 2023 - Present")
    assert j["title"].startswith("Co-founder") and j["company"] == "Widgetly"


def test_spaced_header_skills_and_places_are_never_the_company():
    cv = ("Jo Doe\nE X PE RI ENCE\nSenior Software Engineer\nBigbox\nRemote, San Francisco, CA\n"
          "Jun 2023 - Present\n• Shipped things.\nSkills\nGit, Docker, AWS,")
    j = R.current_job(cv)
    assert j["title"] == "Senior Software Engineer" and j["company"] == "Bigbox"


def test_skills_list_line_is_skipped():
    cv = "Experience\nStaff Engineer\nPython, Go, Kafka,\nMegaco\n2021 - Present"
    j = R.current_job(cv)
    assert j["title"] == "Staff Engineer" and j["company"] == "Megaco"


def test_education_with_open_dates_is_not_a_job():
    j = R.current_job("Education\nState University, B.S. Computer Science 2023 - Present")
    assert j == {"title": "", "company": "", "line": ""}


def test_no_cv_is_nothing():
    assert R.current_job("")["title"] == ""


def test_years_from_first_job_skip_school():
    cv = ("Senior Engineer at A, Jan 2022 - Present\nEngineer at B, 2018 - 2021\n"
          "B.S. at State University, 2012 - 2016")
    assert R.years_worked(cv, TODAY) == 8
    assert R.years_worked("Engineer at A, 2024 - Present", TODAY) is None     # one job: too little to judge


# ── place, from the answer only ───────────────────────────────────────────────────────────────

def test_places():
    assert R.read_place("Austin, Texas")["state"] == "TX"
    assert R.read_place("Lincolnton, NC, USA")["state"] == "NC"
    assert R.read_place("San Jose, CA")["state"] == "CA"
    assert R.read_place("Austin")["state"] == "TX"
    assert R.read_place("new york city, new york")["metro"] == "new york"
    assert R.read_place("New York")["metro"] == "new york"
    assert R.read_place("Albany, New York")["metro"] is None
    assert R.read_place("Seattle, WA")["metro"] == "seattle"
    assert R.read_place("Minsk, Belarus")["country"] == "BY"
    assert R.read_place("Santo Domingo, Dominican Republic")["country"] == "DO"
    assert R.read_place("Bangalore, India")["country"] == "IN"
    assert R.read_place("Fairfield")["country"] is None
    assert R.read_place("")["country"] is None


def test_place_rule():
    rule = ROLE["place"]
    assert R.place_reason(R.read_place("Austin, TX"), rule) is None
    assert "state" in R.place_reason(R.read_place("Los Angeles"), rule)
    assert "metro" in R.place_reason(R.read_place("Brooklyn, NY"), rule)
    assert "outside this role's market" in R.place_reason(R.read_place("Bangalore, India"), rule)
    assert R.place_reason(R.read_place("Fairfield"), rule) is None             # cannot tell: stays


# ── availability ──────────────────────────────────────────────────────────────────────────────

def test_availability():
    assert R.availability_reason("Full time", True) is None
    assert R.availability_reason("Open to full-time or part-time", True) is None
    assert R.availability_reason("Part-time only, 20 hours a week", True)
    assert R.availability_reason("Hourly contract", True)
    assert R.availability_reason("Only interested in leadership roles", True)
    assert R.availability_reason("Part-time only", False) is None              # the role is part time
    assert R.availability_reason("", True) is None


# ── the whole judgment ────────────────────────────────────────────────────────────────────────

def test_a_good_fit_stays():
    assert R.judge(person(), ROLE) == []


def test_each_rule():
    """Each rule fires on its own. A fixed reason is enough alone; a flexible one needs a second one with it."""
    def fixed(p):
        return R.assess(p, ROLE)[0]

    def flexible(p):
        return R.assess(p, ROLE)[1]

    assert any("client" in r for r in fixed(person(company="Inspecto")))
    assert any("state" in r for r in fixed(person(based="Oakland, CA")))
    assert any("hourly" in r for r in fixed(person(availability="hourly only")))
    assert R.assess(person(rejected="turned down at Screening for this client"), ROLE) == ([], [])  # never a reason
    assert any("founder" in r for r in flexible(person(title="Founder & Engineer", company="Myshop")))
    assert any("staffing" in r for r in flexible(person(company="Acme Staffing")))
    assert any("too senior" in r for r in flexible(person(title="Director of Engineering")))
    assert any("too junior" in r for r in flexible(person(title="Junior Developer")))
    assert any("years" in r for r in flexible(person(years=2)))
    # One fixed reason alone: out. One flexible reason alone: stays for tiering.
    assert R.judge(person(based="Oakland, CA"), ROLE)
    assert R.judge(person(years=2), ROLE) == []
    assert R.judge(person(title="Director of Engineering"), ROLE) == []


def test_founder_only_now_and_only_when_the_brief_doesnt_want_founders():
    founder = person(title="Co-founder", company="Tinyapps Studio")
    assert any("founder" in r for r in R.assess(founder, ROLE)[1])
    assert R.judge(founder, ROLE) == []                             # a founder with a steady record stays
    assert R.assess(founder, dict(ROLE, founder_ok=True))[1] == []
    hops = [role("Engineer", n, (2022 + i, 1), (2022 + i, 12)) for i, n in enumerate(["Aco", "Bco", "Cco", "Dco"])]
    shaky = dict(founder, roles_5y=hops)
    reasons = R.judge(shaky, ROLE)                                  # founder AND job changes: out, both listed
    assert any("founder" in r for r in reasons) and any("4 employers" in r for r in reasons)
    past = person(title="Senior Software Engineer", company="Smallco",
                  roles=[role("Senior Software Engineer", "Smallco", (2024, 1)),
                         role("Founder", "Tinyapps Studio", (2020, 1), (2023, 12))])
    assert R.assess(past, ROLE) == ([], [])                         # a past founder with a regular job now


def test_product_owner_is_not_a_founder_and_unknown_things_never_remove():
    assert not any("founder" in r for r in R.judge(person(title="Technical Product Owner"), ROLE))
    assert R.judge(person(title="", company="", based="", years=None, availability=""), ROLE) == []


def test_outsourcing_only_when_the_role_says_so():
    facts = {"devhouse": {"kind": "IT outsourcing firm", "size": "mid-size"}}
    assert R.assess(person(company="DevHouse"), ROLE, facts)[1] == []
    assert R.assess(person(company="DevHouse"), dict(ROLE, outsourcing_out=True), facts)[1]
    assert R.judge(person(company="DevHouse", years=2), dict(ROLE, outsourcing_out=True), facts)


def test_company_list_facts_win_and_big_headcount_is_enterprise():
    assert R.company_size("Tinyco, Inc.", {"tinyco": {"size": "startup"}})[0] == "startup"
    assert R.company_size("Hugeco", {"hugeco": {"headcount": "10001+"}})[0] == "enterprise"
    assert R.company_size("Unknownco", {}) == ("", "", "")
    assert not R.judge(person(company="Amazon"), dict(ROLE, small_company=False))


def test_note_says_why_and_how_to_undo():
    n = R.note_text(["works at a big company (Bigco)"], "Senior Engineer | Remote")
    assert n.startswith(R.NOTE_OPENER + " (Senior Engineer | Remote): works at a big company (Bigco).")
    assert "no AI" in n and "this application only" in n and "tag" not in n


def test_decorated_header_and_glued_header_and_at_with_place():
    j = R.current_job("\u25c6 E X P E R I E N C E \u25c6\nSenior Software Engineer @ Bigbox | Remote\nMar 2023 - Present")
    assert (j["title"], j["company"]) == ("Senior Software Engineer", "Bigbox")
    j = R.current_job("PROFESSIONAL EXPERIENCE Member of Technical Staff at Labco, May 2024 - Present")
    assert (j["title"], j["company"]) == ("Member of Technical Staff", "Labco")


def test_fragments_are_never_the_company():
    for frag in ("systems.", "responsiveness.", "Date", "TIMEFRAME", "Texas, USA"):
        assert R._junk(frag), frag


def test_suburbs_and_cv_header_fill_in():
    assert R.read_place("Torrance")["state"] == "CA"
    assert R.read_place("San Bruno, CA")["state"] == "CA"
    assert R.read_place("Normandy Park, WA")["metro"] == "seattle"
    assert R.read_place("Tysons, VA")["metro"] == "washington dc"
    assert R.read_place("Parsippany, NJ")["metro"] == "new york"
    p = R.place_of("United States", "Jo Doe\nSan Bruno, CA | jo@example.com\nSummary")
    assert p["state"] is None and R.place_reason(p, ROLE["place"]) is None   # the CV never decides place
    p = R.place_of("Austin, TX", "Jo Doe\nSan Bruno, CA")
    assert p["state"] == "TX"                                      # the answer wins


def test_soft_cases_stay_for_tiering():
    """Big company and working for themselves are soft reds in tiering, never a sure No here."""
    for company in ("Amazon Web Services", "Self-employed", "Independent Projects", "JoBuildsApps.com"):
        assert R.judge(person(company=company), ROLE) == [], company
    assert R.judge(person(title="Freelance Software Engineer", company="Freelance"), ROLE) == []


def test_teamtailor_summary_names_the_current_job():
    html = ("<p>Current role: Senior Full Stack Engineer \u00b7 Gridco, February 2022 \u2013 Present, enterprise apps</p>"
            "<p>Recent experience: Engineer \u00b7 Bigbox, 2020 \u2013 2021</p>")
    j = R.current_from_summary(html)
    assert (j["title"], j["company"]) == ("Senior Full Stack Engineer", "Gridco")
    assert R.current_from_summary("<p>Strong engineer, great call.</p>")["title"] == ""   # a recruiter's summary: not used
    assert R.current_from_summary("")["title"] == ""


def test_the_only_write_is_one_comment_on_the_application():
    import fit_role

    class FakeTT:
        posted, notes = [], [{"attributes": {"job-application-id": 77, "note": R.NOTE_OPENER + ": x"}}]

        def _get_current_user_id(self):
            return "5"

        def api_post(self, path, payload):
            self.posted.append((path, payload))

        def api_get(self, path, params=None):
            return {"data": self.notes}

        def _note_text(self, body):
            return body or ""

    t = FakeTT()
    fit_role.comment_on_application(t, "11", "88", "why")
    path, body = t.posted[0]
    rel = body["data"]["relationships"]
    assert path == "/v1/notes" and rel["job-application"]["data"] == {"type": "job-applications", "id": 88}
    assert rel["candidate"]["data"]["id"] == 11 and "rating" not in body["data"]["attributes"]
    assert fit_role.has_comment(t, "11", "77") and not fit_role.has_comment(t, "11", "88")


def test_dry_run_reads_in_parallel_keeps_order_and_shows_progress(tmp_path, monkeypatch, capsys):
    """A whole dry run against a made-up job: several readers at once, rows in the job's order,
    a progress line every 25, nothing written, no CV file opened when Teamtailor's summary has the job."""
    import sys
    import types
    import fit_role
    people = []
    for i in range(30):
        title = "Marketing Manager" if i % 3 == 0 else "Senior Software Engineer"
        people.append(({"id": str(1000 + i), "attributes": {"created-at": f"2026-11-{(i % 28) + 1:02d}"}},
                       {"id": str(500 + i), "attributes": {
                           "resume-summary": f"<p>Current role: {title} · Smallco, March 2020 – Present</p>",
                           "resume": "https://files.example/cv.pdf", "tags": []}}))
    calls = {"download": 0}
    fake = types.SimpleNamespace(
        rate_limiter=types.SimpleNamespace(wait=lambda: None),
        api_get=lambda path, params=None: (
            {"data": {"attributes": {"title": "Senior Software Engineer"}}} if path.startswith("/v1/jobs/")
            else {"data": [], "included": []}),
        iter_job_applications=lambda job_id: iter(people),
        _tag_codes=lambda raw: set(),
        _answer_text=lambda a: "",
        download_url=lambda url: calls.__setitem__("download", calls["download"] + 1) or None,
    )
    monkeypatch.setitem(sys.modules, "teamtailor_flag", fake)
    monkeypatch.setattr(fit_role, "preflight", lambda: "")
    monkeypatch.setenv("SPAM_SCAN_STATE", str(tmp_path / "state"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["fit_role.py", "12345"])
    assert fit_role.main() == 0
    out = capsys.readouterr().out
    assert "PROGRESS 25 of 30 read" in out and "PROGRESS 30 of 30 read" in out
    assert "sure no 10" in out
    # Smallco isn't in the company list and its name says nothing, so each CV is opened once to place it.
    assert calls["download"] == 30
    rows = (tmp_path / "fit_12345.csv").read_text(encoding="utf-8-sig").splitlines()[1:]
    ids = [r.split(",")[0] for r in rows]
    assert ids == [c["id"] for _, c in sorted(people, key=lambda p: p[0]["attributes"]["created-at"], reverse=True)]


def test_reason_tags_group_reasons_into_three_kinds():
    us = {"countries": ["US"], "exclude_states": ["CA"], "exclude_metros": ["new york"]}
    assert R.reason_tags([]) == []
    assert R.reason_tags(["lives in a state this client cannot hire in (Los Angeles, CA)"], us) == ["cleaner: location"]
    assert R.reason_tags(["lives in a metro area this role leaves out (Brooklyn)"], us) == ["cleaner: location"]
    assert R.reason_tags(["lives outside this role's market (Pune)"], us) == ["cleaner: outside US"]
    assert R.reason_tags(["lives outside this role's market (Pune)"], {"market": ["LATAM"]}) == ["cleaner: outside LATAM"]
    assert R.reason_tags(["lives outside this role's market (Pune)"], {"countries": ["US", "CA"]}) == \
        ["cleaner: outside market"]
    assert R.reason_tags(["too junior for a senior seat (Junior Developer)",
                          "about 2 years of work on the CV; this seat needs 5+"], us) == ["cleaner: other"]


def test_tags_only_write_keeps_existing_tags_and_writes_no_comment(tmp_path, monkeypatch, capsys):
    """--write --tags-only --ids: reason tags on the listed people only, their other tags kept, no comment."""
    import sys
    import types
    import fit_role
    people = [({"id": str(1000 + i), "attributes": {"created-at": f"2026-11-0{i + 1}"}},
               {"id": str(500 + i), "attributes": {
                   "resume-summary": "<p>Current role: Marketing Manager · Smallco, March 2020 – Present</p>",
                   "tags": ["auto-applied"]}}) for i in range(3)]
    patches, posts = [], []
    fake = types.SimpleNamespace(
        rate_limiter=types.SimpleNamespace(wait=lambda: None),
        api_get=lambda path, params=None: (
            {"data": {"attributes": {"title": "Senior Software Engineer"}}} if path.startswith("/v1/jobs/")
            else {"data": [], "included": []}),
        api_patch=lambda path, payload: patches.append((path, payload)),
        api_post=lambda path, payload: posts.append(path),
        iter_job_applications=lambda job_id: iter(people),
        _tag_codes=lambda raw: set(),
        _tags_as_list=lambda raw: list(raw or []),
        _answer_text=lambda a: "",
    )
    monkeypatch.setitem(sys.modules, "teamtailor_flag", fake)
    monkeypatch.setattr(fit_role, "preflight", lambda: "")
    monkeypatch.setenv("SPAM_SCAN_STATE", str(tmp_path / "state"))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ids.json").write_text('["500", "502"]')
    monkeypatch.setattr(sys, "argv", ["fit_role.py", "12345", "--write", "--tags-only", "--ids", "ids.json"])
    assert fit_role.main() == 0
    assert posts == []
    assert [p for p, _ in patches] == ["/v1/candidates/502", "/v1/candidates/500"]
    assert patches[0][1]["data"]["attributes"]["tags"] == ["auto-applied", "cleaner: other"]
    assert "people tagged 2" in capsys.readouterr().out


# ── a sure No only: the newer rules ───────────────────────────────────────────────────────────

MX = {"family": "product", "full_time": True, "place": {"market": ["MX"]}, "english_needed": True,
      "environment": ["software"], "pay": {"min": 2000, "max": 3000, "currency": "USD", "period": "month"}}
NOW = date(2026, 12, 1)


def test_jobs_from_the_summary_and_the_last_four_years():
    html = ("<p>Current role: Product Specialist \u00b7 Gridco, February 2025 \u2013 Present, support tools</p>"
            "<p>Recent experience: Store Manager \u00b7 Shopmart, 2018 \u2013 2025</p>")
    roles = R.roles_from_summary(html, NOW)
    assert [(r["title"], r["start"]) for r in roles] == [("Product Specialist", (2025, 2)), ("Store Manager", (2018, 1))]
    assert len(R.recent_roles(roles, today=NOW)) == 2
    only_new = R.roles_from_summary("<p>Current role: Analyst \u00b7 Newco, March 2024 \u2013 Present</p>", NOW)
    assert R.recent_roles(only_new, today=NOW) == []          # the four years aren't covered: cannot be sure


def test_line_of_work_only_when_every_recent_job_is_another_profession():
    nurse = [role("Registered Nurse", "City Clinic", (2019, 1))]
    assert R.line_of_work_reason(nurse, {"product"})
    switch = [role("Product Analyst", "Gridco", (2025, 6)), role("Accountant", "Ledgerly", (2018, 1), (2025, 5))]
    assert R.line_of_work_reason(switch, {"product"}) is None   # a recent switch stays
    both = [role("Accountant", "Ledgerly", (2020, 1)), role("Product Owner", "Gridco", (2024, 1))]
    assert R.line_of_work_reason(both, {"product"}) is None     # two jobs at once, one is the work
    assert R.line_of_work_reason([], {"product"}) is None
    # A title the cleaner has no name for, or a generic one, is still another profession when it isn't the role's work.
    assert "operations" in R.line_of_work_reason([role("Operations Analyst", "Shipco", (2019, 1))], {"product"})
    assert R.line_of_work_reason([role("Marketing Manager", "Shipco", (2019, 1))], {"product"})
    assert R.line_of_work_reason([role("Marketing and Growth", "Shipco", (2019, 1))], {"product"})
    assert R.judge(person(title="Marketing Manager", based="Puebla, Mexico", roles=[]), MX) == []   # no dated jobs
    # It is a fixed reason: one is enough.
    p = person(title="Registered Nurse", company="City Clinic", based="Puebla, Mexico", roles=nurse)
    assert R.assess(p, MX)[0] and R.judge(p, MX)


def test_one_other_line_of_work_the_same_for_every_role():
    """No list per role: out only when every recent title sits in the SAME other line of work."""
    fam = {"product", "support"}
    testers = [role("Performance Test Engineer", "Testly", (2023, 1)),
               role("Automation Test Engineer", "Checkco", (2019, 1), (2022, 12))]
    reason = R.line_of_work_reason(testers, fam)
    assert reason and "another line of work" in reason
    # Side words after a comma don't make an engineer a product person.
    eng = [role("Software Engineer, Product Operations", "Gridco", (2024, 1)),
           role("Graduate Engineer, Program & Operations", "Shipco", (2021, 6), (2023, 12))]
    assert R.line_of_work_reason(eng, fam)
    # A path into the role in the main part of the title keeps them.
    assert R.line_of_work_reason([role("Support Escalation Engineer", "Helpco", (2019, 1))], fam) is None
    # One job in the role's own line of work in the last 4 years keeps them.
    mixed = [role("Product Specialist, Engineering Tools", "Gridco", (2024, 1)),
             role("Cloud Engineer, Program Delivery", "Shipco", (2019, 1), (2023, 12))]
    assert R.line_of_work_reason(mixed, fam) is None
    # Other jobs in DIFFERENT lines of work: no single other career, tiering judges them.
    scattered = [role("Marketing Manager", "Adco", (2024, 1)), role("Accountant", "Ledgerly", (2019, 1), (2023, 12))]
    assert R.line_of_work_reason(scattered, fam) is None
    translator = [role("Translator", "Wordco", (2019, 1))]
    assert "translation" in R.line_of_work_reason(translator, fam)
    assert R.main_part("Graduate Engineer, Program & Operations") == "Graduate Engineer"
    assert R.main_part("Product Analyst - Payments") == "Product Analyst"
    # The same title fits an engineering role: the rule follows the role's own kind of work.
    assert R.line_of_work_reason(testers, {"software engineering", "qa"}) is None
    assert R.reasons_from_note(R.note_text([reason, "lives outside this role's market (Lima, Peru)"],
                                           "Product Specialist")) == [reason, "lives outside this role's market (Lima, Peru)"]


def test_nearby_but_outside_the_market_must_be_perfect():
    facts = {"gridco": {"kind": "software"}, "shipco": {"kind": "saas"}, "bridgeworks": {"kind": "it consulting"},
             "corner bank": {"kind": "banking"}}
    clean = [role("Product Specialist", "Gridco", (2022, 1))]
    five = clean + [role("Product Analyst", "Shipco", (2020, 1), (2021, 12))]
    perfect = person(title="Product Specialist", company="Gridco", based="San Jose, Costa Rica", roles=clean,
                     roles_5y=five, availability="Full time", english="9/10", pay="2800 USD per month")
    assert R.judge(perfect, MX, facts) == []                                 # a perfect nearby fit goes to tiering
    assert R.assess(perfect, MX, facts)[1] == ["lives in San Jose, Costa Rica, near but outside the market"]

    def signs(**change):
        r = R.judge({**perfect, **change}, MX, facts)
        return [x for x in r if x.startswith("nearby but not perfect")]

    assert "part-time, hourly or freelance work only" in signs(availability="Part time")[0]
    assert signs(availability="Full time or part time") == []               # open to full-time too: no sign
    assert signs(availability="Both") == []
    assert signs(availability="Full-time, part-time or freelance") == []
    assert R.availability_reason("Both", True) is None
    assert R.availability_reason("Full time and part time", True) is None
    assert "freelance or contract" in signs(roles=clean + [role("Freelance Product Consultant", "Self-employed",
                                                                 (2021, 1), (2023, 6))])[0]
    assert "consultancy" in signs(company="Bridgeworks", roles=[role("Product Specialist", "Bridgeworks", (2022, 1))])[0]
    bank = R.judge({**perfect, "company": "Corner Bank", "roles": [role("Product Specialist", "Corner Bank", (2022, 1))]},
                   MX, facts)                         # the general rule names the bank; nearby adds the second reason
    assert any("outside this role's industry" in r for r in bank) and any("near but outside" in r for r in bank)
    mixed = {"roles": clean + [role("Product Specialist", "Corner Bank", (2021, 1), (2022, 6))]}
    assert "an employer outside this role's industry or setting (Corner Bank)" in signs(**mixed)[0]  # one bank: a sign
    assert R.reasons_from_note(R.note_text(R.judge({**perfect, **mixed}, MX, facts), "Product Specialist"))
    assert "English 8/10" in signs(english="8/10")[0]
    assert "above this role's range" in signs(pay="3200 USD per month")[0]
    hops = [role("Product Specialist", n, (2021 + i, 1), (2021 + i, 12)) for i, n in
            enumerate(["Gridco", "Shipco", "Appco", "Helpco", "Testly"])]
    assert any("5 employers in the last 5 years" in r for r in R.judge({**perfect, "roles_5y": hops}, MX, facts))
    # An unknown employer, an unreadable rating or an open pay answer is never a sign.
    assert signs(company="Mysteryco", roles=[role("Product Specialist", "Mysteryco", (2022, 1))], english="good",
                 pay="negotiable") == []
    # The same person in the market isn't judged this way.
    assert R.judge({**perfect, "place": R.read_place("Puebla, Mexico"), "english": "8/10"}, MX, facts) == []
    # The reason reads back from the comment as one reason.
    r = R.judge({**perfect, "english": "8/10", "availability": "Part time"}, MX, facts)
    assert R.reasons_from_note(R.note_text(r, "Product Specialist")) == r


def test_availability_reads_underscores_and_the_open_to_field_first():
    assert R.availability_from(None, "full_time and part_time") == "full time and part time"
    assert R.availability_reason("full_time and part_time", True) is None
    assert R.availability_reason("part_time", True)                         # part-time only, written with _
    assert R.availability_reason("Freelance", True)
    # The "Open to" field wins over the answer when it is filled.
    assert R.availability_from(["Full-time", "Part-time"], "part_time") == "Full-time, Part-time"
    assert R.availability_reason(R.availability_from(["Full-time", "Part-time"], "part_time"), True) is None
    assert R.availability_reason(R.availability_from(["Part-time"], "full_time"), True)
    assert R.availability_from([], "full_time") == "full time"              # empty field: the answer counts
    near = {**MX, "place": {"market": ["MX"], "nearby": ["US"]}}
    p = person(title="Product Specialist", company="Mysteryco", based="Austin, TX", english="10/10",
               availability=R.availability_from(None, "full_time and part_time"),
               roles=[role("Product Specialist", "Mysteryco", (2021, 1))])
    assert R.judge(p, near) == []
    p_only = {**p, "availability": "part_time"}
    assert any("part-time, hourly or freelance work only" in r for r in R.judge(p_only, near))


def test_open_to_reads_the_custom_field():
    import types
    import fit_role
    resp = {"data": {"id": "7"}, "included": [
        {"type": "custom-fields", "id": "89636", "attributes": {"api-name": "open-to"}},
        {"type": "custom-fields", "id": "1774", "attributes": {"api-name": "years-of-experience"}},
        {"type": "custom-field-values", "id": "1", "attributes": {"value": 11},
         "relationships": {"custom-field": {"data": {"id": "1774"}}}},
        {"type": "custom-field-values", "id": "2", "attributes": {"value": ["Full-time", "Part-time"]},
         "relationships": {"custom-field": {"data": {"id": "89636"}}}}]}
    t = types.SimpleNamespace(api_get=lambda path, params=None: resp)
    assert fit_role.open_to(t, "7") == ["Full-time", "Part-time"]
    assert fit_role.open_to(types.SimpleNamespace(api_get=lambda path, params=None: {"data": [], "included": []}), "7") == []


def test_environment_target_comes_from_the_brief():
    """A sure No only when EVERY recent employer is outside the industry or setting THIS role's brief asks for.
    No kind of company is out for every role: the target is the role's own."""
    facts = {"shopmart": {"kind": "grocery retail"}, "ledgerly": {"kind": "accounting firm"},
             "gridco": {"kind": "SaaS", "size": "startup"}, "bizadvise": {"kind": "management consulting"},
             "codeworks": {"kind": "IT consultancy"}, "erpify": {"kind": "consulting firm (ERP implementation)"},
             "wordco": {"kind": "language services agency"}, "callhub": {"kind": "BPO / call center outsourcer"},
             "megasoft": {"kind": "enterprise software company", "size": "enterprise"},
             "tinyapp": {"kind": "B2B SaaS startup", "size": "scale-up"}}
    soft = (["software"], [])
    small_soft = (["software"], ["startup", "scale-up", "mid-size"])
    off = [role("Product Specialist", "Shopmart", (2021, 1), (2024, 6)), role("Product Owner", "Ledgerly", (2024, 7))]
    assert R.environment_reason(off, facts, soft)
    assert R.environment_reason(off + [role("Analyst", "Gridco", (2023, 1))], facts, soft) is None
    # An unknown employer in the same years as a known off-setting one saves nobody; one covering years no
    # off-setting job covers keeps them (nothing could place it).
    assert R.environment_reason(off + [role("Analyst", "Unknownco", (2023, 1))], facts, soft)
    gap = [role("Product Specialist", "Shopmart", (2021, 1), (2022, 6)), role("Analyst", "Unknownco", (2022, 7))]
    assert R.environment_reason(gap, facts, soft) is None
    assert R.environment_reason(gap[:1] + [role("Analyst", "", (2022, 7))], facts, soft)   # a blank employer
    assert R.environment_reason(off, facts, (["software", "retail"], [])) is None   # the brief asks for retail too
    assert R.environment_reason(off, facts, ((), ())) is None                      # no target, no rule
    # For a software role, other kinds of work are far from it; for a call-center role, the call center is the match.
    for other in ("Bizadvise", "Erpify", "Wordco", "Callhub"):
        assert R.environment_reason([role("Product Manager", other, (2019, 1))], facts, soft), other
    assert R.environment_reason([role("Team Lead", "Callhub", (2019, 1))], facts, (["call center", "bpo"], [])) is None
    assert R.environment_reason([role("Team Lead", "Gridco", (2019, 1))], facts, (["call center"], []))
    assert R.environment_reason([role("Analyst", "Codeworks", (2019, 1))], facts, soft) is None
    # The setting counts too: an enterprise software vendor is tech, but not a small SaaS seat.
    big = [role("Product Manager", "Megasoft", (2020, 1))]
    assert R.environment_reason(big, facts, soft) is None
    assert "enterprise" in R.environment_reason(big, facts, small_soft)
    assert R.environment_reason(big + [role("Analyst", "Tinyapp", (2023, 1))], facts, small_soft) is None
    assert R.environment_reason([role("Analyst", "Codeworks", (2019, 1))], facts, small_soft) is None  # size unknown
    # The built-in big-company list is sure about size: on a small-company setting it counts, else it doesn't.
    assert "large enterprise" in R.environment_reason([role("Product Manager", "Microsoft", (2020, 1))], {}, small_soft)
    assert R.environment_reason([role("Product Manager", "Microsoft", (2020, 1))], {}, soft) is None
    # It is a FIXED reason: one is enough. Older settings still work.
    p = person(title="Product Owner", company="Ledgerly", based="Monterrey, Mexico", roles=off)
    reasons = R.judge(p, MX, facts)
    assert any("outside this role's industry" in r for r in reasons) and "Ledgerly: accounting firm" in reasons[0]
    assert R.assess(p, dict(MX, environment=[]), facts) == ([], [])
    assert R.environment_target({"needs_tech_company": True, "industries_ok": ["Retail"]}) == (["software", "retail"], [], False)
    # Two clients, two targets: for a marketing agency, agency people match and a SaaS background is far.
    facts2 = dict(facts, brightads={"kind": "marketing agency", "size": "startup"},
                  zapsoft={"kind": "B2B SaaS", "size": "startup"})
    agency_role, saas_role = (["marketing agency", "advertising"], []), (["software"], ["startup", "scale-up"])
    from_agency = [role("Account Manager", "Brightads", (2020, 1))]
    from_saas = [role("Marketing Manager", "Zapsoft", (2020, 1))]
    assert R.environment_reason(from_agency, facts2, agency_role) is None
    assert R.environment_reason(from_saas, facts2, agency_role)
    assert R.environment_reason(from_saas, facts2, saas_role) is None
    assert R.environment_reason(from_agency, facts2, saas_role)
    q = person(title="Product Manager", company="Megasoft", based="Monterrey, Mexico", roles=big)
    assert R.judge(q, MX, facts) == []
    assert any("enterprise" in r for r in R.judge(q, dict(MX, company_sizes=["startup", "scale-up", "mid-size"]), facts))


def test_nearby_is_the_same_rule_for_every_role():
    """Nearby = the same part of the world and at most an hour apart. Nothing is typed per role."""
    mx = {"market": ["MX"]}
    assert R.place_reason(R.read_place("Guadalajara, Mexico"), mx) is None
    for near in ("San Jose, Costa Rica", "Houston, Texas", "Bogota, Colombia", "Toronto, Canada"):
        assert R.place_reason(R.read_place(near), mx) is None, near           # nearby: judged with the rest
        assert R.is_nearby_only(R.read_place(near), mx), near
    for far in ("Madrid, Spain", "Buenos Aires, Argentina", "Manila, Philippines"):
        assert R.place_reason(R.read_place(far), mx), far                    # out
    us = {"market": ["US"]}
    assert R.place_reason(R.read_place("Toronto, Canada"), us) is None
    assert R.place_reason(R.read_place("Madrid, Spain"), us)
    latam = {"market": ["LATAM"]}
    assert R.place_reason(R.read_place("Lima, Peru"), latam) is None
    assert R.place_reason(R.read_place("Manila, Philippines"), latam)
    assert R.place_reason(R.read_place("Somewhere"), latam) is None           # cannot tell: stays
    # Where they live now, not where they plan to move.
    assert R.read_place("Austin, TX (relocating to Mexico)")["country"] == "US"
    assert R.read_place("Monterrey, Mexico (open to relocate)")["country"] == "MX"


def test_pay_ask():
    top = MX["pay"]
    assert R.read_pay("3,500 USD monthly") == {"low": 3500, "currency": "USD", "period": "month"}
    assert R.read_pay("$4000-4500", "Expected monthly salary in USD?")["low"] == 4000
    assert R.read_pay("50k usd a year")["low"] == 50000
    assert R.pay_reason("4,500 USD per month", "", top)                        # 50% over the top
    assert R.pay_reason("3,800 USD per month", "", top) is None                # under 30% over
    assert R.pay_reason("60k USD per year", "", top)                           # 5,000 a month
    assert R.pay_reason("$4,500 monthly", "", top) is None                     # a bare $: currency unclear
    assert R.pay_reason("80,000 MXN monthly", "", top) is None                 # another currency
    assert R.pay_reason("45 USD per hour", "", top) is None                    # hourly vs monthly
    assert R.pay_reason("4,500 USD monthly, negotiable", "", top) is None
    assert R.pay_reason("4,500 USD monthly", "", {}) is None                   # no range in the brief


def test_english_self_rating():
    q = "On a scale of 1 to 10, how would you rate your English?"
    assert R.english_rating("7", q) == 7 and R.english_rating("6/10") == 6 and R.english_rating("7") is None
    assert R.english_reason("6", q, True)
    assert R.english_reason("8", q, True) is None
    assert R.english_reason("6", q, False) is None                             # the role doesn't need English
    assert R.english_reason("6", q, True, "Languages: English (advanced), Spanish (native)") is None
    assert R.english_reason("6", q, True, "", {"US"}) is None                  # an English-speaking employer
    p = person(based="Puebla, Mexico", english="5", english_q=q)
    assert any("English 5/10" in r for r in R.judge(p, MX))


# ── after a rule changes: re-check who an earlier run took out ───────────────────────────────

def test_reasons_read_back_from_an_earlier_comment_and_the_correction():
    note = R.note_text(["lives outside this role's market (Houston, TX)", "about 2 years of work on the CV; this seat needs 4+"],
                       "Product Specialist | Remote")
    assert R.reasons_from_note(note) == ["lives outside this role's market (Houston, TX)",
                                         "about 2 years of work on the CV; this seat needs 4+"]
    assert R.reasons_from_note("A recruiter's own note") == []
    c = R.correction_text(["lives outside this role's market (Houston, TX)"], "Product Specialist | Remote")
    assert c.startswith(R.CORRECTION_OPENER + " (Product Specialist | Remote).")
    assert "lives outside this role's market (Houston, TX)" in c and "stay for tiering" in c


def test_recheck_corrects_only_who_no_longer_meets_a_rule(tmp_path, monkeypatch, capsys):
    """--recheck --write after the role read added the US as nearby: the person in Texas gets the tags off and
    one correction comment; the person in Spain is still out and untouched; people never taken out aren't read."""
    import json
    import sys
    import types
    import fit_role
    old = R.note_text(["lives outside this role's market (Houston, TX)"], "Product Specialist MX")
    summary = "<p>Current role: Product Specialist \u00b7 Smallco, March 2020 \u2013 Present</p>"
    people = [({"id": "901", "attributes": {"created-at": "2026-11-03"}},
               {"id": "501", "attributes": {"first-name": "Jo", "last-name": "Example", "resume-summary": summary,
                                            "tags": ["easy reject: Product Specialist MX", "cleaner: outside MX", "spanish"]}}),
              ({"id": "902", "attributes": {"created-at": "2026-11-02"}},
               {"id": "502", "attributes": {"first-name": "Sam", "last-name": "Sample", "resume-summary": summary,
                                            "tags": ["easy reject: Product Specialist MX"]}}),
              ({"id": "903", "attributes": {"created-at": "2026-11-01"}},
               {"id": "503", "attributes": {"resume-summary": summary, "tags": []}})]
    based = {"501": "Houston, Texas", "502": "Madrid, Spain", "503": "Puebla, Mexico"}
    patches, posts, asked = [], [], []

    def api_get(path, params=None):
        if path.startswith("/v1/jobs/"):
            return {"data": {"attributes": {"title": "Product Specialist MX"}}}
        if path.endswith("/answers"):
            cid = path.split("/")[3]
            asked.append(cid)
            return {"data": [{"based": based[cid], "relationships": {"question": {"data": {"id": "75227"}}}}],
                    "included": []}
        if path == "/v1/notes":
            return {"data": [{"attributes": {"job-application-id": 901, "note": old}}]}
        return {"data": [], "included": []}

    fake = types.SimpleNamespace(
        rate_limiter=types.SimpleNamespace(wait=lambda: None), api_get=api_get,
        api_patch=lambda path, payload: patches.append((path, payload)),
        api_post=lambda path, payload: posts.append((path, payload)),
        iter_job_applications=lambda job_id: iter(people),
        _tag_codes=lambda raw: set(), _tags_as_list=lambda raw: list(raw or []),
        _answer_text=lambda a: a.get("based", ""), _note_text=lambda body: body or "",
        _get_current_user_id=lambda: "5",
    )
    monkeypatch.setitem(sys.modules, "teamtailor_flag", fake)
    monkeypatch.setattr(fit_role, "preflight", lambda: "")
    state = tmp_path / "state"
    state.mkdir()
    (state / "fit_roles.json").write_text(json.dumps({"12345": {
        "family": "product", "place": {"market": ["MX"], "nearby": ["US", "CR"]},
        "reject_tag": "easy reject: Product Specialist MX"}}))
    monkeypatch.setenv("SPAM_SCAN_STATE", str(state))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["fit_role.py", "12345", "--recheck", "--write"])
    assert fit_role.main() == 0
    out = capsys.readouterr().out
    assert "Re-checking 2 applicants" in out and "503" not in asked
    assert [p for p, _ in patches] == ["/v1/candidates/501"]
    assert patches[0][1]["data"]["attributes"]["tags"] == ["spanish"]
    assert len(posts) == 1 and posts[0][1]["data"]["attributes"]["note"].startswith(R.CORRECTION_OPENER)
    assert "Houston, TX" in posts[0][1]["data"]["attributes"]["note"]
    assert "Corrections: 1 of 2" in out and "Jo Example" in out
    assert json.loads((state / "fit_corrected.json").read_text()) .keys() == {"901"}


# ── the whole profile: fixed and flexible reasons ────────────────────────────────────────────

def test_one_fixed_or_two_flexible():
    assert R.sure_no(["lives outside this role's market (Madrid, Spain)"], [])
    assert not R.sure_no([], ["founder or owner of their own company (Founder)"])
    assert R.sure_no([], ["founder or owner of their own company (Founder)", "4 employers in the last 5 years"])
    assert not R.sure_no([], [])


def test_job_changes_count_employers_not_freelance():
    hops = [role("Product Specialist", n, (2022 + i, 1), (2022 + i, 12)) for i, n in enumerate(["Aco", "Bco", "Cco"])]
    assert R.job_changes_reason(hops) is None                                     # 3 employers: fine
    gigs = hops + [role("Freelance Consultant", "Self-employed", (2025, 1))]
    assert R.job_changes_reason(gigs) is None                                     # side freelancing doesn't count
    assert R.job_changes_reason(hops + [role("Product Owner", "Dco", (2025, 1))]) == "4 employers in the last 5 years"
    # Too few years AND too many moves: two flexible reasons, out, both in the comment.
    p = person(title="Product Specialist", company="Dco", based="Puebla, Mexico", years=2,
               roles_5y=hops + [role("Product Owner", "Dco", (2025, 1))])
    reasons = R.judge(p, dict(MX, min_years=3))
    assert len(reasons) == 2 and R.reasons_from_note(R.note_text(reasons, "Product Specialist")) == reasons


def test_english_zero_means_no_answer():
    """A 0 is the untouched answer on a 1-to-10 scale, never weak English."""
    q = "On a scale of 1 to 10, how would you rate your English?"
    assert R.english_rating("0", q) is None and R.english_rating("0/10") is None
    assert R.english_reason("0", q, True) is None
    assert R.english_reason("6", q, True)
    p = person(english="0", english_q=q, based="Monterrey, Mexico")
    assert R.judge(p, MX, {}) == []


def test_one_other_field_with_varied_titles():
    """Titles worded differently but all in one other field are one line of work (a finance career)."""
    fin = [role("Financial Consultant", "Moneyco", (2017, 1)), role("Financial Planning Consultant", "Planco", (2024, 12), (2025, 12)),
           role("Affiliated Financial Advisor (AFA)", "Brokerco", (2023, 2), (2024, 12)),
           role("Investment Strategies Lecturer", "Schoolco", (2020, 1), (2024, 12))]
    assert "finance" in R.line_of_work_reason(fin, {"product"})
    assert R.line_of_work_reason(fin + [role("Product Owner", "Appco", (2025, 1))], {"product"}) is None
    assert R.line_of_work_reason([role("Product Manager, Investment Platform", "Appco", (2020, 1))], {"product"}) is None
    assert R.line_of_work_reason([role("Advisor", "Someco", (2020, 1))], {"product"})   # another profession


def test_english_weighs_every_signal():
    """Every English signal counts together: each rating answer (this job's form and the general form), the
    CV's English line and the English level field. A 0 is no answer. Out only when the readable signals point
    low and nothing points to strong."""
    q = "On a scale of 1 to 10, how would you rate your English?"
    gen = [("4", "How's your English for work?")]
    base = person(english="0", english_q=q, based="Monterrey, Mexico")
    # 0 on this form, 4 on the general form, B1 on the CV and in the field: out
    p = {**base, "english_more": gen, "summary": "English - B1", "english_field": "English level: Intermediate (B1)"}
    r = R.judge(p, MX, {})
    assert r and "4/10" in r[0] and "B1" in r[0]
    # a weak level alone is enough when nothing else reads
    assert R.judge({**base, "english_field": "English level: Intermediate (B1)"}, MX, {})
    # anything strong keeps them: a rating of 8+, advanced on the CV, C1 in the field, upper intermediate isn't weak
    # A high self-rating doesn't outweigh a low level written on the CV or in the field.
    assert R.judge({**p, "english_more": gen + [("9", "English level 1-10")]}, MX, {})
    assert R.judge({**base, "english_more": [("9", "English level 1-10")]}, MX, {}) == []
    assert R.judge({**p, "summary": "English - Advanced (C1)"}, MX, {}) == []
    assert R.judge({**base, "english_field": "English level: Upper-Intermediate (B2)"}, MX, {}) == []
    # nothing readable: stays
    assert R.judge({**base, "english_more": [("0", "How's your English for work?")]}, MX, {}) == []
    assert R.judge({**p, "english_more": gen}, dict(MX, english_needed=False), {}) == []


def test_rules_work_for_every_kind_of_role():
    """Every target comes from the role's brief, so the same rules hold for very different seats."""
    def p(title, company, based="Guadalajara, Mexico", roles=None, **k):
        roles = roles or [role(title, company, (2021, 1))]
        return {"title": title, "company": company, "years": k.pop("years", 6), "place": R.read_place(based),
                "availability": k.pop("availability", "Full time"), "roles": roles, "roles_5y": roles, **k}

    mx = {"market": ["MX"]}
    facts = {"adsy": {"kind": "advertising agency", "size": "startup"}, "callco": {"kind": "call center"},
             "teleperformance": {"kind": "business process outsourcing (BPO)", "size": "enterprise"},
             "gridco": {"kind": "B2B SaaS", "size": "startup"}}
    stays = lambda person, s: R.judge(person, s, facts) == []

    # A call-center scheduling seat that needs working English and takes front-desk people as a path in.
    call = {"family": "operations", "family_also": ["support", "receptionist"], "full_time": True, "place": mx,
            "english_needed": True, "english_min": 5, "environment": ["call center"]}
    assert stays(p("Receptionist", "Clinica Sol"), call)
    assert stays(p("Customer Service Representative", "Callco", english="6/10"), call)
    assert "rates their English 3/10" in R.judge(p("Scheduler", "Callco", english="3/10"), call, facts)[0]
    assert stays(p("Customer Service Representative", "Teleperformance", based="Bogota, Colombia", english="7/10"), call)
    assert "another line of work" in R.judge(p("Registered Nurse", "Hospital Uno"), call, facts)[0]

    # A marketing agency client: agency people match, a SaaS career is far.
    agency = {"family": "marketing", "full_time": True, "place": mx, "environment": ["marketing agency"]}
    assert stays(p("Paid Media Specialist", "Adsy"), agency)
    assert "industry or setting" in R.judge(p("Growth Marketer", "Gridco"), agency, facts)[0]

    # Finance and translation seats take their own professions.
    assert stays(p("Financial Advisor", "Banco Uno"), {"family": "accounting", "full_time": True, "place": mx})
    assert stays(p("Translator", "Lingo"), {"family": "translation", "full_time": True, "place": mx})

    # A recruiting seat: a staffing firm is the right background, not a reason.
    rec = {"family": "recruiting", "full_time": True, "place": mx, "min_years": 3}
    assert stays(p("Recruiter", "Talento Staffing", years=2), rec)
    assert any("staffing firm" in r for r in R.judge(p("Recruiter", "Talento Staffing", years=2),
                                                     {**rec, "family": "sales"}, facts))

    # On-site: living next door is still outside the market.
    onsite = {"family": "sales", "full_time": True, "place": mx, "onsite": True}
    assert "on-site" in R.judge(p("Account Executive", "Sellco", based="Austin, TX"), onsite, facts)[0]
    assert stays(p("Account Executive", "Sellco", based="Austin, TX"), {**onsite, "onsite": False})

    # Part-time or freelance seat: freelance work, own business and many clients are normal.
    part = {"family": "marketing", "full_time": False, "place": mx}
    assert stays(p("Content Marketer", "Freelance", based="Medellin, Colombia",
                   roles=[role("Content Marketer (Contract)", "Brandy", (2021, 1))]), part)
    hopper = p("Founder", "Studio X", roles=[role("Marketing Manager", f"Co{i}", (2021 + i, 1), (2022 + i, 1))
                                            for i in range(4)] + [role("Founder", "Studio X", (2025, 1))])
    assert stays(hopper, part)
    assert len(R.judge(hopper, {**part, "full_time": True}, facts)) == 2

    # English not needed: no English rule at all.
    assert stays(p("Sales Representative", "Ventas SA", english="2/10"), {"family": "sales", "full_time": True,
                                                                          "place": mx, "english_needed": False})

    # A director seat: directors fit, leadership-only is fine, a C-level title is two levels up.
    lead = {"family": "operations", "full_time": True, "place": mx, "level": "director"}
    assert stays(p("Head of Operations", "Opsco", availability="Full time, leadership roles only"), lead)
    assert stays(p("Chief Operating Officer", "Opsco"), lead)                       # one flexible reason only
    assert "too senior" in R.assess(p("Chief Operating Officer", "Opsco"), lead, facts)[1][0]
    assert "too junior" in R.assess(p("Operations Intern", "Opsco"), lead, facts)[1][0]
    ic = {"family": "operations", "full_time": True, "place": mx}
    assert "leadership role only" in R.judge(p("Ops Lead", "Opsco", availability="Leadership roles only"), ic, facts)[0]
    assert "too senior" in R.assess(p("Director of Operations", "Opsco"), ic, facts)[1][0]


def test_a_job_with_no_brief_guesses_nothing_about_the_client():
    import fit_role
    s = fit_role.default_settings({"title": "Senior Data Analyst", "employment-type": "parttime",
                                   "remote-status": "none"})
    assert s["environment"] == [] and s["min_years"] is None
    assert s["full_time"] is False and s["onsite"] is True and s["level"] == "ic"
    assert fit_role.default_settings({"title": "Head of Sales"})["level"] == "director"
    assert fit_role.default_settings({"title": "Sales Rep"})["full_time"] is True


def test_english_level_belongs_to_its_own_language():
    # "Spanish · native; English · B1" is B1 English, not native English (made-up person).
    cv = "Languages:\n Spanish · native; English · B1; Portuguese · basic to intermediate"
    p = {"english": "", "english_q": "", "english_more": [("4 ", "how's your english for work?")],
         "english_field": "English level: Intermediate (B1)"}
    assert R.english_reason("", "", True, cv, set(), p, 8)
    assert R.english_parts(cv) == "English · B1"
    assert "native" not in R.english_parts("Spanish (native), English (B2)")
    # Strong English next to another language still reads as strong.
    assert R.english_reason("", "", True, "Languages: Italian · native; English · C1; Spanish · A2", set(),
                            {"english_more": [("6", "rate your english")]}, 8) is None
    assert R.english_reason("", "", True, "Fluent English speaker", set(), {}, 8) is None


def test_a_city_with_no_country_is_placed():
    assert R.read_place("Milano")["country"] == "IT"
    assert R.read_place("Porto Alegre")["country"] == "BR"
    assert R.read_place("Guadalajara")["country"] is None          # Mexico or Spain: can't be sure
    assert R.read_place("San Jose, Costa Rica")["country"] == "CR"
    # Fallbacks: the profile location, then the phone code; +1 places nobody.
    assert R.place_with_fallbacks(R.read_place("Remote"), "IT", "")["source"] == "Teamtailor profile location"
    assert R.place_with_fallbacks(R.read_place(""), "", "+39 300 000 0000")["country"] == "IT"
    assert R.place_with_fallbacks(R.read_place(""), "", "+1 555 000 0000")["country"] is None
    assert R.place_with_fallbacks(R.read_place("Lima"), "MX", "+52 1")["source"] == "location answer"
    mx = {"market": ["MX"]}
    assert "outside this role's market" in R.place_reason(R.read_place("Milano"), mx)


def test_a_testing_career_at_consultancies_is_out_on_a_product_brief():
    facts = {"bigconsult": {"kind": "digital services agency", "size": "enterprise"},
             "tinysaas": {"kind": "B2B SaaS", "size": "startup"}}
    s = {"family": "product", "family_also": [], "full_time": True, "place": {"market": ["MX"]},
         "environment": ["software"], "company_sizes": ["startup", "scale-up", "mid-size"], "services_out": True}
    roles = [{"title": "Functional Test Engineer", "company": "IT consulting firm", "start": (2026, 2), "end": None},
             {"title": "Senior Performance Test Engineer", "company": "BigConsult", "start": (2020, 1), "end": (2026, 2)}]
    p = {"title": roles[0]["title"], "company": roles[0]["company"], "roles": roles, "place": R.read_place("Monterrey")}
    reasons = R.judge(p, s, facts)
    assert any("another line of work (qa)" in r for r in reasons)
    assert any("outside this role's industry or setting" in r and "by its name" in r for r in reasons)
    # Without services_out (a brief that takes services-firm people), the setting rule doesn't fire.
    assert not any("industry or setting" in r for r in R.judge(p, dict(s, services_out=False, company_sizes=[]), facts))
    # A product company employer keeps the setting rule quiet.
    p2 = dict(p, roles=roles[:1] + [dict(roles[1], company="TinySaaS")])
    assert not any("industry or setting" in r for r in R.judge(p2, s, facts))


def test_upper_intermediate_english_is_enough():
    cv = "Languages:\n Spanish · native; English · upper-intermediate (B2+)"
    assert R.english_reason("", "", True, cv, set(), {"english_more": [("7 ", "how's your english for work?")],
                            "english_field": "English level: Upper-Intermediate (B2)"}, 8) is None


def test_a_profession_the_cleaner_has_no_name_for_is_still_another_profession():
    # Made-up person: a claims adjuster the whole time, living near the market.
    roles = [role("Senior Claims Adjuster", "Riskco", (2018, 3), (2025, 12))]
    assert "claims adjuster" in R.line_of_work_reason(roles, {"product"})
    # Different unnamed professions don't share one line: a mix stays for tiering.
    mix = [role("Claims Adjuster", "Riskco", (2022, 1)), role("Dispatcher Supervisor", "Truckco", (2019, 1))]
    assert R.line_of_work_reason(mix, {"product"}) is None
    # A path the brief names in plain words is the role's own work.
    assert R.line_of_work_reason([role("Implementation Consultant", "Saasco", (2019, 1))], {"product"}) is None
    assert R.line_of_work_reason([role("Onboarding Lead", "Saasco", (2019, 1))], {"product", "onboarding"}) is None
    # QA is not product work.
    assert "qa" in R.line_of_work_reason([role("QA Lead", "Saasco", (2019, 1))], {"product"})
    # Nearby and not their kind of work: one more imperfect sign, so out.
    s = {"family": "product", "full_time": True, "place": {"market": ["MX"]}}
    p = {"title": "", "company": "", "roles": [role("Account Manager", "Saasco", (2021, 1))],
         "place": R.read_place("Atlanta, United States")}
    assert any("another line of work" in x for x in R.not_perfect_signs(p, s))


def test_summary_reads_last_role_and_commas_in_company_names():
    html = ("<p><strong>Last role:</strong> Senior Claims Adjuster · Riskco Services, March 2018 – December 2025</p>"
            "<p><strong>Current role:</strong> x</p>")
    assert R.current_from_summary(html)["title"] == "Senior Claims Adjuster"
    html2 = "<p><strong>Current role:</strong> E-Commerce Specialist · Filterco Company, Inc., February 2022 – Present</p>"
    roles = R.roles_from_summary(html2)
    assert roles and roles[0]["company"] == "Filterco Company, Inc"


def test_unknown_employers_are_placed_from_their_name_or_the_cv():
    assert R.kind_from_text("Brightwave Marketing Agency") == "marketing agency"
    assert R.kind_from_text("Pixelvoice Dubbing") == "dubbing studio"
    cv = ("Experience\nAudio Engineer, Soundhaus (2017 - present): a recording studio for ads and podcasts.\n"
          "Host, Onda 98.5 FM - a regional radio station.")
    roles = [role("Audio Engineer", "Soundhaus", (2017, 1)), role("Host", "Onda", (2020, 1)),
             role("Copywriter", "Brightwave Marketing Agency", (2021, 1)), role("PM", "Mysteryco", (2022, 1))]
    calls = []
    extra = R.place_unknown_employers(roles, {}, lambda: calls.append(1) or cv)
    assert extra["soundhaus"]["kind"].startswith("audio production studio")
    assert extra["onda"]["kind"].startswith("radio station")
    assert extra["brightwave marketing agency"]["kind"] == "marketing agency (from its name)"
    assert "mysteryco" not in extra and len(calls) == 1          # the CV is read once, and only when needed
    # Placed this way, they count like the company list's facts.
    soft = (["software"], [])
    assert R.environment_reason(roles[:3], extra, soft)
    # A software company named in the CV keeps them.
    assert R.kind_from_text("Mysteryco, a B2B SaaS platform for clinics") == "software company"


def test_cv_placement_reads_the_employer_not_its_clients():
    cv = ("Business Analyst / SAP Commerce Functional Consultant Shopwise | 2021 - 2024 | B2B ecommerce - supported "
          "SAP Commerce Cloud implementations for enterprise clients including Hospital Central, Grocerco. "
          "Business Analyst Procuro | 2024 - present | enterprise procurement platform, product definition.")
    roles = [role("Business Analyst", "Shopwise", (2021, 12), (2024, 12)), role("Business Analyst", "Procuro", (2024, 1))]
    extra = R.place_unknown_employers(roles, {}, lambda: cv)
    assert extra["shopwise"]["kind"].startswith("consultancy")
    assert extra["procuro"]["kind"].startswith("software company")
    assert R.environment_reason(roles, extra, (["software"], [])) is None     # a software employer keeps them
    assert R.kind_from_text("Jobhub | 2017 - 2024 founded and built a digital recruitment startup") == "software company"


def test_a_degree_is_not_a_job():
    html = "<p>Recent experience: Bachelor's degree in Psychology · Big University, 2019 – 2023</p>"
    assert R.roles_from_summary(html) == []


def test_an_earlier_switch_into_the_work_is_not_a_nearby_sign():
    s = {"family": "product", "full_time": True, "place": {"market": ["MX"]}}
    p = {"title": "", "company": "", "place": R.read_place("Miami, United States"),
         "roles": [role("Product Manager", "Saasco", (2022, 12)), role("BIM Architect", "Saasco", (2022, 6), (2022, 12))]}
    assert not any("another line of work" in x for x in R.not_perfect_signs(p, s))


def test_study_fills_a_gap_but_is_never_a_job():
    from datetime import date
    html = ("<p>Last role: Analyst · Bigco, January 2025 – Present</p><p>Recent experience: Analyst · Drinkco, "
            "August 2023 – December 2024; Master's in Management · Some School, September 2021 – July 2023</p>")
    roles, study = R.roles_from_summary(html), R.study_from_summary(html)
    assert [r["company"] for r in roles] == ["Bigco", "Drinkco"] and len(study) == 1
    today = date(2026, 12, 13)
    assert R.recent_roles(roles, today=today) == []
    assert [r["company"] for r in R.recent_roles(roles, today=today, study=study)] == ["Bigco", "Drinkco"]


def test_the_roles_own_work_under_another_title_stays():
    """Made-up person: a marketing title at a SaaS startup, but the CV shows product work."""
    roles = [role("Marketing and Growth", "Listco", (2020, 1))]
    s = {"family": "product", "full_time": True, "place": {"market": ["MX"]}}
    base = {"title": "Marketing and Growth", "company": "Listco", "roles": roles,
            "place": R.read_place("Guadalajara, Mexico")}
    assert any("another line of work" in r for r in R.judge(base, s))
    shown = {**base, "summary": "Skills: User research and discovery, prototyping, onboarding and activation"}
    assert not any("another line of work" in r for r in R.judge(shown, s))
    # A tester's usual words are not product work.
    qa = {**base, "roles": [role("QA Engineer", "Testco", (2020, 1))],
          "summary": "Skills: test cases, requirements, regression, release validation"}
    assert any("another line of work" in r for r in R.judge(qa, s))


def test_a_level_written_after_another_language_is_that_languages():
    cv = "LANGUAGES Spanish — native English — intermediate; strong technical reading and writing"
    assert "native" not in R.english_parts(cv)
    assert R.english_reason("", "", True, cv, set(), {}, 8)
    assert R.english_reason("", "", True, "Spanish (native), Fluent English", set(), {}, 8) is None


def test_a_written_low_level_beats_a_high_self_rating():
    p = {"english": "8", "english_q": "How's your English for work? (1-10)"}
    assert R.english_reason("8", p["english_q"], True, "English · intermediate", set(), p, 8)
    assert R.english_reason("8", p["english_q"], True, "English · upper-intermediate", set(), p, 8) is None
    assert R.english_reason("8", p["english_q"], True, "", set(), p, 8) is None


def test_an_assistant_career_now_is_another_line_of_work():
    from datetime import date
    today = date(2026, 12, 13)
    facts = {"outsourceco": {"kind": "outsourced digital services", "size": "mid-size"}}
    roles = [role("Operations Consultant", "Smallbiz Advisors", (2026, 1)),
             role("Executive Operations Assistant", "Rentals Mgmt", (2025, 9)),
             role("Executive Assistant to the CEO", "Homes PM", (2023, 5), (2025, 9)),
             role("Assistant Project Manager", "Outsourceco", (2020, 4), (2026, 6))]
    target = (["software"], ["startup", "scale-up", "mid-size"], True)
    marked = [{**r, "off_setting": bool(R.outside_environment(r["company"], facts, target))} for r in roles]
    r = R.line_of_work_reason(marked, {"product"}, today)
    assert r and "operations" in r and "Project Manager" not in r
    # The same project management at a software company is the brief's path in: they stay.
    soft = [{**r, "off_setting": False} for r in marked]
    assert R.line_of_work_reason(soft, {"product"}, today) is None


def test_testing_only_is_out_but_testing_and_support_is_left_to_tiering():
    roles = [role("Product/Systems Tester", "Insureco", (2024, 1)),
             role("Customer Services Specialist", "Ehsco", (2022, 1), (2024, 1))]
    # A mix with customer-facing work is borderline for a role close to customer success: tiering judges it.
    assert R.line_of_work_reason(roles, {"product"}) is None
    s = {"family": "product", "full_time": True, "place": {"market": ["MX"]}}
    p = {"title": "QA Analyst", "company": "Appco", "place": R.read_place("Puebla, Mexico"),
         "roles": [role("QA Analyst", "Appco", (2020, 1))]}
    assert any("another line of work" in r for r in R.judge(p, s))
    # A tester who writes the requirements is the brief's way in: stays for tiering.
    moved = {**p, "summary": "Writes requirements, acceptance criteria and business rules for the dev team"}
    assert not any("another line of work" in r for r in R.judge(moved, s))


def test_a_current_job_outside_the_setting_is_one_flexible_reason():
    s = {"family": "product", "full_time": True, "place": {"market": ["MX"]}, "environment": ["software"],
         "company_sizes": ["startup", "scale-up", "mid-size"], "services_out": True}
    facts = {"payco": {"kind": "payments fintech", "size": "scale-up"}}
    roles = [role("Product Manager", "Microsoft", (2025, 3)), role("Product Manager", "Payco", (2020, 1), (2025, 2))]
    p = {"title": "Product Manager", "company": "Microsoft", "place": R.read_place("Puebla, Mexico"), "roles": roles}
    fixed, flexible = R.assess(p, s, facts)
    assert not fixed and any("works now at an employer outside" in f for f in flexible)


def test_the_setting_is_read_from_what_the_employer_does():
    assert R.kind_from_text("Grillco | global restaurant-equipment company") == "manufacturer"
    assert R.kind_from_text("Holdco, to lead the development of its ERP") == "in-house systems at a company in another business"
    assert R.kind_from_text("Appforge | software studio building web and mobile apps") == "software services firm"
    assert R.kind_from_text("Listco, a B2B SaaS platform") == "software company"
    target = (["software"], ["startup", "scale-up", "mid-size"], True)
    assert R.outside_environment("Appforge", {"appforge": {"kind": "software services firm (from the CV)"}}, target)


def test_cv_reading_stops_at_the_next_job():
    cv = ("Founder & Product Lead, AI Products 2025 - Present Brainco Labs | Mexico City "
          "Co-Founder 2009 - 2024 Appforge | software studio building web and mobile apps for clients")
    roles = [role("Founder and Product Lead", "Brainco Labs", (2025, 1))]
    assert "brainco labs" not in R.place_unknown_employers(roles, {}, lambda: cv)


def test_availability_and_pay_come_from_this_application_only():
    import fit_role as F

    class FakeTT:
        @staticmethod
        def api_get(path, params=None):
            ans = lambda i, q, text, made: {"attributes": {"created-at": made, "answer": text},
                                            "relationships": {"question": {"data": {"id": q}}}}
            return {"included": [{"id": "1", "attributes": {"title": "Availability:"}},
                                 {"id": "2", "attributes": {"title": "What is your hourly rate expectation in USD?"}},
                                 {"id": "3", "attributes": {"title": "Where are you based? (City & Country)"}}],
                    "data": [ans("a", "1", "10 to 20 hours a week", "2026-02-25T09:00"),
                             ans("b", "2", "35", "2026-02-25T09:00"),
                             ans("c", "3", "Rosario, Argentina", "2026-02-25T09:00")]}

        @staticmethod
        def _answer_text(a):
            return a["attributes"]["answer"]

    old_job = F.answers(FakeTT, "1", since="2026-12-08T10:00")
    assert old_job["availability"] == "" and old_job["pay"] == ""      # given for another, older job
    assert old_job["based"] == "Rosario, Argentina"                    # where they live is about the person
    same_job = F.answers(FakeTT, "1", since="2026-02-25T09:30")
    assert same_job["availability"] == "10 to 20 hours a week"


def test_sure_no_moves_to_a_trigger_free_to_reject_column_only_from_early_columns():
    import fit_role as F

    class FakeTT:
        patched = []
        now = "1"

        @classmethod
        def api_get(cls, path, params=None):
            if path.endswith("/stages"):
                return {"data": [{"id": "1", "attributes": {"name": "Inbox"}},
                                 {"id": "2", "attributes": {"name": "Screening Scheduled"}},
                                 {"id": "9", "attributes": {"name": "To reject"}}]}
            if path.endswith("/triggers"):
                return {"data": []}
            return {"data": {"id": cls.now}}

        @classmethod
        def api_patch(cls, path, payload):
            cls.patched.append(path)

    sid, names = F.to_reject_stage(FakeTT, 1)
    assert sid == "9"
    assert F.move_to_reject(FakeTT, 5, sid, names) == "moved"
    FakeTT.now = "2"                          # a person already moved them on: never pulled back
    assert F.move_to_reject(FakeTT, 6, sid, names).startswith("left in")
    assert FakeTT.patched == ["/v1/job-applications/5"]

    class WithTrigger(FakeTT):
        @classmethod
        def api_get(cls, path, params=None):
            return {"data": [{"id": "t1"}]} if path.endswith("/triggers") else FakeTT.api_get(path, params)

    assert F.to_reject_stage(WithTrigger, 1)[0] is None


def test_a_screening_only_trigger_does_not_block_the_to_reject_column():
    import fit_role as F

    class T:
        def api_get(self, path, params=None):
            if path.endswith("/stages"):
                return {"data": [{"id": "9", "attributes": {"name": "To reject"}}]}
            return {"data": [{"id": "t1", "attributes": {"trigger-type": "CandidateScreening"}}]}

    sid, names = F.to_reject_stage(T(), 1)
    assert sid == "9"

