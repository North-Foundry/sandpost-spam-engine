# Sandpost spam engines

Spam filters packaged for [Sandpost](https://github.com/North-Foundry/sandpost). Each engine is a
self-contained archive: Sandpost starts it, hands it a message and reads the result in one common
format, whatever the filter behind it is.

> **Work in progress.** Nothing is released yet and Sandpost does not use these engines yet.

| Engine | macOS arm64 | Windows x86_64 | Linux |
|---|---|---|---|
| SpamAssassin 4.0.3 | in progress | in progress | not yet |

## Layout

- [`protocol/`](protocol/README.md): how Sandpost and an engine talk.
- `engines/<engine>/`: descriptor, program, pinned sources, rule template and fixtures.
- `build/build.py`: builds the archive for the system it runs on and checks it.
  - `engine.py`: `Engine`, what building any engine has in common.
  - `spamassassin.py`: `SpamAssassin`, what goes in its package. The same on every system.
  - `perl.py`: `MacPerl` and `WindowsPerl`, the only part that changes between systems.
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

## Licenses

The code of this repository is under the MIT license. An archive also contains third-party software
under its own terms, collected in its `licenses` folder.
