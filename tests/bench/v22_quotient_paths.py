"""Check an entire exported public history, without invoking the learner."""
from collections import Counter
import json
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[2])]
from scripts.v22_quotient_paths import require, unpack, verify


def audit(records, history):
    stats = Counter()
    archive = {}
    now = None
    for line in history:
        fields = line.split()
        if fields[0] == "reset":
            game = fields[1]
            archive.clear()
            now = None
        elif fields[0] == "issue":
            q = json.loads(next(records))
            i, a, x, y = map(int, fields[1:5])
            now = dict(event_id=str(i), sequence=i, before_ref=str(i-1), completion="confirmed",
                       action=dict(id=a, x=x, y=y))
            require(game == q["game"] and i == q["sequence"], "Changed prefix")
            stats["steps"] += 1
            if not q["groups"]:
                continue
            try:
                for g in q["groups"]:
                    uses = list(unpack(g, set(archive)))
                    require(len(set(v for v, _ in uses)) == len(uses), "Duplicate definition")
                checked = verify(q["groups"], now, archive.__getitem__)
            except Exception as e:
                raise ValueError((game, i)) from e
            stats["consumers"] += 1
            stats["depth"] = max(stats["depth"], checked.pop("depth"))
            stats.update({k: v for k, v in checked.items() if isinstance(v, int)})
        else:
            require(fields[0] == "receipt", "Invalid receipt")
            h, w = map(int, fields[3:5])
            pixels = bytes.fromhex(fields[6])
            frames = [[pixels[i:i+w] for i in range(j, j+h*w, w)] for j in range(0, len(pixels), h*w)]
            if now is None:
                # The archive numbers paid commands. A new RESET supplies
                # a fresh predecessor at the same paid position.
                now = dict(event_id=fields[1], sequence=int(fields[1]), action=dict(id=0))
            archive[fields[1]] = (now, dict(frame=frames))
            now = None
    require(next(records, None) is None, "Trailing quotient use")
    return dict(stats)


def check_receipt(data):
    from scripts.v21_scoped_claims import checked_dispatch_uses
    session = dict(scoped_use_version=5, quotient_path_version=1)
    decision, event = data["record"], data["event"]
    paid = checked_dispatch_uses(session, decision, event, None)
    # The current response is not accessible to the diagram checker.
    before = {k: v for k, v in data["receipts"].items() if k != event["event_id"]}
    stats = verify(decision["quotient_bindings"], event, before.__getitem__)
    require(stats["applications"] == len(paid["applications"]) and stats["depth"] > 0,
            "No applied derived program")
    return stats


def mutations(data):
    from copy import deepcopy
    from scripts.v21_scoped_claims import final_programs
    changes = ("alias", "map", "source", "order", "future", "reading", "factor",
               "answer", "predecessor", "path", "protocol", "audience", "unresolved")
    for case in changes:
        copy = deepcopy(data)
        d = copy["record"]
        group, = d["quotient_bindings"]
        diagram = group["diagram"]
        path = next(p for p in diagram["paths"] if p["arrows"])
        if case == "alias":
            path["nodes"][0][0][0] = "click"
        elif case == "map":
            path["arrows"][0][2][0] += 1
        elif case == "source":
            diagram["rows"][0][0] = diagram["rows"][1][0]
        elif case == "order":
            diagram["rows"].reverse()
        elif case == "future":
            copy["receipts"][diagram["rows"][0][1]][0]["sequence"] = copy["event"]["sequence"]
        elif case == "reading":
            diagram["readers"][0][2] = 999
        elif case == "factor":
            diagram["factors"][0]["table"][0] += 1
        elif case == "answer":
            diagram["templates"][0]["answer"][0][3] += 1
        elif case == "predecessor":
            copy["receipts"]["r1"][1]["frame"][-1][0][0] = 0
        elif case == "path":
            path["arrows"].pop()
        elif case == "protocol":
            d["quotient_path_version"] = False
        elif case == "audience":
            group["active"].pop()
        elif case == "unresolved":
            diagram["factors"][0]["unresolved"].append(1)
        try:
            # Re-create the use identities after a malicious substitution.
            # A matching digest alone cannot prove that the map existed.
            if case not in ("audience", "protocol"):
                d["scoped_uses"]["applications"] = final_programs(d)
            check_receipt(copy)
        except ValueError:
            continue
        raise ValueError("Accepted forged application " + case)
    return len(changes)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--issued":
        data = json.loads(Path(sys.argv[2]).read_bytes())
        print(json.dumps(dict(**check_receipt(data), rejected=mutations(data)), sort_keys=True))
    else:
        with Path(sys.argv[1]).open() as stream:
            print(json.dumps(audit(stream, sys.stdin), sort_keys=True))
