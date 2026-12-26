from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.bench import v21_persist_review as review
from tests.bench.v21_advance_compare import Sample
from tests.bench.v21_persist_check import conditions, evidence_held
from tests.bench.v21_persist_diagrams import Account, coordinates, projection, quotient, vectors
from tests.bench.v21_persist_past import Copies, read_cycles
from tests.bench.v21_persist_roles import basis, contact_answers, track_answers


def sample(i, before, after, width, command=(4, -1, -1)):
    return Sample("sample", i, command, b"prior", b"after", b"order", b"prestate",
                  b"episode", b"prefix", (), None, before, after, width)


def clock_fixture():
    def frame(n):
        return bytes([2])*n + bytes(19-n)

    tape = [sample(j, frame(j//2), frame((j+1)//2), 19) for j in range(1, 12)]
    old = dict(clocks="always,3:4,1:2:3:4:5:6")
    new = dict(axes="0,0,1,0,19,0,2,interval,3,1,1,3", cycles="1,2,2,6",
               clocks="always,3:4:4:5:5:6,1:2:3:4:5:6")
    return tape, old, new


def contact_fixture():
    def image(start):
        result = bytearray(23*7)
        for x, ink in ((start, 4), (18, 2)):
            for i in range(3):
                for j in range(3):
                    result[(2+j)*23+x+i] = ink if (i, j) == (1, 1) else 6
        return bytes(result)

    tape = [sample(i, image((i-1)*3+1), image(i*3+1), 23) for i in range(1, 4)]
    shape = "0:0;0:1;0:2;1:0;1:2;2:0;2:1;2:2"
    spec = ["contact", "1:2", shape, "1:1", "6", "4", "2", "4:-1:-1:3:0"]
    return tape, spec


def track_fixture():
    def image(x, y, shadow=None):
        frame = bytearray(13*7)
        for i, j in ((0, 0), (1, 0), (0, 1)):
            frame[(j+y)*13+x+i] = 3
            if shadow:
                frame[(j+shadow[1])*13+shadow[0]+i] = 8
        return bytes(frame)

    home = image(1, 1)
    right = image(5, 1)
    second = image(1, 4, (5, 1))
    tape = [sample(1, home, right, 13), sample(2, right, home, 13, (5, -1, -1)),
            sample(3, home, second, 13, (2, -1, -1)), sample(4, second, second, 13)]
    spec = ["track", "1:2:3", "0:0;0:1;1:0", "3", "8", "5:-1:-1", "2", "2:-1:-1:0:3;4:-1:-1:4:0"]
    return tape, spec


class TestDiagrams(TestCase):
    def test_same_sites_different_values(self):
        account = Account()
        a, b = {(0, 0): 4}, {(0, 0): 7}
        self.assertFalse(projection(account, "contact_site", a, b, [(1, 1, 1, 0)]))
        self.assertEqual(account.logical["pullback"], 1)
        self.assertEqual(account.logical["equalizer"], 0)

    def test_site_without_partner(self):
        account = Account()
        self.assertFalse(projection(account, "track_site", {(1, 1): 4}, {(2, 2): 4}, [(1, 1, 0, 0)]))

    def test_tiling_and_native_cache(self):
        account = Account()
        data = {(i, 4): 5 for i in range(65)}
        matches = [(32,)*4, (32,)*4, (1,)*4]
        self.assertTrue(projection(account, "contact_site", data, data, matches))
        self.assertEqual(account.logical["diagrams"], 3)
        self.assertEqual(account.physical["diagrams"], 2)
        self.assertEqual(account.logical["pullback"], 65)
        self.assertLess(account.logical["product"], 65**2)
        with self.assertRaises(ValueError):
            projection(Account(), "contact_site", data, data, matches[:-1])

    def test_no_repeated_members(self):
        with self.assertRaises(ValueError):
            coordinates("0:0:2;0:0:2", b"\x02", 1)
        with self.assertRaises(ValueError):
            coordinates("0:0:2", b"\x03", 1, True)
        with self.assertRaises(ValueError):
            vectors("1:2", 3)

    def test_condition_identifies_response(self):
        account = Account()
        cases = [(1, 1, 2), (2, 2, 3), (5, 1, 2)]
        self.assertTrue(quotient(account, "contact_move", cases, 2, (4, 2, 2, 2, 2, 2, 1, 1)))
        self.assertEqual(account.events["refined_unique"], 1)
        self.assertEqual(account.events["empirical"], 3)
        self.assertEqual(account.events["atoms"], 2)

    def test_empirical_ambiguity_and_empty_selection(self):
        account = Account()
        cases = [(1, 1, 2), (4, 1, 3)]
        self.assertFalse(quotient(account, "contact_move", cases, 2, (4, 2, 2, 4, 2, 2, 2, 0)))
        self.assertFalse(quotient(account, "track_hold", [(9, 2, 3)], 3, (1, 1, 1, 1, 1, 1, 0, 0)))
        self.assertEqual(account.events["ambiguous"], 1)
        self.assertEqual(account.events["uncovered"], 1)

    def test_no_new_synthetic_observations(self):
        with self.assertRaises(ValueError):
            quotient(Account(), "class", [(-1, 1, 1)], 1, (1,)*8)
        with self.assertRaises(ValueError):
            quotient(Account(), "class", [(1, 1, 1), (1, 2, 1)], 1, (1,)*8)

    def test_reject_wrong_cost(self):
        with TemporaryDirectory() as root:
            folder = Path(root)
            (folder / "stderr.log").write_text("ready version\nconditions ready version\ncondition_work 1\n")
            with self.assertRaises(ValueError):
                Account().reconcile(folder)


class TestRoleReconstruction(TestCase):
    def test_read_offset_on_a_new_pose(self):
        tape, spec = contact_fixture()
        role = basis(spec, tape[-1], tape)
        pre = tape[-1].result
        query = tape[-1].command
        pose = role.decode(pre)
        self.assertEqual(pose.active, (10, 2))
        self.assertEqual(len(pose.cells), 18)
        self.assertEqual(contact_answers("contact_move", role, pre, query), [(1, 1, 2), (2, 1, 2)])
        self.assertTrue(evidence_held(role, pre, (19, 3), 2))
        self.assertFalse(evidence_held(role, pre, (11, 3), 4))
        with self.assertRaises(ValueError):
            contact_answers("contact_all", role, pre, query)

    def test_withdraw_corrupted_member(self):
        tape, spec = contact_fixture()
        role = basis(spec, tape[-1], tape)
        image = bytearray(tape[-1].pixels)
        image[2*23+7] = 0
        with self.assertRaises(ValueError):
            role.decode(image)

    def test_no_late_or_removed_support(self):
        tape, spec = contact_fixture()
        for ids in ("1:2:3", "2:2", "0:1"):
            spec[1] = ids
            with self.assertRaises(ValueError):
                basis(spec, tape[-1], tape)
        spec[1] = "1:2"
        tape[0] = replace(tape[0], boundary="terminal")
        with self.assertRaises(ValueError):
            basis(spec, tape[-1], tape)

    def test_reject_false_motion(self):
        tape, spec = contact_fixture()
        spec[-1] = "4:-1:-1:2:0"
        with self.assertRaises(ValueError):
            basis(spec, tape[-1], tape)

    def test_no_issuance_without_cap(self):
        tape, spec = contact_fixture()
        role = basis(spec, tape[-1], tape)
        row = {"conditions": "contact,issued,1:2,7:2:6"}
        with self.assertRaises(ValueError):
            conditions(row, tape[-1].pixels, tape[-1].result, {"contact": role}, {}, {}, Counter(), set())

    def test_no_persisting_condition_after_refutation(self):
        tape, spec = contact_fixture()
        role = basis(spec, tape[-1], tape)
        args = (tape[-1].pixels, tape[-1].result, {"contact": role}, {}, {}, Counter(), set())
        row = {"conditions": "contact,unconfirmed,-,-"}
        conditions(row, *args)
        with self.assertRaises(ValueError):
            conditions(row, *args)

    def test_trajectory_period_and_visible_copies(self):
        tape, spec = track_fixture()
        role = basis(spec, tape[-1], tape)
        copies = Copies(role)
        self.assertEqual(copies.paths, [[(5, 1)]])
        self.assertEqual(copies.current, [(1, 4)])
        pose = role.decode(tape[-1].pixels)
        self.assertEqual(set(pose.others), {(5, 1)})
        self.assertEqual(copies.hypotheses("period_bound", pose, (4, -1, -1), (4, -1, -1)), [(2, 1, 1)])
        self.assertEqual(track_answers("track_return", role, tape[-1].pixels, (5, -1, -1), copies), [(2, 1, 1)])

    def test_inconsistent_period(self):
        tape, spec = track_fixture()
        spec[6] = "1:2"
        role = basis(spec, tape[-1], tape)
        with self.assertRaises(ValueError):
            Copies(role)


class TestEmpiricalCycles(TestCase):
    def test_continued_word(self):
        tape, old, new = clock_fixture()
        labels = read_cycles(tape, tape[6], old, new)
        self.assertEqual(set(labels), {"cycle_1_1", "cycle_1_2"})
        self.assertEqual(labels["cycle_1_2"][1], 1)
        self.assertEqual(labels["cycle_1_1"][1], 2)

    def test_early_termination_separates_periods(self):
        tape, old, new = clock_fixture()
        tape[4] = replace(tape[4], segment=1)
        with self.assertRaises(ValueError):
            read_cycles(tape, tape[6], old, new)

    def test_preserve_mandatory_ticks(self):
        tape, old, new = clock_fixture()
        for schedule in ("3:3:4:5:5:6", "3:4:4:5:5:5", "3:4:4:5:5"):
            altered = dict(new, clocks=new["clocks"].replace("3:4:4:5:5:6", schedule))
            with self.assertRaises(ValueError):
                read_cycles(tape, tape[6], old, altered)

    def test_no_extrapolation_without_a_valid_cycle(self):
        tape, old, new = clock_fixture()
        for record in ("", "1,2,3,6", "1,2,2,5"):
            with self.assertRaises(ValueError):
                read_cycles(tape, tape[6], old, dict(new, cycles=record))

    def test_unknowns_and_false_predictions(self):
        case = sample(1, b"\x00\x00", b"\x01\x00", 2)
        tally = Counter()
        review.second_pixels(case, None, "before", tally)
        review.second_pixels(case, {"net": "1,0,0,2", "after": "hex"}, "after", tally)
        self.assertEqual(tally["before_unknown"], 1)
        self.assertEqual(tally["before_missed"], 1)
        self.assertEqual(tally["after_missed"], 1)
        self.assertEqual(tally["after_false"], 1)
        self.assertEqual(tally["after_exact"], 0)

    def test_no_change_of_subject(self):
        with TemporaryDirectory() as root:
            (Path(root)/"summary.json").write_text("{}")
            with self.assertRaises(ValueError):
                review.selection(Path(root), None)

class TestFullVerification(TestCase):
    def test_cycle_transcript_requires_exact_original_event_partition(self):
        from hashlib import sha256
        from tests.bench.v21_persist_check import verify_conditions

        tape, old, root = clock_fixture()
        refs = ["cycle_1_2,1:2:2;2:1:1;3:2:2;4:1:1;5:2:2;6:1:1,1,4:2:2:2:2:2:1:1",
                "cycle_1_1,1:1:2;2:2:1;3:1:2;4:2:1;5:1:2;6:2:1,2,4:2:2:2:2:2:1:1"]
        root.update(basis="", conditions="", diagrams="|".join(refs), net="3,0,0,2",
                    before=sha256(tape[6].pixels).hexdigest())
        stats = verify_conditions(Account(), tape, 6, [old], [root])
        self.assertEqual(stats["extended"], 1)
        for damaged in ("", refs[0], "|".join(refs).replace("2:1:1", "2:2:1")):
            with self.assertRaises(ValueError):
                verify_conditions(Account(), tape, 6, [old], [dict(root, diagrams=damaged)])

    def test_incompatible_root_programs_are_rejected(self):
        with self.assertRaises(ValueError):
            review.origins({"model": {}}, {"model": {}, "advance": "persistent"})

    def test_withheld_or_fake_held_members_are_refused(self):
        tape, spec = contact_fixture()
        role = basis(spec, tape[-1], tape)
        image = tape[-1].result
        cells = role.decode(image).cells
        data = ";".join(f"{x}:{y}:{cells[x, y]}" for x, y in sorted(cells))
        message = f"contact,bound,1:2,{data}|contact,issued,1:2,"
        tally = Counter()
        args = image, image, {"contact": role}, {"contact": True}, {"contact": True}, tally, set()
        conditions({"conditions": message+"19:3:2"}, *args)
        self.assertEqual(tally["issued_held"], 1)
        with self.assertRaises(ValueError):
            conditions({"conditions": message+"11:3:4"}, *args)
        with self.assertRaises(ValueError):
            conditions({"conditions": message.replace("1:2", "1")+"19:3:2"}, *args)

    def test_an_abstention_is_counted_only_once_per_focus_case(self):
        start = dict(first={"endpoint_unknown": 2}, horizons={"2": {"order": False}, "5": {"endpoint": False}})
        branches = {name: (start, [{}]) for name in ("state", "persistent")}
        counts = Counter()
        emitted = []
        review.focus_result({"case": "a"}, branches, sample(2, b"\x00", b"\x01", 1), counts, emitted.append)
        self.assertEqual(counts["cases"], 1)
        self.assertEqual(counts["state_unknown"], 1)
        self.assertEqual(counts["persistent_unknown"], 1)
        self.assertEqual(emitted[0]["pixels"]["state_unknown"], 1)
