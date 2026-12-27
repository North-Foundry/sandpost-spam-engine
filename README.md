# Sandpost spam engines

Spam filters packaged for [Sandpost](https://github.com/North-Foundry/sandpost). Each engine is a
self-contained archive: Sandpost starts it, hands it a message and reads the result in one common
format, whatever the filter behind it is.

> **Work in progress.** No published version of Sandpost uses these engines yet.

| Engine | macOS 15 or later, arm64 | Windows x86_64 | Linux |
|---|---|---|---|
| SpamAssassin 4.0.3 | yes | yes | not yet |

## Layout

- [`protocol/`](protocol/README.md): how Sandpost and an engine talk.
- `engines/<engine>/`: descriptor, program, pinned sources, rule template and fixtures.
- `build/build.py`: builds the archive for the system it runs on and checks it.
  - `engine.py`: `Engine`, what building any engine has in common.
  - `spamassassin.py`: `SpamAssassin`, what goes in its package. The same on every system.
  - `perl.py`: `MacPerl` and `WindowsPerl`, the only part that changes between systems.
  - `catalog.py`: writes the catalog of a release.
  - `tools.py`: pinned downloads, extraction and the final archive.
- `conformance/run.py`: the same checks for every engine, run against the finished archive.

## Build and test

You need Python 3.12 or later, `zstd` and, on macOS, the Xcode command line tools. Nothing is installed on
the system.

```sh
python3 build/build.py spamassassin
```

It ends with the checks of `conformance/run.py`; an archive that fails them is removed. To check one again:

```sh
python3 conformance/run.py dist/spamassassin-4.0.3-1-macos-arm64.tar.zst
```

A new system needs a class in `perl.py`, its Perl in `sources.json` and its name in `build.py`. A new engine
needs its folder in `engines/` and a subclass of `Engine`.

## Release

A tag names an engine, its version and the revision of its package, all three as in its `engine.json`:

```sh
git tag -a spamassassin-4.0.3-1 -m "SpamAssassin 4.0.3, revision 1"
git push origin spamassassin-4.0.3-1
```

The release workflow builds and checks the archives on every system, writes `catalog.json` with their
addresses, sizes and SHA-256, and publishes everything together. If one system fails, nothing is published.
The catalog also keeps the engines and versions of the previous release.

A published release never changes. To correct a package, or update its Perl or its rules, increase
`revision` and use a new tag. Sandpost copies the catalog of one tag, so it always gets the archives it knows.

## Licenses

The code of this repository is under the MIT license. An archive also contains third-party software
under its own terms, collected in its `licenses` folder.
