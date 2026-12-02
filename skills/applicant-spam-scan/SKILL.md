---
name: applicant-spam-scan
description: >-
  Scan one Teamtailor job's applicants for fake or bot applications and tag them (Likely fake,
  Possibly fake, Auto-applied) with a note saying why. Use when someone asks to scan, check, clean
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

## What the scan is for (and what it is not)

Its one job: **cheaply take the obvious fakes out before anyone, or the ATS's own AI, spends
time or AI credits on them.** It looks at what a reading AI does not: patterns in links,
emails, phone numbers, street addresses, file details, and the same thing turning up on
several applicants (rings).

- It does **not** rank people or judge fit, and it does not try to catch every subtle
  tool-written CV. That is the recruiter's and the ATS AI's job. Do not add a model that reads
  applicants or orders them by fit: the admin decided "rules only".
- **How to judge it:** by how many real people it wrongly flags, which must stay very few.
  Not by how clean the pile that passes looks.
- **Only checkable facts count.** A sign, and every word of a note, must be something anyone
  can verify on the record: a shared address, a new profile, a copied answer, no trace online.
  **Never** use an accent, a name that "does not match" where someone seems to be from, a
  nationality, a photo or anything else about who a person is. Many real people have exactly
  those, and it would be discrimination written on a candidate's record. If a recruiter offers
  one of these as evidence, keep it out of rules, tags and notes, and say why in one kind line.

## Steps

**Check first, a few seconds:** `python3 ../applicant-cleaner/scripts/fit_role.py --check` (same Python,
packages, key and Teamtailor access). If it prints `STOP: ...`, show that line word for word and stop.
Never read applicants through the Teamtailor connector or helper agents instead: this is a script.

1. **Get the job id.** It is the number in the job's link: `.../jobs/<JOB_ID>/stages`. If the
   user gave a job name instead, find the id with teamtailor-connect (`list the open jobs`).
2. **Dry run first. Always.**
   ```bash
   python3 scripts/scan_role.py JOB_ID
   ```
   Nothing is written to Teamtailor. Add `--rescan` if the user wants people re-checked who were
   already tagged by an earlier scan.
3. **Show the user the result in plain words, as counts:** "X of Y" per tag, then the three or
   four most common reasons in plain English (use the tables below). Do **not** hand the user a
   list of people to read or label: their review time is the problem this scan exists to solve.
   To check the result, open a sample yourself (about 20 per pile), and report how many were
   fake, tool-written or a real person's own application. Name people only when the user asks,
   or when fewer than 10 are flagged.
4. **Ask once: "Tag these N people in Teamtailor?"** Only on a clear yes:
   ```bash
   python3 scripts/scan_role.py JOB_ID --write          # add --rescan if the dry run used it
   ```
   On a role that was scanned before, add `--refresh-notes` so everyone ends with ONE note in
   today's wording (see "The note").
5. **Report what was written**, and remind them: hide flagged people with the Teamtailor filter
   "Tags is not Likely fake". Every run ends with a `SUMMARY` line and the per-rule accuracy
   report: relay both. Then check the live record (tags and notes on two or three people)
   before saying it is done.

## The two tags only people add
The scan learns from these and never changes anyone who carries one.
- **`safelist`**: you checked and this applicant is real. Use it to undo a wrong flag (add
  `safelist`; the spam tag can stay or go, the scan leaves the person alone either way).
- **`blocklist`**: you confirmed this applicant is fake (bad interview, dead LinkedIn...). The
  record stays, so the history is kept. The nightly scan stops Teamtailor emailing them (the
  real email moves to the field "Blocklist original email", the email on the record becomes
  `blocked-<id>@blocklist.invalid`, which cannot receive mail, and "unsubscribed" is switched
  on) and remembers their email, phone, LinkedIn link, street address and CV text. Anyone who
  applies later with one of those is tagged Likely fake with a note naming the blocked person.

