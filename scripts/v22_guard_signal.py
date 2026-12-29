"""Verify the exact failure, first repair, paid caller and outcome-withholding arms."""
from collections import Counter
import gzip
import json

from scripts.v22_guard_blind import stamp
from scripts.v22_operational import digest, require


def validate_arm(arm, history, step, withheld):
    support = arm["support"]
    require(len(support) == len(set(support)) and not withheld.intersection(support) and
            all(event in history and history[event]["step"] < step for event in support),
            "withdrawn or future training outcome")
    require((arm["value"] is not None) == (arm["status"] == "known") and
            (arm["value"] is None or support), "unsupported substituted answer")


def compare(arms, history, step, old, port):
    validate_arm(arms["with"], history, step, set())
    validate_arm(arms["without"], history, step, {old})
    require(port in [p[:2] for p in arms["with"]["path"]] and
            arms["kept_port"] == (port in [p[:2] for p in arms["without"]["path"]]),
            "unbound read after withholding")


def check_where(actual, history):
    at = history.get(actual["event"])
    require(at and all(actual[k] == at[k] for k in ("step", "before", "command", "seal")),
            "substituted event identity")


def validate_later(row, history):
    check_where(row, history)
    first = row["registration"]
    check_where(first, history)
    initial = first["activation"]
    failure = initial["failure"]
    require(history[failure]["step"] == initial["old_step"] < first["step"] < row["step"] and
            initial["old_seal"] == history[failure]["seal"] and
            row["same_command"] == (row["command"] == first["command"]), "crossed activation or old use")
    variants = {v["program"]: v for v in initial["variants"]}
    require(row["programs"] and set(row["programs"]) <= variants.keys(), "new caller used a different revision")
    v = variants[row["programs"][0]]
    require(v["publication"] is None and failure in v["conflict"] and v["at_issue"] == v["at_use"],
            "earlier revision relabelled as first issue")
    arm = v["at_issue"]
    compare(arm, history, first["step"], failure, v["port"])
    case = row["actual_reader"]
    compare(case, history, row["step"], failure, v["port"])
    validate_arm(row["without_registration"], history, row["step"], {first["event"]})
    validate_arm(row["without_both"], history, row["step"], {first["event"], failure})
    if row["status"] == "boundary":
        require("observed" not in row and "strict" not in row, "credited an unpaid recurrence")
        return None
    value = case["with"]["value"]
    start = arm["with"]["value"]
    once = case["without"]["value"]
    twice = row["without_both"]["value"]
    label = "absent" if once is None else "same" if value == once else "different"
    correct = [k for k, y in zip(initial["sites"], row["observed"], strict=True)
               if k in initial["fixed"] and value == y]
    required = not arm["kept_port"] and arm["without"]["value"] != start
    matched = row["same_command"] and row["same_prior"] and value == start
    strict = bool(required and matched and correct)
    require(label == row["status"] and correct == row["continued"] and strict == row["strict"],
            "changed later use or unsupported correction")
    if not strict:
        return None
    if (arm["without"]["value"] == initial["old"] == twice and once == value and
            row["without_registration"]["value"] == value and
            case["without"]["support"] == [first["event"]]):
        return "restored"
    return "different" if once != value else "other"


def validate_signal(row, trial, part, current, history):
    old = trial["failure"]
    earlier = history.get(row["failure"])
    require(earlier and earlier["event"] == old["event"] and earlier["seal"] == row["old_seal"] == old["seal"]
            and earlier["step"] == row["old_step"] == old["step"] < current["step"] and
            row["old"] == old["value"] and row["role"] == part["id"] and row["kind"] == old["kind"] and
            row["sites"] == part["sites"], "foreign old error or reader")
    old_actual = dict(zip(old["sites"], old["actual"], strict=True))
    failed = [i for i in row["sites"] if old_actual[i] != old["value"]]
    require(row["failed"] == failed, "wrong original failed position")
    generated = [q for q in part["added"] if q["primary"]]
    require(generated and len(generated) == len(row["variants"]), "missing source receipt")
    changed = False
    for variant, read in zip(row["variants"], generated, strict=True):
        require(variant["program"] == read["id"] and variant["conflict"] == read["conflict"] and
                variant["port"] == read["port"] and old["event"] in read["conflict"], "misbound revision")
        when = variant["publication"] or current
        check_where(when, history)
        require(old["step"] < when["step"] <= current["step"] and
                bool(variant["publication"]) == (when["step"] < current["step"]) and
                all(k in history and history[k]["step"] < when["step"] for k in read["conflict"]),
                "misdated publication")
        if "changes" in history[when["event"]] and row["status"] != "boundary":
            require(read["id"] in history[when["event"]]["changes"], "unregistered new reader")
        compare(variant["at_issue"], history, when["step"], row["failure"], read["port"])
        compare(variant["at_use"], history, current["step"], row["failure"], read["port"])
        changed |= bool(variant["publication"] and not variant["at_issue"]["kept_port"])
    if trial["status"] == "boundary":
        require(row["status"] == "boundary" and "observed" not in row, "charged beyond boundary")
        return
    actual = dict(zip(old["sites"], trial["observed"], strict=True))
    current_values = [actual[k] for k in part["sites"]]
    answer = part["value"]
    masked = row["variants"][0]["at_use"]["without"]
    status = "absent" if masked["value"] is None else "same" if masked["value"] == answer else "different"
    fixed = [k for k in failed if actual[k] == answer != old["value"]]
    require(all(v["at_use"]["with"]["value"] == answer and v["at_use"]["without"] == masked
                for v in row["variants"]) and row["observed"] == current_values and row["status"] == status and
            fixed == row["fixed"] and row["strict"] == bool(changed and fixed and status != "same"),
            "unmeasured or substituted feedback effect")


