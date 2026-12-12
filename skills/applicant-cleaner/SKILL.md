---
name: applicant-cleaner
description: >-
  Take the sure-No applicants out of a Teamtailor job before anyone (or the ATS's AI) reads them, with a
  script and rules only (like the list cleaner, no AI reading people), and keep anyone unclear for
  applicant-tiering. Reads Teamtailor's own CV summary (jobs over the last 4 years), where they live
  against the role's market (their "Where are you based?" answer), the pay ask, the English self-rating,
  availability, years worked, and whether this client already turned them down at screening or later.
  Writes ONE comment on each sure-No application and reason tags (location, outside the market, other) on
  the person. Use when someone asks to clean, filter, pre-screen or trim a role's applicants before
  tiering, like the sourcing app's list cleaner. Not a fit score (that is applicant-tiering or
  candidate-fit-score) and not for fake applicants (applicant-spam-scan). Dry run first; writes only on a yes.
---

# Applicant cleaner (one role)

The applicant version of the sourcing app's list cleaner. Its one job: **cheaply take out the applicants
who are a sure No, so nobody spends review time or ATS AI credits on them.** Anyone unclear stays:
**applicant-tiering** runs next on whoever is left and scores the soft cases (a big company, freelance
work, a nearby country, a recent career switch). It is not about fake or real (that is
**applicant-spam-scan**), and it does not score or rank anyone.

**It writes two things on each sure-No applicant:** one comment on the application (Teamtailor's Job
comment, tied to that one job application), naming the role and the reason, and **reason tags** on the
person that state why the cleaner took them out:

| Tag | When |
|---|---|
| `cleaner: location` | lives in a state or big-city area the role leaves out |
| `cleaner: outside MX` | lives outside the role's market and not nearby (`cleaner: outside <country or region>`, or `outside market` when the market lists several) |
| `cleaner: other` | any other rule: line of work, company type, years, pay, English, availability, turned down before by this client |

A person can get several. The tags are facts, never a verdict: Teamtailor keeps tags on the person across
jobs, so they start with `cleaner:` and the comment says for which job. It never removes a tag, never
moves, rejects or messages anyone, and never comments twice on the same application.

## It is a script, never an AI read

**Run `scripts/fit_role.py` and nothing else to judge people.** Never read applicants through the
Teamtailor connector, never split them across helper agents, never offer "the newest 40 only" or any
AI review: that is slow, costs credits, and is exactly what this skill replaces. A whole job runs in
minutes as one script.

It needs Python on the user's own computer, where the Teamtailor key lives (the folder with
`teamtailor_flag.py`, or `TEAMTAILOR_API_KEY`). Teamtailor's API cannot be reached from a cloud
sandbox. If you cannot run the script there, say in one line: "Add the folder that has
teamtailor_flag.py (Add folder in the desktop app) and I'll run the cleaner script." Then stop. Do not
offer another way.

How it reads each person, cheapest first: Teamtailor's own CV summary ("Current role: Title ·
Company"), the "Where are you based?" and availability answers, and their other applications. The CV
file is never downloaded: someone with no current job in Teamtailor's summary is simply kept. Six
applicants are read at once within Teamtailor's rate limit; about 250 applicants take a few minutes.

Run it in the background with its output in a log (`python3 scripts/fit_role.py JOB_ID > fit_run.log 2>&1`),
and every minute or so tell the user the latest `PROGRESS n of N read` line, so nobody waits on a spinner.

Rules only. No model reads an applicant. The only model use is placing a company the sourcing app has
never seen (kind and size), once per company, through the app's `company_facts` tool, and the answer is
saved for every later role.

It reads the applicant the same way the spam scan does (`../applicant-spam-scan/scripts/teamtailor_flag.py`)
and keeps its memory in the same state folder. It needs Python 3 with `requests` and `pypdf`, and the
Teamtailor API key the **teamtailor-connect** skill uses.

## The rules

A rule fires only on something it can read for sure. Anything unclear leaves the person in, for tiering.

| Rule | Reads | Out when |
|---|---|---|
| Different line of work | every job in the last 4 years, from Teamtailor's CV summary | EVERY title in those 4 years is clearly another profession (a nurse or a marketing manager on a product role). A recent switch, or two jobs at once where one is the role's kind of work, stays. A generic title on its own ("Operations Analyst") stays. If the summary's dated jobs don't cover the whole 4 years, the rule doesn't run |
| Not a tech company | every employer in the last 4 years, and its kind in the company list | EVERY employer in those 4 years is known and none is a software or tech company. Consultancies and agencies stay, and so does anyone with an employer the list doesn't know. Doesn't run when the brief asks for that industry or company type (`industries_ok`), or when the role's work isn't at tech companies (`needs_tech_company`) |
| Lives outside the market | the location answer ONLY (the standard "Where are you based?" question by id, or a similar wording in English or Spanish) | outside the role's market (a country or a region from the brief, like Mexico or LATAM) AND not nearby. Nearby means the same part of the world and at most an hour apart, about one flight away (Costa Rica or Colombia for a Mexico role): they stay, and tiering decides whether they are a great enough fit. Also an excluded US state or metro area, when the brief names one |
| Pay ask | the compensation answer, and its question's wording | more than 30% over the top of the brief's pay range. A range counts at its low end. Skipped with no range in the brief, another currency, a currency or period it can't read for sure (a bare "$", "pesos"), hourly against monthly, or "negotiable" |
| English | the English self-rating answer (out of 10) | the role needs English, they rate themselves 7 or lower, and nothing else supports their English: no advanced or fluent English in the CV summary and no employer in an English-speaking country. Skipped when the role doesn't need English or the rating isn't on a scale of 10 |
| Availability | the "What availability..." answer | on a full-time role: hourly only, part-time only, or leadership roles only. Open to full time stays |
| Too senior | current title | VP, Director, CTO, Chief, Head of, when the role is a hands-on seat |
| Too junior | current title | intern, junior, student, on a senior role |
| Founder or owner | current title only | their CURRENT title is founder, co-founder, owner or CEO of their own company (a Product Owner is not). A past founder with a regular job now stays. Doesn't run when the brief names founder or startup-builder background as a plus (`founder_ok`) |
| Staffing or marketplace | current company | staffing, recruiting firm, Toptal, Upwork, Turing... |
| Works at the client | current company | the role's client |
| Outsourcing firm | current company | only when the role's settings say so (`outsourcing_out`) |
| Too few years | dates in Teamtailor's CV summary, school skipped (unknown = kept) | fewer than `min_years` (a senior role: 4) |
| Turned down before | the person's other applications | rejected at Screening or later by the same client in the last 6 months (Inbox or review rejections do not count) |

