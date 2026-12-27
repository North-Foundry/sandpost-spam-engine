"""Perl for the engines written in it: one class for each system."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from tools import download, extract, run

# Only needed to develop or compile, never to run.
UNUSED_SUFFIXES = {".pod", ".h", ".a", ".lib", ".def"}
#: How the files that a module's license may ask us to keep start.
LICENSE_NAMES = ("LICENSE", "COPYING", "ARTISTIC", "README", "COPYRIGHT")


class Perl:
    """A Perl that runs from any folder. A subclass knows how its distribution is arranged."""

    #: Path of the interpreter, the same in the distribution and in the package.
    program: str
    #: The `make` that the compiled modules expect.
    make: str
    #: Variables that compiling modules needs beside the common ones.
    environment: dict[str, str] = {}

    def __init__(self, distribution: Path, glibc: Path | None = None):
        """Use the Perl extracted in a folder. Only Linux needs the C library, extracted in another."""
        self.home = distribution
        self.glibc = glibc
        # Searched before the system's own programs while modules are compiled.
        self.toolchain = [self.home / "bin"]

    def binaries(self) -> list[Path]:
        """Return the files that running Perl needs beside its library."""
        return [self.home / self.program]

    def copy_to(self, package: Path) -> list[str]:
        """Copy the interpreter and its standard library, and return the command that starts it there."""
        licenses = package / "licenses" / "perl"
        licenses.mkdir(parents=True)
        for name in ("perlartistic.pod", "perlgpl.pod"):
            shutil.copy(next(self.home.glob(f"lib/**/{name}")), licenses)

        binaries = package / "perl" / "bin"
        binaries.mkdir(parents=True)
        for file in self.binaries():
            shutil.copy(file, binaries)
        shutil.copytree(self.home / "lib", package / "perl" / "lib", ignore=self._unused)
        return [f"perl/{self.program}"]

    def install_modules(self, modules: list[dict], downloads: Path, work: Path, package: Path) -> None:
        """Compile the pinned modules, in order, into the package."""
        installed = work / "installed"
        # Settings of the person who builds must not reach the modules: PERL_MM_OPT and PERL5OPT are emptied,
        # and PERL5LIB finds only the modules built before, which the next ones may need.
        environment = {
            **os.environ,
            "PATH": os.pathsep.join([*map(str, self.toolchain), os.environ["PATH"]]),
            "PERL_MM_USE_DEFAULT": "1",
            "PERL5LIB": str(installed / "lib" / "perl5"),
            "PERL_MM_OPT": "",
            "PERL5OPT": "",
            **self.environment,
        }
        for module in modules:
            archive = download(module, downloads)
            name = archive.name.removesuffix(".tar.gz")
            print(f"building {name}", flush=True)
            source = extract(archive, work / "modules" / name)
            configure = [self.home / self.program, "Makefile.PL", f"INSTALL_BASE={installed.as_posix()}"]
            run([*configure, *module.get("arguments", [])], source, environment)
            run([self.make], source, environment)
            run([self.make, "install"], source, environment)
            licenses = package / "licenses" / name
            licenses.mkdir(parents=True)
            for file in source.iterdir():
                if file.is_file() and file.name.upper().startswith(LICENSE_NAMES):
                    shutil.copy(file, licenses)
        shutil.copytree(
            installed / "lib" / "perl5", package / "modules",
            ignore=shutil.ignore_patterns("*.pod", ".packlist", "perllocal.pod"),
        )

    @staticmethod
    def _unused(directory: str, names: list[str]) -> set[str]:
        """Choose what to leave out of a folder of the standard library."""
        return {
            name for name in names
            if Path(name).suffix in UNUSED_SUFFIXES
            or name in {"CORE", "site_perl"} and (Path(directory) / name).is_dir()
        }


class MacPerl(Perl):
    """relocatable-perl. Modules are compiled with the Xcode command line tools."""

    program = "bin/perl"
    make = "make"
    # The oldest macOS the distribution supports; by default modules would need the one they are built on.
    environment = {"MACOSX_DEPLOYMENT_TARGET": "15.0"}


class LinuxPerl(Perl):
    """relocatable-perl with the C library of Debian, so it also runs where there is none, as in an empty
    container image, or another one, as in Alpine."""

    program = "bin/perl"
    make = "make"
    #: What Perl and its modules link to. Since glibc 2.34 all but the first two are only names.
    LIBRARIES = ("libc.so.6", "libm.so.6", "libdl.so.2", "libpthread.so.0", "librt.so.1")

    def copy_to(self, package: Path) -> list[str]:
        """Copy Perl as on every system, then the C library, and start Perl through its loader."""
        [program] = super().copy_to(package)
        # Without symbols for debuggers, which are most of the size.
        subprocess.run(["strip", "--strip-unneeded", package / program], check=True)
        # Perl finds its library from the program that runs, which is the loader: it must be beside Perl.
        [loader] = self.glibc.glob("usr/lib/*/ld-linux-*.so.*")
        shutil.copy(loader, package / "perl" / "bin")
        libraries = package / "perl" / "glibc"
        libraries.mkdir()
        for name in self.LIBRARIES:
            shutil.copy(loader.parent / name, libraries)
        licenses = package / "licenses" / "glibc"
        licenses.mkdir()
        shutil.copy(self.glibc / "usr" / "share" / "doc" / "libc6" / "copyright", licenses)
        return [f"perl/bin/{loader.name}", "--library-path", "perl/glibc", program]

    def install_modules(self, modules: list[dict], downloads: Path, work: Path, package: Path) -> None:
        """Compile the modules as on every system, then make sure that nothing is taken from the system."""
        super().install_modules(modules, downloads, work, package)
        provided = {file.name for folder in ("glibc", "bin") for file in (package / "perl" / folder).iterdir()}
        for file in [package / "perl" / self.program, *package.rglob("*.so")]:
            headers = subprocess.run(["readelf", "-d", file], check=True, stdout=subprocess.PIPE, encoding="utf-8")
            missing = set(re.findall(r"\(NEEDED\).*\[(.+)\]", headers.stdout)) - provided
            if missing:
                raise SystemExit(f"{file.name} needs {', '.join(sorted(missing))}, which the package does not have")


class WindowsPerl(Perl):
    """Strawberry Perl, which brings its own compiler."""

    program = "bin/perl.exe"
    make = "gmake"

    def __init__(self, distribution: Path, glibc: Path | None = None):
        """Use an extracted Strawberry Perl: Perl is in `perl`, the compiler in `c`."""
        super().__init__(distribution / "perl", glibc)
        self.toolchain.append(distribution / "c" / "bin")

    def binaries(self) -> list[Path]:
        """Add the libraries that Windows looks for beside the interpreter."""
        return [*super().binaries(), *(self.home / "bin").glob("*.dll")]

    def copy_to(self, package: Path) -> list[str]:
        """Copy Perl as on every system, then complete its standard library."""
        command = super().copy_to(package)
        self._restore_core_modules(package / "perl" / "lib")
        return command

    def _restore_core_modules(self, library: Path) -> None:
        """Bring back the core modules that Strawberry Perl keeps, updated, among its extra ones.

        For these the standard library has the Perl file but not the compiled part, as for Socket.
        """
        vendor = self.home / "vendor" / "lib"
        for compiled in sorted((vendor / "auto").rglob("*.xs.dll")):
            folder = compiled.parent.relative_to(vendor / "auto")
            module = folder.with_suffix(".pm")
            if not (library / module).is_file() or not (vendor / module).is_file():
                continue
            print(f"restoring {module.with_suffix('').as_posix().replace('/', '::')}", flush=True)
            shutil.copy(vendor / module, library / module)
            (library / "auto" / folder).mkdir(parents=True, exist_ok=True)
            shutil.copy(compiled, library / "auto" / folder)


#: The Perl of each system.
PERLS: dict[str, type[Perl]] = {
    "linux-arm64": LinuxPerl,
    "linux-x86_64": LinuxPerl,
    "macos-arm64": MacPerl,
    "windows-x86_64": WindowsPerl,
}
