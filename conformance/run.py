"""Run the checks that every engine must pass against a finished archive."""

import argparse
import json
import os
import queue
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Seconds. Generous, because the machines of GitHub can be slow; an engine that hangs is what matters.
START_TIMEOUT = 60
CHECK_TIMEOUT = 30

# The sample that every spam filter must recognize, made to be sent safely: https://spamassassin.apache.org/gtube/
GTUBE = "XJS*C4JDBQADN1.NSBN3*2IDNEN*GTUBE-STANDARD-ANTI-UBE-TEST-EMAIL*C.34X"
HEADERS = (
    "Return-Path: <shop@example.test>\r\n"
    "Received: from localhost ([127.0.0.1]) by sandpost with ESMTP; Sun, 27 Dec 2026 10:00:00 +0000\r\n"
    "From: Shop <shop@example.test>\r\nTo: user@example.test\r\nSubject: Confirm your account\r\n"
    "Date: Sun, 27 Dec 2026 10:00:00 +0000\r\nMessage-ID: <order-1@example.test>\r\n"
    "MIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
)
NORMAL = (HEADERS + "<html><body><p>Café order № 1 is ready.</p></body></html>\r\n").encode()
SPAM = (HEADERS + f"<html><body><p>{GTUBE}</p></body></html>\r\n").encode()
LARGE = (HEADERS + "<html><body><p>" + "lorem ipsum dolor " * 60_000 + "</p></body></html>\r\n").encode()


class Engine:
    """A running engine, killed when a response takes too long."""

    def __init__(self, package: Path, state: Path, home: Path, *arguments: str):
        """Start the engine as its descriptor says, with extra arguments after the state folder."""
        descriptor = json.loads((package / "engine.json").read_text(encoding="utf-8"))
        program, *rest = descriptor["command"]
        self.higher_is_spam = descriptor["score"]["spam_direction"] == "higher"
        # The same reduced environment that Sandpost uses. With an empty PATH, an engine that needs a program
        # of the system fails here and not on a person's computer.
        needed = ("SYSTEMROOT", "SystemDrive", "TEMP", "TMP", "TMPDIR")
        environment = {name: os.environ[name] for name in needed if name in os.environ}
        environment |= {"HOME": str(home), "USERPROFILE": str(home), "PATH": ""}
        self.log = (state / "stderr.log").open("w+b")
        self.process = subprocess.Popen(
            [str(package / program), *rest, "--state", str(state), *arguments], cwd=package, env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
        )
        # Read by a thread, because on Windows a pipe cannot be read with a timeout.
        self.lines: queue.Queue[bytes] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        """Queue every line of the engine, then an empty one when its output closes."""
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(b"")

    def diagnostics(self) -> str:
        """Return what the engine wrote to standard error."""
        self.log.seek(0)
        return self.log.read().decode(errors="replace").strip()

    def receive(self, timeout: float) -> dict:
        """Return the next response, failing when the engine is late or has stopped."""
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            self.process.kill()
            raise AssertionError(f"no response in {timeout} s; {self.diagnostics()}") from None
        assert line, f"the engine stopped; {self.diagnostics()}"
        return json.loads(line)

    def send(self, request: dict, content: bytes = b"") -> None:
        """Send a request line and the bytes that follow it."""
        self.process.stdin.write(json.dumps(request).encode() + b"\n" + content)
        self.process.stdin.flush()

    def start(self) -> dict:
        """Agree on the protocol and return the engine's answer."""
        self.send({"type": "hello", "protocol": 1})
        return self.receive(START_TIMEOUT)

    def check(self, identifier: int, message: bytes) -> dict:
        """Check a message and return its result, which must have the common format."""
        self.send({"type": "check", "id": identifier, "length": len(message)}, message)
        response = self.receive(CHECK_TIMEOUT)
        assert response["type"] == "result" and response["id"] == identifier, response
        assert "score" in response or "engine_verdict" in response, response
        assert isinstance(response.get("score", {"value": 0.0})["value"], (int, float)), response
        score = response.get("score", {})
        if "threshold" in score and "engine_verdict" in response:
            # Sandpost shows both, so they must agree.
            distance = score["value"] - score["threshold"]
            reached = distance >= 0 if self.higher_is_spam else distance <= 0
            assert response["engine_verdict"]["is_spam"] == reached, f"the verdict contradicts the score: {response}"
        return response

    def stop(self) -> None:
        """Close the input: the engine must exit by itself, without errors or diagnostics."""
        self.process.stdin.close()
        assert self.process.wait(10) == 0, f"exit code {self.process.returncode}; {self.diagnostics()}"
        assert not self.diagnostics(), f"unexpected diagnostics: {self.diagnostics()}"
        self.log.close()


def processes_of(package: Path) -> list[str]:
    """Return the commands of the running processes that name a package."""
    if Path("/proc/self").exists():
        # Not `ps`: the one of Alpine cuts long commands.
        commands = []
        for file in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                commands.append(file.read_bytes().replace(b"\0", b" ").decode(errors="replace"))
            except OSError:
                # It ended in the meantime.
                continue
    else:
        listed = subprocess.run(["ps", "-axwwo", "command"], check=True, stdout=subprocess.PIPE)
        commands = listed.stdout.decode(errors="replace").splitlines()
    return [command for command in commands if str(package) in command]


def check_nothing_survives(engine: Engine, package: Path) -> None:
    """Kill a started engine without notice, as Sandpost may do, and wait for the processes it started to end."""
    engine.start()
    assert processes_of(package), "the running engine was not found, so this check would prove nothing"
    engine.process.kill()
    engine.process.wait()
    deadline = time.monotonic() + 10
    while left := processes_of(package):
        assert time.monotonic() < deadline, f"still running after the engine was killed: {left}"
        time.sleep(0.1)
    engine.log.close()


