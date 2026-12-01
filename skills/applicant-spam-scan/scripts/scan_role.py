#!/usr/bin/env python3
"""Scan ONE Teamtailor job's applicants for fake / bot applications.

    python3 scan_role.py JOB_ID            # dry run: prints who WOULD be tagged and why, writes nothing
    python3 scan_role.py JOB_ID --write    # tags + notes in Teamtailor (only after the user said yes)
    python3 scan_role.py JOB_ID --write --rescan   # also re-check people a scan already tagged
    python3 scan_role.py JOB_ID --write --rescan --refresh-notes   # the same, and everyone gets ONE fresh note
    python3 scan_role.py JOB_ID --clean-notes          # count the scan's older notes per person, removes nothing
    python3 scan_role.py JOB_ID --clean-notes --write  # keep the scan's newest note per person, remove its older ones

Same checks and strengths as the nightly scanner (teamtailor_flag.py, bundled next to this file).
Only ever adds a tag and a note. Never moves a stage, rejects or messages anyone.
Anyone a person tagged safelist or blocklist is always skipped, even on --rescan.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent


def _state_dir() -> pathlib.Path:
    """The scan's memory. On the machine that runs the nightly scan it is that scan's own
    folder, so a one-role scan knows the same blocklist, rings and history. That folder is
    named in SPAM_SCAN_STATE, or in the one-line file ~/.atomic-recruiting/spam-scan-state."""
    home = pathlib.Path.home() / ".atomic-recruiting"
    if os.environ.get("SPAM_SCAN_STATE"):
        return pathlib.Path(os.environ["SPAM_SCAN_STATE"]).expanduser()
    pointer = home / "spam-scan-state"
    if pointer.exists() and pointer.read_text().strip():
        return pathlib.Path(pointer.read_text().strip()).expanduser()
    return home / "spam-scan"


STATE = _state_dir()
MEMORY_FILES = ("teamtailor_identity_index.json", "teamtailor_rule_hits.json", "spam_scan_settings.json",
                "teamtailor_blocklist.json")   # the last one: an older scanner's list, merged on load


def _key() -> str:
    if os.environ.get("TEAMTAILOR_API_KEY"):
        return os.environ["TEAMTAILOR_API_KEY"]
    sys.path.insert(0, str(HERE.parent.parent / "teamtailor-connect" / "scripts"))
    from tt_client import resolve_key  # same key lookup every Teamtailor skill uses
    return resolve_key()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job_id", type=int, help="Teamtailor job id (the number in /jobs/<id>/ in the job's URL)")
    ap.add_argument("--write", action="store_true", help="write tags and notes (default: dry run)")
    ap.add_argument("--rescan", action="store_true", help="re-check people already tagged by a scan")
    ap.add_argument("--no-notes", action="store_true", help="tags only, no notes")
    ap.add_argument("--refresh-notes", action="store_true",
                    help="with --write --rescan: write each person's note again even when their tag stays, "
                         "so everyone ends with ONE note in today's wording (the scan's older notes are removed)")
    ap.add_argument("--clean-notes", action="store_true",
                    help="scan nobody: only remove the scan's older notes, keeping its newest per person "
                         "(notes people wrote are never touched; without --write it only counts)")
    args = ap.parse_args()

    os.environ["TEAMTAILOR_API_KEY"] = _key()
    STATE.mkdir(parents=True, exist_ok=True)
    # A dry run works on a throwaway copy of the scan memory, so it changes nothing at all.
    workdir = STATE if args.write else pathlib.Path(tempfile.mkdtemp(prefix="spam-scan-dry-"))
    if not args.write:
        for fname in MEMORY_FILES:
            if (STATE / fname).exists():
                shutil.copy(STATE / fname, workdir / fname)
        runs = STATE / "teamtailor_answer_runs" / f"{args.job_id}.json"   # this job's answer phrases
        if runs.exists():
            (workdir / "teamtailor_answer_runs").mkdir(exist_ok=True)
            shutil.copy(runs, workdir / "teamtailor_answer_runs" / runs.name)
        # No rule history yet: the accuracy report rebuilds it from the scan's log.
        if not (STATE / "teamtailor_rule_hits.json").exists() and (STATE / "teamtailor_flagged.csv").exists():
            shutil.copy(STATE / "teamtailor_flagged.csv", workdir / "teamtailor_flagged.csv")
    os.chdir(workdir)   # the scanner keeps its files (memory, log CSV, checkpoint) in the working dir

    sys.path.insert(0, str(HERE))
    import teamtailor_flag as t

    if args.clean_notes:
        ids = sorted({str(c["id"]) for _, c in t.iter_job_applications(args.job_id)}, key=int)
        people, notes = t.clean_notes(ids, write=args.write)
        print(f"job {args.job_id}: {len(ids)} applicants checked, {people} had more than one scan note, "
              f"{notes} older scan notes {'removed' if args.write else 'would be removed (nothing changed)'}")
        return 0

    t.JOB_ID = args.job_id
    t.SCAN_ALL = False
    t.RESET_SINCE = None
    t.DRY_RUN = not args.write
    t.FORCE_REPROCESS = args.rescan
    t.WRITE_NOTES = args.write and not args.no_notes
    t.REFRESH_NOTES = bool(args.refresh_notes and args.write and not args.no_notes)
    t.PARTNER_JOB_ONLY = True   # never tag people outside this job
    t.CHECKPOINT_FILE = pathlib.Path(f"checkpoint_job_{args.job_id}.json")
    if args.rescan and t.CHECKPOINT_FILE.exists():
        t.CHECKPOINT_FILE.unlink()
    print(f"{'WRITE' if args.write else 'DRY RUN (nothing written)'} · job {args.job_id}"
          f"{' · rescan' if args.rescan else ''} · files in {workdir}")
    t.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
