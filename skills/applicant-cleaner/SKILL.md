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
| `cleaner: other` | any other rule: line of work, company type, years, pay, English, availability |

A person can get several. The tags are facts, never a verdict: Teamtailor keeps tags on the person across
jobs, so they start with `cleaner:` and the comment says for which job. It removes tags only in a
re-check, from someone it took out who no longer meets a rule (below). It never rejects or messages anyone,
and never comments twice on the same application. On a write it moves each sure-No into the job's **To reject**
column (where Tania checks and rejects in bulk), only when that column exists and has no triggers, and only from
an early column (Inbox, Reviewing): someone a person already moved on stays put. Inbox keeps only new applicants.

## It is a script, never an AI read

**Run `scripts/fit_role.py` and nothing else to judge people.** Never read applicants through the
Teamtailor connector, never split them across helper agents, never offer "the newest 40 only" or any
AI review: that is slow, costs credits, and is exactly what this skill replaces. A whole job runs in
minutes as one script.

It needs Python on the user's own computer, with THEIR OWN Teamtailor key in env
`TEAMTAILOR_API_KEY` (their personal `~/.claude/settings.json`). Teamtailor's API cannot be reached
from a cloud sandbox. If you cannot run the script there, say in one line: "Open Claude Code on your
own computer and I'll run the cleaner script there." If the key is missing, run **atomic-onboarding**
so they make their own key. Never ask for another person's key or folder. Do not offer another way.

How it reads each person, cheapest first: Teamtailor's own CV summary ("Current role: Title ·
Company"), the "Where are you based?" and availability answers, the "Open to" field, and their other applications. The CV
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

## The rules: judge the whole profile

A rule fires only on something it can read for sure. Anything unclear leaves the person in, for tiering.

Each rule is **fixed** or **flexible**, the same for every role:

- **Fixed** reasons can't change for this role. **One is enough** for a sure No.
- **Flexible** reasons could change, or a strong profile can outweigh them. **One alone keeps the person**
  for tiering. **Two or more together are a sure No** (a founder with steady jobs stays; a founder who also
  changed jobs 4 times in 5 years is out).

The comment lists **every** reason that fired, fixed and flexible, so the reviewer sees the whole picture.

### Fixed: one is enough

