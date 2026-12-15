---
name: atomic-onboarding
description: Onboard a teammate to the atomic-recruiting plugin — check and guide the connections it needs (Teamtailor API key, Notion, Gmail, Chrome logged into Teamtailor), set their own recruiter email, verify each one works, then give a short tour of what the plugin can do and how to use it. Use when someone just installed the plugin, asks "how do I set this up / get started / connect everything", "what can this do", "am I connected", or when a recruiting skill fails because a connection is missing.
---

# atomic-onboarding — get set up, then learn what you can do

Two jobs: **(A) make sure every connection the plugin needs is live**, and **(B) show the teammate what they can now do**. Run A first (fix what's missing), then B.

## A. Connection check (run each, report ✅ / ❌ with the fix)

Go through these in order. For each, actually test it, then tell the user the result and, if it's missing, exactly how to connect it. Do not assume — check.

1. **Teamtailor API key** — the foundation for every data query.
   - Check: is `TEAMTAILOR_API_KEY` set? (`echo $TEAMTAILOR_API_KEY` via Bash, or try a small teamtailor-connect call like "count open jobs").
   - **Every person uses their OWN key.** Never ask for, copy or reuse anyone else's key (not Tania's, not a teammate's), and never point them at another person's folder or script to find one.
   - If missing, walk them through it:
     1. **Make your key in Teamtailor:** Settings (gear) → **Integrations** → **API keys** → **+ New API key** (top right). Name it after yourself (e.g. "Claude – Ana"), scope **Admin**, permission **Read/Write** (the skills write tags, notes and stages). Leave expiry empty or set a date you will remember. Copy the key: Teamtailor shows it only once.
     2. **Can't see API keys under Integrations?** Your Teamtailor user isn't an admin. Ask a Teamtailor admin to create a key *named after you* and send it to you privately (password manager, never Slack or email in plain text). It is still your own key, used only by you.
     3. **Put it in your own settings file:** `~/.claude/settings.json` on your computer, inside the `"env"` block (create the block if there is none):
        ```json
        {
          "env": {
            "TEAMTAILOR_API_KEY": "paste-your-key-here"
          }
        }
        ```
        Best: they paste it into the file themselves (offer to open the file for them: `open -e ~/.claude/settings.json` on a Mac, `notepad %USERPROFILE%\.claude\settings.json` on Windows). If they paste the key in chat instead, write it there for them, and warn that it then stays in this conversation's history (never on a screen share).
     4. **Start a new session** so the key loads, then re-check with a small teamtailor-connect call. Never print the key back.

2. **Your own recruiter email** — used by candidate-summary and candidate-review-to-client to share candidates to your inbox and read the link back. **Never Tania's; each teammate uses their own.**
   - Check: is `ATOMIC_RECRUITER_EMAIL` set?
   - If missing: ask "which inbox should candidate shares go to?" and save it to `~/.claude/settings.json` `env` as `ATOMIC_RECRUITER_EMAIL`. This must be the same account whose Gmail is connected in step 4.

3. **Notion connector** — for opp-brief, interview-kit, candidate-review-to-client (writing OBs, kits, summaries into the workspace).
   - Check: try a small Notion call (e.g. fetch the Open Roles DB). If the tools aren't available/authed, it's not connected.
   - If missing: tell them to connect Notion to the atomic✳HR workspace via claude.ai connector settings (or `/mcp` in an interactive session). This session cannot run the OAuth flow for them.

4. **Gmail connector** — on THEIR own recruiting inbox (same address as step 2), so candidate-summary can read back the share link.
   - Check: try a small Gmail call (search recent threads). If unavailable/unauthed, not connected.
   - If missing: connect Gmail for their inbox via claude.ai connector settings or `/mcp`.

5. **Chrome logged into Teamtailor** (with the Claude extension) — required by the skills that WRITE into TT: tt-post-job (pipeline build), interview-kit (TT build), application-questions (bank writes), candidate-summary/review (share links). Data-only queries don't need it.
   - Check: `mcp__claude-in-chrome__list_connected_browsers`. If none, or TT isn't open/logged in, flag it.
   - If missing: ask them to open Chrome with the Claude extension and log into Teamtailor (app.teamtailor.com). Do not fall back to desktop control.

6. **Applicant scripts** (applicant-cleaner and applicant-spam-scan run as Python scripts on the teammate's computer, never as an AI read)
   - Where: Claude Code on their own computer (the Code tab in the desktop app, or the terminal). A plain chat with only the Teamtailor connector cannot run them.
   - Check Python: `python3 --version`. On a Mac with no developer tools, macOS shows an "install command line developer tools" pop-up: they click Install and wait a few minutes. On Windows, install Python from the Microsoft Store.
   - Install the two packages yourself: `pip3 install --user requests pypdf`.
   - Prove it: `python3 <plugin>/skills/applicant-cleaner/scripts/fit_role.py --check`. `OK` = ready. A `STOP:` line says the one thing to fix; show it word for word. The common one: the workspace may not reach `api.na.teamtailor.com`; they add that domain in their own Claude settings > Capabilities (allowed domains), or whoever manages their Claude account does.
   - Never offer to read applicants through the Teamtailor connector or helper agents instead.

7. **Org config (the {{TOKENS}} file)** — the skills reference org-specific ids as `{{TOKENS}}` (see `ORG.example.md` in the repo); they resolve from `~/.claude/atomic-recruiting-org.md`.
   - Check: does `~/.claude/atomic-recruiting-org.md` exist and contain a value for every token in ORG.example.md?
   - If missing (atomic team): fetch the internal Notion page **"atomic-recruiting plugin — org config (internal)"** (search the Document Hub for it; requires the Notion connector from step 3) and write its token table verbatim to `~/.claude/atomic-recruiting-org.md`. Re-run this whenever Tania announces a config change.
   - If missing (external user, no access to atomic's Notion): copy `ORG.example.md` and help them fill their own instance's values.
   - **Resolution rule to remember (applies to every skill):** whenever a skill file contains `{{SOMETHING}}`, read the value from `~/.claude/atomic-recruiting-org.md` before using the URL/id.

**Report as a checklist** so they see exactly what's ready and what to fix:
```
✅ Teamtailor API key
✅ Recruiter email (you@hireatomic.com)
❌ Notion — connect it in claude.ai settings, then re-run setup
✅ Gmail
✅ Chrome + Teamtailor
✅ Applicant scripts (cleaner + spam scan)
```
If anything is ❌, they can still use whatever the live connections allow (e.g. API key alone = data queries and spreadsheets), but say which skills won't work yet.

## B. What you can do (the tour — show after setup)

Give a short, concrete tour. The core loop:

> **Post a role, end to end:** intake notes → I write the Opportunity Brief on the role's Notion page → the public JD → the interview kit → the application questions → a fully-configured Teamtailor draft (13-stage pipeline, automations, locations, kit). You review and publish. Then I can seed the job with ~5 vetted Sourced candidates for you to review.

The building blocks, with an example ask for each:
- **opp-brief** — "write the OB for [role] at [client], here are my intake notes…"
- **atomic-jd** — "draft the JD for [role]"
- **interview-kit** — "build the interview kit for [role]"
- **application-questions** — "set up the application questions for [role]"
- **tt-post-job** — "post [role] to Teamtailor" (lands as a DRAFT; you publish)
- **screened-candidate-search** — "find screened candidates for [roles] at [client]" then "add the top ones to the job"
- **candidate-summary** — "write the summary for this candidate" (paste a TT share link or id)
- **candidate-review-to-client** — "prep the review-stage candidates for [client]"
- **candidate-fit-score** — "score this candidate against the [role] brief"
- **teamtailor-connect** — "how many open jobs / candidates do we have?"

**The one rule to tell every new teammate:** the plugin prepares, you decide. Jobs land as drafts (never auto-published), candidates land as Sourced (never advanced or messaged), and missing facts get asked, never invented.

Point them to the full SOP: the Notion Document Hub page "SOP: The atomic✳HR Recruiting Plugin", and the repo README (github.com/tania-atomichr/atomic-recruiting).

## Do not
- Save the API key anywhere shared or committed; it goes only in the user's personal `~/.claude/settings.json`.
- Ask for, copy or reuse another person's Teamtailor key, or send anyone to another person's folder to find one. Each person makes their own.
- Use Tania's email for anyone else — each teammate's own inbox.
- Claim a connection works without testing it.
