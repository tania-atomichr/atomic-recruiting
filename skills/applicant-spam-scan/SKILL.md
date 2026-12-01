---
name: applicant-spam-scan
description: >-
  Scan one Teamtailor job's applicants for fake or bot applications and tag them (spam-likely,
  spam-suspicious, auto-apply) with a note saying why. Use when someone asks to scan, check, clean
  or rescan a role or job for spam, fake, bot or made-up applicants, or pastes a Teamtailor job
  link and asks which applicants are fake. Dry run first, tags only on the user's yes. Never moves,
  rejects or messages anyone.
---

# Applicant spam scan (one role)

Runs the same checks as the nightly scanner on ONE Teamtailor job, so anyone can clean a role
on demand. There is ONE copy of the rules, `scripts/teamtailor_flag.py`. Two small wrappers
start it: `scripts/scan_role.py` (one role, this skill) and `scripts/nightly.py` (every new
applicant, run each night on the admin's machine). It needs Python 3 with `requests` and `pypdf`, and the Teamtailor API key the
**teamtailor-connect** skill already uses (env `TEAMTAILOR_API_KEY`).

## Steps

1. **Get the job id.** It is the number in the job's link: `.../jobs/<JOB_ID>/stages`. If the
   user gave a job name instead, find the id with teamtailor-connect (`list the open jobs`).
2. **Dry run first. Always.**
   ```bash
   python3 scripts/scan_role.py JOB_ID
   ```
   Nothing is written to Teamtailor. Add `--rescan` if the user wants people re-checked who were
   already tagged by an earlier scan.
3. **Show the user the result in plain words:** how many applicants were checked, then one line
   per flagged person: name, the tag, and the reasons in plain English (use the table below).
   Leave out the cv-clean ones unless asked.
4. **Ask once: "Tag these N people in Teamtailor?"** Only on a clear yes:
   ```bash
   python3 scripts/scan_role.py JOB_ID --write          # add --rescan if the dry run used it
   ```
5. **Report what was written**, and remind them: hide flagged people with the Teamtailor filter
   "Tags is not spam-likely". Every run ends with a `SUMMARY` line and the per-rule accuracy
   report: relay both.

## The two tags only people add
The scan learns from these and never changes anyone who carries one.
- **`safelist`**: you checked and this applicant is real. Use it to undo a wrong flag (add
  `safelist`; the spam tag can stay or go, the scan leaves the person alone either way).
- **`blocklist`**: you confirmed this applicant is fake (bad interview, dead LinkedIn...). The
  record stays, so the history is kept. The nightly scan stops Teamtailor emailing them (the
  real email moves to the field "Blocklist original email" and "unsubscribed" is switched on)
  and remembers their email, phone, LinkedIn link, street address and CV text. Anyone who
  applies later with one of those is tagged spam-likely with a note naming the blocked person.

`cv-clean` and `cv-verified` are the scan's OWN tags. They mean "no warning signs found", not
"a person checked", so a later match (a ring, a blocklist match) replaces them.

## What it never does
- Never moves a stage, rejects, or messages a candidate. Tag + note only.
- Never touches anyone a person tagged `safelist` or `blocklist`, even on `--rescan`.
- Never tags anyone outside the scanned job. When an applicant shares a phone or CV with someone on another job, only the applicant on this job is tagged; the note names the other one.
- Never runs `--write` without the user's yes after they have seen the dry run.
- Never removes a note a person wrote. It removes only its own older notes (see "The note").

## The checks and how strong each is

**Strong: any ONE gives spam-likely**
| Reason in the log | Plain words |
|---|---|
| `placeholder_link` | A fake profile link: linkedin.com/in/example, /in/test, /in/username, /in/yourname, github.com/example or test, or just "linkedin.com" / "github.com/" with nothing after it (bare links count only in the profile link and answers, not inside the CV). |
| `fiction_phone` | A 555-01xx phone number. Those are reserved for films and fiction. |
| `numbered_name` | A digit on the end of BOTH names, like "Jane1 Doe1". |
| `throwaway_domain` | An email domain seen only on fakes (list `THROWAWAY_DOMAINS` in the script). |
| `junk_name` | A keyboard-mash name (asdf, qwer, test...). |
| `pasted_answer_many` | The same text pasted into 3 or more of their own questions (a bot dumping one summary into every box). |
| `address_ring`, `phone_ring` | 3 or more applicants under different names on one street address (or one phone number) within a year. Every member is flagged, and each note lists the others. |
| `blocklist_match` | Same email, phone, LinkedIn link, street address or CV text as someone tagged `blocklist`. |

**Medium: one gives spam-suspicious, two give spam-likely**
| Reason | Plain words |
|---|---|
| `disposable_mail_domain` | An inbox-style made-up domain (inbox..., mailbox..., contactbox...). |
| `relay_alias_email` | A bulk auto-apply relay address (name.xyz@unusual-domain). |
| `cv_named_after_job` | The CV file is named after our company instead of the person. |
| `numbered_name_one` | A digit on the end of only one name. |
| `pasted_answer` | The same text pasted into 2 of their own questions. |
| `recent_linkedin` | Their LinkedIn profile was made less than 12 months before they applied. The date is estimated from the automatic code on the end of the link (/in/jane-doe-0a1b2c444): read as a hex number, its last 3 characters count upward over time. `LINKEDIN_CODE_DATES` in the script holds codes whose "Joined" month a person read off the profile (More > About this profile); add a new confirmed point every few months. Some real people have new profiles, so it only means "look first". A custom link (/in/jane-doe) never counts against anyone. |
| `shared_address` | The same street address (Teamtailor's address field, else the CV) as ONE other applicant with a different family name. Three or more is `address_ring` above. |
| `duplicate_identity`, `shared_phone` | Same name and phone, or same phone, as another applicant. |
| `duplicate_answer`, `ai_answer_leak` | An answer copied from another applicant, or text a bot left in ("based on the provided resume", "not established in my résumé materials", "cannot confirm that detail from my records"). |
| `question_in_answer` | An answer that contains another question of the form: a tool pasted its whole output into one box. |
| `answer_contradicts_cv` | Their answer about their main language and framework names technology the CV never mentions (answer says Java and Spring, the CV is all TypeScript). |
| `cv_echoes_job_post` | The CV retells 3 or more lines of OUR job post as the person's past work at other companies (reworded or not): a CV rewritten around the post. Only lines with words of their own count ("cut-off mobile uploads"), never general ones ("5+ years building web applications"). Tools do this for real people too (3 applicants in 10 on the first role measured), so it never makes spam-likely by itself. One or two lines are only watched (`cv_echo_few`). |
| `near_identical_resume`, `resume_copies_job_post` | Nearly the same CV as another applicant to the same job, or a CV that copies the job post. |
| CV file details | The file was made by a generator (python-docx, react-pdf...), hidden white text, a stranger's name as the file's author. Default names Word or a laptop writes ("Un-named", "Administrator", "user", "DELL"...) never count as a stranger. A CV made the same day they applied only counts together with another sign. |

A medium sign from the email, answers or LinkedIn does not stop the CV check: a second, separate sign in the CV makes spam-likely.

**Weak: only counts with another sign**
| Reason | Plain words |
|---|---|
| `datacenter_town` | Lives in Ashburn, Virginia (a data center town, where VPNs and cloud machines show up). |
| `location_mismatch` | US or Canada address on a role posted only outside the US and Canada. |
| `work_alias_email` | name.work@gmail-style address. |
| `blocklist_name` | Same full name as someone on the blocklist (names repeat, so it needs another sign). |
| `no_linkedin` | No LinkedIn link anywhere in the application. Never counts alone and never pushes anyone to spam-likely; with one other weak sign it gives spam-suspicious. |

**auto-apply** means the application was made by an apply tool, not by a fake person. Two ways
to get it: the email belongs to an apply service, or EVERY sign on the application is one such a
tool leaves: a CV made by a generator, a CV made the same day, a different author on the file,
AI-written answers, a CV that retells the job post. Where the application came from does not
matter (set `"tool_made_any_source": false` in the settings file to keep this to the mass-apply job
sites in `MASS_APPLY_SOURCES`: jobright.ai, easyhired.co; add more with `mass_apply_sources`).
Any fake-person sign (new LinkedIn, shared phone or address, the same CV or answers as another
applicant, hidden text, a blocklist match) keeps the spam tag, and a match found later with another
applicant takes the spam tag back. The note names the signs (and the site, when it is a mass-apply
one) and says to check fit before reaching out.

The two kinds of sign answer two different questions. Spam tags say "this may not be a real
person". auto-apply says "a tool wrote this, so it tells you little about the person". Only
cv-clean and cv-verified are worth a recruiter's reading time.

## Watched signs and the accuracy report
Some signs are only **watched**: logged for every applicant, never used to tag (today:
`digit_email`, an address like name123@gmail.com; `has_photo`; `phone_other_state`, a US phone
whose area code belongs to a state that is neither the address's state nor one next to it,
which one applicant in four had on the first role measured; and `cv_echo_few`, one or two
lines of our job post retold in the CV). `no_linkedin` is logged for everyone too, so the
report can score it. Each run writes
`teamtailor_rule_report.txt`: for every rule, how many of the people it fired on were later
put on the blocklist (confirmed fake) or the safelist (cleared). A rule marked "mostly wrong"
should be weakened or dropped; a watched sign marked "mostly right" is worth promoting. Change
a rule's strength by moving its name between `STRONG_KINDS`, `WEAK_KINDS` and `OBSERVE_KINDS`
(anything in none of them is medium). Show the report to the admin before changing a rule.

## CV memory
Teamtailor keeps only a person's newest CV, so the scan keeps its own short record of every CV
it reads (`teamtailor_cv_history.json` in the state folder: the jobs with their years and the
home town, the last 4 CVs per person). When the same person sends a different file it compares
the two. Rewording, a seniority word or a move between developer-type titles counts for nothing.
Two things count, and the note shows before and after:

| Sign | What it is |
|---|---|
| `cv_history_changed` | For the same years the CV now names another kind of job (QA then, software engineer now), or the employer of those years is gone and another stands in its place. A fake-person sign. |
| `cv_place_changed` | Another home town at the top of the CV. Always watched only: people move. |

`"cv_history": "report"` (the default) only lists the changes in the run report and tags nobody;
`"cv_history": "tag"` makes `cv_history_changed` a medium sign (spam-suspicious alone, spam-likely
with one more sign). A dry run compares but remembers nothing. The memory starts with the first
live run, and people who uploaded a profile photo are not read, so they are not remembered.

## The note

One note per person, written so a recruiter can read it without knowing the rule names:

```
🚩 Likely fake: one street address used under several names
• 12 Harbor Rd is the street address of 3 applicants under different names, with Blake Bravo [14], Casey Cove [15].
• No LinkedIn link on the application.
What to do: check before contacting. If they are real, add the tag safelist. If you are sure they are fake, add the tag blocklist.
(checks: address_ring, no_linkedin)
```

- First line: the verdict (`🚩 Likely fake`, `🟡 Possibly fake, worth a quick look`, `ℹ️ Likely a real
  person who applied with a tool`, `✅ Passed the automatic checks`) and the main reason.
- One line per reason, the heaviest first, naming the other people involved.
- "What to do", then the rule names in the last line only.
- **One note per person.** After writing a note the scan removes its own older notes on that
  person. A note counts as the scan's own only when it opens with wording the scan writes, so
  what people wrote is never touched, and neither is the `⛔ Blocklisted` record. Settings:
  `"keep_one_note": false` stops all removal.
- People scanned before this rule: `scan_role.py JOB_ID --clean-notes` counts the older notes
  (removes nothing), and with `--write` removes them. A removed note cannot be brought back, so
  show the count and get the user's yes first.
- `scan_role.py JOB_ID --write --rescan --refresh-notes` re-checks everyone and writes each
  note again even where the tag stays, so the whole job ends with one note each in today's wording.

## One copy of the rules
`scripts/teamtailor_flag.py` in this plugin is the only copy. The nightly job on the admin's
machine runs it through `scripts/nightly.py` (see `scripts/nightly_launcher.example.py`), so a
rule changed here changes the nightly scan too. Private values never go in this public repo:
the API key, client product phrases (`jd_echo_terms`) and extra lists live in
`spam_scan_settings.json` in the scan's own folder. On that machine the one-line file
`~/.atomic-recruiting/spam-scan-state` names the folder, so a one-role scan shares the nightly
scan's memory (blocklist, rings, history). Set `"ring_sweep": "report"` in the settings to have
the end-of-run ring sweep only list rings in `teamtailor_rings.txt` instead of tagging them. After changing a rule, run
`python3 scripts/test_rules.py` (offline, no Teamtailor access needed).