| Rule | Reads | Out when |
|---|---|---|
| One other line of work | every job in the last 4 years, from Teamtailor's CV summary | the whole recent career is in ONE other line of work: EVERY title in those 4 years is another profession, and they all share it (a test engineer the whole time, on a product role). **A title that isn't the role's own work or a path in the brief names is another profession, even one the cleaner has no name for** ("Senior Claims Adjuster", "E-Commerce Specialist", "Operations Analyst" on a product role): never unknown, never a reason to keep. Two titles share an unnamed profession when they match without seniority words. Executive, operations and administrative assistants are the operations line (an "Executive Assistant to the CEO" is an assistant, not a founder). A path into the role held at an employer outside the role's setting (project management at an outsourcing firm) isn't the brief's path, so it doesn't keep them, and it's set aside when finding the shared line. **The CV's own words beat the title**: when Teamtailor's CV summary shows the role's own work in three or more distinct phrases (for a product role: user research, discovery, prototyping, onboarding, roadmap, shipped features...), the title alone can't take them out and tiering reads them. Words another line of work also uses ("requirements", "release") don't count. The main line of work is the part of the title before any comma, dash or bracket ("Software Engineer, Program Operations" is an engineer): side words never decide it. A recent switch, two jobs at once where one is the role's kind of work, other jobs in different lines of work, or a title that names the role's own family or one of its own kinds of work ("Support Escalation Engineer" on a role that takes support) all stay. If the summary's dated jobs don't cover the 4 years, the rule doesn't run; dated study right before the first job covers that time (it is never a job or an employer, so a degree line is never read as one). "Last role:" is read like "Current role:", and a comma inside a company name ("Acme Company, Inc.") is part of the name. Lines of work it knows: qa, engineering, design, marketing, sales, recruiting, accounting, finance, data, support, translation, hospitality, healthcare, teaching, legal, and named professions (nurse, chef, translator...). **The role's own work is never another line of work**, under any name: a translator on a translation role, a financial advisor on a finance role, a nurse on a nursing role, and every path in the role read names (`family_also`, for example receptionist or support for a scheduling seat). A side duty is not a path in unless the brief says so: a QA career stays another line of work on a product role. Testing only is a different career path with different skills. Testing mixed with customer-facing support is left to tiering, because many roles sit close to customer success. QA is a way in only when the CV shows the person writing requirements (requirements, acceptance criteria, user stories, specs or business rules, two or more): then tiering reads them. A title's job noun decides: a "Product Tester" tests the product, which is QA work |
| Lives outside the market, not nearby | the location answer first (the standard "Where are you based?" question by id, or a similar wording in English or Spanish), placed by its country, US state or metro, or a major city with no country ("Milano" is Italy; a city name shared by two countries, like Guadalajara, places nobody). When the answer places nobody: Teamtailor's own profile location (filled from the resume or the apply form), then the phone's country code (+1 places nobody: it is the US, Canada and the Caribbean). Anyone still unplaced stays, and the summary lists them as **location unknown** for a person to review. A move they plan ("relocating to Mexico") isn't where they live | outside the role's market (a country or a region, like Mexico or LATAM) and not nearby. **On an on-site role nearby doesn't apply**: living outside the market is enough (`onsite`). A city only places the country: a commute check inside the country is left to tiering. **Nearby is one rule for every role:** the same part of the world (the Americas, Europe, Asia) and at most an hour apart, so about one flight away and working the same hours. For a Mexico role that is the US, Canada, Central America, Colombia, Ecuador, Peru, Cuba and Jamaica; Argentina, Brazil and Spain are not. Also an excluded US state or metro area, when the brief names one |
| Availability | Teamtailor's "Open to" field when it's filled, else the "What availability..." answer (underscores read as spaces, so "full_time and part_time" is both) | on a full-time role: hourly only, part-time only, or leadership roles only (leadership-only is fine on a manager-or-above seat). Open to full time, or to both, stays. Doesn't run on a part-time, contract or freelance role |
| English | every English signal together (a level word counts only next to English: "Spanish · native; English · B1" is B1 English, and upper-intermediate or B2+ is enough): each application answer that rates English (the job's own form and the general form, read as a score out of 10 where the answer is a number), the CV's English line, and the Teamtailor English level field | the role needs English, the readable signals point low, and nothing points to enough English. **Enough comes from the brief** (`english_min`, the self-rating out of 10 the role needs): 8 by default for a role that needs strong English, so 7 or lower, or basic, intermediate, A1, A2 or B1 on the CV or the field, is low. A role that needs only working English sets a lower number (for example 5): then only a rating under it, or basic, A1 or A2, is low. Enough means advanced, fluent, C1, C2 or upper-intermediate English written on the CV or the field, an employer in an English-speaking country, or a rating at or above `english_min` when no low level is written. **A level written on the CV or the field beats a self-rating**: "English: intermediate" with an 8/10 on the form is low. A level next to another language belongs to it, also without a separator ("Spanish — native English — intermediate" is intermediate English). A rating of 0 means the question was left unanswered and is skipped. Skipped when the role doesn't need English or no signal can be read |
| Another industry or setting | every employer in the last 4 years, and what the company list says about it | EVERY employer in those 4 years is known and far from the industry or setting THIS role's brief asks for (`environment` and `company_sizes`, read from the hiring company's own kind and setting). A kind the brief doesn't ask for (for a SaaS seat: a bank, a manufacturer, a translation agency, an ERP implementation firm), or a size the setting doesn't fit (for a small SaaS seat: an enterprise vendor like SAP or Microsoft, which is tech but a different environment). The target is always the role's own: for a marketing agency client, agency people match and a SaaS background is far; for a call-center role, a call center is the match. Judged by what the company list says the company does and how big it is. A company on the built-in big-company list (Microsoft, Capital One) is enterprise for sure, so on a setting that leaves enterprise out it is outside. **Why the setting matters:** the same title in a different setting is a different job with different skills. A product manager at an outsourcing or nearshore dev shop, a consultancy, an agency or a big enterprise does other work than one at a small product company, so on a product-company brief only a product company of the brief's size counts, whatever the title. Read from the CV this way: a software house, dev studio, nearshore or staff-augmentation firm is a services firm; product work on a company's own internal systems or ERP is a company in another business; an equipment maker is a manufacturer. **An employer the list doesn't know is placed from what the CV itself says**: first its own name ("Brightwave Marketing Agency", "Voxa Dubbing"), then the CV's words right after its name ("an enterprise procurement platform" is software; "implementations for enterprise clients" is a consultancy). Names after "clients including / such as" are the employer's clients, never what it does, and the reading stops at the next job's dates. If a CV file fails to download, a fresh link is fetched once. The CV file is opened only when a name says nothing. Freelance and self-employed work is left out, and a blank employer places nothing. Someone stays only for an employer no source can place, and only when it covers months no known off-setting job covers: an unknown side job in the same years as a known off-setting one saves nobody. Doesn't run when the brief gives no target |
| Works at the client | current company | the role's client |

