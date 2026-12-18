# atomic-recruiting — the atomic✳HR recruiting plugin

SOP: what this plugin is, how to install it, and how to use every skill. Audience: the whole atomic✳HR team.

**What this is.** A set of Claude skills that runs the operating system around sourcing: setting up a role, posting it to Teamtailor, seeding it with candidates, and packaging candidates for clients. The sourcing webapp (sourcing.hireatomic.com) remains the engine for lists, scoring, campaigns, and sending. These skills handle everything around it.

**How to use any skill:** describe what you want in plain words ("write the OB for the [role] at [client]", "post the [role] to Teamtailor"). The matching skill triggers on its own. You never need to name the skill, though you can (`/opp-brief`, `/atomic-jd`, and so on).

**The one rule that governs everything:** Claude prepares, you decide. Jobs land as drafts, never published. Candidates land as Sourced, never advanced or messaged. Missing facts get asked, never invented.

---

## Installation

Two steps: install the plugin, then say "set me up" and let the onboarding skill do the rest.

### Step 1 — install the plugin (Cowork)
In Claude (Cowork): **Customize → Plugins → Add new → From marketplace → From repository**, then enter:
```
tania-atomichr/atomic-recruiting
```
(The repo is public — no invite needed. Only the brand kit lives in the separate private `atomic-hr-private`.) This supersedes the older `atomic-hr-teamtailor` plugin; if you have that one, remove it so skills are not duplicated.

### Step 2 — say "set me up"
Start a chat and type **"set me up for the recruiting plugin"**. The **atomic-onboarding** skill runs a connection check and walks you through anything missing:

- **Teamtailor API key** — your OWN key, never someone else's. Make it in Teamtailor: Settings → Integrations → API keys → + New API key (name it after you, scope Admin, Read/Write). No API keys menu? Ask a Teamtailor admin to make one named after you. It goes in your personal `~/.claude/settings.json` under `"env"` as `TEAMTAILOR_API_KEY`; setup shows you where. Every skill reads it automatically.
- **Your own recruiter email** — the inbox candidate shares go to (yours, not Tania's).
- **Notion** connected to the atomic✳HR workspace.
- **Gmail** on your own recruiting inbox.
- **Chrome** with the Claude extension, logged into Teamtailor.

It ends with a short tour of what you can do. When it shows all ✅, you're ready. Quick self-test: ask "how many open jobs do we have in Teamtailor?"

**Updating later:** in Cowork, Plugins → update `atomic-recruiting` (pulls the latest from the repo), then start a new session.

*Connectors (Notion, Gmail) are authorized in claude.ai connector settings or with `/mcp` in an interactive session — the onboarding skill points you to the right place if one is missing.*

---

## Org config — why the docs say `{{TOKENS}}`

This repo contains **no client names, no staff names, and no org identifiers**: skills reference those as `{{TOKENS}}` (like `{{TT_COMPANY_ID}}`), resolved at runtime from a local file the onboarding skill writes for you (`~/.claude/atomic-recruiting-org.md`). atomic✳HR teammates get the real values automatically from an internal Notion page during "set me up". Anyone else can point the framework at their own Teamtailor + Notion by filling `ORG.example.md`. Numeric record ids that appear in the reference docs (question ids, stage names) are instance-specific too — treat them as the pattern, not literal values.

---

## The golden path: a new role, end to end

```
1. opp-brief             intake call → Opportunity Brief filled in the client portal
   (role-page            optional: OB → full candidate landing-page copy)
2. atomic-jd             OB → public, client-anonymous JD
3. interview-kit         portal's kit → interview kit in Teamtailor
4. application-questions 6 standard questions + 2 role reality-checks
5. tt-post-job           everything → fully configured DRAFT job in TT
6. screened-candidate-search   (optional) seed the job with ~5 vetted Sourced candidates
7. YOU review the draft and publish; review the Sourced list in TT
```

Steps 2, 3, and 4 all read from the OB. That is the point of step 1: **the OB is the single source of truth.** Fix facts there, not downstream.

---

## The skills, one by one

### 0. atomic-onboarding — setup + tour
Checks your connections (API key, recruiter email, Notion, Gmail, Chrome), helps you fix anything missing, and shows you what the plugin can do. **Say:** "set me up" or "what can this do?"

### 1. opp-brief — the Opportunity Brief
- **What it does:** turns intake notes, a call transcript, or a rough description into the 8-section house OB (Overview, About Company, About the Role, Ideal Background, Team & Pace, Interview Process, FAQs, Further Reading), and creates it **inside the role's page** in the Open Roles DB.
- **Say:** "write the OB for [role] at [client], here are my intake notes…"
- **It will ask you** for anything critical it doesn't have: comp range, manager, hours, employment type, interview steps. It never invents these.
- **Know:** the OB names the client and quotes comp hourly (the 💡 Atomic market insight callout). Key Success Indicators matter most; the interview kit and screening questions are derived from them.

### 2. atomic-jd — the public job description
- **What it does:** OB → client-anonymous JD in the house voice, plus a structured block the poster consumes.
- **Say:** "draft the JD for [role]" or point it at the role's Notion page.
- **Know:** never names the client ("Our client is a…"), keeps the true metrics (users, years, volumes) for credibility, quotes comp as a **monthly** USD market estimate plus an invitation to share a range. Punchy and specific, no hype words, no em dashes, no About-Atomic footer (the career site adds it). Pitch must fit 200 characters.

### 2b. role-page — the candidate landing page
- **What it does:** writes a full twelve-section role page for candidates (hero, why the role exists, what you'll own, what the work feels like, company context, experience, 30/60/90 success measures, who you'll work with, hiring process, FAQs, further reading, how to apply). Outcomes-first and honest about ownership. Copy only, in chat: it doesn't build or publish a page.
- **Say:** "write a role page for [role] at [client]" · "tighten this landing page" · "what should we call this role?" (title-only mode).
- **Know:** unlike the JD it names the company, and it reads the OB first when one exists. It asks up to five questions (comp and setup first). If you say "go ahead", it uses visible `[placeholders]` plus an "Information to confirm" list, and it labels unvalidated 30/60/90 milestones as proposed. Same voice rules as the JD (no em dashes, no semicolons, contractions). A short job ad is still `atomic-jd`.

### 3. interview-kit — the interview kit
- **What it does:** authors only the role-specific Core Skills questions (canonical ★ questions are reused by id, never rewritten), publishes the kit page inside the role's Notion page, and builds the kit in Teamtailor from the base kit you choose: **Template** (v1) or **Template v2**. It asks which if you don't say.
- **Say:** "build the interview kit for [role]" (add "on Template v2" or "on Template 1" to skip the question).
- **Know:** kit naming is `{Role} IK | {Client}`. The kit instructions carry the session goals and the NUMBERS TO CAPTURE from the OB's success indicators. On Template v2 the role questions (section 5) are taken from the role's interview kit in the portal, so the Teamtailor kit matches the web app; it only writes its own if the portal has none.

### 4. application-questions — the apply-form questions
- **What it does:** attaches the 6 canonical ✪ questions (location, English, salary, availability mandatory; interest, show-your-work optional) and authors **2 role-specific ⌖ reality-checks**.
- **Say:** "set up the application questions for [role]".
- **Know the ⌖ standard:** each is one open-text question whose answer is a **checkable noun or number** a real practitioner retrieves in two seconds and a bot can't produce ("What ticketing system were you last in, and roughly what daily volume?"). Never a story prompt, never options embedded in the question, never anything the canonicals or the résumé already cover, and always answerable by every legitimate background for the role, including career-changers from the client's own industry.

### 5. tt-post-job — the poster
- **What it does:** builds the complete Teamtailor job: creates it, installs the Atomic 13-stage pipeline with its 6 automations (invite message, smart-schedule under the role's recruiter, confirmation with the OB link, thank-you, survey, submit-todo), sets the Client field, questions, interview kit, and ~14 tailored location cities (a few hubs plus overlooked cities, different per role so posts don't compete with each other).
- **Say:** "post [role] to Teamtailor".
- **Know:** the job lands as a **draft**. Publishing is always a human click. The recruiter on the job is a candidate-experience specialist (fetched live from TT; it asks you which), never the AM.

### 5b. tt-location-rotation — keep postings fresh on the boards
- **What it does:** every ~10 days, swaps the rotating cities on all OPEN jobs (hubs stay) so boards re-syndicate the posting. Deterministic per 10-day window, so re-runs are harmless; changes nothing but locations and verifies that after every write.
- **Say:** "rotate the job locations" — or put it on a schedule (ask Claude to schedule "run tt-location-rotation" every 10 days).

### 6. screened-candidate-search — sourcing from the screened pool
- **What it does:** searches all ~2,000 screened candidates in TT, classifies them into your target roles, enriches (salary, English, country, last application), ranks with a 0-10 fit and a one-line why, and delivers **one spreadsheet** (Role is a column). On request it also **injects the very best into the TT job as Sourced** candidates for you to review.
- **Say:** "find screened candidates for [roles] at [client]" · then "add the top ones to the job".
- **Know the quality gate:** only candidates with fit ≥ 8, no critical gaps, and a defensible why get injected, capped at 5 by default. Everyone else stays in the sheet. Nothing is ever advanced, messaged, or rejected automatically.

### 7. Client-side skills (after screening)
- **candidate-fit-score** — scores a candidate against the brief on the 7-dimension rubric (0-100, MET/PARTIAL/UNMET).
- **candidate-summary** — interview transcript + CV → client-facing summary written into the TT Resume Summary field.
- **candidate-review-to-client** — the hand-off: everyone in the review stage gets summaries, scores, share links, and a drafted client message. Say: "prep the review candidates for [client]".

### 6b. sourcing-need-calculator — how many more people a search needs
- **What it does:** explains the sourcing app's funnel math: six stages (To reach out, Reached out, Booked, Client, Offer, Hired), the conversion rates, and why a search says Add ~N, Reach out to N, or Covered. The app computes the live number; this skill explains it, checks it by hand, or estimates a new search.
- **Say:** "why does this search need 69 more?" · "how many profiles will a new senior search take?"

### 6c. applicant-spam-scan — catch fake applicants on one role
- **What it does:** cheaply takes the obvious fakes out of a role before anyone (or the ATS's AI) spends time on them. It checks every applicant on one Teamtailor job for signs a reading AI misses: placeholder LinkedIn/GitHub links, 555-01xx phones, numbered names, throwaway emails, several names on one street address or phone, a LinkedIn profile made just before applying, copied answers, generated CVs, our own job post retold as the person's past work, a flag already sitting on an older profile of the same person. It tags them `Likely fake` or `Possibly fake` (may not be a real person) or `Auto-applied` (a real person whose application a tool wrote), leaves people who pass untagged, and leaves ONE plain note per person: the verdict, the reasons, what to do. Dry run first; tags only on your yes. Never moves, rejects or messages anyone. Same checks as the nightly scanner.
- **Say:** "scan this role for fake applicants" + the job link · "rescan everyone on job 12345"
- **Undo a wrong flag:** add the tag `Safelist` (you checked, the person is real). **Confirmed fake:** add `Blocklist`; the nightly scan stops emails to them and flags anyone who applies later with the same email, phone, LinkedIn, address or CV. The scan never changes anyone who carries one of those two tags. **Hide flagged people:** Teamtailor filter "Tags is not Likely fake".
- **What it never uses:** an accent, a name, a nationality or a photo. Only facts anyone can check on the record.

### 6d. applicant-cleaner — take out the sure No before tiering
- **What it does:** the applicant version of the sourcing app's list cleaner. Rules only, no AI reads anyone. On one Teamtailor job it takes out only a sure No and keeps anyone unclear for applicant-tiering. It judges the whole profile: one **fixed** reason is enough (the whole recent career in one other line of work; outside the market and not nearby; hourly, part-time or leadership-only on a full-time role; weak English on a role that needs it, read from every signal together (each rating answer, the CV's English line, the English level field), with a 0 read as unanswered; works at the client; every employer in the last 4 years far from the industry and setting the role's brief asks for, which is the hiring company's own: for a small SaaS seat, a bank, a translation agency or an enterprise vendor like SAP is far, and for a marketing agency client, agency people match and a SaaS background is far), while a **flexible** reason counts only with a second one (fewer years than the brief asks; more than 3 employers in 5 years; founder now; a pay ask over 30% above the range; too senior or too junior; staffing or outsourcing firm; living nearby, where each imperfect sign counts as one more). So a founder with steady jobs stays, and a founder who also changed jobs often is out. Nearby is one rule for every role (same part of the world, at most an hour apart), and nothing is typed per role. Every target comes from the role's brief, so the same rules fit any seat: its own line of work and paths in, the English level it needs, its level (a director seat takes directors), on-site (no nearby exception), and part-time or freelance seats (freelance work, own business and many clients count for nothing there). A big company or freelance work is never a reason here: tiering scores those. It writes ONE comment on that application listing every reason, plus reason tags on the person (location, outside the market, other). The role's settings come from its brief in the client portal. When a rule changes after a role was cleaned, it re-checks everyone it took out and, on your yes, corrects anyone who no longer meets a rule. Dry run first; writes only on your yes. Never moves, rejects or messages anyone.
- **Not the same as:** applicant-tiering (scores everyone left, 6e) or applicant-spam-scan (fake or real, 6c).
- **Say:** "clean the applicants on this role" + the job link · "take out the sure No on job 12345"

