"""Rebuild the actual source bindings and all neighbouring count-pair opportunities."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v20_target_audit import require
from scripts.v21_cardinality import ProfileSources, verify_cut, verify_failures, verify_program, verify_uses
from tests.bench.v21_join_replay import digest


def selections(public):
    unique = {}
    for line in (public / "learning" / "execution.jsonl").open():
        if '"member_activity"' not in line:
            continue
        for record in json.loads(line)["member_activity"]:
            if record["kind"] != "comparison":
                continue
            row = record["input"]
            scope = row["scope"]
            d = int(row["rights"][0][-1])
            require(scope[1] == row["event"], "Different membership source")
            key = row["order"], d, tuple(scope)
            item = dict(scope=scope, d=d, who=row["target"], group=row["group"], order=row["order"])
            require(unique.setdefault(key, item) == item, "Ambiguous binding")
    require(unique, "Missing public comparisons")
    return [unique[k] for k in sorted(unique)]


def verify(public, report):
    receipt = json.loads((public / "arc-source.json").read_bytes())
    pins = json.loads((Path(__file__).resolve().parents[2] / "config/official-public25-sources.json").read_bytes())
    game = report["game"]
    require(report["version"] == 1 and receipt["game_id"] == game and receipt["environment"] == "official_offline_http"
            and receipt["catalog_sha256"] == pins["catalog_sha256"]
            and receipt["game_source_sha256"] == pins["games"][game]["source_sha256"]
            and receipt["metadata_sha256"] == pins["games"][game]["metadata_sha256"], "Foreign public source")
    entries = selections(public)
    require(digest(entries) == digest(report["selected"]), "Missing or duplicated profiles")
    frames = ProfileSources(public)
    charges = Counter()
    last = {}
    method = None
    records = iter(report["records"])
    offset = 0
    first = None
    successor = 0
    for entry in entries:
        d, scope = entry["d"], tuple(entry["scope"])
        e = json.loads((public / "events" / (scope[1] + ".json")).read_bytes())
        receipt = json.loads((public / "checks" / (e["command_ref"] + ".json")).read_bytes())
        require(entry["order"] == e["sequence"] and entry["group"] == receipt["repeat_confirmation"]["group"]
                and e["event_id"] == receipt["event_ref"], "Profile source group changed")
        who, _, _, groups = frames.lookup(scope, d)
        require(who == entry["who"], "Role changed at first public binding")
        previous = last.get(d)
        last[d] = entry
        if not previous or previous["group"] == entry["group"] or previous["order"] >= entry["order"]:
            continue
        anchor = tuple(previous["scope"])
        prior = frames.lookup(anchor, d)[3]
        for c in range(16):
            k, n = len(groups.get(c, [])), len(prior.get(c, []))
            kind = "different_lower" if n != 1 else "conflict" if k > 1 else "common"
            charges[kind] += 1
            if kind == "different_lower" or kind == "common" and not method:
                continue
            r = next(records, None)
            require(r is not None, "Dropped replay input")
            pair = r["pair"]
            require(frames.pair(pair) == k and pair["reader"] == "distinct_count"
                    and pair["source"] == frames.support(scope, d, c)
                    and pair["anchor"] == frames.support(anchor, d, c), "Different count proposal")
            if not method:
                build = r["build"]
                method = verify_program(build["method"], pair, build["rejected"])
                verify_failures(build["failures"], pair)
                first = entry["order"]
            else:
                require(r["build"] is None, "Regenerated a later handler")
                successor += int(previous["order"] > first)
            verify_uses(pair, r["uses"])
            if kind == "conflict":
                verify_cut(pair["source"], r["cut"])
            else:
                require(r["cut"] is None, "Withdrawal applied without a conflict")
            offset += 1
    require(next(records, None) is None and dict(charges) == report["charges"], "Different opportunity denominator")
    return dict(game=game, bindings=len(entries), opportunities=sum(charges.values()), charges=charges,
                handler=method, records=offset, first=first, later_source_pairs=successor)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.public, json.loads(args.report.read_bytes()))))


if __name__ == "__main__":
    main()
