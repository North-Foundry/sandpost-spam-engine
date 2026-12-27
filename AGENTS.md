# Instructions for this repository

This repository builds the spam engines that Sandpost downloads and runs on people's computers. Read
`README.md` for the layout and the commands, and `protocol/README.md` before touching an engine.

## Rules

1. **No third-party files in Git.** Perl, SpamAssassin, rules and modules are downloaded by the build from
   `engines/<name>/sources.json`, always with an exact version and a checksum. Never use "latest" and never
   skip a checksum. Take a new checksum from the publisher, not only from the file you downloaded.
2. **Sandpost knows the protocol, not the engines.** What is specific to an engine stays in its folder and
   its class. Report the engine's own score: never convert it to a common scale.
3. **What changes between systems stays in one place:** the classes in `build/perl.py` for engines in Perl.
4. **Every archive passes `conformance/run.py` on the system it is for.** Never weaken or skip a check to
   make an engine pass. A new behavior in the protocol needs a new check.
5. **Engines work offline and touch nothing else.** They use only their package, the state folder and the
   user's rules, which they never change.
6. **Packages include the licenses** of everything in them.
7. **Descriptor and protocol are a contract** with published versions of Sandpost. An incompatible change
   needs a new `protocol` number.

## Versions

- A tag `vX.Y.Z` is a version of the **whole repository**. Never tag a single engine.
- Until 1.0.0: increase `Y` when an engine is added, removed or updated to another version, or a system is
  added; increase `Z` when a package is only corrected.
- When the package of an engine changes but its version does not, increase `revision` in its `engine.json`.
  With a new version, `revision` starts again from 1. Without this, installed copies never get the change.
- **A published release never changes.** Do not move a tag, replace a file or publish a version again: fix
  the problem in a new version.

## Publishing a release

Publish only when the maintainer asks for it. Commit to `main`, wait for the checks on every system, then:

```sh
python3 build/release.py v0.2.0
git tag -a v0.2.0 -m "Sandpost Spam Engine v0.2.0"
git push origin v0.2.0
```

`build/release.py` refuses a tag that breaks the rules on versions, and the release workflow runs it again.
Never create a release or upload its files by hand. Sandpost then copies the `catalog.json` of that release,
unchanged, into `crates/sandpost-spam-check/catalog.json`.

## Style

- Python: standard library only, type hints, a docstring for every function. Comments say why, not what.
- Text in English. Commits as `type(scope): summary`, for example `fix(spamassassin): …`.
