"""Independent census of pre-action guard evaluations on original public prefixes."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v21_order_transfer import order_prefix
from tests.bench.v14_construction_process import components
from tests.bench.v14_numeric_process import digest, check_guard_witness_closure
from tests.bench.v16_relation_evidence import ENTRY_SHIFTS, entry_colors, guard_method_replay
from tests.bench.v21_entry_guards import check_entry_training, directional_candidates


def require(ok, msg):
    if not ok:
        raise ValueError("Directional guard " + msg)


def key_of(row):
    code, shape, pigment, neighbors = row["key"]
    return code, shape, pigment, tuple(neighbors)


def partitions(frame, code, roles):
    owner, parts, offsets = components(frame, False)
    for site, role in sorted(roles.items()):
        i = owner[site]
        color, cells = parts[i]
        require(cells == role.cells, "role membership changed")
        near = {owner[x + dx, y + dy] for x, y in cells for dx, dy in offsets if (x + dx, y + dy) in owner}
        key = code, role.key, color, tuple(sorted(parts[j][0] for j in near if j != i))
        support = sorted([x, y, color] for x, y in cells)
        yield site, key, support


def comparison(entries, fits, key, receipt, earlier):
    domain = {(d, c) for d in ENTRY_SHIFTS for c in range(16)}
    for original, support, frame in entries:
        for d in ENTRY_SHIFTS:
            pigments = entry_colors(frame, support, d)
            domain.difference_update((d, c) for c in range(16) if pigments is None or
                                     (c in pigments) != (original["truth"] == "proven"))
    if not domain:
        return None
    require(key in fits, "omitted conflict with a separating direction")
    fit = fits.pop(key)
    packet = fit["packet"]
    cert = packet["certificate"]
    require(digest(cert) == packet["certificate_sha256"], "changed fit certificate")
    check_guard_witness_closure(cert)
    new = directional_candidates(packet)
    require(fit["old"] is (not new), "misattributed guard")
    require({(r["root"], r["event"], tuple(r["site"]), r["truth"]) for r in fit["sources"]} ==
            {(o["root"], o["event"], tuple(o["site"]), o["truth"]) for o, _, _ in entries}
            and len(fit["sources"]) == len(entries) == len(cert["comparison"]), "changed paid examples")
    sources = {(o["event"], tuple(o["site"])): (o, cells) for o, cells, _ in entries}
    for view in cert["incidence_views"]:
        for operand, label in zip(view["operands"], cert["comparison"], strict=True):
            event = operand["event"]
            o, support = sources[event, min((x, y) for x, y, _ in operand["support"])]
            require(event == label["event_ref"] and sorted(operand["support"]) == support
                    and receipt(event)[0]["before_ref"] == label["before_ref"] == operand["before"]
                    and o["truth"] == label["verdict"], "training support lost its original pixels")
    check_entry_training(packet, receipt, earlier)
    return fit


def verify(public, limit, stream, counts, seen):
    fits = {}
    reads = {}
    for item in stream:
        row = json.loads(item)
        if row["kind"] == "end":
            break
        if row["kind"] == "fit":
            key = key_of(row)
            require(key not in fits, "second publication for a frozen key")
            fits[key] = row
        else:
            key = (row["event"], tuple(row["site"]))
            require(row["kind"] == "read" and key not in reads, "duplicate or unknown result")
            reads[key] = row
    else:
        raise ValueError("Unclosed directional prefix")

    @lru_cache(maxsize=96)
    def receipt(ref):
        event = json.loads((public / "events" / (ref + ".json")).read_bytes())
        return event, public_response(public, event)

    earlier = set()
    groups = defaultdict(list)
    models = {}
    for offer, rows in order_prefix(public, limit):
        if offer is not None:
            before = offer["before"]
            earlier.add(before)
            frame = receipt(before)[1]["frame"][-1]
            bound = list(partitions(frame, offer["action"]["id"], rows))
            pending = {}
            for site, key, support in bound:
                fit = models.get(key)
                if fit is not None:
                    packet = fit["packet"]
                    pending[site] = [guard_method_replay(packet, c, frame, {"support": support}, components)
                                     for c in packet["certificate"]["candidates"]]
            continue
        counts["actions"] += 1
        affected = set()
        for site, key, support in bound:
            paid = rows[site]
            earlier.add(paid.event)
            truth = "unknown_truth" if paid.value is None else "proven" if paid.value == "retained" else "disproven"
            if site in pending:
                record = reads.pop((paid.event, site))
                require((record["root"], record["before"], key_of(record), record["forecast"], record["truth"]) ==
                        (paid.root, before, key, pending[site], truth), "forecast or actual result differs")
                route = "old" if models[key]["old"] else "entry"
                predictions = set(pending[site])
                outcome = ("unread" if truth == "unknown_truth" else
                           "abstain" if "unknown_truth" in predictions or len(predictions) != 1 else
                           "confirmed" if predictions == {truth} else "refuted")
                address = paid.root, site
                counts["reads"] += 1
                if address not in seen:
                    counts[route + "_" + outcome] += 1
                    seen[address] = route, outcome, predictions, truth
                else:
                    require(seen[address] == (route, outcome, predictions, truth), "same source changed across reruns")
            elif key not in models and truth != "unknown_truth":
                origin = dict(root=paid.root, event=paid.event, site=list(site), truth=truth)
                groups[key].append((origin, support, frame))
                affected.add(key)
        for key in affected:
            g = groups[key]
            if len({o["truth"] for o, _, _ in g}) == 2 and len({o["root"] for o, _, _ in g}) > 1:
                fit = comparison(g, fits, key, receipt, earlier)
                models[key] = fit
                if fit:
                    counts["old_fits" if fit["old"] else "entry_fits"] += 1
                del groups[key]
    require(not fits and not reads, "unearned proposals or reads")


def audit(stream):
    counts = Counter()
    seen = {}
    for line in stream:
        prefix = json.loads(line)
        require(prefix["kind"] == "prefix", "missing boundary")
        counts["prefixes"] += 1
        verify(Path(prefix["public"]), prefix["limit"], stream, counts, seen)
    require(counts["prefixes"] > 0, "empty input")
    counts["unique_bindings"] = len(seen)
    counts["unique_commands"] = len({root for root, _ in seen})
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    with args.input.open() as data:
        print(json.dumps(audit(data), sort_keys=True))
