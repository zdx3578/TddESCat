"""Synthetic checks. No test invokes the SDK or creates a validation sample."""

from collections import Counter
from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import gzip
import io
import tarfile
import tempfile
import unittest

from tests.bench.v21_unseen_audit import family, verify_dispatch
from tests.bench.v21_unseen_archive import compare_rows, extract
from tests.bench.v21_unseen_metrics import Families, Novelty, Totals, score, summary
from tests.bench.v21_unseen_protocol import (
    ARMS, RESET, Issue, Lineage, Reply, Sampler, canonical, check_members, events, parse_prediction, validate_reply,
)
from tests.bench.v21_unseen_register import bank_sources, policy
from tests.bench.v21_unseen_stream import Commitment, Output, Panel, Prefix, collect, compare, member_scope


def reply(colour=0, menu=(3,), step=0):
    return Reply(step, ("NOT_FINISHED", 0, 2, 2), menu, bool(step), bytes((colour, 0, 0, 0)))


def public(issue, level, value, state="NOT_FINISHED", menu=(3,)):
    frame = [[value, 0], [0, 0]]
    return dict(action_input=dict(id=issue.command[0], data={}), state=state, full_reset=issue.command == RESET,
                levels_completed=level, available_actions=list(menu), frame=[frame, frame])


class PartialFiles:
    """Write one prediction ahead of the corresponding synthetic public call."""

    def __init__(self, stack, arm, root, sequence):
        self.arm = arm
        self.sequence = sequence
        path = root / arm
        path.mkdir()
        self.rows = {k: stack.enter_context((path / k).open("xb"))
                     for k in ("frozen.tsv", "programs.tsv", "members.jsonl")}
        self.rows["frozen.tsv"].write(b"capture\tstep\taction\tcolumn\trow\tgenerated\n")
        self.rows["programs.tsv"].write(b"capture\tstep\tbindings\theld\n")
        self.output = Output(stack, path, arm, set())

    def send(self, message):
        if message.startswith("receipt "):
            self.sequence.append(("receipt", self.arm))

    def offer(self, item):
        self.expected = item

    def issue(self, name, item, before, sources):
        if self.expected != item:
            raise AssertionError("signed another command")
        if item.command != RESET:
            command = "\t".join(map(str, item.command))
            a = before.image[0]
            value = f"0,0,{a},{a+1}"
            self.rows["frozen.tsv"].write(f"{name}\t{item.step}\t{command}\t{value}\n".encode())
            self.rows["programs.tsv"].write(f"{name}\t{item.step}\t-\t0\n".encode())
            note = dict(name=name, step=item.step, command=item.command, input=sha256(before.image).hexdigest(),
                        reads=[], bindings=[], proposed=[], removed=[])
            self.rows["members.jsonl"].write(canonical(note) + b"\n")
            for stream in self.rows.values():
                stream.flush()
        self.sequence.append(("issue", self.arm))
        return self.output.take(name, item, before, sources)

    def finish(self):
        self.output.finish()


