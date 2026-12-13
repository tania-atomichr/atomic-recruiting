---
name: tt-screening-criteria
description: Draft a job's Teamtailor AI screening criteria (the Inbox-stage trigger "Automatically evaluate them against your screening criteria") from the role's Client Portal brief and its applicant-cleaner settings. Each criterion is a title plus a description of at most 150 characters that Teamtailor's AI can check from the resume and the application answers alone: location, pay, core experience, setting, English, and the career paths that don't fit. Content only, ready to paste; it writes nothing to Teamtailor. Use when Tania asks for screening criteria, the ATS double check, or the Inbox evaluation for a role.
---

# tt-screening-criteria: the ATS double check for a role

Teamtailor can score each applicant who lands in **Inbox** against a short list of criteria. That score is a
second opinion next to the applicant-cleaner and applicant-tiering, never the decision: the cleaner and tiering
still decide who goes to To reject, and Tania approves. This skill writes those criteria so they agree with the
cleaner's rules and can actually be checked.

## Teamtailor's limits (why the wording is so tight)

- Each criterion is a **Title** plus a **description of at most 150 characters**.
- The AI sees **only the resume and the application answers**. A criterion it can't check there (culture fit,
  motivation, how they'd do in an interview) gives noise: leave it out.
- Each one reads as **pass or fail**. Partial bands ("up to 30% over is partial") don't fit in 150 characters:
  the in-between cases are tiering's job.

## Steps

1. **Read the role.** The portal brief (`get_brief` for the role) and, if the cleaner ran on the job, its entry
   in `fit_roles.json` in the state folder (market, excluded states and metros, pay range, `min_years`, English,
   `environment` / `company_sizes`, `services_out`, `family_also`). The settings already hold Tania's calls for
   this role (for example "testing only is out", "no California"): the criteria must agree with them.
2. **Draft 4 to 6 criteria**, one fact each, in this order, leaving out any the brief doesn't support:
   | Title | What it checks |
   |---|---|
   | Location | Where they live, per the location answer or resume, against the market; name the places that are out (excluded states/metros, other regions) |
   | Pay | The pay answer at or below the top of the range, with the currency and period (give month and year for a yearly range). Always end with "A blank or unclear answer is not a mismatch." |
   | Core experience | Years and the core work from the brief's must-haves, in resume words (what they did, not titles), "per resume" |
   | The careers that don't fit | Only when the brief or Tania names one (testing only, support only, visual-only design). Name the way in that still counts (QA that writes requirements) |
   | Setting | The kind and size of company the recent roles must be at (a software product company, an early-stage startup), and the ones that are out (agency, consultancy, outsourcing firm, large enterprise) |
   | English | Only when the role needs it (skip it for US roles): advanced, fluent, C1/C2, 8/10+ in the application, or work at an English-speaking company |
3. **Check them:** write them to a JSON file `{"Title": "description"}` and run
   `python3 scripts/check_criteria.py criteria.json`. Fix every FAIL (too long, unverifiable words, a pay line
   without the blank rule) and run it again.
4. **Show them to Tania** as Title + description, each with its character count, ready to paste. Say which
   brief or settings line each one comes from when it's not obvious, and name any criterion you dropped to fit.

## Writing rules

- Plain, checkable facts: numbers, places, company kinds, the work as a resume would say it.
- Missing information is never a mismatch: say so on Pay, and write the others so a blank answer can't fail them.
- Never a person's name, and never the client's people. Use the client's name only where the job post already
  uses it.
- Never a criterion that only repeats another (core years and seniority are one criterion).
- Don't add a criterion the cleaner and tiering would disagree with. If the brief and the settings disagree,
  ask Tania which holds before writing it.

## Example (made-up role)

Senior product designer for a seed-stage B2B SaaS, LATAM, USD 4,000 a month at most, 5+ years, web and mobile:

| Title | Description | Chars |
|---|---|---|
| Location | Lives in Latin America, per the location answer or resume. Not a fit if based in the US, Canada, Europe or elsewhere. | 117 |
| Pay | Pay expectation answer is USD 4,000/month (48,000/year) or less. A blank or unclear answer is not a mismatch. | 109 |
| Core experience | 5+ years as a product designer on B2B SaaS, with both web and native mobile (iOS/Android) products shipped, per resume. | 119 |
| Startup environment | Most recent role is at an early-stage startup or small product company, not an agency, consultancy or large enterprise. | 119 |
| English | English is advanced, fluent, C1/C2 or rated 8/10+ in the application, or they worked at a US or English-speaking company. | 121 |

## The trigger itself

Teamtailor's Inbox trigger must only **evaluate**. If it is set to also move, reject or message anyone, point it
out to Tania: nobody is moved into a stage with triggers or messaged without her yes.
