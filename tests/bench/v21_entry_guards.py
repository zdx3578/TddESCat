"""Replay directional role predicates using the original command bindings."""
from tests.bench.v14_construction_process import components
from tests.bench.v14_numeric_process import term_text
from tests.bench.v16_relation_evidence import ENTRY_SHIFTS, entry_colors, guard_method_replay, guard_registry


def uses_entry_atom(packet, candidates):
    """A merged signature can carry unrelated atoms. Follow the actual programs and library references."""
    operators = packet["signature"]["operators"]
    library = packet.get("definition_library", ())
    symbols = {op["symbol"] for op in operators}
    if (not candidates or len(symbols) != len(operators)
            or len({e["stable_id"] for e in library}) != len(library)):
        raise ValueError("Ambiguous or missing directional entry program")
    # The registry verifies body identities, dependencies and operator meanings.
    # Only candidate roots begin the walk. Unused library definitions are not reads.
    for candidate in candidates:
        entry = candidate["entry"]
        if any(e["stable_id"] == entry["stable_id"] for e in library):
            raise ValueError("Ambiguous directional entry program")
        ops, definitions = guard_registry(packet, entry)
        body = entry["definition"]["body"]
        if candidate["program"] != term_text(body, ["$0"]):
            raise ValueError("Changed relation guard program")
        if reads_entry(body, ops, definitions):
            return True
    return False


def reads_entry(body, ops, definitions):
    pending = [body]
    expanded = set()
    while pending:
        node = pending.pop()
        if node["kind"] != "Call":
            continue
        pending.extend(node["args"])
        name = node["operator"]
        if name in definitions:
            if name not in expanded:
                expanded.add(name)
                pending.append(definitions[name]["body"])
        else:
            desc = ops[name]["descriptor"]
            if desc["kind"] == "Atom" and desc["layout"]["name"].startswith("focus-entry-"):
                return True
    return False


def directional_candidates(packet):
    candidates = packet["certificate"]["candidates"]
    claimed = [(c.get("entry_direction"), c.get("pigment")) for c in candidates
               if "entry_direction" in c or "directional_entry" in c.get("generators", ())]
    atoms = {op["descriptor"]["layout"]["name"] for op in packet["signature"]["operators"]
             if op.get("descriptor", {}).get("kind") == "Atom"
             and op["descriptor"]["layout"]["name"].startswith("focus-entry-")}
    if not claimed and (not atoms or not uses_entry_atom(packet, candidates)):
        return ()
    if (len(set(claimed)) != len(candidates) or len(claimed) != len(candidates)
            or atoms != {f"focus-entry-{d}-4" for d, _ in claimed}
            or "count_domain" in packet["certificate"]):
        raise ValueError("Missing or unbound directional entry predicate")
    return candidates


def check_entry_training(packet, receipt, earlier):
    candidates = directional_candidates(packet)
    if not candidates:
        return
    cert = packet["certificate"]
    views = [view for view in cert["incidence_views"] if view["connectivity"] == 4]
    if len(views) != 1:
        raise ValueError("Directional entry did not bind the original subject")
    possible = {(d, c) for d in ENTRY_SHIFTS for c in range(16)}
    labels = set()
    for operand, row in zip(views[0]["operands"], cert["comparison"], strict=True):
        ref, before = row["event_ref"], row["before_ref"]
        if (operand["event"] != ref or operand["before"] != before or ref not in earlier or before not in earlier
                or receipt(ref)[0]["before_ref"] != before or receipt(before)[0]["sequence"] >= receipt(ref)[0]["sequence"]):
            raise ValueError("Unpaid or future directional predicate training operand")
        truth = row["verdict"]
        if truth == "unknown_truth":
            continue
        labels.add(truth)
        frame = receipt(before)[1]["frame"][-1]
        for direction in ENTRY_SHIFTS:
            colors = entry_colors(frame, operand["support"], direction)
            possible.difference_update((direction, c) for c in range(16)
                                       if colors is None or (c in colors) != (truth == "proven"))
        for c in candidates:
            if guard_method_replay(packet, c, frame, operand, components) != truth:
                raise ValueError("Directional predicate failed on its training support")
    if (labels != {"proven", "disproven"} or possible != {(c["entry_direction"], c["pigment"]) for c in candidates}):
        raise ValueError("Directional predicate silently omitted a competing interpretation")


def check_entry_reads(decision, prediction, prior, event, read_guard, receipt, earlier):
    checked = {}
    for q in decision.get("effect_declarations", ()):
        for read in q.get("relation_reads", ()):
            ref = read["certificate"]
            if ref not in checked:
                packet = read_guard(ref)
                check_entry_training(packet, receipt, earlier)
                checked[ref] = {c["entry"]["stable_id"]: c for c in directional_candidates(packet)}
            if not checked[ref]:
                continue
            candidate = checked[ref].get(read["definition"])
            if (candidate is None or q["action"] != event["action"] or q["before_ref"] != event["before_ref"]
                    or prediction["predicted_values"]["claim-" + q["query_ref"]]["relation_reads"] != q["relation_reads"]):
                raise ValueError("Directional receipt separated from its pre-action claim")
            bound = dict(read, before=event["before_ref"])
            truth = guard_method_replay(read_guard(ref), candidate, prior["frame"][-1], bound, components)
            if truth != read["truth"]:
                raise ValueError("Directional predicate disagrees with the pre-action pixels")
