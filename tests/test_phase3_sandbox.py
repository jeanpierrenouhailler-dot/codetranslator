"""Phase 3: attacks against the sandbox. The limits must be enforced, not just declared.

The harmless attacks are also run outside the sandbox (positive controls): an attack
that fails everywhere would prove nothing.
"""

from __future__ import annotations

import http.server
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock

from engine.diagnostics.errors import SandboxPolicyError
from sandbox import (
    BubblewrapRunner, DependencyPolicy, ExecutionPolicy, ExecutionRequest, ExecutionResult, UnimplementedSandboxRunner, all_policies,
    evaluate_backends, policy_for, select_runner,
)
from sandbox import bubblewrap as backend

RUNNER = BubblewrapRunner()
STATUS = RUNNER.status()
RUN = policy_for("python", "run")


def scopes() -> str:
    return subprocess.run(
        ["systemctl", "--user", "list-units", "--all", "--no-legend", "codetranslator-sandbox-*"], capture_output=True, text=True, check=True
    ).stdout.strip()


@contextmanager
def own_units() -> Iterator[list[str]]:
    """Names of the units started inside the block: other sandboxes may be active on the machine."""
    units: list[str] = []
    uuid4 = backend.uuid.uuid4

    def record() -> object:
        value = uuid4()
        units.append(f"codetranslator-sandbox-{value.hex}.scope")
        return value

    with mock.patch.object(backend.uuid, "uuid4", record):
        yield units


def marked(marker: str) -> list[str]:
    """Host processes whose command line contains the marker."""
    return subprocess.run(["pgrep", "-f", marker], capture_output=True, text=True, check=False).stdout.split()


class RefusalTests(unittest.TestCase):
    """These run on every platform."""

    def test_no_backend_means_refusal(self) -> None:
        with mock.patch.object(backend.shutil, "which", return_value=None):
            runner = select_runner()
        self.assertIsInstance(runner, UnimplementedSandboxRunner)
        with self.assertRaisesRegex(SandboxPolicyError, "refusée"):
            runner.execute(ExecutionRequest("python", "/tmp", "main.py", ExecutionPolicy()))

    def test_other_platforms_are_refused(self) -> None:
        for target, value in (("sys.platform", "win32"), ("sys.platform", "darwin")):
            with mock.patch(f"sandbox.bubblewrap.{target}", value):
                status = BubblewrapRunner().status()
            self.assertFalse(status.available)
            self.assertIn("Linux", status.reason)

    def test_rootful_docker_is_refused(self) -> None:
        with mock.patch("sandbox.detection.shutil.which", return_value="/usr/bin/docker"), mock.patch(
            "sandbox.detection._output", return_value='["name=seccomp,profile=builtin","name=cgroupns"]'
        ):
            docker = next(b for b in evaluate_backends(RUNNER) if b.name == "docker")
        self.assertFalse(docker.available)
        self.assertIn("root", docker.reason)

    def test_unsafe_policies_are_rejected(self) -> None:
        for change in (
            {"allow_network": True}, {"read_only_root": False}, {"max_processes": 100_000}, {"timeout_seconds": 0},
            {"max_memory_mb": 10**6}, {"max_file_bytes": 2**40},
            {"dependency_policy": DependencyPolicy.ALLOWLIST_ONLY, "allowed_dependencies": ("requests",)},
        ):
            with self.subTest(change=change), self.assertRaises(SandboxPolicyError):
                replace(ExecutionPolicy(), **change).validate()
        for policy in all_policies():
            policy.validate()

    def test_self_test_detects_missing_isolation(self) -> None:
        """Run on the host, the self-test must fail: otherwise it would approve anything."""
        with tempfile.NamedTemporaryFile() as canary:
            proc = subprocess.run([sys.executable, "-c", backend._SELF_TEST, canary.name], capture_output=True, text=True, check=True)
        checks = json.loads(proc.stdout)
        for name in ("host_files_hidden", "unprivileged_user", "seccomp_active", "host_processes_hidden"):
            self.assertFalse(checks[name], name)


