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
           rejected=""):
    return {"title": title, "company": company, "years": years, "place": R.read_place(based),
            "availability": availability, "rejected_before": rejected}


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
    assert "outside" in R.place_reason(R.read_place("Toronto, Canada"), rule)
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
    assert any("big company" in r for r in R.judge(person(company="Amazon Web Services"), ROLE))
    assert any("founder" in r for r in R.judge(person(title="Founder & Engineer", company="Myshop"), ROLE))
    assert any("themselves" in r for r in R.judge(person(company="Self-employed"), ROLE))
    assert any("staffing" in r for r in R.judge(person(company="Acme Staffing"), ROLE))
    assert any("client" in r for r in R.judge(person(company="Inspecto"), ROLE))
    assert any("too senior" in r for r in R.judge(person(title="Director of Engineering"), ROLE))
    assert any("too junior" in r for r in R.judge(person(title="Junior Developer"), ROLE))
    assert any("different line" in r for r in R.judge(person(title="Marketing Manager"), ROLE))
    assert any("years" in r for r in R.judge(person(years=2), ROLE))
    assert any("state" in r for r in R.judge(person(based="Oakland, CA"), ROLE))
    assert any("hourly" in r for r in R.judge(person(availability="hourly only"), ROLE))
    assert R.judge(person(rejected="turned down at Screening for this client"), ROLE)


def test_product_owner_is_not_a_founder_and_unknown_things_never_remove():
    assert not any("founder" in r for r in R.judge(person(title="Technical Product Owner"), ROLE))
    assert R.judge(person(title="", company="", based="", years=None, availability=""), ROLE) == []


def test_outsourcing_only_when_the_role_says_so():
    facts = {"devhouse": {"kind": "IT outsourcing firm", "size": "mid-size"}}
    assert R.judge(person(company="DevHouse"), ROLE, facts) == []
    assert R.judge(person(company="DevHouse"), dict(ROLE, outsourcing_out=True), facts)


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


def test_own_projects_are_self_employed():
    assert any("themselves" in r for r in R.judge(person(company="Independent Projects"), ROLE))
    assert any("themselves" in r for r in R.judge(person(company="JoBuildsApps.com"), ROLE))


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
    assert "not a fit 10" in out and calls["download"] == 0
    rows = (tmp_path / "fit_12345.csv").read_text(encoding="utf-8-sig").splitlines()[1:]
    ids = [r.split(",")[0] for r in rows]
    assert ids == [c["id"] for _, c in sorted(people, key=lambda p: p[0]["attributes"]["created-at"], reverse=True)]


def test_reason_tags_group_reasons_into_four_tags():
    us = {"countries": ["US"], "exclude_states": ["CA"], "exclude_metros": ["new york"]}
    assert R.reason_tags([]) == []
    assert R.reason_tags(["works at a big company (Bigco); this role is a small startup team",
                          "lives in a state this client cannot hire in (Los Angeles, CA)"], us) == \
        ["cleaner: big company", "cleaner: location"]
    assert R.reason_tags(["lives in a metro area this role leaves out (Brooklyn)"], us) == ["cleaner: location"]
    assert R.reason_tags(["lives outside where this role hires (Toronto)"], us) == ["cleaner: outside US"]
    assert R.reason_tags(["lives outside where this role hires (Toronto)"], {"countries": ["US", "CA"]}) == \
        ["cleaner: outside country"]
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