Never a rule here: a big company and working for themselves (freelance, self-employed, own projects).
Tiering scores those as soft reds. Also never: anything about who a person is (name, accent, nationality,
photo), and the profile's country field (applicants pick anything).

## The role's settings: from the brief, never typed per search

`fit_roles.json` in the state folder, one entry per Teamtailor job id:

```json
{"<JOB_ID>": {"family": "product", "senior": false, "min_years": 2, "full_time": true,
  "client_names": ["<client>"], "outsourcing_out": false, "founder_ok": false,
  "place": {"market": ["MX"], "nearby": [], "exclude_states": [], "exclude_metros": []},
  "pay": {"min": 2000, "max": 3000, "currency": "USD", "period": "month"},
  "english_needed": true, "needs_tech_company": true, "industries_ok": []}}
```

Fill it yourself from the role's brief in the client portal (`get_role` / `get_brief`): the title and level,
full time or not, the hiring **market** (a country code or a region: LATAM, North America, Central America,
South America, Europe), the pay range with its currency and period, whether the job needs English, the
industries or company types the brief asks for, whether it names founder or startup-builder background as a plus (`founder_ok`), and the client's name. `nearby` lists any extra country the
brief says is fine. Write the source in `_from`. **Do not ask the user setup questions**: what the brief does
not say is simply left out (that rule does not run), and the summary says which rules ran. A job with no
entry runs on what the Teamtailor job alone says (family and level from its title, the tech-company rule for
engineering, product, design and data roles), with no market, pay, English or client rule.

Families: software engineering, product, design, marketing, recruiting, accounting, sales, data, support.
Metro names: new york, seattle, boston, washington dc, san francisco, los angeles. Older settings with
`place.countries` still work: those countries are the market.

## Steps

0. **Check first, a few seconds:** `python3 scripts/fit_role.py --check`. If it prints `STOP: ...`, show
   that line word for word and stop: the usual fixes are "run atomic-onboarding" or "add api.na.teamtailor.com in your
   Claude settings > Capabilities". Never offer the Teamtailor connector, helper agents or "the newest N"
   as a way round it.
1. **Job id** from the job's link (`.../jobs/<JOB_ID>/...`).
2. **Settings.** If `fit_roles.json` has no entry for the job, write one from the brief (above).
3. **Dry run.** Always first:
   ```bash
   python3 scripts/fit_role.py JOB_ID            # add --n 100 for the newest 100 only
   ```
4. **Companies, without asking.** The tech-company and English rules need each employer's kind and
   country. If `fit_unknown_companies_<JOB_ID>.json` has names and the sourcing
   app's `company_facts` tool is connected, ask it for those names with `place: true`, save the answer as
   a JSON file, and run the dry run again with `--facts that-file.json`. If it is not connected, skip this
   step and say how many companies were unknown. The facts are kept in `fit_companies.json` for every later role.
5. **One summary, like the list cleaner:** sure no, stay for tiering, left alone, the top reasons, and sure no per
   spam-scan pile (likely fake, possibly fake, auto-applied, no scan tag). Check about 20 rows of `fit_<JOB_ID>.csv` yourself against the summary line and say how many were read
   wrong. Do not hand the user a list to review.
6. **Ask once: "Add a sure-No comment and reason tags to these N applicants in Teamtailor?"** Show the
   reason-tag counts from the dry run. Only on a clear yes:
   ```bash
   python3 scripts/fit_role.py JOB_ID --write
   ```
7. **Report what was written**: comments written, applications that already had one (skipped), and people
   tagged. To tag people a past run already commented on, without new comments, list their candidate ids
   in a file and run `python3 scripts/fit_role.py JOB_ID --write --tags-only --ids ids.txt`.

## The comment

One per application, on that application only:

> Not a fit for this role on first read (Product Specialist | Remote): lives outside this role's market
> (Madrid, Spain); asks for 6,000 USD a month, more than 30% over the top of this role's range. Rules only
> (jobs, place, years, pay, English, availability), no AI. About this application only: their other
> applications are not touched.

If a recruiter disagrees, they simply keep the person: the cleaner never writes on that application again
(`fit_commented.json` in the state folder, and it checks the application's comments before writing).

## Tests

`python3 -m pytest -q scripts/test_fit_rules.py`. Made-up people and companies only: this repo is public.
