"""Build the archives of the engines for the system this runs on, and check them."""

import argparse
import platform
import sys

from spamassassin import SpamAssassin

#: Every engine of the repository. A release builds all of them.
ENGINES = {engine.name: engine for engine in (SpamAssassin,)}
#: What Python calls each supported system, and the name we give it in archives and catalog.
SYSTEMS = {("Darwin", "arm64"): "macos-arm64", ("Windows", "AMD64"): "windows-x86_64"}


def main() -> None:
    """Build one engine, or all of them, and stop at the first that fails its checks."""
    if sys.version_info < (3, 12):
        raise SystemExit("Python 3.12 or later is needed, for example python3.13 build/build.py")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", nargs="?", choices=sorted(ENGINES), help="only this one; without it, all of them")
    chosen = parser.parse_args().engine
    system = SYSTEMS.get((platform.system(), platform.machine()))
    if system is None:
        raise SystemExit(f"unsupported system: {platform.system()} {platform.machine()}")
    for name in [chosen] if chosen else sorted(ENGINES):
        engine = ENGINES[name](system)
        engine.check(engine.build())


if __name__ == "__main__":
    main()
