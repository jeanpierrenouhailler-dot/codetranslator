"""Trusted supervisor of one sandboxed run. Never import it: it is started as a program.

It runs outside the sandbox but inside the run's cgroup, in a private mount namespace
where the working copy lives on a size-limited tmpfs. When it exits or is killed, the
kernel drops that namespace: nothing is left on disk.

It reads one JSON specification on stdin and writes one JSON result on stdout.
"""

import base64
import ctypes
import fcntl
import hashlib
import json
import os
import resource
import selectors
import signal
import stat
import subprocess
import sys
import time

CGROUP = "/sys/fs/cgroup"
MOUNT_POINTS = ("/mnt", "/media", "/srv")


class Refused(Exception):
    pass


def read(path):
    with open(path) as handle:
        return handle.read().strip()


def keyed(path):
    return {k: int(v) for k, v in (line.split() for line in read(path).splitlines())}


def own_cgroup():
    path = read("/proc/self/cgroup")
    if not path.startswith("0::"):
        raise Refused("cgroup v2 absent")
    return CGROUP + path[3:]


def check_limits(cgroup, policy):
    """Read the limits back from the kernel: a declared limit that is not applied is a refusal."""
    quota, period = read(cgroup + "/cpu.max").split()
    found = {
        "memory_max_bytes": read(cgroup + "/memory.max"),
        "swap_max_bytes": read(cgroup + "/memory.swap.max"),
        "pids_max": read(cgroup + "/pids.max"),
        "cpu_percent": "max" if quota == "max" else str(round(int(quota) * 100 / int(period))),
    }
    expected = {
        "memory_max_bytes": str(policy["max_memory_mb"] * 1024 * 1024),
        "swap_max_bytes": "0",
        "pids_max": str(policy["max_processes"]),
        "cpu_percent": str(policy["cpu_quota_percent"]),
    }
    if found != expected:
        raise Refused("limites du noyau différentes de la politique : %r au lieu de %r" % (found, expected))
    return {k: int(v) for k, v in found.items()}


def mount_workspace(size):
    libc = ctypes.CDLL(None, use_errno=True)
    base = next((p for p in MOUNT_POINTS if os.path.isdir(p)), None)
    if base is None:
        raise Refused("aucun point de montage privé")
    options = ("size=%d,nr_inodes=20000,mode=755" % size).encode()
    nosuid_nodev = 2 | 4
    if libc.mount(b"tmpfs", base.encode(), b"tmpfs", nosuid_nodev, options) != 0:
        raise Refused("montage du répertoire temporaire impossible : " + os.strerror(ctypes.get_errno()))
    return base


