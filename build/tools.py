"""Steps shared by every build: pinned downloads, extraction, commands and the final archive."""

import hashlib
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path


def checksum(path: Path, algorithm: str = "sha256") -> str:
    """Return the checksum of a file."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, algorithm).hexdigest()


def download(source: dict, cache: Path) -> Path:
    """Download a pinned file once and refuse it when its checksum differs."""
    algorithm = "sha512" if "sha512" in source else "sha256"
    target = cache / source["url"].rsplit("/", 1)[1]
    if not target.exists():
        print(f"downloading {target.name}", flush=True)
        # Renamed when complete, so an interrupted download is never taken for the file.
        partial = target.with_name(target.name + ".partial")
        with urllib.request.urlopen(source["url"], timeout=60) as response, partial.open("wb") as file:
            shutil.copyfileobj(response, file)
        partial.replace(target)
    digest = checksum(target, algorithm)
    if digest != source[algorithm]:
        target.unlink()
        raise SystemExit(f"{target.name}: unexpected {algorithm} {digest}")
    return target


def extract(archive: Path, destination: Path) -> Path:
    """Extract an archive and return its single top folder, or the destination without one."""
    destination.mkdir(parents=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as file:
            file.extractall(destination)
    else:
        with tarfile.open(archive) as file:
            # The filter refuses entries that would end up outside the destination.
            file.extractall(destination, filter="data")
    entries = list(destination.iterdir())
    return entries[0] if len(entries) == 1 and entries[0].is_dir() else destination


def run(command: list, directory: Path, environment: dict) -> None:
    """Run a build command, showing its output only when it fails."""
    # On Windows the command is looked up in this process's PATH unless it is resolved here.
    program = shutil.which(str(command[0]), path=environment["PATH"])
    if program is None:
        raise SystemExit(f"{command[0]} not found")
    result = subprocess.run(
        [program, *map(str, command[1:])], cwd=directory, env=environment,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    if result.returncode:
        print(result.stdout.decode(errors="replace")[-8000:])
        raise SystemExit(f"{' '.join(map(str, command))} failed in {directory.name}")


def write_archive(package: Path, target: Path, programs: set[str]) -> None:
    """Write the package as a compressed tar with stable order, owners and times."""
    def normalize(entry: tarfile.TarInfo) -> tarfile.TarInfo:
        """Remove what depends on who builds and when, and leave only our program executable."""
        entry.uid = entry.gid = entry.mtime = 0
        entry.uname = entry.gname = ""
        entry.mode = 0o755 if entry.isdir() or entry.name in programs else 0o644
        return entry

    plain = target.with_suffix("")
    with tarfile.open(plain, "w", format=tarfile.PAX_FORMAT) as file:
        for entry in sorted(package.rglob("*")):
            file.add(entry, entry.relative_to(package).as_posix(), recursive=False, filter=normalize)
    subprocess.run(["zstd", "-q", "-f", "-19", "-T0", "--rm", str(plain), "-o", str(target)], check=True)
