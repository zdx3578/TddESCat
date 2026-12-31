"""从原始命令、帧与回执重建合约的破坏性对照。"""
from unittest import TestCase
import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_search_experiments import discover


class PlacementDrives(TestCase):
    arm, other = (2, -1, -1), (1, -1, -1)

    def setUp(self):
        self.samples = []
        self.groups = {}
        self.forecast = dict(command=list(self.arm), edits=[], expects_empty=True)

    def step(self, frame, command=None):
        if command:
            i = len(self.samples)
            event = f"e{i+1}"
            self.samples.append(original(dict(before_ref=f"e{i}", event_id=event), command,
                                         self.frame.ravel(), [frame.ravel()]))
            self.groups[event] = event
        self.frame = frame

    def issue(self, mode, *, version=8, history=None, corrupt=False):
        from scripts import v22_experiment_readers as ext, v22_experiment_placements as model
        from scripts.v22_operational import digest
        pool = ext.Readers(self.samples, self.arm, {}, self.groups, None, mode)
        args = (pool, history or {}, self.frame, dict(choice=None, status="waiting"),
                None, None, self.forecast)
        issue = model.discover(*args, version=version)
        if issue is None:
            return None
        sealed = dict(version=version, control=False, cost=dict(elapsed_ns=1, allocated=1, compile_ns=0), **issue)
        if corrupt:
            parent = next(o for o in sealed["obstacles"] if o.get("slot") == 1)
            parent["trigger"] = "failure" if parent["trigger"] != "failure" else "opportunity"
        verified = model.commitment(*args, sealed, version=version)
        reads = ["e0"]+[s.event for s in self.samples]
        step = dict(mode=mode, placements=verified, reads=reads, before=reads[-1], selected=list(self.arm),
                    frontier=dict(eligible=[1]), authority=False)
        return dict(step, seal=digest(step))

    def test_masking_a_driver_must_not_manufacture_a_unique_answer(self):
        # Two different candidates reach the fifth port.
        self.step(np.uint8([[1, 0, 0, 0, 0, 0, 0]]))
        for row, cmd in zip(("0100002", "0010002", "0001022", "0001022"),
                            (self.arm, self.arm, self.arm, self.other)):
            self.step(np.uint8([list(map(int, row))]), cmd)
        for v in range(1, 8):
            self.assertIsNone(self.issue("no_opportunity", version=v))
        self.assertEqual(self.issue("no_failure", version=7)["placements"]["rows"][0]["sites"], [5])
        self.assertIsNone(self.issue("no_discovery"))
        for mode in ("full", "no_failure", "no_opportunity", "no_retention", "shadow"):
            item = self.issue(mode)["placements"]
            self.assertEqual(item["rows"], [])
            self.assertEqual({x["trigger"] for x in item["obstacles"] if "trigger" in x},
                             {"failure", "opportunity"})
            self.assertTrue(item["complete"])
            self.assertGreater(item["spent"], 0)

    def test_two_contacts_have_different_parents_and_disjoint_members(self):
        from copy import deepcopy
        from scripts import v22_experiment_placements as model, v22_placement_evidence as audit

        def scene(n, distractor=True):
            frame = np.zeros((2, 9), dtype=np.uint8)
            frame[0, n-1:n+1] = [7, 2]
            frame[1, 3] = 2
            frame[0, n+3:n+5] = [5, 4]
            if distractor:
                frame[1, 5] = 4
            return frame

        self.step(scene(1, False))
        self.step(scene(1), self.other)
        self.step(scene(2), self.arm)
        self.step(scene(3), self.arm)
        with self.assertRaises(ValueError):
            self.issue("full", corrupt=True)
        tickets = {mode: self.issue(mode) for mode in
                   ("full", "no_failure", "no_opportunity", "no_retention", "shadow")}
        full = tickets["full"]["placements"]
        frozen = self.issue("full", version=7)["placements"]
        self.assertEqual({k: v for k, v in full.items() if k not in ("version", "obstacles")},
                         {k: v for k, v in frozen.items() if k not in ("version", "obstacles")})
        self.assertIsNone(self.issue("no_discovery"))
        before = self.frame
        received = scene(4)
        received[1, 4] = 2
        self.step(received, self.arm)
        for mode, ticket in tickets.items():
            issue = ticket["placements"]
            rows = issue["rows"]
            expected = ({7} if mode == "no_opportunity" else {4, 5, 8, 14} if mode == "no_failure"
                        else {4, 5, 7, 8, 14})
            self.assertCountEqual([k for r in rows for k in r["sites"]], expected)
            payments = model.measure(ticket, "e4", "continuous", before.ravel(), received.ravel(), self.groups)
            grid = audit.grid(issue, self.forecast, before, dict(frame=[received]), "continuous")
            body = dict(issue=issue, reads=ticket["reads"], payments=payments, grid=grid)
            record = dict(before="e3", event="e4", selected=list(self.arm), mode=mode, confirmation="e4",
                          placements=body, boundary="continuous")
            counts = audit.counts(record)
            self.assertEqual(counts["placement_failure_rows"], int(7 in expected))
            self.assertEqual(counts["placement_opportunity_rows"], len(expected-{7}))
            if mode != "shadow":
                self.assertEqual(counts["placement_failure_trial_supported"], int(7 in expected))
                self.assertEqual(counts["placement_opportunity_trial_refuted"], int(5 in expected))
            history = {}
            model.retain(history, ticket, payments, "e4")
            self.assertEqual(len(history), 0 if mode in ("shadow", "no_retention") else len(rows))
            for p, payment in zip(rows, payments, strict=True):
                self.assertEqual(payment["equal"], p["sites"] != [5])
            if mode == "full":
                for field, value in (("masked", True), ("slot", 2), ("trigger", "unearned")):
                    altered = deepcopy(record)
                    altered["placements"]["issue"]["obstacles"][0][field] = value
                    with self.assertRaises(ValueError):
                        audit.counts(altered)

    def test_same_answer_does_not_license_first_contrary_use(self):
        from copy import deepcopy
        from scripts import v22_experiment_placements as model, v22_effect_completion as use
        from scripts import v22_placement_evidence as evidence

        def frame(n):
            return np.uint8([[7 if i < n else 4 for i in range(7)]]*2)

        def sign(*ports):
            self.forecast = dict(command=list(self.arm), expects_empty=not ports,
                                 edits=[[0, x, y, 4, value] for x, y, value in ports])

        self.step(frame(0))
        for n, cmd in ((1, self.arm), (1, self.arm), (2, self.arm), (2, self.other)):
            self.step(frame(n), cmd)
        sign((2, 0, 7), (2, 1, 7))
        trial = self.issue("full", version=10)
        self.assertEqual(trial["placements"]["programs"][0]["contrast"]["state"], "same")
        history, grants = {}, {}
        self.step(frame(3), self.arm)
        settled = model.measure(trial, "e5", "continuous", frame(2).ravel(), self.frame.ravel(), self.groups)
        model.retain(history, trial, settled, "e5")
        use.remember(grants, trial, dict(event="e5", placements=settled, boundary="continuous"))
        key, = history
        self.assertTrue(history[key]["authorized"])
        self.assertFalse(history[key]["rivals"])
        self.step(frame(3), self.other)

        def current(mode="full"):
            return self.issue(mode, history=history, version=10)

        sign((3, 1, 7))
        extension = current()["placements"]
        self.assertEqual(extension["programs"][0]["contrast"]["state"], "extension")
        self.assertEqual(extension["consumer"]["edits"], [[4, 4, 7]])
        sign((3, 1, 7), (3, 0, 6))
        self.assertIsNone(current()["placements"]["consumer"])
        sign((3, 1, 7), (5, 0, 7))
        contrary = current()["placements"]
        self.assertIsNone(contrary["consumer"])
        # A real change on another port prevents a fictitious subset.
        altered = deepcopy(contrary)
        altered["programs"][0]["contrast"].update(state="extension", reference=[11])
        with self.assertRaisesRegex(ValueError, "whole endpoint"):
            evidence.grid(altered, self.forecast, self.frame, dict(frame=[frame(4)]), "continuous")
        sign()
        question, masked = current(), current("no_opportunity")
        issue = question["placements"]
        row, = issue["rows"]
        self.assertEqual((row["path"], row["use"]), ("reuse", False))
        self.assertEqual(issue["programs"][0]["contrast"]["unseen"], [4])
        self.assertIsNone(issue["consumer"])
        self.step(frame(4), self.arm)
        verified = model.measure(question, "e7", "continuous", frame(3).ravel(), self.frame.ravel(), self.groups)
        self.assertEqual(verified[0]["status"], "supported")
        for order, paid in ((masked, verified),
                            (dict(question, placements=dict(issue, complete=False)), verified),
                            (question, [dict(verified[0], status="unknown", separation="overlap")]),
                            (question, [dict(verified[0], status="withdrawn")])):
            book, blocked = deepcopy(history), {}
            model.retain(book, order, paid, "e7")
            use.remember(blocked, order, dict(event="e7", placements=paid, boundary="continuous"))
            self.assertEqual(book, history)
            self.assertFalse(blocked)
        model.retain(history, question, verified, "e7")
        use.remember(grants, question, dict(event="e7", placements=verified, boundary="continuous"))
        self.assertEqual((history[key]["rivals"], history[key]["event"]), ([4], "e7"))
        self.assertIn(row["binding"], grants)
        self.step(frame(4), self.other)
        later = current()
        self.assertEqual(later["placements"]["programs"][0]["contrast"]["state"], "proved")
        self.assertEqual(later["placements"]["consumer"]["edits"], [[5, 4, 7], [12, 4, 7]])
        self.assertIsNone(current("no_retention")["placements"]["consumer"])
        self.step(frame(4), self.arm)
        miss = model.measure(later, "e9", "continuous", frame(4).ravel(), self.frame.ravel(), self.groups)
        self.assertFalse(miss[0]["equal"])
        model.retain(history, later, miss, "e9")
        self.assertFalse(history[key]["authorized"])
        self.assertEqual(history[key]["rivals"], [])

    def test_successor_keeps_verified_licence_when_opportunities_are_masked(self):
        from scripts import v22_experiment_placements as model, v22_effect_completion as use

        def pattern(n):
            return np.uint8([[7 if i < n else 4 for i in range(5)]])

        self.step(pattern(0))
        for n, cmd in ((1, self.arm), (1, self.arm), (2, self.arm), (2, self.other)):
            self.step(pattern(n), cmd)
        mode = "no_opportunity"
        self.assertFalse(self.issue("no_failure")["placements"]["rows"])
        t = self.issue(mode)
        p, = t["placements"]["rows"]
        self.assertEqual(p["sites"], [3])
        self.assertEqual(t["placements"]["obstacles"][0]["trigger"], "failure")
        self.step(pattern(3), self.arm)
        paid = model.measure(t, "e5", "continuous", pattern(2).ravel(), self.frame.ravel(), self.groups)
        grants, history = {}, {}
        use.remember(grants, t, dict(event="e5", placements=paid, boundary="continuous"))
        model.retain(history, t, paid, "e5")
        self.step(pattern(3), self.other)
        current = self.issue(mode, history=history)
        reused, = current["placements"]["rows"]
        self.assertTrue(reused["use"])
        self.assertEqual(reused["ancestor"], p["binding"])
        rel = dict(phase=dict(kind="final", index=None), closed=True, full=False,
                   writes=[], holds=[], proofs=[], conflicts=[])
        scope = dict(before="e6", command=list(self.arm), extent=list(self.frame.shape))
        task = use.sealed(dict(scope=scope, end_count=None, relations=[rel], trace=dict(reason="observational")))
        completed = use.complete(task, current, self.forecast, self.frame, grants)
        self.assertEqual(completed["relations"][0]["writes"], [[3, 0, 4, 7]])
        self.assertEqual(use.complete(task, current, self.forecast, self.frame, {}), task)
        self.assertEqual(use.complete(task, dict(current, mode="no_failure"), self.forecast, self.frame, grants), task)
        self.assertEqual(use.complete(task, dict(current, placements=dict(current["placements"], version=7)),
                                      self.forecast, self.frame, grants), task)
        self.step(pattern(4), self.arm)
        result = model.measure(current, "e7", "continuous", pattern(3).ravel(), self.frame.ravel(), self.groups)
        payout = use.payment(completed, current, dict(placements=result, boundary="continuous"))
        self.assertEqual((payout["status"], payout["delta"]["final"], payout["delta"]["cold"]),
                         ("supported", 1, 0))

    def test_working_timing_and_real_repair_belong_to_separate_drivers(self):
        from scripts import v22_experiment_placements as model

        def image(n):
            return np.uint8([[7 if j < n else 4 for j in range(5)]])

        self.step(image(0))
        for n, cmd in ((1, self.other), (1, self.other), (2, self.arm), (2, self.other), (3, self.arm)):
            self.step(image(n), cmd)
        open_test = self.issue("no_failure")
        law, = open_test["placements"]["programs"]
        self.assertIn("timing", law["context"])
        self.assertEqual(model.placement_trigger(law), "opportunity")
        self.assertFalse(self.issue("no_opportunity")["placements"]["rows"])

        def frame(i, j):
            return np.uint8([[2 if k in (i, j) else 0 if k < 7 else 3 for k in range(1, 13)]])

        self.samples.clear()
        self.groups.clear()
        self.step(frame(1, 7))
        for i, j, cmd in ((2, 8, self.arm), (2, 10, self.other), (3, 11, self.arm),
                          (3, 7, self.other), (4, 8, self.arm), (4, 0, self.other)):
            self.step(frame(i, j), cmd)
        self.assertTrue(any(p["context"]["state"] == "distinguish"
                            for p in self.issue("no_failure")["placements"]["programs"]))
        self.step(frame(4, 0), self.arm)
        self.step(frame(4, 7), self.other)
        corrected = self.issue("no_opportunity")["placements"]
        law, = (p for p in corrected["programs"] if p["prior"] == 0)
        self.assertEqual((model.placement_trigger(law), law["context"]["misses"]), ("failure", [7]))
        self.assertFalse(any(p["prior"] == 0 for p in self.issue("no_failure")["placements"]["rows"]))

    def test_only_complete_source_switches_the_frozen_contract(self):
        from pathlib import Path
        from unittest.mock import patch
        from scripts.v22_step_contract import placement_supplied
        tree = Path(__file__).resolve().parents[2]

        def snapshot(remove, paths):
            return {k: (tree/k).read_bytes().replace(remove.encode(), b"removed") for k in paths}

        with patch("scripts.v22_capabilities.snapshot", side_effect=snapshot):
            self.assertEqual(placement_supplied("complete_drivers"), 11)
            for marker in ("version=11,control=false", "obligation=placement_obligation(",
                           "def placement_obligation(", "altered pre-filter domain", "issubset(claim.omitted,protected)",
                           "ExperimentSearch.promote_replacement(",
                           "contrast=endpoint_contrast(", "def endpoint_contrast(", "unearned endpoint replacement",
                           "detached replacement authority", "not promote_replacement(order, p)",
                           "or promote_replacement(order, p)", "function complete_reciprocals!(", "reciprocal.extend(",
                           "def extend(", "invert=version >= 9", "unsupported reciprocal image",
                           "ExperimentSearch.placement_permitted(",
                           "def placement_trigger(", "def placement_drives(", "masked=masked_trigger(",
                           "repair=version >= 8 or pool.mode", "def overpredicts(",
                           'placement_permitted(order["mode"], issue)'):
                with self.subTest(marker=marker), self.assertRaises(ValueError):
                    placement_supplied(marker)