class SyntheticStream:
    def __init__(self, log):
        self.log = log
        self.calls = 0

    def call(self, name, issue):
        if self.log[-len(ARMS):] != [("issue", arm) for arm in ARMS]:
            raise AssertionError("a public call preceded a commitment")
        self.log.append(("public", issue.step))
        self.calls += 1
        if issue.command == RESET:
            return public(issue, 0, 0) if not issue.step else public(issue, 1, 3, menu=(7,))
        if issue.step == 3:
            return public(issue, 1, 3, "GAME_OVER", ())
        if issue.step == 6:
            return public(issue, 2, 5, "WIN", ())
        return public(issue, int(issue.step >= 2), min(4, issue.step))


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.profile = dict(policy(), commands=9, bootstrap=dict(draws=31, seed=3, lower=0.05))

    def exercise(self):
        path = self.base / "demo.jsonl.gz"
        sequence = []
        with ExitStack() as stack:
            panel = Panel([PartialFiles(stack, k, self.base, sequence) for k in ARMS], self.profile["panel_width"])
            source = SyntheticStream(sequence)
            n = collect(panel, source, path, self.profile["seed"], 0, self.profile)
            panel.finish()
            self.assertEqual(source.calls, 8)
            self.assertEqual(n, 6)
            self.assertEqual(panel.counts, dict(reset=2, dispatch=6, continuous=2))
        return path

    def audit(self, path):
        index = self.base / "known.bin"
        index.write_bytes(b"")
        totals = Totals(["demo"], ARMS, self.profile)
        covered, rebuilt = Counter(), Counter()
        with ExitStack() as stack:
            readers = {arm: Output(stack, self.base / arm, arm, set()) for arm in ARMS}
            n = family(path, 0, self.profile, readers, Novelty(index, 0), totals, io.BytesIO(), covered,
                       rebuilt, True)
            for reader in readers.values():
                reader.finish()
        return n, covered, rebuilt, totals.report()

    def test_all_arms_before_each_public_step_then_independent_reconstruction(self):
        path = self.exercise()
        n, counts, rebuilt, summary_data = self.audit(path)
        self.assertEqual(n, 6)
        self.assertEqual(counts, dict(reset=2, dispatch=6, ordinary=5, isolated=1, continuous=2,
                                      excluded_dispatch=4))
        self.assertEqual(rebuilt, dict(receipts=8, anchors=2, windows=14, endpoints=6))
        observed = summary_data["all"]["methods"]["marker"]
        self.assertEqual(observed["nonempty"], 1)
        self.assertEqual(observed["exact"], 1)
        self.assertEqual(observed["wrong"], 1)
        self.assertEqual(observed["marker_issued"], 0)
        lower = summary_data["all"]["uncertainty"]["rates"]["main"]["exact_rate"]["lower"]
        self.assertIsNone(lower)
        self.assertEqual(len(list(events(path))), 16)

    def test_receipt_cannot_rewrite_previous_commitment(self):
        path = self.exercise()
        trace = self.base / "marker" / "members.jsonl"
        trace.write_bytes(trace.read_bytes().replace(b'"reads":[]', b'"reads": []', 1))
        with self.assertRaisesRegex(ValueError, "pre-step"):
            self.audit(path)

    def test_missing_arm_cannot_issue_a_receipt(self):
        log = []
        with ExitStack() as stack:
            arms = [PartialFiles(stack, k, self.base, log) for k in ARMS]
            source = SyntheticStream(log)

            def broken(*_):
                raise RuntimeError("no signing acknowledgement")

            arms[-1].issue = broken
            with self.assertRaisesRegex(RuntimeError, "signing"):
                collect(Panel(arms, 2), source, self.base / "bad.jsonl.gz", self.profile["seed"], 0, self.profile)
            self.assertEqual(source.calls, 0)

    def test_reject_truncation_future_sources_and_echo_mismatch(self):
        path = self.exercise()
        rows = gzip.decompress(path.read_bytes()).splitlines()
        path.write_bytes(gzip.compress(b"\n".join(rows[:-1])))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            list(events(path))
        command = Issue(1, (3, -1, -1), {})
        other = public(Issue(1, (2, -1, -1), {}), 0, 2)
        with self.assertRaisesRegex(ValueError, "echo"):
            validate_reply(other, command, reply())
        p = Prefix()
        p.issue(Issue(0, RESET, {}))
        with self.assertRaisesRegex(ValueError, "unsettled"):
            p.issue(command)

    def test_policy_uses_the_visible_menu_and_only_local_rng(self):
        p = policy()
        sample = Sampler(p["seed"], 1, p["run_lengths"])
        other = Sampler(p["seed"], 1, p["run_lengths"])
        frame = reply(menu=(6, 7, 1, 4))
        actions = [sample.choose(frame) for _ in range(200)]
        self.assertEqual(actions, [other.choose(frame) for _ in actions])
        self.assertEqual({a[0] for a in actions}, {1, 4, 6})
        self.assertTrue(all(0 <= x < 2 and 0 <= y < 2 for code, x, y in actions if code == 6))
        self.assertEqual(sample.choose(reply(menu=(7,))), (7, -1, -1))
        with self.assertRaisesRegex(ValueError, "policy divergence"):
            verify_dispatch(Issue(1, (1, -1, -1), {}), {}, sample, type("P", (), {"prior": reply()})())

    def test_historical_inputs_and_root_families_are_kept_distinct(self):
        old = Lineage()
        move = Issue(1, (3, -1, -1), {})
        key = old.identify(reply(), move)
        index = self.base / "known.bin"
        index.write_bytes(b"".join(key))
        novel = Novelty(index, 1)
        self.assertEqual(novel.classify(key), ("all",))
        later = old.identify(reply(1), move)
        self.assertEqual(novel.classify(later), ("all", "new_prefix", "new_input"))
        same_input = Lineage().identify(reply(1), move)
        self.assertEqual(novel.classify(same_input), ("all", "new_prefix"))
        old.identify(None, Issue(1, RESET, {}))
        other = old.identify(reply(2), move)
        self.assertIn("novel_family", novel.classify(other))
        self.assertEqual(novel.classify(other), ("all",))
        groups = Families(("a", "b", "c"))
        groups.observe("a", key)
        groups.observe("b", key)
        groups.observe("c", other)
        self.assertEqual(groups.names["a"], groups.names["b"])
        self.assertNotEqual(groups.names["a"], groups.names["c"])
        with self.assertRaisesRegex(ValueError, "truncated"):
            Novelty(index, 2)

    def test_direct_injection_requires_an_approved_development_label(self):
        label = "dev/" + "e" * 64 + "/8"
        bank = self.base / "rule.jsonl"
        record = dict(signature="rule", receipts=[dict(event=label)])
        bank.write_bytes(canonical(record) + b"\n")
        self.assertEqual(bank_sources(bank, {label}), {label})
        with self.assertRaisesRegex(ValueError, "unregistered"):
            bank_sources(bank, {"other"})
        frame = reply(4)
        step = Issue(4, (3, -1, -1), {})
        group = dict(kind="marker", status="issued", reads=["3"], support=[label],
                     counterexamples=[], edits=[[0, 0, 0, 4, 5]], held=[[0, 1, 0, 0, 0]])
        entry = dict(name="test", step=step.step, command=list(step.command), reads=["0", "3"],
                     input=sha256(frame.image).hexdigest(), proposed=[], removed=[], bindings=[group])

        def verify(which, bank_labels):
            check_members(entry, which, "test", step, frame, {"0", "3"}, bank_labels)

        verify("injected", {label})
        for mode in ("marker", "route", "masked", "main"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                verify(mode, {label})
        with self.assertRaises(ValueError):
            verify("injected", {"other"})
        group["support"] = ["3"]
        verify("marker", set())
        with self.assertRaisesRegex(ValueError, "injection"):
            verify("injected", {label})
        group["reads"].append("4")
        with self.assertRaisesRegex(ValueError, "future"):
            verify("marker", set())
        group["reads"].pop()
        with self.assertRaisesRegex(ValueError, "non-evidence"):
            member_scope(Commitment("", (), entry), Prefix())
        different = deepcopy(group)
        different["edits"][0][-1] = 6
        entry["bindings"].append(different)
        with self.assertRaisesRegex(ValueError, "incompatible"):
            verify("marker", set())
        entry["bindings"].pop()
        group["held"][0][-1] = 3
        with self.assertRaisesRegex(ValueError, "hold"):
            verify("marker", set())

    def test_unknown_and_hold_are_distinct_and_do_not_pass_undefined_rates(self):
        prior = reply(1)
        answer = {}
        for status in ("hold", "unknown"):
            row = Commitment("digest", parse_prediction(status, prior), dict(bindings=[]))
            counts = score(row, set(), prior)
            self.assertEqual(counts["certified_empty"], int(status == "hold"))
            self.assertEqual(counts["empty_unknown"], int(status == "unknown"))
            self.assertIsNone(summary(counts, 95)["point_gate"])
            answer["masked" if status == "hold" else "route"] = row
        with self.assertRaisesRegex(ValueError, "mask"):
            compare(answer)
        for invalid in ("0,0,1,1", "0,0,1,3 0,0,1,2", "0,0,3,2", "4,0,1,3"):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                parse_prediction(invalid, prior)

    def test_paired_bootstrap_uses_whole_game_families(self):
        totals = Totals(["a", "b"], ("marker", "route"), self.profile)
        after = reply(1, step=1)
        step = Issue(1, (3, -1, -1), {})
        hit = frozenset({(0, 0, 0, 1)})
        correct = Commitment("", ("write", hit), dict(bindings=[]))
        silent = Commitment("", ("unknown", frozenset()), dict(bindings=[]))
        for name in ("a", "b"):
            totals.add(name, step, dict(marker=correct, route=silent), after, hit, ("all",))
        data = totals.report()["all"]
        self.assertEqual(data["comparisons"]["marker-route"]["fixed"], 2)
        self.assertEqual(data["methods"]["marker"]["point_gate"], True)
        self.assertEqual(data["uncertainty"]["rates"]["marker"]["exact_rate"]["lower"], 100)
        self.assertIsNone(data["uncertainty"]["rates"]["route"]["precision"]["lower"])


class PortableCapture(unittest.TestCase):
    def test_repacked_rows_and_lost_tail(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = Path(temp) / "one", Path(temp) / "two"
            a.write_bytes(gzip.compress(b"1\n2\n", mtime=1))
            b.write_bytes(gzip.compress(b"1\n2\n", mtime=2))
            compare_rows(a, b)
            for raw in (b"1\n", b"1\n3\n"):
                b.write_bytes(gzip.compress(raw))
                with self.assertRaises(ValueError):
                    compare_rows(a, b)

    def test_archive_does_not_follow_links_or_replace_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "pack.tar.xz"
            for flag in (tarfile.SYMTYPE, tarfile.REGTYPE):
                with tarfile.open(path, mode="w:xz") as archive:
                    record = tarfile.TarInfo("pack.tar.xz")
                    record.type = flag
                    archive.addfile(record)
                with self.assertRaises(ValueError):
                    extract(path, Path(temp))


if __name__ == "__main__":
    unittest.main()
