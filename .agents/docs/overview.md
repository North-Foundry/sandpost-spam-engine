# What this repository is

Sandpost captures the email that applications send during development. Its Spam tab shows what a spam filter
thinks of a message. The filters are not part of Sandpost: they are built here, and each person installs only
those they want.

```text
this repository                         Sandpost
───────────────                         ────────
build/ makes one archive per system
        │
        ▼
release v0.1.0 ── catalog.json ───────► copied into its source, compiled in
        │
        └──────── archives ───────────► downloaded when an owner presses "Download and enable"
                                        checked against the catalog, extracted, started
```

## Words

| Word | Meaning |
|---|---|
| **Engine** | A spam filter with the small program that translates it to our protocol, such as SpamAssassin |
| **Descriptor** | `engine.json`: the engine's name, what its score means, which rule files it reads |
| **Package** | The folder with everything an engine needs to run, its interpreter included |
| **Archive** | A package for one system, compressed: `spamassassin-4.0.3-1-macos-arm64.tar.zst` |
| **Version** | A version of the filter, such as SpamAssassin 4.0.3. Each has its own archives. Sandpost can keep several downloaded and runs the one that people choose |
| **Revision** | Which package of the same engine version it is: the last number of `4.0.3-1` |
| **Catalog** | `catalog.json`: every engine and version of a release with the address, size and SHA-256 of its archives |
| **Release** | A version of the whole repository, such as `v0.1.0`: all the archives and their catalog |

## Why it works this way

- **One archive with everything**, because a person must not need Perl, a compiler or administrator rights.
- **A process and a protocol**, because a filter can be written in any language, and one that crashes must
  not take Sandpost down with it.
- **The engine's own numbers**, because 5 in one filter is not 5 in another. Sandpost shows what the engine
  reports; the descriptor says how to read it.
- **Rules in the person's home**, in `~/.sandpost/<engine>`, because they must survive updates and
  removals. Sandpost creates the folder from `rules-template` once and then never writes in it. Up to
  0.6.0-beta.2 it reads the folder named by `custom_rules.directory`, so descriptors keep that field.
