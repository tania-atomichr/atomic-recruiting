---
name: "internal-pool-candidates"
description: "Add a pasted list of existing Teamtailor candidates to a client's internal \"(screened pool)\" job, check fit against the live job, and reject weak fits without an email, only on a yes."
---

# Add candidates to an internal screened-pool job

Use when someone pastes a candidate list (usually a CSV with TT profile URLs ending in /candidate/<id>) and says "add these to the internal role".

## 1. Find the job
- `list_jobs` with status open, unlisted AND draft. Internal pools are named "[Internal] <Client> — <Role> (screened pool)" and are often still Drafts.
- The pool's body names the live client job id; read that job's "You Bring" list for the must-haves.
- If several match, ask which one before adding anyone.

## 2. Make it accept candidates
- `add_candidate_to_job` refuses Draft jobs. Fix: `get_job_approval` for the version, then `complete_job_creation` (sets Unlisted, does not publish).

## 3. Screen BEFORE adding
- Compare every row against the live job's must-haves (core skill, spend level, hands-on vs managerial, client-facing, industry fit, geo) and against the sheet's own watch-outs.
- Flag: off-role current titles, not hands-on, wrong platform, lead gen vs e-com, off-geo, already shown to or rejected by the client, in the client's other active processes.
- Show the person the groups (strong / borderline / weak / flagged) and ask which to add, rather than adding everything and cleaning up afterwards.
- Don't create candidates. Don't invent fit scores; say the sort came from the sheet and profile data.

## 4. Add
- `add_candidate_to_job` for each id, in parallel batches. Check that the returned names match the sheet.

## 5. Reject without an email (the connector has no reject action)
- Only on a clear yes: show the names first and wait. Never reject anyone on your own call.
- REST API: `PATCH https://api.na.teamtailor.com/v1/job-applications/{id}` with body `{"data":{"id":"<id>","type":"job-applications","attributes":{"rejected-at":"<ISO now>"}}}` and headers `Authorization: Token token=<KEY>`, `X-Api-Version: 20240904`, `Content-Type: application/vnd.api+json`.
- This sends no candidate email; the timeline logs actor "candidate". Test one, check `list_messages`, then do the rest.
- Key: the person's OWN key, from env `TEAMTAILOR_API_KEY` (atomic-onboarding sets it up). Never print it, put it in chat or use someone else's.

## 6. Report
- One reply: how many are in the pool, who was rejected, confirmation that no emails went out.
- Optional: offer to post each candidate's Fit/Why/Watch-outs as an application comment.

Handle the Teamtailor steps end to end rather than handing the person manual UI steps.
