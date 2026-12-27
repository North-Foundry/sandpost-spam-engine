"""Build the archive of an engine for the system this runs on."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = os.name == "nt"
PLATFORMS = {("Darwin", "arm64"): "macos-arm64", ("Windows", "AMD64"): "windows-x86_64"}

# Only needed to develop or compile, never to run.
UNUSED_SUFFIXES = {".pod", ".h", ".a", ".lib", ".def"}


def download(source: dict, cache: Path) -> Path:
    """Download a pinned file once and refuse it when its checksum differs."""
    algorithm = "sha512" if "sha512" in source else "sha256"
    target = cache / source["url"].rsplit("/", 1)[1]
    if not target.exists():
        print(f"downloading {target.name}", flush=True)
        partial = target.with_name(target.name + ".partial")
        with urllib.request.urlopen(source["url"], timeout=60) as response, partial.open("wb") as file:
            shutil.copyfileobj(response, file)
        partial.replace(target)
    with target.open("rb") as file:
        digest = hashlib.file_digest(file, algorithm).hexdigest()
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


def copy_perl(perl: Path, package: Path) -> None:
    """Copy the interpreter and its standard library, without what only development needs."""
    licenses = package / "licenses" / "perl"
    licenses.mkdir(parents=True)
    for name in ("perlartistic.pod", "perlgpl.pod"):
        shutil.copy(next(perl.glob(f"lib/**/{name}")), licenses)

    binaries = package / "perl" / "bin"
    binaries.mkdir(parents=True)
    if WINDOWS:
        for file in [perl / "bin" / "perl.exe", *(perl / "bin").glob("*.dll")]:
            shutil.copy(file, binaries)
    else:
        shutil.copy(perl / "bin" / "perl", binaries)

    def unused(directory: str, names: list[str]) -> set[str]:
        return {
            name for name in names
            if Path(name).suffix in UNUSED_SUFFIXES
            or name in {"CORE", "site_perl"} and (Path(directory) / name).is_dir()
        }

    shutil.copytree(perl / "lib", package / "perl" / "lib", ignore=unused)
    if WINDOWS:
        restore_core_modules(perl / "vendor" / "lib", package / "perl" / "lib")


def restore_core_modules(vendor: Path, library: Path) -> None:
    """Bring back the core modules that Strawberry Perl keeps, updated, among its extra ones.

    For these the standard library has the Perl file but not the compiled part, as for Socket.
    """
    for compiled in sorted((vendor / "auto").rglob("*.xs.dll")):
        folder = compiled.parent.relative_to(vendor / "auto")
        module = folder.with_suffix(".pm")
        if not (library / module).is_file() or not (vendor / module).is_file():
            continue
        print(f"restoring {module.with_suffix('').as_posix().replace('/', '::')}", flush=True)
        shutil.copy(vendor / module, library / module)
        (library / "auto" / folder).mkdir(parents=True, exist_ok=True)
        shutil.copy(compiled, library / "auto" / folder)


def build_modules(modules: list, perl: Path, toolchain: list[Path], work: Path, package: Path, cache: Path) -> None:
    """Compile the pinned Perl modules into the package."""
    environment = {
        **os.environ,
        "PATH": os.pathsep.join([*map(str, toolchain), os.environ["PATH"]]),
        "PERL_MM_USE_DEFAULT": "1",
        "PERL5LIB": str(work / "installed" / "lib" / "perl5"),
        "PERL_MM_OPT": "",
        "PERL5OPT": "",
    }
    make = "gmake" if WINDOWS else "make"
    for module in modules:
        archive = download(module, cache)
        name = archive.name.removesuffix(".tar.gz")
        print(f"building {name}", flush=True)
        source = extract(archive, work / "modules" / name)
        install = f"INSTALL_BASE={(work / 'installed').as_posix()}"
        run([perl, "Makefile.PL", install, *module.get("arguments", [])], source, environment)
        run([make], source, environment)
        run([make, "install"], source, environment)
        licenses = package / "licenses" / name
        licenses.mkdir(parents=True)
        for file in source.iterdir():
            if file.is_file() and file.name.upper().startswith(("LICENSE", "COPYING", "ARTISTIC", "README", "COPYRIGHT")):
                shutil.copy(file, licenses)
    shutil.copytree(
        work / "installed" / "lib" / "perl5", package / "modules",
        ignore=shutil.ignore_patterns("*.pod", ".packlist", "perllocal.pod"),
    )


def build_spamassassin(engine: Path, system: str, work: Path, package: Path, cache: Path) -> dict:
    """Assemble the SpamAssassin package and return the command that starts it."""
    sources = json.loads((engine / "sources.json").read_text(encoding="utf-8"))
    distribution = extract(download(sources["perl"][system], cache), work / "perl")
    if WINDOWS:
        perl = distribution / "perl"
        interpreter = perl / "bin" / "perl.exe"
        toolchain = [perl / "bin", distribution / "c" / "bin"]
    else:
        perl = distribution
        interpreter = perl / "bin" / "perl"
        toolchain = [perl / "bin"]
    copy_perl(perl, package)
    build_modules(sources["modules"], interpreter, toolchain, work, package, cache)

    spamassassin = extract(download(sources["spamassassin"], cache), work / "spamassassin")
    shutil.copytree(spamassassin / "lib", package / "spamassassin")
    licenses = package / "licenses" / "SpamAssassin"
    licenses.mkdir()
    for name in ("LICENSE", "NOTICE"):
        shutil.copy(spamassassin / name, licenses)

    rules = extract(download(sources["rules"], cache), work / "rules")
    shutil.copytree(rules, package / "rules")
    # The plugins that the official rules expect are listed with the program, not with the rules.
    for file in (spamassassin / "rules").glob("*.pre"):
        shutil.copy(file, package / "rules")

    shutil.copy(engine / "engine.pl", package)
    return {"command": ["perl/bin/perl.exe" if WINDOWS else "perl/bin/perl", "engine.pl"]}


BUILDERS = {"spamassassin": build_spamassassin}


def write_archive(package: Path, target: Path) -> None:
    """Write the package as a compressed tar with stable order, owners and times."""
    def normalize(entry: tarfile.TarInfo) -> tarfile.TarInfo:
        entry.uid = entry.gid = entry.mtime = 0
        entry.uname = entry.gname = ""
        program = entry.isdir() or Path(entry.name).name in {"perl", "perl.exe"}
        entry.mode = 0o755 if program else 0o644
        return entry

    plain = target.with_suffix("")
    with tarfile.open(plain, "w", format=tarfile.PAX_FORMAT) as file:
        for entry in sorted(package.rglob("*")):
            file.add(entry, entry.relative_to(package).as_posix(), recursive=False, filter=normalize)
    subprocess.run(["zstd", "-q", "-f", "-19", "-T0", "--rm", str(plain), "-o", str(target)], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=sorted(BUILDERS))
    name = parser.parse_args().engine
    system = PLATFORMS.get((platform.system(), platform.machine()))
    if system is None:
        raise SystemExit(f"unsupported system: {platform.system()} {platform.machine()}")

    engine = ROOT / "engines" / name
    work, package, cache = (ROOT / ".build" / name / part for part in ("work", "package", "downloads"))
    for directory in (work, package):
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True)
    cache.mkdir(exist_ok=True)

    descriptor = json.loads((engine / "engine.json").read_text(encoding="utf-8"))
    descriptor |= BUILDERS[name](engine, system, work, package, cache)
    descriptor["platform"] = system
    (package / "engine.json").write_text(json.dumps(descriptor, indent=2) + "\n", encoding="utf-8")
    shutil.copytree(engine / "rules-template", package / "rules-template")
    shutil.copy(ROOT / "LICENSE", package / "licenses" / "LICENSE")

    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    target = output / f"{name}-{descriptor['version']}-{descriptor['revision']}-{system}.tar.zst"
    write_archive(package, target)
    with target.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    print(f"{target.relative_to(ROOT)}  {target.stat().st_size / 1e6:.1f} MB  sha256 {digest}")


if __name__ == "__main__":
    main()