Both are a person's decision. Claude adds either one only when the user says so for that named
person, never from its own reading. A good reason to blocklist: the person cannot be found
anywhere online with the name, place and employer they give, and they arrived with a ring.

Someone who passes carries NO tag. A pass means "no warning signs found", not "a person
checked", so a later match (a ring, a blocklist match) still tags them.

## Tag names
The words a recruiter sees on a candidate are short and plain. The rest of this file, the
logs and the CSV use the scan's own codes; this is how they map.

| On the candidate in Teamtailor | Code in the logs and below | Who sets it |
|---|---|---|
| **Likely fake** | `spam-likely` | the scan |
| **Possibly fake** | `spam-suspicious` | the scan |
| **Auto-applied** | `auto-apply` | the scan |
| **No CV** | `cv-no-resume` | the scan |
| no tag | `cv-clean`, `cv-verified` (passed) | nobody: a pass writes no tag |
| **Blocklist** | `blocklist` | a person only |
| **Safelist** | `safelist` | a person only |

- The people to review are the ones with none of the scan's tags (Teamtailor filter "Tags is
  not ...").
- The scan still reads the old names (`spam-likely`, `cv-clean`...) in any letter case, and
  swaps them when it next tags that person. Renaming a tag in Teamtailor's Tag manager renames
  it on everyone at once; the old pass tags can be deleted there.
- Because a pass carries no tag, the scan's memory file (the checkpoint in the state folder)
  is what says "already scanned". A whole-database run stops after 1,500 new people
  (`"max_new_per_run"` in the settings) instead of reading everyone again if that file is lost.
