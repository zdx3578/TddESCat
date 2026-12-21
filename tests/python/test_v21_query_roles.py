"""One typed record per role, many independently checked uses."""
from copy import deepcopy
import unittest

from scripts.v21_queries import verify_dimension_evidence
from scripts.v21_query_roles import QueryRoles, check_role_protocol
from tests.bench.v14_computation_process import digest
from tests.python.test_v21_dimension_evidence import FRAME, GROUPS, refusal


def case():
    row = refusal()
    contract = row["evidence"]["effects"][1]["contract"]
    language = contract["language"]
    state = contract["state"]
    contract.update(language=digest(language), state=digest(state))
    library = dict(version=1, languages={digest(language): language}, roles={}, states={digest(state): state})
    return dict(effect_query_version=2, role_library=library), row


class QueryRoleLibrary(unittest.TestCase):
    def test_protocol(self):
        session = dict(query_role_version=1, effect_query_version=2)
        batch, _ = case()
        check_role_protocol(session, batch)
        check_role_protocol({}, {})
        for s, b in (({}, batch), (session, {}), (dict(session, query_role_version=True), batch),
                     (dict(query_role_version=1), batch)):
            with self.assertRaises(ValueError):
                check_role_protocol(s, b)
        with self.assertRaises(ValueError):
            QueryRoles(dict(batch, role_library=dict(batch["role_library"], version=True)))

    def test_scope_restoration_and_changed_frame(self):
        batch, row = case()
        original = digest([batch, row])
        reader = QueryRoles(batch)
        for _ in range(2):
            restored = reader.restore(row)
            self.assertEqual(digest(restored), digest(refusal()))
            verify_dimension_evidence(restored, FRAME, GROUPS, dict(id=1), 0, "prior")
            with self.assertRaises(ValueError):
                verify_dimension_evidence(restored, FRAME, GROUPS, dict(id=2), 0, "prior")
        reader.finish()
        self.assertEqual(digest([batch, row]), original)
        self.assertIs(QueryRoles({}).restore(row), row)

    def test_aliased_roles_and_missing_references(self):
        batch, row = case()
        library = batch["role_library"]
        body = dict(reads=["a"], parent="p")
        role = digest(body)
        names = {"left": role, "right": role}
        library.update(languages={digest(names): names}, roles={role: body})
        contract = row["evidence"]["effects"][1]["contract"]
        contract.update(language=digest(names))
        reader = QueryRoles(batch)
        restored = reader.restore(row)
        self.assertEqual(restored["evidence"]["effects"][1]["contract"]["language"], dict(left=body, right=body))
        reader.finish()
        for field in ("language", "state"):
            for wrong in (None, True, {}, "wrong"):
                changed = deepcopy(row)
                changed["evidence"]["effects"][1]["contract"][field] = wrong
                with self.assertRaises(ValueError):
                    QueryRoles(batch).restore(changed)
        for field in ("roles", "languages", "states"):
            modified = deepcopy(batch)
            next(iter(modified["role_library"][field].values()))["extra"] = True
            with self.assertRaises(ValueError):
                QueryRoles(modified)
        library["roles"].clear()
        with self.assertRaises(ValueError):
            QueryRoles(batch)

    def test_extra_material(self):
        batch, row = case()
        for kind in ("states", "languages", "roles"):
            changed = deepcopy(batch)
            body = {"f": "s"} if kind != "languages" else {}
            if kind == "languages":
                body = dict(a=digest({}))
                changed["role_library"]["roles"][digest({})] = {}
            changed["role_library"][kind][digest(body)] = body
            with self.assertRaises(ValueError):
                reader = QueryRoles(changed)
                reader.restore(row)
                reader.finish()
