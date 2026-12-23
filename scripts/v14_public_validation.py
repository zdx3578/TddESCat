"""Capture bounded public-game comparisons and grade the full P44 receipt chain."""

import argparse
from collections import Counter, defaultdict
import errno
from fractions import Fraction
from functools import lru_cache
import gzip
import hashlib
from itertools import chain, islice
import json
import math
from pathlib import Path
import re
import subprocess
import statistics
import sys
from tempfile import NamedTemporaryFile
import tomllib

if __name__ == "__main__":
    source = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(source / "python/src"), str(source)]

from scripts.evaluate_public25 import prepare_cases, evaluate_game, official_bundle, sha256_file
from scripts.check_v13_process import audit_case, check_profile, check_command_binding, public_response
from scripts.v14_public_prefix import (
    checked_payment_seal, checked_payment_index, checked_source_epoch, coverage_triples, expand_effect_verdicts, read_public_check, expand_public_decision, joint_composition_path, live_cognitive_progress, public_blob,
    public_decision_matches, read_public_decision_and_prediction, read_public_file, read_public_prediction, tracks_cognitive_closure,
    tracks_source_semantics, indexed_transient_questions, receipt_boundary, continuous_history, temporal_input_protocol,
)
from scripts.v14_role_binding import checked_role_bindings, checked_shared_role_control, role_outcome
from scripts.v18_object_stability import (
    check_stability_dispatch, checked_stability, stability_contract, stability_outcomes, training_refs,
)
from scripts.v14_click_binding import checked_click_binding
from scripts.v14_effect_control_evidence import EffectControlEvidence
from scripts.v14_effect_alternatives import (
    alternate_validation, effect_basis_witnesses, frozen_effect_alternatives, frozen_effect_primary, joint_effect_proof,
    outside_confirmation_sources, surviving_effect_basis, confirmation_groups, record_confirmation_group, source_group,
)
from tests.bench.check_public25 import source_manifest
from tests.bench.v14_computation_process import response_context
from tddesc_tools.public_run import compute_paths
from tddesc_tools.isolation import NativeAccessUnavailable, validate_public_access
from tddesc_tools.suite import learning_build_identity
from tests.bench.check_real_public import frozen_public_experiment, public_scorecard_win
from tests.bench.measurement_audit import original_play_counts
from tddesc_tools.run import STATUS_EXIT, aggregate_status, read_task, runtime_paths, worktree_digest, write_json
from tddesc_tools.storage import record_disk_usage


def diagnostic_report_path(directory):
    plain = directory / "diagnostic.json"
    compressed = directory / "diagnostic.json.gz"
    return compressed if not plain.is_file() and compressed.is_file() else plain


def read_diagnostic_report(directory):
    report = diagnostic_report_path(directory)
    if report.suffix == ".gz":
        with gzip.open(report,"rt",encoding="utf-8") as stream:
            return json.load(stream)
    return json.loads(report.read_bytes())


def diagnostic_chunks(report):
    """Keep JSON whitespace and ordering exact without a second report-sized string."""
    tokens = chain(json.JSONEncoder(ensure_ascii=False, indent=2).iterencode(report), ("\n",))
    while text := "".join(islice(tokens, 8192)):
        yield text.encode("utf-8")


def publish_diagnostic(path, chunks):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent, prefix=".diagnostic-", delete=False) as stream:
            temporary = Path(stream.name)
            if path.suffix == ".gz":
                with gzip.GzipFile(filename="", fileobj=stream, mode="wb", compresslevel=3, mtime=0) as zipped:
                    zipped.writelines(chunks)
            else:
                stream.writelines(chunks)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_diagnostic_report(directory, report):
    chunks = diagnostic_chunks(report)
    sample = bytearray()
    for block in chunks:
        sample.extend(block)
        if len(sample) >= 1024 * 1024:
            break
    # The launch creates a fresh evidence directory. Preserve an existing
    # report's filename on replacement so the normal reader sees the new copy.
    plain, archive = directory / "diagnostic.json", directory / "diagnostic.json.gz"
    if not plain.exists() and (archive.exists() or
            (len(sample) >= 1024 * 1024 and len(gzip.compress(sample, compresslevel=3)) < len(sample))):
        publish_diagnostic(archive, chain((sample,), chunks))
        return
    try:
        publish_diagnostic(plain, chain((sample,), chunks))
    except OSError as exc:
        if exc.errno not in (errno.ENOSPC, errno.EDQUOT) or plain.exists():
            raise
        publish_diagnostic(archive, diagnostic_chunks(report))


def diagnostic(root, args):
    suite = read_task(root / "config/acceptance/arc_public25.toml")
    if args.game not in suite["game_ids"] or args.budget < 1:
        raise ValueError("Unknown game or invalid action budget")
    out = args.output.resolve()
    target = getattr(args, "v19_report", None)
    if target is not None and (target.resolve().is_relative_to(out) or target.exists()):
        raise ValueError("Choose a new V19 report path outside the original capture")
    out.mkdir(parents=True, exist_ok=False)
    with record_disk_usage(out):
        return run_diagnostic(root, args, suite, out)


def preflight_diagnostic(out, identity, template):
    """Reopen the exact launch identity with the terminal verifier before evaluating."""
    from scripts.v18_public_pair import attempt_profile, installed_source, official_pin

    snapshot = json.loads(read_public_file(out, "identity.json")[0])
    game, limit = identity["game"], identity["ordinary_action_budget"]
    case = out / game
    source = identity["official_source"]
    expected = installed_source(dict(official_pin(), toolkit=source["toolkit"], engine=source["engine"]), game)
    if (snapshot != identity or source != expected or snapshot["solver_sources"] != snapshot["launch_build"]["source_sha256"]
            or sha256_file(template) != snapshot["agent_template"]
            or attempt_profile(case, case, game, limit, limit) != snapshot["case_sha256"]
            or not same_public_projection(template, case, game, ordinary_cap=limit,
                                          diagnostic_overrides=snapshot.get("diagnostic_overrides"))):
        raise ValueError("Original launch identity, official source or effective configuration changed before dispatch")


def run_diagnostic(root, args, suite, out):
    from scripts.v18_public_pair import bounded_origin, installed_source

    runtime = runtime_paths(root)
    template = args.agent.resolve()
    bundle = args.bundle.resolve()
    official = source_manifest(bundle / "offline_public_games_manifest.json", bundle / "environment_files", suite["game_ids"])
    paths = compute_paths(template, tomllib.loads(template.read_text()))
    build = learning_build_identity(root, runtime, compute_paths=paths)
    identity = {"git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
                "solver_sources": build["source_sha256"], "launch_build": build,
                "official_source": installed_source(official, args.game),
                "agent_template": hashlib.sha256(template.read_bytes()).hexdigest(),
                "game": args.game, "ordinary_action_budget": args.budget, "scope": "development"}
    prepare_cases(out, [args.game], template, suite, bundle)
    case = out / args.game
    cfg = case / "agent.toml"
    lines = cfg.read_text().splitlines()
    options = [i for i, line in enumerate(lines) if line.startswith("max_ordinary_actions = ")]
    if options:
        assert len(options) == 1
        lines[options[0]] = f"max_ordinary_actions = {args.budget}"
    else:
        lines.insert(lines.index("[execution]") + 1, f"max_ordinary_actions = {args.budget}")
    overrides = {}
    scoped = getattr(args, "withdraw_scoped_use", None)
    withdrawal = getattr(args, "withdraw_click_sequence", None)
    motion = getattr(args, "withhold_motion_grant_sequence", None)
    regulation = getattr(args, "withhold_regulation_sequence", None)
    priority = getattr(args, "withhold_motion_priority_sequence", None)
    if priority is not None:
        from scripts.v21_metered_motion import EXCLUSIONS, PRIORITY_MASK
        execution = tomllib.loads(cfg.read_text())["execution"]
        if (any(v is not None for v in (motion, scoped, withdrawal, regulation)) or EXCLUSIONS.intersection(execution)
                or execution.get("frozen_evaluation") or type(priority) is not int or not 0 < priority < 2**63):
            raise ValueError("Motion priority exclusion needs one bounded active intervention")
        overrides[PRIORITY_MASK] = priority
        lines.insert(lines.index("[execution]") + 1, f"{PRIORITY_MASK} = {priority}")
    if regulation is not None:
        from scripts.v21_metered_motion import EXCLUSIONS
        execution = tomllib.loads(cfg.read_text())["execution"]
        if (any(v is not None for v in (motion, scoped, withdrawal)) or EXCLUSIONS.intersection(execution)
                or execution.get("frozen_evaluation") or type(regulation) is not int or not 0 < regulation < 2**63):
            raise ValueError("Regulation exclusion needs one bounded active intervention")
        overrides["withhold_regulation_sequence"] = regulation
        lines.insert(lines.index("[execution]") + 1, f"withhold_regulation_sequence = {regulation}")
    if motion is not None:
        from scripts.v21_metered_motion import EXCLUSIONS, MASK
        execution = tomllib.loads(cfg.read_text())["execution"]
        if (scoped is not None or withdrawal is not None or EXCLUSIONS.intersection(execution)
                or execution.get("frozen_evaluation") or type(motion) is not int or not 0 < motion < 2**63):
            raise ValueError("Motion grant exclusion needs one bounded active intervention")
        overrides[MASK] = motion
        lines.insert(lines.index("[execution]") + 1, f"{MASK} = {motion}")
    if scoped is not None:
        from scripts.v21_scoped_claims import parse_withdrawal
        parse_withdrawal(scoped)
        execution = tomllib.loads(cfg.read_text())["execution"]
        from scripts.v21_metered_motion import EXCLUSIONS
        if withdrawal is not None or EXCLUSIONS.intersection(execution) or execution.get("frozen_evaluation"):
            raise ValueError("Require exactly one intervention in an active diagnostic")
        overrides["withdraw_scoped_use"] = scoped
        lines.insert(lines.index("[execution]") + 1, f"withdraw_scoped_use = {json.dumps(scoped)}")
    if withdrawal is not None:
        execution = tomllib.loads(cfg.read_text())["execution"]
        if (type(withdrawal) is not int or not 0 < withdrawal < 2**63
                or "withdraw_click_sequence" in execution or execution.get("frozen_evaluation")):
            raise ValueError("Withdrawal requires an explicit positive sequence in an active diagnostic")
        overrides["withdraw_click_sequence"] = withdrawal
        lines.insert(lines.index("[execution]") + 1, f"withdraw_click_sequence = {withdrawal}")
    if getattr(args, "measure_origin_prices", False):
        execution = tomllib.loads(cfg.read_text())["execution"]
        if "measure_origin_prices" in execution or execution.get("frozen_evaluation"):
            raise ValueError("Pricing requires an active comparison with no previous pricing override")
        overrides["measure_origin_prices"] = True
        lines.insert(lines.index("[execution]") + 1, "measure_origin_prices = true")
    if getattr(args, "julia_trace_compile", False):
        if "julia_trace_compile" in tomllib.loads(cfg.read_text())["execution"]:
            raise ValueError("Compiler tracing already specified by the agent")
        overrides["julia_trace_compile"] = True
        lines.insert(lines.index("[execution]") + 1, "julia_trace_compile = true")
    level = getattr(args, "julia_opt_level", None)
    if level is not None:
        if "julia_opt_level" in tomllib.loads(cfg.read_text())["execution"]:
            raise ValueError("Julia optimization already specified by the agent")
        overrides["julia_opt_level"] = level
        lines.insert(lines.index("[execution]") + 1, f"julia_opt_level = {level}")
    if overrides:
        identity["diagnostic_overrides"] = overrides
    cfg.write_text("\n".join(lines) + "\n")
    identity["case_sha256"] = sha256_file(cfg)
    write_json(out / "identity.json", identity)
    preflight_diagnostic(out, identity, template)
    try:
        result = evaluate_game(case, args.game, runtime)
    except Exception as exc:
        # Preserve the exception and whatever the supervisor actually published.
        # Never infer zero charges or a completed launch from a failed evaluation.
        try:
            write_diagnostic_report(out, dict(environment_run=None, budget_completed_or_won=False,
                independent_verification=None, P44="single-game diagnostic",
                v18_origin=dict(status="unverified", stage="evaluate_game",
                                error=type(exc).__name__, detail=str(exc))))
        except OSError as error:
            exc.add_note(f"Could not persist diagnostic failure: {error}")
        raise
    public = case / result.get("selected_attempt", "") / "public"
    try:
        actual = (audit_game(public, args.game, measure_costs=result.get("verified") is True)
                  if (public / "events").is_dir() else {"error": "no_confirmed_trace"})
    except (OSError, KeyError, IndexError, AssertionError, RuntimeError, TypeError, ValueError) as exc:
        actual = {"error": type(exc).__name__, "detail": str(exc)}
    try:
        ending = learning_build_identity(root, runtime, compute_paths=paths)
        source_at_end = ending["source_sha256"]
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        # Keep the original capture even when the closing build cannot be sealed.
        ending = None
        source_at_end = worktree_digest(root, sources_only=True)
    actions = actual.get("ordinary_actions", 0)
    report = dict(environment_run=result, independent_verification=actual, solver_sources_at_end=source_at_end,
                  ending_build=ending, P44="single-game diagnostic", v18_origin=dict(status="no_checked_actions"))
    if "error" in actual:
        report["v18_origin"] = dict(status="unverified", stage="audit_game", **actual)
    if actions:
        try:
            report["effective_template_match"] = (sha256_file(template) == identity["agent_template"]
                and same_public_projection(template, public, args.game, ordinary_cap=result["budget_ordinary_actions"],
                                           diagnostic_overrides=overrides))
            report["v18_origin"] = bounded_origin(out, identity, report, actual)
        except (OSError, KeyError, AssertionError, RuntimeError, TypeError, ValueError) as exc:
            report["v18_origin"] = dict(status="unverified", error=type(exc).__name__, detail=str(exc))
    origin = report["v18_origin"]
    finished = origin["status"] == "verified_bounded_launch" and origin["attempt_completed_or_won"]
    report["budget_completed_or_won"] = finished
    write_diagnostic_report(out, report)
    if finished and getattr(args, "v19_report", None) is not None:
        capture = summarize_capture(out, identity, report, public, actual)
        del report, actual
        publish_v19_report(capture, args.v19_report)
    return 0 if finished else 1


def selected_public_supports(frame, point, previous):
    """Separate two simultaneously visible instances even after a history change."""
    cells={(x,y) for y,row in enumerate(frame) for x in range(len(row))}
    selected=None
    co_visible=[]
    while cells:
        start=cells.pop()
        color=frame[start[1]][start[0]]
        found={start}
        todo=[start]
        while todo:
            x,y=todo.pop()
            for q in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if q in cells and frame[q[1]][q[0]] == color:
                    cells.remove(q)
                    found.add(q)
                    todo.append(q)
        encoded=bytes([color])+b"".join(bytes(q) for q in sorted(found))
        digest=hashlib.sha256(encoded).hexdigest()
        if digest in previous:
            co_visible.append(digest)
        if point in found:
            selected=digest
    return selected,co_visible


def semantic_digest(value):
    encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(encoded.encode()).hexdigest()


def has_public_component(frame, cells):
    """Check the entire bound monochrome component against public pixels."""
    if not cells:
        return False
    x, y, color = next(iter(cells))
    if not (0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == color):
        return False
    todo, found = [(x, y)], {(x, y, color)}
    while todo:
        x, y = todo.pop()
        for a, b in ((x+1,y), (x-1,y), (x,y+1), (x,y-1)):
            cell = (a,b,color)
            if 0 <= b < len(frame) and 0 <= a < len(frame[b]) and frame[b][a] == color and cell not in found:
                if cell not in cells:
                    return False
                found.add(cell)
                todo.append((a,b))
    return found == cells


class PublicPortReads:
    """One immutable before/after pair. Reuse only geometry, never a reader's judgment."""

    def __init__(self, before, after):
        self.before = before
        self.after = after
        self.supports = {}
        self.requested = self.expanded = self.requested_cells = self.expanded_cells = 0

    def read(self, q, row):
        actual = row.get("raw_value")
        if row.get("observable") is not True or actual is None or q["holds"] is None:
            return None
        family = q["channel"].split("-", 1)[0]
        if family not in ("translation", "pigment") or not isinstance(q["operand"], list):
            return None
        shift = tuple(actual) if family == "translation" else (actual,)
        if (len(shift) != (2 if family == "translation" else 1)
                or any(type(n) is not int for n in shift)
                or any(len(cell) != 3 or type(cell[0]) is not int or type(cell[1]) is not int
                       or type(cell[2]) is not int for cell in q["operand"])):
            raise ValueError("Invalid public component or transformation")
        old = frozenset(map(tuple, q["operand"]))
        self.requested += 1
        self.requested_cells += len(old)
        key = old, family, shift
        result = self.supports.get(key)
        if result is None:
            self.expanded += 1
            self.expanded_cells += len(old)
            if not old or not has_public_component(self.before, old):
                return None
            if family == "translation":
                dx, dy = shift
                new = {(x+dx, y+dy, c) for x, y, c in old}
            else:
                new = {(x, y, actual) for x, y, c in old}
            if not has_public_component(self.after, new) or (new != old and
                    (has_public_component(self.before, new) or has_public_component(self.after, old))):
                return None
            x0, y0 = min(p[0] for p in old), min(p[1] for p in old)
            support = tuple(sorted(old))
            result = support, tuple((x-x0, y-y0, c) for x, y, c in support)
            self.supports[key] = result
        expected = "supported" if ((actual == q["value"]) == q["holds"]) else "refuted"
        if row["status"] in ("supported", "refuted") and row["status"] != expected:
            raise ValueError("Scoped model agreement contradicts the public pixels")
        return {"support": list(result[0]), "template": list(result[1])}


def independently_read_port(q, row, before, after):
    return PublicPortReads(before, after).read(q, row)


def scoped_visual_value(q, event, prior, response, groups, *, aligned=True):
    from tests.bench.v14_numeric_process import shape

    before, after = prior["frame"][-1], response["frame"][-1]
    old = {tuple(cell) for cell in q["operand"]}
    if not has_public_component(before, old):
        raise ValueError("Scoped visual output lost its original before support")
    x0, y0 = min(x for x, _, _ in old), min(y for _, y, _ in old)
    template = tuple(sorted((x-x0, y-y0, c) for x, y, c in old))
    translation = q["expression"]["family"] == "translation"
    if translation and sum(len(cells) == len(old) and shape(color, cells) == template
                           for color, cells in groups(-1)) != 1:
        raise ValueError("Scoped displacement did not bind a unique before support")
    value = None
    if (aligned and q["window"] == "final" and q["phase"] == -1 and receipt_boundary(event, prior, response) == "continuous"
            and len(before) == len(after) and all(len(a) == len(b) for a, b in zip(before, after))):
        last = groups(len(response["frame"])-1)
        if translation:
            matches = [cells for color, cells in last if len(cells) == len(old) and shape(color, cells) == template]
            if len(matches) == 1:
                value = [min(x for x, _ in matches[0])-x0, min(y for _, y in matches[0])-y0]
        else:
            footprint = {(x, y) for x, y, _ in old}
            matches = [color for color, cells in last if cells == footprint]
            if len(matches) == 1:
                value = matches[0]
    return value


def check_scoped_joint_visual(q, row, event, prior, response, groups):
    raw = row.get("raw_value")
    if raw is not None and any(type(v) is not int for v in (raw if isinstance(raw, list) else [raw])):
        raise ValueError("Scoped visual output has a non-integral public coordinate or color")
    reread = row.get("observation_reason") == "original_program_output"
    value = scoped_visual_value(q, event, prior, response, groups, aligned=not reread)
    if reread:
        # The original program reread also has to pass its own public-frame witness check.
        return
    if row.get("observable") is not (value is not None) or raw != value:
        raise ValueError("Scoped visual output disagrees with the independently read original component")


def directly_read_recolor(operand,before,after):
    old={tuple(c) for c in operand}
    if not has_public_component(before,old) or len(before)!=len(after) or any(
            len(a)!=len(b) for a,b in zip(before,after)):
        return None
    x,y,previous=min(old)
    color=after[y][x]
    if color==previous or not has_public_component(after,{(u,v,color) for u,v,_ in old}):
        return None
    changed={(x,y) for y,(a,b) in enumerate(zip(before,after)) for x,(i,j) in enumerate(zip(a,b)) if i!=j}
    return color if changed=={(x,y) for x,y,_ in old} else None


OPEN_ROLE_OUTPUTS = {"unique_before_role_color", "unique_before_role_displacement", "typed_before_rows"}
QUANTITY_OUTPUT_ATOMS = {"count": "before-count-value", "measurement": "before-meter-value"}


def relation_image_signature(signature_id, bindings, output, scalar_heads):
    """Independently derive typed symbols, closure and the full joint row program."""
    sorts = {s: dict(id=s) for s in ("Integer", "Color", "Boolean", "SceneBefore")}
    ops = {}

    def header(columns):
        desc = dict(kind="relation", version="relation-columns-v1", columns=[list(c) for c in columns])
        name = "rel_" + semantic_digest(desc)
        sorts[name] = dict(id=name, descriptor=desc)
        return name

    def operator(inputs, result, descriptor, version="relation-operators-v1"):
        reads = list(range(len(inputs)))
        name = "op_" + semantic_digest(["operator-v1", inputs, result, reads, version, descriptor])
        ops[name] = dict(symbol=name, inputs=inputs, output=result, descriptor=descriptor,
                         semantic_version=version, binder_children=[], read_rule=reads, purity="pure")
        return name

    def scalar(name, inputs, result, *args):
        symbol = operator(inputs, result, dict(kind="PureScalar", operation=name), "relation-scalar-v1")
        return dict(kind="Call", operator=symbol, args=list(args))

    params, types, arguments = [], [], []
    for name, columns in bindings:
        typ = header(columns)
        params.extend(c[0] for c in columns)
        types.append(typ)
        atom = operator(["SceneBefore"], typ, dict(kind="Atom", layout=dict(name=name, phase="before")))
        arguments.append(f"({atom} $0)")
    head, constraint = scalar_heads(lambda i: dict(kind="Param", index=i), scalar)
    layout = dict(version=1, result_role="prediction", parameter_sorts=params, scalar_dependencies=[],
                  head=head, constraint=constraint)
    image = operator(types, header(output), dict(kind="ExpectedRows", layout=layout))
    signature = dict(schema_version=3, signature_id=signature_id, sorts=list(sorts.values()), operators=list(ops.values()))
    return dict(signature=signature, program=f"({image} {' '.join(arguments)})")


def open_role_row_program(kind):
    bindings = [("open-role-pair", [("Integer", "before")] * 4 + [("Color", "before")])]
    if kind not in OPEN_ROLE_OUTPUTS:
        raise ValueError("No before binding for declared open output")
    pigment = kind == "unique_before_role_color"

    def scalar_heads(param, scalar):
        yes = scalar("true", [], "Boolean")
        return ([param(4)] if pigment else [
            scalar("subtract", ["Integer"] * 2, "Integer", param(i+2), param(i)) for i in (0, 1)
        ]), yes

    columns = [("Color", "after")] if pigment else [("Integer", "after")] * 2
    return relation_image_signature("bound-role-image-v1", bindings, columns, scalar_heads)["program"]


def support_row_image(operation):
    if operation[0] not in ("copy", "lookup", "joint_lookup"):
        raise ValueError("Unsupported support row image")
    offsets, _ = support_operation_reads(operation)
    width = len(offsets)
    bindings = [("support-pixels", [("Integer", "before")] * 2 + [("Color", "before")] * width)]
    copy_color = operation[0] == "copy"
    if not copy_color:
        bindings.append(("color-cases", [("Color", "timeless")] * (width + 1)))

    def scalar_heads(param, scalar):
        if copy_color:
            color, constraint = param(2), scalar("true", [], "Boolean")
        else:
            matches = [scalar("equal", ["Color"] * 2, "Boolean", param(i+2), param(i+2+width))
                       for i in range(width)]
            constraint = matches[0]
            for match in matches[1:]:
                constraint = scalar("and", ["Boolean"] * 2, "Boolean", constraint, match)
            color = param(2 + 2 * width)
        return [param(0), param(1), color], constraint

    return relation_image_signature("support-image-v1", bindings, [("Integer", "after")] * 2 + [("Color", "after")],
                                    scalar_heads)


def open_effect_registry(expression, cache):
    from tests.bench.v16_relation_evidence import guard_registry

    entry = expression["definition"]
    packet = {"signature": expression["signature"], "definition_library": expression["library"]}
    key = ("row_registry", semantic_digest(packet), entry["stable_id"])
    if key not in cache:
        cache[key] = guard_registry(packet, entry)
    return cache[key]


def quantity_operand(scope, frame, groups):
    from tests.bench.v14_numeric_process import scoped_read

    value, members = scoped_read(scope, frame, groups)
    if scope["family"] == "measurement":
        return dict(instance=scope["instance"], value=value), members
    return dict(instance=scope["instance"], count=value,
                support=sorted([x, y, frame[y][x]] for cells in members for x, y in cells)), members


def role_pair_order(row):
    x, y, other_x, other_y, _ = row
    return ((other_x > x) - (other_x < x), (other_y > y) - (other_y < y))


def typed_before_value(expression, tables, cache, *, inspect_empty=False):
    from tests.bench.v16_relation_evidence import guard_operand_rows, term_text

    entry = expression["definition"]
    ops, defs = open_effect_registry(expression, cache)
    body = defs[entry["stable_id"]]["body"]
    if term_text(body, ["$0"]) != expression["row_program"]:
        raise ValueError("Typed prediction differs from its published row program")
    tables = dict(tables)
    if cache.get("previous_action") is not None:
        tables["before-public-action"] = {(cache["previous_action"],)}
    used = {op["descriptor"]["layout"]["name"] for op in expression["signature"]["operators"]
            if op.get("descriptor", {}).get("kind") == "Atom"}
    if "before-role-order" in used:
        pairs = tables.get("open-role-pair", ())
        if len(pairs) != 1:
            raise ValueError("Relative role order requires the original unique before pair")
        tables["before-role-order"] = {role_pair_order(next(iter(pairs)))}
    if used != set(expression.get("input_atoms", used)) or used - tables.keys():
        raise ValueError("Typed prediction used an unavailable before-action interface")
    cache["selected_relation_tables"] = tables
    rows = guard_operand_rows(body, [None], ops, defs, tables)
    if inspect_empty:
        def parameter_columns(node):
            if node["kind"] == "Param":
                yield node["index"]
            for argument in node.get("args", ()):
                yield from parameter_columns(argument)

        spec = ops[body["operator"]]["descriptor"]
        if rows or spec["kind"] != "ExpectedRows":
            raise ValueError("Observed output class was already covered")
        columns = sorted(set(parameter_columns(spec["layout"]["constraint"])))
        operands = [guard_operand_rows(arg, [None], ops, defs, tables) for arg in body["args"]]
        if not columns or any(len(arg) != 1 for arg in operands):
            raise ValueError("Output observation did not have complete before bindings")
        values = [value for arg in operands for value in next(iter(arg))]
        return dict(columns=columns, values=[values[i] for i in columns])
    if len(rows) != 1:
        raise ValueError("The selected action lacks a unique bound typed output")
    row = rows.pop()
    family = expression["family"]
    if family == "pigment" and len(row) == 1 and 0 <= row[0] <= 15:
        return row[0]
    if family == "translation" and len(row) == 2:
        return list(row)
    if family in QUANTITY_OUTPUT_ATOMS and len(row) == 1 and type(row[0]) is int and row[0] >= 0:
        return row[0]
    raise ValueError("Typed output differs from its public port")


def read_open_effect_value(expression,operand,before,cache,*,numeric_scope=None,inspect_empty=False):
    from tests.bench.v14_numeric_process import components

    if expression.get("kind") not in OPEN_ROLE_OUTPUTS:
        raise ValueError("Unsupported declared open output expression")
    typed = expression["kind"] == "typed_before_rows"
    family = expression.get("family")
    if typed and family in QUANTITY_OUTPUT_ATOMS:
        if (not numeric_scope or numeric_scope["family"] != family or
                expression["selectors"] or expression.get("role_layout") is not None):
            raise ValueError("Typed quantity lacks its original numeric observation scope")
        if "groups" not in cache:
            cache["groups"] = components(before)
        bound, _ = quantity_operand(numeric_scope, before, cache["groups"])
        value = bound["count"] if family == "count" else bound["value"]
        if value is None or numeric_scope["before"] != value or bound != operand:
            raise ValueError("Typed quantity changed its original before binding")
        predicted = typed_before_value(expression, {QUANTITY_OUTPUT_ATOMS[family]: {(value,)}}, cache,
                                       inspect_empty=inspect_empty)
        if inspect_empty:
            return predicted
        if numeric_scope["capacity"] is not None and predicted > numeric_scope["capacity"]:
            raise ValueError("Typed quantity is outside its frozen capacity")
        return predicted
    if "row_program" in expression and not typed:
        key=("row_program",expression["kind"])
        if key not in cache:
            cache[key]=open_role_row_program(expression["kind"])
        if cache[key]!=expression["row_program"]:
            raise ValueError("Open output differs from its typed before-row program")
    old={tuple(c) for c in operand}
    if not old or not has_public_component(before,old):
        raise ValueError("Open output did not bind its visible input role")
    if "groups" not in cache:
        cache["groups"]=components(before)
    bound=frozenset((x,y) for x,y,_ in old)
    def anchor(cells):
        return min(x for x,_ in cells), min(y for _,y in cells)

    x0,y0=anchor(bound)
    selectors={}
    counts=defaultdict(int)
    chosen_counts=[]
    for color,cells in cache["groups"]:
        x,y=anchor(cells)
        shape=tuple(sorted((p-x,q-y,color) for p,q in cells))
        counts[shape]+=1
    for color,cells in cache["groups"]:
        if cells==bound:
            continue
        x,y=anchor(cells)
        shape=semantic_digest(sorted((p-x,q-y) for p,q in cells))
        value=(x0,y0,x,y,color) if typed else color if expression["kind"]=="unique_before_role_color" else [x-x0,y-y0]
        selectors.setdefault(shape,[]).append((x-x0,y-y0,value,counts[tuple(sorted((p-x,q-y,color) for p,q in cells))]))
    values=[]
    for selector in expression["selectors"]:
        fields=selector.split("/")
        if typed and fields[0]=="partition-role":
            layout=expression.get("role_layout")
            if not layout or selector!="partition-role/"+semantic_digest([layout["template"],layout["members"]]):
                raise ValueError("Typed role differs from its partition witness")
            parents=[]
            for color,cells in cache["groups"]:
                x,y=anchor(cells)
                template=sorted([p-x,q-y,color] for p,q in cells)
                if template==layout["template"]:
                    parents.append((x,y,color,cells))
            if len(parents)!=1:
                raise ValueError("Partition parent is ambiguous or missing")
            x,y,color,cells=parents[0]
            part={(x+dx,y+dy) for dx,dy in layout["members"]}
            if not part or not part.issubset(cells):
                raise ValueError("Partition members do not belong to the bound parent")
            px,py=anchor(part)
            values.append((x0,y0,px,py,color))
            chosen_counts.append((px,py,counts[tuple(sorted((p-px,q-py,color) for p,q in part))]))
            continue
        if (len(fields) not in (1,2,4) or len(fields)>1 and fields[0]!="nearest" or
                len(fields)==4 and any(d not in ("-1","0","1") for d in fields[1:3])):
            raise ValueError("Unsupported open output role selector")
        candidates=selectors.get(fields[-1],[])
        if len(fields)==4:
            dx,dy=map(int,fields[1:3])
            candidates=[row for row in candidates if tuple((v>0)-(v<0) for v in row[:2])==(dx,dy)]
        if len(fields)>1 and candidates:
            shortest=min(abs(r[0])+abs(r[1]) for r in candidates)
            candidates=[r for r in candidates if abs(r[0])+abs(r[1])==shortest]
        if len(candidates)!=1:
            raise ValueError("Open output does not follow from the frozen before-frame relation")
        dx,dy,value,count=candidates[0]
        chosen_counts.append((x0+dx,y0+dy,count))
        values.append(value)
    if not values:
        raise ValueError("Open output has no executable input role")
    if typed:
        cache["selected_role_rows"]=list(values)
        cache["selected_count_rows"]=chosen_counts
        return typed_before_value(expression, {"open-role-pair": set(values),
                                               "interface-component-count": set(chosen_counts)}, cache, inspect_empty=inspect_empty)
    if any(v!=values[0] for v in values):
        raise ValueError("Original open-output roles disagree")
    return values[0]


def check_open_effect_value(query,before,cache,*,require_image=False,numeric_scope=None):
    expression=query.get("expression")
    if not isinstance(expression,dict) or expression.get("kind") not in OPEN_ROLE_OUTPUTS:
        if query.get("open_owner") and (expression is not None or query.get("holds") is not None or query.get("value") is not None):
            raise ValueError("Unsupported declared open output expression")
        return
    if require_image and "row_program" not in expression:
        raise ValueError("Open output omitted its frozen before-row program")
    if read_open_effect_value(expression,query["operand"],before,cache,numeric_scope=numeric_scope)!=query["value"]:
        raise ValueError("Open output does not follow from the frozen before-frame relation")

def typed_output_read_scopes(query, prior, cache):
    from tests.bench.v16_relation_evidence import scene_prediction_definition

    expression = query["expression"]
    ops, defs = open_effect_registry(expression, cache)
    root = expression["definition"]["stable_id"]
    body = defs[root]["body"]
    layout = ops.get(body.get("operator"), {}).get("descriptor", {}).get("layout", {})
    declared = tuple(expression.get("before_relations", ()))
    before_relations = ()
    if layout.get("version") == 3 and layout.get("result_role") == "prediction":
        operands = [arg.get("operator") for arg in body["args"]]
        before_relations = tuple(sorted({ref for ref in operands if ref in defs
                                        and not scene_prediction_definition(defs[ref], ops)}))
        if not before_relations:
            raise ValueError("Measured before relation is missing from its original prediction")
    if declared != before_relations:
        raise ValueError("Residual output changed its before definition dependencies")
    key = ("typed_read_plan", root)
    if key not in cache:
        @lru_cache(maxsize=None)
        def definition_reads(ref):
            ancestors, atoms = set(), set()

            def visit(node):
                if node["kind"] != "Call":
                    return
                name = node["operator"]
                if name in defs:
                    inherited, inputs = definition_reads(name)
                    ancestors.update(inherited | {name})
                    atoms.update(inputs)
                else:
                    desc = ops[name].get("descriptor", {})
                    if desc.get("kind") == "Atom":
                        atoms.add(desc["layout"]["name"])
                for arg in node["args"]:
                    visit(arg)

            visit(defs[ref]["body"])
            return ancestors, atoms

        ancestors = definition_reads(root)[0]
        parents = sorted(ref for ref in ancestors
                         if ref in before_relations or scene_prediction_definition(defs[ref], ops))
        cache[key] = [(ref, sorted(definition_reads(ref)[1])) for ref in (root, *parents)]
    frame = prior["frame"][-1]
    domain = [prior["game_id"], prior["levels_completed"], [len(frame), len(frame[0])]]
    tables = cache["selected_relation_tables"]
    operand = query["operand"]
    carrier = [domain, query["action"], operand if isinstance(operand, dict) else sorted(operand)]
    return [dict(definition=ref, scope=semantic_digest([*carrier, [(atom, sorted(tables[atom])) for atom in atoms]]))
            for ref, atoms in cache[key]]


def active_effect_control(evidence):
    return evidence.get("control_validation", evidence) if evidence and evidence["status"] == "supported" else None


def receipt_partition_key(outcome):
    return outcome["frame"], tuple(outcome["shape"]), tuple(outcome["actions"])


def receipt_partition(records, cutoff):
    """Retain the complete pre-cutoff support of each observable class in first-visit order."""
    groups = {}
    for sequence, source, output in records:
        key = receipt_partition_key(output)
        if sequence < cutoff:
            groups.setdefault(key, dict(**output, sources=[]))["sources"].append(source)
        elif key not in groups:
            raise ValueError("A later public outcome invalidated the frozen branch set")
    return list(groups.values())


def verified_receipt_partition(partition, source, history, command, game, context, cutoff, dispatch, receipt, visits,
                               *, frozen_target=None):
    from tests.bench.v14_computation_process import action_key
    from tests.bench.v14_policy_evidence import observable_successor, projected_public_history

    records = []
    for ref in visits.get(context, ()):
        row, response = receipt(ref)
        if row["sequence"] >= dispatch["sequence"] or action_key(row["action"]) != command:
            continue
        before_ref = row["before_ref"]
        _, before = receipt(before_ref)
        if (before["game_id"] != game or observable_successor(before) != source or
                projected_public_history(before_ref, len(history), receipt) != history):
            continue
        outcome = observable_successor(response)
        if (not transition_condition_continuous(row, before, response) or response["state"] != "NOT_FINISHED"
                or outcome["shape"] != source["shape"]):
            raise ValueError("A joint policy omitted an unread or terminal successor")
        if frozen_target is not None and row["sequence"] >= cutoff and outcome == frozen_target:
            raise ValueError("An additional source requires a fresh joint target check")
        records.append((row["sequence"], dict(before=before_ref, event=ref), outcome))
    if len(partition) < 2 or receipt_partition(records, cutoff) != partition:
        raise ValueError("Joint policy changed its original public outcome partition")


def checked_receipt_successor(witness, action, dispatch, receipt, visits, *, live=False, allow_partition=False,
                              exact_target=False):
    """Recompute the matching public frame and legal menu from confirmed transactions."""
    from tests.bench.v14_computation_process import frame_identity
    from tests.bench.v14_policy_evidence import projected_public_history

    source, actual = receipt(witness["source"])
    _, origin = receipt(source["before_ref"])
    before = origin["frame"][-1]
    partition = witness.get("partition")
    if partition is not None:
        if not allow_partition or live or not witness["sources"]:
            raise ValueError("A branch observation cannot substitute for a single successor")
        _, actual = receipt(witness["sources"][0]["event"])
    after = actual["frame"][-1]
    cutoff = witness["cutoff"]
    if (type(cutoff) is not int or not source["sequence"] < cutoff <= dispatch["sequence"]
            or source["action"] != witness["action"] or witness["action"] != action
            or witness["game"] != origin["game_id"] or witness["level"] != origin["levels_completed"]
            or witness["context"] != response_context(origin) or witness["actions"] != sorted(origin["available_actions"])
            or witness["before"] != frame_identity(before)[1] or witness["after"] != frame_identity(after)[1]
            or witness["next_actions"] != sorted(actual["available_actions"])):
        raise ValueError("Receipt successor changed its original public scope")
    if partition is not None:
        from tests.bench.v14_computation_process import action_key
        from tests.bench.v14_policy_evidence import observable_successor

        target = observable_successor(actual)
        verified_receipt_partition(partition, observable_successor(origin), witness["history"], action_key(action),
                                   witness["game"], witness["context"], cutoff, dispatch, receipt, visits,
                                   frozen_target=target if exact_target else None)
        if (dict(**target, sources=witness["sources"]) not in partition or not
                any(ref["event"] == witness["source"] for group in partition for ref in group["sources"])):
            raise ValueError("Joint projection omitted its control source or substituted branch evidence")
        return before, after
    if live:
        prior_ref = dispatch["before_ref"]
        _, prior = receipt(prior_ref)
        if (prior["game_id"] != witness["game"] or response_context(prior) != witness["context"]
                or prior["frame"][-1] != before
                or projected_public_history(prior_ref, len(witness["history"]), receipt) != witness["history"]):
            raise ValueError("Receipt successor does not match the actual dispatch input")
    matches = []
    for ref in visits.get(witness["context"], ()):
        row, response = receipt(ref)
        if row["sequence"] >= dispatch["sequence"] or row["action"] != action:
            continue
        prior_ref = row["before_ref"]
        _, prior = receipt(prior_ref)
        if (prior["game_id"] != witness["game"] or prior["frame"][-1] != before or
                projected_public_history(prior_ref, len(witness["history"]), receipt) != witness["history"]):
            continue
        if (not transition_condition_continuous(row, prior, response) or response["state"] != "NOT_FINISHED"
                or response["frame"][-1] != after or sorted(response["available_actions"]) != witness["next_actions"]):
            raise ValueError("Comparable public receipts disagree on this successor")
        if exact_target or row["sequence"] < cutoff:
            matches.append(dict(before=prior_ref, event=ref))
    if (matches != witness["sources"] or not any(row["event"] == witness["source"] for row in matches)
            or frame_identity(after)[0] != frame_identity(before)[0]):
        raise ValueError("Receipt successor omitted its comparable original evidence")
    return before, after


def checked_projected_sources(decision, event, prior, receipt, *, partition_visits=None, joint_outputs=None,
                              prefix_version=0):
    """Check the projection against the uncompressed ranking and original public transitions."""
    from tests.bench.check_real_public import projection_guarantees
    from tests.bench.v14_computation_process import action_key
    from tests.bench.v14_policy_evidence import projected_state_observed

    ranking = {tuple(action_key(row["action"])): row["projected_sources"] for row in decision["candidates"]}
    proofs = dict(decision["task_arbitration"].get("planning_proofs", {}))
    proofs.update(decision.get("family_proofs", {}))
    for row in decision.get("abstract_query_obligations") or ():
        gap = row["gap"]
        if gap["reason"] == "open_policy_contrast" or (
                gap["reason"] == "common_policy_conflict" and "refinement" in gap["query"]):
            proof = gap["query"]["proof"]
            proofs[semantic_digest(proof)] = proof
    workloads = {}
    for digest, proof in proofs.items():
        if digest != semantic_digest(proof) or "projected_inputs" not in proof:
            raise ValueError("Goal projection lost its frozen candidates")
        work = workloads[digest] = {}
        projection_guarantees(proof, workload=work, prefix_version=prefix_version,
                              remaining=decision["task_arbitration"].get("remaining_actions"))
        from scripts.v18_joint_goal import checked_joint_goal
        checked_joint_goal(proof, event, prior, receipt, partition_visits, joint_outputs)
        inputs = proof["projected_inputs"]
        views = {row["id"]: row for row in inputs["views"]}
        if any(not projected_state_observed(views[state], event["before_ref"], prior, receipt)
               for state in proof["belief"]):
            raise ValueError("Joint policy roots do not match the original prefix")
        original = {tuple(row["action"]): row["candidates"] for row in inputs["bindings"] if row["state"] == 1}
        considered = {tuple(a) for r in proof["enabled"] if r["state"] == 1 for a in r["actions"]}
        if original != {k: v for k, v in ranking.items() if v and k in considered}:
            raise ValueError("Goal projection changed the original effect bindings")
        for row in inputs["bindings"]:
            if row["state"] in proof["belief"] and row["state"] != 1:
                continue  # The factorized roots reference the same witnessed bindings.
            if partition := row.get("partition"):
                if partition_visits is None:
                    raise ValueError("Unexpected successor partition in an earlier session")
                view = views[row["state"]]
                public = {key: view[key] for key in ("frame", "shape", "actions")}
                context = semantic_digest([prior["levels_completed"], view["shape"], view["frame"], view["actions"]])
                verified_receipt_partition(partition, public, view["history"], row["action"], prior["game_id"],
                                           context, event["sequence"], event, receipt, partition_visits)
                targets = {receipt_partition_key(views[e["target"]]) for e in row["edges"]}
                if not row["unresolved"] and targets != {receipt_partition_key(g) for g in partition}:
                    raise ValueError("Projected policy lost a visible receipt class")
            # The census emits one support record per original alternative.
            # Two public outcomes of one rule need not have identical support.
            for edge, support in zip(row["edges"], row["receipts"], strict=True):
                if support["rule"] != edge["rule"]:
                    raise ValueError("Projected edge changed its supporting rule")
                refs = support["reads"]
                witnessed = False
                for ref in refs:
                    sample, after = receipt(ref)
                    if sample["sequence"] >= event["sequence"]:
                        raise ValueError("Goal projection read a future transition")
                    before_ref = sample["before_ref"]
                    if before_ref not in refs or action_key(sample["action"]) != row["action"]:
                        continue
                    _, before = receipt(before_ref)
                    if (sample["completion"] == "confirmed" and before["game_id"] == prior["game_id"]
                            and before["levels_completed"] == prior["levels_completed"]
                            and transition_condition_continuous(sample, before, after) and after["state"] == "NOT_FINISHED"
                            and projected_state_observed(views[row["state"]], before_ref, before, receipt)
                            and projected_state_observed(views[edge["target"]], ref, after, receipt)):
                        witnessed = True
                if not witnessed:
                    raise ValueError("Projected successor has no earlier matching public receipt")
    if workloads:
        return dict(ranked_commands=len(ranking), ranked_rows=len(decision["candidates"]),
                    projected_sources=sum(len(v) for v in ranking.values() if v), proofs=workloads)


def prepared_policy_probes(proof, *, allow_open=False):
    """Rebuild the complete future contrast set on public observation cells."""
    from tests.bench.check_real_public import projection_guarantees

    successor, ranks, missing, stopped = projection_guarantees(proof)
    root = frozenset(proof["belief"])
    if (missing and not allow_open) or stopped or root in ranks:
        return []
    enabled = {r["state"]: set(map(tuple, r["actions"])) for r in proof["enabled"]}
    transitions = {(r["state"], tuple(r["action"])): r["successors"] for r in proof["transitions"]}
    labels = {r["state"]: r["labels"] for r in proof["observations"]}
    pending, seen, probes = [root], {root}, []
    for cell in pending:
        if cell <= set(proof["goal"]):
            continue
        rank = None
        for command in set.intersection(*(enabled[s] for s in cell)):
            branches = successor(cell, command)[0]
            if not branches:
                if allow_open:
                    continue
                return []
            for child in branches.values():
                if child not in seen:
                    pending.append(child)
                    seen.add(child)
            if cell == root or cell in ranks:
                continue
            passing = {o for o, child in branches.items() if child in ranks}
            if not passing or passing == branches.keys():
                continue
            if rank is None:
                route = dict(proof, goal=sorted(cell))
                rank = projection_guarantees(route, prepare_comparison=True)[1].get(root, 0)
            if not rank:
                continue
            cases = [(s, t, labels[t][0]) for s in cell for t in transitions[s, command] if len(labels[t]) == 1]
            probes.extend(dict(state=a, other=b, action=list(command), targets=[x, y], belief=sorted(cell),
                               rank=ranks[branches[left]], preparation_rank=rank)
                          for a, x, left in cases if left in passing for b, y, right in cases if right not in passing)
    return sorted(probes, key=lambda p: (p["preparation_rank"], p["rank"], repr(tuple(p["action"])),
                                         p["state"], p["other"], p["targets"], p["belief"]))


def pending_policy_contrasts(proof):
    """Rank a complete command's public branches while other commands remain open."""
    from tests.bench.check_real_public import projection_guarantees

    successor, ranks, missing, stopped = projection_guarantees(proof)
    root = frozenset(proof["belief"])
    if not root or not missing or stopped or root in ranks or proof["max_work"] is not None:
        return [], []
    enabled = {row["state"]: set(map(tuple, row["actions"])) for row in proof["enabled"]}
    targets = {(row["state"], tuple(row["action"])): row["successors"] for row in proof["transitions"]}
    labels = {row["state"]: row["labels"] for row in proof["observations"]}
    direct = []
    for action in set.intersection(*(enabled[s] for s in root)):
        branches, _ = successor(root, action)
        if not branches:
            continue
        known = {}
        for state in root:
            destinations = targets[state, action]
            if len(destinations) == 1 and len(labels[destinations[0]]) == 1:
                label = labels[destinations[0]][0]
                known[state] = ranks.get(branches[label])
        direct.extend(dict(state=s, other=t, action=list(action), rank=rank, pending=True)
                      for s, rank in known.items() if rank is not None
                      for t, other in known.items() if other is None)
    direct.sort(key=lambda p: (p["rank"], repr(tuple(p["action"])), p["state"], p["other"]))
    return direct, [dict(p, pending=True) for p in prepared_policy_probes(proof, allow_open=True)]


def checked_open_policy_contrast(query):
    direct, prepared = pending_policy_contrasts(query["proof"])
    if (not (direct or prepared) or set(query) != {"proof", "status", "probes", "prepared"}
            or query["status"] != "incomplete"
            or semantic_digest([direct, prepared]) != semantic_digest([query["probes"], query["prepared"]])):
        raise ValueError("Open policy experiment changed its complete command, public branches or uncertainty")


def checked_policy_refinement(query):
    """Re-solve every information cell. Only the original belief is a frozen projection."""
    from tests.bench.check_real_public import projection_guarantees

    proof, ref = query["proof"], query["refinement"]
    roots, columns = sorted(proof["belief"], key=str), ref["columns"]
    if (not roots or len(set(roots)) != len(roots) or ref["version"] != 1 or ref["roots"] != roots
            or any(len(c) != len(roots) or any(v is not None and type(v) is not bool for v in c) for c in columns)):
        raise ValueError("Invalid policy refinement domain")
    successor, ranks, missing, stopped = projection_guarantees(proof)
    if missing or stopped or frozenset(roots) in ranks:
        raise ValueError("Unproved initial policy failure")
    wire = {k: v for k, v in proof.items() if k != "projected_inputs"}
    position = {s: i for i, s in enumerate(roots)}
    readable = [j for j, c in enumerate(columns, 1) if None not in c]
    if ref["readable"] != readable:
        raise ValueError("Unobserved column used as a distinction")

    def restriction(core):
        return [[c[position[s]] for s in core] for c in columns]

    def inspect(group):
        future, ranks, missing, interrupted = projection_guarantees(dict(wire, belief=group))
        rank = ranks.get(frozenset(group))
        return (("solved" if rank is not None else "work_limit" if interrupted else
                 "incomplete" if missing else "conflict"), rank, ranks, future)

    def verify(group, result):
        status, rank, ranks, future = inspect(group)
        if status == "solved":
            if result["status"] != status or result["rank"] != rank:
                raise ValueError("The policy rank of a refined cell changed")
            if rank == 0:
                if result["action"] is not None:
                    raise ValueError("A reached cell claimed a command")
            else:
                branches, _ = future(group, tuple(result["action"]))
                if not branches or any(ranks.get(child, rank) >= rank for child in branches.values()):
                    raise ValueError("Unsolved observable branch in a refined cell")
            return
        core = list(group)
        if status == "conflict":
            for state in group:
                if len(core) == 1:
                    break
                rest = [s for s in core if s != state]
                outcome = inspect(rest)[0]
                if outcome == "conflict":
                    core = rest
                elif outcome != "solved":
                    status = outcome
                    break
        if status != "conflict":
            if result != dict(status=status):
                raise ValueError("Unfinished search used as a distinction")
            return
        if result["core"] != core:
            raise ValueError("Conflict reduction changed its source cell")
        problem = dict(proof=dict(wire, belief=group), conflict=result, columns=restriction(core))
        if group == roots and "future" in query:
            problem["future"] = query["future"]
        checked_policy_conflict(problem)

    selected, clauses, sources = [], [], []
    outcome = None
    for step in ref["rounds"]:
        if outcome is not None or step["selected"] != selected:
            raise ValueError("Invalid refinement progression")
        cells = {}
        for i, state in enumerate(roots):
            cells.setdefault(tuple(columns[j-1][i] for j in selected), []).append(state)
        if len(step["groups"]) != len(cells):
            raise ValueError("Incomplete partition of the original belief")
        failures = []
        for signature, group in zip(sorted(cells), step["groups"], strict=True):
            if group["signature"] != list(signature) or group["members"] != cells[signature]:
                raise ValueError("Refined policy cell changed its evidence")
            result = group["result"]
            verify(group["members"], result)
            if result["status"] == "conflict":
                failures.append(result)
            elif result["status"] != "solved" and outcome is None:
                outcome = result["status"]
        if outcome is not None:
            continue
        if not failures:
            outcome = "separated" if selected else "common_policy"
            continue
        for failure in failures:
            core = failure["core"]
            if core in sources:
                raise ValueError("Repeated policy conflict")
            sources.append(core)
            clauses.append([j for j, c in enumerate(restriction(core), 1) if j in readable and len(set(c)) > 1])
        selected = minimal_distinction_cover(clauses, sources)["selected"]
        if not selected:
            outcome = "unseparated"
    if (not outcome or ref["status"] != outcome or ref["groups"] != ref["rounds"][-1]["groups"]
            or query["conflict"] != ref["rounds"][0]["groups"][0]["result"]
            or query["columns"] != restriction(query["conflict"]["core"])
            or ref["cover"] != minimal_distinction_cover(clauses, sources)):
        raise ValueError("Incorrect refinement stopping condition or deletion witness")
    probes = []
    if outcome == "unseparated":
        enabled = {r["state"]: set(map(tuple, r["actions"])) for r in proof["enabled"]}
        actions = sorted(set.intersection(*(enabled[s] for s in roots)), key=repr)
        cores = [g["result"]["core"] for g in ref["groups"] if g["result"]["status"] == "conflict"]
        for action in actions:
            branches = successor(roots, action)[0]
            if not branches:
                continue
            labels = {s: set(successor([s], action)[0]) for s in roots}
            guaranteed = min(sum(not all(o in labels[s] for s in c) for c in cores) for o in branches)
            probes.extend(dict(state=a, other=b, action=list(action), guaranteed=guaranteed,
                               disjoint=labels[a].isdisjoint(labels[b])) for core in cores for a in core for b in core
                          if len(labels[a]) == 1 and labels[b] - labels[a])
        probes.sort(key=lambda p: (-p["guaranteed"], not p["disjoint"], repr(tuple(p["action"])),
                                   str(p["state"]), str(p["other"])))
    if "control_front" in query:
        from scripts.v20_control import checked_control_front
        checked_control_front(query, successor, ranks)
    if query["probes"] != probes:
        raise ValueError("Distinction experiment lacks complete public alternatives")
    if "prepared" in query:
        prepared = prepared_policy_probes(proof)
        if query.get("future"):
            posteriors = {tuple(row["successors"]) for row in query["future"]}
            prepared.sort(key=lambda p: (p["preparation_rank"], p["rank"], tuple(p["belief"]) not in posteriors))
        if query["prepared"] != prepared:
            raise ValueError("Future distinction changed its reachable scope or continuation ranks")


def checked_policy_conflict(query):
    from tests.bench.check_real_public import projection_guarantees

    if "refinement" in query:
        return checked_policy_refinement(query)
    proof, witness = query["proof"], query["conflict"]
    core = witness["core"]
    if not core or len(set(core)) != len(core) or not set(core) <= set(proof["belief"]):
        raise ValueError("Policy conflict escaped its original root")
    full_successor, ranks, missing, interrupted = projection_guarantees(dict(proof, belief=core))
    if missing or interrupted or frozenset(core) in ranks:
        raise ValueError("A solvable or unfinished policy was reported as a conflict")
    if len(core) == 1:
        if witness["status"] != "needs_operation" or query.get("future", []) != []:
            raise ValueError("A single infeasible state cannot be separated")
        return
    if witness["status"] != "conflict" or len(witness["deletion"]) != len(core):
        raise ValueError("Missing deletion witnesses for a policy conflict")
    frontiers = {}
    if "future" in query:
        enabled = {r["state"]: set(map(tuple, r["actions"])) for r in proof["enabled"]}
        for command in sorted(set.intersection(*(enabled[s] for s in core)), key=repr):
            branches = full_successor(core, command)[0]
            if branches and len(branches) == 1:
                (answer, states), = branches.items()
                if len(states) > 1 and frozenset(states) not in ranks:
                    frontiers[command] = dict(action=list(command), answer=answer, successors=sorted(states), deletion=[])
    for state, row in zip(core, witness["deletion"], strict=True):
        subset = [s for s in core if s != state]
        if row["state"] != state or row["other"] != subset:
            raise ValueError("Different states removed from a policy conflict")
        successor, ranks, _, _ = projection_guarantees(dict(proof, belief=subset))
        if ranks.get(frozenset(subset)) != row["rank"]:
            raise ValueError("A claimed minimal conflict still fails after deletion")
        if row["rank"]:
            future, _ = successor(subset, tuple(row["action"]))
            if not future or any(ranks.get(child, row["rank"]) >= row["rank"] for child in future.values()):
                raise ValueError("Deletion witness does not restore a common policy")
        # Resolve every shared candidate under the forced command, even if
        # its cheapest deletion policy would have picked something else.
        for command in list(frontiers):
            start = frontiers[command]
            child = successor(subset, command)[0][start["answer"]]
            if not row["rank"] or child not in ranks or not child < set(start["successors"]):
                del frontiers[command]
                continue
            start["deletion"].append(dict(state=state, answer=start["answer"], successors=sorted(child), rank=ranks[child]))
    if "future" in query and semantic_digest(query["future"]) != semantic_digest(list(frontiers.values())):
        raise ValueError("Common command lost its future conflict or a restored continuation")
    if any(len(col) != len(core) or any(v is not None and type(v) is not bool for v in col) for col in query["columns"]):
        raise ValueError("Incomplete columns in a policy conflict")
    varying = [i for i, values in enumerate(query["columns"], 1) if None not in values and len(set(values)) > 1]
    if minimal_distinction_cover([varying], [core]) != witness["cover"]:
        raise ValueError("Policy conflict lost its minimal column witnesses")


def checked_comparison_route(proof, route, probe):
    """Tie every reachable preparation scope back to the original closed relation."""
    views = {v["id"]: v for v in proof["projected_inputs"]["views"]}
    bindings = {(b["state"], tuple(b["action"])): b for b in proof["projected_inputs"]["bindings"]}
    effects = {(e["state"], tuple(e["action"])): e for e in proof["transitions"]}
    frozen = {s["id"]: s for s in route["states"]}
    root = route["nodes"][0]
    if (1 in probe["belief"] or route["receipt_transition_contract"] != 3 or root["belief"] != sorted(proof["belief"])
            or root["rank"] < probe["preparation_rank"] or route["target"] != probe["state"]):
        raise ValueError("Prepared comparison changed its root or reachability bound")
    for s, row in frozen.items():
        v = views[s]
        label = semantic_digest({k: v[k] for k in ("frame", "shape", "actions")})
        if row != dict(v, labels=[label], history_version=proof["versions"].get(f"public-history-state-{s}")):
            raise ValueError("A preparation selected a hidden state label or changed a history")
    versions = {}
    for node in route["nodes"]:
        terminal = node["action"] is None
        if terminal and node["belief"] != probe["belief"]:
            raise ValueError("A preparation lost a competing interpretation")
        action = tuple(probe["action"] if terminal else node["action"])
        by_state = {scope["state"]: scope for scope in node["scopes"]}
        expected = []
        for state in node["belief"]:
            effect = effects[state, action]
            reads = {ref: proof["versions"][ref] for ref in effect["reads"]}
            if terminal:
                versions.update(reads)
            else:
                scope = by_state[state]
                answers = {label for s in scope["targets"] for label in frozen[s]["labels"]}
                if (scope["targets"] != sorted(effect["successors"]) or scope["versions"] != reads
                        or answers != {b["label"] for b in node["branches"]}):
                    raise ValueError("Preparation dropped a source, successor or possible answer")
            binding = bindings[state, action]
            for edge in binding["edges"]:
                target = views[edge["target"]]
                refs = {edge["rule"]} | {r for e in binding["receipts"] if e["rule"] == edge["rule"] for r in e["reads"]}
                refs.update(r for r in effect["reads"] if r.startswith("projection-refutation:"))
                expected.append(dict(state=state, rule=edge["rule"], expected=edge["expected"],
                                     versions={r: reads[r] for r in refs},
                                     successor={k: target[k] for k in ("frame", "shape", "actions")}))
        if (node["bindings"] != expected or
                node["candidates"] != [bindings[s, action]["candidates"] for s in node["belief"]]):
            raise ValueError("A comparison omitted an executable binding")
    if route["comparison"] != dict(belief=probe["belief"], action=probe["action"], versions=versions):
        raise ValueError("Prepared comparison lost the endpoint or its dependencies")


def checked_conflict_experiments(decision, obligations, required, *, future_version=0):
    """Tie each offered and dispatched probe to its actual root conflict and retained sources."""
    from tests.bench.v14_computation_process import action_key

    problems = {}
    for row in obligations or ():
        gap = row["gap"]
        partial = gap["reason"] == "open_policy_contrast"
        if not partial and gap["reason"] != "common_policy_conflict":
            continue
        q = gap["query"]
        if not partial and not required and "refinement" not in q:
            continue
        proof = q["proof"]
        if ("future" in q) != bool(future_version and not partial):
            raise ValueError("Common-command witnesses differ from the active conflict contract")
        if partial:
            if required != 3 or gap["state"] != min(proof["belief"]):
                raise ValueError("An open policy experiment requires the correct predecessor and protocol")
        elif ("refinement" not in q or required >= 2 and "prepared" not in q
              or gap["state"] != q["conflict"]["core"][0] or len(row["reads"]) != len(q["refinement"]["columns"])):
            raise ValueError("Policy conflict missing its frozen refinement")
        if ("projected_inputs" not in proof or not set(row["reads"]) <= proof["versions"].keys()):
            raise ValueError("Policy conflict missing its frozen view")
        # Factored roots are copies of the same public input. No learned
        # predicate on that view may distinguish a hidden rule identity.
        roots = set(proof["belief"])
        views = proof["projected_inputs"]["views"]
        if (not partial and any(len(set(c)) != 1 or None in c for c in q["refinement"]["columns"])
                or len({semantic_digest(v["history"]) for v in views if v["id"] in roots}) != 1):
            raise ValueError("Hidden rule read as a public distinction")
        # A union alone would allow copying a convenient root or losing
        # a rival. Each root fixes exactly one edge of one original action.
        bindings = {(b["state"], tuple(b["action"])): b for b in proof["projected_inputs"]["bindings"]}
        transitions = {(r["state"], tuple(r["action"])): r for r in proof["transitions"]}
        original = {a:b for (s,a),b in bindings.items() if s == 1}
        split = [(a, edge) for a, b in sorted(original.items())
                 if transitions[1,a]["complete"] and len(b["edges"]) > 1 for edge in b["edges"]]
        if not split and roots == {1} and q.get("prepared"):
            problems[row["goal"],semantic_digest(q)] = q
            continue
        if len(roots) != len(split) or 1 in roots:
            raise ValueError("Policy conflict altered the root factorization")
        for state, (action, edge) in zip(sorted(roots), split, strict=True):
            for a, b in original.items():
                step = transitions[1,a]
                bound = bindings.get((state, a))
                fixed = a == action
                if (bound is None or bound.get("binding") != (edge["rule"] if fixed else None)
                        or bound["edges"] != ([edge] if fixed else b["edges"])
                        or transitions[state, a] != dict(step, state=state,
                            successors=[edge["target"]] if fixed else step["successors"])):
                    raise ValueError("A conflict root changed a competing command or successor")
        problems[row["goal"],semantic_digest(q)] = q
    candidates = (decision.get("task_arbitration") or {}).get("candidates", ())
    offered = {}
    for p in candidates:
        if "policy_conflict_probe" not in p:
            continue
        marker = dict(p["policy_conflict_probe"])
        key = p["subject"][0],marker.pop("problem")
        q = problems.get(key)
        mark = p.get("projected_distinction") or {}
        command = action_key(p["action"])
        prepared = "targets" in marker
        continuation = mark.get("previous") is not None
        if (p["source"] != "public_goal" or p["control"] or not p["contrast"]
                or p["subject"] != [key[0],"test_control_abstraction",command]
                or prepared != (mark.get("digest") is not None)
                or not continuation and (not q or marker not in (q.get("prepared", ()) if prepared else q["probes"]))
                or prepared and not continuation and (mark["phase"] != "preparation" or mark["node"] != 1)
                or not prepared and (continuation or command != marker["action"] or mark["phase"] != "intervention")
                or p["question"] != semantic_digest(["public_goal",
                    [p["subject"],mark["question"],mark["phase"],mark["digest"],mark["node"]]])):
            raise ValueError("Policy experiment escaped its original conflict or claimed control")
        if not prepared and not continuation and "control_front" in q and not any(
                r["action"] == marker["action"] and r["ordinary"] for r in q["control_front"]):
            raise ValueError("Direct conflict probe has a successor with no remaining path")
        # Continuations are checked against their own earlier confirmed
        # origin by checked_projected_continuations, never a new conflict.
        offered[p["question"]] = p, None if continuation else q
    contracts = [c for c in decision.get("question_contracts", ()) if c.get("policy_conflict_probe")]
    note = decision.get("policy") or {}
    selected = note.get("policy_conflict_probe")
    if selected is None:
        if contracts or any(c["question"] in offered for c in decision.get("question_contracts", ())):
            raise ValueError("Policy experiment lost its service ticket")
    else:
        if len(contracts) != 1 or contracts[0]["question"] not in offered:
            raise ValueError("Policy experiment was not offered and frozen")
        contract = contracts[0]
        p, q = offered[contract["question"]]
        if (selected != p["policy_conflict_probe"] or selected != contract["policy_conflict_probe"]
                or not p["ready"] or note["status"] != "experimental" or note["operation"] != "test_control_abstraction"
                or note["command"] != selected["action"] or p["action"] != decision["action"]
                or note["witness_state"] != selected["state"] or note["competing_state"] != selected["other"]):
            raise ValueError("Experiment changed its command or pair")
    if selected is not None and q is not None:
        proof = q["proof"]
        if "targets" in selected:
            checked_comparison_route(proof, note["preparation"], selected)
        inputs = proof["projected_inputs"]
        views = {row["id"]: row for row in inputs["views"]}
        for i, state in enumerate((selected["state"], selected["other"])):
            row = note["comparisons"][i]
            binding, = (b for b in inputs["bindings"] if b["state"] == state and b["action"] == selected["action"])
            effect, = (e for e in proof["transitions"] if e["state"] == state and e["action"] == selected["action"])
            targets = [selected["targets"][i]] if "targets" in selected else effect["successors"]
            labels = {semantic_digest({k:views[t][k] for k in ("frame","shape","actions")}) for t in targets}
            rules = {b["rule"] for b in binding["edges"] if b["target"] in targets}
            refs = rules | {e for b in binding["receipts"] if b["rule"] in rules for e in b["reads"]}
            refs.update(r for r in effect["reads"] if r.startswith("projection-refutation:"))
            v = views[state]
            if row.get("partition") != (binding.get("partition") if required >= 3 else None):
                raise ValueError("Experiment omitted or changed its original public outcome partition")
            if (required >= 3 or selected.get("pending")) and "targets" not in selected:
                original, = (b for b in inputs["bindings"] if b["state"] == 1 and b["action"] == selected["action"])
                retained = {(b["rule"], b["target"]) for b in binding["edges"]}
                if any(e["rule"] in rules and (e["rule"], e["target"]) not in retained for e in original["edges"]):
                    raise ValueError("A single outcome cannot refute a rule with several visible successors")
            if (not rules or any(b["rule"] in rules and b["target"] not in targets for b in binding["edges"])
                    or row["state"] != state or not row["complete"] or row["reads"] != sorted(refs)
                    or row["versions"] != {r:proof["versions"][r] for r in refs}
                    or labels != {semantic_digest(c) for c in row["successors"]}
                    or row["source_history_version"] != proof["versions"].get(f"public-history-state-{state}")
                    or [row[k] for k in ("before","source_shape","source_actions","history")]
                    != [v[k] for k in ("frame","shape","actions","history")]):
                raise ValueError("Experiment mixed the successors of different hypotheses")
    partials = {k for k, q in problems.items() if q.get("status") == "incomplete"}
    result = dict(problems=len(problems)-len(partials),
                  testable=sum(bool(q["probes"] or q.get("prepared")) for k, q in problems.items() if k not in partials),
                  offered=len(offered), selected=selected is not None)
    if partials or any(p["policy_conflict_probe"].get("pending") for p, _ in offered.values()):
        result.update(open_problems=len(partials), open_selected=bool(selected and selected.get("pending")),
                      open_offered=sum(bool(p["policy_conflict_probe"].get("pending")) for p, _ in offered.values()))
    if problems:
        from scripts.v18_capability_evidence import same_answer_conflict

        witnesses = []
        for (goal, problem), query in problems.items():
            if (goal, problem) in partials:
                continue
            dispatched = selected is not None and selected["problem"] == problem and contract["subject"][0] == goal
            if future_version:
                for witness in query["future"]:
                    target = witness["successors"]
                    focused = bool(dispatched and selected.get("belief") == target)
                    witnesses.append(dict(witness, core=query["conflict"]["core"], problem=problem, goal=goal,
                                          problem_selected=dispatched, selected=focused,
                                          forced_command=focused and action_key(decision["action"]) == witness["action"]))
            elif witness := same_answer_conflict(query):
                witnesses.append(dict(witness, problem=problem, goal=goal, selected=dispatched))
        if witnesses:
            result["same_answer"] = witnesses
    return result


def probe_settlement(phase, outcomes):
    """Keep confirmation of a preparation separate from the test at its destination."""
    if len(outcomes) != 1:
        raise ValueError("Policy experiment requires its unique independent judgment")
    status, reason = next(iter(outcomes.values()))
    if phase == "preparation":
        if reason not in ("experiment_preparation_confirmed", "experiment_preparation_refuted",
                          "experiment_preparation_unread"):
            raise ValueError("A preparation claimed an intervention result")
        return dict(resolved=False, preparation=reason.removeprefix("experiment_preparation_"))
    if phase != "intervention" or reason not in (
            "direct_distinction_observed", "prepared_distinction_observed",
            "direct_distinction_unread", "prepared_distinction_unread"):
        raise ValueError("Unknown policy experiment phase or result")
    return dict(resolved=status == "resolved" and reason.endswith("_observed"))


def checked_future_abstraction(gap, prior):
    """Check the comparison path in the frozen planning model."""
    if gap.get("reason") == "common_policy_conflict":
        return checked_policy_conflict(gap["query"])
    if gap.get("reason") == "open_policy_contrast":
        return checked_open_policy_contrast(gap["query"])
    future = gap["query"].get("future")
    if future is None:
        return
    steps, answer = future["steps"], future["distinction"]
    if not steps or future["qualification"] != "declared_model":
        raise ValueError("Future abstraction lost its declared model")
    states = (steps[0]["left"], steps[0]["right"])
    if states[0] == states[1] or set(states) != {gap["state"], gap["other"]}:
        raise ValueError("Future abstraction changed its paired predecessor")
    reads = set()
    for index, step in enumerate(steps):
        if (step["left"], step["right"]) != states:
            raise ValueError("Future abstraction changed its paired predecessor")
        action = step["action"]
        if (len(action) != 3 or any(type(value) is not int for value in action)
                or not 1 <= action[0] <= 7
                or (not all(0 <= value < 64 for value in action[1:]) if action[0] == 6 else action[1:] != [-1, -1])):
            raise ValueError("Future abstraction lost its full legal command")
        if index == 0 and 1 in states and action[0] not in prior["available_actions"]:
            raise ValueError("Future abstraction starts with a command outside the public menu")
        left, right = step["left_output"], step["right_output"]
        if len(left) != 1 or len(right) != 1 or None in left or None in right:
            raise ValueError("Future abstraction requires one known output per model state")
        if index + 1 < len(steps) and semantic_digest(left) != semantic_digest(right):
            raise ValueError("Future abstraction continued past a known public distinction")
        states = (step["left_successor"], step["right_successor"])
        reads.update(step["left_reads"])
        reads.update(step["right_reads"])
    if (future["reads"] != sorted(reads) or set(future["versions"]) != reads
            or any(version is not None and not isinstance(version, str) for version in future["versions"].values())):
        raise ValueError("Future abstraction changed its scoped dependencies")
    if answer["kind"] == "output":
        if (len(steps) < 2 or answer["label"] != steps[-1]["action"]
                or semantic_digest(answer["left"]) != semantic_digest(left)
                or semantic_digest(answer["right"]) != semantic_digest(right)):
            raise ValueError("Future abstraction changed its terminal public distinction")
    elif answer["kind"] == "query":
        if (type(answer["index"]) is not int or answer["index"] < 1
                or semantic_digest(left) != semantic_digest(right)
                or answer["left"] is None or answer["right"] is None):
            raise ValueError("Future abstraction changed its necessary query")
    else:
        raise ValueError("Unknown future abstraction distinction")
    if semantic_digest(answer["left"]) == semantic_digest(answer["right"]):
        raise ValueError("Future abstraction did not distinguish its two results")


def checked_projected_effect_steps(steps, prediction, event, ledger, decision_at, *, include_head, adopted=(),
                                   receipt_checker=None, declared_reads=None):
    """Recheck the earlier receipt used by each projected control port."""
    reads = set(prediction.get("event_reads", ()) if declared_reads is None else declared_reads)
    scope_fields = ("port", "channel", "definition", "qualification", "semantic_digest")
    partitions = {}
    for index, step in enumerate(steps):
        action = step["action"]
        if isinstance(action, (list, tuple)):
            aid, x, y = action
            action = dict(id=aid, x=x, y=y) if aid == 6 else dict(id=aid)
        ports = {}
        joint_widths = set()
        values = step.get("queries", step.get("expected", {}))
        if not set(step.get("support_reads", ())) <= reads:
            raise ValueError("Policy omitted a projected branch receipt")
        witness = step.get("receipt_successor")
        for proof in step.get("control_proofs", ()):
            held = proof["control_validation"]
            scope = proof["definition"], proof["qualification"]
            current = ledger.get(scope)
            if (not current or current.get("control_validation") != held or active_effect_control(current) != held
                    or held["sequence"] >= event["sequence"] or held["event"] not in reads):
                raise ValueError("Projected control lacks its earlier scoped confirmation")
            source = next((q for q in decision_at(held["event"]).get("effect_declarations", ())
                           if q["query_ref"] == held["query"]), None)
            if (not source or source["semantics"] != "sufficient" or source["holds"] is not True
                    or source["action"] != action or source["value"] != values.get(proof["channel"])
                    or any(proof[k] != source[k] for k in (*scope_fields, "output_reads"))
                    or proof.get("definition_version") != step.get("mechanism", proof["definition_version"])
                    or proof["port"] in ports):
                raise ValueError("Projected control changed the original bound effect")
            for dep in proof["output_reads"] if include_head else proof["output_reads"][1:]:
                refutation = ledger.get((dep["definition"], dep["scope"]))
                if refutation and held["sequence"] < refutation["sequence"]:
                    raise ValueError("Projected control kept a refuted effect binding")
            ports[proof["port"]] = proof
            if witness and (joint := (source.get("expression") or {}).get("joint_output")):
                joint_widths.add(len(joint["widths"]))
        if witness:
            if (receipt_checker is None or not ports or {p["channel"] for p in ports.values()} != set(values)
                    or (joint_widths and (len(joint_widths) != 1 or set(ports) != set(range(1, max(joint_widths)+1))))
                    or any(p["control_validation"]["event"] != witness["source"] for p in ports.values())
                    or not {ref for row in witness["sources"] for ref in row.values()} <= reads
                    or step.get("frame_sha256", witness["after"]) != witness["after"]):
                raise ValueError("Receipt successor lacks its complete qualified reads")
            if (step.get("joint_goal") or {}).get("terminal"):
                receipt_checker(witness, action, exact_target=True)
            else:
                receipt_checker(witness, action)
            if partition := witness.get("partition"):
                if not step.get("belief") or not step.get("next_belief"):
                    raise ValueError("A multi-outcome receipt needs a complete policy node")
                key = (tuple(step["belief"]), tuple(step["action"]))
                signature = [witness[k] for k in ("context", "history", "cutoff", "partition")]
                previous, observed = partitions.setdefault(key, (signature, set()))
                branch = next(g for g in partition if g["sources"] == witness["sources"])
                label = semantic_digest({k: branch[k] for k in ("frame", "shape", "actions")})
                if (previous != signature or step["label"] != label or
                        not {v for g in partition for r in g["sources"] for v in r.values()} <= reads):
                    raise ValueError("A policy changed its shared receipt census or visible branch")
                observed.add(receipt_partition_key(branch))
        if index == 0:
            for used in adopted:
                if "control_validation" in used and any(
                    used[k] != ports.get(used["port"], {}).get(k)
                    for k in (*scope_fields, "definition_version", "control_validation")
                ):
                    raise ValueError("Program projection omitted a selected qualified effect")
    for signature, observed in partitions.values():
        if observed != {receipt_partition_key(g) for g in signature[-1]}:
            raise ValueError("A policy omitted one of its witnessed continuations")


def checked_projected_effect_controls(public, decision, prediction, event, ledger, decision_at, *, include_head,
                                      receipt_checker=None, receipt_goal_outcome=None):
    projection = decision.get("projection") or {}
    if projection.get("status") == "witnessed_receipt" and not projection.get("receipt_successor"):
        raise ValueError("Receipt projection omitted its original successor")
    if witness := projection.get("receipt_successor"):
        from tests.bench.v14_computation_process import frame_identity

        proofs = projection["receipt_control_proofs"]
        declarations = {(q["definition"], q["qualification"]): q for q in decision["effect_declarations"]}
        values = {}
        for proof in proofs:
            q = declarations.get((proof["definition"], proof["qualification"]))
            if (not q or q["action"] != event["action"] or q["holds"] is not True
                    or q["semantics"] != "sufficient" or q["channel"] != proof["channel"]):
                raise ValueError("Receipt projection lacks its frozen typed effect")
            values[q["channel"]] = q["value"]
        step = dict(action=event["action"], mechanism=projection["mechanism"], queries=values,
                    control_proofs=proofs, receipt_successor=witness)
        checked_projected_effect_steps([step], prediction, event, ledger, decision_at, include_head=include_head,
                                       receipt_checker=receipt_checker)
        before, after = receipt_checker(witness, event["action"], live=True)
        writes = [[x, y, old, new] for y, (a, b) in enumerate(zip(before, after, strict=True))
                  for x, (old, new) in enumerate(zip(a, b, strict=True)) if old != new]
        if ((witness["history"] and projection["history"][-len(witness["history"]):] != witness["history"])
                or projection["status"] != "witnessed_receipt"
                or projection["version"] != semantic_digest([projection["contract"], witness])
                or projection["base_sha256"] != projection["projected_sha256"]
                or projection["projected_sha256"] != frame_identity(after)[1]
                or any(projection[k] != writes for k in ("base_writes", "projected_writes"))):
            raise ValueError("Receipt projection differs from the original observed frame")
    program = (decision.get("program") or {}).get("goal") or {}
    if program.get("steps"):
        adopted = [p for p in decision.get("adopted_proofs", ()) if p.get("consumer") == "program"]
        checked_projected_effect_steps(program["steps"], prediction, event, ledger, decision_at,
                                       include_head=include_head, adopted=adopted, receipt_checker=receipt_checker)
        checked_projected_effect_steps(program.get("continuation") or (), prediction, event, ledger, decision_at,
                                       include_head=include_head, receipt_checker=receipt_checker)
        producer = (program.get("regression") or {}).get("producer")
        if producer and producer.get("control_proofs"):
            checked_projected_effect_steps([producer], prediction, event, ledger, decision_at,
                                           include_head=include_head, receipt_checker=receipt_checker)
    policy = decision.get("policy") or {}
    choice = (decision.get("task_arbitration") or {}).get("choice") or {}
    goal_use = choice.get("receipt_goal")
    if "projected_state" not in policy:
        if goal_use is not None:
            raise ValueError("The selected receipt goal lost its frozen policy step")
        return
    steps = policy.get("steps")
    if steps is None or policy["operation"] == "revalidate_goal_suffix":
        command = (policy.get("parent_command") if policy["operation"] == "revalidate_goal_suffix"
                   else event["command_ref"])
        if not isinstance(command, str) or not re.fullmatch(r"c[0-9]+", command):
            raise ValueError("Projected goal lacks an original plan command")
        artifact = Path("plans") / (command + ".json")
        if policy["operation"] != "revalidate_goal_suffix" and policy.get("artifact") != str(artifact):
            raise ValueError("Projected goal refers to a different plan")
        steps = json.loads(read_public_file(public, artifact)[0])["steps"]
        if "steps" in policy:
            from scripts.v14_control_qualification import policy_suffix
            chosen = policy["steps"][0]
            steps = policy_suffix(steps, chosen["belief"], chosen["action"])
            if steps != policy["steps"]:
                raise ValueError("Observed goal changed the certified branch")
        else:
            start = next((i for i, step in enumerate(steps) if step["before"] == policy["projected_state"]), len(steps))
            steps = steps[start:]
    if (not steps or steps[0]["before"] != policy["projected_state"]
            or semantic_digest(steps) != policy["projected_steps_sha256"]):
        raise ValueError("Projected goal changed its frozen continuation")
    checked_projected_effect_steps(steps, prediction, event, ledger, decision_at, include_head=include_head,
                                   receipt_checker=receipt_checker)
    current = policy.get("projected_choices") or ()
    required = {(r["rule"], r["label"], semantic_digest(r["control_proofs"])) for r in steps
                if (r.get("receipt_successor") or {}).get("partition")
                and r["rank"] == steps[0]["rank"]}
    if required or current:
        reads = set(prediction.get("event_reads", ()))
        seen = set()
        for candidate in current:
            witness = candidate.get("receipt_successor") or {}
            if not witness.get("partition"):
                continue
            before, after = receipt_checker(witness, event["action"])
            branch = next(g for g in witness["partition"] if g["sources"] == witness["sources"])
            label = semantic_digest({k: branch[k] for k in ("frame", "shape", "actions")})
            key = candidate["rule"], label, semantic_digest(candidate["receipt_control_proofs"])
            matched = [r for r in steps if r["rank"] == steps[0]["rank"]
                       and (r["rule"], r["label"]) == key[:2]
                       and r.get("control_proofs") == candidate["receipt_control_proofs"]]
            writes = [[x, y, old, new] for y, (a, b) in enumerate(zip(before, after, strict=True))
                      for x, (old, new) in enumerate(zip(a, b, strict=True)) if old != new]
            if (not matched or key in seen or witness["cutoff"] != event["sequence"]
                    or candidate["status"] != "witnessed_receipt"
                    or candidate["projected_sha256"] != witness["after"]
                    or candidate["base_sha256"] != witness["after"]
                    or any(candidate[k] != writes for k in ("base_writes", "projected_writes"))
                    or candidate["version"] != semantic_digest([candidate["contract"], witness])
                    or candidate["coverage"]["next_actions"] != witness["next_actions"]
                    or not set(candidate["coverage"]["reads"]) <= reads
                    or set(candidate["coverage"]["reads"]) !=
                    {v for g in witness["partition"] for r in g["sources"] for v in r.values()}
                    or any(not (r.get("receipt_successor") or {}).get("partition") or
                           any(r["receipt_successor"][k] != witness[k] for k in
                               ("source", "before", "action", "history", "context", "after", "next_actions"))
                           for r in matched)):
                raise ValueError("A live joint projection lost its original command, proof or successor")
            seen.add(key)
        if required != seen:
            raise ValueError("A dispatched joint goal lost a required observation class")
    head = steps[0].get("receipt_successor")
    if "rank" in steps[0] and sum(r["rank"] == steps[0]["rank"] for r in steps) != 1:
        head = None  # No individual outcome is an adopted singleton receipt goal.
    uses_goal = (choice.get("source") == "base" and choice.get("reason") in
                 ("observed_goal_policy", "revalidated_goal_policy") and head is not None)
    if goal_use is not None or receipt_goal_outcome is not None and uses_goal:
        root = (policy.get("parent_command") if policy["operation"] == "revalidate_goal_suffix"
                else event["command_ref"])
        expected = dict(root_command=root, state=policy["projected_state"],
                        contract=projection.get("contract"), version=projection.get("version"))
        coverage = projection.get("coverage") or {}
        if (not uses_goal or goal_use != expected or policy.get("receipt_goal") != expected
                or choice.get("control") is not True or choice.get("action") != event["action"]
                or not coverage.get("frame_complete") or not coverage.get("action_complete")
                or not (live_witness := projection.get("receipt_successor"))
                or any(head[k] != live_witness[k] for k in ("before", "action", "after", "next_actions"))):
            raise ValueError("The selected receipt goal changed its complete policy transition")
        columns = ("port", "channel", "definition", "qualification", "definition_version", "semantic_digest",
                   "control_validation")
        adopted = decision.get("adopted_proofs", ())
        required = projection["receipt_control_proofs"]
        ordered = sorted(adopted, key=lambda p: p["port"])
        if (not required or any(p["kind"] != "effect" or p["consumer"] != "base" for p in ordered)
                or [[p[k] for k in columns] for p in required] != [[p[k] for k in columns] for p in ordered]):
            raise ValueError("The selected receipt goal did not adopt every necessary port")
        if receipt_goal_outcome is not None:
            prior, response, check = receipt_goal_outcome
            _, predicted = receipt_checker(live_witness, event["action"], live=True)
            matching = (transition_condition_continuous(event, prior, response) and response["state"] == "NOT_FINISHED"
                        and response["win_levels"] == prior["win_levels"] and response["frame"][-1] == predicted
                        and sorted(response["available_actions"]) == live_witness["next_actions"])
            settled = check.get("policy") or {}
            observed = check.get("projection") or {}
            feedback = settled.get("feedback")
            if (settled.get("receipt_goal") != expected or observed.get("matching") is not matching
                    or (observed.get("contract"), observed.get("version")) != (expected["contract"], expected["version"])
                    or matching and feedback in ("supported", "achieved") and (feedback == "achieved") != (len(steps) == 1)):
                raise ValueError("Receipt goal settlement differs from its original public successor")


def checked_typed_output_revalidation(query, frozen, prior, cache, ledger, *, adopted, required, include_head=False):
    fields = ("output_reads", "output_revalidation")
    expression = query.get("expression")
    if not isinstance(expression, dict) or expression.get("kind") != "typed_before_rows":
        if any(k in query or k in frozen for k in fields):
            raise ValueError("A non-typed output claims typed dependency evidence")
        return None
    reads = typed_output_read_scopes(query, prior, cache)
    if required or any(k in query or k in frozen for k in fields):
        support = active_effect_control(ledger.get((query["definition"], query["qualification"])))
        pending, used = [], set()
        for dep in reads if include_head else reads[1:]:
            rejection = ledger.get((dep["definition"], dep["scope"]))
            if rejection is None:
                continue
            used.add(rejection["event"])
            if support and support["sequence"] >= rejection["sequence"]:
                used.add(support["event"])
            else:
                pending.append(dict(dep, event=rejection["event"], query=rejection["query"]))
        if (query.get("output_reads") != reads or query.get("output_revalidation") != pending
                or any(query[k] != frozen.get(k) for k in fields) or not used <= set(query["reads"])):
            raise ValueError("Typed output changed the scoped dependency or its original revalidation evidence")
        if adopted and pending:
            raise ValueError("Control used a typed output with an outstanding revalidation")
    return reads[0]


def typed_publication_training_reads(proof):
    from tests.bench.v14_numeric_process import quantity_scope_bindings

    layout = proof["structure"].get("role_layout") or {}
    reads = set(layout.get("reads", ()))
    for row in proof["samples"]:
        reads.update((row["before"], row["event"]))
        residuals = [*row.get("residual_sources", ()),
                     *(r for w in row.get("observed_windows", ()) for r in w.get("proofs", ()))]
        reads.update(r[k] for r in residuals for k in ("event", "source_before", "before_ref"))
        if scope := row.get("numeric_scope"):
            reads.update(ref for b in quantity_scope_bindings(scope)
                         for ref in (b["face"]["source"], b["calibrated_at"]))
    return reads


def typed_method_training_reads(read_training, proof):
    if not proof.get("method_applications"):
        return set()
    read_methods = getattr(read_training, "method_reads", None)
    if read_methods is None:
        raise ValueError("Ordinary query lacks its construction method publication")
    return read_methods(proof)


def checked_prediction_training_ancestry(query, head, training, origin, prediction, read_training, cache):
    from tests.bench.v16_relation_evidence import scene_prediction_definition

    key = "typed_training_ancestry", head["definition"]
    if key not in cache:
        ops, defs = open_effect_registry(query["expression"], cache)
        parents = sorted(ref for ref in defs if ref != head["definition"] and scene_prediction_definition(defs[ref], ops))
        expected, reads = [], set()
        for ref in parents:
            if read_training is None:
                raise ValueError("Prediction ancestors lack their original published training")
            proof = read_training(ref)
            if proof["structure"]["definition"]["stable_id"] != ref:
                raise ValueError("Prediction ancestor substituted its original definition")
            expected.append(dict(definition=ref, question=proof["question"], evidence=proof["evidence_ref"]))
            reads.update(typed_publication_training_reads(proof))
            reads.update(typed_method_training_reads(read_training, proof))
        cache[key] = expected, reads
    expected, reads = cache[key]
    if origin.get("ancestor_evidence", []) != expected:
        raise ValueError("Typed output changed its original prediction ancestors")
    if not reads <= set(training) or not reads <= set(prediction["event_reads"]):
        raise ValueError("Typed output omitted its prediction ancestors' training reads")


def checked_parent_predictions(query, frozen, cache, read_training, *, required):
    from tests.bench.v16_relation_evidence import guard_operand_rows, scene_prediction_definition

    if not required and "parent_predictions" not in query and "parent_predictions" not in frozen:
        return ()
    sources = {r["definition"]:r for r in (query.get("qualification_origin") or {}).get("ancestor_evidence", ())}
    expected = []
    if query["holds"] is True and sources:
        expression = query["expression"]
        ops, definitions = open_effect_registry(expression, cache)
        root = definitions[expression["definition"]["stable_id"]]
        operation = ops[root["body"]["operator"]].get("descriptor", {})
        operands = root["body"]["args"] if operation.get("kind") == "ExpectedRows" else ()
        scopes = {r["definition"]:r["scope"] for r in query["output_reads"]}
        for operand in operands:
            ref = operand.get("operator")
            parent = definitions.get(ref)
            if parent is None or not scene_prediction_definition(parent, ops):
                continue
            if operand["args"] != [dict(kind="Param",index=0)] or ref not in sources or read_training is None:
                raise ValueError("Frozen parent prediction lost its original before binding")
            source = sources[ref]
            proof = read_training(ref,source["evidence"],source["question"])
            comparable = (proof["structure"]["family"] == expression["family"]
                          and parent["result_sort"] == root["result_sort"])
            value, status = None, "incomparable"
            if comparable:
                rows = guard_operand_rows(operand,[None],ops,definitions,cache["selected_relation_tables"])
                status = "outside_domain" if not rows else "predicted" if len(rows) == 1 else "ambiguous"
                if len(rows) == 1:
                    value = list(next(iter(rows)))
            expected.append(dict(definition=ref,scope=scopes[ref],status=status,value=value))
    if query.get("parent_predictions") != (expected or None) or frozen.get("parent_predictions") != (expected or None):
        raise ValueError("Parent predictions differ from the original frozen outputs")
    return expected


def checked_parent_comparison(query, row, parents, observed, groups, training):
    if not parents:
        if "parent_comparison" in row:
            raise ValueError("Parent comparison has no original frozen predictions")
        return ()
    outcomes = []
    value = observed if isinstance(observed,list) else [observed]
    for parent in parents:
        status = parent["status"]
        if status == "predicted":
            if observed is None:
                status = "unread"
            elif value == parent["value"]:
                status = "shared_support" if observed == query["value"] else "parent_supported"
            else:
                status = "derived_supported" if observed == query["value"] else "both_refuted"
        outcomes.append(dict(definition=parent["definition"],outcome=status))
    outside = outside_confirmation_sources({} if groups is None else groups,row["event"],training)
    if row.get("parent_comparison") != dict(observed=observed,outside=outside,comparisons=outcomes):
        raise ValueError("Parent comparison did not follow the original confirmed output")
    return [r["definition"] for r in outcomes if outside and r["outcome"]=="derived_supported"]


def checked_typed_control_source(query, frozen, head, evidence, adopted, prediction, event, earlier,
                                 groups, read_training, *, require_training_ancestry=False, cache=None):
    origin = query.get("qualification_origin")
    validation = (adopted or {}).get("control_validation")
    if head is None:
        if origin is not None or "qualification_origin" in frozen or validation is not None:
            raise ValueError("A non-typed output claims a source-qualified typed read")
        return ()
    keys = {"question", "evidence", "read_count", "read_sha256"}
    if (not isinstance(origin, dict) or not keys <= set(origin) <= keys | {"ancestor_evidence"}
            or origin != frozen.get("qualification_origin") or type(origin["read_count"]) is not int
            or not 0 < origin["read_count"] <= len(query["reads"])):
        raise ValueError("Typed output changed its frozen construction evidence")
    training = query["reads"][:origin["read_count"]]
    if len(set(training)) != len(training) or not set(training) <= earlier or semantic_digest(training) != origin["read_sha256"]:
        raise ValueError("Typed output changed its frozen construction evidence")
    if read_training is not None:
        proof = read_training(head["definition"], origin["evidence"], origin["question"])
        if not {s[k] for s in proof["samples"] for k in ("before", "event")} <= set(training):
            raise ValueError("Typed qualification omitted its original construction receipts")
        method_reads = typed_method_training_reads(read_training, proof)
        if not method_reads <= set(training) or not method_reads <= set(prediction["event_reads"]):
            raise ValueError("Ordinary query omitted its construction method receipts")
    if require_training_ancestry or "ancestor_evidence" in origin:
        checked_prediction_training_ancestry(query,head,training,origin,prediction,read_training,{} if cache is None else cache)
    joint = query["expression"].get("joint_output")
    if joint and not {s[k] for s in joint["sources"] for k in ("before", "event")} <= set(training):
        raise ValueError("Typed qualification omitted an original joint training receipt")
    if adopted:
        active = active_effect_control(evidence)
        if (not active or not validation or validation != active or validation["event"] not in earlier
                or validation["event"] not in prediction["event_reads"] or validation["sequence"] >= event["sequence"]
                or validation["group"] != source_group(groups, validation["event"])
                or not outside_confirmation_sources(groups, validation["event"], training)):
            raise ValueError("Typed control lacks its earlier source-qualified receipt")
    return training


def check_joint_open_reads(queries):
    parts=defaultdict(dict)
    links=defaultdict(list)
    for q in queries:
        if q.get("holds") is not True:
            continue
        version=q["definition_version"]
        family=q["channel"].split("-",1)[0]
        if family not in ("translation","pigment","selection"):
            continue
        before=tuple(sorted(map(tuple,q["operand"])))
        if family=="translation":
            dx,dy=q["value"]
            after=tuple(sorted((x+dx,y+dy,c) for x,y,c in before))
        elif family=="pigment":
            after=tuple(sorted((x,y,q["value"]) for x,y,_ in before))
        else:
            after=before
        reading=(before,after)
        known=parts[version].setdefault(q["port"],reading)
        if known!=reading:
            raise ValueError("Joint open output has incompatible reads for one variable")
        if isinstance(q.get("expression"),dict):
            links[version].extend(q["expression"].get("joint_links",()))
    for version,required in links.items():
        for link in required:
            left,right=(parts[version].get(link[key]) for key in ("left","right"))
            index=("before","after").index(link["phase"])
            if left is not None and right is not None and left[index]!=right[index]:
                raise ValueError("Joint open effect changed a shared role binding")


def joint_compiled_program(proof):
    from tests.bench.v16_relation_evidence import guard_registry

    compiled = proof["compiled"]
    entry = compiled["definition"]
    signature = {"operators": [], "sorts": []}
    definitions = {}
    for expression in proof["expressions"]:
        for collection, key in (("operators", "symbol"), ("sorts", "id")):
            known = {row[key]: row for row in signature[collection]}
            for row in expression["signature"][collection]:
                if row[key] in known and known[row[key]] != row:
                    raise ValueError("Joint output changed a shared signature")
                if row[key] not in known:
                    signature[collection].append(row)
                    known[row[key]] = row
        for definition in [*expression["library"], expression["definition"]]:
            ref = definition["stable_id"]
            if definitions.setdefault(ref, definition) != definition:
                raise ValueError("Joint output changed a shared definition")
    for collection, row, key in (("operators", compiled["operator"], "symbol"),
                                 ("operators", compiled["condition"], "symbol"), ("sorts", compiled["sort"], "id")):
        previous = next((item for item in signature[collection] if item[key] == row[key]), None)
        if previous is None:
            signature[collection].append(row)
        elif previous != row:
            raise ValueError("Joint output changed its result operator or sort")
    ops, defs = guard_registry({"signature": signature, "definition_library": list(definitions.values())}, entry)
    body = defs[entry["stable_id"]]["body"]
    op = ops[body["operator"]]
    desc = op["descriptor"]
    layout = desc["layout"]
    def param(i):
        return dict(kind="Param", index=i)

    role_bound = proof["version"] == 3
    expected = [dict(kind="Call", operator=parent, args=[param(i if role_bound else 0)])
                for i, parent in enumerate(proof["definitions"])]
    headers = {row["id"]: row.get("descriptor", {}).get("columns") for row in signature["sorts"]}
    columns = [col for t in op["inputs"] for col in headers[t]]
    constraint = layout["constraint"]
    if (op != compiled["operator"] or op["output"] != compiled["sort"]["id"]
            or entry["definition"]["parameter_sorts"] != ["SceneBefore"] * (len(expected) if role_bound else 1)
            or body["args"] != expected
            or desc["kind"] != "ExpectedRows" or layout["version"] != 2
            or op["inputs"] != [defs[parent]["result_sort"] for parent in proof["definitions"]]
            or compiled["widths"] != [len(headers[t]) for t in op["inputs"]]
            or columns != headers[op["output"]] or layout["head"] != [param(i) for i in range(len(columns))]
            or constraint.get("args") != []
            or ops[constraint["operator"]]["descriptor"] != {"kind": "PureScalar", "operation": "true"}):
        raise ValueError("Joint output did not preserve its original calls and columns")
    return body, ops, defs


def add_joint_input_tables(tables, expression, actual, *, slot=None):
    for name in expression["input_atoms"]:
        key = name if slot is None else (slot, name)
        if name not in actual or tables.setdefault(key, actual[name]) != actual[name]:
            raise ValueError("Joint output changed a shared before input")
        if slot is not None and name == "before-public-action" and any(
                rows != actual[name] for (_, atom), rows in tables.items() if atom == name):
            raise ValueError("Joint roles changed the shared public action history")


def joint_input_records(tables):
    records = []
    for key in sorted(tables):
        if isinstance(key, tuple):
            slot, name = key
            record = dict(slot=slot, name=name)
        else:
            record = dict(name=key)
        records.append(dict(record, rows=[list(row) for row in sorted(tables[key])], complete=True))
    return records


def joint_result_rows(program, tables, *, role_bound=False):
    from tests.bench.v16_relation_evidence import guard_operand_rows

    body, ops, defs = program
    bindings = [("before-role", i) for i in range(len(body["args"]))] if role_bound else [None]
    return guard_operand_rows(body, bindings, ops, defs, tables)


def joint_port_row(value, width):
    row = value if isinstance(value, list) else [value]
    if len(row) != width:
        raise ValueError("Joint port did not read its published number of columns")
    return row


def joint_required_ports(composition):
    count = len(composition["definitions"])
    if count < 2 or (composition["version"] == 1 and count != 2):
        raise ValueError("Typed joint composition lacks its declared ports")
    return range(1, count + 1)


def joint_control_receipt_queries(queries, rows, event, groups):
    rows_by_ref = {row["query_ref"]: row for row in rows}
    bindings = defaultdict(list)
    for q in queries:
        composition = (q.get("expression") or {}).get("joint_output")
        if composition and q["holds"] is True and q["guard"] == "proven":
            key = q["definition_version"], q["context"], q["predicate"], q["semantics"]
            bindings[key].append(q)

    qualified = set()
    for claims in bindings.values():
        composition = claims[0]["expression"]["joint_output"]
        if {q["port"] for q in claims} != set(joint_required_ports(composition)):
            continue
        for q in claims:
            row = rows_by_ref.get(q["query_ref"], {})
            origin = q.get("qualification_origin")
            if (q["expression"]["joint_output"] != composition or row.get("status") != "supported"
                    or row.get("joint_status") != "established" or row.get("event") != event or not origin
                    or not outside_confirmation_sources(groups, event, q["reads"][:origin["read_count"]])):
                break
        else:
            qualified.update(q["query_ref"] for q in claims)
    return qualified


def recorded_output_observation(public, event, link):
    command = event["command_ref"] + ".json"
    decision, check, prediction = [json.loads(read_public_file(public, Path(folder) / command)[0])
                                   for folder in ("decisions", "checks", "predictions")]
    contracts = [c for c in decision["question_contracts"] if c["question"] == link["question"]]
    answers = [r for r in check["question_settlement"]["questions"] if r["question"] == link["question"]]
    if len(contracts) != 1 or len(answers) != 1:
        raise ValueError("Output publication lost its original question or answer")
    contract, = contracts
    answer, = answers
    if contract["output_observation"]["scope"] != link["scope"]:
        raise ValueError("Output publication used a different observed input class")
    return contract, answer, decision, prediction


def typed_joint_certificate_reader(public, receipt, *, source_public=None, output_proofs=None):
    from tests.bench.v14_numeric_process import checked_quantity_calibration, components, scoped_read

    calibration = {}
    output_proofs = output_proofs or output_observation_proofs(public)

    @lru_cache(maxsize=64)
    def read(ref):
        proof = json.loads(read_public_file(public, joint_composition_path(ref))[0])
        if semantic_digest(proof) != ref:
            raise ValueError("Typed joint certificate digest changed")
        definitions, expressions, sources = (proof[k] for k in ("definitions", "expressions", "sources"))
        ports = joint_required_ports(proof)
        if (proof["version"] not in (1, 2, 3) or len(expressions) != len(ports)
                or len(sources) < 2 or len({s["event"] for s in sources}) != len(sources)
                or definitions != [e["definition"]["stable_id"] for e in expressions]):
            raise ValueError("Typed joint certificate lost its published port definitions or distinct receipts")
        role_bound = proof["version"] == 3
        program = joint_compiled_program(proof) if proof["version"] in (2, 3) else None
        refinement = proof.get("refinement")
        retained = {}
        observation_ledger = {}
        changed = set()
        observed_ports = None
        if refinement is not None:
            original = read(refinement["previous"])
            retained = {s["event"]: s for s in original["sources"]}
            if (program is None or original["owner"] != refinement["rule"]
                    or original["domain"] != proof["domain"] or original["action"] != proof["action"]
                    or original["compiled"]["widths"] != proof["compiled"]["widths"]
                    or len(refinement["events"]) != 2
                    or [s["event"] for s in sources] != [*retained, *refinement["events"]]
                    or [p["definition"] for p in refinement["parents"]] != original["definitions"]):
                raise ValueError("Joint refinement discarded its original comparison or necessary ports")
        for source in sources:
            old, prior = receipt(source["before"])
            event, response = receipt(source["event"])
            before, after = prior["frame"][-1], response["frame"][-1]
            if (event["action"] != proof["action"] or event["before_ref"] != old["event_id"]
                    or event["completion"] != "confirmed" or old["completion"] != "confirmed"
                    or old["sequence"] >= event["sequence"] or receipt_boundary(event, prior, response) != "continuous"
                    or proof["domain"] != [prior["game_id"], prior["levels_completed"], [len(before), len(before[0])]]):
                raise ValueError("Typed joint source changed its original before binding or action")
            link = source.get("observation")
            if source["event"] in retained:
                old_source = retained[source["event"]]
                def binding(rows):
                    return [{k:v for k,v in r.items() if k != "definition"} for r in rows]

                if (source["before"] != old_source["before"] or link != old_source.get("observation")
                        or source["row"] != old_source["row"]
                        or binding(source["output"]) != binding(old_source["output"])):
                    raise ValueError("Joint refinement changed an original source binding")
            elif refinement is not None:
                if not link or link["scope"] != refinement["scope"]:
                    raise ValueError("Joint refinement lacks a complete frozen observation")
                contract, answer, decision, prediction = recorded_output_observation(source_public or public, event, link)
                probe = contract["output_observation"]
                if (probe.get("certificate") != refinement["previous"]
                        or checked_output_observation(contract, answer, decision, event, prior, response, prediction,
                            output_proofs, observation_ledger, receipt=receipt, joint_certificate=read) != ("resolved", "output_class_observed")
                        or answer["output_answer"]["value"] != source["row"]):
                    raise ValueError("Joint refinement did not replay its original whole receipt")
                observed_ports = probe["ports"]
                for p, out, value in zip(observed_ports, source["output"], answer["output_answer"]["ports"], strict=True):
                    if out["operand"] != p["operand"] or out["numeric_scope"] != p.get("numeric_scope") or out["value"] != value:
                        raise ValueError("Joint refinement substituted a frozen port reading")
                    if p["expected"] != value:
                        changed.add(p["port"])
            elif link is not None:
                raise ValueError("Joint publication omitted its observation lineage")
            cache = dict(previous_action=prior["action_input"]["id"], groups=components(before))
            post = components(after)
            inputs, observed = {}, []
            if [r["port"] for r in source["output"]] != list(ports):
                raise ValueError("Every typed port must be read from one original receipt")
            for row, expression, definition in zip(source["output"], expressions, definitions, strict=True):
                family = expression["family"]
                scope, operand, value = (row[k] for k in ("numeric_scope", "operand", "value"))
                if row["definition"] != definition:
                    raise ValueError("Typed joint source changed its port definition")
                actual = read_open_effect_value(expression, operand, before, cache, numeric_scope=scope)
                if actual != value:
                    raise ValueError("Typed joint expression fails on its original before binding")
                if program is not None:
                    add_joint_input_tables(inputs, expression, cache["selected_relation_tables"],
                                           slot=row["port"]-1 if role_bound else None)
                    observed.extend(joint_port_row(value, proof["compiled"]["widths"][row["port"]-1]))
                if family in QUANTITY_OUTPUT_ATOMS:
                    checked_quantity_calibration(public, scope, event, prior, calibration)
                    raw, _ = scoped_read(scope, after, post)
                    if raw is None or raw != value:
                        raise ValueError("Typed joint quantity did not come from its original receipt")
                elif link is None:
                    q = dict(channel=family + "-port", operand=operand, value=value, holds=True)
                    result = dict(raw_value=value, observable=True, status="supported")
                    if scope is not None or not independently_read_port(q, result, before, after):
                        raise ValueError("Typed joint visual output did not come from its original receipt")
            if program is not None:
                if (source["inputs"] != joint_input_records(inputs) or source["row"] != observed or
                        joint_result_rows(program, inputs, role_bound=role_bound) != {tuple(observed)}):
                    raise ValueError("Published joint relation differs from the original bound tuple")
        if refinement is not None:
            for p, parent, expression, definition in zip(observed_ports, refinement["parents"],
                    original["expressions"], definitions, strict=True):
                task = None
                if p["port"] in changed:
                    scoped = semantic_digest([refinement["scope"], p["port"]])
                    root = semantic_digest([p["origin"], p["definition"], scoped, refinement["events"]])
                    selectors = expression["selectors"]
                    task = semantic_digest([root, selectors[0] if selectors else None])
                if (parent != dict(definition=p["definition"], evidence=p["evidence"], origin=p["origin"], task=task)
                        or task is None and definition != p["definition"]):
                    raise ValueError("Joint refinement left the original parent construction")
        return proof

    return read


def check_frozen_joint_outputs(claims, checks, marker, prediction, proof, before_inputs):
    if any(q.get("joint_prediction") != prediction for q in claims):
        raise ValueError("Joint declaration did not freeze one before binding")
    if prediction is None:
        return
    widths = marker["widths"]
    role_bound = marker["version"] == 3
    if (len(widths) != len(marker["definitions"]) or any(type(w) is not int or w < 1 for w in widths)
            or proof is not None and widths != proof["compiled"]["widths"]
            or prediction["definition"] != marker["definition"] or sum(widths) != len(prediction["row"])):
        raise ValueError("Joint declaration changed its published output carrier")
    bound, actual, tables = {}, {}, {}
    before, action = claims[0]["before_ref"], claims[0]["action"]
    for q in claims:
        port = q["port"]
        start, stop = sum(widths[:port-1]), sum(widths[:port])
        values = joint_port_row(q["value"], stop-start)
        if (q["before_ref"] != before or q["action"] != action or
                bound.setdefault(port, q["operand"]) != q["operand"] or prediction["row"][start:stop] != values):
            raise ValueError("Frozen joint output changed a port binding or projection")
        ref = q["query_ref"]
        if before_inputs is not None:
            add_joint_input_tables(tables, q["expression"], before_inputs[ref], slot=port-1 if role_bound else None)
        observed = checks[ref]
        if observed.get("observable"):
            raw = joint_port_row(observed["raw_value"], stop-start)
            source = int(observed.get("observation_reason") == "original_program_output")
            previous = actual.get(port)
            if previous is None or source > previous[0]:
                actual[port] = (source, raw)
            elif source == previous[0] and previous[1] != raw:
                raise ValueError("Original joint receipt disagrees at the same port")
    if set(bound) == set(joint_required_ports(marker)):
        if prediction["binding"] != semantic_digest([before, action, [bound[i] for i in range(1, len(widths)+1)]]):
            raise ValueError("Joint output changed its frozen common binding")
        if proof is not None and before_inputs is not None:
            if joint_result_rows(joint_compiled_program(proof), tables, role_bound=role_bound) != {tuple(prediction["row"])}:
                raise ValueError("Frozen tuple does not follow from its published joint program")
        observed = [v for i in range(1, len(widths)+1) for v in actual[i][1]] if len(actual) == len(widths) else None
        if any(checks[q["query_ref"]].get("joint_row") != observed for q in claims):
            raise ValueError("Joint receipt does not contain the original observed tuple")
        return observed
    return None


def checked_joint_alternatives(claims, checks, prediction, observed, tables, ledger, receipt, adopted, earlier):
    alternatives = prediction.get("alternatives")
    if "scope" not in prediction:
        if alternatives is not None:
            raise ValueError("Joint alternatives have no before scope")
        return
    marker = claims[0]["expression"]["joint_output"]
    ports = joint_required_ports(marker)
    scopes = {q["port"]: q["operand"] for q in claims}
    complete_binding = set(scopes) == set(ports)
    if receipt is not None and complete_binding:
        prior, event, response, outcomes, learn = receipt
        frame = prior["frame"][-1]
        height, width = len(frame), len(frame[0])
        frame_ref = hashlib.sha256(bytes(frame[y][x] for x in range(width) for y in range(height))).hexdigest()
        inputs = {}
        for q in claims:
            role_bound = q["expression"]["joint_output"]["version"] == 3
            add_joint_input_tables(inputs, q["expression"], tables[q["query_ref"]], slot=q["port"]-1 if role_bound else None)
        operators = joint_input_records(inputs)
        domain = [prior["game_id"], prior["levels_completed"], [height, width]]
        exact = semantic_digest([claims[0]["open_owner"], domain, frame_ref, event["action"],
                                 [scopes[port] for port in ports], operators])
        if exact != prediction["scope"]:
            raise ValueError("Joint alternatives changed their measured input scope")
        if observed is not None and receipt_boundary(event, prior, response) != "continuous":
            raise ValueError("Scoped joint output was observed across a scene boundary")

    key = ("joint-output", prediction["scope"])
    previous = [] if ledger is None else ledger.get(key, [])
    expected = (sorted(previous, key=lambda row: row["row"])
                if len(previous) > 1 and any(r["row"] == prediction["row"] for r in previous) else None)
    if ledger is not None and alternatives != expected:
        raise ValueError("Joint alternatives differ from earlier complete receipts at this scope")
    if alternatives is not None:
        if not isinstance(alternatives, list) or any(
                not isinstance(row, dict) or not isinstance(row.get("row"), list) or
                len(row["row"]) != len(prediction["row"]) or any(type(v) is not int for v in row["row"]) or
                not isinstance(row.get("before"), str) or not isinstance(row.get("event"), str)
                for row in alternatives):
            raise ValueError("Joint alternatives lack complete measured rows")
        allowed = [r["row"] for r in alternatives]
        tuples = list(map(tuple, allowed))
        reads = {r[k] for r in alternatives for k in ("event", "before")}
        if not complete_binding or not reads <= earlier or any(not reads <= set(q["reads"]) for q in claims):
            raise ValueError("Joint alternatives lack one common set of earlier receipt reads")
        if (len(allowed) < 2 or tuples != sorted(set(tuples))
                or prediction["row"] not in allowed
                or prediction.get("revision") != semantic_digest([prediction["scope"], allowed])
                or any(q["query_ref"] in adopted or q["holds"] is not None for q in claims)):
            raise ValueError("Joint alternatives changed their ordered rows or claimed deterministic control")
        status = "unresolved" if observed is None else "established" if observed in allowed else "refuted"
        widths = marker["widths"]
        for q in claims:
            ref = q["query_ref"]
            result = checks[ref]
            start, stop = sum(widths[:q["port"]-1]), sum(widths[:q["port"]])
            raw = result["raw_value"]
            projected = [row[start:stop] for row in allowed]
            member = "unknown" if raw is None else "supported" if joint_port_row(raw, stop-start) in projected else "refuted"
            if result["joint_port_status"] != member or result["joint_status"] != status:
                raise ValueError("Joint settlement disagrees with its original correlated rows")
            abstention = "inapplicable" if q["guard"] == "disproven" and q["semantics"] == "sufficient" else "unknown"
            baseline = None if raw is None else raw == q["value"]
            if (result["status"] != abstention or result["agreement"] != abstention or
                    result["raw_effect"] is not baseline):
                raise ValueError("Joint alternatives claimed a deterministic port result")
            if receipt is not None and outcomes is not None:
                outcomes[ref] = "joint_" + status

    covered = {q["port"] for q in claims if q["guard"] == "proven" and
               (alternatives is not None or q["holds"] is True)} == set(ports)
    if ledger is not None and receipt is not None and covered and observed is not None and learn:
        if all(r["row"] != observed for r in previous):
            measured = dict(event=event["event_id"], before=event["before_ref"],
                            binding=prediction["binding"], row=observed)
            updated = [*previous, measured]
            ledger[key] = updated
            baseline = prediction["row"]
            if len(updated) > 1 and any(row["row"] == baseline for row in updated):
                before_rows = [baseline] if alternatives is None else [row["row"] for row in alternatives]
                after_rows = sorted(row["row"] for row in updated)
                queries = sorted({q["query_ref"] for q in claims if
                                  q["guard"] == "proven" and (alternatives is not None or q["holds"] is True)})
                scope = prediction["scope"]
                return dict(measured, definition=prediction["definition"], scope=scope, queries=queries,
                            previous=semantic_digest([scope, before_rows]), revision=semantic_digest([scope, after_rows]),
                            consumer="joint_prediction_with_observations")


def checked_typed_joint_queries(queries, contracts, facts, adopted, earlier, ledger, *, read_certificate=None,
                                before_inputs=None, receipt=None, gains=None):
    groups = defaultdict(list)
    for q in queries.values():
        expr = q.get("expression")
        if not isinstance(expr,dict):
            continue
        marker = expr.get("joint_output")
        if marker is None:
            if (q.get("open_owner") or "").startswith("constructed-joint-") and expr:
                raise ValueError("Bound joint output is missing its composition evidence")
            continue
        if (expr["kind"] != "typed_before_rows" or q.get("open_owner") != marker["owner"]
                or marker["version"] not in (1, 2, 3) or type(q["port"]) is not int
                or q["port"] not in joint_required_ports(marker)
                or marker["definitions"][q["port"]-1] != expr["definition"]["stable_id"]):
            raise ValueError("Typed joint query changed one of its original ports")
        groups[q["open_owner"], q["definition_version"]].append(q)
    if not groups:
        return set()
    supported = {r["ref"] for r in facts if r["status"] == "supported"}
    rows = {r["query_ref"]: r for r in contracts}
    complete = set()
    for claims in groups.values():
        marker = claims[0]["expression"]["joint_output"]
        ports = joint_required_ports(marker)
        source_events = {s["event"] for s in marker["sources"]}
        source_reads = source_events | {s["before"] for s in marker["sources"]}
        if (len(source_events) < 2 or not source_reads <= earlier or
                any(q["expression"]["joint_output"] != marker or not source_reads <= set(q["reads"]) for q in claims)):
            raise ValueError("Typed joint declaration changed its common source receipts")
        proof = None
        if read_certificate is not None:
            proof = read_certificate(marker["certificate"])
            expected = [{k: row[k] for k in ("event", "before")} for row in proof["sources"]]
            if (expected != marker["sources"] or proof["owner"] != marker["owner"]
                    or proof["version"] != marker["version"] or proof["definitions"] != marker["definitions"]):
                raise ValueError("Typed joint declaration changed its published composition")
            for q in claims:
                expr = {k: v for k, v in q["expression"].items() if k != "joint_output"}
                if expr != proof["expressions"][q["port"]-1]:
                    raise ValueError("Typed joint declaration substituted a port definition or its binding")
        compiled = marker["version"] in (2, 3)
        frozen_joint = claims[0].get("joint_prediction")
        if compiled:
            if proof is not None and proof["compiled"]["definition"]["stable_id"] != marker["definition"]:
                raise ValueError("Frozen joint output changed its published definition")
            observed = check_frozen_joint_outputs(claims, rows, marker, frozen_joint, proof, before_inputs)
            if frozen_joint is not None:
                gain = checked_joint_alternatives(claims, rows, frozen_joint, observed, before_inputs, ledger,
                                                  receipt, adopted, earlier)
                if gain is not None and gains is not None:
                    gains.append(gain)
        positive = [q for q in claims if q["holds"] is True and q["guard"] == "proven"]
        verified = set()
        for q in positive:
            ref = q["query_ref"]
            if ref in supported:
                row = rows[ref]
                if (row["agreement"] != "supported" or row["observable"] is not True
                        or row["raw_effect"] is not True or row["raw_value"] != q["value"]):
                    raise ValueError("Typed joint support contradicts its original raw port reading")
                verified.add(q["port"])
        established = verified == set(ports) and (not compiled or frozen_joint is not None)
        if any(q["query_ref"] not in rows or
               (rows[q["query_ref"]]["joint_status"] == "established") != established for q in positive):
            raise ValueError("Typed joint settlement did not confirm all original ports on one receipt")
        if established:
            complete.update(q["query_ref"] for q in positive)
        used = [q for q in positive if q["query_ref"] in adopted]
        if used and ledger is not None:
            used_ports = {q["port"] for q in used}
            confirmations = {port: set() for port in ports}
            for q in positive:
                if q["port"] in used_ports and q["query_ref"] not in adopted:
                    continue
                evidence = ledger.get((q["definition"], q["qualification"]))
                support = active_effect_control(evidence)
                if (support and evidence.get("joint") is True
                        and support["event"] in q["reads"] and support["event"] not in source_events):
                    confirmations[q["port"]].add(support["event"])
            if not set.intersection(*confirmations.values()):
                raise ValueError("Typed joint control lacks one earlier receipt confirming all its ports")
    return complete


def check_base_model_service(arbitration, contract, declarations, event, *, required=False):
    if contract["source"] != "base":
        return
    base=arbitration.get("baseline") or {}
    goal=base.get("receipt_goal")
    if contract.get("reason") != "published_joint_effects" and goal is None:
        return
    outputs=base.get("model_outputs")
    if outputs is None and not required:
        return
    from tests.bench.v14_computation_process import action_key

    subject=[contract["reason"],action_key(event["action"])]
    if (not outputs or base.get("source")!="base" or base.get("control") is not True or
            base.get("action")!=event["action"] or base.get("subject")!=subject or contract["subject"]!=subject or
            base.get("reason")!=subject[0] or base not in arbitration["candidates"]):
        raise ValueError("Published base service lost its original model proposal")
    columns=("port","channel","definition","definition_version","semantic_digest")
    identity=[[r[k] for k in columns] for r in outputs]
    identity=[subject,identity]
    if goal is not None:
        identity=[identity,[goal[k] for k in ("root_command","state","contract","version")]]
    question=semantic_digest(["base",identity])
    refs=[r["query_ref"] for r in outputs]
    owners={(r["definition_version"],r["semantic_digest"]) for r in outputs}
    required_ports={q["port"] for q in declarations.values() if (q["definition_version"],q["semantic_digest"]) in owners}
    if (base["question"]!=question or contract["question"]!=question or contract["queries"]!=sorted(refs) or
            len(owners)!=1 or [r["port"] for r in outputs]!=list(range(1,len(outputs)+1)) or
            len({r["channel"] for r in outputs})!=len(outputs) or required_ports!=set(range(1,len(outputs)+1))):
        raise ValueError("Published base service changed its required joint outputs")
    for record in outputs:
        q=declarations.get(record["query_ref"])
        if (not q or any(record[k]!=q[k] for k in columns) or q["before_ref"]!=event["before_ref"] or
                q["action"]!=event["action"] or q["guard"]!="proven" or q["holds"] is not True):
            raise ValueError("Published base service used an unrelated frozen effect")


def checked_original_program_output(q,row,decision,check,prediction,event,prior,response,adopted):
    from tests.bench.v14_policy_evidence import macro_control_channels, macro_port_witness

    call=decision.get("program") or {}
    params=call.get("parameter_binding") or {}
    domains=[d for d in params.get("domains",()) if d["effect"]==q["channel"] and d["role"]==q["operand"]]
    settled=check.get("program") or {}
    judgments=[r for r in settled.get("query_judgments",()) if r["query"]==q["channel"]]
    if (q["query_ref"] not in adopted or q["channel"] not in macro_control_channels(decision,call) or
            len(domains)!=1 or len(judgments)!=1 or receipt_boundary(event,prior,response)!="continuous"):
        raise ValueError("Original program reread changed the adopted output binding")
    domain, port = domains[0], judgments[0]
    value=row.get("raw_value")
    result="supported" if value==q["value"] else "refuted"
    if (value is None or (row["status"],row["agreement"],row["applicability"])!=(result,result,"applicable") or
            row.get("observable") is not True or row.get("independent") is not True or
            row["event"]!=event["event_id"] or row.get("raw_effect") is not (result=="supported") or
            (port["event"],port["before"],port["port"],port["expected"],port["raw_value"],port["result"],port["binding"])!=
            (event["event_id"],event["before_ref"],domain["port"],q["value"],value,result,"observed") or
            port.get("window")!="final" or type(port.get("phase")) is not int or port["phase"]!=len(response["frame"])-1 or
            not macro_port_witness(domain,port,prior["frame"][-1],response["frame"][-1],prediction,event["action"])):
        raise ValueError("Original program reread lacks its measured final output")
    return result


def residual_omission_comparison(query, proof, prior, cache, numeric_scope, receipt):
    from tests.bench.v14_computation_process import action_key
    from tests.bench.v16_relation_evidence import guard_operand_rows, scene_prediction_definition

    partition = proof.get("input_partition") or {}
    minimality = partition.get("minimality") or {}
    if minimality.get("scope") != "observed_residual_partition/v2":
        return None
    command = action_key(query["action"])
    witnesses = [w for w in minimality["omissions"] if w["same_action"] and w["action"] == command]
    if not witnesses:
        return None
    expression = proof["structure"]
    family = expression["family"]
    tables = cache["selected_relation_tables"]
    if family == "translation":
        from tests.bench.v14_numeric_process import shape

        operand = query["operand"]
        x0, y0 = (min(cell[i] for cell in operand) for i in (0, 1))
        template = tuple(sorted((x - x0, y - y0, c) for x, y, c in operand))
        if sum(len(cells) == len(operand) and shape(color, cells) == template
               for color, cells in cache["groups"]) != 1:
            return None
    ops, definitions = open_effect_registry(expression, cache)
    body = definitions[query["expression"]["definition"]["stable_id"]]["body"]
    rows, parents = {}, []
    for operand in body["args"]:
        symbol = operand["operator"]
        row = guard_operand_rows(operand, [None], ops, definitions, tables)
        if len(row) != 1:
            return None
        if symbol in definitions:
            name = symbol
            if scene_prediction_definition(definitions[symbol], ops):
                parents.append(symbol)
        else:
            name = ops[symbol]["descriptor"]["layout"]["name"]
        rows[name] = next(iter(row))
    attributes = [partition["attribute"]] if partition["version"] == 1 else partition["attributes"]
    values = [rows[a.get("relation", a.get("definition", a.get("atom")))][a["column"]] for a in attributes]
    cases = partition["cases"]
    current = next((i for i, case in enumerate(cases)
                    if values == ([case["value"]] if partition["version"] == 1 else case["values"])), None)
    if current is None:
        return None
    if parents:
        baseline = rows[partition.get("baseline", parents[0])]
    elif family in QUANTITY_OUTPUT_ATOMS:
        baseline = next(iter(tables[QUANTITY_OUTPUT_ATOMS[family]]))
    else:
        x, y, u, v, color = next(iter(tables["open-role-pair"]))
        baseline = (u - x, v - y) if family == "translation" else (color,)

    def corrected(case):
        residual = case["residual"]
        if family == "pigment":
            return baseline[0] if residual[0] is None else residual[0]
        row = [a + b for a, b in zip(baseline, residual, strict=True)]
        if any(not -(2**63) <= v < 2**63 for v in row):
            raise OverflowError
        return row if family == "translation" else row[0]

    def domain(raw):
        frame = raw["frame"][-1]
        return raw["game_id"], raw["levels_completed"], len(frame), len(frame[0])

    def scoped(sample):
        if domain(receipt(sample["before"])[1]) != domain(prior):
            return False
        if family not in QUANTITY_OUTPUT_ATOMS:
            return True
        return numeric_scope is not None and all(sample["numeric_scope"][k] == numeric_scope[k]
                                                 for k in ("family", "instance", "unit", "capacity", "source"))

    sources = {sample["event"]: sample for sample in proof["samples"]}
    rivals = []
    try:
        if corrected(cases[current]) != query["value"]:
            return None
        for witness in witnesses:
            left, right = witness["cases"]
            if current not in (left, right) or not all(scoped(sources[ref]) for ref in witness["events"]):
                continue
            alternate = corrected(cases[right if left == current else left])
            if alternate == query["value"]:
                continue
            if family in QUANTITY_OUTPUT_ATOMS and (alternate < 0 or
                    numeric_scope["capacity"] is not None and alternate > numeric_scope["capacity"]):
                continue
            rivals.append(dict(column=witness["column"], events=witness["events"], expected=alternate))
    except OverflowError:
        return None
    return dict(values=values, baseline=list(baseline), rivals=rivals) if rivals else None


def checked_residual_omissions(query, frozen, row, event, prior, response, cache, numeric_scope, training,
                               groups, proofs, receipt, validate_proof):
    expected = None
    origin = query.get("qualification_origin")
    if (receipt is not None and origin and query.get("semantics") == "sufficient" and
            query.get("holds") is True and event["before_ref"] not in training):
        definition = query["expression"]["definition"]["stable_id"]
        proof = proofs(definition, origin["evidence"], origin["question"])
        if proof["version"] in (2,3) or proof.get("input_partition") is not None:
            validate_proof(definition, origin["evidence"], origin["question"])
            expected = residual_omission_comparison(query, proof, prior, cache, numeric_scope, receipt)
    if query.get("residual_omissions") != expected or frozen.get("residual_omissions") != expected:
        raise ValueError("Residual omission comparison differs from its frozen source pair")
    result = None
    if expected is not None:
        event_id = event["event_id"]
        group = groups.get(event_id, event_id)
        outside = outside_confirmation_sources(groups, event_id, training)
        actual = None
        if outside:
            before = prior["frame"][-1]
            aligned = receipt_boundary(event, prior, response) == "continuous" and all(
                len(frame) == len(before) and all(len(a) == len(b) for a, b in zip(frame, before))
                for frame in response["frame"])
            probe = dict(definition=definition, evidence=origin["evidence"], origin=origin["question"],
                         family=proof["structure"]["family"], operand=query["operand"], reads=query["reads"],
                         cell=None, expected=query["value"])
            if numeric_scope is not None:
                probe["numeric_scope"] = numeric_scope
            actual, _ = read_output_observation_port(probe, event, prior, response, proofs, receipt, cache, aligned)
        results = []
        for rival in expected["rivals"]:
            status = "both_refuted"
            if not outside:
                status = "training_group"
            elif actual is None:
                status = "unread"
            elif actual == query["value"]:
                status = "retained_supported"
            elif actual == rival["expected"]:
                status = "omitted_supported"
            results.append(dict(column=rival["column"], status=status))
        result = dict(group=group, actual=actual, results=results)
    if row.get("residual_omissions") != result:
        raise ValueError("Residual omission comparison disagrees with the original receipt or confirmation group")
    return result


def residual_omission_probe(query):
    comparison = query["residual_omissions"]
    head = query["output_reads"][0]
    scope = semantic_digest(["residual_omission", query["definition_version"], query["context"], query["port"],
                             head["scope"], query["value"], comparison["values"], comparison["baseline"],
                             [[r["column"], r["expected"]] for r in comparison["rivals"]]])
    return dict(scope=scope, query=query["query_ref"], definition=head["definition"])


def checked_residual_omission_offers(decision, event, prior, observed, *, residual_routes=None, prediction=None):
    from tests.bench.v14_computation_process import digest

    arbitration = decision.get("task_arbitration") or {}
    offers = {}
    scopes = set()
    for p in arbitration.get("candidates", ()):
        probe = p.get("residual_omission_probe")
        if probe is None and p.get("reason") != "test_residual_omission":
            if "prepared_residual_omission" in p:
                raise ValueError("Preparation receipt lacks its residual omission question")
            continue
        if observed is None or not isinstance(probe, dict) or set(probe) != {"scope", "query", "definition"}:
            raise ValueError("Residual omission offer lacks its declared experiment contract")
        question = semantic_digest(["effect_discrimination", ["residual_omission", probe["scope"]]])
        domain = dict(unit="excluded_models", target=probe["definition"])
        action = p["action"]
        if (probe["scope"] in observed or probe["scope"] in scopes or p["question"] != question
                or p["source"] != "effect_discrimination" or p["reason"] != "test_residual_omission"
                or p["subject"] != [probe["definition"]] or p["control"] is not False or p["ready"] is not True
                or p["contrast"] is not True or p["unit"] != "excluded_models" or p["separation"] != 1
                or p["comparison_domain"] != domain or p["comparison_scope"] != digest(domain)
                or action["id"] not in prior["available_actions"]
                or action["id"] == 6 and any(type(action.get(k)) is not int or not 0 <= action[k] < 64 for k in ("x", "y"))):
            raise ValueError("Residual omission offer changed its scope, eligibility or comparison measure")
        scopes.add(probe["scope"])
        route = p.get("prepared_residual_omission")
        if route is not None:
            previous = (residual_routes or {}).get(event["before_ref"], {})
            prepared = previous.get(probe["scope"])
            branched = prepared is not None and "policy_sha256" in prepared
            terminal = prepared is not None and (
                prepared["policy"]["nodes"][str(prepared["next_node"])]["action"] is None if branched
                else len(prepared["steps"]) == 1)
            if not terminal:
                raise ValueError("Residual offer did not reach its prepared public input")
            goal = prepared["question"]
            expected = dict(scope=probe["scope"],observation=goal["residual"]["observation"],
                            executed=[*prepared["executed"],event["before_ref"]])
            if branched:
                expected["policy_sha256"] = prepared["policy_sha256"]
            if action != goal["action"] or route != expected:
                raise ValueError("Residual offer changed its original preparation receipts")
        offers[question] = p
    selected = arbitration.get("choice") or {}
    if selected.get("reason") == "test_residual_omission" and selected != offers.get(selected["question"]):
        raise ValueError("Selected residual omission question was never offered")
    served = set(arbitration.get("served", ())) & offers.keys()
    contracts = [c for c in decision.get("question_contracts", ())
                 if "residual_omission_probe" in c or "prepared_residual_omission" in c
                 or c["reason"] == "test_residual_omission"]
    if {c["question"] for c in contracts} != served or len(contracts) != len(served):
        raise ValueError("Residual omission offers changed their frozen service contracts")
    declarations = {q["query_ref"]: q for q in decision.get("effect_declarations", ())}
    for c in contracts:
        offer = offers[c["question"]]
        probe = offer["residual_omission_probe"]
        query = declarations.get(probe["query"], {})
        if (c.get("residual_omission_probe") != probe or c["queries"] != [probe["query"]]
                or any(c[k] != offer[k] for k in ("source", "reason", "action", "subject"))
                or c["action"] != event["action"] or c["before_ref"] != event["before_ref"]
                or not query.get("residual_omissions") or residual_omission_probe(query) != probe):
            raise ValueError("Residual omission service lost its original bound predictions")
        route = offer.get("prepared_residual_omission")
        if c.get("prepared_residual_omission") != route or (route is not None and
                not {route["observation"], *route["executed"]} <= set((prediction or {}).get("event_reads", ()))):
            raise ValueError("Residual omission service lost its original preparation reads")
    return bool(contracts)


def checked_typed_control_validations(decision, queries, feedback, updates, event, groups, results):
    reason = "validate_typed_effect_control"
    arbitration = decision.get("task_arbitration") or {}
    offers = [p for p in arbitration.get("candidates", ()) if p.get("reason") == reason]
    contracts = [c for c in decision.get("question_contracts", ()) if c.get("reason") == reason]
    if not (offers or contracts):
        return
    if results is None or groups is None or feedback is None:
        raise ValueError("Typed effect validation has no independent control evidence ledger")
    if any(p["source"] != "effect_discrimination" or p["control"] is not False for p in offers):
        raise ValueError("A typed effect validation experiment was offered as qualified control")
    for contract in contracts:
        refs = contract["queries"]
        if not refs or refs != sorted(set(refs)) or not set(refs) <= queries.keys():
            raise ValueError("Typed effect validation lacks its complete frozen binding")
        claims = sorted((queries[r] for r in refs), key=lambda q: q["port"])
        first = claims[0]
        marker = (first.get("expression") or {}).get("joint_output")
        joint = first.get("joint_prediction")
        ports = list(joint_required_ports(marker)) if marker else [1]
        identity = ["typed_effect_control", [[q[k] for k in ("port","definition","qualification")] for q in claims]]
        matched = [p for p in offers if p["question"] == contract["question"] and p["action"] == event["action"]]
        if (contract["source"] != "effect_discrimination" or contract["action"] != event["action"] or
                contract["before_ref"] != event["before_ref"] or contract["subject"] != identity or
                contract["question"] != semantic_digest(["effect_discrimination", identity]) or
                not any(p["subject"] == identity and p.get("validation_queries") == [q["query_ref"] for q in claims]
                        for p in matched) or [q["port"] for q in claims] != ports or
                (marker and (not joint or "row" not in joint or "alternatives" in joint)) or
                any(q["semantics"] != "sufficient" or q["guard"] != "proven" or q["holds"] is not True or
                    not q.get("qualification_origin") or not q.get("output_reads") or
                    (q.get("expression") or {}).get("joint_output") != marker or q.get("joint_prediction") != joint or
                    any(q[k] != first[k] for k in ("definition_version","semantic_digest","predicate","context")) or
                    q["before_ref"] != event["before_ref"] or q["action"] != event["action"] for q in claims)):
            raise ValueError("Typed effect validation changed its prediction, command or necessary outputs")
        keys = [(q["definition"], q["qualification"]) for q in claims]
        old = [(feedback.get(key) or {}).get("control_validation") for key in keys]
        if (all(old) and not any(q["output_revalidation"] for q in claims) and
                len({o["event"] for o in old}) == 1):
            raise ValueError("A typed effect validation experiment already had scoped control evidence")
        ref = event["event_id"]
        current = [updates.get(key) or {} for key in keys]
        training = [q["reads"][:q["qualification_origin"]["read_count"]] for q in claims]
        if any(r.get("event") == ref and r.get("status") == "refuted" for r in current):
            result = ("resolved", "effect_control_refuted")
        elif not all(r.get("event") == ref and r.get("status") == "supported" for r in current):
            result = ("pending", "effect_control_unread")
        elif any(not outside_confirmation_sources(groups, ref, reads) for reads in training):
            result = ("pending", "effect_control_training_group")
        elif all((v := r.get("control_validation")) and v["event"] == ref and v["query"] == q["query_ref"]
                 for q, r in zip(claims, current)):
            result = ("resolved", "effect_control_validated")
        else:
            result = ("pending", "effect_control_unread")
        results[contract["question"]] = result


def checked_query_contracts(decision, check, prediction, event, prior, response, earlier, *, question_effects=None,
                            require_image=False, require_base_outputs=False, typed_output_feedback=None,
                            require_typed_output_reads=False, learn_typed_outputs=True, read_joint_certificate=None,
                            joint_output_gains=None, control_groups=None, read_training=None, typed_control_gains=None,
                            require_training_ancestry=False, require_parent_comparisons=False,
                            residual_receipt=None, validate_residual_proof=None, residual_omission_readings=None,
                            typed_control_validations=None, joint_control_receipt=False, revalidate_output_head=False,
                            joint_count_public=None):
    if "adopted_proofs" not in decision:
        if check.get("joint_output_gains"):
            raise ValueError("Joint learning lacks its frozen dispatch declarations")
        if any("residual_omissions" in row for row in check.get("effect_query_checks", ())):
            raise ValueError("Residual omission comparison lacks its frozen dispatch declarations")
        return [], []
    choice = (decision.get("task_arbitration") or {}).get("choice", {})
    frozen = prediction.get("predicted_values", {})
    queries = {q["query_ref"]: q for q in decision.get("effect_declarations", [])}
    if any(isinstance(q.get("expression"),dict) and q["expression"].get("joint_links") for q in queries.values()):
        check_joint_open_reads(queries.values())
    trials = (decision.get("public_relation_task") or {}).get("transitions", [])
    endpoint = {q["query_ref"]: q for t in trials for q in t.get("query_refs", [])}
    adopted = set()
    control_proofs = {}
    for proof in decision["adopted_proofs"]:
        ref = proof["query_ref"]
        q = endpoint[ref] if proof["kind"] == "endpoint" else queries[ref]
        if (proof != frozen.get("control-proof-"+ref) or proof["before_ref"] != event["before_ref"] or
                proof["action"] != event["action"] or proof["question"] != choice.get("question") or
                proof["consumer"] != choice.get("source") or choice.get("control") is not True or
                (proof["kind"]=="endpoint" and "domain_ref" in q and proof.get("domain_ref")!=q["domain_ref"]) or
                (proof["kind"]=="endpoint" and "variable" in q and
                 any(proof.get(k)!=q[k] for k in ("variable","predicted_value"))) or
                (proof["kind"]=="endpoint" and q.get("slot") is not None and
                 (proof.get("slot")!=q["slot"] or not q["slot"]["qualified"])) or
                (proof["kind"]=="effect" and "qualification" in q and
                 (proof.get("qualification")!=q["qualification"] or proof.get("definition")!=q["definition"])) or
                any(proof[k] != q[k] for k in ("definition_version","semantic_digest","operand","phase","window","before_ref","context"))):
            raise ValueError("Control proof differs from the winning proposal or its frozen prediction")
        adopted.add(ref)
        control_proofs[ref] = proof
    policy = decision.get("policy") or {}
    operation=policy.get("operation")
    if (choice.get("source")=="public_goal" and choice.get("control") is True and policy.get("status")=="ready" and
            "control_use" not in choice and
            (operation=="regress_public_endpoint" or operation=="repair_program_interface" and "endpoint_queries" in policy)):
        tickets=policy["endpoint_queries"]
        if tickets and all("required_ports" in t for t in tickets):
            required={(t["key"],t["version"],t["signature"],semantic_digest(op)) for t in tickets for op in t["required_ports"]}
            actual={(t["key"],t["version"],t["signature"],semantic_digest(q["operand"]))
                    for t in trials for q in t.get("query_refs", ())
                    if q["query_ref"] in adopted and q["independent"] and q["window"]=="final"
                    and (q["slot"]["qualified"] if q.get("slot") else t["supported_here"])}
            if (any(not t["required_ports"] for t in tickets) or actual!=required or
                    len(adopted)!=len(required) or adopted-set(endpoint)):
                raise ValueError("Ready endpoint goal lacks its complete set of necessary frozen ports")
    if any(frozen.get("question-"+c["question"])!=c for c in decision.get("question_contracts",())):
        raise ValueError("Served question differs from its pre-command contract")
    surveys={p["question"]:p["survey_scope"] for p in (decision.get("task_arbitration") or {}).get("candidates",())
             if "survey_scope" in p and p["action"]==event["action"]}
    for c in decision.get("question_contracts",()):
        check_base_model_service(decision.get("task_arbitration") or {},c,queries,event,required=require_base_outputs)
        if c["question"] in surveys:
            probe=c.get("spatial_probe") or {}
            if c["reason"]!="inspect_unseen_neighborhood" or not probe.get("survey") or probe.get("scope")!=surveys[c["question"]]:
                raise ValueError("Survey question lost its frozen viewpoint measurement")
        if c["source"]=="spatial" and len(c["subject"])==3 and not c.get("spatial_probe"):
            raise ValueError("Declared spatial question lacks its frozen role and observation window")
        model=c.get("model")
        if model:
            name=model["kind"]+"_prediction"
            forecast=decision.get(name) or {}
            target=forecast.get("model_ref")
            if model.get("ticket"):
                matches=[t for t in forecast.get("future_tests",()) if t["id"]==model["ticket"]]
                if len(matches)!=1:
                    raise ValueError("The frozen history request lacks its multi-step forecast")
                target=matches[0]["model_ref"]
            if (forecast.get("digest")!=model["digest"] or target!=model["model_ref"] or
                    frozen.get(name)!=model["digest"] or forecast.get("before_ref")!=event["before_ref"] or
                    forecast.get("action")!=event["action"]):
                raise ValueError("Scientific question lost its pre-dispatch model prediction")
    facts, control_changes = [], []
    open_reads = {"previous_action":(prior or {}).get("action_input",{}).get("id")}
    contracts=check.get("effect_query_checks", [])
    joint_validations = (joint_control_receipt_queries(queries.values(), contracts, event["event_id"], control_groups)
                         if joint_control_receipt and control_groups is not None else ())
    omission_queries = {c["residual_omission_probe"]["query"] for c in decision.get("question_contracts", ())
                        if "residual_omission_probe" in c}
    if typed_output_feedback is not None:
        def typed(q):
            expression = q.get("expression")
            return isinstance(expression, dict) and expression.get("kind") == "typed_before_rows"
        outputs = {ref for ref, q in queries.items() if typed(q)}
        required_outputs = outputs & adopted
        if require_typed_output_reads:
            frozen_outputs = {k[6:] for k, q in frozen.items() if k.startswith("claim-") and typed(q)}
            if frozen_outputs != outputs:
                raise ValueError("Typed declarations differ from their original forecast")
            required_outputs = outputs
        if not required_outputs <= {row["query_ref"] for row in contracts}:
            raise ValueError("A typed output lacks its original receipt query")
    typed_updates, joint_updates, joint_inputs = {}, {}, {}
    numeric_scopes = {}
    component_views = {}
    port_reads = None
    from scripts.v21_question_readings import (
        check_numeric_receipt, checked_missing_count, count_residual, joint_count_owners, measured_base,
    )
    published = {ref for c in decision.get("question_contracts", ())
                 if c["source"] == "base" and c["reason"] == "published_joint_effects"
                 for ref in c["queries"]}
    incomplete_counts = None
    joint_counts = None
    event_reads = set(prediction.get("event_reads", ()))
    scope_keys = set(prediction.get("query_scope", ()))
    def numeric_groups(index):
        from tests.bench.v14_numeric_process import components
        if index not in component_views:
            component_views[index]=components(prior["frame"][-1] if index==-1 else response["frame"][index])
        return component_views[index]
    for row in contracts:
        q = queries[row["query_ref"]]
        ref = semantic_digest(dict(definition_version=q["definition_version"], obligation={"definition":q["definition"],"port":q["port"]},
            binding=q["operand"],before_ref=event["before_ref"],action=event["action"],context=q["context"],window=q["window"],phase=q["phase"]))
        pre = frozen.get("claim-"+ref, {})
        if (ref != q["query_ref"] or q["action"] != event["action"] or q["before_ref"] != event["before_ref"] or
                q["definition_version"] != row["definition_version"] or q["semantic_digest"] != row["semantic_digest"] or
                ("qualification" in q and (pre.get("qualification")!=q["qualification"] or row.get("qualification")!=q["qualification"])) or
                any(pre.get(k) != q[k] for k in ("value","holds","channel","definition_version","before_ref","phase","window"))):
            raise ValueError("Query changed between forecast and receipt")
        if q.get("open_owner") is not None and (
                pre.get("open_owner")!=q["open_owner"] or pre.get("expression")!=q["expression"]):
            raise ValueError("Open output changed its original condition owner or expression")
        if q.get("joint_prediction") != pre.get("joint_prediction"):
            raise ValueError("Joint output changed between forecast and receipt")
        key=q.get("numeric_scope")
        numeric_scope=frozen.get("numeric-scope-"+key) if key else None
        expression=q.get("expression")
        typed_quantity=(isinstance(expression,dict) and expression.get("kind")=="typed_before_rows" and
                        expression.get("family") in QUANTITY_OUTPUT_ATOMS)
        check_open_effect_value(q,prior["frame"][-1],open_reads,require_image=require_image,numeric_scope=numeric_scope)
        if q.get("joint_prediction") is not None:
            joint_inputs[ref] = open_reads["selected_relation_tables"]
            if "scope" in q["joint_prediction"]:
                if not row.get("observable") and row.get("raw_value") is not None:
                    raise ValueError("Scoped joint output declared a raw value for a missing observation")
                if typed_quantity:
                    from tests.bench.v14_numeric_process import compare_numeric
                    compare_numeric(q,row,prediction,earlier,prior,response,event["action"],
                                    open_reads["previous_action"],numeric_groups,numeric_scopes)
                elif expression.get("kind") == "typed_before_rows" and expression.get("family") in ("translation", "pigment"):
                    check_scoped_joint_visual(q,row,event,prior,response,numeric_groups)
                else:
                    raise ValueError("Scoped joint output lacks an independent port reader")
        head = None if typed_output_feedback is None else checked_typed_output_revalidation(
            q, pre, prior, open_reads, typed_output_feedback, adopted=ref in adopted,
            required=require_typed_output_reads, include_head=revalidate_output_head)
        training = ()
        if control_groups is not None:
            evidence = typed_output_feedback.get((q["definition"], q["qualification"])) if head is not None else None
            training = checked_typed_control_source(q,pre,head,evidence,control_proofs.get(ref),prediction,event,earlier,
                control_groups,read_training,require_training_ancestry=require_training_ancestry,cache=open_reads)
        parents = checked_parent_predictions(q,pre,open_reads,read_training,required=require_parent_comparisons)
        if parents and row["event"] != event["event_id"]:
            raise ValueError("Parent comparison moved to a different confirmed event")
        omission = None
        if residual_receipt is not None or any("residual_omissions" in entry for entry in (q, pre, row)):
            if q.get("residual_omissions") is not None and not set(q["reads"]) <= set(prediction["event_reads"]):
                raise ValueError("Residual omission comparison omitted its frozen event reads")
            omission = checked_residual_omissions(q, pre, row, event, prior, response, open_reads, numeric_scope, training,
                                                  control_groups, read_training, residual_receipt, validate_residual_proof)
            if omission is not None and residual_omission_readings is not None:
                residual_omission_readings[ref] = omission
        measured_omission = (ref in omission_queries and omission is not None and omission["actual"] is not None
                             and row.get("observation_reason") != "original_program_output")
        if (row.get("observation_reason") == "residual_omission_observation") != measured_omission:
            raise ValueError("Residual omission used an output without its frozen experiment and original reading")
        if measured_omission:
            value = omission["actual"]
            effect = value == q["value"]
            answer = "supported" if effect else "refuted"
            if (row.get("actual") != value or row.get("raw_value") != value or row.get("raw_effect") is not effect
                    or row.get("observable") is not True or row.get("independent") is not True
                    or row.get("applicability") != "applicable" or row["status"] != answer or row["agreement"] != answer):
                raise ValueError("Residual omission's effect verdict differs from its scoped reading")
        original_output = False
        if row.get("observation_reason")=="original_program_output":
            observed=checked_original_program_output(q,row,decision,check,prediction,event,prior,response,adopted)
            original_output = True
            if question_effects is not None:
                question_effects[ref]=observed
        if (question_effects is not None and q.get("numeric_scope") and q["window"]=="final" and
                q["phase"]==-1 and q["holds"] is not None and
                row.get("observable") is False and q["reads"] and receipt_boundary(event,prior,response)=="continuous"):
            from tests.bench.v14_numeric_process import compare_numeric
            key=q["numeric_scope"]
            original=prior.get("action_input",{}).get("id")
            compare_numeric(q,row,prediction,earlier,prior,response,event["action"],original,numeric_groups,numeric_scopes)
            raw=numeric_scopes[key][2]
            if raw is None:
                if (row.get("raw_value") is not None or row.get("raw_effect") is not None or
                        row.get("agreement")!="unknown" or row["status"]!="unknown" or row.get("event")!=event["event_id"]):
                    raise ValueError("Unobservable numeric query asserted a measured value")
                question_effects[ref]="unknown"
            elif row.get("observation_reason") == "local_receipt_incomplete":
                if incomplete_counts is None:
                    incomplete_counts = count_residual(check.get("evidence"), event, prior, response, numeric_groups)
                if incomplete_counts:
                    if joint_counts is None:
                        joint_counts = joint_count_owners(queries.values())
                    if pending := checked_missing_count(q, pre, row, event, scope_keys, event_reads, numeric_scope, joint_counts):
                        question_effects[ref] = pending
        if (question_effects is not None and ref in published and key and not typed_quantity
                and row.get("observation_reason") == "observed" and row.get("independent") is True
                and isinstance(expression, dict) and expression.get("code") is not None
                and receipt_boundary(event, prior, response) == "continuous"):
            from tests.bench.v14_numeric_process import compare_numeric
            check_numeric_receipt(q, pre, row, event, scope_keys, event_reads)
            compare_numeric(q, row, prediction, earlier, prior, response, event["action"],
                            open_reads["previous_action"], numeric_groups, numeric_scopes)
            question_effects[ref] = measured_base(q, row, numeric_scopes[key][2])
        positive_guard = q["guard"] == "proven"
        negative_total = (question_effects is not None and q["guard"] == "disproven" and
                          q.get("semantics") == "total" and q["holds"] is False)
        if row["status"] not in ("supported","refuted") or not (positive_guard or negative_total) or q["window"] != "final":
            checked_parent_comparison(q,row,parents,None,control_groups,training)
            continue
        if negative_total and any(pre.get(k) != q[k] for k in ("guard","semantics")):
            raise ValueError("Negative total forecast changed its frozen qualification")
        if typed_quantity:
            from tests.bench.v14_numeric_process import compare_numeric, numeric_port_role
            if receipt_boundary(event,prior,response)!="continuous":
                raise ValueError("Typed quantity was qualified across a scene boundary")
            compare_numeric(q,row,prediction,earlier,prior,response,event["action"],
                            open_reads["previous_action"],numeric_groups,numeric_scopes)
            role = numeric_port_role(numeric_scope,prior["frame"][-1],numeric_groups(-1))
        else:
            if port_reads is None:
                port_reads = PublicPortReads(prior["frame"][-1], response["frame"][-1])
            role = port_reads.read(q, row)
        if parents and not (role or original_output or (q.get("joint_prediction") or {}).get("scope")):
            raise ValueError("Parent comparison lacks its independently measured output")
        distinctions = checked_parent_comparison(q,row,parents,row.get("raw_value"),control_groups,training)
        if head is not None and learn_typed_outputs and positive_guard and q["holds"] is True and (
                role or original_output) and q["reads"] and set(q["reads"]) <= earlier:
            if row["event"] != event["event_id"] or row["applicability"] != "applicable":
                raise ValueError("Typed output feedback moved to a different confirmed scope")
            update = dict(status=row["status"], event=event["event_id"], sequence=event["sequence"])
            if control_groups is not None:
                retained = None if evidence is None else evidence.get("control_validation")
                validation = None if row["status"]=="refuted" else retained
                if joint_control_receipt and expression.get("joint_output"):
                    eligible = ref in joint_validations
                else:
                    eligible = (row["status"]=="supported" and (row.get("independent") or expression.get("joint_output")
                                and row["joint_status"]=="established")
                                and outside_confirmation_sources(control_groups,event["event_id"],training))
                if eligible:
                    validation = dict(event=event["event_id"],query=ref,sequence=event["sequence"],
                                      group=control_groups.get(event["event_id"],event["event_id"]))
                    if distinctions:
                        validation["parent_distinctions"] = distinctions
                update["control_validation"]=validation
                pending = bool(q["output_revalidation"])
                original = None if pending else retained
                current = None if pending and validation==retained else validation
                if q["semantics"]=="sufficient" and (original is None)!=(current is None):
                    control_changes.append(dict(query_ref=ref,definition=q["definition"],qualification=q["qualification"],
                                                previous=original,current=current))
            if isinstance(expression,dict) and expression.get("joint_output") and row["status"] == "supported":
                joint_updates[ref] = ((q["definition"], q["qualification"]), dict(update, joint=True))
            else:
                typed_updates[q["definition"], q["qualification"]] = update
            if row["status"] == "refuted" and q["semantics"] == "sufficient":
                key = head["definition"], head["scope"]
                if ref > typed_updates.get(key, {}).get("query", ""):
                    typed_updates[key] = dict(update, query=ref)
        if role and q["reads"] and set(q["reads"]) <= earlier:
            if positive_guard:
                facts.append(dict(role,ref=ref,version=q["definition_version"],semantics=q["semantic_digest"],
                                  port=q["port"],context=q["context"],status=row["status"],adopted=ref in adopted,reads=q["reads"]))
            if question_effects is not None and row.get("independent") is True:
                question_effects[ref] = row["status"]
    gains = []
    joint = checked_typed_joint_queries(queries, contracts, facts, adopted, earlier, typed_output_feedback,
                                        read_certificate=read_joint_certificate,before_inputs=joint_inputs,
                                        receipt=(prior,event,response,question_effects,learn_typed_outputs),gains=gains)
    if joint_count_public is not None:
        from tests.bench.v18_joint_count_consumers import checked_joint_counts

        checked_joint_counts(joint_count_public, queries.values(), prediction, event, prior,
                             read_certificate=read_joint_certificate, before_inputs=joint_inputs)
    if joint_output_gains is not None or "joint_output_gains" in check:
        if gains and read_joint_certificate is None:
            raise ValueError("Joint learning lacks the original joint definition")
        if check.get("joint_output_gains", []) != sorted(gains, key=lambda r:r["scope"]):
            raise ValueError("Joint learning does not match the independently recalculated change of prediction")
        if joint_output_gains is not None:
            joint_output_gains.extend(gains)
    if typed_output_feedback is not None:
        typed_updates.update(joint_updates[ref] for ref in joint if ref in joint_updates)
    if typed_control_validations is not None:
        checked_typed_control_validations(decision, queries, typed_output_feedback, typed_updates, event, control_groups,
                                          typed_control_validations)
    if typed_output_feedback is not None:
        typed_output_feedback.update(typed_updates)
    if control_groups is not None or "typed_control_gains" in check:
        verified = [row for row in control_changes if row["query_ref"] not in joint_updates or row["query_ref"] in joint]
        if check.get("typed_control_gains", []) != verified:
            raise ValueError("Typed control qualification changed without its original held-out result")
        if typed_control_gains is not None:
            typed_control_gains.extend(verified)
    return facts, sorted(adopted)


def revision_ports(facts, uses, decision, check, prediction, event, prior, response, earlier, previous_action, used_versions, watched=(), requested=()):
    """Read the scoped numerical proofs used by control, or a later counterexample to such a proof."""
    from tests.bench.v14_numeric_process import compare_numeric, components, numeric_port_role
    existing = {r["ref"] for r in facts}
    uses = set(uses)
    rejected = {ref for change in check.get("revisions", ()) for ref in change.get("refuted_queries", ())}
    declared = {q["query_ref"]:q for q in decision.get("effect_declarations", ())
                if q.get("numeric_scope") and (q["query_ref"] in uses or q["query_ref"] in requested or
                    (q["definition_version"],q["semantic_digest"],q["port"]) in watched or q["query_ref"] in rejected and (q["definition_version"],q["semantic_digest"],q["port"]) in used_versions)}
    if not declared:
        return facts
    frames = {-1:prior["frame"][-1], len(response["frame"])-1:response["frame"][-1]}
    by_frame, local, bindings = {}, {}, {}
    def groups(index):
        if index not in by_frame:
            by_frame[index] = components(frames[index])
        return by_frame[index]
    result = list(facts)
    for measured in check.get("effect_query_checks", ()):
        ref = measured["query_ref"]
        q = declared.get(ref)
        if (not q or ref in existing or q["guard"] != "proven" or q["window"] != "final" or
                measured.get("applicability") != "applicable" or measured.get("agreement") not in ("supported","refuted")
                or measured["agreement"] != measured["status"] or not q["reads"]):
            continue
        compare_numeric(q,measured,prediction,earlier,prior,response,event["action"],previous_action,groups,local)
        scope = prediction["predicted_values"]["numeric-scope-"+q["numeric_scope"]]
        if q["numeric_scope"] not in bindings:
            bindings[q["numeric_scope"]] = numeric_port_role(scope,frames[-1],groups(-1))
        result.append(dict(bindings[q["numeric_scope"]],ref=ref,version=q["definition_version"],
                           semantics=q["semantic_digest"],port=q["port"],context=q["context"],status=measured["agreement"],
                           adopted=ref in uses,reads=q["reads"]))
    return result


def check_slot_receipt(t, q, r, settlement, event, frozen, old_colors, raw, absolute, slot_history):
    """Independently verify the exact local source, target and earlier confirmed use."""
    slot, op = q["slot"], q["operand"]
    index, target, sources = op[1]-1, tuple(op[2]), op[3]
    inputs = t["expected"]["ports"]
    rule = t["domain_definition"]["rule"]
    if not (op[0]=="slot" and q["independent"] and 0<=index<len(inputs) and
            len(sources)==1 and 1<=sources[0]<=len(inputs) and list(target)==inputs[index]["box"] and
            sources==inputs[index]["sources"]==[j+1 for j,cls in enumerate(rule["source"]) if cls==rule["target"][index]] and
            all(absolute(box)==tuple(p["box"]) for box,p in zip(rule["boxes"],inputs,strict=True))):
        raise ValueError("Independent slot does not refer to a unique original input role")
    colors=[old_colors.get(tuple(p["box"])) for p in inputs]
    source_box=inputs[sources[0]-1]["box"]
    expected=colors[sources[0]-1]
    scope=semantic_digest([t["key"],t["signature"],q["context"],event["action"],op,source_box,expected,q["window"],q["phase"]])
    earlier=slot_history.get(scope)
    withdrawn=earlier is not None and earlier["status"]=="withdrawn"
    qualified=(rule.get("program") is None and not withdrawn and (t["supported_here"] or earlier is not None))
    if (expected is None or semantic_digest(colors)!=t["signature"] or slot["source"]!=sources[0] or slot["box"]!=source_box or
            slot["expected"]!=expected or slot["scope_ref"]!=scope or slot["evidence"]!=earlier or
            slot["qualified"]!=qualified or q["expected"]!=(None if withdrawn else expected) or
            frozen.get("endpoint-slot-"+q["query_ref"])!=slot or r.get("slot")!=slot or
            (earlier is not None and not {earlier["before_ref"],earlier["event"]}<=set(t["reads"]))):
        raise ValueError("Slot qualification differs from its original bound source or earlier observation")
    outcome="unknown" if withdrawn or raw is None else "supported" if raw==expected else "refuted"
    agreement={"unknown":"unresolved","supported":"established","refuted":"refuted"}[outcome]
    state=earlier["status"] if earlier is not None else "unknown"
    next_state="withdrawn" if outcome=="refuted" else "supported" if outcome=="supported" else state
    if (r["raw_value"]!=raw or r["observable"]!=(raw is not None) or r["agreement"]!=agreement or
            settlement!=dict(query_ref=q["query_ref"],scope_ref=scope,outcome=outcome,previous=state,current=next_state)):
        raise ValueError("Slot evidence lifecycle differs from its original scoped receipt")
    if next_state!=state:
        slot_history[scope]=dict(status=next_state,before_ref=event["before_ref"],event=event["event_id"],query_ref=q["query_ref"])


def check_slot_program(ticket, rule):
    """Rebuild the two distance columns from the declared public geometry."""
    program = rule.get("program")
    if program != ticket.get("slot_program"):
        raise ValueError("Slot prediction changed the landmark definition")
    if program is None:
        return
    boxes = rule["boxes"]
    points = [(left, top) for left, top, _, _ in boxes]
    nodes = set(range(1, len(points)+1))
    if (ticket["supported_here"] or len(nodes)<2 or len(set(points))!=len(points) or
            len({(r-left, b-t) for left,t,r,b in boxes})!=1 or rule["source"]!=sorted(nodes) or
            sorted(rule["target"])!=sorted(nodes)):
        raise ValueError("Invalid or prematurely qualified landmark hypothesis")
    distances = {(i, j): (x-u)**2+(y-v)**2 for i,(x,y) in enumerate(points,1)
                 for j,(u,v) in enumerate(points,1) if i!=j}
    minimum = min(distances.values())
    edges = {p for p, distance in distances.items() if distance==minimum}
    def depths(start):
        seen, layer, result = set(), {start}, {}
        for distance in range(len(nodes)):
            result.update((k,distance) for k in layer)
            seen.update(layer)
            layer = {j for i,j in edges if i in layer} - seen
            if not layer:
                break
        if seen!=nodes:
            raise ValueError("Disconnected slot landmarks")
        return result
    def coordinates(pair):
        if tuple(pair) not in edges:
            raise ValueError("Slot landmarks are not adjacent")
        a,b = map(depths, pair)
        keys = {i:(a[i],b[i]) for i in nodes}
        if len(set(keys.values()))!=len(keys):
            raise ValueError("Nonunique slot coordinates")
        return keys
    source, target = coordinates(program["source"]), coordinates(program["target"])
    image = dict(enumerate(rule["target"],1))
    if (any(source[image[i]]!=target[i] for i in nodes) or
            any((image[i],image[j]) not in edges for i,j in edges)):
        raise ValueError("Slot output differs from its executable relation")


def checked_slot_rebound(ticket, domain, level, colors, absolute):
    rebound = ticket["rebound"]
    origin, transfer = rebound["definition"], ticket["transfer"]
    source, bound, current = origin["rule"], transfer["rule"], domain["rule"]
    boxes = bound["boxes"]
    if (origin["rule_type"] != "SlotTransfer" or not boxes or len(boxes) != len(source["boxes"]) or
            len({tuple(box) for box in boxes}) != len(boxes) or current["boxes"] != boxes or
            not all(absolute(box) in colors for box in boxes) or
            semantic_digest(origin) != rebound["domain_ref"] or origin["key"] != rebound["source"] or
            ticket["key"] == rebound["source"] or
            transfer["source"] != rebound["source"] or transfer["source_level"] != rebound["level"] or
            rebound["level"] == level or origin["phase"] != domain["phase"] or
            not transfer["source_reads"] or not set(transfer["source_reads"]) <= set(ticket["reads"]) or
            transfer["binding"] != [boxes, source["source"], source["target"]] or
            source.get("program") != bound.get("program") or bound.get("program") != current.get("program") or
            ticket["key"] != semantic_digest(["rebound-intension", rebound["source"], level, transfer["binding"]])):
        raise ValueError("Source slot permutation did not bind to the new public geometry")
    offset = tuple(boxes[0][i] - source["boxes"][0][i] for i in range(2))
    if any([v + offset[i % 2] for i, v in enumerate(old)] != new
           for old, new in zip(source["boxes"], boxes, strict=True)):
        raise ValueError("Slot members do not share the same public coordinate mapping")
    classes = {}
    for side in ("source", "target"):
        if source[side] != bound[side] or len(current[side]) != len(boxes):
            raise ValueError("Slot mapping changed the source classes before local confirmation")
        for new, old in zip(current[side], bound[side], strict=True):
            if classes.setdefault(new, old) != old:
                raise ValueError("Locally refined slot classes cross a source interface")
    if Counter(current["source"]) != Counter(current["target"]):
        raise ValueError("Rebound slot classes have no compatible permutation")
    return rebound["domain_ref"]


def transition_condition_scene(frame, action):
    from tests.bench.v14_numeric_process import components, rectangles, shape
    groups = components(frame)
    origin = (action["x"], action["y"]) if action["id"] == 6 else (0, 0)
    forms = []
    for color, cells in groups:
        xs, ys = zip(*cells)
        box = min(xs), min(ys), max(xs), max(ys)
        forms.append((color, cells, box, shape(color, cells)))
    return origin, forms, rectangles(groups)


def transition_condition_value(atom, frame, scene, history, receipt_history=()):
    origin, forms, boxes = scene
    height, width = len(frame), len(frame[0])
    kind = atom[0]

    def absolute(box):
        return tuple(value + origin[i % 2] for i, value in enumerate(box))

    def visible(box):
        return 0 <= box[0] <= box[2] < width and 0 <= box[1] <= box[3] < height

    if kind == "rectangle":
        _, box, color = atom
        box = absolute(box)
        return boxes.get(box) == color if visible(box) else None
    if kind in ("object", "adjacent_color", "contact_count_at_least"):
        _, at, form, box, *args = atom
        box = absolute(box)
        if not visible(box):
            return None
        at = tuple(value + origin[i] for i, value in enumerate(at))
        matches = [cells for _, cells, bounds, template in forms
                   if bounds == box and bounds[:2] == at and semantic_digest(template) == form]
        if kind == "object":
            return len(matches) == 1
        if len(matches) != 1:
            return None
        if kind == "contact_count_at_least":
            from scripts.v21_endpoint_contacts import contact_count
            shift, ink, minimum = args
            if type(minimum) is not int or minimum < 1:
                raise ValueError("Invalid contact threshold")
            count = contact_count(frame, matches[0], shift, ink)
            return None if count is None else count >= minimum
        ink, = args
        return any(frame[yy][xx] == ink and (xx, yy) not in matches[0]
                   for x, y in matches[0] for xx, yy in ((x-1,y), (x+1,y), (x,y-1), (x,y+1))
                   if 0 <= yy < height and 0 <= xx < width)
    if kind in ("component_member", "color_count", "member_count"):
        _, extent, feature, *value = atom
        if extent != [height, width]:
            return None
        if kind == "color_count":
            count = sum(color == feature for color, *_ in forms)
        else:
            count = sum(semantic_digest(template) == feature for _, _, _, template in forms)
        return count > 0 if kind == "component_member" else count == value[0]
    if kind in ("public_action_suffix", "public_receipt_suffix"):
        history = history if kind == "public_action_suffix" else receipt_history
        sequence = atom[1]
        return list(history[-len(sequence):]) == sequence if len(history) >= len(sequence) else None
    raise ValueError(f"Unknown transition condition fact {kind}")


def transition_condition_truth(terms, frame, scene, history, receipt_history=()):
    uncertain = False
    for term in terms:
        value = transition_condition_value(term["atom"], frame, scene, history, receipt_history)
        if value is not None and value != term["required"]:
            return False
        uncertain |= value is None
    return None if uncertain else True


def transition_condition_language(observations, labels=None):
    """Rebuild the literal pool of the finite endpoint problem from the original scenes."""
    atoms = {}
    columns = []
    domains = defaultdict(lambda: (set(),set()))
    def add(atom):
        atoms[semantic_digest(atom)] = atom

    contact_rows = []
    for index, (frame, scene, actions, confirmations) in enumerate(observations):
        extent = (len(frame),len(frame[0]))
        offset, forms, rectangles = scene
        colors, members = Counter(),Counter()
        for box,color in rectangles.items():
            add(("rectangle",tuple(v-offset[i%2] for i,v in enumerate(box)),color))
        for color,cells,box,shape in forms:
            template = semantic_digest(shape)
            relative = tuple(v-offset[i%2] for i,v in enumerate(box))
            colors[color] += 1
            members[template] += 1
            if box not in rectangles:
                add(("object",relative[:2],template,relative))
            neighbors = {frame[yy][xx] for x,y in cells
                         for xx,yy in ((x-1,y),(x+1,y),(x,y-1),(x,y+1))
                         if 0 <= yy < extent[0] and 0 <= xx < extent[1] and frame[yy][xx] != color}
            for ink in neighbors:
                add(("adjacent_color",relative[:2],template,relative,ink))
            if labels is not None and len(neighbors) > 1:
                contact_rows.append(((relative[:2], template, relative), neighbors, labels[index], frame, cells))
        domains[extent][0].update(colors)
        domains[extent][1].update(members)
        for template in members:
            add(("component_member",extent,template))
        for kind, history in (("public_action_suffix",actions),("public_receipt_suffix",confirmations)):
            for i in range(len(history)):
                add((kind,history[i:]))
        columns.append((extent,colors,members))
    if contact_rows:
        from scripts.v21_endpoint_contacts import contact_cuts
        for atom in contact_cuts(contact_rows):
            add(atom)
    for extent,colors,members in columns:
        for kind,labels,counts in zip(("color_count","member_count"),domains[extent],(colors,members),strict=True):
            for key in labels:
                add((kind,extent,key,counts[key]))
    return [dict(atom=json.loads(json.dumps(atom)),required=required)
            for atom in atoms.values() for required in (True,False)]


def transition_condition_history(before_ref, width, receipt, allowed, *, receipts=False, command=None):
    # Legacy records have no per-command endpoint history protocol. Keep
    # their original reading for audits, without applying it to new fits.
    if command is not None and not 1 <= command <= 6:
        return []
    if receipts:
        from tests.bench.v14_computation_process import action_key, frame_identity, response_context

    actions = []
    while before_ref in allowed and len(actions) < width:
        row, actual = receipt(before_ref)
        if row["action"]["id"] == 0 or not row["before_ref"]:
            break
        _, prior = receipt(row["before_ref"])
        continuous = transition_condition_continuous if command is None else continuous_history
        if not continuous(row, prior, actual):
            break
        if receipts:
            tag = semantic_digest([response_context(actual), [frame_identity(f) for f in actual["frame"][:-1]]])
            actions.append([action_key(row["action"]), tag])
        else:
            actions.append(row["action"]["id"])
        before_ref = row["before_ref"]
    return list(reversed(actions))


def transition_condition_continuous(event, prior, actual):
    return (event["action"]["id"] != 0 and actual.get("full_reset") is not True and
            prior["state"] == "NOT_FINISHED" and
            all(prior[k] == actual[k] for k in ("game_id", "guid", "levels_completed")))


def checked_construction_sources(check, event, prior, response, *, required=False):
    from tests.bench.v14_computation_process import digest

    feedback=check.get("public_relation_feedback") or {}
    rows=feedback.get("construction_sources",())
    if not rows:
        if required:
            raise ValueError("Confirmed intervention omitted its construction source")
        return ()
    problems={q["id"]:q for q in feedback["residual_questions"]}
    original, frames=prior["frame"][-1],response["frame"]
    domain=[prior["game_id"],prior["levels_completed"],[len(original),len(original[0])]]
    boundary=receipt_boundary(event,prior,response)
    def shape(frame):
        return [len(frame),len(frame[0])]

    ids=set()
    seen=set()
    for row in rows:
        r=row["origin"]
        q=r["source_query"]
        scope=r["read_scope"]
        binding=r["before_binding"]
        version=r.get("family_version",0)
        if version not in (0,1):
            raise ValueError("Construction question has an unknown family contract")
        rule={k:v for k,v in binding.items() if k!="source_contract"} if binding is not None and version==1 else binding
        action=[event["action"]["id"],event["action"].get("x",-1),event["action"].get("y",-1)]
        if (r["kind"]!="construction_source" or r["event"]!=event["event_id"] or r["before"]!=event["before_ref"]
                or r["cutoff"]!=event["sequence"] or r["response"]!=event["response_blob"] or r["action"]!=event["action"]
                or r["domain"]!=domain or r["group"]!=feedback["confirmation_group"]
                or r["question_family"]!=digest([domain,action,scope,rule])
                or row["id"]!="construction-source/"+semantic_digest([r["event"],q]) or row["id"] in ids):
            raise ValueError("Construction source changed its original confirmation, query or command")
        ids.add(row["id"])
        reason=r["reason"]
        phase=scope["phase"]
        points=scope["points"]
        if reason=="unexplained":
            problem=problems[q]
            if any(scope[k]!=problem[k] for k in ("window","phase","points")) or r["answer"]!="changed":
                raise ValueError("Construction redefined an original residual question")
            end=frames[phase]
            if boundary!="continuous" or not all(original[y][x]==problem["old"] and end[y][x]==problem["new"] for x,y in points):
                raise ValueError("Construction residual is absent from its original phase")
            seen.add(q)
            continue
        query_source=None if binding is None else binding["source_contract"]
        if q!=digest(["construction_read",scope,query_source]):
            raise ValueError("Construction range changed its query identity")
        if scope["window"]=="all":
            if (r["answer"]!="held" or boundary!="continuous" or scope["phases"]!=list(range(len(frames)))
                    or any(f!=original for f in frames)):
                raise ValueError("A varying public phase was declared unchanged")
        elif reason=="returned_after_change":
            if (r["answer"]!="held" or boundary!="continuous" or frames[-1]!=original or
                    not any(f!=original for f in frames[:-1]) or any(shape(f)!=shape(original) for f in frames)):
                raise ValueError("A final hold lost its transient change or comparable phases")
        elif reason=="visible_effect":
            if r["answer"]!="changed" or boundary!="continuous" or all(f==original for f in frames):
                raise ValueError("A supposed visible effect did not change an ordered public read")
        elif reason=="missing_phase":
            if r["answer"]!="unread" or frames:
                raise ValueError("Construction omitted an available public phase")
        else:
            i=len(frames)-1 if phase==-1 else phase
            if not 0<=i<len(frames) or scope["extent"]!=shape(frames[i]):
                raise ValueError("Construction range changed its selected public frame")
            aligned=boundary=="continuous" and all(shape(f)==shape(original) for f in frames[:i+1])
            if scope["comparison"]=="adjacent" and i:
                aligned=shape(frames[i-1])==shape(frames[i])
            if points is None:
                if aligned or r["answer"]!="after_only":
                    raise ValueError("An adjacent construction read lost its boundary")
                continue
            def present(frame,x,y):
                return 0<=y<len(frame) and 0<=x<len(frame[y])
            in_frame=all(present(frames[i],x,y) for x,y in points)
            colors=[original[y][x] if present(original,x,y) else None for x,y in points]
            held=in_frame and aligned and all(frames[i][y][x]==v for (x,y),v in zip(points,colors))
            expected="unread" if not in_frame else "after_only" if not aligned else "held" if held else "changed"
            if r["answer"]!=expected or colors!=binding["colors"]:
                raise ValueError("Construction range used colors outside its original ordered read")
    if seen!=set(problems):
        raise ValueError("Construction discarded a confirmed residual source")
    return rows


def checked_construction_probe(contract, row, decision, prediction, event, prior, response, receipt, check_at, groups=None):
    from tests.bench.v14_computation_process import digest

    probe=contract["construction_probe"]
    expected=probe["expected"]
    refs={q["query_ref"] for q in expected}
    version=probe.get("version",0)
    arbitration=decision.get("task_arbitration") or {}
    frozen=prediction["predicted_values"]
    if (version not in (0,1) or contract["source"]!="effect_discrimination" or contract["reason"]!="observe_construction_source"
            or contract["subject"]!=probe["question_family"] or probe["before_ref"]!=event["before_ref"]
            or probe["action"]!=event["action"] or event["action"]["id"] not in prior["available_actions"]
            or version==1 and sorted(refs)!=contract["queries"]
            or contract["question"]!=semantic_digest([contract["source"],probe["id"]])
            or probe["id"]!=digest([probe["question_family"],sorted({digest([q["definition"],q["value"]]) for q in expected})])
            or len({digest(q["value"]) for q in expected})<2 or len(refs)!=len(expected)
            or frozen.get("question-"+contract["question"])!=contract
            or not any(p.get("construction_probe")==probe and p["question"]==contract["question"]
                       and p["action"]==event["action"] and p["ready"] for p in arbitration["candidates"])):
        raise ValueError("Construction probe changed its frozen regular-action question")

    source_ref, source_before=probe["training"]
    original, original_response=receipt(source_ref)
    original_check=check_at(source_ref)
    checked_construction_sources(original_check,original,receipt(source_before)[1],original_response,required=True)
    sources={s["id"]:s["origin"] for s in original_check["public_relation_feedback"]["construction_sources"]}
    source=sources.get(probe["origin"])
    before=prior["frame"][-1]
    domain=[prior["game_id"],prior["levels_completed"],[len(before),len(before[0])]]
    scope=probe["scope"]
    binding=probe["binding"]
    points=set(map(tuple,scope["points"]))
    if (source is None or source["event"]!=source_ref or source["before"]!=source_before
            or original["sequence"]>=event["sequence"] or source_before==event["before_ref"]
            or not {source_ref,source_before}<=set(prediction["event_reads"])
            or source["group"]!=probe["source_group"] or source["question_family"]!=probe["question_family"]
            or source["action"]!=event["action"] or source["domain"]!=domain or source["read_scope"]!=scope
            or source["before_binding"]!=binding or source["answer"]!="held"
            or not points or len(points)!=len(scope["points"])
            or original_response["guid"]!=prior["guid"]):
        raise ValueError("Construction probe substituted its previous original hold")

    declarations={q["query_ref"]:q for q in decision.get("effect_declarations",())}
    for value in expected:
        ref=value["query_ref"]
        claim=declarations.get(ref)
        forecast=frozen.get("claim-"+ref)
        if (claim is None or forecast is None or "claim-"+ref not in prediction["query_scope"]
                or claim["action"]!=event["action"] or claim["before_ref"]!=event["before_ref"]
                or any(claim[k]!=forecast[k] for k in ("guard","holds","value","window","phase","before_ref"))
                or claim["guard"]!="proven" or claim["holds"] is not True or claim["definition"]!=value["definition"]
                or claim["value"]!=value["value"] or claim["window"]!=scope["window"] or claim["phase"]!=scope["phase"]):
            raise ValueError("Construction probe omitted or replaced its frozen competitor")
        operand=claim.get("operand")
        if not isinstance(operand,list) or points!={tuple(p[:2]) for p in operand if isinstance(p,list) and
                len(p)==3 and all(type(v) is int for v in p)}:
            raise ValueError("Construction probe changed its competitor's frozen pixels")

    frames=response["frame"]
    phases=list(range(len(frames)))
    comparable=(bool(phases) and receipt_boundary(event,prior,response)=="continuous"
                and all(len(f)==len(before) and all(len(r)==len(before[0]) for r in f) for f in frames))
    bound=all(0<=y<len(before) and 0<=x<len(before[y]) and before[y][x]==color
              for (x,y),color in zip(scope["points"],binding["colors"]))
    reads=[]
    status="unread"
    if comparable and bound:
        status="held"
        addresses=sorted(points)
        suffix="-".join(map(str,addresses[0])) if len(addresses)==1 else semantic_digest(addresses)
        columns=[["Integer","timeless"],["Integer","timeless"],["Color","before"],["Color","after"]]
        for i, frame in enumerate(frames):
            ranges=[]
            for x,y in addresses:
                values=[x,y,before[y][x],frame[y][x]]
                witness=dict(kind="atom",parents=[],detail=["screen_transition-"+suffix,values],
                             event_reads=sorted([event["before_ref"],event["event_id"]]),
                             scope=[response["guid"],event["event_id"],f"pre-action-to-{i}","receipt-source","transition"])
                ranges.append([values,"witness-"+semantic_digest(witness)])
                if values[2]!=values[3]:
                    status="changed"
            ranges.sort(key=lambda pair: json.dumps(pair,separators=(",",":")))
            reads.append(semantic_digest([columns,True,True,True,ranges]))
    group=(decision.get("repeat_confirmation") or {}).get("group",event["event_id"])
    if groups is not None:
        group = groups.get(event["event_id"], group)
    independent=group is not None and probe["source_group"] is not None and probe["source_group"]!=group
    answer=dict(event=event["event_id"],origin=probe["origin"],status=status,independent=independent,phases=phases,reads=reads)
    if row.get("construction")!=answer:
        raise ValueError("Construction probe changed the original ordered phase readings")
    if status=="unread":
        return "pending","construction_read_unavailable"
    if not independent:
        return "pending","construction_needs_independent_receipt"
    return ("resolved","construction_hold_refuted") if status=="changed" else ("pending","construction_hold_observed")


def construction_method_ids(proof):
    from tests.bench.v14_numeric_process import construction_method_references

    return sorted({ref for use in proof.get("method_applications", ())
                   for ref in construction_method_references(use["term"])})


CONSTRUCTION_METHOD_APPLICATION = "construction-method-application/"


def expected_construction_method_lineage(declarations, frozen_proofs):
    if frozen_proofs is None:
        return {}
    lineage = {}
    for query in declarations.values():
        reads = query.get("output_reads", ())
        origin = query.get("qualification_origin")
        if not reads or origin is None:
            continue
        origins = [dict(definition=reads[0]["definition"], question=origin["question"], evidence=origin["evidence"]),
                   *origin.get("ancestor_evidence", ())]
        actual = {read["definition"] for read in reads}
        for source in origins:
            definition, question, evidence = (source[k] for k in ("definition", "question", "evidence"))
            if definition not in actual:
                continue
            try:
                proof = frozen_proofs(definition, evidence, question)
            except ValueError:
                continue
            methods = construction_method_ids(proof)
            if not methods:
                continue
            typed_method_training_reads(frozen_proofs, proof)
            problem = CONSTRUCTION_METHOD_APPLICATION + semantic_digest([question, definition, evidence, methods])
            ref = query["query_ref"]
            lineage[problem, ref, definition] = dict(problem=problem, query=ref, definition=definition,
                                                     question=question, proof=evidence, methods=methods)
    return lineage


def construction_use_coverage(decision, check, prediction, event, verified, frozen_proofs):
    """Determine expected use from the frozen publication and the actual picked read."""
    scoped = decision.get("scoped_use_version", 0) >= 2
    fields = ("problem", "query", "definition", "proof") if scoped else ("problem", "query", "definition")
    frozen = decision.get("construction_use_lineage")
    declarations = {q["query_ref"]: q for q in decision.get("effect_declarations", ())}
    method_lineage = expected_construction_method_lineage(declarations, frozen_proofs)
    if scoped:
        method_lineage = {(*key, row["proof"]): row for key, row in method_lineage.items()}
    if frozen is None and not method_lineage:
        return dict(status="historical_lineage_unavailable", expected=[], missing=[], unexpected=[], pending=[])
    frozen_rows = {}
    for row in frozen or ():
        identity = tuple(row[k] for k in fields)
        if identity in frozen_rows:
            raise ValueError("Frozen construction lineage repeated its declared output")
        if (frozen_proofs is not None and identity[0].startswith(CONSTRUCTION_METHOD_APPLICATION)
                and method_lineage.get(identity) != row):
            raise ValueError("Frozen construction method lineage differs from its dispatch publication")
        frozen_rows[identity] = row
    missing_lineage = method_lineage.keys() - frozen_rows.keys()
    question_reads = {q for c in decision.get("question_contracts", ()) for q in c["queries"]}
    adopted = {p.get("query_ref") for p in decision["adopted_proofs"]}
    outcomes = {row.get("query_ref"): row for row in check.get("effect_query_checks", ())}
    query_scope = set(prediction["query_scope"])
    reader_sources = set(prediction["event_reads"])
    expected, pending = {}, []
    for identity, row in (frozen_rows | method_lineage).items():
        _, query, definition = identity[:3]
        declaration = declarations.get(query)
        if declaration is None:
            raise ValueError("Frozen construction lineage changed its declared output")
        origin = declaration.get("qualification_origin") or {}
        direct = (origin.get("question"), origin.get("evidence")) == (row["question"], row["proof"])
        if scoped:
            direct = direct and definition == declaration["output_reads"][0]["definition"]
        ancestry = any((a["definition"], a["question"], a["evidence"]) == (definition, row["question"], row["proof"])
                       for a in origin.get("ancestor_evidence", ()))
        if (not (direct or ancestry) or declaration["action"] != event["action"]
                or declaration["before_ref"] != event["before_ref"]
                or definition not in {r["definition"] for r in declaration.get("output_reads", ())}):
            raise ValueError("Frozen construction lineage references another declaration or command")
        if frozen_proofs is None:
            pending.append(dict(row, state="publication_unavailable_at_dispatch"))
            continue
        try:
            published = frozen_proofs(definition, row["proof"], row["question"])
        except ValueError:
            pending.append(dict(row, state="publication_unavailable_at_dispatch"))
            continue
        if any(sample.get("cutoff") is not None and sample["cutoff"] >= event["sequence"]
               for sample in published["samples"]):
            raise ValueError("Construction use read training evidence from after dispatch")
        if "claim-" + query not in query_scope or not set(declaration["reads"]) <= reader_sources:
            pending.append(dict(row, state="available_without_frozen_read"))
            continue
        if query not in outcomes:
            pending.append(dict(row, state="frozen_read_without_settlement"))
            continue
        result = outcomes[query]["status"]
        purpose = ("prediction" if scoped else
                   "control" if query in adopted else "accompanying" if query in question_reads else "prediction")
        expected[identity] = dict(row, state="read", purpose=purpose, outcome=result,
                                  verified_outcome=verified.get(query),
                                  causal_choice_impact="requires_paired_frozen_decision")
    reported = {tuple(row[k] for k in fields)
                for row in (check.get("public_relation_feedback") or {}).get("construction_uses") or ()}
    waiting = {tuple(row[k] for k in fields) for row in pending
               if row["state"] in ("publication_unavailable_at_dispatch", "frozen_read_without_settlement")}
    missing = (expected.keys() - reported) | (expected.keys() & missing_lineage)
    return dict(status="compared", fields=fields, expected=list(expected.values()), missing=sorted(missing),
                unexpected=sorted(reported - expected.keys() - waiting), pending=pending)


def checked_construction_consumers(decision,check,prediction,event,verified,receipt,proofs,groups,physical_factors,
                                   *, frozen_proofs=None, coverage=None):
    results=(check.get("public_relation_feedback") or {}).get("construction_uses",())
    unexpected = set()
    if decision.get("construction_use_lineage") is not None or frozen_proofs is not None:
        compared = construction_use_coverage(decision, check, prediction, event, verified, frozen_proofs)
        if coverage is not None:
            coverage.update(compared)
            unexpected = set(compared["unexpected"])
        elif compared["missing"] or compared["unexpected"]:
            raise ValueError("Construction feedback differs from the independently enumerated ordinary uses")
    if not results:
        return []
    declarations={q["query_ref"]:q for q in decision.get("effect_declarations",())}
    adopted={p["query_ref"] for p in decision["adopted_proofs"] if "query_ref" in p}
    observed={q["query_ref"]:q for q in check["effect_query_checks"]}
    accompanying={q for c in decision.get("question_contracts",()) for q in c["queries"]}
    checked=set()
    verified_uses=[]
    scoped = decision.get("scoped_use_version", 0) >= 2
    applications = defaultdict(list)
    if scoped:
        for edge in decision["scoped_uses"]["constructed"]:
            applications[edge["query"], edge["definition"], edge["question"], edge["proof"]].append(edge["id"])
    for use in results:
        identity=(use["problem"],use["query"],use["definition"])
        if scoped:
            identity += (use["proof"],)
            links = applications[use["query"], use["definition"], use["question"], use["proof"]]
            if not links or use.get("applications") != sorted(links):
                raise ValueError("Missing scoped construction consumer or changed proof")
        if identity in unexpected:
            continue
        q=declarations[use["query"]]
        origin=q["qualification_origin"]
        if (use["event"]!=event["event_id"] or use["before"]!=event["before_ref"] or
                use["response"]!=event["response_blob"] or use["cutoff"]!=event["sequence"] or
                q["action"]!=use["action"] or use["action"]!=event["action"] or
                q["definition_version"]!=use["definition_version"] or
                use["status"]!=observed[use["query"]]["status"] or
                not any(r["definition"]==use["definition"] for r in q.get("output_reads",()))):
            raise ValueError("Future construction consumer changed its frozen definition, action or output")
        if not (origin["question"]==use["question"] and origin["evidence"]==use["proof"] or
                any(a["definition"]==use["definition"] and a["question"]==use["question"] and a["evidence"]==use["proof"]
                    for a in origin.get("ancestor_evidence",()))):
            raise ValueError("A prospective use replaced the original construction proof")
        if ("claim-"+q["query_ref"] not in prediction["query_scope"] or q["before_ref"]!=event["before_ref"] or
                not set(q["reads"])<=set(prediction["event_reads"])):
            raise ValueError("Construction was credited before it was read on the ordinary command")
        published=proofs(use["definition"],use["proof"],use["question"])
        methods=(construction_method_ids(published)
                 if use["problem"].startswith(CONSTRUCTION_METHOD_APPLICATION) else [])
        if use.get("methods", []) != methods:
            raise ValueError("Ordinary consumer changed its published construction methods")
        if methods and not typed_method_training_reads(frozen_proofs, published) <= set(q["reads"]):
            raise ValueError("Ordinary consumer omitted its construction method dependencies")
        training=use["training"]
        if {s["event"] for s in training}!={s["event"] for s in published["samples"]} or len(training)!=len(published["samples"]):
            raise ValueError("Construction use silently changed the contested source population")
        ref=event["event_id"]
        group=source_group(groups,ref)
        independent=bool(training) and group is not None
        for source in training:
            original=receipt(source["event"])[0]
            if (source["before"]!=original["before_ref"] or source["response"] not in (None,original["response_blob"])
                    or source["cutoff"] not in (None,original["sequence"]) or original["sequence"]>=event["sequence"]
                    or source["group"] not in (None,source_group(groups,source["event"]))):
                raise ValueError("Published construction changed an original intervention")
            independent &= (source["cutoff"] is not None and source["group"] is not None and source["group"]!=group
                            and source["event"]!=ref and source["before"]!=event["before_ref"])
        independent &= outside_confirmation_sources(groups,ref,[r for r in q["reads"] if r!=event["before_ref"]])
        purpose="control" if q["query_ref"] in adopted else "accompanying" if q["query_ref"] in accompanying else "prediction"
        if scoped:
            purpose = "prediction"
        if (use["purpose"]!=purpose or use["independent"] is not independent or use["group"]!=group or identity in checked
                or q["query_ref"] in verified and verified[q["query_ref"]]!=use["status"]):
            raise ValueError("Construction use confused training, control adoption or its original outcome")
        checked.add(identity)
        verified_factors=[]
        attributes=published.get("input_partition",{}).get("attributes",())
        for factor in use.get("factors",()):
            col=factor["column"]
            if (factor["before"] not in {s["before"] for s in training} or
                    not any(a.get("relation")==col["definition"] and a["column"]==col["column"] and a["sort"]==col["sort"]
                            for a in attributes)):
                raise ValueError("A physical suggestion was credited to an unrelated construction")
            measured=physical_factors().get((factor["id"],use["problem"],factor["request"]))
            if measured is None:
                continue
            if any(factor[k]!=measured[k] for k in ("id","before","column","request")):
                raise ValueError("Construction substituted the original certified physical suggestion")
            verified_factors.append(factor["id"])
        measured=verified.get(q["query_ref"])==use["status"]
        verified_uses.append(dict(use,verified=measured,verified_factors=verified_factors,
            source_outside_support=measured and independent and use["status"]=="supported" and q["holds"] is True and q["guard"]=="proven"))
    return verified_uses


def record_control_scope_outcomes(tallies, results, decision, prior):
    if not results:
        return
    contracts={c["question"]:c["control_use"] for c in decision["question_contracts"] if "control_use" in c}
    background=semantic_digest(prior["frame"][-1])
    for question, measured in results.items():
        result=measured["receipt"]
        if result.get("representative",question)!=question:
            continue
        use=contracts[question]
        scope=tallies.setdefault(use["scope"],dict(definition=use["definition"],counts=Counter(),groups=set(),backgrounds=set()))
        scope.setdefault("outcomes", []).append(dict(verified=measured["verified"], receipt={
            k:result[k] for k in ("scope","event","group","source_outside","status")}))
        counts=scope["counts"]
        counts["attempts"]+=1
        if result.get("participation","dispatch")=="dispatch" and result["grant"] is not None:
            counts["dispatch_adoptions" if measured["verified"] else "unverified_dispatch_adoptions"]+=1
        if not measured["verified"]:
            counts["unverified"]+=1
        elif result["status"]=="unread":
            counts["unread"]+=1
        elif not result["source_outside"]:
            counts["training_group_readable"]+=1
        else:
            counts[result["status"]]+=1
            scope["groups"].add(result["group"])
            scope["backgrounds"].add(background)


def checked_condition_comparison(decision,event,prior,receipt,*,preceding_control=None,decision_at=None,prediction=None):
    from tests.bench.check_real_public import checked_joint_distinction, compatible_readers
    compact = (decision.get("task_arbitration") or {}).get("joint_distinction_version") in (1, 2)
    from tests.bench.v14_numeric_process import components

    trial=decision.get("effect_comparison") or {}
    comparison=trial.get("condition_comparison")
    if comparison is None:
        return
    if trial["stage"]!="one_condition" or not comparison["candidates"]:
        raise ValueError("Condition arbitration lost its original ready contrast")
    registry=decision["task_arbitration"]["scientific_questions"]
    frame=prior["frame"][-1]
    observed=[]
    for candidate in comparison["candidates"]:
        seed,raw=receipt(candidate["seed"])
        previous=receipt(seed["before_ref"])[1]
        start=previous["frame"][-1]
        action=candidate["action"]
        if (seed["sequence"]>=event["sequence"] or action!=seed["action"] or action["id"] not in prior["available_actions"]
                or set(previous["available_actions"])!=set(prior["available_actions"]) or len(start)!=len(frame)
                or any(len(a)!=len(b) for a,b in zip(start,frame)) or receipt_boundary(seed,previous,raw)!="continuous"
                or any(len(f)!=len(start) or any(len(a)!=len(b) for a,b in zip(f,start)) for f in raw["frame"])):
            raise ValueError("Condition comparison changed its original action or public context")
        differences=[(x,y,start[y][x],frame[y][x]) for x in range(len(start[0])) for y in range(len(start))
                     if start[y][x]!=frame[y][x]]
        condition=candidate["condition"]
        if not differences or condition["point"]!=list(differences[0][:2]) or condition["pixels"]!=len(differences) or any(
                list(d[2:])!=condition["pigments"] or any(f[d[1]][d[0]]!=d[2] for f in raw["frame"]) for d in differences):
            raise ValueError("Recorded condition was not an independently visible contrast")
        points={(x,y) for x,y,_,_ in differences}
        if len(points)>1 and ((condition["pigments"][0],points) not in components(start) or
                (condition["pigments"][1],points) not in components(frame)):
            raise ValueError("Condition comparison changed more than one intact visible component")
        if action["id"]==6:
            clicked=(action["x"],action["y"])
            old=next(c for c in components(start) if clicked in c[1])
            current=next(c for c in components(frame) if clicked in c[1])
            if old!=current:
                raise ValueError("Condition comparison changed the tested object's binding")
        preparation=candidate.get("preparation")
        if preparation is None:
            if candidate["origin"]!="naturally_observed" or candidate["changed_conditions"] is not None:
                raise ValueError("Uncontrolled color change was credited to a deliberate preparation")
        else:
            prep_ref=event["before_ref"]
            prep,_=receipt(prep_ref)
            original_start=receipt(prep["before_ref"])[1]
            old=decision_at(prep_ref)
            control={} if preceding_control is None or not preceding_control["verified"] else preceding_control["receipt"]
            query=preparation["query"]
            declarations={q["query_ref"]:q for q in old.get("effect_declarations",())}
            claim=declarations.get(query)
            adopted={q["query_ref"] for q in old.get("adopted_proofs",()) if q["kind"]=="effect"}
            if (candidate["origin"]!="controlled_preparation" or candidate["changed_conditions"]!=1
                    or not control or control.get("participation")!="dispatch" or control["status"]!="supported"
                    or control["event"]!=prep_ref or control["grant"] is None or not control["source_outside"]
                    or query not in adopted or not any(p["query"]==query and p["status"]=="supported" for p in control["ports"])
                    or claim is None or not claim["channel"].startswith("pigment-") or claim["window"]!="final"
                    or claim["before_ref"]!=prep["before_ref"] or claim["action"]!=prep["action"]
                    or any(previous[k]!=prior[k] for k in ("game_id","guid","levels_completed"))
                    or receipt_boundary(prep,original_start,prior)!="continuous" or original_start["frame"][-1]!=start):
                raise ValueError("Controlled condition lost its previous qualified preparation")
            expected=dict(event=prep_ref,before=prep["before_ref"],scope=control["scope"],query=query,
                          version=claim["definition_version"],reads=sorted({prep_ref,prep["before_ref"],*claim["reads"]}))
            if (preparation!=expected or not set(expected["reads"])<=set(trial["reads"]) & set(prediction["event_reads"])
                    or sorted(tuple(c) for c in claim["operand"])!=sorted((x,y,old) for x,y,old,_ in differences)
                    or claim["value"]!=condition["pigments"][1]
                    or any(len(f)!=len(frame) or any(len(a)!=len(b) for a,b in zip(f,frame)) for f in prior["frame"])
                    or any(v!=start[y][x] and ((x,y) not in points or v!=frame[y][x])
                           for f in prior["frame"] for y,line in enumerate(f) for x,v in enumerate(line))):
                raise ValueError("Controlled preparation changed pixels outside the proved condition")
        confidence=candidate["source_confidence"]
        grades={r["grade"] for r in [confidence["response"],*confidence["contracts"]]}
        strength=3 if "supported_twice" in grades else 2 if "supported_once" in grades else 1 if "unresolved" in grades else 0
        if confidence["origin"]!=candidate["seed"] or candidate["strength"]!=strength:
            raise ValueError("Condition comparison changed its source confidence")
        cert=candidate["certificate"]
        if cert is not None:
            records=[registry[r] for r in cert["questions"]]
            if not records or records[0]["action"]!=action or checked_joint_distinction(records,records[0],compact=compact)!=cert:
                raise ValueError("Condition comparison changed its joint observations")
        observed.append(cert)
    shared=all(c is not None and c["status"]=="compared" for c in observed) and all(c["domain"]==observed[0]["domain"] for c in observed)
    shared = shared and (not compact or compatible_readers(observed))
    winner=min(comparison["candidates"],key=lambda c: (
        -c["certificate"]["guaranteed"] if shared else 0,-c["certificate"]["conditional"] if shared else 0,
        shared and c.get("preparation") is None,-c["strength"],c["condition"]["pixels"]))
    if (comparison["shared"] is not shared or winner["seed"]!=comparison["selected"] or
            any(winner[k]!=trial[k] for k in ("seed","action","condition","source_confidence"))):
        raise ValueError("Condition comparison selected a different candidate than the original dispatch")


def partition_member_points(term, cells):
    x0=min(x for x,_ in cells)
    y0=min(y for _,y in cells)
    points={(x0+dx,y0+dy) for dx,dy in term["members"]}
    if not points or not points < cells or len(points)!=len(term["members"]):
        raise ValueError("Partition member escaped its before-role template")
    return points


def check_partition_source(term, dispatch, earlier, receipt):
    from tests.bench.v14_numeric_process import components, shape, support_phase_aligned

    w=term["witness"]
    origin, response=receipt(w["event"])
    parent, prior=receipt(w["before_ref"])
    phase=w["phase"]
    action=origin["action"]
    if (not {w["event"],w["before_ref"]} <= earlier or origin["completion"]!="confirmed" or
            origin["event_id"]!=w["event"] or origin["before_ref"]!=parent["event_id"] or parent["event_id"]!=w["before_ref"] or
            not parent["sequence"] < origin["sequence"] < dispatch["sequence"] or action["id"]==7 or
            ("evidence" not in w and (action["id"]!=6 or w["point"]!=[action["x"],action["y"]])) or
            w["side"] not in ("split","merge") or type(phase) is not int or
            not transition_condition_continuous(origin,prior,response) or
            not support_phase_aligned(prior["frame"][-1],response["frame"],phase)):
        raise ValueError("Partition role changed its source, point or phase")
    left=prior["frame"][-1] if phase==0 else response["frame"][phase-1]
    right=response["frame"][phase]
    original,other=(left,right) if w["side"]=="split" else (right,left)
    point=tuple(w["evidence"]["locator"] if "evidence" in w else w["point"])
    if not (0<=point[1]<len(original) and 0<=point[0]<len(original[0])):
        raise ValueError("Partition point lies outside its source frame")
    ink,cells=next((color,g) for color,g in components(original) if point in g)
    template=shape(ink,cells)
    pieces=[cells & group for color,group in components(other) if ink==color and not cells.isdisjoint(group)]
    if len(pieces)<2:
        raise ValueError("Partition source has no two surviving component overlaps")
    remainder=cells.difference(*pieces)
    if "evidence" in w:
        from scripts.v21_phase_partitions import partition_witness
        if not remainder or w != partition_witness(origin, phase, w["side"], ink, cells, remainder,
                                                  [*pieces, remainder], left, right):
            raise ValueError("Partition evidence changed its contact or affected support")
    if "grouping" in w:
        parts = pieces + ([remainder] if remainder else [])
        members = sorted((sorted((x, y, ink) for x, y in part) for part in parts),
                         key=lambda part: json.dumps(part, separators=(",", ":")))
        parent_phase = phase + int(w["side"] == "merge")
        source = w["event"] if parent_phase else w["before_ref"]
        if w["grouping"] != semantic_digest(dict(event=source, phase=parent_phase, members=members)):
            raise ValueError("Partition witness changed the grouping of its siblings")
    member=partition_member_points(term,cells)
    if (json.loads(term["shape"])!=[list(row) for row in template] or
            term["ref"]!="partition-role/"+semantic_digest([template,term["members"]]) or
            term["members"]!=sorted(term["members"]) or member not in [*pieces,remainder]):
        raise ValueError("Partition member differs from its original public component")


def check_role_interpretation(row, event, earlier, receipt):
    bindings = row["bindings"]
    reads = [[name, semantic_digest(role)] for name, role in sorted(bindings.items())]
    identity = semantic_digest([row["event"], row["kind"], row["scope"], reads])
    available = earlier | {event["event_id"]}
    if (not bindings or reads != row["reads"] or identity != row["work"]
            or row["event"] not in available or receipt(row["event"])[0]["before_ref"] != row["before"]
            or any(set(part["roles"]) - bindings.keys() for part in row["admitted"])):
        raise ValueError("Role reinterpretation used a different frozen input")
    for name, role in bindings.items():
        if not role["reads"] or not set(role["reads"]) <= available:
            raise ValueError("Role source outside settled prefix")
        if name.startswith("partition-role/"):
            witness = role["witness"]
            if role["reads"] != [witness["before_ref"], witness["event"]]:
                raise ValueError("Partition occurrence dropped its witness")
            term = dict(ref=name, members=role["members"], witness=witness, shape=json.dumps(role["template"]))
            # This is a post-receipt interpretation, so the current event is readable.
            check_partition_source(term, {"sequence": event["sequence"] + 1}, available, receipt)


def checked_partition_sources(decision,prediction,event,earlier,receipt,verified):
    for query in decision.get("effect_declarations",()):
        expression=query.get("expression") or {}
        if expression.get("kind")!="typed_before_rows" or not expression.get("role_layout"):
            continue
        role=expression["role_layout"]
        ref,=expression["selectors"]
        term=dict(ref=ref,kind="partition_member",members=role["members"],witness=role["witness"],
                  shape=json.dumps(role["template"],separators=(",",":")))
        reads={role["witness"]["before_ref"],role["witness"]["event"]}
        if not reads <= earlier & set(query["reads"]) & set(prediction["event_reads"]):
            raise ValueError("Typed output omitted its original partition evidence")
        key=semantic_digest(term)
        if key not in verified:
            check_partition_source(term,event,earlier,receipt)
            verified.add(key)
    for trial in (decision.get("public_relation_task") or {}).get("transitions",()):
        domain=trial.get("domain_definition") or {}
        if domain.get("rule_type") not in ("SupportTransform","JointSupportTransform"):
            continue
        rule=domain["rule"]
        for part in rule.get("parts",[rule]):
            for term in part.get("selectors",()):
                if term.get("kind")!="partition_member":
                    if str(term.get("ref","")).startswith("partition-role/"):
                        raise ValueError("Partition role lost its executable member selector")
                    continue
                w=term["witness"]
                if not {w["before_ref"],w["event"]} <= earlier & set(trial["reads"]) & set(prediction["event_reads"]):
                    raise ValueError("Partition prediction dropped its original member evidence")
                key=semantic_digest(term)
                if key not in verified:
                    check_partition_source(term,event,earlier,receipt)
                    verified.add(key)


def support_condition_ports(rule, frame, scene):
    origin, forms, _ = scene
    selected = set()
    groups = [(cells, bounds, template) for color, cells, bounds, template in forms if color == rule["input_color"]]
    for term in rule["selectors"]:
        kind = term["kind"]
        dx, dy = term["dx"], term["dy"]
        if kind == "group_translation":
            from scripts.v21_group_translation import translated_partition
            if rule["total"] or len(rule["selectors"]) != 1:
                raise ValueError("Invalid group translation selector")
            selected.update(translated_partition(term, frame, rule["input_color"], rule["query_color"],
                                                 rule["operation"], forms, semantic_digest))
        elif kind in ("relative_image", "relative_partition"):
            if (rule["total"] or list(rule["operation"]) != ["copy", -dx, -dy]
                    or len(rule["selectors"]) != 1):
                raise ValueError("Relative support lost its inverse color read")
            template_expected = json.loads(term["shape"])
            image = {(x+dx, y+dy) for color, cells, _, template in forms
                     if color == rule["query_color"] and [list(cell) for cell in template] == template_expected
                     for x, y in cells}
            if kind == "relative_partition":
                from scripts.v21_partition_image import partition_image
                selected.update(partition_image(term, frame, rule["input_color"], rule["query_color"], image))
            elif all(support_color(frame, x, y) == rule["input_color"] for x, y in image):
                selected.update(image)
        elif kind == "coordinate":
            point = (origin[0] + dx, origin[1] + dy)
            if any(point in cells for cells, _, _ in groups):
                selected.add(point)
        elif kind == "part":
            for cells, (x, y, *_), _ in groups:
                point = (x + dx, y + dy)
                if point in cells:
                    selected.add(point)
        elif kind in ("color", "clicked", "shape", "definition", "partition_member"):
            template_expected = json.loads(term["shape"]) if kind in ("shape", "definition", "partition_member") else None
            for cells, _, template in groups:
                if (kind == "color" or kind == "clicked" and origin in cells or
                        template_expected is not None and [list(cell) for cell in template] == template_expected):
                    selected.update(partition_member_points(term,cells) if kind=="partition_member" else cells)
        else:
            raise ValueError("Unknown support condition role")
    cohort = set().union(*(cells for cells, _, _ in groups)) if rule["total"] else selected
    offsets, mapping = support_operation_reads(rule["operation"])
    for x, y in sorted(cohort):
        included = (x, y) in selected
        ink = rule["query_color"]
        if included and offsets:
            ink = support_output_color(frame,(x,y),offsets,mapping)
        yield (x, y), included, ink


def independent_support_condition_ports(domain, frame, scene, signature=None):
    joint = domain["rule_type"] == "JointSupportTransform"
    rule = domain["rule"]
    parts = rule["parts"] if joint else [rule]
    if any(term["kind"] in ("relative_partition", "group_translation") for part in parts for term in part["selectors"]):
        from scripts.v21_partition_image import verify_partition_syntax
        verify_partition_syntax([[part[k] for k in ("input_color", "query_color", "selectors", "operation", "total")]
                                 for part in parts])
    ports = [list(support_condition_ports(part, frame, scene)) for part in parts]
    if signature is not None:
        dx, dy = scene[0]
        inputs = [[(x-dx, y-dy, int(included), ink) for (x, y), included, ink in rows] or None
                  for rows in ports]
        if semantic_digest(inputs if joint else inputs[0]) != signature:
            raise ValueError("Support condition changed its binding on the original predecessor")
    counts = Counter(point for rows in ports for point, _, _ in rows)
    unbound_colors = {part["input_color"] for part, rows in zip(parts, ports) if not rows}
    for i, (part, rows) in enumerate(zip(parts, ports), 1):
        for (x, y), included, ink in rows:
            if ink is None or counts[x, y] != 1 or part["input_color"] in unbound_colors:
                continue
            operand = ("pixel", x, y, int(included), part["query_color"])
            yield (("part", i, operand) if joint else operand), ink


def support_color(frame, x, y):
    return frame[y][x] if 0 <= y < len(frame) and 0 <= x < len(frame[y]) else None


def support_operation_reads(operation):
    kind, dx, dy, *rows = operation
    offsets = ((dx,dy),)
    if kind == "joint_lookup" and rows:
        extra, *rows = rows
        if not extra or len(extra) % 2 or any(type(value) is not int for value in extra):
            raise ValueError("Invalid joint support read positions")
        offsets += tuple(zip(extra[::2],extra[1::2]))
    if kind in ("lookup","joint_lookup"):
        if (len(set(offsets)) != len(offsets) or kind == "joint_lookup" and len(offsets) < 2 or
                len(rows) < 2 or any(len(row) != len(offsets) + 1 or
                                     any(type(c) is not int or not 0 <= c <= 15 for c in row)
                                     for row in rows)):
            raise ValueError("Invalid finite support color relation")
        mapping = {tuple(row[:-1]):row[-1] for row in rows}
        if [list(key)+[value] for key,value in sorted(mapping.items())] != rows:
            raise ValueError("Noncanonical support color relation")
        return offsets, mapping
    if kind == "copy" and not rows:
        return offsets, None
    if kind in ("constant","paint") and not rows:
        return (), None
    raise ValueError("Unknown support output expression")


def support_output_color(frame, point, offsets, mapping):
    x,y = point
    values = tuple(support_color(frame,x+dx,y+dy) for dx,dy in offsets)
    return values[0] if mapping is None else mapping.get(values)


def support_offset_domain(observations):
    limits = []
    for frame, reads in observations:
        xs,ys = zip(*(point for point,_ in reads))
        limits.append((-min(xs),len(frame[0])-1-max(xs),-min(ys),len(frame)-1-max(ys)))
    return ((dx,dy) for dx in range(max(r[0] for r in limits),min(r[1] for r in limits)+1)
                    for dy in range(max(r[2] for r in limits),min(r[3] for r in limits)+1))


def measured_support_colors(observations, offsets):
    mapping = {}
    for frame, reads in observations:
        for (x,y), output in reads:
            values = tuple(support_color(frame,x+dx,y+dy) for dx,dy in offsets)
            if None in values or mapping.setdefault(values,output) != output:
                return None
    return mapping


def support_lookup_offsets(observations):
    first, second = observations[:2]
    if any(len({value for _,value in reads}) < 2 for _, reads in (first,second)):
        return {}
    bindings = {}
    for offset in support_offset_domain((first,second)):
        mapping = measured_support_colors((first,), (offset,))
        if mapping and any(key[0] != value for key,value in mapping.items()) and mapping == measured_support_colors((second,), (offset,)):
            bindings[offset] = mapping
    return bindings


def support_factor_columns(observations, kind, prefix=()):
    def complexity(displacement):
        return sum(map(abs, displacement)), displacement

    if kind == "lookup":
        vocabulary = support_lookup_offsets(observations)
    elif kind == "joint_lookup":
        vocabulary = {}
        for offset in support_offset_domain(observations):
            if offset in prefix:
                continue
            mapping = measured_support_colors(observations, (*prefix,offset))
            if mapping:
                vocabulary[offset] = mapping
    else:
        vocabulary = {}
        for frame, outputs in observations[:2]:
            counts = Counter(c for line in frame for c in line)
            (x, y), ink = min(outputs, key=lambda row: counts[row[1]])
            vocabulary.update(((u-x,v-y),None) for v,line in enumerate(frame) for u,c in enumerate(line) if c == ink)

    def read(frame, outputs, offset):
        if outputs is None:
            return "unknown_truth"
        values = [(support_output_color(frame,point,(*prefix,offset),vocabulary[offset]),value) for point,value in outputs]
        if any(a is not None and a != b for a, b in values):
            return "disproven"
        return "unknown_truth" if any(a is None for a, _ in values) else "proven"

    columns = {offset: tuple(read(frame, outputs, offset) for frame, outputs in observations)
               for offset in sorted(vocabulary, key=complexity)}
    basis = {}
    pivots = []
    for offset, incidence in columns.items():
        if "unknown_truth" in incidence:
            continue
        vector = [Fraction(truth == "proven") for truth in incidence]
        for row, representative in basis.items():
            vector = [value - vector[row] * prior for value, prior in zip(vector, representative)]
        position = next((i for i, value in enumerate(vector) if value), None)
        if position is not None:
            basis[position] = [value / vector[position] for value in vector]
            pivots.append(list(offset))
    return columns, pivots, vocabulary


def check_support_refinement(proof, rule, observations, counter_event, prior, decision_at):
    refinement = proof["refinement"]
    event = counter_event["event_id"]
    if refinement["event"] != event or decision_at is None:
        raise ValueError("Support refinement has no original frozen counterexample")
    parent, = [t for t in (decision_at(event).get("public_relation_task") or {}).get("transitions", ())
               if (t["key"],t["version"]) == (refinement["key"],refinement["version"])]
    original = parent["support_relation"]
    domain = parent["domain_definition"]
    source_rule = domain["rule"]
    prefix,_ = support_operation_reads(source_rule["operation"])
    offsets,_ = support_operation_reads(rule["operation"])
    count = len(proof["reads"])-1
    if (refinement["expression"] != semantic_digest(original) or original["reads"][:count] != proof["reads"][:count] or
            domain["key"] != refinement["key"] or domain["rule_type"] != "SupportTransform" or
            domain["phase"] != proof["phase"] or
            semantic_digest(domain) != parent["domain_ref"] or parent["domain_ref"] != refinement["domain_ref"] or
            parent["signature"] != refinement["signature"] or offsets[:-1] != prefix or
            any(source_rule[k] != rule[k] for k in ("input_color","query_color","selectors","total")) or
            source_rule["operation"][0] not in ("copy","lookup","joint_lookup") or
            count != (len(original["reads"]) if "refinement" in original else 2)):
        raise ValueError("Support refinement changed its original relation, phase or sources")
    frame, actual = observations[-1]
    action = counter_event["action"]
    scene = transition_condition_scene(frame,action)
    x0,y0 = scene[0]
    ports = list(support_condition_ports(source_rule,frame,scene))
    signature = semantic_digest([(x-x0,y-y0,int(active),value) for (x,y),active,value in ports])
    if signature != parent["signature"]:
        raise ValueError("Support refinement did not use the original predecessor binding")
    received = dict(actual)
    predictions = {("pixel",x,y,1,source_rule["query_color"]):value for (x,y),active,value in ports if active}
    window,phase = ("indexed",proof["phase"]-1) if proof["phase"] else ("final",-1)
    context = response_context(prior)
    rejected = []
    for q in parent["query_refs"]:
        if q["window"]=="recovery" or not q.get("variable") or q["expected"] is None:
            continue
        op=tuple(q["operand"])
        observed = received.get(op[1:3])
        binding = dict(definition_version=parent["version"],obligation=[parent["key"],q["operand"],q["expected"]],
                       binding=[signature,q["operand"]],before_ref=counter_event["before_ref"],action=action,
                       context=context,window=window,phase=phase)
        if (predictions.get(op) != q["expected"] or q["domain_ref"] != parent["domain_ref"] or
                q["variable"] != ["pixel_color",*op[1:3],window,phase] or
                any(q[k] != binding[k] for k in ("definition_version","before_ref","context","window","phase")) or
                q["query_ref"] != semantic_digest(binding)):
            raise ValueError("Support refinement was not routed from a frozen typed pixel")
        if q["independent"] and observed is not None and observed != q["expected"]:
            rejected.append(q["query_ref"])
    if not rejected or sorted(rejected) != refinement["queries"]:
        raise ValueError("Support refinement lacked an independent original counterexample")
    return prefix


def check_support_factor(proof, rule, dispatch, receipt, *, decision_at=None):
    if "row_image" in proof and proof["row_image"] != support_row_image(rule["operation"]):
        raise ValueError("Support factor changed its executable before-row image")
    from tests.bench.v14_numeric_process import support_phase_aligned

    events = [read["event"] for read in proof["reads"]]
    dx, dy = proof["offset"]
    selector, = rule["selectors"]
    operation = rule["operation"]
    kind = operation[0]
    offsets,mapping = support_operation_reads(operation)
    refined = kind == "joint_lookup"
    if (len(set(events)) != len(events) or rule["total"] is not False or
            rule["input_color"] != rule["query_color"] or
            not offsets or offsets[-1] != (dx,dy) or
            refined != ("refinement" in proof) or
            (len(events) != len(offsets)+1 if refined else len(events) not in (2,3)) or
            selector["kind"] not in ("clicked", "shape", "definition", "partition_member")):
        raise ValueError("Support expression has no distinct typed factor sources")
    observations = []
    levels = set()
    for source in proof["reads"]:
        origin, response = receipt(source["event"])
        before, prior = receipt(source["before_ref"])
        action = origin["action"]
        if (origin["completion"] != "confirmed" or origin["before_ref"] != before["event_id"] or
                not before["sequence"] < origin["sequence"] < dispatch["sequence"] or
                action["id"] != dispatch["action"]["id"] or not transition_condition_continuous(origin, prior, response) or
                source["context"] != response_context(prior)):
            raise ValueError("Support relation was fitted outside its original action scope")
        plane = prior["frame"][-1]
        chosen = len(response["frame"])-1 if proof["phase"] == 0 else proof["phase"]-1
        scene = transition_condition_scene(plane, action)
        if list(scene[0]) != source["origin"]:
            raise ValueError("Support relation changed its original command binding")
        levels.add(prior["levels_completed"])
        outputs = None
        if support_phase_aligned(plane, response["frame"], chosen):
            outputs = [(point, support_color(response["frame"][chosen], *point))
                       for point, _, _ in support_condition_ports(rule, plane, scene)] or None
        if (None if outputs is None else semantic_digest(outputs)) != source["digest"]:
            raise ValueError("Support factor input differs from the original phased read")
        observations.append((plane, outputs))
    count = len(events) if refined else 2
    if (len(levels) != 1 or any(outputs is None for _, outputs in observations[:count]) or
            [v for _, v in observations[0][1]] == [v for _, v in observations[1][1]] or
            not any(support_color(before, *point) != value
                    for before, outputs in observations[:2] for point, value in outputs)):
        raise ValueError("Support expression does not explain different measured outcomes")
    prefix = check_support_refinement(proof,rule,observations,origin,prior,decision_at) if refined else ()
    columns, pivots, vocabulary = support_factor_columns(observations,kind,prefix)
    intent = [values for values in columns.values() if values[:count] == ("proven",)*count]
    extent = [event for i, event in enumerate(events) if all(values[i] == "proven" for values in intent)]
    possible = [event for i, event in enumerate(events) if all(values[i] != "disproven" for values in intent)]
    selected = columns.get((dx, dy))
    if (selected not in intent or tuple(proof["cells"]) != selected or proof["extent"] != extent or
            proof["possible"] != possible or proof["pivots"] != pivots or proof["rank"] != len(pivots)):
        raise ValueError("Support factor changed its positive, refuted or unknown cell")
    if mapping is not None and mapping != vocabulary[dx,dy]:
        raise ValueError("Support expression changed the measured color relation")
    def expression(before, output):
        role = f"(confirmed_before_role {before})"
        def relative(offset):
            x,y = offset
            return f"(relative_color_read {role} (vec i{x} i{y}))"
        read = relative(offsets[0])
        if kind == "lookup":
            table = "empty_color_relation"
            for a,b in reversed(operation[3:]):
                table = f"(color_pair color{a} color{b} {table})"
            read = f"(color_lookup {read} {table})"
        elif refined:
            reads = "empty_color_reads"
            for offset in offsets:
                reads = f"(append_color_read {reads} {relative(offset)})"
            table = "empty_color_cases"
            for *values,result in reversed(operation[4:]):
                key = "empty_color_key"
                for value in values:
                    key = f"(append_color_key {key} color{value})"
                table = f"(color_case {key} color{result} {table})"
            read = f"(joint_color_lookup {reads} {table})"
        return f"(support_color_transfer {role} (confirmed_output_role {output}) {read})"
    inputs = []
    for row in proof["reads"][:count]:
        before = "before-role-" + semantic_digest([row["before_ref"], row["origin"], row["context"]])
        output = "output-role-" + semantic_digest([row["event"], proof["phase"], row["digest"]])
        inputs.append(dict(term=expression(before, output), arguments=[before, output]))
    if proof["expression"] != dict(body=expression("?#0", "?#1"), sorts=["Atom", "Atom"], inputs=inputs):
        raise ValueError("Support expression failed typed reconstruction of its sources")


def checked_support_relations(decision, prediction, event, prior, earlier, receipt, verified, confirmations=None, *, decision_at=None, require_image=False):
    from tests.bench.v14_numeric_process import endpoint_port_matches

    trials = (decision.get("public_relation_task") or {}).get("transitions", ())
    values = prediction["predicted_values"]
    published = set()
    validated = set()
    prospective = set()
    for trial in trials:
        q = [row for row in trial.get("query_refs", ()) if (row.get("variable") or [None])[0] == "pixel_color"]
        proof = trial.get("support_relation")
        name = "endpoint-relation-" + trial["key"]
        if proof is None:
            if q or name in values:
                raise ValueError("A constructed support prediction omitted its frozen factor")
            continue
        if require_image and "row_image" not in proof:
            raise ValueError("Support prediction omitted its executable before-row image")
        published.add(name)
        domain = trial["domain_definition"]
        reads = {ref for row in proof["reads"] for ref in (row["event"], row["before_ref"])}
        if (values.get(name) != proof or proof["phase"] != domain["phase"] or
                domain["rule_type"] != "SupportTransform" or domain["key"] != trial["key"] or
                semantic_digest(domain) != trial["domain_ref"] or not reads <= earlier or
                not reads <= set(trial["reads"]) & set(prediction["event_reads"])):
            raise ValueError("Support prediction lost its pre-action definition or source reads")
        identity = semantic_digest([event["action"]["id"], proof, domain["rule"]])
        if identity not in verified:
            check_support_factor(proof, domain["rule"], event, receipt, decision_at=decision_at)
            verified.add(identity)
        if confirmation := trial.get("support_validation"):
            name = "endpoint-confirmation-" + trial["key"]
            validated.add(name)
            measured = (confirmations or {}).get((trial["key"], confirmation["event"]))
            extent = [len(prior["frame"][-1]),len(prior["frame"][-1][0])]
            anchor = [confirmation["signature"], confirmation["context"]]
            if (values.get(name) != confirmation or measured != (confirmation,extent) or
                    confirmation["expression"] != semantic_digest(proof) or
                    not {confirmation["source"],confirmation["event"]} <= earlier & set(trial["reads"]) & set(prediction["event_reads"]) or
                    anchor in domain["excluded"] or domain["restricted"] and
                    anchor != [trial["signature"], response_context(prior)] and
                    confirmation["event"] not in (trial.get("condition_proof") or {}).get("support",())):
                raise ValueError("Support qualification did not read a source-external confirmation in its active scope")
        frame = prior["frame"][-1]
        scene = transition_condition_scene(frame, event["action"])
        rule = domain["rule"]
        rows = list(support_condition_ports(rule, frame, scene))
        x0, y0 = scene[0]
        cells = [[x,y,int(included),value] for (x,y),included,value in rows if value is not None]
        missing = [list(point) for point,_,value in rows if value is None]
        signature = semantic_digest([(x-x0,y-y0,int(included),value) for (x,y),included,value in rows])
        ports = {("pixel",x,y,sign,rule["query_color"]):value for x,y,sign,value in cells}
        expected = {tuple(row["operand"]): row["expected"] for row in q}
        claim = trial["expected"]
        if (not rows or claim["kind"] != "support_transform" or claim["unbound"] is not False or
                signature != trial["signature"] or claim["query_color"] != rule["query_color"] or
                cells != claim["cells"] or missing != claim["missing"] or claim["known"] != len(cells) or
                claim["total"] != len(rows) or claim["source_color"] != rule["input_color"] or
                claim.get("frame_index",-1) != domain["phase"]-1):
            raise ValueError("Support relation changed its frozen output extent or phase")
        if (len(q) != len(expected) or ports != expected or any(not endpoint_port_matches(claim, row, 0) for row in q) or
                (ports and values.get("endpoint-"+trial["key"]) != claim)):
            raise ValueError("Support relation was not evaluated from the actual pre-action binding")
        prospective.update(row["query_ref"] for row in q)
    if published != {name for name in values if name.startswith("endpoint-relation-")}:
        raise ValueError("Support prediction contains an unfrozen relation")
    if validated != {name for name in values if name.startswith("endpoint-confirmation-")}:
        raise ValueError("Support prediction contains an unfrozen confirmation")
    return prospective


def remember_support_confirmations(decision, event, prior, windows, confirmations):
    trials = (decision.get("public_relation_task") or {}).get("transitions", ())
    verified = {row["query"]: row for row in windows}
    for trial in trials:
        proof = trial.get("support_relation")
        if not proof or event["event_id"] in {source["event"] for source in proof["reads"]}:
            continue
        claim = trial["expected"]
        expected = sorted(q["query_ref"] for q in trial["query_refs"] if q["window"] != "recovery")
        if (not expected or len(expected) != claim["known"] or claim["known"] != claim["total"] or
                any(ref not in verified or verified[ref]["outcome"]!="established" or
                    not verified[ref]["independent"] or not verified[ref]["applicable"] or
                    not verified[ref]["observable"] or verified[ref]["variable"] is None for ref in expected)):
            continue
        extent = [len(prior["frame"][-1]),len(prior["frame"][-1][0])]
        record = dict(signature=trial["signature"], expression=semantic_digest(proof), queries=expected,
                      source=event["before_ref"], event=event["event_id"], context=response_context(prior),
                      ticket=trial["version"])
        confirmations[(trial["key"], event["event_id"])] = record, extent


def support_preparation_ports(decision, before, trials, adopted):
    from tests.bench.v14_numeric_process import shape

    policy = decision.get("policy") or {}
    proof = policy.get("support_preparation")
    choice = (decision.get("task_arbitration") or {}).get("choice") or {}
    if not proof or not choice.get("control") or choice["source"] != "public_goal":
        return set()
    target = policy["goal"]["preparation"]
    tickets = policy["endpoint_queries"]
    if len(tickets) != 1:
        raise ValueError("Support preparation did not freeze one joint expression")
    ticket = tickets[0]
    selected = [trial for trial in trials if all(ticket[k] == trial[k] for k in ("key", "version", "signature", "expected"))]
    if (len(selected) != 1 or not selected[0].get("support_validation") or not selected[0]["supported_here"] or
            selected[0]["domain_definition"]["phase"] != 0 or policy["status"] != "ready"):
        raise ValueError("A support preparation lacks confirmed final output qualification")
    trial = selected[0]
    cells = [tuple(row) for row in proof["shape"]]
    if not cells or len({ink for _,_,ink in cells}) != 1:
        raise ValueError("Support preparation has no public output role")
    ink = cells[0][2]
    points = {(x,y) for x,y,_ in cells}
    if len(points) != len(cells) or any(support_color(before,*p) is None for p in points):
        raise ValueError("Support preparation escaped the original frame")
    reached = {next(iter(points))}
    pending = list(reached)
    def neighbors(point):
        x,y = point
        return ((x-1,y),(x+1,y),(x,y-1),(x,y+1))
    for point in pending:
        expand = points.intersection(neighbors(point)) - reached
        pending.extend(expand)
        reached.update(expand)
    if reached != points:
        raise ValueError("Support preparation combined unattached output roles")
    kind = target["kind"]
    if kind == "solid_rectangle":
        x,y,u,v = target["box"]
        conforms = ink==target["color"] and points=={(a,b) for a in range(x,u+1) for b in range(y,v+1)}
    elif kind == "role_output":
        conforms = sorted(cells)==sorted(map(tuple,target["role"]))
    else:
        check = target.get("query",target)
        conforms = (kind in ("interface_query","template_membership") and target.get("present") is True and
                    check["kind"]=="template_membership" and semantic_digest(shape(ink,points))==check["template"])
    border = {p for point in points for p in neighbors(point) if support_color(before,*p) is not None}
    required = {p:p in points for p in points|border}
    declared = [{"point":list(p),"member":member} for p,member in sorted(required.items())]
    if not conforms or proof["requirements"] != declared:
        raise ValueError("Support preparation omitted a necessary output or boundary query")
    ports = [q for q in trial["query_refs"] if q["query_ref"] in adopted]
    actual = {(p["operand"][1],p["operand"][2]):p["expected"] for p in ports if
              p["operand"][0]=="pixel" and p["operand"][3]==1 and p["window"]=="final" and p["independent"]}
    if actual.keys() != required.keys() or any((value==ink)!=required[p] for p,value in actual.items()):
        raise ValueError("Support preparation did not adopt all necessary known outputs")

    def disagrees(claim):
        if "frame_index" in claim:
            return False
        if claim["kind"]=="joint_support":
            return any(disagrees(part) for part in claim["claims"])
        if claim["kind"]=="support_transform":
            return any((x,y) in required and ((value==ink)!=required[x,y] if sign else required[x,y] and value==ink)
                       for x,y,sign,value in claim["cells"])
        if claim["kind"]=="edge_displacement":
            x,y,u,v=claim["box"]
            return any(x<=a<=u and y<=b<=v and (claim["color"]==ink)!=member for (a,b),member in required.items())
        return False

    if any(disagrees(t["expected"]) for t in trials):
        raise ValueError("Support preparation ignored a competing forecast of a necessary output")
    return {q["query_ref"] for q in ports}


def transition_condition_effect(definition, event, prior, actual, scene):
    from tests.bench.v14_numeric_process import components, integer_program, read_endpoint_port, rectangles
    phase = definition["phase"]
    frames = actual["frame"]
    stage = phase-1 if phase else len(frames)-1
    if not transition_condition_continuous(event, prior, actual) or not 0 <= stage < len(frames):
        return None
    old, new = prior["frame"][-1], frames[stage]
    origin, _, old_rectangles = scene
    rule, kind = definition["rule"], definition["rule_type"]
    if kind in ("EdgeExpression", "EdgeDisplacement"):
        axis = rule["edge"]-1
        def relative(box):
            return tuple(value-origin[i % 2] for i,value in enumerate(box))
        sources = [box for box, color in old_rectangles.items() if color == rule["color"] and all(
            value == rule["fixed"][i] for i, value in enumerate(relative(box)) if i != axis)]
        if len(sources) != 1:
            return None
        source = sources[0]
        offsets = relative(source)
        value = offsets[axis]
        slots = {"along-axis-span": offsets[axis%2+2]-offsets[axis%2]+1,
                 "across-axis-span": offsets[3-axis%2]-offsets[1-axis%2]+1}
        counts = Counter(old_rectangles.values())
        features = dict(value=value, **slots, **{f"rectangles/color/{c}": counts[c] for c in range(16)})
        if any(features.get(name)!=expected for name,expected in definition["guard"]):
            return None
        if kind == "EdgeDisplacement":
            expected = value+rule["delta"]
        else:
            exp = rule["expression"]
            expected = (integer_program(int(exp["code"]),iter(exp["ports"]),value,slots) if "code" in exp
                        else exp["coefficient"]*value+exp["offset"])
        if expected is None:
            return None
        target = list(source)
        target[axis] = expected + origin[axis%2]
        if not (0 <= target[0] <= target[2] < len(old[0]) and 0 <= target[1] <= target[3] < len(old)):
            return None
        query = dict(operand=["edge",source,target,rule["color"]],
                     variable=["edge",source,rule["color"],axis+1], predicted_value=target[axis])
        return read_endpoint_port(query,old,new,old_rectangles,rectangles(components(new)))[0]
    if kind in ("SupportTransform", "JointSupportTransform"):
        rules = [rule] if kind == "SupportTransform" else rule["parts"]
        masks = {}
        unknown = False
        broken = False
        for part in rules:
            ports = list(support_condition_ports(part, old, scene))
            unknown |= not ports
            for (x, y), included, ink in ports:
                if ink is None:
                    unknown = True
                    continue
                mask = 1 << ink
                masks[x,y] = masks.get((x,y),65535) & (mask if included else 65535 ^ mask)
                if not 0 <= y < len(new) or not 0 <= x < len(new[y]):
                    unknown = True
                else:
                    broken |= (new[y][x] == ink) != included
        if any(mask == 0 for mask in masks.values()):
            if kind == "JointSupportTransform":
                for (_, _, operand), ink in independent_support_condition_ports(definition, old, scene):
                    measured = support_color(new, operand[1], operand[2])
                    if measured is not None and (measured == ink) != bool(operand[3]):
                        return False
            return None
        return False if broken else None if unknown else True
    raise ValueError(f"Unknown support condition effect {kind}")


def check_transition_condition(trial, frozen, event, prior, earlier, receipt, *, require_distinction=False,
                               isolated_history=False):
    proof = trial.get("condition_proof")
    if proof is None:
        if trial["scope"] == "inferred_context" and not trial.get("clauses"):
            raise ValueError("An inferred endpoint scope omitted its condition")
        return
    terms, definition = proof["terms"], proof["definition"]
    encoded = sorted(json.dumps(t, ensure_ascii=False, separators=(",", ":"), sort_keys=True) for t in terms)
    support, excluded = proof["support"], proof["excluded"]
    evidence = support + excluded
    reads = set(trial["reads"])
    if (trial["scope"] != "inferred_context" or not terms or not proof["qualified"] or proof["unresolved"] or
            not excluded or len(support) < 2 or len(set(evidence)) != len(evidence) or
            not set(evidence) <= reads <= earlier or receipt is None or proof["id"] != semantic_digest(encoded) or
            trial["key"] != definition["key"] or trial.get("domain_definition",definition) != definition or
            proof != frozen.get("transition-condition-"+trial["key"])):
        raise ValueError("Transition condition has no frozen original support domain")
    widths = {name: max((len(t["atom"][1]) for t in terms if t["atom"][0] == name), default=0)
              for name in ("public_action_suffix", "public_receipt_suffix")}

    def read_guard(ref, source, action):
        frame = source["frame"][-1]
        command = action["id"] if isolated_history else None
        history = transition_condition_history(ref,widths["public_action_suffix"],receipt,reads,command=command)
        receipt_history = transition_condition_history(ref,widths["public_receipt_suffix"],receipt,reads,
                                                       receipts=True,command=command)
        scene = transition_condition_scene(frame,action)
        return transition_condition_truth(terms,frame,scene,history,receipt_history), (frame,scene,history,receipt_history)

    if read_guard(event["before_ref"],prior,event["action"])[0] is not True:
        raise ValueError("Transition condition does not hold on the actual predecessor")
    contexts = set()
    falsifiers = []
    for observed in evidence:
        row, result = receipt(observed)
        ref = row["before_ref"]
        if ref not in reads or row["action"]["id"] != event["action"]["id"]:
            raise ValueError("Transition condition changed its original intervention")
        _, source = receipt(ref)
        guard, inputs = read_guard(ref,source,row["action"])
        scene = inputs[1]
        accepted = observed in support
        measured = transition_condition_effect(definition,row,source,result,scene)
        if guard is not accepted or measured is not accepted:
            raise ValueError("Transition condition disagrees with an original support row")
        if accepted:
            contexts.add(semantic_digest([source["levels_completed"],source["frame"][-1],sorted(source["available_actions"])]))
        elif require_distinction:
            falsifiers.append([i for i, term in enumerate(terms, 1)
                               if transition_condition_truth([term], *inputs) is False])
    if len(contexts) < 2:
        raise ValueError("Transition condition transfer has no independent contexts")
    if require_distinction:
        expected = minimal_distinction_cover(falsifiers, excluded)
        if expected["selected"] != list(range(1,len(terms)+1)) or proof.get("distinction") != expected:
            raise ValueError("Transition guard has a redundant term or changed its deletion witnesses")


def endpoint_revision_ports(decision, check, prediction, event, prior, response, earlier, uses, *, slot_history=None, receipt=None):
    """Verify goal-required endpoint ports and scoped domain withdrawals against the original rectangles."""
    from tests.bench.v14_numeric_process import components, edge_value, integer_program, read_endpoint_port, shape, support_phase_aligned
    frozen = prediction["predicted_values"]
    task = decision.get("public_relation_task") or {}
    relation_feedback = check.get("public_relation_feedback") or {}
    feedback_rows = (relation_feedback.get("feedback") or {}).get("transition_checks",[])
    settlements = {(t["key"],t["version"]):t for t in feedback_rows}
    goal = (decision.get("policy") or {}).get("goal") or {}
    target = goal.get("preparation", {}) if isinstance(goal,dict) else {}
    rows, changes = [], []
    before, frames = prior["frame"][-1], response["frame"]
    adopted_support = support_preparation_ports(decision,before,task.get("transitions",()),uses)
    choice = (decision.get("task_arbitration") or {}).get("choice", {})
    if "endpoint_repetition" in choice:
        from scripts.v21_endpoint_repetition import check_frozen_repetition
        check_frozen_repetition(choice, task.get("transitions", ()))
    chosen = choice.get("question")
    requested = {ref for c in decision.get("question_contracts",()) if c["question"]==chosen and c["source"]=="endpoint"
                 for ref in c["queries"]}
    for t in task.get("transitions",()):
        if "layout" in (t.get("transfer") or {}):
            from scripts.v21_role_scale import verify_scaled_trial
            scene = transition_condition_scene(before, event["action"])
            verify_scaled_trial(t, prior, event, scene, semantic_digest)
        check_transition_condition(t,frozen,event,prior,earlier,receipt,
                                   require_distinction=decision.get("action_object_contract_version")==6,
                                   isolated_history=decision.get("endpoint_history_version")==1)
    if (prior["levels_completed"]!=response["levels_completed"] or response.get("full_reset") or
            prior["guid"]!=response["guid"] or prior["state"]!="NOT_FINISHED"):
        return rows,changes
    trials=[t for t in task.get("transitions",()) if t.get("domain_definition") and t["expected"]["known"]]
    if not trials:
        return rows,changes
    slot_history={} if slot_history is None else slot_history
    height,width=len(before),len(before[0])
    context=semantic_digest([prior["levels_completed"],[height,width],
        hashlib.sha256(bytes(before[y][x] for x in range(width) for y in range(height))).hexdigest(),sorted(prior["available_actions"])])
    cache = {}
    def rectangles(index):
        if index not in cache:
            frame = before if index==-1 else frames[index]
            colors = {}
            groups = components(frame)
            for color, cells in groups:
                xs,ys=zip(*cells)
                box=min(xs),min(ys),max(xs),max(ys)
                if (box[2]-box[0]+1)*(box[3]-box[1]+1)==len(cells):
                    colors[box]=color
            cache[index] = groups,colors
        return cache[index]
    for t in trials:
        key,version=t["key"],t["version"]
        feedback=settlements.get((key,version))
        if not feedback:
            continue
        rev=feedback.get("revision")
        domain=t["domain_definition"]
        detached=t.get("joint_applicable") is False
        if (domain["key"]!=key or semantic_digest(domain)!=t["domain_ref"] or frozen.get("endpoint-"+key)!=t["expected"] or
                frozen.get("endpoint-domain-"+key)!={k:t[k] for k in ("domain_ref","domain_definition","rebound","version","signature","scope","clauses","reads") if k in t}):
            raise ValueError("Endpoint control used a different frozen transfer or domain")
        if (not t["reads"] or set(t["reads"])-earlier or not set(t["reads"])<=set(prediction["event_reads"]) or
                relation_feedback["context"]!=context or
                ([t["signature"],context] in domain["excluded"] and not detached and not t.get("condition_proof")) or
                (detached and (domain["rule_type"]!="SlotTransfer" or t["scope"]!="independent_slots" or
                    t["supported_here"] or feedback["query_status"]!="inapplicable" or rev))):
            raise ValueError("Endpoint ticket was outside its measured pre-action domain")
        if rev:
            old, new = rev["parent_meaning"], rev["replacement_meaning"]
            if (rev["context"]!=context or old!=domain or rev.get("kind")!="endpoint_domain" or rev["withdrawn_ticket"]!=version or rev["event_ref"]!=event["event_id"]
                    or rev["withdrawn"]!=rev["parent_semantics"] or rev["replacement"]!=rev["replacement_semantics"]
                    or semantic_digest(old)!=rev["withdrawn"] or semantic_digest(new)!=rev["replacement"] or old["key"]!=new["key"] or
                    not new["restricted"] or [rev["signature"],rev["context"]] in old["excluded"] or
                    new["excluded"]!=sorted([*old["excluded"],[rev["signature"],rev["context"]]]) or
                    any(old[k]!=new[k] for k in ("rule","rule_type","phase","guard")) or rev["signature"]!=t["signature"]):
                raise ValueError("Endpoint restriction has no new excluded original intervention context")
        rejected=set()
        by_ref={q["query_ref"]:q for q in t.get("query_refs",())}
        slot_checks={r["query_ref"]:r for r in feedback.get("slot_checks",())}
        if ({ref for ref,q in by_ref.items() if q.get("slot")}!=set(slot_checks) or
                detached and not any(q.get("slot",{}).get("evidence") for q in by_ref.values())):
            raise ValueError("Endpoint receipt omitted an independent slot")
        action = event["action"]
        dx,dy=(action["x"],action["y"]) if action["id"]==6 else (0,0)
        def absolute(box):
            return tuple(v+(dx if j%2==0 else dy) for j,v in enumerate(box))
        if domain["rule_type"]=="SlotTransfer":
            check_slot_program(t,domain["rule"])
        slot_source = (checked_slot_rebound(t,domain,prior["levels_completed"],rectangles(-1)[1],absolute)
                       if domain["rule_type"] == "SlotTransfer" and t.get("rebound") else None)
        for r in feedback.get("queries",()):
            ref=r["query_ref"]
            q=by_ref[ref]
            op=q["operand"]
            if q["window"]=="recovery":
                continue
            if (q["domain_ref"]!=t["domain_ref"] or r["event"]!=event["event_id"] or q["before_ref"]!=event["before_ref"] or q["context"]!=context
                    or q["definition_version"]!=version or q["semantic_digest"]!=key or any(r[k]!=q[k] for k in
                        ("expected","domain_ref","window","phase","before_ref","definition_version","semantic_digest","context","operand"))
                    or ref!=semantic_digest(dict(definition_version=version,obligation=[key,op,q["expected"]],binding=[t["signature"],op],
                        before_ref=event["before_ref"],action=event["action"],context=q["context"],window=q["window"],phase=q["phase"]))):
                raise ValueError("Original endpoint query identity changed between dispatch and feedback")
            expected_window=("final",-1) if not domain["phase"] else ("indexed",domain["phase"]-1)
            if (q["window"],q["phase"])!=expected_window:
                raise ValueError("Endpoint receipt was compared outside the declared response phase")
            i=len(frames)-1 if q["window"]=="final" else q["phase"]
            if q.get("slot"):
                raw=rectangles(i)[1].get(tuple(op[2])) if 0<=i<len(frames) else None
                check_slot_receipt(t,q,r,slot_checks[ref],event,frozen,rectangles(-1)[1],raw,absolute,slot_history)
            elif detached and q["expected"] is not None:
                raise ValueError("A withdrawn joint slot contract still declares an unsupported output")
            if not r["observable"] or not r["independent"] or r["applicability"]!="applicable":
                continue
            operation=op[2] if op[0]=="part" else op
            if operation[0]=="pixel" and rev and 0<=i<len(frames) and q["expected"] is not None:
                raw,_=read_endpoint_port(q,before,frames[i],rectangles(-1)[1],rectangles(i)[1])
                if raw is None or raw!=r["raw_value"]:
                    raise ValueError("Support condition used pixels from a different receipt window")
                holds=(raw==q["expected"]) == (operation[3]==1)
                if r["agreement"]!=("established" if holds else "refuted"):
                    raise ValueError("Support condition did not report the observed counterexample")
                if not holds:
                    rejected.add(ref)
            if operation[0]=="pixel" and t.get("support_relation") and (ref in uses or ref in requested):
                if not support_phase_aligned(before,frames,i) or ref in uses and ref not in adopted_support:
                    raise ValueError("An adopted support port is outside the proven preparation window")
                x,y=operation[1:3]
                raw=support_color(frames[i],x,y)
                if operation[3]!=1 or raw is None or r["raw_value"]!=raw or r["observed_value"]!=raw:
                    raise ValueError("A typed output did not read its original confirmed pixel")
                agrees=raw==q["expected"]
                if r["agreement"] != ("established" if agrees else "refuted"):
                    raise ValueError("Support output feedback disagrees with the original reading")
                color,group=next((color,group) for color,group in rectangles(-1)[0] if (x,y) in group)
                point=(x-min(u for u,_ in group),y-min(v for _,v in group))
                port="pixel-"+"-".join(map(str,point))
                meaning=t["domain_ref"]
                rows.append(dict(kind="endpoint_pixel",instance=key,ref=ref,version=meaning,semantics=meaning,
                    bound_version=version,source_domain=(t.get("rebound") or {}).get("domain_ref"),signature=t["signature"],
                    port=port,context=context,support=sorted((u,v,color) for u,v in group),
                    template=["pixel",shape(color,group),point,domain["rule"]["operation"]],
                    status="supported" if agrees else "refuted",adopted=ref in uses,reads=t["reads"]))
                continue
            if not 0<=i<len(frames) or q["expected"] is None or op[0] not in ("edge","slot"):
                continue
            old_colors,after=rectangles(-1)[1],rectangles(i)
            if t.get("numeric_applicability")!="proven":
                continue
            clauses=t.get("clauses") or []
            if t["scope"]=="inferred_context" and not t.get("condition_proof") and (not clauses or not all(
                    (old_colors.get(absolute(box))==ink)==required for required,(box,ink) in clauses)):
                raise ValueError("Rebound endpoint guard does not hold on the public predecessor")
            rule=domain["rule"]
            source_key=slot_source
            if op[0]=="edge":
                box,goal_box,color=tuple(op[1]),op[2],op[3]
                if old_colors.get(box)!=color:
                    continue
                axis=t["edge"]-1
                if axis not in range(4):
                    raise ValueError("Endpoint role has no such edge")
                relative=[v-(dx if j%2==0 else dy) for j,v in enumerate(box)]
                masked=relative.copy()
                masked[axis]=0
                if (semantic_digest(relative)!=t["signature"] or masked!=rule["fixed"] or rule["color"]!=color or
                        rule["edge"]!=t["edge"]):
                    raise ValueError("Endpoint edge role differs from original relative coordinates")
                slots={"along-axis-span":relative[axis%2+2]-relative[axis%2]+1,
                       "across-axis-span":relative[3-axis%2]-relative[1-axis%2]+1}
                def predict(r,v):
                    if "delta" in r:
                        return v+r["delta"]
                    expr=r["expression"]
                    if "code" in expr:
                        return integer_program(int(expr["code"]),iter(expr["ports"]),v,slots)
                    return expr["coefficient"]*v+expr["offset"]
                value=relative[axis]
                counts=Counter(old_colors.values())
                features={"value":value,**slots,**{f"rectangles/color/{c}":counts[c] for c in range(16)}}
                if any(features.get(name)!=val for name,val in domain["guard"]):
                    raise ValueError("Numerical endpoint guard differs from original pre-action rectangles")
                actual_target=relative.copy()
                actual_target[axis]=predict(rule,value)
                if actual_target[axis] is None or list(absolute(actual_target))!=goal_box:
                    raise ValueError("Endpoint target does not follow its frozen numerical expression")
                rebound=t.get("rebound")
                if rebound:
                    origin=rebound["definition"]
                    src=origin["rule"]
                    opposite=(axis+2)%4
                    cross=1-axis%2
                    shift=relative[opposite]-src["fixed"][opposite]
                    derived=predict(src,value-shift)
                    transfer=t["transfer"]
                    if (semantic_digest(origin)!=rebound["domain_ref"] or rebound["source"]!=origin["key"] or
                        rebound["source"]!=transfer["source"] or not set(transfer["source_reads"])<=set(t["reads"]) or
                        not transfer["source_reads"] or transfer["source_level"]!=rebound["level"] or
                        rebound["level"]==prior["levels_completed"] or origin["phase"]!=domain["phase"] or
                        transfer["binding"]!=[color,t["edge"],masked] or
                        key!=semantic_digest(["rebound-intension",rebound["source"],prior["levels_completed"],transfer["binding"]]) or
                        src["color"]!=color or src["edge"]!=t["edge"] or
                        src["fixed"][cross+2]-src["fixed"][cross]!=relative[cross+2]-relative[cross] or
                        derived is None or derived+shift!=actual_target[axis] or
                        [[k,v+shift if k=="value" else v] for k,v in origin["guard"]]!=domain["guard"]):
                        raise ValueError("Source mechanism did not rebind to the actual role in the other level")
                    source_key=rebound["domain_ref"]
                raw=edge_value(t["expected"],before,frames[i],after[0])
                port="edge-"+str(t["edge"])
            elif q.get("slot"):
                box=tuple(q["slot"]["box"])
                color,goal_box,raw=old_colors[box],op[2],after[1].get(tuple(op[2]))
                port="slot-"+str(op[1])
            else:
                ix,box=op[1]-1,tuple(op[2])
                ports=t["expected"]["ports"]
                if ix<0 or ix>=len(ports) or list(box)!=ports[ix]["box"] or op[3]!=ports[ix]["sources"]:
                    raise ValueError("Endpoint slot moved away from its pre-action binding")
                if len(op[3])!=1:
                    continue
                if any(not 1<=j<=len(ports) for j in op[3]):
                    raise ValueError("Endpoint uses a non-existent pre-action slot")
                inputs=[old_colors.get(tuple(p["box"])) for p in ports]
                if (any(absolute(rel)!=tuple(p["box"]) for rel,p in zip(rule["boxes"],ports,strict=True)) or
                    semantic_digest(inputs)!=t["signature"] or
                    op[3]!=[j+1 for j,cls in enumerate(rule["source"]) if cls==rule["target"][ix]]):
                    raise ValueError("Slot permutation does not bind to the original predecessor")
                originals={inputs[j-1] for j in op[3]}
                if len(originals)!=1 or None in originals or box not in old_colors:
                    continue
                if originals!={q["expected"]}:
                    raise ValueError("Slot output was not supported by the bound input colors")
                color,goal_box,raw=old_colors[box],list(box),after[1].get(box)
                port="slot-"+str(op[1])
            if raw is None:
                continue
            status="supported" if raw==q["expected"] else "refuted"
            if r["raw_value"]!=raw or r["agreement"]!={"supported":"established","refuted":"refuted"}[status]:
                raise ValueError("Endpoint agreement differs from the original scoped observation")
            if status=="refuted":
                rejected.add(ref)
            qualified=q["slot"]["qualified"] if q.get("slot") else t["supported_here"]
            if ref in uses and (not qualified or target.get("kind")!="solid_rectangle"
                    or target.get("box")!=goal_box or target.get("color")!=(op[3] if op[0]=="edge" else q["expected"]) or q["window"]!="final"):
                raise ValueError("The selected endpoint port does not establish the actual public goal")
            support=[(x,y,color) for x in range(box[0],box[2]+1) for y in range(box[1],box[3]+1)]
            spans=[box[2]-box[0],box[3]-box[1]]
            template=[op[0],spans[1-axis%2] if op[0]=="edge" else spans,color,port]
            meaning=q["slot"]["scope_ref"] if detached else t["domain_ref"]
            rows.append(dict(kind="endpoint_"+op[0],instance=key,ref=ref,version=meaning,semantics=meaning,
                             bound_version=version,source_domain=source_key,signature=t["signature"],port=port,context=context,support=support,template=template,
                             status=status,adopted=ref in uses,reads=t["reads"]))
        if rev and set(rev["refuted_queries"])==rejected and rejected:
            changes.append(rev)
    return rows,changes


def revision_witnesses(events):
    sources, revisions, p24, p45, withdrawals, followups = {}, {}, [], [], [], []
    destinations = {}
    for e in events:
        for p in e["verified_ports"]:
            if p["adopted"] and p["status"] == "supported":
                destinations.setdefault((p["version"], p["semantics"]), set()).add(p["port"])
    former = {(change["withdrawn"],change["parent_semantics"],port) for e in events for change in e["revisions"]
              if change.get("domain_continuous")
              for port in destinations.get((change["replacement"], change["replacement_semantics"]), ())}
    source_keys=former.copy()
    for event in events:
        source_keys.update((p["source_domain"],p["source_domain"],p["port"]) for p in event["verified_ports"]
                           if p.get("source_domain") and (p["version"],p["semantics"],p["port"]) in former)
    for index, event in enumerate(events):
        by_ref = {}
        checked_meanings = set()
        for change in event["revisions"]:
            if change.get("domain_continuous"):
                for ref in change.get("refuted_queries", ()):
                    if ref in by_ref and by_ref[ref]!=change:
                        raise ValueError("A frozen query has conflicting revision parents")
                    by_ref[ref]=change
        following = events[index+1] if index+1<len(events) else None
        next_proofs = {}
        if following and following["before"]==event["event"] and following["action"]!=event["action"]:
            requested=set(following["selected_experiment_queries"])
            for proof in following["verified_ports"]:
                if proof["status"]=="supported" and proof["adopted"] or not proof["adopted"] and proof["ref"] in requested:
                    next_proofs.setdefault((proof["version"],proof["semantics"],proof["port"]),[]).append(proof)
        for row in event["verified_ports"]:
            key = (row["version"],row["semantics"],row["port"])
            if row["status"] == "supported":
                if row["adopted"]:
                    for source, rejected, change in revisions.get(key, ()):
                        if rejected["event"] not in row["reads"]:
                            continue
                        p45.append(dict(prior=source["event"], prior_query=source["ref"], counterexample=rejected["event"],
                            refuted_query=rejected["ref"], source_binding=source["binding"], counterexample_binding=rejected["binding"],
                            successor_binding=binding_record(row), outside=rejected["outside"],
                            old_definition=change["withdrawn"], new_definition=row["version"], adopted_query=row["ref"],
                            new_action=event["action"], confirmed_successor=event["event"]))
                if key in source_keys:
                    sources.setdefault(key,[]).append(dict(row,event=event["event"],level=event["level"],binding=binding_record(row)))
                continue
            change = by_ref.get(row["ref"])
            if not change:
                continue
            if (change["event_ref"]!=event["event"] or change["withdrawn"]!=row["version"] or
                    change["parent_semantics"]!=row["semantics"]):
                raise ValueError("Invalid definition revision lineage")
            # Multiple rejected ports may refer to this same record. Check
            # every edge, but re-encode each *actual* pair of meanings once.
            if id(change) not in checked_meanings:
                if any(semantic_digest(change[k+"_meaning"]) != change[k+"_semantics"]
                       for k in ("parent", "replacement")):
                    raise ValueError("Invalid definition revision lineage")
                checked_meanings.add(id(change))
            if change["parent_semantics"]==change["replacement_semantics"] or change["withdrawn"]==change["replacement"]:
                continue
            replacement = (change["replacement"],change["replacement_semantics"],row["port"])
            old = dict(counterexample=event["event"],previous_action=event["action"],old_query=row["ref"],
                       old_definition=row["version"],new_definition=change["replacement"],old_binding=binding_record(row))
            if row["adopted"]:
                withdrawals.append(old)
            for proof in next_proofs.get(replacement, ()):
                if event["event"] not in proof["reads"]:
                    continue
                successor_binding=binding_record(proof)
                rebound=any(old["old_binding"][k]!=successor_binding[k] for k in ("instance","support_sha256","signature","context"))
                if not rebound and old["old_binding"]["bound_version"]==successor_binding["bound_version"]:
                    continue
                changed = dict(old,adopted_query=proof["ref"],successor_binding=successor_binding,rebound=rebound,
                               successor_use="control" if proof["adopted"] else "model_discrimination",
                               successor_question=following["selected_question"],new_action=following["action"],confirmed_successor=following["event"])
                followups.append(changed)
                if row["adopted"]:
                    p24.append(changed)
            if key not in former:
                continue
            keys=[key]
            if row.get("source_domain"):
                keys.append((row["source_domain"],row["source_domain"],row["port"]))
            for source in (src for identity in keys for src in sources.get(identity, ())):
                if source["template"]!=row["template"] or source["event"] not in row["reads"]:
                    continue
                if source["level"]<event["level"] and source["support"] and row["support"]:
                    outside = "subsequent_level"
                elif (source.get("kind","component")==row.get("kind","component") and
                        source.get("kind","component") in ("component","endpoint_edge","endpoint_slot","endpoint_pixel") and
                        source["support"]!=row["support"] and source["support"] and row["support"] and
                        has_public_component(event["prefix_frame"],{tuple(p) for p in source["support"]})):
                    outside = "distinct_co_visible_instances"
                else:
                    continue
                rejected = dict(event=event["event"],ref=row["ref"],binding=binding_record(row),outside=outside)
                revisions.setdefault(replacement,[]).append((source,rejected,change))
    return p24,p45,withdrawals,followups


def read_revision_sources(public, events, numeric_versions):
    """Check original numerical source predictions for versions that reached a real later controller."""
    actual = {(p["version"],p["semantics"],p["port"]) for event in events for p in event["verified_ports"]
              if p["adopted"] and p["status"]=="supported" and p.get("kind") in ("count","measurement")}
    if not actual:
        return
    parents = {(change["withdrawn"],change["parent_semantics"],port)
               for event in events for change in event["revisions"] if change.get("domain_continuous")
               for version,meaning,port in actual if (version,meaning)==(change["replacement"],change["replacement_semantics"])}
    if not parents:
        return
    descriptors = {p.stem:p for p in (public/"events").glob("*.json")}
    for item, versions in zip(events,numeric_versions,strict=True):
        wanted=parents & versions
        if not wanted:
            continue
        event=json.loads(descriptors[item["event"]].read_bytes())
        prior_event=json.loads(descriptors[event["before_ref"]].read_bytes())
        prior=public_response(public,prior_event)
        output=public_response(public,event)
        command=item["command"]+".json"
        decision,prediction=read_public_decision_and_prediction(public, command)
        check=read_public_check(public,command)
        earlier={ref for ref in descriptors if int(ref.rsplit("-c",1)[1])<event["sequence"]}
        item["verified_ports"]=revision_ports(item["verified_ports"],item["action_consumer"],decision,check,prediction,event,
            prior,output,earlier,prior_event["action"]["id"],set(),watched=wanted)
        if item["revisions"] and not item["prefix_frame"]:
            item["prefix_frame"]=prior["frame"][-1]


def binding_record(row):
    return dict(kind=row.get("kind","component"),instance=row.get("instance"),support_sha256=semantic_digest(row["support"]),
                support_size=len(row["support"]),bound_version=row.get("bound_version",row["version"]),signature=row.get("signature"),
                template_sha256=semantic_digest(row["template"]),port=row["port"],context=row.get("context"))


def checked_changed_context_response(contract, row, event, prior, response, check, receipt, comparisons, first_binding, *,
                                     required=False, binding_visits=None):
    from tests.bench.v14_computation_process import clicked_role, response_context

    query = contract["public_query"]
    obligation = contract["subject"][-1]
    fields = ("prior","previous_context","context","appearance","prior_confirmed_tests")
    if (contract["source"] != "relation" or contract["reason"] != "distinguish_changed_context"
            or row.get("public_query") != query or query["window"] != "ordered_receipt"
            or any(query[k] != obligation[k] for k in fields)):
        raise ValueError("Changed-context observation lost its frozen comparison")
    old, old_response = receipt(query["prior"])
    _, old_before = receipt(old["before_ref"])
    action = event["action"]
    if (old["sequence"] >= event["sequence"] or old["action"] != action or action["id"] != 6
            or not {old["before_ref"], old["event_id"], event["before_ref"]} <= set(obligation["reads"])):
        raise ValueError("Changed-context comparison did not read an earlier matching action")
    same_context = all(old_before[k] == old_response[k] for k in ("levels_completed","state","available_actions"))
    old_unchanged = same_context and all(f == old_before["frame"][-1] for f in old_response["frame"])
    current_role = clicked_role(prior["frame"][-1],action)
    old_role = clicked_role(old_before["frame"][-1],action)
    last_prior = query["prior"] if binding_visits is None else binding_visits.get(
        (query["previous_context"],action["id"],action["x"],action["y"]))
    scope = (prior["levels_completed"], action["x"], action["y"], query["appearance"])
    previous = comparisons.get(scope, ())
    latest = previous[-1] if previous else None
    count = len(previous) - (latest == event["event_id"])
    if latest == event["event_id"]:
        latest = previous[-2] if count else None
    comparable = (first_binding and old_unchanged and last_prior == query["prior"]
                  and old_before["levels_completed"] == prior["levels_completed"]
                  and query["previous_context"] == response_context(old_before)
                  and query["context"] == response_context(prior) != query["previous_context"]
                  and query["appearance"] == current_role == old_role and count == query["prior_confirmed_tests"])
    observation = check.get("public_relation_feedback") or {}
    relation = observation.get("feedback") or {}
    measured_relation = observation.get("context_comparison", relation.get("comparison"))
    saved = (check.get("public_outcome_facts") or {}).get("context_comparison")
    if not comparable or saved is None:
        if row.get("observed") is not None or (required and comparable):
            raise ValueError("Changed-context settlement disagrees with its observable receipt")
        return ("pending","needs_context_comparison")
    current_changed = not (all(prior[k] == response[k] for k in ("levels_completed","state","available_actions"))
                           and all(f == prior["frame"][-1] for f in response["frame"]))
    measured = {k: query[k] for k in fields if k != "prior_confirmed_tests"}
    measured.update(previous_comparison=latest,confirmed_tests=count+1,response_changed=current_changed)
    if (saved != measured or measured_relation != measured or row.get("observed") is not current_changed
            or relation.get("comparison", measured) != measured):
        raise ValueError("Changed-context comparison contradicts the two original public receipts")
    if event["event_id"] not in previous:
        comparisons.setdefault(scope, []).append(event["event_id"])
    return ("resolved","context_response_observed")


def checked_sequential_repeat(contract, decision, check, event, receipt, *, decision_at=None):
    from tests.bench.check_effect_confirmation import boundary, dispatch_confirmation_window, legal, next_question, projected_response
    from tests.bench.v14_computation_process import frame_identity

    plan = decision.get("repeat_confirmation") or {}
    group = check.get("repeat_confirmation") or {}
    subjects = contract["subject"]
    if plan.get("mode") != "sequential" or group.get("schema_version") != 2:
        return None
    if not isinstance(subjects, list) or len(subjects) != 3 or subjects[2] != "sequential":
        raise ValueError("Sequential confirmation lacks its frozen question identity")
    observations = group["observations"]
    if not observations or "response_window" not in observations[0]:
        return None
    window=observations[0]["response_window"]
    origin, question, _ = subjects
    refs = [o["event"] for o in observations]
    if (plan["origin"] != origin or plan["group"] != origin or group["origin"] != origin or refs[0] != origin
            or refs[-1] != group["last_event"] or refs[-1] != event["event_id"] or group["receipts"] != refs[1:]
            or len(set(refs)) != len(refs) or len(refs)-1 != plan["ordinal"] or group["confirmed_repeats"] != plan["ordinal"]
            or plan["action"] != group["action"] or plan["action"] != event["action"]
            or plan["before_ref"] != event["before_ref"] or plan["question"] != question):
        raise ValueError("Sequential confirmation changed its frozen receipt chain")
    evidence = []
    stop = None
    for i, o in enumerate(observations):
        e, after = receipt(o["event"])
        _, before = receipt(e["before_ref"])
        if (o["before_ref"] != e["before_ref"] or o["action"] != event["action"] or e["action"] != event["action"]
                or not legal(event["action"],before) or (i and e["before_ref"] != refs[i-1])):
            raise ValueError("Sequential confirmation reused a different public action")
        if stop is not None:
            raise ValueError("Sequential confirmation crossed an interrupted public receipt")
        stop = boundary(before,after) or ("action_unavailable" if not legal(event["action"],after) else None)
        if i==0 and decision_at is not None and window!=dispatch_confirmation_window(decision_at(origin),before,after):
            raise ValueError("Sequential confirmation changed the window of its source dispatch")
        shape, pixels = frame_identity(before["frame"][-1])
        context = semantic_digest([shape,pixels,before["state"],before["levels_completed"],sorted(before["available_actions"])])
        observed = projected_response(before,after,window)
        if o["before_digest"]!=context or o["response_window"]!=window or o["response_projections"][window]!=observed:
            raise ValueError("Sequential confirmation differs from its declared public response")
        evidence.append((context,observed if window=="public_result" else observed["pattern"]))
    remaining = next_question(evidence)
    status = "completed" if remaining is None else "pending" if stop is None else "interrupted"
    if (question != next_question(evidence[:-1]) or group["question"] != remaining
            or group["status"] != status or group["remaining"] != int(remaining is not None)):
        raise ValueError("Sequential confirmation lost its independently reconstructed next question")
    return ("resolved","repeat_question_answered") if status == "completed" else ("pending","needs_observation")


def program_command_support(frame, action, window):
    from scripts.v21_click_grid import coordinate, screen_point
    from tests.bench.v14_computation_process import clicked_component

    if (action["id"] != 6 or type(action["id"]) is not int or set(action) != {"id", "x", "y"}
            or not coordinate(action["x"]) or not coordinate(action["y"])):
        return None
    component = clicked_component(frame, action)
    if component is None:
        return None
    cells, (left, top), unit = component
    normalized = sorted({((x-left)//unit, (y-top)//unit, color) for x, y, color in cells})
    point = screen_point([left, top], unit, window["offset"], window["denominator"],
                         window.get("direction", "screen_xy"))
    if (window["geometry"] == semantic_digest([(x,y) for x,y,_ in normalized]) and
            (window["appearance"] is None or window["appearance"] == semantic_digest(normalized)) and
            point == [action["x"], action["y"]]):
        return semantic_digest(cells)
    return None


def program_command_scene(raw):
    from tests.bench.v14_computation_process import frame_identity

    return semantic_digest([raw["game_id"],raw["guid"],raw["levels_completed"],raw["state"],
                            sorted(raw["available_actions"]),frame_identity(raw["frame"][-1])[1]])


def checked_program_binding(contract, observed, event, prior, receipt):
    binding=contract["program_binding"]
    query=binding["query"]
    action=event["action"]
    source=query["source_before"]
    if (contract["source"] != "public_goal" or contract["reason"] != "observe_program_binding"
            or action["id"] != 6 or 6 not in prior["available_actions"] or source not in binding["reads"]
            or receipt(source)[0]["sequence"] >= event["sequence"]
            or any(receipt(ref)[0]["sequence"] >= event["sequence"] for ref in binding["reads"])):
        raise ValueError("Program role does not use its original public read scope")
    point=[action["x"],action["y"]]
    window=query["contract"]
    wanted=semantic_digest([binding["publication"],binding["definition"],binding["step"],query["parameter"],
                            query["scene"],window,query["point"],query["support"]])
    scene=program_command_scene(prior)
    if query["scope"] != wanted or query["point"] != point or query["scene"] != scene:
        raise ValueError("Program role was not declared for this exact command and public predecessor")
    _, source_frame=receipt(source)
    training=[receipt(ref)[0] for ref in binding["reads"] if receipt(ref)[0]["before_ref"]==source]
    if not any(program_command_support(source_frame["frame"][-1], past["action"], window) is not None for past in training):
        raise ValueError("Program role does not reconstruct an original training binding")
    proved=program_command_support(prior["frame"][-1],action,window)==query["support"]
    raw=observed["receipt"]
    feedback=observed["result"]
    expected_status="command_role_observed" if proved else "unknown"
    if (observed["question"] != contract["question"] or
            (raw["before"],raw["event"],raw["action"],raw["status"])
            != (event["before_ref"],event["event_id"],action,expected_status)
            or feedback != dict(scope=contract["subject"][0],before=event["before_ref"],event=event["event_id"],
                                action=action,query_status=expected_status,window="before_dispatch")):
        raise ValueError("Program role observation differs from its confirmed binding")
    if proved and (raw["support"] != query["support"] or raw["parameter"] != query["parameter"]
                   or raw["bindings"] != ({} if query["parameter"] is None else {query["parameter"]: query["support"]})):
        raise ValueError("Program binding substituted a different component")
    return ("resolved","command_role_observed") if proved else ("pending","needs_observation")


def checked_reused_program_role(public, decision, check, prediction, event, prior, receipt):
    call=decision.get("program") or {}
    read=call.get("command_role_read")
    if read is None:
        return None
    scope=read["scope"]
    if len(scope)!=64 or any(c not in "0123456789abcdef" for c in scope):
        raise ValueError("Invalid program command role scope")
    path=Path("learning/program-command-observations")/(scope+".json")
    recorded=json.loads(read_public_file(public,path)[0])
    earlier,_=receipt(read["event"])
    previous,before=receipt(read["before"])
    binding=recorded["binding"]
    role_keys=("definition","step","parameter","scene","contract","point","support")
    recorded_scope=semantic_digest([binding["publication"],*(binding[k] for k in role_keys)])
    requested_scope=semantic_digest([call["publication"],*(binding[k] for k in role_keys)])
    expected_read=dict(scope=recorded_scope,requested_scope=requested_scope,event=recorded["event"],
                       before=recorded["before"],response=recorded["response"])
    action=event["action"]
    if ((check.get("program") or {}).get("command_role_read")!=read or
            read!=expected_read or recorded["scope"]!=scope or previous["sequence"]>=earlier["sequence"] or
            earlier["sequence"]>=event["sequence"] or earlier["completion"]!="confirmed" or
            (earlier["before_ref"],earlier["action"],earlier["sequence"],earlier["response_blob"]) !=
                (recorded["before"],action,recorded["sequence"],recorded["response"]) or
            recorded["action"]!=action or {read["before"],read["event"]}-set(prediction["event_reads"]) or
            action["id"]!=6 or 6 not in prior["available_actions"] or
            (binding["definition"],binding["step"])!=(call["definition"],call["index"]) or
            binding["scene"]!=program_command_scene(prior) or binding["scene"]!=program_command_scene(before) or
            binding["point"]!=[action["x"],action["y"]] or
            program_command_support(prior["frame"][-1],action,binding["contract"])!=binding["support"]):
        raise ValueError("Program reused a role from a different command, binding or scene")
    name=earlier["command_ref"]+".json"
    original=json.loads(read_public_file(public,Path("decisions")/name)[0])
    settled=json.loads(read_public_file(public,Path("checks")/name)[0])
    for original_question in original["question_contracts"]:
        query=(original_question.get("program_binding") or {}).get("query") or {}
        if query.get("scope")!=scope:
            continue
        result=next((r for r in settled.get("program_binding_observations",())
                     if r["question"]==original_question["question"]),None)
        if result is not None and checked_program_binding(original_question,result,earlier,before,receipt)==(
                "resolved","command_role_observed"):
            return read["event"]
    old=original.get("policy") or {}
    query=old.get("command_role_query") or {}
    measured=settled.get("policy") or {}
    if old.get("operation")=="observe_program_binding" and query.get("scope")==scope and measured.get("command_role_receipt"):
        goal=old["goal"]["definition"]
        original_query=dict(source="public_goal",reason=old["operation"],subject=[goal],question=goal,
            program_binding=dict(publication=old["publication"],definition=old["program"],step=old["step"],
                                 query=query,reads=old["event_reads"]))
        observed=dict(question=goal,receipt=measured["command_role_receipt"],result=measured["public_goal_feedback"])
        if checked_program_binding(original_query,observed,earlier,before,receipt)==("resolved","command_role_observed"):
            return read["event"]
    raise ValueError("Program role is missing its original confirmed observation")


def checked_program_numeric(contract, decision, check, prediction, event, prior, response, receipt):
    from tests.bench.v14_numeric_process import binding_read, components, integer_program, read_state
    from tests.bench import measurement_audit as meter

    numeric = contract["program_numeric"]
    action = event["action"]
    published, measured = decision["program"], check["program"]
    frozen = prediction["predicted_values"]
    ports = numeric["ports"]
    stage = numeric["stage"]
    training, _ = receipt(numeric["training"])
    _, original = receipt(numeric["training_before"])
    predecessor, _ = receipt(event["before_ref"])
    reads = set(numeric["reads"])
    candidates = [p for p in decision["task_arbitration"]["candidates"] if p["question"] == contract["question"]]
    if (contract["source"] != "program" or contract["reason"] != "test_program_numeric_step" or
            not candidates or any(p["control"] for p in candidates) or published["purpose"] != "test_program_interface" or
            action["id"] != 6 or 6 not in prior["available_actions"] or
            numeric["action"] != action or numeric["before"] != event["before_ref"] or
            numeric != published["numeric_step"] or numeric != measured["numeric_step"] or
            numeric != frozen["program-numeric-step"] or not ports or
            set(contract["queries"]) != {p["query"] for p in ports} or len(ports) != len(contract["queries"]) or
            (numeric["publication"], numeric["definition"], stage) !=
            (published["publication"], published["definition"], published["index"]) or
            not 1 <= stage <= len(published["training_events"]) or
            numeric["training"] != published["training_events"][stage-1] or
            training["before_ref"] != numeric["training_before"] or
            not {event["before_ref"], numeric["training"], numeric["training_before"]} <= reads or
            not reads <= set(prediction["event_reads"]) or
            any(receipt(ref)[0]["sequence"] >= event["sequence"] for ref in reads) or
            program_command_support(original["frame"][-1], training["action"], numeric["command"]) is None or
            program_command_support(prior["frame"][-1], action, numeric["command"]) != numeric["support"]):
        raise ValueError("Program numeric experiment differs from its frozen source and command binding")
    checks = {p["query"]:p for p in measured["query_judgments"]}
    if len(checks) != len(ports) or set(checks) != set(contract["queries"]):
        raise ValueError("Program receipt changed its required numeric ports")
    before = prior["frame"][-1]
    frames = response["frame"]
    groups = components(before)
    continuous = (transition_condition_continuous(event, prior, response) and
                  (len(before), len(before[0])) == (len(frames[-1]), len(frames[-1][0])))
    known = True
    for index, port in enumerate(ports, 1):
        scope = port["raw"]
        binding = scope["source"]["binding"]
        face = binding["face"]
        source, calibration = face["source"], binding["calibrated_at"]
        if scope["family"] != "measurement" or {source, calibration} - reads:
            raise ValueError("Program numeric port lost its calibrated domain")
        _, initial = receipt(source)
        calibration_event, calibration_packet = receipt(calibration)
        _, calibration_before = receipt(calibration_event["before_ref"])
        box = tuple(face["box"][k] for k in ("x", "y", "width", "height"))
        profiles = [meter.read_colors(frame, box, face["rim"])
                    for frame in [calibration_before["frame"][-1], *calibration_packet["frame"]]]
        directions = [end for end in (False, True)
                      if all(meter.value(profile, face["fill"], binding["blank"], end) is not None for profile in profiles)]
        if ((box, face["fill"], face["rim"]) not in meter.full_faces(initial["frame"][-1]) or
                binding["blank"] == face["rim"] or directions != [binding["from_end"]] or
                not transition_condition_continuous(calibration_event, calibration_before, calibration_packet) or
                not all(calibration_packet[k] == prior[k] for k in ("guid", "game_id", "levels_completed"))):
            raise ValueError("Program numeric port lacks independent public calibration")
        from scripts.v21_numeric_history import check_numeric_history
        check_numeric_history(scope, event, receipt)
        value, state = read_state(scope, before, groups, action, predecessor["action"]["id"])
        expected = port["expected"]
        query = "program-" + semantic_digest([numeric["definition"],stage,numeric["training"],"numeric_program_step"])
        query += "-measurement-" + scope["instance"]
        if (port["query"] != query or (port["window"],port["phase"]) != ("final",-1) or
                frozen[query] != expected or not port["images"] or not 0 <= expected <= scope["capacity"]):
            raise ValueError("Program prediction changed its frozen scalar output")
        for image in port["images"]:
            expr = image["expression"]
            if (image["applicable"] != "proven" or image["value"] != expected or set(image["reads"]) - reads or
                    not all(state["features"].get(k) == v for k,v in expr["guard"]) or
                    integer_program(int(expr["code"]), iter(expr["ports"]), value, state["slots"]) != expected):
                raise ValueError("Program arithmetic does not predict the declared output from its original input")
        readings = [binding_read(binding, frame)[2] for frame in frames] if continuous else []
        actual = readings[-1] if readings and None not in readings else None
        agreement = "unknown" if actual is None else "supported" if actual == expected else "refuted"
        row = checks[query]
        if (row["before"],row["event"],row["port"],row["expected"],row["applicability"]) != (
                event["before_ref"],event["event_id"],index,expected,"experimental"):
            raise ValueError("Program numeric verdict disagrees with the original ordered observation")
        result=(row["raw_value"],row["result"],row["prediction_agreement"],row["raw_effect"])
        deferred=(measured.get("confirmed_waiting_observation") is True and
                  measured["feedback"] in ("effect_query_unknown","output_binding_unproved","post_queries_unresolved") and
                  result==(None,"unknown","unknown",None))
        if not deferred and result!=(actual,agreement,agreement,None if actual is None else actual==expected):
            raise ValueError("Program numeric verdict disagrees with the original ordered observation")
        known &= actual is not None and not deferred
    return ("resolved","checked_program_numeric_prediction") if known else ("pending","needs_observation")


def spatial_role_binding(frame, templates):
    found = None
    for orientation, role in enumerate(templates,1):
        dx,dy,color=role[0]
        for y,line in enumerate(frame):
            for x,ink in enumerate(line):
                if ink!=color:
                    continue
                ox,oy=x-dx,y-dy
                if all(support_color(frame,ox+u,oy+v)==value for u,v,value in role):
                    if found is not None:
                        return "ambiguous",None
                    found={"point":[ox,oy],"orientation":orientation}
    return ("unbound",None) if found is None else ("observed",found)


def checked_spatial_templates(templates, sources):
    learned = 0
    for event, packet in sources.values():
        if event["before_ref"] not in sources or event["action"]["id"]==6:
            continue
        _,prior=sources[event["before_ref"]]
        if event["action"]["id"] not in prior["available_actions"] or not transition_condition_continuous(event,prior,packet):
            continue
        before,after=prior["frame"][-1],packet["frame"][-1]
        if (len(before),len(before[0]))!=(len(after),len(after[0])):
            continue
        forms=templates[:max(1,learned)]
        _,start=spatial_role_binding(before,forms)
        _,finish=spatial_role_binding(after,templates[:learned+1])
        if start is None or finish is None:
            continue
        if ((learned==0 and start["point"]!=finish["point"]) or
                (learned>0 and finish["orientation"]==learned+1)):
            learned+=1
            if learned==len(templates):
                return
    raise ValueError("Spatial role or orientation lacks its contiguous observation source")


def readable_visual_frontier(step, frontier, role, frame):
    x, y = step["landing"]
    return (step.get("observe_frontier") is True and step["prepares"] is True and step["signal_after"] is None
            and step["landing"] == frontier and step["landing"] != step["before"]
            and set(step["action"]) == {"id"} and step["action"]["id"] not in (0, 6) and bool(role)
            and all(0 <= y + v < len(frame) and 0 <= x + u < len(frame[y + v]) for u, v, _ in role))


def checked_visual_preparation(decision, check, prediction, event, prior, response, receipt, *, frontier_experiments=False):
    from scripts.v14_control_qualification import visual_value

    plan = decision.get("visual_preparation")
    reported = check.get("visual_preparation_confirmation")
    if plan != prediction.get("visual_preparation"):
        raise ValueError("Visual preparation changed between the frozen decision and prediction")
    if plan is None:
        if reported is not None:
            raise ValueError("Visual preparation has no frozen original plan")
        return None

    def value(record):
        return None if record is None else dict(record, mask=str(record["mask"]))

    model = decision.get("spatial_experiment") or {}
    step = plan["next"]
    templates = [plan["role"], *plan["orientations"]]
    before = prior["frame"][-1]
    refs = plan["role_reads"]
    action = event["action"]
    if "observe_frontier" in step:
        followable = (frontier_experiments and readable_visual_frontier(step, plan["frontier"], plan["role"], before)
                      and model.get("reason") == "experiment_on_unknown_visual_effect" and model.get("contact") is None)
    else:
        followable = (step["signal_after"] is not None if step["prepares"] else
                      step["signal_after"] is None and step["landing"] == plan["frontier"])
    if (len(action)!=1 or plan["before_ref"]!=event["before_ref"] or action != plan["action"]
            or action != {"id":model.get("id")} or action["id"] not in prior["available_actions"]
            or model.get("executes_contact",False) or model.get("role")!=plan["start"]["point"]
            or model.get("destination")!=plan["landing"] or model.get("frontier")!=plan["frontier"]
            or value(model.get("expected"))!=plan["after"] or not followable
            or step["before"]!=plan["landing"] or step["signal_before"]!=plan["after"] or
            set(step["action"])!={"id"} or
            step["action"]["id"] not in prior["available_actions"]
            or len(set(refs))<2 or not set(refs)<=set(prediction["event_reads"])
            or spatial_role_binding(before,templates)[1] != plan["start"]):
        raise ValueError("Visual preparation lost its finite role, legal command or frozen next step")
    sources={ref:receipt(ref) for ref in refs}
    if any(r["sequence"]>=event["sequence"] for r,_ in sources.values()):
        raise ValueError("Visual preparation used a future binding")
    checked_spatial_templates(templates,sources)
    readable = receipt_boundary(event,prior,response)=="continuous" and all(
        len(f)==len(before) and len(f[0])==len(before[0]) for f in response["frame"])
    landed = spatial_role_binding(response["frame"][-1], templates)[1] if readable else None
    signal = visual_value(response["frame"][-1],plan["field"]) if readable else None
    movement = check.get("spatial_feedback") or {}
    visual = check.get("visual_feedback") or {}
    matched = (landed is not None and landed["point"]==movement.get("after")==plan["landing"]
               and signal==plan["after"]==value(visual.get("actual")) and visual.get("verdict")=="supported")
    expected = dict(event=event["event_id"],before_ref=event["before_ref"],action=action,response=event["response_blob"],
                    phase=len(response["frame"])-1,landing=plan["landing"],signal=signal,frontier=plan["frontier"],
                    next=step,field=plan["field"],role=plan["role"],orientations=plan["orientations"]) if matched else None
    if expected!=reported:
        raise ValueError("Visual preparation confirmation disagrees with the actual landing and visual reading")
    return expected


def checked_visual_continuations(decision, event, previous_event, prior, confirmation, *, required, frontier_experiments=False):
    from scripts.v14_control_qualification import visual_value

    arbitration=decision.get("task_arbitration") or {}
    offers=[p for p in arbitration.get("candidates",()) if p["source"]=="spatial"]
    proposals=[p for p in (decision.get("spatial_experiment"), decision.get("spatial_baseline")) if p]
    expected=[]
    verified_offers=[]
    for offer in offers:
        model=next((p for p in proposals
                    if p["reason"]==offer["reason"] and {"id":p["id"]}==offer["action"]
                    and len(offer["subject"])>=2 and offer["subject"][1]==p.get("frontier")), None)
        proof=offer.get("visual_continuation")
        if proof != (model or {}).get("visual_continuation"):
            raise ValueError("Ordinary arbitration changed the revalidated visual continuation")
        if proof is None:
            continue
        if not required or confirmation is None:
            raise ValueError("A visual continuation has no previous supported preparation")
        step=confirmation["next"]
        frame=prior["frame"][-1]
        templates=[confirmation["role"],*confirmation["orientations"]]
        _,bound=spatial_role_binding(frame,templates)
        model_signal=model.get("expected")
        expected_signal=None if model_signal is None else dict(model_signal,mask=str(model_signal["mask"]))
        observe_frontier="observe_frontier" in step
        followable = (frontier_experiments and readable_visual_frontier(step, confirmation["frontier"], confirmation["role"], frame)
                      and model["reason"] == "experiment_on_unknown_visual_effect" and model.get("contact") is None
                      and offer.get("contrast") is True and offer.get("control") is False
                      and offer.get("control_use") is None) if observe_frontier else expected_signal is not None
        if (previous_event["event_id"]!=event["before_ref"] or confirmation["event"]!=event["before_ref"]
                or confirmation["response"]!=previous_event["response_blob"] or proof!=dict(previous=confirmation,next=step)
                or step["action"]!=offer["action"] or step["action"]["id"] not in prior["available_actions"]
                or not step["prepares"] or model.get("executes_contact",False) or bound is None
                or bound["point"]!=confirmation["landing"] or model["role"]!=step["before"] or
                model["destination"]!=step["landing"] or model["frontier"]!=confirmation["frontier"] or
                visual_value(frame,confirmation["field"])!=step["signal_before"]
                or expected_signal!=step["signal_after"] or not followable):
            raise ValueError("Visual continuation changed its actual prefix, legal command or prospective reader")
        if offer.get("ready"):
            expected.append(offer["question"])
            verified_offers.append(offer)
    for contract in decision.get("question_contracts",()):
        offer=next((p for p in verified_offers if p["question"]==contract["question"]
                    and p["action"]==contract.get("action")),None)
        proof=(offer or {}).get("visual_continuation")
        if contract.get("visual_continuation")!=proof:
            raise ValueError("A serviced visual continuation lost its verified original proof")
        if proof is not None and "observe_frontier" in proof["next"] and contract.get("control_use") is not None:
            raise ValueError("An unknown visual frontier acquired control evidence")
    expected=sorted(set(expected))
    if (required and "visual_continuations" not in arbitration) or expected!=arbitration.get("visual_continuations",[]):
        raise ValueError("A verified visual preparation lost its ordinary arbitration opportunity")
    if not set(expected)<=set(arbitration.get("branch_continuations",())):
        raise ValueError("A verified visual continuation lost its ready turn")
    return expected


def contact_retry_witness(model, before, known):
    """Locate the earlier rejection in the frozen observations of this same point."""
    contact=model.get("contact") or {}
    reads=set(model.get("reads",()))
    if (model.get("reason")!="experiment_on_contact_relation" or not contact or not before or
            contact.get("point")!=model.get("frontier") or contact.get("selected_at")!=before or
            before not in reads or not reads<=known):
        return None
    conditions=contact.get("conditions") or {}
    now=conditions.get("signature")
    if conditions.get("judgment")!="unknown" or type(now) is not int:
        return None
    for row in conditions.get("occurrences",()):
        source=row.get("event")
        if (row.get("admitted") is False and row.get("point")==contact["point"] and
                type(row.get("signature")) is int and row["signature"]!=now and
                source!=before and source in reads and source in conditions.get("sample_events",()) and
                source in conditions.get("reads",()) and row.get("proofs") and
                all(set(proof)<=known for proof in row["proofs"])):
            return dict(before=before,source=source,point=contact["point"],prior=row["signature"],current=now)
    return None


def contact_identity(session, level, role, point, site, field, terminal):
    def field_key(f):
        return [*(f["box"][k] for k in ("x", "y", "width", "height")), f["background"], f["scale"]]

    value = [site["value"][k] for k in ("width", "height", "mask", "pigment")]
    return semantic_digest([session, level, role, point, field_key(site["field"]), value, field_key(field), terminal])


def checked_contact_receipt(samples, event, prior, response, sample, receipt):
    from tests.bench.autonomous_audit import audit_contact_sample

    ref = event["event_id"]
    if (ref in samples or sample.get("session") != [prior["game_id"], prior["guid"]]
            or sample.get("action") != event["action"]["id"]):
        raise ValueError("Changed paid contact session or command")
    witness = sample["motion_event"]
    parents = {ref: event["before_ref"], witness: receipt(witness)[0]["before_ref"]}
    sources = {witness, parents[witness], sample["site"]["event"]}
    if any(receipt(e)[0]["sequence"] >= event["sequence"] for e in sources):
        raise ValueError("Contact training read its future")
    audit_contact_sample(sample, ref, prior, response, {e: receipt(e)[1] for e in sources}, parents)
    samples[ref] = sample


def checked_contact_candidates(decision, prior, known, samples, receipt):
    from tests.bench.autonomous_audit import audit_contact_plan, decode_value, signature

    arb = decision["task_arbitration"]
    model = decision.get("contact_candidate")
    reasons = ("experiment_on_contact_relation", "learned_visual_contact")
    proposals = [p for p in arb["candidates"] if p["source"] == "spatial" and p["reason"] in reasons]
    if (len(proposals) != int(model is not None)
            or any("contact_retry" in p and p not in proposals for p in arb["candidates"])):
        raise ValueError("Missing or invented candidate for contact")
    if model is None:
        if (decision.get("spatial_experiment") or {}).get("reason") in reasons:
            raise ValueError("Unreported contact execution")
        return
    offer = proposals[0]
    plan, trial = model["contact"], model["contact_trial"]
    before = decision["before_ref"]
    executing = model["executes_contact"]
    terminal = model["id"] if executing else model["terminal_contact_step"]["action"]
    point, site, field = plan["point"], plan["site"], plan["field"]
    binding = contact_identity([prior["game_id"], prior["guid"]], prior["levels_completed"], trial["role"],
                               point, site, field, terminal)
    frame = prior["frame"][-1]
    kind, origin = spatial_role_binding(frame, [trial["role"], *trial["orientations"]])
    reads = set(model["reads"])
    current = decode_value(frame, field) == plan["context"]
    subject = [model["reason"], point] + ([model.get("probe_scope")] if executing else [])
    continuation = model.get("visual_terminal_continuation")
    if (offer.get("visual_terminal_continuation") != continuation
            or continuation is not None and (not executing or plan["selected_at"] != before
                or continuation["previous"]["event"] != before
                or continuation["previous"]["next"] != continuation["next"])):
        raise ValueError("Terminal continuation changed its selection receipt")
    if (kind != "observed" or origin["point"] != model["role"] or point != model["frontier"]
            or trial["terminal"] != terminal or trial["binding"] != binding or trial["current"] is not current
            or terminal not in prior["available_actions"] or terminal != plan["progress"]["action"]
            or not reads <= known or plan["selected_at"] not in reads or decode_value(frame, site["field"]) != site["value"]
            or offer["action"] != {"id": model["id"]} or offer["reason"] != model["reason"] or offer["subject"] != subject
            or executing and (not current or not model.get("probe_scope") or model["destination"] != point)):
        raise ValueError("Contact changed its frozen terminal binding")
    if offer["question"] not in arb["served"] and decision.get("spatial_experiment") == model:
        raise ValueError("Unserved contact was recorded as executed")
    if offer["question"] in arb["served"]:
        contracts = [c for c in decision["question_contracts"] if c["question"] == offer["question"]]
        if (len(contracts) != 1 or ("spatial_probe" in contracts[0]) != executing
                or decision.get("spatial_experiment") != model):
            raise ValueError("Missing contact prediction or wrong preparation")
    cutoff = receipt(plan["selected_at"])[0]["sequence"]
    training = {e: s for e, s in samples.items() if receipt(e)[0]["sequence"] <= cutoff}
    records = dict.fromkeys(training)
    records[plan["selected_at"]] = None
    records[site["event"]] = receipt(site["event"])[1]
    judgment, _ = audit_contact_plan(plan, training, reads, records, executing=executing, before=prior)
    rows, eligible = [], []
    now = signature(plan["context"], site["value"])
    for ref, s in training.items():
        previous = signature(s["context"], s["site"]["value"])
        key = contact_identity(s["session"], s["level"], s["role"], s["point"], s["site"], s["field"], s["action"])
        proof = sorted({ref, s["before"], s["site"]["event"], s["motion_event"]})
        rows.append(dict(event=ref, action=s["action"], point=s["point"], binding=key,
                         signature=previous, admitted=s["outcome"] != "blocked", proofs=[proof]))
        if (continuation is None and not offer["control"] and model["reason"] == reasons[0]
                and current and plan["selected_at"] == before
                and judgment == "unknown" and ref != before and key == binding
                and s["outcome"] == "blocked" and previous != now):
            eligible.append(ref)
    def order(r):
        return (r["signature"], r["admitted"], r["event"], r["point"], r["action"])
    expected = dict(before=before, binding=binding, terminal=terminal, point=point, current=now, sources=sorted(eligible))
    if (sorted(rows, key=order) != plan["conditions"]["occurrences"]
            or ("contact_retry" in offer) != bool(eligible) or eligible and offer["contact_retry"] != expected):
        raise ValueError("Omitted or invented paid retry evidence")


def checked_spatial_starts(decision, prior, known, version, *, samples=None, receipt=None):
    arb=decision.get("task_arbitration") or {}
    reported=arb.get("spatial_start_version",0)
    if (type(reported) is not int or reported!=version or bool(version)!=("spatial_starts" in arb)):
        raise ValueError("Spatial experiment start protocol changed at dispatch")
    if version == 4:
        checked_contact_candidates(decision, prior, known, samples, receipt)
    for p in arb.get("candidates",()):
        if version == 4 or "contact_retry" not in p:
            continue
        witness=p["contact_retry"]
        models=[m for m in (decision.get("spatial_experiment"),decision.get("spatial_baseline"),decision.get("contact_candidate")) if m and
                p["action"]=={"id":m["id"]} and p["reason"]==m["reason"] and
                p.get("subject",[])[:2]==[m["reason"],m.get("frontier")]]
        if (version not in (2,3) or p["source"]!="spatial" or p.get("control") or not isinstance(witness,dict) or
                not any(contact_retry_witness(m,decision["before_ref"],known)==witness for m in models)):
            raise ValueError("Unverified change of contact conditions")
    if not version:
        return
    for question in arb["spatial_starts"]:
        offers=[p for p in arb["candidates"] if p["question"]==question and p["ready"]]
        if len(offers)!=1 or offers[0]["source"]!="spatial" or offers[0]["control"]:
            raise ValueError("Spatial experiment start lacks a unique observational offer")
        p=offers[0]
        models=[m for m in (decision.get("spatial_experiment"),decision.get("spatial_baseline"),decision.get("contact_candidate")) if m and
                p["action"]=={"id":m["id"]} and p["reason"]==m["reason"] and m["id"] in prior["available_actions"]]
        if not any(m.get("reads") and set(m["reads"])<=known and m.get("role") is not None and
                   m.get("frontier") is not None and p["subject"]==[p["reason"],m["frontier"]]+
                   ([m["probe_scope"]] if m.get("probe_scope") is not None else []) and
                   (m["role"]==m["frontier"] and m["destination"] is None and m.get("probe_scope")
                    if p["reason"]=="test_unbound_spatial_action" else
                    m.get("destination") is not None and m["role"]!=m["destination"]) for m in models):
            raise ValueError("Spatial experiment start has no matching prior observations")


def checked_terminal_visual_offers(decision,event,prior,confirmation):
    from scripts.v14_control_qualification import visual_value

    arb=decision.get("task_arbitration") or {}
    sources=[p for p in (decision.get("spatial_experiment"),decision.get("spatial_baseline"),decision.get("contact_candidate")) if p]
    verified=[]
    for offer in arb.get("candidates",()):
        terminal=offer.get("visual_terminal_continuation")
        if terminal is None:
            continue
        model=next((p for p in sources if p.get("visual_terminal_continuation")==terminal),None)
        if (confirmation is None or not model or not model.get("executes_contact") or
                not model.get("contact") or offer["source"]!="spatial" or offer["control"] or
                offer["question"] in arb.get("branch_continuations",())):
            raise ValueError("Terminal contact acquired service or control without its prepared experiment")
        step=confirmation["next"]
        contact=model["contact"]
        field=confirmation["field"]
        frame=prior["frame"][-1]
        site=contact["site"]
        actual=visual_value(frame,site["field"])
        _,binding=spatial_role_binding(frame,[confirmation["role"],*confirmation["orientations"]])
        if (actual!=dict(site["value"],mask=str(site["value"]["mask"]))
                or contact["point"]!=step["landing"] or model["destination"]!=step["landing"]
                or model["role"]!=step["before"] or model["frontier"]!=confirmation["frontier"]
                or terminal!=dict(previous=confirmation,next=step) or confirmation["event"]!=event["before_ref"]
                or step["prepares"] or step["signal_after"] is not None or step["action"]!=offer["action"]
                or step["action"]["id"] not in prior["available_actions"]
                or binding is None or binding["point"]!=step["before"]
                or visual_value(frame,field)!=step["signal_before"]):
            raise ValueError("Terminal contact changed its verified role, site or visible context")
        if offer["ready"]:
            verified.append(dict(event=event["event_id"],previous=confirmation["event"],question=offer["question"],
                                 action=offer["action"],target=contact["point"],judgment=contact["conditions"]["judgment"],
                                 dispatched=offer["question"]==arb["choice"]["question"],same_command=event["action"]==offer["action"]))
    return verified


def checked_visual_continuation_answer(contract, row, event, prior, response):
    from scripts.v14_control_qualification import visual_value

    proof=contract["visual_continuation"]
    previous,step=proof["previous"],proof["next"]
    if proof!=row.get("visual_continuation") or previous["event"]!=event["before_ref"] or step["action"]!=event["action"]:
        raise ValueError("Visual continuation used someone else's public command")
    initial=prior["frame"][-1]
    boundary=receipt_boundary(event,prior,response)
    readable=boundary=="continuous" and all(
        len(f)==len(initial) and len(f[0])==len(initial[0]) for f in response["frame"])
    frame=response["frame"][-1]
    final=spatial_role_binding(frame,[previous["role"],*previous["orientations"]])[1] if readable else None
    landing=final["point"] if final else None
    signal=visual_value(frame,previous["field"]) if readable else None
    expected=dict(event=event["event_id"],previous=previous["event"],response=event["response_blob"],
                  landing=landing,signal=signal)
    observe_frontier = "observe_frontier" in step
    if observe_frontier:
        binding=spatial_role_binding(initial,[previous["role"],*previous["orientations"]])[1]
        if (not readable_visual_frontier(step,previous["frontier"],previous["role"],initial)
                or previous["next"] != step or step["action"]["id"] not in prior["available_actions"]
                or binding is None or binding["point"] != step["before"]
                or visual_value(initial,previous["field"]) != step["signal_before"]):
            raise ValueError("Visual frontier experiment lacks its readable frozen role, command or unknown outcome")
        landing_status = "unread" if landing is None else "supported" if landing == step["landing"] else "refuted"
        signal_change = "unread" if signal is None else "unchanged" if signal == step["signal_before"] else "changed"
        old, new, state=prior["levels_completed"],response["levels_completed"],response["state"]
        public_outcome=dict(levels_before=old,levels_after=new,advanced=new>old,state=state,terminal=state in ("WIN","GAME_OVER"))
        boundary_observed=boundary in ("continuous","level_boundary") and (public_outcome["advanced"] or public_outcome["terminal"])
        if boundary_observed:
            status="boundary_observed"
        elif landing_status=="refuted":
            status="refuted"
        elif landing_status=="supported" and signal is not None:
            status="observed"
        else:
            status="unread"
        expected.update(landing_status=landing_status,signal_change=signal_change,public_outcome=public_outcome)
    else:
        status=("unread" if landing is None or signal is None else
                "supported" if landing==step["landing"] and signal==step["signal_after"] else "refuted")
    expected["status"]=status
    if row.get("visual_answer")!=expected:
        raise ValueError("Visual continuation answer disagrees with its own original response")
    prefix="visual_frontier_" if observe_frontier else "visual_continuation_"
    return ("pending" if status=="unread" else "resolved",prefix+status)


def checked_legacy_contact(contract, row, decision, check, prediction, event, prior, response, receipt):
    """Verify the old unscoped observation's *pending* result. No retrospective forecast."""
    from scripts.v14_control_qualification import visual_value

    arb = decision.get("task_arbitration") or {}
    model = decision.get("spatial_experiment") or {}
    contact = model.get("contact") or {}
    feedback = check.get("contact_feedback") or {}
    before = event["before_ref"]
    point = contact.get("point")
    subject = ["experiment_on_contact_relation", point]
    question = semantic_digest(["spatial", subject])
    action = event["action"]
    if (arb.get("spatial_start_version") not in (1, 2) or not feedback or not contact
            or question not in arb.get("spatial_starts", ()) or question not in arb.get("served", ())
            or model.get("executes_contact") is not True or model.get("probe_scope") is not None):
        return None
    if (contract != dict(source="spatial", question=question, subject=subject, reason=subject[0],
                         before_ref=before, action=action, queries=[], model=None)
            or set(row) != {"event", "before_ref", "question", "source", "action", "queries",
                            "status", "reason", "attempted"}
            or model != prediction.get("spatial_experiment") or model.get("reason") != subject[0]
            or prediction["predicted_values"].get("question-" + question) != contract
            or model.get("destination") != point or model.get("frontier") != point
            or action != {"id": model.get("id")} or action["id"] not in prior["available_actions"]
            or contact.get("selected_at") != before or before not in model["reads"]
            or not set(model["reads"]) <= set(prediction["event_reads"])):
        raise ValueError("Unscoped contact changed its original command or acquisition request")
    sources = {ref: receipt(ref) for ref in model["reads"]}
    if any(e["sequence"] >= event["sequence"] for e, _ in sources.values()):
        raise ValueError("Contact was offered with subsequent observations")
    templates = [feedback["role"]]
    checked_spatial_templates(templates, sources)
    motion = sources.get(feedback["motion_event"])
    if not motion or motion[0]["before_ref"] not in sources or motion[0]["action"] != action:
        raise ValueError("Contact lost the original observed motion")
    def position(frame):
        bound = spatial_role_binding(frame, templates)[1]
        return None if bound is None else bound["point"]
    first = position(sources[motion[0]["before_ref"]][1]["frame"][-1])
    last = position(motion[1]["frame"][-1])
    frame = prior["frame"][-1]
    origin = position(frame)
    if (not first or not last or first == last or origin != model["role"] or origin is None
            or [o + b - a for o, a, b in zip(origin, first, last, strict=True)] != point
            or any(feedback[k] != contact[k] for k in ("point", "field", "site", "context"))
            or feedback["origin"] != origin or feedback["action"] != action["id"]
            or feedback["level"] != prior["levels_completed"] or feedback["before"] != before
            or feedback["event"] != event["event_id"] or feedback["public_state"] != response["state"]):
        raise ValueError("Contact position or feedback differs from the prior role and command")
    for field, value in ((contact["field"], contact["context"]), (contact["site"]["field"], contact["site"]["value"])):
        if visual_value(frame, field) != dict(value, mask=str(value["mask"])):
            raise ValueError("Contact field differs from the actual predecessor")
    # No role was bound to the old question. Only recognize the independently
    # observable, fully stationary continuous trace. It grants no support.
    if receipt_boundary(event, prior, response) != "continuous" or not response["frame"]:
        return None
    if not all(position(f) == origin for f in response["frame"]):
        return None
    if feedback["outcome"] != "blocked":
        raise ValueError("Contact did not report the stationary outcome")
    return "pending", "needs_observation"


def spatial_question_identity(identity, contract, decision, *, scoped_control_ranking):
    """Mirror the ordering of spatial identity components in ActionAgenda."""
    from tests.bench.v14_computation_process import digest

    use = contract.get("control_use")
    if scoped_control_ranking and use is not None:
        definition = use["definition"]
        scope = digest(definition)
        probe, target = contract["spatial_probe"], definition["target"]
        forecast = probe.get("forecast")
        offers = [p for p in decision["task_arbitration"]["candidates"]
                  if p["question"] == contract["question"] and p["source"] == "spatial"
                  and p["action"] == contract["action"] and p["subject"] == contract["subject"]]
        if (definition["owner"] != "spatial" or definition["action"] != contract["action"]
                or any(target[k] != probe[k] for k in ("role", "orientations", "binding"))
                or forecast is None or any(target[k] != forecast[k] for k in ("destination", "orientation"))
                or use["scope"] != scope or use["question"] != contract["question"]
                or len(offers) != 1 or (offers[0].get("control_use") or {}).get("scope") != scope):
            raise ValueError("Spatial question changed its scoped control identity")
        identity = [identity, scope]
    continuation = contract.get("visual_continuation")
    if continuation is not None:
        step = continuation["next"]
        identity = [identity, continuation["previous"]["event"], step["before"], step["landing"]]
    return semantic_digest(["spatial", identity])


def checked_stationary_probe_review(decision, event, prior, receipt, *, enabled):
    """Verify a reason to vary exploration. A forecast or a control grant cannot be inferred."""
    from tests.bench.v14_computation_process import action_key, frame_identity

    if "spatial_probe_review" not in decision:
        return
    review = decision["spatial_probe_review"]
    if (not enabled or not isinstance(review, dict) or set(review) != {"before", "basis", "changed", "proposed", "reason"}
            or review["before"] != event["before_ref"] or type(review["changed"]) is not bool):
        raise ValueError("Unbound spatial review")
    basis = review["basis"]
    if not isinstance(basis, dict) or set(basis) != {
            "id", "previous", "binding", "role", "orientations", "role_reads", "witnesses", "scope"}:
        raise ValueError("Changed spatial review basis")
    offer = decision.get("spatial_baseline") or decision.get("spatial_experiment") or {}
    first = basis["id"]
    previous, current = receipt(review["before"])
    if (current != prior or previous["sequence"] >= event["sequence"]
            or any(type(i) is not int or not 1 <= i <= 5 for i in (first, basis["previous"]))
            or previous["action"] != {"id": basis["previous"]} or first not in prior["available_actions"]
            or review["proposed"] not in prior["available_actions"] or type(review["proposed"]) is not int
            or review["changed"] != (review["proposed"] != first) or review["proposed"] != offer.get("id")
            or review["reason"] != offer.get("reason") or not review["changed"] and
            review["reason"] != "test_unbound_spatial_action"):
        raise ValueError("Changed spatial proposal or predecessor")
    templates = [basis["role"], *basis["orientations"]]
    if any(not role or any(len(cell) != 3 or any(type(v) is not int for v in cell)
                           or min(cell[:2]) < 0 or not 0 <= cell[2] <= 15 for cell in role)
           or len({tuple(cell[:2]) for cell in role}) != len(role) for role in templates):
        raise ValueError("Invalid stationary role")
    sources = {ref: receipt(ref) for ref in basis["role_reads"]}
    if len(sources) < 2 or any(e["sequence"] >= event["sequence"] for e, _ in sources.values()):
        raise ValueError("Late spatial role evidence")
    checked_spatial_templates(templates, sources)
    frame = prior["frame"][-1]
    start = spatial_role_binding(frame, templates)[1]
    context = semantic_digest([prior["levels_completed"], *frame_identity(frame),
                               sorted(prior["available_actions"]), action_key(previous["action"])])
    if (not start or start != basis["binding"] or basis["scope"] != semantic_digest([context, templates[0], templates[1:]])
            or len(basis["witnesses"]) != 2):
        raise ValueError("Changed stationary role or experiment scope")
    shape = templates[start["orientation"] - 1]
    cells = {(x+i, y+j) for x, y, _ in shape for i in (-1, 0, 1) for j in (-1, 0, 1)}
    domains = ("game_id", "guid", "state", "levels_completed", "win_levels", "available_actions", "full_reset")
    seen = {tuple(start["point"])}
    for row in basis["witnesses"]:
        earlier, old = receipt(row["before"])
        later, after = receipt(row["event"])
        a = old["frame"][-1]
        bound = spatial_role_binding(a, templates)[1]
        if (set(row) != {"before", "event", "origin"} or not bound or bound["point"] != row["origin"]
                or bound["orientation"] != start["orientation"] or tuple(row["origin"]) in seen
                or later["event_id"] != row["event"] or earlier["event_id"] != row["before"]
                or later["before_ref"] != row["before"] or earlier["action"] != previous["action"]
                or not earlier["sequence"] < later["sequence"] < event["sequence"]
                or later["action"] != {"id": first} or receipt_boundary(later, old, after) != "continuous"
                or any(old[k] != prior[k] or after[k] != old[k] for k in domains)
                or (len(a), len(a[0])) != (len(frame), len(frame[0])) or not after["frame"]
                or any(phase != a for phase in after["frame"])):
            raise ValueError("Stationary comparison lost a distinct unchanged receipt")
        seen.add(tuple(row["origin"]))
        x, y = start["point"]
        u, v = row["origin"]
        if any(support_color(a, u+i, v+j) != support_color(frame, x+i, y+j) for i, j in cells):
            raise ValueError("Spatial comparison crossed a contact boundary")


def checked_spatial_probe(contract,row,decision,prediction,event,prior,response,receipt,*,scoped_control_ranking=False):
    from tests.bench.v14_computation_process import action_key, frame_identity

    q=contract["spatial_probe"]
    model=decision.get("spatial_experiment")
    forecast=q.get("forecast")
    reason=contract["reason"]
    action=event["action"]
    templates=[q["role"],*q["orientations"]]
    sources={ref:receipt(ref) for ref in q["reads"]}
    predecessor=receipt(event["before_ref"])[0]
    before=prior["frame"][-1]
    context=semantic_digest([prior["levels_completed"],*frame_identity(before),
                             sorted(prior["available_actions"]),action_key(predecessor["action"])])
    scope=semantic_digest([context,q["role"],q["orientations"]])
    frontier=q["binding"]["point"] if forecast is None else forecast["frontier"]
    survey=q.get("survey")
    if survey is not None:
        scene=survey.get("scene")
        if (scene not in sources or forecast is None
                or survey!={"viewpoint":frontier,"step":forecast["destination"],"window":"final","scene":scene}
                or (model is not None and ((model.get("survey") or {}).get("viewpoint")!=frontier
                    or (model.get("survey") or {}).get("step")!=forecast["destination"]
                    or (model.get("survey") or {}).get("scene")!=scene))):
            raise ValueError("Survey changed its declared step or final viewpoint")
        subject=[reason,frontier]
        domain=semantic_digest([scene,prior["game_id"],prior["guid"],prior["levels_completed"],
                                [len(before),len(before[0])],q["role"]])
        if model is not None and model.get("survey_domain")!=domain:
            raise ValueError("Survey changed the scene or spatial role of its original viewpoint")
        identity=[*subject,domain]
        expected_reason="inspect_unseen_neighborhood"
    else:
        subject=[reason,frontier,scope]
        identity=[*subject,action_key(action)]
        expected_reason="test_unbound_spatial_action" if forecast is None else "experiment_at_learned_spatial_frontier"
        if reason in ("experiment_on_contact_relation", "learned_visual_contact"):
            if ((decision.get("task_arbitration") or {}).get("spatial_start_version") not in (3, 4) or
                    not model or model.get("executes_contact") is not True or not forecast or
                    (model.get("contact") or {}).get("point") != frontier or forecast["destination"] != frontier
                    or frontier == q["binding"]["point"] or prediction.get("spatial_experiment") != model):
                raise ValueError("Contact probe lost its original landing or observation contract")
            expected_reason=reason
    question=spatial_question_identity(identity,contract,decision,scoped_control_ranking=scoped_control_ranking)
    if (contract["source"]!="spatial" or reason!=expected_reason or
            contract["question"]!=question or contract["subject"]!=subject or q["scope"]!=scope or
            q!=row.get("spatial_probe") or q["before_ref"]!=event["before_ref"] or q["action"]!=action or
            action["id"] not in prior["available_actions"] or
            prediction["predicted_values"].get("question-"+question)!=contract or
            len(sources)<2 or not sources.keys()<=set(prediction["event_reads"]) or
            any(origin["sequence"]>=event["sequence"] for origin,_ in sources.values()) or
            (model is not None and (contract["reason"]!=model["reason"] or action!={"id":model["id"]} or
                model["role"]!=q["binding"]["point"] or model.get("survey_scope" if survey is not None else "probe_scope")!=scope or model["reads"]!=q["reads"] or
                model["frontier"]!=frontier))):
        raise ValueError("Spatial question changed its original declared role or command")
    role_refs=q["reads"] if forecast is None else forecast["role_reads"]
    if (len(set(role_refs))<2 or q["reads"][:len(role_refs)]!=role_refs or
            (forecast is not None and model is not None and (forecast["destination"]!=model["destination"] or
                forecast["orientation"]!=(model.get("pose") or {}).get("after")))):
        raise ValueError("Spatial question changed its declared destination or role sources")
    if any(not role or any(len(cell)!=3 or any(type(v) is not int for v in cell) or
                          min(cell[:2])<0 or not 0<=cell[2]<=15 for cell in role) or
           len({tuple(cell[:2]) for cell in role})!=len(role) for role in templates):
        raise ValueError("Invalid frozen spatial role template")
    checked_spatial_templates(templates,{ref:sources[ref] for ref in role_refs})
    _,start=spatial_role_binding(before,templates)
    if start!=q["binding"]:
        raise ValueError("Spatial probe lost its uniquely bound original predecessor")
    boundary=receipt_boundary(event,prior,response)
    readable=boundary=="continuous"
    phases=[]
    for phase,frame in enumerate(response["frame"]):
        readable=readable and (len(frame),len(frame[0]))==(len(before),len(before[0]))
        status,binding=spatial_role_binding(frame,templates) if readable else ("outside_continuous_extent",None)
        phases.append(dict(phase=phase,status=status,binding=binding))
    first=start["point"]
    for current in phases:
        binding=current["binding"]
        if binding is None or binding["point"]!=start["point"]:
            first=None if binding is None else binding["point"]
            break
    final=phases[-1]["binding"]
    expected=dict(boundary=boundary,phases=phases,first_landing=first,final=final)
    if "occupation_version" in q:
        from scripts.v21_phase_occupation import occupation
        if type(q["occupation_version"]) is not int or q["occupation_version"] not in (1, 2):
            raise ValueError("Invalid spatial occupation contract")
        expected["occupation"] = occupation(q, before, response["frame"], phases, boundary)
    if "side_forecast" in q:
        from scripts.v21_spatial_crossing import checked_crossing
        if forecast is None or "occupation" not in expected:
            raise ValueError("Spatial crossing lost its endpoint or phase contract")
        expected["side_forecast"] = checked_crossing(q, before, response, expected)
    answer="spatial_transport_observed"
    if forecast is not None:
        agrees=(final is not None and final["point"]==forecast["destination"] and
                forecast["orientation"] in (None,final["orientation"]))
        expected["forecast_agreement"]="unknown" if final is None else "supported" if agrees else "refuted"
        answer="spatial_destination_supported" if agrees else "spatial_destination_refuted"
    arrived=survey is not None and final is not None and final["point"]==frontier
    if survey is not None:
        shape, digest=frame_identity(response["frame"][-1])
        expected["viewpoint_frame"]=(dict(point=final["point"],phase=len(phases)-1,shape=shape,digest=digest)
                                     if arrived else None)
    if semantic_digest(row.get("observed")) != semantic_digest(expected):
        raise ValueError("Spatial question disagrees with its raw ordered frames")
    interrupted = (forecast is None and q.get("occupation_version") == 2 and
                   expected["occupation"]["timing"]["status"] != "covered")
    if first is None or final is None or interrupted:
        return ("pending","spatial_window_unresolved")
    if survey is not None:
        return ("resolved","survey_viewpoint_observed") if arrived else ("pending","survey_viewpoint_pending")
    return ("resolved",answer)


def checked_stationary_spatial_effects(decision,check,prediction,event,prior,response,receipt,*,enabled,scoped_control_ranking=False):
    from tests.bench.v14_numeric_process import components

    evidence=check.get("evidence") or {}
    effects=evidence.get("effects",())
    reported=[e for e in effects if (e.get("context") or {}).get("stationary_probe")]
    if not enabled:
        if reported:
            raise ValueError("Stationary spatial evidence lacks its session contract")
        return
    if any(e["family"]=="translation" and e["values"]==[0,0] and e not in reported for e in effects):
        raise ValueError("Zero displacement lacks a frozen spatial probe")
    rows={r["question"]:r for r in check.get("question_settlement",{}).get("questions",())}
    expected={}
    groups=None
    for contract in decision.get("question_contracts",()):
        q=contract.get("spatial_probe")
        if q is None:
            continue
        question=contract["question"]
        row=rows.get(question)
        if row is None:
            raise ValueError("Stationary evidence lost its original spatial question")
        checked_spatial_probe(contract,row,decision,prediction,event,prior,response,receipt,
                              scoped_control_ranking=scoped_control_ranking)
        observed=row["observed"]
        if any(p["binding"]!=q["binding"] for p in observed["phases"]):
            continue
        ox,oy=q["binding"]["point"]
        template=[q["role"],*q["orientations"]][q["binding"]["orientation"]-1]
        support={(x+ox,y+oy,c) for x,y,c in template}
        if groups is None:
            groups=[{frozenset((x,y,color) for x,y in cells) for color,cells in components(frame)}
                    for frame in [prior["frame"][-1],*response["frame"]]]
        members={g for g in groups[0] if g <= support}
        if sum(map(len,members))!=len(support) or any(not members <= g for g in groups[1:]):
            continue
        for member in members:
            key=tuple(sorted(member))
            cells=[list(cell) for cell in key]
            expected.setdefault(key,dict(family="translation",before=cells,after=cells,values=[0,0],changed=[],
                context=dict(stationary_probe=dict(question=question,scope=q["scope"]))))
    if (len(expected)!=len(reported) or {semantic_digest(e) for e in expected.values()}!={semantic_digest(e) for e in reported}):
        raise ValueError("Stationary spatial effects differ from the original bound role")
    if len(response["frame"])>1 and reported:
        phases=evidence["public_delta"].get("phase_outputs",())
        for e in reported:
            ref=semantic_digest(["translation",None,e["before"],e["after"],e["values"]])
            matches=[r["values"] for r in phases if r["query"]==ref]
            if matches!=[[[0,0]]*len(response["frame"])]:
                raise ValueError("Stationary observation lost a read at its original phase")


def checked_endpoint_readings(contract,prediction,event,prior,response,receipt):
    from tests.bench.v14_computation_process import action_key
    from tests.bench.v14_numeric_process import components, scoped_read

    observation=contract["observation"]
    obligation=contract["subject"][4]
    frozen=prediction["predicted_values"]
    variable=observation["variable"]
    models=[{k:p[k] for k in ("definition","version","value")} for p in observation["predictions"]]
    if (variable!=obligation["endpoint_variable"] or variable[0]!="reading" or variable[-1]!=-1 or
            observation["predicate"]!=obligation["predicate"] or models!=obligation["models"] or
            observation["context"]!=obligation["context"] or observation["context"]!=response_context(prior) or
            observation["attempt"]!=semantic_digest([observation["context"],models]) or
            observation["readings"].keys()!={p["version"] for p in models} or
            frozen.get("question-"+contract["question"])!=contract):
        raise ValueError("Numeric endpoint question changed its frozen observable or hypotheses")
    before,after=prior["frame"][-1],response["frame"][-1]
    continuous=transition_condition_continuous(event,prior,response)
    need_groups=any(s["family"]=="count" for s in observation["readings"].values())
    prior_groups=components(before) if need_groups else ()
    actual_groups=components(after) if continuous and need_groups else ()
    measured, alternatives, reads = {}, {}, set()
    for version,scope in observation["readings"].items():
        trial=frozen["meter-"+version]
        if (trial["id"]!=version or trial["binding"]!=scope or
                variable!=["reading",trial["instance"],trial["input"],-1] or
                scope["instance"]!=trial["instance"] or scope["before"]!=trial["input"]):
            raise ValueError("Numeric endpoint reading changed its original bound domain")
        reads.update(trial["reads"])
        alternatives[version]={a["definition"]:a["value"] for a in trial["alternatives"]
                               if a["applicable"]=="proven" and a["value"] is not None}
        readable=continuous and (scope["family"]!="count" or (len(before),len(before[0]))==(len(after),len(after[0])))
        input_value=scoped_read(scope,before,prior_groups)[0]
        measured[version]=scoped_read(scope,after,actual_groups)[0] if readable and input_value==scope["before"] else None
    if (not reads or reads!=set(observation["reads"]) or not reads<=set(prediction["event_reads"]) or
            any(receipt(ref)[0]["sequence"]>=event["sequence"] for ref in reads)):
        raise ValueError("Numeric endpoint reading lacks its earlier frozen sources")
    rows={}
    for p in observation["predictions"]:
        ref=semantic_digest(["endpoint-reading",event["before_ref"],action_key(event["action"]),
                             variable,p["definition"],p["version"]])
        if ref!=p["query_ref"] or p["value"]!=alternatives[p["version"]].get(p["definition"]):
            raise ValueError("Numeric endpoint alternative differs from its original declared forecast")
        value=measured[p["version"]]
        rows[ref]=dict(variable=variable,predicted=p["value"],context=observation["context"],key=p["definition"],
                       version=p["version"],applicable=True,independent=True,observable=value is not None,measured=value)
    return rows


def screen_edits(before,after):
    edits=bytearray()
    for x in range(len(after[0])):
        for y in range(len(after)):
            old,new=before[y][x],after[y][x]
            if old!=new:
                edits.extend((x,y,old,new))
    return edits


def receipt_window_counts(event,prior,response,*,include_edits=False):
    boundary=receipt_boundary(event,prior,response)
    initial=prior["frame"][-1]

    def changes(before,after):
        return sum(a!=b for row_a,row_b in zip(before,after) for a,b in zip(row_a,row_b))

    frames=[initial,*response["frame"]]
    counts,edit_digests=[],[]
    for phase,(a,b) in enumerate(zip(frames,frames[1:])):
        aligned=(phase or boundary=="continuous") and (len(a),len(a[0]))==(len(b),len(b[0]))
        if include_edits:
            edits=screen_edits(a,b) if aligned else None
            counts.append(len(edits)//4 if edits is not None else None)
            edit_digests.append(hashlib.sha256(edits).hexdigest() if edits is not None else None)
        else:
            counts.append(changes(a,b) if aligned else None)
    final=changes(initial,frames[-1]) if all(v is not None for v in counts) else None
    same_context=all(prior[k]==response[k] for k in ("levels_completed","state","available_actions"))
    result=dict(event=event["event_id"],before=event["before_ref"],boundary=boundary,changes=counts,
                final_changes=final,same_context=same_context)
    if include_edits:
        result["edit_digests"]=edit_digests
    return result


def checked_followup_response(contract,row,event,prior,response,receipt,prediction):
    q=contract["public_query"]
    original=contract["subject"][4]
    prefix,reply=receipt(q["prefix"])
    previous,before=receipt(q["prefix_before"])
    if (contract["source"]!="relation" or contract["reason"]!="test_delayed_effect" or
            q!=row.get("public_query") or q["window"]!="ordered_receipts" or
            q["prefix"]!=original["prefix"] or q["prefix_before"]!=original["prefix_before"] or q["input"]!=original["action"] or
            q["prefix"]!=event["before_ref"] or q["prefix_before"]!=prefix["before_ref"] or
            q["input"]!=prefix["action"] or q["followup"]!=event["action"] or reply!=prior or
            q["input"]["id"] not in before["available_actions"] or q["followup"]["id"] not in prior["available_actions"] or
            prediction["predicted_values"].get("question-"+contract["question"])!=contract or
            not previous["sequence"]<prefix["sequence"]<event["sequence"] or
            not {q["prefix_before"],q["prefix"]}<=set(prediction["event_reads"])):
        raise ValueError("Follow-up question changed the prior confirmed action or response window")
    initial=receipt_window_counts(prefix,before,prior)
    followup=receipt_window_counts(event,prior,response)
    observed=dict(initial_action=prefix["action"],followup_action=event["action"],initial=initial,followup=followup)
    if row.get("observed")!=observed:
        raise ValueError("Follow-up answer disagrees with its original ordered frames")
    if initial["same_context"] and all(n==0 for n in initial["changes"]) and followup["final_changes"] is not None:
        return "resolved","ordered_followup_observed"
    return "pending","followup_window_unresolved"


ORDERED_PREPARATIONS = {
    "establish_preparation": (False, 1), "complete_preparation": (False, 2),
    "reverse_preparation": (True, 1), "complete_reversed_preparation": (True, 2),
}


def ordered_control_groups(commands, groups, step, reverse):
    if step not in (1, 2) or len(commands) != 3 + step or len(groups) != len(commands):
        raise ValueError("Ordered comparison has an incomplete domain")
    a, b = commands[1:3]
    actual = commands[3:]
    if commands[0] != b or (reverse and a == b) or list(actual) != ([b, a] if reverse else [a, b])[:step]:
        raise ValueError("Ordered comparison changed the complete command sequence")
    if len(set(groups[:3])) != 3:
        raise ValueError("Ordered comparison reused a source confirmation group")
    return None not in groups and len(set(groups)) == len(groups)


def ordered_control_result(step, readable, outside, unchanged, same_endpoint):
    if not readable:
        return "pending", "ordered_control_unread"
    if not outside:
        return "resolved", "ordered_control_training_group"
    if step == 1:
        return "resolved", "ordered_input_observed" if unchanged else "ordered_input_changed"
    return "resolved", "same_ordered_endpoint" if same_endpoint else "different_ordered_endpoint"


def checked_ordered_control(contract, row, event, prior, response, receipt, prediction, groups,
                            scope, visits, decision_at, check_at):
    """Replay the three source commands and each actually reached step of AB or BA."""
    from tests.bench.v14_computation_process import action_key, frame_identity

    reverse, step = ORDERED_PREPARATIONS[contract["reason"]]
    q = contract["public_query"]
    plan = contract["subject"][4]
    t = plan["trial"]
    expected = dict(kind="ordered_control", window="ordered_receipts", question=contract["question"],
                    trial=t, step=step, before=event["before_ref"], reads=plan["reads"])
    if (contract["source"] != "relation" or contract["subject"][:2] != [contract["reason"], action_key(event["action"])]
            or q != expected or row.get("public_query") != expected or plan["step"] != step
            or t["reverse"] is not reverse or plan["before"] != q["before"] or t["history"] != scope
            or plan["scope"] != t["consumer"] or plan["context"] != t["context"] or
            prediction["predicted_values"].get("question-" + q["question"]) != contract):
        raise ValueError("Ordered experiment changed its frozen commands, question or scope")
    source_refs = [t["control"], t["prefix"], t["consumer"]]
    control, prefix, consumer = [receipt(ref) for ref in source_refs]
    origin, control_before, entry = [receipt(t[k]) for k in ("origin", "control_before", "entry")]
    a, b = prefix[0]["action"], consumer[0]["action"]
    left, right = (b, a) if reverse else (a, b)
    target = (check_at(t["consumer"]).get("public_relation_feedback") or {}).get("producer") or {}
    if (prefix[0]["before_ref"] != t["origin"] or consumer[0]["before_ref"] != t["prefix"]
            or control[0]["before_ref"] != t["control_before"] or control[0]["action"] != b
            or not control[0]["sequence"] < prefix[0]["sequence"] < consumer[0]["sequence"]
            <= entry[0]["sequence"] < event["sequence"] or reverse and a == b
            or plan["first"] != left or plan["next"] != right or event["action"] != (left if step == 1 else right)
            or target.get("key") != plan["producer"] or not set(target["relations"]) <= set(plan["sought"])
            or any(response_context(o) != t["context"] or o["state"] != "NOT_FINISHED"
                   or any(o[k] != prior[k] for k in ("game_id", "guid"))
                   or any(command["id"] not in o["available_actions"] for command in (a, b))
                   for _, o in (control_before, origin, entry, prefix))
            or any((decision_at(ref).get("public_relation_task") or {}).get("intent") == "test_rebound_omission"
                   for ref in source_refs)):
        raise ValueError("Ordered preparation lost its matched omission, source or public input")

    def history(before):
        values, refs = [], []
        for _ in range(scope["width"]):
            r, raw = receipt(before)
            previous = r["before_ref"]
            if not previous or not transition_condition_continuous(r, receipt(previous)[1], raw):
                break
            key = action_key(r["action"])
            if scope["receipts"]:
                key = [key, semantic_digest([response_context(raw), [frame_identity(f) for f in raw["frame"][:-1]]])]
            values.append(key)
            refs.append(before)
            before = previous
        return values[::-1], refs[::-1]

    histories = [history(t[key]) for key in ("control_before", "origin", "entry")]
    reads = list(dict.fromkeys([t["control_before"], t["control"], t["origin"], t["prefix"], t["consumer"],
                                *(ref for _, refs in histories for ref in refs), t["entry"], q["before"]]))
    if (not histories[0][0] == histories[1][0] == histories[2][0] or reads != q["reads"]
            or not set(reads) <= set(prediction["event_reads"])
            or histories[0][1] and control_before[0]["action"] == a):
        raise ValueError("Ordered preparation compared unlike histories or lost a required read")

    def read(pair, before):
        return receipt_window_counts(pair[0], before[1], pair[1], include_edits=True)

    def readable(pair, result):
        return pair[1]["state"] == "NOT_FINISHED" and result["final_changes"] is not None

    def unchanged(result):
        return result["same_context"] and all(v == 0 for v in result["changes"])

    original = dict(control=read(control, control_before), prefix=read(prefix, origin), consumer=read(consumer, prefix))
    if (not all(readable(pair, original[key]) for pair, key in zip((control, prefix, consumer), original))
            or not unchanged(original["control"]) or not unchanged(original["prefix"]) or unchanged(original["consumer"])
            or any(groups[ref] is None for ref in source_refs) or len({groups[ref] for ref in source_refs}) != 3):
        raise ValueError("Ordered preparation used unread, dependent or non-contrasting evidence")

    for ref in visits:
        if ref in source_refs or ref == event["event_id"]:
            continue
        other = receipt(ref)
        if other[0]["action"] != b or (decision_at(ref).get("public_relation_task") or {}).get("intent") == "test_rebound_omission":
            continue
        before = receipt(other[0]["before_ref"])
        past, earlier = history(other[0]["before_ref"])
        if earlier and before[0]["action"] == a:
            origin_ref = before[0]["before_ref"]
            if (history(origin_ref)[0] != histories[0][0] or not unchanged(read(before, receipt(origin_ref)))):
                continue
            if (not readable(other, read(other, before)) or response_context(other[1]) != response_context(consumer[1])
                    or other[1]["frame"][:-1] != consumer[1]["frame"][:-1]):
                raise ValueError("Ordered preparation ignored a contrary joint response")
        elif past == histories[0][0]:
            result = read(other, before)
            if not readable(other, result) or not unchanged(result):
                raise ValueError("Ordered preparation ignored an effect without its prefix")

    latest = (event, response)
    initial = latest if step == 1 else receipt(q["before"])
    if initial[0]["before_ref"] != t["entry"] or initial[0]["action"] != left:
        raise ValueError("Ordered experiment did not start at its declared input")
    initial_read = read(initial, entry)
    if step == 2:
        previous = check_at(q["before"])["question_settlement"]["questions"]
        carried = [p for p in previous if (p.get("public_query") or {}).get("kind") == "ordered_control"
                   and p["public_query"]["trial"] == t and p["public_query"]["step"] == 1
                   and p["reason"] == "ordered_input_observed"]
        if (len(carried) != 1 or not unchanged(initial_read) or initial[1] != prior
                or plan["event"] != q["before"]):
            raise ValueError("Ordered continuation lost its actual first intervention")
        source_refs.append(q["before"])
    refs = [*source_refs, event["event_id"]]
    outside = ordered_control_groups([action_key(receipt(ref)[0]["action"]) for ref in refs],
                                     [groups[ref] for ref in refs], step, reverse)
    actual = receipt_window_counts(event, prior, response, include_edits=True)
    complete = readable(latest, actual)
    same = response_context(response) == response_context(consumer[1]) if step == 2 and complete else None
    same_trace = same and response["frame"][:-1] == consumer[1]["frame"][:-1]
    observed = dict(**original, initial=initial_read, followup=actual if step == 2 else None,
                    outside=outside, same_endpoint=same, same_response=same_trace, causal_status="unresolved")
    if row.get("observed") != observed:
        raise ValueError("Ordered experiment changed the actual phase reads or overclaimed causal attribution")
    return ordered_control_result(step, complete, outside, unchanged(actual), same)


def recovering_phase_material(event, prior, response):
    frames = response["frame"]
    if len(frames) < 2 or receipt_boundary(event, prior, response) != "continuous":
        return None
    before, final = prior["frame"][-1], frames[-1]
    height, width = len(before), len(before[0])
    if any((len(f), len(f[0])) != (height, width) for f in frames):
        return None
    intermediate = [f for f in frames[:-1] if f != before]
    if not intermediate:
        return None
    points = [(x, y) for x in range(width) for y in range(height)
              if final[y][x] == before[y][x] and any(f[y][x] != before[y][x] for f in intermediate)]
    if not points:
        return None
    def values(frame):
        return bytes(frame[y][x] for x, y in points).hex()
    material = dict(shape=[height, width], points=[list(p) for p in points],
                    initial=values(before), response=[values(f) for f in frames])
    return dict(material, scope=semantic_digest(material))


def endpoint_phase_material(event, prior, response):
    if receipt_boundary(event, prior, response) != "continuous":
        return None
    before, final = prior["frame"][-1], response["frame"][-1]
    height, width = len(before), len(before[0])
    if any((len(f), len(f[0])) != (height, width) for f in response["frame"]):
        return None
    points = [[x, y] for x in range(width) for y in range(height) if before[y][x] != final[y][x]]
    if not points:
        return None
    material = dict(shape=[height, width], points=points, initial=bytes(before[y][x] for x, y in points).hex(),
                    response=[bytes(final[y][x] for x, y in points).hex()])
    return dict(material, scope=semantic_digest(material))


def checked_phase_response_observation(check, event, prior, response):
    material = recovering_phase_material(event, prior, response)
    expected = None
    if material is not None:
        initial = bytes.fromhex(material["initial"])
        phases = []
        for phase, encoded in enumerate(material["response"]):
            current = bytes.fromhex(encoded)
            phases.append(dict(phase=phase, digest=hashlib.sha256(current).hexdigest(),
                               changed=sum(a != b for a, b in zip(initial, current))))
        expected = dict(scope=material["scope"], shape=material["shape"], point_count=len(material["points"]),
                        scope_digest=semantic_digest(material["points"]), phases=phases,
                        final_recovery=True, causal_status="unresolved")
    reported = (check.get("public_relation_feedback") or {}).get("phase_response")
    if reported != expected:
        raise ValueError("Ordered phase observation differs from independently readable original support")
    return expected


def phase_contract_values(query, event, prior, after):
    frames = after["frame"]
    phases = len(query["response"])
    if receipt_boundary(event, prior, after) != "continuous":
        return [None] * phases
    aligned = []
    same = True
    for frame in frames:
        same = same and [len(frame), len(frame[0])] == query["shape"]
        aligned.append(bytes(frame[y][x] for x, y in query["points"]).hex() if same else None)
    return [aligned[i] if i < len(aligned) - 1 else None for i in range(phases - 1)] + aligned[-1:]


def checked_phase_response(contract, row, event, prior, response, receipt, prediction):
    from tests.bench.v14_computation_process import action_key, frame_identity

    proof = contract["public_query"]
    query = proof["query"]
    points = [tuple(p) for p in query["points"]]
    height, width = query["shape"]
    phases = len(query["response"])
    ordered = phases > 1
    previous = receipt(event["before_ref"])[0]
    reads = set(prediction["event_reads"])

    def context(packet):
        return semantic_digest([packet["levels_completed"], *frame_identity(packet["frame"][-1]),
                                sorted(packet["available_actions"])])

    def pixel_values(frame):
        return bytes(frame[y][x] for x, y in points).hex()

    def verdict(expected, observed):
        if any(o is not None and o != e for e, o in zip(expected, observed)):
            return "refuted"
        return "unread" if None in observed else "supported"

    if (contract["source"] != "relation" or contract["reason"] != "test_phase_response" or
            proof != row.get("public_query") or proof["window"] != ("ordered_receipt" if ordered else "final") or
            contract["subject"][4] != {k: v for k, v in proof.items() if k not in ("kind", "window")} or
            proof["before_ref"] != event["before_ref"] or proof["action"] != event["action"] or
            proof["previous"] != action_key(previous["action"]) or event["action"]["id"] not in prior["available_actions"] or
            proof["context"] != context(prior) or proof["scope"] != query["scope"] or
            query["scope"] != semantic_digest({k: v for k, v in query.items() if k != "scope"}) or
            [len(prior["frame"][-1]), len(prior["frame"][-1][0])] != query["shape"] or
            phases < 1 or not points or points != sorted(set(points)) or
            any(not (0 <= x < width and 0 <= y < height) for x, y in points) or
            query["initial"] != pixel_values(prior["frame"][-1]) or
            ordered != (query["response"][-1] == query["initial"]) or
            prediction["predicted_values"].get("question-" + contract["question"]) != contract):
        raise ValueError("Ordered phase question changed its frozen support, action or prefix")

    reconstructed = set()
    sources = proof["sources"]
    readings = {}
    seen = set()
    last_sequence = event["sequence"]
    for source in sources:
        origin, packet = receipt(source["event"])
        before, input_packet = receipt(source["before"])
        prior_action = None
        if before["action"]["id"] != 0 and before["before_ref"] is not None:
            _, preceding = receipt(before["before_ref"])
            if receipt_boundary(before, preceding, input_packet) == "continuous":
                prior_action = action_key(before["action"])
        observed = phase_contract_values(query, origin, input_packet, packet)
        if (source["event"] in seen or not before["sequence"] < origin["sequence"] < last_sequence or
                origin["before_ref"] != source["before"] or source["action"] != action_key(origin["action"]) or
                source["previous"] != prior_action or source["available"] != sorted(input_packet["available_actions"]) or
                origin["action"]["id"] not in source["available"] or context(input_packet) != proof["context"] or
                any(input_packet[k] != prior[k] for k in ("guid", "game_id")) or
                source["response_digest"] != semantic_digest(observed) or
                not {source["event"], source["before"]} <= reads):
            raise ValueError("Ordered phase hypothesis lost a prospectively available original response")
        readings[source["event"]] = observed
        seen.add(source["event"])
        last_sequence = origin["sequence"]
        if len(reconstructed) < (1 if ordered else 2) and observed == query["response"]:
            material = recovering_phase_material if ordered else endpoint_phase_material
            if material(origin,input_packet,packet) == query:
                reconstructed.add(tuple(source["action"]))
    positive = [s for s in sources if readings[s["event"]] == query["response"]]
    if len(reconstructed) < (1 if ordered else 2) or len(positive) < 2:
        raise ValueError("Phase query lacks the original common output support")
    current_support = {tuple(s["action"]) for s in positive}
    previous_support = {tuple(s["previous"]) for s in positive if s["previous"] is not None}

    def predicted(kind, action, previous):
        if kind == "preceding_command" and previous is None:
            return None
        applies = (kind == "scene_invariant" or
                   kind == "current_command" and tuple(action) in current_support or
                   kind == "preceding_command" and tuple(previous) in previous_support)
        return query["response"] if applies else [query["initial"]] * phases

    alternatives = []
    for kind in ("current_command", "scene_invariant", "preceding_command"):
        if kind == "preceding_command" and not previous_support:
            continue
        predictions = [(predicted(kind, s["action"], s["previous"]), readings[s["event"]]) for s in sources]
        if all(exp is None or verdict(exp, obs) != "refuted" for exp, obs in predictions):
            support = (sorted(current_support) if kind == "current_command"
                       else sorted(previous_support) if kind == "preceding_command" else [])
            version = semantic_digest([kind, proof["context"], proof["scope"], support])
            alternatives.append(dict(kind=kind, version=version,
                                     expected=predicted(kind, action_key(event["action"]), proof["previous"])))
    if proof["alternatives"] != alternatives or len({tuple(a["expected"]) for a in alternatives}) < 2:
        raise ValueError("Ordered phase command does not distinguish its surviving hypotheses")
    values = phase_contract_values(query, event, prior, response)
    verdicts = [dict(kind=a["kind"], version=a["version"], result=verdict(a["expected"], values))
                for a in alternatives]
    observed = dict(scope=proof["scope"], event=event["event_id"], before_ref=event["before_ref"],
                    action=event["action"], response_blob=event["response_blob"], values=values, verdicts=verdicts)
    if row.get("observed") != observed:
        raise ValueError("Ordered phase answer disagrees with the original joint response")
    statuses = {v["result"] for v in verdicts}
    if statuses == {"refuted"}:
        return "resolved", "phase_predictions_refuted"
    if {"refuted", "supported"} <= statuses:
        return "resolved", "phase_predictions_distinguished"
    return "pending", "phase_response_unread_or_indistinguishable"


def checked_phase_companion(arbitration, contracts, event, receipt, *, required):
    from tests.bench.v14_computation_process import action_key

    if required and "phase_companion" not in arbitration:
        raise ValueError("The ordinary phase observation decision was omitted")
    companion = arbitration.get("phase_companion")
    if companion is None and not required:
        return
    action = event["action"]
    offers = [p for p in arbitration["candidates"]
              if p["ready"] and p["source"] == "relation" and p["reason"] == "test_phase_response"]
    served = {p["question"] for p in offers if p["action"] == action} & contracts.keys()
    if served:
        if companion is not None:
            raise ValueError("One command duplicated its phase reader")
        return
    if companion is not None:
        question = companion["question"]
        contract = contracts.get(question)
        obligation = companion["subject"][4]
        if (companion["source"] != "relation" or companion["reason"] != "test_phase_response" or
                companion["action"] != action or contract is None or
                any(contract[k] != companion[k] for k in ("source","reason","subject","action")) or
                contract["public_query"]["kind"] != "phase_response_contrast" or
                question not in arbitration["ready"] or question in arbitration.get("ranking_ready", ()) or
                question == arbitration["choice"]["question"] or
                question != semantic_digest(["accompanying-phase-response",obligation["scope"],
                                             action_key(action),obligation["previous"]])):
            raise ValueError("A companion read changed the frozen ordinary decision")
        if offers:
            original = offers[0]["subject"][4]
            fields = ("scope","before_ref","context","previous","query","sources")
            if any(original[k] != obligation[k] for k in fields):
                raise ValueError("A companion read changed the original comparison")
        return
    if not required or not offers or receipt is None:
        return
    observation = offers[0]["subject"][4]
    query = observation["query"]
    confirmed = []
    for source in observation["sources"]:
        old, raw = receipt(source["event"])
        _, before = receipt(source["before"])
        values = phase_contract_values(query,old,before,raw)
        if (source["action"] == action_key(action) and source["previous"] == observation["previous"]
                and (raw["state"] == "GAME_OVER" or None not in values)):
            return
        if values == query["response"]:
            confirmed.append(source)
    matches = {
        "scene_invariant": True,
        "current_command": any(s["action"] == action_key(action) for s in confirmed),
        "preceding_command": any(s["previous"] == observation["previous"] for s in confirmed),
    }
    if len({matches[a["kind"]] for a in observation["alternatives"]}) > 1:
        raise ValueError("The selected complete command omitted its available phase comparison")


def checked_prefix_response(contract,row,decision,event,prior,response,receipt,prediction):
    from scripts.v21_queries import prefix_protocol
    from tests.bench.v14_computation_process import action_key, frame_identity

    q=contract["public_query"]
    award=decision.get("experiment_obligation") or {}
    purpose=next((d["obligation"] for d in award.get("duties", ()) if d["question"]==contract["question"]),None)
    baseline,source=receipt(q["baseline_event"])
    predecessor,source_input=receipt(q["baseline_before"])
    before,latest=receipt(q["before"])
    subject=[["prefix_contrast",q["prefix"],q["baseline"]],action_key(q["action"])]
    if (contract["source"]!="experiment" or contract["reason"]!="distinguish_public_experiment" or
            q!=row.get("public_query") or q["window"]!="ordered_receipts" or award.get("action")!=event["action"] or
            not purpose or any(q[k]!=purpose[k] for k in ("prefix","baseline","baseline_event")) or
            subject!=contract["subject"] or q["question"]!=contract["question"] or
            q["question"]!=semantic_digest(["experiment",subject]) or
            q["action"]!=event["action"] or q["baseline"]!=baseline["action"] or q["baseline"]==q["action"] or
            any(set(a)!={"id"} or type(a["id"]) is not int or a["id"]<=0 or a["id"]==6
                for a in (q["baseline"],q["action"])) or
            baseline["before_ref"]!=q["baseline_before"] or q["before"]!=event["before_ref"] or latest!=prior or
            not predecessor["sequence"]<baseline["sequence"]<=before["sequence"]<event["sequence"] or
            source_input["game_id"]!=prior["game_id"] or
            not q["level"]==source_input["levels_completed"]==prior["levels_completed"] or
            not q["available"]==sorted(source_input["available_actions"])==sorted(prior["available_actions"]) or
            any(a["id"] not in q["available"] for a in (q["baseline"],q["action"])) or
            q["baseline_context"]!=response_context(source_input) or q["context"]!=response_context(prior) or
            prediction["predicted_values"].get("question-"+contract["question"])!=contract):
        raise ValueError("Prefix comparison changed its original scheduled action or receipt")

    isolated=prefix_protocol(decision,q,purpose)
    if isolated and any(e["action"]["id"] in (0,7) for e in (event,baseline,predecessor,before)):
        raise ValueError("Seventh command or reset cannot serve an experiment comparison or its immediate prefix")
    scope=q["history_scope"]
    declared=scope["kind"]=="declared_history"
    if declared:
        if type(scope["width"]) is not int or scope["width"]<1 or type(scope["receipts"]) is not bool:
            raise ValueError("Prefix comparison uses an invalid declared history scope")
        definition=semantic_digest(["public_pre_action_suffix",q["context"],scope["width"],scope["receipts"]])
        if scope["definition"]!=definition or q["baseline_context"]!=q["context"]:
            raise ValueError("Prefix comparison changed its qualified history definition")
    elif scope!={"kind":"action_suffix","width":2}:
        raise ValueError("Prefix comparison uses an invalid action suffix")

    def history(ref):
        values,reads=[],[]
        for _ in range(scope["width"]):
            if ref is None:
                break
            entry,raw=receipt(ref)
            previous=entry["before_ref"]
            action=entry["action"]
            if isolated and (action["id"] in (0,7) or previous is None or
                    not continuous_history(entry,receipt(previous)[1],raw)):
                break
            if declared and (not action["id"] or previous is None or
                             not transition_condition_continuous(entry,receipt(previous)[1],raw)):
                break
            value=action_key(action) if declared else action["id"]
            if declared and scope["receipts"]:
                value=[value,semantic_digest([response_context(raw),[frame_identity(f) for f in raw["frame"][:-1]]])]
            values.append(value)
            reads.append(ref)
            if not action["id"]:
                break
            ref=previous
        value=values[::-1]
        return ([scope["definition"],value] if declared else value),reads[::-1]

    source_prefix,source_reads=history(q["baseline_before"])
    current_prefix,current_reads=history(q["before"])
    required={q["baseline_event"],q["baseline_before"],q["before"],*source_reads,*current_reads}
    if (isolated and (not source_reads or not current_reads) or
            not source_prefix==q["prefix"]==current_prefix or source_reads!=q["baseline_history"] or
            current_reads!=q["current_history"] or set(q["reads"])!=required or
            not required<=set(prediction["event_reads"])):
        raise ValueError("Prefix comparison changed its original action history or evidence reads")
    observed=dict(baseline=receipt_window_counts(baseline,source_input,source,include_edits=True),
                  response=receipt_window_counts(event,prior,response,include_edits=True),
                  same_public_input=q["baseline_context"]==q["context"])
    if row.get("observed")!=observed:
        raise ValueError("Prefix comparison differs from its original ordered frames")
    if all(observed[k]["final_changes"] is not None for k in ("baseline","response")):
        return "resolved","ordered_prefix_contrast_observed"
    return "pending","prefix_contrast_window_unresolved"


def rebound_history(receipt,ref,width,include_receipts):
    from tests.bench.v14_computation_process import action_key

    history=[]
    for _ in range(width):
        event,raw=receipt(ref)
        ref=event["before_ref"]
        if ref is None or raw["state"]!="NOT_FINISHED" or not event["action"]["id"]:
            raise ValueError("Rebound question lost its continuous original history")
        if not transition_condition_continuous(event,receipt(ref)[1],raw):
            raise ValueError("Rebound question crosses a different scene boundary")
        action=action_key(event["action"])
        history.append((action,response_context(raw),raw["frame"][:-1]) if include_receipts else action)
    return history


def checked_rebound_response(contract,row,event,prior,response,receipt,prediction):
    q=contract["public_query"]
    trial=contract["subject"][4]
    fields=("source_event","writer_event","consumer_event","consumer_before","before","source_context",
            "comparison_context","history_width","history_receipts","uncontrolled","reads")
    source,source_raw=receipt(q["source_event"])
    writer,writer_raw=receipt(q["writer_event"])
    earlier,consumer_input=receipt(q["consumer_before"])
    consumer,consumer_reply=receipt(q["consumer_event"])
    controls=q["uncontrolled"]
    if (contract["source"]!="relation" or contract["reason"]!="test_rebound_omission" or q!=row.get("public_query") or
            q["window"]!="ordered_receipts" or q["question"]!=contract["question"] or
            any(q[k]!=trial[k] for k in fields) or trial["paired_scope"]!="confounded_rebinding" or trial["isolated"] is not False or
            prediction["predicted_values"].get("question-"+contract["question"])!=contract):
        raise ValueError("Rebound question changed its original confounded comparison")
    if (q["before"]!=event["before_ref"] or writer["before_ref"]!=q["source_event"] or consumer["before_ref"]!=q["consumer_before"] or
            not source["sequence"]<writer["sequence"]<=earlier["sequence"]<consumer["sequence"]<event["sequence"] or
            consumer["action"]!=event["action"] or event["action"]["id"] not in prior["available_actions"] or
            event["action"]["id"] not in consumer_input["available_actions"] or
            not transition_condition_continuous(writer,source_raw,writer_raw) or
            not {q[k] for k in ("source_event","writer_event","consumer_event","consumer_before","before")}<=set(q["reads"]) or
            not set(q["reads"])<=set(prediction["event_reads"]) or any(receipt(r)[0]["sequence"]>=event["sequence"] for r in q["reads"])):
        raise ValueError("Rebound question changed its original paired command or historical evidence")
    first,live=(raw["frame"][-1] for raw in (source_raw,prior))
    if ((len(first),len(first[0]))!=(len(live),len(live[0])) or
            any(source_raw[k]!=prior[k] for k in ("guid","game_id","levels_completed")) or
            q["source_context"]!=response_context(source_raw) or q["comparison_context"]!=response_context(prior) or
            q["source_context"]==q["comparison_context"] or q["history_width"]<1):
        raise ValueError("Rebound comparison changed its original public extent")
    ref=q["before"]
    while ref!=q["source_event"]:
        visit,packet=receipt(ref)
        parent=visit["before_ref"]
        if (parent is None or visit["sequence"]<=source["sequence"] or
                not transition_condition_continuous(visit,receipt(parent)[1],packet)):
            raise ValueError("Rebound comparison crossed its original attempt boundary")
        ref=parent
    original=set(source_raw["available_actions"])
    available=set(prior["available_actions"])
    declared={(x,y,old,new) for y,a,b,old,new in controls["pixel_spans"] for x in range(a,b+1)}
    edits=screen_edits(first,live)
    if (not declared or declared!=set(zip(edits[::4],edits[1::4],edits[2::4],edits[3::4])) or
            controls["observed_before"]!=q["source_event"] or controls["prepared_before"]!=q["before"] or
            controls["available_added"]!=sorted(available-original) or controls["available_removed"]!=sorted(original-available) or
            rebound_history(receipt,q["source_event"],q["history_width"],q["history_receipts"])!=
            rebound_history(receipt,q["before"],q["history_width"],q["history_receipts"])):
        raise ValueError("Rebound question changed its uncontrolled differences or measured history")
    source_counts=receipt_window_counts(consumer,consumer_input,consumer_reply,include_edits=True)
    rebound_counts=receipt_window_counts(event,prior,response,include_edits=True)
    observed=dict(source=source_counts,response=rebound_counts,uncontrolled=controls,scope="confounded_rebinding",isolated=False)
    if row.get("observed")!=observed:
        raise ValueError("Rebound answer differs from its two original public responses")
    if source_counts["final_changes"] is not None and rebound_counts["final_changes"] is not None:
        return "resolved","rebound_windows_observed"
    return "pending","rebound_window_unresolved"


def output_observation_proofs(public, *, evidence=None, methods=()):
    from tests.bench.v14_numeric_process import construction_method_references, construction_path, construction_publication

    @lru_cache(maxsize=1)
    def records():
        record = (construction_publication(public) or {}) if evidence is None else dict(evidence=evidence, methods=methods)
        original, exact, guards = {}, {}, {}
        for row in record.get("evidence", ()):
            proof = row.get("typed_evidence")
            if proof:
                ref = row["stable_id"]
                original.setdefault(ref, proof)
                exact[ref, proof["evidence_ref"], proof["question"]] = proof
            if "guard_method_application" in row:
                guards[row["stable_id"], row["guard_certificate"]] = row["guard_method_application"]
        return original, exact, {m["id"]: m for m in record.get("methods", ())}, guards

    def lookup(ref, digest=None, origin=None):
        original, exact, _, _ = records()
        proof = original.get(ref) if digest is None and origin is None else exact.get((ref,digest,origin))
        if proof is None:
            raise ValueError("Output observation lacks its original published proof")
        return proof

    def method_reads(proof):
        _, _, available, _ = records()
        invoked = {ref for use in proof.get("method_applications", ())
                   for ref in construction_method_references(use["term"])}
        if not invoked <= available.keys():
            raise ValueError("Query used a construction method outside its frozen publication")
        return {read for use in proof.get("method_applications", ())
                for ref in construction_method_references(use["term"])
                for read in construction_path(available[ref], use.get("supports", {}))["reads"]}

    lookup.method_reads = method_reads
    lookup.has_methods = lambda: bool(records()[2])
    lookup.guard_method = lambda definition, certificate: records()[3].get((definition, certificate))
    lookup.has_guard_methods = lambda: any(m["header"].startswith("guard_") for m in records()[2].values())
    return lookup


def construction_proofs_by_dispatch(public, *, receipt=None):
    @lru_cache(maxsize=8)
    def read(publication):
        if not re.fullmatch(r"[0-9a-f]{64}", publication):
            raise ValueError("Malformed construction publication reference")
        raw = read_public_file(public, Path("publication") / ("construction-" + publication + ".json"))[0]
        if hashlib.sha256(raw).hexdigest() != publication:
            raise ValueError("Frozen construction publication was modified")
        record = json.loads(raw)
        if record.get("methods"):
            from tests.bench.v14_numeric_process import guard_method_packet, verify_construction_methods

            definitions = {entry["stable_id"]: entry["definition"] for entry in record["entries"]}
            verify_construction_methods(record, definitions, read_guard=lambda ref: guard_method_packet(public, ref),
                                        receipt=receipt)
        return output_observation_proofs(public, evidence=record["evidence"], methods=record.get("methods", ()))

    def before(event):
        path = Path("learning/cognitive-journal") / (event["before_ref"] + "-dispatch.json")
        pointer = json.loads(read_public_file(public, path)[0])
        epoch = json.loads(public_blob(public, pointer["manifest"]))
        if (epoch["event"] != event["before_ref"] or epoch["changes"]["phase"] != "dispatch"
                or epoch["sequence"] >= event["sequence"]):
            raise ValueError("Construction use did not freeze its original dispatch cutoff")
        publication = (epoch.get("knowledge_release") or {}).get("library", {}).get("construction")
        return read(publication) if publication else None

    return before


def construction_training_at_dispatch(read_original, read_dispatch):
    @lru_cache(maxsize=1)
    def frozen():
        lookup = read_dispatch()
        if lookup is None:
            raise ValueError("Ordinary query lacks its frozen construction publication")
        return lookup

    def lookup(ref, digest=None, origin=None):
        proof = read_original(ref, digest, origin)
        if proof.get("method_applications") and frozen()(ref, digest, origin) != proof:
            raise ValueError("Ordinary query changed the source construction after dispatch")
        return proof

    lookup.method_reads = lambda proof: frozen().method_reads(proof)
    return lookup


def checked_guard_method_uses(decision, check, prediction, event, prior, earlier, frozen, read_guard,
                              *, generation_version=None, search=None, groups=None, search_version=None, repair_version=0,
                              attribution_version=0):
    from tests.bench.v14_construction_process import components
    from tests.bench.v14_numeric_process import construction_method_references
    from tests.bench.v16_relation_evidence import guard_method_replay

    if generation_version is not None and (type(generation_version) is not int or generation_version != 1):
        raise ValueError("Unknown ordinary guard method generation version")
    effects = {c["query_ref"]: c["status"] for c in check.get("effect_query_checks", ())}
    outcomes = {c["query_ref"]: c for c in check.get("effect_query_checks", ())}
    attribution = None
    if attribution_version:
        from scripts.v18_guard_attribution import guard_attributions
        attribution = guard_attributions(decision.get("effect_declarations", ()), outcomes, groups, event["event_id"])
    adopted = {e.get("query_ref") for e in decision.get("adopted_proofs", ())}
    accompanying = {ref for c in decision.get("question_contracts", ()) for ref in c["queries"]}
    answers = []
    for q in decision.get("effect_declarations", ()):
        for read in q.get("relation_reads", ()):
            definition, certificate = read["definition"], read["certificate"]
            use = None if frozen is None else frozen.guard_method(definition, certificate)
            if use is None and not {"methods", "method_reads", "method_generation"}.intersection(read):
                continue
            if (use is None or read["port"] != use["port"]
                    or read.get("methods") != sorted(construction_method_references(use["term"]))
                    or read.get("method_reads") != use["reads"]
                    or read.get("method_generation") != use.get("generation")
                    or generation_version == 1 and "generation" not in use
                    or not set(use["reads"]) <= set(q["reads"]) & set(prediction["event_reads"]) & earlier
                    or q["before_ref"] != event["before_ref"] or q["action"] != event["action"]
                    or prediction["predicted_values"]["claim-" + q["query_ref"]]["relation_reads"] != q["relation_reads"]):
                raise ValueError("Ordinary guard changed its frozen applied method or source reads")
            packet = read_guard(certificate)
            candidate = next((c for c in packet["certificate"]["candidates"]
                              if c["entry"]["stable_id"] == definition), None)
            if candidate is None or candidate["construction_method"] != use:
                raise ValueError("Ordinary guard substituted its published query")
            truth = guard_method_replay(packet, candidate, prior["frame"][-1], read, components)
            if truth != read["truth"]:
                raise ValueError("Applied guard method differs from the original bound predecessor")
            purpose = ("control" if q["query_ref"] in adopted else
                       "accompanying" if q["query_ref"] in accompanying else "prediction")
            result = dict(event=event["event_id"], query=q["query_ref"], definition=definition,
                          certificate=certificate, methods=read["methods"], truth=truth,
                          purpose=purpose, outcome=effects.get(q["query_ref"]))
            if "generation" in use:
                history = packet["certificate"]["guard_generation"]
                origin = use["generation"]
                transfer = origin.get("repair_transfer")
                if not repair_version and ((transfer or {}).get("version") == 2 or
                        "repair_cover" in history["proposals"][origin["order"]-1]):
                    raise ValueError("Multi-condition repair was absent from this session contract")
                joint = origin.get("joint_binding")
                credit = ((transfer is None or transfer["status"] == "witnessed")
                          and (joint is None or joint["kind"] != "recheck"))
                if search is not None:
                    from tests.bench.v14_numeric_process import checked_guard_search, guard_read_origin, guard_ordering_reads
                    if ((search_version == 3) != (history["search"]["version"] == 3)):
                        raise ValueError("Guard ordering changed the session's transfer version")
                    schedules = checked_guard_search(history, packet["certificate"]["comparison"],
                                                     evidence=search["evidence"], prefix=search["prefix"])
                    if transfer is not None:
                        lineage = history["repairs"]["lineage"][use["term"]["method"]]
                        withdrawn = [r["query"] for r in search["evidence"] if r["status"] == "refuted"
                                     and r["method"] in lineage and 0 < r["sequence"] < event["sequence"]]
                        if withdrawn:
                            result["retired_by"] = withdrawn
                            credit = False
                    if schedules:
                        result["binding_search"] = schedules
                    if origin["kind"] == "first_generation":
                        source = dict(scope=history["scope"], operators=use["term"]["operators"])
                        ordering = guard_ordering_reads(history["search"], origin["order"])
                        expected_origin = dict(source, ordering_reads=ordering) if ordering else source
                        if read.get("method_origin") != expected_origin or not set(ordering) <= earlier:
                            raise ValueError("Guard binding changed its original scope or operators")
                        result["method_read"] = guard_read_origin(
                            search.setdefault("reads", {}), source["scope"], use["port"],
                            history["proposals"][origin["first"]-1]["program"], purpose, event["event_id"], joint)
                        for block in schedules:
                            comparison = block.get("comparison")
                            if (not credit or not comparison or comparison["applied"] is None
                                    or origin["order"] not in block["attempted"]):
                                continue
                            index = comparison["applied"]["index"]
                            if (block["attempted"][block["order"].index(index)] == origin["order"]
                                    and comparison["applied"]["program"] == hashlib.sha256(
                                        candidate["program"].encode()).hexdigest()):
                                result["first_guard_read"] = dict(method=block["method"], start=block["start"],
                                    changed=bool(block["advanced"]), support=block["support"][index-1],
                                    **comparison)
                                condition = block.get("distinction")
                                if condition and block["order"] != block["exact_order"]:
                                    result["first_guard_read"]["transfer"] = dict(
                                        selected=condition["cover"]["selected"], matched=index in condition["matches"],
                                        witnesses=condition["witnesses"], deletion=condition["cover"]["deletion"])
                        outcome = outcomes[q["query_ref"]]
                        status = outcome["status"]
                        reads = sorted(set(q["reads"]).union(ordering))
                        if attribution is not None and q["query_ref"] in attribution:
                            result["attribution"] = attribution[q["query_ref"]]
                        if ((attribution is None or result.get("attribution", {}).get("verdict") == status)
                                and len(q["relation_reads"]) == len(read["methods"]) == 1
                                and q["holds"] is True and q["guard"] == truth == "proven"
                                and q["semantics"] == "sufficient" and q["port"] == read["port"]
                                and isinstance(source["scope"], str)
                                and (status == "refuted" or status == "supported" and outcome["independent"]
                                     and outcome["joint_status"] == "established" and q["reads"]
                                     and outside_confirmation_sources(groups, event["event_id"], reads))):
                            record = dict(**source, method=read["methods"][0], port=read["port"],
                                          certificate=certificate, event=event["event_id"], before=event["before_ref"],
                                          query=q["query_ref"], sequence=event["sequence"], status=status,
                                          reads=reads)
                            # A measured effect can confirm an ordinary reread
                            # without making it a new discovery or priority.
                            if (status == "refuted" or credit) and record not in search["evidence"]:
                                search["evidence"].append(record)
                            result["method_read"]["verdict"] = status
                            if "first_guard_read" in result:
                                result["first_guard_read"]["later_verdict"] = status
                proposals = history["proposals"]
                first = proposals[origin["first"]-1]
                result["generation"] = dict(origin, scope=history["scope"], first_kind=first["kind"],
                    first_generator=first.get("generator"), evaluations_through_first=sum(
                        p["outcome"] in ("supported", "counterexample", "unknown") for p in proposals[:origin["first"]]))
            answers.append(result)
    return answers


def read_output_observation_port(probe, event, prior, response, proofs, receipt, cache, aligned):
    from tests.bench.v14_numeric_process import checked_quantity_calibration, components, quantity_scope_bindings, scoped_read

    before = prior["frame"][-1]
    proof = proofs(probe["definition"], probe["evidence"], probe["origin"])
    expression = proof["structure"]
    original = {r[k] for r in proof["samples"] for k in ("before", "event")}
    if (probe["origin"] != proof["question"] or probe["family"] != expression["family"]
            or probe["definition"] != expression["definition"]["stable_id"]
            or probe["evidence"] != semantic_digest(proof["samples"])
            or not original <= set(probe["reads"]) or set(probe.get("previous", ())) & original):
        raise ValueError("Output observation substituted its source definition")
    numeric_scope = probe.get("numeric_scope")
    quantity = probe["family"] in QUANTITY_OUTPUT_ATOMS
    if quantity:
        fields = ("family", "instance", "source", "unit", "capacity")
        if receipt is None or not numeric_scope or not any(
                all(sample["numeric_scope"][k] == numeric_scope[k] for k in fields) for sample in proof["samples"]):
            raise ValueError("Output observation substituted its original quantity binding")
        reads = {ref for b in quantity_scope_bindings(numeric_scope)
                 for ref in (b["face"]["source"], b["calibrated_at"])}
        if not reads <= set(probe["reads"]):
            raise ValueError("Output observation omitted its quantity calibration")
        checked_quantity_calibration(None, numeric_scope, event, prior, {}, receipt=receipt)
    elif numeric_scope is not None:
        raise ValueError("Visual observation substituted a quantity binding")
    unseen = probe["cell"] is not None
    computed = read_open_effect_value(expression, probe["operand"], before, cache,
                                      numeric_scope=numeric_scope, inspect_empty=unseen)
    if computed != (probe["cell"] if unseen else probe.get("expected")):
        raise ValueError("Output observation changed its closed input class or known port")
    query = dict(expression=expression, operand=probe["operand"], window="final", phase=-1)
    after = response["frame"][-1]
    if aligned and "output_after_groups" not in cache:
        cache["output_after_groups"] = components(after)
    if quantity:
        value = scoped_read(numeric_scope, after, cache["output_after_groups"])[0] if aligned else None
    else:
        value = scoped_visual_value(query, event, prior, response,
            lambda i: cache["groups"] if i == -1 else cache["output_after_groups"], aligned=aligned)
    return value, expression


def checked_output_observation(c, row, decision, event, prior, response, prediction, proofs, observations, *,
                               receipt=None, joint_certificate=None):
    probe = c["output_observation"]
    joint = "ports" in probe
    reason = "observe_unseen_joint_output_class" if joint else "observe_unseen_output_class"
    action = event["action"]
    before = prior["frame"][-1]
    domain = [prior["game_id"], prior["levels_completed"], [len(before), len(before[0])]]
    identity = [probe["scope"], probe["previous"]]
    arbitration = decision.get("task_arbitration") or {}
    candidates = arbitration.get("candidates", ())
    if (proofs is None or prediction is None or c["source"] != "effect_discrimination"
            or c["reason"] != reason or c["queries"]
            or event.get("completion") != "confirmed" or (arbitration.get("choice") or {}).get("action") != action
            or c["question"] not in arbitration.get("served", ())
            or c["action"] != probe["action"] or action != probe["action"]
            or c["before_ref"] != probe["before"] or event["before_ref"] != probe["before"]
            or row["question"] != c["question"] or row["event"] != event["event_id"]
            or row["before_ref"] != probe["before"] or row["action"] != action
            or row.get("attempted") is not True or row["source"] != c["source"] or row["queries"] != c["queries"]
            or c["subject"] != identity or c["question"] != semantic_digest([c["source"], identity])
            or probe["domain"] != domain or not set(probe["previous"]) <= set(probe["reads"])
            or action["id"] not in prior["available_actions"]
            or action["id"] == 6 and not (0 <= action["x"] < 64 and 0 <= action["y"] < 64)
            or not any(p["question"] == c["question"] and p["source"] == c["source"] and p["action"] == action
                       and p.get("ready") and p.get("control") is False and p.get("output_observation") == probe
                       for p in candidates)
            or prediction["predicted_values"].get("question-" + c["question"]) != c
            or not set(probe["reads"]) <= set(prediction["event_reads"])):
        raise ValueError("Output observation changed its frozen question or before scope")
    aligned = all(len(frame) == len(before) and all(len(a) == len(b) for a, b in zip(frame, before))
                  for frame in response["frame"])
    aligned = aligned and receipt_boundary(event, prior, response) == "continuous"
    cache = dict(previous_action=prior["action_input"]["id"])
    port_values = None
    if joint:
        original = joint_certificate(probe["certificate"]) if joint_certificate is not None else None
        if (original is None or original["version"] not in (2, 3)
                or original["owner"] != probe["rule"] or original["action"] != action or original["domain"] != domain
                or original["compiled"]["definition"]["stable_id"] != probe["definition"]
                or original["compiled"]["widths"] != probe["widths"]
                or [p["port"] for p in probe["ports"]] != list(joint_required_ports(original))
                or [p["definition"] for p in probe["ports"]] != original["definitions"]
                or not {s[k] for s in original["sources"] for k in ("before", "event")} <= set(probe["reads"])
                or not any(p["cell"] is not None for p in probe["ports"])):
            raise ValueError("Joint output observation changed its published ports")
        tables, keys, port_values = {}, [], []
        role_bound = original["version"] == 3
        for p, raw in zip(probe["ports"], original["expressions"], strict=True):
            if not set(p["reads"]) <= set(probe["reads"]):
                raise ValueError("Joint output observation lost a port's supporting reads")
            value, expression = read_output_observation_port(p, event, prior, response, proofs, receipt, cache, aligned)
            if any(raw.get(k) != expression.get(k) for k in ("family", "definition", "selectors", "role_layout")):
                raise ValueError("Joint output observation switched a parent's role")
            add_joint_input_tables(tables, expression, cache["selected_relation_tables"],
                                   slot=p["port"]-1 if role_bound else None)
            keys.append([p["definition"], p["evidence"], p["origin"], p["cell"], (p.get("numeric_scope") or {}).get("instance")])
            port_values.append(value)
        if (joint_input_records(tables) != probe["inputs"]
                or joint_result_rows(joint_compiled_program(original), tables, role_bound=role_bound)):
            raise ValueError("Joint output observation did not have its original closed, empty result")
        scope_fields = [probe["definition"], probe["certificate"], domain, action, keys]
        value = None if any(v is None for v in port_values) else [
            item for v, width in zip(port_values, probe["widths"], strict=True) for item in joint_port_row(v, width)]
    else:
        if probe["cell"] is None or probe["family"] not in ("translation", "pigment", *QUANTITY_OUTPUT_ATOMS):
            raise ValueError("Output observation lacks its original closed input class")
        value, _ = read_output_observation_port(probe, event, prior, response, proofs, receipt, cache, aligned)
        scope_fields = [probe["definition"], probe["evidence"], domain, action, probe["cell"]]
        if "numeric_scope" in probe:
            scope_fields.append(probe["numeric_scope"]["instance"])
    scope = semantic_digest(scope_fields)
    if scope != probe["scope"]:
        raise ValueError("Output observation changed its closed input class")
    earlier = observations.get(scope, [])
    if probe["previous"] != earlier or len(earlier) >= 2 or event["event_id"] in earlier:
        raise ValueError("Output observation changed its earlier confirmed receipts")
    expected = dict(question=c["question"], scope=scope, event=event["event_id"], before=probe["before"], value=value)
    if joint:
        expected["ports"] = port_values
    if semantic_digest(row.get("output_answer")) != semantic_digest(expected):
        raise ValueError("Output-class observation disagrees with the original receipt")
    verdict = ("pending", "output_class_unobserved") if value is None else ("resolved", "output_class_observed")
    if (row["status"], row["reason"]) != verdict:
        raise ValueError("Output-class observation changed its measured status")
    if value is not None:
        observations[scope] = [*earlier, event["event_id"]]
    return verdict


def checked_output_observation_gain(contract, row, history, proofs, joint_certificate):
    probe = contract["output_observation"]
    answer = row["output_answer"]
    scope, event = probe["scope"], answer["event"]
    previous = history.get(scope, [])
    if [witness["event"] for witness, _ in previous] != probe["previous"]:
        raise ValueError("Learning gain lacks the earlier independently observed outputs")
    witness = dict(event=event, before=answer["before"], value=answer["value"])
    ports = probe.get("ports")
    changed = {p["port"] for p, actual in zip(ports, answer["ports"], strict=True)
               if p["expected"] != actual} if ports is not None else set()
    observations = [w for w, _ in previous] + [witness]
    events = [s["event"] for s in observations]

    def task_for(port, scoped):
        original = proofs(port["definition"], port["evidence"], port["origin"])
        selectors = original["structure"]["selectors"]
        root = semantic_digest([port["origin"], port["definition"], scoped, events])
        return semantic_digest([root, selectors[0] if selectors else None]), original

    if not previous:
        next_question = semantic_digest([contract["source"], [scope, events]])
        consumer = dict(kind="output_observation", question=next_question)
    elif ports is None:
        task, original = task_for(probe, scope)
        consumer = dict(kind="typed_output_construction", task=task,
                        sources=[*[s["event"] for s in original["samples"]], *events])
    else:
        original = joint_certificate(probe["certificate"])
        task = semantic_digest([probe["certificate"], scope, events])
        need_refinement = previous[0][1] | changed
        parents = [dict(port=p["port"], task=task_for(p, semantic_digest([scope, p["port"]]))[0])
                   for p in ports if p["port"] in need_refinement]
        consumer = dict(kind="joint_output_construction", task=task, parents=parents,
                        sources=[*[s["event"] for s in original["sources"]], *events])
    history[scope] = [*previous, (witness, changed)]
    return dict(event=event, question=contract["question"], scope=scope, observations=observations, consumer=consumer)


UNVERIFIED_BOUND_PORT = object()


def bound_enclosure_targets(groups):
    targets = []
    for _, surround in groups:
        left, right = min(x for x, _ in surround), max(x for x, _ in surround)
        top, bottom = min(y for _, y in surround), max(y for _, y in surround)
        center = (left + right) // 2
        band = next((y-top for y in range(top, bottom+1) if (center,y) not in surround), 0)
        if not 0 < 2*band < min(right-left+1, bottom-top+1):
            continue
        ring = {(x,y) for x in range(left,right+1) for y in range(top,bottom+1)
                if min(x-left,right-x,y-top,bottom-y) < band}
        if surround == ring:
            targets.extend(cells for _, cells in groups if all(
                left+band <= x <= right-band and top+band <= y <= bottom-band for x,y in cells))
    return targets


def bound_effect_port_value(port, event, prior, response, before_groups, after_groups):
    from tests.bench.v14_numeric_process import scoped_read, shape

    family, operand, reader = port["family"], port["operand"], port["reader"]
    if receipt_boundary(event, prior, response) != "continuous":
        return None
    before, after = prior["frame"][-1], response["frame"][-1]
    extent = len(before) == len(after) and all(len(a) == len(b) for a, b in zip(before, after))
    if not extent and (reader["visual"] or family in ("translation", "count", "selection")):
        return None
    if family in ("count", "measurement"):
        scope = reader["numeric"]
        previous, members = scoped_read(scope, before, before_groups)
        expected = (dict(instance=scope["instance"], value=previous) if family == "measurement" else
                    dict(instance=scope["instance"], count=previous,
                         support=[list(cell) for cell in sorted(
                             (x, y, before[y][x]) for cells in members for x, y in cells)]))
        if scope["family"] != family or (previous is not None and operand != expected):
            raise ValueError("Bound quantity read changed its original operand")
        if previous is None:
            return UNVERIFIED_BOUND_PORT
        value, _ = scoped_read(scope, after, after_groups)
        return value
    if family == "selection":
        targets = bound_enclosure_targets(after_groups)
        return [min(x for x,_ in targets[0]), min(y for _,y in targets[0])] if len(targets) == 1 else None
    if family not in ("translation", "pigment"):
        return UNVERIFIED_BOUND_PORT
    old = {tuple(cell) for cell in operand}
    if not has_public_component(before, old):
        # Some executable roles are bound to a proper subset of a component.
        return UNVERIFIED_BOUND_PORT
    x0, y0 = min(x for x, _, _ in old), min(y for _, y, _ in old)
    if family == "pigment":
        footprint = {(x, y) for x, y, _ in old}
        reads = [color for color, cells in after_groups if cells == footprint]
        return reads[0] if len(reads) == 1 else None
    template = tuple(sorted((x-x0, y-y0, color) for x, y, color in old))
    if sum(shape(color, cells) == template for color, cells in before_groups) != 1:
        return UNVERIFIED_BOUND_PORT
    new = [cells for color, cells in after_groups if shape(color, cells) == template]
    if len(new) != 1:
        return None if reader["visual"] else UNVERIFIED_BOUND_PORT
    dx, dy = min(x for x, _ in new[0])-x0, min(y for _, y in new[0])-y0
    if not reader["visual"]:
        scope = reader["translation"]
        if scope["enclosed"] or sorted(map(tuple, scope["template"])) != list(template):
            return UNVERIFIED_BOUND_PORT
        shifted = {(x+dx, y+dy, color) for x, y, color in old}
        if shifted != old and has_public_component(before, shifted):
            return UNVERIFIED_BOUND_PORT
    return [dx, dy]


def bound_effect_outcome(request, hypotheses):
    readings = [{port["channel"]: port for port in row["ports"]} for row in hypotheses]
    if any(p["judgment"] == "unknown" for rows in readings for p in rows.values()):
        return "pending", "unread_bound_effect_ports"
    if request["premise"]["comparison"] == "effect_at_bound_condition":
        return "resolved", "bound_effect_observed"
    all_refuted = all(any(p["judgment"] == "refuted" for p in rows.values()) for rows in readings)
    for i, first in enumerate(request["hypotheses"]):
        for j, second in enumerate(request["hypotheses"][i+1:], i+1):
            for p in first["ports"]:
                for q in second["ports"]:
                    channel = p["channel"]
                    if (channel != q["channel"] or p["operand"] != q["operand"] or
                            first["expected"][channel] == second["expected"][channel]):
                        continue
                    x, y = readings[i][channel], readings[j][channel]
                    if x["value"] == y["value"]:
                        if all_refuted:
                            return "resolved", "bound_hypotheses_refuted"
                        if x["judgment"] != y["judgment"]:
                            return "resolved", "bound_effects_distinguished"
    return "pending", "indistinguishable_bound_effects"


def checked_bound_effect_responses(registry, contracts, settled, event, prior, response):
    from tests.bench.v14_computation_process import digest, literal_reader
    from tests.bench.v14_numeric_process import components

    requests = {key: registry[key] for c in contracts.values()
                if (key := c.get("scientific_question")) in registry and "window" in registry[key]["request"]}
    responses = settled.get("scientific_responses", {})
    if set(responses) != set(requests):
        raise ValueError("Scientific settlement omitted or added a frozen response")
    if not responses:
        return {}
    before_groups, after_groups = components(prior["frame"][-1]), components(response["frame"][-1])
    checked = {}
    by_hypothesis = {}
    for key, record in requests.items():
        request, result = record["request"], responses[key]
        if (digest(record) != key or record["before_ref"] != event["before_ref"] or record["action"] != event["action"]
                or record["context"] != response_context(prior) or not 0 <= record["cutoff"] < event["sequence"]
                or request["window"] != "final" or request["phase"] != -1
                or result["response_blob"] != event["response_blob"] or result["event"] != event["event_id"]):
            raise ValueError("Scientific answer changed its frozen prefix, action or original response window")
        cases = request["hypotheses"]
        rows = result["hypotheses"]
        if not cases or [digest(h) for h in cases] != [r["hypothesis"] for r in rows]:
            raise ValueError("Scientific answer used a different frozen hypothesis")
        verified = True
        for case, row in zip(cases, rows):
            stamp = row["hypothesis"]
            if stamp in by_hypothesis:
                original, qualified = by_hypothesis[stamp]
                if row != original:
                    raise ValueError("One frozen hypothesis received different values from the same response")
                verified = verified and qualified
                continue
            if [p["channel"] for p in case["ports"]] != [p["channel"] for p in row["ports"]]:
                raise ValueError("Scientific answer changed its ordered required ports")
            qualified = True
            for port, reading in zip(case["ports"], row["ports"]):
                value = reading["value"]
                cells = value if isinstance(value, list) else [value]
                family, reader = port["family"], port["reader"]
                if value is not None and (any(type(v) is not int for v in cells) or
                        (family in ("translation", "selection") and (not isinstance(value, list) or len(value) != 2))
                        or (family in ("pigment", "count", "measurement") and type(value) is not int)):
                    raise ValueError("Scientific port value does not fit its frozen type")
                expected = case["expected"][port["channel"]]
                expected_rows = reader["expected_rows"]
                judgment = "unknown" if value is None or expected_rows is not None and not reader["complete"] else (
                    "supported" if (value == expected if expected_rows is None else cells in expected_rows) else "refuted")
                if judgment != reading["judgment"]:
                    raise ValueError("Scientific port judgment disagrees with its original prediction")
                actual = bound_effect_port_value(port, event, prior, response, before_groups, after_groups)
                if actual is UNVERIFIED_BOUND_PORT or (actual is not None and value is None):
                    qualified = False
                elif value != actual:
                    raise ValueError("Scientific port value contradicts the original public response")
            by_hypothesis[stamp] = row, qualified
            verified = verified and qualified
        outcome = bound_effect_outcome(request, rows)
        if outcome != (result["status"], result["reason"]):
            raise ValueError("Scientific response was settled without its required readings")
        selected = [c.get("literal_count") for c in contracts.values() if c.get("scientific_question") == key]
        if selected and any(mark != selected[0] for mark in selected):
            raise ValueError("One scientific question received different selected literals")
        literal = selected[0] if selected else None
        expected_literal = None
        if literal is not None:
            readings = []
            for case, row in zip(cases, rows, strict=True):
                matching, = [r["value"] for p,r in zip(case["ports"], row["ports"], strict=True)
                             if literal_reader(p) == literal["reader"]]
                readings.append(matching)
            value = readings[0] if all(digest(v)==digest(readings[0]) for v in readings) else None
            expected_literal = dict(literal=literal, value=value,
                                    truth=None if value is None else digest(value)==digest(literal["value"]))
        if result.get("literal_count") != expected_literal:
            raise ValueError("Selected literal disagrees with the measured response")
        checked[key] = outcome, verified
    return checked


def aligned_frontier_receipt(event, before, after):
    source = before["frame"][-1]
    return receipt_boundary(event,before,after) == "continuous" and bool(after["frame"]) and all(
        len(frame) == len(source) and all(len(a) == len(b) for a,b in zip(frame,source))
        for frame in after["frame"])


def legal_frontier_action(action, raw):
    return (raw["state"] == "NOT_FINISHED" and action["id"] in raw["available_actions"]
            and (action["id"] != 6 or all(type(action.get(k)) is int and 0 <= action[k] < 64 for k in ("x","y"))))


def residual_input_history(event, width, receipt):
    cursor = event["before_ref"]
    observed = []
    while cursor is not None and len(observed) < width:
        descriptor, _ = receipt(cursor)
        command = descriptor["action"]["id"]
        observed.append(command)
        if command == 0:
            break
        cursor = descriptor["before_ref"]
    return list(reversed(observed))


def checked_residual_frontier_target(proof, event, prior, receipt, coverage, scopes, proofs, validate_proof,
                                     *, terminal_history=None):
    from tests.bench.v14_program_process import public_context

    goal = proof["question"]
    target = goal["residual"]
    original, analogue = receipt(target["observation"])
    if (goal["omission"] is not None or original["sequence"] >= event["sequence"]
            or terminal_history is None and target["observation"] != proof["steps"][-1]["event"]
            or terminal_history is not None and (
                target["observation"] not in coverage.rows or public_context(analogue) != goal["target"][0]
                or coverage.suffix(target["observation"],scopes.get(goal["target"][0],dict(width=1,receipts=False)))[0]
                != goal["target"][1] or not legal_frontier_action(goal["action"],analogue))
            or any(analogue[k] != prior[k] for k in ("guid", "game_id", "levels_completed"))):
        raise ValueError("Prepared residual comparison changed its original observation")
    width = target["history_width"]
    if type(width) is not int or width < 1:
        raise ValueError("Prepared residual comparison has an invalid history width")
    history = terminal_history if terminal_history is not None else [
        *residual_input_history(event,width,receipt), *(s["action"]["id"] for s in proof["steps"])][-width:]
    context = goal["target"][0]
    binding = None
    if context in scopes:
        scope = scopes[context]
        key = semantic_digest(["public_pre_action_suffix",context,scope["width"],scope["receipts"]])
        binding = [key, coverage.suffix(target["observation"],scope)[0]]
    if (target["history"] != history or target["history_binding"] != binding
            or target["context"] != semantic_digest([context,history,binding])):
        raise ValueError("Prepared residual comparison changed its anticipated input history")
    origin = target["origin"]
    definition = target["definition"]
    learned = proofs(definition,origin["evidence"],origin["question"])
    validate_proof(definition,origin["evidence"],origin["question"])
    reads = target["reads"]
    count = origin["read_count"]
    if (type(count) is not int or not 0 < count <= len(reads) or len(set(reads)) != len(reads)
            or semantic_digest(reads[:count]) != origin["read_sha256"]
            or not {r[k] for r in learned["samples"] for k in ("before","event")} <= set(reads[:count])
            or any(receipt(ref)[0]["sequence"] >= event["sequence"] for ref in reads)):
        raise ValueError("Prepared residual comparison changed its original training reads")
    query = dict(expression=learned["structure"],action=goal["action"],operand=target["operand"],
                 value=target["output"],definition_version=target["version"],context=target["context"],
                 port=target["port"],query_ref=target["observation"])
    cache = {"previous_action": original["action"]["id"]}
    numeric = target["numeric_scope"]
    check_open_effect_value(query,analogue["frame"][-1],cache,require_image=True,numeric_scope=numeric)
    query["output_reads"] = typed_output_read_scopes(query,analogue,cache)
    comparison = residual_omission_comparison(query,learned,analogue,cache,numeric,receipt)
    if comparison is None or target["comparison"] != comparison:
        raise ValueError("Prepared residual comparison did not separate the two original predictions")
    probe = residual_omission_probe(dict(query,residual_omissions=comparison))
    if probe["scope"] != target["scope"] or probe["definition"] != definition:
        raise ValueError("Prepared residual comparison changed its bound question")


def checked_residual_branch_preparation(proof, event, prior, response, receipt, coverage, scopes, routes,
                                        proofs, validate_proof):
    from tests.bench.v14_computation_process import action_key
    from tests.bench.v14_program_process import public_context, public_receipt

    goal = proof["question"]
    residual = goal["residual"]
    width = residual["history_width"]
    if type(width) is not int or width < 1:
        raise ValueError("Prepared branch policy has an invalid history width")
    def scope(context):
        return scopes.get(context, {"width": 1, "receipts": False})
    def node(context, ref):
        return [context, coverage.suffix(ref,scope(context))[0]]

    def observed_groups(origin, action):
        groups = defaultdict(list)
        for ref in coverage.contexts[origin[0]]:
            parent,command,_ = coverage.rows[ref]
            if command != action_key(action) or node(origin[0],parent) != origin:
                continue
            source,after = receipt(ref)
            before = receipt(source["before_ref"])[1]
            if (source["completion"] != "confirmed" or source["sequence"] >= event["sequence"] or source["action"] != action
                    or not legal_frontier_action(action,before) or after["state"] != "NOT_FINISHED"
                    or not aligned_frontier_receipt(source,before,after)):
                raise ValueError("Residual branch policy included an unread or terminating successor")
            groups[semantic_digest(node(public_context(after),ref))].append((ref,source["before_ref"]))
        return groups

    source = node(public_context(prior),coverage.previous)
    history = residual_input_history(event,width,receipt)
    if proof["executed"]:
        previous = routes.get(event["before_ref"], {}).get(residual["scope"])
        if (previous is None or previous.get("policy_sha256") != proof["policy_sha256"]
                or previous["question"] != goal or proof["policy"] is not None
                or proof["executed"] != [*previous["executed"],event["before_ref"]]
                or proof["node"] != previous["next_node"]):
            raise ValueError("Residual branch policy advanced without a confirmed predecessor")
        policy = previous["policy"]
    else:
        policy = proof["policy"]
        if not isinstance(policy,dict) or policy["root"] != proof["node"] or semantic_digest(policy) != proof["policy_sha256"]:
            raise ValueError("Residual preparation changed its frozen branch policy")
    nodes = policy["nodes"]
    current = nodes.get(str(proof["node"]))
    if (current is None or source != proof["source"] or current["state"] != source or current["history"] != history
            or current["action"] != proof["action"] or proof["action"] != event["action"]
            or current["branches"] != proof["branches"] or not current["branches"]):
        raise ValueError("Residual branch policy escaped its prepared input")

    def check_branches(row, initial):
        groups = observed_groups(row["state"],row["action"])
        branches = row["branches"]
        states = [semantic_digest(b["state"]) for b in branches]
        if len(set(states)) != len(states) or set(states) != groups.keys():
            raise ValueError("Residual branch policy omitted a witnessed successor")
        for b,key in zip(branches,states):
            if b["scope"] != scope(b["state"][0]):
                raise ValueError("Residual branch policy changed an observed history scope")
            if initial:
                refs = groups[key]
                if ((b["event"],b["before"]) not in refs or b["observed"] != len(refs)
                        or b["observations"] != semantic_digest([ref for ref,_ in refs])):
                    raise ValueError("Residual branch policy changed an original observation group")

    if proof["executed"]:
        check_branches(current,False)
    else:
        pending = [policy["root"]]
        visited, leaves = set(), set()
        while pending:
            index = pending.pop()
            if index in visited:
                continue
            visited.add(index)
            row = nodes[str(index)]
            rank = row["rank"]
            if type(rank) is not int or rank < 0:
                raise ValueError("Residual branch policy has an invalid remaining rank")
            if row["action"] is None:
                if rank != 0 or row["branches"] or row["state"] != goal["target"]:
                    raise ValueError("Residual branch policy reached a different experiment")
                leaves.add(tuple(row["history"]))
                continue
            check_branches(row,True)
            after_history = [*row["history"],row["action"]["id"]][-width:]
            ranks = []
            for b in row["branches"]:
                child = nodes.get(str(b["next"]))
                if (type(b["next"]) is not int or child is None or child["state"] != b["state"]
                        or child["history"] != after_history or type(child["rank"]) is not int or child["rank"] >= rank):
                    raise ValueError("Residual branch policy did not reduce its witnessed rank")
                pending.append(b["next"])
                ranks.append(child["rank"])
            if not ranks or rank != 1+max(ranks):
                raise ValueError("Residual branch policy did not compute its witnessed rank")
        if {str(i) for i in visited} != nodes.keys() or len(leaves) != 1:
            raise ValueError("Residual branch policy changed the scope of its reachable experiment")
        checked_residual_frontier_target(proof,event,prior,receipt,coverage,scopes,proofs,validate_proof,
                                         terminal_history=list(next(iter(leaves))))

    outcome = dict(context=public_context(response),state=response["state"],
                   advanced=response["levels_completed"]>prior["levels_completed"])
    boundary = receipt_boundary(event,prior,response)
    aligned = aligned_frontier_receipt(event,prior,response)
    readable = aligned or boundary == "level_boundary" or boundary == "continuous" and response["state"] != "NOT_FINISHED"
    next_node = None
    if aligned and outcome["state"] == "NOT_FINISHED" and not outcome["advanced"]:
        command = action_key(event["action"])
        for b in current["branches"]:
            ask = b["scope"]
            history = coverage.suffix(coverage.previous,ask)[0]
            observed = [command,public_receipt(response)] if ask["receipts"] else command
            suffix = [*history,observed][-ask["width"]:] if ask["width"] else []
            if b["state"] == [outcome["context"],suffix]:
                next_node = b["next"]
                break
    continuation = None if next_node is None else dict(proof,policy=policy,next_node=next_node)
    answer = dict(event=event["event_id"],outcome=outcome,matched=next_node is not None,next_node=next_node,
                  status="unread" if not readable else "confirmed" if next_node is not None else "withdrawn")
    return answer, continuation


def checked_frontier_preparations(decision, event, prior, response, receipt, coverage, scopes, *, required=False,
                                 residual_routes=None, output_proofs=None, validate_residual_proof=None,
                                 allow_branches=False, continuations=None):
    from tests.bench.v14_computation_process import action_key
    from tests.bench.v14_program_process import public_context, public_receipt

    result = {}
    current = public_context(prior)
    default_scope = {"width": 1, "receipts": False}
    proofs = (decision.get("task_arbitration") or {}).get("candidates", ())

    def node(context, ref):
        return [context, coverage.suffix(ref, scopes.get(context,default_scope))[0]]

    def previous(ref):
        if ref not in coverage.rows:
            raise ValueError("Frontier preparation lost an earlier ordinary observation")
        descriptor, after = receipt(ref)
        if descriptor["sequence"] >= event["sequence"]:
            raise ValueError("Frontier preparation read a future observation")
        return descriptor, after

    def retain_residual(question, scope, proof):
        if continuations is None:
            residual_routes.setdefault(event["event_id"], {})[scope] = proof
        else:
            continuations[question] = (scope, proof)

    for contract in decision.get("question_contracts", ()):
        purpose = contract["source"] in ("relation","frontier") and contract["reason"]=="explore_observed_frontier_path"
        proof = contract.get("frontier_preparation")
        if proof is None:
            if required and purpose:
                raise ValueError("Ready frontier preparation lost its frozen path")
            continue
        branched = "policy_sha256" in proof
        if (not purpose or coverage is None or proof["successor_scope"] != "open" or not branched and not proof["steps"]
                or contract["before_ref"] != event["before_ref"] or contract["action"] != event["action"]
                or not any(p["question"] == contract["question"] and p["action"] == event["action"] and
                           p.get("ready",True) and p.get("frontier_preparation") == proof for p in proofs)):
            raise ValueError("Frontier preparation changed the frozen public question")
        goal = proof["question"]
        residual = goal.get("residual")
        if (residual is None and "executed" in proof or residual is not None and
                (residual_routes is None or output_proofs is None or validate_residual_proof is None)):
            raise ValueError("Unexpected residual frontier preparation")
        if branched:
            if not allow_branches or residual is None or goal["omission"] is not None or not legal_frontier_action(event["action"],prior):
                raise ValueError("Unexpected residual branch preparation")
            identity = ["observed_frontier_preparation",proof["source"],action_key(event["action"]),
                        [goal["target"],action_key(goal["action"]),None],residual["scope"]]
            if contract["question"] != semantic_digest([contract["source"],identity]):
                raise ValueError("Frontier preparation changed its original experiment identity")
            answer, continuation = checked_residual_branch_preparation(
                proof,event,prior,response,receipt,coverage,scopes,residual_routes,output_proofs,validate_residual_proof)
            result[contract["question"]] = answer
            if continuation is not None:
                retain_residual(contract["question"],residual["scope"],continuation)
            continue
        aligned = aligned_frontier_receipt if residual is not None else transition_condition_continuous
        expected = node(current, coverage.previous)
        if (proof["source"] != expected or proof["steps"][0]["action"] != event["action"]
                or not legal_frontier_action(event["action"],prior)):
            raise ValueError("Frontier preparation escaped the current public history")
        for step in proof["steps"]:
            witness, after = previous(step["event"])
            _, before = receipt(witness["before_ref"])
            from_context,to_context = public_context(before),public_context(after)
            parent = coverage.rows[step["event"]][0]
            target = node(to_context, step["event"])
            if (step["from"] != expected or step["from"] != node(from_context,parent) or step["to"] != target
                    or step["before"] != witness["before_ref"] or step["action"] != witness["action"]
                    or not legal_frontier_action(step["action"],before) or after["state"] != "NOT_FINISHED"
                    or not aligned(witness,before,after)):
                raise ValueError("Frontier path lost its lawful witnessed successor")
            observed = []
            for ref in coverage.contexts[from_context]:
                parent,command,_ = coverage.rows[ref]
                if command != action_key(step["action"]) or node(from_context,parent) != expected:
                    continue
                candidate, raw = previous(ref)
                old_before = receipt(candidate["before_ref"])[1]
                if (raw["state"] != "NOT_FINISHED" or not aligned(candidate,old_before,raw)
                        or node(public_context(raw),ref) != target):
                    raise ValueError("Frontier preparation omitted a witnessed alternative successor")
                observed.append(ref)
            if (step["observed"] != len(observed) or step["observations"] != semantic_digest(observed)
                    or step["event"] not in observed):
                raise ValueError("Frontier preparation changed the original observation group")
            expected = target
        if goal["target"] != expected or not legal_frontier_action(goal["action"],after):
            raise ValueError("Prepared frontier question is unavailable at its witnessed target")
        omission = goal["omission"]
        omitted = None if omission is None else [omission["writer"],omission["consumer"]]
        identity = ["observed_frontier_preparation",proof["source"],action_key(event["action"]),
                    [goal["target"],action_key(goal["action"]),omitted]]
        if residual is not None:
            checked_residual_frontier_target(proof,event,prior,receipt,coverage,scopes,output_proofs,validate_residual_proof)
            identity.append(residual["scope"])
            if proof["executed"]:
                previous = residual_routes.get(event["before_ref"], {}).get(residual["scope"])
                if (previous is None or previous["question"] != goal
                        or proof["executed"] != [*previous["executed"],event["before_ref"]]
                        or [s["event"] for s in proof["steps"]] != [s["event"] for s in previous["steps"][1:]]):
                    raise ValueError("Residual frontier preparation advanced without a confirmed predecessor")
        if contract["question"] != semantic_digest([contract["source"],identity]):
            raise ValueError("Frontier preparation changed its original experiment identity")
        if omission is not None:
            writer,_ = previous(omission["writer"])
            user,_ = previous(omission["consumer"])
            before_writer = receipt(writer["before_ref"])[1]
            scope = scopes.get(expected[0],default_scope)
            if (writer["sequence"] >= user["sequence"] or user["action"] != goal["action"]
                    or public_context(before_writer) != expected[0] or
                    ((scope["width"]>1 or scope["receipts"]) and node(expected[0],coverage.rows[omission["writer"]][0])!=expected)):
                raise ValueError("Prepared omission changed the original producer or consumer")
        first_target = proof["steps"][0]["to"]
        scope = scopes.get(first_target[0],default_scope)
        if proof["successor_history"] != scope:
            raise ValueError("Frontier preparation changed its frozen successor history")
        outcome = dict(context=public_context(response), state=response["state"],
                       advanced=response["levels_completed"]>prior["levels_completed"])
        history = coverage.suffix(coverage.previous,scope)[0]
        command = action_key(event["action"])
        observed = [command,public_receipt(response)] if scope["receipts"] else command
        after_history = [*history,observed][-scope["width"]:] if scope["width"] else []
        matched = (outcome["state"]=="NOT_FINISHED" and not outcome["advanced"] and
                   [outcome["context"],after_history]==first_target)
        answer = dict(event=event["event_id"],outcome=outcome,matched=matched)
        if residual is not None:
            boundary = receipt_boundary(event,prior,response)
            readable = (aligned(event,prior,response) or boundary == "level_boundary"
                        or boundary == "continuous" and response["state"] != "NOT_FINISHED")
            answer["status"] = "confirmed" if readable and matched else "withdrawn" if readable else "unread"
            answer["matched"] = readable and matched
            if answer["matched"]:
                retain_residual(contract["question"],residual["scope"],proof)
        result[contract["question"]] = answer
    return result


def checked_frontier_continuation(decision, check, event, answers, continuations, residual_routes):
    arbitration = decision.get("task_arbitration") or {}
    served = set(arbitration.get("served", ()))
    choice = (arbitration.get("choice") or {}).get("question")
    ready = [p for p in arbitration.get("candidates", ()) if p["source"] == "frontier" and p["question"] in served
             and p["action"] == event["action"] and p.get("ready", True) and "frontier_preparation" in p]

    def rank(proposal):
        proof = proposal["frontier_preparation"]
        return (proposal["question"] != choice, not proof.get("executed"), "policy_sha256" not in proof,
                proposal["question"])

    questions = [p["question"] for p in sorted(ready, key=rank)]
    if (arbitration.get("frontier_route_questions", []) != questions or len(questions) != len(set(questions))
            or any(q not in answers or answers[q]["event"] != event["event_id"] for q in questions)):
        raise ValueError("Frontier route arbitration lost its ordered frozen preparations")
    observed = (check.get("public_relation_feedback") or {}).get("frontier_continuation")
    if not questions:
        if observed is not None and (set(observed) != {"status", "step"} or observed["status"] != "released"
                                     or type(observed["step"]) is not int or observed["step"] < 1):
            raise ValueError("Frontier route advanced without a served question")
        return None

    selected = next((q for q in questions if answers[q]["matched"]), None)
    if selected is None:
        status = answers[questions[0]].get("status", "withdrawn")
        successor = None
    else:
        status = "confirmed"
        successor = answers[selected].get("next_node")
    expected = dict(event=event["event_id"],question=selected,status=status,next_node=successor)
    if observed != expected:
        raise ValueError("Frontier continuation did not adopt its first supported frozen route")
    if selected in continuations:
        scope, proof = continuations[selected]
        residual_routes.setdefault(event["event_id"], {})[scope] = proof
    return selected


def reduced_history_key(basis, history):
    old = basis["before_scope"]
    values = history[-old["width"]:] if old["width"] else []
    complete = basis["after_scope"]["receipts"]
    if complete and not old["receipts"]:
        values = [pair[0] for pair in values]
    extra = []
    for col in basis["selected"]:
        if col["lag"] > len(history):
            extra.append(None)
            continue
        cell = history[-col["lag"]]
        extra.append(cell[int(col["field"] == "response")] if complete else cell)
    return [values, extra]


def verified_history_transfer(coverage, context, scope, known, receipt, available):
    """Recompute the first eligible unseen cell from the uncompressed, earlier observations."""
    from tests.bench.v14_computation_process import response_context

    basis, original = known
    if basis["after_scope"] != scope:
        raise ValueError("Sparse history cell changed its suffix after qualification")
    live, prefixes = coverage.suffix(coverage.previous, scope)
    key = reduced_history_key(basis, live)
    matches = defaultdict(list)
    tried = set()
    for ref in coverage.contexts[context]:
        previous, binding, _ = coverage.rows[ref]
        command = tuple(binding)
        if command[0] not in available:
            continue
        history, reads = coverage.suffix(previous, scope)
        if history == live:
            tried.add(command)
        elif reduced_history_key(basis, history) == key:
            matches[command].append((ref, history, reads))
    for command in sorted(matches.keys()-tried):
        inputs = matches[command]
        outputs = []
        reads = set(original)
        for ref, _, prior in inputs:
            event, after = receipt(ref)
            _, before = receipt(event["before_ref"])
            outputs.append([response_context(after), after["state"], after["levels_completed"] > before["levels_completed"]])
            reads.update([ref, event["before_ref"], *prior])
        if any(v != outputs[0] for v in outputs):
            continue
        sources = [r[0] for r in inputs]
        transfer = dict(basis=basis, key=key, sources=sources, training=sorted(reads), reads=sorted(reads.union(prefixes)))
        return dict(context=context, current=live, comparison=inputs[0][1], action=receipt(sources[0])[0]["action"],
                    source=sources[0], answer="unknown", observed_response=outputs[0],
                    scope="observed_history_matrix", transfer=transfer)
    return None


def checked_survey_history(arbitration, coverage, context, scope, receipt):
    """A survey cannot use a command that already ended the same history cell."""
    from tests.bench.v14_computation_process import action_key

    for offer in arbitration["candidates"]:
        survey = offer["source"] == "spatial" and offer["reason"] == "inspect_unseen_neighborhood"
        if not survey:
            if "survey_gate" in offer:
                raise ValueError("Survey evidence attached to an unrelated offer")
            continue
        gate = offer.get("survey_gate")
        if not isinstance(gate, dict) or set(gate) != {"survey", "failed"}:
            raise ValueError("A survey lost its history contract")
        history, _ = coverage.suffix(coverage.previous, scope)
        command = action_key(offer["action"])
        failure = None
        for ref in reversed(coverage.contexts[context]):
            prior, key, _ = coverage.rows[ref]
            if (command == key and coverage.suffix(prior, scope)[0] == history and
                    receipt(ref)[1]["state"] == "GAME_OVER"):
                failure = ref
                break
        eligible = failure is None and gate["survey"] is not None and "control_refutation" not in offer
        if (gate["failed"] != failure or offer["ready"] is not eligible
                or not eligible and offer["question"] in arbitration["served"]):
            raise ValueError("Survey escaped a prior failure or lost its eligible history")


def checked_history_transfer_offers(decision, coverage, context, scope, known, receipt, available):
    from tests.bench.v14_computation_process import digest

    def matrix(p):
        return (p["source"] == "relation" and p["reason"] == "test_history_response" and
                isinstance(p["subject"][-1], dict) and p["subject"][-1].get("scope") == "observed_history_matrix")

    offers = [p for p in decision["task_arbitration"]["candidates"] if matrix(p)]
    contracts = [c for c in decision["question_contracts"] if matrix(c)]
    if not offers and not contracts:
        return {}
    served = {p["question"] for p in offers} & set(decision["task_arbitration"]["served"])
    if ({c["question"] for c in contracts} != served or len(contracts) != len(served)
            or any(not any(all(c[k] == p[k] for k in ("question", "action", "subject", "reason", "source"))
                           for p in offers) for c in contracts)):
        raise ValueError("History experiment changed its offered identity or lost a served contract")
    expected = None if known is None else verified_history_transfer(coverage, context, scope, known, receipt, available)
    for p in [*offers, *contracts]:
        supplied = p["subject"][-1]
        if expected is None:
            if "transfer" in supplied or (p.get("public_query") or {}).get("kind") == "history_projection":
                raise ValueError("A disproved history shortcut re-entered service")
        else:
            act = expected["action"]
            basis = expected["transfer"]["basis"]
            domain = ["history_projection", context, basis["cutoff"], basis["proof"], expected["current"],
                      [act["id"], act.get("x", -1), act.get("y", -1)], expected["observed_response"]]
            question = hashlib.sha256(json.dumps(["relation", domain], separators=(",", ":")).encode()).hexdigest()
            if digest(supplied) != digest(expected) or p["action"] != act or p["question"] != question:
                raise ValueError("A history experiment omitted a source, rival or earlier applicable command")
    if expected is None:
        return {}
    results = {}
    for c in contracts:
        q = c["question"]
        if (decision["history_projection_version"] >= 2 and c["model"] is not None or
                c.get("public_query") != dict(kind="history_projection", window="final", question=q, obligation=expected)):
            raise ValueError("History forecast is missing its original service contract")
        results[q] = expected
    return results


def checked_history_transfer_answer(contract, row, event, prior, response, prediction, transfers, groups):
    from tests.bench.v14_computation_process import response_context

    q = contract["question"]
    original = transfers.get(q)
    if (original is None or contract["public_query"] != row.get("public_query") or
            prediction["predicted_values"].get("question-"+q) != contract or
            not set(original["transfer"]["reads"]) <= set(prediction["event_reads"])):
        raise ValueError("History experiment did not freeze its required prefix before dispatch")
    actual = None
    if receipt_boundary(event, prior, response) in ("continuous", "level_boundary"):
        actual = [response_context(response), response["state"], response["levels_completed"] > prior["levels_completed"]]
    outside = outside_confirmation_sources(groups, event["event_id"], original["transfer"]["training"])
    if row["observed"] != dict(actual=actual, outside=outside):
        raise ValueError("History experiment credited another group or public outcome")
    if actual is None:
        return "pending", "history_projection_unread"
    if not outside:
        return "resolved", "history_projection_training_group"
    return "resolved", ("history_projection_supported" if actual == original["observed_response"]
                         else "history_projection_refuted")


def checked_boundary_base_outputs(contract, decision, declarations, check, prediction, event, prior, response, missing):
    """Prove why a frozen final-frame port could not be read after advancement.

    These answers can keep the original base question pending. They must
    never enter effect facts, the training stream or a control certificate.
    """
    if (not missing or not prediction or contract.get("reason") != "published_joint_effects"
            or not prior or prior.get("state") != "NOT_FINISHED"
            or receipt_boundary(event, prior, response) != "level_boundary"
            or response["levels_completed"] <= prior["levels_completed"]):
        return {}
    check_base_model_service(decision["task_arbitration"], contract, declarations, event, required=True)
    frozen = prediction["predicted_values"]
    if frozen.get("question-" + contract["question"]) != contract:
        raise ValueError("Boundary question differs from its frozen contract")
    scope, reads = set(prediction["query_scope"]), set(prediction["event_reads"])
    result = {}
    for row in check["effect_query_checks"]:
        ref = row["query_ref"]
        if ref not in missing:
            continue
        q = declarations[ref]
        key = "claim-" + ref
        fields = ("definition_version", "semantic_digest", "context", "qualification", "channel", "phase", "window")
        if (ref in result or key not in scope or q["window"] != "final" or q["phase"] != -1
                or not q["reads"] or not set(q["reads"]) <= reads
                or any(frozen[key][k] != q[k] for k in (*fields, "before_ref", "port", "guard", "holds", "semantics", "value"))
                or any(row[k] != q[k] for k in (*fields, "definition"))
                or row["event"] != event["event_id"] or row["observation_reason"] != "level_boundary"
                or row["observable"] is not False or row["independent"] is not False
                or any(row[k] is not None for k in ("raw_value", "raw_effect", "actual"))
                or row["applicability"] != "applicable" or row["joint_status"] != "unresolved"
                or row["status"] != "unknown" or row["agreement"] != "unknown"):
            raise ValueError("Invalid unobservable base output at a level boundary")
        result[ref] = "unknown"
    if result.keys() != missing:
        raise ValueError("Missing base output at a level boundary")
    return result


def checked_unbound_question(contract, decision, event, prediction, receipt):
    """Certify only the absence of a requested measurement, never its success."""
    action, reason = event["action"], contract["reason"]
    offers = [p for p in decision["task_arbitration"]["candidates"] if p["question"] == contract["question"]]
    if (len(offers) != 1 or offers[0].get("control") is not False or offers[0].get("ready") is not True
            or any(offers[0][k] != contract[k] for k in ("source", "reason", "subject", "action"))
            or contract["queries"] or contract.get("model") is not None
            or set(contract) - {"source", "reason", "subject", "action", "question", "before_ref", "queries", "model"}):
        raise ValueError("Unbound question differs from its frozen non-control request")
    if contract["source"] == "base":
        key = [action["id"], action.get("x", -1), action.get("y", -1)]
        if (contract["subject"] != [reason, key] or reason == "click_role_unproved" and key[0] != 6
                or not any(r["action"] == action and r["reason"] == reason for r in decision["candidates"])):
            raise ValueError("Unbound base question has no matching command candidate")
    else:
        plan = decision.get("spatial_experiment") or {}
        region = plan.get("region_probe") or {}
        refs = set(plan.get("reads", ()))
        if (action != {"id": plan.get("id")} or plan.get("reason") != reason
                or contract["subject"] != [reason, plan.get("frontier")] or region.get("status") != "unresolved"
                or region.get("event") not in refs or not refs <= set(prediction["event_reads"])
                or any(receipt(ref)[0]["sequence"] >= event["sequence"] for ref in refs)):
            raise ValueError("Unbound approach changed its spatial sources or frontier")
        point = region["point"]
        def distance(xy):
            return sum(abs(a-b) for a, b in zip(xy, point, strict=True))

        if len(point) != 2 or distance(plan["frontier"]) >= distance(plan["role"]):
            raise ValueError("Unbound approach does not approach its declared region")
    return "pending", "needs_observation"


def checked_program_outputs(contract, decision, check, event, prior, response, prediction,
                            declarations, facts, question_effects, *, earlier=None, receipt=None):
    """Verify the actual program step even if a different question won the same command."""
    from tests.bench.v14_policy_evidence import macro_port_witness

    call = decision.get("program") or {}
    settled = check.get("program") or {}
    service = call.get("service_question")
    refs = contract["queries"]
    subject = contract["subject"]
    pending = ("pending", "requires_further_evidence")
    if not service or not subject or subject[0] != service:
        return pending
    step = call["index"]
    params = call.get("parameter_binding") or {}
    bound = settled.get("confirmed_bindings") or {}
    ref, before = event["event_id"], event["before_ref"]
    arbitration = decision.get("task_arbitration") or {}
    candidates = [p for p in arbitration.get("candidates", ()) if p["question"] == contract["question"]
                  and p["source"] == "program" and p["ready"] and p["action"] == event["action"]
                  and p["subject"] == subject and p["reason"] == contract["reason"]]
    if (not candidates or contract["question"] not in arbitration.get("served", ())
            or not transition_condition_continuous(event, prior, response)
            or event["completion"] != "confirmed" or event["action"] != decision["action"]
            or ref in call["training_events"] or not 1 <= step <= call["length"]
            or len(service) != 5 or service[:2] != [call["publication"], call["definition"]] or service[3] != step
            or any(settled.get(k) != call[k] for k in ("service_question", "publication", "definition",
                                                       "use_scope", "purpose", "index", "length"))
            or (bound.get("before"), bound.get("event"), bound.get("step")) != (before, ref, step)
            or params.get("stage") != step or bound.get("interface") != params["interface"]
            or settled["feedback"] != ("completed" if step == call["length"] or settled.get("terminated_at_goal")
                                       else "advance")):
        raise ValueError("Program step did not serve its own confirmed invocation")
    outputs = candidates[0].get("model_outputs", ())
    fields = ("port", "channel", "definition", "definition_version", "semantic_digest", "query_ref")
    if (not refs or len(refs) != len(set(refs)) or not set(refs) <= declarations.keys()
            or {o["query_ref"] for o in outputs} != set(refs)
            or any(p.get("model_outputs") != outputs for p in candidates)
            or any(o != {k: declarations[o["query_ref"]][k] for k in fields} for o in outputs)):
        raise ValueError("Program step changed its pre-action outputs")
    votes = {key: facts[key]["status"] for key in refs if key in facts}
    for key in refs:
        if key in question_effects:
            if key in votes and votes[key] != question_effects[key]:
                raise ValueError("Conflicting independent program port readings")
            votes[key] = question_effects[key]
    if missing := set(refs) - votes.keys():
        from scripts.v21_question_readings import program_port_measurements
        votes.update(program_port_measurements(missing, declarations, check, prediction, event, prior, response,
                                               earlier, receipt))
    if set(votes) != set(refs) or any(v != "supported" for v in votes.values()):
        return pending
    domains = {d["port"]: d for d in params["domains"]}
    claims = {c["port"]: c for c in settled["query_judgments"]}
    verified = bound["verified_outputs"]
    if (not domains or len(domains) != len(params["domains"]) or len(claims) != len(settled["query_judgments"])
            or domains.keys() != claims.keys() or set(verified) != set(map(str, domains))
            or {c["query"] for c in claims.values()} != {declarations[r]["channel"] for r in refs}):
        raise ValueError("Missing or duplicated program output port")
    for port, domain in domains.items():
        claim = claims[port]
        channel = claim["query"]
        value = claim["expected"]
        if ((claim["before"], claim["event"]) != (before, ref)
                or channel != domain["effect"] and not channel.endswith("-" + domain["effect"])
                or claim["result"] != "supported" or claim["binding"] != "observed"
                or claim["raw_effect"] is not True or claim["raw_value"] != value
                or channel not in prediction["query_scope"] or prediction["predicted_values"].get(channel) != value
                or any(q["before_ref"] != before or q["action"] != event["action"]
                       or q["value"] != value or q["holds"] is not True or q["window"] != "final"
                       for q in (declarations[r] for r in refs) if q["channel"] == channel)):
            raise ValueError("Program output lost its frozen command or expected value")
        # A display can occur under several numerical definitions. Bind the
        # actual pre-action scopes, never the first same-named instance.
        scopes = {declarations[r].get("numeric_scope") for r in refs if declarations[r]["channel"] == channel}
        for key in scopes:
            numeric = prediction["predicted_values"]["numeric-scope-" + key] if key else None
            witness = macro_port_witness(domain, claim, prior["frame"][-1], response["frame"][-1],
                                         prediction, event["action"], numeric_scope=numeric)
            if witness is None or witness != verified[str(port)]:
                raise ValueError("Program output is not visible in the original public receipt")
    return "resolved", "required_step_outputs_observed"


def checked_question_outcomes(decision, check, event, prior, response, endpoint_windows, effect_facts, *,
                              scoped_control_ranking=False,
                              receipt=None, comparisons=None, first_binding=None, binding_visits=None,
                              prediction=None, question_effects=None, circuit_answer=None, history_answer=None,
                              decision_at=None, open_waiting=None, interface_confirmation=None, program_refutation=None,
                              output_proofs=None, output_observations=None, joint_certificate=None, output_learning=None,
                              control_use=None, control_uses=None, frontier_preparations=None, projected_distinctions=None,
                              role_bindings=None, residual_omission_readings=None, typed_control_validations=None,
                              check_at=None, history_transfers=None, history_groups=None, ordered_controls=None,
                              numeric_votes=None, effect_preparation=None, query_heads=None, query_local=None,
                              slot_sources=None):
    """Only return question results that can be recomputed from the public evidence."""
    from scripts.v21_question_readings import unbound_base_reason
    query_answers = {}
    if "query_batch" in decision:
        from scripts.v21_queries import verify_batch
        query_answers = verify_batch(decision, check, event, prior, response, query_heads, query_local,
                                     slot_sources=slot_sources, receipt=receipt)
    contracts = {c["question"]: c for c in decision.get("question_contracts", ())}
    settled = check.get("question_settlement") or {}
    endpoints = {q["query"]: q for q in endpoint_windows}
    facts = {q["ref"]: q for q in effect_facts}
    declarations = {q["query_ref"]: q for q in decision.get("effect_declarations", ())}
    program_bindings = {q["question"]:q for q in check.get("program_binding_observations", ())}
    action = event["action"]
    public_key = [action["id"], action.get("x", -1), action.get("y", -1)]
    legal = action["id"] in prior["available_actions"] and (action["id"] != 6 or
            0 <= action["x"] < 64 and 0 <= action["y"] < 64)
    registry = (decision.get("task_arbitration") or {}).get("scientific_questions", {})
    scientific = checked_bound_effect_responses(registry, contracts, settled, event, prior, response)
    verified = {}
    for row in settled.get("questions", ()):
        c = contracts[row["question"]]
        if (row.get("attempted") is not True or row["event"] != event["event_id"] or
                any(c[k] != row[k] for k in ("source", "before_ref", "action", "queries")) or
                c["action"] != action or c["before_ref"] != event["before_ref"]):
            raise ValueError("Scientific answer was supplied by a different intervention")
        source, subject = c["source"], c["subject"]
        expected = None
        visual_answer=checked_visual_continuation_answer(c,row,event,prior,response) if c.get("visual_continuation") else None
        probe = c.get("role_binding_probe")
        if probe is not None:
            answer = (role_bindings or {}).get(c["question"])
            refs = set(probe["reads"])
            if probe["validation"] is not None:
                refs.update(probe["validation"]["reads"])
            if (answer is None or row.get("role_binding_answer") != answer or
                    not refs <= set((prediction or {}).get("event_reads", ()))):
                raise ValueError("Motion-role question did not read its frozen sources and original response")
        if probe is not None and not c.get("control_use"):
            expected = role_outcome(probe, answer)
        elif c.get("effect_probe"):
            from scripts.v21_effect_invention import verify_service
            expected = verify_service(decision, prediction, c, check)
        elif c.get("construction_probe"):
            if receipt is not None and check_at is not None and prediction is not None:
                expected = checked_construction_probe(c,row,decision,prediction,event,prior,response,receipt,check_at,history_groups)
        elif c.get("projected_distinction"):
            expected = (projected_distinctions or {}).get(c["question"])
            if expected is None:
                raise ValueError("Projected distinction lacks its independently verified receipt")
        elif c.get("frontier_preparation"):
            answer = (frontier_preparations or {}).get(c["question"])
            proof = c["frontier_preparation"]
            sources = (proof["branches"] if proof["policy"] is None else
                       [b for n in proof["policy"]["nodes"].values() for b in n["branches"]]) if "policy_sha256" in proof else proof["steps"]
            refs = {r for step in sources for r in (step["before"],step["event"])}
            omission = proof["question"]["omission"]
            if omission is not None:
                refs.update((omission["writer"],omission["consumer"]))
            residual = proof["question"].get("residual")
            if residual is not None:
                refs.update((residual["observation"],*residual["reads"],*proof["executed"]))
            if (answer is None or row.get("frontier_preparation_answer") != answer or
                    not refs <= set((prediction or {}).get("event_reads", ()))):
                raise ValueError("Frontier preparation did not settle its own frozen receipt")
            expected = (("pending", "frontier_step_unread") if answer.get("status") == "unread" else
                        ("resolved", "frontier_step_observed" if answer["matched"] else "frontier_step_refuted"))
        elif c.get("control_use"):
            scoped=control_use if control_uses is None else control_uses.get(c["question"])
            if not scoped or scoped["receipt"]["question"]!=c["question"]:
                raise ValueError("Selected control question has no original scoped receipt")
            if c.get("spatial_probe"):
                checked_spatial_probe(c,row,decision,prediction,event,prior,response,receipt,
                                      scoped_control_ranking=scoped_control_ranking)
            independently_verified=scoped["verified"]
            if c.get("preparation_probe"):
                from tests.bench.v14_preimage_evidence import checked_preparation
                independently_verified &= checked_preparation(c,check,event,prior,response,declarations,facts,
                                                               question_effects or {},receipt,
                                                               bounded=temporal_input_protocol(decision)) is not None
            status=scoped["receipt"]["status"]
            original=("pending","control_use_unread") if status=="unread" else ("resolved","control_use_"+status)
            if (row["status"],row["reason"])!=original:
                raise ValueError("Control question changed its measured qualification outcome")
            if independently_verified:
                expected=original
        elif c.get("scientific_question") in scientific:
            outcome, qualified = scientific[c["scientific_question"]]
            if not legal or row.get("scientific_question") != c["scientific_question"] or (
                    row["status"], row["reason"]) != outcome:
                raise ValueError("Scientific question did not use its own confirmed response")
            expected = outcome if qualified else None
        elif c.get("repair_probe"):
            expected=checked_repair_answer(c,row,event,prior,response,open_waiting or {})
        elif c.get("output_observation"):
            expected=checked_output_observation(c,row,decision,event,prior,response,prediction,output_proofs,
                                               {} if output_observations is None else output_observations,
                                               receipt=receipt,joint_certificate=joint_certificate)
            if expected == ("resolved", "output_class_observed") and output_learning is not None:
                history, gains = output_learning
                gains.append(checked_output_observation_gain(c, row, history, output_proofs, joint_certificate))
        elif evidence := c.get("evidence"):
            outputs=evidence["outputs"]
            refs={p["query_ref"] for p in outputs}
            candidates=(decision.get("task_arbitration") or {}).get("candidates",())
            if (not legal or evidence["owner"] not in ("public_goal","program") or evidence["subject"]!=subject
                    or source!="control_observation"
                    or refs!=set(c["queries"]) or len(refs)!=len(outputs) or row.get("evidence")!=evidence
                    or not any(p["question"]==c["question"] and p["action"]==action and p.get("ready")
                               and not p["control"] and p.get("evidence")==evidence for p in candidates)):
                raise ValueError("A control evidence request lost its owner or necessary public outputs")
            original=(decision["task_arbitration"].get("control_blocked") or {}).get(evidence["original"])
            if original!={k:v for k,v in evidence.items() if k!="signature"}:
                raise ValueError("Evidence receipt did not retain the blocked original control request")
            roles=evidence["roles"]
            if roles:
                if (outputs or evidence["missing"]!="role_binding" or
                        [(r["port"],r["channel"]) for r in roles]!=[(r["port"],r["channel"]) for r in evidence["ports"]]):
                    raise ValueError("Role observation lost a required binding")
                before,after=prior["frame"][-1],response["frame"][-1]
                measured=[]
                for role in roles:
                    cells=role["support"]
                    if (not cells or any(not 0<=x<len(before[0]) or not 0<=y<len(before) for x,y,_ in cells)
                            or role["prior"]!=[before[y][x] for x,y,_ in cells]):
                        raise ValueError("Role observation substituted a different public input")
                    values=None
                    if receipt_boundary(event,prior,response)=="continuous" and all(
                            0<=x<len(after[0]) and 0<=y<len(after) for x,y,_ in cells):
                        values=[after[y][x] for x,y,_ in cells]
                    measured.append(dict(port=role["port"],values=values))
                if row.get("role_readings")!=measured:
                    raise ValueError("Role reading differs from the confirmed public frame")
                expected=(("resolved","required_role_observed") if all(r["values"] is not None for r in measured)
                          else ("pending","awaiting_required_role"))
            else:
                if not outputs or evidence["missing"]!="resource_output":
                    raise ValueError("Control evidence lacks a public role or output")
                for port in outputs:
                    q=declarations.get(port["query_ref"])
                    if (not q or any(q[k]!=v for k,v in port.items()) or q["action"]!=action or
                            q["before_ref"]!=c["before_ref"] or q["holds"] is not True
                            or not any(r["port"]==port["port"] and r["channel"]==port["channel"] for r in evidence["ports"])):
                        raise ValueError("Control evidence used a different bound output")
                votes={r:facts[r]["status"] for r in refs if r in facts}
                votes.update({r:question_effects[r] for r in refs if r in (question_effects or {})})
                expected=(("resolved","required_public_outputs_observed") if refs==votes.keys()
                          and all(s in ("supported","refuted") for s in votes.values())
                          else ("pending","awaiting_required_public_outputs"))
        elif observation := c.get("observation"):
            predictions = observation["predictions"]
            refs = {p["query_ref"] for p in predictions}
            if (observation != row.get("observation") or source != "endpoint" or refs != set(c["queries"]) or
                    len(refs) != len(predictions) or observation["predicate"] not in ("check_prediction", "distinguish")):
                raise ValueError("Endpoint answer differs from its frozen scientific question")
            readings=endpoints
            if observation.get("readings"):
                if prediction is None or receipt is None:
                    continue
                readings=checked_endpoint_readings(c,prediction,event,prior,response,receipt)
            if not refs or not refs <= readings.keys():
                continue
            values, votes = set(), set()
            for p in predictions:
                q = readings[p["query_ref"]]
                view=q.get("support_observation",{}) if observation["variable"][0]=="support" else q
                if (view.get("variable") != observation["variable"] or view.get("predicted") != p["value"] or
                        q["context"] != observation["context"] or q["key"] != p["definition"] or q["version"] != p["version"]):
                    raise ValueError("Scientific question compared different endpoint variables")
                if q["applicable"] and q["independent"] and q["observable"] and view["measured"] is not None:
                    values.add(view["measured"])
                    votes.add(view["measured"] == p["value"])
            if len(values) > 1 or row.get("observed_value") != next(iter(values), None):
                raise ValueError("Scientific answer disagrees with the raw endpoint measurement")
            if not values:
                expected = ("pending", "endpoint_unobserved")
            elif observation["predicate"] == "check_prediction":
                expected = ("resolved", "checked_endpoint_prediction")
            elif votes == {True, False}:
                expected = ("resolved", "distinguished_predictions")
            else:
                expected = ("pending", "no_competing_outcome")
        elif c.get("spatial_probe") and receipt is not None and prediction is not None:
            expected = checked_spatial_probe(c,row,decision,prediction,event,prior,response,receipt,
                                             scoped_control_ranking=scoped_control_ranking)
        elif visual_answer is not None:
            expected = visual_answer
        elif (source == "spatial" and c["reason"] == "experiment_on_contact_relation" and
              receipt is not None and prediction is not None and legal):
            expected = checked_legacy_contact(c,row,decision,check,prediction,event,prior,response,receipt)
        elif c.get("program_binding") and receipt is not None:
            expected = checked_program_binding(c,program_bindings[c["question"]],event,prior,receipt)
        elif trial := c.get("program_validation"):
            if interface_confirmation and any(interface_confirmation[k]!=v for k,v in trial.items()):
                raise ValueError("A program question replaced the interface it was supposed to verify")
            expected=(("resolved","confirmed_repaired_program_interface") if interface_confirmation
                      else ("pending","awaiting_repaired_program_observation"))
        elif c.get("program_numeric") and receipt is not None and prediction is not None:
            expected = checked_program_numeric(c,decision,check,prediction,event,prior,response,receipt)
        elif (source=="program" and
              c["question"]==((decision.get("task_arbitration") or {}).get("choice") or {}).get("question") and
              (program_refutation or row["reason"]=="required_step_output_refuted")):
            if (not program_refutation or program_refutation["event"]!=event["event_id"] or
                    not any(q["query_ref"] in c["queries"] for q in program_refutation["queries"])):
                raise ValueError("Program question lacks an original adopted counterexample")
            expected=("resolved","required_step_output_refuted")
        elif (source == "program" and c["queries"] and prediction is not None
              and (check.get("program") or {}).get("feedback") in ("advance", "completed")):
            expected = checked_program_outputs(c, decision, check, event, prior, response, prediction, declarations,
                                               facts, question_effects or {}, earlier=query_local, receipt=receipt)
        elif c.get("capability"):
            cap = c["capability"]
            if "rebound" in cap["goal"]["condition"]:
                if (not effect_preparation or "rebound" not in effect_preparation
                        or effect_preparation["selected"] != cap["goal"]["definition"]
                        or effect_preparation["previous"] != cap["previous"]):
                    raise ValueError("Rebound settlement has no independently confirmed arm")
                outcome = effect_preparation["outcome"]
            else:
                outcome = checked_effect_experiment_outcome(cap, event, prior, response)
            expected = ("pending" if outcome == "effect_boundary" else "resolved", outcome)
        elif c.get("preparation_probe"):
            from tests.bench.v14_preimage_evidence import checked_preparation
            expected = checked_preparation(c, check, event, prior, response, declarations, facts, question_effects or {},
                                           receipt, bounded=temporal_input_protocol(decision))
        elif (source == "public_goal" and (policy := decision.get("policy") or {}).get("support_preparation") and
              subject[0] == policy["goal"]["definition"]):
            from tests.bench.v14_numeric_process import components, shape

            goal = policy["goal"]
            note = (check.get("policy") or {}).get("public_goal_feedback") or {}
            before, frame = prior["frame"][-1], response["frame"][-1]
            target = goal["preparation"]
            readable = (transition_condition_continuous(event,prior,response) and
                        len(before)==len(frame) and len(before[0])==len(frame[0]))
            observed = False
            if readable:
                groups = components(frame)
                if target["kind"] == "solid_rectangle":
                    x,y,u,v = target["box"]
                    role = {(a,b) for a in range(x,u+1) for b in range(y,v+1)}
                    observed = (target["color"],role) in groups
                elif target["kind"] == "role_output":
                    desired = {tuple(p) for p in target["role"]}
                    observed = any({(x,y,ink) for x,y in points}==desired for ink,points in groups)
                else:
                    template = target.get("query",target)["template"]
                    observed = any(semantic_digest(shape(ink,points))==template for ink,points in groups)
            status = "preparation_observed" if observed else "preparation_absent" if readable else "preparation_unknown"
            if (subject[1] != policy["operation"] or subject[2] != public_key or
                    note.get("scope") != goal["definition"] or note.get("event") != event["event_id"] or
                    note.get("action") != action or note.get("query_status") != status):
                raise ValueError("Support preparation did not measure its frozen goal on the confirmed frame")
            refs = set(c["queries"])
            selected = refs.intersection(endpoints)
            if observed and (refs != selected or any(endpoints[r]["outcome"]!="established" for r in selected)):
                expected = ("pending","awaiting_required_endpoint_outputs")
            elif observed:
                expected = ("resolved",status)
            else:
                expected = ("pending","requires_further_evidence" if selected else "needs_observation")
        elif source == "circuit" and legal and circuit_answer is not None:
            expected = circuit_answer(c,decision,check,event)
        elif source=="relation" and c["reason"] in ORDERED_PREPARATIONS and ordered_controls is not None:
            offers = [p for p in decision["task_arbitration"]["candidates"] if p["question"]==c["question"]]
            if (not legal or (c.get("public_query") or {}).get("kind") != "ordered_control"
                    or len(offers)!=1 or offers[0]["control"] is not False or offers[0]["subject"]!=subject):
                raise ValueError("A delayed preparation lost its ordered experiment")
            expected=checked_ordered_control(c,row,event,prior,response,receipt,prediction,history_groups,
                                             *ordered_controls,decision_at,check_at)
        elif (c.get("public_query") or {}).get("kind") == "ordered_control":
            raise ValueError("Unexpected ordered preparation in a different service or session")
        elif (source == "relation" and c["reason"] == "test_concrete_effect" and legal
              and prediction is not None and "public_query" not in c and "scientific_question" not in c):
            from scripts.v21_question_readings import pending_concrete_effect

            expected = pending_concrete_effect(c, decision, event, prediction, endpoints)
        elif (source == "relation" and c["reason"] == "establish_observed_relation" and legal
              and prediction is not None and "public_query" not in c and "scientific_question" not in c):
            from scripts.v21_question_readings import pending_observed_relation

            expected = pending_observed_relation(c, decision, event, prediction, prior, receipt, check_at)
        elif source == "relation" and c["reason"] == "probe_blocked_query":
            expected = query_answers[c["question"]]
        elif source == "relation" and c["reason"] == "test_joint_role_method":
            from scripts.v20_joint_role_methods import method_service

            expected = method_service(subject, check["click_binding"], event)
        elif source == "relation" and c["reason"] == "test_conditional_history":
            from scripts.v19_conditional_history import checked_history_answer

            expected = checked_history_answer(c, row, event, prior, response, prediction, history_groups)
        elif source == "relation" and c["reason"] == "test_context_transfer":
            from scripts.v19_context import checked_answer

            expected = checked_answer(c, row, event, prior, response, receipt, prediction, history_groups,
                                      version=decision.get("recursive_discovery_version", 0),
                                      review_sources=decision.get("context_source_version") == 1,
                                      service_version=decision["task_arbitration"].get("revision_service_version", 1))
        elif source == "relation" and c["reason"] == "test_context_suffix":
            from scripts.v19_discovery import checked_suffix_answer

            expected = checked_suffix_answer(c, row, event, prior, response, receipt, prediction, history_groups)
        elif (c.get("public_query") or {}).get("kind") == "history_projection":
            if history_transfers is not None:
                expected = checked_history_transfer_answer(c,row,event,prior,response,prediction,history_transfers,history_groups)
        elif (source == "relation" and c["reason"] in ("test_history_response","prepare_history_response")
              and legal and history_answer is not None):
            expected = history_answer(c,decision,check,event)
        elif (query := c.get("public_query")) and query["kind"] == "changed_context_response":
            if receipt is not None and comparisons is not None and first_binding is not None:
                required = "shared_context_questions" in decision.get("task_arbitration", {})
                expected = checked_changed_context_response(c,row,event,prior,response,check,receipt,comparisons,first_binding,
                                                            required=required,binding_visits=binding_visits)
        elif query and query["kind"] == "delayed_response":
            if receipt is not None and prediction is not None:
                expected=checked_followup_response(c,row,event,prior,response,receipt,prediction)
        elif query and query["kind"] == "prefix_contrast_response":
            if receipt is not None and prediction is not None:
                expected=checked_prefix_response(c,row,decision,event,prior,response,receipt,prediction)
        elif query and query["kind"] == "phase_response_contrast":
            if receipt is not None and prediction is not None:
                expected = checked_phase_response(c,row,event,prior,response,receipt,prediction)
        elif query and query["kind"] == "rebound_response":
            if receipt is not None and prediction is not None:
                expected=checked_rebound_response(c,row,event,prior,response,receipt,prediction)
        elif query and query["kind"] == "visited_public_binding":
            if (source != "base" or c["reason"] != "uncovered" or row.get("public_query") != query
                    or query["window"] != "final" or query["action"] != action or not legal or row.get("observed") is not True):
                raise ValueError("Public binding visit conflicts with the originally confirmed legal command")
            expected = ("resolved","visited_declared_public_binding")
        elif query:
            if (source != "relation" or row.get("public_query") != query or
                    query["window"] != "final" or query["expected"] is not True):
                raise ValueError("Public scientific answer belongs to a different query")
            if query["kind"] == "advancement" and c["reason"] in ("probe_observed_advancement", "continue_outcome_relation"):
                actual = response["levels_completed"] > prior["levels_completed"] or response["state"] == "WIN"
            elif (query["kind"] == "action_available" and c["reason"] == "prepare_public_outcome" and
                    query["action"] == subject[-1]["action"]):
                actual = response["state"] == "NOT_FINISHED" and query["action"] in response["available_actions"]
            else:
                raise ValueError("Scientific query does not name its frozen public observation")
            if row.get("observed") is not actual:
                raise ValueError("Scientific answer contradicts the original public receipt")
            expected = ("resolved", "public_result_observed")
        elif source == "effect_discrimination" and c["reason"] == "validate_typed_effect_control":
            expected = (typed_control_validations or {}).get(c["question"])
            if not legal or expected is None:
                raise ValueError("Typed effect validation lacks its independently checked settlement")
        elif source == "effect_discrimination" and c["reason"]=="test_constructed_effect_output":
            refs=set(c["queries"])
            if refs and refs<=facts.keys() and all(isinstance(declarations[r].get("expression"),dict)
                    and declarations[r]["expression"].get("kind","").startswith("unique_before_role_") for r in refs):
                expected=("resolved","constructed_output_observed")
        elif source == "effect_discrimination" and c["reason"] == "test_joint_effect_output":
            refs = set(c["queries"])
            observed = question_effects or {}
            if (not legal or not refs or len(c["queries"]) != len(refs) or
                    not refs <= declarations.keys() or not refs <= observed.keys()):
                raise ValueError("Joint question lacks its original observations")
            claims = [declarations[ref] for ref in sorted(refs)]
            joint = claims[0].get("joint_prediction") or {}
            marker = (claims[0].get("expression") or {}).get("joint_output")
            if (not marker or not joint.get("alternatives") or len(refs) != len(joint_required_ports(marker))
                    or {q["port"] for q in claims} != set(joint_required_ports(marker))
                    or sorted({q["definition"] for q in claims}) != subject
                    or c["question"] != semantic_digest([source, joint["revision"]])
                    or any(q.get("joint_prediction") != joint or q["semantics"] != "sufficient" or
                           q["guard"] != "proven" or q["expression"].get("joint_output") != marker for q in claims)):
                raise ValueError("Joint question changed its frozen scope or necessary outputs")
            readings = {observed[r] for r in refs}
            if readings == {"joint_established"}:
                expected = ("resolved", "joint_output_observed")
            elif readings == {"joint_refuted"}:
                expected = ("resolved", "joint_output_refuted")
            elif readings == {"joint_unresolved"}:
                expected = ("pending", "requires_further_evidence")
            else:
                raise ValueError("Joint question mixed evidence from different outcomes")
        elif source == "effect_discrimination" and c["reason"] == "test_regulated_change":
            from scripts.v21_regulation_experiments import verify_answer
            if not legal:
                raise ValueError("Illegal regulation experiment")
            expected = verify_answer(c, event, check, prediction)
        elif source == "effect_discrimination" and c["reason"] == "test_unclaimed_observation":
            from scripts.v21_unclaimed import answer as observation_answer
            probe = c.get("observation_probe") or {}
            if (not legal or c["queries"] or probe.get("action") != action or
                    probe.get("before") != event["before_ref"] or probe.get("answer") == probe.get("rival") or
                    prediction["predicted_values"].get("question-" + c["question"]) != c):
                raise ValueError("First observation lacks its pre-action contract")
            value = observation_answer(probe["spec"], prior, response, event, check["evidence"]["alternatives"])
            expected = ("pending", "unread_observation") if value is None else ("resolved", "observed_distinction")
        elif source == "effect_discrimination" and c["reason"] == "test_residual_omission":
            probe = c.get("residual_omission_probe") or {}
            reading = (residual_omission_readings or {}).get(probe.get("query"))
            if (not legal or reading is None or c["queries"] != [probe["query"]]
                    or prediction["predicted_values"].get("question-" + c["question"]) != c):
                raise ValueError("Residual omission question lacks its original independent reading")
            if reading["actual"] is not None:
                expected = ("resolved", "residual_omission_observed")
            elif {r["status"] for r in reading["results"]} == {"training_group"}:
                expected = ("pending", "residual_omission_training_group")
            else:
                expected = ("pending", "residual_omission_unread")
        elif source == "effect_discrimination":
            by_channel = defaultdict(set)
            votes = {ref: facts[ref]["status"] for ref in set(c["queries"]) & facts.keys()}
            if question_effects is not None:
                votes.update({ref: question_effects[ref] for ref in set(c["queries"]) & question_effects.keys()})
            if numeric_votes and c["reason"] == "distinguish_effect_definitions":
                for ref in set(c["queries"]) & numeric_votes.keys():
                    if votes.setdefault(ref, numeric_votes[ref]) != numeric_votes[ref]:
                        raise ValueError("Numerical experiment and control disagree on the same query")
            for ref, status in votes.items():
                by_channel[declarations[ref]["channel"]].add(status)
            if (not any({"supported", "refuted"} <= v for v in by_channel.values())
                    and c["reason"] == "distinguish_effect_definitions" and prediction is not None
                    and query_local is not None and receipt is not None and check_at is not None):
                from scripts.v21_count_observations import missing_count_votes
                extra = missing_count_votes(set(c["queries"]) - votes.keys(), declarations, check, prediction,
                                            event, prior, response, query_local, receipt, check_at, verified=votes)
                for ref, status in extra.items():
                    votes[ref] = status
                    by_channel[declarations[ref]["channel"]].add(status)
            if any({"supported", "refuted"} <= v for v in by_channel.values()):
                expected = ("resolved", "distinguished_predictions")
            elif c["queries"] and set(c["queries"]) <= votes.keys():
                expected = ("pending", "requires_further_evidence")
        elif (source == "endpoint" and c["reason"] == "test_endpoint_transform" and
              legal and len(subject) >= 3 and subject[0] == c["reason"] and subject[1] == public_key):
            refs = set(c["queries"])
            ids = set(subject[2])
            task = decision.get("public_relation_task") or {}
            declared = {p["query_ref"] for t in task.get("transitions", ()) if t["key"] in ids
                        for p in t["query_refs"] if p.get("variable") is None}
            if refs != declared or len(refs) != len(c["queries"]):
                raise ValueError("Endpoint support question changed its declared ports")
            if refs and refs <= endpoints.keys() and all("support_vote" in endpoints[r] for r in refs):
                by_port = defaultdict(set)
                for ref in refs:
                    port = endpoints[ref]
                    by_port[(port["window"], port["phase"], semantic_digest(port["operand"]))].add(port["support_vote"])
                if any({"established", "refuted"} <= outcomes for outcomes in by_port.values()):
                    expected = ("resolved", "distinguished_predictions")
                else:
                    expected = ("pending", "requires_further_evidence")
        elif source == "base" and c["queries"]:
            votes={ref:facts[ref]["status"] for ref in c["queries"] if ref in facts}
            votes.update({ref:question_effects[ref] for ref in c["queries"] if ref in (question_effects or {})})
            votes.update(checked_boundary_base_outputs(c, decision, declarations, check, prediction, event, prior,
                                                       response, set(c["queries"]) - votes.keys()))
            if len(votes)==len(c["queries"]):
                expected=(("resolved","declared_action_outputs_checked") if all(
                    value in ("supported","refuted") for value in votes.values()) else ("pending","requires_further_evidence"))
        elif legal and ((source == "base" and unbound_base_reason(c["reason"]))
                        or (source == "spatial" and c["reason"] == "approach_untried_region_relation"
                            and receipt is not None and prediction is not None)):
            expected = checked_unbound_question(c, decision, event, prediction, receipt)
        elif source == "repeat_confirmation" and receipt is not None and c["reason"] == "confirm_changed_action":
            expected = checked_sequential_repeat(c,decision,check,event,receipt,decision_at=decision_at)
        elif legal and isinstance(subject, list) and len(subject) >= 2 and subject[1] == public_key:
            if source == "frontier" and c["reason"] == subject[0] == "distinguish_public_frontier":
                expected = ("resolved", "visited_public_action")
            elif source == "experiment" and subject[0][0] == "public_parameters":
                expected = ("resolved", "visited_scheduled_public_binding")
            elif source == "intervention" and c["reason"] == subject[0] and c["reason"] in (
                    "sample_action_alternative", "probe_visible_object", "distinguish_uncovered_coordinate"):
                expected = ("resolved", "visited_declared_public_binding")
            elif (source == "base" and c["reason"] == subject[0] and
                  c["reason"] in ("uncovered", "learned_condition_unknown") and not c["queries"]):
                expected = ("pending","needs_observation")
        if expected is not None:
            if (row["status"], row["reason"]) != expected:
                raise ValueError("Scientific question status contradicts its own public observations")
            verified[c["question"]] = expected
    if role_bindings is not None and not role_bindings.keys() <= verified.keys():
        raise ValueError("Motion-role question lost its settled outcome")
    return verified


def checked_scientific_questions(arbitration, event, prior, cutoff=None, relation_task=None, *, require_literals=False):
    from tests.bench.check_real_public import scientific_comparison_domain
    from tests.bench.v14_computation_process import checked_literal_model_evaluation, digest, literal_prediction_cases

    registry = arbitration.get("scientific_questions", {})
    from scripts.v21_literal_routes import check_literal_route, routing_version
    version = routing_version(arbitration)
    routes = arbitration.get("literal_routes", {})
    if ("literal_routes" in arbitration) != bool(version) or not isinstance(routes, dict):
        raise ValueError("Invalid literal-count route registry")
    comparisons = arbitration.get("literal_comparisons")
    if require_literals and comparisons is None:
        raise ValueError("Scientific arbitration lost its literal counting registry")
    offers = [p for p in arbitration.get("candidates", ()) if "scientific_question" in p]
    if set(registry) != {p["scientific_question"] for p in offers}:
        raise ValueError("Scientific question votes differ from their frozen requests")
    context = response_context(prior) if offers else None
    evaluated = {}
    for p in offers:
        key = p["scientific_question"]
        record = registry[key]
        request = record["request"]
        if (p["control"] or digest(record) != key or record["action"] != p["action"] or record["before_ref"] != event["before_ref"]
                or type(record["cutoff"]) is not int or not 0 <= record["cutoff"] < event["sequence"]
                or cutoff is not None and record["cutoff"] != cutoff or record["context"] != context
                or request["kind"] != "bound_effect_response"):
            raise ValueError("Scientific vote moved to another action, prefix or evidence cutoff")
        premise = request["premise"]
        hypotheses = request["hypotheses"]
        rows = [digest(h) for h in hypotheses]
        if (not rows or rows != sorted(set(rows))
                or premise["comparison"] not in ("distinguish_concrete_effects", "effect_at_bound_condition")
                or premise["producers"] != sorted(set(premise["producers"]))
                or any(not h["ports"] or [port["port"] for port in h["ports"]] != list(range(1,len(h["ports"])+1))
                       for h in hypotheses)):
            raise ValueError("Scientific question lost its competing definitions or ordered ports")
        subject = p["subject"]
        if p["source"] == "relation" and p["reason"] == "test_concrete_effect":
            original = dict(subject[4], producers=sorted(set(subject[4]["producers"])))
            if premise != original or set(subject[3]) != {h["definition"] for h in hypotheses}:
                raise ValueError("Scientific vote changed the originally offered relation")
        elif p["source"] == "intervention" and p["reason"] == "extend_observed_object_effect":
            if (subject[3] != premise["comparison"] or sorted(set(subject[4])) != premise["producers"]
                    or subject[5] != premise.get("context")):
                raise ValueError("Scientific vote changed the originally offered intervention")
        else:
            raise ValueError("An unrelated proposal claimed the same scientific question")
        domain = dict(unit=p["unit"], target=dict(kind=request["kind"], target=digest(request)))
        action = p["action"]
        legal = action["id"] in prior["available_actions"] and (action["id"] != 6 or
                all(type(action.get(c)) is int and 0<=action[c]<64 for c in ("x","y")))
        if comparisons is not None:
            counted = comparisons.get(key)
            if key not in evaluated:
                evaluated[key] = checked_literal_model_evaluation(record) if legal else None
                if version and evaluated[key] is not None:
                    if key not in routes:
                        raise ValueError("Original literal-count choice was lost")
                    check_literal_route(key, record["before_ref"], evaluated[key], routes[key], counted)
            expected = evaluated[key]
            if version and expected is not None and counted is None:
                if (p["ready"] is not False or p["unit"] != "unscored" or p["separation"] is not None
                        or p["information"] != 0 or any(p[k] is not False for k in ("control", "contrast", "unvisited"))
                        or "literal_count" in p or arbitration["choice"].get("scientific_question") == key
                        or p["comparison_domain"] != domain or p["comparison_scope"] != digest(domain)):
                    raise ValueError("An unanswered count influenced comparison or service")
                continue
            if expected is not None:
                if counted is None or digest({k:v for k,v in counted.items() if k not in ("backend","computation")}) != digest(expected):
                    raise ValueError("Literal model count differs from the unique frozen hypotheses")
                backend, computed = counted["backend"], counted["computation"]
                if backend == "factor_kernel":
                    if not isinstance(computed, dict):
                        raise ValueError("Literal count lost its native computation receipt")
                    scope, compiled = computed["scope"], computed["compiled"]
                    binding = dict(protocol="compute/v2", snapshot=key, evidence_cutoff=record["before_ref"])
                    if (len(compiled)!=2 or any(scope[k]!=v for k,v in binding.items())
                            or scope.get("operation")!="count_literals" or type(scope.get("request_id")) is not int
                            or any(not re.fullmatch(r"[0-9a-f]{64}",str(scope.get(k)))
                                   for k in ("backend_pin","config_digest"))):
                        raise ValueError("Literal count lost its native computation receipt")
                    previous_request = 0
                    for receipt, input_ in zip(compiled, expected["compile_inputs"], strict=True):
                        prior_scope = receipt["scope"]
                        if (any(prior_scope[k]!=v for k,v in binding.items()) or prior_scope["operation"]!="compile_bool"
                                or prior_scope["input_digest"]!=input_ or
                                any(prior_scope[k]!=scope[k] for k in ("backend_pin","config_digest"))
                                or type(prior_scope.get("request_id")) is not int
                                or not previous_request<prior_scope["request_id"]<scope["request_id"]):
                            raise ValueError("Native literal count compiled a different frozen formula")
                        previous_request = prior_scope["request_id"]
                    count_input=dict(value=compiled[0]["handle"], target=compiled[1]["handle"],
                                     semiring="natural_count", bits=[x["bit"] for x in expected["literals"]],
                                     weights=[])
                    if scope["input_digest"]!=digest(count_input):
                        raise ValueError("Native literal count read different formula handles")
                elif backend != "finite_rows" or computed is not None:
                    raise ValueError("Unknown literal counting evaluation")
                picked, = [x for x in expected["literals"] if x["bit"] == expected["bit"]]
                marker = dict(proof=digest(counted), bit=picked["bit"], reader=picked["reader"], value=picked["value"])
                if (p.get("literal_count") != marker or p["unit"] != "excluded_models"
                        or p["separation"] != expected["separation"] or p["information"] != 0):
                    raise ValueError("Arbitration did not use its frozen literal distinction")
                domain = dict(unit="excluded_models", target=expected["domain"])
            elif counted is not None or p.get("literal_count") is not None:
                raise ValueError("Unqualified literal question entered arbitration")
        elif p.get("literal_count") is not None:
            raise ValueError("Literal score has no frozen evaluation registry")
        cases=literal_prediction_cases(record) if arbitration.get("action_comparison_version") in (1,2,3) and legal else None
        if cases and len(cases)>=2:
            domain=dict(unit="excluded_models",target=scientific_comparison_domain(record,cases))
        if p["comparison_domain"] != domain or p["comparison_scope"] != digest(domain):
            raise ValueError("Scientific vote used a different comparison domain")
    requested = {k for k, v in evaluated.items() if v is not None}
    if version:
        if comparisons is None or set(routes) != requested:
            raise ValueError("Literal routing ledger omitted or invented a request")
        requested = {k for k in requested if routes[k]["status"] == "delivered"}
    if comparisons is not None and set(comparisons) != requested:
        raise ValueError("Literal registry contains an unserved prediction design")
    selected = arbitration["choice"].get("scientific_question")
    if (selected and arbitration["choice"]["source"] == "relation" and relation_task
            and relation_task["intent"] == "test_concrete_effect"):
        request = registry[selected]["request"]
        premise = relation_task["obligation"]
        original = [dict(producer=h["definition"], scope=h["scope"], expected=h["expected"], relations=h["relations"],
                         roles=[dict(family=p["family"],port=p["operand"]) for p in h["ports"]],
                         conditions=h["conditions"], projection_scope=h["projection"]) for h in request["hypotheses"]]
        actual = [{k: v for k, v in c.items() if k != "reads"} for c in relation_task["contracts"]]
        if (request["premise"] != dict(premise,producers=sorted(set(premise["producers"])))
                or {digest(c) for c in actual} != {digest(c) for c in original}):
            raise ValueError("Selected scientific vote changed the role or model read by its relation task")


def checked_service_votes(arbitration, event, prior, *, required=False):
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking, planning_service
    from tests.bench.v14_computation_process import digest

    version = arbitration.get("service_vote_version", 0)
    if type(version) is not int or version not in (0, 1) or required and version != 1:
        raise ValueError("Unsupported or missing serviceable question vote contract")
    if not version:
        return None
    baseline = arbitration["baseline"]
    candidates = arbitration["candidates"]
    offers = [p for p in candidates if p["ready"]]
    ranked = arbitration["ranking_ready"]
    if (not ranked or ranked != sorted(set(ranked)) or not set(ranked) <= set(arbitration["ready"])
            or not set(ranked) <= {p["question"] for p in offers}):
        raise ValueError("Serviceable question votes changed the ready ranking set")
    for p in candidates:
        if "endpoint_repetition" in p:
            from scripts.v21_endpoint_repetition import check_repetition
            check_repetition(p, event, prior)
        service = p.get("planning_service")
        if service is None:
            if p["ready"] and p != baseline and p["source"] in ("program", "public_goal"):
                raise ValueError("A ready plan lacks its service contract")
            continue
        if not isinstance(service, dict):
            raise ValueError("Invalid planning service contract")
        if p["source"] == "program":
            valid = (set(service) == {"repair", "step", "forecast_length"} and type(service["repair"]) is bool
                     and type(service["step"]) is int and service["step"] > 0
                     and type(service["forecast_length"]) is int and service["forecast_length"] >= 0)
        elif p["source"] == "public_goal":
            binding = p["reason"] == "observe_program_binding" and p.get("program_binding_scope") is not None
            valid = (set(service) == {"linked", "binding"} and type(service["linked"]) is bool
                     and service["binding"] is binding and ("goal_continuation" not in p or service["linked"]))
        else:
            valid = False
        if not valid:
            raise ValueError("Invalid planning service contract")
    for p in offers:
        action, domain = p["action"], p["comparison_domain"]
        if (type(action["id"]) is not int or action["id"] not in prior["available_actions"]
                or action["id"] == 6 and any(type(action.get(k)) is not int or not 0 <= action[k] < 64 for k in ("x", "y"))
                or domain["unit"] != p["unit"] or digest(domain) != p["comparison_scope"]):
            raise ValueError("Serviceable question offered an illegal command or comparison domain")
    if arbitration.get("action_comparison_version") == 3 and arbitration["comparison_before"] != event["before_ref"]:
        raise ValueError("Comparison belongs to a different predecessor")
    choice, _, counts = frozen_offer_ranking(offers, set(ranked), arbitration["service_index"],
        priority=frozen_history_priority(arbitration), compatible=True, arbitration=arbitration, check_report=True)
    if choice != arbitration["choice"] or choice["action"] != event["action"]:
        raise ValueError("Serviceable questions select a different public command")
    group = [p for p in offers if p["action"] == event["action"]]
    awarded = {p["question"] for p in group if "planning_service" in p} & set(arbitration["served"])
    if awarded != planning_service(group, choice, set(ranked)):
        raise ValueError("The public receipt served an incompatible set of plans")
    return counts


def check_ledger(decision, check, event, prior, response, preceding_pending, *, decision_sha256=None, interface_recoveries=None,
                 recovered_refutations=None, prior_sequence=None, require_literals=False, retired_controls=(),
                 require_service_votes=False, receipt=None, require_phase_companion=False):
    settled = check.get("question_settlement")
    if settled is None or "question_contracts" not in decision:
        return None
    data = check["coverage"]
    domain = data["domain"]
    ready = decision["task_arbitration"]
    checked_service_votes(ready,event,prior,required=require_service_votes)
    relation_task = decision.get("public_relation_task")
    old_task = decision.get("relation_task") or {}
    if relation_task is None and "contracts" in old_task:
        relation_task = old_task
    checked_scientific_questions(ready,event,prior,cutoff=prior_sequence,relation_task=relation_task,
                                 require_literals=require_literals)
    if ready["choice"].get("literal_count") and not retired_controls:
        from tests.bench.check_real_public import frozen_public_experiment
        if frozen_public_experiment(decision,event,prior,check) is None:
            raise ValueError("Literal distinction did not control the recorded comparison round")
    frozen = {c["question"]:c for c in decision["question_contracts"]}
    checked_phase_companion(ready,frozen,event,receipt,required=require_phase_companion)
    outcomes = {r["question"]:r for r in settled["questions"]}
    pending = set(settled["before"])
    if (decision["pending_before"] != settled["before"] or preceding_pending is not None and pending != preceding_pending
            or settled["event"] != event["event_id"] or data["intervention"] != event["event_id"]
            or data["action"] != event["action"] or data["before"] != event["before_ref"]
            or sorted(domain["available"]) != sorted(prior["available_actions"]) or domain["level"] != prior["levels_completed"]
            or domain["parameter_count"] != sum(4096 if a==6 else 1 for a in prior["available_actions"])
            or set(frozen) != set(ready["served"]) or set(outcomes) != set(frozen)
            or len(outcomes)!=len(settled["questions"]) or len(frozen)!=len(decision["question_contracts"])
            or ready["choice"]["question"] not in frozen):
        raise ValueError("Public action domain or question settlement is inconsistent")
    if "shared_context_questions" in ready:
        shared = ready["shared_context_questions"]
        offered = {c["question"] for c in ready["candidates"] if c["ready"] and c["source"] == "relation"
                   and c["reason"] == "distinguish_changed_context" and c["action"] == event["action"]}
        contracted = {c["question"] for c in frozen.values()
                      if (c.get("public_query") or {}).get("kind") == "changed_context_response"}
        if (len(shared) != len(set(shared)) or not set(shared) <= offered <= contracted
                or ready["choice"]["question"] in shared or not offered <= set(ready["ready"])):
            raise ValueError("Shared command lost a frozen changed-context question")
    if "program_binding_questions" in ready:
        scopes = {c["question"]:c["program_binding_scope"] for c in ready["candidates"]
                  if c["ready"] and c.get("program_binding_scope") and c["action"] == event["action"]}
        bound = {c["question"]:c["program_binding"]["query"]["scope"] for c in frozen.values()
                 if "program_binding" in c}
        advertised = ready["program_binding_questions"]
        observed = [row["question"] for row in check.get("program_binding_observations", ())]
        if (scopes != bound or advertised != sorted(bound) or sorted(observed) != advertised):
            raise ValueError("Shared command lost a frozen program binding question")
    frames = [{"ordinal":i,"blob":event["response_blob"],"shape":[len(f),len(f[0])]} for i,f in enumerate(response["frame"])]
    evidence = check["evidence"]
    if (data["ordered_frames"] != frames or data["unexplained_pixels"] != len(evidence["residual"])
            or data["role_alternatives"] != evidence["alternatives"]):
        raise ValueError("Coverage ledger changed the public trajectory or unresolved evidence")
    outputs = {r["query_ref"]:r for r in check["effect_query_checks"]}
    declarations = {q["query_ref"]:q for q in decision.get("effect_declarations", ())}
    if (set(declarations) != set(outputs) or len(outputs) != len(check["effect_query_checks"])
            or len(declarations) != len(decision.get("effect_declarations", ()))):
        raise ValueError("Coverage ledger omitted or repeated a frozen effect query")
    if isinstance(data["queries"], list):
        if len(data["queries"]) != len(outputs) or {r["query_ref"] for r in data["queries"]} != set(outputs):
            raise ValueError("Coverage ledger omitted a frozen effect query")
        for unit in data["queries"]:
            ref = unit["query_ref"]
            q = declarations[ref]
            if (unit["role"] != q["operand"] or unit["pre_action_references"] != q["reads"] or
                    unit["expected"] != q["value"] or unit["asserted"] != q["holds"] or unit["verdict"] != outputs[ref]["status"]):
                raise ValueError("Role, context or verdict differs from its frozen query")
    else:
        for _ in coverage_triples(decision.get("effect_declarations", ()), check, decision_sha256):
            pass
    recovered=settled.get("recovered",())
    expected={g["question"]:dict(question=g["question"],event=g["proof"]["event"],
                                 observed_at=event["event_id"],confirmation=stamp)
              for stamp,g in (interface_recoveries or {}).items() if g["pending"] and g["question"] in pending}
    for r in (recovered_refutations or {}).values():
        if r["question"] in pending:
            expected[r["question"]]=dict(question=r["question"],event=r["root"]["event"],
                                        observed_at=event["event_id"],refutation=r["digest"])
    if len(recovered)!=len(expected) or {r["question"]:r for r in recovered}!=expected:
        raise ValueError("Recovered question settlement lost its original program observation")
    pending.difference_update(expected)
    if set(retired_controls) & frozen.keys():
        raise ValueError("The confirmed action still served a refuted control use")
    pending.difference_update(retired_controls)
    candidate_votes = {p["question"]:p.get("scientific_question") for p in ready.get("candidates", ())
                       if p["ready"] and p["action"] == event["action"] and p["question"] in frozen}
    candidate_literals = {p["question"]:p.get("literal_count") for p in ready.get("candidates", ())
                          if p["ready"] and p["action"] == event["action"] and p["question"] in frozen}
    for key, contract in frozen.items():
        row = outcomes[key]
        if (row["attempted"] is not True or row["event"] != event["event_id"] or
                any(contract[k] != row[k] for k in ("source","before_ref","action","queries")) or
                contract["action"] != event["action"] or contract["before_ref"] != event["before_ref"]):
            raise ValueError("Question outcome was assigned to a different intervention")
        if contract.get("scientific_question") != row.get("scientific_question") or (
                "scientific_questions" in ready and contract.get("scientific_question") != candidate_votes.get(key)):
            raise ValueError("Scientific question settlement changed its original vote")
        if contract.get("literal_count") != candidate_literals.get(key):
            raise ValueError("Frozen scientific question changed its selected literal")
        if row["status"] == "pending":
            pending.add(key)
        elif row["status"] == "resolved":
            pending.discard(key)
        else:
            raise ValueError("Unknown question settlement status")
    if pending != set(settled["after"]):
        raise ValueError("Unanswered scientific question lost across confirmed receipt")
    return pending


def confirmed_resumptions(public, ledger_events, obligations, paths, *, head=None, settlements=None):
    from scripts.v18_resume_settlement import checked_settlement, settlement_launch

    def blob(ref):
        if not isinstance(ref,str) or len(ref)!=64 or any(c not in "0123456789abcdef" for c in ref):
            raise ValueError("Invalid resumption blob reference")
        raw=(public/"blobs"/ref).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=ref:
            raise ValueError("Resumption source digest mismatch")
        return json.loads(raw)
    result=[]
    for marker in sorted((public/"learning/online-resumes").glob("*.json")):
        receipt=json.loads(marker.read_bytes())
        watermark=receipt["watermark"]
        first=next((r for r in obligations if r["before"]==watermark),None)
        # A close-only recovery has no subsequent intervention. Never count
        # that separate observation as an ordinary continuation for P46.
        if watermark not in ledger_events or first is None and (
                settlements is None or not paths or watermark != paths[-1].stem):
            continue
        token=receipt.get("resume_id","")
        if len(token)!=32 or any(c not in "0123456789abcdef" for c in token):
            continue
        origin=public.parent/"private/online-resumes"/(token+".json")
        if not origin.is_file():
            continue
        launch = None
        if first is None:
            launch = settlement_launch(public, head, token, watermark, receipt)
            if launch is None:
                continue
            if settlements or marker.stem != receipt["command"]:
                raise ValueError("Duplicate or misnamed close-only recovery")
        expected_command = first["command"] if first is not None else marker.stem
        native=json.loads(origin.read_bytes())
        proof=receipt["transport"]
        if (origin.is_symlink() or origin.stat().st_mode & 0o077 or native["resume_id"]!=token or
                native["interrupted"]!=receipt["supervision"] or native["supervisor"]!=receipt["supervisor"] or
                native["native_access_sha256"]!=sha256_file(public/"native-access.json") or
                native["interrupted"]["state"] not in ("RUNNING","FAILED") or
                (native["last_command"] or "")>=expected_command):
            raise ValueError("The coordinator did not attest this interrupted native session")
        manifest=blob(receipt["cognitive_manifest"])
        before=[]
        for event_path in paths:
            event=json.loads(event_path.read_bytes())
            packet=public_response(public,event)
            before.append((event,{k:packet[k] for k in ("game_id","guid","state","levels_completed","full_reset") if k in packet}))
            if event["event_id"]==watermark:
                break
        cut,_=before[-1]
        score=blob(proof["response"])
        plays=original_play_counts(before)
        actual=[dict(game=env["id"],guid=r["guid"],actions=r["actions"],resets=r.get("resets",0),
                     state=r["state"],level=r["levels_completed"]) for env in score["environments"] for r in env["runs"]]
        opens=[json.loads(c.read_bytes()) for c in (public/"commands").glob("*.json")]
        opened=[c for c in opens if c["kind"]=="open_scorecard" and c["completion"]=="confirmed" and c["sequence"]<cut["sequence"]]
        if (len(opened)!=1 or blob(opened[0]["response_blob"])["card_id"]!=proof["card_id"] or
                proof["method"]!="GET" or proof["route"]!="/api/scorecard/"+proof["card_id"] or proof["http_status"]!=200 or
                score["card_id"]!=proof["card_id"] or actual!=plays or proof["plays"]!=plays or
                proof["actions"]!=len(before) or proof["ordinary"]!=sum(bool(e["action"]["id"]) for e,_ in before) or
                manifest["event"]!=watermark or manifest["response"]!=cut["response_blob"] or manifest["sequence"]!=cut["sequence"] or
                receipt["pending"]!=ledger_events[watermark] or receipt["command"]!=expected_command):
            raise ValueError("Restored ledger, scorecard and next confirmed command disagree")
        if not native.get("cognitive_before") or "confirmed_before" not in native:
            continue
        earlier=blob(native["cognitive_before"])
        committed=native["confirmed_before"]
        prior_index=next((i for i,(ev,_) in enumerate(before) if ev["event_id"]==earlier["event"]),None)
        if prior_index is None or earlier["build"]!=manifest["build"] or earlier["sequence"]!=before[prior_index][0]["sequence"]:
            raise ValueError("Original cognitive cutoff is not on the recovered event chain")
        source_descriptors={e["event_id"]:sha256_file(p) for (e,_),p in zip(before,paths)}
        original=[dict(sequence=e["sequence"],event=e["event_id"],command=e["command_ref"],response=e["response_blob"],
                       descriptor_sha256=source_descriptors[e["event_id"]]) for e,_ in before]
        reprocessed=[e["event_id"] for e,_ in before[prior_index+1:]]
        if first is None and (reprocessed or not (earlier.get("cognitive_progress") or {}).get("open")):
            continue
        phase = earlier.get("changes", {}).get("phase")
        continued = [watermark] if phase in ("source_semantics","event_fit","cognitive_failure","cognitive_timeout") else []
        source = earlier.get("source_watermarks")
        progress = earlier.get("cognitive_progress")
        if continued and progress is not None:
            main=earlier["event"]
            work = progress["open"][main]
            dispatch = blob(work["dispatch"])
            status={"cognitive_failure":"F","cognitive_timeout":"T"}.get(phase,"O")
            if (progress["confirmed"]!=watermark or progress["completed"] is None
                    or work["before"]!=cut["before_ref"] or work["response"]!=cut["response_blob"]
                    or work["status"]!=status or status=="O" and work["stage"]!=phase
                    or dispatch["changes"]["phase"]!="dispatch" or dispatch["event"]!=cut["before_ref"]
                    or dispatch["build"]!=earlier["build"]):
                raise ValueError("Resumed event fit detached from its original frozen work")
            if status=="T":
                deadline=work["failure"]
                parent=blob(earlier["parent"])
                if (work["stage"]!="event_fit" or deadline["reason"]!="required_cognition_deadline"
                        or deadline["owner"]!="event_fit" or not 0<deadline["limit_seconds"]<=deadline["elapsed_seconds"]
                        or parent["event"]!=watermark or parent["changes"]["phase"]!="event_fit"
                        or progress["counts"]["T"]<1 or source["completed"]!=watermark):
                    raise ValueError("Timeout lacks measured unfinished necessary work")
                session=json.loads((public/"learning/session.json").read_bytes())
                if session["cognitive_closure_version"]>=8:
                    name=cut["command_ref"]+".json"
                    decision=json.loads((public/"decisions"/name).read_bytes())
                    check=read_public_check(public,name)
                    bound=tomllib.loads((public/"agent.toml").read_text())["execution"].get("required_cognition_seconds")
                    requested=required_endpoint_revisions(decision,check,session["frozen"],public=public,event=cut)
                    scoped=(deadline.get("timing_scope")=="required_endpoint_optimization"
                            and bool(requested) and sorted(requested)==work["required_endpoints"])
                    if session["cognitive_closure_version"]>=11 and deadline.get("timing_scope")=="required_open_effect_optimization":
                        logical=expand_public_decision(public,decision)
                        original=open_work_roots(required_open_refutations(public,cut,logical,check))
                        complete=work.get("completed_open",[])
                        ordered=[d["parent"] for d in original]
                        scoped=(original==work.get("required_open",[]) and complete==ordered[:len(complete)] and
                                len(complete)<len(original))
                        if session["cognitive_closure_version"]>=23 and complete==ordered:
                            contracts={c["question"]:c["repair_probe"] for c in decision["question_contracts"] if c.get("repair_probe")}
                            answers=[r["repair_answer"] for r in check["question_settlement"]["questions"] if r["question"] in contracts]
                            expected=[a["request"] for a in answers]
                            done=work.get("completed_continuations",[])
                            scoped=(work.get("open_continuations",[])==expected and done==expected[:len(done)] and
                                    len(done)<len(expected) and answers[len(done)]["truth"] in ("proven","disproven") and
                                    all(contracts[a["question"]]["request"]["event"]==a["origin"] for a in answers))
                    if session["cognitive_closure_version"]>=12 and deadline.get("timing_scope")=="required_program_optimization":
                        original=required_program_condition(public,cut,expand_public_decision(public,decision),check,
                            allow_readable_waiting=session["cognitive_closure_version"]<25)
                        recovered=checked_recovered_program_refutations(public,cut,check)
                        roots=[r["root"] for r in recovered.values()]
                        done=[f["root"] for f in work.get("completed_recovered_programs",[])]
                        scoped=(roots==work.get("required_recovered_programs",[]) and done==roots[:len(done)] and
                                (len(done)<len(roots) or original is not None and original==work.get("required_program")
                                 and work.get("completed_program") is None))
                    if (not scoped or type(deadline.get("completed_slices")) is not int or deadline["completed_slices"]<1
                            or deadline["limit_seconds"]!=bound):
                        raise ValueError("Timeout did not measure the original required cognitive optimizer")
        elif continued and source is not None:
            work = source["continuation"]
            dispatch = blob(work["dispatch"])
            if (source["confirmed"]!=watermark or source["completed"]!=cut["before_ref"]
                    or work["event"]!=watermark or work["stage"]!="source_semantics"
                    or work["dispatch"]!=earlier["parent"] or prior_index==0
                    or dispatch["changes"]["phase"]!="dispatch"
                    or dispatch["event"]!=before[prior_index-1][0]["event_id"]
                    or dispatch["response"]!=before[prior_index-1][0]["response_blob"]
                    or dispatch["build"]!=earlier["build"]):
                raise ValueError("Resumed source work is detached from its original dispatch")
        if progress is not None:
            delayed=sorted(((ref,w) for ref,w in progress["open"].items() if ref not in continued),
                           key=lambda pair:pair[1]["sequence"])
            confirmed={event["event_id"]:event for event,_ in before}
            for ref,work in delayed:
                source_event=confirmed.get(ref)
                if (not source_event or source_event["sequence"]>=cut["sequence"] or work["stage"]!="event_fit"
                        or work["status"] not in ("T","F","O") or work["before"]!=source_event["before_ref"]
                        or work["response"]!=source_event["response_blob"] or work["sequence"]!=source_event["sequence"]):
                    raise ValueError("Resumed an older source without a committed fit root")
                dispatch=blob(work["dispatch"])
                name=source_event["command_ref"]+".json"
                if (dispatch["changes"]["phase"]!="dispatch" or dispatch["event"]!=work["before"]
                        or dispatch["build"]!=earlier["build"] or sha256_file(public/"decisions"/name)!=work["decision"]):
                    raise ValueError("Resumed older fitting lost its original dispatch")
                if work["status"]=="O":
                    opening=earlier
                    while opening.get("parent") and opening["sequence"]>=work["sequence"]:
                        roots=opening["cognitive_progress"]["open"]
                        if (root:=roots.get(ref)) and root["status"]=="T":
                            break
                        opening=blob(opening["parent"])
                    else:
                        raise ValueError("Earlier active fitting has no original measured timeout")
                    frozen=sorted(required_endpoint_revisions(
                        json.loads((public/"decisions"/name).read_bytes()),
                        read_public_check(public,name),False,public=public,event=source_event))
                    timeout=root["failure"]
                    if (not frozen or root["dispatch"]!=work["dispatch"] or root["decision"]!=work["decision"]
                            or root.get("isolated_endpoint_fits")!=frozen or work.get("required_endpoints")!=frozen
                            or timeout.get("timing_scope")!="required_endpoint_optimization"
                            or not 0<timeout["limit_seconds"]<=timeout["elapsed_seconds"]):
                        raise ValueError("Earlier active fitting changed its original timeout scope")
                continued.append(ref)
        if (not committed or original[:len(committed)]!=committed or len(original)-len(committed) not in (0,1)
                or reprocessed!=receipt["reprocessed"] or len(reprocessed)>1 or
                continued!=receipt.get("continued_interventions",[]) or
                (phase in ("source_semantics","event_fit","cognitive_failure","cognitive_timeout")
                 and (reprocessed or earlier["event"]!=watermark)) or
                first is not None and not any(t["kind"] in ("action","reset") and t["completion"]=="confirmed" and
                                              t["command_id"]==expected_command for t in opens)):
            raise ValueError("Pre-interruption receipts or exactly-once tail settlement changed")
        if first is None:
            evidence = checked_settlement(public, head, launch, receipt, native, before, earlier, manifest,
                                          continued, plays)
            if evidence is not None:
                settlements.append(evidence)
            continue
        result.append(dict(watermark=watermark,next_confirmed=first["event"],command=first["command"],
                           resume_id=token,pending=receipt["pending"],manifest=receipt["cognitive_manifest"],
                           original_manifest=native["cognitive_before"],reprocessed=reprocessed,
                           continued_interventions=continued,
                           confirmed_before=len(committed),confirmed_restored=len(before)))
    return result


def raw_click_binding(receipt,action):
    from tests.bench.v14_numeric_process import components

    if action["id"]!=6:
        return None
    x,y=action["x"],action["y"]
    frame=receipt["frame"][-1]
    if not 0<=y<len(frame) or not 0<=x<len(frame[y]):
        return None
    color,cells=next((c,s) for c,s in components(frame) if (x,y) in s)
    return dict(point=[x,y],support=sorted([u,v,color] for u,v in cells),
                shape=[len(frame),len(frame[0])],game=receipt["game_id"],
                guid=receipt["guid"],level=receipt["levels_completed"])


def earlier_cognitive_status(public,dispatch,ref,sequence,status,fields):
    parent=dispatch["parent"]
    while parent is not None:
        epoch=json.loads(public_blob(public,parent))
        if epoch["sequence"]<sequence:
            return False
        root=(epoch.get("cognitive_progress") or {}).get("open",{}).get(ref)
        if root and root["status"]==status and all(root.get(k)==v for k,v in fields.items()):
            return epoch["build"]==dispatch["build"]
        parent=epoch["parent"]
    return False


def checked_ordinary_dispatch_gate(progress):
    if progress["counts"]["F"]:
        raise ValueError("Ordinary dispatch followed a failed confirmed intervention")
    for work in progress["open"].values():
        status = work["status"]
        proof = work.get("failure") if status=="T" else work.get("endpoint_timeout") if status=="O" else None
        elapsed, limit = (proof or {}).get("elapsed_seconds"), (proof or {}).get("limit_seconds")
        if (not proof or proof.get("reason")!="required_cognition_deadline" or proof.get("owner")!="event_fit" or
                type(elapsed) not in (int,float) or type(limit) not in (int,float) or
                not math.isfinite(elapsed) or not math.isfinite(limit) or not elapsed>=limit>0):
            raise ValueError("Ordinary dispatch used work without a measured optimization timeout")


def checked_independent_dispatch(public,dispatch,decision,decision_digest):
    p=dispatch["cognitive_progress"]
    metadata={}
    if (public/"learning/session.json").is_file():
        metadata=json.loads(read_public_file(public,Path("learning/session.json"))[0])
        if metadata.get("cognitive_closure_version",0)>=24 and not metadata["frozen"]:
            checked_ordinary_dispatch_gate(p)
    from scripts.v21_dispatch_contract import checked_probe_origin
    checked_probe_origin(metadata, decision, p, dispatch["event"])
    if p["completed"]==dispatch["event"] and not p["open"]:
        return
    independent=p.get("independent")
    choice=decision["task_arbitration"]["choice"]
    before=dispatch["event"]
    sources=("base","frontier","experiment")
    reads=("effect_declarations","definition_refs","adopted_proofs","circuit_prediction","history_prediction",
           "state_definition","mechanism_version","public_relation_task","program","policy","learned_policy",
           "relation_policy","projection","intervention","spatial_experiment","factor_role_proof","resource_constraint_proof",
           "effect_control_primary")
    if metadata.get("effect_choice_rechecks_version",0)>=4:
        reads+=("effect_control_alternatives","effect_choice_context","effect_choice_rechecks")
    if (not independent or independent["before"]!=before
            or independent["decision"]!=decision_digest
            or independent["unfinished"]!=sorted(p["open"])
            or independent["reads"]!=[{"event":before,"kind":"public_legal_actions_and_binding"}]
            or independent["source"]!=choice["source"] or independent["action"]!=decision["action"]
            or choice["action"]!=decision["action"]
            or choice["control"] is not False or choice["source"] not in sources or any(decision.get(k) for k in reads)
            or any(c["source"] not in sources or c["queries"] for c in decision["question_contracts"])):
        raise ValueError("A later action read an unfinished intervention's required cognitive work")
    prediction=json.loads((public/"predictions"/(decision["command_id"]+".json")).read_bytes())
    if prediction["event_reads"]!=[before] or prediction["action"]!=decision["action"]:
        raise ValueError("Independent experiment used other cognitive evidence")
    receipt=json.loads(public_blob(public,dispatch["response"]))
    if receipt["state"]!="NOT_FINISHED" or decision["action"]["id"] not in receipt["available_actions"]:
        raise ValueError("Independent action was outside the confirmed public action domain")
    session=json.loads(read_public_file(public,Path("learning/session.json"))[0])
    persisted=session["cognitive_closure_version"]>=14
    binding=raw_click_binding(receipt,decision["action"]) if persisted else None
    if persisted and (independent.get("binding")!=binding or decision["action"]["id"]==6 and binding is None):
        raise ValueError("Independent click did not read its original visible binding")
    expected_isolation=[]
    deadline=tomllib.loads((public/"agent.toml").read_text())["execution"].get("required_cognition_seconds")
    for ref,work in sorted(p["open"].items()):
        expiration=work.get("endpoint_timeout") if persisted else work["failure"]
        status=work["status"]
        failure=work.get("failure") or {}
        confined=(work.get("endpoint_failure") if session["cognitive_closure_version"]>=20 and
                  (status=="O" or status=="F" and failure.get("reason")=="isolated_endpoint_failure") else None)
        if (work["stage"]!="event_fit" or
                work.get("open_continuations",[])!=work.get("completed_continuations",[]) or
                [d["parent"] for d in work.get("required_open",[])]!=work.get("completed_open",[]) or
                work.get("required_recovered_programs",[])!=[f["root"] for f in work.get("completed_recovered_programs",[])] or
                work.get("required_program") is not None and work.get("completed_program") is None):
            raise ValueError("Independent action shares other unfinished cognitive work")
        event=json.loads((public/"events"/(ref+".json")).read_bytes())
        original=event["command_ref"]+".json"
        previous=json.loads((public/"decisions"/original).read_bytes())
        raw_check=(public/"checks"/original).read_bytes()
        observed=read_public_check(public,original,raw=raw_check)
        requested=sorted(required_endpoint_revisions(previous,observed,False,public=public,event=event))
        if work.get("required_endpoints",[])!=requested:
            raise ValueError("Independent action omitted an original required optimization scope")
        if confined is not None:
            trials={t["key"]:t for t in previous["public_relation_task"]["transitions"]}
            withdrawn=[dict(scope=key,signature=trials[key]["signature"],context=trials[key]["query_refs"][0]["context"],
                            ticket=trials[key]["version"]) for key in requested]
            first=dict(owner="event_fit",reason="isolated_endpoint_failure",scope=confined["scope"],
                       exception=confined["exception"],error=confined["error"])
            if (confined["scope"] not in requested or confined["withdrawals"]!=withdrawn or
                    confined["check"]!=hashlib.sha256(raw_check).hexdigest() or not confined["error"] or not confined["exception"] or
                    status=="F" and (failure.get("owner")!="event_fit" or failure.get("scope") not in requested
                                     or not failure.get("exception") or not failure.get("error")) or
                    not earlier_cognitive_status(public,dispatch,ref,event["sequence"],"F",
                                                 dict(failure=first,endpoint_failure=confined))):
                raise ValueError("Independent action lacks the original failed endpoint scope and withdrawal")
            expected_isolation.append(dict(event=ref,writes=requested,endpoint_failure=confined))
        else:
            if (not expiration or status not in (("O","T") if persisted else ("T",))
                    or expiration["owner"]!="event_fit" or expiration["reason"]!="required_cognition_deadline"
                    or expiration["limit_seconds"]!=deadline or not 0<expiration["limit_seconds"]<=expiration["elapsed_seconds"]):
                raise ValueError("Independent action did not isolate a measured timeout scope")
            if persisted:
                first=work.get("first_timeout")
                if (not first or not earlier_cognitive_status(public,dispatch,ref,event["sequence"],"T",dict(failure=expiration))
                        or first!=expiration and not earlier_cognitive_status(public,dispatch,ref,event["sequence"],"T",dict(failure=first))):
                    raise ValueError("Independent action lacks the older confirmed event's measured timeout")
            expected_isolation.append(dict(event=ref,writes=requested,endpoint_timeout=expiration))
        if requested:
            if (work.get("isolated_endpoint_fits")!=requested or confined is None and
                    (expiration.get("timing_scope")!="required_endpoint_optimization" or
                     type(expiration.get("completed_slices")) is not int or expiration["completed_slices"]<1)):
                raise ValueError("Independent action shares the unfinished optimizer's intervention scope")
            if event["action"]["id"]==choice["action"]["id"]:
                if not persisted or binding is None:
                    raise ValueError("Independent same-action experiment lacks separate measured role support")
                before_event=json.loads(read_public_file(public,Path("events")/(event["before_ref"]+".json"))[0])
                origin=raw_click_binding(public_response(public,before_event),event["action"])
                if (not origin or work.get("timeout_binding")!=origin or origin["point"]==binding["point"] or
                        any(origin[k]!=binding[k] for k in ("shape","game","guid","level")) or
                        not {(x,y) for x,y,_ in origin["support"]}.isdisjoint((x,y) for x,y,_ in binding["support"])):
                    raise ValueError("Independent same-action experiment overlaps the unfinished role binding")
    if persisted and independent.get("isolated")!=expected_isolation:
        raise ValueError("Independent experiment did not preserve the pending optimizer's written scopes")


def confirmed_condition_refutations(public, event, decision, active, *, require_frozen_domains=False,
                                    independent_joint_refutations=False):
    from tests.bench.v14_numeric_process import endpoint_port_matches, read_endpoint_port, support_phase_aligned

    trials = (decision.get("public_relation_task") or {}).get("transitions", ())
    pending = []
    condition_types = {
        "edge_displacement": ("EdgeDisplacement", "EdgeExpression"),
        "support_transform": ("SupportTransform",),
        "joint_support": ("JointSupportTransform",),
    }
    for trial in trials:
        claim = trial["expected"]
        kinds = condition_types.get(claim["kind"], ())
        if not kinds or claim.get("conflict") and not independent_joint_refutations:
            continue
        for q in trial.get("query_refs",()):
            operand=q["operand"][2] if q["operand"][0]=="part" else q["operand"]
            support_port = require_frozen_domains and operand[0] == "pixel"
            if (q["query_ref"] in active and q["window"]!="recovery" and (q["independent"] or support_port)
                    and q["expected"] is not None and operand[0] in ("edge","pixel")):
                domain = trial.get("domain_definition")
                applicable = (trial.get("numeric_applicability", "proven") == "proven" and
                              trial.get("joint_applicable") is not False)
                if support_port and not applicable:
                    raise ValueError("Necessary support condition changed its applicability")
                if require_frozen_domains and applicable and (not domain or domain["rule_type"] not in kinds):
                    raise ValueError("Necessary endpoint condition omitted its frozen domain")
                if applicable and domain:
                    pending.append((trial,q,operand))
    if not pending:
        return
    before=json.loads((public/"events"/(event["before_ref"]+".json")).read_bytes())
    prior,actual=public_response(public,before),public_response(public,event)
    if not transition_condition_continuous(event,prior,actual):
        return
    prediction=json.loads((public/"predictions"/(event["command_ref"]+".json")).read_bytes())
    frozen=prediction["predicted_values"]
    frame=prior["frame"][-1]
    support_bindings = {}

    @lru_cache(maxsize=16)
    def scene(index):
        plane=frame if index<0 else actual["frame"][index]
        return transition_condition_scene(plane,event["action"])

    for trial,q,operand in pending:
        domain=trial["domain_definition"]
        phase=domain["phase"]
        name,index=("indexed",phase-1) if phase else ("final",len(actual["frame"])-1)
        identity=semantic_digest(dict(definition_version=trial["version"],obligation=[trial["key"],q["operand"],q["expected"]],
            binding=[trial["signature"],q["operand"]],before_ref=event["before_ref"], action=event["action"],
            context=q["context"],window=q["window"],phase=q["phase"]))
        if (identity!=q["query_ref"] or q["before_ref"]!=event["before_ref"] or q["window"]!=name
                or q["phase"]!=phase-1 or domain["key"]!=trial["key"] or semantic_digest(domain)!=trial["domain_ref"]
                or q["domain_ref"]!=trial["domain_ref"]
                or frozen.get("endpoint-"+trial["key"])!=trial["expected"]
                or not endpoint_port_matches(trial["expected"],q,trial.get("edge",0))):
            raise ValueError("Necessary endpoint condition was detached from its frozen public query")
        if require_frozen_domains:
            declaration = {k:trial[k] for k in ("domain_ref","domain_definition","rebound","version",
                                               "signature","scope","clauses","reads") if k in trial}
            if frozen.get("endpoint-domain-"+trial["key"]) != declaration:
                raise ValueError("Necessary endpoint condition differs from its original prediction domain")
            if operand[0] == "pixel":
                key = (trial["key"], trial["version"])
                if key not in support_bindings:
                    support_bindings[key] = dict(independent_support_condition_ports(
                        domain, frame, scene(-1), trial["signature"]))
                bound = tuple(operand)
                if q["operand"][0] == "part":
                    bound = ("part", q["operand"][1], bound)
                predicted = support_bindings[key].get(bound)
                if (predicted is not None) != q["independent"] or predicted not in (None, q["expected"]):
                    raise ValueError("Necessary support condition did not bind an independent predicted pixel")
                if predicted is None:
                    continue
        if not 0<=index<len(actual["frame"]):
            continue
        if trial.get("support_relation") and not support_phase_aligned(frame, actual["frame"], index):
            continue
        raw,_=read_endpoint_port(q,frame,actual["frame"][index],scene(-1)[2],scene(index)[2])
        if raw is None:
            continue
        agrees=raw==q["expected"]
        if operand[0]=="pixel" and operand[3]==0:
            agrees=not agrees
        if not agrees:
            yield trial,q,raw


def required_endpoint_revisions(decision, check, frozen, *, public=None, event=None):
    if frozen:
        return {}
    feedback = (check.get("public_relation_feedback") or {}).get("feedback") or {}
    selected = ((decision.get("task_arbitration") or {}).get("choice") or {}).get("question")
    active = {p["query_ref"] for p in decision.get("adopted_proofs", ())}
    active.update(q for c in decision["question_contracts"] if c["question"] == selected
                  and c["source"] in ("endpoint", "public_goal") for q in c["queries"])
    if public is not None:
        session=json.loads((public/"learning/session.json").read_bytes())
        if session["cognitive_closure_version"]>=10:
            rows={(r["key"],r["version"]):r for r in feedback.get("transition_checks",())}
            required={}
            for trial,q,raw in confirmed_condition_refutations(public,event,decision,active,
                    require_frozen_domains=session["cognitive_closure_version"]>=15,
                    independent_joint_refutations=session["cognitive_closure_version"]>=19):
                key,version=trial["key"],trial["version"]
                settled=rows.get((key,version),{})
                port=next((r for r in settled.get("queries",()) if r["query_ref"]==q["query_ref"]),None)
                if (not port or port["event"]!=event["event_id"] or port["applicability"]!="applicable"
                        or port["agreement"]!="refuted" or port["independent"] is not True
                        or port["observable"] is not True or port["raw_value"]!=raw):
                    raise ValueError("Confirmed endpoint counterexample did not reach its condition owner")
                domain=trial["domain_definition"]
                revision=settled.get("revision")
                binding=[trial["signature"],q["context"]]
                if revision is not None:
                    if (q["query_ref"] not in revision["refuted_queries"] or revision["parent_meaning"]!=domain
                            or revision["withdrawn_ticket"]!=version or revision["event_ref"]!=event["event_id"]
                            or binding not in revision["replacement_meaning"]["excluded"]):
                        raise ValueError("A necessary condition fit changed its original refinement scope")
                    required[key]=revision
                elif binding in domain["excluded"]:
                    required[key]=dict(withdrawn_ticket=version,replacement_meaning=domain)
                else:
                    raise ValueError("A necessary endpoint refutation did not withdraw the original scope")
            return required
    return {r["key"]: r["revision"] for r in feedback.get("transition_checks", ())
            if "revision" in r and r["revision"]["parent_meaning"]["rule_type"]
            in ("EdgeDisplacement", "EdgeExpression") and active.intersection(r["revision"]["refuted_queries"])}


def checked_endpoint_support_experiments(decision, prediction, earlier, waiting):
    task = decision.get("public_relation_task") or {}
    frozen = prediction["predicted_values"]
    chosen = (decision.get("task_arbitration") or {}).get("choice") or {}
    selected = {q for c in decision.get("question_contracts", ()) if c["question"] == chosen.get("question")
                and c["source"] == "endpoint" for q in c["queries"]}
    adopted = {p["query_ref"] for p in decision.get("adopted_proofs", ())}
    consumed = []
    expected_keys = set()
    for trial in task.get("transitions", ()):
        key = trial["key"]
        field = "endpoint-support-requests-" + key
        if trial.get("scope") != "support_experiment":
            if "support_requests" in trial:
                raise ValueError("Endpoint support request appeared outside its experiment")
            continue
        expected_keys.add(field)
        requests = trial.get("support_requests")
        ports = {q["query_ref"] for q in trial["query_refs"] if q["window"] != "recovery"
                 and q["independent"] and q["expected"] is not None}
        if (not requests or requests != frozen.get(field) or not ports or
                {q["query_ref"] for q in trial["query_refs"]} & adopted or
                trial["supported_here"] is not False or trial["contrast"] is not True or
                not trial["domain_definition"]["restricted"] or len({r["event"] for r in requests}) != len(requests)):
            raise ValueError("Pending endpoint support did not freeze an unqualified measurable experiment")
        for request in requests:
            reads = {request["event"], request["before_ref"]}
            if (waiting.get((key, request["event"])) != request or not reads <= earlier or
                    not reads <= set(trial["reads"]) or not reads <= set(prediction["event_reads"])):
                raise ValueError("Endpoint support experiment lost its verified original refutation")
            consumed.append(dict(scope=key, origin=request["event"], selected=bool(ports & selected)))
    if {k for k in frozen if k.startswith("endpoint-support-requests-")} != expected_keys:
        raise ValueError("Frozen endpoint support experiment differs from its dispatched trial")
    return consumed


def checked_revised_endpoint_fits(public, ref, event, decision, check, proof, opening, *, require_support_request=False):
    from tests.bench.v14_construction_process import check_factored_guard_subsets, check_guard_clause_family, valid_groups

    requested=required_endpoint_revisions(decision,check,proof["frozen"],public=public,event=event)
    if [p["scope"] for p in proof["repairs"]] != sorted(requested) or opening["required_endpoints"] != sorted(requested):
        raise ValueError("Event verdict dropped a requested endpoint condition repair")

    @lru_cache(maxsize=64)
    def receipt(eid):
        row = json.loads((public/"events"/(eid+".json")).read_bytes())
        return row, public_response(public, row)

    for fit in proof["repairs"]:
        revision = requested[fit["scope"]]
        anchors, negatives = fit["anchors"], fit["negatives"]
        receipt_reads = fit.get("receipt_reads", {})
        if (fit["refutation"] != ref or fit["version"] != revision["withdrawn_ticket"]
                or ref not in negatives or len(set(anchors + negatives)) != len(anchors) + len(negatives)
                or set(fit["reads"]) != set(anchors + negatives) or not set(receipt_reads) <= set(fit["reads"])
                or fit["status"] != ("finite_scope_evaluated" if anchors else "awaiting_supporting_response")
                or [f["ref"] for f in fit["frontiers"]] != anchors):
            raise ValueError("Endpoint closure collapsed a supporting or refuting scope")
        if require_support_request:
            expected = None
            if not anchors:
                phase = revision["replacement_meaning"]["phase"]
                expected = dict(kind="supporting_endpoint_response", scope=fit["scope"], event=ref,
                                before_ref=event["before_ref"], ticket=revision["withdrawn_ticket"],
                                window="indexed" if phase else "final", phase=phase-1)
            if fit.get("next_query") != expected:
                raise ValueError("Missing or mismatched experiment for the original endpoint refutation")
        observed = {}
        for eid in anchors + negatives:
            row, response = receipt(eid)
            _, prior = receipt(row["before_ref"])
            frame = prior["frame"][-1]
            scene = transition_condition_scene(frame, row["action"])
            if (row["sequence"] > event["sequence"] or
                    transition_condition_effect(revision["replacement_meaning"], row, prior, response, scene) is not (eid in anchors)):
                raise ValueError("Endpoint repair used an unobserved or mismatched effect")
            original_reads = fit["reads"][eid]
            reads = set(original_reads)
            command = row["action"]["id"] if decision.get("endpoint_history_version")==1 else None
            history = transition_condition_history(row["before_ref"], len(reads), receipt, reads, command=command)
            if command is not None and len(history) != len(original_reads):
                raise ValueError("Endpoint repair history crossed a boundary or isolated command")
            typed_reads = receipt_reads.get(eid, [])
            if typed_reads and (len(set(typed_reads)) != len(typed_reads) or original_reads[-len(typed_reads):] != typed_reads):
                raise ValueError("Endpoint condition read a receipt outside the qualified suffix")
            typed_history = transition_condition_history(row["before_ref"], len(typed_reads), receipt,
                                                         set(typed_reads), receipts=True, command=command)
            if len(typed_history) != len(typed_reads):
                raise ValueError("Endpoint condition receipt suffix is discontinuous")
            observed[eid] = (frame, scene, history, typed_history)
        require_distinction = decision.get("action_object_contract_version") == 6
        version = fit.get("contact_version", 0)
        if type(version) is not int or version not in (0, 1):
            raise ValueError("Invalid contact language version")
        labels = [eid in anchors for eid in observed] if version else None
        language = (transition_condition_language(observed.values(), labels)
                    if require_distinction or any("factors" in f or "clauses" in f for f in fit["frontiers"]) else ())
        for frontier in fit["frontiers"]:
            literals = frontier["literals"]
            atoms = [json.loads(key) for key in literals]
            if (len(set(literals)) != len(literals) or
                    any(transition_condition_truth([atom], *observed[frontier["ref"]]) is not True for atom in atoms)):
                raise ValueError("Endpoint repair used a condition absent on its supporting source")
            falsifiers = [{i for i, atom in enumerate(atoms, 1)
                           if transition_condition_truth([atom], *observed[negative]) is False}
                          for negative in negatives]
            if require_distinction and frontier.get("distinction") != minimal_distinction_cover(falsifiers, negatives):
                raise ValueError("Endpoint fit changed the original conflicts or their deletion witnesses")
            if require_distinction or "factors" in frontier or "clauses" in frontier:
                complete = {semantic_digest(atom) for atom in language
                            if transition_condition_truth([atom], *observed[frontier["ref"]]) is True}
                if complete != {semantic_digest(atom) for atom in atoms}:
                    raise ValueError("Endpoint fit omitted part of the original literal language")
            if "factors" in frontier or "clauses" in frontier:
                if "clauses" in frontier:
                    check_guard_clause_family(frontier,falsifiers,negatives)
                else:
                    check_factored_guard_subsets(frontier,falsifiers)
            elif valid_groups(falsifiers, len(atoms)) != set(map(frozenset, frontier["solutions"])):
                raise ValueError("Endpoint closure omitted a currently executable minimal condition")


def original_open_quantity_scope(prediction, q):
    key = q.get("numeric_scope")
    values = prediction["predicted_values"]
    scope = values.get("numeric-scope-" + key) if isinstance(key, str) else None
    claim = values.get("claim-" + q["query_ref"], {})
    if (scope is None or key != semantic_digest([q["definition_version"], q["port"], q["channel"]])
            or claim.get("numeric_scope") != key or q["channel"] != scope["family"] + "-" + scope["instance"]):
        raise ValueError("Open quantity lost its original frozen observation scope")
    return scope


def required_open_refutations(public, event, decision, check):
    chosen=(decision.get("task_arbitration") or {}).get("choice",{})
    active={p["query_ref"] for p in decision.get("adopted_proofs",())}
    experiment_ports={q for c in decision["question_contracts"] if c["question"]==chosen.get("question")
                      and c["reason"] in ("test_constructed_effect_output","validate_typed_effect_control")
                      for q in c["queries"]}
    omission_ports={q for c in decision["question_contracts"] if c["question"]==chosen.get("question")
                    and c["reason"]=="test_residual_omission" for q in c["queries"]}
    active.update(experiment_ports | omission_ports)
    if not (experiment_ports | omission_ports).issubset(q["query_ref"] for q in decision.get("effect_declarations",())):
        raise ValueError("Selected open output experiment lacks its declared port")
    candidates=[]
    for q in decision.get("effect_declarations",()):
        if q["query_ref"] not in active or q["holds"] is not True or q["guard"]!="proven":
            continue
        expression=q.get("expression")
        known=isinstance(expression,dict) and expression.get("kind") in OPEN_ROLE_OUTPUTS
        if not (known or q.get("open_owner") or q["query_ref"] in experiment_ports | omission_ports):
            continue
        if not known or q["window"]!="final":
            raise ValueError("Unsupported declared open output expression or observation window")
        candidates.append(q)
    if not candidates:
        return {}
    before=json.loads((public/"events"/(event["before_ref"]+".json")).read_bytes())
    prior,actual=public_response(public,before),public_response(public,event)
    if not transition_condition_continuous(event,prior,actual):
        return {}
    rows={r["query_ref"]:r for r in check["effect_query_checks"]}
    required=defaultdict(list)
    cache={"previous_action":prior.get("action_input",{}).get("id")}
    before_frame,after_frame=prior["frame"][-1],actual["frame"][-1]
    output_proofs = prediction = None

    def receipt(ref):
        source = json.loads((public / "events" / (ref + ".json")).read_bytes())
        return source, public_response(public, source)

    for q in candidates:
        row=rows.get(q["query_ref"])
        if row is None:
            raise ValueError("A used open output has no corresponding receipt query")
        if q["query_ref"] in omission_ports:
            if row.get("observation_reason") != "residual_omission_observation" or row["status"] != "refuted":
                continue
            if output_proofs is None:
                output_proofs = output_observation_proofs(public)
            origin = q["qualification_origin"]
            probe = dict(definition=q["output_reads"][0]["definition"], evidence=origin["evidence"],
                         origin=origin["question"], family=q["expression"]["family"], operand=q["operand"],
                         reads=q["reads"], cell=None, expected=q["value"])
            if key := q.get("numeric_scope"):
                if prediction is None:
                    prediction = read_public_prediction(public, event["command_ref"] + ".json")
                probe["numeric_scope"] = prediction["predicted_values"]["numeric-scope-" + key]
            aligned = all(len(frame) == len(before_frame) and all(len(a) == len(b) for a, b in zip(frame, before_frame))
                          for frame in actual["frame"])
            value, _ = read_output_observation_port(probe, event, prior, actual, output_proofs, receipt, cache, aligned)
            if (value is None or value == q["value"] or row.get("raw_value") != value
                    or (row.get("residual_omissions") or {}).get("actual") != value or not q.get("open_owner")
                    or row["event"] != event["event_id"]):
                raise ValueError("Residual omission refutation lost its original open output")
            required[q["definition_version"]].append(q)
            continue
        family = q["expression"].get("family")
        if q["expression"]["kind"] == "typed_before_rows" and family in QUANTITY_OUTPUT_ATOMS:
            from tests.bench.v14_numeric_process import components, scoped_read

            if prediction is None:
                prediction = read_public_prediction(public, event["command_ref"] + ".json")
            numeric = original_open_quantity_scope(prediction, q)
            check_open_effect_value(q, before_frame, cache, numeric_scope=numeric)
            if row["status"] == "refuted":
                raw, _ = scoped_read(numeric, after_frame, components(after_frame))
                if (not row["observable"] or raw is None or raw != row["raw_value"] or raw == q["value"]
                        or row.get("raw_effect") is not False or row.get("applicability") != "applicable"
                        or not q.get("open_owner") or row["event"] != event["event_id"]):
                    raise ValueError("Open quantity counterexample differs from its original reading")
                required[q["definition_version"]].append(q)
            continue
        check_open_effect_value(q,before_frame,cache)
        # A recoloring that changes only this bound component has a raw answer
        # even if the settlement omits the measured value.
        if q["expression"]["kind"]=="unique_before_role_color":
            color=directly_read_recolor(q["operand"],before_frame,after_frame)
            if color is not None and color!=q["value"] and row.get("raw_value")!=color:
                raise ValueError("A directly observable open-output counterexample was omitted")
        if row.get("raw_value") is None or row["raw_value"]==q["value"]:
            continue
        if independently_read_port(q,row,before_frame,after_frame) is None:
            if row["status"]=="refuted":
                raise ValueError("Necessary open-output refutation has no aligned original observation")
            continue
        if not q.get("open_owner") or row["status"]!="refuted" or row["event"]!=event["event_id"]:
            raise ValueError("Measured open-output counterexample lost its original condition scope")
        required[q["definition_version"]].append(q)
    return {p:sorted(queries,key=lambda q:q["query_ref"]) for p,queries in sorted(required.items())}


def open_work_roots(required):
    return [dict(parent=parent,queries=[q["query_ref"] for q in queries]) for parent,queries in required.items()]


def remember_open_request(public, event, decision, repair, waiting):
    request=repair.get("next_query")
    if repair["status"]=="finite_scope_evaluated":
        if request is not None:
            raise ValueError("Completed open revision created an unrelated evidence request")
        return
    before=json.loads(read_public_file(public,Path("events")/(event["before_ref"]+".json"))[0])
    prior=public_response(public,before)
    frame=prior["frame"][-1]
    refs=[q["query_ref"] for q in repair["queries"]]
    parent,rule,origin=repair["parent"],repair["rule"],repair["event"]
    identity=semantic_digest(["open-effect-revision",rule,parent,origin,refs])
    expected=dict(id=identity,rule=rule,parent=parent,event=origin,before=event["before_ref"],
        action=event["action"],domain=[prior["game_id"],prior["levels_completed"],[len(frame),len(frame[0])]],
        queries=refs,missing=repair.get("missing",[]),status=repair["status"],window="final")
    if request!=expected:
        raise ValueError("Open evidence request changed the original action, owner or missing binding")
    owner=waiting.setdefault(identity,dict(decision=decision,event=event,attempts=set(),roots=repair["queries"]))
    owner.update(request=request,last_fit=repair)


def checked_repair_answer(contract, row, event, prior, response, waiting):
    from tests.bench.v14_numeric_process import components, scoped_read
    from tests.bench.v14_policy_evidence import frame_digest

    probe=contract["repair_probe"]
    identity=contract["subject"]
    owner=waiting.get(identity)
    if (not owner or owner["request"]!=probe["request"] or contract["source"]!="open_repair"
            or probe["before"]!=event["before_ref"] or probe["action"]!=event["action"]):
        raise ValueError("Joint observation did not resume its original open revision")
    before,after=prior["frame"][-1],response["frame"][-1]
    action=event["action"]
    r=owner["request"]
    ports=probe["ports"]
    origins=[q for q in owner["decision"]["effect_declarations"] if q["definition_version"]==r["parent"]]
    slots=sorted(set(q["port"] for q in origins))
    key=[action["id"],action.get("x",-1),action.get("y",-1)]
    scope=semantic_digest([identity,key,frame_digest(before),[{k:v for k,v in p.items() if k!="reads"} for p in ports]])
    if (probe["scope"]!=scope or scope in owner["attempts"] or r["action"]["id"]!=action["id"]
            or r["domain"]!=[prior["game_id"],prior["levels_completed"],[len(before),len(before[0])]]
            or not ports or [p["port"] for p in ports]!=slots or len({p["channel"] for p in ports})!=len(ports)):
        raise ValueError("Open evidence retried a measured binding or changed its joint interface")
    answer=row.get("repair_answer") or {}
    outputs=answer.get("outputs",[])
    if len(ports)!=len(outputs):
        raise ValueError("Open evidence omitted a required joint output")
    continuous=receipt_boundary(event,prior,response)=="continuous"
    statuses=[]
    for port,out in zip(ports,outputs):
        family=port["channel"].split("-",1)[0]
        group=[q for q in origins if q["port"]==port["port"]]
        declared={q["channel"].split("-",1)[0] for q in group if q.get("operand") is not None}
        if declared and declared!={family}:
            raise ValueError("Open revision changed the family of a bound output")
        operand=port["operand"]
        value=port["expected"]
        actual=out.get("actual")
        observed=None
        image=port["expected_rows"]
        if port["expression"] and port["expression"].get("kind") in OPEN_ROLE_OUTPUTS:
            if not any(q.get("expression")==port["expression"] for q in group) and any(q.get("operand") is not None for q in group):
                raise ValueError("Open revision substituted an output relation")
            computed=read_open_effect_value(port["expression"],operand,before,{"previous_action":prior.get("action_input",{}).get("id")},
                                            numeric_scope=port["numeric"])
            if value!=computed or image is not None and image!=[computed if isinstance(computed,list) else [computed]]:
                raise ValueError("Open evidence predicted a different before-role output")
        if family in ("pigment","translation","selection"):
            cells={tuple(c) for c in operand}
            if not cells or not has_public_component(before,cells):
                raise ValueError("Open revision did not bind the original visible input")
            x0,y0=min(x for x,y,_ in cells),min(y for x,y,_ in cells)
            if port["channel"]!=f"{family}-{x0}-{y0}":
                raise ValueError("Open evidence moved its public binding")
            if continuous and family=="pigment" and all(y<len(after) and x<len(after[y]) for x,y,_ in cells):
                color=after[y0][x0]
                if has_public_component(after,{(x,y,color) for x,y,_ in cells}):
                    observed=color
            elif continuous and family=="selection":
                positions=selected_role_positions(after)
                if len(positions)==1 and len(before)==len(after) and len(before[0])==len(after[0]):
                    observed=positions[0]
            elif continuous and family=="translation" and len(before)==len(after) and len(before[0])==len(after[0]):
                shape={(x-x0,y-y0,c) for x,y,c in cells}
                targets=[]
                for ink,points in components(after):
                    x1,y1=min(x for x,y in points),min(y for x,y in points)
                    if {(x-x1,y-y1,ink) for x,y in points}==shape:
                        targets.append([x1-x0,y1-y0])
                if len(targets)==1:
                    observed=targets[0]
                elif actual is not None and independently_read_port(dict(port,holds=True,value=actual),
                        dict(raw_value=actual,observable=True,status="supported"),before,after):
                    observed=actual
        elif family in ("measurement","count"):
            numeric=port["numeric"]
            before_value,_=scoped_read(numeric,before,components(before))
            if (numeric["before"]!=before_value or operand["instance"]!=numeric["instance"] or
                    operand["count" if family=="count" else "value"]!=before_value):
                raise ValueError("Open revision changed the numeric input")
            if continuous and (family!="count" or (len(before),len(before[0]))==(len(after),len(after[0]))):
                observed,_=scoped_read(numeric,after,components(after))
        else:
            raise ValueError("Unknown open revision output family")
        comparison=observed if isinstance(observed,list) else [observed]
        agrees=(comparison in image) if image is not None else observed==value
        status=("unknown" if observed is None or not port["complete"] or image is None and value is None
                else "supported" if agrees else "refuted")
        if out!=dict(port=port["port"],channel=port["channel"],actual=observed,status=status):
            raise ValueError("Open joint reading disagrees with the original public response")
        statuses.append(status)
    truth="disproven" if "refuted" in statuses else "proven" if all(s=="supported" for s in statuses) else "unknown_truth"
    expected=dict(question=contract["question"],request=identity,origin=r["event"],event=event["event_id"],
        before=event["before_ref"],scope=scope,prior=probe["prior"],truth=truth,outputs=outputs)
    if answer!=expected:
        raise ValueError("Open joint answer substituted a different evidence event or truth")
    return (("resolved","observed_supporting_joint_response") if truth=="proven" else
            ("pending","observed_contrary_joint_response" if truth=="disproven" else "awaiting_readable_joint_response"))


def checked_open_condition_scope(public, repair, decision, queries, cutoff):
    from tests.bench.v14_construction_process import valid_groups

    if repair["status"]=="awaiting_joint_binding":
        missing=sorted({q["port"] for q in decision["effect_declarations"]
            if q["definition_version"]==repair["parent"] and q["operand"] is None})
        if not missing or repair["missing"]!=missing or repair["branches"]:
            raise ValueError("Open condition reported an unwitnessed missing public binding")
        return None
    branch_inputs=[]
    scope=dict(kind="open_effect_condition",definition=repair["rule"],event=repair["event"],
               queries=[q["query_ref"] for q in queries])
    for branch in repair["branches"]:
        folder=Path("learning/guard-proofs")/branch["scope"]
        inputs=json.loads(read_public_file(public,folder/"input.json")[0])
        result=json.loads(read_public_file(public,folder/(branch["proof"]+".json"))[0])
        ids=inputs["events"]
        negative=[ids[i-1] for i in inputs["negative"]]
        if (inputs["query_scope"]!=scope or result["scope"]!=branch["scope"] or
                semantic_digest(result)!=branch["proof"] or result["complete"] is not True or
                result["pending"] or result["deferred"] or result["max_atoms"] is not None or
                len(set(ids))!=len(ids) or sorted(negative)!=repair["counterexamples"] or repair["event"] not in negative or
                any(int(e.rsplit("-c",1)[-1])>cutoff for e in ids)):
            raise ValueError("Open-output proof left executable guard work or changed its source corpus")
        solutions=valid_groups(inputs["false_literals"],len(inputs["literals"]))
        if set(map(frozenset,result["solutions"]))!=solutions:
            raise ValueError("Open-output repair omitted a finite guard alternative")
        domain=repair.get("domain")
        if not branch_inputs and domain is not None:
            positive_ids={ids[i-1] for i in inputs["positive"]}
            if (domain["meaning"]!=semantic_digest(repair["meaning"]) or domain["version"]!=repair["replacement"]
                    or domain["feasible"]!=repair["meaning"]["feasible"] or domain["counterexamples"]!=sorted(negative)
                    or set(domain["unknown"])!=set(ids)-positive_ids-set(negative)
                    or not set(domain["support"])<=positive_ids):
                raise ValueError("Revised condition changed its measured positive, negative or unknown domain")
        branch_inputs.append((inputs["positive"],solutions,ids))
    if not branch_inputs:
        raise ValueError("Open-output repair has no completed condition scope")
    positive, solutions, corpus=branch_inputs[0]
    remaining=[] if solutions or len(positive)<=1 else [[i] for i in positive]
    if ([r[0] for r in branch_inputs[1:]]!=remaining or any(r[2]!=corpus for r in branch_inputs) or
            repair["status"]!=("finite_scope_evaluated" if positive else "awaiting_supporting_response")):
        raise ValueError("Open-output repair omitted a supporting scope or misreported its missing evidence")
    return {corpus[i-1] for i in positive}


def checked_open_effect_fits(public, event, decision, check, proof, opening, *, qualifications=None, waiting=None,
                            require_recomputations=False, open_readers=None, frozen_guard=False, known_recomputations=None):

    required={} if proof["frozen"] else required_open_refutations(public,event,decision,check)
    repairs=proof.get("open_repairs",[])
    if (opening.get("required_open",[])!=open_work_roots(required) or
            [r["parent"] for r in repairs]!=list(required)):
        raise ValueError("Event verdict omitted a required open-output condition repair")
    changes=[]
    for repair in repairs:
        queries=required[repair["parent"]]
        roots=[{k:q[k] for k in ("query_ref","definition","qualification")} for q in queries]
        if repair["event"]!=event["event_id"] or repair["queries"]!=roots or any(
                q["open_owner"]!=repair["rule"] for q in queries):
            raise ValueError("Open condition repaired a different originally used output")
        if qualifications is not None:
            gains=[]
            for q in queries:
                prior=qualifications.get((q["definition"],q["qualification"]))
                row=next(r for r in check["effect_query_checks"] if r["query_ref"]==q["query_ref"])
                if "prior_evidence" not in row or row["prior_evidence"]!=prior:
                    raise ValueError("Open qualification substituted its previous evidence")
                if prior is None or prior["status"]!="refuted":
                    gains.append(dict(query_ref=q["query_ref"],definition=q["definition"],qualification=q["qualification"],
                                      prior=prior,after=dict(status="refuted",event=event["event_id"]),
                                      consumer="frozen_effect_queries"))
            if repair.get("gains")!=gains:
                raise ValueError("Open condition gain differs from the original qualification change")
            changes.extend(gains)
        checked_open_condition_scope(public,repair,decision,queries,event["sequence"])
        if require_recomputations or open_readers is not None or "recomputed" in repair or "rechecked_readers" in repair:
            checked_open_query_recomputations(public, event, event, repair, queries,
                open_readers=open_readers, frozen_guard=frozen_guard, known_recomputations=known_recomputations)
        if waiting is not None:
            original=repair["original_domain"]
            if (original["version"]!=repair["parent"] or not original["feasible"] or
                    any(original["meaning"]!=q["semantic_digest"] for q in queries) or
                    repair["status"]!="awaiting_joint_binding" and "domain" not in repair):
                raise ValueError("Open condition substituted a different original semantic domain")
            remember_open_request(public,event,decision,repair,waiting)

    return changes


def revised_condition_votes(public, event, fit, *, allow_missing=False):
    from tests.bench.v14_construction_process import guard_reader

    branch=fit["branches"][0]
    inputs=json.loads(read_public_file(public,Path("learning/guard-proofs")/branch["scope"]/"input.json")[0])
    if allow_missing and event["event_id"] not in inputs["events"]:
        return None, []
    binding=inputs["operands"][inputs["events"].index(event["event_id"])]
    terms=fit["meaning"]["conditions"]
    def history_width(term):
        if term["kind"]=="competing_guards":
            return max((history_width(t) for branch in term["alternatives"] for t in branch),default=0)
        if term["kind"]=="effect_port":
            return history_width(term["predicate"])
        return len(term.get("actions",[]))
    events={event["event_id"]:event}
    cursor=event["before_ref"]
    for _ in range(3+max(map(history_width,terms),default=0)):
        if not cursor or cursor in events:
            break
        record=json.loads(read_public_file(public,Path("events")/(cursor+".json"))[0])
        events[cursor]=record
        cursor=record.get("before_ref")
    ground,*_=guard_reader(public,events)
    return binding, [ground(t,event["event_id"],binding) for t in terms]


def checked_frozen_open_operand(public, origin, binding, q, scope):
    if binding is None or q["window"] != "final" or q["phase"] != -1:
        return False
    if binding["before"] != origin["before_ref"]:
        raise ValueError("Recomputed guard changed its original before input")
    if not 1 <= q["port"] <= len(binding["roles"]):
        return False
    role = binding["roles"][q["port"] - 1]
    if "query_input" not in role:
        raise ValueError("Recomputed guard omitted its original port input")
    recorded = role["query_input"]
    expected = {k: scope[k] for k in ("channel", "binding")}
    family, support = role["family"], role["support"]
    if family in ("translation", "selection", "pigment"):
        declared = None
        if support:
            x, y = min(c[0] for c in support), min(c[1] for c in support)
            declared = dict(channel=f"{family}-{x}-{y}", binding=semantic_digest(support))
        if recorded != declared:
            raise ValueError("Recomputed guard changed the recorded visual operand")
    if recorded != expected:
        return False

    prior = json.loads(read_public_file(public, Path("events") / (origin["before_ref"] + ".json"))[0])
    before = json.loads(public_blob(public, prior["response_blob"]))["frame"][-1]
    if family in ("measurement", "count"):
        from tests.bench.v14_numeric_process import components

        prediction = read_public_prediction(public, origin["command_ref"] + ".json")
        numeric = original_open_quantity_scope(prediction, q)
        if numeric["family"] != family:
            raise ValueError("Recomputed quantity guard lost its original observation scope")
        operand, members = quantity_operand(numeric, before, components(before))
        original_support = sorted([x, y, before[y][x]] for cells in members for x, y in cells)
        value = operand["count" if family == "count" else "value"]
        if value is None or operand != q["operand"] or (support or []) != original_support:
            raise ValueError("Recomputed guard did not read the original quantity operand")
    elif not support or not has_public_component(before, {tuple(cell) for cell in support}):
        raise ValueError("Recomputed guard did not read the original visual operand")
    return True


def checked_open_query_read(public, current, origin, fit, q, row, previous_version, *, watched=False, frozen_guard=False):
    source, event, version = origin["event_id"], current["event_id"], fit["replacement"]
    scope = {k: q[k] for k in ("channel", "window", "phase")}
    scope["binding"] = semantic_digest(q["operand"])
    expected = dict(id=semantic_digest(["open-query-recomputation", event, q["query_ref"], version]),
                    kind="original_query_recomputation", event=event, cutoff=current["sequence"], source=source,
                    before=origin["before_ref"], action=origin["action"], query=q["query_ref"],
                    previous_version=previous_version, version=version, meaning=fit["domain"]["meaning"],
                    scope=scope, semantics=q["semantics"], original=q["value"])
    if any(row[k] != value for k, value in expected.items()):
        raise ValueError("Recomputed output changed its original before input or revised version")
    status, truth = row["status"], row["truth"]
    settled = status in ("predicted", "inapplicable", "absent")
    excluded = "absent" if q["semantics"] == "total" else "inapplicable"
    if frozen_guard and fit["domain"]["feasible"]:
        binding, votes = revised_condition_votes(public, origin, fit, allow_missing=True)
        bound = checked_frozen_open_operand(public, origin, binding, q, scope)
        if bound != (status != "unresolved_binding"):
            raise ValueError("Recomputed output changed its original input availability")
        if bound and any(v is False for v in votes) and (status, truth) != (excluded, "disproven"):
            raise ValueError("Recomputed output hid an exclusion on its original bound input")
    elif settled:
        binding, votes = revised_condition_votes(public, origin, fit)
    if settled:
        if binding["before"] != origin["before_ref"] or not fit["domain"]["feasible"]:
            raise ValueError("Recomputed output requires a feasible guard on its original input")
        if watched:
            role = binding["roles"][q["port"] - 1]
            if role["family"] in ("translation", "selection", "pigment") and role["support"] != q["operand"]:
                raise ValueError("Recomputed output read another bound role")
        if status == "predicted":
            if truth != "proven" or row["value"] != q["value"] or not all(v is True for v in votes):
                raise ValueError("An output prediction did not follow the revised guard")
        elif truth != "disproven" or not any(v is False for v in votes) or status != excluded:
            raise ValueError("A refitted guard was not false on its original binding")
    elif status not in ("unresolved", "unresolved_binding") or truth not in ("unknown_truth", "proven") or (
            status == "unresolved_binding" and truth != "unknown_truth"):
        raise ValueError("Recomputed output changed its missing-input semantics")
    if status != "predicted" and row["value"] is not None:
        raise ValueError("An unresolved or excluded output cannot supply a value")


def checked_open_query_recomputations(public, current, origin, fit, queries, *, open_readers=None, frozen_guard=False,
                                      known_recomputations=None):
    reports = fit.get("recomputed", [])
    woken = fit.get("rechecked_readers", [])
    if "domain" not in fit:
        if reports or woken:
            raise ValueError("An unfinished condition claims a recomputed output")
        return
    if [r["query"] for r in reports] != [q["query_ref"] for q in queries]:
        raise ValueError("Refitted condition lost its original output query")

    def check(original, query, row, previous_version, *, watched=False):
        checked_open_query_read(public, current, original, fit, query, row, previous_version,
                                watched=watched, frozen_guard=frozen_guard)
        if known_recomputations is not None:
            key = row["source"], row["query"]
            latest = known_recomputations.get(key)
            if latest is None or (row["cutoff"], row["id"]) > (latest["cutoff"], latest["id"]):
                known_recomputations[key] = row

    for row, q in zip(reports, queries, strict=True):
        check(origin, q, row, fit["parent"])
    if open_readers is None:
        if woken:
            raise ValueError("Open query readers were rechecked outside the session contract")
        return

    prior_event = json.loads(read_public_file(public, Path("events") / (origin["before_ref"] + ".json"))[0])
    prior = json.loads(public_blob(public, prior_event["response_blob"]))
    frame = prior["frame"][-1]
    domain = [prior["game_id"], prior["levels_completed"], [len(frame), len(frame[0])]]
    rule = fit["rule"]

    def remember(reader, original, query, read):
        if read["status"] in ("unresolved", "unresolved_binding"):
            open_readers[reader] = (rule, domain, original, query, read)
        else:
            open_readers.pop(reader, None)

    for row, q in zip(reports, queries, strict=True):
        reader = semantic_digest(["open-refit-reader", rule, domain, origin["event_id"], q["query_ref"]])
        remember(reader, origin, q, row)
    expected = sorted(key for key, (owner, scope, _, _, prior_read) in open_readers.items()
                      if owner == rule and scope == domain and prior_read["version"] != fit["replacement"])
    if [report["reader"] for report in woken] != expected:
        raise ValueError("A refit omitted a waiting original query or added an unrelated reader")
    for report in woken:
        reader = report["reader"]
        _, _, original, query, previous = open_readers[reader]
        if report["prior"] != previous["id"]:
            raise ValueError("A woken reader changed its previous recomputation")
        read = report["recomputed"]
        check(original, query, read, previous["version"], watched=True)
        remember(reader, original, query, read)


def checked_revised_consumer(public,event,fit,probe,revised):
    meaning=fit["meaning"]
    if (revised["meaning"]!=semantic_digest(meaning) or revised["version"]!=fit["replacement"]
            or revised["feasible"]!=meaning["feasible"]):
        raise ValueError("Ordinary consumer did not read the completed open condition")
    if (revised["truth"]=="proven") != (revised["reason"]=="published_joint_effects"):
        raise ValueError("Ordinary consumer changed the published evaluation result")
    binding, votes = revised_condition_votes(public, event, fit)
    if binding["before"]!=event["before_ref"] or len(binding["roles"])!=len(probe["ports"]):
        raise ValueError("Revised guard changed the observed binding")
    for operand,port in zip(binding["roles"],probe["ports"]):
        if operand["family"] in ("translation","selection","pigment") and operand["support"]!=port["operand"]:
            raise ValueError("Revised guard read another public role")
    if revised["truth"]=="proven" and (not meaning["feasible"] or not all(v is True for v in votes)):
        raise ValueError("Revised guard does not qualify its new public support")
    if meaning["feasible"] and all(v is True for v in votes) and revised["reason"] in (
            "learned_condition_false","learned_condition_unknown","unresolved_condition"):
        raise ValueError("Ordinary consumer hid a newly qualifying open domain")


def checked_open_continuations(public,event,decision,check,proof,opening,waiting,*,require_recomputations=False,
                               open_readers=None, frozen_guard=False, known_recomputations=None):
    serviced={c["question"]:c for c in decision["question_contracts"] if c.get("repair_probe")}
    answers=[r["repair_answer"] for r in check["question_settlement"]["questions"] if r["question"] in serviced]
    expected=[a["request"] for a in answers]
    continued=proof.get("continued_open",[])
    if (len(set(expected))!=len(expected) or opening.get("open_continuations",[])!=expected or
            [r["request"] for r in continued]!=expected or opening.get("completed_continuations",[])!=expected):
        raise ValueError("Open revision lost its pending or completed evidence work")
    gains=[]
    for work,answer in zip(continued,answers):
        owner=waiting[answer["request"]]
        contract=serviced[answer["question"]]
        origin=owner["event"]
        if (any(work[k]!=answer[k] for k in ("origin","event","scope","truth")) or
                work["origin"]!=origin["event_id"] or answer["event"]!=event["event_id"]):
            raise ValueError("Open fit consumed another event or request")
        fit=work["result"]
        gain=work["gain"]
        revised=work["revised"]
        if answer["truth"]=="unknown_truth":
            if fit is not None or gain is not None or revised is not None:
                raise ValueError("An unreadable joint response cannot fit the original model")
        else:
            if (not fit or fit["rule"]!=owner["request"]["rule"] or fit["parent"]!=owner["request"]["parent"]
                    or fit["queries"]!=owner["roots"] or fit["event"]!=origin["event_id"] or fit["gains"]
                    or fit["original_domain"]!=owner["last_fit"]["original_domain"] or "domain" not in fit):
                raise ValueError("Continued open fit substituted a different original responsibility")
            positives=checked_open_condition_scope(public,fit,owner["decision"],owner["roots"],event["sequence"])
            if require_recomputations or open_readers is not None or "recomputed" in fit or "rechecked_readers" in fit:
                queries = {q["query_ref"]: q for q in owner["decision"]["effect_declarations"]}
                checked_open_query_recomputations(public,event,origin,fit,
                    [queries[q["query_ref"]] for q in owner["roots"]],open_readers=open_readers,
                    frozen_guard=frozen_guard,known_recomputations=known_recomputations)
            supported=answer["truth"]=="proven"
            if positives is None or (event["event_id"] in positives)!=supported or (
                    not supported and event["event_id"] not in fit["counterexamples"]):
                raise ValueError("The current measured evidence was omitted from its original condition corpus")
            # A newly publishable sufficient domain must qualify this very supporting row.
            prior=contract["repair_probe"]["prior"]
            eligible=supported and prior is not None and not prior["feasible"] and prior["truth"]=="unknown_truth"
            if (revised is not None)!=eligible:
                raise ValueError("Open continuation omitted its ordinary before and after reads")
            if revised is not None:
                checked_revised_consumer(public,event,fit,contract["repair_probe"],revised)
                if require_recomputations or "evaluation" in work:
                    version = revised["version"]
                    expected = dict(id=semantic_digest(["learning-evaluation", event["event_id"], work["request"], version]),
                        kind="learning_evaluation", event=event["event_id"], cutoff=event["sequence"],
                        before=event["before_ref"], action=event["action"], query=work["request"], version=version,
                        truth=revised["truth"], meaning=revised["meaning"], consumer="candidate_evaluation")
                    if work.get("evaluation") != expected:
                        raise ValueError("The learning evaluation did not read the revised definition")
            elif "evaluation" in work:
                raise ValueError("An absent learning evaluation claims a revised read")
            changed=(supported and prior is not None and not prior["feasible"] and revised is not None and
                     revised["truth"]=="proven" and prior["meaning"]!=revised["meaning"])
            if bool(gain)!=changed:
                raise ValueError("Open learning verdict omitted or repeated its actual consumer change")
            if gain is not None:
                if revised!=gain["revised"]:
                    raise ValueError("Open gain substituted its normal consumer read")
                if (not supported or prior is None or prior["feasible"] or prior["truth"]!="unknown_truth"
                        or prior!=gain["prior"] or revised["version"]!=fit["replacement"] or not fit["meaning"]["feasible"]
                        or revised["meaning"]!=semantic_digest(fit["meaning"]) or revised["truth"]!="proven"
                        or revised["reason"]!="published_joint_effects" or not revised["feasible"] or
                        prior["meaning"]==revised["meaning"] or gain["before"]!=event["before_ref"] or
                        gain["consumer"]!="candidate_evaluation"):
                    raise ValueError("Open revision claimed an unchanged or unusable guard")
                previous=owner["last_fit"]
                if previous.get("replacement")==prior["version"] and (
                        semantic_digest(previous["meaning"])!=prior["meaning"] or previous["meaning"]["feasible"]):
                    raise ValueError("Open revision gain changed its previous published meaning")
                gains.append(gain)
            if fit.get("next_query"):
                remember_open_request(public,origin,owner["decision"],fit,waiting)
            elif supported:
                del waiting[answer["request"]]
            owner["last_fit"]=fit
        owner["attempts"].add(answer["scope"])
    return gains


def read_public_program_input(public, ref):
    from tests.bench.v14_construction_process import components
    from tests.bench.v14_numeric_process import shape

    event=json.loads(read_public_file(public,Path("events")/(ref+".json"))[0])
    before=json.loads(read_public_file(public,Path("events")/(event["before_ref"]+".json"))[0])
    raw=public_response(public,before)
    frame=raw["frame"][-1]
    previous=before["action"]["id"]
    session=public/"learning/session.json"
    if session.is_file() and temporal_input_protocol(json.loads(read_public_file(public,Path("learning/session.json"))[0])):
        if not (1<=event["action"]["id"]<=6 and 1<=previous<=6 and before.get("before_ref")):
            previous=None
        else:
            prior=json.loads(read_public_file(public,Path("events")/(before["before_ref"]+".json"))[0])
            if (prior["sequence"]+1!=before["sequence"] or
                    not continuous_history(before,public_response(public,prior),raw)):
                previous=None
    owners,groups,_=components(frame,False)
    names=[semantic_digest(shape(color,cells)) for color,cells in groups]
    adjacent={tuple(sorted((names[i],names[j]))) for (x,y),i in owners.items()
              for cell in ((x+1,y),(x,y+1)) if (j:=owners.get(cell)) is not None and i!=j}
    return event,dict(counts=dict(Counter(names)),adjacent=sorted(map(list,adjacent)),
                      previous_action=previous)


def required_program_condition(public, event, decision, check, *, allow_readable_waiting=True):
    from tests.bench.v14_policy_evidence import macro_control_channels, macro_port_witness

    call=decision.get("program") or {}
    channels=macro_control_channels(decision,call)
    uses={p["query_ref"] for p in decision["adopted_proofs"] if p.get("channel") in channels}
    if not uses:
        return None
    before=json.loads(read_public_file(public,Path("events")/(event["before_ref"]+".json"))[0])
    prior,actual=public_response(public,before),public_response(public,event)
    if not transition_condition_continuous(event,prior,actual):
        return None
    frames=prior["frame"][-1],actual["frame"][-1]
    params=call.get("parameter_binding") or {}
    domain={p["effect"]:p for p in params.get("domains",())}
    rows={r["query_ref"]:r for r in check["effect_query_checks"]}
    prediction=None
    counterexamples=[]
    for q in decision["effect_declarations"]:
        if q["query_ref"] not in uses:
            continue
        row=rows[q["query_ref"]]
        family=q["channel"].split("-",1)[0]
        settled=check.get("program") or {}
        waiting=(allow_readable_waiting and settled.get("confirmed_waiting_observation") is True and
                 any(p["query"]==q["channel"] and p["result"]=="unknown" for p in settled.get("query_judgments",())))
        if family=="pigment":
            color=directly_read_recolor(q["operand"],*frames)
            if color is not None and color!=q["value"] and row.get("raw_value")!=color and not (
                    waiting and row.get("raw_value") is None and row["status"]=="unknown"):
                raise ValueError("A directly observable adopted program counterexample was omitted")
        if row.get("raw_value") is None or row["raw_value"]==q["value"]:
            continue
        if family in ("measurement","count"):
            if prediction is None:
                prediction=json.loads(read_public_file(public,Path("predictions")/(event["command_ref"]+".json"))[0])
            witness=macro_port_witness(domain[q["channel"]],dict(row,binding="observed",result="refuted"),
                *frames,prediction,event["action"])
        elif family=="selection":
            witness=original_selected_role(frames[1],row["raw_value"])
        else:
            witness=independently_read_port(q,row,*frames)
        if not witness:
            if row["status"]=="refuted":
                raise ValueError("Adopted program refutation lacks its original measured port")
            continue
        if row["status"]!="refuted" or row["event"]!=event["event_id"] or row["applicability"]!="applicable":
            raise ValueError("An adopted program counterexample was omitted")
        counterexamples.append(dict(query_ref=q["query_ref"],channel=q["channel"]))
    if not counterexamples:
        return None
    if not params.get("interface") or call["index"]!=params["stage"] or not 1<=call["index"]<=len(call["training_events"]):
        raise ValueError("An adopted counterexample lost the original program step interface")
    return dict(event=event["event_id"],program=call["definition"],publication=call["publication"],
                step=call["index"],interface=params["interface"],use_scope=call["use_scope"],
                training_event=call["training_events"][call["index"]-1],
                queries=sorted(counterexamples,key=lambda r:r["query_ref"]))


def selected_role_positions(frame):
    from tests.bench.v14_numeric_process import components

    groups=[cells for _,cells in components(frame)]
    selected=[]
    for outline in groups:
        x,y=min(a for a,_ in outline),min(b for _,b in outline)
        u,v=max(a for a,_ in outline),max(b for _,b in outline)
        width,height=u-x+1,v-y+1
        if min(width,height)<3:
            continue
        center=(x+u)//2
        band=next((b-y for b in range(y,v+1) if (center,b) not in outline),0)
        if not 0<2*band<min(width,height):
            continue
        if len(outline)!=width*height-(width-2*band)*(height-2*band) or any(
                min(a-x,u-a,b-y,v-b)>=band for a,b in outline):
            continue
        selected.extend([min(a for a,_ in cells),min(b for _,b in cells)] for cells in groups
                        if all(x+band<=a<=u-band and y+band<=b<=v-band for a,b in cells))
    return selected


def original_selected_role(frame, actual):
    return selected_role_positions(frame)==[actual]


def program_guard_truth(atom, facts):
    if atom["kind"]=="template_membership":
        return (atom["template"] in facts["counts"])==atom["present"]
    query=atom["query"]
    kind=query["kind"]
    if kind=="template_membership":
        value=query["template"] in facts["counts"]
    elif kind=="component_count":
        value=facts["counts"].get(query["template"],0)==query["count"]
    elif kind=="adjacent_4":
        value=[query["left"],query["right"]] in facts["adjacent"]
    elif kind=="previous_public_action":
        if facts["previous_action"] is None:
            return None
        value=facts["previous_action"]==query["action"]
    elif kind=="history_cell":
        history=facts.get("history")
        if not history or history["definition"]!=query["definition"]:
            return None
        value=history["value"]==query["value"]
    else:
        raise ValueError("Unverifiable program interface guard")
    return value==atom["present"]


def recorded_interface_inputs(public, event, decision):
    call=decision["program"]
    view=call["interface_read"]
    origin=view["origin"]
    event_id=origin["event"]
    failure=json.loads(read_public_file(public,Path("events")/(event_id+".json"))[0])
    settled=json.loads(read_public_file(public,Path("checks")/(failure["command_ref"]+".json"))[0])["program"]
    revision=settled.get("interface_revision")
    available=origin.get("recovered_at")
    failure_observed=settled["feedback"]=="effect_refuted" and not available
    if revision is None:
        record=read_public_file(public,Path("learning/program-condition-proofs")/(event_id+".json"))[0]
        record=json.loads(record)
        revision=record["revision"]
        if available:
            recovery=json.loads(read_public_file(public,Path("events")/(available+".json"))[0])
            feedback=json.loads(read_public_file(public,Path("checks")/(recovery["command_ref"]+".json"))[0])
            observed=checked_recovered_program_refutations(public,recovery,feedback)
            failure_observed=(event_id in observed and observed[event_id]==record.get("refutation") and
                              failure["sequence"]<recovery["sequence"]<event["sequence"] and
                              observed[event_id]["root"]==record["root"] and available in revision["reads"])
    before=json.loads(read_public_file(public,Path("events")/(event["before_ref"]+".json"))[0])
    observation=public_response(public,before)
    frame=observation["frame"][-1]
    domain=semantic_digest([observation["game_id"],observation["levels_completed"],
                            [len(frame),len(frame[0])],sorted(observation["available_actions"])])
    _,facts=read_public_program_input(public,event["event_id"])
    history=decision.get("state_definition") or {}
    facts["history"]=None
    if (history.get("qualification") in ("observed_public_prefix","witnessed_successor") and
            (not temporal_input_protocol(decision) or facts["previous_action"] is not None and history.get("value"))):
        value=json.dumps(history["value"],ensure_ascii=False,separators=(",",":")).encode()
        facts["history"]=dict(definition=history["definition"],value=hashlib.sha256(value).hexdigest(),
                              reads=history["reads"])
    guards=revision.get("alternatives",[[atom] for atom in revision["conditions"]])
    cell=[]
    for terms in guards:
        values=[program_guard_truth(atom,facts) for atom in terms]
        cell.append("disproven" if False in values else "unknown_truth" if None in values else "proven")
    if (failure["sequence"]>=event["sequence"] or not failure_observed or
            origin!=revision["origin"] or origin["definition"]!=call["definition"] or
            revision["interface"]!=view["interface"] or revision["step"]!=call["index"] or
            revision["version"]!=view["version"] or view["reads"]!=revision["reads"] or
            view["domain"]!=domain or view["cell"]!=cell or view["ready"]!=("proven" in cell)):
        raise ValueError("Program use changed the condition or input domain of its frozen interface")
    return revision,before,observation,facts


def frozen_program_validation_question(call,view,decision,event,*,required=True):
    scope={k:call["definition"] if k=="definition" else view[k]
           for k in ("definition","interface","version","domain","cell")}
    served=(decision.get("task_arbitration") or {}).get("served",())
    for c in decision["question_contracts"]:
        if (c["source"]=="program" and c["question"] in served and
                (c["before_ref"],c["action"])==(event["before_ref"],event["action"]) and
                (c.get("program_validation")==scope or
                 c.get("program_numeric") and c["program_numeric"]==call.get("numeric_step"))):
            return c["question"]
    if required:
        raise ValueError("Program confirmation did not serve its original experimental question")
    return None


def checked_program_interface_confirmation(public,event,decision,check,*,recovery=None):
    from tests.bench.v14_computation_process import digest
    from tests.bench.v14_policy_evidence import macro_port_witness

    call=decision.get("program") or {}
    view=call.get("interface_read") or {}
    settled=check.get("program") or {}
    declared=settled.get("repaired_interface") if recovery is None else recovery["validation"]["proof"]
    if view.get("confirmation_contract")!=1:
        return None
    if call.get("purpose")!="test_program_interface":
        if declared:
            raise ValueError("Ordinary control reused an earlier interface confirmation as new learning")
        return None
    if not declared:
        return None
    revision,before,prior,facts=recorded_interface_inputs(public,event,decision)
    after=public_response(public,event)
    ref=event["event_id"]
    name=event["command_ref"]+".json"
    raw,_=read_public_file(public,Path("decisions")/name)
    command=event["action"]
    params=call["parameter_binding"]
    stage=call["index"]
    bound=settled["confirmed_bindings"]
    dispatch=dict(before=event["before_ref"],event=ref,command=event["command_ref"],action=command,
        decision_sha256=hashlib.sha256(raw).hexdigest(),response=event["response_blob"],
        before_response=before["response_blob"],window="final",phase=len(after["frame"])-1)
    initial=settled.get("local_feedback",settled["feedback"])
    result_ok=(initial in ("advance","completed") if recovery is None else
               settled.get("confirmed_waiting_observation") is True and not settled.get("repaired_interface") and
               initial in ("effect_query_unknown","output_binding_unproved","post_queries_unresolved"))
    if (not view["ready"] or view["qualified"] or view["confirmation"] is not None or
            "unknown_truth" in view["cell"] or ref in call["training_events"] or ref in revision["reads"] or
            ref in revision["failures"] or not public_decision_matches(public, raw, decision) or event["completion"]!="confirmed" or
            not transition_condition_continuous(event,prior,after) or
            not result_ok or
            (bound["before"],bound["event"],bound["interface"],bound["step"])!=(dispatch["before"],ref,view["interface"],stage) or
            (params["interface"],params["stage"])!=(view["interface"],stage)):
        raise ValueError("Program confirmation did not use a fresh receipt for an experimental interface")
    question=frozen_program_validation_question(call,view,decision,event)
    if recovery is not None and recovery["validation"]["question"]!=question:
        raise ValueError("Recovered interface answered a different experimental question")
    pred=json.loads(read_public_file(public,Path("predictions")/name)[0])
    if pred["action"]!=command or not set(view["reads"]) <= set(pred["event_reads"]):
        raise ValueError("Program confirmation changed its frozen action or revision reads")
    shared=[*params.get("shared_inputs",()),*params.get("shared_roles",())]
    for read in shared:
        source=json.loads(read_public_file(public,Path("events")/(read["event"]+".json"))[0])
        root=call["service_question"][2]
        if "recovered_at" in read:
            recovered=read_recovered_program(public,read,event,pred)
            source_root=recovered["invocation"]
            proof=recovered["proof"]
            produced=(proof["step"],proof["definition"],recovered["outputs"].get(read["source_port"]))
        else:
            source_check=json.loads(read_public_file(public,Path("checks")/(source["command_ref"]+".json"))[0])["program"]
            binding=source_check["confirmed_bindings"]
            source_decision=json.loads(read_public_file(public,Path("decisions")/(source["command_ref"]+".json"))[0])["program"]
            source_root=source_decision["service_question"][2] or semantic_digest([call["publication"],call["definition"],read["event"]])
            if binding["event"]!=read["event"]:
                raise ValueError("Shared output refers to another receipt")
            produced=(binding["step"],source_check["definition"],binding["verified_outputs"].get(str(read["source_port"])))
        if (source["sequence"]>=event["sequence"] or root!=source_root or read["step"]!=stage-1 or
                produced!=(read["step"],call["definition"],read["value"]) or
                read["event"] not in pred["event_reads"] or
                not any(d["port"]==read["target_port"] and d["role"]==read["value"] and
                        d["effect"].startswith(read["family"]+"-") for d in params["domains"])):
            raise ValueError("Repaired interface substituted a shared output from its predecessor")
    numeric={p["query"]:p["raw"] for p in (call.get("numeric_step") or {}).get("ports",())}
    claims={c["port"]:c for c in settled["query_judgments"]}
    ports=[]
    outputs={}
    seen=set()
    for domain in params["domains"]:
        port=domain["port"]
        initial_vote=claims[port]
        reported=bound["verified_outputs"].get(str(port))
        q=initial_vote
        already_read=q["result"]=="supported" and q["binding"]=="observed"
        if recovery is not None and not already_read:
            if reported is not None or q["result"]=="refuted":
                raise ValueError("Program recovery rewrote an original output decision")
            q=dict(q,raw_value=q["expected"],result="supported",binding="observed",raw_effect=True)
        else:
            seen.add(str(port))
        witness=macro_port_witness(domain,q,prior["frame"][-1],after["frame"][-1],pred,command,
                                   numeric_scope=numeric.get(q["query"]))
        if (witness is None or q["query"]!=domain["effect"] and not q["query"].endswith("-"+domain["effect"]) or
                q["result"]!="supported" or q["binding"]!="observed" or
                q["query"] not in pred["query_scope"] or pred["predicted_values"].get(q["query"])!=q["expected"] or
                q["raw_value"]!=q["expected"] or q["raw_effect"] is not True or
                (q["event"],q["before"])!=(ref,dispatch["before"]) or str(port) in seen and reported!=witness):
            raise ValueError("Program confirmation lacked an independently observed required output")
        ports.append(dict(port=port,query=q["query"],value=q["raw_value"],output_sha256=digest(witness)))
        outputs[port]=witness
    if (not ports or len(ports)!=len(claims) or len(ports)!=len(settled["query_judgments"]) or
            seen!=set(bound["verified_outputs"]) or recovery is not None and len(seen)==len(ports)):
        raise ValueError("Program confirmation omitted a necessary output")
    expected=dict(event=ref,before=dispatch["before"],definition=call["definition"],publication=call["publication"],
                  step=stage,interface=view["interface"],version=view["version"],domain=view["domain"],cell=view["cell"],
                  dispatch=dispatch,shared=[dict({k:v for k,v in r.items() if k!="value"},value_sha256=digest(r["value"]))
                                            for r in shared],
                  ports=sorted(ports,key=lambda p:p["port"]),input_sha256=digest(facts))
    if recovery is not None:
        expected["recovered_at"]=recovery["observed_at"]
    expected["digest"]=digest(expected)
    if expected!=declared:
        raise ValueError("Program interface certificate changed its original version, receipt or required ports")
    return expected if recovery is None else (expected,outputs)


def recovered_program_substitution(application,outputs,proof):
    bindings=dict(application["inputs"])
    reference=dict(event=proof["event"],kind="step_output",step=proof["step"],
                   recovered_at=proof["recovered_at"],confirmation=proof["digest"])
    for name, spec in application["outputs"].items():
        value=spec["value"]
        if {c[2] for c in outputs[spec["port"]]}!={value}:
            raise ValueError("Recovered scalar binding differed from the original public output")
        bindings[name]=dict(spec,**reference)
    for name, ports in application["output_roles"].items():
        value=outputs[ports[0]]
        if any(outputs[p]!=value for p in ports):
            raise ValueError("Recovered roles differed between required output ports")
        sort="MeasureAfter" if isinstance(value,dict) and "value" in value else "RoleAfter"
        previous=application["inputs"].get(name)
        if previous is not None and (previous["sort"],previous["value"])!=(sort,value):
            raise ValueError("Recovered role contradicted the original binding")
        bindings[name]=dict(reference,sort=sort,value=value,port=ports[0])
    return bindings


def recorded_program_recovery(public,event,row):
    ref=row["original"]
    if row["observed_at"]!=event["event_id"] or ref!=event["before_ref"]:
        raise ValueError("Recovered interface moved to another original receipt or availability event")
    origin=json.loads(read_public_file(public,Path("events")/(ref+".json"))[0])
    previous=public_response(public,origin)
    following=public_response(public,event)
    if (origin["sequence"]>=event["sequence"] or origin["completion"]!="confirmed" or
            event["completion"]!="confirmed" or not transition_condition_continuous(event,previous,following)):
        raise ValueError("Recovered program interface crossed a public boundary")
    name=origin["command_ref"]+".json"
    raw=read_public_file(public,Path("decisions")/name)[0]
    decision=json.loads(raw)
    original=json.loads(read_public_file(public,Path("checks")/name)[0])
    call=decision["program"]
    invocation=call["service_question"][2] or semantic_digest([call["publication"],call["definition"],ref])
    if row["origin"]!=invocation or row["program"]!=call["definition"]:
        raise ValueError("Recovered interface changed its original program invocation")
    return origin,decision,original,previous,hashlib.sha256(raw).hexdigest(),invocation


def checked_recovered_program_refutations(public,event,check):
    from tests.bench.v14_computation_process import digest
    from tests.bench.v14_policy_evidence import macro_control_channels, macro_port_witness

    recovered={}
    for row in (check.get("confirmed_step_recoveries") or {}).get("programs",()):
        claimed=row.get("refutation")
        if claimed is None:
            continue
        old,decision,original,response,decision_hash,_=recorded_program_recovery(public,event,row)
        call,waiting=decision["program"],original["program"]
        ref=old["event_id"]
        if (row["status"],row["reason"])!=("replan","original_result_refuted") or row.get("validation") or (
                ref in recovered or waiting.get("confirmed_waiting_observation") is not True or
                waiting.get("feedback") not in ("effect_query_unknown","output_binding_unproved","post_queries_unresolved") or
                call.get("purpose") not in ("test_program_interface","execute_program")):
            raise ValueError("Recovered program refutation did not resume a unique original waiting step")
        previous=json.loads(read_public_file(public,Path("events")/(old["before_ref"]+".json"))[0])
        before=public_response(public,previous)
        source,target=before["frame"][-1],response["frame"][-1]
        if (not transition_condition_continuous(old,before,response) or
                (len(source),len(source[0]))!=(len(target),len(target[0]))):
            raise ValueError("Recovered counterexample changed its original observation window")
        name=old["command_ref"]+".json"
        pred=json.loads(read_public_file(public,Path("predictions")/name)[0])
        params=call["parameter_binding"]
        stage=call["index"]
        if (pred["action"]!=old["action"] or params["stage"]!=stage or
                not 1<=stage<=len(call["training_events"]) or
                (waiting["confirmed_bindings"]["event"],waiting["confirmed_bindings"]["step"],
                 waiting["confirmed_bindings"]["before"],waiting["confirmed_bindings"]["interface"])!=
                (ref,stage,old["before_ref"],params["interface"])):
            raise ValueError("Recovered counterexample changed the frozen program application")
        domains={p["port"]:p for p in params["domains"]}
        initial={q["port"]:q for q in waiting["query_judgments"]}
        numeric={p["query"]:p["raw"] for p in (call.get("numeric_step") or {}).get("ports",())}
        ports=claimed["ports"]
        if not ports or len(ports)!=len({p["port"] for p in ports}):
            raise ValueError("Recovered refutation repeated or omitted its measured ports")
        for p in ports:
            port=p["port"]
            old_vote=initial[port]
            domain=domains[port]
            q=p["query"]
            if ((old_vote["query"],old_vote["expected"],old_vote["event"],old_vote["before"])!=
                    (q,p["expected"],ref,old["before_ref"]) or
                    (q!=domain["effect"] and not q.endswith("-"+domain["effect"])) or
                    q not in row["unresolved"] or q not in pred["query_scope"] or
                    pred["predicted_values"].get(q)!=p["expected"] or p["value"]==p["expected"] or
                    old_vote["result"]=="supported" and old_vote["binding"]=="observed" or
                    macro_port_witness(domain,dict(binding="observed",result="refuted",raw_value=p["value"]),
                                       source,target,pred,old["action"],numeric_scope=numeric.get(q)) is None):
                raise ValueError("Recovered refutation did not contradict a frozen port on its original receipt")
        adopted=macro_control_channels(expand_public_decision(public, decision),call)&{p["query"] for p in ports}
        queries=sorted((dict(query_ref=q["query_ref"],channel=q["channel"])
                        for q in decision.get("adopted_proofs",()) if q["kind"]=="effect" and
                        q["consumer"]=="program" and q["channel"] in adopted),key=lambda q:q["query_ref"])
        root=dict(event=ref,program=call["definition"],publication=call["publication"],step=stage,
                  interface=params["interface"],use_scope=call["use_scope"],training_event=call["training_events"][stage-1],
                  queries=queries,recovered_at=event["event_id"])
        dispatch=dict(before=old["before_ref"],event=ref,command=old["command_ref"],action=old["action"],
                      decision_sha256=decision_hash,response=old["response_blob"],before_response=previous["response_blob"],
                      window="final",phase=len(response["frame"])-1)
        question=None
        view=call.get("interface_read")
        if queries:
            question=decision["task_arbitration"]["choice"]["question"]
        elif call["purpose"]=="test_program_interface" and view and not view["qualified"]:
            question=frozen_program_validation_question(call,view,decision,old,required=False)
        if not any(r["question"]==question and r["status"]=="pending" and r["source"]=="program" and
                   (r["event"],r["before_ref"],r["action"])==(ref,dispatch["before"],old["action"])
                   for r in (original.get("question_settlement") or {}).get("questions",())):
            question=None
        expected=dict(root=root,dispatch=dispatch,ports=ports,question=question)
        if claimed!=dict(expected,digest=digest(expected)):
            raise ValueError("Recovered program counterexample substituted its original action or phase")
        recovered[ref]=claimed
    return recovered


def checked_program_interface_recoveries(public,event,check):
    """Verify recovered outputs on the original action, with availability at this later receipt."""
    verified={}
    for row in (check.get("confirmed_step_recoveries") or {}).get("programs",()):
        validation=row.get("validation")
        if validation is None:
            continue
        ref=row["original"]
        if ((row["status"],row["reason"]) not in (("settled","original_result_observed"),
                                                       ("replan","current_binding_unresolved")) or row["unresolved"]):
            raise ValueError("Recovered interface did not complete its original waiting step")
        origin,decision,original,_,_,invocation=recorded_program_recovery(public,event,row)
        call=decision["program"]
        result=checked_program_interface_confirmation(public,origin,decision,original,recovery=row)
        if not result:
            raise ValueError("Recovered interface lacks a checked certificate")
        proof,outputs=result
        if proof["digest"] in verified:
            raise ValueError("Recovered interface lacks a unique checked certificate")
        question=validation["question"]
        pending=any(r["question"]==question and r["status"]=="pending" and r["event"]==ref
                    for r in (original.get("question_settlement") or {}).get("questions",()))
        verified[proof["digest"]]=dict(proof=proof,question=question,pending=pending,outputs=outputs,invocation=invocation,
                                     substitution=recovered_program_substitution(call["parameter_binding"],outputs,proof))
    return verified


def read_recovered_program(public,claim,event,pred):
    observed_at=claim["recovered_at"]
    prior=json.loads(read_public_file(public,Path("events")/(observed_at+".json"))[0])
    if (prior["sequence"]>=event["sequence"] or not {claim["event"],observed_at}<=set(pred["event_reads"])):
        raise ValueError("Program used an interface before its recovered observation was available")
    check=json.loads(read_public_file(public,Path("checks")/(prior["command_ref"]+".json"))[0])
    certificate=claim.get("confirmation",claim.get("digest"))
    recovered=checked_program_interface_recoveries(public,prior,check).get(certificate)
    if not recovered or recovered["proof"]["event"]!=claim["event"]:
        raise ValueError("Program substituted its original recovered observation")
    return recovered


def checked_program_interface_use(public,event,decision):
    call=decision.get("program") or {}
    view=call.get("interface_read") or {}
    if view.get("confirmation_contract")!=1:
        return None
    if call.get("purpose")!="execute_program":
        raise ValueError("A program interface experiment was counted as ordinary control")
    revision,_,_,_=recorded_interface_inputs(public,event,decision)
    claim=view["confirmation"]
    if not view["qualified"] or not claim or claim["event"] in revision["failures"] or claim["event"] in call["training_events"]:
        raise ValueError("A program used a revised interface without its held-out confirmation")
    old=json.loads(read_public_file(public,Path("events")/(claim["event"]+".json"))[0])
    pred=json.loads(read_public_file(public,Path("predictions")/(event["command_ref"]+".json"))[0])
    available=view["origin"].get("recovered_at")
    if available and available not in pred["event_reads"]:
        raise ValueError("Program adoption omitted the recovered revision source")
    refs={"event","digest"}
    if "recovered_at" in claim:
        refs.add("recovered_at")
        checked=read_recovered_program(public,claim,event,pred)["proof"]
    else:
        old_name=old["command_ref"]+".json"
        original=json.loads(read_public_file(public,Path("decisions")/old_name)[0])
        feedback=json.loads(read_public_file(public,Path("checks")/old_name)[0])
        checked=checked_program_interface_confirmation(public,old,original,feedback)
    if (not checked or old["sequence"]>=event["sequence"] or claim["event"] not in pred["event_reads"] or
            claim!={k:checked[k] for k in refs} or checked["definition"]!=call["definition"] or
            any(checked[k]!=view[k] for k in ("interface","version","domain","cell"))):
        raise ValueError("Program adoption substituted its version-specific confirmation")
    return checked


def public_program_guards(inputs,positive,negative,legacy):
    if legacy:
        supports=[set(inputs[r]["counts"]) for r in positive]
        refutations=[set(inputs[r]["counts"]) for r in negative]
        yes=set.intersection(*supports)-set.intersection(*refutations)
        no=set.union(*refutations)-set.union(*supports)
        return [dict(kind="template_membership",template=t,present=p) for names,p in ((yes,True),(no,False)) for t in names]
    queries={}
    for facts in inputs.values():
        forms=[dict(kind="template_membership",template=t) for t in facts["counts"]]
        forms.extend(dict(kind="component_count",domain="all-visible-components",template=t,count=n)
                     for t,n in facts["counts"].items())
        forms.extend(dict(kind="adjacent_4",left=a,right=b) for a,b in facts["adjacent"])
        if facts["previous_action"] is not None:
            forms.append(dict(kind="previous_public_action",action=facts["previous_action"]))
        if h:=facts.get("history"):
            forms.append(dict(kind="history_cell",definition=h["definition"],value=h["value"]))
        queries.update({semantic_digest(q):q for q in forms})
    guards=[]
    for query in queries.values():
        for present in (True,False):
            atom=dict(kind="interface_query",query=query,present=present)
            if (all(program_guard_truth(atom,inputs[r]) is True for r in positive) and
                    any(program_guard_truth(atom,inputs[r]) is False for r in negative)):
                guards.append(atom)
    return guards


def checked_program_condition(public,event,decision,check,proof,opening,*,allow_readable_waiting=True):
    required=None if proof["frozen"] else required_program_condition(public,event,decision,check,
        allow_readable_waiting=allow_readable_waiting)
    fit=proof.get("program_condition")
    settled=check.get("program") or {}
    if (required!=opening.get("required_program") or fit!=opening.get("completed_program") or
            required!=settled.get("interface_refutation") or
            required!=(fit or {}).get("root")):
        raise ValueError("Event verdict omitted a required adopted program interface repair")
    if required is None:
        return None
    if settled["feedback"]!="effect_refuted":
        raise ValueError("Program condition lacks its original measured refutation")
    return checked_program_revision(public,event,decision["program"],required,fit)


def checked_program_revision(public,event,call,required,fit,*,refutation=None):
    from tests.bench.v14_construction_process import valid_groups

    ref=required["event"]
    path=Path("learning/program-condition-proofs")/(ref+".json")
    raw,_=read_public_file(public,path)
    record=json.loads(raw)
    if (hashlib.sha256(raw).hexdigest()!=fit["certificate"] or record["root"]!=required or
            record.get("refutation")!=refutation or fit["root"]!=required):
        raise ValueError("Program condition certificate changed its original responsibility")
    revision=record["revision"]
    origin=dict(event=ref,publication=required["publication"],definition=required["program"])
    source_before=event["before_ref"]
    rejected={q["channel"] for q in required["queries"]}
    needed_reads={ref,required["training_event"]}
    if refutation is not None:
        origin["recovered_at"]=required["recovered_at"]
        source_before=refutation["dispatch"]["before"]
        needed_reads.add(origin["recovered_at"])
        rejected.update(p["query"] for p in refutation["ports"])
    needed_reads.add(source_before)
    if (revision["step"]!=required["step"] or
            revision["interface"]!=required["interface"] or revision["version"]!=fit["version"] or
            revision["origin"]!=origin or ref not in revision["failures"] or not needed_reads<=set(revision["reads"]) or
            not rejected<=set(revision["rejected_queries"]) or
            revision["version"]==(call.get("interface_read") or {}).get("version")):
        raise ValueError("Program condition revised another interface or left its used version intact")
    if len(record["branches"])!=1:
        raise ValueError("Program repair lacks a finished finite guard computation")
    branch,=record["branches"]
    base=Path("learning/guard-proofs")/branch["scope"]
    inputs=json.loads(read_public_file(public,base/"input.json")[0])
    result=json.loads(read_public_file(public,base/(branch["proof"]+".json"))[0])
    ids=inputs["events"]
    positive=[ids[i-1] for i in inputs["positive"]]
    negative=[ids[i-1] for i in inputs["negative"]]
    if (inputs["query_scope"]!=dict(required,kind="program_interface_condition") or result["scope"]!=branch["scope"] or
            semantic_digest(result)!=branch["proof"] or result["complete"] is not True or
            result["pending"] or result["deferred"] or result["max_atoms"] is not None or len(set(ids))!=len(ids) or
            required["training_event"] not in positive or set(negative)!=set(revision["failures"]) or
            set(positive)!=set(revision["source_publications"]) or set(inputs["positive"]+inputs["negative"])!=set(range(1,len(ids)+1))):
        raise ValueError("Program condition fitting left executable work or substituted its original input scope")
    readings,source_inputs={},{}
    for source,frozen in zip(ids,inputs["operands"],strict=True):
        observed,actual=read_public_program_input(public,source)
        if observed["sequence"]>event["sequence"] or (
                (source in positive) and observed["sequence"]==event["sequence"]):
            raise ValueError("Program repair used evidence before it was available")
        if isinstance(frozen,list):
            if sorted(frozen)!=sorted(actual["counts"]):
                raise ValueError("Legacy interface templates changed their original pre-frame")
        elif any(frozen[k]!=value for k,value in actual.items()):
            raise ValueError("Program repair input differs from its original public frame")
        elif frozen.get("history"):
            h=frozen["history"]
            if actual["previous_action"] is None or not set(h["reads"])<=set(revision["reads"]):
                raise ValueError("Program guard history lacks its original reads")
            actual["history"]=h
        source_inputs[source]=actual
        readings[source]=[program_guard_truth(a,actual) for a in inputs["atoms"]]
        if source in positive and not all(v is True for v in readings[source]):
            raise ValueError("Program guard is not supported by all its declared source inputs")
    clauses=[[i for i,value in enumerate(readings[source],1) if value is False] for source in negative]
    if inputs["false_literals"]!=clauses:
        raise ValueError("Independent program predicates disagree with the exclusion certificate")
    if [json.loads(literal) for literal in inputs["literals"]]!=inputs["atoms"]:
        raise ValueError("Program guard changed its declared predicate identity")
    candidate_atoms=public_program_guards(source_inputs,positive,negative,
                                          any(isinstance(x,list) for x in inputs["operands"]))
    if set(map(semantic_digest,candidate_atoms))!=set(map(semantic_digest,inputs["atoms"])):
        raise ValueError("Program repair omitted an executable public predicate")
    expected=valid_groups(clauses,len(inputs["atoms"]))
    alternatives={frozenset(semantic_digest(inputs["atoms"][i-1]) for i in group) for group in expected}
    if (set(map(frozenset,result["solutions"]))!=expected or
            {frozenset(semantic_digest(a) for a in terms) for terms in revision["alternatives"]}!=alternatives):
        raise ValueError("Program interface omitted a minimal precondition conjunction")
    current=inputs["operands"][ids.index(ref)]
    cell=[]
    for terms in revision["alternatives"]:
        values=[program_guard_truth(a,current) for a in terms]
        cell.append("disproven" if False in values else "unknown_truth" if None in values else "proven")
    consumer=dict(kind="program_interface_view",version=revision["version"],cell=cell,ready=False,qualified=False)
    if "proven" in cell or fit["consumer"]!=consumer or record["consumer"]!=consumer:
        raise ValueError("Ordinary program interface still permits its measured counterexample")
    return fit


def checked_recovered_program_conditions(public,event,recovered,proof,opening):
    required=[r["root"] for r in recovered.values()]
    fitted=proof.get("recovered_program_conditions",[])
    if (required!=opening.get("required_recovered_programs",[]) or
            fitted!=opening.get("completed_recovered_programs",[]) or [f["root"] for f in fitted]!=required or
            (required and proof["frozen"])):
        raise ValueError("Event fit omitted or repeated a recovered program counterexample")
    for fit in fitted:
        root=fit["root"]
        refutation=recovered[root["event"]]
        before=json.loads(read_public_file(public,Path("decisions")/(refutation["dispatch"]["command"]+".json"))[0])
        checked_program_revision(public,event,before["program"],root,fit,refutation=refutation)
    return fitted


def action_closure_totals(counts):
    # O is still in progress. At a fixed cut it belongs to the non-timeout unfinished denominator.
    n,learned,r,t,f,o = (counts[k] for k in ("N","L","R","T","F","O"))
    if min(n,learned,r,t,f,o) < 0 or n != learned+r+t+f+o:
        raise ValueError("Cognitive closure lost a confirmed ordinary action")
    return dict(N=n,L=learned,R=r,T=t,F=f+o,explicit_failure=f,pending_non_timeout=o,
                qualified=learned+r,all_confirmed_qualified=bool(n) and n==learned+r)


def checked_pending_intervention(public, manifest, root, event, decision, counts, *, recovered=None):
    ref = event["event_id"]
    recorded = manifest["cognitive_progress"]["open"].get(ref)
    digest = read_public_file(public, Path("decisions")/(event["command_ref"]+".json"), digest=True)[0]
    immutable = ("before","response","sequence","dispatch","decision")
    if (not recorded or any(recorded[k] != root[k] for k in immutable) or
            (root["before"],root["response"],root["sequence"],root["decision"]) !=
            (event["before_ref"],event["response_blob"],event["sequence"],digest)):
        raise ValueError("Unfinished intervention lost its original dispatch or response")
    dispatch = json.loads(public_blob(public,root["dispatch"]))
    if (dispatch["event"] != event["before_ref"] or dispatch["changes"]["phase"] != "dispatch" or
            dispatch["build"] != manifest["build"] or not root["stage"]):
        raise ValueError("Unfinished intervention changed its original build or stage")
    checked_independent_dispatch(public,dispatch,decision,digest)
    failure = root.get("failure")
    status = "O" if failure is None else "T" if failure.get("reason")=="required_cognition_deadline" else "F"
    if root["status"] != status or failure is not None and not (failure.get("reason") or failure.get("error")):
        raise ValueError("Unfinished intervention changed its failure or timeout qualification")
    required=[r["root"] for r in (recovered or {}).values()]
    done=[f["root"] for f in root.get("completed_recovered_programs",[])]
    if required!=root.get("required_recovered_programs",[]) or done!=required[:len(done)]:
        raise ValueError("Unfinished intervention lost its recovered program counterexample")
    if status == "T":
        bounded = failure.get("limit_seconds")
        elapsed = failure.get("elapsed_seconds")
        if (failure.get("owner") != "event_fit" or not isinstance(bounded,(int,float)) or bounded <= 0 or
                not isinstance(elapsed,(int,float)) or elapsed < bounded):
            raise ValueError("Pending deadline lacks measured original elapsed time")
    counts["N"] += 1
    counts[status] += 1
    return dict(event=ref,verdict=status,independent=True,remaining=root)


def check_output_observation_gains(check, root, gains, proof=None):
    verified = sorted(gains, key=lambda r: r["scope"])
    if (check.get("output_observation_gains", []) != verified
            or root.get("output_observation_gains", []) != verified
            or proof is not None and proof.get("output_observation_gains", []) != verified):
        raise ValueError("Output observation gain differs from its independently verified receipt and committed consumer")
    return verified


def effect_read_scope(query):
    return dict(context=query["context"], channel=query["channel"], window=query["window"],
                phase=query["phase"], binding=semantic_digest(query["operand"]))


def receipt_effect_reads(event, decision, check, *, grouped=False):
    uses = defaultdict(list)
    for proof in decision.get("adopted_proofs", ()):
        if proof["kind"] == "effect":
            uses[proof["query_ref"]].append(dict(kind="control", question=proof["question"], consumer=proof["consumer"]))
    for contract in decision["question_contracts"]:
        for ref in contract.get("queries", ()):
            uses[ref].append(dict(kind="question", question=contract["question"], consumer=contract["source"]))
    if not uses:
        return []
    declarations = decision.get("effect_declarations", ())
    direct = {q["query_ref"]: q for q in declarations if q["query_ref"] in uses}
    if not direct:
        return []
    statuses = {r["query_ref"]: r["status"] for r in check["effect_query_checks"]}
    keys = ("definition_version", "channel", "context", "port", "phase", "window", "operand",
            "value", "holds", "semantics", "before_ref", "action")
    group_keys = {}
    groups = defaultdict(list)
    usable = {(q["definition_version"], q["channel"]) for q in direct.values()}
    for q in declarations:
        if (q["definition_version"], q["channel"]) not in usable:
            continue
        ref = q["query_ref"]
        group = semantic_digest([q[k] for k in keys])
        group_keys[ref] = group
        if statuses[ref] == "supported":
            groups[group].append(q)
    for members in groups.values():
        members.sort(key=lambda p: p["query_ref"])

    proofs = {}
    def proof(q):
        ref = q["query_ref"]
        if ref not in proofs:
            operands = [{k: dep[k] for k in ("definition", "scope")} for dep in q.get("output_reads", ())]
            proofs[ref] = dict(query=ref, definition=q["definition"], qualification=q["qualification"],
                               status=statuses[ref], operands=operands)
        return proofs[ref]

    def companions(q):
        ref = q["query_ref"]
        return [p for p in groups.get(group_keys.get(ref), ()) if p["query_ref"] != ref]

    def references(q):
        return [q["definition_version"], *q.get("definition_reads", ()), *q.get("reads", ()),
                *(r["definition"] for r in q.get("relation_reads", ()))]

    def watch_keys(witness):
        return [(witness["definition"], witness["qualification"]),
                *((r["definition"], r["scope"]) for r in witness["operands"])]

    def watches(keys):
        return [dict(kind="range", space=["effect-qualification", definition], pattern=[bound])
                for definition, bound in dict.fromkeys(keys)]

    alternatives = decision.get("effect_control_alternatives", ())
    primary = decision.get("effect_control_primary")
    by_ref = {q["query_ref"]: q for q in declarations} if alternatives or primary is not None else direct
    if primary is not None and primary != frozen_effect_primary(decision, by_ref):
        raise ValueError("The frozen control use changed its required effect queries")
    selected_refs = primary["queries"] if primary is not None else (
        sorted(p["query_ref"] for p in decision["adopted_proofs"]) if alternatives else [])
    bases = effect_basis_witnesses(alternatives, by_ref, selected_refs, proof, companions, primary=primary)
    full_basis = list(dict.fromkeys(w["query"] for b in bases for port in b["ports"] for w in port))
    reads = []
    shared = {}
    for ref, q in sorted(direct.items()):
        chosen = proof(q)
        refs = {event["event_id"], event["before_ref"], ref}
        authorized = []
        for use in uses[ref]:
            if use not in authorized:
                authorized.append(use)
        origin = dict(kind="effect_adjudication", event=event["event_id"], before=event["before_ref"],
                      cutoff=event["sequence"], action=event["action"], query=ref, version=q["definition_version"],
                      scope=effect_read_scope(q), uses=authorized, choice=chosen)
        identifier = semantic_digest(["effect-adjudication", event["event_id"], ref])
        group = group_keys[ref]
        members = groups.get(group, ())
        if grouped and ref not in selected_refs and len(members) > 1 and all(u["kind"] == "question" for u in authorized):
            if group not in shared:
                candidates = [proof(p) for p in members]
                shared[group] = dict(id=semantic_digest(["effect-adjudication-support", event["event_id"], candidates[0]["query"]]),
                                     proofs=candidates, refs={r for p in members for r in references(p)},
                                     watch_keys=frozenset(key for p in candidates for key in watch_keys(p)))
            support = shared[group]
            refs.update(support["refs"])
            refs.update(references(q))
            origin.update(equivalent=support["proofs"], support_id=support["id"])
            reads.append(dict(id=identifier, origin=origin, reads=sorted(refs),
                              watches=watches(watch_keys(chosen)), support=support))
            continue
        others = companions(q)
        equivalent = list(map(proof, others))
        alternatives_for_use = full_basis if ref in selected_refs else []
        statements = [q, *others, *(by_ref[r] for r in alternatives_for_use)]
        witnesses = [chosen, *equivalent, *(proof(by_ref[r]) for r in alternatives_for_use)]
        for p in statements:
            refs.update(references(p))
        origin["equivalent"] = equivalent
        if alternatives_for_use:
            origin.update(control_bases=bases, control_lane=selected_refs.index(ref) + 1)
        reads.append(dict(id=identifier, origin=origin, reads=sorted(refs),
                          watches=watches(key for witness in witnesses for key in watch_keys(witness))))
    return reads


def indexed_effect_reference(table,index):
    if type(index) is not int or not 1<=index<=len(table):
        raise ValueError("Effect adjudication has an invalid evidence reference")
    return table[index-1]


def indexed_effect_adjudication_rows(record):
    load=indexed_effect_reference
    for row in record["rows"]:
        origin=row["origin"]
        yield dict(id=row["id"],origin=dict(origin,choice=load(record["proofs"],origin["choice"]),
                    equivalent=[load(record["proofs"],i) for i in origin["equivalent"]]),
                    reads=[load(record["references"],i) for i in row["reads"]],
                    watches=[load(record["watches"],i) for i in row["watches"]])


def checked_grouped_effect_reads(record, expected):
    if (not isinstance(record,dict) or record.get("format")!="grouped-effect-adjudication/v2"
            or not all(isinstance(record.get(k),list) for k in ("rows","references","proofs","watches","groups"))
            or not record["groups"] or len(record["rows"])!=len(expected)):
        return False
    load=indexed_effect_reference
    checked={}
    for stored, wanted in zip(record["rows"],expected,strict=True):
        origin=dict(stored["origin"],choice=load(record["proofs"],stored["origin"]["choice"]))
        wanted_origin=wanted["origin"]
        support=wanted.get("support")
        if support is None:
            if "group" in stored:
                return False
            origin["equivalent"]=[load(record["proofs"],i) for i in origin["equivalent"]]
        else:
            identifier=stored.get("group")
            group=load(record["groups"],identifier)
            if identifier not in checked:
                if [load(record["proofs"],i) for i in group]!=support["proofs"]:
                    return False
                checked[identifier]=support["id"]
            if checked[identifier]!=support["id"]:
                return False
            wanted_origin={k:v for k,v in wanted_origin.items() if k not in ("support_id","equivalent")}
        if (stored["id"]!=wanted["id"] or origin!=wanted_origin
                or [load(record["references"],i) for i in stored["reads"]]!=wanted["reads"]
                or [load(record["watches"],i) for i in stored["watches"]]!=wanted["watches"]):
            return False
    return len(checked)==len(record["groups"])==len(set(checked.values()))


def checked_effect_adjudication_reads(public, event, decision, check, proof, expected=None):
    trace = proof.get("effect_reads")
    encoding = trace.get("format") if trace else None
    if expected is None:
        expected = [] if proof["frozen"] else receipt_effect_reads(
            event, decision, check, grouped=encoding=="grouped-effect-adjudication/v2")
    if expected:
        if not trace or type(trace.get("count")) is not int or trace["count"] != len(expected):
            raise ValueError("Receipt lost an actual effect adjudication read")
        stored=json.loads(public_blob(public,trace["reads"]))
        if encoding is None:
            matches=stored==expected
        elif (encoding=="indexed-effect-adjudication/v1" and isinstance(stored,dict)
                and stored.get("format")==encoding and
                all(isinstance(stored.get(key),list) for key in ("rows","references","proofs","watches"))):
            matches=len(stored["rows"])==len(expected) and all(
                left==right for left,right in zip(indexed_effect_adjudication_rows(stored),expected,strict=True))
        elif encoding=="grouped-effect-adjudication/v2":
            matches=checked_grouped_effect_reads(stored,expected)
        else:
            raise ValueError("Unknown effect adjudication evidence format")
        if not matches:
            raise ValueError("Effect adjudication changed its source, operand or alternative proof")
    elif trace is not None:
        raise ValueError("Receipt claims unused effect adjudication reads")


def checked_effect_read_impacts(event, decision, check, earlier_reads, read_check):
    reports = check.get("effect_read_impacts", [])
    if not reports:
        return
    declarations = {q["query_ref"]: q for q in decision.get("effect_declarations", ())}
    measured = set()
    for row in check["effect_query_checks"]:
        if row["status"] not in ("supported", "refuted"):
            continue
        measured.add((row["definition"], row["qualification"]))
        q = declarations[row["query_ref"]]
        if row["status"] == "refuted" and row.get("typed_observation") and q["semantics"] == "sufficient":
            operands = q.get("output_reads")
            if operands:
                measured.add((operands[0]["definition"], operands[0]["scope"]))
    sources = [r["source"] for r in reports]
    if sources != sorted(set(sources)):
        raise ValueError("A change reported the same effect dependency more than once")
    for row in reports:
        original = earlier_reads.get(row["source"])
        if original is None:
            raise ValueError("An effect impact named an unread source")
        origin = original["origin"]
        expected = dict(id=semantic_digest(["effect-impact", event["event_id"], row["source"]]),
                        kind="effect_impact", event=event["event_id"], cutoff=event["sequence"],
                        source_event=origin["event"], query=origin["query"], version=origin["version"], scope=origin["scope"])
        if any(row[k] != value for k, value in expected.items()):
            raise ValueError("An effect impact changed the original consumer or scope")
        causes = row["causes"]
        if not causes or len({semantic_digest(c) for c in causes}) != len(causes) or any(
                dict(kind=c["kind"], space=c["space"], pattern=c["values"]) not in original["watches"]
                or (c["space"][1], c["values"][0]) not in measured for c in causes):
            raise ValueError("An effect impact has no changed qualification at the watched binding")
        survivor = row["survivor"]
        if row["status"] == "recheck" and survivor is None:
            continue
        if row["status"] != "preserved" or not survivor:
            raise ValueError("An effect impact has no surviving proof or pending reread")
        witness = next((r for r in [origin["choice"], *origin["equivalent"]] if r["query"] == survivor["query"]), None)
        if witness is None:
            raise ValueError("An effect impact substituted a proof from another use")
        supported_at = survivor["event"]
        if supported_at is None:
            valid = witness["status"] == "supported"
        else:
            support = check if supported_at == event["event_id"] else read_check(supported_at)
            valid = support is not None and any(
                (r["definition"], r["qualification"], r["status"]) ==
                (witness["definition"], witness["qualification"], "supported") for r in support["effect_query_checks"])
        if not valid:
            raise ValueError("A preserved effect impact has no supporting receipt for its proof")


class EffectGroupObservations:
    def __init__(self, shared, choice):
        self.shared = shared
        self.choice = choice

    def __contains__(self, query):
        return query == self.choice or query in self.shared


def changed_joint_source(previous, current):
    if previous is None:
        return False
    if previous.get("joint", False) != current.get("joint", False):
        return True
    if not current.get("joint"):
        return False
    old, new = active_effect_control(previous), active_effect_control(current)
    return old is not None and new is not None and old["event"] != new["event"]


class EffectDependencyAudit:
    """Reconstruct affected uses and associate later adoption on the same binding."""

    def __init__(self, *, track_choices=False, same_receipt=False, alternative_controls=False, primary_controls=False,
                 complete_choices=False, preserve_alternative_joint_ports=False, link_recomputations=False,
                 joint_control_receipt=False, include_planned_control=False, match_adopted_choices=False,
                 track_joint=False):
        self.readers = {}
        self.watches = defaultdict(set)
        self.feedback = {}
        self.measured = {}
        self.pending = set()
        self.shared_readers = {}
        self.pending_shared = set()
        self.awaiting_adoption = defaultdict(list)
        self.adoptions = []
        self.checked_impacts = 0
        self.unverified_impacts = []
        self.track_choices = track_choices
        self.awaiting_choices = {}
        self.choices = []
        self.reader_predictions = {}
        self.same_receipt = same_receipt
        self.same_receipt_impacts = []
        self.alternative_controls = alternative_controls
        self.primary_controls = primary_controls
        self.complete_choices = complete_choices
        self.match_adopted_choices = match_adopted_choices
        self.preserve_alternative_joint_ports = preserve_alternative_joint_ports
        self.include_planned_control = include_planned_control
        self.known_recomputations = {} if link_recomputations else None
        self.joint_control_receipt = joint_control_receipt
        self.track_joint = track_joint
        self.joint_rechecks = []

    @staticmethod
    def query_key(query):
        return query["definition"], query["qualification"]

    @staticmethod
    def use_key(action, scope):
        return semantic_digest([action, scope])

    @staticmethod
    def watch_keys(read):
        return {(w["space"][1], w["pattern"][0]) for w in read["watches"]}

    def watched_query(self, query, current=()):
        keys = [self.query_key(query), *((r["definition"], r["scope"]) for r in query.get("output_reads", ()))]
        return any(key in self.watches or key in current for key in keys)

    def record(self, key, evidence, verified, changes):
        previous = self.feedback.get(key)
        readers = self.watches.get(key)
        if readers and previous != evidence and (
                previous is None or previous["status"] != evidence["status"] or evidence["status"] == "refuted"
                or (previous.get("control_validation") is None) != (evidence.get("control_validation") is None)
                or self.track_joint and changed_joint_source(previous, evidence)
                or not readers.isdisjoint(self.pending) or not readers.isdisjoint(self.pending_shared)):
            changes[key] = verified and (previous is None or self.measured[key]) and changes.get(key, True)
        self.feedback[key] = evidence
        self.measured[key] = verified

    def settle(self, event, queries, rows, verified, groups):
        ref, sequence = event["event_id"], event["sequence"]
        composed = {q["definition_version"] for q in queries.values()
                    if isinstance(q.get("expression"),dict) and q["expression"].get("joint_output")}
        joint_validations = (joint_control_receipt_queries(queries.values(), rows, ref, groups)
                             if self.joint_control_receipt and composed else ())
        changes = {}
        for row in rows:
            q = queries[row["query_ref"]]
            if row["event"] != ref or any(row[k] != q[k] for k in ("definition", "qualification", "channel", "context", "phase", "window")):
                raise ValueError("Effect update differs from its frozen query and receipt")
            status = row["status"]
            if status not in ("supported", "refuted"):
                continue
            match = row["raw_value"] == q["value"]
            if (row["observable"] is not True or row["raw_value"] is None or q["value"] is None
                    or type(q["holds"]) is not bool or row["raw_effect"] is not match
                    or status != ("supported" if match == q["holds"] else "refuted")):
                raise ValueError("Effect feedback contradicts its measured port")
            evidence = dict(status=status, event=ref)
            confirmed = verified.get(q["query_ref"]) == status
            operands = q.get("output_reads", ())
            if operands:
                evidence["sequence"] = sequence
                if q["holds"] is True:
                    head = operands[0]
                    original = dict(interface=head["definition"], operand=q["operand"], value=row["raw_value"],
                                    model=q["open_owner"], port=q["port"], query=q["query_ref"], status=status)
                    if row.get("typed_observation") != original:
                        raise ValueError("Typed effect update lost its original bound output")
                    if status == "refuted" and q["semantics"] == "sufficient":
                        key = head["definition"], head["scope"]
                        previous = self.feedback.get(key)
                        if previous is None or (previous["sequence"], previous["query"]) < (sequence, q["query_ref"]):
                            self.record(key, dict(evidence, query=q["query_ref"]), confirmed, changes)
            joint = q["definition_version"] in composed
            if joint and status == "supported":
                if row["joint_status"] != "established" or q["guard"] != "proven" or q["holds"] is not True:
                    continue
                evidence["joint"] = True
            key = self.query_key(q)
            if origin := q.get("qualification_origin"):
                previous = self.feedback.get(key) or {}
                validation = previous.get("control_validation") if status == "supported" else None
                training = q["reads"][:origin["read_count"]]
                if self.joint_control_receipt and joint:
                    eligible = q["query_ref"] in joint_validations
                else:
                    eligible = (status == "supported" and q["holds"] is True and (row["independent"] or joint)
                                and outside_confirmation_sources(groups, ref, training))
                if eligible:
                    validation = dict(event=ref, query=q["query_ref"], sequence=sequence, group=source_group(groups, ref))
                    distinctions = checked_parent_comparison(q,row,q.get("parent_predictions",()),row["raw_value"],groups,training)
                    if distinctions:
                        validation["parent_distinctions"] = distinctions
                evidence["control_validation"] = validation
            self.record(key, evidence, confirmed, changes)
        return changes

    def surviving_proof(self, witness, observed, *, control):
        key = self.query_key(witness)
        latest = self.feedback.get(key)
        status = witness["status"] if latest is None else latest["status"]
        verified = (witness["query"] in observed) if latest is None else self.measured[key]
        if status != "supported":
            return None, verified or (latest is None and status in ("unknown", "inapplicable"))
        support = active_effect_control(latest)
        qualified_control = control and witness["operands"] and (latest is None or "control_validation" in latest)
        if qualified_control and support is None:
            return None, verified
        for operand in witness["operands"]:
            parent = operand["definition"], operand["scope"]
            rejection = self.feedback.get(parent)
            if rejection is not None:
                verified &= self.measured[parent]
                if support is None or (support["event"] != rejection["event"] and
                                       support.get("sequence", 0) < rejection["sequence"]):
                    return None, verified
        source = support if qualified_control else latest
        return dict(query=witness["query"], event=None if source is None else source["event"]), verified

    def later_adoptions(self, event, decision, queries, verified):
        adopted = [p for p in decision.get("adopted_proofs", ()) if p["kind"] == "effect"]
        adopted_joint = set()
        if self.preserve_alternative_joint_ports and (current := decision.get("effect_control_primary")):
            adopted_joint = {semantic_digest(effect_read_scope(queries[current["queries"][i - 1]]))
                             for i in current["joint_ports"]}
        for proof in adopted:
            q = queries[proof["query_ref"]]
            state = self.feedback.get(self.query_key(q))
            if state is not None and state["status"] == "refuted":
                raise ValueError("Later control adopted a refuted effect scope")
            key = self.use_key(event["action"], effect_read_scope(q))
            pending = []
            use = [queries[p["query_ref"]] for p in adopted
                   if (p["question"], p["consumer"]) == (proof["question"], proof["consumer"])]
            for impact in self.awaiting_adoption.pop(key, ()):
                origin, _ = self.readers[impact["source"]]
                primary = (origin.get("control_bases") or [None])[0]
                if primary and "joint_ports" in primary:
                    refs = [port[0]["query"] for port in primary["ports"]]
                    expected_scopes = [semantic_digest(self.readers[semantic_digest(
                        ["effect-adjudication", origin["event"], ref])][0]["scope"]) for ref in refs]
                    if ({semantic_digest(effect_read_scope(declared)) for declared in use} != set(expected_scopes)
                            or self.preserve_alternative_joint_ports and any(
                                expected_scopes[i - 1] not in adopted_joint for i in primary["joint_ports"])):
                        pending.append(impact)
                        continue
                survivor = impact["survivor"]
                used_survivor = None
                if survivor is not None:
                    if basis := survivor.get("basis"):
                        witnesses = {w["query"]: w for group in origin["control_bases"] for port in group["ports"] for w in port}
                        expected = {self.query_key(witnesses[ref]) for ref in basis["queries"]}
                        used = {self.query_key(declared) for declared in use}
                        used_survivor = self.query_key(q) == self.query_key(witnesses[survivor["query"]]) and used == expected
                    else:
                        reader = next(w for w in (origin["choice"], *origin["equivalent"]) if w["query"] == survivor["query"])
                        used_survivor = self.query_key(q) == self.query_key(reader)
                self.adoptions.append(dict(impact=impact["id"], counterexample=impact["event"],
                    earlier_query=impact["query"], survivor=survivor, uses_surviving_proof=used_survivor,
                    event=event["event_id"], action=event["action"], query=q["query_ref"],
                    definition=q["definition"], qualification=q["qualification"], version=q["definition_version"],
                    outcome=verified.get(q["query_ref"]), validation=proof.get("control_validation")))
            if pending:
                self.awaiting_adoption[key].extend(pending)

    def checked_choice_query(self, q, origin, event, prior):
        ref = semantic_digest(dict(definition_version=q["definition_version"],
            obligation=dict(definition=q["definition"], port=q["port"]), binding=q["operand"],
            before_ref=event["before_ref"], action=origin["action"], context=origin["scope"]["context"],
            window=q["window"], phase=q["phase"]))
        if (q["query_ref"] != ref or q["before_ref"] != event["before_ref"] or q["action"] != origin["action"]
                or effect_read_scope(q) != origin["scope"]):
            raise ValueError("Effect choice recheck changed its bound query")
        if q["holds"] is not True:
            return
        if q["guard"] != "proven":
            raise ValueError("Effect choice recheck has no proven before-action guard")
        cache = {"previous_action": prior["action_input"]["id"]}
        check_open_effect_value(q, prior["frame"][-1], cache, numeric_scope=q.get("candidate_numeric"))
        if q.get("output_reads") and q["output_reads"] != typed_output_read_scopes(q, prior, cache):
            raise ValueError("Effect choice recheck changed its original operand dependencies")

    def checked_choice_original(self, original, origin, event, prior):
        if original is None:
            return
        self.checked_choice_query(original, origin, event, prior)
        if self.query_key(original) != self.query_key(origin["choice"]):
            raise ValueError("Effect choice recheck substituted the original proof")

    def checked_choice_basis(self, basis, origin, observed, event, prior):
        self.checked_choice_query(basis, origin, event, prior)
        witness = dict(query=basis["query_ref"], definition=basis["definition"],
                       qualification=basis["qualification"], operands=basis.get("output_reads", ()), status="supported")
        live, verified = self.surviving_proof(witness, observed, control=True)
        validation = active_effect_control(self.feedback.get(self.query_key(basis)))
        if (basis["holds"] is not True or live is None or (basis.get("qualification_origin")
                and basis.get("control_validation") != validation)):
            raise ValueError("Effect choice recheck relies on a withdrawn proof")
        return verified

    def original_effect_use(self, origin):
        return [self.readers[semantic_digest(["effect-adjudication", origin["event"], port[0]["query"]])]
                for port in origin["control_bases"][0]["ports"]]

    @staticmethod
    def choice_joint_ports(origin):
        original = origin["control_bases"][0]
        return {i - 1 for i in original.get("joint_ports",
                range(1, len(original["ports"]) + 1) if original["joint"] else ())}

    def choice_recomputation(self, origin, event):
        if self.known_recomputations is None:
            return None
        row = self.known_recomputations.get((origin["event"], origin["query"]))
        feedback = self.feedback.get(self.query_key(origin["choice"]), {})
        scope = {k: v for k, v in origin["scope"].items() if k != "context"}
        if (row is None or feedback.get("status") != "refuted" or row["cutoff"] >= event["sequence"]
                or row["status"] not in ("inapplicable", "absent") or row["scope"] != scope
                or row["before"] != origin["before"] or row["action"] != origin["action"]):
            return None
        return {k: row[k] for k in ("id", "event", "version", "status")}

    def checked_choice_group_basis(self, basis, required, origin, event, prior, groups):
        if len({q["definition_version"] for q in basis}) != 1:
            raise ValueError("Effect choice recheck combined different control versions")
        verified = all([self.checked_choice_basis(q, before, observed, event, prior)
                        for q, (before, observed) in zip(basis, required, strict=True)])
        joint = self.choice_joint_ports(origin)
        joint.update(i for i, q in enumerate(basis) if joint_effect_proof(q))
        events = set()
        for i, q in enumerate(basis):
            if q.get("qualification_origin") and alternate_validation(q, self.feedback, groups) is None:
                raise ValueError("Effect choice basis lacks a source-outside confirmation")
            if i in joint:
                row = self.feedback.get(self.query_key(q), {})
                support = active_effect_control(row)
                if (not joint_effect_proof(q) or not row.get("joint") or support is None
                        or q.get("control_validation") != support):
                    raise ValueError("Effect choice recheck lost a necessary joint output")
                events.add(support["event"])
        if len(events) > 1:
            raise ValueError("Effect choice recheck lacks one joint confirmation")
        return verified

    @staticmethod
    def checked_choice_roles(queries, frame):
        for q in queries:
            if q is None or q["channel"].split("-", 1)[0] not in ("translation", "selection", "pigment"):
                continue
            if not all(0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == color
                       for x, y, color in q["operand"]):
                raise ValueError("Effect choice use did not read its original public roles")

    def checked_choice_use(self, use, impacts, origin, event, prior, groups, event_reads):
        required = self.original_effect_use(origin)
        if (not isinstance(use, dict) or use.get("impacts") != impacts
                or use.get("required") != [o["query"] for o, _ in required]):
            raise ValueError("Effect choice recheck changed the complete original use")
        originals, basis = use["original"], use["basis"]
        if len(originals) != len(required) or basis is not None and len(basis) != len(required):
            raise ValueError("Effect choice recheck omitted a necessary output")
        revisions = [self.choice_recomputation(before, event) for before, _ in required]
        sources = {r["event"] for r in revisions if r is not None}
        if use.get("recomputations") != (revisions if sources else None) or not sources <= event_reads:
            raise ValueError("Effect choice lost its verified original recomputation")
        for q, (before, _) in zip(originals, required, strict=True):
            self.checked_choice_original(q, before, event, prior)
        verified = (None if basis is None else
                    self.checked_choice_group_basis(basis, required, origin, event, prior, groups))
        self.checked_choice_roles([*originals, *(basis or ())], prior["frame"][-1])
        ready = bool(sources) or basis is not None or all(q is not None and q["holds"] is True for q in originals)
        return ready, originals, basis, verified

    def checked_choice_adoption(self, row, origin, observed, selected, event, prior, groups, event_reads, frozen_values):
        whole = "use" in row
        required = self.original_effect_use(origin) if whole else [(origin, observed)]
        basis = []
        if row["action"] == event["action"] and (not whole or len(selected) == len(required)):
            matches = [[q for q in selected if effect_read_scope(q) == reader["scope"]] for reader, _ in required]
            if all(len(port) == 1 for port in matches):
                basis = [port[0] for port in matches]
                if whole and (len({q["definition_version"] for q in basis}) != 1
                              or any(not joint_effect_proof(basis[i]) for i in self.choice_joint_ports(origin))):
                    basis = []
        refs = [q["query_ref"] for q in basis]
        if row.get("adopted_queries") != (refs or None):
            raise ValueError("Effect choice recheck changed the actually adopted outputs")
        if not basis:
            return None
        for q in basis:
            validation = q.get("control_validation")
            if validation is not None and validation["event"] not in event_reads:
                raise ValueError("Adopted effect choice lost its original confirmation read")
        basis = [dict(q, candidate_numeric=frozen_values.get("numeric-scope-" + q["numeric_scope"]))
                 if q.get("numeric_scope") else q for q in basis]
        verified = (self.checked_choice_group_basis(basis, required, origin, event, prior, groups) if whole else
                    self.checked_choice_basis(basis[0], origin, observed, event, prior))
        self.checked_choice_roles(basis, prior["frame"][-1])
        return dict(queries=refs, verified=verified)

    def recheck_choices(self, event, decision, check, queries, prior, history, groups=None, *, event_reads=(),
                        frozen_values=None):
        from tests.bench.check_real_public import frozen_public_experiment
        from tests.bench.v14_program_process import public_context

        inputs = decision.get("effect_choice_context")
        if not isinstance(inputs, dict):
            raise ValueError("Pending effect choice lost its original before-state context")
        tail = inputs["history"]
        state = decision.get("state_definition") or {}
        cell = ([state["definition"], state["value"]]
                if state.get("qualification") in ("observed_public_prefix", "witnessed_successor") else None)
        context = semantic_digest([inputs["scene"], tail, inputs["cell"]])
        if (inputs["scene"] != public_context(prior) or not tail or history[-len(tail):] != tail
                or cell != inputs["cell"]):
            raise ValueError("Effect choice context differs from the original before state")
        candidates = {semantic_digest(p["action"]): p for p in decision["candidates"]}
        expected = {}
        for identity, impact in self.awaiting_choices.items():
            if impact["scope"]["context"] != context:
                continue
            command = self.readers[impact["source"]][0]["action"]
            if semantic_digest(command) in candidates:
                expected[identity] = impact
            elif command["id"] != 6 and command["id"] in prior["available_actions"]:
                raise ValueError("Effect choice recheck lost a legal ranked command")
        rows = decision.get("effect_choice_rechecks", ())
        classes = defaultdict(list)
        for identity, impact in sorted(expected.items()):
            origin, _ = self.readers[impact["source"]]
            bases = origin.get("control_bases", ())
            group = (("use", origin["event"]) if self.complete_choices and bases and len(bases[0]["ports"]) > 1
                     else ("port", identity))
            classes[group].append(identity)
        ordered = sorted(classes.items(), key=lambda item: item[1][0])
        if [row["impact"] for row in rows] != [ids[0] for _, ids in ordered]:
            raise ValueError("Effect choice rechecks omitted an affected candidate")
        if not rows:
            return
        winner = frozen_public_experiment(decision, event, prior, check, exploration_only=False)
        if winner is None:
            raise ValueError("Effect choice recheck lacks the actual frozen winner")
        active = decision["adopted_proofs"]
        event_reads = set(event_reads)
        selected = ()
        if self.match_adopted_choices and all(
                p["kind"] == "effect" and (p["consumer"], p["question"]) == (winner["source"], winner["question"])
                and p["action"] == event["action"] for p in active):
            selected = [dict(queries[p["query_ref"]], control_validation=p.get("control_validation")) for p in active]
        groups = groups or {}
        completed = {}
        for ((kind, _), ids), row in zip(ordered, rows, strict=True):
            origin, observed = self.readers[expected[ids[0]]["source"]]
            action = origin["action"]
            if (row["action"] != action or action["id"] not in prior["available_actions"]
                    or (action["id"] == 6 and any(type(action.get(k)) is not int or not 0 <= action[k] < 64
                                                  for k in ("x", "y")))):
                raise ValueError("Effect choice recheck changed the legal candidate command")
            adoption = (self.checked_choice_adoption(row, origin, observed, selected, event, prior,
                                                     groups, event_reads, frozen_values or {})
                        if self.match_adopted_choices else None)
            if kind == "use":
                use = row.get("use")
                if "recomputation" in row:
                    raise ValueError("Effect choice replaced its joint recomputations with one port")
                ready, originals, basis, verified = self.checked_choice_use(use, ids, origin, event, prior, groups, event_reads)
                if ready or adoption is not None:
                    revisions = use.get("recomputations", [None] * len(originals))
                    for identity in ids:
                        reader, _ = self.readers[expected[identity]["source"]]
                        lane = reader["control_lane"] - 1
                        completed[identity] = (originals[lane], None if basis is None else basis[lane],
                                               verified, use, revisions[lane], adoption)
                continue
            if "use" in row:
                raise ValueError("Unexpected complete effect choice recheck")
            original, basis = row["original"], row["basis"]
            self.checked_choice_original(original, origin, event, prior)
            revision = self.choice_recomputation(origin, event)
            if row.get("recomputation") != revision or revision is not None and revision["event"] not in event_reads:
                raise ValueError("Effect choice lost its verified original recomputation")
            if (adoption is not None or revision is not None or basis is not None
                    or original is not None and original["holds"] is True):
                verified = None if basis is None else self.checked_choice_basis(basis, origin, observed, event, prior)
                completed[ids[0]] = original, basis, verified, None, revision, adoption
        for identity, (original, basis, basis_verified, use, revision, adoption) in sorted(completed.items()):
            impact = expected[identity]
            origin, observed = self.readers[impact["source"]]
            action = origin["action"]
            blockers = []
            if "control_bases" in origin:
                original_use = dict(origin, control_bases=origin["control_bases"][:1])
                survivor, _ = surviving_effect_basis(original_use, self.feedback,
                                                       lambda w: self.surviving_proof(w, observed, control=True))
            else:
                survivor, _ = self.surviving_proof(origin["choice"], observed, control=True)
            if survivor is None:
                for cause in impact["causes"]:
                    key = cause["space"][1], cause["values"][0]
                    state = self.feedback.get(key)
                    if state is not None and state["status"] == "refuted" and self.measured[key]:
                        blockers.append(dict(definition=key[0], scope=key[1], event=state["event"]))
            prior_prediction = self.reader_predictions[impact["source"]]
            actual_predictions = []
            adopted_use = defaultdict(set)
            for p in active:
                if use is not None and action == event["action"] and p["kind"] == "effect":
                    adopted_use[(p["question"], p["consumer"])].add(p["query_ref"])
            complete_basis = None if use is None or use["basis"] is None else [q["query_ref"] for q in use["basis"]]
            if action == event["action"]:
                for proof in active:
                    if proof["kind"] != "effect":
                        continue
                    q = queries[proof["query_ref"]]
                    if effect_read_scope(q) != origin["scope"]:
                        continue
                    uses_basis = basis is not None and self.query_key(q) == self.query_key(basis)
                    if use is not None:
                        uses_basis = complete_basis is not None and set(complete_basis) == adopted_use[(proof["question"], proof["consumer"])]
                    actual_predictions.append(dict(query=q["query_ref"], version=q["definition_version"],
                        changed_output=tuple(q[k] for k in ("value","holds")) != prior_prediction,
                        uses_candidate_basis=uses_basis))
                    if self.match_adopted_choices:
                        actual_predictions[-1]["uses_adopted_basis"] = adoption is not None and q["query_ref"] in adoption["queries"]
            whole = {} if use is None else dict(required_queries=use["required"],
                rechecked_queries=[None if q is None else q["query_ref"] for q in use["original"]],
                complete_basis=complete_basis)
            if use is not None and use.get("recomputations"):
                whole["recomputations"] = use["recomputations"]
            if revision is not None:
                whole["original_recomputation"] = revision
            if self.match_adopted_choices:
                whole["adopted_basis"] = adoption
            trigger = "joint_recheck" if impact.get("joint_recheck") else "counterexample"
            self.choices.append(dict(impact=impact["id"], **{trigger: impact["event"]}, event=event["event_id"],
                before=event["before_ref"], candidate=action, rank=candidates[semantic_digest(action)]["rank"],
                original=None if original is None else original["query_ref"],
                surviving_basis=None if basis is None else basis["query_ref"], basis_verified=basis_verified, blockers=blockers,
                actual=event["action"], source=winner["source"], question=winner["question"],
                changed_action=action != event["action"],
                comparable_adoptions=actual_predictions,
                adopted=[dict(query=p["query_ref"], version=p["definition_version"]) for p in active], **whole))
            del self.awaiting_choices[impact["id"]]

    def check(self, event, decision, check, reads, verified, groups, *, prior=None, history=None, event_reads=(),
              independent_dispatch=False, frozen_values=None):
        declarations = decision.get("effect_declarations", ())
        rows = check["effect_query_checks"]
        queries = {q["query_ref"]: q for q in declarations}
        if len(queries) != len(declarations) or sorted(queries) != sorted(r["query_ref"] for r in rows):
            raise ValueError("An effect dependency lost its original query settlement")
        alternatives = (frozen_effect_alternatives(decision, queries, self.feedback, groups,
                                                   preserve_joint_ports=self.preserve_alternative_joint_ports,
                                                   include_planned_control=self.include_planned_control)
                        if self.alternative_controls else [])
        if decision.get("effect_control_alternatives", []) != alternatives:
            raise ValueError("Frozen alternative control proofs differ from the available complete proofs")
        primary = frozen_effect_primary(decision, queries) if self.primary_controls else None
        if decision.get("effect_control_primary") != primary:
            raise ValueError("The frozen control use changed its required effect queries")
        has_rechecks = any(k in decision for k in ("effect_choice_context", "effect_choice_rechecks"))
        if independent_dispatch and has_rechecks:
            raise ValueError("Independent dispatch read a pending effect choice")
        if self.track_choices and not independent_dispatch and (self.awaiting_choices or has_rechecks):
            self.recheck_choices(event, decision, check, queries, prior, history, groups, event_reads=event_reads,
                                 frozen_values=frozen_values)
        self.later_adoptions(event, decision, queries, verified)
        changes = self.settle(event, queries, rows, verified, groups)
        affected = defaultdict(list)
        for key in sorted(changes):
            for reader_id in self.watches[key]:
                affected[reader_id].append(key)
        sources = set(affected).difference(self.shared_readers)
        for shared_id in affected.keys() & self.shared_readers.keys():
            sources.update(self.shared_readers[shared_id])
        new_failures = set()
        shared_observed = {}
        for read in reads:
            origin = read["origin"]
            source = read["id"]
            control = any(use["kind"] == "control" for use in origin["uses"])
            keys = self.watch_keys(read)
            support = read.get("support")
            if support is None:
                witnesses = [origin["choice"], *origin["equivalent"],
                             *(w for b in origin.get("control_bases", ()) for port in b["ports"] for w in port)]
                observed = {row["query"] for row in witnesses if verified.get(row["query"]) == row["status"]}
            else:
                shared_id = support["id"]
                if shared_id not in shared_observed:
                    shared_observed[shared_id] = {row["query"] for row in support["proofs"]
                                                  if verified.get(row["query"]) == row["status"]}
                if shared_id not in self.shared_readers:
                    self.shared_readers[shared_id] = set()
                    for key in support["watch_keys"]:
                        self.watches[key].add(shared_id)
                self.shared_readers[shared_id].add(source)
                choice = origin["choice"]
                own = choice["query"] if verified.get(choice["query"]) == choice["status"] else None
                observed = EffectGroupObservations(shared_observed[shared_id], own)
                keys.difference_update(support["watch_keys"])
            self.readers[source] = origin, observed
            if self.track_choices and control:
                self.reader_predictions[source] = tuple(queries[origin["query"]][k] for k in ("value","holds"))
            for key in keys:
                self.watches[key].add(source)
            if self.same_receipt and control:
                causes = sorted(key for key in keys if self.feedback.get(key, {}).get("status") == "refuted"
                                and self.feedback[key]["event"] == event["event_id"])
                if causes:
                    affected[source] = causes
                    sources.add(source)
                    new_failures.add(source)
        expected, verified_refutations = [], []
        settled_shared = set()
        shared_survivors = {}
        for source in sorted(sources):
            origin, observed = self.readers[source]
            shared_id = origin.get("support_id")
            own = affected.get(source, ())
            common = affected.get(shared_id, ())
            causes = sorted(set(own).union(common)) if own and common else own or common
            control = any(use["kind"] == "control" for use in origin["uses"])
            verified_causes = self.measured if source in new_failures else changes
            proved = all(verified_causes[key] for key in causes)
            if "control_bases" in origin:
                survivor, verified_witness = surviving_effect_basis(
                    origin, self.feedback, lambda w: self.surviving_proof(w, observed, control=True))
                proved &= verified_witness
            else:
                survivor, verified_witness = self.surviving_proof(origin["choice"], observed, control=control)
                proved &= verified_witness
                if survivor is None:
                    if shared_id is None or shared_id not in shared_survivors:
                        found = None
                        verified_group = True
                        for witness in origin["equivalent"]:
                            found, witness_read = self.surviving_proof(witness, observed, control=control)
                            verified_group &= witness_read
                            if found is not None:
                                break
                        if shared_id is not None:
                            shared_survivors[shared_id] = found, verified_group
                    else:
                        found, verified_group = shared_survivors[shared_id]
                    survivor = found
                    proved &= verified_group
            status = "recheck" if survivor is None else "preserved"
            if survivor is None:
                self.pending.add(source)
            else:
                self.pending.discard(source)
            if shared_id is not None:
                settled_shared.add(shared_id)
            impact = dict(id=semantic_digest(["effect-impact", event["event_id"], source]), kind="effect_impact",
                event=event["event_id"], cutoff=event["sequence"], source=source, source_event=origin["event"],
                query=origin["query"], version=origin["version"], scope=origin["scope"], status=status,
                survivor=survivor, causes=[dict(kind="range", space=["effect-qualification", name], values=[scope])
                                           for name,scope in causes])
            expected.append(impact)
            if source in new_failures:
                self.same_receipt_impacts.append(impact["id"])
            self.checked_impacts += proved
            if not proved:
                self.unverified_impacts.append(impact["id"])
            if any(self.feedback[key]["status"] == "refuted" for key in causes):
                self.awaiting_adoption[self.use_key(origin["action"], origin["scope"])].append(impact)
                if self.track_choices and control:
                    self.awaiting_choices[impact["id"]] = impact
                if proved and control:
                    verified_refutations.append(impact)
            elif self.track_joint and control and survivor is None and any(
                    b["joint"] for b in origin.get("control_bases", ())):
                impact["joint_recheck"] = True
                self.joint_rechecks.append(dict(impact=impact["id"], source=origin["event"],
                                                event=event["event_id"], verified=proved))
                if self.track_choices:
                    self.awaiting_choices[impact["id"]] = impact
        for shared_id in settled_shared:
            if not self.shared_readers[shared_id].isdisjoint(self.pending):
                self.pending_shared.add(shared_id)
            else:
                self.pending_shared.discard(shared_id)
        if check.get("effect_read_impacts", []) != expected:
            raise ValueError("Effect impact ledger omitted a watched binding or changed its surviving proof")
        return verified_refutations

    def result(self):
        result = dict(independently_read=self.checked_impacts, unverified=self.unverified_impacts, later_adoptions=self.adoptions,
                      awaiting_later_adoption=sorted(r["id"] for rs in self.awaiting_adoption.values() for r in rs))
        if self.track_choices:
            result.update(next_choices=self.choices, awaiting_next_choice=sorted(self.awaiting_choices))
        if self.track_joint:
            result["joint_rechecks"] = self.joint_rechecks
        if self.same_receipt:
            result["same_receipt_impacts"] = self.same_receipt_impacts
        return result


def record_learning_change(changes, event, consumer, query, scope, previous, current, evidence):
    from tests.bench.v14_computation_process import digest

    before, after = digest(previous), digest(current)
    if before == after or query is None or scope is None:
        raise ValueError("Learning evidence requires a changed query in its original scope")
    changes.append(dict(event=event, consumer=consumer, query=digest(query), scope=digest(scope),
                        before=before, after=after, evidence=digest(evidence)))


def record_projected_learning(changes,event,gains):
    for gain in gains:
        scope=gain["scope"]
        if gain["kind"]=="separator":
            feature=gain["feature"]
            record_learning_change(changes,event,"projected_state_abstraction",feature,scope,"unobserved",feature,gain)
        else:
            query=[scope["rule"],scope["mechanism"],gain["successor"]]
            record_learning_change(changes,event,"projected_successor",query,scope,"possible","excluded",gain)


def receipt_learning_effects(changes, control):
    """Classify only changes reconstructed by the independent receipt readers."""
    revision_owners = {
        "candidate_evaluation", "circuit_design_members", "control_qualification",
        "frontier_response_matrix", "frozen_effect_queries", "joint_prediction_with_observations",
        "motion_role_binding", "program_interface_view", "projected_state_abstraction",
        "projected_successor", "published_effect_projection", "published_output_projection",
        "transition_trials", "typed_effect_control",
    }
    kinds = {name: "revisions" for name in revision_owners}
    kinds.update(receipt_pixel_query="sources", continuing_history_protocol="protocols")
    groups = dict(sources=[], protocols=[], observations=[], revisions=[])
    for i, change in enumerate(changes, 1):
        groups[kinds.get(change["consumer"], "observations")].append(i)
    priorities = (("revision", groups["revisions"]), ("reuse", control),
                  ("observation", groups["observations"]), ("protocol", groups["protocols"]),
                  ("source", groups["sources"]))
    return dict(primary=next((k for k, rows in priorities if rows), "unresolved"), reused=control, **groups)


def checked_receipt_learning(event, reported, changes, *, frozen=False, control=None):
    def identity(change):
        return change["consumer"], change["query"], change["scope"]

    ref = event["event_id"]
    if (event["completion"] != "confirmed" or not event["action"]["id"] or event["sequence"] <= 0 or
            not isinstance(event["before_ref"], str) or (frozen and changes) or
            len({identity(c) for c in changes}) != len(changes) or any(
                c["event"] != ref or c["before"] == c["after"] for c in changes)):
        raise ValueError("Receipt learning reused a prior action, unchanged query or duplicated an owner")
    expected = dict(version=1, event=ref, before=event["before_ref"], cutoff=event["sequence"],
                    action=event["action"], response=event["response_blob"], changes=sorted(changes, key=identity))
    if control is not None:
        expected.update(version=2, effects=receipt_learning_effects(expected["changes"], control))
    if expected != reported or semantic_digest(reported) != semantic_digest(expected):
        raise ValueError("Learning ledger differs from the independently re-read query changes")
    return bool(changes)


def circuit_prediction_changed(previous, current):
    if previous is None or current is None:
        return previous is not current
    if len(previous) != len(current):
        raise ValueError("Circuit learning changed its output carrier")
    return any(a is not b if a is None or b is None else not math.isclose(a, b, rel_tol=0, abs_tol=1e-12)
               for a, b in zip(previous, current))


def checked_history_protocol_learning(changes, decision, check, event, verified_questions, *, version=1):
    prediction=decision.get("history_prediction") or {}
    selected=prediction.get("prospective_dispatch")
    if selected is None:
        return
    outcome=verified_questions.get(selected["question"])
    completed=outcome==("resolved","future_test_observed")
    continued=version>=2 and outcome==("pending","awaiting_next_input")
    if not completed and not continued:
        return
    ticket=selected["ticket"]
    (frozen,)= [t for t in prediction["future_tests"] if t["id"]==ticket]
    if frozen.get("probe") is None and frozen.get("controlled_requirement") is None:
        return
    feedback=check["history_prediction_feedback"]
    (test,)= [t for t in feedback["future_tests"] if t["ticket"]==ticket]
    (protocol,)= [p for p in feedback["protocols"] if p["ticket"]==ticket]
    ref=event["event_id"]
    evidence=dict(ticket=ticket,protocol=protocol["ref"],source=test["source"],start=test["start"],
                  events=test["events"],status=test["status"])
    scope=[test["model_ref"],test["column"],test["prefix"]]
    if test["events"][-1]!=ref:
        raise ValueError("History learning replaced the original receipt of its measured protocol")
    if completed:
        if test["status"] not in ("matched","mismatched") or protocol["status"]!="completed":
            raise ValueError("History learning lost the final receipt of its original measured protocol")
        record_learning_change(changes,ref,"response_history_task",ticket,scope,"unobserved",[test["status"],protocol["ref"]],evidence)
    else:
        if (test["status"]!="continuation" or protocol["status"]!="continuation" or
                len(test["events"])>=len(frozen["steps"])):
            raise ValueError("History learning did not retain its confirmed prefix and next required action")
        record_learning_change(changes,ref,"continuing_history_protocol",ticket,scope,test["events"][:-1],test["events"],evidence)


def checked_window_request_feedback(check, proof):
    if "window_request_feedback" not in proof:
        if "operator_judgment" in check:
            raise ValueError("Operator judgment missing from event fit")
        return
    preserve = "window_preservation_feedback" in check
    expected = {"version": 2 if preserve else 1}
    for owner in (("construction", "history", "preservation") if preserve else ("construction", "history")):
        row = check.get(f"window_{owner}_feedback")
        if row is not None and (not isinstance(row, dict) or
                                not all(isinstance(row.get(key), str) for key in ("id", "status"))):
            raise ValueError("Original check lacks the window request feedback identity or status")
        expected[owner] = None if row is None else {key: row[key] for key in ("id", "status")}
    if "operator_judgment" in check:
        if preserve != ("preservation_comparison" in check):
            raise ValueError("Original check lacks the preservation comparison")
        expected.update(version=3, preservation=check.get("preservation_comparison"), operator=check["operator_judgment"])
        if "window_comparisons" in check:
            pairs = check["window_comparisons"]
            owners = {o for o in ("construction", "history") if expected[o] is not None}
            if not owners or set(pairs) != owners:
                raise ValueError("Unbound request comparison")
            for owner in owners:
                row, pair = check[f"window_{owner}_feedback"], pairs[owner]
                if (pair["owner"] != owner or pair["event"] != check["event_ref"]
                        or pair["before"] != check["operator_judgment"]["before"]
                        or any(row[k] != pair[k] for k in ("window","id","status"))
                        or pair.get("unissued_outcome") is not None or pair.get("without_outcome") is not None
                        or pair.get("attributed_to_slice") is not None):
                    raise ValueError("Detached request comparison")
            expected.update(version=4, comparisons=pairs)
    elif "preservation_comparison" in check or "window_comparisons" in check:
        raise ValueError("Unbound preservation comparison")
    summary = proof["window_request_feedback"]
    if json.dumps(summary, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Window request feedback proof differs from the original check")


def checked_event_closure(public,manifest,event,source,decision,check,verified_ports,seen,counts,ordinal,
                          *, history_input=None, endpoint_changes=(), context_gain=None, binding_gain=None,circuit_gain=None,
                          circuit_effect_gain=None,circuit_output_gain=None,qualifications=None,open_waiting=None,interface_confirmation=None,
                          recovered_refutations=None,joint_output_gains=(),output_observation_gains=(),effect_reads=None,
                          control_use=None,control_uses=None,typed_control_gains=(),role_bindings=(),role_control_withdrawals=(),
                          open_readers=None, known_recomputations=None, projected_learning=(),verified_questions=None):
    ref=event["event_id"]
    progress=manifest["cognitive_progress"]
    closed=progress.get("closed")
    latest=progress["latest"] if closed is None else next((c for c in closed if c["event"]==ref),None)
    if not latest or latest["event"]!=ref or ref in progress["open"] or progress["confirmed"]!=manifest["event"]:
        raise ValueError("Settled intervention lacks its necessary completion certificate")
    proof=json.loads(public_blob(public,latest["proof"]))
    command=event["command_ref"]+".json"
    session=json.loads((public/"learning/session.json").read_bytes())
    signed_learning=session["cognitive_closure_version"]>=28 or "learning" in proof
    learning_changes=[]
    history_protocol_version=session.get("history_protocol_learning_version",0)
    if history_protocol_version not in (0,1,2):
        raise ValueError("Unsupported history protocol learning contract")
    if signed_learning and history_protocol_version and not session["frozen"]:
        checked_history_protocol_learning(learning_changes,decision,check,event,verified_questions or {},version=history_protocol_version)
    compact=session["cognitive_closure_version"]>=4
    if compact:
        verified_check=read_public_file(public,Path("checks")/command,digest=True)[0]==proof["check"]
    else:
        verified_check=public_blob(public,proof["check"])==read_public_file(public,Path("checks")/command)[0]
    decision_digest=read_public_file(public,Path("decisions")/command,digest=True)[0]
    dispatch=json.loads(public_blob(public,latest["dispatch"]))
    parent=json.loads(public_blob(public,manifest["parent"]))
    while parent["sequence"]>=event["sequence"] and (parent["event"]!=ref or parent["changes"]["phase"]!="event_fit"):
        parent=json.loads(public_blob(public,parent["parent"]))
    if (proof["event"]!=ref or proof["stage"]!="event_fit" or proof["necessary_complete"] is not True
            or proof["verdict"]!=latest["verdict"] or not verified_check
            or decision_digest!=proof["decision"] or dispatch["event"]!=event["before_ref"]
            or dispatch["changes"]["phase"]!="dispatch"
            or dispatch["build"]!=manifest["build"]
            or parent["event"]!=ref or parent["changes"]["phase"]!="event_fit"
            or parent["cognitive_progress"]["open"][ref]["dispatch"]!=latest["dispatch"]
            or parent["cognitive_progress"]["open"][ref]["decision"]!=proof["decision"]
            or parent["cognitive_progress"]["open"][ref]["stage"]!="event_fit"):
        raise ValueError("Event completion does not follow its original receipt fit and dispatch")
    from scripts.v21_scoped_claims import scoped_verdict
    if proof.get("scoped") != scoped_verdict(check, event):
        raise ValueError("The intervention verdict changed its scoped evidence")
    checked_window_request_feedback(check, proof)
    checked_independent_dispatch(public,dispatch,decision,decision_digest)
    declared=sorted(q["query_ref"] for q in decision.get("effect_declarations",()))
    served=sorted(q["question"] for q in decision["question_contracts"])
    questions=check["question_settlement"]["questions"]
    pending=sorted(q["question"] for q in questions if q["status"]=="pending")
    effects=(dict(count=len(declared),sha256=hashlib.sha256("\n".join(declared).encode()).hexdigest())
             if compact else declared)
    if proof["roots"]!={"effects":effects,"questions":served,"pending":pending}:
        raise ValueError("Verdict omitted a frozen question or local effect fit")
    effect_dependencies = session.get("effect_read_dependencies_version", 0)
    if effect_dependencies in (1,2,3,4,5,6,7,8) or "effect_reads" in proof:
        checked_effect_adjudication_reads(public,event,decision,check,proof,effect_reads)
    windows=[{k:w[k] for k in ("alignment","before_size","after_size","edits")} for w in source["windows"]]
    signature=semantic_digest(dict(action=event["action"],boundary=source["boundary"],windows=windows,
                                   before=source["public_before"],after=source["public_after"]))
    readable=any(w["alignment"]=="aligned" for w in windows) or source["public_before"]!=source["public_after"]
    prior=seen.get(signature)
    frozen=session["frozen"]
    learned=not frozen and readable and prior is None
    if proof["frozen"]!=frozen or proof["source"]!=dict(signature=signature,readable=readable,
                                                       prior=prior,learned=learned,consumer="receipt_pixel_query"):
        raise ValueError("Claimed semantic gain does not follow from the original read and prior source corpus")
    if learned:
        seen[signature]=ref
        if signed_learning:
            record_learning_change(learning_changes,ref,"receipt_pixel_query",signature,signature,
                                   "unobserved",["observed",signature],proof["source"])
    repairs_learned=False
    if session["cognitive_closure_version"] >= 3:
        checked_revised_endpoint_fits(public,ref,event,decision,check,proof,parent["cognitive_progress"]["open"][ref],
                                      require_support_request=session["cognitive_closure_version"]>=22)
        repairs_learned=session["cognitive_closure_version"]<23 and any(r["status"]=="finite_scope_evaluated" for r in proof["repairs"])
    if session["cognitive_closure_version"] >= 11:
        frozen_guard=session.get("open_query_rechecks_version")==2
        changes=checked_open_effect_fits(public,event,decision,check,proof,parent["cognitive_progress"]["open"][ref],
                                         qualifications=qualifications if session["cognitive_closure_version"]>=23 else None,
                                         waiting=open_waiting if session["cognitive_closure_version"]>=23 else None,
                                         require_recomputations=effect_dependencies>=1,open_readers=open_readers,
                                         frozen_guard=frozen_guard,known_recomputations=known_recomputations)
        if session["cognitive_closure_version"]>=23:
            changes.extend(checked_open_continuations(public,event,decision,check,proof,
                parent["cognitive_progress"]["open"][ref],open_waiting,require_recomputations=effect_dependencies>=1,
                open_readers=open_readers,frozen_guard=frozen_guard,known_recomputations=known_recomputations))
        repairs_learned=repairs_learned or bool(changes)
        if signed_learning:
            for repair in proof.get("open_repairs", []):
                for gain in repair["gains"]:
                    record_learning_change(learning_changes,ref,gain["consumer"],gain["query_ref"],
                        [gain["definition"],gain["qualification"]],(gain["prior"] or {}).get("status","unobserved"),
                        gain["after"]["status"],gain)
            for result in proof.get("continued_open", []):
                if gain := result["gain"]:
                    prior, revised = gain["prior"], gain["revised"]
                    record_learning_change(learning_changes,ref,gain["consumer"],result["request"],
                        [result["origin"],result["scope"]], [prior["meaning"],prior["truth"]],
                        [revised["meaning"],revised["truth"]],gain)
    program_condition=None
    if session["cognitive_closure_version"] >= 12:
        program_condition=checked_program_condition(public,event,decision,check,proof,parent["cognitive_progress"]["open"][ref],
            allow_readable_waiting=session["cognitive_closure_version"]<25)
        if signed_learning and program_condition is not None:
            r, consumer = program_condition["root"], program_condition["consumer"]
            record_learning_change(learning_changes,ref,consumer["kind"],r["queries"],
                [r["program"],r["publication"],r["step"],r["use_scope"]], "qualified",
                [program_condition["version"],consumer["ready"],consumer["qualified"]],program_condition)
    recovered_program_conditions=checked_recovered_program_conditions(public,event,recovered_refutations or {},
        proof,parent["cognitive_progress"]["open"][ref])
    interface_gain=None if not interface_confirmation else dict(
        event=ref,interface=interface_confirmation["interface"],version=interface_confirmation["version"],
        confirmation=interface_confirmation["digest"],consumer="program_interface_view")
    if proof.get("program_interface_gain")!=interface_gain or check.get("program_interface_gain")!=interface_gain:
        raise ValueError("Interface learning did not reach the ordinary program consumer")
    if signed_learning and interface_gain is not None:
        c = interface_confirmation
        scope = [c[k] for k in ("definition","publication","interface","version","domain","cell")]
        record_learning_change(learning_changes,ref,interface_gain["consumer"],[p["query"] for p in c["ports"]],
                               scope,"unqualified","qualified",interface_gain)
    history_learned=False
    if session["cognitive_closure_version"] >= 5:
        expected_history = None if not history_input or frozen else {
            k: value for k, value in history_input.items() if k not in ("before", "after")
        }
        if proof["history_gain"] != expected_history:
            raise ValueError("History learning certificate has no matching original response matrix")
        history_learned = expected_history is not None
        if signed_learning and history_learned:
            g=expected_history
            record_learning_change(learning_changes,ref,g["consumer"],[g["context"],g["before_scope"]],g["context"],
                                   g["before_scope"],g["after_scope"],g)
    endpoint_gains=[]
    if session["cognitive_closure_version"] >= 6:
        if not frozen:
            endpoint_gains=sorted((
                dict(key=r["parent_meaning"]["key"], signature=r["signature"], context=r["context"],
                     withdrawn=r["withdrawn"], replacement=r["replacement"],
                     refuted_queries=sorted(r["refuted_queries"]), consumer="transition_trials")
                for r in endpoint_changes),key=lambda r:(r["key"],r["withdrawn"],r["replacement"]))
        if proof["endpoint_gains"] != endpoint_gains:
            raise ValueError("Endpoint learning does not match an independently verified change of domain")
        if signed_learning:
            for g in endpoint_gains:
                record_learning_change(learning_changes,ref,g["consumer"],g["refuted_queries"],
                    [g["key"],g["signature"],g["context"]],[g["withdrawn"],"applicable"],[g["replacement"],"excluded"],g)
    if session["cognitive_closure_version"] >= 7 and proof["context_gain"] != (None if frozen else context_gain):
        raise ValueError("Changed-context gain did not reach its measured comparison consumer")
    if signed_learning and not frozen and context_gain is not None:
        c=context_gain["comparison"]
        scope=[c["previous_context"],c["context"],c["appearance"]]
        record_learning_change(learning_changes,ref,context_gain["consumer"],context_gain["question"],scope,
                               "unobserved",c["response_changed"],context_gain)
    if session["cognitive_closure_version"] >= 9:
        reported_binding=(check.get("public_relation_feedback") or {}).get("frontier_binding_gain")
        if reported_binding!=binding_gain or proof.get("binding_gain")!=binding_gain:
            raise ValueError("New action binding did not reach the original frontier query")
        if signed_learning and binding_gain is not None:
            g=binding_gain
            record_learning_change(learning_changes,ref,g["consumer"],g["action"],[g["context"],g["history"]],
                                   "unobserved",g["outcome"],g)
    learning_primary=session["cognitive_closure_version"]>=13
    if learning_primary and (proof.get("circuit_gain")!=circuit_gain or frozen and circuit_gain is not None):
        raise ValueError("Circuit learning certificate differs from independently verified ordinary design use")
    circuit_learned = circuit_gain is not None and (not signed_learning or circuit_prediction_changed(
        circuit_gain["prior_prediction"], circuit_gain["current_prediction"]))
    if signed_learning and circuit_learned:
        g=circuit_gain
        record_learning_change(learning_changes,ref,g["consumer"],g["source_prediction"],
            [g["scope"],g["stratum"],g["model_ref"]],g["prior_prediction"],g["current_prediction"],g)
    if session["cognitive_closure_version"]>=21 and (
            proof.get("circuit_effect_gain")!=circuit_effect_gain or frozen and circuit_effect_gain is not None):
        raise ValueError("Effect projection learning did not reach the verified current forecast consumer")
    if signed_learning and circuit_effect_gain is not None:
        g=circuit_effect_gain
        record_learning_change(learning_changes,ref,g["consumer"],g["forecast"],[g["scope"],g["stratum"]],
                               g["parent"],g.get("mapping",g.get("positions")),g)
    if (check.get("circuit_output_projection_gain")!=circuit_output_gain or proof.get("circuit_output_gain")!=circuit_output_gain
            or frozen and circuit_output_gain is not None):
        raise ValueError("Public output projection learning did not reach the verified current forecast consumer")
    if signed_learning and circuit_output_gain is not None:
        g=circuit_output_gain
        record_learning_change(learning_changes,ref,g["consumer"],g["forecast"],[g["scope"],g["stratum"]],
                               g["parent"],g["mapping"],g)
    verified_joint_gains=sorted(joint_output_gains,key=lambda r:r["scope"])
    if (proof.get("joint_output_gains", [])!=verified_joint_gains or
            check.get("joint_output_gains", [])!=verified_joint_gains or frozen and verified_joint_gains):
        raise ValueError("Closure certificate differs from the verified joint prediction revision")
    verified_observations = check_output_observation_gains(
        check, parent["cognitive_progress"]["open"][ref], () if frozen else output_observation_gains, proof)
    if signed_learning:
        for g in verified_joint_gains:
            record_learning_change(learning_changes,ref,g["consumer"],g["queries"],[g["definition"],g["scope"]],
                                   g["previous"],g["revision"],g)
        for g in verified_observations:
            record_learning_change(learning_changes,ref,g["consumer"]["kind"],g["question"],g["scope"],
                                   g["observations"][:-1],g["observations"],g)
    chosen=(decision.get("task_arbitration") or {}).get("choice",{})
    adopted=sorted(p["query_ref"] for p in decision.get("adopted_proofs",()))
    measured={q["query_ref"] for q in check["effect_query_checks"] if q["status"]=="supported"}
    relation=(check.get("public_relation_feedback") or {}).get("feedback") or {}
    measured.update(q["query_ref"] for r in relation.get("transition_checks",()) for q in r.get("queries",())
                    if q["status"]=="established" and q["agreement"]=="established" and q["observable"] is True)
    control=adopted if chosen.get("control") is True and set(adopted)<=measured else []
    if chosen.get("source")=="program" and (check.get("program") or {}).get("feedback") not in ("advance","completed"):
        control=[]
    if control and chosen.get("source")=="program":
        checked_program_interface_use(public,event,decision)
    if closed is not None and chosen.get("source")=="public_goal":
        goal=(check.get("policy") or {}).get("public_goal_feedback") or {}
        if goal.get("query_status") not in ("preparation_observed","public_goal_observed"):
            control=[]
    if goal_use := chosen.get("receipt_goal"):
        policy = check.get("policy") or {}
        projection = check.get("projection") or {}
        if (policy.get("receipt_goal") != goal_use or policy.get("feedback") not in ("supported", "achieved")
                or projection.get("matching") is not True
                or (projection.get("contract"), projection.get("version")) != (goal_use["contract"], goal_use["version"])):
            control=[]
    if control_use is not None:
        r=control_use["receipt"]
        control=sorted({r["scope"],*(p["query"] for p in r["ports"])}) if r["grant"] and r["status"]=="supported" else []
    checked_uses=(() if control_use is None else (control_use,)) if control_uses is None else control_uses.values()
    for checked_use in checked_uses:
        r=checked_use["receipt"]
        if r["admitted"]:
            record_learning_change(learning_changes,ref,"control_qualification",r["question"],r["scope"],
                                   "unqualified","qualified",r["admitted"])
        if r["withdrawal"]:
            record_learning_change(learning_changes,ref,"control_qualification",r["question"],r["scope"],
                                   "qualified","withdrawn",r["withdrawal"])
    if signed_learning:
        for gain in typed_control_gains:
            record_learning_change(learning_changes,ref,"typed_effect_control",gain["definition"],gain["qualification"],
                                   "unqualified" if gain["previous"] is None else "qualified",
                                   "unqualified" if gain["current"] is None else "qualified",gain)
    if signed_learning:
        for answer in role_bindings:
            if answer["previous"] != answer["current"]:
                scope = answer["scope"]
                record_learning_change(learning_changes,ref,"motion_role_binding",scope,scope,
                    answer["previous"],answer["current"],answer)
        for r in role_control_withdrawals:
            record_learning_change(learning_changes,ref,"control_qualification",r["question"],r["scope"],
                                   "qualified","withdrawn",r["withdrawal"])
        record_projected_learning(learning_changes,ref,projected_learning)
        learning=checked_receipt_learning(event,proof.get("learning"),learning_changes,frozen=frozen,
                                         control=control if session.get("action_object_contract_version")==6 else None)
    else:
        learning=(learned or repairs_learned or history_learned or endpoint_gains or context_gain or binding_gain
                  or program_condition or circuit_gain or circuit_effect_gain or interface_gain or verified_joint_gains
                  or verified_observations)
    verdict="L" if learning and learning_primary else "R" if control else "L" if learning else "F"
    if proof["verdict"]!=verdict or proof["control"]!=control:
        raise ValueError("Verdict does not match jointly checked adopted outputs or real semantic gain")
    counts["N"]+=1
    counts[verdict]+=1
    reported=progress["counts"]
    if (reported["N"]!=ordinal.get(manifest["sequence"]) or reported["N"]!=sum(reported[k] for k in ("L","R","T","F","O"))
            or any(reported[s]!=sum(w["status"]==s for w in progress["open"].values()) for s in ("O","T"))
            or (not progress["open"] and manifest["event"]==ref and dict(counts)!=reported)):
        raise ValueError("Cognitive verdict totals omit or repeat a confirmed intervention")
    independent={q["ref"] for q in verified_ports if q["adopted"] and q["status"]=="supported"}
    control_verified=set(control)<=independent if control_use is None else control_use["verified"]
    result={"event":ref,"verdict":verdict,"independent":control_verified,"pending_questions":pending,
            "history_learning":history_learned}
    if session.get("action_object_contract_version")==6:
        result["learning_effects"]=proof["learning"]["effects"]
    if control_use is not None:
        r=control_use["receipt"]
        result["scope_qualification"]=dict(scope=r["scope"],grant=r["grant"],admitted=r["admitted"],
                                           rejection=r["rejection"],withdrawal=r["withdrawal"])
    if control_uses is not None:
        result["control_uses"]=[dict(verified=r["verified"],**r["receipt"]) for r in control_uses.values()]
    if session["cognitive_closure_version"] >= 6:
        result["endpoint_learning"]=len(endpoint_gains)
    if session["cognitive_closure_version"] >= 7:
        result["changed_context_learning"]=context_gain is not None
    if session["cognitive_closure_version"] >= 9:
        result["frontier_binding_learning"]=binding_gain is not None
    if session["cognitive_closure_version"]>=22:
        result["endpoint_support_requests"]=[fit["next_query"] for fit in proof["repairs"] if not fit["anchors"]]
    if program_condition is not None:
        result["program_condition"]=program_condition
    if recovered_program_conditions:
        result["recovered_program_conditions"]=recovered_program_conditions
    if interface_gain is not None:
        result["program_interface_gain"]=interface_gain
    if circuit_learned:
        result["circuit_weight_learning"]=True
    elif circuit_gain is not None:
        result["circuit_weight_update"]=True
    if circuit_effect_gain is not None:
        result["circuit_effect_projection_learning"]=True
    if circuit_output_gain is not None:
        result["circuit_output_projection_learning"]=True
    if verified_joint_gains:
        result["joint_output_learning"]=len(verified_joint_gains)
    if verified_observations:
        result["output_observation_learning"]=len(verified_observations)
    if learning_primary:
        result["confirmed_control"]=control
    return result


def checked_transient_questions(event, prior, response, reported):
    expected = indexed_transient_questions(event, prior, response)
    actual = [q for q in reported if q["window"] != "final"]
    if actual != expected:
        raise ValueError("Indexed construction questions differ from the original ordered response")
    return len(expected)


def audit_receipt_semantics(event, response, previous, source):
    """Reconstruct the finite screen relation from the immutable frame sequence."""
    prior = previous[1] if previous else None
    prior_frame = prior["frame"][-1] if prior else None
    boundary = receipt_boundary(event,prior,response)

    def fields(raw):
        if raw is None:
            return None
        return {k: raw.get(k) for k in ("state","levels_completed","win_levels","available_actions","full_reset")}

    def extent(frame):
        return [len(frame),len(frame[0])] if frame is not None else None

    frames = response["frame"]
    if (source["schema_version"] != 1 or source["event"] != event["event_id"]
            or source["before"] != event["before_ref"] or source["boundary"] != boundary
            or source["before_phase"] != (len(prior["frame"])-1 if prior else None)
            or source["public_before"] != fields(prior) or source["public_after"] != fields(response)
            or len(source["windows"]) != len(frames)):
        raise ValueError("Source semantics lost a public fact or phase")
    counts = Counter()
    for i, (window, frame) in enumerate(zip(source["windows"], frames, strict=True)):
        shape = extent(frame)
        alignment = boundary if i==0 and boundary!="continuous" else (
            "aligned" if extent(prior_frame)==shape else "changed_global_extent")
        if (window["phase"]!=i or window["alignment"]!=alignment or window["before_size"]!=extent(prior_frame)
                or window["after_size"]!=shape):
            raise ValueError("Source semantics changed the public alignment boundary")
        edits = bytes.fromhex(window["edits"])
        expected = bytearray()
        if alignment == "aligned":
            height,width = shape
            expected = screen_edits(prior_frame,frame)
            changes = len(expected)//4
            coverage = dict(changed=changes,held=height*width-changes)
            counts["identity_windows"] += changes==0
            counts["changed_pixels"] += changes
            counts["zero_value_changes"] += sum(0 in expected[j+2:j+4] for j in range(0,len(expected),4))
        else:
            coverage = None
            counts["unaligned_windows"] += 1
        if edits!=expected or window["coverage"]!=coverage:
            raise ValueError("Source pattern cannot reconstruct the public read domain")
        x,y = expected[:2] if expected else (0,0)
        point = [x,y,prior_frame[y][x],frame[y][x]] if alignment=="aligned" else [x,y,frame[y][x]]
        query = window["query"]
        read = query["read"]
        scope = dict(episode=response["guid"],frame_ref=event["event_id"],interpretation=str(i),
                     view="receipt-source",phase="transition" if alignment=="aligned" else "after")
        reads = [event["event_id"]]
        if i==0 and alignment=="aligned":
            reads.append(event["before_ref"])
        if (query["row"]!=point or read["scope"]!=scope or query["sources"]!=sorted(reads)
                or not read["digest"] or not read["completion_ref"]):
            raise ValueError("Source relation consumer did not read the observed point")
        prior_frame = frame
    counts["windows"] += len(frames)
    counts["multi_frame_events"] += len(frames)>1
    counts[boundary+"_events"] += 1
    return counts


def checked_endpoint_history_reinterpretations(event, relation, receipt, *, isolated_history=False):
    rows=relation.get("history_reinterpretations", ())
    if not rows:
        return 0
    refinement=relation["history_refinement"]
    context=refinement["context"]
    width=refinement["width"]
    definition=semantic_digest(["public_pre_action_suffix",context,width,refinement["receipts"]])
    if refinement["status"]!="refined" or not refinement["evidence"]:
        raise ValueError("Reinterpretation lacks a new witnessed history language")
    used=set()
    for row in rows:
        target, response=receipt(row["event"])
        if isolated_history and target["action"]["id"] == 7:
            raise ValueError("Isolated endpoint cannot acquire a predecessor")
        old,new=row["previous"],row["history"]
        old_keys,new_keys=old.get("receipt_keys",[]),new.get("receipt_keys",[])
        scope,reads=row["scope"],row["reads"]
        source=target["before_ref"]
        data=[row["event"],row["kind"],scope,reads]
        if (target["sequence"]>event["sequence"] or not target["action"]["id"] or row["before"]!=source
                or row["kind"]!="endpoint_history_condition" or row["work"]!=semantic_digest(data)
                or scope["definition"]!=definition or scope["context"]!=context
                or reads!={"before":source,"prefix":new["reads"]} or row["work"] in used
                or not len(old["reads"])<=len(new["reads"])<=max(width,len(old["reads"]))
                or not len(old_keys)<=len(new_keys)<=width
                or (len(new["reads"])==len(old["reads"]) and len(new_keys)==len(old_keys))
                or len(new_keys)!=(min(width,len(new["reads"])) if refinement["receipts"] else 0)
                or old_keys!=new_keys[len(new_keys)-len(old_keys):]
                or len(old["reads"])!=len(old["actions"]) or len(new["reads"])!=len(new["actions"])
                or old["reads"]!=new["reads"][len(new["reads"])-len(old["reads"]):]
                or old["actions"]!=new["actions"][len(new["actions"])-len(old["actions"]):]):
            raise ValueError("Reinterpreted history changed or duplicated the original source")
        if new_keys:
            reconstructed=transition_condition_history(source,len(new_keys),receipt,set(new["reads"]),receipts=True)
            if reconstructed!=new_keys:
                raise ValueError("Reinterpreted receipt vocabulary did not come from the original response")
        for ref, action in reversed(list(zip(new["reads"],new["actions"],strict=True))):
            r, measured=receipt(ref)
            _, prior=receipt(r["before_ref"])
            continuous = continuous_history if isolated_history else transition_condition_continuous
            if (ref!=source or r["action"]["id"]!=action or not continuous(r,prior,measured)
                    or measured["guid"]!=response["guid"]):
                raise ValueError("Reinterpreted history crossed its original contiguous public prefix")
            source=r["before_ref"]
        used.add(row["work"])
    return len(used)


def checked_action_object_history_distinction(event, refinement, receipt, scope):
    from tests.bench.v14_computation_process import action_key
    from tests.bench.v14_program_process import public_context, public_receipt

    if refinement is None:
        return None
    pair = refinement["evidence"]
    context = refinement["context"]
    if (len(pair) != 2 or pair[0] == pair[1] or pair[1] != event["event_id"]
            or scope != dict(width=refinement["before_width"], receipts=refinement["before_receipts"])):
        raise ValueError("History distinction changed its original scope or confirmation cutoff")

    def instance(ref):
        row, raw = receipt(ref)
        before = row["before_ref"]
        _, prior = receipt(before)
        action = row["action"]
        if (row["completion"] != "confirmed" or row["sequence"] > event["sequence"]
                or action != event["action"] or action["id"] not in prior["available_actions"]
                or public_context(prior) != context):
            raise ValueError("History distinction used a different legal command or public input")
        history = []
        current = before
        while current and len(history) < scope["width"]:
            prefix, response = receipt(current)
            if not prefix["action"]["id"]:
                break
            _, predecessor = receipt(prefix["before_ref"])
            if any(response[k] != predecessor[k] for k in ("levels_completed", "guid", "game_id")):
                break
            key = action_key(prefix["action"])
            history.append([key, public_receipt(response)] if scope["receipts"] else key)
            current = prefix["before_ref"]
        output = [public_context(raw), raw["state"], raw["levels_completed"] > prior["levels_completed"]]
        return history[::-1], dict(event=ref, before=before, output=output)

    first_history, left = instance(pair[0])
    second_history, right = instance(pair[1])
    expected = dict(command=event["action"], context=context, scope=scope, history=first_history, left=left, right=right)
    if (first_history != second_history or left["output"] == right["output"]
            or refinement.get("distinction") != expected):
        raise ValueError("History distinction is detached from the two original public responses")
    return expected


def action_object_observation(event, previous, response, decision_sha):
    """Rebuild the visible observation from the SDK frames and the frozen command."""
    prior_event, prior = previous
    boundary = receipt_boundary(event, prior, response)
    source = dict(event=event["event_id"], before=event["before_ref"], pre_action_cutoff=prior_event["sequence"],
                  observed_at=event["sequence"], command=event["command_ref"], action=event["action"],
                  before_response=prior_event["response_blob"], response=event["response_blob"], decision=decision_sha)

    def shape(frame):
        return [len(frame), len(frame[0])]

    def measured(before, after):
        edits = screen_edits(before, after)
        changed = len(edits)//4
        return dict(changed=changed, held=len(after)*len(after[0])-changed, edits=hashlib.sha256(edits).hexdigest())

    origin = last = prior["frame"][-1]
    phases = []
    continuous = boundary == "continuous"
    for ordinal, frame in enumerate(response["frame"]):
        extent=shape(frame)
        alignment = boundary if ordinal == 0 and not continuous else (
            "aligned" if shape(last) == extent else "changed_global_extent")
        continuous &= alignment == "aligned"
        phases.append(dict(phase=ordinal, extent=extent, alignment=alignment,
                           adjacent=measured(last, frame) if alignment == "aligned" else None,
                           from_before=measured(origin, frame) if continuous else None))
        last = frame

    def facts(packet):
        return {key: packet.get(key) for key in ("state", "levels_completed", "win_levels", "available_actions", "full_reset")}

    pixel_change = any(p["adjacent"] and p["adjacent"]["changed"] for p in phases)
    public_change = any(prior[key] != response[key] for key in ("state", "levels_completed", "win_levels", "available_actions"))
    alternatives = []
    if pixel_change or public_change:
        alternatives.extend(("current_command", "scene_dynamics"))
        if boundary == "continuous" and prior_event["action"]["id"] > 0:
            alternatives.append("preceding_command_or_delayed_effect")
        if pixel_change:
            alternatives.append("unbound_object_or_region")
    body = dict(unit=semantic_digest(source), issued_at=event["event_id"], status="observed",
                object=None, cause=None, alternatives=alternatives, open_world=True)
    return dict(source=source, initial=dict(body, version=semantic_digest(body)), phases=phases,
                public_facts=dict(before=facts(prior), after=facts(response)), boundary=boundary)


def receipt_endpoint_reuse_at_dispatch(decision, session):
    version = session.get("receipt_endpoint_reuse_version", 0)
    recorded = decision.get("receipt_endpoint_reuse_version", 0)
    if type(recorded) is not int or recorded != version:
        raise ValueError("Receipt endpoint reuse version differs between the sealed decision and session")
    return version == 1 and not session.get("frozen", False)


def checked_action_object_contract_version(decision, version):
    if version >= 5 or "action_object_contract_version" in decision:
        recorded = decision.get("action_object_contract_version")
        if type(recorded) is not int or recorded != version:
            raise ValueError("Action–object version differs between the sealed decision and session")


def checked_receipt_endpoint_reuse(check, observation, phase_response, before_phase):
    """Link the shared input to outputs already rebuilt from the original frames."""
    expected = None
    if observation is not None and phase_response is not None:
        source = observation["source"]
        phases = [{k: phase[k] for k in ("phase", "extent", "alignment", "from_before")}
                  for phase in observation["phases"]]
        material = dict(schema_version=1, before_phase=before_phase, boundary=observation["boundary"], phases=phases,
                        **{k: source[k] for k in ("event", "before", "before_response", "response",
                                                  "pre_action_cutoff", "observed_at")})
        proof = semantic_digest(material)
        expected = dict(schema_version=1, event=source["event"], before=source["before"], before_phase=before_phase,
                        proof=proof, readers=[
                            dict(reader="phase_response_summary", proof=proof, result=phase_response["scope"]),
                            dict(reader="action_object_observation", proof=proof,
                                 result=semantic_digest(observation["phases"])),
                        ])
    reported = check.get("receipt_endpoint_reuse")
    if reported != expected or (expected is not None and semantic_digest(reported) != semantic_digest(expected)):
        raise ValueError("Shared endpoint proof or its ordinary readers differ from the original phase outputs")
    return expected


def current_action_object_phase(state, context, scope):
    phases = state.get("phase_interpretations")
    if phases is not None:
        return phases.get((context, scope))
    phase = state.get("phase_interpretation")
    if phase is not None and (phase["context"], phase["scope"]) == (context, scope):
        return dict(phase, version=state["latest"])
    return None


def action_object_phase_read(units, query):
    for source in query["sources"]:
        state = units.get(source["event"], {})
        phase = current_action_object_phase(state, query["context"], query["scope"])
        if phase is None or state["observation"]["source"]["before"] != source["before"]:
            continue
        for alternative in query["alternatives"]:
            model = {k:alternative[k] for k in ("kind", "version")}
            if model in phase["models"] and None not in alternative["expected"]:
                return dict(source=source["event"], unit=state["observation"]["initial"]["unit"],
                            version=phase["version"], issued_at=phase["issued_at"], before_ref=query["before_ref"],
                            action=query["action"], context=query["context"], scope=query["scope"],
                            model=model, expected=alternative["expected"],
                            reads=sorted({source["before"], source["event"], phase["issued_at"]}))
    return None


def action_object_phase_distinction(query, alternatives, action):
    known = [m for m in alternatives if m["expected"] is not None
             and len(m["expected"]) == len(query["response"]) and None not in m["expected"]]
    if not known:
        return None
    left = known[0]
    right = next((m for m in known[1:] if m["expected"] != left["expected"]), None)
    if right is None:
        return None
    phase = next(i for i, (a, b) in enumerate(zip(left["expected"], right["expected"], strict=True)) if a != b)
    a, b = bytes.fromhex(left["expected"][phase]), bytes.fromhex(right["expected"][phase])
    point = next(i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y)
    return dict(command=action, models=[left["version"], right["version"]], phase=phase,
                point=query["points"][point], left=a[point], right=b[point])


def minimal_distinction_cover(clauses, sources):
    """Reconstruct a deterministic minimal hitting set and each private witness."""
    rows = [set(c) for c in clauses]
    requirements = [dict(source=s, columns=sorted(r)) for s, r in zip(sources, rows, strict=True)]
    unresolved = [r["source"] for r in requirements if not r["columns"]]
    columns = set()
    if rows and not unresolved:
        for row in sorted(rows, key=lambda r: (len(r), sorted(r))):
            if not row & columns:
                columns.add(min(row))
        for column in sorted(columns, reverse=True):
            if all(r & (columns - {column}) for r in rows):
                columns.remove(column)
    selected = sorted(columns)
    deletion = [dict(column=c, source=next(req["source"] for req, row in zip(requirements, rows, strict=True)
                                           if columns & row == {c})) for c in selected]
    status = "unseparated" if unresolved else "covered" if rows else "no_conflict"
    return dict(status=status, selected=selected, requirements=requirements, deletion=deletion, unresolved=unresolved)


def action_object_role_obligation(units, probe, before_ref, *, joint_cover=False):
    premise = probe["premise"]
    known = [c for c in premise["cases"] if c["forecast"] == "predicted"]
    if not known:
        raise ValueError("Joint role question has no jointly readable cases")
    left = known[0]
    right = next((c for c in known[1:] if c["changes"] != left["changes"]), None)
    if right is None:
        raise ValueError("Joint role question has no common-command distinction")
    changes = [i for i, (a, b) in enumerate(zip(left["changes"], right["changes"], strict=True), 1) if a != b]
    cohort = changes[0]
    distinction = dict(command=premise["action"], origins=[left["origin"], right["origin"]], cohort=cohort,
                       left=left["changes"][cohort-1], right=right["changes"][cohort-1],
                       changed_cohorts=changes,
                       shared_cohorts=[i for i in range(1, len(left["changes"])+1) if i not in changes])
    if joint_cover:
        clauses, sources = [], []
        for i, a in enumerate(known):
            for b in known[i+1:]:
                changed = [j for j, (x, y) in enumerate(zip(a["changes"], b["changes"], strict=True), 1) if x != y]
                if changed:
                    sources.append([a["origin"], b["origin"]])
                    clauses.append(changed)
        distinction.update(cover=minimal_distinction_cover(clauses, sources),
                           unread=[c["origin"] for c in premise["cases"] if c["forecast"] == "unread"],
                           outside=[c["origin"] for c in premise["cases"] if c["forecast"] == "outside_entry_scope"])
    state = units.get(premise["training"], {})
    role = state.get("role_interpretations", {}).get((premise["context"], probe["scope"]))
    validation = probe.get("validation")
    read = None
    if validation is not None and role is not None and role["origin"] == validation["origin"]:
        origin = state["observation"]["source"]
        if origin["before"] == premise["training_before"]:
            read = dict(source=origin["event"], unit=state["observation"]["initial"]["unit"], version=role["version"],
                        issued_at=role["issued_at"], before_ref=before_ref, action=premise["action"],
                        context=premise["context"], scope=probe["scope"], origin=role["origin"],
                        expected=role["expected"], reads=sorted({origin["before"], origin["event"], role["issued_at"]}))
    return dict(distinction=distinction, read=read)


def checked_action_object_reads(check, decision, prediction, event, verified_questions, units, *,
                                dynamic_interpretations=False, role_bindings=None):
    answers = {r["question"]:r for r in (check.get("question_settlement") or {}).get("questions", ())}
    arbitration = decision.get("task_arbitration") or {}
    proposals = [*arbitration.get("candidates", ())]
    if arbitration.get("phase_companion") is not None:
        proposals.append(arbitration["phase_companion"])
    uses = []
    for contract in decision.get("question_contracts", ()):
        query = contract.get("public_query") or {}
        if dynamic_interpretations and query.get("kind") == "phase_response_contrast":
            distinction = action_object_phase_distinction(query["query"], query["alternatives"], event["action"])
            if distinction is None or query.get("distinction") != distinction:
                raise ValueError("Ordered phase question changed its common command or minimal distinction")
        read = action_object_phase_read(units, query) if query.get("kind") == "phase_response_contrast" else None
        if contract.get("action_object_read") != read:
            raise ValueError("Ordinary phase question changed its current action–object interpretation")
        if read is None:
            continue
        question = contract["question"]
        state = units[read["source"]]
        phase = current_action_object_phase(state, read["context"], read["scope"])
        if (read["before_ref"] != event["before_ref"] or read["action"] != event["action"]
                or phase["issued_sequence"] >= event["sequence"]
                or not prediction or not set(read["reads"]) <= set(prediction["event_reads"])
                or not any(p["question"] == question and p["action"] == event["action"]
                           and p.get("ready", True) and p.get("action_object_read") == read for p in proposals)):
            raise ValueError("Action–object interpretation changed its original scope or dispatch cutoff")
        answer = answers.get(question, {}).get("observed") or {}
        if question not in verified_questions or not answer.get("values") or None in answer["values"]:
            continue
        if (answer["event"], answer["before_ref"], answer["action"], answer["response_blob"]) != (
                event["event_id"], event["before_ref"], event["action"], event["response_blob"]):
            raise ValueError("Action–object interpretation changed its independently read original receipt")
        consumer = "action-object-read/" + semantic_digest([event["event_id"], question, read["unit"], read["version"]])
        use = dict(consumer=consumer, event=event["event_id"], response_blob=event["response_blob"],
                   question=question, source=read["source"], unit=read["unit"], version=read["version"],
                   scope=read["scope"], model=read["model"],
                   result="supported" if read["expected"] == answer["values"] else "refuted")
        state.setdefault("uses", []).append(use)
        uses.append(use)
    if dynamic_interpretations:
        for contract in decision.get("question_contracts", ()):
            probe = contract.get("role_binding_probe") or {}
            if ("joint" not in probe.get("premise", {}) or
                    probe.get("residual", {}).get("material", {}).get("version") == 3):
                continue
            expected = action_object_role_obligation(units, probe, event["before_ref"],
                joint_cover=decision.get("action_object_contract_version") == 6)
            if probe.get("action_object") != expected:
                raise ValueError("Joint role question changed its original action–object interpretation")
            read = expected["read"]
            if read is None:
                continue
            question = contract["question"]
            state = units[read["source"]]
            role = state["role_interpretations"][read["context"], read["scope"]]
            if (role["issued_sequence"] >= event["sequence"] or read["action"] != event["action"]
                    or not prediction or not set(read["reads"]) <= set(prediction["event_reads"])
                    or prediction["predicted_values"].get("question-" + question) != contract
                    or not any(p["question"] == question and p["action"] == event["action"]
                               and p.get("ready", True) and p.get("role_binding_probe") == probe for p in proposals)):
                raise ValueError("Joint role interpretation lost its original receipt cutoff or ordinary reader")
            answer = (role_bindings or {}).get(question)
            if not answer or not answer["window"]["readable"]:
                continue
            if (answer["event"], answer["scope"]) != (event["event_id"], read["scope"]):
                raise ValueError("Joint role interpretation differs from its independently read receipt")
            consumer = "action-object-read/" + semantic_digest([event["event_id"], question, read["unit"], read["version"]])
            use = dict(consumer=consumer, event=event["event_id"], response_blob=event["response_blob"], question=question,
                       source=read["source"], unit=read["unit"], version=read["version"], scope=read["scope"],
                       origin=read["origin"], result="supported" if read["expected"] == answer["anchors"] else "refuted")
            state.setdefault("uses", []).append(use)
            uses.append(use)
    return uses


def checked_action_object_unit(check, decision, previous, event, response, decision_sha, verified_questions, units, *,
                               role_bindings=None, interpretation_reads=False, scoped_interpretations=False,
                               dynamic_interpretations=False, history_distinction=None, prediction=None,
                               stability_groups=None):
    """Rebuild both the original observation and every independently qualified later version."""
    observation = action_object_observation(event, previous, response, decision_sha)
    ref = event["event_id"]
    if ref in units:
        raise ValueError("An original action–object observation was counted more than once")
    units[ref] = dict(observation=observation, latest=observation["initial"]["version"], work=set())
    revisions = []
    uses = checked_action_object_reads(check, decision, prediction, event, verified_questions, units,
                                       dynamic_interpretations=dynamic_interpretations,
                                       role_bindings=role_bindings) if interpretation_reads else []
    if stability_groups is not None:
        stability = checked_stability(decision, check, verified_questions, role_bindings, event, units,
                                      stability_groups, uses, semantic_digest)
        issuing_refs = {}
        for contract in decision.get("question_contracts", ()):
            phase = (contract.get("public_query") or {}).get("kind") == "phase_response_contrast"
            if phase or "joint" in (contract.get("role_binding_probe") or {}).get("premise", {}):
                issuing_refs[contract["question"]] = training_refs(contract, phase)

    def add(source, evidence, history=()):
        if source not in units:
            raise ValueError("Action–object revision has no original confirmation")
        state = units[source]
        origin = state["observation"]["source"]
        if evidence["work"] in state["work"]:
            return
        if origin["observed_at"] > event["sequence"]:
            raise ValueError("Action–object revision reads an unconfirmed future source")
        body = dict(unit=state["observation"]["initial"]["unit"], previous=state["latest"], source=source,
                    issued_at=ref, issued_sequence=event["sequence"], pre_action_cutoff=origin["pre_action_cutoff"],
                    source_reads=sorted({origin["before"],source,*history}), evidence=evidence)
        version = semantic_digest(body)
        revision = dict(body, version=version)
        retired = None
        retired_models = None
        is_phase = evidence["kind"] == "phase_response_distinction"
        if interpretation_reads and (is_phase or not scoped_interpretations):
            phase = None
            if is_phase and None not in evidence["observed_values"]:
                models = [{k:v[k] for k in ("kind", "version")} for v in evidence["verdicts"] if v["result"] == "supported"]
                if models:
                    phase = dict(context=evidence["context"], scope=evidence["scope"], issued_at=ref,
                                 issued_sequence=event["sequence"], models=models)
            if scoped_interpretations:
                key = (evidence["context"], evidence["scope"])
                previous_phase = current_action_object_phase(state, *key)
                scopes = state.setdefault("phase_interpretations", {})
                remaining = []
                if dynamic_interpretations and previous_phase is not None:
                    refuted = [{k:v[k] for k in ("kind", "version")} for v in evidence["verdicts"] if v["result"] == "refuted"]
                    remaining = [model for model in previous_phase["models"] if model not in refuted]
                if remaining:
                    retired_models = [model for model in previous_phase["models"] if model not in remaining]
                    if retired_models:
                        retired = previous_phase["version"]
                    scopes[key] = dict(previous_phase, models=remaining)
                else:
                    if phase is None:
                        scopes.pop(key, None)
                    else:
                        scopes[key] = dict(phase, version=version)
                        if stability_groups is not None:
                            scopes[key]["training"] = issuing_refs[evidence["question"]]
                    retired = previous_phase["version"] if previous_phase is not None else None
            else:
                retired = state["latest"]
                state["phase_interpretation"] = phase
        elif dynamic_interpretations and evidence["kind"] == "joint_object_role_interpretation":
            key = (evidence["context"], evidence["scope"])
            scopes = state.setdefault("role_interpretations", {})
            previous_role = scopes.get(key)
            if previous_role is not None and any(
                    r["origin"] == previous_role["origin"] and r["reading"] == "refuted"
                    for r in evidence["assignments"]):
                retired = scopes.pop(key)["version"]
            if key not in scopes and evidence["status"] == "distinguished":
                origin, = (r["origin"] for r in evidence["assignments"] if r["reading"] == "compatible")
                scopes[key] = dict(context=evidence["context"], scope=evidence["scope"], origin=origin,
                                   expected=evidence["observed_anchors"], issued_at=ref,
                                   issued_sequence=event["sequence"], version=version)
                if stability_groups is not None:
                    scopes[key]["training"] = issuing_refs[evidence["question"]]
        if retired is not None:
            withdrawn = state.setdefault("withdrawn", set())
            withdrawals = [dict(consumer=u["consumer"], version=retired, superseded_by=version, withdrawn_at=ref)
                           for u in state.get("uses", ()) if u["version"] == retired and u["consumer"] not in withdrawn
                           and (retired_models is None or u.get("model") in retired_models)]
            if withdrawals:
                revision["withdrawals"] = sorted(withdrawals, key=lambda w:w["consumer"])
                withdrawn.update(w["consumer"] for w in withdrawals)
        revisions.append(revision)
        state["latest"] = version
        state["work"].add(evidence["work"])

    # The caller independently verifies the new history against each old prefix.
    relation = check.get("public_relation_feedback") or {}
    for row in relation.get("history_reinterpretations", ()):
        scope = row["scope"]
        dependencies = [scope["transition"], scope["definition"]]
        evidence = dict(kind="endpoint_history_condition", source=row["event"], work=row["work"],
                        scope=scope, dependencies=dependencies)
        if dynamic_interpretations:
            if history_distinction is None or history_distinction["context"] != scope["context"]:
                raise ValueError("Historical re-interpretation lost the independently read distinction")
            dependencies.extend(history_distinction[side]["event"] for side in ("left", "right"))
            evidence.update(distinction=history_distinction, dependencies=list(dict.fromkeys(dependencies)))
        add(row["event"], evidence,
            [row["reads"]["before"], *row["reads"]["prefix"]])

    answers = {r["question"]:r for r in (check.get("question_settlement") or {}).get("questions", ())}
    for contract in decision.get("question_contracts", ()):
        q=contract.get("public_query") or {}
        question=contract["question"]
        if q.get("kind") != "phase_response_contrast" or verified_questions.get(question) not in (
                ("resolved", "phase_predictions_distinguished"), ("resolved", "phase_predictions_refuted")):
            continue
        observed=answers[question]["observed"]
        references=sorted({row["event"] for row in q["sources"]})
        verdicts=observed["verdicts"]
        dependencies=[question, *(v["version"] for v in verdicts), *references]
        for source in [*references, ref]:
            work=semantic_digest([ref, question, q["scope"], source])
            evidence = dict(kind="phase_response_distinction", source=source, work=work,
                            scope=q["scope"], question=question, reference_events=references,
                            observed_values=observed["values"], verdicts=verdicts, dependencies=dependencies)
            if interpretation_reads:
                evidence["context"] = q["context"]
            if dynamic_interpretations:
                evidence["distinction"] = q["distinction"]
            add(source, evidence)

    for contract in decision.get("question_contracts", ()):
        probe=contract.get("role_binding_probe") or {}
        premise=probe.get("premise", {})
        answer=(role_bindings or {}).get(contract["question"])
        if ("joint" not in premise or not answer or not answer["window"]["readable"] or not answer["refuted"]
                or probe.get("residual", {}).get("material", {}).get("version") == 3):
            continue
        original=units.get(premise["training"], {}).get("observation", {}).get("source")
        if (not original or original["before"] != premise["training_before"]
                or original["observed_at"] >= event["sequence"] or answer["event"] != ref
                or answer["scope"] != probe["scope"] or premise["action"] != event["action"]):
            raise ValueError("Joint action–object interpretation changed the actual command or original training event")
        assignments = []
        for case in premise["cases"]:
            if case["forecast"] == "outside_entry_scope":
                continue
            ports = [dict(cohort=p["cohort"], anchor=[a+b for a,b in zip(case["origin"],p["offset"],strict=True)], delta=p["delta"])
                     for p in premise["joint"]["ports"]]
            status = ("compatible" if case["origin"] in answer["compatible"] else
                      "refuted" if case["origin"] in answer["refuted"] else "unread")
            assignments.append(dict(origin=case["origin"], assignments=ports, changes=case["changes"], reading=status))
        question=contract["question"]
        dependencies=sorted({*probe["reads"], *(probe.get("validation") or {}).get("reads", ()), premise["version"],question})
        for source in [premise["training"], ref]:
            work = semantic_digest([ref, question, probe["scope"], source])
            evidence = dict(kind="joint_object_role_interpretation", source=source,work=work,scope=probe["scope"],
                            question=question,training=premise["training"],definition=premise["version"],command=premise["action"],
                            history=premise["history"],cohorts=premise["joint"]["cohorts"],phase=answer["window"]["index"],
                            assignments=assignments,observed_anchors=answer["anchors"],status=answer["status"],dependencies=dependencies)
            if dynamic_interpretations:
                evidence.update(context=premise["context"], distinction=probe["action_object"]["distinction"])
            add(source, evidence)

    expected=dict(observation, contract_version=1, revisions=revisions)
    if interpretation_reads:
        expected["interpretation_uses"] = uses
    if stability_groups is not None:
        expected["stability"] = stability
    if check.get("action_object_unit") != expected:
        raise ValueError("Action–object observation or its independently rechecked versions differ from the original receipts")
    counts = Counter(["observations", *(r["evidence"]["kind"] for r in revisions)])
    if uses:
        counts["interpretation_uses"] = len(uses)
    withdrawals = sum(len(r.get("withdrawals", ())) for r in revisions)
    if withdrawals:
        counts["interpretation_withdrawals"] = withdrawals
    return counts


def checked_sequence_phase_dependencies(corpus, confirmations):
    """Rebuild history candidates from their original phases and the compiled reader domains."""
    steps = {}
    for row in corpus["obligations"]:
        if row.get("reason") != "unresolved_outside_verified_outputs" and "effects" in row:
            steps[row["event_ref"]] = row
    for scope in corpus["scopes"]:
        steps.update((row["event_ref"], row) for row in scope["steps"])

    def shape(frame):
        return len(frame), len(frame[0])

    def read_points(step, source_points):
        points = set()
        for e in step["effects"]:
            if e["family"] == "count":
                return source_points
            if e["family"] == "measurement":
                box = e["context"]["binding"]["face"]["box"]
                x, y, w, h = (box[k] for k in ("x", "y", "width", "height"))
                points.update((a,b) for a,b in source_points if x-1 <= a <= x+w and y-1 <= b <= y+h)
            else:
                points.update((x,y) for x,y,_ in e["before"])
        command = step.get("command_role")
        if command and step["action"]["id"] == 6:
            points.update((x+dx,y+dy) for x,y,_ in command["support"]
                          for dx,dy in ((0,0),(1,0),(-1,0),(0,1),(0,-1)))
        return points & source_points

    sources = defaultdict(set)
    expected = []
    previous = None
    for event, response in confirmations:
        ref, frames = event["event_id"], response["frame"]
        if previous is None:
            previous = event, response
            continue
        before, prior = previous
        previous = event, response
        root = prior["frame"][-1]
        continuous = (event["before_ref"] == before["event_id"] and event["sequence"] == before["sequence"]+1
                      and receipt_boundary(event, prior, response) == "continuous"
                      and all(shape(frame) == shape(root) for frame in frames))
        if not continuous:
            sources.clear()
            continue
        step = steps.get(ref)
        if step is not None:
            matching = read_points(step, sources.keys())
            retained = sorted({source for point in matching for source in sources[point]})
            candidates = [dict(event=original, phase=phase, qualification="possible_history_input")
                          for original,phase in retained]
            if step.get("possible_phase_sources", []) != candidates:
                raise ValueError("Sequence reader lost a possible earlier phase source")
            if candidates:
                expected.append(dict(event=ref, before=event["before_ref"], candidates=candidates))
        for ordinal, frame in enumerate(frames[:-1]):
            for y,row in enumerate(frame):
                for x,color in enumerate(row):
                    if color != root[y][x] and color != frames[-1][y][x]:
                        sources[x,y].add((ref,ordinal))
    if corpus.get("phase_dependencies") != expected:
        raise ValueError("Sequence corpus dropped an independently observed phase dependency")
    return len(expected)


def checked_effect_experiment_outcome(capability, event, prior, response):
    if "route" in capability:
        from scripts.v18_effect_route import route_outcome
        return route_outcome(capability, event, prior, response)[0]
    preparing = capability["previous"] is None
    condition = capability["goal"]["condition"]
    expected = condition["prepared" if preparing else "expected"]
    if (event["action"] != condition["producer" if preparing else "consumer"] or
            response_context(prior) != condition["origin" if preparing else "prepared"]):
        raise ValueError("Effect experiment changed its original context or complete command")
    if response["state"] != "NOT_FINISHED" or not transition_condition_continuous(event, prior, response):
        return "effect_boundary"
    if response_context(response) != expected:
        return "effect_mismatch"
    goal = capability["goal"]
    conditions = [r["condition"] for r in goal["chain"]] if "chain" in goal else [condition]
    required = [r["receipt"] for c in conditions for r in c.get("use_history", {}).get("required", ())
                if r["stage"] == goal.get("stage", 0)]
    if required:
        from tests.bench.v14_program_process import public_receipt
        if set(required) != {public_receipt(response)}:
            return "effect_mismatch"
    continuing = "chain" in goal and goal["stage"] < len(goal["chain"])
    return "effect_prepared" if preparing or continuing else "effect_repeated"


def checked_effect_chain_goal(chain, confirmed):
    """Keep source and test prefixes disjoint. A shared intermediate
    intervention is consumed once even though two comparisons cite it."""
    stage = len(confirmed)
    reads = list(dict.fromkeys(r for link in chain for r in link["reads"]))
    if (len(chain) < 2 or stage > len(chain) or len(set(confirmed)) != stage
            or not set(reads).isdisjoint(confirmed)):
        raise ValueError("Effect test reuses its demonstration or a confirmation")
    for i, link in enumerate(chain):
        c = link["condition"]
        origins = [row["condition"]["origin"] for row in chain[:i+1]]
        if (len(set(origins + [c["prepared"], c["expected"]])) != i + 3 or
                [r["origin"] for r in link["controls"]] != origins or
                [r["anchor"] for r in link["controls"]] != [r["condition"]["first"] for r in chain[:i+1]] or
                c["baseline"] != link["controls"][-1]["baseline"]):
            raise ValueError("An effect chain lacks an earlier omission comparison")
        if i:
            prev = chain[i-1]["condition"]
            if ([prev[k] for k in ("consumer","prepared","expected","second")] !=
                    [c[k] for k in ("producer","origin","prepared","first")]):
                raise ValueError("Effect chain spliced two different interventions")
    path = semantic_digest(["public-effect-preparation-v2", chain])
    return dict(definition=semantic_digest([path, stage]), condition=chain[max(0,stage-1)]["condition"],
                reads=reads + confirmed, path=path, chain=chain, stage=stage, confirmed=confirmed)


class EffectPreparationAudit:
    """Independent prefix index. Admit a pair only after observing its second receipt."""

    def __init__(self, config, *, version=1, rebound_refinement_version=0):
        self.rebound_refinement_version = rebound_refinement_version
        if type(version) is not int or version not in (1,2,3,4,5):
            raise ValueError("Unsupported effect preparation version")
        self.rebound_seen = set()
        self.rebound_index = None
        self.version = version
        self.enabled = "goal" not in config.get("planning", {})
        self.execution = config["execution"]
        self.commands = self.ordinary = 0
        self.clear()

    def clear(self):
        self.last = {}
        self.patterns = set()
        self.available = {}
        self.rows, self.by_event, self.visits = [], {}, {}
        self.pending = self.pending_context = self.pending_proof = self.predecessor = None

    def reset(self):
        self.commands += 1
        self.clear()

    def remaining(self):
        commands = self.execution["max_public_commands"]
        actions = self.execution.get("max_ordinary_actions")
        return min(2**63 - 1 if commands == "unlimited" else commands - self.commands,
                   2**63 - 1 if actions is None else actions - self.ordinary)

    def observe(self, event, prior, response, origin):
        from tests.bench.v14_computation_process import action_key
        self.commands += 1
        self.ordinary += 1
        if (not self.enabled or prior["levels_completed"] != response["levels_completed"]
                or (self.version < 5 and prior["levels_completed"])
                or (self.version >= 5 and event["action"]["id"] not in range(1, 7))
                or response["state"] != "NOT_FINISHED"
                or self.version >= 2 and not transition_condition_continuous(event, prior, response)):
            self.clear()
            return
        action = event["action"]
        key = tuple(action_key(action))
        after = response_context(response)
        first = self.predecessor
        self.available.get(origin, {}).pop(key, None)
        if first and first["origin"] != origin != after and first["event"] == event["before_ref"]:
            context = first["origin"]
            producer = tuple(action_key(first["action"]))
            baseline = None
            if action["id"] in first["menu"]:
                baseline = first["prior"] if producer == key else self.last.get((context, key))
            pattern = context, producer, key, origin, after
            if (pattern not in self.patterns and
                    (action["id"] not in first["menu"] or baseline and baseline["after"] == context)):
                self.patterns.add(pattern)
                condition = dict(producer=first["action"], consumer=action, origin=context, prepared=origin,
                                 expected=after, baseline=baseline["event"] if baseline else None,
                                 first=first["event"], second=event["event_id"])
                reads = [first["before"], first["event"], event["event_id"]]
                if baseline:
                    reads.extend([baseline["before"], baseline["event"]])
                definition = semantic_digest(["public-effect-preparation-v1", condition])
                self.available.setdefault(context, {})[tuple(action_key(first["action"]))] = dict(
                    definition=definition, condition=condition, reads=list(dict.fromkeys(reads)))
        row = dict(before=event["before_ref"], event=event["event_id"], after=after)
        self.predecessor = dict(row, action=action, origin=origin, prior=self.last.get((origin, key)),
                                menu=prior["available_actions"])
        self.last[origin, key] = row
        if self.version >= 2:
            index = len(self.rows)
            self.by_event[row["event"]] = index
            self.visits.setdefault((origin,key), []).append(index)
            self.rows.append(self.predecessor)

    def eligible(self, origin, remaining, coverage, scopes, incoming):
        from tests.bench.v14_computation_process import action_key

        def visits(context, action):
            return self.visits.get((context, tuple(action_key(action))), ())

        def current(at, context, action, expected):
            return all(self.rows[j]["after"] == expected for j in visits(context, action) if j > at)

        def prefix(start, at):
            scope = scopes.get(self.rows[at]["origin"])
            if not scope:
                return {}, []
            if coverage is None:
                return None, []
            shortened = dict(scope, width=max(0,scope["width"]-(at-start)))
            old = coverage.rows[self.rows[start]["event"]][0]
            value, refs = coverage.suffix(old, shortened)
            live, reads = coverage.suffix(incoming, shortened)
            if value != live:
                return None, []
            required = [dict(stage=j-start, receipt=coverage.rows[self.rows[j]["event"]][2])
                        for j in range(max(start,at-scope["width"]),at) if scope["receipts"]]
            return dict(scope, prefix=value, source=refs, current=reads, required=required), refs+reads

        def controls(start, end, command):
            answers = []
            for i in range(start, end):
                anchor = self.rows[i]
                context = anchor["origin"]
                if not current(end, context, command, context):
                    return None
                evidence = []
                if command["id"] in anchor["menu"]:
                    prior = next((self.rows[j] for j in reversed(visits(context, command)) if j < i), None)
                    if not prior or prior["after"] != context:
                        return None
                    evidence = [prior["before"], prior["event"]]
                    if scope := scopes.get(context):
                        if coverage is None:
                            return None
                        original, a = coverage.suffix(coverage.rows[anchor["event"]][0], scope)
                        baseline, b = coverage.suffix(coverage.rows[prior["event"]][0], scope)
                        if original != baseline:
                            return None
                        evidence = list(dict.fromkeys(evidence + a + b))
                answers.append(dict(origin=context, anchor=anchor["event"], reads=evidence,
                                    baseline=evidence[1] if evidence else None))
            return answers

        for pair in self.available.get(origin, {}).values():
            if self.version == 1:
                yield pair
                continue
            start = self.by_event[pair["condition"]["first"]]
            seen, links = {origin}, []
            for i in range(start+1, min(len(self.rows), start+remaining)):
                previous, row = self.rows[i-1:i+1]
                context, action, after = row["origin"], row["action"], row["after"]
                if (previous["after"] != context or previous["event"] != row["before"]
                        or context in seen or after == context or links and after in seen
                        or not current(i, context, action, after)):
                    break
                comparisons = controls(start, i, action)
                if not comparisons:
                    break
                condition = dict(producer=previous["action"], consumer=action, origin=previous["origin"],
                                 prepared=context, expected=after, baseline=comparisons[-1]["baseline"],
                                 first=previous["event"], second=row["event"])
                reads = [previous["before"], previous["event"], row["event"]]
                reads.extend(ref for c in comparisons for ref in c["reads"])
                if not links:
                    binding, refs = prefix(start, start)
                    if binding is None:
                        break
                    if binding:
                        condition["origin_history"] = binding
                        reads.extend(refs)
                binding, refs = prefix(start, i)
                if binding is None:
                    break
                if binding:
                    condition["use_history"] = binding
                    reads.extend(refs)
                links.append(dict(condition=condition, controls=comparisons, reads=list(dict.fromkeys(reads))))
                seen.add(context)
            if len(links) > 1:
                yield checked_effect_chain_goal(links, [])
            elif links:
                condition = links[0]["condition"]
                yield dict(definition=semantic_digest(["public-effect-preparation-v1", condition]),
                           condition=condition, reads=links[0]["reads"])

    def consume(self, event, prior, response, decision, prediction, check, raw, grants,
                coverage=None, history_scopes=None, original_scope=None, *, route_evidence=None, check_at=None):
        from scripts.v18_rebound_preparation import rebound_goal, rebound_outcome
        from tests.bench.v14_computation_process import action_key
        from scripts.v18_effect_route import checked_routes, operation_and_action, route_outcome, route_reads
        arb = decision.get("task_arbitration") or {}
        origin = response_context(prior)
        remaining = self.remaining()
        if arb.get("remaining_actions") != remaining:
            raise ValueError("Action opportunity budget differs from confirmed public commands")
        # The coverage reader has already consumed this event. Use only
        # the predecessor and the scope that existed before its dispatch.
        scopes = dict(history_scopes or {})
        if original_scope is not None:
            if original_scope["width"] == 1 and not original_scope["receipts"]:
                scopes.pop(origin, None)
            else:
                scopes[origin] = original_scope
        incoming = coverage.rows[event["event_id"]][0] if coverage is not None else None
        eligible = list(self.eligible(origin, remaining, coverage, scopes, incoming)) if remaining > 1 else []
        if self.version >= 4 and self.enabled:
            from scripts.v18_rebound_index import ReboundIndex
            if self.rebound_index is None:
                self.rebound_index = ReboundIndex(all_levels=self.version >= 5)
            omission = self.rebound_index.consume(event, prior, response, decision, check, scopes, route_evidence, check_at, raw=raw)
            if omission is not None and remaining > 1:
                goal = rebound_goal(omission, event, prior, scopes, route_evidence, check_at, self.rebound_seen,
                                    rebound_refinement_version=self.rebound_refinement_version, all_levels=self.version >= 5,
                                    boundaries=self.rebound_index.boundaries)
                if goal is not None:
                    eligible.append(goal)
        if raw and (eligible or any(
                row.get("grant") and not row["withdrawn"] and row["definition"]["context"].get("scene") == origin
                for row in grants.values())):
            raise ValueError("Isolated dispatch bypassed a known opportunity in the same scene")
        for rejected in decision.get("withdrawn_before_dispatch", ()):
            old = grants.get(rejected["scope"]) or {}
            if (rejected["before"] != event["before_ref"] or (old.get("grant") or {}).get("id") != rejected["grant"]
                    or not old.get("withdrawn")):
                raise ValueError("Dispatch discarded a grant without a verified withdrawal")
        expected = {}
        if self.pending:
            if (raw or self.pending["previous"] != event["before_ref"]
                    or not (self.pending.get("route") or {}).get("steps")
                    and (self.pending_context or self.pending["goal"]["condition"]["prepared"]) != origin):
                raise ValueError("A prepared effect was interrupted or detached from its prefix")
            expected[self.pending["goal"]["definition"]] = self.pending
        self.pending = self.pending_context = None
        if not raw and remaining > 1:
            for goal in eligible:
                expected[goal["definition"]] = dict(goal=goal, previous=None)
        proofs = {}
        if self.version >= 3 and self.enabled and not raw:
            proofs = checked_routes(expected, self.pending_proof, decision, event, remaining, scopes, prediction,
                                    route_evidence, level=prior["levels_completed"])
        elif "effect_route_rejections" in arb:
            raise ValueError("Experimental routes are unavailable for this dispatch")
        self.pending_proof = None
        seen = {}
        for p in arb.get("candidates", ()):
            cap = p.get("capability")
            if cap is None:
                if p.get("reason") in ("test_prepared_effect", "prepare_observed_effect", "route_observed_effect"):
                    raise ValueError("Unbound effect preparation")
                continue
            definition = cap["goal"]["definition"]
            preparing = cap["previous"] is None
            op, action = operation_and_action(cap)
            subject = [definition, op, action_key(action)]
            if semantic_digest(expected.get(definition)) != semantic_digest(cap):
                raise ValueError("Effect proposal differs from its original demonstration or common policy")
            if (p["action"] != action or p["subject"] != subject or
                    p["question"] != semantic_digest(["public_goal", subject]) or
                    p.get("planning_service") != dict(linked=False, binding=False) or
                    p["reason"] != op or p["source"] != "public_goal" or p["ready"] is not True or
                    p["control"] is not False or "control_use" in p or action["id"] not in prior["available_actions"] or
                    p["question"] in seen or (not preparing and p["question"] not in arb["branch_continuations"])):
                raise ValueError("Prepared effect is unsupported by the original prefix or acquired control")
            seen[p["question"]] = p
        if len(seen) != len(expected) or {p["subject"][0] for p in seen.values()} != expected.keys():
            raise ValueError("A pre-progress experimental opportunity was omitted or duplicated")
        selected = [c for c in decision.get("question_contracts", ()) if "capability" in c or c["question"] in seen]
        policy = decision.get("policy") or {}
        goal = policy.get("goal")
        if len(selected) > 1 or bool(selected) != (isinstance(goal, dict) and goal.get("relation") == "experimental_effect"):
            raise ValueError("Effect experiment has a different planning ticket")
        if not selected and ("effect_route" in policy or "effect_route" in (check.get("policy") or {})):
            raise ValueError("An experimental route has no served question")
        result = dict(offered=sorted(expected), selected=None, outcome=None)
        if arb.get("experiment_deadline_version"):
            from scripts.v18_effect_route import served_experimental_starts
            deadline = served_experimental_starts(arb, seen, selected, remaining)
            if deadline:
                result["deadline"] = deadline
        rebound = sorted(key for key, cap in expected.items() if "rebound" in cap["goal"]["condition"])
        if rebound:
            result["rebound_offers"] = rebound
            if self.rebound_refinement_version:
                result["rebound_questions"] = {k: expected[k]["goal"]["condition"]["refinement"] for k in rebound}
        if arb.get("effect_route_rejections"):
            result["route_rejections"] = arb["effect_route_rejections"]
        if proofs:
            result["routed_offers"] = sorted(proofs)
            for definition in proofs:
                cap = expected[definition]
                if cap["previous"] is not None and not any(c["subject"][0] == definition for c in selected):
                    result["skipped_route"] = dict(previous=cap["previous"], definition=definition,
                                                   proof=cap["route"]["proof"])
        if selected:
            c = selected[0]
            p = seen[c["question"]]
            cap = p["capability"]
            goal = cap["goal"]
            reads = route_reads(cap)
            note = dict(operation=p["reason"], status="experimental", goal=dict(relation="experimental_effect", **goal),
                        event_reads=reads, prepared_by=cap["previous"])
            if "route" in cap:
                note["effect_route"] = cap["route"]
                if (semantic_digest(c.get("capability")) != semantic_digest(cap)
                        or any(semantic_digest(row.get("effect_route")) != semantic_digest(cap["route"])
                               for row in (policy, check.get("policy") or {}))):
                    raise ValueError("Experimental trace differs between its offer, ticket and feedback")
            elif "effect_route" in policy or "effect_route" in (check.get("policy") or {}):
                raise ValueError("An ordinary demonstration claimed an unverified route")
            if (any(c.get(k) != p[k] for k in ("capability", "subject", "action", "source", "reason")) or
                    "control_use" in c or any(policy.get(k) != v for k, v in note.items()) or
                    not set(reads) <= set(prediction["event_reads"])):
                raise ValueError("Effect preparation lost its action, scope or read dependencies")
            if "route" in cap:
                status, suffix = route_outcome(cap, event, prior, response)
                route = cap["route"]
                result["route"] = dict(root_command=route["root_command"], proof=route["proof"],
                                       stage=len(route["confirmed"]), rank=route["steps"][0]["rank"] if route["steps"] else 0)
                if suffix is not None:
                    self.pending = dict(goal=goal, previous=event["event_id"], route=suffix)
                    self.pending_proof = proofs[goal["definition"]]
            elif "rebound" in goal["condition"]:
                status, result["rebound"] = rebound_outcome(
                    cap, event, prior, response, check, history_scopes or {}, route_evidence, check_at, self.rebound_seen)
                if status == "rebound_prepared":
                    self.pending = dict(goal=goal, previous=event["event_id"])
                    self.pending_context = result["rebound"]["context"]
            else:
                status = checked_effect_experiment_outcome(cap, event, prior, response)
            feedback = dict(scope=goal["definition"], event=event["event_id"], action=event["action"],
                            query_status=status, terminal=response["state"], window="this_receipt",
                            observed_advance=response["state"] == "WIN" or response["levels_completed"] > prior["levels_completed"])
            if "rebound" in result:
                feedback["rebound"] = result["rebound"]
            checked = check.get("policy") or {}
            if (semantic_digest(checked.get("public_goal_feedback")) != semantic_digest(feedback)
                    or any(checked.get(k) != v for k, v in note.items())):
                raise ValueError("Effect experiment feedback does not match its public observation")
            if status == "effect_prepared" and "route" not in cap:
                successor = (checked_effect_chain_goal(goal["chain"], goal["confirmed"] + [event["event_id"]])
                             if "chain" in goal else goal)
                self.pending = dict(goal=successor, previous=event["event_id"])
            result.update(selected=goal["definition"], outcome=status, previous=cap["previous"], reads=reads)
        self.observe(event, prior, response, origin)
        return result if expected or result.get("route_rejections") else None


def check_control_routing(session, arbitration, raw_dispatch):
    version = session.get("control_routing_version", 0)
    if type(version) is not int or version not in (0, 1):
        raise ValueError("Unsupported control routing contract")
    active = bool(version and not session.get("frozen", False))
    if active and not raw_dispatch:
        if not isinstance(arbitration.get("control_routing"), dict):
            raise ValueError("Missing or invalid control routing record")
    elif "control_routing" in arbitration:
        raise ValueError("Control routing changed during the session")
    return active


def check_origin_pricing(execution, session):
    version = session.get("origin_derivations_version", 0)
    if type(version) is not int or version not in (0, 1, 2, 3):
        raise ValueError("Unknown origin comparison contract")
    if "measure_origin_prices" in execution or version in (2, 3):
        budget = execution.get("max_ordinary_actions")
        if (execution.get("measure_origin_prices") is not True or version not in (2, 3)
                or type(budget) is not int or budget <= 0 or session.get("frozen") is not False
                or execution.get("frozen_evaluation", False) is not False):
            raise ValueError("Changed or unbounded origin comparison")


def check_click_withdrawal(execution, session):
    key = "withdraw_click_sequence"
    if key in execution or key in session:
        sequence = execution.get(key)
        budget = execution.get("max_ordinary_actions")
        if (type(sequence) is not int or not 0 < sequence < 2**63
                or type(session.get(key)) is not int or session[key] != sequence
                or type(budget) is not int or budget <= 0 or session.get("frozen") is not False
                or session.get("response_operator_version", 0) < 44):
            raise ValueError("Changed or unbounded click-domain intervention")


def audit_game(public, game, *, window_snapshot=None, measure_costs=False, replay_groups=None, window_summary=False,
               control_links=None, program_links=None):
    from tests.bench.v14_computation_process import (
        circuit_question_verifier, frontier_information_observation, history_question_verifier, response_context,
    )
    from tests.bench.v14_program_process import CoverageHistory, Evidence, operation_evidence, record_query_consumers
    from tests.bench.v14_policy_evidence import (
        checked_projected_continuations, checked_projected_distinction, checked_projected_receipt_learning,
        checked_projected_successor_reviews, preparation_history_version, preparation_receipt_reader,
    )

    from scripts.v18_capability_evidence import CapabilityEvidence, DistinctionUses

    window_rows = None
    if window_snapshot is None:
        paths = sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c",1)[-1]))
    else:
        audit_head = window_snapshot["window_evidence"]["audit_head"]
        known = (*window_snapshot["confirmed_actions"], *window_snapshot["confirmed_resets"])
        selected = sorted((r for r in known if r["sequence"] <= audit_head["sequence"]), key=lambda r: r["sequence"])
        paths = [public / "events" / (r["event"]+".json") for r in selected]
        window_rows = {}
    if not paths:
        raise ValueError("Missing official public receipts")
    reset_count = 0
    paid_commands = set()
    receipt_hashes = []
    history_reinterpretations=0
    action_object_units, action_object_counts = {}, Counter()
    stability_records = []
    receipt_endpoint_reuses = []
    sequence_phase_path = public/"learning/sequence-corpus.json"
    sequence_phase_corpus = (json.loads(sequence_phase_path.read_bytes())
                             if window_snapshot is None and sequence_phase_path.is_file() else {})
    sequence_phase_confirmations = []
    history_partitions = []
    history_bases, history_projection_reads = {}, []
    discovery_steps = []
    from scripts.v19_binding_methods import BindingReplay
    from scripts.v20_joint_role_methods import JointMethodAudit
    binding_methods = None
    joint_methods = JointMethodAudit()
    from scripts.v21_receipt_dimensions import ReceiptAudit
    from scripts.v21_response_operator import OperatorAudit
    from scripts.v21_effect_tasks import EffectAudit
    from scripts.v21_effect_invention import InventionAudit
    effect_invention = InventionAudit()
    action_effect_tasks = EffectAudit()
    response_operator = OperatorAudit()
    receipt_dimensions = ReceiptAudit()
    context_registry = {}
    frontier_visits = defaultdict(list)
    frontier_scopes = {}
    context_comparisons = {}
    binding_visits = {}
    previous = None
    session = None
    transitions = []
    available = set()
    attempted = set()
    levels = []
    sources = Counter()
    verified_predictions = []
    selected_supports=set()
    timing = {}
    wall_times = []
    opening = (public / "supervisor.lock").stat().st_mtime_ns if (public / "supervisor.lock").is_file() else None
    startup = {}
    prior_published = None
    obligations = []
    numeric_versions = []
    used_versions = set()
    slot_history = {}
    verified_support_relations = set()
    verified_partition_members = set()
    confirmed_support = {}
    support_prediction_uses = []
    endpoint_waiting = {}
    qualifications = {}
    control_grants = {}
    scoped_control_decisions = []
    preceding_control = None
    construction_uses = []
    guard_method_uses = []
    guard_search = dict(prefix={}, evidence=[])
    control_scope_tallies = {}
    before_control_outputs = []
    typed_output_feedback = {}
    residual_omission_history = set()
    output_observations = {}
    output_learning_history = {}
    open_waiting = {}
    preceding_pending = None
    ledger_events = {}
    from scripts.v21_scoped_claims import ScopedAudit, checked_dispatch_uses
    from scripts.v21_unclaimed import ObservationAudit
    from scripts.v21_exact_responses import ExactAudit, check_response_budget
    exact_audit = ExactAudit()
    observation_audit = ObservationAudit()
    lift_cursors = {}
    scoped_audit = ScopedAudit()
    partitions = []
    unverified_questions = []
    expected_sources = {}
    query_heads = {}
    source_semantics = Counter()
    tracked = tracks_source_semantics(public)
    closure_tracked = tracks_cognitive_closure(public)
    closure_session=json.loads((public/"learning/session.json").read_bytes()) if closure_tracked else {}
    from scripts.v21_dispatch_inventory import DispatchLedger

    inventory_version = closure_session.get("dispatch_inventory_version", 0)
    if type(inventory_version) is not int or inventory_version not in (0, 1):
        raise ValueError("Unknown original command inventory")
    motion_version = closure_session.get("metered_motion_version", 0)
    if (type(motion_version) is not int or motion_version not in (0, 1)
            or motion_version and (not inventory_version or closure_session.get("spatial_replication_version") != 1)):
        raise ValueError("Unknown original motion protocol")
    experiment_version = closure_session.get("motion_experiment_version", 0)
    if (type(experiment_version) is not int or experiment_version not in (0, 1, 2)
            or experiment_version and not motion_version):
        raise ValueError("Unknown return experiment protocol")
    application_version = closure_session.get("motion_application_version", 0)
    if (type(application_version) is not int or application_version not in (0, 1, 2, 3)
            or application_version >= 2 and closure_session.get("motion_priority_version") != 1
            or application_version and (experiment_version != 2 or closure_session["frozen"])):
        raise ValueError("Unknown applied motion protocol")
    inventory = DispatchLedger() if inventory_version else None
    from scripts.v21_open_programs import RoleProgramAudit
    applications = None
    if (program_links is not None and window_snapshot is None and closure_session.get("open_program_version")
            and closure_session.get("source_capability_version") and closure_session.get("raw_action_dispatch_version")):
        from scripts.v21_program_applications import ProgramApplications
        applications = ProgramApplications(public)
    role_programs = RoleProgramAudit(public, closure_session, window_snapshot is None, applications=applications)
    from scripts.v21_goal_producers import GoalProducerAudit
    producer_audit = GoalProducerAudit(closure_session, tomllib.loads((public / "agent.toml").read_text())
                                       if closure_session.get("goal_batch_version") else {})
    from scripts.v21_slot_routes import observe_outcome, prior_routes
    from scripts.v21_slot_probes import verify_slot_probes
    from scripts.v21_permutation_plans import verify_plans
    from scripts.v21_pulse_probes import verify_pulse_probes
    slot_sources = prior_routes(public, closure_session)
    if closure_tracked and (public / "agent.toml").is_file():
        agent_config = tomllib.loads((public / "agent.toml").read_text())
        runtime_options = agent_config.get("execution", {})
        if "unified_cognition_version" in agent_config.get("learning", {}):
            from scripts.v21_queries import check_protocol
            check_protocol(closure_session, configured=agent_config["learning"]["unified_cognition_version"])
        if "julia_opt_level" in runtime_options:
            configured = runtime_options["julia_opt_level"]
            seen_level = closure_session.get("julia_opt_level")
            if (type(configured) is not int or configured not in range(4)
                    or type(seen_level) is not int or seen_level != configured):
                raise ValueError("Julia optimization level changed at solver launch")
        from scripts.v21_guard_readers import check_guard_budget
        from scripts.v21_member_concepts import check_method_budget
        check_guard_budget(runtime_options, closure_session)
        check_method_budget(runtime_options, closure_session)
        check_response_budget(runtime_options, closure_session)
        check_origin_pricing(runtime_options, closure_session)
        from scripts.v21_metered_motion import check_motion_exclusion
        check_motion_exclusion(runtime_options, closure_session)
        from scripts.v21_regulation_experiments import check_exclusion
        check_exclusion(runtime_options, closure_session)
        check_click_withdrawal(runtime_options, closure_session)
        from scripts.v21_scoped_claims import check_scoped_withdrawal
        check_scoped_withdrawal(runtime_options, closure_session)
        from scripts.v21_operator_monitor import check_primitive_contract
        check_primitive_contract(closure_session, agent_config)
        if "julia_trace_compile" in runtime_options:
            trace = runtime_options["julia_trace_compile"]
            if type(trace) is not bool or closure_session.get("julia_trace_compile") is not trace:
                raise ValueError("Julia compiler tracing changed at solver launch")
    control_groups=confirmation_groups(closure_session)
    capabilities = CapabilityEvidence(closure_session)
    distinctions = DistinctionUses(closure_session.get("distinction_cover_version", 0))
    from scripts.v18_revision_readings import NumericRevisions, checked_services, direct_experiments
    numeric_revisions = NumericRevisions() if closure_session.get("distinction_cover_version") else None
    from scripts.v18_scalar_work import checked_scalar_work
    from scripts.v18_numeric_cover import checked_numeric_covers, source_evidence_reader
    from scripts.v19_source_capability import check_source_capability
    from scripts.v18_numeric_consumers import declared_scalar_inputs, measured_consumers
    prefix_version = closure_session.get("projected_prefix_version", 0)
    repair_version = closure_session.get("guard_repair_cover_version", 0)
    attribution_version = closure_session.get("guard_attribution_version", 0)
    direction_version = closure_session.get("guard_direction_version", 0)
    if type(direction_version) is not int or direction_version not in (0, 1):
        raise ValueError("Unknown guard direction protocol")
    deadline_version = closure_session.get("experiment_deadline_version", 0)
    joint_count_version = closure_session.get("joint_count_reads_version", 0)
    rebound_version = closure_session.get("rebound_refinement_version", 0)
    discovery_version = closure_session.get("recursive_discovery_version", 0)
    components_version = closure_session.get("control_components_version", 0)
    if (type(components_version) is not int or components_version not in (0, 1, 2)
            or components_version and discovery_version != 7):
        raise ValueError("Invalid control component version")
    if type(discovery_version) is not int or discovery_version not in (0, 1, 2, 3, 4, 5, 6, 7):
        raise ValueError("Unknown recursive discovery contract")
    revision_service = closure_session.get("revision_service_version", 0)
    if type(revision_service) is not int or revision_service not in (0, 3, 4) or revision_service and discovery_version < 6:
        raise ValueError("Unknown revision service contract")
    future_version = closure_session.get("future_distinction_version", 0)
    if (any(type(v) is not int or v not in (0, 1) for v in (joint_count_version, rebound_version, future_version))
            or joint_count_version and closure_session.get("count_dependency_version") != 2
            or rebound_version and closure_session.get("effect_preparation_version") not in (4, 5)):
        raise ValueError("Unsupported joint count, recheck or shared-command conflict protocol")
    if any(type(v) is not int or v not in (0, 1) for v in (
            prefix_version, repair_version, attribution_version, deadline_version)):
        raise ValueError("Unsupported projection horizon or guard repair contract")
    scalar_version = closure_session.get("scalar_work_version", 0)
    activation = closure_session.get("meter_activation_version", 0)
    if type(activation) is not int or activation not in (0, 1, 2, 3) or activation and scalar_version != 2:
        raise ValueError("Unsupported meter activation protocol")
    from scripts.v21_numeric_history import history_version as numeric_history_version
    numeric_history = numeric_history_version(closure_session)
    guard_cover_version = closure_session.get("numeric_guard_cover_version", 0)
    if (type(scalar_version) is not int or scalar_version not in (0, 1, 2)
            or type(guard_cover_version) is not int or guard_cover_version not in (0, 1)
            or numeric_history and not guard_cover_version
            or guard_cover_version and not distinctions.version):
        raise ValueError("Unsupported numerical work or guard derivation contract")
    count_sources = closure_session.get("count_expression_reads_version", 0)
    relevance_version = closure_session.get("numeric_relevance_version", 0)
    if (type(relevance_version) is not int or relevance_version not in (0, 1)
            or relevance_version and count_sources != 1):
        raise ValueError("Unsupported numeric relevance protocol")
    definition_pair_state = {}
    demand_versions = {key: closure_session.get(key, 0) for key in (
        "numeric_role_demand_version", "count_branch_demand_version", "count_guard_plan_version", "count_partition_version", "count_plan_version", "count_pair_version", "count_capability_version")}
    if (any(type(flag) is not int or flag not in (0, 1) or (flag and not relevance_version)
            for flag in demand_versions.values())
            or demand_versions["count_capability_version"] and not demand_versions["count_pair_version"]
            or demand_versions["count_pair_version"] and not demand_versions["count_plan_version"]
            or demand_versions["count_plan_version"] and not demand_versions["count_partition_version"]
            or demand_versions["count_partition_version"] and not demand_versions["count_guard_plan_version"]
            or demand_versions["count_guard_plan_version"] and not demand_versions["count_branch_demand_version"]
            or demand_versions["count_branch_demand_version"] and closure_session.get("meter_activation_version") != 3):
        raise ValueError("Unsupported pre-generation demand protocol")
    if (type(count_sources) is not int or count_sources not in (0, 1)
            or count_sources and guard_cover_version != 1):
        raise ValueError("Unsupported count expression source protocol")
    guard_readings = []
    cost_version = closure_session.get("query_cost_version", 0)
    if type(cost_version) is not int or cost_version not in (0, 1):
        raise ValueError("Unsupported public query cost contract")
    join_version = closure_session.get("join_dependency_version", 0)
    if type(join_version) is not int or join_version not in (0, 1, 2) or join_version and not cost_version:
        raise ValueError("Unsupported guard join dependency version")
    accounting = Evidence() if cost_version and (measure_costs or join_version) else None
    confirmed_sequences = {}
    scoped_control_ranking_version=closure_session.get("scoped_control_ranking_version",0)
    if type(scoped_control_ranking_version) is not int or scoped_control_ranking_version not in (0,1):
        raise ValueError("Unsupported scoped control ranking version")
    scoped_control_ranking=scoped_control_ranking_version==1 and not closure_session.get("frozen",False)
    open_query_version = closure_session.get("open_query_rechecks_version", 0)
    if type(open_query_version) is not int or open_query_version not in (0, 1, 2):
        raise ValueError("Unsupported open query recheck version")
    open_readers = {} if open_query_version else None
    image_version=closure_session.get("relation_image_version",0)
    if type(image_version) is not int or image_version not in (0,1):
        raise ValueError("Unsupported relation image version")
    base_version=closure_session.get("base_model_service_version",0)
    if type(base_version) is not int or base_version not in (0,1):
        raise ValueError("Unsupported base model service version")
    typed_outputs_version=closure_session.get("typed_output_revalidation_version",0)
    if type(typed_outputs_version) is not int or typed_outputs_version not in (0,1,2):
        raise ValueError("Unsupported typed output revalidation version")
    projected_qualification_version=closure_session.get("projected_effect_qualification_version",0)
    if type(projected_qualification_version) is not int or projected_qualification_version not in (0,1):
        raise ValueError("Unsupported projected effect qualification version")
    receipt_successor_version=closure_session.get("projected_receipt_successor_version",0)
    if type(receipt_successor_version) is not int or receipt_successor_version not in (0,1,2,3):
        raise ValueError("Unsupported projected receipt successor version")
    public_goal_plan_version=closure_session.get("public_goal_plan_version",0)
    joint_outputs = {} if public_goal_plan_version == 3 else None
    if type(public_goal_plan_version) is not int or public_goal_plan_version not in (0,1,2,3):
        raise ValueError("Unsupported public goal plan contract")
    public_goal_binding_version = closure_session.get("public_goal_binding_version", 0)
    if type(public_goal_binding_version) is not int or public_goal_binding_version not in (0, 1):
        raise ValueError("Unsupported public goal binding contract")
    selected_goal_graph = None
    typed_control_sources=closure_session.get("cognitive_closure_version",0)>=30 and not closure_session["frozen"]
    typed_control_validation_version=closure_session.get("typed_control_validation_version",0)
    if type(typed_control_validation_version) is not int or typed_control_validation_version not in (0,1,2):
        raise ValueError("Unsupported typed effect control validation version")
    effect_control_evidence = EffectControlEvidence() if typed_control_sources and typed_control_validation_version else None
    joint_control_receipt = typed_control_validation_version >= 2
    typed_prediction_training_version=closure_session.get("typed_prediction_training_version",0)
    if type(typed_prediction_training_version) is not int or typed_prediction_training_version not in (0,1):
        raise ValueError("Unsupported typed prediction training version")
    require_training_ancestry=typed_control_sources and typed_prediction_training_version==1
    parent_prediction_comparison_version=closure_session.get("parent_prediction_comparison_version",0)
    if type(parent_prediction_comparison_version) is not int or parent_prediction_comparison_version not in (0,1):
        raise ValueError("Unsupported parent prediction comparison version")
    require_parent_comparisons=require_training_ancestry and parent_prediction_comparison_version==1
    stationary_spatial_version=closure_session.get("stationary_spatial_effect_version",0)
    if type(stationary_spatial_version) is not int or stationary_spatial_version not in (0,1):
        raise ValueError("Unsupported stationary spatial effect version")
    residual_omission_version=closure_session.get("residual_omission_contract",0)
    if type(residual_omission_version) is not int or residual_omission_version not in (0,1,2,3,4):
        raise ValueError("Unsupported residual omission contract version")
    residual_omissions=typed_control_sources and residual_omission_version in (1,2,3,4)
    residual_omission_experiments=residual_omissions and residual_omission_version in (2,3,4)
    residual_routes={} if residual_omission_experiments and residual_omission_version in (3,4) else None
    effect_dependencies=closure_session.get("effect_read_dependencies_version",0)
    effect_read_grouping=closure_session.get("effect_read_grouping_version",0)==1
    action_object_version=closure_session.get("action_object_contract_version",0)
    stability_version=stability_contract(closure_session)
    from scripts.v21_command_domains import CommandDomains
    command_domains = CommandDomains() if (stability_version and closure_session.get("control_routing_version") == 1
        and closure_session.get("scoped_use_version", 0) in (3, 4) and not closure_session["frozen"]) else None
    sequence_phase_version=closure_session.get("sequence_phase_dependency_version",0)
    if type(sequence_phase_version) is not int or sequence_phase_version not in (0,1):
        raise ValueError("Unsupported sequence phase dependency version")
    if type(action_object_version) is not int or action_object_version not in (0,1,2,3,4,5,6):
        raise ValueError("Unsupported action–object contract version")
    if action_object_version == 6 and closure_session.get("cognitive_closure_version", 0) < 28:
        raise ValueError("Separated learning evidence requires signed change ledgers")
    spatial_start_version=closure_session.get("spatial_start_version",0)
    from scripts.v21_level_handoffs import LevelHandoffs
    handoffs = LevelHandoffs() if closure_session.get("scoped_use_version", 0) >= 2 else None
    from scripts.v21_stationary_opportunities import StationaryCensus
    stationary = StationaryCensus(closure_session.get("stationary_opportunity_version", 0))
    from scripts.v21_scope_rotation import rotation_version
    rotation = rotation_version(closure_session)
    from scripts.v21_literal_routes import routing_version
    literal_routing = routing_version(closure_session)
    if stationary.version and spatial_start_version != 4:
        raise ValueError("Stationary opportunity audit requires spatial proposal version 4")
    from scripts.v21_contact_boundary import ContactSurveyHistory
    contact_receipts = {}
    contact_history = ContactSurveyHistory()
    if type(spatial_start_version) is not int or spatial_start_version not in (0,1,2,3,4):
        raise ValueError("Unsupported spatial experiment start protocol")
    visual_preparation_version=closure_session.get("visual_preparation_version",0)
    if type(visual_preparation_version) is not int or visual_preparation_version not in (0,1,2):
        raise ValueError("Unsupported visual preparation version")
    previous_visual_preparation, visual_continuation_events, terminal_visual_offers = None, [], []
    phase_response_version=closure_session.get("phase_response_contract_version",0)
    if type(phase_response_version) is not int or phase_response_version not in (0,1,2):
        raise ValueError("Unsupported ordered phase contract version")
    receipt_endpoint_reuse_version=closure_session.get("receipt_endpoint_reuse_version",0)
    if (type(receipt_endpoint_reuse_version) is not int or receipt_endpoint_reuse_version not in (0,1)
            or receipt_endpoint_reuse_version and not (phase_response_version and action_object_version)):
        raise ValueError("Unsupported receipt endpoint reuse version")
    if type(effect_dependencies) is not int or effect_dependencies not in (0,1,2,3,4,5,6,7,8):
        raise ValueError("Unsupported effect read dependency version")
    effect_read_origins={}
    effect_choices=closure_session.get("effect_choice_rechecks_version",0)
    if (type(effect_choices) is not int or effect_choices not in (0,1,2,3,4) or
            effect_choices and effect_dependencies<2 or effect_choices>=2 and effect_dependencies<5
            or effect_choices>=3 and (open_query_version<2 or not tracked)):
        raise ValueError("Unsupported effect choice recheck version")
    if effect_dependencies == 8 and (not joint_control_receipt or effect_choices != 4):
        raise ValueError("Joint proof refresh requires complete same-event confirmation and choice review")
    effect_impact_audit=(EffectDependencyAudit(track_choices=effect_choices>=1,same_receipt=effect_dependencies>=3,
                                             alternative_controls=effect_dependencies>=4,primary_controls=effect_dependencies>=5,
                                             complete_choices=effect_choices>=2,
                                             preserve_alternative_joint_ports=effect_dependencies>=6,
                                             include_planned_control=effect_dependencies>=7,
                                             link_recomputations=effect_choices>=3,
                                             match_adopted_choices=effect_choices>=4,
                                             joint_control_receipt=joint_control_receipt, track_joint=effect_dependencies == 8)
                         if effect_dependencies>=2 and not closure_session["frozen"] else None)
    effect_choice_history=[]
    frontier_coverage=CoverageHistory() if closure_session.get("cognitive_closure_version",0)>=9 and not closure_session["frozen"] else None
    survey_version = closure_session.get("survey_history_version", 0)
    if type(survey_version) is not int or survey_version not in (0, 1):
        raise ValueError("Unsupported survey history protocol")
    frontier_preparation_version=closure_session.get("frontier_preparation_version",0)
    if type(frontier_preparation_version) is not int or frontier_preparation_version not in (0,1,2):
        raise ValueError("Unsupported frontier preparation version")
    projected_distinction_version=closure_session.get("projected_distinction_version",0)
    if type(projected_distinction_version) is not int or projected_distinction_version not in (0,1,2,3,4,5,6,7,8):
        raise ValueError("Unsupported projected distinction version")
    resume_projected_distinctions=projected_distinction_version>=3 and not closure_session["frozen"]
    review_projected_successors=projected_distinction_version>=4
    learn_projected_changes=projected_distinction_version>=5 and not closure_session["frozen"]
    role_binding_version=closure_session.get("role_binding_version",0)
    if type(role_binding_version) is not int or role_binding_version not in (0,1,2,3,4):
        raise ValueError("Unsupported motion-role experiment version")
    role_binding_history={}
    click_binding_version=closure_session.get("click_binding_version",0)
    if type(click_binding_version) is not int or click_binding_version not in (0,1):
        raise ValueError("Unsupported click binding version")
    click_coordinates=defaultdict(set)
    click_confirmations, click_phases=Counter(), Counter()
    preparation_version=closure_session.get("effect_preparation_version",1)
    if type(preparation_version) is not int or preparation_version not in (1,2,3,4,5):
        raise ValueError("Unsupported effect preparation contract")
    joint_version=closure_session.get("joint_distinction_version",0)
    if type(joint_version) is not int or joint_version not in (0,1,2):
        raise ValueError("Unsupported joint distinction contract")
    literal_distinction_version=closure_session.get("literal_distinction_version",0)
    if type(literal_distinction_version) is not int or literal_distinction_version not in (0,1):
        raise ValueError("Unsupported literal distinction version")
    service_vote_version=closure_session.get("service_vote_version",0)
    if type(service_vote_version) is not int or service_vote_version not in (0,1):
        raise ValueError("Unsupported serviceable question vote version")
    new_control_version=closure_session.get("control_use_collection_version",0)
    new_comparison_version=closure_session.get("action_comparison_version",0)
    coverage_service_version=closure_session.get("coverage_service_version",0)
    if (type(new_control_version) is not int or new_control_version not in (0,1,2) or
            type(new_comparison_version) is not int or new_comparison_version not in (0,1,2,3) or
            type(coverage_service_version) is not int or coverage_service_version not in (0,1)):
        raise ValueError("Unsupported ordinary comparison or control collection version")
    deadline_enabled = (deadline_version == service_vote_version == coverage_service_version == 1
                        and new_comparison_version == 3 and not closure_session.get("frozen", False))
    from tests.bench.v14_program_process import Fairness
    source_route_version = closure_session.get("source_route_version", 0)
    if (type(source_route_version) is not int or source_route_version not in (0, 1)
            or source_route_version and (not deadline_enabled or closure_session.get("motion_experiment_version") != 2)):
        raise ValueError("Unsupported source comparison contract")
    from scripts.v21_motion_priority import MotionPriorities, check_session as check_priority_session
    check_priority_session(runtime_options if closure_tracked and (public / "agent.toml").is_file() else {},
                           closure_session)
    priority_reads = MotionPriorities(closure_session, scoped_audit)
    from scripts.v21_guard_readers import request as guard_request, audit as audit_receipt_guards
    guard_requests = []
    policy_evidence_version = closure_session.get("policy_evidence_version", 0)
    if (type(policy_evidence_version) is not int or policy_evidence_version not in (0, 1)
            or policy_evidence_version and not source_route_version):
        raise ValueError("Unsupported policy confirmation protocol")
    information_version = closure_session.get("information_route_version", 0)
    if (type(information_version) is not int or information_version not in (0, 1)
            or information_version and not source_route_version):
        raise ValueError("Unsupported information comparison protocol")
    source_history = Fairness() if source_route_version else None
    source_evidence = Evidence() if source_route_version else None
    prepared_experiments={}
    projected_continuations=[]
    projected_refutations={} if review_projected_successors else None
    projected_successor_reviews=[]
    probe_refutations=set()
    carrier_version=closure_session.get("history_input_carrier_version",0)
    if type(carrier_version) is not int or carrier_version not in (0,1,2):
        raise ValueError("Unknown history carrier version")
    ordered_version=closure_session.get("ordered_control_version",0)
    if type(ordered_version) is not int or ordered_version not in (0,1):
        raise ValueError("Unsupported ordered control session contract")
    projection_version=closure_session.get("history_projection_version",0)
    if (type(projection_version) is not int or projection_version not in (0,1,2) or
            projection_version and carrier_version != 2):
        raise ValueError("Unknown history projection protocol")
    refinement_version=closure_session.get("policy_conflict_refinement_version",0)
    if type(refinement_version) is not int or refinement_version not in (0,1,2,3):
        raise ValueError("Unsupported policy conflict refinement")
    projected_separators=set()
    projected_learning_history=[]
    final_progress = None
    if closure_tracked:
        head = (json.loads(read_public_file(public,Path("learning/cognitive-current.json"))[0])
                if window_snapshot is None else audit_head)
        final_progress = json.loads(public_blob(public,head["manifest"]))["cognitive_progress"]
    remaining = final_progress["open"] if final_progress else {}
    numeric_dispatch = None
    if guard_cover_version:
        from scripts.v18_numeric_dispatch import NumericDispatchAudit
        if not closure_tracked:
            raise ValueError("Numerical guard auditing needs committed dispatch snapshots")
        numeric_dispatch = NumericDispatchAudit(public, head["manifest"], remaining, window_snapshot)
    closure_counts = Counter(dict.fromkeys(("N","L","R","T","F","O"),0))
    closure_sources,closure_verdicts = {},[]
    ordinal = {}
    if closure_tracked:
        ordinary = 0
        for path in paths:
            e=json.loads(path.read_bytes())
            ordinary+=bool(e["action"]["id"])
            ordinal[e["sequence"]]=ordinary

    @lru_cache(maxsize=32)
    def receipt(ref):
        source=json.loads((public/"events"/(ref+".json")).read_bytes())
        return source, public_response(public,source)
    @lru_cache(maxsize=1)
    def physical_factors():
        from tests.bench.v14_construction_process import compressions

        verified={}
        for run in compressions(public).get("exact_join_workload",()):
            suggestions={s["id"]:s for s in run["suggestions"] if s["id"] in run["verified_suggestions"]}
            for suggestion,problem in run["routed"]:
                if suggestion in suggestions:
                    record=suggestions[suggestion]
                    verified[suggestion,problem,record["request"]]=record
        return verified
    read_output_proof=output_observation_proofs(public)
    frozen_construction_proof=construction_proofs_by_dispatch(public, receipt=receipt)
    @lru_cache(maxsize=32)
    def guard_method_certificate(ref):
        from tests.bench.v14_numeric_process import guard_method_packet

        return guard_method_packet(public, ref)
    joint_certificate=typed_joint_certificate_reader(public,receipt,output_proofs=read_output_proof)
    @lru_cache(maxsize=64)
    def validate_residual_proof(ref, digest, origin):
        from tests.bench.v14_numeric_process import verified_typed_source

        proof=read_output_proof(ref,digest,origin)
        verified_typed_source(public,proof,[s["event"] for s in proof["samples"]],ref,
                              output_proofs=read_output_proof,joint_certificate=joint_certificate)
    @lru_cache(maxsize=32)
    def decision_at(ref):
        command=receipt(ref)[0]["command_ref"]
        return json.loads(read_public_file(public, Path("decisions") / (command + ".json"))[0])
    @lru_cache(maxsize=2)
    def effect_decision_at(ref):
        return expand_public_decision(public, decision_at(ref))
    @lru_cache(maxsize=4)
    def effect_check_at(ref):
        command=json.loads(read_public_file(public, Path("events")/(ref+".json"))[0])["command_ref"]
        return read_public_check(public, command+".json")
    numeric_evidence_at = source_evidence_reader(effect_check_at, maxsize=32)
    circuit_learning=closure_session.get("cognitive_closure_version",0)>=13 and not closure_session["frozen"]
    effect_learning=closure_session.get("cognitive_closure_version",0)>=21 and circuit_learning
    public_output_learning=closure_session.get("cognitive_closure_version",0)>=31 and circuit_learning
    observation_learning=closure_session.get("cognitive_closure_version",0)>=27 and not closure_session["frozen"]
    from scripts.v14_public_windows import confirmed_binary_forecasts, binary_group_scores, control_group_outcomes

    forecasts = {}
    def forecast_audit(event,prediction,verified):
        scores = confirmed_binary_forecasts(prediction,verified,event,control_groups)
        if scores:
            forecasts[event["event_id"]] = scores

    from scripts.v21_information_routes import InformationAudit
    information_audit = InformationAudit(public, receipt, information_version)
    circuits=circuit_question_verifier(public,receipt,include_learning=circuit_learning,forecast_audit=forecast_audit)
    circuit_answer,check_circuit_learning=circuits if circuit_learning else (circuits,None)
    history_answer=history_question_verifier(public,receipt)
    effect_preparations = (EffectPreparationAudit(tomllib.loads((public/"agent.toml").read_text()),
                                                   version=preparation_version, rebound_refinement_version=rebound_version)
                           if new_comparison_version == 3 and not closure_session["frozen"] else None)
    bind_public_goals = (public_goal_binding_version == 1 and public_goal_plan_version == 3
                         and effect_preparations is not None and effect_preparations.enabled)
    for path in paths:
        raw = path.read_bytes()
        event = json.loads(raw)
        response = public_response(public,event)
        ref = event["event_id"]
        check_command_binding(public,event,game,previous=previous)
        published = (public / "events" / (ref + ".json")).stat().st_mtime_ns
        published_interval = (published - prior_published) / 1e9 if prior_published is not None and published > prior_published else None
        prior_published = published
        if opening is not None and published >= opening:
            if not startup:
                startup["supervisor_lock_to_confirmed_reset_seconds"] = (published - opening) / 1e9
            if event["action"]["id"] and "supervisor_lock_to_first_confirmed_action_seconds" not in startup:
                startup["supervisor_lock_to_first_confirmed_action_seconds"] = (published - opening) / 1e9
        command = event["command_ref"]
        sent = json.loads((public / "commands" / (command + ".json")).read_bytes())
        action = event["action"]
        if action["id"] and closure_session.get("raw_action_dispatch_version")==1 and "dispatch" not in event:
            raise ValueError("Ordinary confirmation lost its formal dispatch evidence")
        if not action["id"] and frontier_coverage is not None:
            frontier_coverage.previous=None
        if not action["id"]:
            if inventory is not None:
                inventory.reset(event)
            if closure_session.get("scoped_use_version") == 4 and not closure_session["frozen"]:
                attempt = public / "attempts" / (command + ".json")
                stopped = json.loads(attempt.read_bytes()) if attempt.exists() else {}
                scoped_audit.reset(event, stopped.get("goal_interruption"), stopped.get("motion_interruption"))
            action_effect_tasks.reset()
            effect_invention.reset()
            response_operator.reset(previous[1] if previous else None, response, event)
            contact_history.reset()
            stationary.reset(previous[1] if previous else None, response)
            producer_audit.reset()
            query_heads.clear()
            selected_goal_graph = None
            if effect_preparations is not None:
                effect_preparations.reset()
            before_control_outputs=[]
            previous_visual_preparation=None
        assert sent["completion"] == "confirmed" and sent["event_id"] == ref and sent["sequence"] == event["sequence"]
        assert sent["request_sha256"] == event["request_sha256"] and sent["response_blob"] == event["response_blob"]
        assert response["game_id"] == event["version_refs"]["game"] == game
        assert response["action_input"]["id"] == action["id"]
        reset_count += action["id"] == 0
        if sequence_phase_version and sequence_phase_corpus:
            sequence_phase_confirmations.append((event,response))
        receipt_hashes.append(dict(event=ref, descriptor_sha256=hashlib.sha256(raw).hexdigest(),command=command,
                                   request_sha256=event["request_sha256"], response_sha256=event["response_blob"],frames=event["frame_count"]))
        assert event["before_ref"] == (previous[0]["event_id"] if previous else None)
        grounding = public / "grounding" / (ref + ".json")
        if tracked and not grounding.is_file():
            raise ValueError("Confirmed receipt lacks completed source semantics")
        if grounding.is_file():
            raw_grounding = grounding.read_bytes()
            artifact = json.loads(raw_grounding)
            if tracked:
                _,epoch = checked_source_epoch(public,event,raw_grounding,allow_open=ref in remaining)
                if artifact.get("source_semantics") is None:
                    raise ValueError("Verified source epoch lacks its executable relation")
            if artifact.get("source_semantics") is not None:
                if artifact["event"]!=ref or artifact["response_blob"]!=event["response_blob"]:
                    raise ValueError("Source semantics is detached from the original receipt")
                source_semantics.update(audit_receipt_semantics(event,response,previous,artifact["source_semantics"]))
                source_semantics["events"] += 1
        if session is None or (action["id"] == 0 and response.get("full_reset") is True):
            assert action["id"] == 0 and response["levels_completed"] == 0
            session = response["guid"]
            if effect_control_evidence is not None:
                effect_control_evidence.start_session(ref)
        else:
            assert session == response["guid"]
            if action["id"] == 0:
                assert response.get("full_reset") is False
        if action["id"] != 0:
            prior = previous[1]
            assert action["id"] in prior["available_actions"]
            if action["id"] == 6:
                for k in ("x", "y"):
                    assert 0 <= action[k] < 64 and action[k] == response["action_input"]["data"][k]
            frame = prior["frame"][-1]
            context = (int(prior["levels_completed"]), (len(frame), len(frame[0])), hashlib.sha256(
                bytes(v for row in frame for v in row)).hexdigest(), tuple(sorted(prior["available_actions"])))
            available.add(context)
            binding_key = (context, action["id"], action.get("x"), action.get("y"))
            first_binding = binding_key not in attempted
            attempted.add(binding_key)
            decision_bytes = (public / "decisions" / (command + ".json")).read_bytes()
            decision, prediction = read_public_decision_and_prediction(public, command + ".json", decision_bytes=decision_bytes)
            from scripts.v21_dispatch_contract import raw_measurement
            scoped_dispatch = checked_dispatch_uses(closure_session, decision, event, frozen_construction_proof)
            raw_dispatch = raw_measurement(closure_session, decision, prediction)
            producer_audit.consume(decision, event, prior, response, raw_dispatch)
            registered_probe = raw_dispatch and "isolated_probe" in decision
            source_continuations = set()
            if (type(decision.get("motion_priority_version", 0)) is not int
                    or decision.get("motion_priority_version", 0) != priority_reads.version
                    or ("motion_priority" in decision and (registered_probe or not priority_reads.version))):
                raise ValueError("Unregistered motion priority intervention")
            if (type(decision.get("source_route_version", 0)) is not int
                    or decision.get("source_route_version", 0) != source_route_version
                    or ("source_replay" in (decision.get("task_arbitration") or {}) and
                        (registered_probe or not source_route_version))):
                raise ValueError("Unregistered experiment source comparison")
            if (type(decision.get("dispatch_inventory_version", 0)) is not int
                    or decision.get("dispatch_inventory_version", 0) != inventory_version
                    or ("dispatch_inventory" in decision) != bool(inventory_version)):
                raise ValueError("Dispatch lost its original candidate ledger")
            if (type(decision.get("metered_motion_version", 0)) is not int
                    or decision.get("metered_motion_version", 0) != motion_version):
                raise ValueError("Dispatch changed its metered motion protocol")
            if (type(decision.get("motion_experiment_version", 0)) is not int
                    or decision.get("motion_experiment_version", 0) != experiment_version):
                raise ValueError("Dispatch changed its return experiment protocol")
            if (type(decision.get("motion_application_version", 0)) is not int
                    or decision.get("motion_application_version", 0) != application_version):
                raise ValueError("Dispatch changed its applied motion protocol")
            checked_action_object_contract_version(decision, action_object_version)
            check_stability_dispatch(decision, stability_version)
            source_review = closure_session.get("context_source_version", 0)
            if (type(source_review) is not int or source_review not in (0, 1)
                    or type(decision.get("context_source_version", 0)) is not int
                    or decision.get("context_source_version", 0) != source_review
                    or source_review and closure_session.get("confirmation_source_version") not in (1, 2)):
                raise ValueError("Unversioned context source review")
            family_version = closure_session.get("family_audit_version", 0)
            if (type(family_version) is not int or family_version not in (0, 1)
                    or type(decision.get("family_audit_version", 0)) is not int
                    or decision.get("family_audit_version", 0) != (0 if closure_session["frozen"] else family_version)):
                raise ValueError("Unregistered joint planning search log")
            proof_version = closure_session.get("control_object_proof_version", 0)
            if (type(proof_version) is not int or proof_version not in (0, 1) or
                    type(decision.get("control_object_proof_version", 0)) is not int or
                    decision.get("control_object_proof_version", 0) != proof_version or proof_version and not stability_version):
                raise ValueError("Invalid object control proof version")
            if (type(decision.get("numeric_relevance_version", 0)) is not int
                    or decision.get("numeric_relevance_version", 0) != relevance_version):
                raise ValueError("Numeric relevance protocol changed during dispatch")
            if any(type(decision.get(key, 0)) is not int or decision.get(key, 0) != flag
                   for key, flag in demand_versions.items()):
                raise ValueError("Pre-generation demand protocol changed during dispatch")
            if demand_versions["count_pair_version"]:
                from scripts.v21_count_settlement import verify_count_settlement
                if (public / "learning/online-resumes" / (command + ".json")).is_file():
                    definition_pair_state.clear()
                # An independent measurement creates no count-plan maintenance.
                # Keep the previous real consumer unless the process restarted.
                if not registered_probe:
                    verify_count_settlement(definition_pair_state, decision, frame=prior["frame"][-1])
            if (type(decision.get("count_expression_reads_version", 0)) is not int
                    or decision.get("count_expression_reads_version", 0) != count_sources):
                raise ValueError("Count expression source protocol changed during dispatch")
            replication = closure_session.get("spatial_replication_version", 0)
            if (type(replication) is not int or replication not in (0, 1)
                    or type(decision.get("spatial_replication_version", 0)) is not int
                    or decision.get("spatial_replication_version", 0) != replication
                    or replication and (not proof_version or closure_session.get("confirmation_source_version") not in (1, 2)
                                        or closure_session.get("control_use_collection_version") != 2)):
                raise ValueError("Invalid spatial replication protocol")
            verify_endpoint_reuses = receipt_endpoint_reuse_at_dispatch(decision, closure_session)
            raw_check = read_public_file(public, Path("checks") / (command + ".json"))[0]
            decision_digest = hashlib.sha256(decision_bytes).hexdigest()
            if "paid_check_version" in closure_session or "paid_check_version" in decision:
                checked_payment_seal(public, closure_session, decision, event, decision_digest,
                                hashlib.sha256(raw_check).hexdigest())
                if closure_session.get("paid_check_version") == 1:
                    if command in paid_commands:
                        raise ValueError("Duplicate paid command")
                    paid_commands.add(command)
            check = json.loads(raw_check)
            del raw_check
            check = expand_effect_verdicts(check, decision.get("effect_declarations", ()), decision_digest)
            if (type(decision.get("control_components_version", 0)) is not int
                    or decision.get("control_components_version", 0) != (0 if closure_session["frozen"] else components_version)):
                raise ValueError("Control component contract changed across dispatch")
            from scripts.v21_control_components import checked_control_components
            checked_control_components(decision, check, event, prior, response)
            from scripts.v21_phase_partitions import checked_partitions
            partitions.extend(checked_partitions(closure_session, decision, event, prior, response, check))
            observation_audit.verify(closure_session, decision, prediction, check, event, prior, response)
            exact_audit.verify(closure_session, decision, prediction, check, event, prior, response)
            role_programs.observe(event, check)
            if closure_session.get("cognitive_closure_version", 0) >= 29 or any(
                    k in check for k in ("control_qualification", "control_qualifications")):
                record_confirmation_group(control_groups, event, decision, check, receipt)
                if replay_groups is not None and check.get("repeat_confirmation") is not None:
                    # Only a checked receipt can supply evidence to a fresh read-only replay.
                    replay_groups[ref] = control_groups[ref]
            check_source_capability(closure_session.get("source_capability_version", 0), control_groups,
                                    ref, decision, check, derivations=closure_session.get("origin_derivations_version", 0))
            query_obligations=decision.get("abstract_query_obligations")
            if query_obligations != check.get("abstract_query_obligations"):
                raise ValueError("Receipt settlement changed the frozen abstraction queries")
            if query_obligations is not None and any(
                    row["before_ref"]!=event["before_ref"] or row["gap"]["action"] is not None or
                    row["gap"]["reason"] not in ("query_disagreement", "no_public_distinguishing_command",
                                                 "common_policy_conflict", "open_policy_contrast", "joint_lift_conflict")
                    for row in query_obligations):
                raise ValueError("An unresolved abstraction query claimed a dispatch or another prefix")
            from scripts.v21_lift_conflicts import checked_lift_dispatch
            checked_lift_dispatch(decision, event, cursors=lift_cursors)
            if decision.get("lift_comparisons"):
                from scripts.v21_lift_dimensions import checked_lift_comparisons
                checked_lift_comparisons(decision, prediction, event, prior, receipt, effect_check_at)
            for row in query_obligations or ():
                checked_future_abstraction(row["gap"], prior)
            if query_obligations or (decision.get("policy") or {}).get("scene_distinction"):
                from scripts.v21_scene_dimensions import checked_scene_dimensions
                checked_scene_dimensions(decision, prediction, event, prior, receipt, effect_check_at)
            if (closure_session.get("action_domain_coverage_version") == 1 and not closure_session["frozen"]
                    and decision.get("action_domain_coverage_version") != 1):
                raise ValueError("Ordinary action omitted its frozen coverage contract")
            if closure_session.get("indexed_residual_version", 0) >= 1 and not closure_session["frozen"]:
                source_semantics["indexed_construction_questions"] += checked_transient_questions(
                    event, prior, response, check["public_relation_feedback"]["residual_questions"])
            assert check["event_ref"] == ref and decision["before_ref"] == previous[0]["event_id"]
            assert decision["action"] == action == check["action"]
            sources[(decision.get("task_arbitration") or {}).get("choice", {}).get("source", decision.get("reason", "unknown"))] += 1
            if not wall_times:
                from scripts.v18_startup_costs import startup_costs
                startup["first_dispatch"] = startup_costs(
                    public, event, command, decision.get("confirmed_to_decision_seconds"), check.get("round_trip_seconds"))
            wall_times.append({"event": ref, "action":action, "durable_receipt_to_receipt_seconds": published_interval,
                               "confirmed_to_decision_seconds": decision.get("confirmed_to_decision_seconds"),
                               "decision_seconds": decision.get("decision_seconds"),
                               "transport_round_trip_seconds": check.get("round_trip_seconds")})
            for stage, elapsed in decision.get("timing_seconds", {}).items():
                assert elapsed >= 0
                timing.setdefault(stage, []).append(elapsed)
            if response["levels_completed"] > prior["levels_completed"]:
                levels.append({"event": ref, "from": prior["levels_completed"], "to": response["levels_completed"]})
            evidence = check.get("evidence", {})
            relation = check.get("public_relation_feedback") or {}
            verify_slot_probes(closure_session, decision, slot_sources, prior, response_operator.history)
            verify_plans(closure_session, decision, slot_sources, prior, response_operator.history)
            verify_pulse_probes(closure_session, decision, prior, response_operator.history, response_operator.guides)
            if relation.get("public_outcome"):
                observe_outcome(slot_sources, relation["public_outcome"], event, receipt)
            raw_context = response_context(prior)
            click_grid = {} if command_domains is not None else None
            click_trace=checked_click_binding(decision,check,event,prior,response,required=click_binding_version==1,
                                              grid_report=click_grid)
            if click_trace is not None:
                kind=click_trace["selected"]["kind"]
                click_coordinates[kind].add((raw_context,*click_trace["selected"]["point"]))
                click_confirmations[kind]+=1
                click_phases.update(p["component"] for p in click_trace["phases"])
            binding_gain=None
            frontier_continuations={} if frontier_preparation_version==2 else None
            frontier_preparations=checked_frontier_preparations(decision,event,prior,response,receipt,
                frontier_coverage,frontier_scopes,required=frontier_preparation_version>=1,
                residual_routes=residual_routes,output_proofs=read_output_proof,validate_residual_proof=validate_residual_proof,
                allow_branches=residual_omission_version==4,continuations=frontier_continuations)
            if frontier_continuations is not None:
                checked_frontier_continuation(decision,check,event,frontier_preparations,frontier_continuations,residual_routes)
            role_bindings=checked_role_bindings(decision,check,event,prior,response,receipt,effect_check_at,
                frontier_coverage,frontier_scopes,role_binding_history,enabled=role_binding_version!=0,
                control_grants=control_grants if role_binding_version>=2 else None,clicked_roles=click_binding_version==1,
                joint_roles=role_binding_version>=3,recursive=role_binding_version>=4 and not closure_session["frozen"],
                action_objects=action_object_units if action_object_version>=5 else None,
                strict_origins=bool(closure_session.get("confirmation_source_version")))
            projected_preparation=any(c.get("projected_distinction") for c in decision.get("question_contracts", ()))
            projected_candidates=resume_projected_distinctions and any(
                (p.get("projected_distinction") or {}).get("previous") is not None
                for p in (decision.get("task_arbitration") or {}).get("candidates", ()))
            projected_review=review_projected_successors and (
                decision.get("projected_successor_reviews") or projected_refutations and (decision.get("projection")
                    or projected_distinction_version>=8 and any(p.get("preparation_probe")
                        for p in (decision.get("task_arbitration") or {}).get("candidates", ()))))
            route_arb = decision.get("task_arbitration") or {}
            if "literal_comparisons" in route_arb and literal_routing != routing_version(route_arb):
                raise ValueError("Literal routing contract changed after session start")
            expected_rotation = rotation if route_arb.get("action_comparison_version") and not closure_session["frozen"] else 0
            if rotation_version(route_arb) != expected_rotation:
                raise ValueError("Comparison scope rotation changed after session start")
            route_dispatch = "effect_route_rejections" in route_arb
            route_claim = ("effect_route" in (decision.get("policy") or {}) or "effect_route" in (check.get("policy") or {})
                           or any("route" in (p.get("capability") or {})
                                  for p in (*route_arb.get("candidates", ()), *decision.get("question_contracts", ()))))
            if route_claim and not route_dispatch:
                raise ValueError("Unversioned experimental route")
            preparation_before=(preparation_history_version(prior,frontier_coverage,frontier_scopes)
                                if (projected_preparation or projected_candidates or projected_review or route_claim
                                    or route_arb.get("effect_route_rejections")
                                    or bind_public_goals and decision.get("public_goal_recheck")) else None)
            preparation_census=(preparation_receipt_reader(frontier_visits,receipt,event["sequence"],
                frontier_coverage,frontier_scopes)
                if projected_distinction_version>=7 and (projected_preparation or projected_candidates) else None)
            if (type(decision.get("history_projection_version",0)) is not int or
                    decision.get("history_projection_version",0) != projection_version):
                raise ValueError("History experiment changed its original dispatch version")
            arb = decision.get("task_arbitration") or {}
            if arb.get("preservation_requests") and (
                    type(arb.get("preservation_feedback_version",0)) is not int or
                    arb.get("preservation_feedback_version",0)!=closure_session.get("preservation_feedback_version",0)):
                raise ValueError("A preservation request changed its comparison protocol")
            history_transfers={}
            method_version = closure_session.get("binding_method_version", 0)
            study = bool(method_version and not closure_session["frozen"] and not registered_probe)
            if (type(method_version) is not int or method_version not in (0, 1, 2)
                    or study != ("binding_method" in decision) or study and frontier_coverage is None):
                raise ValueError("Binding discovery lost its original public scope")
            if frontier_coverage is not None:
                scope=frontier_scopes.get(raw_context,{"width":1,"receipts":False})
                if survey_version and "task_arbitration" in decision:
                    checked_survey_history(decision["task_arbitration"], frontier_coverage, raw_context, scope, receipt)
                if projection_version and "task_arbitration" in decision:
                    history_transfers=checked_history_transfer_offers(decision,frontier_coverage,raw_context,
                        scope,history_bases.get(raw_context),receipt,prior["available_actions"])
                frozen_coverage=decision.get("context_coverage")
                if frozen_coverage is not None and (frozen_coverage["history"]["scope"]!=scope or
                        ((check.get("coverage") or {}).get("domain") or {}).get("context_coverage") is None):
                    raise ValueError("Confirmed binding changed its frozen frontier scope")
                split = closure_session.get("coverage_predecessor_version", 0)
                if (type(split) is not int or split not in (0, 1)
                        or type(decision.get("coverage_predecessor_version", 0)) is not int
                        or decision.get("coverage_predecessor_version", 0) != split):
                    raise ValueError("Changed coverage predecessor protocol")
                if study:
                    if binding_methods is None:
                        binding_methods = BindingReplay(method_version)
                    binding_methods.verify(frontier_coverage, control_groups, scope, decision, prior, event, response)
                binding_gain=frontier_coverage.consume(event,decision,check,prior,response)
            visits = frontier_visits[raw_context]
            from scripts.v19_discovery import checked_suffix_offers
            context_bindings = checked_suffix_offers(decision, event, receipt, visits, discovery_version, context_registry)
            visits.append(ref)
            if (carrier_version==2 or "history_input_carrier_version" in decision) and (carrier_version!=2 or
                    type(decision.get("history_input_carrier_version")) is not int or
                    decision.get("history_input_carrier_version")!=carrier_version):
                raise ValueError("History scope search changed its original dispatch version")
            refinement = relation.get("history_refinement")
            history_input = None
            history_scope = frontier_scopes.get(raw_context, {"width":1,"receipts":False})
            history_distinction = checked_action_object_history_distinction(
                event, refinement, receipt, history_scope) if action_object_version>=5 else None
            if refinement and refinement["status"] == "refined":
                if closure_session.get("history_input_carrier_version",0)>=1 and not refinement.get("input_information_loss"):
                    raise ValueError("History refinement did not preserve its original information carrier")
                if refinement.get("input_information_loss") is not None:
                    history_input = frontier_information_observation(event,refinement,receipt,visits,history_scope,
                        require_carrier=carrier_version>=1,require_columns=carrier_version==2)
                    history_partitions.append(history_input)
                frontier_scopes[raw_context] = {"width":refinement["width"],"receipts":refinement["receipts"]}
            if projection_version and refinement and frontier_coverage is not None:
                history_bases.pop(raw_context,None)
                columns=(history_input or {}).get("column_cover")
                if columns and columns["status"]=="complete":
                    from tests.bench.v14_computation_process import digest as history_digest

                    basis=dict(kind="history_projection", cutoff=ref, before_scope=history_scope,
                               after_scope=frontier_scopes[raw_context], proof=history_digest(columns),
                               selected=[columns["columns"][i-1] for i in columns["proof"]["selected"]])
                    training=set(visits)
                    for sample in visits:
                        previous_ref=frontier_coverage.rows[sample][0]
                        _, suffix_refs=frontier_coverage.suffix(previous_ref,basis["after_scope"])
                        training.update(suffix_refs)
                        training.add(receipt(sample)[0]["before_ref"])
                    history_bases[raw_context]=(basis,tuple(sorted(training)))
            history_reinterpretations+=checked_endpoint_history_reinterpretations(
                event,relation,receipt,isolated_history=closure_session.get("endpoint_history_version")==1)
            coverage = check.get("coverage") or {}
            support,co_visible=None,[]
            binding=relation.get("binding")
            if action["id"]==6 and binding is not None:
                point=(action["x"],action["y"])
                assert tuple(binding["point"]) == point
                support,co_visible=selected_public_supports(prior["frame"][-1],point,selected_supports)
                assert support is not None
                selected_supports.add(support)
            future = check.get("effect_query_checks", [])
            new_uses = []
            earlier = set(expected_sources)
            prior_levels = {ref for ref, level in expected_sources.items() if level < prior["levels_completed"]}
            if prior_levels:
                statuses_by_definition = defaultdict(list)
                for row in future:
                    statuses_by_definition[row["definition"]].append(row["status"])
                for declaration in decision.get("effect_declarations", []):
                    read = set(declaration.get("reads", ()))
                    if read <= earlier and not read.isdisjoint(prior_levels):
                        definition = declaration["definition"]
                        new_uses.append({"definition": definition, "reads": sorted(read),
                                         "settled": statuses_by_definition.get(definition, [])})
            numeric_versions.append({(q["definition_version"],q["semantic_digest"],q["port"])
                                     for q in decision.get("effect_declarations", ()) if q.get("numeric_scope")})
            declared_by_ref = {q["query_ref"]:q for q in decision.get("effect_declarations", ()) if q.get("query_ref")}
            queries = [{"definition":q["definition"], "query":q.get("query_ref"), "channel":q["channel"], "status":q["status"],
                        "guard":declared_by_ref.get(q.get("query_ref"),{}).get("guard"), "context":q["context"],
                        "reads":declared_by_ref.get(q.get("query_ref"),{}).get("reads",[])} for q in future]
            arbitration = decision.get("task_arbitration") or {}
            control = (arbitration.get("choice") or {}).get("control") is True
            if prediction["created_before_command"] != {"command_id":command,"sequence":event["sequence"]} or prediction["action"]!=action:
                raise ValueError("Forecast belongs to a different command")
            from scripts.v21_queries import check_protocol
            check_protocol(closure_session, decision, raw_dispatch)
            receipt_dimensions.verify(closure_session, decision, check, event, prior, response)
            action_effect_tasks.verify(closure_session, decision, check, event, previous, response)
            effect_invention.verify(closure_session, decision, check, event, previous, response)
            response_operator.verify(closure_session, decision, check, event, prior, response, groups=control_groups)
            if raw_dispatch:
                from scripts.v21_queries import continuous
                if not continuous(event, prior, response):
                    query_heads.clear()
            from scripts.v18_rebound_preparation import check_rebound_contract
            check_rebound_contract(decision, check, enabled=bool(
                effect_preparations and effect_preparations.enabled and preparation_version >= 4 and not raw_dispatch),
                preparation_version=preparation_version)
            joint_methods.verify(closure_session, decision, check, event, prior, previous[0]["action"],
                                 control_groups, raw_dispatch=raw_dispatch)
            opportunities = None
            if check_control_routing(closure_session, arbitration, raw_dispatch):
                from scripts.v20_control import checked_action_opportunities
                opportunities = checked_action_opportunities(decision, event, prior)
            joint_contract = arbitration.get("joint_distinction_version", 0)
            if (type(joint_contract) is not int
                    or joint_contract != (joint_version if arbitration.get("action_comparison_version") else 0)):
                raise ValueError("Action comparison changed its joint distinction protocol")
            stationary_enabled = spatial_start_version == 4 and not raw_dispatch and not closure_session["frozen"]
            stationary.consume(decision, event, prior, response, check, receipt, enabled=stationary_enabled)
            checked_stationary_probe_review(decision, event, prior, receipt, enabled=stationary_enabled)
            checked_spatial_starts(decision,prior,set(transitions),
                                   0 if raw_dispatch or closure_session.get("frozen",False) else spatial_start_version,
                                   samples=contact_receipts, receipt=receipt)
            if (spatial_start_version == 4 and not raw_dispatch and not closure_session["frozen"]
                    and check.get("contact_feedback")):
                checked_contact_receipt(contact_receipts, event, prior, response, check["contact_feedback"], receipt)
            site_domain = None
            if spatial_start_version == 4 and not closure_session["frozen"]:
                site_domain = contact_history.before(event, decision, check, receipt, contact_receipts)
            contact_evidence = contact_receipts, site_domain
            if visual_preparation_version and not closure_session.get("frozen",False):
                frontier_experiments=visual_preparation_version>=2
                continued=checked_visual_continuations(decision,event,previous[0],prior,previous_visual_preparation,
                                                       required=not raw_dispatch,frontier_experiments=frontier_experiments)
                source_continuations.update(continued)
                visual_continuation_events.extend(dict(event=event["event_id"],question=q) for q in continued)
                terminal_visual_offers.extend(checked_terminal_visual_offers(decision,event,prior,previous_visual_preparation))
                previous_visual_preparation=checked_visual_preparation(decision,check,prediction,event,prior,response,receipt,
                                                                       frontier_experiments=frontier_experiments)
            if not closure_session.get("frozen",False) and not raw_dispatch and (
                    arbitration.get("action_comparison_version",0)!=new_comparison_version or
                    arbitration.get("control_use_collection_version",0)!=new_control_version or
                    arbitration.get("coverage_service_version",0)!=coverage_service_version):
                raise ValueError("Ordinary dispatch changed its comparison or control collection contract")
            reported_deadline = arbitration.get("experiment_deadline_version", 0)
            reported_service = arbitration.get("revision_service_version", 1)
            legacy = (1, 2) if discovery_version >= 6 else (1,)
            expected_service = ((1,) if raw_dispatch or closure_session.get("frozen", False)
                                else (revision_service,) if revision_service else legacy)
            if type(reported_service) is not int or reported_service not in expected_service:
                raise ValueError("Dispatch changed its revision service contract")
            if (type(reported_deadline) is not int or reported_deadline != int(deadline_enabled and not raw_dispatch)
                    or not reported_deadline and "deadline" in (arbitration.get("comparison") or {})):
                raise ValueError("Experiment rotation changed its frozen protocol")
            if reported_deadline and (type(arbitration["service_index"]) is not int
                                      or arbitration["service_index"] != len(ledger_events)):
                raise ValueError("Experiment rotation skipped or duplicated a settled receipt")
            probe_audit=checked_conflict_experiments(decision,query_obligations,refinement_version,future_version=future_version)
            if public_goal_plan_version >= 2 and not raw_dispatch and (
                    arbitration.get("planning_proofs") or decision.get("family_proofs") or probe_audit["problems"] or probe_audit.get("open_problems")):
                wall_times[-1]["checked_projection"] = checked_projected_sources(
                    decision, event, prior, receipt,
                    partition_visits=frontier_visits if receipt_successor_version>=3 else None,
                    joint_outputs=joint_outputs, prefix_version=prefix_version)
            if public_goal_plan_version == 3 and not (bind_public_goals and not raw_dispatch):
                from scripts.v14_control_qualification import checked_joint_goal_trace
                checked_joint_goal_trace(decision, event)
            if public_goal_plan_version >= 2 and "goal_plan" in (decision.get("policy") or {}):
                if "rank" not in decision["policy"]["goal_plan"]:
                    raise ValueError("The selected goal lacks a complete policy rank")
            receipt_checker = None
            if projected_qualification_version and typed_control_sources:
                if receipt_successor_version:
                    witnessed_successors = {}

                    def receipt_checker(witness, action, *, live=False, exact_target=False):
                        key = semantic_digest([witness, action, live, exact_target])
                        if key not in witnessed_successors:
                            witnessed_successors[key] = checked_receipt_successor(
                                witness, action, event, receipt, frontier_visits, live=live,
                                allow_partition=receipt_successor_version>=3, exact_target=exact_target)
                        return witnessed_successors[key]
                checked_projected_effect_controls(public,decision,prediction,event,typed_output_feedback,effect_decision_at,
                    include_head=typed_outputs_version>=2,receipt_checker=receipt_checker,
                    receipt_goal_outcome=(prior,response,check) if receipt_successor_version>=2 else None)
            if route_dispatch and (not effect_preparations or public_goal_plan_version < 2 or not receipt_checker
                                   or receipt_successor_version < 3 or typed_outputs_version < 2):
                raise ValueError("Experimental route lacks the public projection and scoped receipt protocols")
            effect_preparation = None
            if effect_preparations is not None:
                route_evidence = dict(history_version=preparation_before, receipt=receipt, visits=frontier_visits,
                                      ledger=typed_output_feedback, decision_at=effect_decision_at, receipt_checker=receipt_checker,
                                      refutations=projected_refutations or {})
                effect_preparation = effect_preparations.consume(event, prior, response, decision, prediction, check,
                    raw_dispatch, control_grants, frontier_coverage, frontier_scopes, history_scope,
                    route_evidence=route_evidence, check_at=effect_check_at)
            # Revalidate before this action's effect readings can update the typed ledger.
            goal_recheck = None
            if public_goal_plan_version:
                from scripts.v14_control_qualification import checked_goal_recheck

                prior_event = previous[0]
                prior_decision = decision_at(event["before_ref"]) if prior_event["action"]["id"] else {}
                prior_check = (effect_check_at(event["before_ref"])
                               if (prior_decision.get("policy") or {}).get("goal_plan") else {})
                goal_recheck=checked_goal_recheck(decision,prediction,event,prior_event,prior_decision,prior_check)
            from scripts.v21_control_components import checked_followup
            checked_payment = checked_followup(decision, check, event, prior, response, goal_recheck,
                                               prior_check if goal_recheck else None)
            scoped_audit.check_goal_permission(goal_recheck, control_grants)
            verified_goal_bindings = ()
            if bind_public_goals and not raw_dispatch:
                from scripts.v14_control_qualification import checked_public_goal_bindings

                selected_goal_graph = checked_public_goal_bindings(
                    decision, prediction, event, prior, prior_decision.get("policy") or {}, goal_recheck, selected_goal_graph,
                    evidence=route_evidence, coverage=frontier_coverage, scope=history_scope, outputs=joint_outputs,
                    contact_evidence=contact_evidence)
                verified_goal_bindings = decision["public_goal_bindings"]
            elif ("public_goal_bindings" in decision
                  or any(k in (goal_recheck or {}) for k in ("live", "change"))):
                raise ValueError("Goal command binding outside the ordinary autonomous session")
            else:
                selected_goal_graph = None
            support_queries = (checked_support_relations(decision,prediction,event,prior,earlier,receipt,
                                                         verified_support_relations,confirmed_support,decision_at=decision_at,require_image=image_version==1)
                               if closure_session.get("cognitive_closure_version",0) >= 17 else set())
            checked_partition_sources(decision,prediction,event,earlier,receipt,verified_partition_members)
            synthesis = public / "learning" / "synthesis" / (event["event_id"] + ".json")
            if synthesis.is_file():
                for row in json.loads(synthesis.read_bytes()).get("reinterpretations", ()):
                    if row["kind"] == "support_role_interpretation" and "bindings" in row:
                        check_role_interpretation(row, event, earlier, receipt)
            program_role_source=checked_reused_program_role(public,decision,check,prediction,event,prior,receipt)
            question_effects = {}
            construction_sources = checked_construction_sources(check,event,prior,response,
                required=new_comparison_version==1 and not closure_session.get("frozen",False))
            phase_observation = None
            if phase_response_version and not closure_session.get("frozen",False) and (not raw_dispatch or verify_endpoint_reuses):
                phase_observation = checked_phase_response_observation(check,event,prior,response)
            joint_output_gains=[] if closure_session.get("cognitive_closure_version",0)>=26 or "joint_output_gains" in check else None
            output_observation_gains=[]
            typed_control_gains=[]
            verify_controls=closure_session.get("cognitive_closure_version",0)>=29 or any(k in check for k in
                ("control_qualification","control_qualifications"))

            residual_omission_readings = {} if residual_omission_experiments else None
            typed_control_validations = {} if typed_control_sources and typed_control_validation_version else None
            omission_service = checked_residual_omission_offers(decision,event,prior,
                residual_omission_history if residual_omission_experiments else None,
                residual_routes=residual_routes,prediction=prediction)
            if omission_service and not check.get("question_settlement"):
                raise ValueError("Residual omission experiment lost its question settlement")
            facts, uses = checked_query_contracts(decision,check,prediction,event,prior,response,earlier,
                joint_count_public=public if joint_count_version else False,
                question_effects=question_effects,require_image=image_version==1,require_base_outputs=base_version==1,
                typed_output_feedback=typed_output_feedback,require_typed_output_reads=typed_outputs_version>=1,
                learn_typed_outputs=not closure_session.get("frozen",False),read_joint_certificate=joint_certificate,
                joint_output_gains=joint_output_gains,control_groups=control_groups if typed_control_sources else None,
                read_training=construction_training_at_dispatch(read_output_proof,
                    lambda: frozen_construction_proof(event)) if typed_control_sources else None,
                typed_control_gains=typed_control_gains,
                require_training_ancestry=require_training_ancestry,require_parent_comparisons=require_parent_comparisons,
                residual_receipt=receipt if residual_omissions else None,validate_residual_proof=validate_residual_proof,
                residual_omission_readings=residual_omission_readings,typed_control_validations=typed_control_validations,
                joint_control_receipt=joint_control_receipt,revalidate_output_head=typed_outputs_version>=2)
            if typed_control_validations and not check.get("question_settlement"):
                raise ValueError("Typed effect control validation lost its question settlement")
            checked_stationary_spatial_effects(decision,check,prediction,event,prior,response,receipt,
                enabled=stationary_spatial_version==1 and not closure_session["frozen"],
                scoped_control_ranking=scoped_control_ranking)
            effect_reads=None
            if effect_dependencies == 1 and not closure_session["frozen"]:
                checked_effect_read_impacts(event,decision,check,effect_read_origins,
                                           lambda ref: effect_check_at(ref) if ref in earlier else None)
                effect_reads=receipt_effect_reads(event,decision,check,grouped=effect_read_grouping)
                effect_read_origins.update((r["id"], dict(origin=r["origin"], watches=r["watches"])) for r in effect_reads)
            choice=arbitration.get("choice") or {}
            requested={r for c in decision.get("question_contracts",()) if c["question"]==choice.get("question") and
                       c["source"]==choice.get("source") and c["source"] in ("effect_discrimination","endpoint") for r in c["queries"]}
            previous_revisions={(v["replacement"],v["replacement_semantics"]) for v in (obligations[-1]["revisions"] if obligations else ())
                                if v.get("domain_continuous")}
            selected_numeric={r for r in requested if r in declared_by_ref and
                              (declared_by_ref[r]["definition_version"],declared_by_ref[r]["semantic_digest"]) in previous_revisions}
            if joint_outputs is not None:
                from tests.bench.v14_preimage_evidence import typed_definition
                selected_numeric.update(q["query_ref"] for q in declared_by_ref.values()
                    if q.get("numeric_scope") and q.get("open_owner") and typed_definition(q) and
                    q["holds"] is True and q["phase"] == -1 and q["window"] == "final")
            if any(c.get("preparation_probe") for c in decision.get("question_contracts", ())):
                selected_numeric.update(r["query_ref"] for r in future if r.get("typed_observation"))
            if effect_impact_audit is not None:
                effect_reads=receipt_effect_reads(event,decision,check,grouped=effect_read_grouping)
                current=set()
                if effect_impact_audit.same_receipt:
                    current={key for read in effect_reads if any(use["kind"]=="control" for use in read["origin"]["uses"])
                             for key in effect_impact_audit.watch_keys(read)}
                selected_numeric.update(q["query_ref"] for q in declared_by_ref.values()
                                        if q.get("numeric_scope") and effect_impact_audit.watched_query(q,current))
            facts = revision_ports(facts, uses, decision, check, prediction, event, prior, response, earlier,
                                   previous[0]["action"]["id"], used_versions,requested=selected_numeric)
            scalar_work = checked_scalar_work(decision, prediction, event, 0 if raw_dispatch else scalar_version,
                                              ledger=activation == 3 and not raw_dispatch and not closure_session.get("frozen", False),
                                              verified_goal_bindings=verified_goal_bindings,
                                              confirmation_history=(receipt, decision_at, effect_check_at),
                                              prior=prior, previous_action=previous[0]["action"]["id"])
            if scalar_work is not None:
                if any("meter_activation" in r and (not activation or closure_session.get("frozen", False)
                        or r["meter_activation"]["version"] != activation)
                        for stage in (scalar_work, scalar_work.get("supplement")) if stage
                        for r in stage.get("competition", ())):
                    raise ValueError("Unversioned reduction of new meter declarations")
                wall_times[-1]["scalar_work"] = scalar_work
            declared_scalars = (declared_scalar_inputs(decision, prediction, event, prior, previous[0]["action"]["id"])
                                if distinctions.version and not raw_dispatch else None)
            if declared_scalars:
                wall_times[-1]["declared_scalars"] = declared_scalars
            guard_proofs = checked_numeric_covers(decision, prediction, event, receipt, effect_check_at,
                                                  version=guard_cover_version, dispatch=numeric_dispatch,
                                                  numeric_history=numeric_history, evidence_at=numeric_evidence_at)
            guard_refs = {q for proof in guard_proofs for q in proof["queries"]}
            guard_votes = {}
            direct = set()
            numerical_reading = None
            numeric_votes = {}
            if numeric_revisions is not None:
                probes = direct_experiments(decision, prediction, event, declared_by_ref)
                direct = {r for _, refs in probes.values() for r in refs}
                def check_revision_ports(required):
                    if not required and not direct and not guard_refs:
                        return ()
                    ports = revision_ports(facts, uses, decision, check, prediction, event, prior, response, earlier,
                                           previous[0]["action"]["id"], set(), requested=required | direct | guard_refs)
                    for port in ports:
                        if port["ref"] in guard_refs:
                            guard_votes[port["ref"]] = port["status"]
                        if port["ref"] in direct:
                            numeric_votes[port["ref"]] = port["status"]
                    return ports
                numerical_reading = numeric_revisions.observe(
                    event, declared_by_ref, check.get("revisions", ()), requested, uses, check_revision_ports, semantic_digest,
                    confirmation_group=control_groups.get(ref))
            verified_effects={**{r["ref"]:r["status"] for r in facts},**question_effects}
            numeric_guards = measured_consumers(guard_proofs, declared_by_ref, guard_votes, requested,
                                                direct, set(uses), event, control_groups)
            guard_readings.extend(numeric_guards)
            if joint_outputs is not None:
                from scripts.v18_joint_goal import joint_sources
                joint_outputs[ref] = joint_sources(event, future, declared_by_ref, verified_effects)
            construction_coverage = None if window_rows is None else {}
            lineage = decision.get("construction_use_lineage")
            if (closure_session.get("construction_use_audit_version") == 1 and not closure_session["frozen"]
                    and "effect_declarations" in decision and lineage is None):
                if construction_coverage is None:
                    raise ValueError("Ordinary dispatch omitted its frozen construction lineage")
                construction_coverage["status"] = "missing_frozen_lineage"
            method_consumers_possible = any(q.get("qualification_origin") and q.get("output_reads")
                for q in decision.get("effect_declarations", ())) and read_output_proof.has_methods()
            construction_consumers = checked_construction_consumers(
                decision,check,prediction,event,verified_effects,receipt,read_output_proof,control_groups,physical_factors,
                frozen_proofs=frozen_construction_proof(event) if lineage or method_consumers_possible else None,
                coverage=construction_coverage)
            construction_uses.extend(construction_consumers)
            guard_reads = [r for q in decision.get("effect_declarations", ()) for r in q.get("relation_reads", ())]
            guard_uses = []
            if direction_version and guard_reads:
                from tests.bench.v21_entry_guards import check_entry_reads

                check_entry_reads(decision, prediction, prior, event, guard_method_certificate, receipt, earlier)
            if guard_reads and (read_output_proof.has_guard_methods() or any("methods" in r or "method_generation" in r
                                                                            for r in guard_reads)):
                guard_uses = checked_guard_method_uses(decision,check,prediction,event,prior,earlier,
                    frozen_construction_proof(event),guard_method_certificate,
                    generation_version=closure_session.get("guard_method_generation_version"),
                    search=guard_search if closure_session.get("guard_method_search_version") in (1,2,3) else None,
                    search_version=closure_session.get("guard_method_search_version"), repair_version=repair_version,
                    attribution_version=attribution_version,
                    groups=control_groups)
            guard_search["prefix"][ref] = event["sequence"]
            guard_method_uses.extend(guard_uses)
            checked_condition_comparison(decision,event,prior,receipt,preceding_control=preceding_control,
                                         decision_at=effect_decision_at,prediction=prediction)
            independent_effect_dispatch = False
            if effect_choices>=3 and effect_impact_audit is not None and (
                    effect_impact_audit.awaiting_choices or
                    any(k in decision for k in ("effect_choice_context", "effect_choice_rechecks"))):
                fit_epoch = json.loads(public_blob(public,epoch["manifest"]))
                work = fit_epoch["cognitive_progress"]["open"][ref]
                dispatch = json.loads(public_blob(public,work["dispatch"]))
                progress_at_dispatch = dispatch["cognitive_progress"]
                independent_effect_dispatch = (progress_at_dispatch["completed"] != dispatch["event"] and
                                               progress_at_dispatch.get("independent") is not None)
            effect_refutations = () if effect_impact_audit is None else effect_impact_audit.check(
                event,decision,check,effect_reads,verified_effects,control_groups,prior=prior,history=effect_choice_history,
                event_reads=prediction.get("event_reads", ()),independent_dispatch=independent_effect_dispatch,
                frozen_values=prediction.get("predicted_values"))
            endpoints, endpoint_changes = endpoint_revision_ports(decision,check,prediction,event,prior,response,earlier,uses,
                                                                  slot_history=slot_history,receipt=receipt)
            if action_object_version == 6:
                distinctions.endpoints(event, decision, endpoints)
            interface_confirmation=checked_program_interface_confirmation(public,event,decision,check)
            interface_recoveries=checked_program_interface_recoveries(public,event,check)
            recovered_refutations=checked_recovered_program_refutations(public,event,check)
            program_refutation=None
            if closure_session.get("cognitive_closure_version",0)>=25 and not closure_session["frozen"]:
                program_refutation=required_program_condition(public,event,decision,check,allow_readable_waiting=False)
            context_gain = None
            scoped_control = None
            scoped_controls = None
            ranked_control = None
            if "withheld_motions" in decision or "withhold_motion_grant_sequence" in closure_session:
                from scripts.v21_metered_motion import check_withheld_permissions
                check_withheld_permissions(closure_session, decision, event, prediction, control_grants, receipt)
            if scoped_control_ranking:
                from scripts.v14_control_qualification import checked_control_ranking
                ranked_control=checked_control_ranking(decision,check,prediction,event,prior,
                    receipt=receipt,registry=control_grants,before_typed=before_control_outputs,contact_evidence=contact_evidence)
            if resume_projected_distinctions:
                observed_continuations = checked_projected_continuations(decision,event,prior,receipt,
                    prepared_experiments,preparation_before,receipt_census=preparation_census)
                for row in observed_continuations:
                    projected_continuations.append(row)
                    source_continuations.add(row["question"])
            if (type(decision.get("policy_evidence_version", 0)) is not int
                    or decision.get("policy_evidence_version", 0) != policy_evidence_version):
                raise ValueError("Changed policy confirmation protocol")
            information_audit.observe(decision, event, registered_probe)
            if source_history is not None:
                source_history.consume(event, decision, check, source_evidence, source_continuations,
                                       motion_priority=priority_reads, prediction=prediction)
            from scripts.v21_goal_probability import check_offers as check_goal_probability_offers
            check_goal_probability_offers(closure_session, decision, prediction, event, prior, receipt, frontier_visits,
                                           control_groups, projected_refutations, preparation_before)
            reviews=()
            if review_projected_successors:
                reviews=checked_projected_successor_reviews(decision,prediction,event,prior,receipt,
                    projected_refutations,preparation_before,review_preimages=projected_distinction_version>=8)
                projected_successor_reviews.extend(dict(event=ref,review=row) for row in reviews)
            projected_distinctions=checked_projected_distinction(decision,check,prediction,event,prior,response,receipt,
                prepared_experiments,before_version=preparation_before,
                after_version=(preparation_history_version(response,frontier_coverage,frontier_scopes)
                               if projected_preparation else None),
                required=projected_distinction_version>=1,require_successors=projected_distinction_version>=2,
                refutations=projected_refutations,receipt_census=preparation_census,
                require_census=projected_distinction_version>=7)
            projected_learning=checked_projected_receipt_learning(decision,check,event,projected_distinctions,
                projected_refutations,projected_separators) if learn_projected_changes else ()
            projected_learning_history.extend(projected_learning)
            probe_audit["reread"]=sorted({o["event"] for r in reviews for o in r["outcomes"]
                                          if o["event"] in probe_refutations})
            if probe_audit["selected"]:
                if not projected_distinctions:
                    raise ValueError("Selected conflict experiment was never checked")
                probe_audit.update(probe_settlement(decision["policy"]["phase"], projected_distinctions))
                probe_audit["revised"]=bool(projected_learning)
                if ref in (projected_refutations or {}):
                    probe_refutations.add(ref)
            if projected_distinctions and not check.get("question_settlement"):
                raise ValueError("A prepared distinction lost its question settlement")
            if role_bindings and not check.get("question_settlement"):
                raise ValueError("A motion-role comparison lost its question settlement")
            verified_questions = {}
            if joint_outputs is not None:
                # Keep exactly this event as the next predecessor, including
                # when no proposal received a settlement in the current step.
                prior_control_outputs = before_control_outputs
                before_control_outputs = [r["typed_observation"] for r in future if r.get("typed_observation")
                                          and verified_effects.get(r["query_ref"]) == r["status"]]
            else:
                prior_control_outputs = before_control_outputs
            if check.get("question_settlement"):
                from tests.bench.v14_numeric_process import checked_endpoint_windows
                windows = checked_endpoint_windows(decision,check,prediction,event,prior,response,earlier,support_questions=True)
                if verify_controls:
                    from scripts.v14_control_qualification import checked_control_use, checked_control_uses
                    control_outputs=[row["typed_observation"] for row in future if row.get("typed_observation") and
                                     verified_effects.get(row["query_ref"])==row["status"]]
                    params=dict(receipt=receipt,registry=control_grants,groups=control_groups,
                                before_typed=prior_control_outputs,typed=control_outputs,role_bindings=role_bindings,
                                contact_evidence=contact_evidence,
                                frozen=closure_session.get("frozen",False))
                    if arbitration.get("control_use_collection_version",0)>=1:
                        scoped_controls=checked_control_uses(decision,check,prediction,event,prior,response,facts,windows,**params)
                        scoped_control=scoped_controls.get(arbitration["choice"]["question"])
                    else:
                        scoped_control=checked_control_use(decision,check,prediction,event,prior,response,facts,windows,
                            required=closure_session.get("cognitive_closure_version",0)>=29,**params)
                    before_control_outputs=control_outputs
                    record_control_scope_outcomes(control_scope_tallies,
                        scoped_controls if scoped_controls is not None else
                        {} if scoped_control is None else {scoped_control["receipt"]["question"]:scoped_control},decision,prior)
                if support_queries:
                    remember_support_confirmations(decision,event,prior,windows,confirmed_support)
                    typed = [row for row in windows if row["query"] in support_queries]
                    support_prediction_uses.append(dict(event=ref, domains=sorted({row["key"] for row in typed}),
                        positive=sum(row["outcome"]=="established" for row in typed),
                        negative=sum(row["outcome"]=="refuted" for row in typed),
                        unresolved=len(support_queries)-sum(row["outcome"] in ("established","refuted") for row in typed),
                        selected=sorted(support_queries & requested)))
                if closure_session.get("cognitive_closure_version",0)>=23 and not closure_session["frozen"]:
                    candidates=[p for p in arbitration["candidates"] if p["source"]=="open_repair"]
                    if {p["subject"] for p in candidates}!=set(open_waiting) or any(
                            (p.get("repair_probe") or {}).get("request",p.get("repair_request"))!=open_waiting[p["subject"]]["request"]
                            for p in candidates):
                        raise ValueError("A pending open revision disappeared before the next arbitration")
                verified_questions = checked_question_outcomes(decision,check,event,prior,response,windows,facts,
                    scoped_control_ranking=scoped_control_ranking,
                    query_heads=query_heads, query_local=earlier, slot_sources=slot_sources,
                    receipt=receipt,comparisons=context_comparisons,first_binding=first_binding,binding_visits=binding_visits,
                    prediction=prediction,question_effects=question_effects,circuit_answer=circuit_answer,
                    history_answer=history_answer,decision_at=decision_at,open_waiting=open_waiting,
                    interface_confirmation=interface_confirmation,program_refutation=program_refutation,
                    output_proofs=read_output_proof,output_observations=output_observations,joint_certificate=joint_certificate,
                    output_learning=(output_learning_history,output_observation_gains) if observation_learning else None,
                    control_use=scoped_control,control_uses=scoped_controls,frontier_preparations=frontier_preparations,
                    projected_distinctions=projected_distinctions,role_bindings=role_bindings,
                    residual_omission_readings=residual_omission_readings,typed_control_validations=typed_control_validations,
                    check_at=effect_check_at,history_transfers=history_transfers,history_groups=control_groups,
                    ordered_controls=(history_scope,visits) if ordered_version else None, numeric_votes=numeric_votes,
                    effect_preparation=effect_preparation)
                if numerical_reading is not None:
                    numerical_reading["services"] = checked_services(
                        numeric_revisions.later, declared_by_ref, probes, verified_questions, arbitration,
                        votes={**verified_effects, **numeric_votes})
                for question,experiment in history_transfers.items():
                    if question not in verified_questions:
                        raise ValueError("Sparse history experiment lost its own public settlement")
                    transfer=experiment["transfer"]
                    history_projection_reads.append(dict(event=ref,question=question,action=event["action"],
                        source=transfer["basis"]["cutoff"],proof=transfer["basis"]["proof"],
                        comparison=transfer["sources"],result=verified_questions[question][1]))
                for question in check["question_settlement"]["questions"]:
                    outcome = verified_questions.get(question["question"])
                    if outcome is None:
                        unverified_questions.append(dict(event=ref,question=question["question"],source=question["source"]))
                    elif context_gain is None and outcome == ("resolved","context_response_observed"):
                        context_gain = dict(event=ref,question=question["question"],consumer="changed_context_probes",
                                            comparison=check["public_outcome_facts"]["context_comparison"])
            scoped_audit.observe(closure_session, scoped_dispatch, decision, check, event, control_groups,
                                 verified_effects, verified_questions, scoped_controls or
                                 ({} if scoped_control is None else {scoped_control["receipt"]["question"]: scoped_control}),
                                 followup=checked_payment, registry=control_grants, frames=(prior, response), receipt=receipt)
            if applications is not None:
                def measure_program(queries):
                    from scripts.v21_question_readings import program_port_measurements
                    return program_port_measurements(queries.keys(), queries, check, prediction, event,
                                                     prior, response, earlier, receipt)
                applications.observe(event, decision, prediction, check, verified_effects, control_groups,
                                     measure=measure_program)
            if inventory is not None:
                inventory.observe(decision, event, prior, check, control_groups, verified_questions, isolated=registered_probe)
            from scripts.v19_discovery import checked_discovery_step
            categorizing = discovery_version >= 5 and action_object_version and not closure_session["frozen"]
            if bool(categorizing) != ("action_category" in check):
                raise ValueError("Action category does not cover exactly the paid learning actions")
            discovery_step = checked_discovery_step(decision, check, event, verified_questions, discovery_version,
                                                    context_bindings, receipt, context_registry, samples=contact_receipts,
                                                    site_domain=site_domain)
            guard_query = guard_request(closure_session, decision, check, event, prior, response)
            if guard_query:
                guard_requests.append(guard_query)
            if "role_cover" in check or any("role_cover" in r["material"].get("receipt", {})
                                            for r in check.get("discovery_sources", ())):
                from scripts.v21_role_cover_audit import checked_paid_role
                if discovery_version not in (6, 7) or closure_session["frozen"] or discovery_step is None:
                    raise ValueError("Role construction outside confirmed discovery")
                discovery_step["role_cover"] = checked_paid_role(check, event, receipt, effect_check_at, control_groups)
            if decision.get("family_audit_version") == 1:
                from scripts.v19_family_audit import link_reuse
                link_reuse(discovery_steps, decision, event)
            if study:
                from scripts.v19_recursive_review import recursive_service_step
                if discovery_step is None:
                    raise ValueError("The typed binding reader lacks an audited action category")
                discovery_step["recursive_service"] = recursive_service_step(
                    decision, check, event, binding_methods.audit[-1], prior=prior, response=response)
            if discovery_step is not None:
                discovery_steps.append(discovery_step)
            if action_object_version:
                decision_sha=hashlib.sha256(decision_bytes).hexdigest()
                action_object_counts.update(checked_action_object_unit(check,decision,previous,event,response,
                    decision_sha,verified_questions,action_object_units,
                    role_bindings=role_bindings if action_object_version>=2 else None,
                    interpretation_reads=action_object_version>=3,scoped_interpretations=action_object_version>=4,
                    dynamic_interpretations=action_object_version>=5,history_distinction=history_distinction,
                    prediction=prediction,stability_groups=control_groups if stability_version else None))
                if stability_version:
                    unit = check["action_object_unit"]
                    retiring = [r for r in unit["revisions"] if r.get("withdrawals")]
                    if unit["stability"]["rows"] or retiring:
                        stability_records.append(dict(source=unit["source"], stability=unit["stability"], revisions=retiring))
            endpoint_reuse = checked_receipt_endpoint_reuse(check,
                action_object_units[ref]["observation"] if verify_endpoint_reuses else None,
                phase_observation, len(prior["frame"])-1)
            if endpoint_reuse is not None:
                receipt_endpoint_reuses.append(endpoint_reuse)
            if residual_omission_readings:
                residual_omission_history.update(residual_omission_probe(declared_by_ref[q])["scope"]
                    for q, reading in residual_omission_readings.items() if reading["actual"] is not None)
            role_control_withdrawals=checked_shared_role_control(decision,check,role_bindings,control_grants)
            object_retirements = []
            if proof_version:
                from scripts.v14_control_qualification import retire_object_controls
                object_retirements = retire_object_controls(control_grants, check["action_object_unit"])
            if discovery_version >= 5 and discovery_step is not None and not closure_session.get("frozen"):
                from scripts.v19_control_lineages import control_step
                settled_scopes = scoped_controls or ({} if scoped_control is None else
                                                      {scoped_control["receipt"]["question"]: scoped_control})
                revisits = any((p.get("control_use") or {}).get("grant") for p in arbitration.get("candidates", ()))
                goal_request = scoped_audit.pending_goals.get(ref)
                goal_payment = scoped_audit.goal_payments.get(ref)
                if role_bindings or settled_scopes or role_control_withdrawals or object_retirements or revisits or goal_payment:
                    discovery_step["control_evidence"] = control_step(
                        event, decision, role_bindings, settled_scopes, role_control_withdrawals,
                        object_retirements=object_retirements, ranking=ranked_control)
                    if goal_request:
                        discovery_step["control_evidence"]["goal_request"] = goal_request
                    if goal_payment:
                        discovery_step["control_evidence"]["goal_payment"] = goal_payment
            preceding_control=scoped_control
            if ranked_control is not None and (ranked_control["retired"] or scoped_control or scoped_controls or role_control_withdrawals or goal_recheck):
                evidence=dict(ranked_control,confirmation=scoped_control,shared_withdrawals=role_control_withdrawals)
                if scoped_controls is not None:
                    evidence["confirmations"]=list(scoped_controls.values())
                if goal_recheck is not None:
                    evidence["public_goal_recheck"]=goal_recheck
                scoped_control_decisions.append(evidence)
            binding_visits[(raw_context, action["id"], action.get("x"), action.get("y"))] = ref
            facts = facts + endpoints
            if closure_tracked:
                marker=public/"learning/cognitive-journal"/(ref+"-adjudication.json")
                proof_epoch=json.loads(marker.read_bytes()) if marker.is_file() else epoch
                manifest=json.loads(public_blob(public,proof_epoch["manifest"]))
                weights,projection,output_projection=(None,None,None) if check_circuit_learning is None else check_circuit_learning(
                    decision,check,event,effect=effect_learning,output=public_output_learning)
                consumed = (checked_endpoint_support_experiments(decision, prediction, earlier, endpoint_waiting)
                            if closure_session["cognitive_closure_version"]>=22 else [])
                if ref in remaining:
                    check_output_observation_gains(check, remaining[ref], output_observation_gains)
                    closure_verdicts.append(checked_pending_intervention(public,manifest,remaining[ref],event,decision,
                                                                        closure_counts,recovered=recovered_refutations))
                else:
                    closure_verdicts.append(checked_event_closure(public,manifest,event,artifact["source_semantics"],
                        decision,check,facts,closure_sources,closure_counts,ordinal,history_input=history_input,
                        endpoint_changes=endpoint_changes,context_gain=context_gain,binding_gain=binding_gain,
                        circuit_gain=weights,circuit_effect_gain=projection,circuit_output_gain=output_projection,
                        qualifications=qualifications,
                        open_waiting=open_waiting,interface_confirmation=interface_confirmation,
                        recovered_refutations=recovered_refutations,joint_output_gains=joint_output_gains or (),
                        output_observation_gains=output_observation_gains,effect_reads=effect_reads,control_use=scoped_control,control_uses=scoped_controls,
                        typed_control_gains=typed_control_gains,role_bindings=role_bindings.values(),
                        role_control_withdrawals=role_control_withdrawals,open_readers=open_readers,
                        known_recomputations=None if effect_impact_audit is None else effect_impact_audit.known_recomputations,
                        projected_learning=projected_learning,verified_questions=verified_questions))
                    if closure_session["cognitive_closure_version"]>=23 and not closure_session["frozen"]:
                        for row in check["effect_query_checks"]:
                            if row["status"] in ("supported","refuted"):
                                qualifications[(row["definition"],row["qualification"])]=dict(status=row["status"],event=ref)

                closed = closure_verdicts[-1]
                for request in closed.get("endpoint_support_requests", ()):
                    endpoint_waiting[request["scope"], ref] = request
                if consumed:
                    closed["endpoint_support_experiments"] = consumed
            used_versions.update((q["version"],q["semantics"],q["port"]) for q in facts if q["adopted"] and q["status"]=="supported")
            retired_controls=tuple(r["question"] for r in ranked_control["retired"]) if ranked_control is not None else ()
            preceding_pending = check_ledger(decision,check,event,prior,response,preceding_pending,
                                             decision_sha256=hashlib.sha256(decision_bytes).hexdigest(),
                                             interface_recoveries=interface_recoveries,recovered_refutations=recovered_refutations,
                                             prior_sequence=previous[0]["sequence"],retired_controls=retired_controls,
                                             require_literals=literal_distinction_version==1 and not closure_session["frozen"],
                                             require_service_votes=service_vote_version==1, receipt=receipt,
                                             require_phase_companion=phase_response_version>=2 and not raw_dispatch
                                                 and not closure_session.get("frozen",False))
            if preceding_pending is not None:
                ledger_events[ref] = sorted(preceding_pending)
            if (control or scoped_control is not None) and not retired_controls and not frozen_public_experiment(
                    decision,event,prior,check,exploration_only=False):
                raise ValueError("A claimed control was outside the frozen ready ranking")
            if effect_control_evidence is not None:
                effect_control_evidence.observe(event,decision,closed,verified_questions,typed_output_feedback,
                    control_groups,effect_refutations,read_output_proof,validate_residual_proof)
            if accounting is not None:
                record_query_consumers(public, accounting, event, prior, decision, check, prediction)
            checked_controls = scoped_controls if scoped_controls is not None else (
                {} if scoped_control is None else {scoped_control["receipt"]["question"]: scoped_control})
            if command_domains is not None:
                command_domains.observe(decision, check, event, prior, opportunities, control_groups,
                                        checked_controls, click_grid, ranked_control)
            distinctions.control(event, decision, checked_controls)
            distinctions.numeric(numeric_guards)
            distinctions.history(event, decision, history_input, history_transfers, verified_questions)
            capabilities.observe(event, decision, ranked_control, checked_controls, role_control_withdrawals,
                                 goal_recheck, effect_preparation, probe_audit, history_transfers,
                                 verified_questions, construction_consumers, guard_uses, prior,
                                 action_object_units[ref]["observation"] if action_object_version else None)
            capabilities.numeric_followups(numerical_reading)
            if window_rows is not None:
                from scripts.v14_public_windows import audited_action

                window_rows[ref] = audited_action(
                    event, prior, decision, prediction, check, facts, verified_questions,
                    construction_sources, construction_consumers, retired_controls,
                    scoped_controls, scoped_control, role_bindings, goal_recheck,
                    None if preceding_pending is None else sorted(preceding_pending), construction_coverage,
                    summary=window_summary)
                if closure_session.get("self_diagnosis_version") == 3:
                    window_rows[ref]["role_withdrawals"] = role_control_withdrawals
                    window_rows[ref]["verified_grants"] = (ranked_control or {}).get("available", [])
                if (closure_session.get("self_diagnosis_version") == 3 and not closure_session["frozen"]
                        and (decision.get("task_arbitration") or {}).get("action_comparison_version") == 3):
                    from scripts.v14_control_qualification import preservation_context
                    from tests.bench.v14_computation_process import digest as control_digest

                    ctx = preservation_context(decision, event, previous[0], prior, receipt)
                    window_rows[ref]["preservation_context"] = control_digest(ctx)
                if history_transfers:
                    window_rows[ref]["history_projection_reads"] = history_projection_reads[-len(history_transfers):]
                if discovery_step is not None:
                    window_rows[ref]["recursive_discovery"] = discovery_step
                if discovery_version >= 4:
                    window_rows[ref]["discovery_group"] = source_group(control_groups, ref)
                if discovery_version >= 5:
                    window_rows[ref]["effect_query_checks"] = check["effect_query_checks"]
                if ref in forecasts:
                    window_rows[ref]["binary_forecasts"] = forecasts[ref]
                if probe_audit["problems"] or probe_audit.get("open_problems") or probe_audit["selected"] or probe_audit["reread"]:
                    window_rows[ref]["policy_conflicts"]=probe_audit
                if effect_preparation:
                    window_rows[ref]["effect_preparation"] = effect_preparation
                if numerical_reading is not None:
                    window_rows[ref]["numeric_revisions"] = numerical_reading
                if numeric_guards:
                    window_rows[ref]["numeric_guards"] = numeric_guards
                if scalar_work is not None:
                    window_rows[ref]["scalar_work"] = scalar_work
                if declared_scalars:
                    window_rows[ref]["declared_scalars"] = declared_scalars
                if closure_tracked and "learning_effects" in closed:
                    window_rows[ref]["learning_effects"] = closed["learning_effects"]
                    window_rows[ref]["reuse_verified"] = bool(closed["learning_effects"]["reused"] and closed["independent"])
                if guard_uses:
                    window_rows[ref]["guard_method_uses"] = guard_uses
                if endpoint_reuse is not None:
                    window_rows[ref]["receipt_endpoint_reuse"] = endpoint_reuse
            effects = evidence.get("effects", ())
            obligations.append({"queries": queries, "action_consumer": uses,"verified_ports":facts,
                "selected_experiment_queries":sorted({p["ref"] for p in facts}&requested),
                "prefix_frame":prior["frame"][-1] if facts and (check.get("revisions") or endpoint_changes) else [],
                "selected_support":support,"co_visible_earlier_supports":co_visible,
                "command":command,"before_history_event": event["before_ref"], "confirmation_comparability": check.get("repeat_confirmation"),
                "program_command_role_source":program_role_source,
                "effect_families": dict(Counter(str(ef.get("family",ef.get("kind","unresolved"))) for ef in effects)),
                "remaining_questions": arbitration.get("ready"),"blocked_questions": arbitration.get("blocked"),
                "served_questions":arbitration.get("served"),"selected_question":(arbitration.get("choice") or {}).get("question"), "event": ref, "before": event["before_ref"], "action": action, "available": prior["available_actions"],
                "level": prior["levels_completed"], "frames": event["frame_count"], "role_binding": relation.get("binding"),
                "candidate_roles": evidence.get("candidate_roles"), "evidence_complete": evidence.get("complete"),
                "unexplained_pixels": len(evidence.get("residual", ())), "declared_obligations": coverage.get("obligations"),
                "group": relation.get("confirmation_group"), "revisions": [*check.get("revisions", []),*endpoint_changes],
                "prior_level_reuse": new_uses, "causal_qualification": coverage.get("qualification", "unknown")})
            rows = check.get("effect_query_checks", [])
            if rows:
                declared = {q["definition"] for q in decision.get("effect_declarations", [])}
                assert all(q["definition"] in declared and q["event"] == ref for q in rows)
                verified_predictions.append({"event": ref, "outcomes": dict(Counter(q["status"] for q in rows)),
                                             "definitions": sorted({q["definition"] for q in rows})})
        if handoffs is not None:
            first_read = (dict(decision=decision, check=check, uses=scoped_dispatch, verified=verified_questions)
                          if action["id"] and handoffs.pending else {})
            handoffs.observe(event, previous[1] if previous else None, response, receipt, **first_read)
        if not action["id"] and effect_control_evidence is not None:
            effect_control_evidence.sessions[ref] = effect_control_evidence.session_start
        if effect_choices:
            if action["id"] == 0:
                effect_choice_history[:] = [0]
            elif (closure_session.get("prefix_history_version") == 2 and
                  not continuous_history(event, previous[1], response) and
                  not (action["id"] == 7 and receipt_boundary(event, previous[1], response) == "continuous")):
                effect_choice_history.clear()
            else:
                effect_choice_history.append(action["id"])
        transitions.append(ref)
        if accounting is not None:
            confirmed_sequences[ref] = event["sequence"]
        expected_sources[ref] = response["levels_completed"]
        previous = event, response
    final = previous[1]
    if window_snapshot is None and closure_tracked:
        checked_payment_index(public, closure_session, paid_commands)
    win, scorecard_sha = public_scorecard_win(public, game, final)
    catalog_size = sum(sum(4096 if a == 6 else 1 for a in ctx[2]) for ctx in available)
    read_revision_sources(public,obligations,numeric_versions)
    p24, p45, withdrawals, followups = revision_witnesses(obligations)
    for row in obligations:
        row.pop("prefix_frame")
    p46 = bool(obligations) and len(ledger_events) == len(obligations) and not unverified_questions
    if closure_tracked:
        watermark = min(remaining.values(),key=lambda r:r["sequence"])["before"] if remaining else transitions[-1]
        if (final_progress["confirmed"]!=transitions[-1] or final_progress["completed"]!=watermark or
                final_progress["counts"]!=dict(closure_counts) or set(remaining)!={r["event"] for r in closure_verdicts if "remaining" in r}):
            raise ValueError("Final required-work ledger omitted or repeated a confirmed intervention")
        if closure_session.get("raw_action_dispatch_version")==1 and window_snapshot is None:
            raw=live_cognitive_progress(public)
            if (raw is None or not raw["committed_counts_match"] or raw["counts"]!=dict(closure_counts)
                    or [(r["event"],r["verdict"]) for r in raw["confirmed_actions"]] !=
                    [(r["event"],r["verdict"]) for r in closure_verdicts]):
                raise ValueError("Current action verdicts differ from the original confirmation ledger")
        p46 = p46 and closure_counts["N"]==len(obligations) and all(r["independent"] for r in closure_verdicts)
    settlements = []
    resume_head = head["manifest"] if closure_tracked and p46 and not remaining else None
    resumed = confirmed_resumptions(public, ledger_events, obligations, paths, head=resume_head, settlements=settlements)
    sequence_phase = (checked_sequence_phase_dependencies(sequence_phase_corpus,sequence_phase_confirmations)
                      if sequence_phase_version and sequence_phase_corpus else None)
    pending_readers = {} if open_readers is None else {"pending_open_query_readers": [
        dict(reader=reader, rule=rule, domain=scope, source=original["event_id"], query=query["query_ref"],
             recomputation=previous["id"])
        for reader, (rule, scope, original, query, previous) in sorted(open_readers.items())]}
    control_evidence = {} if effect_control_evidence is None else {"effect_control_evidence":
        effect_control_evidence.result(() if effect_impact_audit is None else effect_impact_audit.choices)}
    physical = None
    if accounting is not None and measure_costs:
        from tests.bench.v18_checkpoint_costs import checked_checkpoint_costs

        operation_evidence(public, accounting, confirmed_sequences, costs_only=True)
        physical = dict(queries=accounting.query_costs, count_updates=dict(accounting.count_updates),
                        literal_batches=dict(accounting.literal_batches), guard_search=dict(accounting.guard_costs),
                        join_updates=dict(accounting.join_updates),
                        checkpoints=checked_checkpoint_costs(public, transitions, accounting.query_actions))
    control_stability={}
    for scope, row in control_scope_tallies.items():
        counts=row["counts"]
        control_stability[scope]=dict(definition=row["definition"],counts=dict(counts),
            source_groups=control_group_outcomes(row["outcomes"]),
            source_outside_readable=counts["supported"]+counts["refuted"],source_outside_support=counts["supported"],
            unread_attempts=counts["unread"],distinct_groups=len(row["groups"]),distinct_backgrounds=len(row["backgrounds"]))
    if applications is not None:
        program_links.update(applications.report())
    if control_links is not None and inventory is not None and closure_session.get("scoped_use_version", 0) >= 2:
        from scripts.v21_control_lineage import control_lineage
        control_links.update(control_lineage(scoped_audit, inventory, priority_reads, receipt_hashes))
    return {"game_id": game, "pending_open_revisions":[v["request"] for _,v in sorted(open_waiting.items())], "ordinary_actions": len(paths)-reset_count, "receipt_hashes":receipt_hashes,
        **({} if window_rows is None else {"window_actions": window_rows}),
        **pending_readers, **control_evidence,
        "event_ids": transitions, "scorecard_sha256": scorecard_sha, "state": final["state"], "WIN": win,
        "source_semantics":dict(source_semantics),"endpoint_history_reinterpretations":history_reinterpretations,
        **({"action_object_units":dict(action_object_counts)} if action_object_version else {}),
        **({"action_object_stability":stability_outcomes(stability_records, whole_prefix=True)} if stability_version else {}),
        **({"receipt_endpoint_reuses":receipt_endpoint_reuses} if receipt_endpoint_reuse_version else {}),
        **({"sequence_phase_dependencies":sequence_phase} if sequence_phase is not None else {}),
        "verified_support_relations":len(verified_support_relations),
        "support_prediction_uses":support_prediction_uses,
        "effect_dependency_audit":None if effect_impact_audit is None else effect_impact_audit.result(),
        "scoped_control_decisions":scoped_control_decisions,
        "scoped_control_stability":control_stability,
        "capability_evidence": capabilities.report(), "physical_evidence": physical,
        "join_consumers": accounting.join_consumers if join_version else None,
        "distinction_uses": distinctions.report(accounting),
        "binary_forecasts":binary_group_scores(v for rows in forecasts.values() for v in rows),
        "construction_uses":construction_uses,
        **({"scoped_uses": scoped_audit.report()} if closure_session.get("scoped_use_version", 0) >= 2 else {}),
        **({"level_handoffs": handoffs.report()} if handoffs is not None else {}),
        **({"effect_invention": effect_invention.report()} if closure_session.get("effect_invention_version") else {}),
        **({"action_effect_tasks": action_effect_tasks.report()} if closure_session.get("action_effect_task_version") else {}),
        **({"timing_effects": response_operator.timing.report()} if closure_session.get("timing_effect_version") else {}),
        **({"timing_probes": dict(response_operator.monitor.temporal)}
           if closure_session.get("timing_probe_version") else {}),
        **({"motion_priority": priority_reads.report()} if priority_reads.receipts or priority_reads.version else {}),
        **({"receipt_guards": audit_receipt_guards(public, head["manifest"], guard_requests, control_groups)}
           if closure_session.get("receipt_guard_version") else {}),
        **({"dispatch_inventory": inventory.report(closure_verdicts)} if inventory is not None else {}),
        **({"command_domains": command_domains.report(len(paths)-reset_count)} if command_domains is not None else {}),
        **({"phase_partitions": partitions} if closure_session.get("phase_partition_version", 0) else {}),
        **({"unclaimed": dict(observation_audit.stats)} if closure_session.get("unclaimed_version", 0) else {}),
        **({"information_routes": dict(information_audit.stats)} if information_version else {}),
        **({"exact_responses": exact_audit.summary()} if closure_session.get("exact_response_version") else {}),
        **({"role_frontiers": dict(observation_audit.frontiers.stats)}
           if closure_session.get("unclaimed_version", 0) >= 9 else {}),
        **({"member_concepts": dict(observation_audit.members.stats)}
           if closure_session.get("unclaimed_version", 0) >= 5 else {}),
        **({"regulation_research": dict(response_operator.monitor.research.counts)}
           if closure_session.get("regulation_experiment_version", 0) else {}),
        **({"open_programs": role_programs.report()} if closure_session.get("open_program_version", 0)
           and window_snapshot is None else {}),
        **({"guard_method_uses":guard_method_uses} if guard_method_uses else {}),
        "projected_distinction_continuations":projected_continuations,
        **({"visual_continuations":visual_continuation_events,"terminal_visual_offers":terminal_visual_offers}
           if visual_preparation_version else {}),
        "projected_successor_reviews":projected_successor_reviews,
        "projected_refutations":projected_refutations or {},
        "projected_receipt_learning":projected_learning_history,
        "history_input_recomputations":history_partitions,
        "history_projection_reads":history_projection_reads,
        **({"recursive_discovery": discovery_steps} if discovery_version else {}),
        **({"joint_role_methods": dict(joint_methods.counts)}
           if closure_session.get("joint_role_method_version") else {}),
        **({"learning_discovery_version": discovery_version} if discovery_version and not closure_session["frozen"] else {}),
        "cognitive_closure":dict(counts=dict(closure_counts),fixed_cut=action_closure_totals(closure_counts),verdicts=closure_verdicts) if closure_tracked else None,
        "grouped_interventions": len({x["event"] for x in obligations}),
        "confirmed_resets": reset_count, "observed_public_contexts": len(available),
        **({"numeric_revisions": numeric_revisions.records} if numeric_revisions is not None else {}),
        **({"numeric_guards": guard_readings, "numeric_dispatch": numeric_dispatch.report()}
           if guard_cover_version else {}),
        "revision_followups":followups, "P24_confirmed_revisions":p24, "P24_scope_withdrawals":withdrawals, "P45_confirmed_revisions": p45, "P46_current_ledger": p46,
        "independently_closed_interventions":p46 and all(r["verdict"] in ("L","R") for r in closure_verdicts),
        **({"settled_without_dispatch": settlements} if settlements else {}),
        "P46_unverified_questions":unverified_questions, "resumed_ledgers": resumed, "obligation_ledger": obligations, "assessed_queries": verified_predictions, "dispatch_sources": dict(sources), "progress": levels,
        "click_binding_coverage": dict(confirmed=dict(click_confirmations),
            unique_scoped_coordinates={k:len(v) for k,v in sorted(click_coordinates.items())},
            component_phases=dict(click_phases)) if click_binding_version else None,
        "action_parameter_reach": {"seen": len(attempted), "still_unvisited": catalog_size - len(attempted),
                                   "enumerated_in_observed_contexts": catalog_size},
        "coverage": "observed contexts and actual parameter visits; causal sufficiency requires separate experiments",
        "timing_seconds": timing, "startup":startup, "per_action": wall_times,
        "durable_timestamp_source": "original event-file publication times; unavailable after reordered or lossy copying"}


def same_public_projection(template, public, game, *, ordinary_cap=None, diagnostic_overrides=None):
    expected = tomllib.loads(template.read_text())
    live = tomllib.loads((public / "agent.toml").read_text())
    if diagnostic_overrides:
        from scripts.v18_public_pair import check_diagnostic_overrides
        if type(ordinary_cap) is not int or ordinary_cap <= 0:
            return False
        try:
            check_diagnostic_overrides(diagnostic_overrides, live["execution"])
        except ValueError:
            return False
        if diagnostic_overrides.keys() & expected["execution"].keys():
            return False
        expected["execution"].update(diagnostic_overrides)
    if ordinary_cap is not None:
        expected["execution"]["max_ordinary_actions"] = ordinary_cap
    # The supervisor allocates a new local port, game ID and absolute binary paths for each cold session.
    expected["environment"].update(game_id=game, base_url=live["environment"]["base_url"])
    for field in ("engine", "policy_file"):
        expected["learning"][field] = str((template.parent / expected["learning"][field]).resolve())
    expected["compute"] = {k: str(v) for k, v in compute_paths(template, expected).items()}
    return expected == live


def audit(root, args):
    from scripts.v14_public_windows import original_launch_identity
    from scripts.v18_capability_evidence import launch_scope

    campaign = args.campaign.resolve()
    suite = read_task(root / "config/acceptance/arc_public25.toml")
    catalog = suite["game_ids"]
    bundle = official_bundle(root, suite, getattr(args, "bundle", None))
    verified_sources = source_manifest(bundle / "offline_public_games_manifest.json", bundle / "environment_files", catalog)
    template = (getattr(args, "agent", None) or root / "config/v14_public25.toml").resolve()
    build = learning_build_identity(root, runtime_paths(root), compute_paths=compute_paths(template, tomllib.loads(template.read_text())))
    assert len(catalog) == len(set(catalog)) == 25
    metadata = json.loads((campaign / "manifest.json").read_bytes())
    recorded = json.loads((campaign / "public25.json").read_bytes())
    unbounded = metadata.get("command_budget") == "unlimited" and metadata.get("ordinary_action_budget") == "unlimited"
    identity_ok = (metadata.get("execution_mode") == "native_host" and metadata.get("learning_build") == build and unbounded
              and metadata.get("official_sources") == verified_sources and metadata.get("agent_sha256") == sha256_file(template)
              and metadata.get("catalog_sha256") == verified_sources["catalog_sha256"] and metadata.get("game_ids") == catalog
              and metadata.get("commit") == subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip())
    records = {row["game_id"]: row for row in recorded["games"]}
    assert len(records) == len(recorded["games"]) == 25 and set(records) == set(catalog)
    if recorded.get("stable_build") is False or recorded.get("ending_build") not in (None,build):
        identity_ok = False
    stable = identity_ok and recorded.get("stable_build") is True and recorded.get("ending_build") == build
    running = recorded.get("status") == "IN_PROGRESS"
    games, failures, blocked, pending = {}, {}, {}, []
    for game in catalog:
        row = records[game]
        if row.get("verdict") == "PENDING" and running:
            pending.append(game)
            continue
        attempt = row.get("selected_attempt", "")
        assert attempt in ("", "transport-retry")
        public = campaign / game / attempt / "public"
        try:
            state = json.loads((public / "supervision.json").read_bytes())
            audited = audit_game(public, game, measure_costs=state.get("state") in {"FINISHED", "FAILED"})
            if state.get("execution_mode") != "native_host":
                raise ValueError("Capture lacks native solver supervision")
            access = json.loads((public / "native-access.json").read_bytes())
            validate_public_access(access, root=root, public=public)
            source = json.loads((public / "arc-source.json").read_bytes())
            audited["build_match"] = state.get("learning_build") == metadata.get("learning_build") and identity_ok
            installed = verified_sources["games"][game]
            audited["official"] = (source["environment"] == "official_offline_http" and source["game_id"] == game
                                   and source.get("catalog_sha256") == verified_sources["catalog_sha256"]
                                   and source.get("game_source_sha256") == installed["source_sha256"]
                                   and source.get("metadata_sha256") == installed["metadata_sha256"]
                                   and all(source.get(k)==verified_sources[k] for k in ("toolkit","engine")))
            exact = audit_case(public, game, row)
            audited["independent_replay"] = exact["replay_verified"]
            audited["causal_coverage"] = exact["causal_coverage"]
            check_profile(public / "agent.toml", game)
            audited["effective_profile_match"] = (same_public_projection(template, public, game)
                                                  and state.get("config_sha256") == sha256_file(public / "agent.toml"))
            seal = original_launch_identity(public, state)
            origin = launch_scope(seal, state.get("implementation_commit"), metadata.get("commit"),
                                  stable=stable, complete=state.get("state") == "FINISHED" and
                                  row.get("worker_exit") == 0 and row.get("verified") is True,
                                  same_build=audited["build_match"], official=audited["official"],
                                  same_profile=audited["effective_profile_match"], replayed=exact["replay_verified"])
            audited["v18_origin"] = dict(status=origin, launch_identity=seal,
                                        implementation_commit=state.get("implementation_commit"),
                                        source_sha256=state.get("solver_source_sha256"))
            audited["confirmed_scorecard_win"] = exact["verified_win"]
            config = tomllib.loads((public / "agent.toml").read_text())["execution"]
            audited["unbounded_action_count"] = config["max_public_commands"] == "unlimited" and "max_ordinary_actions" not in config
            audited["qualified"] = (unbounded and audited["unbounded_action_count"] and audited["WIN"] and row.get("worker_exit") == 0 and row.get("verified") is True and
                                   state["state"] == "FINISHED" and audited["build_match"] and audited["official"]
                                   and audited["effective_profile_match"] and exact["verified_win"])
            games[game] = audited
        except NativeAccessUnavailable as exc:
            blocked[game] = str(exc)
        except (AssertionError, OSError, TypeError, RuntimeError, ValueError, KeyError) as exc:
            failures[game] = f"{type(exc).__name__}: {exc}"
    wins = sum(row["qualified"] for row in games.values())
    certified = {g:v for g,v in games.items() if v["official"] and v["build_match"] and v["effective_profile_match"] and v["independent_replay"]}
    revisions = {g:v["P45_confirmed_revisions"] for g,v in certified.items() if v["P45_confirmed_revisions"]}
    from tests.bench.v14_acceptance_verdicts import campaign_core
    resumed = {g:v["resumed_ledgers"] for g,v in certified.items() if v["resumed_ledgers"]}
    settlements = {g:v["settled_without_dispatch"] for g,v in certified.items() if v.get("settled_without_dispatch")}
    verdicts = campaign_core(games,required=catalog,failures=failures,blocked=blocked,pending=pending,
                            identity_ok=identity_ok,stable=stable,sealing=running)
    # Never pool cases across launches or silently fill in gaps from the
    # current checkout. A verified prefix is not by itself a passing claim.
    origins = {game: row["v18_origin"]["status"] for game, row in games.items()}
    origins.update({game: "audit_failed" for game in failures})
    origins.update({game: "blocked" for game in blocked})
    origins.update({game: "pending" for game in pending})
    topics = defaultdict(dict)
    for game, row in games.items():
        if origins[game] == "verified":
            for topic, evidence in row["capability_evidence"]["evidence"].items():
                topics[topic][game] = evidence["state"]
    v18 = dict(origin_by_game=origins, all_origins_verified=all(origins.get(g) == "verified" for g in catalog),
               evidence_by_game=dict(topics), scope="verified_individual_cases",
               distinction_domains_by_game={g: {k: d["state"] for k, d in row["distinction_uses"]["domains"].items()}
                                            for g, row in games.items() if origins[g] == "verified"})
    write_json(args.output, {**verdicts, "required_wins": 25, "wins": wins, "v18":v18,
               "fixed_current_build": identity_ok and (running or stable or bool(blocked)), "final_build_verified":stable,
               "pending_games":pending,"blocked_games":blocked,"awaiting_campaign_seal":running,"cross_level_revision_witnesses":revisions,"resumed_ledgers":resumed,
               "ledger_scope":"confirmed obligations and explicit remaining questions; causal closure graded separately",
               **({"settled_without_dispatch": settlements} if settlements else {}),
               "campaign_manifest": metadata, "games": games, "unverified": failures})
    return STATUS_EXIT[aggregate_status(verdicts.values())]


def added_empty_handoffs(identity, prior, audited):
    """Distinguish an absent old column from a missing row of a published column."""
    if not isinstance(prior, dict) or prior.keys() == audited.keys():
        return None
    # No row-bearing report or unknown schema change may be inferred. Read
    # the producer's actual verifier as data. bounded_origin independently
    # binds this exact commit to the native launch and its private seal.
    commit = identity.get("git_commit")
    empty = dict(boundaries=0, paid=0, waiting=0, rows=[])
    if (not isinstance(commit, str) or not re.fullmatch("[0-9a-f]{40}", commit)
            or prior.keys() - audited.keys() or audited.keys() - prior.keys() != {"level_handoffs"}
            or "scoped_uses" not in prior
            or json.dumps(audited["level_handoffs"], sort_keys=True) != json.dumps(empty, sort_keys=True)):
        return None
    src = subprocess.run(["git", "--no-replace-objects", "cat-file", "blob",
                          commit + ":scripts/v14_public_validation.py"],
                         cwd=Path(__file__).resolve().parents[1], capture_output=True)
    if (src.returncode or b"level_handoffs" in src.stdout or b"def audit_game(" not in src.stdout
            or b'"scoped_uses": scoped_audit.report()' not in src.stdout):
        return None
    return hashlib.sha256(src.stdout).hexdigest()


def repeat_failed_audit(root, identity, result, public, audited, template):
    """Return a new read-only assessment of an original verifier exception.

    An unsealed launch, an incomplete attempt, or a conflicting positive
    verdict cannot enter by this route. Keep the original verdict intact.
    """
    from scripts.v18_public_pair import bounded_origin

    from scripts.v21_metered_motion import PRIORITY_MASK

    prior = result.get("independent_verification")
    overrides = identity.get("diagnostic_overrides")
    failed_reader = (isinstance(prior, dict) and set(prior) == {"error", "detail"}
                     and result.get("v18_origin") == dict(status="unverified", stage="audit_game", **prior)
                     and "effective_template_match" not in result)
    # The original finalizer omitted these two options despite validating the
    # template. Only this precise failure can be re-read after a full audit.
    failed_option = (type(overrides) is dict and (PRIORITY_MASK in overrides or "withhold_regulation_sequence" in overrides)
                     and result.get("effective_template_match") is True
                     and result.get("v18_origin") == dict(status="unverified", error="ValueError",
                                                        detail="Unexpected diagnostic override"))
    if (not (failed_reader or failed_option) or result.get("budget_completed_or_won") is not False
            or "error" in audited):
        raise ValueError("Expected an original audit_game or diagnostic option exception, with no prior certification")
    if failed_option:
        older = added_empty_handoffs(identity, prior, audited)
        if (not isinstance(prior, dict) or not {"game_id", "ordinary_actions", "receipt_hashes"} <= prior.keys()
                or (prior.keys() != audited.keys() and older is None)):
            raise ValueError("Missing original action audit")
        # Compare the JSON wire values one top-level field at a time. Python
        # tuple/list differences disappear on the wire, booleans and integers do not.
        for key, value in prior.items():
            observed = json.loads(json.dumps(audited[key], allow_nan=False))
            if json.dumps(value, sort_keys=True, allow_nan=False) != json.dumps(observed, sort_keys=True):
                raise ValueError("Changed original action audit field " + key)
    if (sha256_file(template) != identity["agent_template"]
            or not same_public_projection(template, public, identity["game"],
                                          ordinary_cap=result["environment_run"]["budget_ordinary_actions"],
                                          diagnostic_overrides=identity.get("diagnostic_overrides"))):
        raise ValueError("The supplied template does not reproduce the captured configuration")
    candidate = dict(result, independent_verification=audited, effective_template_match=True)
    origin = bounded_origin(root, identity, candidate, audited)
    if origin["status"] != "verified_bounded_launch" or not origin["attempt_completed_or_won"]:
        raise ValueError("Independent recheck did not verify the original launch and complete attempt")
    return dict(candidate, v18_origin=origin, budget_completed_or_won=True)


def checked_capture(directory, *, reaudit_template=None):
    """Reopen the selected original attempt and replay every charged command."""
    from scripts.v18_public_pair import selected_public

    root = directory.resolve()
    identity = json.loads(read_public_file(root, "identity.json")[0])
    result = read_diagnostic_report(root)
    env = result["environment_run"]
    if not isinstance(env, dict):
        raise ValueError("The original diagnostic has no completed environment run")
    public = selected_public(root, identity, env)
    old = result
    original_hash = sha256_file(diagnostic_report_path(root)) if reaudit_template is not None else None
    origins = {}
    control_links, program_links = {}, {}
    audited = audit_game(public, identity["game"], measure_costs=True, replay_groups=origins,
                         control_links=control_links, program_links=program_links)
    if reaudit_template is not None:
        result = repeat_failed_audit(root, identity, old, public, audited, reaudit_template)
    capture = summarize_capture(root, identity, result, public, audited)
    if reaudit_template is not None:
        if original_hash != sha256_file(diagnostic_report_path(root)):
            raise ValueError("Original report changed during recheck")
        capture["summary"]["independent_recheck"] = dict(original_report_sha256=original_hash,
            original_origin=old["v18_origin"], original_completed=old["budget_completed_or_won"],
            verifier_sha256=sha256_file(Path(__file__)), origin_verifier_sha256=sha256_file(
                Path(__file__).with_name("v18_public_pair.py")), reader_sha256=sha256_file(
                Path(__file__).resolve().parents[1] / "tests/bench/v14_computation_process.py"))
        receipt = old["independent_verification"]
        if "error" not in receipt and receipt.keys() != audited.keys():
            producer = added_empty_handoffs(identity, receipt, audited)
            if producer is None:
                raise ValueError("Original action audit schema changed during recheck")
            capture["summary"]["independent_recheck"].update(
                original_verifier_sha256=producer, additional_empty_fields=["level_handoffs"])
    if control_links:
        capture["summary"]["control_lineage"] = control_links
    if program_links:
        capture["summary"]["program_applications"] = program_links
    capture["confirmed_origins"] = origins
    return capture


def summarize_capture(root, identity, result, public, audited):
    from scripts.v18_public_pair import bounded_origin, observed_trace, strategy_digest

    env = result["environment_run"]
    origin = bounded_origin(root, identity, result, audited)
    if origin["status"] == "verified_bounded_launch" and (
            result.get("v18_origin") != origin or result.get("budget_completed_or_won") is not True):
        raise ValueError("Current launch evidence differs from the bounded capture")
    material = observed_trace(public, audited)
    strategy = strategy_digest(tomllib.loads(read_public_file(public, "agent.toml")[0].decode()))
    usage = {}
    usage_file = public / "solver-usage.txt"
    for line in (read_public_file(public, "solver-usage.txt")[0].decode().splitlines() if usage_file.is_file() else ()):
        line = line.strip()
        for key, name in (("User time (seconds)", "cpu_user_seconds"), ("System time (seconds)", "cpu_system_seconds"),
                          ("Maximum resident set size (kbytes)", "peak_rss_kib")):
            if line.startswith(key + ":"):
                usage[name] = float(line.split(":", 1)[1])
    cost = {"cold_capture_through_close_seconds": env["capture_seconds"], "solver_usage": usage,
            "physical_evidence": audited["physical_evidence"],
            "stored_public_bytes": sum(f.stat().st_size for f in public.rglob("*") if f.is_file()),
            "cold_supervisor_start": audited["startup"], "per_action_seconds": audited["per_action"],
            "action_phase_seconds": {k: {"total": sum(v), "median": statistics.median(v), "observations": len(v)}
                                     for k, v in audited["timing_seconds"].items()}}
    summary = {"game_id": audited["game_id"], "build": identity, "effective_strategy_sha256": strategy, "origin": origin,
        "capability_evidence": audited["capability_evidence"], "distinction_uses": audited["distinction_uses"],
        "source_unchanged": identity["solver_sources"] == result["solver_sources_at_end"], "cost": cost,
        **({"recursive_discovery": audited["recursive_discovery"]} if "recursive_discovery" in audited else {}),
        "learning_discovery_version": audited.get("learning_discovery_version", 0),
        "unverified_questions": audited.get("P46_unverified_questions", []),
        "numeric_revisions": audited.get("numeric_revisions"),
        **({"numeric_guards": audited["numeric_guards"], "numeric_dispatch": audited["numeric_dispatch"]}
           if "numeric_guards" in audited else {}),
        **({"settled_without_dispatch": audited["settled_without_dispatch"]}
           if "settled_without_dispatch" in audited else {}),
        "actual_actions": audited["ordinary_actions"], "observed_progress": audited["progress"], "WIN": audited["WIN"],
        "dispatch_sources": audited["dispatch_sources"], "cross_level_revisions": audited["P45_confirmed_revisions"],
        "obligation_ledger": audited["P46_current_ledger"], "coverage": audited["action_parameter_reach"]}

    if "timing_effects" in audited:
        summary["timing_effects"] = audited["timing_effects"]
    if "timing_probes" in audited:
        summary["timing_probes"] = audited["timing_probes"]
    if "level_handoffs" in audited:
        summary["level_handoffs"] = audited["level_handoffs"]
    if "receipt_guards" in audited:
        summary["receipt_guards"] = audited["receipt_guards"]
    if "motion_priority" in audited:
        summary["motion_priority"] = audited["motion_priority"]
    if "information_routes" in audited:
        summary["information_routes"] = audited["information_routes"]
    if "exact_responses" in audited:
        summary["exact_responses"] = audited["exact_responses"]
    if "role_frontiers" in audited:
        summary["role_frontiers"] = audited["role_frontiers"]
    if "member_concepts" in audited:
        summary["member_concepts"] = audited["member_concepts"]
    if "command_domains" in audited:
        summary["command_domains"] = audited["command_domains"]
    if any(step.get("contexts") for step in audited.get("recursive_discovery", ())):
        from scripts.v19_context import experiment_report
        summary["context_experiments"] = experiment_report(audited["recursive_discovery"])
    categories = [step["category"] for step in audited.get("recursive_discovery", ()) if "category" in step]
    if categories:
        from scripts.v19_action_category import category_report
        summary["action_category"] = category_report(categories)
    return dict(public=public, trace=material, receipts=audited["receipt_hashes"], summary=summary)


def publish_v19_report(capture, output):
    from scripts.v14_public_windows import verify_capture_windows

    summary = capture["summary"]
    verified = verify_capture_windows(capture, audit_game, compact=True)
    write_json(output, verified_v19_report(summary, verified))


def verified_v19_report(summary, verified):
    if (verified["recorded_categories"] != summary["actual_actions"]
            or not verified.get("terminal_diagnosis") or summary["learning_discovery_version"] < 5):
        raise ValueError("V19 classification did not cover all ordinary actions")
    verified.update(scope="verified_bounded_launch", origin=summary["origin"],
                    ordinary_action_budget=summary["build"]["ordinary_action_budget"],
                    strategy_sha256=summary["effective_strategy_sha256"], progress=summary["observed_progress"],
                    cold_seconds=summary["cost"]["cold_capture_through_close_seconds"],
                    cost={k: v for k, v in summary["cost"].items() if k != "physical_evidence"})
    return verified


def compare(args):
    from scripts.v18_public_pair import compare_traces
    from scripts.v18_replay_binding import bound_replay

    arms = {k: checked_capture(getattr(args, k)) for k in ("baseline", "candidate")}
    baseline, candidate = (arms[k]["summary"] for k in ("baseline", "candidate"))
    a, b = baseline["build"], candidate["build"]
    if a["game"] != b["game"] or a["ordinary_action_budget"] != b["ordinary_action_budget"]:
        raise ValueError("Both controllers must have the same public game and ordinary action budget")
    pair = compare_traces(arms)
    shared = pair["shared"]
    replay_binding, equivalent, replay_costs = bound_replay(args.replay, arms, pair)
    write_json(args.output, {"game": a["game"], "ordinary_action_budget": a["ordinary_action_budget"],
        "shared_observed_prefix_including_reset": shared, "initial_observation_matches": bool(shared),
        "first_unpaired_actions": [row["action"] if row else None for row in pair["first_unpaired"].values()],
        "v18_bounded_comparison": pair,
        "read_only_binding": replay_binding, "H1_read_only": equivalent, "H2_read_only_costs": replay_costs,
        "H2_public_rollout_costs": {"baseline": baseline["cost"], "candidate": candidate["cost"]},
        "H3_observed_controls": {"baseline": baseline, "candidate": candidate},
        "causal_comparison": "independent public rollouts after their first observed divergence",
        "P44": "not_decided_by_a_bounded_pair"})
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    small = sub.add_parser("diagnostic")
    small.add_argument("--game", required=True)
    small.add_argument("--budget", required=True, type=int)
    small.add_argument("--output", required=True, type=Path)
    small.add_argument("--agent", required=True, type=Path)
    small.add_argument("--bundle", required=True, type=Path)
    small.add_argument("--measure-origin-prices", action="store_true",
                       help="Compare independently verified origin readers across closed windows")
    small.add_argument("--withdraw-scoped-use", help="After payment, isolate SEQUENCE/USE_ID, SEQUENCE/motion-selected, SEQUENCE/motion-alternate or SEQUENCE/motion-both")
    small.add_argument("--withhold-regulation-sequence", type=int,
                       help="Exclude the later regulatory proposal on one public command sequence including resets")
    small.add_argument("--withhold-motion-priority-sequence", type=int,
                       help="Omit one verified service from first-encounter priority only, preserving the permission")
    small.add_argument("--withhold-motion-grant-sequence", type=int,
                       help="Exclude the metered permission earned by one confirmed sequence before offer generation")
    small.add_argument("--withdraw-click-sequence", type=int,
                       help="Exclude one public command sequence (including resets) from click-domain learning only")
    small.add_argument("--julia-trace-compile", action="store_true",
                       help="Log Julia compilation timings to solver.log during the initial solver launch")
    small.add_argument("--julia-opt-level", type=int, choices=range(4),
                       help="Override native Julia optimization for this bounded diagnostic only")
    small.add_argument("--v19-report", type=Path,
                       help="Verify windows against the terminal replay and write a compact V19 report outside the run")
    full = sub.add_parser("audit")
    full.add_argument("--campaign", required=True, type=Path)
    full.add_argument("--bundle", type=Path)
    full.add_argument("--agent", type=Path)
    full.add_argument("--output", required=True, type=Path)
    ledger = sub.add_parser("ledger",help="Read confirmed ordinary actions and effective verdicts from the original records")
    ledger.add_argument("--public",required=True,type=Path)
    categories = sub.add_parser("action-categories", help="Report the action categories and coverage of an independently audited prefix")
    categories.add_argument("--public", type=Path, required=True)
    categories.add_argument("--output", type=Path, required=True)
    windows = sub.add_parser("windows", help="Independently audit groups of five confirmed ordinary actions")
    windows.add_argument("--public", required=True, type=Path)
    windows.add_argument("--output", type=Path, help="Stream the report atomically as JSON, or gzip with a .gz suffix")
    windows.add_argument("--v19-summary", action="store_true",
                         help="Publish only audited V19 actions, classes, experiment outcomes and method totals")
    windows.add_argument("--audit-dir", type=Path, help="Record independent findings for Codex")
    windows.add_argument("--consumer", help="Notify this Codex execution session")
    feedback = sub.add_parser("codex-feedback", help="Read and update the durable Codex handoff")
    operations = feedback.add_subparsers(dest="feedback_operation", required=True)
    pending = operations.add_parser("pending")
    pending.add_argument("--audit-dir", required=True, type=Path)
    pending.add_argument("--consumer")
    pending.add_argument("--after", type=int)
    pending.add_argument("--acknowledge", type=int)
    claim = operations.add_parser("claim")
    claim.add_argument("--audit-dir", required=True, type=Path)
    claim.add_argument("--issue", required=True)
    claim.add_argument("--consumer", required=True)
    claim.add_argument("--version", type=int)
    claim.add_argument("--replace-generation", type=int)
    next_claim = operations.add_parser("claim-next", help="Resume or claim the next routed repair")
    next_claim.add_argument("--audit-dir", required=True, type=Path)
    next_claim.add_argument("--consumer", required=True)
    ingestion = operations.add_parser("audit-ingestion", help="Audit a failed terminal window from its original dispatch")
    ingestion.add_argument("--public", required=True, type=Path)
    ingestion.add_argument("--window", required=True, help="Original terminal window identity")
    ingestion.add_argument("--audit-dir", type=Path, help="Publish the verified failure outside the public evidence")
    ingestion.add_argument("--consumer", help="Route a verified failure to this Codex session")
    record = operations.add_parser("record")
    record.add_argument("--audit-dir", required=True, type=Path)
    record.add_argument("--claim", required=True)
    record.add_argument("--evidence", required=True, type=Path)
    verify = sub.add_parser("verify-diagnostic", help="Reopen a completed bounded capture including physical evidence")
    verify.add_argument("--capture", type=Path, required=True)
    verify.add_argument("--output", type=Path, required=True)
    verify.add_argument("--v19-report", type=Path,
                        help="Also produce the compact V19 report from the same independent window read")
    verify.add_argument("--reaudit-template", type=Path,
                        help="Recheck an audit or diagnostic option exception against the exact original agent template")
    verify.add_argument("--recheck-context", action="store_true",
                        help="Recompute refuted context predictions and their repairs on the original public rows")
    verify.add_argument("--recheck-categories", action="store_true",
                        help="Rebuild paid categories and compare online, window and replay records when present")
    verify.add_argument("--recheck-discovery", action="store_true",
                        help="Evaluate frozen-command context revisions and held-out menu transfers without dispatch")
    verify.add_argument("--check-windows", action="store_true",
                        help="Reopen the committed snapshot and match the terminal receipt chain step by step")
    pair = sub.add_parser("compare")
    pair.add_argument("--baseline", type=Path, required=True)
    pair.add_argument("--candidate", type=Path, required=True)
    pair.add_argument("--replay", type=Path)
    pair.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.operation in ("verify-diagnostic", "compare"):
        captures = (args.capture,) if args.operation == "verify-diagnostic" else (args.baseline, args.candidate)
        if any(args.output.resolve().is_relative_to(c.resolve()) for c in captures):
            parser.error("Write the independent report outside the original captures")
        if args.operation == "compare":
            return compare(args)
        target = args.v19_report
        if target is not None and (target.resolve().is_relative_to(args.capture.resolve()) or
                                   target.resolve() == args.output.resolve() or target.exists()):
            parser.error("Choose a distinct new V19 report path outside the original capture")
        if args.reaudit_template is not None and args.output.exists():
            parser.error("Choose a fresh output for the independent recheck")
        capture = checked_capture(args.capture, reaudit_template=args.reaudit_template)
        summary = capture["summary"]
        if args.reaudit_template is not None or args.check_windows or target is not None or summary["learning_discovery_version"] >= 5:
            from scripts.v14_public_windows import verify_capture_windows
            if target is not None:
                windows, brief = verify_capture_windows(capture, audit_game, include_compact=True)
                report = verified_v19_report(summary, brief)
            else:
                windows = verify_capture_windows(capture, audit_game)
            summary["window_verification"] = windows
        if args.recheck_context:
            from scripts.v19_context import replay_refutations
            summary["read_only_context_revisions"] = replay_refutations(capture)
        if args.recheck_discovery:
            from scripts.v19_retrospective import replay_discovery
            summary["read_only_discovery"] = replay_discovery(capture)
        if args.recheck_categories:
            from scripts.v19_action_category import project_categories, verify_category_views
            summary["read_only_categories"] = project_categories(capture["public"], capture["receipts"],
                                                                 extended=summary["learning_discovery_version"] >= 6)
            summary["category_verification"] = verify_category_views(summary)
        publish_diagnostic(args.output, diagnostic_chunks(summary))
        if target is not None:
            write_json(target, report)
        return 0 if summary["origin"]["status"] == "verified_bounded_launch" else 1
    if args.operation == "action-categories":
        from scripts.v19_action_category import public_action_categories
        from scripts.v14_public_windows import public_action_window_report

        if args.output.resolve().is_relative_to(args.public.resolve()):
            parser.error("Write the category report outside the original public evidence directory")
        report = public_action_window_report(args.public, audit_game, summary=True)
        write_json(args.output, public_action_categories(args.public.resolve(), report))
        return 0
    if args.operation == "windows":
        from scripts.v14_public_windows import public_action_window_report, public_window_summary
        from tddesc_tools.codex_feedback import project_window_report

        if args.output is not None and args.output.resolve().is_relative_to(args.public.resolve()):
            parser.error("Window output must be outside the original public evidence directory")
        result = public_action_window_report(args.public, audit_game,
                                             summary=args.v19_summary and args.audit_dir is None)
        output = result
        if args.v19_summary:
            from scripts.v19_action_category import compact_windows
            output = compact_windows(args.public, result)
        if args.audit_dir is not None:
            project_window_report(args.audit_dir, result, consumer=args.consumer)
        if args.output is None:
            for block in diagnostic_chunks(output):
                sys.stdout.write(block.decode("utf-8"))
        else:
            publish_diagnostic(args.output, diagnostic_chunks(output))
            print(public_window_summary(result))
        return 0
    if args.operation == "codex-feedback":
        from tddesc_tools.codex_feedback import FeedbackLedger

        if args.feedback_operation == "audit-ingestion":
            from scripts.v14_public_diagnosis_audit import audit_recorded_ingestion_failure
            from tddesc_tools.codex_feedback import feedback_dir, publish_ingestion_failure

            result = audit_recorded_ingestion_failure(args.public, args.window)
            if args.audit_dir is not None:
                ledger = FeedbackLedger(feedback_dir(args.audit_dir, args.public))
                result["notice_sequence"] = publish_ingestion_failure(ledger, result, consumer=args.consumer)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        ledger = FeedbackLedger(args.audit_dir)
        if args.feedback_operation == "pending":
            result = ledger.pending(args.consumer, after=args.after, acknowledge=args.acknowledge)
        elif args.feedback_operation == "claim":
            result = ledger.claim(args.issue, args.consumer, version=args.version,
                                  replace_generation=args.replace_generation)
        elif args.feedback_operation == "claim-next":
            result = ledger.claim_next(args.consumer)
        else:
            result = ledger.record(args.claim, json.loads(args.evidence.read_bytes()))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.operation == "ledger":
        result=live_cognitive_progress(args.public, verify_receipts=True)
        if result is None:
            raise ValueError("No stable cognitive snapshot with a confirmed public event")
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    root = Path.cwd()
    return diagnostic(root, args) if args.operation == "diagnostic" else audit(root, args)


if __name__ == "__main__":
    raise SystemExit(main())
