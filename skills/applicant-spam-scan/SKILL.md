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
on demand. The script is bundled: `scripts/scan_role.py` (wrapper) + `scripts/teamtailor_flag.py`
(the checks). It needs Python 3 with `requests` and `pypdf`, and the Teamtailor API key the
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
   "Tags is not spam-likely"; to undo a wrong flag, swap the tag to `cv-verified`.

## What it never does
- Never moves a stage, rejects, or messages a candidate. Tag + note only.
- Never touches anyone tagged `cv-verified` (a person checked them), even on `--rescan`.
- Never tags anyone outside the scanned job. When an applicant shares a phone or CV with someone on another job, only the applicant on this job is tagged; the note names the other one.
- Never runs `--write` without the user's yes after they have seen the dry run.

## The checks and how strong each is

**Strong: any ONE gives spam-likely**
| Reason in the log | Plain words |
|---|---|
| `placeholder_link` | A fake profile link: linkedin.com/in/example, /in/test, /in/username, /in/yourname, github.com/example or test, or just "linkedin.com" / "github.com/" with nothing after it (bare links count only in the profile link and answers, not inside the CV). |
| `fiction_phone` | A 555-01xx phone number. Those are reserved for films and fiction. |
| `numbered_name` | A digit on the end of BOTH names, like "Casey1 Bennett1". |
| `throwaway_domain` | An email domain seen only on fakes (list `THROWAWAY_DOMAINS` in the script). |
| `junk_name` | A keyboard-mash name (asdf, qwer, test...). |
| `pasted_answer_many` | The same text pasted into 3 or more of their own questions (a bot dumping one summary into every box). |

**Medium: one gives spam-suspicious, two give spam-likely**
| Reason | Plain words |
|---|---|
| `disposable_mail_domain` | An inbox-style made-up domain (inbox..., mailbox..., contactbox...). |
| `relay_alias_email` | A bulk auto-apply relay address (name.xyz@unusual-domain). |
| `cv_named_after_job` | The CV file is named after our company instead of the person. |
| `numbered_name_one` | A digit on the end of only one name. |
| `pasted_answer` | The same text pasted into 2 of their own questions. |
| `recent_linkedin` | Their LinkedIn link ends in LinkedIn's automatic 9-character code and the code's last 3 characters are 4xx (like /in/kevin-tang-049325444): a profile made in about the last year. Some are real people with new profiles, so it only means "look first". A custom link (/in/jane-doe) never counts against anyone. |
| `shared_address` | The same street address in the CV as a different applicant (hotels and mail drops repeat). The scan remembers every street it sees. |
| `duplicate_identity`, `shared_phone` | Same name and phone, or same phone, as another applicant. |
| `duplicate_answer`, `ai_answer_leak` | An answer copied from another applicant, or text a bot left in ("based on the provided resume"). |
| `near_identical_resume`, `resume_copies_job_post` | Nearly the same CV as another applicant to the same job, or a CV that copies the job post. |
| CV file details | The file was made by a generator (python-docx, react-pdf...), hidden white text, a stranger's name as the file's author. Default names Word or a laptop writes ("Un-named", "Administrator", "user", "DELL"...) never count as a stranger. A CV made the same day they applied only counts together with another sign. |

A medium sign from the email, answers or LinkedIn does not stop the CV check: a second, separate sign in the CV makes spam-likely.

**Weak: only counts with another sign**
| Reason | Plain words |
|---|---|
| `datacenter_town` | Lives in Ashburn, Virginia (a data center town, where VPNs and cloud machines show up). |
| `location_mismatch` | US or Canada address on a role posted only outside the US and Canada. |
| `work_alias_email` | name.work@gmail-style address. |
| `no_linkedin` | No LinkedIn link anywhere in the application. Never counts alone and never pushes anyone to spam-likely; with one other weak sign it gives spam-suspicious. |

**auto-apply** means a real person who pays a mass-apply service (the email is the service's).
Not fake: check fit before reaching out.

## Keep in step
These checks must match the nightly scanner (`teamtailor_flag.py` on the admin's machine). When a
check is added or changed there, copy the file over `scripts/teamtailor_flag.py` here, then
blank its API key and empty `JD_ECHO_TERMS` (client product phrases stay out of this public repo).
Keep the `human_checked` skip.
