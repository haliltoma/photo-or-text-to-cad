"""Write a pytest JUnit report as a GitHub job summary: counts, and every skip reason.

Usage: ci_summary.py <junit.xml> <title>   (appends Markdown to $GITHUB_STEP_SUMMARY)
Exits non-zero if the run collected no tests at all ("green but empty").
"""

from __future__ import annotations

import os
import sys
import xml.etree.ElementTree as ET
from collections import Counter


def main() -> int:
    path, title = sys.argv[1], sys.argv[2]
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        print(f"no readable report {path}: {exc}")
        return 1
    passed = failed = skipped = 0
    reasons: Counter[str] = Counter()
    for case in root.iter("testcase"):
        skip = case.find("skipped")
        if skip is not None:
            skipped += 1
            reasons[(skip.get("message") or "").strip()[:160]] += 1
        elif case.find("failure") is not None or case.find("error") is not None:
            failed += 1
        else:
            passed += 1
    lines = [
        f"### {title}",
        "",
        f"passed **{passed}**, failed **{failed}**, skipped **{skipped}**",
        "",
    ]
    if reasons:
        lines += ["| skipped | reason |", "|---:|---|"]
        lines += [f"| {n} | {r or '(no reason)'} |" for r, n in reasons.most_common()]
    text = "\n".join(lines) + "\n"
    print(text)
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0 if passed + failed + skipped > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
