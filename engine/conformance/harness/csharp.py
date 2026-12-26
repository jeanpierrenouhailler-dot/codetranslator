"""Guest program (C# side): compiles with csc (Roslyn), then runs with the .NET runtime, in the same sandbox run.

Usage: csharp.py --version
       csharp.py check                   compiles the .cs files of /work (nothing is run); errors on stdout
       csharp.py calls|tests             compiles the project, then /opt/ct/harness.cs, which runs the plan
       csharp.py program CLASS           compiles the project with CLASS.Main as entry point, then runs it
The plan is /opt/ct/plan.json; events are written to /out/result by harness.cs, one per line. The program mode
replaces this process with the program: its output and exit code are its own (an unhandled exception aborts .NET:
exit code 134).

.NET runs without telemetry, in the invariant culture (the comparison does not depend on the machine's language),
and with its messages in English. Every compiled file goes to /tmp: the project folder is left as it was.
"""

import glob
import json
import os
import re
import subprocess
import sys

ROOT = "/usr/share/dotnet"
OUT = "/tmp/ct-csharp"
ENVIRONMENT = {
    "DOTNET_ROOT": ROOT, "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_CLI_UI_LANGUAGE": "en",
    "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1", "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1", "DOTNET_gcServer": "0",
    "DOTNET_GCHeapCount": "1", "DOTNET_TieredCompilation": "1",
}
# Compiler messages: no logo, no warning (a warning is not a failure), full paths left as written (relative to /work).
CSC_OPTIONS = ["-nologo", "-langversion:latest", "-warn:0", "-nullable:disable", "-optimize-", "-deterministic", "-utf8output"]


def _latest(pattern):
    found = sorted(glob.glob(pattern), key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p)])
    return found[-1] if found else None


def compiler():
    return _latest(f"{ROOT}/sdk/*/Roslyn/bincore/csc.dll")


def references():
    folder = _latest(f"{ROOT}/packs/Microsoft.NETCore.App.Ref/*/ref/net*")
    return sorted(glob.glob(f"{folder}/*.dll")) if folder else []


def runtime_version():
    path = _latest(f"{ROOT}/shared/Microsoft.NETCore.App/*")
    return os.path.basename(path) if path else "0.0.0"


def environment():
    return {**os.environ, **ENVIRONMENT}


def sources():
    found = []
    for folder, dirs, files in os.walk("."):
        dirs[:] = sorted(d for d in dirs if d not in ("bin", "obj", "node_modules"))
        found += [os.path.join(folder, f)[2:] for f in sorted(files) if f.endswith(".cs")]
    return sorted(found)


def csc(files, output, kind, main=None):
    """Compile `files` into `output` (kind exe or library); return (exit code, messages)."""
    command = [f"{ROOT}/dotnet", compiler(), *CSC_OPTIONS, f"-t:{kind}", f"-out:{output}",
               *(f"-r:{r}" for r in references()), *([f"-main:{main}"] if main else []), *files]
    process = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                             env=environment(), check=False)
    return process.returncode, (process.stdout + process.stderr).strip()


def _top_level(files):
    """Whether a file has top-level statements: a statement outside any type (a rough reading, enough to choose
    between two ways of compiling; csc decides)."""
    starts = ("namespace", "using", "public", "internal", "static", "class", "sealed", "abstract", "partial", "record",
              "struct", "interface", "enum", "[", "//", "/*", "*", "}", "{", "#")
    for path in files:
        with open(path, encoding="utf-8", errors="replace") as source:
            for line in source:
                text = line.strip()
                if text and not text.startswith(starts):
                    return True
                if text.startswith(("namespace", "public", "internal", "static class", "class")):
                    break
    return False


def compile_project(output, main=None):
    """The project as a library; as a program when it has top-level statements (C# accepts them only there) or
    when an entry point is named. Return (exit code, messages)."""
    files = sources()
    if main:
        code, messages = csc(files, output, "exe", main)
        # Top-level statements are the entry point (their class, Program, has no Main C# can name): csc refuses /main.
        if code != 0 and ("CS8804" in messages or "CS1558" in messages) and _top_level(files):
            code, messages = csc(files, output, "exe")
        return code, messages
    code, messages = csc(files, output, "library")
    if "CS8805" in messages:  # top-level statements need an executable
        code, messages = csc(files, output, "exe")
    return code, messages


def runtime_config(dll):
    version = runtime_version()
    config = {"runtimeOptions": {"tfm": "net" + ".".join(version.split(".")[:2]),
                                 "framework": {"name": "Microsoft.NETCore.App", "version": version},
                                 "configProperties": {"System.Globalization.Invariant": True,
                                                      "System.GC.Concurrent": False}}}
    with open(dll.removesuffix(".dll") + ".runtimeconfig.json", "w", encoding="utf-8") as out:
        json.dump(config, out)


def emit(**event):
    with open("/out/result", "a", encoding="utf-8", errors="backslashreplace") as out:
        out.write(json.dumps(event) + "\n")


def unavailable(mode, message):
    """Every case or module of the plan: impossible to load (the project does not compile)."""
    with open("/opt/ct/plan.json", encoding="utf-8") as plan_file:
        plan = json.load(plan_file)
    error = {"name": "CompileError", "message": message[:10_000]}
    for item in plan.get("cases" if mode == "calls" else "modules", []):
        emit(id=item.get("id", item.get("key")), state="unavailable", error=error)
    emit(id="", state="end")


def main():
    mode = sys.argv[1]
    os.makedirs(OUT, exist_ok=True)
    if mode == "--version":
        print(f".NET {runtime_version()} (csc {os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(compiler() or '/x/x/x/x'))))})")
        return 0
    if mode == "check":
        code, messages = compile_project(f"{OUT}/check.dll")
        print(messages)
        return 0 if code == 0 else 1
    if mode == "program":
        program = f"{OUT}/program.dll"
        code, messages = compile_project(program, sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else None)
        if code != 0:
            print(messages, file=sys.stderr)
            return 1
        runtime_config(program)
        sys.stdout.flush()
        os.execve(f"{ROOT}/dotnet", ["dotnet", program], environment())
    project = f"{OUT}/project.dll"
    code, messages = compile_project(project)
    if code != 0:
        unavailable(mode, messages)
        return 0
    harness = f"{OUT}/harness.dll"
    code, messages = csc(["/opt/ct/harness.cs"], harness, "exe")
    if code != 0:
        unavailable(mode, "Harnais C# non compilable : " + messages)
        return 0
    runtime_config(harness)
    sys.stdout.flush()
    os.execve(f"{ROOT}/dotnet", ["dotnet", harness, mode, project], environment())
    return 0


if __name__ == "__main__":
    sys.exit(main())
