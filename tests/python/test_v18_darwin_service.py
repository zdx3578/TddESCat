"""Darwin kernel measurements of real, short-lived children. No game or receipt."""

from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
from unittest import TestCase, skipUnless

from tddesc_tools.darwin_service import measure_child, process_groups
from tddesc_tools.isolation import NativeAccessUnavailable, NativeAccessViolation, _service_record, host_policy


CHILD = """
import socket, sys
def start():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    if sys.argv[1] == 'listen':
        s.listen()
    print(s.getsockname()[1], flush=True)
    return s
s = start()
for line in sys.stdin:
    previous, s = s, start()
    previous.close()
"""


@contextmanager
def child_socket(mode="listen"):
    argv = [sys.executable, "-I", "-B", "-S", "-c", CHILD, mode, "路径 with spaces", ""]
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                          env={"LC_ALL": "C"}) as child:
        try:
            yield child, int(child.stdout.readline()), argv
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                raise


@skipUnless(sys.platform == "darwin", "Darwin process inspection")
class DarwinService(TestCase):
    def setUp(self):
        self.account = host_policy({})["service"]

    def test_generation_credentials_argv_and_bound_socket(self):
        with child_socket() as (child, port, argv):
            first = measure_child(child.pid, port, self.account)
            start, exe, args, info = first
            self.assertGreater(start, 0)
            self.assertEqual(exe, Path(sys.executable).resolve())
            self.assertEqual(args, argv)
            self.assertEqual(info["uids"], [os.getuid()]*3)
            self.assertEqual(info["gids"], [os.getgid()]*3)
            self.assertEqual(info["groups"], process_groups())
            self.assertEqual(info["port"], port)
            self.assertEqual(first, measure_child(child.pid, port, self.account))
            child.stdin.write("replace\n")
            child.stdin.flush()
            replacement = int(child.stdout.readline())
            second = measure_child(child.pid, replacement, self.account)
            self.assertEqual(second[:3], first[:3])
            self.assertNotEqual(second[3]["socket_generation"], info["socket_generation"])
            with self.assertRaises(NativeAccessViolation):
                measure_child(child.pid, port, self.account)
        with self.assertRaises(NativeAccessUnavailable):
            measure_child(child.pid, port, self.account)

    def test_unrelated_listener_and_wrong_command(self):
        with socket.socket() as local, child_socket() as (child, port, argv):
            local.bind(("127.0.0.1", 0))
            local.listen()
            with self.assertRaises(NativeAccessViolation):
                measure_child(child.pid, local.getsockname()[1], self.account)
            with self.assertRaisesRegex(NativeAccessViolation, "executable or source"):
                _service_record(Path.cwd(), {"python": {"executable": sys.executable}},
                                f"http://127.0.0.1:{port}", child.pid, launched=argv)

    def test_bind_alone_is_not_a_listener(self):
        with child_socket("bound") as (child, port, _):
            with self.assertRaises(NativeAccessViolation):
                measure_child(child.pid, port, self.account)
