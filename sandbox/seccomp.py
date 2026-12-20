"""Small seccomp-BPF filter for x86-64, built without any dependency.

It is a second barrier behind the namespaces: it removes kernel interfaces that
compilers, Python and Node.js do not need and that widen the attack surface.
"""

from __future__ import annotations

import struct

AUDIT_ARCH_X86_64 = 0xC000003E
_KILL, _ALLOW = 0x80000000, 0x7FFF0000
_EPERM, _ENOSYS, _EAFNOSUPPORT = (0x00050000 | n for n in (1, 38, 97))

DENIED = {
    "ptrace": 101, "syslog": 103, "pivot_root": 155, "chroot": 161, "acct": 163, "settimeofday": 164, "mount": 165,
    "umount2": 166, "swapon": 167, "swapoff": 168, "reboot": 169, "sethostname": 170, "setdomainname": 171, "iopl": 172,
    "ioperm": 173, "init_module": 175, "delete_module": 176, "quotactl": 179, "clock_settime": 227, "kexec_load": 246,
    "add_key": 248, "request_key": 249, "keyctl": 250, "unshare": 272, "perf_event_open": 298, "name_to_handle_at": 303,
    "open_by_handle_at": 304, "setns": 308, "process_vm_readv": 310, "process_vm_writev": 311, "kcmp": 312,
    "finit_module": 313, "kexec_file_load": 320, "bpf": 321, "userfaultfd": 323, "io_uring_setup": 425,
    "io_uring_enter": 426, "io_uring_register": 427, "open_tree": 428, "move_mount": 429, "fsopen": 430,
    "fsconfig": 431, "fsmount": 432, "fspick": 433, "pidfd_getfd": 438, "mount_setattr": 442,
}
_SOCKET, _CLONE, _IOCTL, _CLONE3 = 41, 56, 16, 435
_NAMESPACE_FLAGS = 0x7E020080  # CLONE_NEW{NS,CGROUP,UTS,IPC,USER,PID,NET,TIME}
_TERMINAL_IOCTLS = (0x5412, 0x541C)  # TIOCSTI, TIOCLINUX: inject input in a terminal
_FAMILIES = (1, 2, 10, 16)  # unix, inet, inet6, netlink: all confined to the empty network namespace


def build_filter() -> bytes:
    """Return the BPF program expected by `bwrap --seccomp`."""
    program: list[tuple[int, int, int, int]] = []

    def load(offset: int) -> None:
        program.append((0x20, 0, 0, offset))

    def ret(value: int) -> None:
        program.append((0x06, 0, 0, value))

    def skip_unless_equal(value: int, count: int) -> None:
        program.append((0x15, 0, count, value))

    load(4)  # architecture
    program.append((0x15, 1, 0, AUDIT_ARCH_X86_64))
    ret(_KILL)
    load(0)  # system call number
    program.append((0x35, 0, 1, 0x40000000))  # x32 calls would bypass the numbers below
    ret(_EPERM)
    for number in DENIED.values():
        skip_unless_equal(number, 1)
        ret(_EPERM)
    skip_unless_equal(_CLONE3, 1)  # its flags are behind a pointer: libc falls back to clone
    ret(_ENOSYS)
    skip_unless_equal(_CLONE, 4)
    load(16)
    program.append((0x45, 0, 1, _NAMESPACE_FLAGS))
    ret(_EPERM)
    ret(_ALLOW)
    skip_unless_equal(_IOCTL, 2 + 2 * len(_TERMINAL_IOCTLS))
    load(24)
    for request in _TERMINAL_IOCTLS:
        skip_unless_equal(request, 1)
        ret(_EPERM)
    ret(_ALLOW)
    skip_unless_equal(_SOCKET, 2 + 2 * len(_FAMILIES))
    load(16)
    for family in _FAMILIES:
        skip_unless_equal(family, 1)
        ret(_ALLOW)
    ret(_EAFNOSUPPORT)
    ret(_ALLOW)
    return b"".join(struct.pack("HBBI", *line) for line in program)
