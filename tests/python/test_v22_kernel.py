"""Independent wire-level checks for the transactional native worker."""
from pathlib import Path
import subprocess
import sys
import time
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "python/src"), str(ROOT)]
from scripts.v21_action_category import ACTION_OPERATIONS, ACTION_PROTOCOL, verify_ticket  # noqa: E402
from scripts.v21_capture_identity import action_category_identity  # noqa: E402
from tddesc_tools.toolchain import runtime_config  # noqa: E402


class NativeKernel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = runtime_config(ROOT).with_name("action-category.toml")
        settings = tomllib.loads(path.read_text())
        cls.identity = action_category_identity(path, probe=True)
        cls.cmd = [settings["executable"], "-l", ";".join(settings["package_roots"]),
                   "-b", "-q", "-r", "-A", "--quitonbreak", "--alwaystrace",
                   str(ROOT / "gap/ActionCognition/bin/serve.g")]

    def run_wire(self, body):
        result = subprocess.run(self.cmd, input=f"{ACTION_PROTOCOL} 17 0 0 0\n"+body,
                                text=True, capture_output=True, timeout=60)
        self.assertTrue(result.stdout.startswith(f"ready {ACTION_PROTOCOL} 17 0 "), result.stderr)
        return result

    def test_missing_required_operation_never_announces_ready(self):
        from tempfile import TemporaryDirectory
        import shutil
        with TemporaryDirectory() as temp:
            pkg = Path(temp)/"ActionCognition"
            shutil.copytree(ROOT/"gap/ActionCognition", pkg)
            entry = pkg/"bin/serve.g"
            body = entry.read_text()
            self.assertEqual(body.count("ACRequireFiniteOperations(CanCompute);"), 1)
            entry.write_text(body.replace("ACRequireFiniteOperations(CanCompute);",
                             'ACRequireFiniteOperations(function(cat,op) return op<>"Colift" '
                             'and CanCompute(cat,op); end);'))
            proc = subprocess.run([*self.cmd[:-1], str(entry)],
                                  input=f"{ACTION_PROTOCOL} 17 0 0 0\n{ACTION_PROTOCOL} 17 1 0 0\n",
                                  text=True, capture_output=True, timeout=60)
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn(f"ready {ACTION_PROTOCOL}", proc.stdout)
            self.assertIn("missing required finite operations: Colift", proc.stdout+proc.stderr)

    def test_mixed_domain_and_successor(self):
        result = self.run_wire(f"{ACTION_PROTOCOL} 17 1 8 4\n3 3 5 3\n1 1 7 0\n1 2 1 0\n1 1 1 0\n"
                               f"{ACTION_PROTOCOL} 17 2 0 0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        ready, answer, finished = result.stdout.splitlines()
        self.assertEqual(ready.split()[-1], ",".join(ACTION_OPERATIONS))
        self.assertEqual(answer.split()[:5], ["finite", str(ACTION_PROTOCOL), "17", "1", "20"])
        self.assertEqual(list(map(int, answer.split()[5:])),
                         [2, 1, 2, 1, 1, 1, 2, 2, 1, 2, 2, 1, 2, 3, 1, 0, 1, 0, 0, 0])
        self.assertEqual(finished.split()[:4], ["finished", str(ACTION_PROTOCOL), "17", "2"])

    def test_predicate_regions_report_each_direction_on_the_wire(self):
        self.assertEqual(ACTION_OPERATIONS[78], "predicate_regions")
        # False/true and true/false refute opposite directions at different occurrences.
        result = self.run_wire(f"{ACTION_PROTOCOL} 17 1 79 1\n2\n2 4\n{ACTION_PROTOCOL} 17 2 0 0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        _, answer, finished = result.stdout.splitlines()
        expected = [1, 2, 0, 1, 1, 0, 1, 2, 0, 0, 0, 0, 0, -1, 1, -1, 2]
        self.assertEqual(answer.split()[:5],
                         ["predicate_regions", str(ACTION_PROTOCOL), "17", "1", str(len(expected))])
        self.assertEqual(list(map(int, answer.split()[5:])), expected)
        self.assertEqual(finished.split()[:4], ["finished", str(ACTION_PROTOCOL), "17", "2"])

    def test_reject_crossed_or_truncated_requests(self):
        for body in (f"{ACTION_PROTOCOL} 17 1 79 1\n10\n", f"{ACTION_PROTOCOL} 17 1 79 1\n2\n4 4\n",
                     f"{ACTION_PROTOCOL} 17 1 78 1\n5 1 0\n1 6\n", f"{ACTION_PROTOCOL} 17 1 78 1\n2 0 1\n3\n",
                     f"{ACTION_PROTOCOL} 17 1 3 4\n1 2 3 4\n1 1 2 3\n1 3 2 2\n",
                     f"{ACTION_PROTOCOL - 1} 17 1 0 0\n", f"{ACTION_PROTOCOL} 18 1 0 0\n",
                     f"{ACTION_PROTOCOL} 17 1 71 1\n2 0\n", f"{ACTION_PROTOCOL} 17 2 0 0\n",
                     f"{ACTION_PROTOCOL} 17 1 1 1\n1 1\n{ACTION_PROTOCOL} 17 1 0 0\n",
                     f"{ACTION_PROTOCOL} 17 1 9 1\n0\n1 2 1\n1\n",
                     f"{ACTION_PROTOCOL} 17 1 9 1\n0\n1 1 0\n1\n{ACTION_PROTOCOL} 17 2 9 1\n0\n1 4 1\n1\n",
                     f"{ACTION_PROTOCOL} 17 1 11 1\n1 1 2 0\n1\n1\n1\n1 1 2 1 1 3\n",
                     f"{ACTION_PROTOCOL} 17 1 11 1\n1 0 0 1\n1\n1\n1\n1 -2 1\n",
                     f"{ACTION_PROTOCOL} 17 1 12 1\n256\n1\n",
                     f"{ACTION_PROTOCOL} 17 1 19 1\n1 0\n2\n1 1 1 1\n1 1 1\n1\n",
                     f"{ACTION_PROTOCOL} 17 1 19 1\n1 0\n1\n1 1\n2 1 1\n1\n",
                     f"{ACTION_PROTOCOL} 17 1 20 1\n1 1\n1\n1 1\n1 1 1\n3 1 1\n",
                     f"{ACTION_PROTOCOL} 17 1 20 1\n1 2\n1\n1 1\n1 1 1\n1 0 0\n14 1 0\n",
                     f"{ACTION_PROTOCOL} 17 1 20 1\n1 1\n1\n1 1\n1 1 1\n99 0 0\n",
                     f"{ACTION_PROTOCOL} 17 1 22 1\n1 1 1\n1\n1\n1 1\n1 1 1\n",
                     f"{ACTION_PROTOCOL} 17 1 21 1\n1\n99 0 0\n1\n1\n",
                     f"{ACTION_PROTOCOL} 17 1 21 1\n7\n1 0 0 2 0 0 3 2 1 4 3 0 8 4 0 9 3 5 14 6 0\n1\n2\n"
                     f"{ACTION_PROTOCOL} 17 2 23 1\n1\n2\n{ACTION_PROTOCOL} 17 3 22 1\n1 1 1\n1\n1\n1 1\n1 1 1\n",
                     f"{ACTION_PROTOCOL} 17 1 28 1\n1 1 1 1\n1 1\n1\n1 0 0\n1 0 0\n",
                     f"{ACTION_PROTOCOL} 17 1 27 1\n1 1 1 1\n1\n1\n0 0 1\n1 1\n0\n1 0 0\n1 0 0\n1\n",
                     f"{ACTION_PROTOCOL} 17 1 7 2\n1 2\n1\n", f"{ACTION_PROTOCOL} 17 1 99 1\n",
                     f"{ACTION_PROTOCOL} 17 1 1 1\nPrint(4);\n"):
            result = self.run_wire(body)
            self.assertNotEqual(result.returncode, 0, body)
            self.assertNotIn("finished", result.stdout)

    def test_incompatible_terms_and_foreign_cursor(self):
        head = f"{ACTION_PROTOCOL} 17 1 76 1\n2 1 1 1 "
        for token, declaration in [(0, "4\n1 1 2 1"), (0, "5\n2 2 0 1 0"), (0, "6\n2 2 0 1 0 2"),
                                   (0, "4\n4 2 2 1"), (1, "4\n1 2 2 1")]:
            payload = f"{head}{token} 2\n2 2\n2\n1\n{declaration}\n0 0\n{ACTION_PROTOCOL} 17 2 0 0\n"
            failed = self.run_wire(payload)
            self.assertNotEqual(failed.returncode, 0)
            self.assertNotIn(f"finite_terms {ACTION_PROTOCOL} 17 1", failed.stdout)

    def test_compact_generator_binds_every_operand_and_only_the_definition(self):
        from scripts.v22_methods import ROOT_GRAPH, definition

        def gain(sequence, key, origin=1):
            return f"{ACTION_PROTOCOL} 17 {sequence} 41 1\n1 2\n{key}\n1\n1\n1\n1\n{origin}\n"

        valid = definition(ROOT_GRAPH)
        first = gain(1, valid)
        for key, origin in [(valid+1, 1), (valid, 2), (0, 1), (2*16**30, 1), (16**3-1, 1)]:
            result = self.run_wire(first+gain(2, key, origin)+f"{ACTION_PROTOCOL} 17 3 0 0\n")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(f"gain_program {ACTION_PROTOCOL} 17 1 ", result.stdout)
            self.assertNotIn(f"gain_program {ACTION_PROTOCOL} 17 2 ", result.stdout)
            self.assertNotIn("finished", result.stdout)

    def test_read_ahead_preserves_long_rows_and_exact_widths(self):
        # A long row crosses several buffers and ends immediately before
        # the next header. Both requests must retain their own sequence.
        head = f"{ACTION_PROTOCOL} 17 1 5 3\n-2\n2 2 2\n"
        tail = f"3 3 1\n{ACTION_PROTOCOL} 17 2 5 3\n-2\n2 2 2\n3 2 1\n3 3 1\n{ACTION_PROTOCOL} 17 3 0 0\n"
        padding = " \t" * 70000
        proc = self.run_wire(head + "3" + padding + "2 1\r\n" + tail)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        _, first, second, done = proc.stdout.splitlines()
        self.assertEqual(first.split()[:4], ["preimage", str(ACTION_PROTOCOL), "17", "1"])
        self.assertEqual(second.split()[:4], ["preimage", str(ACTION_PROTOCOL), "17", "2"])
        self.assertEqual(first.split()[4:], second.split()[4:])
        self.assertEqual(done.split()[:4], ["finished", str(ACTION_PROTOCOL), "17", "3"])
        for damaged in ("3 2" + padding + "1 1\n" + tail, "3 2" + padding + "1"):
            failed = self.run_wire(head + damaged)
            self.assertNotEqual(failed.returncode, 0)
            self.assertNotIn(f"preimage {ACTION_PROTOCOL}", failed.stdout)
            self.assertNotIn(f"finished {ACTION_PROTOCOL}", failed.stdout)

    def test_header_and_payload_split_across_pipe_writes(self):
        with subprocess.Popen(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(f"{ACTION_PROTOCOL} 17 0 0 0\n".encode("ascii"))
                proc.stdin.flush()
                self.assertTrue(proc.stdout.readline().startswith(f"ready {ACTION_PROTOCOL} 17 0 ".encode("ascii")))
                for part in (f"{ACTION_PROTOCOL} 17 1 ".encode("ascii"), b"9 3\n1\n0 1 0\n1 2 ",
                             f"2\n1 2 2\n{ACTION_PROTOCOL} 17 2 0 0\n".encode("ascii")):
                    proc.stdin.write(part)
                    proc.stdin.flush()
                    time.sleep(0.05)
                proc.stdin.close()
                reply, end = proc.stdout.read().splitlines()
                self.assertTrue(reply.startswith(f"minima {ACTION_PROTOCOL} 17 1 ".encode("ascii")))
                self.assertTrue(end.startswith(f"finished {ACTION_PROTOCOL} 17 2 ".encode("ascii")))
                self.assertEqual(proc.wait(timeout=30), 0)
            finally:
                if proc.poll() is None:
                    proc.terminate()
        self.assertNotEqual(self.run_wire(f"{ACTION_PROTOCOL} 17 1 0 0").returncode, 0)

    def test_proof_and_version_not_interchangeable(self):
        session = dict(common_action_version=57, native_action_category=self.identity)
        old = dict(self.identity, protocol=22, operations=ACTION_OPERATIONS[:75])
        self.assertFalse(verify_ticket(None, dict(common_action_version=56, native_action_category=old), isolated=True))
        with self.assertRaises(ValueError):
            verify_ticket(None, dict(session, native_action_category=old), isolated=True)
        with self.assertRaises(ValueError):
            verify_ticket(None, dict(session, common_action_version=56), isolated=True)
        self.assertFalse(verify_ticket(None, session, isolated=True))
        for bad in (dict(version=2), dict(protocol=21),
                    *(dict(operations=ACTION_OPERATIONS[:i]+ACTION_OPERATIONS[i+1:])
                      for i in range(len(ACTION_OPERATIONS)))):
            with self.assertRaises(ValueError):
                verify_ticket(None, dict(session, native_action_category=dict(self.identity, **bad)), isolated=True)