def observe(game, reference, study, *, rows=None, later=None):
    history, activations, examples = {}, {}, {}
    counts = Counter()
    for i, (first, second) in enumerate(zip(reference, study, strict=True), 1):
        issued, diagnoses = json.loads(first), json.loads(second)
        event = issued["event"]
        require(event not in history and i == issued["step"] and
                all(issued.get(k) == diagnoses.get(k) for k in ("event", "before", "step", "command", "seal")),
                "reordered signal payment")
        where = {k: diagnoses.get(k) for k in ("event", "before", "step", "command", "seal")}
        history[event] = where.copy()
        if rows is not None:
            read = rows[i-1].get("generated_reads") or {}
            history[event]["changes"] = {q["id"] for q in read.get("changes", ())}
        if later is not None:
            history[event]["answers"] = {q["id"]: q["paid"].get("correct") for q in issued.get("groups", ())}
        expected = [(trial, part) for trial in issued.get("revisits", ())
                    if trial["overlap"] and None not in trial["predicted"]
                    for part in trial["parts"] if any(p["primary"] for p in part["added"])]
        claims = diagnoses.get("responses", ())
        require(len(expected) == len(claims), "missing a source masking experiment")
        for claim, (trial, part) in zip(claims, expected, strict=True):
            validate_signal(claim, trial, part, where, history)
            if claim["status"] == "boundary":
                continue
            counts["examined"] += 1
            if claim["strict"]:
                counts["strict"] += 1
                counts["fixed"] += len(claim["fixed"])
                name = "signal_"+claim["kind"]+"_"+claim["status"]
                examples.setdefault(name, dict(game=game, **where, comparison=claim))
            if later is not None:
                fresh = [r for r in claim["variants"] if r["publication"] is None]
                if fresh:
                    registration = dict(**where, prior=trial["failure"]["prior"],
                                        activation=dict(claim, variants=fresh))
                    require(all(r["program"] not in activations for r in fresh), "repeated activation")
                    for r in fresh:
                        activations[r["program"]] = registration
    if later is not None:
        seen = set()
        for call in later["history"]:
            grade = validate_later(call, history)
            require(all(activations.get(program) == call["registration"] and program not in seen
                        for program in call["programs"]), "foreign or repeated recipient")
            seen.update(call["programs"])
            if grade is None:
                continue
            init = call["registration"]
            role = init["activation"]
            label = call["actual_reader"]["with"]["value"]
            key = digest([role["sites"], 0, init["prior"], label])
            require(history[call["event"]]["answers"].get(key) == call["observed"].count(label),
                    "later charge outside signed membership")
            counts["later_"+grade] += 1
            counts["later_"+grade+"_members"] += len(call["continued"])
            examples.setdefault("later_"+role["kind"]+"_"+grade, dict(game=game, **call))
        require(sum(v for k, v in counts.items() if k.startswith("later_") and not k.endswith("_members")) ==
                later["counts"].get("strict", 0), "missing strict later charge")
    return dict(actions=len(history), counts=counts, examples=examples)


class SealedSignals:
    """Use external digests for each observer, bound to the matching guard cohort."""
    def __init__(self, root, expected, controls, *, later=None, later_sha256=None):
        self.root = root
        self.controls = controls
        self.expected = expected
        require(expected and stamp(root/"summary.json") == expected, "unsealed training interventions")
        self.study = json.loads((root/"summary.json").read_bytes())
        self.cases = {k: json.loads((root/(k+".json")).read_bytes()) for k in controls.cases}
        require(self.study["cohort"] == controls.expected and self.study["case"] == controls.study["case"]
                and self.study["games"] == list(self.cases) and not self.study["selected"]
                and self.study["commitments"] == digest(list(self.cases.values())), "changed delivery scope")
        self.later = {}
        self.later_sha256 = later_sha256
        require((later is None) == (later_sha256 is None), "later receipts and independent digest required")
        if later is not None:
            require(stamp(later) == later_sha256, "unsealed later comparisons")
            current = json.loads(later.read_bytes())
            require(current["source"] == expected and current["games"].keys() == self.cases.keys(),
                    "different later cohort")
            self.later = current["games"]
        self.results = {}

    def read(self, code, rows=None):
        require(code not in self.results, "repeated intervention")
        original = self.controls.folder/(code+".jsonl.gz")
        path = self.root/original.name
        case = self.cases[code]
        require(case["game"] == code and case["cohort"] == self.controls.expected and
                stamp(original) == case["control"] == self.controls.cases[code]["trace"] and
                stamp(path) == case["trace"], "altered original charge or intervention")
        with gzip.open(original, "rb") as full, gzip.open(path, "rb") as experimental:
            result = observe(code, full, experimental, rows=rows, later=self.later.get(code))
        effects = case["effects"].values()
        require(result["actions"] == case["actions"] and
                all(result["counts"][a] == sum(c.get(b, 0) for c in effects) for a, b in
                    (("examined", "roles"), ("strict", "strict"), ("fixed", "strict_members"))) and
                stamp(original) == case["control"] and stamp(path) == case["trace"],
                "intervention totals disagree")
        self.results[code] = result
        return result

    def finish(self):
        require(self.results.keys() == self.cases.keys() and self.expected == stamp(self.root/"summary.json"),
                "partial intervention review")
        total = Counter()
        for values in self.results.values():
            total.update(values["counts"])
        return dict(summary=self.expected, later=self.later_sha256, counts=total, games=self.results)
