#!/usr/bin/env python3
"""Run the applicant fit filter on ONE Teamtailor job.

    python3 fit_role.py JOB_ID                    # dry run: counts + a CSV, writes nothing to Teamtailor
    python3 fit_role.py JOB_ID --n 100            # only the newest 100 applicants
    python3 fit_role.py JOB_ID --facts facts.json # add company facts (from the sourcing app's company_facts) first
    python3 fit_role.py JOB_ID --write            # tag fit-out + one note (only after the user said yes)

Reads applicants the same way as the spam scan (its teamtailor_flag.py, bundled next door): the CV file,
the application answers, the person's other applications. Only ever adds the tag `fit-out` and one note.
Never moves, rejects or messages anyone. People who fit get no tag. A person overrules it with the tag
`confirmed-fit`; if they just remove fit-out instead, the filter also remembers (fit_tagged.json) and never adds it to that applicant again.

Memory, in the spam scan's state folder (SPAM_SCAN_STATE or ~/.atomic-recruiting/spam-scan-state):
  fit_roles.json      {job_id: settings} the role's rules, filled from its brief (see SKILL.md)
  fit_companies.json  {company key: {kind, size, headcount}} what the sourcing app's company list said
  fit_tagged.json     {candidate id: date} everyone the filter ever tagged (a missing tag = a person took it off)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import re
import sys
from datetime import datetime, timedelta, timezone

HERE = pathlib.Path(__file__).resolve().parent
SCAN = HERE.parent.parent / "applicant-spam-scan" / "scripts"
CONNECT = HERE.parent.parent / "teamtailor-connect" / "scripts"
sys.path.insert(0, str(HERE))
import fit_rules as R   # noqa: E402

EARLY_STAGES = {"inbox", "new", "applied", "sourced", "reviewing", "review", "invitados", "invited", "leads",
                "lead", "talent pool"}
REJECTED_WINDOW_DAYS = 180


def state_dir() -> pathlib.Path:
    if os.environ.get("SPAM_SCAN_STATE"):
        return pathlib.Path(os.environ["SPAM_SCAN_STATE"]).expanduser()
    pointer = pathlib.Path.home() / ".atomic-recruiting" / "spam-scan-state"
    if pointer.exists() and pointer.read_text().strip():
        return pathlib.Path(pointer.read_text().strip()).expanduser()
    return pathlib.Path.home() / ".atomic-recruiting" / "spam-scan"


def load(path: pathlib.Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def default_settings(job: dict) -> dict:
    """What the Teamtailor job alone says. The role's saved settings (from its brief) win over these."""
    title = (job.get("title") or "") + " " + (job.get("internal-name") or "")
    fams = R.family_of(title)
    senior = bool(re.search(r"\b(senior|sr\.?|staff|principal|lead)\b", title, re.I))
    return {"family": sorted(fams)[0] if len(fams) == 1 else None, "senior": senior,
            "min_years": 4 if senior else None, "full_time": True, "client_names": [],
            "place": {}, "small_company": False, "outsourcing_out": False}


def answers(t, cid) -> dict:
    """{"based": ..., "availability": ...} from the application answers."""
    out = {"based": "", "availability": ""}
    try:
        resp = t.api_get(f"/v1/candidates/{cid}/answers", params={"page[size]": 30, "include": "question"})
    except Exception:
        return out
    qt = {q["id"]: ((q.get("attributes") or {}).get("title") or "").lower() for q in resp.get("included", [])}
    for a in resp.get("data") or []:
        qid = (((a.get("relationships") or {}).get("question") or {}).get("data") or {}).get("id")
        q = qt.get(qid, "")
        if "where are you based" in q or "where are you located" in q:
            out["based"] = out["based"] or t._answer_text(a)
        elif "availability" in q:
            out["availability"] = out["availability"] or t._answer_text(a)
    return out


