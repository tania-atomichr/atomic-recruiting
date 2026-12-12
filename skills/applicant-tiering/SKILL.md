---
name: "applicant-tiering"
description: "Tier and sort a Teamtailor job's applicants A to D with Tania's scorer rules against the role's Client Portal brief, with stages and emoji comments. Use for any role's applicant screening."
---

# Applicant tiering (any role)

One method for every role. Never add role-specific rule lines: read the role's brief and apply the general rules below.

## 0. Before you start
- Find the Teamtailor job and its Client Portal role. Read the portal brief (get_brief), not the Teamtailor job post.
- From the brief, write down in 3 to 5 lines: the CORE work of the role, its SIDE duties, required vs preferred skills, years, English level, where it hires, remote or on-site, generalist or specialist.
- Also list every PATH INTO the role the brief names: read its must-have years line and its candidate personas, not only the task list. Each named path (for example support escalation, implementation, QA) is a way in, even when the task list makes it look like a side duty.
- Check the job's pipeline has these stages: Previously screened, Clean, Reviewing, Inbox. If one is missing, tell Tania which one to add.
- Nothing is moved, commented or tagged without Tania's yes on this run.

## 1. Previously screened
For every applicant, look for an earlier screen on any job: a call, meeting transcript, recorded video, scorecard or screening stage. If found, they go to the Previously screened stage (Tania reviews it first, so a match can go to the client without a new call). Don't put this in the comment.

## 2. Score each applicant with the scorer rules, as written
An area is a red flag (Unmet) only on a fact against the brief. Missing info is never a flag.

Every applicant gets a color on all 7 areas (Core skills, Seniority, Environment, Industry, English, Education, Trajectory), plus a Location line. Colors follow her sourcing app:
- ⚪ **Grey:** not assessed, left out of the score. Also grey: a red or yellow with no evidence behind it, and Core, Seniority or English on a thin profile without clear proof.
- ✅ **Green:** met. A preferred item they have also counts as green.
- ⚠️ **Yellow:** partial. Half points, never a red flag.
- 🚩 **Red:** proven mismatch, marked Soft or Hard. Red without proof only for Core when none of the required skills appear anywhere, and for Education when none is listed (an Education red never holds anyone). A yellow becomes red when your own reasoning calls it a mismatch.

**Score:** green 1, yellow 0.5, red 0, grey left out. Location gets a line but no points. The score sorts people inside a tier.

**Location** follows the role's brief only. Ignore location lines in her scorer notes written for other searches.

- **Core skills:** judge against the CORE work, not side duties. Red when they do a different specialization, show none of the required skills, or their career is a neighbouring job that only touches the craft (including a career spent in one of the role's side duties). A deep specialist applying to a generalist role is a mismatch. A career in one of the brief's named paths into the role, with that path's qualifier shown, is never a neighbouring job: core is yellow until the stretch into the core work is shown (for example written requirements for a support lead), and green once it is.
- **Seniority:** years count from when they started this kind of work, adding up years across all the paths the brief names. Red when the role needs a lead and they've never led, real years are clearly short, or they're 2+ levels above an IC role. 1 level above is yellow. Founder and freelancer titles aren't automatically senior.
- **Environment:** red when roughly the last 5 years were at a clearly wrong kind of company (for a SaaS product role: consultancies, software factories, big corporates). Recent freelance can be red for a product company. Early-career freelance, consulting or founder work, and any background the brief calls a plus, never count.
- **Industry:** red only when the brief requires it and their last 2 years are outside it.
- **English:** fine via a US or English-speaking company, a fluent English profile or a certificate. Red only when required and nothing supports it. A Spanish profile alone isn't red.
- **Education:** never holds anyone.
- **Trajectory:** count every employer since 5 years ago, listed. Red with more than 3 employers, or a recent unexplained gap. Two short jobs in a row is yellow. A promotion at the same company is one employer.
- **Other red flags:** do not contact, their own words saying weak English, living outside where the search hires, one level above on searches that turn it on.
- Side freelancing next to a real job is never a flag.

Mark each red flag **hard** (can't change: core skills, years in the core work, English below what's needed, location for on-site or a time zone that can't cover the hours, do not contact) or **soft** (could open up: nearby time zone on a remote role, company type, job changes or gaps, current founder or freelance work, 2+ levels above).

## 3. Tier (check in this order)
1. ⛔ **D:** any hard red, or 3+ reds
2. 🥉 **C:** 1 or 2 soft reds
3. 🥇 **A:** no reds or yellows, and Core skills, Seniority and English all green (grey allowed only on the other areas)
4. 🥈 **B:** everyone else with no reds

Tier belongs to the role, so it lives in the stage and the comment, never in a tag (tags follow the person to every job).

## 4. Stage
- Previously screened: anyone screened before, whatever the tier
- Clean: A and B
- Reviewing: C
- Inbox: D, for Tania to reject in bulk

## 5. Comment (one per applicant)
Tier line, score line, then one line per area in this order: Core skills, Seniority, Environment, Industry, English, Education, Trajectory, Location.
```
🥈 Tier B
Score 5.5 of 6 assessed
✅ Core skills: SaaS support and implementation
✅ Seniority: 4 years in this work
✅ Environment: SaaS companies since 2021
⚪ Industry: not shown
✅ English: US company
⚪ Education: not listed
⚠️ Trajectory: two short jobs in a row
✅ Location: lives in Mexico
```
For a red: `🚩 Soft: Environment: about 6 years at consulting firms`. One fact per line, plain words, no "red flag" wording.

## 6. Person-level facts
Facts true for every role go in Teamtailor person fields, only when the profile shows them: English level, years of experience, stability, agency/startup experience, workplace wanted, salary expectation. Tags only for lasting facts: low english (their own words), dont contact, Likely fake.

## 7. How to run it cheaply
1. Score 5 applicants first and show Tania the tiers and comments.
2. Settle any rule or format change on those 5.
3. Then run the full list once, and report counts per stage.

When Tania disagrees with a tier, first show which written rule should have caught it. If the rules as written cover it, fix the read and re-check everyone with the same miss. If they don't, propose a general rule line (never role-specific) and let her decide.
