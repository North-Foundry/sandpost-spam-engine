# Adding or updating

## Update an engine or something in its package

1. Change addresses and checksums in `engines/<name>/sources.json`. Take each checksum from the publisher;
   for Apache, check the signature too.
2. In `engine.json`, set the new `version` with `revision` 1. If only the package changes, keep the version
   and increase `revision`.
3. Build, and check that the scores in `fixtures/` still make sense.

## Add an engine

1. Create `engines/<name>/` with:
   - `engine.json`: the descriptor. Its `id` is the folder's name;
   - the program that speaks the [protocol](../../protocol/README.md);
   - `sources.json`: what to download, with checksums;
   - `rules-template/`: example rules, all commented out, so they change nothing;
   - `fixtures/`: what the common checks expect from this engine.
2. Add a subclass of `Engine` in `build/<name>.py` that fills the package, and list it in `build/build.py`.
3. Check that its license allows us to distribute it, and put every license in the package.

If Sandpost has to change to support the engine, something specific has leaked out of the package: look
at the protocol or the descriptor first.

## Add a system

1. Add its name to `SYSTEMS` in `build/build.py`, and a machine to `.github/workflows/engines.yml`.
2. For engines in Perl, add a class in `build/perl.py` and its Perl in `sources.json`.
3. Every engine must build there: a release needs all the archives.
