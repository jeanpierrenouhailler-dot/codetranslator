"""Linux backend: Bubblewrap namespaces, seccomp and a systemd user cgroup. No root, no daemon."""

from __future__ import annotations

import base64
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Iterable
from functools import cached_property
from pathlib import Path
from typing import Any

from engine.diagnostics.errors import SandboxPolicyError

from .policy import ExecutionPolicy
from .runner import BackendStatus, ExecutionRequest, ExecutionResult, SandboxRunner
from .seccomp import build_filter

_SUPERVISOR = Path(__file__).with_name("supervisor.py")
_REPO = Path(__file__).resolve().parents[1]
_UNIT_PREFIX = "codetranslator-sandbox-"
_REQUIRED = ("bwrap", "systemd-run", "systemctl", "unshare")
_ENVIRONMENT = {
    "PATH": "/opt/tools", "HOME": "/tmp", "TMPDIR": "/tmp", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TZ": "UTC",
    "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1",
    "NODE_NO_WARNINGS": "1", "GOMAXPROCS": "2",
}

# Runs inside the sandbox before any use. Every line must come back True.
_SELF_TEST = r'''
import ctypes, json, os, socket, sys
canary, checks = sys.argv[1], {}
def denied(action):
    try:
        action()
    except OSError:
        return True
    return False
status = dict(l.split(":", 1) for l in open("/proc/self/status").read().splitlines() if ":" in l)
checks["host_files_hidden"] = not os.path.exists(canary) and not os.path.exists("/home") and not os.path.exists("/root")
checks["root_read_only"] = denied(lambda: open("/usr/lib/ct", "w")) and denied(lambda: open("/ct", "w"))
checks["network_blocked"] = [n for _, n in socket.if_nameindex()] in ([], ["lo"]) and denied(lambda: socket.create_connection(("1.1.1.1", 53), 1))
checks["unprivileged_user"] = os.getuid() == 65534 and int(status["CapEff"], 16) == 0 and int(status["CapBnd"], 16) == 0
checks["no_new_privileges"] = status["NoNewPrivs"].strip() == "1"
checks["seccomp_active"] = status["Seccomp"].strip() == "2" and ctypes.CDLL(None).unshare(0x10000000) == -1
checks["host_processes_hidden"] = max(int(p) for p in os.listdir("/proc") if p.isdigit()) < 100
try:
    checks["environment_clean"] = canary not in open("/proc/1/environ").read() + json.dumps(dict(os.environ))
except OSError:
    checks["environment_clean"] = False  # process 1 of the sandbox is always readable
json.dump(checks, sys.stdout)
'''


# A small, predictable JVM: one GC thread, client compiler only, no class-data archive to write.
_JVM_OPTIONS = ("-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1", "-XX:CICompilerCount=1", "-Xss4m", "-Xshare:auto")


def _system_jdk() -> tuple[str, str | None] | None:
    """JDK home under /usr/lib/jvm, and the /etc folder its configuration links point to."""
    javac = shutil.which("javac")
    if not javac:
        return None
    home = Path(javac).resolve().parent.parent
    if not home.is_relative_to("/usr/lib/jvm") or not (home / "bin" / "java").is_file():
        return None
    # Only the JDK's own folder (/etc/java-21-openjdk): certificates (/etc/ssl) serve the network, which is cut.
    config = Path("/etc") / f"java-{home.name.split('-')[1]}-openjdk" if home.name.startswith("java-") else None
    return str(home), str(config) if config and config.is_dir() else None


KOTLIN_COMPILER = "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler"
KOTLIN_GUEST = "/opt/kotlinc"
# The jars of the Kotlin compiler, of its standard library, and the guest command line of the compiler.
KOTLIN_JARS = ("lib/kotlin-compiler.jar", "lib/kotlin-stdlib.jar")


