"""Rebuild the missing member of a joint forecast before accepting an abstention."""
from collections import defaultdict
import json

from scripts.v14_public_prefix import EFFECT_CLAIM_FIELDS, public_blob, read_public_file, read_public_prediction
from scripts.v14_public_validation import PublicPortReads, semantic_digest
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v21_question_readings import count_owner
from scripts.v22_health import identity, require
from tests.bench.v14_numeric_process import ComponentIndex, components, scoped_read


def quantity_expectation(images):
    """Recompute the exact projection, keeping guard uncertainty distinct from exclusion."""
    values = set()
    incomplete = False
    for truth, value in images:
        require(type(truth) is int and truth in (0, 1, 2) and (value is None or type(value) is int),
                "invalid frozen quantity alternative")
        if truth == 1:  # disproven
            continue
        if truth == 2 or value is None:
            incomplete = True
        else:
            values.add(value)
    return next(iter(values)) if len(values) == 1 and not incomplete else None


def _alternatives(view, part):
    for item in view.vector(part["images"]):
        entry = view.named(item)
        tag, number, truth = entry["applicable"]
        require(tag == "enum" and view.type_name(number) == "Truth", "foreign quantity guard")
        yield truth, entry["value"]


def _dispatch(public, event):
    before = event["before_ref"]
    key = json.loads(read_public_file(public, f"learning/cognitive-journal/{before}-dispatch.json")[0])["manifest"]
    manifest = json.loads(public_blob(public, key))
    require(manifest["event"] == before and manifest["changes"]["phase"] == "dispatch"
            and manifest["sequence"] + 1 == event["sequence"]
            and manifest["response"] == event["dispatch"]["before_response"], "foreign joint dispatch")
    return DispatchGraph(manifest["graph"], lambda ref: public_blob(public, ref))


def _candidates(queries, rows, wanted):
    # Most declarations need no checkpoint access. A measured dependent port can
    # only abstain here if its own mechanism contains a quantity without a value.
    candidates = {count_owner(q) for q in queries if q["query_ref"] in wanted
                  and q.get("holds") is not None and q.get("value") is not None
                  and not (q.get("source_slice") is not None and q.get("binding") is not None)
                  and rows[q["query_ref"]].get("observable") is True}
    ports, first, unresolved, dependent_first = defaultdict(set), {}, set(), set()
    for q in queries:
        owner = count_owner(q)
        if owner not in candidates:
            continue
        ports[owner].add(q["port"])
        row = rows[q["query_ref"]]
        if q["port"] == 1 and row.get("independent") is False:
            dependent_first.add(owner)
        if not q.get("numeric_scope"):
            continue
        if (row.get("observation_reason") == "unobserved_role"
                or (row.get("status") == "unknown" and q["holds"] is not None)
                or (q["guard"] == "proven" and first.setdefault((owner, q["port"]), q["value"]) != q["value"])):
            unresolved.add(owner)
    # An empty trailing portfolio leaves no gap in the ordinals. A genuinely
    # single-port forecast is independent, so a lone dependent first port also
    # needs a checkpoint. Neither hint proves that a sibling was actually empty.
    return {owner for owner, ids in ports.items() if max(ids) > len(ids)
            or (len(ids) == 1 and owner in dependent_first) or (len(ids) > 1 and owner in unresolved)}


def _port(view, part, q, row, values, pixels, frame, components_at_end):
    family = view.value(part["family"])
    expected = view.value(part["expected"])
    if family in ("count", "measurement"):
        scope = q["numeric_scope"]
        require(scope == identity([q["definition_version"], q["port"], q["channel"]])
                and q["channel"] == family+"-"+part["instance"], "foreign joint quantity")
        source = values["numeric-scope-"+scope]
        require(source["family"] == family and source["instance"] == part["instance"],
                "joint quantity changed its unit or instance")
        if "images" not in part:
            return None
        require((expected is None or type(expected) is int)
                and quantity_expectation(_alternatives(view, part)) == expected, "changed joint quantity projection")
        observed = scoped_read(source, frame, components_at_end())[0]
        return expected, observed, True
    if family in ("translation", "pigment") and pixels.read(q, row):
        return expected, row["raw_value"], False
    return None


