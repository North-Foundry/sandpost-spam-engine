"""Build the archives of every engine and version for the system this runs on, and check them."""

import argparse
import json
import platform
import sys

from engine import ROOT, versions_of
from published import Published
from rspamd import Rspamd
from spamassassin import SpamAssassin

#: Every engine of the repository. A release builds all of them.
ENGINES = {engine.name: engine for engine in (Rspamd, SpamAssassin)}
#: What Python calls each supported system, and the name we give it in archives and catalog.
SYSTEMS = {
    ("Darwin", "arm64"): "macos-arm64",
    ("Linux", "aarch64"): "linux-arm64",
    ("Linux", "x86_64"): "linux-x86_64",
    ("Windows", "AMD64"): "windows-x86_64",
}


def systems_of(name: str) -> list[str]:
    """Return the systems that an engine has a package for: all of them, unless its sources list some."""
    shared = json.loads((ROOT / "engines" / name / "sources.json").read_text(encoding="utf-8"))
    return sorted(shared.get("systems", SYSTEMS.values()))


def main() -> None:
    """Build what was asked for, or everything, and stop at the first archive that fails its checks."""
    if sys.version_info < (3, 12):
        raise SystemExit("Python 3.12 or later is needed, for example python3.13 build/build.py")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", nargs="?", choices=sorted(ENGINES), help="only this one; without it, all of them")
    parser.add_argument("version", nargs="?", help="only this version of the engine; without it, all of them")
    parser.add_argument("--reuse", action="store_true", help="take unchanged archives from the latest release")
    options = parser.parse_args()
    if options.version and options.version not in versions_of(options.engine):
        raise SystemExit(f"{options.engine} has no version {options.version}: {', '.join(versions_of(options.engine))}")
    system = SYSTEMS.get((platform.system(), platform.machine()))
    if system is None:
        raise SystemExit(f"unsupported system: {platform.system()} {platform.machine()}")
    if options.engine and system not in systems_of(options.engine):
        raise SystemExit(f"{options.engine} has no package for {system}")
    published = Published.latest() if options.reuse else None
    for name in [options.engine] if options.engine else sorted(ENGINES):
        if system not in systems_of(name):
            print(f"{name} has no package for {system}", flush=True)
            continue
        for version in [options.version] if options.version else versions_of(name):
            engine = ENGINES[name](version, system)
            # A reused archive is checked too: the checks may have changed since it was published.
            engine.check(published and published.fetch(engine) or engine.build())


if __name__ == "__main__":
    main()