class SearchExperiments(TestCase):
    def test_reset_retires_only_previously_bound_consumers(self):
        from copy import deepcopy
        from scripts.v22_search_experiments import after_reset
        fresh = dict(problem="new", previous=None)
        old = dict(problem="old", previous="stamp")
        applications = [dict(application=dict(previous=t), transport=dict(routes=[dict(previous=s)]))
                        for t, s in [(None, None), ("stamp", None), (None, "role")]]
        order = dict(placements=dict(rows=[old, fresh, dict(old, previous=None)]),
                     recursive=dict(rows=applications))
        row = dict(status="unknown", actual=[], separation=None)
        receipt = dict(row, application=dict(row, withdrawn=None), challenge=dict(verdict="unknown"),
                       scope=dict(verdict="unknown"), transport=dict(status="unanswered"))
        measured = dict(boundary="level_boundary", placements=[row]*3, recursive=[receipt]*3)
        original = deepcopy(measured)
        paid = after_reset(order, measured)
        self.assertEqual([p["status"] for p in paid["placements"]], ["withdrawn", "unknown", "withdrawn"])
        a, b, c = paid["recursive"]
        self.assertEqual(a, receipt)
        self.assertEqual([x["status"] for x in (b, c)], ["unknown", "unknown"])
        self.assertEqual(b["application"]["status"], "withdrawn")
        self.assertEqual(b["challenge"], dict(verdict="withdrawn", survivor=None, broken=None))
        self.assertEqual(b["scope"], dict(verdict="withdrawn", survivor=None))
        self.assertEqual(b["transport"]["status"], "withdrawn")
        self.assertEqual(c["transport"]["status"], "withdrawn")
        self.assertEqual(c["application"], a["application"])
        self.assertEqual(measured, original)
        with self.assertRaises(ValueError):
            after_reset(order, dict(measured, boundary="continuous"))
        with self.assertRaises(ValueError):
            after_reset(order, dict(measured, placements=[]))

    def test_mask_projection_all_colours_and_unchanged_sites(self):
        from itertools import product
        from scripts.v22_generated_reads import Prefix
        from scripts.v22_placement_images import solve, remove_origins
        from scripts.v22_incidence_deletions import Projection
        command = [1, -1, -1]

        def source(rows, *, swap=False):
            samples = [original(dict(before_ref=str(i), event_id=str(i+1)),
                                (2, -1, -1) if swap and i else tuple(command), f, [g])
                       for i, (f, g) in enumerate(zip(rows, rows[1:]))]
            return Prefix(samples, rows[-1][None, :], command)

        total = 0
        frames = [np.array(row, dtype=np.uint8) for row in product((0, 1), repeat=3)]
        flags = dict(contextual=True, ordered=True, groups=["p", "q"], timing=True, contacts=True, invert=True)
        for seq in product(frames, repeat=3):
            prefix = source(seq)
            raw = solve(prefix, command, [0, 1], [65536], publish=True, indexed=True, **flags)
            projection = Projection(prefix, command, flags["groups"], [65536])
            for kept in ([0], [1], [0, 1]):
                a, b = [65536], [65536]
                full = solve(prefix, command, kept, a, **flags)
                narrow = solve(prefix, command, kept, b, focus={0}, **flags)
                self.assertEqual(narrow, dict(full, fits=[s for s in full["fits"] if s["prior"] == 0]))
                indexed = solve(prefix, command, kept, [65536], focus={0}, basis=raw["basis"], **flags)
                self.assertEqual(indexed, narrow)
                if len(kept) == 1:
                    removed = flags["groups"][1-kept[0]]
                    shared = solve(prefix, command, kept, [65536], focus={0}, basis=raw["basis"], indexed=True,
                                   projection=projection, removed=removed, **flags)
                    self.assertEqual(shared, narrow)
                self.assertGreaterEqual(b[0], a[0])
                total += b[0] - a[0]
        self.assertGreater(total, 0)
        start = np.array([0, 1, 0, 1, 0, 1, 0, 0, 2, 0, 2, 0, 2, 0], dtype=np.uint8)
        middle = np.zeros_like(start)
        middle[[2, 9]] = [1, 2]
        prefix = source([start, middle, start], swap=True)
        kept = [0, 1]
        result = solve(prefix, command, kept, [4096], focus={0}, **flags)
        self.assertEqual([(s["value"], s["status"]) for s in result["fits"]], [(1, "conflict"), (2, "conflict")])
        self.assertIsNone(solve(prefix, command, kept, [1], focus={0}, **flags))
        inputs = (prefix, command, flags["groups"], [dict(sites=[3], value=1)])
        a = remove_origins(*inputs, **flags)
        full = solve(prefix, command, kept, [4096], publish=True, **flags)
        b = remove_origins(*inputs, focused=True, basis=full["basis"], **flags)
        self.assertTrue(b["complete"])
        self.assertEqual(a["masks"], b["masks"])
        self.assertGreater(a["mask_cost"], b["mask_cost"])

    def test_inverse_on_observed_pairs_only_and_no_automatic_reverse_vote(self):
        from copy import deepcopy
        from scripts import v22_experiment_placements as model, v22_experiment_readers as ext
        from scripts import v22_placement_evidence as evidence
        from scripts.v22_operational import digest

        arm = (1, -1, -1)
        samples, groups, history = [], {}, {}
        reads = ["e0"]

        def add(row, command=arm):
            before = samples[-1].windows[-1] if samples else np.array([1, 0, 0, 2], np.uint8)
            ref = "e" + str(len(reads))
            samples.append(original(dict(before_ref=reads[-1], event_id=ref), command, before, [np.array(row, np.uint8)]))
            reads.append(ref)
            groups[ref] = ref
            return ref

        def issue(edits=None, *, version=9, corrupt=False, mode="full"):
            pool = ext.Readers(samples, arm, {}, groups, None, mode)
            forecast = None if edits is None else dict(command=arm, edits=edits, expects_empty=not edits)
            args = (pool, history, samples[-1].windows[-1][None, :], dict(choice=None, status="waiting"),
                    None, None, forecast)
            ticket = dict(version=version, control=False, cost=dict(elapsed_ns=0, allocated=0, compile_ns=0),
                          **model.discover(*args, version=version))
            if corrupt:
                law = next(p for p in ticket["programs"] if p["prior"] == 1)
                law["context"] = dict(deepcopy(law["context"]), forward=[1])
                law["digest"] = digest([reads[-1], list(arm), ticket["origins"],
                                        {k: v for k, v in law.items() if k != "digest"}])
                for r in ticket["rows"]:
                    if r["prior"] == 1:
                        r["binding"] = digest([law["digest"], {k: v for k, v in r.items() if k != "binding"}])
            sealed = model.commitment(*args, ticket, version=version)
            return dict(mode=mode, placements=sealed, reads=reads[:], before=reads[-1], selected=list(arm))

        ledger = evidence.PlacementHistory()

        def accept(ticket, row, forecast=None):
            from collections import Counter
            ref = add(row)
            x, y = samples[-1].prior, samples[-1].windows[-1]
            paid = model.measure(ticket, ref, "continuous", x, y, groups)
            grid = evidence.grid(ticket["placements"], forecast, x[None, :], dict(frame=[y[None, :]]), "continuous")
            spatial = dict(issue=ticket["placements"], reads=ticket["reads"], payments=paid, grid=grid)
            loc = dict(before=ticket["before"], event=ref)
            q = dict(**loc, selected=list(arm), mode=ticket["mode"], confirmation=groups[ref],
                     placements=spatial, boundary="continuous")
            tally = Counter()
            ledger.record(q, loc, tally, lambda *args: None)
            self.assertEqual(sum(v for k, v in tally.items() if k.startswith("placement_reciprocal_")), 1)
            model.retain(history, ticket, paid, ref)
            self.assertEqual(history, ledger.history)
            return next(t for r, t in zip(ticket["placements"]["rows"], paid, strict=True) if r["prior"] == 1)

        add([1, 0, 0, 0], (2, -1, -1))
        add([0, 1, 0, 0])
        for baseline in (issue(version=8), issue([]), issue([[0, 2, 0, 0, 1], [0, 1, 0, 1, 2]]),
                         issue(mode="no_failure")):
            self.assertFalse(any(p["prior"] == 1 for p in baseline["placements"]["rows"]))
        with self.assertRaises(ValueError):
            issue(corrupt=True)
        self.assertTrue(any(p["prior"] == 1 for p in issue(mode="no_opportunity")["placements"]["rows"]))
        first = issue()
        law = next(p for p in first["placements"]["programs"] if p["prior"] == 1)
        self.assertFalse(law["context"]["guard"])
        self.assertEqual((law["targets"], law["program"]["sources"]), ([2], [3]))
        self.assertEqual(accept(first, [0, 0, 1, 0])["status"], "supported")
        held = next(p for p in issue()["placements"]["rows"] if p["prior"] == 1)
        self.assertEqual((held["path"], held["use"]), ("reuse", False))
        forward = [[0, 3, 0, 0, 1]]
        ticket = issue(forward)
        current = ticket["placements"]
        self.assertTrue(current["complete"])
        p = next(p for p in current["rows"] if p["prior"] == 1)
        self.assertEqual((p["path"], p["use"], p["sites"]), ("reuse", True, [3]))
        self.assertEqual(current["consumer"]["edits"], [[3, 1, 0]])
        measure = evidence.grid(current, dict(edits=forward), samples[-1].windows[-1][None, :],
                                dict(frame=[np.array([[0, 0, 0, 1]])]), "continuous")
        self.assertEqual((measure["original"], measure["qualified"]), (1, 0))
        counter = accept(ticket, [1, 0, 0, 1], dict(edits=forward))
        self.assertEqual((counter["errors"]["predicted"], counter["status"]), (0, "refuted"))
        self.assertFalse(history[p["problem"]]["authorized"])

    def test_anchored_recovery_requires_a_new_receipt_and_a_complete_image(self):
        from collections import Counter
        from copy import deepcopy
        from scripts import v22_experiment_readers as ext, v22_placement_evidence as audit
        from scripts import v22_experiment_placements as model
        from scripts.v22_operational import digest
        from scripts.v22_generated_reads import Prefix
        from scripts import v22_placement_images as solver

        arm, other = (2, -1, -1), (1, -1, -1)
        samples, groups, reads, history = [], {}, ["e0"], {}
        ledger = audit.PlacementHistory()

        def image(n, distractor=True):
            frame = np.zeros(11, dtype=np.uint8)
            frame[n-1:n+1] = [7, 2]
            if distractor:
                frame[8] = 2
            return frame

        def add(n, key, *, alias=None):
            event = "e"+str(len(reads))
            before = samples[-1].windows[-1] if samples else image(2, False)
            samples.append(original(dict(before_ref=reads[-1], event_id=event), key, before, [image(n) if isinstance(n, int) else n]))
            groups[event] = alias or event
            reads.append(event)
            return event

        def issue(version=7, *, mode="full", corrupt=False, same=False):
            pool = ext.Readers(samples, arm, {}, groups, None, mode)
            edits = [[0, len(samples)+2, 0, 0, 2]] if same else []
            args = (pool, history, samples[-1].windows[-1].reshape(1, 11), dict(choice=None, status="waiting"),
                    None, None, dict(expects_empty=not edits, edits=edits, command=arm))
            ticket = dict(version=version, control=False, cost=dict(elapsed_ns=0, allocated=0, compile_ns=0),
                          **model.discover(*args, version=version))
            if corrupt:
                law = ticket["programs"][0]
                law["context"]["pivots"][0] += 1
                law["digest"] = digest([reads[-1], list(arm), ticket["origins"],
                                        {k: v for k, v in law.items() if k != "digest"}])
                for r in ticket["rows"]:
                    r["binding"] = digest([law["digest"], {k: v for k, v in r.items() if k != "binding"}])
            sealed = model.commitment(*args, ticket, version=version)
            return dict(mode=mode, placements=sealed, reads=reads[:], before=reads[-1], selected=list(arm))

        def settle(n, *, alias=None):
            ticket = issue()
            event = add(n, arm, alias=alias)
            x, y = samples[-1].prior, samples[-1].windows[-1]
            paid = model.measure(ticket, event, "continuous", x, y, groups)
            sealed = ticket["placements"]
            grid = audit.grid(sealed, dict(expects_empty=True, edits=[]), x.reshape(1, 11),
                              dict(frame=[y.reshape(1, 11)]), "continuous")
            spatial = dict(issue=sealed, reads=ticket["reads"], payments=paid, grid=grid)
            loc = dict(before=ticket["before"], event=event)
            q = dict(**loc, selected=list(arm), mode="full", confirmation=groups[event],
                     placements=spatial, boundary="continuous")
            counts = Counter()
            ledger.record(q, loc, counts, lambda *args: None)
            model.retain(history, ticket, paid, event)
            self.assertEqual(history, ledger.history)
            return sealed, audit.counts(q), paid[0]

        add(2, other)
        add(3, arm)
        add(4, arm)
        for old in (issue(5), issue(mode="no_failure")):
            self.assertFalse(any(p["prior"] == 0 for p in old["placements"]["rows"]))
        with self.assertRaises(ValueError):
            issue(corrupt=True)
        sealed = issue()["placements"]
        p = sealed["rows"][0]
        law = sealed["programs"][p["slot"]-1]
        self.assertEqual(law["context"]["via"], 7)
        self.assertEqual(law["program"]["sources"], [5])
        self.assertEqual(p["sites"], [6])
        self.assertEqual([m["answers"][0] for m in sealed["masks"]], [2, None, None])
        self.assertEqual(sealed["masks"][0]["contacts"], [dict(slot=p["slot"], retained=False, alternative=True)])
        restricted = issue(8, mode="no_opportunity")["placements"]
        self.assertEqual(restricted["rows"][0]["sites"], [6])
        # Deleting the interfering input restores a direct alternative,
        # although that alternative cannot request a trial on this arm.
        self.assertEqual(restricted["masks"][0]["contacts"], [dict(slot=1, retained=False, alternative=True)])
        self.assertEqual([m["answers"][0] for m in restricted["masks"]], [2, None, None])
        agreed = issue(same=True)["placements"]
        self.assertEqual(agreed["obstacles"][0]["deferred"], dict(reason="same_endpoint", sites=[6]))
        self.assertFalse(any(r["prior"] == 0 for r in agreed["rows"]))
        prefix = Prefix(samples, image(4)[None, :], None)
        cold = solver.remove_origins(prefix, list(arm), sealed["origins"], sealed["rows"], contextual=True,
                                     groups=sealed["origins"], ordered=True, timing=True, contacts=True,
                                     programs=sealed["programs"])
        self.assertEqual(cold["masks"], sealed["masks"])
        trial, counts, receipt = settle(5)
        self.assertEqual(counts["placement_contact_trial_supported"], 1)
        self.assertEqual(receipt["status"], "supported")
        self.assertFalse(trial["rows"][0]["use"])
        self.assertEqual(issue(mode="no_retention")["placements"]["rows"][0]["path"], "trial")
        self.assertEqual(issue(same=True)["placements"]["rows"][0]["path"], "reuse")
        stale = deepcopy(history[p["problem"]])
        history[p["problem"]]["test"]["via"] = 3
        with self.assertRaises(ValueError):
            issue()
        history[p["problem"]] = stale
        reuse, counts, receipt = settle(6)
        self.assertEqual(counts["placement_contact_reuse_supported"], 1)
        self.assertEqual(reuse["rows"][0]["ancestor"], p["binding"])
        self.assertEqual(reuse["rows"][0]["sites"], [7])
        self.assertTrue(reuse["rows"][0]["use"])
        changed = image(7)
        changed[-1] = 2
        _, counts, receipt = settle(changed)
        self.assertEqual(receipt["errors"]["predicted"], 0)
        self.assertEqual(counts["placement_contact_reuse_refuted"], 1)
        self.assertFalse(history[p["problem"]]["authorized"])

    def test_arrival_successor_requires_a_complete_chain_and_a_new_receipt(self):
        from collections import Counter
        from copy import deepcopy
        from scripts import v22_experiment_readers as ext, v22_placement_evidence as audit
        from scripts import v22_experiment_placements as model
        from scripts.v22_operational import digest

        arm, other = (2, -1, -1), (1, -1, -1)
        samples, groups, reads, history = [], {}, ["e0"], {}
        ledger = audit.PlacementHistory()

        def image(n):
            return np.tile(np.uint8([7 if i < n else 4 for i in range(7)]), 2)

        def add(n, key, *, alias=None):
            event = "e"+str(len(reads))
            before = samples[-1].windows[-1] if samples else image(0)
            samples.append(original(dict(before_ref=reads[-1], event_id=event), key, before, [image(n)]))
            groups[event] = alias or event
            reads.append(event)
            return event

        def issue(version=3, *, mode="full", corrupt=False):
            pool = ext.Readers(samples, arm, {}, groups, None, mode)
            args = (pool, history, samples[-1].windows[-1].reshape(2, 7), dict(choice=None, status="waiting"),
                    None, None, dict(expects_empty=True, edits=[], command=arm))
            ticket = dict(version=version, control=False, cost=dict(elapsed_ns=0, allocated=0, compile_ns=0),
                          **model.discover(*args, version=version))
            if corrupt:
                law = ticket["programs"][0]
                law["context"]["period"] += 1
                law["digest"] = digest([reads[-1], list(arm), ticket["origins"],
                                        {k: v for k, v in law.items() if k != "digest"}])
                for r in ticket["rows"]:
                    r["binding"] = digest([law["digest"], {k: v for k, v in r.items() if k != "binding"}])
            sealed = model.commitment(*args, ticket, version=version)
            return dict(mode=mode, placements=sealed, reads=reads[:], before=reads[-1], selected=list(arm))

        def settle(n, *, alias=None):
            ticket = issue()
            event = add(n, arm, alias=alias)
            x, y = samples[-1].prior, samples[-1].windows[-1]
            paid = model.measure(ticket, event, "continuous", x, y, groups)
            sealed = ticket["placements"]
            grid = audit.grid(sealed, dict(expects_empty=True, edits=[]), x.reshape(2, 7),
                              dict(frame=[y.reshape(2, 7)]), "continuous")
            spatial = dict(issue=sealed, reads=ticket["reads"], payments=paid, grid=grid)
            loc = dict(before=ticket["before"], event=event)
            q = dict(**loc, selected=list(arm), mode="full", confirmation=groups[event],
                     placements=spatial, boundary="continuous")
            counts = Counter()
            ledger.record(q, loc, counts, lambda *args: None)
            model.retain(history, ticket, paid, event)
            self.assertEqual(history, ledger.history)
            return sealed, counts, paid[0]

        add(1, arm)
        add(1, arm)
        add(2, arm)
        add(2, other)
        self.assertFalse(issue(2)["placements"]["rows"])
        self.assertFalse(issue(mode="no_failure")["placements"]["rows"])
        with self.assertRaises(ValueError):
            issue(corrupt=True)
        first = issue()["placements"]
        current = issue(4)["placements"]
        self.assertEqual(first["masks"], current["masks"])
        self.assertEqual(first["programs"], current["programs"])
        law, = first["programs"]
        self.assertEqual(law["targets"], [3, 10])
        self.assertEqual(law["context"]["hits"], [1, 3])
        self.assertEqual(law["context"]["period"], 2)
        self.assertEqual(law["program"]["condition"]["body"]["values"], [0, 1])
        self.assertFalse(any(m["admitted"][0] for m in first["masks"]))
        _, _, paid = settle(3, alias="e4")
        self.assertEqual(paid["status"], "unknown")
        self.assertFalse(history)
        add(3, arm)
        t, _, r = settle(4)
        self.assertEqual(r["status"], "supported")
        self.assertEqual(t["rows"][0]["path"], "trial")
        add(4, other)
        saved = deepcopy(history)
        self.assertFalse(issue(mode="no_retention")["placements"]["rows"][0]["use"])
        next(iter(history.values()))["test"]["period"] += 1
        with self.assertRaises(ValueError):
            issue()
        history.clear()
        history.update(saved)
        used, stats, _ = settle(5)
        self.assertEqual(used["rows"][0]["ancestor"], t["rows"][0]["binding"])
        self.assertEqual(used["consumer"]["edits"], [[5, 4, 7], [12, 4, 7]])
        self.assertEqual(stats["placement_grid_qualified_won"], 1)
        self.assertEqual(stats["placement_successor_reuse_supported"], 1)
        add(5, arm)
        _, _, r = settle(5, alias="e4")
        self.assertFalse(r["equal"])
        self.assertFalse(next(iter(history.values()))["authorized"])
        add(5, arm)
        self.assertFalse(issue()["placements"]["rows"])

    def test_spatial_reuse_is_held_for_newly_separable_arrival_images(self):
        from copy import deepcopy
        from scripts import v22_experiment_readers as ext, v22_placement_evidence as audit
        from scripts import v22_experiment_placements as model

        arm, other = (2, -1, -1), (1, -1, -1)
        samples, groups, history = [], {}, {}
        forecast = dict(expects_empty=True, edits=[], command=arm)

        def image(n):
            return np.tile(np.uint8([7 if i < n else 4 for i in range(7)]), 2)

        def add(n, cmd):
            ref, event = "e"+str(len(samples)), "e"+str(len(samples)+1)
            before = samples[-1].windows[-1] if samples else image(0)
            samples.append(original(dict(before_ref=ref, event_id=event), cmd, before, [image(n)]))
            groups[event] = event

        def issue(version, *, corrupt=False):
            reads = ["e0"]+[s.event for s in samples]
            pool = ext.Readers(samples, arm, {}, groups, None, "full")
            args = (pool, history, samples[-1].windows[-1].reshape(2, 7), dict(choice=None, status="waiting"),
                    None, None, forecast)
            signed = dict(version=version, control=False, cost=dict(elapsed_ns=0, allocated=0, compile_ns=0),
                          **model.discover(*args, version=version))
            if corrupt:
                signed["masks"][-1].pop("contrast")
            return dict(mode="full", placements=model.commitment(*args, signed, version=version),
                        reads=reads, before=reads[-1], selected=list(arm))

        for n, cmd in ((1, other), (1, other), (2, arm), (2, other)):
            add(n, cmd)
        first = issue(5)
        add(3, arm)
        paid = model.measure(first, "e5", "continuous", image(2), image(3), groups)
        model.retain(history, first, paid, "e5")
        self.assertTrue(issue(4)["placements"]["rows"][0]["use"])
        with self.assertRaises(ValueError):
            issue(5, corrupt=True)
        now = issue(5)
        item = now["placements"]
        self.assertIsNone(item["consumer"])
        self.assertEqual(item["rows"][0]["path"], "reuse")
        self.assertFalse(item["rows"][0]["use"])
        law, = item["programs"]
        self.assertEqual(law["context"]["timing"]["hits"], [1, 3, 5])
        self.assertEqual(law["program"]["alternative"]["eligible"], [])
        self.assertTrue(any(m["admitted"][0] and m["contrast"][0]["retained"] is False for m in item["masks"]))
        groups["e6"] = "e6"
        for outcome, branch in ((image(4), "plain"), (image(3), "guarded"), (image(5), "neither")):
            bill = model.measure(now, "e6", "continuous", image(3), outcome, groups)
            grid = audit.grid(item, forecast, image(3).reshape(2, 7),
                              dict(frame=[outcome.reshape(2, 7)]), "continuous")
            entry = dict(issue=item, reads=now["reads"], payments=bill, grid=grid)
            record = dict(**now, event="e6", boundary="continuous", confirmation="e6")
            record["placements"] = entry
            self.assertEqual(audit.counts(record)["placement_timing_"+branch], 1)
            forged = deepcopy(record)
            forged["placements"]["issue"]["masks"][0]["contrast"] = []
            with self.assertRaises(ValueError):
                audit.counts(forged)

    def test_relative_conditions_discriminate_before_repairing(self):
        from collections import Counter
        from copy import deepcopy
        from scripts import v22_experiment_readers as ext, v22_placement_evidence as audit
        from scripts import v22_experiment_placements as model
        from scripts.v22_operational import digest

        command, move = (1, -1, -1), (2, -1, -1)
        samples, groups, history, reads = [], {}, {}, ["e0"]
        ledger = audit.PlacementHistory()
        captured = []

        def image(i, j):
            return np.uint8([2 if k in (i, j) else 0 if k < 7 else 3 for k in range(1, 13)])

        def add(i, j, key=move):
            event = "e"+str(len(reads))
            before = samples[-1].windows[-1] if samples else image(1, 7)
            samples.append(original(dict(before_ref=reads[-1], event_id=event), key, before, [image(i, j)]))
            groups[event] = event
            reads.append(event)
            return event

        def issue(mode="full"):
            pool = ext.Readers(samples, command, {}, groups, None, mode)
            args = (pool, history, samples[-1].windows[-1][None, :], dict(choice=None, status="waiting"),
                    None, None, dict(expects_empty=True, edits=[], command=command))
            ticket = dict(version=2, control=False, cost=dict(elapsed_ns=0, allocated=0, compile_ns=0),
                          **model.discover(*args, version=2))
            sealed = model.commitment(*args, ticket, version=2)
            self.assertEqual(digest(ticket), digest(sealed))
            with self.assertRaises(ValueError):
                model.commitment(*args, ticket, version=1)
            return dict(mode=mode, placements=sealed, reads=reads[:], before=reads[-1], selected=list(command))

        def settle(i, j):
            ticket = issue()
            event = add(i, j, command)
            before, after = samples[-1].prior, samples[-1].windows[-1]
            paid = model.measure(ticket, event, "continuous", before, after, groups)
            sealed = ticket["placements"]
            k, = [t for t, p in enumerate(sealed["rows"]) if p["prior"] == 0 and p["value"] == 2]
            grid = audit.grid(sealed, dict(expects_empty=True, edits=[]), before[None, :],
                              dict(frame=[after[None, :]]), "continuous")
            spatial = dict(issue=sealed, reads=ticket["reads"], payments=paid, grid=grid)
            loc = dict(before=ticket["before"], event=event)
            q = dict(**loc, selected=list(command), mode="full", confirmation=event,
                     placements=spatial, boundary="continuous")
            scores = Counter()
            ledger.record(q, loc, scores, lambda name, item: captured.append(name))
            model.retain(history, ticket, paid, event)
            self.assertEqual(ledger.history, history)
            p = sealed["rows"][k]
            return p, sealed["programs"][p["slot"]-1], paid[k], scores, q

        add(2, 8, command)
        add(2, 10)
        add(3, 11, command)
        add(3, 7)
        p, law, r, _, _ = settle(4, 8)
        self.assertEqual((r["status"], law["context"]["required"]), ("supported", [3]))
        add(4, 0)
        failed, law, r, scores, detail = settle(4, 0)
        self.assertEqual((failed["path"], failed["use"], r["alternative"]), ("reuse", False, True))
        self.assertEqual(law["context"]["missing"], [3])
        self.assertEqual(scores["placement_held_final_lost"], 1)
        self.assertEqual(scores["placement_grid_qualified_lost"], 0)
        with self.assertRaises(ValueError):
            q = deepcopy(detail)
            q["placements"]["grid"]["qualified"] += 1
            audit.counts(q)
        self.assertFalse(history[p["problem"]]["authorized"])
        add(4, 7)
        self.assertFalse(any(x["prior"] == 0 for x in issue("no_failure")["placements"]["rows"]))
        repaired, law, payment, _, _ = settle(5, 8)
        self.assertNotEqual(p["problem"], repaired["problem"])
        self.assertEqual(repaired["revision"]["binding"], failed["binding"])
        self.assertEqual(repaired["revision"]["retired"], p["binding"])
        self.assertEqual(law["context"]["misses"], [7])
        self.assertEqual(law["program"]["condition"]["body"]["values"], [1, 0])
        self.assertEqual((repaired["use"], payment["status"]), (False, "supported"))
        add(5, 7)
        self.assertFalse(any(x["use"] for x in issue("no_retention")["placements"]["rows"]))
        correct = deepcopy(history[repaired["problem"]])
        history[repaired["problem"]]["test"]["body"]["values"][0] = 0
        with self.assertRaises(ValueError):
            issue()
        history[repaired["problem"]] = correct
        last, _, payment, scores, batch = settle(6, 8)
        self.assertEqual((last["use"], last["ancestor"], payment["status"]),
                         (True, repaired["binding"], "supported"))
        self.assertEqual(scores["placement_repaired_reuse_supported"], 1)
        self.assertEqual(batch["placements"]["issue"]["consumer"]["edits"], [[6, 0, 2]])
        with self.assertRaises(ValueError):
            tampered = deepcopy(batch)
            tampered["placements"]["issue"]["consumer"]["edits"] = []
            audit.counts(tampered)
        self.assertIn("placement_conditional_reuse", captured)
        self.assertIn("placement_distinction", captured)
        self.assertFalse(history[p["problem"]]["authorized"])

    def test_first_relative_read_its_commutation_and_retraction(self):
        from collections import Counter
        from copy import deepcopy
        from scripts import v22_experiment_readers as ext, v22_placement_evidence as observer
        from scripts import v22_experiment_placements as model, v22_placement_images as solver
        from scripts.v22_generated_reads import Prefix
        from scripts.v22_operational import digest
        c = (1, -1, -1)
        before = np.uint8([2, 0, 0, 0, 0, 0, 0])
        h, groups, memory, reads = [], {}, {}, ["s0"]

        def scene(k):
            return np.roll(before, k)

        def step(k):
            event = "s"+str(len(reads))
            frame = h[-1].windows[-1] if h else before
            h.append(original(dict(before_ref=reads[-1], event_id=event), c, frame, [scene(k)]))
            reads.append(event)
            groups[event] = event

        def freeze(mode="full", choice=None, status="waiting", selected=c, bad=False):
            pool = ext.Readers(h, selected, {}, groups, None, mode)
            prior = h[-1].windows[-1][None, :]
            plan = dict(choice=choice, status=status)
            forecast = dict(expects_empty=True, edits=[], command=selected)
            args = (pool, memory, prior, plan, None, None, forecast)
            result = model.discover(*args)
            if result is None:
                return None
            signed = dict(version=1, control=False, **result, cost=dict(elapsed_ns=1, allocated=1, compile_ns=0))
            if bad:
                p = signed["rows"][0]
                p["sites"] = [1]
                raw = {k: v for k, v in p.items() if k != "binding"}
                p["binding"] = digest([signed["programs"][p["slot"]-1]["digest"], raw])
            issue = model.commitment(*args, signed)
            return dict(placements=issue, reads=reads.copy(), mode=mode, selected=list(selected), before=reads[-1])

        def settle(ledger, order, event):
            prior, now = h[-1].prior, h[-1].windows[-1]
            paid = model.measure(order, event, "continuous", prior, now, groups)
            grid = observer.grid(order["placements"], dict(expects_empty=True, edits=[]),
                                 prior[None, :], dict(frame=[now[None, :]]), "continuous")
            spatial = dict(issue=order["placements"], reads=order["reads"], payments=paid, grid=grid)
            location = dict(before=order["before"], event=event)
            q = dict(**location, selected=list(c), mode="full", confirmation=groups[event],
                     placements=spatial, boundary="continuous")
            numbers = Counter()
            ledger.record(q, location, numbers, lambda *args: None)
            return paid, numbers, q

        ledger = observer.PlacementHistory()
        step(1)
        self.assertIsNone(freeze("no_opportunity"))
        self.assertIsNone(freeze("no_discovery"))
        self.assertIsNone(freeze(status="deadline"))
        self.assertIsNone(freeze(selected=(2, -1, -1)))
        self.assertFalse(freeze(choice=dict(sites=[3]))["placements"]["rows"])
        with self.assertRaises(ValueError):
            freeze(bad=True)
        order = freeze()
        ticket = order["placements"]
        row, = ticket["rows"]
        self.assertEqual((row["offset"], row["sites"], row["value"]), ([1, 0], [3], 2))
        self.assertEqual(ticket["masks"], [dict(origin="s1", answers=[None])])
        step(2)
        paid, score, _ = settle(ledger, order, "s2")
        self.assertEqual(score["placement_trial_all_peers_wrong"], 1)
        self.assertEqual(score["placement_trial_cold_both_right"], 1)
        model.retain(memory, order, paid, "s2")
        self.assertEqual(freeze("no_retention")["placements"]["rows"][0]["path"], "trial")
        reuse = freeze()
        current, = reuse["placements"]["rows"]
        self.assertEqual((current["path"], current["ancestor"], current["sites"]), ("reuse", row["binding"], [4]))
        original_grant = deepcopy(memory)
        memory[row["problem"]]["body"]["values"][0] = 9
        with self.assertRaises(ValueError):
            freeze()
        memory = original_grant
        step(2)
        paid, score, q = settle(ledger, reuse, "s3")
        self.assertEqual(score["placement_reuse_final_lost"], 1)
        self.assertEqual(score["placement_grid_reuse_lost"], 1)
        with self.assertRaises(ValueError):
            observer.counts(dict(q, sites=[4]))
        with self.assertRaises(ValueError):
            settle(observer.PlacementHistory(), reuse, "s3")
        model.retain(memory, reuse, paid, "s3")
        self.assertFalse(memory[row["problem"]]["authorized"])
        self.assertFalse(freeze()["placements"]["rows"])
        prefix = Prefix(h, scene(2)[None, :], None)
        self.assertIsNone(solver.solve(prefix, list(c), range(3), [0]))
        self.assertEqual(solver.alternatives(solver.solve(prefix, list(c), [0, 1], [100])["fits"])[4], 2)
        self.assertIsNone(solver.shift(7, 1, 0, 7, 14))

    def test_complete_command_projection_is_not_exact(self):
        from copy import deepcopy
        from scripts import v22_experiment_composition as comp, v22_experiment_readers as ext
        from scripts import v22_experiment_applications as apps, v22_experiment_transport as roles
        from scripts.v22_operational import digest

        ring = np.uint8([2, 2, 2, 0, 7, 2, 1, 2, 0, 7, 2, 2, 2, 0, 7])
        left = roles.projections(ring, 5, (6, 0, 1))
        right = roles.projections(ring, 5, (6, 1, 1))
        self.assertNotEqual(left[0], right[0])
        self.assertEqual(left[1], right[1])
        ring[6] = 4
        self.assertNotEqual(roles.projections(ring, 5, (6, 1, 1))[1], right[1])
        self.assertIsNone(roles.projections(ring, 5, (6, 5, 0)))
        before = np.uint8([2, 2, 2, 2, 5, 2, 2, 0])
        samples, refs, groups, history = [], ["e0"], {}, {}
        current = before

        def observe(i, label):
            nonlocal current
            cmd = (6, i, 0) if i >= 0 else (2, -1, -1)
            event = "e"+str(len(refs))
            after = before.copy()
            after[-1] = label
            samples.append(original(dict(before_ref=refs[-1], event_id=event), cmd, current, [after]))
            refs.append(event)
            groups[event] = event
            current = after

        def issue(i, mode="full", tamper=False):
            cmd = (6, i, 0)
            pool = ext.Readers(samples, cmd, {}, groups, None, mode)
            choice = discover(samples, current[None, :], [cmd], {}, mode, 8, None, readers=pool)["choice"]
            config = dict(definitions=True, application_history=history, products=True, challenges=True, scopes=True,
                          trial_reuse=True, transport=True)
            claim = comp.reproduce(pool, {}, choice, None, None, **config)
            row, = claim["rows"]
            if tamper:
                signed = dict(version=1, control=False, **claim, cost=dict(allocated=0, elapsed_ns=0, compile_ns=0))
                row["transport"]["commands"][0][1] = i
                row["binding"] = digest([refs[-1], list(cmd), claim["requests"][0],
                                         {k: v for k, v in row.items() if k != "binding"}])
                comp.commitment(pool, {}, choice, None, None, signed, **config)
            return dict(mode=mode, selected=list(cmd), reads=refs.copy(), before=refs[-1], recursive=claim), row

        for i, v in ((0, 7), (5, 6)):
            observe(i, v)
            observe(-1, 0)
        self.assertIsNone(issue(0)[1]["transport"])
        self.assertIsNone(issue(1, "no_opportunity")[1]["transport"])
        self.assertEqual(issue(4)[1]["transport"]["path"], "unsupported")
        del groups["e1"]
        self.assertEqual(issue(1)[1]["transport"]["path"], "unassigned")
        groups["e1"] = "e1"
        with self.assertRaises(ValueError):
            issue(1, tamper=True)
        order, p = issue(1)
        t = p["transport"]
        self.assertIsNone(p["application"]["use"])
        self.assertEqual((t["path"], t["value"]), ("trial", 7))
        self.assertEqual([d["values"] for d in t["deletions"]], [[], [7]])
        self.assertEqual(t["routes"][0]["proof"]["eligible"], [])
        observe(1, 7)
        paid = comp.measure(order, "e5", "continuous", current, groups)
        self.assertEqual(paid[0]["transport"]["status"], "supported")
        apps.retain(history, order, paid, "e5")
        key = roles.lookup(p, t["routes"][0])
        self.assertIn(key, history)
        self.assertNotIn(roles.lookup(p, t["routes"][1]), history)
        observe(-1, 0)
        self.assertEqual(issue(2, "no_retention")[1]["transport"]["path"], "trial")
        trial, row = issue(2)
        target = row["transport"]
        self.assertEqual(target["path"], "reuse")
        self.assertEqual(target["routes"][0]["ancestor"], p["binding"])
        changed = deepcopy(history[key])
        history[key]["command"] = [6, 0, 0]
        with self.assertRaises(ValueError):
            issue(2)
        history[key] = changed
        observe(2, 6)
        groups["e7"] = "e1"
        wrong = comp.measure(trial, "e7", "continuous", current, groups)
        self.assertEqual(wrong[0]["transport"], dict(status="unknown", separation="overlap", misses=1))
        apps.retain(history, trial, wrong, "e7")
        self.assertFalse(history[key]["authorized"])
        self.assertEqual(history[key]["retired"], p["binding"])
        from collections import Counter
        from scripts import v22_application_evidence as account

        def record(ledger, tx, bill, event):
            issue = dict(tx["recursive"], version=1, control=False, cost=dict(elapsed_ns=1, allocated=2, compile_ns=0))
            detail = dict(issue=issue, payments=bill, grid=dict(signed=False, applied=None))
            location = dict(event=event, before=tx["before"])
            sample = dict(**location, mode="full", confirmation=bill[0]["group"], selected=tx["selected"],
                          boundary="continuous", recursive=detail)
            totals = Counter()
            ledger.record(sample, location, totals, lambda *args: None)
            return totals

        ledger = account.ApplicationHistory()
        first = record(ledger, order, paid, "e5")
        self.assertEqual(first["application_transport_trial_correct"], 1)
        incomplete = deepcopy(paid)
        incomplete[0]["transport"]["misses"] = 8
        with self.assertRaises(ValueError):
            record(account.ApplicationHistory(), order, incomplete, "e5")
        with self.assertRaises(ValueError):
            record(account.ApplicationHistory(), trial, wrong, "e7")
        second = record(ledger, trial, wrong, "e7")
        self.assertEqual(second["application_transport_reuse"], 1)
        self.assertEqual(second["application_transport_reuse_verified"], 0)
        self.assertEqual(second["application_transport_result_unknown"], 1)

    def test_common_domain_equals_all_inclusion_minimal_covers(self):
        from itertools import combinations, product
        from scripts import v22_trial_domains as guards
        alphabet = frozenset(range(4))
        choices = [frozenset(s) for i in range(1, 5) for s in combinations(alphabet, i)]
        for edges in product(choices, repeat=3):
            covers = [s for s in choices if all(s & e for e in edges)]
            needed = set().union(*(s for s in covers if not any(x < s for x in covers)))
            self.assertEqual(guards.minimal_union(edges), needed)
        term = dict(program=dict(input=[1], body=dict(domain=[[1]])), support=[1])
        guard = guards.compile_guard({1: [1, 2, 1], 2: [2, 1, 1], 3: [2, 1, 2]}, term, [4, 3])
        self.assertEqual(guard, dict(accepted=[1], inputs=[1, 3], target=[1, 2]))
        data = np.uint8([[1, 2, 2], [2, 1, 1], [1, 1, 2], [1, 2, 1]])
        self.assertEqual(guards.status(guard, [1, 2, 3], data, [4, 3, 4]), "diverged")
        self.assertEqual(guards.status(guard, [1, 2], data, [4, 3, 4]), "missing")
        with self.assertRaises(ValueError):
            guards.minimal_union([{1}, set()])

    def test_future_key_retains_the_trial_but_never_rewrites_the_ballot(self):
        from copy import deepcopy
        from scripts import v22_experiment_composition as comp, v22_experiment_readers as ext
        from scripts import v22_experiment_applications as apps
        a, b = (1, -1, -1), (2, -1, -1)
        current = np.uint8([8, 8, 8, 0])
        samples, refs, groups, usage = [], ["e0"], {}, {}

        def observe(c, values):
            nonlocal current
            event = f"e{len(refs)}"
            samples.append(original(dict(before_ref=refs[-1], event_id=event), c, current, [np.uint8(values)]))
            refs.append(event)
            if len(refs) > 2:
                groups[event] = event
            current = np.uint8(values)

        def issue(mode="full"):
            pool = ext.Readers(samples, a, {}, groups, None, mode)
            choice = discover(samples, current[None, :], [a], {}, mode, 8, None, readers=pool)["choice"]
            config = dict(definitions=True, application_history=usage, products=True, challenges=True, scopes=True,
                          trial_reuse=True)
            claim = comp.reproduce(pool, {}, choice, None, None, **config)
            return dict(mode=mode, selected=list(a), reads=refs.copy(), before=refs[-1], recursive=claim)

        observe(b, current)
        for point, value in (([1, 2, 2], 4), ([2, 1, 1], 3)):
            observe(b, point+[0])
            observe(a, point+[value])
        observe(b, [1, 1, 3, 0])
        first = issue()
        p, = first["recursive"]["rows"]
        self.assertIsNone(p["application"]["use"])
        self.assertEqual(p["scope"]["values"], [3, 4])
        observe(a, [1, 1, 3, 4])
        result = comp.measure(first, refs[-1], "continuous", current, groups)
        self.assertEqual(result[0]["application"]["status"], "unanswered")
        self.assertEqual(result[0]["scope"]["survivor"], 2)
        apps.retain(usage, first, result, refs[-1])
        key = (p["problem"], a)
        grant, = usage[key]["grants"]
        self.assertEqual(grant["program"]["body"], dict(domain=[[1]], values=[4], restricted=True))
        self.assertEqual(grant["experiment"], "scope")
        observe(b, [1, 2, 1, 0])
        self.assertEqual(issue("no_retention")["recursive"]["rows"][0]["application"]["path"], "split")
        trial = issue()
        side, = trial["recursive"]["rows"]
        vote = side["application"]
        self.assertEqual((vote["path"], vote["experiment"], vote["cold"]), ("reuse", "scope", None))
        self.assertEqual(vote["ancestors"], [p["binding"]])
        self.assertEqual(vote["use"]["value"], 4)
        for value in (3, 4):
            actual = np.uint8([1, 2, 1, value])
            paid = comp.measure(trial, "e9", "continuous", actual, dict(groups, e9="e9"))
            again = deepcopy(usage)
            apps.retain(again, trial, paid, "e9")
            if value == 3:
                self.assertEqual(again[key]["grants"], [])
                self.assertEqual(again[key]["retired"], [p["binding"]])
            else:
                self.assertEqual(again[key]["grants"][0]["ancestors"], [p["binding"]])
        selected = [dict(value=4, grant=grant)]
        self.assertEqual(apps.pick(selected, [dict(value=3)]), 3)
        self.assertEqual(apps.pick(selected, [dict(value=3), dict(value=4)]), 4)
        self.assertIsNone(apps.pick(selected+[dict(value=3, grant=grant)], []))
        from scripts import v22_application_evidence as account
        from collections import Counter

        def record(authority, transaction, payments, event, numbers):
            data = dict(**transaction["recursive"], version=1, control=False,
                        cost=dict(elapsed_ns=3, allocated=8, compile_ns=1))
            item = dict(issue=data, payments=payments,
                        grid=dict(signed=False, applied=None, original=None, changed=None, misses=None))
            loc = dict(before=transaction["before"], event=event)
            signature = dict(**loc, mode="full", selected=list(a), confirmation=event,
                             recursive=item, boundary="continuous")
            authority.record(signature, loc, numbers, lambda *args: None)

        for value in (3, 4):
            paid = comp.measure(trial, "e9", "continuous", np.uint8([1, 2, 1, value]), dict(groups, e9="e9"))
            authority, numbers = account.ApplicationHistory(), Counter()
            record(authority, first, result, "e7", numbers)
            record(authority, trial, paid, "e9", numbers)
            self.assertEqual(numbers["application_trial_reuse_checked"], 1)
            self.assertEqual(numbers["application_trial_missing_at_dispatch"], 1)
            self.assertEqual(numbers["application_trial_cold_missing"], 1)
            self.assertEqual(numbers["application_trial_reuse_correct"], int(value == 4))
            self.assertEqual(numbers["application_confirmed"], 0)
            with self.assertRaises(ValueError):
                record(account.ApplicationHistory(), trial, paid, "e9", Counter())

    def test_restrict_to_certified_inputs_without_rewriting_old_receipts(self):
        from copy import deepcopy
        from scripts import v22_experiment_readers as ext, v22_experiment_composition as comp
        from scripts import v22_experiment_scope as scoped, v22_application_evidence as evidence
        from collections import Counter
        a, b = (1, -1, -1), (2, -1, -1)
        samples, refs = [], ["r0"]
        current = np.uint8([4, 0])
        for cmd, values in [(b, [4, 0]), (b, [10, 0]), (a, [10, 0]), (b, [0, 0]), (a, [0, 8]), (b, [10, 0])]:
            entry = dict(before_ref=refs[-1], event_id=f"r{len(refs)}")
            refs.append(entry["event_id"])
            samples.append(original(entry, cmd, current, [np.uint8(values)]))
            current = np.uint8(values)
        groups = {r: r for r in refs[2:]}
        groups["r7"] = "r7"
        pool = ext.Readers(samples, a, {}, groups, None, "full")
        plan = discover(samples, current[None, :], [a], {}, "full", 8, None, readers=pool)
        args = (pool, {}, plan["choice"], None, None)
        config = dict(definitions=True, products=True, challenges=True, scopes=True, application_history={})
        data = comp.reproduce(*args, **config)
        body = dict(**data, version=1, control=False, cost=dict(elapsed_ns=3, allocated=8, compile_ns=1))
        r, = body["rows"]
        self.assertEqual(body["basis"]["dropped"], [1])
        self.assertEqual(r["scope"]["status"], "tested")
        self.assertEqual(comp.commitment(*args, body, **config), body)
        for key in ("exact", "routes", "values", "programs"):
            bad = deepcopy(body)
            bad["rows"][0]["scope"][key] = []
            with self.assertRaises(ValueError):
                comp.commitment(*args, bad, **config)
        order = dict(mode="full", reads=refs, selected=list(a), before=refs[-1], recursive=body)
        paid, = comp.measure(order, "r7", "continuous", current, groups)
        self.assertEqual(paid["application"]["status"], "unknown")
        self.assertEqual(paid["scope"]["verdict"], "supported")
        evidence.scope_counts(Counter(), body["basis"], r, paid, "full")
        self.assertFalse(paid["scope"]["credit"])
        for g, expected in ((None, "unknown"), ("r2", "overlap")):
            changed, = comp.measure(order, "r7", "continuous", current, dict(groups, r7=g))
            self.assertEqual(changed["scope"]["separation"], expected)
            self.assertIsNone(changed["scope"]["survivor"])
        with self.assertRaises(ValueError):
            comp.measure(order, "r7", "continuous", current, dict(groups, r1="r1"))
        del groups["r3"]
        self.assertEqual(comp.reproduce(*args, **config)["rows"][0]["scope"]["status"], "missing")
        del groups["r2"]
        self.assertEqual(scoped.basis(pool)["status"], "unverified")

    def test_order_fibres_never_extend_an_unobserved_key(self):
        from scripts.v22_experiment_definitions import temporal, fibre
        labels = [5, 5, 11, 11, 5, 11, 5, 11, 5, 11, 5, 11]
        relation = temporal(labels, list(range(1, 13)))
        self.assertEqual(relation["first_local"], 3)
        self.assertEqual(relation["history"][1]["conflict"], [4, 7])
        proof = relation["trace"][-1]["proof"]
        self.assertEqual((proof["value"], proof["support"]), (5, [7, 9, 11]))
        self.assertTrue(all(proof["deletions"]))
        self.assertEqual(proof["deletions"][-1], [4, 7])
        inside = fibre([(10,), (0,), (10,)], [0, 8, 0], (0,), [1, 3])
        self.assertEqual((inside["value"], inside["support"], inside["eligible"]), (8, [2], []))
        unseen = fibre([(10,), (0,), (10,)], [0, 8, 0], (1,), [1, 3])
        self.assertEqual((unseen["value"], unseen["local_value"], unseen["status"]), (None, None, "outside"))
        self.assertEqual(unseen["body"], inside["body"])
        mixed = fibre([(0,), (0,), (2,)], [0, 1, 1], (2,), [2, 3])
        self.assertEqual((mixed["value"], mixed["local_value"], mixed["conflict"]), (None, 1, [1, 2]))
        self.assertEqual(mixed["body"], dict(domain=[[2]], values=[1], restricted=True))

    def test_extension_is_a_distinguishing_experiment_without_authority(self):
        from scripts import v22_experiment_readers as ext, v22_search_reach as reach
        a, b = (1, -1, -1), (2, -1, -1)
        f = np.uint8([[1, 1, 1, 2, 2, 3, 3], [2, 2, 3, 4, 5, 4, 5], [1, 1, 1, 6, 6, 7, 7]])
        samples = [original(dict(event_id=f"e{i+1}", before_ref=f"e{i}"), c, f[i], [f[i+1]])
                   for i, c in enumerate((a, b))]
        groups = {s: s for s in ("e0", "e1", "e2", "e3")}

        def issue(mode, past):
            pool = ext.Readers(samples, a, {}, groups, None, mode)
            req = discover(samples, f[2:3], [a], {}, mode, 3, None, readers=pool, pending={},
                           scope=reach.Scope([], groups, past))
            return req, pool.predictions(req["choice"])

        plan, (candidate,) = issue("full", {})
        self.assertEqual(candidate["guard"]["image"], [3])
        self.assertEqual(candidate["guard"]["inside"], [])
        self.assertEqual(candidate["test"]["outside"], [7])
        self.assertEqual(candidate["test"]["pairs"], 1)
        self.assertFalse(candidate["test"]["authority"])
        self.assertEqual(candidate["trigger"], "opportunity")
        self.assertEqual(plan["frontier"]["transitions"], [])
        self.assertEqual(issue("no_opportunity", {})[1], [])
        past = {item["key"]: {"event": "e1"} for t in plan["frontier"]["extensions"] for item in t["experiments"]}
        self.assertEqual(issue("full", past)[1][0]["trigger"], "exploration")
        order = dict(plan, selected=list(a), served=False, reads=["e0","e1","e2"], predictions={"rows":[candidate]})
        for value, verdict in ((1,"neither"), (3,"constant"), (7,"copy")):
            after = np.full(7, value, np.uint8)
            tests = reach.observe_extensions(order, groups, "e3", after)
            paid, = [r for r in tests if r["problem"] == candidate["problem"]]
            self.assertEqual((paid["verdict"], paid["role"], paid["credit"]), (verdict, "prediction", False))
            after[0] = 0
            self.assertEqual(reach.observe_extensions(order, groups, "e3", after)[0]["verdict"], "split")
        self.assertEqual(reach.observe_extensions(order, groups, "e3", None)[0]["verdict"], "unobserved")

    def test_licence_masks_reopen_competition_and_never_reorder_rows(self):
        from collections import Counter
        from types import SimpleNamespace
        from scripts import v22_experiment_challenges as mask
        from scripts.v22_application_evidence import challenge_counts
        answers = [4, 3]
        port = np.uint8([[1, 2], [2, 1], [1, 1]])
        samples = [SimpleNamespace(event=f"r{i}", edits={1: 1, 2: 1} if i % 2 else {}) for i in range(1, 6)]
        pool = SimpleNamespace(samples=samples, groups={s.event: s.event for s in samples})
        app = dict(values=[3, 4], use=None, revisit="r4")
        row = dict(prior=0, reference=1, latest=3, final=[0], sources=["r2", "r4"], application=app)

        def solve(budget=65536):
            return mask.solve(pool, [1, 2], port, dict(indices=[2, 4], answers=answers),
                              dict(exact=[1, 2]), row, budget)

        test = solve()
        self.assertEqual(test["addition"], [3])
        self.assertEqual(test["pairs"], 1)
        self.assertEqual([r["inputs"] for r in test["cases"][0]["routes"]], [[2], [1]])
        self.assertEqual(test["cases"][1]["values"], [4])
        self.assertEqual(solve(test["spent"]-1), dict(status="incomplete", spent=0))
        self.assertEqual(solve(test["spent"]), test)
        self.assertIsNone(mask.measure(solve(0), [3], "separate", "full"))
        issued = dict(row, challenge=test)
        paid = dict(challenge=mask.measure(test, [3], "separate", "full"), actual=[3],
                    application=dict(separation="separate"))
        totals = Counter()
        challenge_counts(totals, issued, paid, "full")
        self.assertEqual(totals["application_challenge_broken"], 1)
        self.assertEqual(totals["application_challenge_new_survived"], 1)
        rejected = dict(paid, application=dict(separation="separate", status="withdrawn"))
        with self.assertRaises(ValueError):
            challenge_counts(totals, issued, rejected, "full")
        rejected["challenge"] = dict(paid["challenge"], verdict="withdrawn", survivor=None, broken=None)
        challenge_counts(totals, issued, rejected, "full")
        self.assertEqual(totals["application_challenge_broken"], 1)
        paid["challenge"]["survivor"] = 2
        with self.assertRaises(ValueError):
            challenge_counts(totals, issued, paid, "full")
        for mode, visibility in (("shadow", "separate"), ("full", "overlap"), ("full", "unknown")):
            receipt = mask.measure(test, [4], visibility, mode)
            self.assertEqual((receipt["survivor"], receipt["broken"], receipt["verdict"]), (None, None, "unknown"))
        self.assertEqual(mask.measure(test, [5], "separate", "full")["verdict"], "neither")
        self.assertEqual(mask.measure(test, [3, 4], "separate", "full")["verdict"], "mixed")
        pool.groups["r4"] = "r2"
        rolled = solve()
        case, = [t for t in rolled["tests"] if t["kind"] == "joint"]
        self.assertEqual(rolled["cases"][case["case"]-1]["values"], [])
        # The withdrawn root also supplied inputs. A different live
        # registration can re-establish a port, but not its old output.
        pool.groups["r4"] = "r1"
        pool.groups["r3"] = "r1"
        rolled = solve()
        world, = [t for t in rolled["tests"] if t["kind"] == "joint"]
        self.assertFalse(rolled["cases"][world["case"]-1]["hidden"])
        pool.groups["r5"] = "r1"
        rolled = solve()
        world, = [t for t in rolled["tests"] if t["kind"] == "joint"]
        self.assertEqual(rolled["cases"][world["case"]-1]["hidden"], [1, 2])
        pool.groups.clear()
        self.assertFalse(solve()["origins"])
        self.assertIsNone(mask.measure(solve(), [3], "separate", "full")["survivor"])
        fields = {-2: [-1, -1, 2, 3, 2]}
        for denied, expected in (([], [2]), ([2], []), ([2, 4], [2])):
            result = mask.images(fields, [2, 3, 2, 4], [3], denied, [], True)
            self.assertEqual(result["values"], expected)

    def test_joint_alternatives_against_complete_subsets(self):
        from itertools import product
        from scripts.v22_experiment_products import problem, READ_BUDGET
        # Every binary two-column history and query, including aliases.
        # Exhaust all nonempty subsets independently, with no pruning.
        def possibilities(fields, answers, exact):
            expected = set()
            for keep in product((False, True), repeat=len(fields)):
                if not any(keep):
                    continue
                keys = list(zip(*(col for col, use in zip(fields, keep, strict=True) if use), strict=True))
                current = keys.pop()
                if any(x == y and a != b for x, a in zip(keys, answers, strict=True)
                       for y, b in zip(keys, answers, strict=True)):
                    continue
                expected.update(answers[j-1] for j in exact if keys[j-1] == current)
            return expected

        for x, y in product(product((0, 1), repeat=4), repeat=2):
            matrix = np.uint8([x, y]).T
            for answers in ([0, 1, 0], [0, 0, 1], [1, 0, 0]):
                for exact in ([1], [2], [2, 3], [1, 2, 3]):
                    spec = dict(exact=exact, inputs=[], ordered=dict(trace=[]))
                    ans = problem([1, 2], matrix, dict(answers=answers), spec, None, READ_BUDGET)
                    expected = possibilities([x, y], answers, exact)
                    if not expected and max(exact) > 1:
                        past = [[-1]*k+answers[:4-k] for k in range(1, max(exact))]
                        expected = possibilities([x, y]+past, answers, exact)
                    self.assertEqual({r["proof"]["value"] for r in ans["alternatives"]}, expected)
                    self.assertEqual(ans["status"], ("conflict", "defined", "split")[len(expected)])
        inputs = dict(ports=[1, 2], table=np.uint8([[0, 0], [1, 1], [0, 1]]),
                      request=dict(answers=[2, 3]), spec=dict(exact=[1, 2], inputs=[], ordered=dict(trace=[])),
                      canonical=None)
        interrupted = problem(**inputs, budget=3)
        self.assertEqual((interrupted["status"], interrupted["alternatives"]), ("incomplete", []))
        self.assertEqual(problem(**inputs, budget=READ_BUDGET)["status"], "split")

    def test_consumer_requires_a_signed_endpoint_and_an_independent_later_use(self):
        for products in (False, True):
            with self.subTest(products=products):
                self.check_consumer(products)

    def check_consumer(self, products):
        from copy import deepcopy
        from scripts import v22_experiment_applications as apps, v22_experiment_composition as comp
        from scripts import v22_experiment_readers as ext, v22_application_evidence as account
        from scripts.v22_growth_evidence import Growth
        from scripts.v22_operational import digest

        a, b = (1, -1, -1), (2, -1, -1)
        initial = np.uint8([4, 0])
        samples, usage, history = [], {}, {}
        groups = {f"e{i}": f"e{i}" for i in range(40)}
        stream = Growth()

        def add(c, frame):
            nonlocal initial
            i = len(samples)
            y = np.uint8(frame)
            samples.append(original(dict(before_ref=f"e{i}", event_id=f"e{i+1}"), c, initial, [y]))
            initial = y

        for x, y in ((10, 0), (0, 8)):
            add(b, [x, 0])
            add(a, [x, y])
        paths = []
        events = [(10, 0), (0, 8), (10, 0), (0, 3), (10, 0), (0, 3), (10, 0), (0, 3), (10, 0)]
        for i, (x, y) in enumerate(events, 1):
            add(b, [x, 0])
            pool = ext.Readers(samples, a, {}, groups, None, "full")
            plan = discover(samples, initial[None, :], [a], {}, "full", 8, None, readers=pool)
            choice = plan["choice"]
            pred = dict(rows=pool.predictions(choice))
            issued = dict(command=list(a), edits=[[1, 1, 0, 0, 1]], expects_empty=i != 1)
            config = dict(definitions=True, application_history=usage, products=products, challenges=products)
            body = comp.reproduce(pool, history, choice, pred, issued, **config)
            data = dict(**body, version=1, control=False, cost=dict(elapsed_ns=3, allocated=8, compile_ns=1))
            self.assertEqual(comp.commitment(pool, history, choice, pred, issued, data, **config), data)
            record, = data["rows"]
            app = record["application"]
            if products and i == 5:
                supplied, = data["products"]
                self.assertEqual(supplied["status"], "defined")
                self.assertEqual(app["use"]["program"]["input"], [1, -4])
                self.assertEqual(app["use"]["sources"], ["e10"])
                self.assertEqual(app["ancestors"], [])
                for field in ("inputs", "proof"):
                    altered = deepcopy(data)
                    altered["products"][0]["alternatives"][0][field] = []
                    with self.assertRaises(ValueError):
                        comp.commitment(pool, history, choice, pred, issued, altered, **config)
            self.assertEqual(record["final"], None if i == 1 else [0])
            self.assertEqual(record["explicit"], i != 1)
            paths.append(app["path"])
            if i == 2:
                self.assertEqual(app["shared"], [2])
                self.assertEqual(app["use"]["sources"], ["e4"])
                self.assertEqual(app["revisit"], "e6")
                self.assertFalse(app["control"])
                for k, v in (("shared", []), ("revisit", None), ("ancestors", []), ("control", True)):
                    altered = deepcopy(data)
                    altered["rows"][0]["application"][k] = v
                    with self.assertRaises(ValueError):
                        comp.commitment(pool, history, choice, pred, issued, altered, **config)
            refs = [f"e{n}" for n in range(len(samples)+1)]
            event = f"e{len(refs)}"
            order = dict(mode="full", reads=refs, selected=list(a), before=refs[-1], recursive=data)
            actual = np.uint8([x, y])
            paid = comp.measure(order, event, "continuous", actual, groups)
            overlap = comp.measure(order, event, "continuous", actual, dict(groups, **{event: "e1"}))
            unknown = comp.measure(order, event, "continuous", actual, {j: v for j, v in groups.items() if j != "e1"})
            if app["use"]:
                for alt in (overlap, unknown):
                    self.assertEqual(alt[0]["application"]["status"], "unknown")
            if i == 4:
                self.assertEqual(paid[0]["application"]["withdrawn"], record["binding"])
                if products:
                    restricted = deepcopy(usage)
                    apps.retain(restricted, order, overlap, event)
                    last, = restricted.values()
                    self.assertEqual(overlap[0]["application"]["status"], "unknown")
                    self.assertEqual((last["status"], last["grants"]), ("restricted", []))
                    self.assertEqual(last["retired"], app["ancestors"][-1:])
            grid = account.grid(data, issued, initial[None, :], dict(frame=[[actual.tolist()]]), "continuous")
            evidence = dict(issue=data, payments=paid, grid=grid)
            trial = dict(mode="full", selected=list(a), event=event, before=refs[-1], confirmation=event, candidates=[],
                         problem=None, recursive=evidence, boundary="continuous")
            stream.ingest(dict(step=i, event=event, before=refs[-1], search_experiment=trial))
            if i == 5:
                first = stream.close()
            if i == 2:
                self.assertEqual(grid, dict(signed=True, applied=1, original=1, misses=0, changed=1))
                altered = deepcopy(trial)
                altered["recursive"]["payments"][0]["application"]["misses"] = 1
                with self.assertRaises(ValueError):
                    account.application_counts(altered)
                altered = deepcopy(trial)
                fake = altered["recursive"]["issue"]["rows"][0]
                fake["final"] = [8]
                raw = {k: v for k, v in fake.items() if k != "binding"}
                fake["binding"] = digest([refs[-1], a, data["requests"][0], raw])
                altered["recursive"]["payments"][0]["binding"] = fake["binding"]
                with self.assertRaises(ValueError):
                    account.application_counts(altered)
            apps.retain(usage, order, paid, event)
            comp.retain(history, order, paid, event)
            add(a, [x, y])
        tail = stream.close()
        self.assertEqual((first["last"], tail["last"]), (5, 9))
        total = stream.result()["counts"]
        after = ["reproof", "reuse", "reuse"] if products else ["unanswered", "unanswered", "reproof"]
        self.assertEqual(paths, ["new", "reuse", "reuse", "reuse", *after, "reproof", "reuse"])
        self.assertEqual(total["application_questions"], 9)
        self.assertEqual(total["application_used"], 9 if products else 7)
        self.assertEqual(total["application_restored"], 1)
        self.assertEqual(total["application_final_missing"], 1)
        self.assertEqual(total["application_elapsed_ns"], 27)
        self.assertEqual(stream.result()["local_chains"], 0)
        self.assertEqual(len(next(iter(usage.values()))["grants"]), 2)

    def test_recursive_first_commitment_mask_and_reuse(self):
        from scripts import v22_experiment_composition as comp, v22_experiment_readers as ext
        a, b = (1, -1, -1), (2, -1, -1)
        initial = np.uint8([0, 8, 9, 7, 8, 0, 7])
        samples, history = [], {}
        groups = {f"e{i}": f"e{i}" for i in range(18)}

        def advance(c, frame):
            nonlocal initial
            n = len(samples)
            next_frame = np.uint8(frame)
            samples.append(original(dict(before_ref=f"e{n}", event_id=f"e{n+1}"), c, initial, [next_frame]))
            initial = next_frame

        for v, f in enumerate(([1, 1, 4, 9, 4], [1, 1, 5, 9, 5], [1, 2, 2, 6, 2], [1, 2, 8, 7, 8]), 4):
            advance(b, f+[0, 0])
            advance(a, f+[v, v])

        for i, (u, v, target, path, result) in enumerate(((4, 4, 4, "new", "supported"),
                                                         (5, 3, 3, "reuse", "refuted"),
                                                         (5, 3, 3, "reproof", "supported"),
                                                         (5, 8, 8, "reuse", "supported"))):
            frame = [1, 1, u, 6, v]
            advance(b, frame+[0, 0])
            pool = ext.Readers(samples, a, {}, groups, None, "full")
            plan = discover(samples, initial[None, :], [a], {}, "full", 8, None, readers=pool)
            choice = plan["choice"]
            predictions = dict(rows=pool.predictions(choice))
            final = dict(command=list(a), edits=[[0, 5, 0, 0, target]])
            data = comp.reproduce(pool, history, choice, predictions, final)
            defined = comp.reproduce(pool, history, choice, predictions, final, definitions=True)
            self.assertEqual(len(defined["definitions"]), 1)
            self.assertEqual(defined["rows"][0]["operand_image"], defined["rows"][1]["operand_image"])
            self.assertEqual(defined["definitions"][0]["conflict"], [1, 2])
            with self.assertRaises(ValueError):
                comp.commitment(pool, history, choice, predictions, final, None, definitions=True)
            rows = data["rows"]
            self.assertEqual(len(rows), 2)
            self.assertEqual(len(data["requests"]), 1)
            self.assertEqual([p["trial"]["path"] for p in rows], [path]*2)
            self.assertEqual(rows[0]["tests"], rows[1]["tests"])
            self.assertNotEqual(rows[0]["binding"], rows[1]["binding"])
            self.assertEqual(rows[0]["trial"]["value"], 5 if result == "refuted" else target)
            sealed = dict(version=1, control=False, **data, cost=dict(elapsed_ns=0, compile_ns=0, allocated=0))
            self.assertEqual(comp.commitment(pool, history, choice, predictions, final, sealed), sealed)
            for altered in (None, dict(sealed, masks=[]), dict(sealed, rows=rows[:1]), dict(sealed, control=True)):
                with self.assertRaises(ValueError):
                    comp.commitment(pool, history, choice, predictions, final, altered)
            if i == 0:
                self.assertEqual(data["requests"][0]["cold"]["counts"], [[4, "2"]])
                self.assertEqual(data["masks"][2]["result"]["status"], "agreed")
            refs = [f"e{k}" for k in range(len(samples)+1)]
            order = dict(mode="full", reads=refs, before=refs[-1], selected=a, recursive=sealed)
            image = np.uint8(frame+[target, target])
            event = f"e{len(refs)}"
            paid = comp.measure(order, event, "continuous", image, groups)
            self.assertEqual([r["status"] for r in paid], [result]*2)
            self.assertEqual([r["errors"]["final"] for r in paid], [0, 1])
            self.assertEqual(comp.measure(order, event, "continuous", image, dict(groups, **{event:"e3"}))[0]["status"],
                             "unknown")
            self.assertIsNone(comp.measure(order, event, "reset", None, groups)[0]["errors"])
            with self.assertRaises(ValueError):
                comp.commitment(pool, history, choice, predictions, final, dict(sealed, remaining=None))
            comp.retain(history, order, paid, event)
            advance(a, image)

    def test_equal_addresses_must_rejoin_before_their_outcomes_are_known(self):
        from scripts import v22_experiment_readers as ext
        from scripts.v22_growth_evidence import Growth
        from scripts.v22_search_experiments import summary
        audit = Growth()
        billed = []

        initial = np.array([1, 1, 1, 2, 2, 3, 3], dtype=np.uint8)
        images = [[2, 2, 3, 4, 5, 4, 5], [1, 1, 1, 6, 6, 7, 7], [6, 6, 7, 4, 5, 4, 5],
                  [1, 1, 1, 8, 8, 8, 9], [8, 8, 9, 4, 5, 4, 5], [1, 1, 1, 8, 8, 8, 9],
                  [8, 8, 9, 4, 5, 4, 5], [1, 1, 1, 8, 8, 8, 9], [8, 8, 9, 4, 5, 4, 5]]
        samples, groups, history = [], {}, {}
        command = [1, -1, -1]
        for j, raw in enumerate(images, 1):
            selected = command if j % 2 else [2, -1, -1]
            event = dict(before_ref=f"e{j-1}", event_id=f"e{j}")
            if j in (3, 5, 7, 9):
                pool = ext.Readers(samples, selected, history, groups, None, "full")
                question = discover(samples, initial.reshape(1, -1), [command], {}, "full", 8, None, readers=pool)
                issued = pool.predictions(question["choice"])
                row, = issued
                self.assertEqual(row["sites"], [3])
                self.assertEqual(row["aliases"], [7] if j >= 7 else [6, 7])
                self.assertEqual(row["values"], {3: [7], 5: [8, 9], 7: [9], 9: [9]}[j])
                self.assertEqual(row["path"], {3:"new", 5:"reuse", 7:"reproof", 9:"reuse"}[j])
                self.assertEqual(row["verified"]["prefix"], 3 if j == 9 else 0)
                self.assertEqual(row["verified"]["executions"], {3: 3, 5: 10, 7: 9, 9: 3}[j])
                self.assertEqual(pool.predictions(dict(sites=[1, 2, 3])), [])
                charge = dict(elapsed_ns=1, allocated=2, compile_ns=0)
                signed = dict(version=1, control=False, rows=issued, cost=charge)
                self.assertEqual(ext.check_forecast(issued, signed), signed)
                for wrong in (None, dict(signed, control=True), dict(signed, rows=[]), dict(signed, cost={}),
                              dict(signed, rows=[dict(row, aliases=[6])])):
                    with self.assertRaises(ValueError):
                        ext.check_forecast(issued, wrong)
            after = np.asarray(raw, dtype=np.uint8)
            groups[f"e{j}"] = f"e{j}"
            if j in (3, 5, 7, 9):
                order = dict(mode="full", selected=selected, before=f"e{j-1}", predictions=signed,
                             reads=[f"e{k}" for k in range(j)])
                measured = ext.measure(order, f"e{j}", "continuous", after, groups)
                payment, = measured
                self.assertEqual(payment["status"], "refuted" if j == 5 else "supported")
                self.assertEqual(payment["retained"], 6 if j == 3 else 7)
                self.assertEqual(payment["comparison"]["cold"], 0)
                for changed, boundary in ((dict(groups, **{f"e{j}":"e1"}), "continuous"), (groups, "boundary")):
                    withheld, = ext.measure(order, f"e{j}", boundary, after, changed)
                    self.assertEqual(withheld["status"], "unknown")
                    self.assertIsNone(withheld["comparison"])
                with self.assertRaises(ValueError):
                    ext.measure(order, f"e{j}", "continuous", after, dict(groups, e1="altered"))
                ext.retain(history, order, measured, f"e{j}")
                trial = dict(before=order["before"], event=f"e{j}", selected=selected, mode="full",
                             status="no_opportunity", counts=question["counts"], binding=None, executed=0,
                             implementations=0, problem=None, served=False, changed=False, candidates=[],
                             boundary="continuous", confirmation=f"e{j}", predictions=dict(issue=signed, payments=measured))
                record = dict(step=len(billed)+1, before=order["before"], event=trial["event"], search_experiment=trial)
                billed.append(record)
                audit.ingest(record)
                if j == 3:
                    for broken in (dict(payment, actual=[]), dict(payment, errors=[1]),
                                   dict(payment, comparison=None), dict(payment, withdrawn="fake")):
                        with self.assertRaises(ValueError):
                            Growth().ingest(dict(record, search_experiment=dict(trial, predictions=dict(issue=signed,
                                                                                                       payments=[broken]))))
                if j == 9:
                    for key in ("support", "program", "checked"):
                        past = row["previous"]
                        saved = past[key]
                        past[key] = 1 if key == "checked" else "swapped"
                        with self.assertRaises(ValueError):
                            ext.signature(samples, row, len(initial))
                        past[key] = saved
            samples.append(original(event, selected, initial, [after]))
            initial = after
        counts = audit.close()["counts"]
        self.assertEqual(summary(billed)["predictions"], 4)
        self.assertEqual(counts["reader_failure_reproved"], 1)
        self.assertEqual(counts["reader_failure_split_refuted"], 1)
        self.assertEqual(counts["reader_failure_single_supported"], 2)
        self.assertEqual(counts["reader_opportunity_single_supported"], 1)
        self.assertEqual(counts["reader_failure_recovered_use"], 1)
        self.assertEqual(counts["reader_failure_recovered_over_cold"], 0)
        self.assertEqual(audit.result()["local_chains"], 0)
        from copy import deepcopy
        from scripts.v22_growth_evidence import summarize
        for change in (dict(cold=1), dict(cold=False), dict(extra=0), dict(unchanged=None),
                       dict(domain_last=20), dict(constant=0), dict(latest=33), dict(original=-1)):
            with self.subTest(change=change):
                altered = deepcopy(billed)
                payment = altered[-1]["search_experiment"]["predictions"]["payments"][0]
                payment["comparison"].update(change)
                self.assertRaises(ValueError, summarize, altered)
        from scripts.v22_operational import digest
        for change in (dict(previous=None, path="new"), dict(path="reproof"), dict(conflict=[]),
                       dict(aliases=[6, 7, 7]), dict(sources=["e1", "e3", "e5", "e9"])):
            with self.subTest(change=change):
                altered = deepcopy(billed)
                detail = altered[-1]["search_experiment"]["predictions"]
                row = detail["issue"]["rows"][0]
                row.update(change)
                del row["binding"]
                detail["payments"][0]["binding"] = row["binding"] = digest(["e8", row])
                self.assertRaises(ValueError, summarize, altered)

    def test_forecast_is_mandatory_only_for_the_issuing_version(self):
        from copy import deepcopy
        from hashlib import sha256
        from pathlib import Path
        from unittest.mock import patch
        from scripts import v22_experiment_readers as ext
        from scripts.v22_search_experiments import ExperimentReview, CATALOG, admission, measure, probe_for, summary
        from scripts.v22_operational import digest
        from scripts.v22_step_contract import search_readers

        base = Path(__file__).resolve().parents[2]
        missing = set()

        def files(_, tags):
            return {k: (base/k).read_bytes() for k in tags if k not in missing}

        with patch("scripts.v22_capabilities.snapshot", side_effect=files):
            self.assertTrue(search_readers("reader-complete"))
            missing.add("julia/TddESCat/src/ExperimentReaders.jl")
            self.assertRaises(ValueError, search_readers, "reader-dropped")
        with patch("scripts.v22_capabilities.snapshot", return_value={}):
            self.assertFalse(search_readers("before-readers"))

        a, b, c, target = [np.asarray(frame, dtype=np.uint8) for frame in (
            [1, 1, 1, 2, 2, 3, 3], [2, 2, 3, 4, 5, 4, 5],
            [1, 1, 1, 6, 6, 7, 7], [6, 6, 7, 4, 5, 4, 5])]
        selected = [1, -1, -1]
        samples = [original(dict(before_ref="e0", event_id="e1"), selected, a, [b]),
                   original(dict(before_ref="e1", event_id="e2"), [2, -1, -1], b, [c])]
        prior = dict(available_actions=[1, 2], frame=[[c.tolist()]])
        data = dict(frame=[[target.tolist()]])
        origins = {"e1": "e1", "e2": "e2"}
        readers = ext.Readers(samples, selected, {}, origins, None, "full")
        plan = discover(samples, c.reshape(1, -1), [selected], {}, "full", 8, None, readers=readers, pending={})
        plan.update(version=1, before="e2", anchor="e0", build="test", catalog=CATALOG, mode="full",
                    menu=[1, 2], reads=["e0", "e1", "e2"], origins=["e1"],
                    competition=dict(version=1, slot=1, seal=digest([selected])),
                    protection=dict(remaining=8, image=digest([[1, len(c)], sha256(c.tobytes()).hexdigest()])))
        probe = probe_for("e2", plan["choice"])
        q = probe["question"]
        choice = dict(action=dict(id=1), question=q)
        proposal = dict(**choice, search_probe=probe, source="effect_discrimination", reason="test_search_experiment",
                        subject=[probe["problem"]], control=False, ready=True)
        deleted = dict(source="search_experiment", removed=[1], changed_question=False,
                       changed_command=False, replay=dict(choice=choice))
        arb = dict(choice=choice, candidates=[proposal], served=[q], ranking_ready=[q],
                   source_replay=dict(contrasts=[deleted]))
        event = dict(before_ref="e2", event_id="e3", action=choice["action"], completion="confirmed")
        rows = readers.predictions(plan["choice"])
        signed = dict(version=1, control=False, rows=rows, cost=dict(elapsed_ns=26, allocated=8, compile_ns=0))

        def verify(active, predictions, tamper=False):
            order = admission(arb, plan, selected, predictions=predictions)
            record = dict(search_experiment=order, candidates=[choice], action=choice["action"],
                          task_arbitration=arb, generated_route=dict(offer=None, rebind=dict(status="absent")),
                          generated_reads=dict(reads=plan["reads"]), step_review=dict(route=dict(remaining=8)))
            paid = measure(order, "e3", "continuous", data, dict(origins, e3="e3"))
            if tamper:
                paid["predictions"][0]["comparison"]["cold"] = 1
            observer = ExperimentReview("full", "test", bound_competition=True, waiting_protocol=True,
                                        companions=True, readers=active)
            observer.groups.update(origins)
            return observer.verify(event, record, dict(search_experiment=paid), prior, data, "continuous", samples, {})

        result = verify(True, signed)
        old = verify(False, None)
        self.assertEqual(result["predictions"]["payments"][0]["status"], "supported")
        self.assertNotIn("predictions", old)
        counts = summary([dict(search_experiment=result)])
        self.assertEqual((counts["all_served"], counts["all_independent"], counts["predictions"]), (1, 1, 1))
        self.assertRaises(ValueError, verify, False, signed)
        self.assertRaises(ValueError, verify, True, None)
        self.assertRaises(ValueError, verify, True, signed, True)
        moved = deepcopy(signed)
        row = moved["rows"][0]
        row["aliases"].pop()
        del row["binding"]
        row["binding"] = digest(["e2", row])
        self.assertRaises(ValueError, verify, True, moved)

    def test_missing_without_conflict_is_reopened_only_by_a_matching_new_input(self):
        from scripts.v22_operational import digest
        frames = [np.array(row, dtype=np.uint8) for row in ([1,2],[2,2],[1,2],[2,2],[1,3])]
        samples = [original(dict(before_ref=f"e{i}", event_id=f"e{i+1}"),
                            [1+i%2, -1, -1], frames[i], [frames[i+1]]) for i in range(4)]
        def plan(n, mode="full", remaining=8, **kwargs):
            return discover(samples[:n], frames[n].reshape(1,2), [(1,-1,-1)], {}, mode,
                            remaining, None, **kwargs)
        legacy = plan(2)
        self.assertEqual((legacy["status"],legacy["unresolved"]), ("no_opportunity",None))
        self.assertNotIn("frontier", legacy)
        problem = digest(["e0",1,[1],1,0])
        first = plan(2, pending={})
        self.assertEqual(first["status"],"waiting")
        self.assertEqual(first["unresolved"],dict(problem=problem,conflict=[],reason="missing_input",
                                                  wake="new_visible_input"))
        self.assertEqual(first["frontier"]["pending"],[dict(problem=problem,button=1,site=1,members=1,
                                                            prior=1,source="e1",support=1)])
        ref = dict(before="e2",event="e3",slot=3,seal=digest(first))
        opened = {problem:ref}
        after = plan(4,pending=opened)
        self.assertEqual(after["frontier"]["resumed"],[dict(problem=problem,previous=ref,input=2,
                                                            appeared="e4",source="e1",support=2)])
        self.assertEqual(after["choice"],plan(4)["choice"])
        self.assertEqual(after["choice"]["ports"],[2])
        self.assertEqual(after["choice"]["values"],[3])
        self.assertIsNone(after["choice"]["previous"])
        from scripts.v22_search_reach import Scope, code
        def evaluate(mode="full", origins=None):
            cursors = [] if mode=="no_retention" else [dict(ref, eligible=[code((1,-1,-1))])]
            return plan(4, mode=mode, pending=opened, scope=Scope(cursors, origins or {"e1":"x", "e3":"y"}))
        current = evaluate()
        witness = current["choice"]["reach"]
        self.assertEqual(witness, dict(kind="new_domain", before=[], current=[3], without_inputs=[],
                         without_all=[], added=[3], replaceable=0, previous=ref, opened=[2],
                         alternatives=[dict(port=2, value=3, appeared="e4", other=None)],
                         without_rows=[3], support=["e3"], previous_rows=1, paths=1))
        self.assertEqual(evaluate(origins={"e1":"x","e3":"x"})["choice"]["reach"]["support"], [])
        self.assertEqual(evaluate(origins={"e1":"x"})["choice"]["reach"]["support"], [])
        self.assertIsNone(evaluate("no_opportunity")["choice"])
        self.assertEqual(evaluate("no_failure")["choice"]["trigger"], "opportunity")
        unknown = plan(4, mode="no_opportunity", pending={}, scope=Scope([], {}))
        self.assertEqual(unknown["choice"]["trigger"], "exploration")
        self.assertEqual(unknown["choice"]["legacy_trigger"], "opportunity")
        self.assertEqual(unknown["choice"]["reach"], {"kind":"unknown"})
        self.assertEqual((unknown["counts"]["opportunities"], unknown["counts"]["explorations"]), (0,1))
        self.assertEqual(evaluate("no_retention")["choice"]["trigger"], "exploration")
        self.assertNotIn("reach", after["choice"])
        for opts in (dict(mode="shadow"),dict(mode="no_retention"),dict(mode="no_discovery"),
                     dict(remaining=1),dict(available=False)):
            self.assertEqual(plan(4, pending=opened,**opts)["frontier"]["resumed"], [])
        for bad in (dict(ref,event="e4"),dict(ref,before="e1"),dict(ref,slot=5)):
            with self.assertRaises(ValueError):
                plan(4,pending={problem:bad})
        # The new input may agree with the reference. Recover its source
        # without inventing a disagreement, a vote, service or a payment.
        from scripts.v22_growth_evidence import Growth
        extra = original(dict(before_ref="e4",event_id="e5"), [2,-1,-1],frames[4],[frames[2]])
        seen = []
        agreed = discover([*samples,extra], frames[2].reshape(1,2), [(1,-1,-1)], {}, "full", 8, None,
                          pending=opened, audit=seen)
        self.assertEqual((agreed["status"],agreed["choice"]),("no_opportunity",None))
        self.assertEqual(len(agreed["frontier"]["resumed"]),1)
        self.assertEqual([(r["problem"],r["status"],r["options"]) for r in seen], [(problem,"input_ready",0)])
        self.assertEqual(seen[0]["resumed"]["appeared"],"e4")
        late = dict(ref,slot=5,event="e5",before="e4")
        with self.assertRaises(ValueError):
            discover([*samples,extra],frames[2].reshape(1,2),[(1,-1,-1)],{},"full",8,None,pending={problem:late})
        growth = Growth()
        growth.experiment(dict(step=1),dict(problem=None,candidates=[
            dict(problem=problem, trigger="prerequisite", status="missing_input")]))
        growth.experiment(dict(step=2),dict(problem=None,candidates=seen))
        self.assertEqual(growth.states["experiment",problem]["status"],"input_ready")
        self.assertEqual((growth.counts["experiment_bound"],growth.counts["independent"]),(0,0))

    def test_old_aliases_and_current_agreement_are_distinct(self):
        from scripts.v22_search_reach import Scope, code
        arm, peer = [1,-1,-1], [2,-1,-1]

        def proof(last, scope=None):
            frames = [np.array(x, np.uint8) for x in ([1,2,2,2],[2,3,3,4],[1,3,3,4],last)]
            samples = [original(dict(before_ref=f"e{i}",event_id=f"e{i+1}"), c, frames[i], [frames[i+1]])
                       for i,c in enumerate((arm,peer,peer))]
            earlier = dict(before="e2",event="e3",slot=3,seal="sealed",eligible=[code(scope or arm)])
            current = discover(samples, frames[3].reshape(1,4), [arm], {}, "full", 5, None, pending={},
                               scope=Scope([earlier], {}))
            return current["choice"]["reach"]
        # Opening another spelling of 3 changes neither availability nor decision.
        same = proof([1,3,3,4])
        self.assertEqual((same["kind"],same["current"],same["opened"]), ("equivalent",[3,4],[]))
        # Splitting an old equal column does not invent a fresh pixel reader.
        split = proof([1,3,5,4])
        self.assertEqual(split["before"], [3,4])
        self.assertEqual(split["without_all"], [3,4,5])
        self.assertEqual((split["kind"],split["added"]), ("equivalent",[]))
        self.assertEqual(proof([1,3,5,4], peer), dict(kind="unknown"))

    def test_waiting_protocol_comes_only_from_the_producer(self):
        from pathlib import Path
        from unittest.mock import patch
        from scripts.v22_step_contract import waiting_supplied
        root = Path(__file__).resolve().parents[2]
        omissions = [None]
        def sources(_, tags):
            return {k:(root/k).read_bytes() for k in tags if k != omissions[0]}
        with patch("scripts.v22_capabilities.snapshot",side_effect=sources):
            self.assertTrue(waiting_supplied("working-implementation"))
            for name in ("julia/TddESCat/src/ExperimentSearch.jl","julia/TddESCat/src/ExperimentPayment.jl",
                         "scripts/v22_search_experiments.py"):
                omissions[0] = name
                with self.assertRaises(ValueError):
                    waiting_supplied("without-"+name)
        with patch("scripts.v22_capabilities.snapshot",return_value={}):
            self.assertFalse(waiting_supplied("legacy-implementation"))

    def test_review_preserves_original_protocol_and_checks_recovery_before_payment(self):
        from copy import deepcopy
        from hashlib import sha256
        from scripts.v22_operational import digest
        from scripts.v22_search_experiments import ExperimentReview, CATALOG, admission, measure, probe_for, summary

        images = [np.array(row, dtype=np.uint8) for row in ([1,2],[2,2],[1,2],[2,2],[1,3],[3,3])]
        samples = [original(dict(before_ref=f"e{i}", event_id=f"e{i+1}"),
                            [1+i%2, -1, -1], images[i], [images[i+1]]) for i in range(5)]
        groups = {f"e{i}":f"e{i}" for i in range(1,6)}
        def issue(i, pending, edit=None):
            s, image = samples[i], images[i]
            action = dict(id=s.command[0])
            event = dict(before_ref=s.before,event_id=s.event,action=action,completion="confirmed")
            p = discover(samples[:i],image.reshape(1,2),[s.command],{},"full",8,None,pending=pending)
            choice = p["choice"]
            plan = dict(p,version=1,before=s.before,anchor="e0",build="test",catalog=CATALOG,mode="full",
                        menu=[1,2],reads=[f"e{j}" for j in range(i+1)],origins=choice["sources"] if choice else [],
                        protection=dict(remaining=8,image=digest([[1,2],sha256(image.tobytes()).hexdigest()])),
                        competition=dict(version=1,slot=1,seal=digest([s.command])))
            arb = dict(candidates=[])
            if choice:
                probe = probe_for(s.before,choice)
                q = probe["question"]
                pick = dict(question=q,action=action)
                entry = dict(pick,search_probe=probe,source="effect_discrimination",reason="test_search_experiment",
                             subject=[probe["problem"]],control=False,ready=True)
                replay = dict(source="search_experiment",removed=[1],changed_question=False,changed_command=False,
                              replay=dict(choice=pick))
                arb = dict(candidates=[entry],choice=pick,served=[q],ranking_ready=[q],source_replay=dict(contrasts=[replay]))
            if edit:
                edit(plan)
            order = admission(arb,plan,s.command)
            decision = dict(search_experiment=order,action=action,candidates=[dict(action=action)],task_arbitration=arb,
                            generated_route=dict(offer=None,rebind=dict(status="absent")),
                            generated_reads=dict(reads=plan["reads"]),step_review=dict(route=dict(remaining=8)))
            data = dict(frame=[[images[i+1].tolist()]])
            check = dict(search_experiment=measure(order,s.event,"continuous",data,groups))
            return dict(event=event,decision=decision,check=check,prior=dict(frame=[[image.tolist()]],available_actions=[1,2]),
                        data=data,boundary="continuous",samples=samples[:i],projections={})

        def observer(enabled):
            r = ExperimentReview("full","test",bound_competition=True,waiting_protocol=enabled)
            r.groups.update(e1="e1",e2="e2")
            return r
        old, opening = issue(2,None), issue(2,{})
        legacy = observer(False).verify(**old)
        self.assertNotIn("frontier",legacy)
        self.assertEqual(legacy["status"],"no_opportunity")
        for enabled, wrong in ((False,opening),(True,old),
                               (True,issue(2,{},lambda p:p["frontier"]["pending"].clear()))):
            with self.assertRaises(ValueError):
                observer(enabled).verify(**wrong)
        cut = deepcopy(opening)
        cut["boundary"] = cut["check"]["search_experiment"]["boundary"] = "boundary"
        interrupted = observer(True)
        interrupted.verify(**cut)
        self.assertEqual(interrupted.pending,{})
        refused = observer(True)
        cut["check"]["search_experiment"]["net"] = 1
        with self.assertRaises(ValueError):
            refused.verify(**cut)
        self.assertEqual(refused.pending,{})
        review = observer(True)
        row = review.verify(**opening)
        initial = row
        self.assertEqual((row["status"],row["result"],row["net"]),("waiting","not_issued",None))
        problem = row["frontier"]["pending"][0]["problem"]
        expected = {problem:dict(before="e2",event="e3",slot=3,seal=row["seal"])}
        self.assertEqual(review.pending,expected)
        review.verify(**issue(3,expected))
        for edit in (lambda p:p["frontier"]["resumed"].clear(),
                     lambda p:p["frontier"]["resumed"][0].update(appeared="e3"),
                     lambda p:p["frontier"]["resumed"][0]["previous"].update(seal="other")):
            with self.assertRaises(ValueError):
                review.verify(**issue(4,deepcopy(expected),edit))
        row = review.verify(**issue(4,expected))
        self.assertEqual(row["frontier"]["resumed"][0]["previous"],expected[problem])
        counts = summary([dict(search_experiment=r) for r in (initial,row)])
        self.assertEqual((counts["prerequisite_pending"],counts["prerequisite_resumed"],counts["all_served"]),(1,1,1))
        self.assertNotIn("prerequisite_pending",summary([dict(search_experiment=legacy)]))
        self.assertTrue(row["served"])
        self.assertEqual((row["result"],row["separation"]),("supported","separate"))
        self.assertNotIn(problem,review.pending)
        review.reset()
        self.assertEqual(review.pending,{})

    def test_no_retroactive_click_after_arbitration(self):
        from scripts.v22_search_experiments import proposal_commands
        from scripts.v22_operational import digest
        a,b,c = (6,1,0),(6,2,0),(6,3,0)
        def stamp(order):
            return dict(version=1,slot=order.index(c)+1 if c in order else 0,seal=digest(order))
        def replay(order, marker, selected=c, before="e", supplemental=True):
            original = dict(before="e",competition=[dict(action=list(k)) for k in (a,b)])
            extra = dict(work=dict(before="e",competition=[dict(action=list(c))]))
            record = dict(scalar_work=original,scalar_supplement=extra if supplemental else None,
                          search_experiment=dict(competition=marker))
            return proposal_commands(order,selected,before,record)
        issued = [a,c,b]
        self.assertEqual(replay(issued,stamp([a,b])),[a,b])
        self.assertEqual(replay(issued,stamp([c,a,b])),[c,a,b])
        for args in (([b,c,a],stamp([a,b])), (issued,stamp([a,b]),c,"e",False),
                     (issued,stamp([a,b]),c,"f"), (issued,dict(stamp([a,b]),slot=1)),
                     (issued,stamp([a,b]),a), (issued,None), (issued,dict(stamp([a,b]),slot=False)),
                     ([a,b,c,c],stamp([a,b])),(issued,dict(stamp([a,b]),version=2))):
            with self.assertRaises(ValueError):
                replay(*args)

    def test_both_triggers_and_removal(self):
        images = [np.array([1, 2, 2, 2]), np.array([2, 3, 4, 3]), np.array([1, 3, 4, 3]),
                  np.array([3, 3, 4, 3]), np.array([1, 4, 4, 5])]
        samples = [original(dict(before_ref=f"e{i}", event_id=f"e{i+1}"),
                            [i % 2 + 1, -1, -1], images[i], [images[i+1]]) for i in range(4)]
        def study(i, mode="full"):
            return discover(samples[:i], images[i].reshape(1, -1), [(1, -1, -1)], {}, mode, 8, None)

        first = study(2)["choice"]
        self.assertEqual((first["trigger"], first["sites"], first["values"]), ("opportunity", [1], [3, 4]))
        self.assertEqual(first["problem"], study(2, "shadow")["choice"]["problem"])
        self.assertIsNone(study(2, "no_opportunity")["choice"])
        second = study(4)["choice"]
        self.assertEqual((second["trigger"], second["conflict"]), ("failure", ["e1", "e3"]))
        self.assertIsNone(study(4, "no_failure")["choice"])

    def test_real_origin_and_independent_payment(self):
        from scripts.v22_search_experiments import ExperimentReview, CATALOG, admission, measure, probe_for, summary, totals
        from scripts.v22_operational import digest
        from hashlib import sha256

        a = np.array([1, 2, 2, 2], dtype=np.uint8)
        b = np.array([2, 3, 4, 3], dtype=np.uint8)
        c = np.array([1, 3, 4, 3], dtype=np.uint8)
        samples = [original(dict(before_ref="e0", event_id="e1"), [1, -1, -1], a, [b]),
                   original(dict(before_ref="e1", event_id="e2"), [2, -1, -1], b, [c])]
        selected = [1, -1, -1]
        plan = discover(samples, c.reshape(1, -1), [selected], {}, "full", 8, None)
        plan.update(version=1, before="e2", anchor="e0", build="build", catalog=CATALOG, mode="full",
                    menu=[1, 2, 6, 7], reads=["e0", "e1", "e2"], origins=["e1"],
                    protection=dict(remaining=8, image=digest([[1, 4], sha256(c.tobytes()).hexdigest()])))
        probe = probe_for("e2", plan["choice"])
        question = probe["question"]
        choice = dict(action=dict(id=1), question=question)
        candidate = dict(**choice, search_probe=probe, source="effect_discrimination", reason="test_search_experiment",
                         subject=[probe["problem"]], control=False, ready=True)
        replay = dict(source="search_experiment", removed=[1], changed_question=False,
                      changed_command=False, replay=dict(choice=choice))
        arb = dict(choice=choice, candidates=[candidate], served=[question], ranking_ready=[question],
                   source_replay=dict(contrasts=[replay]))
        order = admission(arb, plan, selected)
        survivor = dict(action=choice["action"], question="independent")
        deferred = dict(arb, choice=survivor, ranking_ready=["independent"], ready=[question, "independent"],
                        served=[question, "independent"], service_vote_version=1,
                        source_replay=dict(contrasts=[dict(replay, replay=dict(choice=survivor))]))
        with self.assertRaises(ValueError):
            admission(deferred, plan, selected)
        passive = admission(deferred, plan, selected, companions=True)
        self.assertTrue(passive["companion"] and passive["served"] and not passive["ranked"])
        self.assertFalse(passive["authority"] or passive["changed"])
        for bad in (dict(served=["independent"]), dict(ready=["independent"]), dict(service_vote_version=0),
                    dict(choice=choice), dict(candidates=[dict(candidate, control=True)])):
            with self.assertRaises(ValueError):
                admission(dict(deferred, **bad), plan, selected, companions=True)
        event = dict(before_ref="e2", event_id="e3", action=dict(id=1), completion="confirmed")
        decision = dict(search_experiment=order, candidates=[choice], action=choice["action"],
                        task_arbitration=arb, generated_route=dict(offer=None, rebind=dict(status="absent")),
                        generated_reads=dict(reads=plan["reads"]), step_review=dict(route=dict(remaining=8)))
        prior, data = dict(frame=[[c.tolist()]], available_actions=plan["menu"]), dict(frame=[[[2, 3, 4, 3]]])
        groups = {"e1": "origin", "e2": "e2"}
        roots = {**groups, "e3": "e3"}
        plan["origins"] = ["origin"]
        decision["search_experiment"] = order = admission(arb, plan, selected)
        check = dict(search_experiment=measure(order, "e3", "continuous", data, roots))
        self.assertEqual(check["search_experiment"]["net"], -1)
        self.assertEqual(measure(order, "e3", "continuous", data, groups)["status"], "unknown")
        self.assertEqual(measure(order, "e3", "continuous", data, dict(roots, e3="e2"))["separation"], "overlap")
        self.assertIsNone(measure(order, "e3", "boundary", data, roots)["net"])

        def verify(bound=False, companions=False, **updates):
            r = ExperimentReview("full", "build", bound_competition=bound, companions=companions)
            r.groups.update(groups)
            args = dict(event=event, decision=decision, check=check, prior=prior, data=data,
                        boundary="continuous", samples=samples, projections={})
            return r.verify(**{**args, **updates})

        row = verify()
        side = admission(deferred, plan, selected, companions=True)
        record = dict(decision, task_arbitration=deferred, search_experiment=side)
        bill = dict(search_experiment=measure(side, "e3", "continuous", data, roots))
        passive = verify(companions=True, decision=record, check=bill)
        self.assertEqual((passive["companion"], passive["ranked"], passive["served"], passive["net"]),
                         (True, False, True, -1))
        with self.assertRaises(ValueError):
            verify(decision=record, check=bill)
        marker = dict(version=1,slot=1,seal=digest([selected]))
        stamped = admission(arb,dict(plan,competition=marker),selected)
        payment = dict(search_experiment=measure(stamped,"e3","continuous",data,roots))
        frozen = dict(decision,search_experiment=stamped)
        rebound = verify(True,decision=frozen,check=payment)
        self.assertEqual((row["problem"],row["selected"],row["errors"]),
                         (rebound["problem"],rebound["selected"],rebound["errors"]))
        with self.assertRaises(ValueError):
            verify(True)
        with self.assertRaises(ValueError):
            verify(False,decision=frozen,check=payment)
        self.assertEqual(row["result"], "refuted")
        self.assertEqual(["origin"],row["origins"])
        self.assertEqual((row["confirmation"], row["actual"], row["errors"][0]),("e3",[2],1))
        self.assertEqual(row["peers"],dict(unchanged=1,original=0,latest=0,latest_event="e1"))
        self.assertIn(row["problem"],[q["problem"] for q in row["candidates"]])
        counts = summary([{"search_experiment": row}])
        self.assertEqual(totals([counts, counts])["all_net_member_hits"], -2)
        with self.assertRaises(ValueError):
            verify(check=dict(search_experiment={**check["search_experiment"], "net": 1}))
        with self.assertRaises(ValueError):
            verify(decision=dict(decision, search_experiment=dict(order, authority=True)))
        with self.assertRaises(ValueError):
            verify(event=dict(event, action=dict(id=2)))
        with self.assertRaises(ValueError):
            verify(data=dict(frame=[[[4, 3, 4, 3]]]))
        with self.assertRaises(ValueError):
            admission(dict(arb, source_replay=dict(contrasts=[dict(replay, removed=[2])])), plan, selected)

        # A new outer seal and a matching payment cannot turn an invented
        # frontier into a pre-receipt observation or select an older build.
        from scripts.v22_search_reach import Scope
        from copy import deepcopy
        fresh = discover(samples, c.reshape(1, -1), [selected], {}, "full", 8, None, pending={},
                         scope=Scope([], groups, {}), discrimination=True)
        current = dict(plan, **fresh)
        primary = dict(candidate, search_probe=probe_for("e2", current["choice"]))
        ballot = dict(arb, candidates=[primary])

        def reviewed(frozen, enabled=True):
            reviewer = ExperimentReview("full", "build", waiting_protocol=True, reachability=True,
                                        extensions=True, discrimination=enabled)
            reviewer.groups.update(groups)
            request = admission(ballot, frozen, selected)
            sent = dict(decision, task_arbitration=ballot, search_experiment=request)
            paid = dict(search_experiment=measure(request, "e3", "continuous", data, roots))
            return reviewer.verify(event, sent, paid, prior, data, "continuous", samples, {})

        self.assertEqual(reviewed(current)["net"], -1)
        old_contract = deepcopy(current)
        del old_contract["frontier"]["discrimination"]
        self.assertEqual(reviewed(old_contract, False)["net"], -1)
        with self.assertRaises(ValueError):
            reviewed(old_contract)
        with self.assertRaises(ValueError):
            reviewed(current, False)
        for field in ("guaranteed", "affected", "work"):
            bad = deepcopy(current)
            bad["frontier"]["discrimination"]["scores"][0][field] = 99
            with self.subTest(field=field), self.assertRaises(ValueError):
                reviewed(bad)

    def test_coordinate_and_guard_lifetime(self):
        from scripts.v22_generated_routes import source_coverage
        from scripts.v22_search_experiments import representatives
        a, b, c = map(np.array, ([1, 2, 2, 2], [2, 3, 4, 3], [1, 3, 4, 3]))
        commands = [(6, 0, 1), (6, 1, 1), (6, 0, 0), (6, 1, 0)]
        samples = [original(dict(before_ref="a", event_id="b"), [6, 1, 0], a, [b]),
                   original(dict(before_ref="b", event_id="c"), [2, -1, -1], b, [c])]
        frame = c.reshape(2, 2)
        self.assertEqual(representatives(samples, frame, commands), commands)
        choice = discover(samples, frame, commands, {}, "full", 8, None)["choice"]
        self.assertEqual(choice["verification"]["projection"], "click")
        self.assertEqual(choice["verification"]["nodes"], len(choice["ports"])-1)
        self.assertEqual(choice["values"][0], frame[choice["command"][2], choice["command"][1]])
        from scripts.v22_search_reach import Scope, code
        frontier = discover(samples, frame, commands, {}, "full", 8, None, pending={},
                            scope=Scope([], {"b": "g"}, {}), discrimination=True)["frontier"]["discrimination"]
        self.assertEqual([r["command"] for r in frontier["rows"]], list(map(code, commands)))
        self.assertEqual(frontier["scores"], [dict(guaranteed=0, affected=1, work=dict(reads=3, clicks=1))])
        self.assertEqual(frontier["basis"][0]["inputs"], [0, 2, 3])
        self.assertEqual(frontier["winner"], 1)
        with self.assertRaises(ValueError):
            representatives(samples, frame, [(6, 2, 0)])
        source = np.array([1, 3])
        final = np.array([2, 3])
        hold = {(1, 0): 3}
        def audit(command, frames):
            occurrence = original(dict(before_ref="a", event_id="b"), [1, -1, -1], source, frames)
            return source_coverage((command, -1, -1), [occurrence], source.reshape(1, 2), {(0, 0): 2}, hold, ["b"])
        self.assertEqual(audit(1, [final]), (True, False))
        self.assertEqual(audit(2, [final]), (False, False))
        self.assertEqual(audit(1, [np.array([2, 4]), final]), (False, True))

    def test_version_cannot_be_selected_by_record(self):
        from unittest.mock import patch
        from scripts import v22_step_contract as contract
        with patch.object(contract, "experiments_supplied", return_value=True):
            record = dict(search_experiment_version=1, search_experiment_mode="full")
            self.assertEqual(contract.experiment_declaration("commit", record), "full")
            for bad in ({}, dict(record, search_experiment_version=True),
                        dict(record, unified_search_mode="shadow"), dict(record, search_experiment_mode="opaque")):
                self.assertRaises(ValueError, contract.experiment_declaration, "commit", bad)
        with patch.object(contract, "experiments_supplied", return_value=False):
            self.assertRaises(ValueError, contract.experiment_declaration, "commit", record)