def run(archive: Path, folder: Path) -> None:
    """Extract an archive in a folder and run every check on it, stopping at the first that fails."""
    package, state, home = (folder / name for name in ("package", "state", "home"))
    for directory in (package, state, home):
        directory.mkdir(parents=True)
    plain = folder / "archive.tar"
    subprocess.run(["zstd", "-q", "-d", str(archive), "-o", str(plain)], check=True)
    with tarfile.open(plain) as file:
        file.extractall(package, filter="data")
    descriptor = json.loads((package / "engine.json").read_text(encoding="utf-8"))
    fixtures = ROOT / "engines" / descriptor["id"] / "fixtures"
    expected = json.loads((fixtures / "expected.json").read_text(encoding="utf-8"))
    print(f"{descriptor['name']} {descriptor['version']}-{descriptor['revision']} on {descriptor['platform']}")

    def step(name: str, action: Callable[[], dict | None]) -> dict | None:
        """Run one check and print how long it took."""
        started = time.monotonic()
        result = action()
        print(f"  ok  {name} ({(time.monotonic() - started) * 1000:.0f} ms)", flush=True)
        return result

    # A rules folder that does not exist is normal: the person has no rules.
    engine = Engine(package, state, home, "--rules", str(folder / "missing"))
    ready = step("starts from a path with spaces and accents", engine.start)
    assert ready == {"type": "ready", "protocol": 1, "engine": descriptor["id"], "version": descriptor["version"]}, ready
    normal = step("checks a normal message", lambda: engine.check(1, NORMAL))
    assert not normal["engine_verdict"]["is_spam"], normal
    spam = step("recognizes the standard spam sample", lambda: engine.check(2, SPAM))
    assert spam["engine_verdict"]["is_spam"], spam
    step("answers for an empty message", lambda: engine.check(3, b""))
    step("answers for random bytes", lambda: engine.check(4, bytes(range(256)) * 20))
    step("checks a message of 1 MB", lambda: engine.check(5, LARGE))
    again = step("gives the same result again", lambda: engine.check(1, NORMAL))
    assert again == normal, (normal, again)
    step("stops when its input closes", engine.stop)

    unsupported = Engine(package, state, home)
    unsupported.send({"type": "hello", "protocol": 999})
    assert step("refuses an unknown protocol", lambda: unsupported.receive(START_TIMEOUT))["type"] == "error"
    unsupported.stop()

    # Windows has no simple list of commands; no engine that starts other processes has a package for it.
    if sys.platform != "win32":
        killed = Engine(package, state, home)
        step("leaves nothing running when it is killed", lambda: check_nothing_survives(killed, package))

    if "custom_rules" in descriptor:
        custom = Engine(package, state, home, "--rules", str(fixtures / "custom-rules"))
        step("starts with custom rules", custom.start)
        result = custom.check(1, NORMAL)
        custom.stop()
        assert result["score"]["threshold"] == expected["custom_rules"]["threshold"], result
        assert expected["custom_rules"]["finding"] in result["findings"], result
        print("  ok  applies custom rules")

        if descriptor["custom_rules"].get("layers"):
            # From the general folder to the specific one, with one in between that does not exist.
            folders = [fixtures / "custom-rules", folder / "missing", fixtures / "override-rules"]
            for order, threshold in ((folders, "override_rules"), (folders[::-1], "custom_rules")):
                layered = Engine(package, state, home, *(value for path in order for value in ("--rules", str(path))))
                layered.start()
                result = layered.check(1, NORMAL)
                layered.stop()
                assert result["score"]["threshold"] == expected[threshold]["threshold"], result
                assert expected["custom_rules"]["finding"] in result["findings"], result
            print("  ok  adds up several rules folders, where the last one wins")

        def validate(rules: Path, *arguments: str) -> dict:
            """Return what the engine says of a rules folder; it exits after answering."""
            engine = Engine(package, state, home, "--rules", str(rules), *arguments, "--validate")
            response = engine.receive(START_TIMEOUT)
            engine.stop()
            return response

        if descriptor.get("default_rules", {}).get("optional"):
            alone = Engine(package, state, home, "--rules", str(fixtures / "custom-rules"), "--without-default-rules")
            step("starts without its own rules", alone.start)
            result = alone.check(1, NORMAL)
            alone.stop()
            assert result["findings"] == [expected["custom_rules"]["finding"]], result
            response = step("validates custom rules alone", lambda: validate(fixtures / "custom-rules", "--without-default-rules"))
            assert response["valid"], response

        for name, rules in (("custom rules", fixtures / "custom-rules"), ("the rules template", package / "rules-template")):
            response = step(f"accepts {name}", lambda: validate(rules))
            assert response["valid"] and not response["problems"], response
        broken = step("explains broken rules", lambda: validate(fixtures / "broken-rules"))
        assert not broken["valid"], broken
        for problem in expected["broken_rules"]["problems"]:
            assert any(problem in line for line in broken["problems"]), broken

    assert not list(home.iterdir()), f"the engine wrote to the home folder: {list(home.iterdir())}"
    print("  ok  leaves the home folder untouched")


def main() -> None:
    """Check the archive given on the command line, in a temporary folder."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    archive = parser.parse_args().archive.resolve()
    # Windows may print with an old encoding that lacks our characters.
    sys.stdout.reconfigure(encoding="utf-8")
    # Spaces and accents, as in the home folder of many people.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        run(archive, Path(folder) / "Café with spaces")


if __name__ == "__main__":
    main()
