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
WITHOUT_EFFECT = {"build/build.py", "build/catalog.py", "build/notes.py", "build/published.py", "build/release.py"}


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


def packages_at(commit: str) -> dict[tuple[str, str], int]:
    """Return the revision of every engine and version that a commit packages."""
    packages = {}
    for path in git("ls-tree", "-r", "--name-only", commit, "engines/").splitlines():
        name, *rest = path.split("/")[1:]
        if len(rest) == 2 and rest[0] == "versions":
            version = rest[1].removesuffix(".json")
            packages[name, version] = json.loads(git("show", f"{commit}:{path}"))["revision"]
        elif rest == ["engine.json"]:
            # Up to v0.1.1 an engine had one version, written in its descriptor.
            descriptor = json.loads(git("show", f"{commit}:{path}"))
            if "version" in descriptor:
                packages[name, descriptor["version"]] = descriptor["revision"]
    return packages


def changed_since(tag: str, commit: str | None = None) -> set[str]:
    """Return the files that differ between a tag and a commit or, without one, this folder as it is now."""
    # Without renames, or a file that moved would appear only with its new name.
    changed = git("diff", "--name-only", "--no-renames", tag, *([commit] if commit else [])).splitlines()
    if commit is None:
        changed += git("ls-files", "--others", "--exclude-standard").splitlines()
    return set(changed)


def changes_package(path: str, name: str, number: str) -> bool:
    """Tell whether a change to a file changes the package of this version of an engine."""
    if path in WITHOUT_EFFECT:
        return False
    folder, _, rest = path.partition("/")
    if folder == "build":
        # What every engine is built with changes all of them; the class of another engine does not.
        engine = rest.removesuffix(".py")
        return engine == name or not (ROOT / "engines" / engine).is_dir()
    if path.startswith(f"engines/{name}/versions/"):
        return path == f"engines/{name}/versions/{number}.json"
    return path.startswith(f"engines/{name}/")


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

    before, now = packages_at(previous), packages_at(commit)
    changed = changed_since(previous, commit)
    for name, number in sorted(before.keys() & now.keys()):
        old, new = before[name, number], now[name, number]
        affected = any(changes_package(path, name, number) for path in changed)
        if new < old:
            problems.append(f"{name} {number}: the revision cannot go back from {old} to {new}")
        elif affected and new == old:
            problems.append(f"{name} {number}: its package changed since {previous}, increase revision in "
                            f"engines/{name}/versions/{number}.json")

    # One more version of a known engine takes nothing away from people, so the third number is enough.
    engines_changed = {name for name, _ in before} != {name for name, _ in now}
    if (engines_changed or before.keys() - now.keys()) and version[:2] == parse(previous)[:2]:
        problems.append(f"an engine was added, or something was removed, since {previous}: increase the second number")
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
