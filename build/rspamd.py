"""The Rspamd engine: rspamd, every library it needs and the program that speaks our protocol, all compiled here."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from engine import Engine
from tools import checksum, download, extract, run, write_archive

#: The oldest macOS that the package supports, the same as the packages of SpamAssassin.
MACOS = "15.0"
#: How the files with the terms of a library start.
LICENSE_NAMES = ("LICENSE", "LICENCE", "COPYING", "COPYRIGHT", "NOTICE", "AUTHORS")
#: The target of Rust for our program. On Linux it needs no C library, so it starts anywhere.
RUST_TARGETS = {
    "linux-arm64": "aarch64-unknown-linux-musl",
    "linux-x86_64": "x86_64-unknown-linux-musl",
    "macos-arm64": "aarch64-apple-darwin",
}


def output(*command: str | Path) -> str:
    """Return what a command prints, or stop when it fails."""
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout


class Rspamd(Engine):
    """rspamd with its official rules. It has no Windows version."""

    name = "rspamd"

    def __init__(self, version: str, system: str):
        """Add the folder of the libraries, which the versions share."""
        super().__init__(version, system)
        self.mac = system.startswith("macos")
        self.sources = self.read_sources()
        if not self.mac:
            # The C library of Linux already does what this one is for.
            del self.sources["libraries"]["proxy-libintl"]
        # A change to what they are made of, or to how, gives another folder.
        recipe = json.dumps([system, self.sources["tools"], self.sources["libraries"]]).encode()
        key = hashlib.sha256(recipe + Path(__file__).read_bytes()).hexdigest()[:16]
        self.libraries = self.source.parent.parent / ".build" / self.name / f"libraries-{key}"
        self.prefix = self.libraries / "installed"

    def build(self) -> Path:
        """Build as every engine, then compress again with all the programs that must be executable."""
        # The common build knows only the program that Sandpost starts. Changing it would need a new revision of
        # every other engine, whose packages would stay the same: the next change that they need can bring this.
        target = super().build()
        programs = {"bin/engine", "bin/rspamd", "bin/rspamadm", "lib/ld-linux.so"}
        write_archive(self.package, target, programs)
        print(f"compressed again with its programs  sha256 {checksum(target)}", flush=True)
        return target

    def assemble(self) -> list[str]:
        """Put rspamd, its libraries, its rules and our program in the package."""
        for folder in ("bin", "lib", "licenses"):
            (self.package / folder).mkdir()
        self._build_libraries()
        installed = self._build_rspamd()
        for program in ("rspamd", "rspamadm"):
            shutil.copy(installed / "bin" / program, self.package / "bin")
        shutil.copytree(installed / "etc", self.package / "etc")
        shutil.copytree(installed / "share", self.package / "share", ignore=shutil.ignore_patterns("man", "www"))
        folders = [installed / "lib", self.prefix / "lib"]
        if self.mac:
            self._add_mac_libraries(folders)
        else:
            self._add_linux_libraries(folders)
        self._add_our_program()
        for name in ("rspamd.conf", "default-rules.conf", "only-user-rules.lua"):
            shutil.copy(self.source / name, self.package)
        # What our program tells Sandpost when it is ready.
        (self.package / "version").write_text(self.version + "\n", encoding="utf-8")
        return ["bin/engine"]

    @property
    def environment(self) -> dict[str, str]:
        """Return the variables that make every build use our libraries and tools, and no others."""
        library = self.prefix / "lib"
        variables = {
            **os.environ,
            "PATH": os.pathsep.join([str(self.prefix / "bin"), os.environ["PATH"]]),
            "CPPFLAGS": f"-I{self.prefix / 'include'}",
            "CFLAGS": "-O2",
            "CXXFLAGS": "-O2",
            "LDFLAGS": f"-L{library}",
            "PKG_CONFIG_PATH": "",
            # Instead of the folders of the system, not beside them.
            "PKG_CONFIG_LIBDIR": str(library / "pkgconfig"),
            "PYTHONPATH": str(self.libraries / "packaging" / "src"),
        }
        if self.mac:
            variables["MACOSX_DEPLOYMENT_TARGET"] = MACOS
            # Room to write other paths in the finished files.
            variables["LDFLAGS"] += " -Wl,-headerpad_max_install_names"
        else:
            # Some builds run programs that they have just linked.
            variables["LD_LIBRARY_PATH"] = str(library)
        return variables

    def _build_libraries(self) -> None:
        """Compile the tools and the libraries, unless the build of another version already did."""
        complete = self.libraries / "complete"
        if not complete.exists():
            shutil.rmtree(self.libraries, ignore_errors=True)
            self.libraries.mkdir(parents=True)
            sources = self.sources["tools"] | self.sources["libraries"]
            folders = {
                name: extract(download(source, self.downloads), self.libraries / f"{name}-source")
                for name, source in sources.items()
            }
            self._build_tools(folders)
            for name, steps in self._library_steps(folders).items():
                print(f"building {name}", flush=True)
                for step in steps:
                    self._run(step, folders[name] / "source" if name == "icu" else folders[name])
            for name in self.sources["libraries"]:
                self._copy_licenses(folders[name], self.libraries / "licenses" / name)
            complete.touch()
        shutil.copytree(self.libraries / "licenses", self.package / "licenses", dirs_exist_ok=True)

    def _run(self, command: list, folder: Path, **variables: str) -> None:
        """Run a build command in a folder. A command that starts with `./` is a program of that folder."""
        program = str(command[0])
        if program.startswith("./"):
            program = str(folder / program)
        run([program, *command[1:]], folder, self.environment | variables)

    def _build_tools(self, folders: dict[str, Path]) -> None:
        """Compile what the machine may not have, or have in another version."""
        print("building tools", flush=True)
        programs = self.prefix / "bin"
        programs.mkdir(parents=True)
        self._run([sys.executable, "configure.py", "--bootstrap"], folders["ninja"])
        shutil.copy(folders["ninja"] / "ninja", programs)
        # Its code is older than the C++ that compilers use by default.
        for step in (["./configure", f"--prefix={self.prefix}"], ["make", self._jobs], ["make", "install"]):
            self._run(step, folders["ragel"], CXXFLAGS="-std=gnu++98 -O1")
        # A fixed name for PYTHONPATH: Meson checks that this module exists before it configures GLib.
        shutil.copytree(folders["packaging"], self.libraries / "packaging")

    @property
    def _jobs(self) -> str:
        """Return the option that uses every processor."""
        return f"-j{os.cpu_count()}"

    def _library_steps(self, folders: dict[str, Path]) -> dict[str, list[list]]:
        """Return the commands for each library, in the order in which they need each other."""
        prefix = self.prefix
        here = f"--prefix={prefix}"
        make, install = ["make", self._jobs], ["make", "install"]
        ninja = [["ninja", "-C", "build"], ["ninja", "-C", "build", "install"]]
        openssl = {"linux-arm64": "linux-aarch64", "linux-x86_64": "linux-x86_64", "macos-arm64": "darwin64-arm64-cc"}
        # By default its library for Linux does not say its name, and programs would remember its path.
        soname = [] if self.mac else ["--soname=legacy"]
        # Everything that libarchive would take from the system. zlib is enough for the archives in a message.
        without = [
            f"-DENABLE_{name}=OFF"
            for name in ("ACL", "BZip2", "CAT", "CPIO", "EXPAT", "ICONV", "LIBB2", "LIBXML2", "LZ4", "LZMA", "LZO",
                         "MBEDTLS", "NETTLE", "OPENSSL", "TAR", "TEST", "UNZIP", "XATTR", "ZSTD")
        ]
        meson = [sys.executable, folders["meson"] / "meson.py", "setup", "build", here, "--libdir=lib",
                 "--buildtype=release", "--wrap-mode=nodownload", "-Dtests=false", "-Dnls=disabled",
                 "-Dintrospection=disabled", "-Dman-pages=disabled", "-Ddtrace=disabled", "-Dsystemtap=disabled",
                 "-Dsysprof=disabled", "-Dselinux=disabled", "-Dlibmount=disabled", "-Dlibelf=disabled"]
        if self.mac:
            # GLib needs this small library where the C library has no translations, and looks for it here.
            target = folders["glib"] / "subprojects" / "proxy-libintl-0.5"
            shutil.copytree(folders["proxy-libintl"], target, dirs_exist_ok=True)
        return {
            "zlib": [["./configure", here], make, install],
            "openssl": [
                ["./Configure", openssl[self.system], here, "--libdir=lib", "--openssldir=/etc/ssl", "shared",
                 "no-apps", "no-docs", "no-module", "no-tests"],
                make, ["make", "install_sw"],
            ],
            "libsodium": [["./configure", here, "--disable-static"], make, install],
            "pcre2": [["./configure", here, "--disable-static", "--enable-jit"], make, install],
            "sqlite": [["./configure", here, "--disable-static", "--disable-readline", *soname], make, install],
            "libarchive": [
                ["cmake", "-G", "Ninja", "-S", ".", "-B", "build", *self._cmake_options(prefix), "-DENABLE_WERROR=OFF",
                 *without],
                *ninja,
            ],
            "icu": [
                ["./configure", here, "--disable-samples", "--disable-tests", "--disable-extras"], make, install,
            ],
            "luajit": [["make", self._jobs, f"PREFIX={prefix}"], ["make", "install", f"PREFIX={prefix}"]],
            "libffi": [
                ["./configure", here, "--disable-static", "--disable-docs", "--disable-multi-os-directory"],
                make, install,
            ],
            "glib": [meson, *ninja],
        }

    def _cmake_options(self, prefix: Path) -> list[str]:
        """Return the options for CMake that every project needs, to be installed in a folder."""
        return [
            "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_INSTALL_PREFIX={prefix}", "-DCMAKE_INSTALL_LIBDIR=lib",
            f"-DCMAKE_PREFIX_PATH={self.prefix}",
            # Homebrew, on the computers of developers and of GitHub, has the same libraries.
            "-DCMAKE_IGNORE_PREFIX_PATH=/opt/homebrew;/usr/local;/opt/local",
        ]

    def _build_rspamd(self) -> Path:
        """Compile rspamd and return the folder where it is installed."""
        print(f"building rspamd {self.version}", flush=True)
        source = extract(download(self.sources["rspamd"], self.downloads), self.work / "rspamd")
        installed = self.work / "installed"
        folders = {"CONFDIR": "etc", "LOCAL_CONFDIR": "etc", "SHAREDIR": "share", "LIBDIR": "lib", "RUNDIR": "run",
                   "DBDIR": "db", "LOGDIR": "log"}
        self._run([
            "cmake", "-G", "Ninja", "-S", ".", "-B", "build", *self._cmake_options(installed),
            *(f"-D{name}={installed / folder}" for name, folder in folders.items()),
            "-DENABLE_LUAJIT=ON", "-DENABLE_HYPERSCAN=OFF", "-DENABLE_JEMALLOC=OFF", "-DENABLE_BACKWARD=OFF",
            "-DINSTALL_WEBUI=OFF", "-DINSTALL_EXAMPLES=OFF",
        ], source)
        self._run(["ninja", "-C", "build", "install"], source)

        licenses = self.package / "licenses" / "rspamd"
        self._copy_licenses(source, licenses)
        # Says where each part comes from and its license, also for the parts without a file of their own.
        shutil.copy(source / "contrib" / "DEPENDENCY_INFO.md", licenses)
        for part in sorted((source / "contrib").iterdir()):
            if part.is_dir():
                self._copy_licenses(part, licenses / part.name, required=False)
        return installed

    def _copy_licenses(self, source: Path, target: Path, required: bool = True) -> None:
        """Copy the terms of a library or, for one that has them only in its code, the beginning of that code."""
        found = [path for path in sorted(source.iterdir()) if path.name.upper().startswith(LICENSE_NAMES)]
        if found:
            target.mkdir(parents=True)
        for path in found:
            if path.is_dir():
                shutil.copytree(path, target / path.name)
            else:
                shutil.copy(path, target)
        if found:
            return
        for path in sorted([*source.rglob("*.h"), *source.rglob("*.c")]):
            comment = re.match(r"\s*/\*.*?\*/", path.read_text(encoding="utf-8", errors="replace"), re.DOTALL)
            if comment and re.search("copyright|public domain|disclaims", comment[0], re.IGNORECASE):
                target.mkdir(parents=True)
                (target / "LICENSE").write_text(f"From {path.name}:\n\n{comment[0].strip()}\n", encoding="utf-8")
                return
        if required:
            raise SystemExit(f"{source.name} has no license")

    def _add_our_program(self) -> None:
        """Compile the program that Sandpost starts, with the version of Rust that its folder asks for."""
        print("building our program", flush=True)
        folder = self.source / "program"
        target = RUST_TARGETS[self.system]
        # A toolchain only for this build: the ones of the person who builds stay as they are.
        environment = os.environ | {
            "RUSTUP_HOME": str(self.downloads.parent / "rustup"),
            "CARGO_TARGET_DIR": str(self.work / "program"),
            "MACOSX_DEPLOYMENT_TARGET": MACOS,
        }
        environment.pop("RUSTUP_TOOLCHAIN", None)
        channel = re.search(r'channel = "(.+)"', (folder / "rust-toolchain.toml").read_text(encoding="utf-8"))[1]
        run(["rustup", "toolchain", "install", channel, "--profile", "minimal", "--target", target], folder, environment)
        run(["cargo", "build", "--release", "--locked", "--target", target], folder, environment)
        shutil.copy(self.work / "program" / target / "release" / "engine", self.package / "bin")

        def ask(*command: str) -> str:
            """Return what a Rust command prints in the program's folder."""
            return subprocess.run(
                command, cwd=folder, env=environment, check=True, stdout=subprocess.PIPE, encoding="utf-8",
            ).stdout

        metadata = json.loads(ask("cargo", "metadata", "--format-version=1", "--locked", "--filter-platform", target))
        for package in metadata["packages"]:
            # Ours is the only one without a source.
            if package["source"]:
                self._copy_licenses(Path(package["manifest_path"]).parent, self.package / "licenses" / package["name"])
        rust = self.package / "licenses" / "rust"
        rust.mkdir()
        shutil.copy(Path(ask("rustc", "--print", "sysroot").strip()) / "share/doc/rust/COPYRIGHT-library.html", rust)
        if not self.mac:
            musl = extract(download(self.sources["musl"], self.downloads), self.work / "musl")
            self._copy_licenses(musl, self.package / "licenses" / "musl")

    def _add_mac_libraries(self, folders: list[Path]) -> None:
        """Copy the libraries that are not of the system, and make every file look for them in the package."""
        libraries = self.package / "lib"
        pending = sorted((self.package / "bin").iterdir())
        while pending:
            file = pending.pop()
            near = "@loader_path/" if file.parent == libraries else "@loader_path/../lib/"
            changes = ["-id", f"@rpath/{file.name}"] if file.parent == libraries else []
            for line in output("otool", "-L", file).splitlines()[1:]:
                reference = line.split(" (")[0].strip()
                name = Path(reference).name
                if reference.startswith(("/usr/lib/", "/System/")) or name == file.name:
                    continue
                if not (libraries / name).exists():
                    self._copy_library(name, folders, file)
                    pending.append(libraries / name)
                changes += ["-change", reference, near + name]
            for path in re.findall(r"cmd LC_RPATH\n.*\n\s+path (.+) \(offset", output("otool", "-l", file)):
                # Folders of the computer that builds.
                changes += ["-delete_rpath", path]
            oldest = re.search(r"minos (\d+)", output("otool", "-l", file))
            if oldest is None or int(oldest[1]) > float(MACOS):
                raise SystemExit(f"{file.name} needs a macOS later than {MACOS}")
            file.chmod(0o755)
            for command in (["install_name_tool", *changes, file], ["strip", "-x", file],
                            # Any change breaks the signature, without which macOS runs nothing.
                            ["codesign", "--force", "--sign", "-", file]):
                run(command, self.package, dict(os.environ))

    def _add_linux_libraries(self, folders: list[Path]) -> None:
        """Copy every library, the C library included, so nothing is taken from the system."""
        libraries = self.package / "lib"
        licenses = self.package / "licenses"
        runtime = [
            extract(download(source, self.downloads), self.work / "runtime" / str(number))
            for number, source in enumerate(self.sources["runtime"][self.system])
        ]
        for folder in runtime:
            folders = [*folders, *(folder / "usr" / "lib").glob("*-linux-gnu")]
            for terms in (folder / "usr" / "share" / "doc").glob("*/copyright"):
                # The libraries of GCC only link to the terms, which are in another package.
                if terms.is_file():
                    (licenses / terms.parent.name).mkdir()
                    shutil.copy(terms, licenses / terms.parent.name)
        [loader] = [path for folder in folders for path in folder.glob("ld-linux-*.so.*")]
        shutil.copy(loader, libraries / "ld-linux.so")
        pending = sorted((self.package / "bin").iterdir())
        while pending:
            file = pending.pop()
            for name in re.findall(r"\(NEEDED\).*\[(.+)\]", output("readelf", "-d", file)):
                # The loader is already running when anything asks for it.
                if name != loader.name and not (libraries / name).exists():
                    self._copy_library(name, folders, file)
                    pending.append(libraries / name)
            run(["strip", "--strip-unneeded", file], self.package, dict(os.environ))

    def _copy_library(self, name: str, folders: list[Path], user: Path) -> None:
        """Copy a library into the package from the first folder that has it."""
        for folder in folders:
            if (folder / name).exists():
                shutil.copy(folder / name, self.package / "lib" / name)
                (self.package / "lib" / name).chmod(0o755)
                return
        raise SystemExit(f"{user.name} needs {name}, which the build does not have")
