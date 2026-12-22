"""Guest program (C++ side): compiles, then runs, in the same sandbox run.

Usage: cxx.py calls|tests             compiles /opt/ct/driver.cpp (written by the validator for the plan)
       cxx.py program launch/x.cpp    compiles a launcher of the translated project
The compiled program replaces this process: its output, exit code and signals are those of the program.
Same protocol as harness.py: a compilation error makes every case of the plan unavailable.
"""

import json
import os
import subprocess
import sys

OPTIONS = ["-std=c++20", "-O0", "-fwrapv", "-w", "-pipe", "-I", "/work"]
LIMIT = 10_000


def compiler():
    """The sandbox mounts the real g++ at its own path (it finds cc1plus from there): the only g++ of /usr/bin."""
    found = sorted(n for n in os.listdir("/usr/bin") if "g++" in n) if os.path.isdir("/usr/bin") else []
    return os.path.join("/usr/bin", found[0]) if found else "g++"


def compile_program(source, output):
    process = subprocess.run(
        [compiler(), *OPTIONS, "-o", output, source], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", check=False
    )
    return process.returncode, (process.stdout + process.stderr).strip()


def main():
    mode = sys.argv[1]
    if mode == "program":
        code, messages = compile_program(sys.argv[2], "/tmp/program")
        if code != 0:
            sys.stderr.write(messages[:LIMIT] + "\n")
            sys.exit(1)
        os.execv("/tmp/program", ["/tmp/program"])
    code, messages = compile_program("/opt/ct/driver.cpp", "/tmp/driver")
    if code != 0:
        with open("/opt/ct/plan.json", encoding="utf-8") as handle:
            plan = json.load(handle)
        error = {"name": "CompileError", "message": messages[:LIMIT]}
        with open("/out/result", "a", encoding="utf-8") as out:
            for item in plan.get("cases" if mode == "calls" else "modules", []):
                out.write(json.dumps({"id": item.get("id", item.get("key")), "state": "unavailable", "error": error}) + "\n")
            out.write(json.dumps({"id": "", "state": "end"}) + "\n")
        return
    os.execv("/tmp/driver", ["/tmp/driver", mode])


if __name__ == "__main__":
    main()
