# Versions and releases

A tag such as `v0.1.0` is a version of the **whole repository**: its release holds every version of every engine
for every system, and their catalog. A single engine is never tagged.

| What changed since the last release | Tag | Revision in `versions/<version>.json` |
|---|---|---|
| Engine added or removed, version removed, or a system added | second number: `v0.2.0` | 1 for a new version |
| Version of a known engine added | third number: `v0.1.1` | 1 for the new version |
| Only the package corrected: our program, Perl, a module, the rules | third number: `v0.1.1` | increased |
| Only documents or checks | no release needed | same |

The revision matters: Sandpost offers an update only for a higher revision of the installed version. If a
package changes and its revision does not, installed copies never get it. Another version is never an update:
it appears in the list of versions, and people decide whether to download and use it.

## Publish

Only when the maintainer asks for it. Write the notes, commit to `main`, wait for the checks on every system, then:

```sh
python3 build/release.py v0.2.0
git tag -a v0.2.0 -m "Sandpost Spam Engine v0.2.0"
git push origin v0.2.0
```

The tag does everything else: the workflow checks it, builds the archives that changed, takes the others from
the release before, tries all of them, writes the catalog and the text of the release, and publishes all of it together. If anything fails, nothing is published. Never create a release or upload its files by hand.

Every copy of Sandpost that starts from then on downloads the `catalog.json` of the latest release and offers
the new packages to its Owners: **a published release reaches people at once**, without a new version of
Sandpost. What they installed before stays, even when the catalog no longer lists it.

The release builds of Sandpost also compile that catalog in, for computers without a connection. To update the
copy in its repository, run `yarn spam-engines:update` there.

## Notes

`release-notes/<tag>.md` says what changed, as in the releases of Sandpost: a list that starts from the commits
since the last version but is written for the people who use the engines. Without it the tag is refused, and
`build/release.py` prints those commits.

- The file has the exact name of the tag: `release-notes/v0.2.0.md` for `v0.2.0`.
- One change for each line, as `- Added ….`, `- Updated ….`, `- Changed ….`, `- Fixed ….` or `- Removed ….`,
  in plain English. Twelve at most; a few are better.
- Say what is different for the person, not how it was done. Leave out refactors, tests and documents.
- Say when scores can change, for example with new rules or a new version of an engine.
- Only the list: the workflow adds the title, the packages and the link to every change.

## What enforces this

`build/release.py` runs before every push (`.githooks/pre-push`, enabled in each clone with
`git config core.hooksPath .githooks`), on every push to `main` that prepares a release and again from the tag.
The rulesets are on GitHub and hold for everybody, whatever is installed on their computer.

Tag the commit that adds the notes, or a later one that ran the checks: a commit that only changes documents
does not run them, so its tag is refused.

| Rule | Enforced by |
|---|---|
| Only tags such as `v0.1.0` | GitHub ruleset "Only version tags", then `build/release.py` |
| A version tag is never moved or deleted | GitHub ruleset "Version tags never change" |
| The tag is on `main`, and greater than the last | Release workflow |
| Revision and second number are increased when needed | `build/release.py` |
| The version has its notes, well written and with the right name | `build/release.py` |
| The tagged commit passed Release rules and the checks of every system | GitHub ruleset "Version tags need green checks" |
| Every archive exists and works | `conformance/run.py`, `build/catalog.py` |

If a release fails without publishing anything and the cause is GitHub, run the workflow again. If the cause
is here, fix it and use the next version: the failed tag stays unused.
