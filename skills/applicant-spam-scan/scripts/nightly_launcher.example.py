"""Launcher for the nightly applicant scan. Copy this file into the scan folder on the
machine that runs the nightly job, name it teamtailor_flag.py, and fill in the two values.

The rules themselves live in ONE place, the atomic-recruiting plugin
(skills/applicant-spam-scan/scripts/teamtailor_flag.py). This launcher only holds what is
private to the machine and starts that shared script, so the nightly run and the
"scan one role" skill can never drift apart again.
"""
import os
import runpy
import sys

API_KEY = "YOUR_TEAMTAILOR_API_KEY"   # the key of whoever runs this machine's nightly job; only this job uses it
SCANNER = "/path/to/atomic-recruiting/skills/applicant-spam-scan/scripts/nightly.py"

os.environ["TEAMTAILOR_API_KEY"] = API_KEY
sys.argv = [SCANNER, "--state", os.path.dirname(os.path.abspath(__file__))] + sys.argv[1:]
runpy.run_path(SCANNER, run_name="__main__")
