"""Rebuild ordered role ports and pure relation calls from the original local effects."""
from collections import Counter, defaultdict
import json

from scripts.v14_public_prefix import read_public_file
from scripts.v21_scoped_claims import digest as canonical
from scripts.v22_role_handoffs import reading
from scripts.v21_role_interfaces import check_ports, resolution, role_questions
from tests.bench.v14_computation_process import digest


def require(ok, message):
    if not ok:
        raise ValueError(message)


def reconstruct(binding, event, evidence):
    ref = event["event_id"]
    before = event["before_ref"]
    require((binding["event_ref"], binding["before_ref"], binding["action"]) == (ref, before, event["action"])
            and evidence["event_ref"] == ref and evidence["before_ref"] == before,
            "Substituted bound effect receipt")
    witnesses = binding["binding_witnesses"]
    require(len(witnesses) == 1 and witnesses[0]["event-" + ref] == ref
            and witnesses[0]["action-" + ref] == canonical(event["action"]),
            "Missing unique joint role binding")
    witness = witnesses[0]
    used = Counter(canonical(row) for row in evidence["effects"])
    wires, outputs, ports, aliases, calls, reads, values, roles = [], [], {}, {}, [], [], [], {}
    operation = {"translation": "link", "selection": "selection", "pigment": "pigment",
                 "count": "count_shift", "measurement": "display_shift"}

    def wire(kind, op, sort, args=()):
        wires.append(dict(kind=kind, op=op, sort=sort, args=list(args), reads=list(range(1, len(args)+1))))
        if kind == "call":
            calls.append(op)
        return len(wires)

    for i, (effect, slots, edge, vertices) in enumerate(zip(
            binding["effects"], binding["role_slots"], binding["interfaces"],
            binding["catlab_role_vertices"], strict=True), 1):
        credit = canonical(effect)
        require(used[credit] > 0, "Unwitnessed local role effect")
        used[credit] -= 1
        require(edge["ref"] == f"event-{ref}-effect-{i}", "Changed effect edge")
        require(all(witness[a] != witness[b] for a, b in edge["distinct"]), "Aliased distinct roles")
        family = effect["family"]
        args, data = [], []
        for slot, phase, source, vertex in zip(slots, ("before", "after"), (before, ref), vertices, strict=True):
            name = edge[phase]
            sort = ("Measure" if family == "measurement" else "Role") + phase.title()
            port = dict(index=slot, ref=name, sort=sort, phase=phase, source=source)
            value = canonical(sorted(effect[phase]))
            require(ports.setdefault(slot, port) == port and aliases.setdefault((phase, source, name), slot) == slot
                    and binding["variable_map"][name] == vertex and roles.setdefault(vertex, name) == name
                    and binding["variable_types"][name] == [sort, phase] and witness[name] == value
                    and ["state-" + source, name] in edge["incidence"], "Wrong source, type or sharing on a role port")
            args.append(wire("read", slot, sort))
            data.append(value)
            reads.append(slot)
        name = operation[family]
        numbers = effect["values"]
        literals = [wire("literal", v, "Color" if family == "pigment" else "Integer") for v in numbers]
        if family in ("translation", "selection"):
            require(len(literals) == 2, "Expected two coordinate arguments")
            constructor, sort = ("vec", "Delta") if family == "translation" else ("coord", "Coord")
            args.append(wire("call", constructor, sort, literals))
            data.append(numbers)
        else:
            require(len(literals) == (2 if family == "pigment" else 1), "Incorrect literal arity")
            args.extend(literals)
            data.extend(numbers)
        outputs.append(wire("call", name, "Relation", args))
        values.append(dict(operation=name, arguments=data))
    require(bool(outputs), "No exposed relation outputs")
    graph = dict(version=1, ports=[ports[i] for i in sorted(ports)], wires=wires, outputs=outputs)
    execution = dict(status="value", value=values, failed=None, reads=reads, calls=calls, branches=[])
    return dict(graph=graph, result=digest(execution), inputs=len(ports), calls=len(calls))


def checked_program(binding, event, evidence):
    expected = reconstruct(binding, event, evidence)
    require(digest(expected) == digest(binding.get("open_program")), "Altered effect graph, execution or dependencies")
    return expected