def rejected_before(t, cid, job_id, client_names, jobs_cache) -> str:
    """'rejected at <stage> for this client on <date>' when a search of the same client turned them down at
    screening or later in the last 6 months. A rejection while still in Inbox or review does not count."""
    if not client_names:
        return ""
    try:
        resp = t.api_get(f"/v1/candidates/{cid}/job-applications", params={"include": "stage,job", "page[size]": 30})
    except Exception:
        return ""
    inc = {(i["type"], i["id"]): i.get("attributes") or {} for i in resp.get("included", [])}
    since = datetime.now(timezone.utc) - timedelta(days=REJECTED_WINDOW_DAYS)
    names = [R.fold(n) for n in client_names]
    for app in resp.get("data") or []:
        a = app.get("attributes") or {}
        when = a.get("rejected-at")
        if not when:
            continue
        try:
            at = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
        except ValueError:
            continue
        if at < since:
            continue
        rel = app.get("relationships") or {}
        sid = ((rel.get("stage") or {}).get("data") or {}).get("id")
        jid = ((rel.get("job") or {}).get("data") or {}).get("id")
        stage = R.fold((inc.get(("stages", sid)) or {}).get("name"))
        if not stage or stage in EARLY_STAGES:
            continue
        job = inc.get(("jobs", jid)) or {}
        if not job and jid:
            if jid not in jobs_cache:
                try:
                    jobs_cache[jid] = (t.api_get(f"/v1/jobs/{jid}").get("data") or {}).get("attributes") or {}
                except Exception:
                    jobs_cache[jid] = {}
            job = jobs_cache[jid]
        where = R.fold(f"{job.get('title') or ''} {job.get('internal-name') or ''}")
        if str(jid) == str(job_id) or R.has(names, where):
            return f"turned down at {stage.title()} for this client on {at.date().isoformat()}"
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job_id", type=int)
    ap.add_argument("--n", type=int, default=0, help="only the newest N applicants (default: all)")
    ap.add_argument("--facts", default="", help="JSON of company facts to add to fit_companies.json first")
    ap.add_argument("--write", action="store_true", help="tag fit-out + note (default: dry run)")
    args = ap.parse_args()

    if not os.environ.get("TEAMTAILOR_API_KEY"):
        sys.path.insert(0, str(CONNECT))
        from tt_client import resolve_key
        os.environ["TEAMTAILOR_API_KEY"] = resolve_key()
    sys.path.insert(0, str(SCAN))
    import teamtailor_flag as t

    state = state_dir()
    state.mkdir(parents=True, exist_ok=True)
    roles = load(state / "fit_roles.json", {})
    facts = load(state / "fit_companies.json", {})
    ever_tagged = load(state / "fit_tagged.json", {})
    if args.facts:
        for name, f in (load(pathlib.Path(args.facts), {}) or {}).items():
            k = R.company_key(name)
            if k and isinstance(f, dict) and (f.get("kind") or f.get("size") or f.get("headcount")):
                facts[k] = {x: f.get(x) for x in ("kind", "size", "headcount") if f.get(x)}
        (state / "fit_companies.json").write_text(json.dumps(facts, indent=1, sort_keys=True))

    job = (t.api_get(f"/v1/jobs/{args.job_id}").get("data") or {}).get("attributes") or {}
    s = default_settings(job)
    saved = roles.get(str(args.job_id))
    s.update(saved or {})
    print(f"{'WRITE' if args.write else 'DRY RUN (nothing written)'} · job {args.job_id} · {job.get('title', '')[:60]}")
    print("Settings:", json.dumps(s), "(saved for this role)" if saved else "(from the job only: no saved settings)")

    apps = list(t.iter_job_applications(args.job_id))
    apps.sort(key=lambda ac: (ac[0].get("attributes") or {}).get("created-at") or "", reverse=True)
    if args.n:
        apps = apps[: args.n]

    rows, reasons_count, jobs_cache, unknown = [], {}, {}, set()
    tagged = skipped_keep = 0
    for app, cand in apps:
        cid, a = cand["id"], cand.get("attributes") or {}
        tags = set(t._tags_as_list(a.get("tags")))
        if R.KEEP_TAG in tags or (str(cid) in ever_tagged and R.TAG not in tags):
            skipped_keep += 1          # a person said they fit: their call stands
            continue
        text = ""
        url = a.get("resume") or ""
        if url:
            b = t.download_url(url)
            text = t.extract_resume_text(t.detect_file_type(url, b), b) if b else ""
        job_now = R.current_from_summary(a.get("resume-summary") or "")   # Teamtailor's own read of the CV
        if not job_now["title"]:
            job_now = R.current_job(text)                                   # else read the CV file
        ans = answers(t, cid)
        person = {**job_now, "years": R.years_worked(text), "place": R.place_of(ans["based"], text),
                  "availability": ans["availability"],
                  "rejected_before": rejected_before(t, cid, args.job_id, s.get("client_names"), jobs_cache)}
        reasons = R.judge(person, s, facts)
        size, kind, src = R.company_size(job_now["company"], facts)
        if job_now["company"] and not size and not kind:
            unknown.add(job_now["company"])
        for r in reasons:
            key = r.split(" (")[0].split(";")[0]
            reasons_count[key] = reasons_count.get(key, 0) + 1
        verdict = "fit-out" if reasons else ("stays" if (job_now["title"] or ans["based"]) else "left alone")
        if reasons and args.write:
            try:
                if R.TAG not in tags:
                    t.api_patch(f"/v1/candidates/{cid}", {"data": {"type": "candidates", "id": cid,
                                                                   "attributes": {"tags": sorted(tags | {R.TAG})}}})
                body = R.note_text(reasons)
                old = [n for n in t.candidate_notes(cid) if t._note_text(n.get("body")).startswith(R.NOTE_OPENER)]
                if not any(t._note_text(n.get("body")) == body for n in old):
                    t.add_note(cid, body)
                    for n in old:
                        t.api_delete(f"/v1/notes/{n['id']}")
                tagged += 1
                ever_tagged.setdefault(str(cid), datetime.now(timezone.utc).date().isoformat())
            except Exception as e:
                print(f"  [{cid}] not written ({e})")
        rows.append({"candidate_id": cid, "scan_tags": " ".join(sorted(tags)), "current_title": job_now["title"],
                     "current_company": job_now["company"], "company_size": size, "company_kind": kind,
                     "years": person["years"], "based": ans["based"][:80], "availability": ans["availability"][:80],
                     "verdict": verdict, "reasons": "; ".join(reasons), "cv_job_line": job_now["line"]})
        print(f"{cid} | {verdict:10} | {job_now['title'][:34]} @ {job_now['company'][:24]} | {ans['based'][:24]} | "
              f"{'; '.join(reasons)[:120]}", flush=True)

    if args.write:
        (state / "fit_tagged.json").write_text(json.dumps(ever_tagged, indent=1, sort_keys=True))
    out = pathlib.Path(f"fit_{args.job_id}.csv")
    if rows:
        with out.open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows({k: (str(v).replace("\x00", "") if v is not None else "") for k, v in r.items()} for r in rows)
    (pathlib.Path(f"fit_unknown_companies_{args.job_id}.json")).write_text(json.dumps(sorted(unknown), indent=1))
    n = len(rows)
    nout = sum(1 for r in rows if r["verdict"] == "fit-out")
    alone = sum(1 for r in rows if r["verdict"] == "left alone")
    print(f"\n{'WRITTEN' if args.write else 'READ ONLY'}. {n} applicants. fit-out {nout} · stay {n - nout - alone} · "
          f"left alone (nothing to read) {alone} · skipped (a person said they fit) {skipped_keep}" + (f" · tagged {tagged}" if args.write else ""))
    print("Reasons (one person can have several):")
    for k, v in sorted(reasons_count.items(), key=lambda x: -x[1]):
        print(f"  {v:4d}  {k}")
    print("fit-out by scan pile:")
    for tag in ("spam-likely", "spam-suspicious", "auto-apply", "cv-clean", "cv-verified"):
        pile = [r for r in rows if tag in r["scan_tags"].split()]
        if pile:
            print(f"  {tag:16} {sum(1 for r in pile if r['verdict'] == 'fit-out')} of {len(pile)}")
    print(f"Companies with no facts yet: {len(unknown)} (fit_unknown_companies_{args.job_id}.json)")
    print(f"Rows: {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