def _defer(rows, ports):
    """The missing value must be present in the same binding, even for a refuted tuple."""
    if not any(scalar and (expected is None or actual is None) for expected, actual, scalar in ports.values()):
        return set()
    contrary = any(actual is not None and expected is not None and actual != expected
                   for expected, actual, _ in ports.values())
    joint = "refuted" if contrary else "unresolved"
    deferred = set()
    for q, row, independent in rows:
        _, actual, scalar = ports[q["port"]]
        observed = actual is not None
        require(type(independent) is bool and row["joint_status"] == joint and row["independent"] is independent
                and row["observable"] is observed and row["observation_reason"] ==
                ("observed" if observed else "unobserved_role")
                and row["actual"] == row["raw_value"] == actual
                and (not (observed and scalar) or type(row["actual"]) is type(row["raw_value"]) is int),
                "changed joint observation")
        effect = actual == q["value"] if observed and q["value"] is not None else None
        require(row["raw_effect"] is effect, "changed joint raw effect")
        if independent or q["holds"] is None or effect is None:
            continue
        require(row["status"] == row["agreement"] == "unknown" and
                row["applicability"] == ("applicable" if q["guard"] == "proven" else "inapplicable"),
                "dependent port claimed an unsupported verdict")
        deferred.add(q["query_ref"])
    return deferred


def dispatched_groups(view, event, declarations, rows, values, *, visual=False):
    """A group contains the claims on one frozen choice, across all its qualifications."""
    checked = set()
    for ref in view.forecasts(event, event["dispatch"]["decision_sha256"]):
        forecast = view.named(ref)
        members = []
        for claim in view.receipt_claims(forecast["claims"]):
            key = claim["query_ref"]
            if key not in declarations:
                continue
            q, row = declarations[key], rows[key]
            claimed = view.value(claim["value"])
            require(key not in checked and all(claim[k] == q[k] for k in (
                    "definition", "definition_version", "semantic_digest", "qualification", "channel",
                    "context", "before_ref", "phase", "port", "guard"))
                    and claim["holds"] is q["holds"] and type(claimed) is type(q["value"]) and claimed == q["value"]
                    and q["before_ref"] == event["before_ref"] and q["action"] == event["action"]
                    and q["window"] == "final" and q["phase"] == -1
                    and row["event"] == event["event_id"] and row["query_ref"] == key
                    and all(values["claim-"+key][k] == q[k] for k in EFFECT_CLAIM_FIELDS),
                    "foreign or repeated joint claim")
            checked.add(key)
            if visual:
                require(claim.get("operand_digest") == semantic_digest(q["operand"]) and
                        claim["independent_port"] is (q.get("source_slice") is not None and q.get("binding") is not None),
                        "different dispatch component or independent source")
            members.append((q, row, claim["independent_port"]))
        if not members:
            continue
        choice = view.named(forecast["choice"])
        fragments = view.vector(choice["fragments"])
        if len(fragments) < 2 or None in fragments or any(q.get("joint_prediction") for q, _, _ in members):
            continue
        yield members, fragments
    require(checked == declarations.keys(), "missing joint dispatch claims")


def pending_quantity_refs(public, event, queries, rows, prior, data, wanted, *, ticket=None):
    """Use actual dispatch groups. Multiple qualifications of one port are never siblings."""
    # A declaration-only reader has no dispatch pages. It can never claim a
    # missing quantity as the reason to withhold a vote.
    if public is None or not wanted or not (owners := _candidates(queries, rows, wanted)):
        return frozenset()
    view = _dispatch(public, event)
    if ticket is None:
        ticket = read_public_prediction(public, event["command_ref"]+".json")
    values = ticket["predicted_values"]
    declarations = {q["query_ref"]: q for q in queries if count_owner(q) in owners}
    frame = data["frame"][-1]
    pixels = PublicPortReads(prior["frame"][-1], frame)
    groups = None

    def components_at_end():
        nonlocal groups
        if groups is None:
            groups = ComponentIndex(components(frame))
        return groups

    deferred = set()
    for members, fragments in dispatched_groups(view, event, declarations, rows, values):
        ports, channels = {}, {}
        for q, row, _ in members:
            index = q["port"]
            require(type(index) is int and 1 <= index <= len(fragments)
                    and channels.setdefault(index, q["channel"]) == q["channel"], "changed joint port")
            if index in ports or q["holds"] is None:
                continue
            part = view.named(fragments[index-1])
            value = _port(view, part, q, row, values, pixels, frame, components_at_end)
            if value is not None:
                ports[index] = value
        for index in set(range(1, len(fragments)+1)) - channels.keys():
            part = view.named(fragments[index-1])
            if (view.value(part["family"]) in ("count", "measurement") and part["expected"] is None
                    and "images" in part and not view.vector(part["images"])):
                ports[index] = None, None, True
        if len(ports) == len(fragments):
            deferred.update(_defer(members, ports) & wanted)
    return frozenset(deferred)
