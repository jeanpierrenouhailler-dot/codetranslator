"""Run every check of the project on this machine, in parallel: `npm run validate`.

This replaces the hosted CI. The verdict never counts what did not run as a success:
- ÉCHEC (exit code 1): a check failed, or a test file ran no test;
- INCOMPLET (exit code 2): nothing failed, but tests were skipped, for example without a sandbox;
- VALIDÉ (exit code 0): everything ran and passed. Optional tools that are missing are named.
"""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT = 600
WORKERS = 6  # the sandbox tests measure time limits: do not saturate the machine
PYTHON_FOLDERS = ("backend", "engine", "languages", "ai", "sandbox", "tests", "scripts", "deb")
# Optional tools: they run when they are installed, and the verdict names the missing ones.
TOOLS = {
    "ruff": ("lint Python (ruff)", ["ruff", "check", *PYTHON_FOLDERS]),
    "mypy": ("types Python (mypy)", ["mypy", *PYTHON_FOLDERS]),
}
# Longest first, so that the total is close to the duration of the longest one.
SLOWEST = ("test_phase41_conformance", "test_phase3_conformance", "test_phase4_ai", "test_runtime_errors", "test_phase3_sandbox")


@dataclass
class Check:
    name: str
    command: list[str]
    tests: str = ""  # "unittest" or "node" when the output holds test counts
    status: str = ""
    counts: tuple[int, int] = (0, 0)  # run, skipped
    skipped: list[str] = field(default_factory=list)
    seconds: float = 0.0
    output: str = ""


def judge(check: Check, code: int, output: str) -> None:
    """Fill the status from the exit code and the counts printed by the tool."""
    check.output = output
    if check.tests == "unittest":
        ran = re.search(r"^Ran (\d+) tests? in", output, re.M)
        skipped = re.search(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", output, re.M)
        check.skipped = re.findall(r"\.\.\. skipped ['\"](.*)['\"]$", output, re.M)
    elif check.tests == "node":
        ran = re.search(r"^# tests (\d+)", output, re.M)
        skipped = re.search(r"^# skipped (\d+)", output, re.M)
        check.skipped = re.findall(r"# SKIP (.+)$", output, re.M)
    else:
        check.status = "ok" if code == 0 else "échec"
        return
    check.counts = (int(ran[1]) if ran else 0, int(skipped[1]) if skipped else 0)
    check.status = "échec" if code or not check.counts[0] else "incomplet" if check.counts[1] else "ok"


def run(check: Check) -> Check:
    started = time.monotonic()
    try:
        done = subprocess.run(
            check.command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", timeout=TIMEOUT,
        )
        judge(check, done.returncode, done.stdout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        check.status, check.output = "échec", str(exc)
    check.seconds = time.monotonic() - started
    counts = f" — {check.counts[0]} tests, {check.counts[1]} ignorés" if check.tests else ""
    print(f"{check.status.upper():<10} {check.name}{counts} ({check.seconds:.0f} s)", flush=True)
    return check


def checks() -> list[Check]:
    names = [p.stem for p in (ROOT / "tests").glob("test_*.py")]
    names.sort(key=lambda n: (SLOWEST.index(n) if n in SLOWEST else len(SLOWEST), n))
    found = [Check(f"tests Python : {n}", [sys.executable, "-m", "unittest", "-v", f"tests.{n}"], "unittest") for n in names]
    # Early in the queue: they take a few seconds and use other tools.
    found[3:3] = [
        Check("types TypeScript", ["npm", "run", "lint"]),
        Check("build du frontend", ["npm", "run", "build"]),
        Check("tests du serveur local", ["node", "--test", "--test-reporter=tap", "tests/server/*.test.ts"], "node"),
        Check("tests de l'interface", ["node", "--test", "--test-reporter=tap", "tests/frontend/*.test.ts"], "node"),
    ]
    found[3:3] = [Check(name, command) for tool, (name, command) in TOOLS.items() if shutil.which(tool)]
    return found


def verdict(results: list[Check]) -> tuple[str, int]:
    states = {r.status for r in results}
    if not results or states - {"ok", "incomplet"}:
        return "ÉCHEC", 1
    return ("INCOMPLET", 2) if "incomplet" in states else ("VALIDÉ", 0)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()


def main() -> int:
    started = time.monotonic()
    state = "avec des modifications non commitées" if git("status", "--porcelain") else "sans modification locale"
    print(f"Commit {git('rev-parse', '--short', 'HEAD') or 'inconnu'}, {state}")
    print(f"{platform.platform()}, Python {platform.python_version()}\n")
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(run, checks()))
    for result in results:
        if result.status == "échec":
            print(f"\n--- {result.name}\n{result.output[-4000:].strip()}")
        for reason in dict.fromkeys(result.skipped):
            print(f"\nIgnoré dans « {result.name} » : {reason}")
    label, code = verdict(results)
    tests = [r for r in results if r.tests]
    print(f"\n{label} en {time.monotonic() - started:.0f} s : {sum(r.counts[0] for r in tests)} tests, "
          f"{sum(r.counts[1] for r in tests)} ignorés, {sum(r.status == 'échec' for r in results)} contrôle(s) en échec.")
    for tool, (name, _) in TOOLS.items():
        if not shutil.which(tool):
            print(f"Non exécuté : {name}, car {tool} n'est pas installé.")
    print("Ces résultats ne valent que pour cette machine.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
