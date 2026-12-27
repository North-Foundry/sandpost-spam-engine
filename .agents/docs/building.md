# How an archive is built

`python3 build/build.py` builds every version of every engine for the system it runs on. Add a name to build
one engine, and a version to build only that one: `python3 build/build.py spamassassin 4.0.3`. It
cannot build for another system, because modules are compiled and the result is tried where it was built.
GitHub runs the same command on each system, with `--reuse`.

With `--reuse`, an archive is taken from the latest release instead of being built when both are true:

- the release has the same engine, version, revision and system;
- no file that changes that package differs from the release's tag.

It is checked against the SHA-256 of the catalog, then by `conformance/run.py` like the others. So a new version
or engine builds only itself, and a revision keeps the same file from one release to the next. Without
`--reuse` everything is built; on GitHub, a manual run of Engines does that.

For each archive that it builds:

1. Empty `work` and `package` in `.build/<engine>/<version>/`. `.build/<engine>/downloads` stays, as a cache.
2. Download what `sources.json` and `versions/<version>.json` list and check every checksum, also of files already in the cache.
3. Fill `package`: interpreter, compiled modules, filter, its rules, our program, licenses.
4. Write `engine.json` with the version, its revision, the start command and the system.
5. Compress `package` into `dist/`.
6. Run `conformance/run.py` on the archive, and remove it if a check fails.

| File in `build/` | Holds |
|---|---|
| `build.py` | The command, the list of engines and the list of systems |
| `engine.py` | `Engine`: what is common to every engine |
| `spamassassin.py` | `SpamAssassin`: what goes in its package |
| `perl.py` | `MacPerl`, `LinuxPerl`, `WindowsPerl`: how each system's Perl is arranged and compiles modules |
| `tools.py` | Downloads, extraction, compression |
| `published.py` | `Published`: which archives of the latest release can be reused, and their download |
| `catalog.py`, `notes.py`, `release.py` | Only for releases, see [releases.md](releases.md) |

Two builds of the same commit do not give identical archives, because compiled modules differ. The archives
people get are the ones GitHub built for that release or an earlier one, never one built on a personal computer.

## Good to know

- On macOS modules are compiled for macOS 15, the oldest that our Perl supports. Without
  `MACOSX_DEPLOYMENT_TARGET` they would need the macOS of the computer that builds them.
- The Linux archives bring Debian's C library and start Perl through its loader, `ld-linux-*.so`, so they need
  nothing from the system: they also run in the empty image of Sandpost's container and in Alpine. The loader
  stays beside `perl`, because Perl finds its library from the program that runs. GitHub tries them in Alpine too.
- Strawberry Perl keeps newer copies of some core modules among its extra ones, with their compiled part
  only there. `WindowsPerl` brings them back.
- GitHub builds and tries the macOS archives on macOS 26, so nothing tries them on macOS 15 automatically.
- GitHub sometimes has no macOS machine free and the job waits or fails without starting. Run it again.
