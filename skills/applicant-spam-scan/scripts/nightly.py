#!/usr/bin/env python3
"""The nightly scan: every NEW applicant on every job, with the same rules as scan_role.py.

    python3 nightly.py --state "/path/to/scan folder"            # tags + notes
    python3 nightly.py --state "/path/to/scan folder" --dry-run  # prints only

The state folder keeps the scan's memory (who was scanned, shared phones and addresses, the
blocklist, what each rule said) and may hold spam_scan_settings.json with private values:
    {"api_key": "...", "jd_echo_terms": {"<job id>": ["phrase only the client's product has"]},
     "throwaway_domains": ["..."], "linkedin_code_dates": [["445", "2026-10"]]}
Only ever adds a tag and a note. Never moves a stage, rejects or messages anyone, and never
changes anyone a person tagged safelist or blocklist.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", default=os.environ.get("SPAM_SCAN_STATE") or ".",
                    help="folder with the scan's memory and settings (default: current folder)")
    ap.add_argument("--dry-run", action="store_true", help="print what would be tagged, write nothing")
    args = ap.parse_args()

    os.chdir(pathlib.Path(args.state).expanduser())   # settings and memory are read from here
    sys.path.insert(0, str(HERE))
    import teamtailor_flag as t

    if not t.API_KEY:
        sys.path.insert(0, str(HERE.parent.parent / "teamtailor-connect" / "scripts"))
        from tt_client import resolve_key
        t.API_KEY = resolve_key()
        t.SESSION.headers["Authorization"] = f"Token token={t.API_KEY}"
    t.JOB_ID, t.SCAN_ALL = None, True
    t.RESET_SINCE = t._SETTINGS.get("reset_since")   # a one-time re-tag only when a person asks for it
    t.DRY_RUN = args.dry_run
    t.FORCE_REPROCESS = False
    t.WRITE_NOTES = not args.dry_run
    t.PARTNER_JOB_ONLY = False
    t.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
