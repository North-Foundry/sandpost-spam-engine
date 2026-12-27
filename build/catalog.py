"""Write the catalog of a release: every engine of the repository, with its archives."""

import argparse
import json
import re
from pathlib import Path

from build import ENGINES, SYSTEMS
from engine import ROOT
from tools import checksum

#: Version of the catalog's layout. Sandpost refuses one it does not know.
FORMAT = 1
DOWNLOADS = "https://github.com/North-Foundry/sandpost-spam-engine/releases/download"


def version(tag: str) -> str:
    """Accept only the version of a release, such as v0.1.0."""
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise argparse.ArgumentTypeError(f"{tag} is not a version such as v0.1.0")
    return tag


def describe(name: str, tag: str, archives: Path) -> dict:
    """Describe an engine, which must have one archive for every system."""
    descriptor = json.loads((ROOT / "engines" / name / "engine.json").read_text(encoding="utf-8"))
    described = []
    for system in sorted(SYSTEMS.values()):
        archive = archives / f"{name}-{descriptor['version']}-{descriptor['revision']}-{system}.tar.zst"
        if not archive.is_file():
            raise SystemExit(f"{archive.name} is missing")
        described.append({
            "platform": system,
            "url": f"{DOWNLOADS}/{tag}/{archive.name}",
            "sha256": checksum(archive),
            "size": archive.stat().st_size,
        })
    release = {key: descriptor[key] for key in ("version", "revision", "protocol")} | {"archives": described}
    return {key: descriptor[key] for key in ("id", "name", "homepage", "license")} | {"releases": [release]}


def main() -> None:
    """Write the catalog of the version given on the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", type=version)
    parser.add_argument("--archives", type=Path, default=ROOT / "dist", help="folder with the archives")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "catalog.json")
    options = parser.parse_args()
    engines = [describe(name, options.tag, options.archives) for name in sorted(ENGINES)]
    catalog = {"format": FORMAT, "engines": engines}
    options.output.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
