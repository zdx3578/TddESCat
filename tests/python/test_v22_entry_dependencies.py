"""Regression for an imported, unused entry operator in a composite guard."""
from copy import deepcopy
from unittest import TestCase

from tests.bench.v14_numeric_process import digest, term_text
from tests.bench.v21_entry_guards import check_entry_training, directional_candidates


def atom(name):
    descriptor = dict(kind="Atom", layout=dict(name=name, phase="before"))
    material = ["operator-v1", ["SceneBefore"], "Relation", "pure", 1, descriptor]
    return dict(symbol="op_"+digest(material), inputs=material[1], output=material[2], read_rule=material[3],
                semantic_version=material[4], descriptor=descriptor)


def define(item):
    if "symbol" in item:
        name = item["symbol"]
        dependencies = []
        meaning = name[3:]
    else:
        name = item["stable_id"]
        dependencies = [name]
        meaning = item["definition"]["semantic_digest"]
    body = dict(kind="Call", operator=name, args=[dict(kind="Param", index=0)])
    material = [["SceneBefore"], "Relation", term_text(body), digest([meaning])]
    return dict(stable_id="lib_"+digest(material),
                definition=dict(body=body, dependencies=dependencies, parameter_sorts=material[0],
                                result_sort=material[1], semantic_digest=material[3]))


def entry_packet(*, uses=False, levels=2):
    left, ordinary = atom("focus-entry-left-4"), atom("focus-role-4")
    entry = define(left if uses else ordinary)
    library = []
    for _ in range(levels):
        library.append(entry)
        entry = define(entry)
    candidate = dict(program=term_text(entry["definition"]["body"], ["$0"]), entry=entry,
                     generators=["published_relation_join"])
    return dict(certificate=dict(candidates=[candidate]), signature=dict(operators=[left, ordinary]),
                definition_library=library)


class EntryDependencies(TestCase):
    def test_new_signature_does_not_create_an_observation(self):
        p = entry_packet()
        untouched = deepcopy(p)
        self.assertEqual(directional_candidates(p), ())
        check_entry_training(p, None, set())
        self.assertEqual(p, untouched)
        # An unused definition is also distinct from a call.
        p["definition_library"].append(define(p["signature"]["operators"][0]))
        self.assertEqual(directional_candidates(p), ())

    def test_lost_declaration_cannot_pass_through_a_helper(self):
        for levels in (0, 1, 3):
            with self.subTest(levels=levels), self.assertRaisesRegex(ValueError, "unbound"):
                directional_candidates(entry_packet(uses=True, levels=levels))
        p = entry_packet()
        p["certificate"]["candidates"].append(entry_packet(uses=True, levels=0)["certificate"]["candidates"][0])
        with self.assertRaisesRegex(ValueError, "unbound"):
            directional_candidates(p)

    def test_untrusted_program_sources(self):
        p = entry_packet()
        for corrupt in (
            lambda q: q["certificate"]["candidates"].clear(),
            lambda q: q["certificate"]["candidates"][0].update(program="unused"),
            lambda q: q["definition_library"].append(q["definition_library"][0]),
            lambda q: q["signature"]["operators"].append(q["signature"]["operators"][0]),
            lambda q: q["definition_library"][1]["definition"].update(dependencies=[]),
            lambda q: q["definition_library"][0]["definition"].update(semantic_digest="forged"),
            lambda q: q["signature"]["operators"][1]["descriptor"]["layout"].update(name="other"),
        ):
            q = deepcopy(p)
            corrupt(q)
            with self.assertRaises(ValueError):
                directional_candidates(q)

    def test_existing_direct_claim_must_still_cover_signature(self):
        p = entry_packet()
        p["certificate"]["candidates"][0].update(generators=["directional_entry"], entry_direction="right",
                                                pigment=3)
        with self.assertRaisesRegex(ValueError, "unbound"):
            directional_candidates(p)
