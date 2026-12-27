"""Check that a tag may become a release. Run it before creating the tag; the release workflow runs it again."""

import argparse
import json
import re
import subprocess

from engine import ROOT

VERSION = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
#: Files of the build that never change what a package contains.
WITHOUT_EFFECT = {"build/catalog.py", "build/notes.py", "build/release.py"}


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


def find_missing_notes(tag: str, commit: str, previous: str | None) -> list[str]:
    """Return a problem when the commit has no notes for the version, with the commits to write them from."""
    path = notes_path(tag)
    if git("ls-tree", "--name-only", commit, path) and git("show", f"{commit}:{path}").strip():
        return []
    commits = git("log", "--reverse", "--format=    %s", f"{previous}..{commit}" if previous else commit)
    return [f"{path} is missing or empty: write and commit what changed for people, from these commits:\n{commits}"]


def find_problems(tag: str, commit: str) -> list[str]:
    """Return why the commit cannot be released with this tag."""
    version = parse(tag)
    previous = previous_tag(tag)
    problems = find_missing_notes(tag, commit, previous)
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--commit", default="HEAD")
    options = parser.parse_args()
    problems = find_problems(options.tag, options.commit)
    if problems:
        raise SystemExit("\n".join([f"{options.tag} cannot be released:", *(f"- {problem}" for problem in problems)]))
    print(f"{options.tag} can be released")


if __name__ == "__main__":
    main()
