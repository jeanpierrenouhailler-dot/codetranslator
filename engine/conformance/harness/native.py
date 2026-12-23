"""Guest program (C and Rust sides): compiles, then runs, in the same sandbox run.

Usage: native.py check rust                    rustc --emit=metadata on the library and its programs
       native.py calls c|rust                  compiles /opt/ct/driver.c or driver.rs, then runs each case
       native.py program c ENTRY FILE...       compiles a C program from ENTRY and the files without main
       native.py program rust BIN              compiles the library, then the program src/bin/BIN.rs
The plan is /opt/ct/plan.json. Each case runs in its own process: an undefined behaviour stopped by
the sanitizers, or a panic, ends that case only. Events are written to /out/result, one per line.
The program mode replaces this process with the compiled program: its output and exit code are its own.

The C side is compiled with -fsanitize=address,undefined: an overflow, a division by zero or an
access outside an array stops the program, with exit code 101, where Rust panics.
"""

import json
import os
import re
import subprocess
import sys

LIMIT = 10_000
CASE_TIMEOUT = 10
GCC_FLAGS = ["-std=gnu17", "-O0", "-w", "-I", "/work", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-fno-omit-frame-pointer"]
SANITIZERS = {
    # Exit code of a Rust panic; no leak check (a C program may end without freeing).
    "ASAN_OPTIONS": "exitcode=101:detect_leaks=0:abort_on_error=0:print_summary=0:symbolize=0",
    "UBSAN_OPTIONS": "exitcode=101:print_stacktrace=0:symbolize=0",
}
RUST_FLAGS = ["--edition", "2021", "-C", "overflow-checks=on", "-C", "debuginfo=0", "-C", "opt-level=0", "--cap-lints", "allow"]
UNBUFFERED = '#include <stdio.h>\n__attribute__((constructor)) static void ct_unbuffered(void) { setvbuf(stdout, NULL, _IONBF, 0); }\n'
# Same message on both sides for the same failure.
_FAILURES = (
    (r"signed integer overflow|negation of .* cannot be represented|division of .* by -1 cannot be represented"
     r"|attempt to (add|subtract|multiply|negate|divide|calculate the remainder) with overflow", "dépassement de capacité d'un entier"),
    (r"division by zero|attempt to divide by zero|attempt to calculate the remainder with a divisor of zero", "division entière par zéro"),
    (r"index -?\d+ out of bounds|(stack|heap|global|dynamic-stack)-buffer-(overflow|underflow)|index out of bounds", "indice hors limites"),
    (r"shift exponent|left shift of|attempt to shift (left|right) with overflow", "décalage hors limites"),
    (r"stack-overflow|has overflowed its stack", "dépassement de pile"),
)


def emit(**event):
    with open("/out/result", "a", encoding="utf-8", errors="backslashreplace") as out:
        out.write(json.dumps(event) + "\n")


def gcc():
    found = sorted(n for n in os.listdir("/usr/bin") if re.fullmatch(r"(x86_64-linux-gnu-)?gcc(-\d+)?", n))
    return os.path.join("/usr/bin", found[-1]) if found else "gcc"


def run(command, environment=None):
    process = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", check=False,
        env={**os.environ, **(environment or {})},
    )
    return process.returncode, (process.stdout + process.stderr).strip()


def compile_rust_library(plan, emit_kind="link"):
    crate = plan["crate"]
    output = f"/tmp/lib{crate}.rlib" if emit_kind == "link" else f"/tmp/lib{crate}.rmeta"
    command = ["/opt/rust/bin/rustc", *RUST_FLAGS, "--crate-type", "lib", "--crate-name", crate, "--error-format", "short",
               "--emit", emit_kind if emit_kind != "link" else "link", "-o", output, "src/lib.rs"]
    code, messages = run(command)
    return code, messages, output


def compile_rust_program(plan, source, output, library):
    command = ["/opt/rust/bin/rustc", *RUST_FLAGS, "--crate-type", "bin", "-C", f"linker={gcc()}", "--error-format", "short",
               "--extern", f"{plan['crate']}={library}", "-o", output, source]
    return run(command)


def compile_c(sources, output, rename_main):
    objects = []
    for number, source in enumerate(sources):
        obj = f"/tmp/unit{number}.o"
        # Calls: the main() of each program is renamed, so that the driver's main() runs the cases.
        extra = [f"-Dmain=ct_program_main_{number}"] if rename_main else []
        code, messages = run([gcc(), *GCC_FLAGS, *extra, "-c", "-o", obj, source])
        if code != 0:
            return code, messages
        objects.append(obj)
    return run([gcc(), *GCC_FLAGS, "-o", output, *objects, "-lm"])


