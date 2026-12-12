"""Measure a local Darwin coordinator's own service child through libproc and sysctl."""

import ctypes as c
from functools import cache
import os
from pathlib import Path
import socket
import struct
import sys

from .isolation import NativeAccessUnavailable, NativeAccessViolation


# Public Darwin LP64 layouts from sys/{proc_info,sysctl}.h. Check every
# fixed-width result against the SDK size before reading individual fields.
PROC_PPID_ONLY = 6
PROC_PIDTBSDINFO = 3
PROC_PIDLISTFDS = 1
PROX_FDTYPE_SOCKET = 2
PROC_PIDFDSOCKETINFO = 3
CTL_KERN, KERN_PROC, KERN_PROC_PID, KERN_PROCARGS2 = 1, 14, 1, 49
SOCKINFO_TCP, INI_IPV4, TSI_S_LISTEN = 2, 1, 1
BSD_INFO = struct.Struct("=11I76xQQ")
KINFO_SIZE, NGROUPS = 648, 16
SOCKET_SIZE = 792
FD_INFO = struct.Struct("=iI")


@cache
def _native():
    if sys.platform != "darwin" or c.sizeof(c.c_void_p) != 8 or sys.byteorder != "little":
        raise NativeAccessUnavailable("Darwin service inspection needs a supported 64-bit host ABI")
    lib = c.CDLL(None, use_errno=True)
    integer, unsigned, pointer = c.c_int, c.c_uint, c.c_void_p
    lib.proc_listpids.argtypes = (unsigned, unsigned, pointer, integer)
    lib.proc_pidinfo.argtypes = (integer, integer, c.c_uint64, pointer, integer)
    lib.proc_pidfdinfo.argtypes = (integer, integer, integer, pointer, integer)
    lib.proc_pidpath.argtypes = (integer, pointer, unsigned)
    lib.sysctl.argtypes = (pointer, unsigned, pointer, c.POINTER(c.c_size_t), pointer, c.c_size_t)
    lib.getgroups.argtypes = (integer, c.POINTER(unsigned))
    return lib


def _sysctl(keys, size):
    mib = (c.c_int * len(keys))(*keys)
    length = c.c_size_t(size or 0)
    buf = c.create_string_buffer(size) if size else None
    if _native().sysctl(mib, len(mib), buf, c.byref(length), None, 0) or (size and length.value != size):
        if size:
            c.memset(buf, 0, size)
        raise NativeAccessUnavailable("Cannot read a complete Darwin process record")
    return buf if size else length.value


