"""Build the archives of the engines for the system this runs on, and check them."""

import argparse
import platform

from spamassassin import SpamAssassin

ENGINES = {engine.name: engine for engine in (SpamAssassin,)}
SYSTEMS = {("Darwin", "arm64"): "macos-arm64", ("Windows", "AMD64"): "windows-x86_64"}


def main() -> None:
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