def kotlin_home() -> str | None:
    """Folder of the Kotlin compiler (bin/kotlinc, lib/kotlin-compiler.jar): mounted read-only at /opt/kotlinc.

    Found through PATH, CODETRANSLATOR_KOTLIN_HOME, or ~/.local/opt/kotlinc (where the official archive is unpacked
    without administrator rights: a service started outside a shell may not have ~/.local/bin in its PATH)."""
    candidates = []
    if os.environ.get("CODETRANSLATOR_KOTLIN_HOME"):
        candidates.append(Path(os.environ["CODETRANSLATOR_KOTLIN_HOME"]))
    kotlinc = shutil.which("kotlinc")
    if kotlinc:
        candidates.append(Path(kotlinc).resolve().parent.parent)
    candidates += [Path.home() / ".local" / "opt" / "kotlinc", Path("/usr/local/lib/kotlinc"), Path("/opt/kotlinc")]
    for home in candidates:
        if all((home / jar).is_file() for jar in KOTLIN_JARS) and (home / "bin" / "kotlinc").is_file():
            return str(home.resolve())
    return None


def _system_gxx(name: str = "g++") -> tuple[str, dict[str, str]] | None:
    """g++ (or gcc) and what it starts: cc1plus or cc1 and collect2 (libexec), the assembler and the linker, the headers.

    The driver keeps its own path, from which it finds its programs; `as` and `ld` are found through PATH.
    """
    driver = shutil.which(name)
    if not driver:
        return None
    real = Path(driver).resolve()
    assembler, linker = shutil.which("as"), shutil.which("ld")
    if not real.is_relative_to("/usr/bin") or not assembler or not linker:
        return None
    mounts = {str(real): str(real), str(Path(assembler).resolve()): "/opt/tools/as", str(Path(linker).resolve()): "/opt/tools/ld"}
    for folder in ("/usr/include", "/usr/libexec/gcc"):
        if os.path.isdir(folder):
            mounts[folder] = folder
    return str(real), mounts