def _own_child(pid):
    lib = _native()
    size = lib.proc_listpids(PROC_PPID_ONLY, os.getpid(), None, 0)
    if size <= 0 or size % 4:
        raise NativeAccessUnavailable("Cannot enumerate coordinator children")
    children = (c.c_int * (size // 4))()
    used = lib.proc_listpids(PROC_PPID_ONLY, os.getpid(), children, size)
    if used < 0 or used > size or used % 4 or pid not in children[:used // 4]:
        raise NativeAccessUnavailable("The original service is not a live coordinator child")


def _identity(pid):
    buf = c.create_string_buffer(BSD_INFO.size)
    if _native().proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, buf, len(buf)) != len(buf):
        raise NativeAccessUnavailable("Cannot measure Darwin service generation and credentials")
    flags, status, _, actual, parent, uid, gid, ruid, rgid, suid, sgid, sec, usec = BSD_INFO.unpack(buf)
    if (actual != pid or parent != os.getpid() or flags & 4 or status == 5
            or not sec or usec >= 1_000_000):
        raise NativeAccessUnavailable("Service generation is absent, exiting or reparented")
    info = _sysctl((CTL_KERN, KERN_PROC, KERN_PROC_PID, pid), KINFO_SIZE)
    # kp_proc.p_starttime, p_pid, then kp_eproc.e_pcred and e_ucred.
    effective, count = struct.unpack_from("=Ih", info, 420)
    if (struct.unpack_from("=qi", info) != (sec, usec) or struct.unpack_from("=i", info, 40) != (pid,)
            or struct.unpack_from("=4I", info, 392) != (ruid, suid, rgid, sgid)
            or effective != uid or not 1 <= count <= NGROUPS):
        raise NativeAccessUnavailable("Inconsistent Darwin service credential snapshots")
    groups = struct.unpack_from(f"={count}I", info, 428)
    if groups[0] != gid:
        raise NativeAccessUnavailable("Inconsistent Darwin effective group")
    return sec * 1_000_000 + usec, (ruid, uid, suid), (rgid, gid, sgid), sorted(groups)


def _argv(pid):
    # KERN_PROCARGS2 exposes no smaller argv-only query. Never copy or decode
    # the whole buffer. Stop at argc, then clear the kernel scratch space.
    keys = (CTL_KERN, KERN_PROCARGS2, pid)
    size = _sysctl(keys, None)
    if not 4 < size <= os.sysconf("SC_ARG_MAX") + 4096:
        raise NativeAccessUnavailable("Invalid Darwin argument size")
    buf = _sysctl(keys, size)
    try:
        count, = struct.unpack_from("=i", buf)
        if not 0 < count <= size - 4:
            raise NativeAccessUnavailable("Invalid Darwin argument count")

        def take(index):
            end = index
            while end < size and buf[end] != b"\0":
                end += 1
            if end >= size:
                raise NativeAccessUnavailable("Truncated Darwin argument vector")
            return os.fsdecode(buf[index:end]), end + 1

        _, pos = take(4)  # executable path, followed by zero padding
        while pos < size and buf[pos] == b"\0":
            pos += 1
        argv = []
        for _ in range(count):
            arg, pos = take(pos)
            argv.append(arg)
        return argv
    finally:
        c.memset(buf, 0, size)


def _executable(pid):
    path = c.create_string_buffer(4096)
    length = _native().proc_pidpath(pid, path, len(path))
    if length <= 0 or length >= len(path) or len(path.value) != length:
        raise NativeAccessUnavailable("Cannot measure the live Darwin executable")
    return Path(os.fsdecode(path.value)).resolve(strict=True)


def _listener(pid, port):
    lib = _native()
    estimate = lib.proc_pidinfo(pid, PROC_PIDLISTFDS, 0, None, 0)
    if estimate <= 0:
        raise NativeAccessUnavailable("Cannot enumerate the service file descriptors")
    buf = c.create_string_buffer(estimate + 32 * FD_INFO.size)
    used = lib.proc_pidinfo(pid, PROC_PIDLISTFDS, 0, buf, len(buf))
    if not 0 < used < len(buf) or used % FD_INFO.size:
        raise NativeAccessUnavailable("Incomplete service file descriptor table")
    for fd, kind in FD_INFO.iter_unpack(buf[:used]):
        if kind != PROX_FDTYPE_SOCKET:
            continue
        info = c.create_string_buffer(SOCKET_SIZE)
        if lib.proc_pidfdinfo(pid, fd, PROC_PIDFDSOCKETINFO, info, len(info)) != len(info):
            raise NativeAccessUnavailable("Cannot read a complete Darwin socket descriptor")
        # socket_fdinfo.psi, then soi_proto.pri_tcp.tcpsi_ini. IPv4 is the
        # final four bytes of the in4in6 local address. The port is network order.
        shape = struct.unpack_from("=3i", info, 176)
        options, = struct.unpack_from("=H", info, 188)
        local_port, generation = struct.unpack_from("=IQ", info, 268)
        if (shape == (socket.SOCK_STREAM, socket.IPPROTO_TCP, socket.AF_INET)
                and options & socket.SO_ACCEPTCONN and struct.unpack_from("=i", info, 256) == (SOCKINFO_TCP,)
                and info[288][0] == INI_IPV4 and info[324:328] == socket.inet_aton("127.0.0.1")
                and local_port == socket.htons(port) and struct.unpack_from("=i", info, 344) == (TSI_S_LISTEN,)):
            if not generation:
                raise NativeAccessUnavailable("Missing Darwin socket generation")
            return generation
    raise NativeAccessViolation("The measured service does not own the public listening socket")


def process_groups():
    # Darwin's unlimited getgroups (used by Python) returns default account
    # memberships. The unextended libc call returns actual process groups,
    # including setgroups changes. Compare each complete list separately.
    current = (c.c_uint * NGROUPS)()
    n = _native().getgroups(NGROUPS, current)
    if not 1 <= n <= NGROUPS:
        raise NativeAccessUnavailable("Cannot measure coordinator process groups")
    return sorted(current[:n])


def measure_child(pid, port, account):
    """Only inspect an existing direct child with the exact configured credentials."""
    try:
        _own_child(pid)
        identity = _identity(pid)
        start, uids, gids, groups = identity
        if (uids != (account["uid"],) * 3 or gids != (account["gid"],) * 3
                or sorted(os.getgrouplist(account["name"], account["gid"])) != account["groups"]
                or groups != process_groups()):
            raise NativeAccessViolation("Darwin service credentials differ from the configured host identity")
        exe, argv = _executable(pid), _argv(pid)
        generation = _listener(pid, port)
        if (_executable(pid) != exe or _argv(pid) != argv or _listener(pid, port) != generation
                or _identity(pid) != identity):
            raise NativeAccessViolation("Darwin service changed during native inspection")
        return start, exe, argv, dict(start_unit="microseconds", groups=groups, uids=list(uids),
                                      gids=list(gids), port=port, socket_generation=generation)
    except (OSError, AttributeError, OverflowError, struct.error) as exc:
        raise NativeAccessUnavailable("Cannot measure the native Darwin service") from exc
