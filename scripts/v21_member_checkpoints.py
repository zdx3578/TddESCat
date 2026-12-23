"""Check the paid journal in each persisted graph, even if the head is correct."""
import argparse
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v19_cognitive_pages import decoded_page, require


class NamedGraph:
    """Follow only the requested fields in the authenticated page directory."""

    def __init__(self, graph, blob):
        self.graph = graph
        self.blob = blob
        self.pages = {}
        self.blocks = {}

    def row(self, ref, kind):
        g = self.graph
        require(type(ref) is list and len(ref) == 2 and ref[0] == "ref" and type(ref[1]) is int
                and 1 <= ref[1] <= g["nodes"], "Invalid prior owner")
        p, i = divmod(ref[1] - 1, g["page_size"])
        if p not in self.pages:
            self.pages[p] = decoded_page(g["pages"][p], self.blob, self.blocks)
        row = self.pages[p][i]
        require(row[0] == kind, "Changed journal type")
        return row

    def field(self, ref, name):
        _, labels, values = self.row(ref, "named")
        if len(labels) == 2 and labels[0] == "ref" and type(labels[1]) is int:
            names = self.row(labels, "tuple")[1]
            require(all(k[0] == "symbol" for k in names), "Invalid journal owner label")
            labels = [k[1] for k in names]
        require(len(labels) == len(set(labels)) == len(values) and name in labels, "Missing journal field")
        return values[labels.index(name)]

    def ownership(self):
        cur = self.graph["root"]
        for name in ("run", "state", "membership"):
            cur = self.field(cur, name)
        _, _, extent, active, _ = self.row(self.field(cur, "active"), "array")
        _, _, pending_size, pending, _ = self.row(self.field(cur, "pending"), "array")
        _, _, entries = self.row(self.field(cur, "settled"), "dict")
        require(extent == [len(active)] and pending_size == [len(pending)]
                and all(type(k) is str and type(v) is int for k, v in entries)
                and len(dict(entries)) == len(entries), "Invalid member settlement table")
        return dict(entries), len(active), len(pending)


def settlement_graphs(public, root):
    seen = set()
    while root:
        require(root not in seen, "Cyclic cognitive settlements")
        seen.add(root)
        manifest = json.loads(public_blob(public, root))
        if manifest["changes"]["phase"] == "settled":
            yield root, manifest
        root = manifest["parent"]


def check_member_checkpoints(public, *, enforce, expected=None):
    require(type(enforce) is bool, "Invalid member checkpoint contract")
    current = json.loads(read_public_file(public, "learning/cognitive-current.json")[0])["manifest"]
    seen = {}
    errors = []
    checked = reads = 0
    head_ok = False
    # Reverse only the references, never retain all historical page directories.
    refs = [key for key, _ in settlement_graphs(public, current)]
    for key in reversed(refs):
        manifest = json.loads(public_blob(public, key))
        uid, sequence = manifest["event"], manifest["sequence"]
        event = json.loads(read_public_file(public, Path("events") / (uid + ".json"))[0])
        require(event["event_id"] == uid and event["sequence"] == sequence and
                event["response_blob"] == manifest["response"], "Unbound settlement event")
        if event["action"]["id"]:
            require(seen.setdefault(uid, sequence) == sequence, "Changed settled order")
        reader = NamedGraph(manifest["graph"], lambda k: public_blob(public, k))
        paid, active, pending = reader.ownership()
        reads += len(reader.pages)
        checked += 1
        ok = paid == seen and not active and not pending
        if key == current:
            head_ok = ok
        if not ok:
            errors.append(dict(manifest=key, event=uid, active=active, pending=pending, paid=len(paid),
                               due=len(seen), different=sorted(k for k in set(seen) | set(paid)
                                                              if seen.get(k) != paid.get(k))))
    complete = expected is None or len(seen) == expected
    result = dict(version=int(enforce), settled_commits=checked, distinct_actions=len(seen), pages=reads,
                  head_ok=head_ok, complete=complete, stale=len(errors), first=next(iter(errors), None))
    if enforce:
        require(head_ok and not errors and complete, f"Missing committed membership settlement {result}")
    return result


def audit_member_commits(public, expected=None):
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    version = session.get("member_checkpoint_version", 0)
    require(type(version) is int and version in (0, 1) and session.get("member_observer_version") == 1
            and session.get("frozen") is False, "Unexpected settlement protocol")
    return check_member_checkpoints(public, enforce=version == 1, expected=expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit_member_commits(args.public)))
