"""Independent endpoint projection, joint role use and ordered wire verification."""
from collections import Counter
import json
from pathlib import Path

from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_file, receipt_boundary
from scripts.v21_scoped_claims import digest
from scripts.v22_health import History, require


def projected(effect, evidence):
    """Qualify a single endpoint against the public residual and ambiguity footprint."""
    delta = evidence["public_delta"]
    if "object_boundary" in delta or "levels_completed" in delta:
        return False
    family, ctx = effect["family"], effect["context"]
    footprint = {tuple(cell[:2]) for key in ("before", "after", "changed") for cell in effect[key]}
    residual = {tuple(cell) for cell in evidence["residual"]}

    def near(box, cells):
        x, y, w, h = box
        return any(x-1 <= u <= x+w and y-1 <= v <= y+h for u, v in cells)

    for reason in evidence["alternatives"]:
        if reason == "intermediate_frames_require_separate_interpretation":
            trace = delta.get("response_trace", ())
            if not trace or any(type(r["changed_pixels"]) is not int for r in trace[:evidence["frames"][1]+1]):
                return False
        elif reason == "ambiguous_selection_binding":
            if family == "selection":
                return False
        elif reason == "competing_support_correspondences":
            supports = delta.get("competing_supports")
            if supports is None or any(tuple(c[:2]) in footprint for group in supports for c in group):
                return False
        elif reason == "measurement_visibility_unresolved":
            if family == "measurement":
                if ctx["instance"] in evidence["uncertain_meters"]:
                    return False
            elif family == "count":
                from scripts.v18_numeric_cover import meter_key
                if any(meter_key(b) in evidence["uncertain_meters"] for b in ctx["domain"]["exclusions"]):
                    return False
            elif "unresolved_meter_windows" not in delta or any(
                    near(box, footprint) for box in delta["unresolved_meter_windows"]):
                return False
        elif reason == "shared_scene_transform_or_joint_motion":
            if family == "translation" and "stationary_probe" not in ctx:
                rows = [r for r in delta.get("scene_translation_contrasts", ()) if r["delta"] == effect["values"]]
                if not rows or any(r["witness"] is None for r in rows):
                    return False
        else:
            return False
    if not evidence["complete"] and not evidence["alternatives"]:
        return False
    if not residual:
        return True
    if family == "measurement":
        box = ctx["binding"]["face"]["box"]
        return not near([box[k] for k in ("x", "y", "width", "height")], residual)
    return family != "count" and footprint.isdisjoint(residual)


def query(effect):
    family, ctx = effect["family"], effect["context"]
    key = None
    if family == "measurement":
        key = ctx["instance"]
    elif family == "count":
        from scripts.v19_count_demand_audit import count_channel
        domain = ctx["domain"]
        key = count_channel(ctx["prototype"], domain["exclusions"], domain["include_displays"]).removeprefix("count-")
    return digest([family, key, effect["before"], effect["after"], effect["values"]])


def pure_schedule(graph):
    """Recompute earliest layers for verified, write-free role occurrences."""
    layers = []
    for w in graph["wires"]:
        require(w["kind"] in ("read", "literal", "call") and
                all(type(i) is int and 1 <= i <= len(layers) for i in w["args"]), "non-pure or cyclic role program")
        layers.append(1+max((layers[i-1] for i in w["args"]), default=0))
    order = sorted(range(len(layers)), key=layers.__getitem__)
    return len(layers), sum(i != node for i, node in enumerate(order))


def reading(event, evidence, attempts, bindings, failures):
    # One outcome per source event, even if a later job tries a prior interpretation again.
    ref = event["event_id"]
    status = [label for _, label in attempts]
    active = {"compiled", "compiled_with_unresolved_interpretation", "unresolved_effect_interfaces"}
    inactive = {"unresolved_effect_queries", "ambiguous_scene_transform", "unresolved", "no_supported_effect"}
    require(all(label in active | inactive for label in status), "unknown role disposition")
    eligible = None
    if "effects" in evidence:
        require((ref, event["before_ref"], event["action"]) ==
                (evidence["event_ref"], evidence["before_ref"], evidence["action"]), "foreign role receipt")
        eligible = [i for i, row in enumerate(evidence["effects"], 1) if projected(row, evidence)]
        require(all((label in active) == bool(eligible) for label in status), "missing or ineligible role opportunity")
        if bindings:
            selected = [evidence["effects"][i-1] for i in eligible]
            keep = set(eligible)
            missing = [query(e) for i, e in enumerate(evidence["effects"], 1) if i not in keep]
            for b in bindings:
                require(digest(b["effects"]) == digest(selected) and b["qualified_queries"] == list(map(query, selected))
                        and b["omitted_queries"] == missing, "changed role occurrences, order or omissions")
    proofs = [b["open_program"] for b in bindings]
    # Scheduling can move independent operations. The original occurrence
    # count, the sharing pattern and the ordered outputs stay fixed.
    wires = [w for w in proofs[0]["graph"]["wires"] if w["kind"] == "read"] if proofs else []
    inputs = proofs[0]["inputs"] if proofs else 0
    occurrences, reordered = pure_schedule(proofs[0]["graph"]) if proofs else (0, 0)
    require(all(p["inputs"] == inputs for p in proofs), "divergent repeated role sharing")
    status = ("verified" if proofs else "unresolved" if failures else "pending" if eligible else
              "ineligible" if eligible is not None else "unknown")
    return dict(event=ref, before=event["before_ref"], action=event["action"], status=status,
                receipt=event.get("response_blob"), command=event.get("command_ref"), attempts=[list(item) for item in attempts],
                eligible=eligible, attempted=bool(bindings or failures), unused=failures,
                consumed=bool(proofs), outputs=len(wires)//2, reads=len(wires), inputs=inputs,
                repeated_reads=len(wires)-inputs, wire_occurrences=occurrences, wire_reordered=reordered,
                results=[p["result"] for p in proofs])