### 6e. applicant-tiering — tier a role's applicants A to D
- **What it does:** reads one Teamtailor job's applicants against the role's brief in the client portal and gives each one a color on all 7 scoring areas plus location (grey, green, yellow, or red marked soft or hard), a score, and a tier: 🥇 A all green on the core areas, 🥈 B no reds, 🥉 C one or two soft reds, ⛔ D any hard red or 3+ reds. Each applicant gets one comment with the tier, the score and a line per area. A and B go to Clean, C to Reviewing, D stays in Inbox, and anyone screened before goes to Previously screened. One method for every role, never role-specific rules.
- **Say:** "tier the applicants on [role]" + the job link.
- **Know:** run applicant-cleaner first, so tiering only reads who's left. It runs on 5 applicants first so you can check the tiers and comments, then the full list. Nothing is moved, commented or tagged without your yes.

### 6f. inbox-por-ubicacion — Inbox applicants grouped by where they're based
- **What it does:** lists one Teamtailor job's applicants in the **Inbox** stage, grouped by their answer to "Where are you based? (City & Country)": US, LATAM, Brazil (always separate from LATAM), and everywhere else. Ambiguous answers go to "Para revisar" with the text as written; people who didn't answer go to "No respondió". Output is in Spanish, in chat.
- **Say:** "inbox por ubicación" / "split the Inbox on [role] by location" + the job link.
- **Know:** read-only. It never moves, tags or writes anything in Teamtailor, and it lists, never scores or compares.

