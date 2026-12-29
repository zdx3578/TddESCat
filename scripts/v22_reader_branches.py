"""An independent check of generated bindings on the *same* paid SDK arms.

The generator receives raw precommitted sibling interventions. The existing
reader cut, member lists, derived labels and held-out responses never enter it.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess

import numpy as np

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, legal, require

ROOT = Path(__file__).resolve().parents[1]


def original_panel():
    from tests.bench.v22_response_audit import observations

    _, frame, rows = next(observations())
    return dict(frame=frame, arms=[dict(command=[6, *point], frames=frames) for point, frames in rows])


def observed_roles(panel):
    """Dense endpoint histories, independent of the native incremental quotient."""
    frame = np.asarray(panel["frame"], dtype=np.uint8)
    before = digest(panel["frame"])
    commands, endpoints, events = [], [], []
    for arm in panel["arms"]:
        command = arm["command"]
        require(command[0] == 6 and legal(command, frame, [6]) and
                arm["frames"] and all(np.shape(f) == frame.shape for f in arm["frames"]),
                "incorrect historical arm")
        commands.append(command)
        endpoints.append(arm["frames"][-1])
        events.append(digest([before, arm]))
    require(commands and len(set(events)) == len(events), "duplicate training observations")
    matrix = np.asarray(endpoints, dtype=np.uint8)
    members = defaultdict(list)
    ys, xs = np.nonzero((matrix != frame).any(axis=0))
    for x, y in zip(xs.tolist(), ys.tolist(), strict=True):
        members[int(frame[y, x]), tuple(matrix[:, y, x].tolist())].append((x, y))
    classes = defaultdict(dict)
    for (prior, outcomes), cells in members.items():
        if len(cells) <= 1:
            continue
        u, v = min(cells)
        shape = tuple((x-u, y-v, prior) for x, y in sorted(cells))
        classes[shape][u, v] = outcomes
    return before, events, commands, classes


def charts(panel):
    before, events, commands, classes = observed_roles(panel)
    found = []
    for shape, instances in sorted(classes.items()):
        if len(instances) <= 1:
            continue
        mapping = defaultdict(list)
        for (u, v), column in instances.items():
            for k, (command, value) in enumerate(zip(commands, column, strict=True), 1):
                code, x, y = command
                mapping[code, x-u, y-v].append(((u, v), value, k))
        readings = []
        for key, entries in sorted(mapping.items()):
            if len({p for p, _, _ in entries}) == len(instances):
                readings.append(dict(key=list(key), answers=sorted({v for _, v, _ in entries}),
                                     support=sorted(k for _, _, k in entries)))
        if readings:
            origins = list(map(list, sorted(instances)))
            found.append(dict(id=digest([shape, origins, readings, events]), shape=list(map(list, shape)),
                              origins=origins, readings=readings))
    return dict(before=before, events=events, charts=found)


def proposals(program, request):
    """Enumerate visible bindings directly, then index by complete command."""
    frame = np.asarray(request["frame"], dtype=np.uint8)
    height, width = frame.shape
    claims = defaultdict(list)
    ordered = [tuple(c) for c in request["commands"]]
    commands = set(ordered)
    require(len(commands) == len(ordered) and all(legal(c, frame, request["menu"]) for c in commands),
            "duplicate or illegal application")
    for chart in program["charts"]:
        shape = chart["shape"]
        sites = {}
        ys, xs = np.nonzero(frame == shape[0][2])
        for u, v in zip(xs.tolist(), ys.tolist(), strict=True):
            if all(0 <= u+x < width and 0 <= v+y < height and frame[v+y, u+x] == value
                   for x, y, value in shape):
                sites[u, v] = [[u+x, v+y] for x, y, _ in shape]
        for r in chart["readings"]:
            code, dx, dy = r["key"]
            for (u, v), members in sites.items():
                command = code, u+dx, v+dy
                if command not in commands:
                    continue
                sources = [program["events"][i-1] for i in r["support"]]
                value = r["answers"][0] if len(r["answers"]) == 1 else None
                claims[command].append(dict(chart=chart["id"], key=r["key"], members=members, value=value,
                                            answers=r["answers"], sources=sources,
                                            new_binding=[u, v] not in chart["origins"], control=False))
    return [dict(command=list(c), claims=claims[c]) for c in ordered]


def measure(branches, replies):
    """Count a whole-member answer once per model, arm and binding."""
    counts = Counter(plans=len(branches), commands=len(replies), compared=0, refuted=0, new=0,
                     ambiguous=0, unmatched=0, unknown=0, supported=0)
    for rows in branches:
        require(len(rows) == len(replies) and {tuple(r["command"]) for r in rows} == set(replies),
                "missing or unissued sibling receipt")
        for row in rows:
            frame = replies[tuple(row["command"])]
            counts["unmatched"] += int(not row["claims"])
            for claim in row["claims"]:
                counts["new"] += int(claim["new_binding"])
                if claim["value"] is None:
                    counts["ambiguous"] += 1
                elif frame is None:
                    counts["unknown"] += 1
                else:
                    matched = all(frame[y][x] == claim["value"] for x, y in claim["members"])
                    counts["compared"] += 1
                    counts["supported" if matched else "refuted"] += 1
                    if claim["new_binding"]:
                        counts["new_supported" if matched else "new_refuted"] += 1
    return dict(counts)


def binding(prefix, commands):
    response = prefix[-1]["response"]
    return dict(frame=response["frame"][-1], commands=list(map(list, commands)), menu=response["available_actions"])


def verified(root, prefix, commands, ticket, *, extra=None):
    def read(name):
        path = root/name
        require(file_digest(path) == ticket[name], "changed generated-reader branch inputs")
        return json.loads(path.read_bytes())

    panels = read("panels.json")
    request = read("binding.json")
    actual = read("branch-model.json")
    require(panels == [original_panel()] + ([] if extra is None else [extra])
            and request == binding(prefix, commands), "training/application leakage")
    structures = [charts(p) for p in panels]
    branches = [proposals(s, request) for s in structures]
    require(actual == dict(training=ticket["panels.json"], application=ticket["binding.json"],
                           structures=structures, branches=branches), "unverified branch transport")
    return branches


def schedule(ctx, prefix, commands, *, extra=None):
    from tddesc_tools.run import julia_command, julia_environment

    root = ctx.output
    training, target, output = [root/k for k in ("panels.json", "binding.json", "branch-model.json")]
    save(training, [original_panel()] + ([] if extra is None else [extra]))
    save(target, binding(prefix, commands))
    if extra is None:
        paths = [training, target, output]
        script = "v22_reader_branches.jl"
    else:
        from scripts.v22_transfer_plan import launch_files
        paths = [root/name for name in launch_files(components=True)]
        script = "v22_transfer_plan.jl"
    argv = julia_command(ROOT, ctx.runtime, "-O0", str(ROOT/"tests/bench"/script), *map(str, paths))
    with (root/"branch-model.log").open("xb") as log:
        subprocess.run(argv, cwd=ROOT, env=julia_environment(ctx.runtime), check=True, stdout=log, stderr=subprocess.STDOUT)
    ticket = {p.name: file_digest(p) for p in paths}
    verified(root, prefix, commands, ticket, extra=extra)
    return ticket