def _rust_toolchain() -> str | None:
    """Folder of the Rust toolchain (bin/rustc, lib/rustlib): mounted read-only at /opt/rust.

    rustup installs it in the home folder, which the sandbox hides: only this folder is shown.
    """
    rustc = shutil.which("rustc")
    if not rustc:
        return None
    try:
        sysroot = subprocess.run(
            [rustc, "--print", "sysroot"], capture_output=True, text=True, timeout=30, check=False, stdin=subprocess.DEVNULL,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    root = Path(sysroot)
    if not sysroot or not (root / "bin" / "rustc").is_file() or not (root / "lib" / "rustlib").is_dir():
        return None
    return str(root.resolve())


def _system_python() -> tuple[str, dict[str, str]] | None:
    """Interpreter visible in the sandbox; a home-installed one is mounted alone."""
    for candidate in ("/usr/bin/python3", "/usr/local/bin/python3"):
        path = Path(candidate).resolve()
        if path.is_file() and path.is_relative_to("/usr"):
            return str(path), {}
    return None


def _system_perl() -> str | None:
    """The Perl interpreter of the system (perl-base): under /usr, with its standard library under /usr/lib and /usr/share."""
    for candidate in ("/usr/bin/perl", "/usr/local/bin/perl"):
        path = Path(candidate).resolve()
        if path.is_file() and path.is_relative_to("/usr"):
            return str(path)
    return None


def _system_php() -> str | None:
    """The PHP interpreter of the system (php-cli): under /usr, run with -n (no php.ini, no extension module loaded)."""
    for candidate in ("/usr/bin/php", "/usr/local/bin/php"):
        path = Path(candidate).resolve()
        if path.is_file() and path.is_relative_to("/usr"):
            return str(path)
    return None


def _system_dotnet() -> str | None:
    """The .NET SDK installed by the system (package dotnet-sdk): /usr/share/dotnet, with csc (Roslyn) and the reference
    assemblies. A copy in the home folder (dotnet-install.sh) is not used: the sandbox hides the home folder."""
    root = Path("/usr/share/dotnet")
    if (root / "dotnet").is_file() and any(root.glob("sdk/*/Roslyn/bincore/csc.dll")) and any(root.glob("packs/Microsoft.NETCore.App.Ref/*")):
        return str(root)
    return None


def _system_r() -> str | None:
    """R (r-base-core): its executable under /usr/lib/R, started without the shell script of Rscript (/bin/sh is not in the
    sandbox). Base packages under /usr/lib/R/library (already visible), the shared files under /usr/share/R."""
    executable = Path("/usr/lib/R/bin/exec/R")
    if executable.is_file() and (Path("/usr/lib/R/library/base").is_dir()) and Path("/usr/share/R").is_dir():
        return str(executable)
    return None


# Starts R as Rscript does (R --no-echo --no-restore --file=x --args …), with --vanilla, R's own variables and the
# locale of the comparison: C.UTF-8 for the characters, LC_COLLATE=C (strings sorted by code point, as the translation),
# LANGUAGE=en (R's messages in English, whatever the language of the machine).
_R_LAUNCHER = (
    "import os, sys\n"
    "env = {k: v for k, v in os.environ.items() if k != 'LC_ALL'}\n"
    "env.update(LANG='C.UTF-8', LC_COLLATE='C', LANGUAGE='en', R_HOME='/usr/lib/R', R_SHARE_DIR='/usr/share/R/share',\n"
    "           LD_LIBRARY_PATH='/opt/tools/rlib',\n"
    "           R_INCLUDE_DIR='/usr/share/R/include', R_DOC_DIR='/usr/share/R/doc')\n"
    "args = sys.argv[1:]\n"
    "command = ['R', '--version'] if args[:1] == ['--version'] else ['R', '--vanilla', '--no-echo', '--no-restore', '--file=' + args[0], '--args', *args[1:]]\n"
    "os.execve('/usr/lib/R/bin/exec/R', command, env)\n"
)


def _system_octave() -> str | None:
    """GNU Octave (paquet octave): octave-cli, its libraries under /usr/lib (already visible), its m-files under
    /usr/share/octave."""
    executable = Path("/usr/bin/octave-cli")
    if executable.is_file() and Path("/usr/share/octave").is_dir() and Path("/usr/lib/x86_64-linux-gnu/octave").is_dir():
        return str(executable.resolve())
    return None


# Starts octave-cli without any startup file (--norc: neither ~/.octaverc nor the site's octaverc), its history or
# its init path changed, with the chosen BLAS and LAPACK (see the mounts) and its home under /usr.
_OCTAVE_LAUNCHER = (
    "import os, sys\n"
    "env = dict(os.environ, OCTAVE_HOME='/usr', LD_LIBRARY_PATH='/opt/tools/octlib')\n"
    "args = sys.argv[1:]\n"
    "command = ['octave-cli', '--version'] if args[:1] == ['--version'] else ['octave-cli', '--norc', '--quiet', '--no-history', *args]\n"
    "os.execve('/opt/tools/octave-cli', command, env)\n"
)


def _system_ruby() -> str | None:
    """The Ruby interpreter of the system: under /usr, with its library (libruby) and standard library."""
    for candidate in ("/usr/bin/ruby", "/usr/local/bin/ruby"):
        path = Path(candidate).resolve()
        if path.is_file() and path.is_relative_to("/usr"):
            return str(path)
    return None


class BubblewrapRunner(SandboxRunner):
    name = "bubblewrap"

    def __init__(self) -> None:
        self._status: BackendStatus | None = None

    # -- tools --------------------------------------------------------------------
    @cached_property
    def tools(self) -> dict[str, tuple[list[str], dict[str, str]]]:
        """Command prefix and mounts of each tool. Only these programs can be started."""
        found: dict[str, tuple[list[str], dict[str, str]]] = {}
        python = _system_python()
        if python:
            # -E -s: no environment override, no user packages.
            found["python"] = (["/opt/tools/python3", "-E", "-s", "-B"], {python[0]: "/opt/tools/python3"})
        node = shutil.which("node")
        if node:
            found["node"] = (["/opt/tools/node"], {str(Path(node).resolve()): "/opt/tools/node"})
        jdk = _system_jdk()
        if jdk:
            # The JDK is under /usr/lib (already visible); Debian links part of its configuration into /etc.
            home, config = jdk
            mounts = {config: config} if config else {}
            found["java"] = ([f"{home}/bin/java", *_JVM_OPTIONS, "-Xmx256m"], mounts)
            found["javac"] = ([f"{home}/bin/javac", *(f"-J{o}" for o in _JVM_OPTIONS), "-J-Xmx768m"], mounts)
            kotlin = kotlin_home()
            if kotlin:
                # kotlinc is a Java program: the JVM of the system runs the compiler of the mounted folder.
                classpath = ":".join(f"{KOTLIN_GUEST}/{jar}" for jar in KOTLIN_JARS)
                found["kotlinc"] = ([f"{home}/bin/java", *_JVM_OPTIONS, "-Xmx768m", f"-Dkotlin.home={KOTLIN_GUEST}",
                                     "-Djava.awt.headless=true", "-cp", classpath, KOTLIN_COMPILER], {**mounts, kotlin: KOTLIN_GUEST})
                # The harness compiles the Kotlin files in memory with the same compiler, then runs them.
                found["kotlin"] = ([f"{home}/bin/java", *_JVM_OPTIONS, "-Xmx512m", f"-Dkotlin.home={KOTLIN_GUEST}",
                                    "-cp", classpath], {**mounts, kotlin: KOTLIN_GUEST})
        gxx = _system_gxx()
        if gxx:
            found["g++"] = ([gxx[0]], gxx[1])
            if python:
                # Compile, then run the program, in the same sandbox: /opt/ct/cxx.py drives both.
                found["c++"] = (["/opt/tools/python3", "-E", "-s", "-B", "/opt/ct/cxx.py"], {python[0]: "/opt/tools/python3", **gxx[1]})
        gcc = _system_gxx("gcc")
        if gcc:
            found["gcc"] = ([gcc[0]], gcc[1])
            rust = _rust_toolchain()
            if rust:
                # rustc links through gcc (-C linker): the toolchain and gcc are both mounted.
                found["rustc"] = (["/opt/rust/bin/rustc"], {rust: "/opt/rust", **gcc[1]})
            if python:
                # Compile, then run each case or the program, in the same sandbox: /opt/ct/native.py drives both.
                mounts = {python[0]: "/opt/tools/python3", **gcc[1], **(gxx[1] if gxx else {}), **({rust: "/opt/rust"} if rust else {})}
                found["native"] = (["/opt/tools/python3", "-E", "-s", "-B", "/opt/ct/native.py"], mounts)
        ruby = _system_ruby()
        if ruby:
            # --disable-gems: no gem is loaded; libruby and the standard library are under /usr/lib (already visible).
            found["ruby"] = (["/opt/tools/ruby", "--disable-gems"], {ruby: "/opt/tools/ruby"})
        perl = _system_perl()
        if perl:
            # Core modules: /usr/lib (already visible) and /usr/share/perl/<version>. /usr/share/perl5 (modules of Debian
            # packages) and /etc/perl are not mounted: results must not depend on what the host installed.
            core = {str(p): str(p) for p in Path("/usr/share/perl").glob("5.*") if p.is_dir()}
            found["perl"] = (["/opt/tools/perl"], {perl: "/opt/tools/perl", **core})
        php = _system_php()
        if php:
            # -n: no php.ini (/etc/php is not mounted) and only the extensions built into the interpreter, the same on every
            # machine. Warnings go to stderr, as with the php-cli of Debian (display_errors off, log_errors on).
            found["php"] = (["/opt/tools/php", "-n", "-d", "display_errors=0", "-d", "log_errors=1", "-d", "error_reporting=32767"],
                            {php: "/opt/tools/php"})
        r = _system_r()
        if r and python:
            # Rscript is a shell script's client: a short Python program starts R's executable instead (see _R_LAUNCHER).
            mounts = {python[0]: "/opt/tools/python3", "/usr/share/R": "/usr/share/R"}
            if os.path.isdir("/etc/R"):
                mounts["/etc/R"] = "/etc/R"  # R_HOME/etc/Renviron, read at every start
            # R runs a few commands through /bin/sh: Sys.which() (/usr/bin/which) when utils is loaded, rm for its temporary
            # folder at exit. Only these are mounted, so that R starts as on the host.
            for host, guest in (("/bin/sh", "/bin/sh"), ("/usr/bin/which", "/usr/bin/which"), ("/usr/bin/rm", "/opt/tools/rm")):
                if os.path.exists(host):
                    mounts[str(Path(host).resolve())] = guest
            # BLAS and LAPACK are chosen by Debian's alternatives (/etc/alternatives is not mounted): the chosen
            # libraries are mounted under /opt/tools/rlib, which the launcher puts in LD_LIBRARY_PATH.
            for library in ("libblas.so.3", "liblapack.so.3"):
                for folder in ("/usr/lib/x86_64-linux-gnu", "/lib/x86_64-linux-gnu"):
                    chosen = Path(folder, library)
                    if chosen.exists():
                        mounts[str(chosen.resolve())] = f"/opt/tools/rlib/{library}"
                        break
            found["rscript"] = (["/opt/tools/python3", "-E", "-s", "-B", "-c", _R_LAUNCHER], mounts)
        octave = _system_octave()
        if octave and python:
            mounts = {python[0]: "/opt/tools/python3", octave: "/opt/tools/octave-cli", "/usr/share/octave": "/usr/share/octave"}
            for library in ("libblas.so.3", "liblapack.so.3"):  # chosen by Debian's alternatives, as for R
                for folder in ("/usr/lib/x86_64-linux-gnu", "/lib/x86_64-linux-gnu"):
                    chosen = Path(folder, library)
                    if chosen.exists():
                        mounts[str(chosen.resolve())] = f"/opt/tools/octlib/{library}"
                        break
            found["octave"] = (["/opt/tools/python3", "-E", "-s", "-B", "-c", _OCTAVE_LAUNCHER], mounts)
        dotnet = _system_dotnet()
        if dotnet and python:
            # The .NET SDK of the system (csc and the runtime), at its own path: csharp.py compiles, then runs, in one run.
            found["csharp"] = (["/opt/tools/python3", "-E", "-s", "-B", "/opt/ct/csharp.py"],
                               {python[0]: "/opt/tools/python3", dotnet: dotnet})
        compilers = sorted((_REPO / "node_modules" / "@typescript").glob("typescript-linux-x64/lib/tsc"))
        if compilers:
            found["tsc"] = (["/opt/tsc/tsc"], {str(compilers[0].resolve().parent): "/opt/tsc"})
        return found

    def tool_versions(self, only: Iterable[str] | None = None) -> dict[str, str]:
        versions = {}
        tools = (("python", "-VV"), ("node", "--version"), ("tsc", "--version"), ("java", "--version"), ("g++", "--version"),
                 ("gcc", "--version"), ("rustc", "--version"), ("ruby", "--version"), ("kotlinc", "-version"),
                 ("perl", "--version"), ("php", "--version"), ("rscript", "--version"), ("octave", "--version"),
                 ("csharp", "--version"))
        wanted = set(only) if only is not None else None
        for tool, flag in tools:
            if tool in self.tools and (wanted is None or tool in wanted):
                with tempfile.TemporaryDirectory() as empty:
                    # csharp: the launcher of the C# side (engine/conformance/harness/csharp.py) gives the version of .NET.
                    support = {"csharp.py": (_REPO / "engine" / "conformance" / "harness" / "csharp.py").read_text(encoding="utf-8")} \
                        if tool == "csharp" else {}
                    result = self._run(ExecutionRequest(tool, empty, flag, ExecutionPolicy(max_memory_mb=512, max_processes=128), (), "", support))
                text = result.stdout.strip() or result.stderr.strip()  # kotlinc -version writes on stderr
                versions[tool] = (text.splitlines() or [""])[0] if result.exit_code == 0 else "indisponible"
        return versions

    # -- availability -----------------------------------------------------------------
    @property
    def is_isolation_available(self) -> bool:
        return self.status().available

    def status(self) -> BackendStatus:
        if self._status is None:
            self._status = self._probe()
        return self._status

    def _probe(self) -> BackendStatus:
        def no(reason: str, detected: bool = False, checks: tuple[dict[str, Any], ...] = ()) -> BackendStatus:
            return BackendStatus(self.name, False, reason, detected, True, checks)

        if sys.platform != "linux":
            return no(f"Bubblewrap n'existe que sous Linux ; cette machine utilise {platform.system()}.")
        if platform.machine() != "x86_64":
            return no(f"Filtre seccomp non disponible pour l'architecture {platform.machine()}.")
        missing = [tool for tool in _REQUIRED if shutil.which(tool) is None]
        if missing:
            return no(f"Programme(s) absent(s) : {', '.join(missing)}.", "bwrap" not in missing)
        if "python" not in self.tools:
            return no("Aucun Python système dans /usr.", True)
        with tempfile.TemporaryDirectory(prefix="ct-canary-") as folder:
            canary = Path(folder) / "canary"
            canary.write_text("secret")
            with tempfile.TemporaryDirectory() as empty:
                os.environ["CT_SANDBOX_CANARY"] = str(canary)  # must not reach the guest
                try:
                    result = self._run(
                        ExecutionRequest(
                            "python", empty, "/opt/ct/selftest.py", ExecutionPolicy(name="self-test"), (str(canary),),
                            support_files={"selftest.py": _SELF_TEST},
                        )
                    )
                finally:
                    del os.environ["CT_SANDBOX_CANARY"]
        if result.status != "completed" or result.exit_code != 0:
            return no(f"L'auto-test a échoué : {(result.message or result.stderr).strip()[-300:]}", True)
        checks = tuple({"name": k, "passed": v is True} for k, v in json.loads(result.stdout).items())
        checks += ({"name": "kernel_limits_applied", "passed": bool(result.effective_limits)},)
        failed = [c["name"] for c in checks if not c["passed"]]
        if failed:
            return no(f"Isolation incomplète : {', '.join(failed)}.", True, checks)
        version = subprocess.run(["bwrap", "--version"], capture_output=True, text=True, check=False).stdout.strip()
        return BackendStatus(
            self.name, True, "Auto-test d'isolation réussi sur cette machine.", True, True, checks,
            {"version": version, "kernel": platform.release(), "platform": platform.platform(), "tools": sorted(self.tools)},
        )

    # -- execution ----------------------------------------------------------------------
    def execute(self, request: ExecutionRequest, should_cancel: Callable[[], bool] | None = None) -> ExecutionResult:
        request.policy.validate()
        status = self.status()
        if not status.available:
            raise SandboxPolicyError(f"Exécution refusée : {status.reason}")
        return self._run(request, should_cancel)

    def _run(self, request: ExecutionRequest, should_cancel: Callable[[], bool] | None = None) -> ExecutionResult:
        policy = request.policy
        policy.validate()
        if request.language_id not in self.tools:
            raise SandboxPolicyError(f"Outil '{request.language_id}' absent : exécution refusée.")
        prefix, mounts = self.tools[request.language_id]
        workspace = Path(request.workspace_dir).resolve()
        if not workspace.is_dir():
            raise SandboxPolicyError("Répertoire de travail introuvable.")
        libraries = [p for p in ("/usr/lib", "/usr/lib64", "/usr/share/nodejs", "/usr/share/zoneinfo") if os.path.isdir(p)]
        spec = {
            "bwrap": shutil.which("bwrap"), "argv": [*prefix, request.entrypoint, *request.args], "stdin": request.stdin,
            "workspace_dir": str(workspace), "support_files": request.support_files, "environment": _ENVIRONMENT,
            "system_paths": libraries,
            "system_links": {p: f"usr{p}" for p in ("/lib", "/lib64") if f"/usr{p}" in libraries},
            # Packages installed on the host would make results depend on the machine.
            "hidden_paths": [p for p in ("/usr/lib/python3/dist-packages", "/usr/lib/R/site-library") if os.path.isdir(p)],
            "tool_mounts": mounts, "policy": policy.to_dict(),
            "seccomp": base64.b64encode(build_filter()).decode(),
        }
        unit = f"{_UNIT_PREFIX}{uuid.uuid4().hex}.scope"
        # RuntimeMaxSec is enforced by systemd even if this process and the supervisor are stuck.
        properties = {
            "MemoryMax": f"{policy.max_memory_mb}M", "MemorySwapMax": "0", "TasksMax": str(policy.max_processes),
            "CPUQuota": f"{policy.cpu_quota_percent}%", "RuntimeMaxSec": str(int(policy.timeout_seconds) + 15),
            "OOMPolicy": "continue",
        }
        command = ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={unit}"]
        for key, value in properties.items():
            command += ["-p", f"{key}={value}"]
        command += [
            "--", shutil.which("unshare") or "unshare", "--user", "--map-root-user", "--mount", "--propagation", "private", "--",
            sys.executable, "-I", "-S", str(_SUPERVISOR),
        ]
        environment = {
            "PATH": "/usr/bin:/bin",
            **{k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if k in os.environ},
        }
        process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment, cwd="/",
            start_new_session=True,
        )
        data: bytes | None = json.dumps(spec).encode()
        deadline = time.monotonic() + policy.timeout_seconds + 10
        interrupted = None
        try:
            while True:
                try:
                    stdout, stderr = process.communicate(data, timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    data = None
                if should_cancel and should_cancel():
                    interrupted = ("cancelled", "Exécution annulée.")
                elif time.monotonic() > deadline:
                    interrupted = ("timeout", "Le superviseur ne répondait plus : il a été arrêté.")
                if interrupted:
                    self.kill(unit)
                    process.kill()
                    stdout, stderr = process.communicate()
                    break
        except BaseException:
            self.kill(unit)
            process.kill()
            process.communicate()
            raise
        if interrupted:
            return ExecutionResult(interrupted[0], None, "", "", interrupted[0] == "timeout", self.name, interrupted[1])
        try:
            raw = json.loads(stdout)
        except ValueError:
            detail = stderr.decode(errors="replace").strip()[-400:]
            return ExecutionResult("error", None, "", "", False, self.name, f"Superviseur interrompu. {detail}".strip())
        return ExecutionResult(
            status=raw["status"], exit_code=raw.get("exit_code"), stdout=raw.get("stdout", ""), stderr=raw.get("stderr", ""),
            timed_out=raw["status"] == "timeout", isolation_backend=self.name, message=raw.get("message", ""),
            duration_ms=raw.get("duration_ms", 0), cpu_ms=raw.get("cpu_ms", 0), memory_peak_bytes=raw.get("memory_peak_bytes"),
            limits_hit=tuple(raw.get("limits_hit", ())), effective_limits=raw.get("effective_limits", {}),
            file_changes=raw.get("file_changes", {}), output_file=raw.get("output_file", ""),
        )

    @staticmethod
    def kill(unit: str) -> None:
        """Kill every process of the run's cgroup."""
        if re.fullmatch(rf"{_UNIT_PREFIX}[0-9a-f]{{32}}\.scope", unit):
            subprocess.run(["systemctl", "--user", "kill", "--signal=KILL", unit], capture_output=True, check=False, timeout=10)