### 7a. portal-page-look — the look every new client portal page follows
- **What it does:** before a new page, prototype or mock-up for the client portal is drawn, it reads the real styles of the Opportunity Brief, the candidate profile and the prep guide and applies them: white page, one purple word per heading, lilac "So what" callouts, black pills, an icon per box, and everything clickable.
- **Say:** "design a page for [what] in the portal" / "make it look like the OB".
- **Know:** it starts from the job the page does (who opens it and what they decide), uses real numbers, and renders at 1280 and 390 before showing anything.

### 7b. recruiter-email-reply — draft email replies
Paste an email you received (from a candidate, hiring manager, or client) and it drafts a warm, natural, low-friction reply in a recruiter's voice. **Say:** "help me reply to this" and paste the email.

### 7c. warm-candidate-voice — candidate messages that sound like a person
- **What it does:** writes or rewrites the messages we send candidates (rejections, pauses, no-shows, follow-ups, Teamtailor templates) in a warm, clear voice, and reviews the templates we already have.
- **Say:** "write a rejection for after the client interview" · "this template sounds cold, warm it up".
- **Know:** copy only, in chat. It never edits Teamtailor or sends anything. Every line in a template has to be true for everyone who gets it. To answer an email you received, use `recruiter-email-reply`.

### 7d. candidate-outreach-email — cold emails to candidates
- **What it does:** writes the first email, the LinkedIn note and the follow-ups for a search, in our casual voice, with the role, setup and pay so people can judge it themselves.
- **Say:** "write the outreach for [role] at [client]".
- **Know:** drafts only, it never sends. For a whole list, every line has to be true of everyone on it.

### 7e. salesnav-list-cleanup — clean a Sales Navigator export
- **What it does:** takes out wrong titles, wrong companies, freelancers and people already contacted, researches the companies, and delivers one CSV per tier plus the reason everyone else came out.
- **Say:** "clean this Sales Navigator list for [role]" + the CSV.

### 7f. internal-pool-candidates — fill a client's internal screened pool
- **What it does:** takes a pasted list of existing Teamtailor candidates, checks them against the live job, and adds the ones you pick to the client's internal "(screened pool)" job.
- **Know:** it shows you the groups before adding anyone, and rejects only on your yes. Those rejections don't email the candidate.