class DiscriminationTests(TestCase):
    def test_transient_loss_and_shared_ancestors(self):
        from scripts.v22_experiment_discrimination import protection, components
        support = {"a": {"1", "2"}, "b": {"2", "3"}, "c": {"3"}, "d": {"4"}}
        self.assertEqual(components(support, support)[0], 2)
        command = (1, -1, -1)
        frame = np.uint8([[5, 3]])
        before = frame.ravel()
        offer = dict(kind="continue", command=list(command),
                     plan=dict(wanted=[[1, 0, 3]], holds=[[0, 0, 5]], protected=[[0, 0, 5]]))
        self.assertEqual(protection([], frame, command, offer, []), "unknown")
        self.assertEqual(protection([], frame, (2, -1, -1), offer, []), "reserved")
        prefix = dict(before_ref="e0", event_id="e1")
        clear = original(prefix, command, before, [before])
        transient = original(prefix, command, before, [np.uint8([2, 3]), before])
        self.assertEqual(protection([clear], frame, command, offer, []), "clear")
        self.assertEqual(protection([clear, transient], frame, command, offer, []), "damage")

    def test_replay_complete_frame_or_no_proof(self):
        from scripts.v22_experiment_discrimination import interpretations, dominated_by
        self.assertEqual(interpretations([2, 2], [2], True), dict(guaranteed=0, possible=0))
        self.assertEqual(interpretations([2, 2, 5], [2], True), dict(guaranteed=0, possible=1))
        self.assertEqual(interpretations([2, 3, 5], [2, 3], True), dict(guaranteed=1, possible=3))
        self.assertEqual(interpretations([2, 3, 5], [2, 3], False), dict(guaranteed=0, possible=3))
        self.assertEqual(dominated_by([]), [])
        scores = [dict(guaranteed=g, affected=a, work=None if r is None else dict(reads=r, clicks=c))
                  for g in range(6) for a in range(1, 5) for r in (None, 2, 3, 6) for c in (0, 1)]

        def dominates(x, y):
            return (x["work"] and y["work"] and x["work"]["clicks"] == y["work"]["clicks"]
                    and x != y and x["guaranteed"] >= y["guaranteed"] and x["affected"] >= y["affected"]
                    and x["work"]["reads"] <= y["work"]["reads"])

        ids = dominated_by(scores)
        for entry, j in zip(scores, ids, strict=True):
            if j:
                self.assertTrue(dominates(scores[j-1], entry))
                self.assertEqual(ids[j-1], 0)
            else:
                self.assertFalse(any(dominates(x, entry) for x in scores))

    def test_open_extension_and_producer_version(self):
        from scripts.v22_search_reach import Scope
        from scripts.v22_step_contract import discrimination_supplied
        from pathlib import Path
        from unittest.mock import patch
        root = Path(__file__).resolve().parents[2]

        def source(missing, tags):
            return {k: (root/k).read_bytes() for k in tags if k != missing}

        with patch("scripts.v22_capabilities.snapshot", side_effect=source):
            self.assertEqual(discrimination_supplied("working"), 2)
            for missing in ("julia/TddESCat/src/ExperimentPreparations.jl", "julia/TddESCat/src/OnlineSession.jl",
                            "julia/TddESCat/src/ExperimentDiscrimination.jl",
                            "scripts/v22_experiment_discrimination.py", "scripts/v22_search_experiments.py"):
                with self.assertRaises(ValueError):
                    discrimination_supplied(missing)
        def version_one(_, paths):
            return {k: (root/k).read_bytes().replace(b"revisit_preparation", b"removed")
                    .replace(b"preparation=preparation_failure", b"removed")
                    .replace(b'route=decision_record["generated_route"],generated)', b"removed")
                    for k in paths if not k.endswith("/ExperimentPreparations.jl")}

        with patch("scripts.v22_capabilities.snapshot", side_effect=version_one):
            self.assertIs(discrimination_supplied("prior_frontier"), True)
        with patch("scripts.v22_capabilities.snapshot", return_value={}):
            self.assertFalse(discrimination_supplied("older"))

        a, b = (1, -1, -1), (2, -1, -1)
        f = np.uint8([[1, 2, 2, 2], [2, 3, 4, 5], [1, 3, 4, 3]])
        samples = [original(dict(event_id=f"e{i+1}", before_ref=f"e{i}"), c, f[i], [f[i+1]])
                   for i, c in enumerate((a, b))]

        def plan(*, enabled=True, remaining=3, mode="full"):
            return discover(samples, f[2:3], [a], {}, mode, remaining, None,
                            pending={}, scope=Scope([], {"e1": "r"}, {}), discrimination=enabled)

        self.assertNotIn("discrimination", plan(enabled=False)["frontier"])
        stamp = plan()["frontier"]["discrimination"]
        self.assertEqual(stamp["winner"], 1)
        self.assertEqual(stamp["scores"][0]["guaranteed"], 0)
        self.assertEqual(stamp["rows"][0]["possible"], 3)
        self.assertEqual(stamp["basis"][0]["inputs"], [2, 3, 4])
        self.assertIsNone(plan(remaining=1)["frontier"]["discrimination"]["winner"])
        self.assertIsNone(plan(mode="no_discovery")["frontier"]["discrimination"]["winner"])
        # A new interpreter must not change a previously issued ticket.
        with patch("scripts.v22_experiment_discrimination.revisit_preparation",
                   side_effect=AssertionError("unbound revisit")):
            self.assertEqual(plan(enabled=discrimination_supplied("prior_frontier"))["frontier"]["discrimination"], stamp)
            for mode in ("shadow", "no_failure", "no_discovery", "no_retention"):
                self.assertEqual(plan(enabled=2, mode=mode), plan(enabled=True, mode=mode))
            with self.assertRaisesRegex(AssertionError, "unbound"):
                plan(enabled=2)


