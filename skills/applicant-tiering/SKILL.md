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
- Also write WHO DOESN'T FIT from the brief: its level (IC or lead, years), the company size and stage, and its "less aligned if" or non-fit list. Titles that signal those (for example a product manager with formal authority at a large company, for a mid-level IC seat at a small startup) are a hard red on core or seniority.
- Show Tania this role read (core, paths in, who doesn't fit, level) in a few lines and wait for her yes before scoring anyone. Scoring starts only from a role read she confirmed.
- Check the job's pipeline has these stages: Inbox, To reject, Reviewing, Clean, Previously screened. If one is missing, tell Tania which one to add (or add it with no triggers when she asks). Before moving anyone, check the target stage's triggers: **never move anyone into a stage with a trigger that messages, moves or rejects people**; tell Tania instead. A screening-only trigger (`CandidateScreening`, Teamtailor's AI scoring) is fine.
- Nothing is moved, commented or tagged without Tania's yes on this run.
- The role read names the hiring MARKET as a country or region (for example Mexico, or LATAM), for Tania to confirm. If the brief doesn't say, ask Tania before scoring. NEARBY is the same for every role, never a list for one role: the same part of the world and at most an hour apart (for a Mexico role, the US, Canada, Central America, Colombia, Ecuador and Peru).
- Judge each title by its main line of work, the job noun before any comma or dash ("Software Engineer, Program Operations" is an engineer), never by side words. Never write a list of professions for one role: what fits comes from the role read's core work and paths in.
- Run the applicant-cleaner skill first to take out the easy rejects. Tier only who's left.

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

**Location** follows the role's brief only. Ignore location lines in her scorer notes written for other searches. Someone nearby but outside the role's market is a red that puts them in D, unless every other area is green: then keep the tier they'd have, mark Location yellow and flag them to Tania as a location exception.

- **Core skills:** judge against the CORE work, not side duties. Red when they do a different specialization, show none of the required skills, or their career is a neighbouring job that only touches the craft (including a career spent in one of the role's side duties). A deep specialist applying to a generalist role is a mismatch. A career in one of the brief's named paths into the role, with that path's qualifier shown, is never a neighbouring job: core is yellow until the stretch into the core work is shown (for example written requirements for a support lead), and green once it is. Judge a skill by what it was done on, not by matching words: user stories or testing on a manufacturer's eCommerce catalog are not the same path as user stories on a software product. A neighbouring title stays red when the bullets only list the brief's words; when the bullets show the person doing the core work themselves (ran user research, shipped features, wrote the requirements) at a company in the brief's setting, Core is yellow, not red: judge the work, not the title. Testing only, or testing and support, is a different career with different skills, not a way in: red on Core unless the CV shows them writing requirements. Judge a title by its bullets: a big title over small work, or a small title over the core work, scores by the work. Product work on an internal tool used only by the company's own staff (an ERP, an internal system) is yellow, not green, because it had no outside customers. Where a LinkedIn profile is available, compare its titles with the CV's, and score by the LinkedIn title when the CV retitled the same job.
- **Core is judged by the work, never by company size.** A big-company title over core work (a PM writing PRDs at Microsoft) is green or yellow on Core; the big company goes on Environment only, so it is never counted twice.
- **Seniority:** years count from when they started this kind of work, adding up years across all the paths the brief names. Unless the role itself is freelance, freelance or self-employed years can't be corroborated, so they don't count as full years: core work shown only in freelance is yellow on Core at best, and Seniority is judged on employed years in the core work. A current employed role that started this year is too new to carry Seniority alone. Red when the role needs a lead and they've never led, real years are clearly short, or they're 2+ levels above an IC role. 1 level above is yellow. Levels come from managing people or holding formal authority (direct reports, a manager of PMs, Head of), never from the word "Senior": a Senior Business Analyst or Senior Product Manager with no reports is an individual contributor. Founder and freelancer titles aren't automatically senior.
- **Environment:** red when roughly the last 5 years were at a clearly wrong kind of company (for a SaaS product role: consultancies, software factories, outsourcing and nearshore dev shops, agencies, big corporates). The reason is the setting: the same title in a different setting is a different job with different skills, so judge where the work was done, not the title. Recent freelance can be red for a product company. Early-career freelance, consulting or founder work, and any background the brief calls a plus, never count. A small team with no process, where they built the process, is yellow even at a non-software company, because it's the opposite of a big structured company.
- **Industry:** always scored, never "not required". Judge the employer's own business over about the last 2 years, not its clients (a PM at a translation company that serves a SaaS is translation). Green: the brief's industry or a nice-to-have industry. Yellow: a nearby industry. Soft red: an unrelated industry. Near and far are always measured from the hiring company's own business: for a SaaS seat, another software company or a software services firm is yellow and a bank or a distributor is red; for a bank's finance seat, the bank is green and a SaaS company is the far one. Grey: nothing shown.
- **English:** fine via a US or English-speaking company, a fluent English profile or a certificate. Red only when required and nothing supports it. A Spanish profile alone isn't red. When the application asks them to rate their English, a self-rating of 7/10 or lower is yellow on roles that need strong English, even if the CV says advanced or fluent. 8/10 or higher, C1 or C2, or a certificate is green. On a role that needs strong English, a written B2 (on the CV, the profile or in their own words) is below what's needed: a hard red, even next to a higher self-rating. Upper-intermediate or B2+ is yellow. A self-rating of 0 means they left the question unanswered: read it as no answer, never as weak English.
- **Education:** never holds anyone.
- **Trajectory:** on a part-time, contract or freelance role, many short clients are normal: score Trajectory grey there. Otherwise, count every employer since 5 years ago, listed. Red with more than 3 employers, or a recent unexplained gap. Two short jobs in a row is yellow. A promotion at the same company is one employer. Two current jobs at once, with neither labelled part-time, freelance or contract, is yellow, with the comment line "two current jobs at once, ask which is full-time". Side freelancing next to a real job still isn't a flag when one of the jobs is clearly the side gig.
- **Other red flags:** do not contact, their own words saying weak English, living outside where the search hires, one level above on searches that turn it on.
- Side freelancing next to a real job is never a flag.

Mark each red flag **hard** (can't change: core skills, years in the core work, English below what's needed, location for on-site or a time zone that can't cover the hours, do not contact) or **soft** (could open up: nearby time zone on a remote role, company type, job changes or gaps, current founder or freelance work, 2+ levels above).

## 3. Tier (check in this order)
1. ⛔ **D:** any hard red, or 3+ reds
2. 🥉 **C:** 1 or 2 soft reds, or yellow on all three of Core skills, Seniority and English
3. 🥇 **A:** no reds or yellows, and Core skills, Seniority and English all green (grey allowed only on the other areas)
4. 🥈 **B:** everyone else with no reds

Tier belongs to the role, so it lives in the stage and the comment, never in a tag (tags follow the person to every job).

## 4. Stage
- Inbox: only new applicants nobody has run the cleaner or tiering on. Nothing processed waits here, so a bulk action on Inbox never hits someone who applied an hour ago.
- To reject: the cleaner's sure-No's and Tier D, for Tania to check and reject in bulk. Anyone she wants to keep from D she moves out by hand.
- Reviewing: C, the real maybes
- Clean: A and B, ready to screen
- Previously screened: anyone screened before, whatever the tier
Only move people out of early columns (Inbox, Reviewing): someone a person already moved further on stays where they are.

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

Never override a written rule by hand. If you think a rule gives the wrong answer for someone, keep the rule's color and tier, and flag that person to Tania with the reason.

When Tania disagrees with a tier, first show which written rule should have caught it. If the rules as written cover it, fix the read and re-check everyone with the same miss. If they don't, propose a general rule line (never role-specific) and let her decide.