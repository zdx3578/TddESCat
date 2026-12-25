"""Register an immutable set of control questions without creating any SDK session."""

from collections import Counter
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import gzip
import json
import platform
import time

from tests.bench import v21_cap_stream
from tests.bench.v21_control_archive import load_game, planned_cost
from tests.bench.v21_control_metrics import Summary, conditional_bounds, old_counts, summarize_bounds
from tests.bench.v21_control_protocol import JOINT_SHA256, canonical, digest, documents, identity, require, save
from tests.bench.v21_control_signatures import issuance, reversed_order, validate_scores


def sources():
    directory = Path(__file__).resolve().parent
    files = [directory / f"v21_control_{name}.py" for name in
             ("protocol", "archive", "metrics", "signatures", "register", "replay", "review", "trials")]
    files.append(Path(v21_cap_stream.__file__))
    return {path.name: digest(path) for path in files}


def environment(bundle, archive):
    require(digest(bundle / "offline_public_games_manifest.json") == archive["catalog_sha256"],
            "different public catalog")
    actual = {k: version(k) for k in archive["sdk"]}
    require(actual == archive["sdk"], "different SDK")
    return dict(python=platform.python_version(), sdk=actual, tools=sources())


def history(joint, output):
    archive = identity(joint)
    report = Summary()
    lower, upper = Counter(), Counter()
    observed = Counter()
    for game in archive["games"]:
        frames, actions = load_game(joint, game, archive["ordinary_actions"])
        observed.update(receipts=len(frames), resets=len(frames) - len(actions),
                        windows=sum(len(f.reply.pixels) // (f.reply.width * f.reply.height) for f in frames))
        for item in actions:
            report.observe(item, old_counts(item))
            if item.target:
                lower.update(planned_cost(frames, item, 2))
                upper.update(planned_cost(frames, item, sum(c[0] != 7 for c in item.commands)))
    result = dict(source=JOINT_SHA256, measured="archived_only", observations=observed,
                  planned_two_actions=lower, planned_all=upper, **report.report())
    save(output, result)
    print("archived", result["totals"], flush=True)
    return result


def slice_plan(root, game):
    return root / "plans" / (game + ".jsonl.gz")


def prepare_game(root, game, frames, actions, rows, mode, summary):
    counts, costs, bounds = Counter(), Counter(), Counter()
    issued = Counter(anchors=len(frames) - len(actions))
    path = slice_plan(root, game)
    with gzip.open(path, "xb", compresslevel=3) as out:
        for item in actions:
            row = next(rows, None)
            require(row is not None, "missing signed opportunity")
            choice = item.bind(row)
            issued.update(validate_scores(item, choice, row))
            old = old_counts(item)
            summary.observe(item, old)
            bounds.update(conditional_bounds(item, choice, old))
            branches = item.branches(choice, mode)
            counts.update(opportunities=1, targets=int(bool(item.target)), comparable=int(item.comparable),
                          candidates=len(choice.forecasts), selections=int(choice.selected is not None),
                          changed_target=int(choice.changed_target),
                          old_reused=int(choice.selected == item.action),
                          rival_reused=int(choice.selected == item.baseline),
                          no_proposal=int(bool(item.target) and choice.selected is None),
                          physical=len(branches), isolated=int(item.action[0] == 7))
            costs.update(planned_cost(frames, item, len(branches)))
            out.write(canonical(row) + b"\n")
    return dict(plan=digest(path), counts=counts, planned=costs, issued=issued, bounds=bounds)


def register(joint, signed, root, bundle, mode, reverse=None):
    require(mode in ("selected", "replay-all"), "invalid mode")
    root.mkdir(parents=True, exist_ok=False)
    (root / "plans").mkdir()
    (root / "games").mkdir()
    (root / "batches").mkdir()
    archive = identity(joint)
    runtime = environment(bundle, archive)
    direct = issuance(joint, signed, archive)
    other = reversed_order(joint, signed, archive, direct, reverse) if reverse else None
    started = dict(version=1, mode=mode, started_ns=time.time_ns(), source=JOINT_SHA256,
                   joint=str(joint), bundle=str(bundle), signed=str(signed), signed_sha256=digest(signed),
                   runtime=runtime, machine=platform.node(), issuer=direct, order_check=other)
    save(root / "start.json", started)
    rows = documents(signed)
    summary = Summary()
    details, totals, cost = {}, Counter(), Counter()
    for name in archive["games"]:
        frames, opportunities = load_game(joint, name, archive["ordinary_actions"])
        point = prepare_game(root, name, frames, opportunities, rows, mode, summary)
        require(point["issued"] == Counter(direct["games"][name]), "signer workload disagrees")
        totals.update(point["counts"])
        cost.update(point["planned"])
        details[name] = point
        print("indexed", name, point["counts"]["physical"], flush=True)
    require(next(rows, None) is None, "extra signed opportunities")
    require(sum((r["issued"] for r in details.values()), Counter()) == Counter(direct["totals"]),
            "signed total disagrees")
    save(root / "history.json", summary.report())
    save(root / "bounds.json", summarize_bounds({g: p.pop("bounds") for g, p in details.items()}))
    require(identity(joint) == archive and environment(bundle, archive) == runtime and
            digest(signed) == started["signed_sha256"] and digest(signed.parent / "issued.json") == direct["manifest"],
            "registered input drift")
    if reverse:
        require(digest(reverse) == other["results"]["signed.jsonl.gz"] and
                digest(reverse.parent / "issued.json") == other["manifest"], "reversed output drift")
    record = dict(**started, games=archive["games"], budget=archive["ordinary_actions"], details=details,
                  totals=totals, planned=cost, history=digest(root / "history.json"), bounds=digest(root / "bounds.json"),
                  registered_ns=time.time_ns())
    save(root / "registered.json", record)
    seal = digest(root / "registered.json")
    print("planned", totals, cost, flush=True)
    print("registered", root, seal, flush=True)
    return seal


def verify(root, seal, joint=None, bundle=None, *, check_sdk=False):
    filename = root / "registered.json"
    require(digest(filename) == seal, "wrong registration")
    record = json.loads(filename.read_bytes())
    require(record["version"] == 1 and record["source"] == JOINT_SHA256 and
            record["history"] == digest(root / "history.json") and record["bounds"] == digest(root / "bounds.json"),
            "missing old denominator or conditional bounds")
    raw = identity(joint or Path(record["joint"]))
    require(record["games"] == raw["games"] and record["budget"] == raw["ordinary_actions"],
            "source suite changed")
    require(sources() == record["runtime"]["tools"], "registered scripts have changed")
    if check_sdk:
        require(environment(bundle or Path(record["bundle"]), raw) == record["runtime"], "runtime changed")
    return record


def selected_games(record, names):
    games = record["games"]
    if names is None:
        return list(games)
    require(names and len(names) == len(set(names)) and set(names) <= set(games), "invalid game list")
    return [game for game in games if game in names]


def open_game(root, record, joint, game):
    path = slice_plan(root, game)
    require(digest(path) == record["details"][game]["plan"], "signed slice changed")
    frames, rows = load_game(joint, game, record["budget"])
    plan = []
    costs = Counter()
    for item, raw in zip(rows, documents(path), strict=True):
        signed = item.bind(raw)
        validate_scores(item, signed, raw)
        branches = item.branches(signed, record["mode"])
        costs.update(planned_cost(frames, item, len(branches)))
        plan.append((item, signed, branches, sha256(canonical(raw)).hexdigest()))
    require(costs == Counter(record["details"][game]["planned"]), "branch population changed")
    return frames, plan
