"""Describe the archives of a release in the catalog that Sandpost reads."""

import argparse
import json
from pathlib import Path

from build import SYSTEMS
from engine import ROOT
from tools import checksum

FORMAT = 1
DOWNLOADS = "https://github.com/North-Foundry/sandpost-spam-engine/releases/download"


def find_engine(tag: str) -> dict:
    """Return the descriptor of the engine a tag names, such as spamassassin-4.0.3-1."""
    for path in sorted((ROOT / "engines").glob("*/engine.json")):
        descriptor = json.loads(path.read_text(encoding="utf-8"))
        if tag == f"{descriptor['id']}-{descriptor['version']}-{descriptor['revision']}":
            return descriptor
    raise SystemExit(f"{tag} is not the current version of any engine: update its engine.json first")


def describe(tag: str, descriptor: dict, archives: Path) -> dict:
    """Describe a release, which must have one archive for every system."""
    described = []
    for system in sorted(SYSTEMS.values()):
        archive = archives / f"{tag}-{system}.tar.zst"
        if not archive.is_file():
            raise SystemExit(f"{archive.name} is missing")
        described.append({
            "platform": system,
            "url": f"{DOWNLOADS}/{tag}/{archive.name}",
            "sha256": checksum(archive),
            "size": archive.stat().st_size,
        })
    return {key: descriptor[key] for key in ("version", "revision", "protocol")} | {"archives": described}


def add_release(catalog: dict, descriptor: dict, release: dict) -> dict:
    """Return the catalog with a release first among those of its engine; everything else stays."""
    if catalog["format"] != FORMAT:
        raise SystemExit(f"unsupported catalog format {catalog['format']}")
    engines = {engine["id"]: engine for engine in catalog["engines"]}
    version = (release["version"], release["revision"])
    previous = [
        other for other in engines.get(descriptor["id"], {}).get("releases", [])
        if (other["version"], other["revision"]) != version
    ]
    engines[descriptor["id"]] = {key: descriptor[key] for key in ("id", "name", "homepage", "license")} | {
        "releases": [release, *previous],
    }
    return {"format": FORMAT, "engines": list(engines.values())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--archives", type=Path, default=ROOT / "dist", help="folder with the archives of the release")
    parser.add_argument("--previous", type=Path, help="catalog of the previous release, whose engines are kept")
    parser.add_argument("--output", type=Path, help="without it, only check that the tag names an engine")
    options = parser.parse_args()
    descriptor = find_engine(options.tag)
    if options.output is None:
        return
    catalog = {"format": FORMAT, "engines": []}
    if options.previous:
        catalog = json.loads(options.previous.read_text(encoding="utf-8"))
    catalog = add_release(catalog, descriptor, describe(options.tag, descriptor, options.archives))
    options.output.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
