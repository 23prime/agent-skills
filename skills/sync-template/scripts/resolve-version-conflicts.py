#!/usr/bin/env python3
"""Resolve merge conflicts that differ only by version, keeping the newer side.

Usage: resolve-version-conflicts.py <repo-dir>

All-or-nothing: if any conflict hunk is not a pure version difference, nothing
is modified and the script exits 1.
"""

import re
import subprocess
import sys
from pathlib import Path

HUNK = re.compile(
    r"<<<<<<< [^\n]*\n(?P<ours>.*?)"
    r"(?:\|\|\|\|\|\|\| [^\n]*\n.*?)?"
    r"=======\n(?P<theirs>.*?)>>>>>>> [^\n]*\n",
    re.DOTALL,
)
VERSION = re.compile(r"\d+(?:\.\d+)+")
VOLATILE = [
    (re.compile(r"sha256:[0-9a-f]{64}"), "HASH"),
    (re.compile(r"@[0-9a-f]{40}"), "@SHA"),
    (re.compile(r"/assets/\d+"), "/assets/ID"),
    (VERSION, "VER"),
]


def normalize(text: str) -> str:
    for pattern, placeholder in VOLATILE:
        text = pattern.sub(placeholder, text)
    return text


def versions(text: str) -> list[tuple[int, ...]]:
    return [tuple(map(int, v.split("."))) for v in VERSION.findall(text)]


def pick_newer(ours: str, theirs: str) -> str | None:
    if normalize(ours) != normalize(theirs):
        return None
    ours_v, theirs_v = versions(ours), versions(theirs)
    if ours_v == theirs_v:
        return None
    return theirs if theirs_v > ours_v else ours


def resolve(text: str) -> str | None:
    failed = False

    def replace(match: re.Match[str]) -> str:
        nonlocal failed
        chosen = pick_newer(match["ours"], match["theirs"])
        if chosen is None:
            failed = True
            return match[0]
        return chosen

    resolved = HUNK.sub(replace, text)
    return None if failed else resolved


def main() -> int:
    repo = Path(sys.argv[1]).resolve()
    names = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=U"],
        cwd=repo, capture_output=True, text=True, check=True,
    ).stdout.split()
    if not names:
        print("no conflicted files", file=sys.stderr)
        return 1

    resolved: dict[Path, str] = {}
    for name in names:
        path = repo / name
        result = resolve(path.read_text())
        if result is None:
            print(f"not a pure version conflict: {name}", file=sys.stderr)
            return 1
        resolved[path] = result

    for path, text in resolved.items():
        path.write_text(text)
    subprocess.run(["git", "add", *names], cwd=repo, check=True)
    print("\n".join(f"resolved: {n}" for n in names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
