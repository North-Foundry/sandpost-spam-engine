# Adding or updating

## Add a version of an engine

1. Create `engines/<name>/versions/<version>.json` with `revision` 1, and the addresses and checksums of that
   version. Take each checksum from the publisher; for Apache, check the signature too.
2. Leave the other versions: in Sandpost people download the versions they want and choose which one runs.
   Removing a file only stops offering that version; installed copies keep working.
3. Build it with `python3 build/build.py <name> <version>`, and check that the scores in `fixtures/` make sense.

## Correct a package

1. Change what is wrong. What all versions share, such as Perl and its modules, is in `sources.json`.
2. Increase `revision` in the file of every version whose package changes. A change to `sources.json` or to the
   program changes all of them, and so does one to a file that the package includes. `build/<name>.py` counts for that engine only, and what engines share in `build/`,
   such as `engine.py`, for every engine.
3. Build, and check that the scores in `fixtures/` still make sense.

## Add an engine

1. Create `engines/<name>/` with:
   - `engine.json`: the descriptor. Its `id` is the folder's name;
   - the program that speaks the [protocol](../../protocol/README.md); if it accepts `--rules` more than once,
     declare `"layers": true` in `custom_rules`, so people can have rules for one version only;
   - `sources.json`: what all its versions download, with checksums. An engine that cannot run everywhere lists
     its systems in `systems`; without it, every system of `build.py` needs a package;
   - `versions/<version>.json`: `revision` and what only that version downloads;
   - `rules-template/`: example rules, all commented out, so they change nothing;
   - `fixtures/`: what the common checks expect from this engine.
2. Add a subclass of `Engine` in `build/<name>.py` that fills the package, and list it in `build/build.py`.
3. Check that its license allows us to distribute it, and put every license in the package.

If Sandpost has to change to support the engine, something specific has leaked out of the package: look
at the protocol or the descriptor first.

## Add a system

1. Add its name to `SYSTEMS` in `build/build.py`, and a machine to `.github/workflows/engines.yml`.
2. For engines in Perl, add a class in `build/perl.py` and its Perl in `sources.json`.
3. Every engine without a list of `systems` must build there: a release needs all its archives. Add the system to the
   lists of the engines that support it.
