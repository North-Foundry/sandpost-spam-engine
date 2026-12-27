"""Write the text of a release: our notes, the packages it holds and the link to every change."""

import argparse
import json
from pathlib import Path

from engine import ROOT
from release import notes_path, previous_tag

REPOSITORY = "https://github.com/North-Foundry/sandpost-spam-engine"
#: How the table calls each system. One that is missing here appears with its short name.
SYSTEM_NAMES = {
    "macos-arm64": "macOS, Apple silicon",
    "windows-x86_64": "Windows, x86_64",
    "linux-x86_64": "Linux, x86_64",
    "linux-arm64": "Linux, ARM64",
}


def describe_packages(catalog: dict) -> str:
    """Return a table with a row for every archive of the catalog."""
    rows = ["| Engine | System | Size |", "|---|---|---|"]
    for engine in catalog["engines"]:
        for release in engine["releases"]:
            for archive in release["archives"]:
                system = SYSTEM_NAMES.get(archive["platform"], archive["platform"])
                link = f"[{system}]({archive['url']})"
                rows.append(f"| {engine['name']} {release['version']} | {link} | {archive['size'] / 1e6:.1f} MB |")
    return "\n".join(rows)


def write_notes(tag: str, catalog: dict) -> str:
    """Return the whole text of the release."""
    previous = previous_tag(tag)
    changes = f"{previous}...{tag}" if previous else tag
    address = f"{REPOSITORY}/{'compare' if previous else 'commits'}/{changes}"
    return "\n\n".join([
        "## Changelog",
        (ROOT / notes_path(tag)).read_text(encoding="utf-8").strip(),
        "## Packages",
        "Sandpost downloads these by itself. `catalog.json` lists them with their size and SHA-256.",
        describe_packages(catalog),
        f"**Full changelog:** [{changes}]({address})",
    ]) + "\n"


def main() -> None:
    """Write the text of the version given on the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--catalog", type=Path, default=ROOT / "dist" / "catalog.json")
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    catalog = json.loads(options.catalog.read_text(encoding="utf-8"))
    options.output.write_text(write_notes(options.tag, catalog), encoding="utf-8")


if __name__ == "__main__":
    main()
