# Versions and releases

A tag such as `v0.1.0` is a version of the **whole repository**: its release holds every engine for every
system, and their catalog. A single engine is never tagged.

| What changed since the last release | Tag | Revision in `engine.json` |
|---|---|---|
| Engine added, removed or updated to another version, or a system added | second number: `v0.2.0` | 1 for a new version |
| Only the package corrected: our program, Perl, a module, the rules | third number: `v0.1.1` | increased |
| Only documents or checks | no release needed | same |

The revision matters: Sandpost compares version and revision to offer an update. If a package changes and
they do not, installed copies never get it.

## Publish

Only when the maintainer asks for it. Commit to `main`, wait for the checks on every system, then:

```sh
python3 build/release.py v0.2.0
git tag -a v0.2.0 -m "Sandpost Spam Engine v0.2.0"
git push origin v0.2.0
```

The workflow checks the tag, builds and tries every archive again, writes the catalog and publishes all of it
together. Never create a release or upload its files by hand.

Then copy the `catalog.json` of the release, unchanged, into `crates/sandpost-spam-check/catalog.json` of
Sandpost. Sandpost offers the new packages from its own next version.

## What enforces this

| Rule | Enforced by |
|---|---|
| Only tags such as `v0.1.0` | GitHub ruleset "Only version tags", then `build/release.py` |
| A version tag is never moved or deleted | GitHub ruleset "Version tags never change" |
| The tag is on `main`, and greater than the last | Release workflow |
| Revision and second number are increased when needed | `build/release.py` |
| Every archive exists and works | `conformance/run.py`, `build/catalog.py` |

If a release fails without publishing anything and the cause is GitHub, run the workflow again. If the cause
is here, fix it and use the next version: the failed tag stays unused.
