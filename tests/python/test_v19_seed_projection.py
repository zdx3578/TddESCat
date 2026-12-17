"""Exercise the independent reader from immutable manifests, not solver internals."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v19_seed_projection import audit, consumed, digest, wire_hash


class Prefix:
    def __init__(self, root, name):
        self.root = root / name
        self.name = name
        for d in ("blobs", "learning", "events"):
            (self.root / d).mkdir(parents=True)
        self.types = self.write([["type", n] for n in ("OnlineKnowledge", "RelationConstructionBank",
                                                      "RelationConstructionFrontier", "PendingBaseImage")])

    def write(self, data):
        raw = json.dumps(data).encode()
        key = sha256(raw).hexdigest()
        (self.root / "blobs" / key).write_bytes(raw)
        return key

    def graph(self, phase, pending, fault):
        rows = []

        def node(*f):
            rows.append(list(f))
            return ["ref", len(rows)]

        def vector(*items):
            return node("array", 0, [len(items)], list(items), False)

        def named(**items):
            return node("named", list(items), list(items.values()))

        def mapping(items):
            return node("dict", 0, list(items.items()))

        tasks = {}
        shared = None
        for index in ("x", "y"):
            owner = self.name + index
            turn = phase == "source" and index == "x"
            family = "arbitrary"
            program = "generated"
            signature = {"sorts": ["sort"], "signature_id": "bound-role-image-v1"}
            stamp = digest([program, signature])
            tested, items = {}, []
            if not turn:
                if pending:
                    token = node("struct", 4, [["symbol", "other" if fault == "family" else family],
                                                True if fault == "version" else 1, "stale" if fault == "digest" else stamp])
                    seed = named(program=program, pending_base=token)
                else:
                    seed = named(signature=mapping(dict(sorts=vector("sort"), signature_id=signature["signature_id"])),
                                 program=program, library=vector("external") if fault == "external" else vector())
                items.append(seed)
            elif fault != "missing":
                material = dict(question=owner, catalog=self.name, program=program, sources=[self.name+"1"])
                identity = wire_hash(material)
                p = named(definition="bad" if fault == "path" else identity, question=owner,
                          catalog=self.name, program=program, sources=vector(self.name+"1"))
                tested[program] = named(generation_paths=vector(p), refuted=vector(self.name+"1"))
            source = named(event=self.name+"1", before=self.name+"0", expected=7, readable=True, rows=vector(7))
            f = [owner, self.name, None, vector(), None, None, None, None, 1, 1,
                 vector(), vector(), mapping(tested), not turn, None, vector(source)]
            queue = vector(*items)
            if shared is None:
                shared = queue
            if fault == "shared":
                queue = shared
            tasks[owner] = named(front=node("struct", 3, f), family=["symbol", family], selector=index,
                                 base_question=owner, parent="head", seeds=queue)
        order = list(tasks)
        if (phase == "source") != (fault == "order"):
            order.reverse()
        bank = node("struct", 2, [mapping(tasks), vector(*order), mapping({}), mapping({})])
        knowledge = node("struct", 1, [None]*23 + [bank])
        root = named(run=named(state=named(knowledge=knowledge)))
        return dict(root=root, types=self.types, pages=[self.write(rows)], nodes=len(rows), page_size=128)

    def publish(self, *, pending=False, fault=None):
        parent = None
        responses = {}
        for i in range(3):
            key = self.name+str(i)
            responses[i] = self.write(dict(frame=[[i]], game_id="public", state="ACTIVE", levels_completed=0))
            event = dict(event_id=key, action=dict(id=i), response_blob=responses[i], sequence=i)
            if i:
                prior = self.name+str(i-1)
                event.update(before_ref=prior, dispatch=dict(before_response=responses[i-1], decision_sha256="d"))
                parent = self.write(dict(parent=parent, event=prior, changes=dict(phase="dispatch"),
                                         response=responses[i-1], graph=self.graph("dispatch", pending, fault)))
                anchor = dict(dispatch=parent, before=prior, response=responses[i], decision="d")
                parent = self.write(dict(parent=parent, event=key, changes=dict(phase="source_semantics"),
                                         response=responses[i], cognitive_progress=dict(open={key: anchor}),
                                         graph=self.graph("source", pending, fault)))
            (self.root / "events" / (key + ".json")).write_text(json.dumps(event))
        (self.root / "learning/cognitive-current.json").write_text(json.dumps(dict(manifest=parent)))
        return self.root


class SeedAudit(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        base = Path(work.name)
        self.eager = Prefix(base, "a").publish()
        self.other = Prefix(base, "b")

    def test_independent_ids_and_ordered_activation(self):
        result = audit(self.eager, self.other.publish(pending=True), steps=[2], require_projection=True)
        self.assertEqual(result["totals"], dict(dispatch_recipes=2, remaining_recipes=1, materialized=1))
        self.assertEqual(result["task_identities"], 2)
        self.assertEqual(result["distinct_activations"], 1)
        self.assertEqual(set(result["templates"]), {"arbitrary"})

    def test_legacy_may_be_compared_but_never_credited(self):
        candidate = self.other.publish()
        self.assertEqual(audit(self.eager, candidate, steps=[2])["totals"]["materialized"], 0)
        with self.assertRaisesRegex(ValueError, "No materialized"):
            audit(self.eager, candidate, steps=[2], require_projection=True)
        with self.assertRaisesRegex(ValueError, "synchronized"):
            audit(self.eager, candidate, steps=[3])

    def test_rejects_substitution_missing_proof_and_aliases(self):
        for fault, pattern in (("order", "queue order"), ("shared", "share one"), ("digest", "signature"),
                               ("version", "recipe identity"), ("family", "recipe identity"),
                               ("missing", "result"), ("path", "definition")):
            with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, pattern):
                audit(self.eager, self.other.publish(pending=True, fault=fault), steps=[2])

    def test_changed_public_action_invalidates_the_prefix(self):
        directory = self.other.publish(pending=True)
        path = directory / "events" / "b1.json"
        path.write_text(json.dumps(dict(json.loads(path.read_bytes()), action={"id": 9})))
        with self.assertRaisesRegex(ValueError, "Different public action"):
            audit(self.eager, directory, steps=[2])

    def test_external_library_cannot_borrow_a_static_recipe(self):
        other = self.other.publish(fault="external")
        pending = Prefix(self.other.root.parent, "p").publish(pending=True)
        with self.assertRaisesRegex(ValueError, "signature"):
            audit(other, pending, steps=[2])

    def test_dropped_or_reordered_recipes_are_not_materialization(self):
        left = dict(program="left", signature="a", pending=True)
        right = dict(program="right", signature="b", pending=True)
        old = dict(seeds=[left, right], tested={}, active=None)
        with self.assertRaisesRegex(ValueError, "remaining recipe order"):
            consumed({"q": old}, {"q": dict(old, seeds=[left])})
        with self.assertRaisesRegex(ValueError, "materialization evidence"):
            consumed({"q": old}, {"q": dict(old, seeds=[right])})
        self.assertEqual(consumed({"q": old}, {"q": dict(old, seeds=[right], tested={"left": "ok"})}),
                         [("q", "left")])