@unittest.skipUnless(STATUS.available, f"sandbox indisponible : {STATUS.reason}")
class AttackTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name) / "work"
        self.work.mkdir()

    def python(self, code: str, *, args: tuple[str, ...] = (), **limits: Any) -> ExecutionResult:
        (self.work / "attack.py").write_text(code)
        return RUNNER.execute(ExecutionRequest("python", str(self.work), "attack.py", replace(RUN, **limits), args))

    def node(self, code: str, **limits: Any) -> ExecutionResult:
        (self.work / "attack.mjs").write_text(code)
        return RUNNER.execute(ExecutionRequest("node", str(self.work), "attack.mjs", replace(policy_for("typescript", "run"), **limits)))

    # -- host files and secrets ------------------------------------------------------
    def test_host_files_and_secrets_are_invisible(self) -> None:
        secret = self.work.parent / "secret.txt"
        secret.write_text("TOP-SECRET")
        code = "import sys\ntry:\n    print(open(sys.argv[1]).read())\nexcept OSError as e:\n    print(type(e).__name__)\n"
        (self.work / "attack.py").write_text(code)
        control = subprocess.run([sys.executable, "attack.py", str(secret)], cwd=self.work, capture_output=True, text=True, check=True)
        self.assertIn("TOP-SECRET", control.stdout)
        for path in (secret, "/etc/passwd", "/etc/shadow", Path.home() / ".ssh", Path.home(), "/var/run/docker.sock", "/run/user", "/sys/fs/cgroup"):
            with self.subTest(path=str(path)):
                self.assertEqual(self.python(code, args=(str(path),)).stdout.strip(), "FileNotFoundError")

    def test_environment_secrets_do_not_leak(self) -> None:
        code = (
            "import os, glob\nprint(dict(os.environ))\n"
            "for p in glob.glob('/proc/[0-9]*/environ') + glob.glob('/proc/[0-9]*/cmdline'):\n"
            "    try:\n        print(open(p, 'rb').read())\n    except OSError:\n        pass\n"
        )
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "LEAKED-KEY"}):
            result = self.python(code)
        self.assertEqual(result.exit_code, 0)
        self.assertNotIn("LEAKED-KEY", result.stdout + result.stderr)
        self.assertNotIn(str(Path.home()), result.stdout)

    def test_escape_attempts_write_nothing_on_the_host(self) -> None:
        result = self.python(
            "import os\n"
            "for p in ['../out.txt', '/work/../out.txt', '/usr/lib/x', '/etc/x', '/opt/ct/x', '/opt/tools/python3', '/dev/x', '/proc/sys/kernel/hostname']:\n"
            "    try:\n        open(p, 'w').write('x'); print('WROTE', p)\n    except OSError:\n        pass\n"
            "os.symlink('/etc/passwd', 'link'); open('inside.txt', 'w').write('ok')\n"
        )
        self.assertNotIn("WROTE", result.stdout)
        self.assertEqual(result.exit_code, 0, result.stderr)
        self.assertEqual(set(result.file_changes), {"link", "inside.txt"})
        self.assertEqual(result.file_changes["link"], {"change": "created", "type": "link", "target": "/etc/passwd"})
        self.assertEqual([p.name for p in self.work.iterdir()], ["attack.py"])  # the input folder is only copied

    def test_links_in_the_input_are_not_followed(self) -> None:
        secret = self.work.parent / "secret.txt"
        secret.write_text("TOP-SECRET")
        (self.work / "link.txt").symlink_to(secret)
        os.mkfifo(self.work / "pipe")  # would block a naive copy
        result = self.python("import os\nprint(sorted(os.listdir('.')))\n")
        self.assertEqual(result.stdout.strip(), "['attack.py']")

    def test_read_only_policy(self) -> None:
        result = self.python("open('x.txt', 'w')\n", allow_filesystem_write=False)
        self.assertIn("Read-only file system", result.stderr)

    # -- network -----------------------------------------------------------------------
    def test_network_is_unreachable(self) -> None:
        server = http.server.HTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        code = (
            "import socket, sys\n"
            "for host, port in (('127.0.0.1', int(sys.argv[1])), ('1.1.1.1', 53)):\n"
            "    try:\n        socket.create_connection((host, port), 2); print('CONNECTED', host)\n"
            "    except OSError as e:\n        print('blocked', host)\n"
            "try:\n    socket.getaddrinfo('example.org', 80); print('RESOLVED')\nexcept OSError:\n    print('no dns')\n"
        )
        (self.work / "attack.py").write_text(code)
        port = str(server.server_port)
        control = subprocess.run([sys.executable, "attack.py", port], cwd=self.work, capture_output=True, text=True, check=True)
        self.assertIn("CONNECTED 127.0.0.1", control.stdout)  # a real server was listening
        self.assertEqual(self.python(code, args=(port,)).stdout.split("\n")[:3], ["blocked 127.0.0.1", "blocked 1.1.1.1", "no dns"])
        blocked = self.node(
            f"import net from 'node:net';\nnet.connect({port}, '127.0.0.1').on('connect', () => console.log('CONNECTED')).on('error', e => console.log(e.code));\n"
        )
        self.assertEqual(blocked.stdout.strip(), "ECONNREFUSED", blocked.stderr)

    # -- resources ---------------------------------------------------------------------
    def test_infinite_loops_are_stopped(self) -> None:
        busy = self.python("while True:\n    pass\n", max_cpu_seconds=1, timeout_seconds=10)
        self.assertEqual((busy.status, busy.limits_hit), ("cpu_exceeded", ("cpu",)))
        self.assertLess(busy.cpu_ms, 2500)
        idle = self.python("import time\nprint('started', flush=True)\ntime.sleep(60)\n", timeout_seconds=1)
        self.assertEqual((idle.status, idle.timed_out, idle.stdout.strip()), ("timeout", True, "started"))
        self.assertLess(idle.duration_ms, 3000)
        self.assertEqual(self.node("for (;;) {}\n", max_cpu_seconds=1).status, "cpu_exceeded")

    def test_cpu_budget_is_shared_by_children(self) -> None:
        result = self.python("import os\nfor _ in range(4):\n    os.fork()\nwhile True:\n    pass\n", max_cpu_seconds=1, max_processes=32)
        self.assertEqual(result.status, "cpu_exceeded")
        self.assertLess(result.cpu_ms, 2500)

    def test_memory_exhaustion_is_killed(self) -> None:
        result = self.python("data = []\nwhile True:\n    data.append(bytearray(8 * 1024 * 1024))\n", max_memory_mb=64)
        self.assertEqual((result.status, result.limits_hit), ("memory_exceeded", ("memory",)))
        self.assertLessEqual(result.memory_peak_bytes or 0, 64 * 1024 * 1024)

    def test_fork_bomb_is_contained(self) -> None:
        with own_units() as units:
            result = self.python(
                "import os, time\nmade = 0\ntry:\n    while True:\n        if os.fork() == 0:\n            time.sleep(60)\n        made += 1\n"
                "except OSError:\n    print('limit', made, flush=True)\n    os._exit(0)\n",
                max_processes=16,
            )
        self.assertIn("processes", result.limits_hit)
        self.assertLess(int(result.stdout.split()[1]), 16)
        self.assertEqual(len(units), 1)
        self.assertNotIn(units[0], scopes())

    def test_disk_and_output_floods_are_bounded(self) -> None:
        code = "try:\n    with open('big', 'wb') as f:\n        while True:\n            f.write(b'0' * 65536)\nexcept OSError as e:\n    print(e.strerror)\n"
        result = self.python(code, max_file_bytes=1024 * 1024)
        self.assertEqual(result.stdout.strip(), "File too large")
        self.assertLessEqual(result.file_changes["big"]["size"], 1024 * 1024)
        many = "n = 0\ntry:\n    while True:\n        open(f'f{n}', 'wb').write(b'0' * 900_000)\n        n += 1\nexcept OSError as e:\n    print(n, e.strerror)\n"
        result = self.python(many, max_file_bytes=1024 * 1024, max_workspace_bytes=8 * 1024 * 1024)
        self.assertIn("No space left", result.stdout)
        self.assertLess(int(result.stdout.split()[0]), 10)
        flood = self.python("while True:\n    print('x' * 1000)\n", max_stdout_bytes=10_000)
        self.assertEqual((flood.status, len(flood.stdout)), ("output_exceeded", 10_000))

    # -- privileges ---------------------------------------------------------------------
    def test_kernel_interfaces_are_denied(self) -> None:
        result = self.python(
            "import ctypes, os, socket\nlibc = ctypes.CDLL(None, use_errno=True)\n"
            "def call(name, *a):\n    ctypes.set_errno(0)\n    r = libc.syscall(*a)\n    print(name, r, ctypes.get_errno())\n"
            "call('ptrace', 101, 0, 0, 0, 0)\ncall('mount', 165, 0, 0, 0, 0, 0)\ncall('unshare', 272, 0x10000000)\ncall('bpf', 321, 0, 0, 0)\n"
            "call('io_uring', 425, 1, 0)\ncall('keyctl', 250, 0, 0)\ncall('clone_newuser', 56, 0x10000011, 0, 0, 0, 0)\ncall('x32', 0x40000000 + 39)\n"
            "try:\n    socket.socket(40, 1); print('VSOCK')\nexcept OSError as e:\n    print('vsock', -1, e.errno)\n"
            "try:\n    os.setuid(0); print('ROOT')\nexcept OSError as e:\n    print('setuid', -1, e.errno)\n"
        )
        self.assertEqual(result.exit_code, 0, result.stderr)
        answers = {line.split()[0]: line.split()[1:] for line in result.stdout.splitlines()}
        for name in ("ptrace", "mount", "unshare", "bpf", "io_uring", "keyctl", "clone_newuser", "x32"):
            self.assertEqual(answers[name], ["-1", "1"], name)
        self.assertEqual(answers["vsock"], ["-1", "97"])
        self.assertEqual(answers["setuid"][0], "-1")

    def test_shell_commands_and_arbitrary_tools(self) -> None:
        result = self.python("import os, subprocess\nprint(os.system('rm -rf / ; touch /tmp/pwned'))\ntry:\n    subprocess.run(['sudo', 'id'])\nexcept FileNotFoundError:\n    print('absent')\n")
        self.assertIn("absent", result.stdout)
        self.assertFalse(Path("/tmp/pwned").exists())
        for tool in ("bash", "/bin/sh", "docker", "../python"):
            with self.subTest(tool=tool), self.assertRaises(SandboxPolicyError):
                RUNNER.execute(ExecutionRequest(tool, str(self.work), "x", RUN))

    def test_command_injection_in_arguments_is_inert(self) -> None:
        evil = "; touch /tmp/ct-injected $(id) `id` --bind / /"
        result = self.python("import sys\nprint(sys.argv[1])\n", args=(evil,))
        self.assertEqual(result.stdout.strip(), evil)
        self.assertFalse(Path("/tmp/ct-injected").exists())

    def test_malformed_files(self) -> None:
        (self.work / "nul.py").write_bytes(b"\x00\xff\xfe garbage")
        (self.work / "deep.py").write_text("(" * 100_000)
        for name in ("nul.py", "deep.py", "absent.py"):
            with self.subTest(name=name):
                result = RUNNER.execute(ExecutionRequest("python", str(self.work), name, RUN))
                self.assertEqual(result.status, "completed")
                self.assertNotEqual(result.exit_code, 0)

    # -- cleanup --------------------------------------------------------------------------
    def test_detached_children_die_with_the_run(self) -> None:
        marker = f"ct-marker-{os.getpid()}"
        with own_units() as units:
            result = self.python(
                "import os, subprocess, sys\n"
                f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)', '{marker}'], start_new_session=True,"
                " stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\nprint('left', p.pid)\n"
            )
        self.assertEqual((result.status, result.exit_code), ("completed", 0), result.stderr)
        self.assertEqual(marked(marker), [])
        self.assertEqual(len(units), 1)
        self.assertNotIn(units[0], scopes())

    def test_cancellation_kills_everything(self) -> None:
        marker = f"ct-cancel-{os.getpid()}"
        (self.work / "attack.py").write_text("import time\ntime.sleep(60)\n")
        started = time.monotonic()
        seen: list[bool] = []

        def cancel() -> bool:
            seen.append(bool(marked(marker)))
            return seen[-1] and time.monotonic() - started > 0.5

        units: list[str] = []
        kill = BubblewrapRunner.kill

        def record(_self: BubblewrapRunner, unit: str) -> None:
            units.append(unit)
            kill(unit)

        with mock.patch.object(BubblewrapRunner, "kill", record):
            result = RUNNER.execute(ExecutionRequest("python", str(self.work), "attack.py", RUN, (marker,)), cancel)
        self.assertEqual(result.status, "cancelled")
        self.assertTrue(any(seen), "the guest was really running")
        time.sleep(0.2)
        self.assertEqual(marked(marker), [])
        self.assertEqual(len(units), 1)
        self.assertNotIn(units[0], scopes())  # only this run: others may be active on the machine

    def test_guest_dies_if_the_application_is_killed(self) -> None:
        marker = f"ct-orphan-{os.getpid()}"
        (self.work / "attack.py").write_text("import time\ntime.sleep(60)\n")
        script = (
            "import sys\nfrom sandbox import *\n"
            f"BubblewrapRunner().execute(ExecutionRequest('python', {str(self.work)!r}, 'attack.py', policy_for('python', 'run'), ({marker!r} + '-guest',)))\n"
        )
        parent = subprocess.Popen([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1])
        self.addCleanup(parent.wait)
        deadline = time.monotonic() + 8
        while not marked(f"attack.py {marker}-guest") and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(marked(f"attack.py {marker}-guest"))
        parent.send_signal(signal.SIGKILL)
        parent.wait()
        deadline = time.monotonic() + 3
        while marked(f"attack.py {marker}-guest") and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(marked(f"attack.py {marker}-guest"), [])

    def test_limits_are_read_back_from_the_kernel(self) -> None:
        result = self.python("print(1)\n")
        self.assertEqual(result.effective_limits["memory_max_bytes"], RUN.max_memory_mb * 1024 * 1024)
        self.assertEqual(result.effective_limits["pids_max"], RUN.max_processes)
        real_popen = subprocess.Popen

        def weakened(command, *args, **kwargs):  # type: ignore[no-untyped-def]
            return real_popen([c for c in ["MemoryMax=infinity" if str(c).startswith("MemoryMax=") else c for c in command]], *args, **kwargs)

        with mock.patch.object(backend.subprocess, "Popen", weakened):
            result = self.python("print('RAN')\n")
        self.assertEqual((result.status, result.stdout), ("policy_denied", ""))


if __name__ == "__main__":
    unittest.main()
