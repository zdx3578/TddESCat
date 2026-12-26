"""Synthetic public prefixes for protected residuals. No game is opened."""

from copy import deepcopy
from hashlib import sha256
from itertools import product
import os
import unittest

from tests.bench import v21_control_residual_check as checker
from tests.bench import v21_control_residual_readings as effects
from tests.bench.v21_control_protocol import Forecast
from tests.bench.v21_control_residual_issue import demands, readback


def claim(*edits, held=(), status=None):
    return Forecast(status or ("write" if edits else "unknown"), frozenset(edits), frozenset(held))


def prepare(primary, peers=(), protected=()):
    frame = bytes(18)
    cmd = (1, -1, -1)
    ids = [(i+1, -1, -1) for i in range(1+len(peers))]
    local = [dict(command=list(cmd), status="unknown", held=[[0, *e] for e in protected], edits=[])]
    q = dict(game="example", step=3, action=list(cmd), menu=[i[0] for i in ids],
             commands=list(map(list, ids)), extent=[2, 9], local=dict(forecasts=local),
             before=frame.hex(), image=sha256(frame).hexdigest())
    c = dict(command=list(cmd), writes=[[0, 0, 0, 2]])
    term = dict(kind="fixed", target=c["writes"])
    models = dict(zip(ids, (primary, *peers), strict=True))
    indices = {}
    base = effects.bind(q, 0, term, c, models, indices)
    proof = dict(inputs=list(map(list, indices)), codes=list(map(effects.classify, indices)))
    final = effects.finish(base, q["extent"], proof["codes"])
    return q, (0, term, c), models, proof, final


def extra(final, mode):
    return [final["cells"][i][:4] for i in final["arms"][mode]["extra"]]


class BoundedReadings(unittest.TestCase):
    def test_no_registered_proposal_means_no_query(self):
        self.assertEqual(demands({}, []), [])

    def test_supplemental_query_preserves_same_public_frame_and_time(self):
        q, binding, _, _, _ = prepare(claim())
        requested = demands(q, [binding])
        raw = dict(game=q["game"], step=q["step"], action=q["action"], image=q["image"],
                   models=[dict(command=q["action"], generated="unknown", held=[], reads=["1"])])
        self.assertEqual(readback(q, requested, raw)[tuple(q["action"])], claim())
        raw["models"][0]["reads"].append("3")
        with self.assertRaises(ValueError):
            readback(q, requested, raw)
        raw["models"][0]["reads"] = []
        raw["models"][0]["generated"] = "hold"
        with self.assertRaises(ValueError):
            readback(q, requested, raw)

    def test_held_site_withdraws_whole_touching_change(self):
        old = (4, 0, 0, 0)
        change = claim((4, 0, 0, 7), (5, 0, 0, 7), (8, 0, 0, 2))
        role = prepare(claim(), (change, change), [old])[-1]
        self.assertEqual(extra(role, "shared"), [(8, 0, 0, 2)])
        self.assertFalse(extra(role, "direct"))
        self.assertEqual(role["arms"]["shared"]["counts"]["denied"], 1)

    def test_partial_exchange_cannot_be_rescued_by_pointwise_agreement(self):
        cells = [(1, 0, 2, 8), (2, 0, 2, 8), (6, 1, 8, 2), (7, 1, 8, 2)]
        self.assertEqual(effects.components(cells, range(4), 9, 2), [(0, 1, 2, 3)])
        self.assertEqual(effects.accepted([(0, 1, 2, 3)], [7, 7, 6, 7], 3)["extra"], [])

    def test_unknown_is_not_support_and_not_a_veto(self):
        positive = claim((3, 1, 0, 6))
        for peers in ((positive,), (positive, claim()), (positive, positive, claim())):
            self.assertFalse(extra(prepare(claim(), peers)[-1], "shared"))
        self.assertEqual(extra(prepare(claim(), (positive, positive))[-1], "shared"), [(3, 1, 0, 6)])
        self.assertFalse(extra(prepare(claim(status="hold"), (positive, positive))[-1], "shared"))

    def test_conflicting_union_is_withdrawn_and_other_components_survive(self):
        forecast = claim((2, 0, 0, 1), (3, 0, 0, 1), (6, 0, 0, 1))
        shared = claim((2, 0, 0, 7), (6, 0, 0, 1))
        role = prepare(forecast, (shared, shared))[-1]
        self.assertEqual(extra(role, "combined"), [(6, 0, 0, 1)])
        self.assertEqual(extra(role, "agreed"), [(6, 0, 0, 1)])
        self.assertEqual(len(extra(role, "direct")), 3)

    def test_reject_altered_reading_and_changed_question(self):
        common = claim((3, 1, 0, 6))
        q, choice, models, proof, role = prepare(common, (common, common))
        self.assertEqual(checker.expected(role, q, choice, models, proof, set()), 1)
        other = deepcopy(role)
        other["arms"]["combined"]["extra"].clear()
        with self.assertRaises(ValueError):
            checker.expected(other, q, choice, models, proof, set())
        proof["inputs"][0][-1] = -1
        with self.assertRaises(ValueError):
            checker.expected(role, q, choice, models, proof, set())

    def test_different_questions_cannot_issue_opposing_supplements(self):
        role = prepare(claim((4, 1, 0, 4)))[-1]
        second = deepcopy(role)
        self.assertEqual(checker.aliases([role, second])["aliases"], 1)
        second["original"].append([4, 1, 0, 2])
        with self.assertRaises(ValueError):
            checker.aliases([role, second])

    @unittest.skipUnless(os.getenv("V21_HISTORY_GAP"), "requires native CAP")
    def test_native_arity_and_deletion(self):
        atoms = [(3, *readers) for n in range(2, 6) for readers in product((-1, 2, 3), repeat=n)]
        proof = effects.native(atoms, os.environ["V21_HISTORY_GAP"], os.environ["V21_HISTORY_ROOTS"], 51)
        self.assertEqual(proof["codes"], list(map(effects.classify, atoms)))
        self.assertTrue(effects.classify((3, -1, -1, 3, 3)) & 32)
        self.assertFalse(effects.classify((3, -1, -1, 3)) & 32)


    @unittest.skipUnless(os.getenv("V21_HISTORY_GAP"), "requires native CAP")
    def test_wide_agreement_does_not_form_the_full_product(self):
        # Each peer supports the complete domain. A simultaneous product
        # would have 48**8 entries before testing the common identifier.
        atoms = [(b, -1, b, *([b]*8)) for b in range(48)]
        result = effects.native(atoms, os.environ["V21_HISTORY_GAP"], os.environ["V21_HISTORY_ROOTS"])
        self.assertLessEqual(result["pair_domain_max"], 48**2)
        self.assertTrue(all(c & 96 == 96 for c in result["codes"]))

        # Every witness except the last still agrees. Exact agreement must
        # disappear even when the empty factor is selected first.
        contrary = [tuple([*a[:-1], -1]) for a in atoms]
        stopped = effects.native(contrary, os.environ["V21_HISTORY_GAP"], os.environ["V21_HISTORY_ROOTS"])
        self.assertTrue(stopped["empty_skips"])
        self.assertFalse(any(c & 32 for c in stopped["codes"]))
