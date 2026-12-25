"""Public protocol fixtures only. No SDK imports or game simulator are needed."""

from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import json
import unittest

from tests.bench.v21_control_archive import Frame, Opportunity, planned_cost
from tests.bench.v21_control_metrics import (
    conditional_bounds, current_counts, forecast_stats, old_counts, summarize_bounds,
)
from tests.bench.v21_control_protocol import RESET, Forecast, Receipt, canonical, digest, save
from tests.bench.v21_control_register import selected_games
from tests.bench.v21_control_replay import SDKFailure, execute_branch
from tests.bench.v21_control_review import (
    Breakdown, prefix_windows, previous_cost, verified_game, verified_result,
)
from tests.bench.v21_control_signatures import issuance, reversed_order, validate_scores
from tests.bench.v21_control_trials import checkpoint


CONTROL = (1, -1, -1)
KEY = (2, -1, -1)
CLICK = (6, 0, 0)
ALTERNATIVE = (6, 1, 0)
ISOLATED = (7, -1, -1)
MENU = (1, 2, 6)
BEFORE = bytes([1, 2, 0, 4])
AFTER = bytes([3, 4, 0, 4])
EDITS = ((0, 0, 1, 3), (1, 0, 2, 4))


def packet(command, pixels, *, state="NOT_FINISHED", level=0, menu=MENU):
    a, x, y = command
    return Receipt(dict(state=state, levels_completed=level, win_levels=2, full_reset=a == 0,
                        available_actions=list(menu), action_input=dict(id=a, data=dict(x=x, y=y) if a == 6 else {})),
                   2, 2, pixels)


def fixture():
    rows = [(RESET, packet(RESET, BEFORE, menu=(7,))),
            (ISOLATED, packet(ISOLATED, BEFORE, state="GAME_OVER", menu=())),
            (RESET, packet(RESET, BEFORE)), (KEY, packet(KEY, AFTER + BEFORE))]
    frames = []
    chain = b""
    for i, (command, image) in enumerate(rows):
        chain = sha256(chain + canonical(command) + image.fingerprint()).digest()
        frames.append(Frame(command, image, chain.hex(), int(i == 3), int(i >= 1)))
    question = Opportunity("fixture", 3, 4, rows[-1][1], CLICK, CONTROL, (CONTROL, CLICK, ALTERNATIVE),
                           EDITS, 0, 0, 0, Forecast("write", frozenset(EDITS), frozenset()),
                           packet(CLICK, AFTER), packet(CONTROL, BEFORE))
    entry = dict(capture="fixture", step=3, input=sha256(BEFORE).hexdigest(), action=list(CLICK),
                 baseline=list(CONTROL), target=[[0, *e] for e in EDITS],
                 commands=[list(c) for c in question.commands], selected=list(ALTERNATIVE), reason="fixture",
                 forecasts=[dict(command=list(c), reads=["2"], held=[], generated=v) for c, v in zip(
                     question.commands, ("hold", "0,0,1,3", "0,0,1,3 1,0,2,4"), strict=True)])
    return frames, question, entry


