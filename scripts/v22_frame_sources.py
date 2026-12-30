"""Authenticate prior RESET observations without promoting them to action receipts."""
import json
import re

from scripts.v14_public_prefix import public_blob
from scripts.v22_health import require


def _scope(scope, ref):
    return (type(scope) is list and len(scope) == 5
            and scope[:3] == ["visible-frame", ref, "components-exact"]
            and type(scope[3]) is str and scope[3].startswith("color-support-")
            and scope[4] == "before")


def check_binding(proof, sources, step, resets):
    ref, blob, scope = proof
    entry = resets.get(ref)
    require(entry is not None and type(entry[0]) is int and 0 <= entry[0] < step
            and blob == entry[1] and sources == [ref] and _scope(scope, ref),
            "foreign or future RESET operand")


def hypothetical_join(body, positions, resets):
    """Keep simulated operands out of the action graph even if their values coincide."""
    scope = body.get("scope")
    if not isinstance(scope, list) or scope[:1] != ["hypothetical-frame"]:
        return False
    require(len(scope) == 5 and scope[2] == "components-exact" and scope[4] == "before"
            and isinstance(scope[1], str) and re.fullmatch("[0-9a-f]{64}", scope[1])
            and isinstance(scope[3], str) and re.fullmatch("(color-support|count-domain)-[0-9a-f]{64}", scope[3])
            and scope[1] not in positions and scope[1] not in resets
            and body["sources"] == [scope[1]] and "join" in body and body["join"].get("request"),
            "unbound or mixed hypothetical Join")
    for table in [*body["inputs"], body["output"]]:
        require(table["scope"] == scope and table["role"] == "observation"
                and all(column[1] in ("before", "timeless") for column in table["columns"])
                and all(row["sources"] == body["sources"] and row["valid"] is True for row in table["rows"])
                and table.get("completion_sources", body["sources"]) == body["sources"]
                and table.get("completion_valid", True) is True, "mixed hypothetical Join table")
    return True


class ResetFrames:
    """The index contains only previously checked raw RESET responses and their paid prefix length."""

    def __init__(self, public):
        self.public, self.entries, self.supports = public, {}, {}

    def observe(self, event, paid):
        ref = event["event_id"]
        require(ref not in self.entries and event["completion"] == "confirmed"
                and event["action"] == {"id": 0} and type(event["action"]["id"]) is int,
                "unconfirmed or repeated RESET operand")
        self.entries[ref] = (paid, event["response_blob"])

    def _supports(self, blob):
        from scripts.v14_public_validation import semantic_digest
        from tests.bench.v14_construction_process import components

        if blob not in self.supports:
            frame = json.loads(public_blob(self.public, blob))["frame"][-1]
            supports = {tuple(sorted((x, y, color) for x, y in cells))
                        for diagonal in (False, True) for color, cells in components(frame, diagonal)[1]}
            self.supports[blob] = {"color-support-" + semantic_digest(s) for s in supports}
        return self.supports[blob]

    def operand(self, body):
        sources = body["sources"]
        if not any(ref in self.entries for ref in sources):
            return None
        require(len(sources) == 1, "mixed RESET and action operand")
        ref, scope = sources[0], body["scope"]
        blob = self.entries[ref][1]
        require(_scope(scope, ref) and scope[3] in self._supports(blob), "unbound RESET component")
        for table in [*body["inputs"], body["output"]]:
            # Older Join tables publish the completion witness only. Count tables also name its roots.
            has_roots = "completion_valid" in table or "completion_sources" in table
            require(table["scope"] == scope and table["role"] == "observation"
                    and table["closed"] and table["witnesses_complete"] and table["completion_ref"]
                    and table.get("completion_valid", True)
                    and (not has_roots or table.get("completion_sources") == sources)
                    and all(column[1] in ("before", "timeless") for column in table["columns"])
                    and all(row["valid"] and row["sources"] == sources for row in table["rows"]),
                    "unproved RESET table, phase or witness")
        return [ref, blob, scope]
