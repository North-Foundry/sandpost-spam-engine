"""The SpamAssassin engine. It is the same on every system: only the Perl below it changes."""

import shutil

from engine import Engine
from perl import PERLS
from tools import download, extract


class SpamAssassin(Engine):
    """SpamAssassin with its official rules, on a Perl of its own."""

    name = "spamassassin"

    def assemble(self) -> list[str]:
        """Put Perl, its modules, SpamAssassin, the rules and our program in the package."""
        sources = self.read_sources()
        distribution = extract(download(sources["perl"][self.system], self.downloads), self.work / "perl")
        glibc = None
        if self.system in sources["glibc"]:
            glibc = extract(download(sources["glibc"][self.system], self.downloads), self.work / "glibc")
        perl = PERLS[self.system](distribution, glibc)
        command = perl.copy_to(self.package)
        perl.install_modules(sources["modules"], self.downloads, self.work, self.package)
        self._add_program_and_rules(sources)
        shutil.copy(self.source / "engine.pl", self.package)
        return [*command, "engine.pl"]

    def _add_program_and_rules(self, sources: dict) -> None:
        """Add SpamAssassin, its license and the rules, which Apache publishes separately."""
        program = extract(download(sources["spamassassin"], self.downloads), self.work / "spamassassin")
        shutil.copytree(program / "lib", self.package / "spamassassin")
        licenses = self.package / "licenses" / "SpamAssassin"
        licenses.mkdir()
        for name in ("LICENSE", "NOTICE"):
            shutil.copy(program / name, licenses)

        rules = extract(download(sources["rules"], self.downloads), self.work / "rules")
        shutil.copytree(rules, self.package / "rules")
        # The plugins that the official rules expect are listed with the program, not with the rules.
        for file in (program / "rules").glob("*.pre"):
            shutil.copy(file, self.package / "rules")