def check(plan):
    """Type check of the Rust project: the library, then each program against it."""
    code, messages, library = compile_rust_library(plan, "metadata")
    print(messages)
    if code != 0:
        sys.exit(1)
    status = 0
    for program in plan.get("bins", []):
        code, messages = run(["/opt/rust/bin/rustc", *RUST_FLAGS, "--crate-type", "bin", "--error-format", "short", "--emit", "metadata",
                              "--extern", f"{plan['crate']}={library}", "-o", "/tmp/program.rmeta", program])
        print(messages)
        status = status or code
    sys.exit(1 if status else 0)


def failure(language, code, stderr):
    """(name, message) of a case that did not return."""
    text = stderr[-4000:]
    for pattern, message in _FAILURES:
        if re.search(pattern, text):
            return ("UndefinedBehaviour" if language == "c" else "Panic"), message
    if language == "rust" and "panicked at" in text:
        lines = text.split("panicked at", 1)[1].splitlines()
        return "Panic", (lines[1].strip() if len(lines) > 1 else lines[0].strip())[:LIMIT]
    if language == "c":
        match = re.search(r"runtime error: (.*)", text) or re.search(r"ERROR: AddressSanitizer: (\S+)", text)
        if match:
            return "UndefinedBehaviour", match.group(1)[:LIMIT]
    if code is not None and code < 0:
        return "Signal", f"signal {-code}"
    return "Exit", f"exit({code})"


def calls(plan, language):
    cases = plan.get("cases", [])
    if language == "c":
        code, messages = compile_c(["/opt/ct/driver.c", *plan.get("sources", [])], "/tmp/driver", True)
    else:
        code, messages, library = compile_rust_library(plan)
        if code == 0:
            code, messages = compile_rust_program(plan, "/opt/ct/driver.rs", "/tmp/driver", library)
    if code != 0:
        error = {"name": "CompileError", "message": messages[:LIMIT]}
        for case in cases:
            emit(id=case["id"], state="unavailable", error=error)
        return
    for number, case in enumerate(cases):
        if case.get("unavailable"):
            emit(id=case["id"], state="start")
            emit(id=case["id"], state="unavailable", error=case["unavailable"])
            continue
        emit(id=case["id"], state="start")
        try:
            os.remove("/tmp/ct-result")
        except FileNotFoundError:
            pass
        try:
            process = subprocess.run(
                ["/tmp/driver", str(number)], stdin=subprocess.DEVNULL, capture_output=True, timeout=CASE_TIMEOUT, check=False,
                env={**os.environ, **SANITIZERS},
            )
        except subprocess.TimeoutExpired:
            continue  # left "started": the validator reports it as stopped by a limit
        stdout = process.stdout.decode("utf-8", errors="replace")[:LIMIT]
        result = None
        if process.returncode == 0 and os.path.exists("/tmp/ct-result"):
            with open("/tmp/ct-result", encoding="utf-8") as handle:
                result = json.load(handle)
        if result is not None:
            emit(id=case["id"], state="done", stdout=stdout, value=result["value"], args_after=result["args_after"])
            continue
        name, message = failure(language, process.returncode, process.stderr.decode("utf-8", errors="replace"))
        emit(id=case["id"], state="done", stdout=stdout, error={"name": name, "message": message},
             args_after=[{"t": "opaque", "v": "après erreur"} for _ in case.get("args", [])])


def program(language, arguments):
    if language == "c":
        with open("/tmp/unbuffered.c", "w", encoding="utf-8") as handle:
            handle.write(UNBUFFERED)
        code, messages = compile_c([*arguments, "/tmp/unbuffered.c"], "/tmp/program", False)
    else:
        with open("/opt/ct/plan.json", encoding="utf-8") as handle:
            plan = json.load(handle)
        code, messages, library = compile_rust_library(plan)
        if code == 0:
            code, messages = compile_rust_program(plan, arguments[0], "/tmp/program", library)
    if code != 0:
        sys.stderr.write(messages[:LIMIT] + "\n")
        sys.exit(1)
    os.environ.update(SANITIZERS)
    os.execv("/tmp/program", ["/tmp/program"])


def main():
    mode, language = sys.argv[1], sys.argv[2]
    if mode == "program":
        program(language, sys.argv[3:])
        return
    with open("/opt/ct/plan.json", encoding="utf-8") as handle:
        plan = json.load(handle)
    if mode == "check":
        check(plan)
        return
    if mode == "calls":
        calls(plan, language)
    emit(id="", state="end")


if __name__ == "__main__":
    main()
