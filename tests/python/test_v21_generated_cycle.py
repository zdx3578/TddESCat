from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v21_generated_cycle import julia_sources, verify_frozen


class FrozenColumns(unittest.TestCase):
    def test_keeps_order_and_all_historical_bytes(self):
        with TemporaryDirectory() as folder:
            old = Path(folder) / "prior"
            new = Path(folder) / "trial"
            old.write_bytes(b"event\tcontext\n1\thold\n2\tunknown\n")
            correct = b"event\tcontext\tgenerated\n1\thold\tunknown\n2\tunknown\t1,2,4,5\n"
            new.write_bytes(correct)
            verify_frozen(old, new)
            for x in (correct.replace(b"hold", b"unknown"), correct.replace(b"generated", b"renamed"),
                      correct.replace(b"\t1,2,4,5", b"\t"), correct.replace(b"1\thold", b"2\thold"),
                      correct + b"3\thold\tunknown\n", correct.split(b"2\tunknown")[0]):
                with self.subTest(x=x), self.assertRaises(ValueError):
                    new.write_bytes(x)
                    verify_frozen(old, new)

    def test_include_graph_and_source_root(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / "julia/TddESCat/src"
            src.mkdir(parents=True)
            driver = src / "AdjacentEffects.jl"
            other = src / "Example.jl"
            driver.write_text('include("Example.jl")\n')
            other.write_text('include("AdjacentEffects.jl")\n')
            self.assertEqual(julia_sources(root), [driver.resolve(), other.resolve()])
            other.write_text('include("../Other.jl")\n')
            with self.assertRaisesRegex(ValueError, "Unexpected include"):
                julia_sources(root)

class GeneratedMembership(unittest.TestCase):
    def test_checked_member_reconciliation_and_scope(self):
        from copy import deepcopy

        import numpy as np
        from tests.bench.v21_common_online import check_generation

        img = np.zeros((2, 3), dtype=np.uint8)
        key = [2, -1, -1]
        new, old = [0, 1, 0, 0, 7], [0, 1, 0, 0, 3]
        member = dict(status="issued", support=["a"], reads=["a"], counterexamples=[], edits=[new])
        programs = dict(projected=[], sweeps=[], bindings=[member],
                        reconciliation=dict(overlap=1, agreed=0, opposed=[old[1:]]))
        ticket = dict(reads=["a"], forecast=dict(command=key, edits=[new], proven=0, confirmed=[]),
                      generation=dict(version=2, proposed=[new], removed=[old], programs=programs))
        self.assertEqual(check_generation(ticket, img, key)["member_proposals"], 1)
        for change in (
                lambda t: t["forecast"].update(proven=1, confirmed=[new]),
                lambda t: t["generation"]["programs"]["reconciliation"].update(agreed=1),
                lambda t: t["generation"]["programs"]["bindings"][0].update(support=["future"]),
                lambda t: t["generation"]["programs"].update(projected=["a"]),
                lambda t: t["generation"]["removed"][0].__setitem__(1, -1)):
            bad = deepcopy(ticket)
            change(bad)
            with self.assertRaises(ValueError):
                check_generation(bad, img, key)

    def test_held_sites_need_support_and_cannot_be_changed(self):
        import numpy as np
        from tests.bench.v21_common_online import check_generation

        img = np.zeros((4, 6), dtype=np.uint8)
        key = [6, 2, 0]
        hold, prior = [0, 1, 0, 0, 0], [0, 1, 0, 0, 7]
        claim = dict(kind="linked", status="issued", support=["a", "b"], reads=["a", "b"],
                     counterexamples=[], edits=[], held=[hold])
        programs = dict(projected=[], sweeps=[], bindings=[claim], exterior=dict(sources=["a", "b"]),
                        reconciliation=dict(overlap=1, agreed=0, opposed=[prior[1:]]))
        ticket = dict(reads=["a", "b"], forecast=dict(command=key, edits=[], confirmed=[], proven=0),
                      generation=dict(version=2, proposed=[], removed=[prior], programs=programs))
        self.assertEqual(check_generation(ticket, img, key)["member_holds"], 1)
        programs["exterior"] = dict(sources=["a", "a"])
        with self.assertRaisesRegex(ValueError, "exterior"):
            check_generation(ticket, img, key)
        programs["exterior"] = None
        claim["kind"] = "rigid"
        programs["block"] = None
        programs["section"] = None
        ticket["version"] = 13
        claim["motion"] = [1, 0, 0]
        self.assertEqual(check_generation(ticket, img, key)["member_holds"], 1)
        for change in (dict(reads=["a"]), dict(motion=[4, 0, 0]), dict(counterexamples=["b"])):
            programs["bindings"] = [dict(claim, **change)]
            with self.assertRaisesRegex(ValueError, "rigid"):
                check_generation(ticket, img, key)
        programs["bindings"] = [claim]
        ticket["version"] = 12
        with self.assertRaisesRegex(ValueError, "rigid"):
            check_generation(ticket, img, key)
        ticket["version"] = 15
        programs["footprint"] = None
        claim.update(kind="indexed", motion=None)
        self.assertEqual(check_generation(ticket, img, key)["member_holds"], 1)
        for change in (dict(reads=["a"]), dict(status="counterexample"), dict(counterexamples=["b"])):
            programs["bindings"] = [dict(claim, **change)]
            with self.assertRaisesRegex(ValueError, "indexed"):
                check_generation(ticket, img, key)
        programs["bindings"] = [claim]
        claim["kind"] = "convergence"
        ticket["version"] = 10
        programs["section"] = None
        self.assertEqual(check_generation(ticket, img, key)["member_holds"], 1)
        ticket["version"] = 9
        with self.assertRaisesRegex(ValueError, "convergent"):
            check_generation(ticket, img, key)
        ticket["version"] = 10
        claim["support"] = ["a", "a"]
        with self.assertRaisesRegex(ValueError, "convergent"):
            check_generation(ticket, img, key)
        claim["support"] = ["a", "b"]
        claim["edits"] = [prior]
        with self.assertRaisesRegex(ValueError, "held member"):
            check_generation(ticket, img, key)

    def test_section_clock_must_be_bound_before_issue(self):
        import numpy as np
        from tests.bench.v21_common_online import check_section

        img = np.zeros((4, 6), dtype=np.uint8)
        img[0, :2] = 2
        clock = dict(axis=[0, 0, 1, 0, 6, 0, 2], q=2, delta=1)
        phase = dict(period=2, phase=1, active=True, tick=5, age=3, onset=1, exceptions=[])
        info = dict(axis=1, value=0, advance=True, occupancy=18, base=0, commands=[1], phase=phase,
                    source="a", sources=["a", "b"], offset=1, mode="bound")
        args = [info, [clock], {"a", "b"}, img, [1, -1, -1]]
        check_section(*args)
        for target, key, wrong in ((phase, "tick", 6), (info, "occupancy", 19), (clock, "q", 3),
                                   (info, "source", "future"), (info, "advance", False)):
            prior = target[key]
            target[key] = wrong
            with self.assertRaises(ValueError):
                check_section(*args)
            target[key] = prior

    def test_block_provenance_and_extent(self):
        import numpy as np
        from tests.bench.v21_common_online import check_block
        frame = np.zeros((3, 7), dtype=np.uint8)
        frame[1:3, 1:3] = 2
        model = dict(sources=["a", "b"], source="b", w=2, h=2, old=0, new=2,
                     dx=2, dy=0, location=[3, 1], mode="step", counterexample=None)
        programs = dict(sweeps=[{}], projected=[], section=None, exterior=None)
        args = [{"a", "b"}, frame, programs]
        check_block(model, *args)
        for change in (dict(sources=["a", "future"]), dict(dx=1), dict(location=[1, 1]),
                       dict(mode="stopped"), dict(mode="barrier"), dict(mode="edge")):
            with self.assertRaises(ValueError):
                check_block(dict(model, **change), *args)
        frame[1:3, 3] = 5
        check_block(dict(model, mode="barrier", location=[3, 1], w=3, dx=3), *args)

    def test_dwell_refuses_mismatched_phase_and_advance(self):
        import numpy as np
        from tests.bench.v21_common_online import check_dwell
        proof = dict(active=[1, 2], idle=[4], cost=4, paid=3, durations=[4, 3, 3, 4, 3, 3, 0],
                     sources=list("abcdef"))
        frame = np.array([[7, 7, 7, 7, 7, 7, 6, 6]])
        sweep = dict(axis=[0, 0, 1, 0, 8, 6, 7], q=6, delta=1, stride=1, active=6,
                     observations=26, dwell=proof)
        args = [set("abcdef"), frame, [1, -1, -1]]
        check_dwell(sweep, *args)
        check_dwell(dict(sweep, delta=0), *args[:2], [4, -1, -1])
        for change in (dict(idle=[1]), dict(paid=2), dict(cost=3), dict(sources=list("abcdeX")),
                       dict(durations=[3, 4, 3, 4, 3, 3, 0])):
            with self.assertRaises(ValueError):
                check_dwell(dict(sweep, dwell=dict(proof, **change)), *args)
        for change in (dict(q=7), dict(delta=0), dict(stride=2)):
            with self.assertRaises(ValueError):
                check_dwell(dict(sweep, **change), *args)
        frame[0, 4] = 6
        with self.assertRaises(ValueError):
            check_dwell(sweep, *args)

    def test_footprint_intersection_restoration_and_stop(self):
        import numpy as np
        from tests.bench.v21_common_online import check_footprint
        before = np.array([[3, 3, 3, 3, 3], [3, 7, 7, 7, 3]])
        model = dict(x=1, y=1, w=3, h=1, ink=7, bg=3, dx=1, dy=0, support=["a", "b"],
                     source="b", mode="step", counterexample=None)
        programs = dict(footprint=model, sweeps=[dict(axis=[0, 0, 1, 0, 5, 3, 6])],
                        section=None, block=None, exterior=None)
        args = [{"a", "b", "c"}, before, [3, -1, -1]]
        end = {(1, 1, 7, 3), (4, 1, 3, 7)}
        check_footprint(programs, *args, end)
        for change in (dict(dx=2), dict(x=0), dict(support=["a"]), dict(mode="edge"),
                       dict(counterexample="b"), dict(ink=5), dict(dx=0, dy=0)):
            with self.assertRaises(ValueError):
                check_footprint(dict(programs, footprint=dict(model, **change)), *args, end)
        with self.assertRaises(ValueError):
            check_footprint(programs, *args, {(1, 1, 7, 3)})
        check_footprint(dict(programs, footprint=dict(model, mode="stopped", counterexample="c")), *args, set())
        check_footprint(dict(programs, footprint=dict(model, mode="edge", dx=2)), *args, set())

    def test_contact_binding_refusal_and_destination(self):
        import numpy as np
        from tests.bench.v21_common_online import check_contact
        before = np.array([[1]*6, [1, 4, 4, 1, 1, 1]])
        proof = dict(mode="placed", src=[1, 1], dst=[2, 1], w=2, h=1, ink=4, offset=[0, 0],
                     threshold=2, maxpos=1, negative=4, failure="c", sources=["a", "b"], near=[])
        programs = dict(sweeps=[dict(axis=[0, 0, 1, 0, 6, 1, 3])], contact=proof, footprint=None,
                        section=None, block=None, exterior=None)
        args = [{"a", "b", "c"}, before, [6, 2, 1], {(3, 1, 1, 4)}]
        check_contact(programs, *args)
        for change in (dict(mode="idle"), dict(mode="far"), dict(offset=[1, 0]), dict(dst=[1, 1]),
                       dict(negative=1), dict(failure="future"), dict(near=["future"]), dict(threshold=3)):
            with self.assertRaises(ValueError):
                check_contact(dict(programs, contact=dict(proof, **change)), *args)
        with self.assertRaises(ValueError):
            check_contact(programs, *args[:3], set())
        check_contact(dict(programs, contact=dict(proof, mode="far", dst=[4, 1])),
                      *args[:2], [6, 5, 1], set())
        check_contact(dict(programs, contact=dict(proof, mode="idle", dst=[2, 0])),
                      *args[:2], [6, 2, 0], set())

    def test_new_passage_and_transparent_front(self):
        import numpy as np
        from tests.bench.v21_common_online import check_heading
        before = np.zeros((6, 10), dtype=np.uint8)
        before[1, 1:4] = [3, 4, 6]
        proof = dict(source="a", support=["b", "a"], background=0, origin=[1, 1], step=[3, 0],
                     form=[[0, 0, 3], [1, 0, 4]], output=[[0, 0, 4], [1, 0, 3]],
                     paths=[[[2, 0, 6]]], passage=[[2, 0, 6]], mode="step")
        programs = dict(heading=proof, sweeps=[dict(axis=[0, 5, 1, 0, 10, 0, 7])])
        args = ({"a", "b"}, before, [1, -1, -1])
        writes = {(1, 1, 3, 0), (2, 1, 4, 0), (4, 1, 0, 4), (5, 1, 0, 3)}
        check_heading(programs, *args, writes)
        for change in (dict(support=["x", "a"]), dict(source="unseen"), dict(step=[3, 1]), dict(output=[]),
                       dict(origin=[-1, 1]), dict(paths=[[]]), dict(passage=[]), dict(mode="held"),
                       dict(form=proof["output"]), dict(background=3)):
            with self.assertRaises(ValueError):
                check_heading(dict(programs, heading=dict(proof, **change)), *args, writes)
        with self.assertRaises(ValueError):
            check_heading(programs, *args, set())
        held = dict(proof, paths=[[[2, 0, 7]]], mode="held")
        check_heading(dict(programs, heading=held), *args, set())
        band = dict(binds=["b", "a"], lines=[3, 4], before=-1, after=0, anchor=2, kept=[[4, 1]])
        section = dict(mode="bound", sources=["a", "b"], axis=1)
        crossing = dict(programs, section=section, heading=dict(proof, front=band))
        check_heading(crossing, *args, writes)
        with self.assertRaises(ValueError):
            check_heading(crossing, *args, writes-{(4, 1, 0, 4)})
        for change in (dict(anchor=0), dict(lines=[2, 6]), dict(binds=["a", "future"]),
                       dict(kept=[[2, 1]]), dict(kept=[[4, 1], [4, 1]])):
            with self.assertRaises(ValueError):
                invalid = dict(proof, front=dict(band, **change))
                check_heading(dict(crossing, heading=invalid), *args, writes)

    def test_history_bound_group(self):
        from tests.bench.v21_common_online import check_group_claim
        proposal = dict(kind="track", status="issued", reads=["a", "b"], support=["a", "b"],
                        counterexamples=[], edits=[], held=[[0, 2, 3, 1, 1]])
        check_group_claim(proposal, 17)
        check_group_claim(dict(proposal, kind="contact"), 19)
        refusal = dict(proposal, kind="contact", status="counterexample", support=[], held=[], counterexamples=["b"])
        check_group_claim(refusal, 19)
        foreground = dict(proposal, kind="foreground", motion=[0, -1, 0])
        check_group_claim(foreground, 40)
        check_group_claim(dict(foreground, status="counterexample", held=[], counterexamples=["a"]), 40)
        for invalid in (dict(motion=None), dict(motion=[0, 1]), dict(motion=[4, 1, 0]),
                        dict(support=["a"]), dict(support=["a", "x"])):
            with self.assertRaises(ValueError):
                check_group_claim(dict(foreground, **invalid), 40)
        with self.assertRaises(ValueError):
            check_group_claim(foreground, 39)
        marker = dict(proposal, kind="marker", support=["a"])
        check_group_claim(marker, 38)
        for status in ("ambiguous", "counterexample"):
            denied = dict(marker, status=status, held=[], counterexamples=["b"])
            check_group_claim(denied, 38)
            for invalid in (dict(counterexamples=[]), dict(counterexamples=["z"]), dict(held=marker["held"])):
                with self.assertRaises(ValueError):
                    check_group_claim(dict(denied, **invalid), 38)
        with self.assertRaises(ValueError):
            check_group_claim(marker, 37)
        route = dict(proposal, kind="route", support=["b"])
        check_group_claim(route, 37)
        check_group_claim(dict(route, status="counterexample", held=[], counterexamples=["a"]), 37)
        for invalid in (dict(support=["x"]), dict(status="ambiguous", held=[]), dict(status="counterexample"),
                        dict(motion=[0, 1]), dict(status="counterexample", held=[], counterexamples=["x"])):
            with self.assertRaises(ValueError):
                check_group_claim(dict(route, **invalid), 37)
        with self.assertRaises(ValueError):
            check_group_claim(route, 36)
        aligned = dict(proposal, kind="alignment", support=["b"])
        check_group_claim(aligned, 35)
        check_group_claim(dict(aligned, status="ambiguous", held=[]), 35)
        check_group_claim(dict(aligned, status="counterexample", held=[], counterexamples=["a"]), 35)
        for invalid in (dict(support=["x"]), dict(status="ambiguous"), dict(status="counterexample")):
            with self.assertRaises(ValueError):
                check_group_claim(dict(aligned, **invalid), 35)
        with self.assertRaises(ValueError):
            check_group_claim(aligned, 34)
        for kind, version in (("transit", 30), ("transit_panel", 31)):
            issued = dict(proposal, kind=kind, support=["b"], motion=[[0, 3], [0, 0]])
            check_group_claim(issued, version)
            check_group_claim(dict(refusal, kind=kind), version)
            with self.assertRaises(ValueError):
                check_group_claim(issued, version-1)
            for bad in (dict(support=["c"]), dict(motion=[]), dict(motion=[1, 0]),
                        dict(motion=[[1, 2, 3]]), dict(motion=[[False, 0]]), dict(motion=None)):
                with self.assertRaises(ValueError):
                    check_group_claim(dict(issued, **bad), version)
        cover = dict(proposal, kind="occlusion", support=["b"], motion=[0, 0])
        unresolved = dict(cover, status="unconfirmed", held=[], motion=None)
        check_group_claim(cover, 26)
        check_group_claim(unresolved, 26)
        check_group_claim(dict(refusal, kind="occlusion", support=["a"]), 26)
        for change in (dict(support=["x"]), dict(counterexamples=["a"]), dict(motion=[0, 0]),
                       dict(held=cover["held"]), dict(edits=[[0, 2, 3, 1, 4]])):
            with self.assertRaises(ValueError):
                check_group_claim(dict(unresolved, **change), 26)
        with self.assertRaises(ValueError):
            check_group_claim(dict(cover, motion=[1]), 26)
        with self.assertRaises(ValueError):
            check_group_claim(cover, 25)
        mark = dict(proposal, kind="widget", support=["a"])
        opposed = dict(refusal, kind="widget", support=["a"])
        check_group_claim(mark, 25)
        check_group_claim(opposed, 25)
        for record in (mark, opposed):
            for change in (dict(support=[]), dict(support=["x"]), dict(support=["b", "b"])):
                with self.assertRaises(ValueError):
                    check_group_claim(dict(record, **change), 25)
        with self.assertRaises(ValueError):
            check_group_claim(dict(opposed, counterexamples=["x"]), 25)
        with self.assertRaises(ValueError):
            check_group_claim(dict(proposal, kind="widget"), 24)
        faced = dict(proposal, kind="facing", motion=[1, -2], support=["b"])
        check_group_claim(faced, 24)
        for change in (dict(support=["c"]), dict(motion=None), dict(motion=[1, 0, 1])):
            with self.assertRaises(ValueError):
                check_group_claim(dict(faced, **change), 24)
        check_group_claim(dict(refusal, kind="facing"), 24)
        with self.assertRaises(ValueError):
            check_group_claim(faced, 23)
        check_group_claim(dict(proposal, kind="extension"), 22)
        check_group_claim(dict(refusal, kind="extension"), 22)
        with self.assertRaises(ValueError):
            check_group_claim(dict(proposal, kind="extension"), 21)
        check_group_claim(dict(proposal, kind="transfer"), 21)
        check_group_claim(dict(refusal, kind="transfer"), 21)
        with self.assertRaises(ValueError):
            check_group_claim(dict(proposal, kind="transfer"), 20)
        for change in (dict(held=proposal["held"]), dict(counterexamples=[]), dict(counterexamples=["c"]),
                       dict(kind="track"), dict(support=["a"])):
            with self.assertRaises(ValueError):
                check_group_claim(dict(refusal, **change), 19)
        with self.assertRaises(ValueError):
            check_group_claim(dict(proposal, kind="contact"), 18)
        check_group_claim(dict(proposal, status="conflict"), 17)
        with self.assertRaises(ValueError):
            check_group_claim(proposal, 16)
        for bad in (dict(status="proposed"), dict(support=["a"]), dict(reads=["a", "c"]),
                    dict(held=[]), dict(reads=["a", "a"], support=["a", "a"]),
                    dict(counterexamples=["a"]), dict(kind="unknown")):
            with self.assertRaises(ValueError):
                check_group_claim(dict(proposal, **bad), 17)

    def test_direction_on_shape_change(self):
        import numpy as np
        from tests.bench.v21_common_online import check_orient
        frame = np.array([[1]*6, [1, 4, 3, 1, 1, 1], [1]*6])
        reading = dict(event="a", inverse=False, transform=[1, 1, False], background=1,
                       offset=[2, 0], input=[[0, 0, 4], [1, 0, 3]],
                       output=[[0, 0, 4], [1, 0, 3], [1, 1, 4]])
        proof = dict(direction=[1, 0], source="b", support=["a"], reading=reading, origin=[1, 1],
                     extent=[2, 1], mode="step")
        programs = dict(orient=proof, sweeps=[dict(axis=[0, 0, 1, 0, 6, 1, 3])])
        args = [{"a", "b"}, frame, [4, -1, -1]]
        edits = {(1, 1, 4, 1), (2, 1, 3, 1), (3, 1, 1, 4), (4, 1, 1, 3), (4, 2, 1, 4)}
        check_orient(programs, *args, edits)
        check_orient(dict(programs, orient=dict(proof, reading=None, mode="held")), *args, set())
        for change in (dict(event="x"), dict(offset=[1, 1]), dict(transform=[1, -1, True]),
                       dict(input=reading["input"]*2), dict(background=3), dict(inverse=None)):
            with self.assertRaises(ValueError):
                check_orient(dict(programs, orient=dict(proof, reading=dict(reading, **change))), *args, edits)
        for change in (dict(direction=[0, 1]), dict(source="x"), dict(extent=[2, 2]), dict(reading=None)):
            with self.assertRaises(ValueError):
                check_orient(dict(programs, orient=dict(proof, **change)), *args, edits)
        with self.assertRaises(ValueError):
            check_orient(programs, *args, set())

    def test_coupled_member_motion_and_overlap(self):
        import numpy as np
        from tests.bench.v21_common_online import check_pair
        before = np.array([[0]*6, [2, 2, 0, 7, 7, 0]])
        proof = dict(origins=[[0, 1], [3, 1]], before=[[0, 1], [3, 1]], positions=[[1, 1], [2, 1]],
                     direction=[-1, 1, False], shift=[[1, 0], [-1, 0]], support=["a", "b"],
                     source="b", forms=[[[0, 0, v], [1, 0, v]] for v in (2, 7)], mode="step",
                     layers=[[i, 1, 0, v] for i, v in enumerate([0, 2, 7, 7, 0])], pause=None)
        programs = dict(pair=proof, sweeps=[dict(axis=[0, 0, 1, 0, 6, 1, 3])])
        args = [{"a", "b", "c"}, before, [4, -1, -1]]
        edits = {(0, 1, 2, 0), (2, 1, 0, 7), (4, 1, 7, 0)}
        check_pair(programs, *args, edits)
        for bad in (dict(source="c"), dict(direction=[1, 1, False]), dict(layers=proof["layers"][:-1]),
                    dict(shift=[[1, 0], [1, 0]]), dict(positions=[[1, 1], [3, 1]]),
                    dict(pause="c"), dict(layers=proof["layers"][1:] + [[0, 1, 0, 6]])):
            with self.assertRaises(ValueError):
                check_pair(dict(programs, pair=dict(proof, **bad)), *args, edits)
        with self.assertRaises(ValueError):
            check_pair(programs, *args, set())
        stop = dict(proof, mode="held", pause="c", positions=[[-1, 1], [4, 1]], shift=[[-1, 0], [1, 0]],
                    layers=[[i, 1, 0, v] for i, v in enumerate(before[1]) if v])
        check_pair(dict(programs, pair=stop), *args, set())

    def test_unique_period_and_segment_binding(self):
        import numpy as np
        from tests.bench.v21_common_online import check_endpoint
        before = np.array([[5]*5+[2]*3])
        proof = dict(sources=list("abcd"), ticks=7, phase=4, advances=[1, 1, 1, 2])
        sweep = dict(axis=[0, 0, 1, 0, 8, 2, 5], q=5, delta=1, stride=1, active=4,
                     observations=6, mode="endpoint", endpoint=proof)
        check_endpoint(sweep, set("abcde"), before)
        check_endpoint(dict(sweep, q=0, endpoint=dict(proof, phase=0)), set("abcd"), np.full_like(before, 2))
        for bad in (dict(ticks=6), dict(phase=2), dict(sources=list("aaab")),
                    dict(advances=[1, 1, 2, 1]), dict(sources=list("abce"))):
            with self.assertRaises(ValueError):
                check_endpoint(dict(sweep, endpoint=dict(proof, **bad)), set("abcd"), before)
        for bad in (dict(q=6), dict(delta=2), dict(stride=3), dict(active=3)):
            with self.assertRaises(ValueError):
                check_endpoint(dict(sweep, **bad), set("abcd"), before)
        before[0, 6] = 5
        with self.assertRaises(ValueError):
            check_endpoint(sweep, set("abcd"), before)

    def test_prefix_pullback_and_next_images(self):
        from tests.bench.v21_period_audit import choices, parse
        self.assertEqual(choices(8, 4, 5, [1, 1, 1, 2]), parse("period 2 1 7 next 1"))
        self.assertEqual(choices(8, 2, 2, [1, 1]), parse("period 2 2 7 8 next 1"))
        self.assertEqual(choices(8, 1, 2, [1, 1, 1]), parse("period 0 0 next"))
        with self.assertRaises(ValueError):
            parse("period 4 2 5 next 1")
        for params in ((4, 7, 1, [1]), (8, 1, 1, [0]), (9, 0, 0, [6, 7])):
            with self.assertRaises(ValueError):
                choices(*params)

    def test_sparse_duration_and_unique_readout(self):
        import numpy as np
        from tests.bench.v21_common_online import check_interval
        from tests.bench.v21_period_audit import choices
        self.assertEqual(choices(8, 3, 1, [0, 0, 1], True), (32, list(range(33, 49)), [0]))
        self.assertEqual(choices(8, 5, 2, [0, 1, 0, 1, 0], True), (10, list(range(17, 22)), [0, 1]))
        with self.assertRaises(ValueError):
            choices(8, 2, 0, [0, 0], True)
        before = np.array([[7, 7]+[6]*6])
        proof = dict(sources=list("abcd"), lo=17, hi=21, phase=4, advances=[0, 1, 0, 1])
        sweep = dict(axis=[0, 0, 1, 0, 8, 6, 7], q=2, delta=0, stride=1, distinct=2,
                     active=2, observations=6, mode="interval", interval=proof)
        check_interval(sweep, set("abcde"), before)
        check_interval(dict(sweep, q=0, interval=dict(proof, phase=0)), set("abcd"), np.full_like(before, 6))
        for bad in (dict(lo=18), dict(hi=20), dict(phase=2), dict(sources=list("aaab")),
                    dict(advances=[1, 0, 0, 1]), dict(sources=list("abce"))):
            with self.assertRaises(ValueError):
                check_interval(dict(sweep, interval=dict(proof, **bad)), set("abcd"), before)
        for bad in (dict(q=1), dict(delta=1), dict(stride=3), dict(distinct=1), dict(active=1)):
            with self.assertRaises(ValueError):
                check_interval(dict(sweep, **bad), set("abcd"), before)
        ambiguous = dict(proof, advances=[0, 1, 0, 1, 0], sources=list("abcde"), phase=5)
        with self.assertRaises(ValueError):
            check_interval(dict(sweep, interval=ambiguous), set("abcde"), before)
        before[0, 4] = 7
        with self.assertRaises(ValueError):
            check_interval(sweep, set("abcd"), before)