class ScriptedPublicRecords:
    """Yield fixed packets in test order. A prefix cannot be reused after the last check."""

    def __init__(self, frames, replies):
        self.tape = [(f.command, f.reply) for f in frames]
        self.replies = replies
        self.starts = self.calls = 0
        self.index = 0

    def start(self, game):
        assert game == "fixture"
        self.starts += 1
        self.index = 1
        return self.tape[0][1]

    def apply(self, command):
        self.calls += 1
        if self.index < len(self.tape):
            required, reply = self.tape[self.index]
            assert command == required
        else:
            assert self.index == len(self.tape)
            reply = self.replies[command]
        self.index += 1
        return reply


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.frames, self.question, self.entry = fixture()
        q = self.question
        self.source = ScriptedPublicRecords(self.frames, {CLICK: q.receipt, CONTROL: q.rival,
                                                          ALTERNATIVE: packet(ALTERNATIVE, AFTER)})

    def signed(self, **changes):
        return self.question.bind(dict(self.entry, **changes))

    def group(self, **changes):
        s = self.signed(**changes)
        return [(self.question, s, self.question.branches(s, "replay-all"), "fixture-signed-row")]

    def replay(self, command):
        result = execute_branch(self.source, self.frames, self.question, command)
        return verified_result(result, self.frames, self.question, command, prefix_windows(self.frames))

    def measured(self, **changes):
        results = {c: self.replay(c) for c in self.question.commands}
        return current_counts(self.question, self.signed(**changes), results, "replay-all")

    def test_freeze_preserves_opportunities_and_all_candidates(self):
        for changed in (dict(step=4), dict(input="wrong"), dict(capture="other"), dict(target=[]),
                        dict(commands=self.entry["commands"][1:]), dict(forecasts=self.entry["forecasts"][:-1]),
                        dict(selected=list(KEY)), dict(baseline=list(ALTERNATIVE)), dict(action=list(ALTERNATIVE))):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.signed(**changed)
        for change in (dict(reads=[3]), dict(generated="0,0,3,1"), dict(held=[[0, 0, 0, 1, 1]])):
            forecasts = deepcopy(self.entry["forecasts"])
            forecasts[-1].update(change)
            with self.assertRaises(ValueError):
                self.signed(forecasts=forecasts)

    def test_originally_unpaired_or_isolated_commands_never_gain_control_credit(self):
        question = replace(self.question, action=ISOLATED, baseline=ISOLATED, target=(), commands=(ISOLATED,),
                           before=self.frames[0].reply, receipt=self.frames[1].reply, rival=None)
        row = dict(self.entry, action=list(ISOLATED), baseline=list(ISOLATED), commands=[list(ISOLATED)],
                   selected=None, forecasts=[], target=[])
        proposal = question.bind(row)
        self.assertFalse(question.branches(proposal, "replay-all"))
        old = old_counts(question)
        self.assertEqual((old["isolated"], old["no_target"], old["comparable"]), (1, 1, 0))
        with self.assertRaises(ValueError):
            question.bind(dict(row, selected=list(ISOLATED)))
        with self.assertRaises(ValueError):
            execute_branch(self.source, self.frames, question, ISOLATED)

    def test_independent_target_counts_include_unknown_and_all_rival_answers(self):
        scores = [
            dict(hit=0, contradicted=2, shared=0, distinct=0, unknown=0, status="comparison"),
            dict(hit=1, contradicted=0, shared=0, distinct=1, unknown=1, status="unknown"),
            dict(hit=2, contradicted=0, shared=0, distinct=2, unknown=0, status="covered"),
        ]
        row = dict(self.entry, compared=5, matches=3, strict="supported", scores=scores)
        total = validate_scores(self.question, self.signed(), row)
        self.assertEqual((total["projected"], total["matches"]), (5, 3))
        for change in (dict(compared=6), dict(matches=4), dict(strict="refuted"), dict(scores=scores[:-1])):
            with self.assertRaises(ValueError):
                validate_scores(self.question, self.signed(), dict(row, **change))
        scores[0]["shared"] = 1
        with self.assertRaises(ValueError):
            validate_scores(self.question, self.signed(), row)

    def test_order_check_binds_frozen_rows_and_all_bytes_but_not_compression_headers(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            live = root / "live"
            live.mkdir()
            inputs = {}
            for name in ("identity.json", "fixture.jsonl.gz"):
                path = live / name
                path.write_bytes(b"input")
                inputs[name] = digest(path)
            archive = dict(games=["fixture"])

            def write(directory, order, row, timestamp):
                out = root / directory
                out.mkdir()
                raw = canonical(row) + b"\n"
                signed = out / "signed.jsonl.gz"
                signed.write_bytes(gzip.compress(raw, mtime=timestamp))
                for name in ("native.txt", "programs.tsv", "conflicts.tsv"):
                    (out / name).write_bytes(b"fixture")
                (out / "frozen.tsv").write_text("capture\tstep\taction\tcolumn\trow\tgenerated\n"
                                                "fixture\t3\t6\t0\t0\t0,0,1,3\n")
                files = {p.name: digest(p) for p in out.iterdir()}
                save(out / "issued.json", dict(order=order, source={"tool": "fixture"}, seal=sha256(raw).hexdigest(),
                                               results=files, games={"fixture": {}}, totals={}, history=inputs))
                return signed

            original = write("a", "direct", self.entry, 1)
            reverse = write("b", "reverse", self.entry, 2)
            first = issuance(root, original, archive)
            second = reversed_order(root, original, archive, first, reverse)
            self.assertEqual(first["seal"], second["seal"])
            self.assertNotEqual(digest(original), digest(reverse))
            changed = write("c", "reverse", dict(self.entry, selected=list(CLICK)), 3)
            with self.assertRaises(ValueError):
                reversed_order(root, original, archive, first, changed)
            (original.parent / "native.txt").write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                issuance(root, original, archive)

    def test_aliases_are_deduplicated_only_at_same_prefix(self):
        same = self.signed(selected=list(CLICK))
        branches = self.question.branches(same, "selected")
        self.assertEqual(branches, {CONTROL: ["baseline"], CLICK: ["old", "new"]})
        self.assertEqual(self.question.branches(same, "replay-all")[ALTERNATIVE], ["alternative"])
        other = self.measured(selected=list(CONTROL))
        self.assertEqual((other["new_same_command"], other["fixed"], other["fixed_strict"]), (1, 1, 0))

    def test_action7_reset_and_full_window_reproduced_for_every_branch(self):
        costs = Counter()
        for command in self.question.commands:
            counts = self.replay(command)["costs"]
            self.assertEqual((counts["matched"], counts["windows"]), (4, 6))
            costs.update(counts)
        estimate = planned_cost(self.frames, self.question, 3)
        self.assertEqual({k: costs[k] for k in estimate}, estimate)
        self.assertEqual((self.source.starts, costs["resets"], costs["isolated"], costs["ordinary"]), (3, 6, 3, 6))

    def test_prefix_divergence_stops_before_intervention_even_when_final_frame_agrees(self):
        for changed, field in ((packet(KEY, BEFORE + BEFORE), "pixel"),
                               (packet(KEY, AFTER + BEFORE, menu=(2, 1, 6)), "available_actions"),
                               (packet(KEY, AFTER + BEFORE, level=1), "levels_completed"),
                               (packet(KEY, AFTER + BEFORE, state="WIN"), "state")):
            self.source.tape[-1] = KEY, changed
            result = self.replay(CLICK)
            self.assertEqual((result["status"], result["difference"]["field"]), ("divergence", field))
            self.assertEqual(result["costs"]["interventions"], 0)
            self.assertEqual(result["at"], 3)
            self.assertEqual(self.source.index, 4)

    def test_sdk_errors_preserve_unresolved_status_on_both_sides_of_prefix(self):
        def unavailable(command):
            raise SDKFailure("no public response")
        self.source.apply = unavailable
        result = self.replay(CLICK)
        self.assertEqual((result["status"], result["at"], result["costs"]["failed_calls"]), ("sdk_error", 1, 1))
        self.assertIsNone(result["receipt"])
        self.source.apply = lambda c: unavailable(c) if c == CLICK else ScriptedPublicRecords.apply(self.source, c)
        final = self.replay(CLICK)
        self.assertEqual((final["status"], final["at"], final["costs"]["interventions"]), ("sdk_error", 4, 1))
        active = self.measured(selected=list(CLICK))
        self.assertEqual((active["new_incomparable"], active["sdk_error"], active["fixed"]), (1, 1, 1))
        self.assertEqual((active["diag_joint"], active["diag_unresolved"]), (1, 1))

    def test_terminal_echo_and_receipt_shape_are_verified(self):
        self.source.replies[CLICK] = packet(ALTERNATIVE, AFTER)
        self.assertEqual(self.replay(CLICK)["status"], "invalid_reply")
        with self.assertRaises(ValueError):
            Receipt.unpack(dict(self.question.receipt.pack(), width=3))
        bad = execute_branch(self.source, self.frames, self.question, CONTROL)
        for edit in (dict(costs={}), dict(at=2), dict(chain="modified"), dict(status="divergence")):
            with self.assertRaises(ValueError):
                verified_result(dict(bad, **edit), self.frames, self.question, CONTROL, prefix_windows(self.frames))

    def test_historical_bounds_keep_unseen_branches_unknown(self):
        q = self.question
        previous = old_counts(q)
        same = conditional_bounds(q, self.signed(selected=list(CLICK)), previous)
        self.assertEqual((same["strict_lower"], same["strict_upper"], same["joint_upper"]), (1, 1, 0))
        proposal = conditional_bounds(q, self.signed(), previous)
        self.assertEqual((proposal["strict_lower"], proposal["joint_lower"], proposal["joint_upper"]), (0, 0, 1))
        summary = summarize_bounds({"one": same, "other": proposal})
        self.assertEqual(summary["rates"]["strict"]["lower"]["d"], 2)
        self.assertEqual(summary["measured_new_sessions"], 0)
        missing = deepcopy(self.entry["forecasts"])
        missing[-1]["generated"] = "unknown"
        excluded = conditional_bounds(q, self.signed(forecasts=missing), previous)
        self.assertEqual((excluded["strict_upper"], excluded["joint_upper"]), (1, 0))
        overlap = replace(q, rival=packet(CONTROL, AFTER))
        bounded = conditional_bounds(overlap, self.signed(), old_counts(overlap))
        self.assertEqual((bounded["strict_upper"], bounded["joint_upper"]), (0, 0))

    def test_no_alternative_reduces_menu_ceiling_even_without_a_rival_hit(self):
        limited = replace(self.question, commands=(CONTROL, CLICK), receipt=packet(CLICK, BEFORE))
        old = old_counts(limited)
        self.assertEqual((old["upper"], old["menu_upper"], old["limited"]), (1, 0, 1))
        shared = replace(limited, rival=packet(CONTROL, AFTER))
        blocked = old_counts(shared)
        self.assertEqual((blocked["blocked"], blocked["limited"], blocked["menu_upper"]), (1, 0, 0))
        larger = replace(limited, commands=self.question.commands)
        self.assertEqual(old_counts(larger)["menu_upper"], 1)

    def test_strict_success_requires_zero_rival_hits_and_complete_target(self):
        clean = self.measured()
        self.assertEqual((clean["new_strict"], clean["new_joint"], clean["new_confirmed_unique"]), (1, 1, 1))
        self.assertEqual((clean["joint_fixed"], clean["reforecast_strict"], clean["reforecast_joint"]), (1, 1, 0))
        self.source.replies[CONTROL] = packet(CONTROL, bytes([3, 2, 0, 4]))
        overlap = self.measured()
        self.assertEqual((overlap["new_strict"], overlap["new_false_unique"], overlap["new_blocked"]), (0, 1, 1))
        self.assertEqual((overlap["diag_upper_strict"], overlap["reference_changed"]), (0, 1))

    def test_explicit_hold_scope_and_endpoint_values(self):
        one = Forecast("unknown", frozenset(), frozenset([(0, 0, 1, 1)]))
        self.assertEqual(one.answer(EDITS), (False, None))
        _, response = forecast_stats(self.question, CONTROL, one, self.question.rival)
        self.assertEqual((response["exact"], response["answered"], response["known_correct"]), (0, 0, 1))
        different = Forecast("write", frozenset([(0, 0, 1, 8)]), frozenset([(1, 0, 2, 2)]))
        _, response = forecast_stats(self.question, CONTROL, different, self.question.rival)
        self.assertEqual((response["target_exact"], response["hit_set_exact"]), (0, 1))
        forecasts = deepcopy(self.entry["forecasts"])
        forecasts[0]["generated"] = "unknown"
        stats = self.measured(forecasts=forecasts)
        self.assertEqual((stats["new_predicted_unique"], stats["new_missed_unique"], stats["new_joint"]), (0, 1, 1))

    def test_boundary_withdrawal_and_missing_selection_stay_in_denominator(self):
        for change, key in ((dict(selected=None), "new_no_proposal"), (dict(selected_target=[]), "new_changed_target")):
            n = self.measured(**change)
            self.assertEqual((n[key], n["fixed"], n["fixed_joint"], n["diag_joint"]), (1, 1, 0, 1))
        self.source.replies[ALTERNATIVE] = packet(ALTERNATIVE, AFTER, level=1)
        boundary = self.measured()
        self.assertEqual((boundary["selected_progressed"], boundary["new_incomparable"],
                          boundary["fixed"], boundary["new_joint"]), (1, 1, 1, 0))

    def test_selected_shards_use_fixed_order(self):
        source = dict(games=["a", "b", "c"])
        self.assertEqual(selected_games(source, ["c", "a"]), ["a", "c"])
        for names in ([], ["d"], ["a", "a"]):
            with self.assertRaises(ValueError):
                selected_games(source, names)

    def test_review_and_verified_skip_reject_tampering(self):
        with TemporaryDirectory() as folder:
            destination = Path(folder)
            args = (destination, "fixture", "seal", self.frames, self.group())
            state, result = checkpoint(*args, lambda p: self.source)
            self.assertEqual(state, "finished")
            self.assertEqual(result["sessions"], 3)
            state, _ = checkpoint(*args, lambda p: self.fail("reopened session"))
            self.assertEqual(state, "verified_skip")
            self.assertEqual(self.source.starts, 3)
            current = destination / result["attempt"]
            stream = BytesIO()
            summary = Breakdown("replay-all", stream)
            verified_game(current, *args[1:], summary.observe)
            self.assertEqual(json.loads(stream.getvalue())["measured"]["fixed_joint"], 1)
            self.assertEqual(summary.actual.report()["rates"]["joint"]["d"], 1)
            pointer = destination / "complete.json"
            pointer.rename(destination / "interrupted")
            state, _ = checkpoint(*args, lambda p: self.fail("recovered session should not run twice"))
            self.assertEqual(state, "recovered")
            with (current / "branches.jsonl.gz").open("ab") as out:
                out.write(b"junk")
            with self.assertRaises(ValueError):
                checkpoint(*args, lambda p: self.fail("corrupt completion cannot be silently overwritten"))

    def test_interruption_preserves_previous_cost_lower_bound(self):
        with TemporaryDirectory() as folder:
            destination = Path(folder)
            args = (destination, "fixture", "seal", self.frames, self.group())
            incomplete = ScriptedPublicRecords(self.frames, {CONTROL: self.question.rival})
            with self.assertRaises(KeyError):
                checkpoint(*args, lambda p: incomplete)
            self.assertFalse((destination / "complete.json").exists())
            state, result = checkpoint(*args, lambda p: self.source)
            self.assertEqual(state, "finished")
            old = previous_cost(destination, result["attempt"])
            self.assertEqual((old["attempts"], old["sessions"], old["unfinished_session"]), (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