class RoleProgramAudit:
    """Inspect only the jobs of a sealed prefix, using the existing action traversal."""
    def __init__(self, public, session, complete, *, applications=None, verify_inputs=False):
        self.by_event = defaultdict(list)
        self.attempts = defaultdict(list)
        self.inputs = {}
        self.stats = Counter()
        self.questions = defaultdict(list)
        self.rejected = defaultdict(list)
        self.roles = session.get("role_resolution_version", 0)
        self.shared = (session.get("native_action_category") or {}).get("protocol", 0) >= 25
        require(type(self.roles) is int and self.roles in (0, 1), "Unknown role resolution protocol")
        version = session.get("open_program_version", 0)
        require(type(version) is int and version in (0, 1), "Unknown effect graph protocol")
        require(not self.roles or version and session.get("unclaimed_version") in (2, 3, 4, 5, 6, 7, 8, 9),
                "Role experiment outside observation protocol")
        if not complete or version == 0:
            return
        completed = set()
        for filename in sorted((public / "learning").glob("job-*/observations.json")):
            job = json.loads(read_public_file(public, filename.relative_to(public))[0])
            require(job.get("open_program_version") == 1, "Missing role program declaration")
            required = {key for key, disposition in job["dispositions"].items()
                        if disposition in ("compiled", "compiled_with_unresolved_interpretation")}
            actual = {b["event_ref"] for b in job["bindings"].values()}
            require(actual == required and len(actual) == len(job["bindings"]), "Missing relation program")
            for key, binding in job["bindings"].items():
                ref = binding["event_ref"]
                require(key == "effects-" + ref, "Invalid role binding reference")
                self.by_event[ref].append(binding)
            require(job.get("role_resolution_version", 0) == self.roles, "Missing role resolution")
            if self.roles:
                unresolved = {k for k, v in job["dispositions"].items() if v == "unresolved_effect_interfaces"}
                require(unresolved == job["interface_failures"].keys() and
                        job["role_questions"].keys() <= job["dispositions"].keys(),
                        "Lost or detached role uncertainty")
                require(not (unresolved or job["role_questions"]) or job["scope_complete"] is False,
                        "Open role scope declared complete")
                if verify_inputs:
                    require(completed.isdisjoint(job["dispositions"]), "duplicate completed role job")
                    assessment = filename.parent / "assessment.json"
                    if assessment.is_file():
                        result = json.loads(read_public_file(public, assessment.relative_to(public))[0])
                        if result["complete"]:
                            completed.update(job["dispositions"])
                    path = (filename.parent / "batch.json").relative_to(public)
                    inputs = json.loads(read_public_file(public, path)[0])["inputs"]
                    require(len(inputs) == len(job["dispositions"]) and
                            {ref for _, ref, _ in inputs} == job["dispositions"].keys(), "missing role job source")
                    for (before, ref, receipt), evidence in zip(inputs, job["events"], strict=True):
                        row = (before, receipt, canonical(evidence))
                        require(evidence["event_ref"] == ref and self.inputs.setdefault(ref, row) == row,
                                "substituted role source")
                for key, label in job["dispositions"].items():
                    self.attempts[key].append((filename.parent.name, label))
                    self.questions[key].append(job["role_questions"].get(key, []))
                for key, item in job["interface_failures"].items():
                    self.rejected[key].append(item)
            if applications is not None:
                applications.register(filename.parent, job)
            self.stats["jobs"] += 1

    def observe(self, event, check):
        ref = event["event_id"]
        for recorded in self.questions.pop(ref, ()):
            expected = role_questions(check["evidence"], event)
            require(canonical(expected) == canonical(recorded), "Missing or changed role experiment")
            if expected:
                self.stats["role_questions"] += len(expected)
        if ref in self.inputs:
            require(self.inputs.pop(ref) == (event["before_ref"], event["response_blob"], canonical(check["evidence"])),
                    "different role job evidence")
        failures = []
        for item in self.rejected.pop(ref, ()):
            require((item["event"], item["before"], item["action"]) ==
                    (ref, event["before_ref"], event["action"]), "Foreign rejected span")
            result = resolution(item["interfaces"])
            require(result["status"] != "bound" and canonical(result) == canonical(item["result"]),
                    "False role conflict or discarded unique binding")
            self.stats[result["resolution"]] += 1
            failures.append(result["resolution"])
        seen = self.by_event.pop(ref, ())
        for binding in seen:
            if self.roles:
                check_ports(binding, event, check["evidence"], shared=self.shared)
            proof = checked_program(binding, event, check["evidence"])
            outputs = len(proof["graph"]["outputs"])
            self.stats.update(programs=1, outputs=outputs, calls=proof["calls"], inputs=proof["inputs"],
                              shared=outputs*2-proof["inputs"])
        if seen:
            self.stats["distinct_receipts"] += 1
        if self.roles:
            return reading(event, check.get("evidence") or {}, self.attempts.pop(ref, ()), seen, failures)

    def report(self):
        require(not (self.by_event or self.questions or self.rejected or self.attempts or self.inputs),
                "Effect binding refers to an absent receipt")
        return dict(self.stats)