class PreparationReview(TestCase):
    def test_paid_failure_opens_only_the_same_joint_requirement(self):
        from scripts import v22_experiment_discrimination as check
        from scripts.v22_operational import digest
        from scripts.v22_search_reach import code, Scope
        from types import SimpleNamespace

        c, caller = [1, -1, -1], [2, -1, -1]
        purpose = digest(["e0", 1, [2, 3], 2, 0])
        rows = [dict(phase=0, command=c, problem=digest(["e0", 1, sites, 2, 0]), sites=sites,
                     sources=["e1", "e2", "e3"], prior=2, answers=[2, 4, 2], ports=[1, 4], values=[2, 4],
                     path="new", guard=dict(observed=[2, 4]), trigger="failure", reference=2, test=None)
                for sites in ([1], [2, 3])]
        active = dict(basis=[dict(problem=purpose)], scores=[dict(guaranteed=1)],
                      rows=[dict(basis=1, command=code(c), score=1)])
        order = dict(selected=c, before="e2", mode="full", anchor="e0",
                     reads=["e0", "e1", "e2"], frontier=dict(discrimination=active))
        request = dict(caller=caller, wanted=[[1, 0, 4], [2, 0, 4]], holds=[], sources=["e1", "e2"])
        claim = dict(kind="prepare", scope="scope", proof="proof", command=c, plan=request,
                     effect=dict(prior=4, members=[[1, 0], [2, 0]], phase=0))
        route = dict(before="e2", selected=c, served=True, question="q", offer=claim)
        receipt = dict(before="e2", selected=c, served=True, question="q", event="e3",
                       handoff=dict(status="refuted"), withdrawn="proof")
        groups = {"e1": "a", "e2": "b", "e3": "c"}

        def failed(*, signed=order, previous=route, actual=receipt, roots=groups):
            return check.preparation_failure(signed, previous, actual, roots,
                                             np.uint8([[2, 2, 2, 1]]), [[2, 2, 2, 3]], "e3")

        proof = failed()
        self.assertEqual(proof["problem"], purpose)
        for mode in ("shadow", "no_retention", "no_discovery", "no_failure"):
            self.assertIsNone(failed(signed=dict(order, mode=mode)))
        self.assertIsNone(failed(actual=dict(receipt, withdrawn="other")))
        self.assertIsNone(failed(roots=dict(groups, e3="a")))
        self.assertIsNone(failed(roots=dict(groups, e2=None)))
        self.assertIsNone(failed(previous=dict(route, served=False)))
        for edit in (dict(holds=[[0, 0, 2]]), dict(wanted=[[1, 0, 4]]), dict(wanted=[[1, 0, 4], [2, 0, 9]])):
            self.assertIsNone(failed(previous=dict(route, offer=dict(claim, plan=dict(request, **edit)))))
        cursor = dict(slot=3, event="e3", before="e2", seal="old", eligible=[code(c)], preparation=proof)
        prefix = [SimpleNamespace(event=f"e{i}", before=f"e{i-1}", command=c) for i in range(1, 4)]
        prior = dict(event="e3", status="supported", retired=None, program=dict(operation="at"), port=1,
                     checked=2, support=digest([["e1", "e2"], [2, 4]]), binding="reader")
        active = (rows[0]["problem"], tuple(c))

        def solve(*, opening=cursor, roots=groups, selection=(tuple(c), tuple(caller)), change=None,
                  offer=None, aliases=(1, 4), work=2, retained=None):
            candidates = [(dict(rows[0]), [1, 4], dict(reads=2, clicks=0)),
                          (dict(rows[1], **(change or {})), list(aliases), dict(reads=work, clicks=0))]
            plan = check.discriminate(selection, candidates, [], roots, {})
            return check.revisit_preparation(plan, candidates, Scope([opening], roots, {}), prefix, selection,
                                             offer, 4, {active: prior} if retained is None else retained)
        self.assertEqual(solve(retained={})["winner"], 1)
        for altered in (dict(event="e2"), dict(port=4), dict(retired="old"), dict(support="different")):
            self.assertEqual(solve(retained={active: dict(prior, **altered)})["winner"], 1)
        self.assertEqual(solve()["winner"], 2)
        self.assertEqual(solve()["revisit"]["original"], 1)
        self.assertEqual(solve(selection=(tuple(c),))["winner"], 1)
        self.assertEqual(solve(offer=claim)["winner"], 1)
        self.assertEqual(solve(aliases=(1, 4, 5))["winner"], 1)
        self.assertEqual(solve(work=3)["winner"], 1)
        self.assertEqual(solve(roots=dict(groups, e3="z"))["winner"], 1)
        self.assertEqual(solve(retained={active: prior, (purpose, tuple(c)): prior})["winner"], 1)
        for r in rows:
            q = digest(["effect_discrimination", ["search_experiment", r["problem"], c]])
            self.assertEqual(solve(opening=dict(cursor, reserved=q))["winner"], 1)
        for change in (dict(sites=[2]), dict(values=[2, 3]), dict(reference=1), dict(answers=[2, 4, 3]),
                       dict(ports=[1, 3]), dict(path="reuse"), dict(guard=dict(observed=[2, 3, 4]))):
            self.assertEqual(solve(change=change)["winner"], 1)
