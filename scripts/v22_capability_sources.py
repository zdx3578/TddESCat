"""Reopen derived SDK signatures before linking later use in the 78-task ledger."""
import ast
import json
from pathlib import Path

from scripts.v22_capabilities import digest, evidence_file, git, require

CORE = {"source", "commit", "seal", "arms"}
WRITERS = {"refine": "scripts/v22_scope_trials.py", "constructions": "tests/bench/v22_constructions.py"}


def schema(commit, kind):
    """Read the committed producer's keys, never infer a receipt version from its own payload."""
    writer = ast.parse(git("show", commit+":"+WRITERS[kind]))
    source = "data" if kind == "refine" else "source"
    keys = []
    for part in ast.walk(writer):
        if isinstance(part, ast.DictComp) and isinstance(part.value, ast.Subscript) and \
                isinstance(part.value.value, ast.Name) and part.value.value.id == source and \
                isinstance(part.generators[0].iter, ast.Tuple):
            fields = set(ast.literal_eval(part.generators[0].iter))
            if CORE <= fields:
                keys.append(fields)
    require(len(keys) == 1 and keys[0] in (CORE, CORE | {"binding"}), "unknown derivation protocol")
    names, = keys
    if kind == "refine" and any(isinstance(p, ast.Subscript) and isinstance(p.ctx, ast.Store) and
                                isinstance(p.value, ast.Name) and p.value.id == "inputs" and
                                isinstance(p.slice, ast.Constant) and p.slice.value == "interventions"
                                for p in ast.walk(writer)):
        names.add("interventions")
    return names


def read(root, name, seal=None):
    return json.loads(evidence_file(root, name + ".json", seal)[1])


def issued(row, summary):
    """Preserve the signed record even for an isolated stage whose producer isn't under review."""
    root, kind = Path(row["root"]), row["stage"]
    names = schema(row["build"], kind)
    if kind == "refine":
        child = read(root, "source")
        start = read(root, "start", summary["entry"])
        plan = read(root, "plan", summary["plan"])
        require(digest(child) == digest(summary["source"]) == digest(start["inputs"]) and
                plan["seal"] == summary["entry"], "changed refinement parent")
        if "interventions" in names:
            panels = read(root, "panels", plan["generated"]["panels.json"])
            require(len(panels) == 2 and digest(panels[1]) == child.get("interventions"),
                    "changed refinement intervention panel")
    else:
        child = read(root, "maps")["source"]
        require(child.get("source") == summary["source"] and ("binding" in summary) == ("binding" in names) and
                digest(child.get("binding")) == digest(summary.get("binding")), "changed CAP parent")
    require(set(child) == names and child["commit"] == row["build"], "wrong derivation fields")
    return child


def link(stages):
    """Validate all additional signatures before deriving a common identity. Input order is arbitrary."""
    for row in stages:
        kind = row["stage"]
        if kind not in WRITERS:
            continue
        original = row["issued_source"]
        parents = [p for p in stages if p["stage"] == "derived" and p["build"] == row["build"] and
                   p["status"] == original["source"]]
        if not parents:
            # Standalone indexes can describe a trial, but cannot certify its input or release it.
            continue
        require(len(parents) == 1, "ambiguous SDK origin")
        parent, = parents
        expected = dict(parent["derivation"])
        require(set(expected) == CORE and parent["end"] < row["start"], "wrong SDK chronology")
        if "binding" in original:
            from scripts.v22_reader_receipts import source_binding

            old, new = Path(parent["root"]), Path(row["root"])
            require(not any(p.is_symlink() for p in old.rglob("*")), "linked SDK artifact")
            binding = source_binding(old, new, kind)
            require(binding["closed"] == parent["status"] and binding["producer"] == parent["manifest"] and
                    binding["consumer"] == row["manifest"], "changed SDK producer or consumer")
            expected["binding"] = binding
        if "interventions" in original:
            expected["interventions"] = parent["interventions"]
        require(digest(original) == digest(expected), "wrong derived source, signature or interventions")
        row["derivation"] = dict(parent["derivation"])
