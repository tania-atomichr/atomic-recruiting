#!/usr/bin/env python3
"""Check Teamtailor screening criteria before they are pasted.

Input: a JSON file {"Title": "description", ...} (or a list of {"title", "description"}).
Prints each criterion with its length and flags what Teamtailor or the method would reject:
over 150 characters, an empty title, a description that can't be checked from the resume or
answers (words like "culture fit", "passion"), and a missing "blank is not a mismatch" on Pay.
Exit code 1 when any criterion fails.
"""
import json
import re
import sys

MAX = 150
VAGUE = re.compile(r"\b(?:culture fit|passion\w*|attitude|motivated|team player|growth mindset|vibe|personality)\b", re.I)


def problems(title: str, text: str) -> list:
    out = []
    if not title.strip():
        out.append("no title")
    if len(text) > MAX:
        out.append(f"{len(text) - MAX} characters too long")
    if VAGUE.search(text):
        out.append(f"can't be checked from a resume or answers: '{VAGUE.search(text).group(0)}'")
    if re.search(r"\bpay|salary|rate\b", title, re.I) and not re.search(r"blank|unclear|open", text, re.I):
        out.append("pay criterion should say a blank or unclear answer is not a mismatch")
    return out


def main() -> int:
    data = json.load(open(sys.argv[1]))
    items = data.items() if isinstance(data, dict) else ((d.get("title", ""), d.get("description", "")) for d in data)
    bad = 0
    for title, text in items:
        p = problems(title, text)
        bad += bool(p)
        print(f"{len(text):>3}  {'FAIL' if p else 'ok  '}  {title}: {text}")
        for x in p:
            print(f"        - {x}")
    print(f"\n{'All criteria fit.' if not bad else f'{bad} to fix.'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
