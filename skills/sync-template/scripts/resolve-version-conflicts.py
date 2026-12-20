#!/usr/bin/env python3
"""Resolve merge conflicts that differ only by version, keeping the newer side.

Usage: resolve-version-conflicts.py <repo-dir>

A hunk is also resolved when one side has extra trailing lines that are absent
from the merge base (an addition, not a deletion by the other side): the common
part takes the newer version and the extra lines are kept.

All-or-nothing: if any conflict hunk is not resolvable this way, nothing is
modified and the script exits 1.
"""

import re
import subprocess
import sys
from pathlib import Path

HUNK = re.compile(
    r"<<<<<<< [^\n]*\n(?P<ours>.*?)"
    r"(?:\|\|\|\|\|\|\| [^\n]*\n(?P<base>.*?))?"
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
    pairs = list(zip(ours.splitlines(keepends=True), theirs.splitlines(keepends=True)))
    # One entry per differing line: the set of directions its versions moved (True: theirs is newer).
    moves = [
        {t > o for o, t in zip(versions(a), versions(b)) if o != t}
        for a, b in pairs
        if a != b
    ]
    directions = set().union(*moves)
    if not directions or any(len(move) > 1 for move in moves):
        return None
    if len(directions) == 1:
        return theirs if directions.pop() else ours
    # Sides are mixed, so a line without a version (e.g. a checksum) cannot be attributed to either.
    if not all(moves):
        return None
    return "".join(b if versions(b) > versions(a) else a for a, b in pairs)


def pick_newer_keeping_additions(ours: str, base: str | None, theirs: str) -> str | None:
    chosen = pick_newer(ours, theirs)
    if chosen is not None or base is None:
        return chosen
    for longer, shorter in ((ours, theirs), (theirs, ours)):
        shorter_lines = shorter.splitlines(keepends=True)
        longer_lines = longer.splitlines(keepends=True)
        head = "".join(longer_lines[: len(shorter_lines)])
        extra = "".join(longer_lines[len(shorter_lines) :])
        if not extra.strip() or extra in base:
            continue
        pair = (head, shorter) if longer is ours else (shorter, head)
        newer = pick_newer(*pair)
        if newer is not None:
            return newer + extra
    return None


def resolve(text: str) -> str | None:
    failed = False

    def replace(match: re.Match[str]) -> str:
        nonlocal failed
        chosen = pick_newer_keeping_additions(match["ours"], match["base"], match["theirs"])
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
