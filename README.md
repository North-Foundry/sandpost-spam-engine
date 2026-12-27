# Sandpost spam engines

Spam filters packaged for [Sandpost](https://github.com/North-Foundry/sandpost). Each engine is a
self-contained archive: Sandpost starts it, hands it a message and reads the result in one common
format, whatever the filter behind it is.

> **Work in progress.** No published version of Sandpost uses these engines yet.

| Engine | macOS 15 or later, arm64 | Windows x86_64 | Linux arm64 and x86_64 |
|---|---|---|---|
| SpamAssassin 4.0.3, 4.0.2 | yes | yes | yes |
| Rspamd 4.3.5, 4.2.3 | yes | no | yes |

## Layout

- [`protocol/`](protocol/README.md): how Sandpost and an engine talk.
- `engines/<engine>/`: descriptor, program, pinned sources, rule template and fixtures.
  - `versions/<version>.json`: a version to build, with its revision and its own sources.
- `build/build.py`: builds the archives for the system it runs on and checks them. Add a name to
  build one engine, and a version to build only that one.
  - `engine.py`: `Engine`, what building any engine has in common.
  - `spamassassin.py`: `SpamAssassin`, what goes in its package. The same on every system.
  - `rspamd.py`: `Rspamd`, which compiles rspamd, its libraries and the program that speaks our protocol.
  - `perl.py`: `MacPerl`, `LinuxPerl` and `WindowsPerl`, the only part that changes between systems.
  - `published.py`: with `--reuse`, takes unchanged archives from the latest release.
  - `catalog.py`: writes the catalog of a release.
  - `notes.py`: writes the text of a release.
  - `release.py`: checks that a tag follows the rules on versions.
  - `tools.py`: pinned downloads, extraction and the final archive.
- `release-notes/`: what changed in each version, for the people who use it.
- `conformance/run.py`: the same checks for every engine, run against the finished archive.

Working on this repository? Start from [AGENTS.md](AGENTS.md), and run
`git config core.hooksPath .githooks` once.

## Build and test

You need Python 3.12 or later (the `python3` of macOS is older: use for example `python3.13`), `zstd` and,
on macOS, the Xcode command line tools; on Linux, `gcc`, `make`, `binutils` and the C headers. Rspamd also
needs `rustup`, CMake, `pkg-config` and a C++ compiler. Nothing is installed on the system.

```sh
python3 build/build.py
```

It ends with the checks of `conformance/run.py`; an archive that fails them is removed. To check one again:

```sh
python3 conformance/run.py dist/spamassassin-4.0.3-5-macos-arm64.tar.zst
```

A new system needs a class in `perl.py`, its Perl in `sources.json` and its name in `build.py`. A new engine
needs its folder in `engines/` and a subclass of `Engine`.

## Release

A tag is a version of the whole repository, and its release holds everything at that point: every engine for
every system, and `catalog.json` with their addresses, sizes and SHA-256.

```sh
python3 build/release.py v0.2.0
git tag -a v0.2.0 -m "Sandpost Spam Engine v0.2.0"
git push origin v0.2.0
```

`build/release.py` checks the rules on [versions](.agents/docs/releases.md); the release workflow runs
it again. If it refuses the tag, or an engine fails its checks on one system, nothing is published. Sandpost copies the catalog of one version,
so it always gets the archives it knows. Until 1.0.0, increase the second number when an engine is added,
or anything is removed, and the third when a version is added or a package is only corrected.

A published release never changes. Each engine version also has a `revision` in `versions/<version>.json`:
increase it whenever its package changes, or installed copies are not offered the update.

## Licenses

The code of this repository is under the MIT license. An archive also contains third-party software
under its own terms, collected in its `licenses` folder. The archives for Linux also carry the unmodified GNU C
Library of Debian (LGPL), whose source is at <https://snapshot.debian.org/package/glibc/2.41-12%2Bdeb13u5/>.
The archives of Rspamd carry GLib and, on macOS, proxy-libintl (LGPL), unmodified and as separate files; the addresses
of their sources, as of everything else that is compiled, are in `engines/rspamd/sources.json`.
