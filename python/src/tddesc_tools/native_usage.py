"""Measure a native child with wait4 on hosts without the GNU time executable."""

import os
import signal
import sys
from contextlib import nullcontext
from time import monotonic


def peak_rss_kib(value):
    # wait4 reports bytes on Darwin and KiB on Linux.
    return (value + 1023) // 1024 if sys.platform == "darwin" else value


def main(output, command):
    start = monotonic()
    try:
        pid = os.posix_spawnp(command[0], command, os.environ, setsigdef=(signal.SIGPIPE,))
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 127 if isinstance(exc, FileNotFoundError) else 126
    _, status, usage = os.wait4(pid, 0)
    destination = nullcontext(sys.stderr) if output == "-" else open(output, "w", encoding="utf-8")
    with destination as stream:
        print(f"User time (seconds): {usage.ru_utime:.6f}", file=stream)
        print(f"System time (seconds): {usage.ru_stime:.6f}", file=stream)
        print(f"Maximum resident set size (kbytes): {peak_rss_kib(usage.ru_maxrss)}", file=stream)
        print(f"Elapsed time (seconds): {monotonic() - start:.6f}", file=stream)
    code = os.waitstatus_to_exitcode(status)
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2:]))
