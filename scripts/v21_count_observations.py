"""Independent count ports in an otherwise unresolved joint prediction."""
from functools import lru_cache

from scripts.v14_public_prefix import receipt_boundary
from scripts.v20_target_audit import require
from scripts.v21_question_readings import check_numeric_receipt
from tests.bench.v14_numeric_process import compare_numeric, components, digest, matching_components, scoped_read


def count_origin(origin, before, after, evidence, scope):
    """Reconstruct an isolated count change from the original components.

    Restrict this reader to the simple domain without meters. A competing
    treatment of the cells must be resolved by a different reader.
    """
    source = scope["source"]
    if (source["include_displays"] or source["exclusions"] or evidence["alternatives"]
            or evidence["live_meters"] or evidence["uncertain_meters"] or evidence["public_delta"]
            or not evidence["complete"] or receipt_boundary(origin, before, after) != "continuous"):
        return None
    require(evidence["before_ref"] == origin["before_ref"] and evidence["event_ref"] == origin["event_id"]
            and evidence["action"] == origin["action"], "Count witness belongs to another command")
    template = tuple(map(tuple, source["template"]))
    domain = dict(exclusions=[], include_displays=False)
    matched = [r for r in evidence["effects"] if r["family"] == "count" and r["context"]["domain"] == domain
               and r["context"]["prototype"] == source["template"]]
    if len(matched) != 1:
        return None
    effect, = matched
    left, right = before["frame"][-1], after["frame"][-1]
    old, new = (set(matching_components(template, components(frame))) for frame in (left, right))
    delta = len(new)-len(old)
    departed = set().union(*(old-new))
    arrived = set().union(*(new-old))
    cells = departed | arrived
    if not delta or not cells or any(left[y][x] == right[y][x] for x, y in cells):
        return None
    for other in evidence["effects"]:
        if other is not effect and any(tuple(p[:2]) in cells for field in ("before", "after", "changed")
                                       for p in other[field]):
            return None
    require(sorted([x, y, left[y][x]] for x, y in departed) == effect["before"]
            and sorted([x, y, right[y][x]] for x, y in arrived) == effect["after"]
            and sorted(map(list, cells)) == effect["changed"] and effect["values"] == [delta]
            and effect["context"]["before_count"] == len(old) and effect["context"]["after_count"] == len(new),
            "Count source lost its component or write")
    key = digest(["count", scope["instance"], effect["before"], effect["after"], [delta]])
    return dict(event=origin["event_id"], before=origin["before_ref"], query=key, phase=len(after["frame"])-1,
                entry=None, reads=[])


def negative_count(q, row, scope, raw, frame, groups):
    """A total prediction that a value will not occur is refuted when it does."""
    count, members = scoped_read(scope, frame, groups)
    support = sorted([x, y, frame[y][x]] for member in members for x, y in member)
    require(type(count) is int and q["operand"] == dict(instance=scope["instance"], count=count, support=support)
            and q["binding"] == digest([scope["instance"], count, support, scope["source"]["visibility"]]),
            "Count port changed its frozen input")
    require(q["guard"] == "disproven" and q["semantics"] == "total" and q["holds"] is False
            and type(q["value"]) is int and type(raw) is int and type(row["actual"]) is int and row["actual"] == raw
            and type(row["raw_value"]) is int and row["raw_value"] == raw
            and row["raw_effect"] is (q["value"] == raw) and row["applicability"] == "inapplicable"
            and row["observable"] is True and row["observation_reason"] == "observed"
            and row["independent"] is True, "Missing independent count measurement")
    status = "refuted" if q["value"] == raw else "supported"
    require(row["status"] == row["agreement"] == status, "Changed total count verdict")
    return status


def missing_count_votes(missing, declarations, check, prediction, event, prior, response, earlier, receipt, check_at):
    """Use the count for discrimination only, without qualifying a joint mechanism."""
    if not missing or receipt_boundary(event, prior, response) != "continuous":
        return {}
    local, votes = {}, {}
    frozen = prediction["predicted_values"]
    scope_keys, reads = set(prediction["query_scope"]), set(prediction["event_reads"])

    @lru_cache(maxsize=2)
    def groups(i):
        return components((prior if i == -1 else response)["frame"][i])

    @lru_cache(maxsize=16)
    def source(ref, key):
        origin, after = receipt(ref)
        if origin["sequence"] >= event["sequence"] or origin["action"]["id"] != event["action"]["id"]:
            return None
        _, before = receipt(origin["before_ref"])
        return count_origin(origin, before, after, check_at(ref)["evidence"], frozen["numeric-scope-"+key])

    for r in check["effect_query_checks"]:
        ref = r["query_ref"]
        if ref not in missing or r["independent"] is not True or r.get("observation_reason") != "observed":
            continue
        q = declarations[ref]
        key = q.get("numeric_scope")
        scope = frozen.get("numeric-scope-"+key) if key else None
        witness = q.get("source_slice")
        if (not scope or scope["family"] != "count" or not witness or not q.get("binding")
                or q["guard"] != "disproven" or q["holds"] is not False or q["semantics"] != "total"
                or q["window"] != "final" or q["phase"] != -1 or (q.get("expression") or {}).get("code") is None):
            continue
        if not {witness["event"], witness["before"]} <= set(q["reads"]) <= earlier:
            continue
        check_numeric_receipt(q, frozen["claim-"+ref], r, event, scope_keys, reads)
        proof = source(witness["event"], key)
        if proof is None:
            continue
        require(proof == witness, "Count slice was not its original independent write")
        compare_numeric(q, r, prediction, earlier, prior, response, event["action"],
                        prior.get("action_input", {}).get("id"), groups, local)
        votes[ref] = negative_count(q, r, scope, local[key][2], prior["frame"][-1], groups(-1))
    return votes