def verify_members(evidence, prior, response):
    frames = (prior["frame"], response["frame"])
    require(evidence["frames"] == [len(f)-1 for f in frames], "wrong role endpoint phases")
    pixels = 0
    for i, effect in enumerate(evidence["effects"], 1):
        for phase, sequence in zip(("before", "after"), frames, strict=True):
            frame = sequence[-1]
            for group in (effect[phase], *effect["context"].get(phase+"_members", ())):
                for x, y, color in group:
                    require(all(type(v) is int for v in (x, y, color)) and 0 <= y < len(frame)
                            and 0 <= x < len(frame[y]) and frame[y][x] == color,
                            f"wrong role {i} {phase} member at ({x},{y})")
                    pixels += 1
    return pixels


class RoleHandoffReview:
    """Use the receipt audit's frame stream. Never feed the result back as an observation."""
    def __init__(self, public, width, session):
        from scripts.v21_open_programs import RoleProgramAudit

        require(type(width) is int and width > 0, "bad role monitoring width")
        require(session.get("role_resolution_version") == 1, "missing role observations")
        self.source = RoleProgramAudit(public, session, True, verify_inputs=True)
        self.width = width
        self.rows, self.segments = [], []
        self.totals = Counter(opportunities=0, pending=0, attempted=0, unresolved=0, consumed=0,
                              outputs=0, reads=0, inputs=0, repeated_reads=0, member_pixels=0,
                              wire_occurrences=0, wire_reordered=0)
        self.last = self.monitor = None

    def observe(self, event, check, prior, response, *, isolated=False):
        ref = event["event_id"]
        require(event["completion"] == "confirmed", "unconfirmed role source")
        before, self.last = self.last, ref
        if event["action"]["id"] == 0:
            self.monitor = None
            return None
        require(before and before == event["before_ref"], "detached role predecessor")
        boundary = receipt_boundary(event, prior, response)
        split = isolated or boundary != "continuous" or event["action"]["id"] == 7
        if split:
            self.monitor = None
        try:
            pixels = verify_members(check["evidence"], prior, response)
            row = self.source.observe(event, check)
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise ValueError(f"role handoff {ref}: {exc}") from exc
        require(row["eligible"] is not None, "unverified role opportunity")
        step = len(self.rows)+1
        row.update(step=step, boundary=boundary, member_pixels=pixels)
        if row["eligible"]:
            self.totals["opportunities"] += 1
            if self.monitor is None:
                self.monitor = History(self.width), History(self.width)
                self.segments.append(dict(start=step))
            self.segments[-1]["attempts"] = self.monitor[0].update(step, row["attempted"])
            if row["attempted"]:
                self.totals["attempted"] += 1
                self.totals["unresolved"] += int(not row["consumed"])
                # An unresolved join affects availability. It is not a wrong forecast.
                self.segments[-1]["availability"] = self.monitor[1].update(step, row["consumed"])
            else:
                self.totals["pending"] += 1
        self.totals.update(member_pixels=pixels, consumed=int(row["consumed"]), outputs=row["outputs"],
                           reads=row["reads"], inputs=row["inputs"], repeated_reads=row["repeated_reads"],
                           wire_occurrences=row["wire_occurrences"], wire_reordered=row["wire_reordered"])
        self.rows.append(row)
        if split:
            self.monitor = None
        return row

    def finish(self):
        return dict(version=1, totals=dict(self.totals, actions=len(self.rows)), rows=self.rows,
                    segments=self.segments, verification=self.source.report())


def read_handoffs(public, width=5):
    """Audit one completed public directory. No writes, decisions or predictions."""
    root = Path(public)

    def load(name):
        return json.loads(read_public_file(root, name)[0])

    review = RoleHandoffReview(root, width, load("learning/session.json"))
    prior = None
    for path in ordered_event_paths(root):
        event = load(path.relative_to(root))
        require(path.stem == event["event_id"], "unconfirmed role source")
        response = json.loads(public_blob(root, event["response_blob"]))
        check = load(Path("checks")/(event["command_ref"]+".json")) if event["action"]["id"] else None
        review.observe(event, check, prior, response, isolated=bool(check and check.get("isolated_probe")))
        prior = response
    return review.finish()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    print(json.dumps(read_handoffs(parser.parse_args().public), sort_keys=True, ensure_ascii=False))
