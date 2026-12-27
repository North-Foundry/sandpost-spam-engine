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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START_TIMEOUT = 60
CHECK_TIMEOUT = 30

GTUBE = "XJS*C4JDBQADN1.NSBN3*2IDNEN*GTUBE-STANDARD-ANTI-UBE-TEST-EMAIL*C.34X"
HEADERS = (
    "Return-Path: <shop@example.test>\r\n"
    "Received: from localhost ([127.0.0.1]) by sandpost with ESMTP; Sun, 27 Dec 2026 10:00:00 +0000\r\n"
    "From: Shop <shop@example.test>\r\nTo: user@example.test\r\nSubject: Confirm your account\r\n"
    "Date: Sun, 27 Dec 2026 10:00:00 +0000\r\nMessage-ID: <order-1@example.test>\r\n"
    "MIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
)
NORMAL = (HEADERS + "<html><body><p>Ciao, è tutto pronto.</p></body></html>\r\n").encode()
SPAM = (HEADERS + f"<html><body><p>{GTUBE}</p></body></html>\r\n").encode()
LARGE = (HEADERS + "<html><body><p>" + "lorem ipsum dolor " * 60_000 + "</p></body></html>\r\n").encode()


class Engine:
    """A running engine, killed when a response takes too long."""

    def __init__(self, package: Path, state: Path, home: Path, *arguments: str):
        descriptor = json.loads((package / "engine.json").read_text(encoding="utf-8"))
        program, *rest = descriptor["command"]
        # The same reduced environment Sandpost will use.
        environment = {name: os.environ[name] for name in ("SYSTEMROOT", "SystemDrive", "TEMP", "TMP", "TMPDIR") if name in os.environ}
        environment |= {"HOME": str(home), "USERPROFILE": str(home), "PATH": ""}
        self.log = (state / "stderr.log").open("w+b")
        self.process = subprocess.Popen(
            [str(package / program), *rest, "--state", str(state), *arguments], cwd=package, env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
        )
        self.lines: queue.Queue[bytes] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(b"")

    def diagnostics(self) -> str:
        self.log.seek(0)
        return self.log.read().decode(errors="replace").strip()

    def receive(self, timeout: float) -> dict:
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            self.process.kill()
            raise AssertionError(f"no response in {timeout} s; {self.diagnostics()}") from None
        assert line, f"the engine stopped; {self.diagnostics()}"
        return json.loads(line)

    def send(self, request: dict, content: bytes = b"") -> None:
        self.process.stdin.write(json.dumps(request).encode() + b"\n" + content)
        self.process.stdin.flush()

    def start(self) -> dict:
        self.send({"type": "hello", "protocol": 1})
        return self.receive(START_TIMEOUT)

    def check(self, identifier: int, message: bytes) -> dict:
        self.send({"type": "check", "id": identifier, "length": len(message)}, message)
        response = self.receive(CHECK_TIMEOUT)
        assert response["type"] == "result" and response["id"] == identifier, response
        assert "score" in response or "engine_verdict" in response, response
        assert isinstance(response.get("score", {"value": 0.0})["value"], (int, float)), response
        return response

    def stop(self) -> None:
        self.process.stdin.close()
        assert self.process.wait(10) == 0, f"exit code {self.process.returncode}; {self.diagnostics()}"
        assert not self.diagnostics(), f"unexpected diagnostics: {self.diagnostics()}"
        self.log.close()


def run(archive: Path, folder: Path) -> None:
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

    def step(name: str, action) -> object:
        started = time.monotonic()
        result = action()
        print(f"  ok  {name} ({(time.monotonic() - started) * 1000:.0f} ms)", flush=True)
        return result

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

    if "custom_rules" in descriptor:
        custom = Engine(package, state, home, "--rules", str(fixtures / "custom-rules"))
        step("starts with custom rules", custom.start)
        result = custom.check(1, NORMAL)
        custom.stop()
        assert result["score"]["threshold"] == expected["custom_rules"]["threshold"], result
        assert expected["custom_rules"]["finding"] in result["findings"], result
        print("  ok  applies custom rules")

        def validate(rules: Path, *arguments: str) -> dict:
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    archive = parser.parse_args().archive.resolve()
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        run(archive, Path(folder) / "Prova è spazi")


if __name__ == "__main__":
    main()
