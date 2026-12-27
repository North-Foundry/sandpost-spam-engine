"""Check that a tag may become a release. Run it before creating the tag; the release workflow runs it again."""

# The push hook runs this with the python3 of the system, which on macOS is 3.9.
from __future__ import annotations

import argparse
import json
import re
import subprocess

from engine import ROOT

VERSION = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
#: A line of the notes: one change, in one sentence or more.
CHANGE = re.compile(r"- (Added|Updated|Changed|Fixed|Removed) \S.*\.")
MAXIMUM_CHANGES = 12
#: Files of the build that never change what a package contains.
WITHOUT_EFFECT = {"build/build.py", "build/catalog.py", "build/notes.py", "build/release.py"}


def git(*arguments: str) -> str:
    """Return the output of a Git command in this repository."""
    return subprocess.run(
        ["git", *arguments], cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8",
    ).stdout


def parse(tag: str) -> tuple[int, ...]:
    """Return the numbers of a version such as v0.1.0."""
    match = VERSION.fullmatch(tag)
    if match is None:
        raise SystemExit(f"{tag} is not a version such as v0.1.0")
    return tuple(map(int, match.groups()))


def engines_at(commit: str) -> dict[str, tuple[str, int]]:
    """Return the version and revision of every engine at a commit."""
    engines = {}
    for path in git("ls-tree", "-r", "--name-only", commit, "engines/").splitlines():
        if path.endswith("/engine.json") and path.count("/") == 2:
            descriptor = json.loads(git("show", f"{commit}:{path}"))
            engines[path.split("/")[1]] = (descriptor["version"], descriptor["revision"])
    return engines


def notes_path(tag: str) -> str:
    """Return where the notes of a version are written."""
    return f"release-notes/{tag}.md"


def previous_tag(tag: str) -> str | None:
    """Return the greatest version tag beside this one."""
    others = [other for other in git("tag", "--list", "v*").split() if VERSION.fullmatch(other) and other != tag]
    return max(others, key=parse, default=None)


def find_notes_problems(tag: str, commit: str, previous: str | None) -> list[str]:
    """Return what is wrong with the notes of a version; without notes, show the commits to write them from."""
    path = notes_path(tag)
    lines = []
    if git("ls-tree", "--name-only", commit, path):
        lines = [line for line in git("show", f"{commit}:{path}").splitlines() if line.strip()]
    if not lines:
        commits = git("log", "--reverse", "--format=    %s", f"{previous}..{commit}" if previous else commit)
        return [f"{path} is missing or empty: write and commit what changed for people, from these commits:\n{commits}"]
    problems = [f"{path}: not a change as '- Added ….': {line}" for line in lines if not CHANGE.fullmatch(line)]
    if len(lines) > MAXIMUM_CHANGES:
        problems.append(f"{path}: {len(lines)} changes, keep the {MAXIMUM_CHANGES} that matter most")
    return problems


def find_problems(tag: str, commit: str) -> list[str]:
    """Return why the commit cannot be released with this tag."""
    version = parse(tag)
    previous = previous_tag(tag)
    problems = find_notes_problems(tag, commit, previous)
    if previous is None:
        return problems
    if version <= parse(previous):
        return [f"{tag} must be greater than {previous}"]

    before, now = engines_at(previous), engines_at(commit)
    changed = set(git("diff", "--name-only", previous, commit).splitlines()) - WITHOUT_EFFECT
    for name in sorted(before.keys() & now.keys()):
        # What every engine is built with changes all of them.
        affected = any(path.startswith(("build/", f"engines/{name}/")) for path in changed)
        if now[name][0] == before[name][0] and now[name][1] < before[name][1]:
            problems.append(f"{name}: the revision cannot go back from {before[name][1]} to {now[name][1]}")
        elif affected and now[name] == before[name]:
            problems.append(f"{name}: its package changed since {previous}, increase revision in its engine.json")

    versions_changed = {name: engine[0] for name, engine in before.items()} != {
        name: engine[0] for name, engine in now.items()
    }
    if versions_changed and version[:2] == parse(previous)[:2]:
        problems.append(f"an engine was added, removed or updated since {previous}: increase the second number")
    return problems


def find_next(commit: str) -> str | None:
    """Return the version that the commit prepares: the one with notes and no tag yet."""
    paths = git("ls-tree", "--name-only", commit, "release-notes/").split()
    names = [path.removeprefix("release-notes/") for path in paths]
    tags = set(git("tag", "--list", "v*").split())
    versions = []
    for name in names:
        tag = name.removesuffix(".md")
        if name == tag or VERSION.fullmatch(tag) is None:
            raise SystemExit(f"release-notes/{name}: the name must be a version, such as v0.1.0.md")
        if tag not in tags:
            versions.append(tag)
    if len(versions) > 1:
        raise SystemExit(f"notes for more than one version without a tag: {', '.join(sorted(versions))}")
    return versions[0] if versions else None


def main() -> None:
    """Check a tag or, without one, the version that is being prepared."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", nargs="?", help="without it, the version that has notes and no tag yet")
    parser.add_argument("--commit", default="HEAD")
    options = parser.parse_args()
    following = find_next(options.commit)
    tag = options.tag or following
    if tag is None:
        print("no release is being prepared")
        return
    problems = find_problems(tag, options.commit)
    if problems:
        raise SystemExit("\n".join([f"{tag} cannot be released:", *(f"- {problem}" for problem in problems)]))
    print(f"{tag} can be released")


if __name__ == "__main__":
    main()
