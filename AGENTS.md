# Instructions for this repository

This repository builds the spam engines that Sandpost downloads and runs on people's computers. Read the
documents that your change touches before editing, and update them with it:

- `.agents/docs/overview.md`: what the repository is for, its words and why it works this way. Start here.
- `.agents/docs/building.md`: how an archive is built and what each build file does.
- `.agents/docs/adding.md`: updating an engine, adding an engine or a system.
- `.agents/docs/releases.md`: versions, tags, publishing and what enforces the rules.
- `protocol/README.md`: how Sandpost and an engine talk.

## When you are asked for a tag or a release

Do these in order, and stop at the first that fails. Never go around a refusal: fix its cause.

1. Read `.agents/docs/releases.md` and choose the version `vX.Y.Z` from what changed.
2. Write `release-notes/vX.Y.Z.md`. **Its name is exactly the name of the tag.** It holds a few lines, each
   `- Added …`, `- Updated …`, `- Changed …`, `- Fixed …` or `- Removed …`, in plain English and ending with
   a full stop. GitHub publishes them as the text of the release.
3. Run `python3 build/release.py vX.Y.Z` after committing, then push `main`.
4. Wait until Release rules and Engines, on every system, are green **on that commit**.
5. Create the annotated tag on that commit and push it. GitHub builds, checks and publishes.

Never use `--no-verify`, disable a ruleset, or create a release by hand.

In a new clone, first run `git config core.hooksPath .githooks`: it refuses wrong pushes before GitHub does.

## Rules

1. **No third-party files in Git.** Perl, SpamAssassin, rules and modules are downloaded by the build from
   `engines/<name>/sources.json` and `engines/<name>/versions/`, always with an exact version and a checksum. Never use "latest" and never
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
8. **Versions are of the whole repository**, as `vX.Y.Z`, and a published release never changes. Never move a
   tag, replace a file or tag a single engine. Publish only when the maintainer asks for it.

## Language

**The language of this repository is English**, whatever language you are asked in. This holds for Markdown,
comments, docstrings, names, messages, test data, release notes, tags and commits. Write it plainly: short
sentences, common words. Characters of other languages belong only in tests that need them, such as `Café`.

## Python

- Standard library only, and type hints everywhere.
- **Every module, class, function and method has a docstring**, private, nested and test ones included. It says
  what the thing does or returns, in one line when that is enough.
- Constants and class attributes that are not obvious have a `#:` comment above them.
- Comment the reason of whatever would surprise a reader: a workaround, an order that matters, something a
  system does differently, a check that seems useless. Do not repeat in words what the code already says.
- Keep comments true: when you change code, change its comments and docstrings with it.

Perl, shell and workflows follow the same rule: say why, next to the line that needs it.

## Commits

`type(scope): summary`, for example `fix(spamassassin): keep the core Perl modules`.
