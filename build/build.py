"""Build the archive of an engine for the system this runs on, and check it."""

import argparse
import platform

from spamassassin import SpamAssassin

ENGINES = {engine.name: engine for engine in (SpamAssassin,)}
SYSTEMS = {("Darwin", "arm64"): "macos-arm64", ("Windows", "AMD64"): "windows-x86_64"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=sorted(ENGINES))
    name = parser.parse_args().engine
    system = SYSTEMS.get((platform.system(), platform.machine()))
    if system is None:
        raise SystemExit(f"unsupported system: {platform.system()} {platform.machine()}")
    engine = ENGINES[name](system)
    engine.check(engine.build())


if __name__ == "__main__":
    main()
