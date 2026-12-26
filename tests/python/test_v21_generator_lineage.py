"""Recompute source-specific witnesses without Julia's solver cache."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v21_generator_lineage import active_lineage, original, target_for, verify_lower_arm
from tests.bench.v14_computation_process import digest


class LineageTests(unittest.TestCase):
    def setUp(self):
        # The first source with column two must remain [7, 8] after deduplication.
        self.proof = minimal_distinction_cover([[2], [1], [2]], [[7, 8], [1, 2], [3, 4]])
        self.program = dict(body=dict(solver="learned", rule=dict(scope="equal_rows")), definition="v2")
        self.arm = dict(generator="v2", allocated=120, elapsed_ns=81, supplied=2,
                        call=dict(mode="learned", minima=[[1], [2]], recovery=[2, 1, 2], hit=False,
                                  answer=deepcopy(self.proof), reduction_ns=12, solve_ns=16, restore_check_ns=10))

    def test_requires_full_first_witness_and_valid_costs(self):
        self.assertEqual(verify_lower_arm(self.arm, self.program, self.proof), 2)
        for path, value in ((["call", "answer", "deletion", 1, "source"], [3, 4]),
                            (["call", "recovery"], [1, 2, 1]), (["call", "hit"], True),
                            (["call", "solve_ns"], False), (["allocated"], -1), (["supplied"], 3)):
            arm = deepcopy(self.arm)
            row = arm
            for k in path[:-1]:
                row = row[k]
            row[path[-1]] = value
            with self.assertRaises(ValueError):
                verify_lower_arm(arm, self.program, self.proof)

    def test_transfer_excludes_unknown_shared_and_invalid_reads(self):
        mat = dict(event="e", reads=["s"], proof=self.proof, family="numeric_guard", receipt={})
        src = dict(definition=digest(mat), material=mat)
        w = dict(interventions=[dict(discovery=dict(sources=[src]))])
        proposal = dict(child=self.program, roots=[dict(groups=["A"])])
        state = dict(original(), groups=["B"])

        def select(groups, invalid=()):
            return target_for(proposal, state, w, groups, set(invalid))

        for groups in (dict(e="C"), dict(e="D", s="A"), dict(e="B", s="F")):
            self.assertIsNone(select(groups))
        targets = dict(e="E", s="F")
        for token in ("e", "F", "s", digest(mat)):
            self.assertIsNone(select(targets, [token]))
        self.assertEqual(select(targets)[0]["groups"], ["E", "F"])
        mat["reads"] = []
        with self.assertRaises(ValueError):
            select(targets)

    def test_withdrawal_skips_entire_descendant_chain(self):
        root = original()["generator"]["definition"]
        programs = ["copy", "inclusion"]
        records, ledger = {}, {}
        load = records.__getitem__
        for i, uid in enumerate(programs):
            n = 4*i+1
            offer, proof = "offer/" + uid, "proof/" + uid
            parent = root if not i else programs[0]
            proposal = dict(id=uid, parent=parent, child=dict(definition=uid))
            claim = dict(id=uid, status="comparison", record=offer, reads=["root/" + uid],
                         claimed="claim-event/" + uid, sequence=n+1)
            transfer = dict(claim=claim, target=dict(reads=["later/" + uid]))
            records[offer] = dict(source_sequence=n, discovery=dict(generator=dict(proposal=proposal)))
            records[proof] = dict(source_sequence=n+2, discovery=dict(generator=dict(parent=parent, transfer=transfer)))
            ledger["claim/"+uid] = claim
            ledger["adopt/"+uid] = dict(status="adopted", id=uid, definition=uid, ancestors=programs[:i],
                                         parent=parent, reads=[uid], groups=[], sequence=n+3, record=proof,
                                         claimed="adoption-event/" + uid)
        self.assertEqual(active_lineage(ledger, set(), load)["claims"], programs)
        self.assertEqual(active_lineage(ledger, {"copy"}, load), original())
        self.assertEqual(active_lineage(ledger, {"inclusion"}, load)["claims"], ["copy"])
        for change in (
                lambda d, r: d["adopt/copy"].update(definition="forged"),
                lambda d, r: d["adopt/copy"].update(sequence=True),
                lambda d, r: d["adopt/copy"].update(claimed=d["claim/copy"]["claimed"]),
                lambda d, r: d["claim/copy"]["reads"].append("proof/copy"),
                lambda d, r: r["proof/copy"]["discovery"]["generator"]["transfer"]["target"]["reads"]
                .append("adoption-event/copy"),
                lambda d, r: r["proof/copy"].update(source_sequence=d["claim/copy"]["sequence"]),
                lambda d, r: r["offer/inclusion"].update(source_sequence=d["adopt/copy"]["sequence"]-1),
                lambda d, r: d.update({"adopt/forged": d.pop("adopt/copy")})):
            d, r = deepcopy((ledger, records))
            change(d, r)
            with self.assertRaises(ValueError):
                active_lineage(d, set(), r.__getitem__)