### 7g. client-holiday-notes — holiday and thank-you notes for clients
- **What it does:** writes one short note per client, by email or Slack, with one real detail about the work you did together.
- **Say:** "write the end of year notes for my clients".

### 7h. warm-persuasion-voice — newsletters, launches and LinkedIn posts
- **What it does:** writes marketing in a warm, personal voice. For candidate messages use `warm-candidate-voice`.
- **Say:** "write this newsletter in the warm persuasive voice".

*(The atomic✳HR brand design system lives in the separate private repo `atomic-hr-private`, not here.)*

### 8. teamtailor-connect — the foundation
Direct Teamtailor questions and lookups ("how many candidates do we have?", "list the open jobs"). Every other skill uses it under the hood.

---

## 2026-10-27 (v1.12.0): the client portal is the one writer
Every search document (requirements, Opportunity Brief, JD, interview kit, application questions, fit scores) is written and kept in the client portal. The skills read it through the Client Portal connector (`get_role`, `get_brief`, `get_role.interview_kit`, `get_role.application_questions`, `get_role.job_description`, `get_role.candidate_page_links`) and do the Teamtailor writes the portal cannot (kits, questions, template copy need a logged-in browser). Notion is no longer used anywhere in the pipeline; each skill's "(2026-10-27)" block says what it reads now, and the older text below it is kept for the format and the voice only.

## Guardrails (why you can trust it)

| The skills never… | They always… |
|---|---|
| Publish a job | Leave drafts for your review |
| Message, advance, or reject a candidate | Land candidates as Sourced only |
| Invent comp, managers, metrics, or interview steps | Ask you, once, batched |
| Name the client in public copy | Anonymize in the JD, name in the OB |
| Rewrite canonical questions (★ or ✪) | Reuse them by id |
| Delete anything in TT | Archive, or leave it to you |

## Appendix: adding the API key via the terminal (alternative to the chat method)
If you'd rather not paste the key into chat, add it to your shell profile once:
```bash
open -e ~/.zshrc                                    # opens your profile in TextEdit
# add this line at the bottom, with the real key between the quotes:
export TEAMTAILOR_API_KEY="paste-the-key-here"
# save, close TextEdit, then in Terminal:
source ~/.zshrc
echo $TEAMTAILOR_API_KEY                            # should print the key
```
Then start a new Claude Code session. Never commit the key or send it in plain text.

## Troubleshooting — "it's forgetting the skills / inventing questions"

The skills carry every rule; when output drifts (new questions minted instead of reused, bank search skipped, lean kits, wrong voice), the cause is almost always one of these:

1. **A stale duplicate skill is shadowing the plugin.** If your claude.ai account (Settings → Capabilities/Skills) or an old plugin still has a skill with the same name (`interview-kit`, `candidate-summary`, ...), the session may load the OLD version, which predates the doctrine. Fix: delete the old copies wherever they're installed so the plugin's version is the only one with that name. Symptom check: ask "which interview-kit skill do you see?" — if two show up, that's the bug.
2. **Long-session drift.** Skill rules read early get buried; late writes then run from memory. Fix: for anything multi-phase use `/role-pipeline` (each phase runs in a fresh subagent that must re-read the skill and prove it did), and for single skills just re-invoke the skill right before the write — the skills now carry a "drift guard" telling Claude to do this itself.
3. **Stale plugin version.** In Cowork: Plugins → update `atomic-recruiting`, then START A NEW SESSION (a running session keeps the old copy). Check the version in the report against this README's changelog.
4. **Missing org config.** If `~/.claude/atomic-recruiting-org.md` is missing, skills can't resolve ids and improvise. Fix: say "set me up for the recruiting plugin".

## Known gaps (honest list, as of 2026-07-14)

- ~~tt-location-rotation~~: BUILT (v1.4.0) — see skill 5b above.
- **close** (offer letter + per-client fee/invoice) and **pipeline-report** (weekly funnel): not built.
- Home: https://github.com/tania-atomichr/atomic-recruiting (public methodology repo; org ids are {{TOKENS}}). The editable source of truth for the skills lives on Tania's machine in `~/.claude/skills/`; changes are synced here with a version bump.
