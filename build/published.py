"""Take from the latest release the archives that are still good, instead of building them again."""

import json
import urllib.request
from pathlib import Path

from engine import ROOT, Engine
from release import changed_since, changes_package
from tools import download

#: The catalog of the latest release, wherever that is.
CATALOG = "https://github.com/North-Foundry/sandpost-spam-engine/releases/latest/download/catalog.json"


class Published:
    """The archives of the latest release, and what changed in the repository since then."""

    def __init__(self, catalog: dict):
        """Read a catalog and compare the files of this folder with the release it belongs to."""
        #: Each archive by engine, version, revision and system: what its name is made of.
        self.archives = {
            (engine["id"], release["version"], release["revision"], archive["platform"]): archive
            for engine in catalog["engines"] for release in engine["releases"] for archive in release["archives"]
        }
        # A release holds all of its archives, so the address of any of them has its tag.
        tags = {archive["url"].split("/")[-2] for archive in self.archives.values()}
        if len(tags) != 1:
            raise SystemExit(f"the catalog must be of one release, not of {sorted(tags)}")
        self.tag = tags.pop()
        self.changed = changed_since(self.tag)

    @classmethod
    def latest(cls) -> "Published":
        """Download the catalog of the latest release."""
        with urllib.request.urlopen(CATALOG, timeout=60) as response:
            return cls(json.load(response))

    def find(self, engine: Engine) -> dict | None:
        """Return the catalog's entry for an archive that building again would only repeat."""
        # Between releases a package can change before its revision does: the new one must be tried, not the old.
        if any(changes_package(path, engine.name, engine.version) for path in self.changed):
            return None
        revision = engine.read_sources()["revision"]
        return self.archives.get((engine.name, engine.version, revision, engine.system))

    def fetch(self, engine: Engine) -> Path | None:
        """Put the published archive in `dist`, checked against the catalog, or return None to build it."""
        archive = self.find(engine)
        if archive is None:
            return None
        output = ROOT / "dist"
        output.mkdir(exist_ok=True)
        # One built here has the same name and another checksum.
        (output / archive["url"].rsplit("/", 1)[1]).unlink(missing_ok=True)
        target = download(archive, output)
        print(f"{target.relative_to(ROOT)}  reused from {self.tag}", flush=True)
        return target