### Flexible: two or more together

| Rule | Reads | Counts when |
|---|---|---|
| Fewer years than the brief asks | dates in Teamtailor's CV summary, school skipped (unknown = kept) | fewer than the brief's own minimum (`min_years`, read from each brief) |
| Job changes | every job ending in the last 5 years | more than 3 employers in 5 years. Freelance and self-employed work doesn't count. Doesn't run on a part-time, contract or freelance role |
| Founder or owner | current title only | their CURRENT title is founder, co-founder, owner or CEO of their own company (a Product Owner is not). A past founder with a regular job now doesn't count. Doesn't run when the brief names founder or startup-builder background as a plus (`founder_ok`), or on a part-time, contract or freelance role |
| Pay ask | the compensation answer, and its question's wording | more than 30% over the top of the brief's pay range. A range counts at its low end. Skipped with no range in the brief, another currency, a currency or period it can't read for sure (a bare "$", "pesos"), hourly against monthly, or "negotiable" |
| Too senior | current title | two or more levels above the role's own level (`level` from the brief: ic, manager, director, vp, executive). Director and Head of sit 2 up, VP 3, C-level 4, so on a hands-on seat a director is too senior and on a director seat only a C-level title is. "Manager" alone never counts (an Account Manager is hands-on) |
| Too junior | current title | intern, junior, student, on a senior or manager-and-above role |
| Staffing or marketplace | current company | staffing, recruiting firm, Toptal, Upwork, Turing... Never on a recruiting role, or when the brief's industry is staffing: there it's the right background |
| Outsourcing firm | current company | only when the role's settings say so (`outsourcing_out`), and never when the brief's industry is that kind of firm (a BPO on a call-center role) |
| Works now outside the setting | the newest job and what the company list (or the CV) says the employer does | their current employer is outside the role's industry or setting (a big bank or a Microsoft for a small SaaS seat), even when earlier employers fit: where they work now is the setting they're used to. Freelance work is left out |
| Nearby, outside the market | where they live, availability, every job and employer in the last 4 years, English, pay | living nearby counts as one flexible reason, and **each imperfect sign counts as one more**, because Tania only considers a perfect fit from outside the market: on a full-time role only, wants part-time, hourly, contract or freelance work only (someone who also offers full-time, or answers "both", has no sign) and freelance or contract jobs in the last 4 years; an employer that's a consultancy, outsourcing or staffing firm (unless the brief's industry is that kind of firm), or a known employer outside the role's industry or setting; English self-rating below 9 out of 10 when the role needs strong English, or below `english_min` when it needs only working English; a pay ask above the brief's range; their latest work in another line of work (a claims adjuster applying to a product role; an earlier job before a switch into the role's work is not a sign). So a perfect nearby fit stays, and nearby plus any sign or any other flexible reason is out. The comment reads "nearby but not perfect" with every sign found. A fact the rules can't read (an unknown employer, an open pay answer) is never a sign |

Never a rule here: a big company and working for themselves (freelance, self-employed, own projects).
Tiering scores those as soft reds. Also never: anything about who a person is (name, accent, nationality,
photo). The profile's location and the phone code only place someone the location answer can't.

## The role's settings: from the brief, never typed per search

`fit_roles.json` in the state folder, one entry per Teamtailor job id:

```json
{"<JOB_ID>": {"family": "product", "senior": false, "min_years": 2, "full_time": true,
  "client_names": ["<client>"], "outsourcing_out": false, "services_out": false, "founder_ok": false,
  "place": {"market": ["MX"], "exclude_states": [], "exclude_metros": []},
  "reject_tag": "easy reject: <role>",
  "pay": {"min": 2000, "max": 3000, "currency": "USD", "period": "month"},
  "english_needed": true, "english_min": 8,
  "level": "ic", "onsite": false, "family_also": [],
  "environment": ["software"], "company_sizes": ["startup", "scale-up", "mid-size"]}}
```

Fill it yourself from the role's brief in the client portal (`get_role` / `get_brief`): the title and level,
full time or not, the minimum years of experience the brief asks for (`min_years`), the hiring **market**
(a country code or a region: LATAM, North America, Central America, South America, Europe), the pay range with its currency and period, whether the job needs English, the
**environment**: the hiring company's own industry and setting, from the brief and the client's company page
(`environment`: the kinds of company the work happens in, "software" for any software or tech company, or the
brief's own words such as "marketing agency" or "call center"; `company_sizes`: the sizes in the company list's
words, startup, scale-up, mid-size, enterprise, that fit its setting, left empty when size doesn't matter). Show
the environment in the role read so Tania confirms it with the market. Named targets the cleaner knows in
every wording the company list uses: software, marketing agency, call center, finance, staffing, healthcare,
real estate; any other word is matched as written. Also from the brief: `level` (ic, manager, director, vp,
executive: the seat's own level), `onsite` (true when the role is on-site), `english_min` (the self-rating out
of 10 the role's English needs: 8 for strong English, lower for working English), `full_time` (false for a
part-time, contract or freelance seat), and `family_also`: every path into the role the role read names, as
lines of work (support, receptionist, qa...), so those careers count as the role's own work. Also whether it names founder or startup-builder background as a plus (`founder_ok`), and the client's name. `services_out` is true when the brief is a product company (a small SaaS seat): then a consultancy, outsourcing firm, IT services firm or agency is the wrong setting even when the work is software, and an employer the company list doesn't know counts as one when its own name says so ("IT consulting firm", "Acme Consulting"). A side duty or a sourcing persona is never a path in: a product brief that works with QA and Support keeps `family_also` empty, so a whole career in testing is another line of work. `reject_tag` is the tag
the team puts on this role's easy rejects, if it uses one (a re-check takes it off). Write the source in `_from`.

**Nothing is typed per role.** The market comes from the brief and Tania confirms it with the role read.
Nearby places and other lines of work follow the general rules above, never a list for one role. Older
settings with `nearby` or `not_fit` still load, but the script no longer reads them and says so. Older settings with
`needs_tech_company` and `industries_ok` read as `environment` ["software"] plus those industries. For everything else, **do not ask the user setup questions**: what
the brief does not say is simply left out (that rule does not run), and the summary says which rules ran. A job with no
entry runs on what the Teamtailor job alone says (family and level from its title, full time or not from its
employment type, on-site from its remote status), with no market, pay, English, years, industry or client rule:
nothing about the client is guessed.

Families: software engineering, product, design, marketing, recruiting, accounting, sales, data, support,
operations (scheduling, dispatch, admin and assistant seats). Any line of work the cleaner knows can also be the
family (finance, translation, healthcare, teaching, legal...).
Metro names: new york, seattle, boston, washington dc, san francisco, los angeles. Older settings with
`place.countries` still work: those countries are the market.

## Steps

0. **Check first, a few seconds:** `python3 scripts/fit_role.py --check`. If it prints `STOP: ...`, show
   that line word for word and stop: the usual fixes are "run atomic-onboarding" or "add api.na.teamtailor.com in your
   Claude settings > Capabilities". Never offer the Teamtailor connector, helper agents or "the newest N"
   as a way round it.
1. **Job id** from the job's link (`.../jobs/<JOB_ID>/...`).
2. **Settings.** If `fit_roles.json` has no entry for the job, write one from the brief (above), with the
   market Tania confirmed.
3. **Dry run.** Always first:
   ```bash
   python3 scripts/fit_role.py JOB_ID            # add --n 100 for the newest 100 only
   ```
4. **Companies, without asking.** The industry-and-setting and English rules need each employer's kind and
   country. If `fit_unknown_companies_<JOB_ID>.json` has names and the sourcing
   app's `company_facts` tool is connected, ask it for those names with `place: true`, save the answer as
   a JSON file, and run the dry run again with `--facts that-file.json`. If it is not connected, skip this
   step and say how many companies were unknown. The facts are kept in `fit_companies.json` for every later role.
5. **One summary, like the list cleaner:** sure no, stay for tiering, left alone, the top reasons, and sure no per
   spam-scan pile (likely fake, possibly fake, auto-applied, no scan tag). Check about 20 rows of `fit_<JOB_ID>.csv` yourself against the summary line and say how many were read
   wrong. Do not hand the user a list to review.
6. **Ask once: "Add a sure-No comment and reason tags to these N applicants, and move them to To reject, in Teamtailor?"** Show the
   reason-tag counts from the dry run. Only on a clear yes:
   ```bash
   python3 scripts/fit_role.py JOB_ID --write
   ```
7. **Report what was written**: comments written, applications that already had one (skipped), and people
   tagged. To tag people a past run already commented on, without new comments, list their candidate ids
   in a file and run `python3 scripts/fit_role.py JOB_ID --write --tags-only --ids ids.txt`.
8. **When a rule changes after a role was cleaned, re-check, without waiting to be asked.** A rule changes
   when this skill changes or the role's settings change (a new market, a pay range, a years minimum). Update
   `fit_roles.json`, then re-judge everyone an earlier run took out of this role (its memory, the
   `cleaner:` tags or the role's `reject_tag`):
   ```bash
   python3 scripts/fit_role.py JOB_ID --recheck           # dry run: who no longer meets any rule
   ```
   Show the list (name and the reason they were taken out) and ask once: "Correct these N applicants in
   Teamtailor?" On a yes, `--recheck --write` takes the cleaner's tags and the reject tag off each one and
   adds one comment that opens "Correction: not an easy reject for this role" and names the reason that no
   longer holds. They stay where they are, for tiering. List them in the report. Tags sit on the person, so a
   correction takes the cleaner's tags off for every role: say so if the person applied to other roles.

## The comment

One per application, on that application only:

> Not a fit for this role on first read (Product Specialist | Remote): founder or owner of their own company
> (Founder); 5 employers in the last 5 years. Rules only
> (jobs, place, years, pay, English, availability), no AI. About this application only: their other
> applications are not touched.

If a recruiter disagrees, they simply keep the person: the cleaner never writes on that application again
(`fit_commented.json` in the state folder, and it checks the application's comments before writing).

## Tests

`python3 -m pytest -q scripts/test_fit_rules.py`. Made-up people and companies only: this repo is public.
