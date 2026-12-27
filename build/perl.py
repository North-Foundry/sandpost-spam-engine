"""Perl for the engines written in it: one class for each system."""

import os
import shutil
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

    def __init__(self, distribution: Path):
        """Use the Perl extracted in a folder."""
        self.home = distribution
        # Searched before the system's own programs while modules are compiled.
        self.toolchain = [self.home / "bin"]

    def binaries(self) -> list[Path]:
        """Return the files that running Perl needs beside its library."""
        return [self.home / self.program]

    def copy_to(self, package: Path) -> str:
        """Copy the interpreter and its standard library, and return the interpreter's path there."""
        licenses = package / "licenses" / "perl"
        licenses.mkdir(parents=True)
        for name in ("perlartistic.pod", "perlgpl.pod"):
            shutil.copy(next(self.home.glob(f"lib/**/{name}")), licenses)

        binaries = package / "perl" / "bin"
        binaries.mkdir(parents=True)
        for file in self.binaries():
            shutil.copy(file, binaries)
        shutil.copytree(self.home / "lib", package / "perl" / "lib", ignore=self._unused)
        return f"perl/{self.program}"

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


class WindowsPerl(Perl):
    """Strawberry Perl, which brings its own compiler."""

    program = "bin/perl.exe"
    make = "gmake"

    def __init__(self, distribution: Path):
        """Use an extracted Strawberry Perl: Perl is in `perl`, the compiler in `c`."""
        super().__init__(distribution / "perl")
        self.toolchain.append(distribution / "c" / "bin")

    def binaries(self) -> list[Path]:
        """Add the libraries that Windows looks for beside the interpreter."""
        return [*super().binaries(), *(self.home / "bin").glob("*.dll")]

    def copy_to(self, package: Path) -> str:
        """Copy Perl as on every system, then complete its standard library."""
        program = super().copy_to(package)
        self._restore_core_modules(package / "perl" / "lib")
        return program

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
PERLS: dict[str, type[Perl]] = {"macos-arm64": MacPerl, "windows-x86_64": WindowsPerl}