- This scan never tags fit for a role. The applicant cleaner adds its own `cleaner: ...` reason tags
  (big company, location, outside US, other), which state why it took someone out of one job; the
  comment on that application says which job.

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
| `blocklist_match` | Same email, phone, LinkedIn link, street address or CV text as someone tagged `blocklist`, including an older profile of the same person on another job. |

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
| `duplicate_answer`, `ai_answer_leak` | An answer copied from another applicant, or text a bot left in ("based on the provided resume", "not established in my résumé materials", "cannot confirm that detail from my records", "isn't specified in my background", "listed in my records", a blank left to fill in such as "[version]", or the tool's advice "Before you submit, check ..."). "My resume does not mention it, but I also ..." and a bare "versions not specified" are a person's words and never count. |
| `question_in_answer` | An answer that contains another question of the form: a tool pasted its whole output into one box. |
| `answer_contradicts_cv` | Their answer about their main language and framework names technology the CV never mentions (answer says Java and Spring, the CV is all TypeScript). |
| `cv_echoes_job_post` | The CV retells 3 or more lines of OUR job post as the person's past work at other companies (reworded or not): a CV rewritten around the post. Only lines with words of their own count ("cut-off mobile uploads"), never general ones ("5+ years building web applications"). It claims work the person did not do, so it is a fake-person sign and never gives `auto-apply`: alone it gives spam-suspicious, with one more sign spam-likely. One or two lines are only watched (`cv_echo_few`). |
| `jd_echo_answer` | An answer to one of the role questions (the ones marked ⌖) retells a line of our job post as the person's own shipped work. Compared automatically with the post. Only what the product DOES counts: tool names (a model, a cloud service) and how-we-work wording every engineer uses ("a safe fallback when confidence is low", "owned it from the first conversation to launch") are left out, at least 80% of a line's remaining words must come back close together, and a coined term of the post (three or more joined words, like "pantry-to-shelf") counts by itself. An honest "I have not done this yet" never counts. The first dry run without these limits gave 3 false matches in 15. The settings list `jd_echo_terms` still adds product phrases by hand. |
| `earlier_flag` | An older profile of the same person (same email, or same name and phone) already carries a spam tag. The flag follows the person to the new profile, and the note names the older profile and why it was flagged. A `safelist` on the older profile follows too: the new profile passes without being scanned. Only an older profile counts, and a profile flagged only because of this rule does not pass it on. |
| `near_identical_resume`, `resume_copies_job_post` | Nearly the same CV as another applicant to the same job, or a CV that copies the job post. |
| CV file details | The file was made by a generator (python-docx, react-pdf...), hidden white text, a stranger's name as the file's author. Default names Word or a laptop writes ("Un-named", "Administrator", "user", "DELL"...) never count as a stranger. A CV made the same day they applied only counts together with another sign; the file's date is compared with THIS application, so someone who applied months ago and returns with a fresh file is read correctly. |

A medium sign from the email, answers or LinkedIn does not stop the CV check: a second, separate sign in the CV makes spam-likely.

**Weak: only counts with another sign**
| Reason | Plain words |
|---|---|
| `datacenter_town` | Lives in Ashburn, Virginia (a data center town, where VPNs and cloud machines show up). |
| `location_mismatch` | US or Canada address on a role posted only outside the US and Canada. |
| `work_alias_email` | name.work@gmail-style address. |
| `blocklist_name` | Same full name as someone on the blocklist (names repeat, so it needs another sign). |
| `no_linkedin` | No LinkedIn link anywhere in the application (a LinkedIn sign-in id counts as having one, and so does coming from LinkedIn, see "Good signs"). Never counts alone and never pushes anyone to spam-likely; with one other weak sign it gives spam-suspicious. |

**auto-apply** means the application was made by an apply tool, not by a fake person. Two ways
to get it: the email belongs to an apply service, or EVERY sign on the application is one such a
tool leaves: a CV made by a generator, a CV made the same day, a different author on the file,
AI-written answers. Where the application came from does not
matter (set `"tool_made_any_source": false` in the settings file to keep this to the mass-apply job
sites in `MASS_APPLY_SOURCES`: jobright.ai, easyhired.co; add more with `mass_apply_sources`).
Any fake-person sign (new LinkedIn, shared phone or address, the same CV or answers as another
applicant, hidden text, a blocklist match, a flag on an older profile, our job post retold as
past work in the CV or in an answer) keeps the spam tag, and a match found later with another
applicant takes the spam tag back. The note names the signs (and the site, when it is a mass-apply
one) and says to check fit before reaching out.

The two kinds of sign answer two different questions. Spam tags say "this may not be a real
person". auto-apply says "a tool wrote this, so it tells you little about the person". Only
people who pass (no scan tag) are worth a recruiter's reading time.

## Watched signs and the accuracy report
Some signs are only **watched**: logged for every applicant, never used to tag (today:
`digit_email`, an address like name123@gmail.com; `has_photo`; `phone_other_state`, a US phone
whose area code belongs to a state that is neither the address's state nor one next to it,
which one applicant in four had on the first role measured; `cv_echo_few`, one or two
lines of our job post retold in the CV; `outlook_mail`, an Outlook, Hotmail or Live address;
`glued_alias_email`, the person's name with dev, swe, eng, jobs... glued on the end;
`places_disagree`, the state in the CV is far from the state of the address;
`famous_low_ask`, a famous tech employer as the current job with a yearly ask of 170,000 or
less). `no_linkedin` is logged for everyone too, so the report can score it. Each run writes
`teamtailor_rule_report.txt`: for every rule, how many of the people it fired on were later
put on the blocklist (confirmed fake) or the safelist (cleared). A rule marked "mostly wrong"
should be weakened or dropped; a watched sign marked "mostly right" is worth promoting. Change
a rule's strength by moving its name between `STRONG_KINDS`, `WEAK_KINDS` and `OBSERVE_KINDS`
(anything in none of them is medium). Show the report to the admin before changing a rule.

## Good signs
Two facts speak FOR a person, and both come from the record, never from how someone looks:
- **Came from LinkedIn** (the application's source) with a LinkedIn that is not newly made.
  Fake applicants are sent our link or apply by tool; they do not find the job on LinkedIn.
  On the first role measured 12 of 764 came from LinkedIn and none was a known fake.
- **A photo on the profile.** The form copies it on a LinkedIn sign-in; 6 of 764 had one and
  none was a known fake. (A LinkedIn photo cannot be told apart from an uploaded one, and no
  field records how the person applied.)

A good sign switches off the SMALL signs only (`no_linkedin` and the count and line below). A ring, the
blocklist, copied answers or our job post claimed as past work still count, because a link
can be passed around. A LinkedIn link typed into the form is NOT a good sign by itself: it
proves the profile exists, not that it belongs to the applicant.

## Small signs that add up
Some fakes carry no single strong sign, only several small ones at once: no LinkedIn link, a
phone from another state, an Outlook address, a famous employer with
a low ask, places that disagree, a CV file made the day they applied, every role question left
empty, an email with a job word in it, an email that ends in a month and a day, an email on a
forwarding inbox, an email and a LinkedIn link that end in different numbers. None of them means
anything alone (each is common among real people). The scan counts how many DIFFERENT small
signs each person has (`SMALL_SIGNS` in the script; several rule names can stand for one sign,
and it counts once) and prints the spread at the end of every run: per pile, how many people
have 0, 1, 2, 3, 4 and 5 or more, and who passed with 3 or more.

**The line is 3** (`SMALL_SIGNS_LINE`; settings: `"small_signs_line": 0` only counts). Someone who
would otherwise PASS and carries 3 or more small signs, with no good sign, gets spam-suspicious
(`small_signs_add_up`), and the note lists the signs so a quick look takes seconds. People in
the other piles stay where they are. Where the line came from, on the first role measured:
at 3 the pass pile lost 57 of 181 people; of the 36 read one by one, 31 were fake, tool-written
or doubtful, and the 5 that first read as real carried the same pattern as confirmed fakes
(the admin's call: the first reads were too generous). The cost: among US people known to be
real, 4 in 48 carry 3 or more and would need that quick look (at 4 signs it was 1 in 48, but
more fakes kept passing). Re-measure before moving it. The list of famous employers is generic
(`FAMOUS_EMPLOYERS`); add more in the settings under `famous_employers`.

**Role questions left empty** (`empty_role_answers`). The role questions (title starts with ⌖)
ask what the applicant has done. When the form has at least two and EVERY one of this person's
answers is empty, that is one small sign. Empty means: blank, punctuation only ("."), a word that
says nothing ("n/a", "none"), "yes", "no" or a bare number to a question that asks what or
which, one stray character, or the same letter repeated ("xx"). Length alone never makes an answer
empty: "SQL", "GA4", "Go" and "C#" are answers, and so is "yes", "no" or a number when the
question itself asks for one ("Have you ...", "How many years ...").
One empty answer is nothing: a person may honestly have nothing to say to one question. Measured
on the first role, when any answer of three characters or fewer still counted as empty (no real
short answer was among them; the narrower rule fires on 55 of the same 56): 56 of 765 applicants, 14 of them in the pass pile of 118; of those 14, 7 read as fake, 6 as real people
sent by an apply tool, 1 unclear, and as one small sign it moved 4 (all four among the 7). It is never an auto-apply sign: someone can type
the dots by hand. The fix is never to make the role questions required.

**The email signs are the three shapes of the "Odd email" fact** (the admin's pick): a job word
beside the person's own name (`job_word_email`, one sign together with `work_alias_email` and
`glued_alias_email`), four digits on the end that read as a month and a day (`month_day_email`),
and a forwarding inbox on a made-up domain (`forwarding_email`). Each was about seven times more
common on one role than among 600 people our recruiters had screened. Plain digits on the end
(`digit_email`) and an email with nothing of the name (`email_without_name`) are **not** counted
any more: the screened people had them as often. Both stay watched kinds for the accuracy
report. Worked out on the saved results of one role before the change: of 64 people flagged by
small signs alone, 29 stayed flagged and 35 went back to pass; 4 of the 83 who passed were flagged.

**Three more small signs** (added after the admin read the pass pile of the first role and found
most of it fake-shaped). Each is one checkable fact, counts as ONE small sign, and tags nobody alone:
- `email_without_name`: the email shares no three letters in a row with the first or the last name.
  The person's own domain counts ("hello@janedoe.dev" is fine). Names shorter than three letters,
  and names with no Latin letters, are never judged. **No longer counted** (see below): watched only.
- `handle_digits_differ`: the email ends in one number and the LinkedIn link the person chose ends
  in another ("...0619@" and "/in/jane-doe92"). LinkedIn's own code at the end of a link
  ("jane-doe-5b343a31") is not a number the person chose and is skipped.
- `earlier_other_place`: the person answered "Where are you based?" on two or more applications
  with us, and the answers (or an answer and the address on record) name US states that are not
  the same and not neighbours. It counts under "the places disagree", once.
Tried and NOT counted: `monthly_ask` (the salary answer is per month and in no other way). On the
first role 119 of 774 applicants asked per month, about the same share in every pile, and the job
post itself spoke of a monthly rate. It is still read and recorded, so it can be measured again.
Never use for a sign: an accent, a name that "does not match" where someone seems to be from,
nationality, or what a photo shows. Only facts a recruiter can check on the record.

## Fact tags
Beside the verdict, the scan states every sign it found as its own short tag on the person
(`FACT_TAGS` in the script), so a recruiter can filter a pile into small batches and look at
people a few at a time: "Outlook email" + "Places disagree", or "Old LinkedIn" alone.
**A fact tag decides nothing.** It is not a verdict and nothing acts on it. The verdict tags
(Likely fake, Possibly fake, Auto-applied, No CV) stay exactly as they are, and removing people
is the applicant-cleaner's job, not this scan's.

| Fact tag | True when |
|---|---|
| No LinkedIn | no LinkedIn link and no LinkedIn sign-in on the record |
| New LinkedIn | the link ends in LinkedIn's own code and it dates the profile under 12 months before applying |
| Old LinkedIn | the same code dates it 12 months or more before applying |
| Outlook email | Outlook, Hotmail, Live or MSN |
| Odd email | the email has a job word beside the person's own name ("cal.carrowdev@", "cal.carrow.work@") or is job words alone ("webdev@"), or sits on a forwarding inbox on a made-up domain, or ends in four digits that read as a month and a day ("...0412@") |
| Places disagree | a US phone from a state that is neither the address's nor a neighbour, or the CV, address, answers or two applications naming places far apart |
| Empty answers | every role question left empty |
| Copied or AI text | text that is not the person's own: an answer copied from another applicant, 5+ long phrases shared with one, our job post retold as their own work (in the CV or in an answer), text an AI tool left in an answer, or another question pasted inside an answer |
| Shared details | the same phone, street address, email or LinkedIn link as an applicant with another name, even only one |

The list is the admin's: nine tags, merged from fourteen on purpose (fewer, clearer tags), and
no tag for a monthly pay ask. "Odd email" is the admin's pick too, made from a plain count of every
email on one role against 600 people our recruiters had screened: a job word, a forwarding inbox
and a month and day on the end were each about seven times more common on the role. Plain digits
on the end (two digits: 136 of 774 on the role, 86 of 600 screened) and an email with nothing of
the name in it (37 of 774 against 53 of 600) are as common among real people, so they are **not**
part of the fact. Three digits that read as a date were left out as weak (65 against 15). A job
word is read fairly: letters that could be another name are never a job word, so "dev" inside or
between parts of a name, or as the person's own name, is a name ("sachdev@", "ada.dev.marsh@");
"ai" counts only on the very end after both parts of the person's own name. The three shapes
(`job_word_email`, `forwarding_email`, `month_day_email`) are watched only and tag nobody. The note on a flagged person still says which exact sign it was.
"Shared details" is stated on both people of a pair: the one scanned first is named in the
other's match and gets the fact at the end of the run (`shared_facts_sweep`). The same email or
LinkedIn link under two names (`shared_email`, `shared_linkedin`) is remembered across all jobs
and is a fact only: it tags nobody. A second profile of the same person is not "shared".

Rules: a link the person renamed carries no code, so it gets neither New nor Old LinkedIn. On a
re-check the fact tags are set to what is true now (one that no longer holds comes off); every
tag the scan does not own stays. Safelist and Blocklist people are never touched. A dry run
prints the count of each fact and writes nothing. Known limit: someone the scan tags on an
identity sign, or passes for a profile photo, never has their CV read, so the CV half of
"Copied or AI text" and of "Places disagree" is not stated for them. Settings: `"fact_tags": false` writes none.

## Answers shared between applicants
A second look at the people who PASS, at the end of each run when every applicant's answers are
known (`shared_answer_sweep`). The scan keeps the six-word phrases of each applicant's role
answers (title starts with ⌖) per job, as numbers, in `teamtailor_answer_runs/<job id>.json` in
the state folder. Someone who passed and whose role answers share **5 or more** such phrases with
ONE other applicant of the same job gets spam-suspicious (`shared_answer_phrases`), and the note
names the other applicant and quotes one shared phrase. Rules that keep it honest:
- A phrase counts only when 2 to 10 applicants of the job use it. What dozens write counts for nothing.
- The words of the question itself never count, also when an answer repeats the question.
- Pairs only. Chains (A like B, B like C) are never followed: on the first role they joined 345
  of 774 people into one meaningless group.
- Only people who would pass are touched; someone already tagged keeps their tag. The other half
  of the pair is flagged too only when the scan itself passed them on an earlier run.
- The fact itself ("Copied or AI text") is stated on everyone it is true for, tagged or not.
- A good sign (photo, came from LinkedIn) does not switch it off: a pasted answer is a pasted answer.
Measured on the first role before building: 232 of 774 applicants had at least one such
look-alike, 19 of the 93 in the pass pile, 15 of those with a look-alike already tagged fake.
Settings: `"shared_answers_line": 0` turns it off. The phrase memory fills as people are scanned,
so on a job scanned before this existed it is complete only after one `--rescan` of that job.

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
What to do: check before contacting. If they are real, add the tag Safelist. If you are sure they are fake, add the tag Blocklist.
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

## What we measured, so nobody builds it twice

Read on the first large role (about 760 applicants in 6 days). Each of these looked like a
good rule and was checked against the records before deciding.

| Idea | What the records showed | Decision |
|---|---|---|
| Two kinds of sign | Signs a **fake person** leaves (rings, shared phone or address, new LinkedIn, copied answers, our job post claimed as past work) and signs an **apply tool** leaves (generated CV, same-day file, AI-written answers) are different things. About 3 in 10 applicants had fake-person signs, almost half had only tool signs, about 1 in 4 passed. | Fake-person signs give spam tags. Tool-only gives `auto-apply`, from any source. |
| Real people wrongly excluded | 40 people read from the spam and auto-apply piles: none was a real person's own untouched application. | Keep measuring this number after every rule change. |
| Where the application came from | The flagged share is the same for every source, and most ring members have no source at all. | Source alone never tags anyone. |
| Profiles created minutes apart | 6 in 10 applicants arrive within 10 minutes of another, because job boards send bursts. Adding "near-identical answers" still hit mostly real or tool-written people. | Not a rule. Useful only to find the rest of a ring already found. |
| Contact details that disagree | A CV email or phone that differs from the record, or an email handle unlike the name, is common among real people (half of those with exactly one such sign were real). | Not a rule alone. Narrow versions may be proposed one at a time. |
| LinkedIn link shape | A custom link versus an automatic coded one does not separate fake from real. Only the age read from the code does. | `recent_linkedin` only. |
| Digits on the end of an email | As common among real people as among fakes (two digits: 136 of 774 on one role, 86 of 600 screened). | Watched only (`digit_email`): not a small sign, not part of "Odd email". |
| Splitting a count by the scan's own piles | Circular: the piles were made by the same rules. | Compare a sign only with people's own decisions: the blocklist, the safelist, or people a recruiter screened. |
| Phone from another US state | 1 applicant in 4. | Watched only (`phone_other_state`). |
| The ATS's "LinkedIn uid" field | Apply tools and pasted links fill it too. | Never treat it as proof of a LinkedIn sign-in. |
| A default author on the CV file | "NullObject", "Administrator" and laptop brand names are written by tools and by Word. | Never a mismatch, and never a verified match either. |
| Older versions of a CV | Teamtailor keeps only the newest file. | The scan keeps its own short record (see "CV memory"). |
| Many notes on one profile | Each re-scan added a note, up to 5 per person, contradicting each other. | One note per person (see "The note"). |
| Our job post retold as past work | First treated as an apply-tool sign. The admin then read people in the pass and auto-apply piles whose CV or answers claimed our own product work at another company: a tool may have written it, but the claim is untrue. | A fake-person sign: `cv_echoes_job_post` and `jd_echo_answer` give spam tags, never `auto-apply`. |
| The same person on a second profile | A person flagged on one profile applied again months later with a cleaned file; the new profile passed because the flag sat on the old one. | The flag follows the same email, or the same name and phone (`earlier_flag`). |
| "Applied from LinkedIn" | Only 12 of 764 had LinkedIn as the source; read one by one, none was fake. All confirmed fakes had no source at all. | A good sign (see "Good signs"). |
| Photo copied from LinkedIn | 6 of 764 had a photo, none a known fake; the 4 passed on it all read as real. | Stays a pass, and a good sign. |
| The 4 extra digits on a US zip code | 499 of 526 people with a street address had them: the form's address lookup adds them. | Not a sign. |
| Outlook or Hotmail email | About 4 in 10 on a US role in every pile, flagged or not. | Watched only (`outlook_mail`). |
| Several small signs at once | The admin's read of the pass pile: "it is not one thing, it is the coincidence of several". | Counted for everyone, then measured against people known to be real: 3 or more on someone who would pass gives spam-suspicious (see "Small signs that add up"). |

Working rules that came out of it:
- A reader's "this one looks real" is often too generous. Before reporting that a rule catches
  real people, open those records yourself: most turned out to carry a tell (an answer that
  denies what the CV claims, the job post's wording in an answer).
- Check a finding against the live record before reporting it, and give numbers as "X of Y".
- Explain a new rule in plain words and get the admin's yes before building it. One rule at a
  time, in "watched only" or "report" mode first, and show the count before it may tag.
- Never open LinkedIn profiles in bulk from a personal account to check people. Open a handful
  by hand at most.

## One copy of the rules
`scripts/teamtailor_flag.py` in this plugin is the only copy. The nightly job on the admin's
machine runs it through `scripts/nightly.py` (see `scripts/nightly_launcher.example.py`), so a
rule changed here changes the nightly scan too. Private values never go in this public repo:
the API key, client product phrases (`jd_echo_terms`) and extra lists live in
`spam_scan_settings.json` in the scan's own folder. On that machine the one-line file
`~/.atomic-recruiting/spam-scan-state` names the folder, so a one-role scan shares the nightly
scan's memory (blocklist, rings, history). Set `"ring_sweep": "report"` in the settings to have
the end-of-run ring sweep only list rings in `teamtailor_rings.txt` instead of tagging them.
`"carry_flags": false` stops a flag from following a person to a new profile. After changing a rule, run
`python3 scripts/test_rules.py` (offline, no Teamtailor access needed).
