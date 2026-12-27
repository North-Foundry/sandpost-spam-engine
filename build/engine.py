"""What building any engine has in common."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from tools import checksum, write_archive

ROOT = Path(__file__).resolve().parent.parent


class Engine:
    """Builds the archive of one engine for one system. A subclass fills the package."""

    name: str

    def __init__(self, system: str):
        self.system = system
        self.source = ROOT / "engines" / self.name
        build = ROOT / ".build" / self.name
        self.downloads = build / "downloads"
        self.work = build / "work"
        self.package = build / "package"

    def assemble(self) -> list[str]:
        """Put the engine's files in the package and return the command that starts it."""
        raise NotImplementedError

    def build(self) -> Path:
        """Assemble the package from scratch and return its archive."""
        for directory in (self.work, self.package):
            shutil.rmtree(directory, ignore_errors=True)
            directory.mkdir(parents=True)
        self.downloads.mkdir(exist_ok=True)

        descriptor = json.loads((self.source / "engine.json").read_text(encoding="utf-8"))
        descriptor["command"] = self.assemble()
        descriptor["platform"] = self.system
        (self.package / "engine.json").write_text(json.dumps(descriptor, indent=2) + "\n", encoding="utf-8")
        shutil.copytree(self.source / "rules-template", self.package / "rules-template")
        shutil.copy(ROOT / "LICENSE", self.package / "licenses" / "LICENSE")

        output = ROOT / "dist"
        output.mkdir(exist_ok=True)
        target = output / f"{self.name}-{descriptor['version']}-{descriptor['revision']}-{self.system}.tar.zst"
        write_archive(self.package, target, programs={descriptor["command"][0]})
        print(f"{target.relative_to(ROOT)}  {target.stat().st_size / 1e6:.1f} MB  sha256 {checksum(target)}", flush=True)
        return target

    def check(self, archive: Path) -> None:
        """Run the common checks on the finished archive, and do not leave one that fails them."""
        # A process of its own, so nothing of the build can help the engine to work.
        result = subprocess.run([sys.executable, ROOT / "conformance" / "run.py", archive])
        if result.returncode:
            archive.unlink()
            raise SystemExit(f"{archive.name} failed its checks and was removed; its files are in {self.package}")