def copy_tree(source, destination):
    """Copy regular files only. Links and special files are never followed."""
    os.mkdir(destination)
    for entry in os.scandir(source):
        target = os.path.join(destination, entry.name)
        if entry.is_dir(follow_symlinks=False):
            copy_tree(entry.path, target)
        elif entry.is_file(follow_symlinks=False):
            fd = os.open(entry.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as reader, open(target, "xb") as writer:
                while chunk := reader.read(1 << 20):
                    writer.write(chunk)


def snapshot(root):
    """Describe every entry without following links or opening special files."""
    found = {}
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                name = os.path.relpath(entry.path, root).encode(errors="backslashreplace").decode()
                if stat.S_ISDIR(info.st_mode):
                    os.chmod(entry.path, 0o755)
                    pending.append(entry.path)
                elif stat.S_ISREG(info.st_mode):
                    os.chmod(entry.path, 0o644)
                    with open(entry.path, "rb") as handle:
                        digest = hashlib.file_digest(handle, "sha256").hexdigest()
                    found[name] = {"type": "file", "sha256": digest, "size": info.st_size}
                elif stat.S_ISLNK(info.st_mode):
                    found[name] = {"type": "link", "target": os.readlink(entry.path)[:300]}
                else:
                    found[name] = {"type": "special"}
    return found


def changes(before, after):
    result = {}
    for path in sorted(set(before) | set(after)):
        if before.get(path) != after.get(path):
            kind = "deleted" if path not in after else "created" if path not in before else "modified"
            result[path] = {"change": kind, **after.get(path, {})}
            if len(result) >= 500:
                break
    return result


def inheritable(data):
    """Memory file that bwrap can read from its inherited descriptor."""
    fd = os.memfd_create("ct")
    os.write(fd, data)
    os.lseek(fd, 0, os.SEEK_SET)
    return fd


def bwrap_command(spec, base, seccomp_fd, status_fd):
    policy = spec["policy"]
    command = [
        spec["bwrap"], "--unshare-all", "--unshare-user", "--disable-userns", "--uid", "65534", "--gid", "65534",
        "--hostname", "sandbox", "--new-session", "--die-with-parent", "--cap-drop", "ALL", "--clearenv",
    ]
    for name, value in spec["environment"].items():
        command += ["--setenv", name, value]
    for path in spec["system_paths"]:
        command += ["--ro-bind", path, path]
    for link, target in spec["system_links"].items():
        command += ["--symlink", target, link]
    for path in spec["hidden_paths"]:
        command += ["--size", "4096", "--perms", "0555", "--tmpfs", path, "--remount-ro", path]
    for host, inside in spec["tool_mounts"].items():
        command += ["--ro-bind", host, inside]
    command += [
        "--proc", "/proc", "--dev", "/dev", "--remount-ro", "/dev",
        "--size", str(policy["max_workspace_bytes"]), "--perms", "1777", "--tmpfs", "/tmp",
        "--ro-bind", base + "/support", "/opt/ct",
        "--bind", base + "/out", "/out",
        "--bind" if policy["allow_filesystem_write"] else "--ro-bind", base + "/work", "/work",
        "--chdir", "/work", "--remount-ro", "/",
        "--seccomp", str(seccomp_fd), "--json-status-fd", str(status_fd), "--",
    ]
    return command + spec["argv"]


def run(spec):
    policy = spec["policy"]
    cgroup = own_cgroup()
    effective = check_limits(cgroup, policy)
    base = mount_workspace(policy["max_workspace_bytes"])
    copy_tree(spec["workspace_dir"], base + "/work")
    os.mkdir(base + "/support")
    os.mkdir(base + "/out")
    for name, text in spec["support_files"].items():
        if os.path.basename(name) != name:
            raise Refused("nom de fichier de support invalide")
        with open(os.path.join(base, "support", name), "x", encoding="utf-8") as handle:
            handle.write(text)
    before = snapshot(base + "/work")

    seccomp_fd = inheritable(base64.b64decode(spec["seccomp"]))
    stdin_fd = inheritable(spec["stdin"].encode())
    status_read, status_write = os.pipe()

    def prepare():
        for limit, value in (
            (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 256), (resource.RLIMIT_MEMLOCK, 65536),
            (resource.RLIMIT_FSIZE, policy["max_file_bytes"]),
        ):
            resource.setrlimit(limit, (value, value))
        with open("/proc/self/oom_score_adj", "w") as handle:  # the guest dies before its supervisor
            handle.write("1000")

    usage_before = keyed(cgroup + "/cpu.stat")["usage_usec"]
    started = time.monotonic()
    process = subprocess.Popen(
        bwrap_command(spec, base, seccomp_fd, status_write), stdin=stdin_fd, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, env={}, cwd="/", pass_fds=(seccomp_fd, status_write), preexec_fn=prepare,
        start_new_session=True,
    )
    for fd in (seccomp_fd, stdin_fd, status_write):
        os.close(fd)

    caps = {"stdout": policy["max_stdout_bytes"], "stderr": policy["max_stderr_bytes"]}
    output = {"stdout": bytearray(), "stderr": bytearray()}
    selector = selectors.DefaultSelector()
    for name in output:
        stream = getattr(process, name)
        fcntl.fcntl(stream, fcntl.F_SETFL, os.O_NONBLOCK)
        selector.register(stream, selectors.EVENT_READ, name)

    stopped = None
    while selector.get_map():
        for key, _ in selector.select(0.05):
            chunk = key.fileobj.read1(65536) if hasattr(key.fileobj, "read1") else key.fileobj.read(65536)
            if chunk is None:
                continue
            if not chunk:
                selector.unregister(key.fileobj)
                continue
            room = caps[key.data] - len(output[key.data])
            output[key.data] += chunk[:room]
            if len(chunk) > room:
                stopped = stopped or "output_exceeded"
        if time.monotonic() - started > policy["timeout_seconds"]:
            stopped = stopped or "timeout"
        if keyed(cgroup + "/cpu.stat")["usage_usec"] - usage_before > policy["max_cpu_seconds"] * 1_000_000:
            stopped = stopped or "cpu_exceeded"
        if stopped:
            break
    if stopped is None:
        try:
            process.wait(max(0.0, policy["timeout_seconds"] - (time.monotonic() - started)))
        except subprocess.TimeoutExpired:
            stopped = "timeout"
    survivors = stop(process, cgroup)
    duration = time.monotonic() - started

    events = keyed(cgroup + "/memory.events")
    limits_hit = []
    if events.get("oom_kill", 0):
        limits_hit.append("memory")
    if keyed(cgroup + "/pids.events").get("max", 0):
        limits_hit.append("processes")
    limits_hit += {"timeout": ["time"], "cpu_exceeded": ["cpu"], "output_exceeded": ["output"]}.get(stopped, [])

    exit_code = None
    with os.fdopen(status_read) as handle:
        for line in handle:
            exit_code = json.loads(line).get("exit-code", exit_code)
    status = stopped or ("memory_exceeded" if "memory" in limits_hit else "completed")
    message = ""
    if status == "completed" and exit_code is None:
        # bwrap reports an exit code only if the program really started in the sandbox.
        status, message = "error", "Le programme n'a pas démarré dans la sandbox."

    result_path = base + "/out/result"
    result_file = b""
    if os.path.isfile(result_path) and not os.path.islink(result_path):
        with open(result_path, "rb") as handle:
            result_file = handle.read(policy["max_file_bytes"])
    return {
        "status": status, "exit_code": exit_code, "message": message,
        "stdout": output["stdout"].decode("utf-8", "replace"), "stderr": output["stderr"].decode("utf-8", "replace"),
        "duration_ms": round(duration * 1000),
        "cpu_ms": round((keyed(cgroup + "/cpu.stat")["usage_usec"] - usage_before) / 1000),
        "memory_peak_bytes": int(read(cgroup + "/memory.peak")) if os.path.exists(cgroup + "/memory.peak") else None,
        "limits_hit": limits_hit, "survivors": survivors,
        "effective_limits": {
            **effective, "file_max_bytes": policy["max_file_bytes"], "workspace_max_bytes": policy["max_workspace_bytes"],
            "wall_seconds": policy["timeout_seconds"], "cpu_seconds": policy["max_cpu_seconds"],
        },
        "file_changes": changes(before, snapshot(base + "/work")),
        "output_file": result_file.decode("utf-8", "replace"),
    }


def stop(process, cgroup):
    """Kill bwrap; its PID namespace dies with it. Then check that the cgroup is really empty."""
    if process.poll() is None:
        process.kill()
    process.wait()
    deadline = time.monotonic() + 3
    while True:
        others = [int(p) for p in read(cgroup + "/cgroup.procs").split() if int(p) not in (0, os.getpid())]
        if not others:
            return 0
        if time.monotonic() > deadline:
            return len(others)
        for pid in others:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(0.01)


def main():
    parent_death_signal = 1
    ctypes.CDLL(None).prctl(parent_death_signal, signal.SIGKILL)
    try:
        result = run(json.load(sys.stdin))
        if result["survivors"]:
            result.update(status="error", message="Des processus ont survécu à l'arrêt de la sandbox.")
    except Refused as exc:
        result = {"status": "policy_denied", "message": str(exc)}
    except OSError as exc:
        result = {"status": "error", "message": "Préparation de la sandbox impossible : %s" % exc}
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
