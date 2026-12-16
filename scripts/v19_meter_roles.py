"""Attribute count inputs to measured displays using only the frozen ticket and earlier frames."""
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v18_numeric_dispatch import DispatchGraph
from tests.bench import measurement_audit as meter
from tests.bench.v14_numeric_process import components, digest, shape


def partition_inputs(usage, catalog, bindings, predecessors, frame, current, *, include_absent=False):
    """Charge a query once. Missing or non-unique source matches cannot establish a display origin."""
    if not usage:
        return None

    order = {ref: i for i, ref in enumerate(predecessors.values())}

    @lru_cache(maxsize=8)
    def source_shapes(event):
        image = frame(event)
        displays = []
        for binding in bindings:
            face = binding["face"]
            if face["source"] not in order or order[face["source"]] > order[event]:
                continue
            box = tuple(face["box"][k] for k in ("x", "y", "width", "height"))
            colors = meter.read_colors(image, box, face["rim"])
            readable = meter.value(colors, face["fill"], binding["blank"], binding["from_end"]) is not None
            displays.append((box, readable))
        matches = defaultdict(list)
        for color, cells in components(image):
            matched = [readable for (x, y, w, h), readable in displays
                       if all(x <= a < x+w and y <= b < y+h for a, b in cells)]
            kind = "display" if any(matched) else "unknown" if matched else "outside"
            matches[shape(color, cells)].append(kind)
        return matches

    present = {shape(color, cells) for color, cells in components(current)}
    absent_display = set()
    roles = {}
    templates = defaultdict(set)
    for name in sorted({key for keys in usage for key in keys}):
        role = catalog.get(name)
        if not role or role["observed_at"] not in predecessors:
            roles[name] = "unknown"
            continue
        expected = "definition-role/" + role["parent"] + "/" + digest([role["port"], role["template"]])
        if expected != name:
            raise ValueError("Role key disagrees with the frozen input template")
        template = tuple(sorted(map(tuple, role["template"])))
        matches = source_shapes(predecessors[role["observed_at"]]).get(template, ())
        kind = matches[0] if len(matches) == 1 else "unknown"
        roles[name] = kind
        templates[kind].add(template)
        if kind == "display" and template not in present:
            absent_display.add(name)
    counts = Counter()
    for names, n in usage.items():
        kinds = {roles[name] for name in names}
        kind = "unknown" if "unknown" in kinds else "mixed" if len(kinds) > 1 else next(iter(kinds))
        counts[kind] += n
    return dict(queries=dict(counts), roles=dict(Counter(roles.values())),
                absent_display_roles=len(absent_display),
                absent_display_queries=sum(n for names, n in usage.items() if absent_display.issuperset(names)),
                **({"absent_role_ids": sorted(absent_display)} if include_absent else {}),
                distinct_templates={k: len(v) for k, v in templates.items()})


def meter_input_sources(public, row, usage, predecessors, *, include_absent=False):
    if not usage:
        return None
    before = row["before"]
    journal = Path("learning/cognitive-journal") / (before + "-dispatch.json")
    manifest = json.loads(read_public_file(public, journal)[0])["manifest"]

    def blob(key):
        return public_blob(public, key)

    epoch = json.loads(blob(manifest))
    if epoch["event"] != before or epoch["changes"]["phase"] != "dispatch":
        raise ValueError("Meter roles belong to another dispatch")
    graph = DispatchGraph(epoch["graph"], blob)
    graph.forecasts(dict(before_ref=before, action=row["evidence"]["action"]), row["evidence"]["decision_sha256"])
    state = graph.named(graph.named(graph.named(graph.root)["run"])["state"])
    # V19 OnlineKnowledge field 21 is role_language. Read just the requested entries.
    knowledge = graph.node(state["knowledge"], "struct")
    if graph.type_name(knowledge[1]) != "OnlineKnowledge" or len(knowledge[2]) != 25:
        return dict(queries={"unknown": sum(usage.values())}, reason="unsupported_knowledge_layout")
    language = graph.mapping(knowledge[2][20])
    catalog = {name: graph.value(language[name]) for name in {k for keys in usage for k in keys} if name in language}
    meter_map = graph.struct(state["measurement"], "MeterContext", 3)[1]
    bindings = [graph.value(value) for _, value in graph.node(meter_map, "dict")[2]]

    def frame(ref):
        event = json.loads(read_public_file(public, Path("events") / (ref + ".json"))[0])
        if event["event_id"] != ref:
            raise ValueError("Changed source of a display role")
        return json.loads(blob(event["response_blob"]))["frame"][-1]

    result = partition_inputs(usage, catalog, bindings, predecessors, frame, frame(before),
                              include_absent=include_absent)
    return dict(manifest=manifest, **result)
