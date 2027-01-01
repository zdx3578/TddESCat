"""A frozen single-supplier check of a recursively substituted whole.

Coverage supplies the competing vote. Every order is frozen before issuing
an action. Python reconstructs the forecast and the payment from public
pixels. Only the offline reviewer opens earlier history.
"""

import argparse
from collections import Counter
import gzip
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
from time import perf_counter_ns
import tomllib

import numpy as np

from scripts import v22_recursive_trials as w
from scripts.v22_generated_reads import original
from scripts.v22_operational import action
from tests.bench.v21_unseen_protocol import (
    Issue,
    RESET,
    canonical,
    digest,
    require,
    save,
    validate_reply,
)
from tests.bench.v21_unseen_stream import PublicSDK, append
from tests.bench.v22_directed_live import (
    ROOT,
    Schedule,
    client,
    effects,
    git,
    grid_to_screen,
    sha,
    verify_bundle,
)

CONFIG = ROOT / "config/v22_whole.toml"


def settings():
    block = tomllib.loads(CONFIG.read_text())
    public = tomllib.loads((CONFIG.parent / block["public"]).read_text())
    suite = tomllib.loads((CONFIG.parent / public["suite"]).read_text())
    slots = suite["game_ids"]
    require(
        block["version"] == 2 and len(set(slots)) == len(slots) == 25,
        "wrong public panel",
    )
    return dict(
        schedule=block,
        slots=slots,
        steps=public["stages"]["public50"],
        interval=public["stages"]["diagnosis"],
        versions=[public["versions"][k] for k in ("gap", "cap", "finsets_for_cap")],
    )


def worker():
    return (CONFIG.parent / settings()["schedule"]["worker"]).resolve(strict=True)


def fingerprints():
    sources = (
        CONFIG,
        worker(),
        Path(__file__).resolve(),
        Path(w.__file__).resolve(),
        ROOT / "scripts/v22_recursive_wholes.py",
        ROOT / "scripts/v22_generated_reads.py",
        ROOT / "tests/bench/v22_directed_live.py",
        ROOT / "tests/bench/v21_unseen_protocol.py",
        ROOT / "tests/bench/v21_unseen_stream.py",
        ROOT / "tests/bench/v21_quotient_live.py",
    )
    return {str(p.relative_to(ROOT)): digest(p) for p in sources}


def register(bundle, julia):
    identity = settings()
    require(not git("status", "--porcelain"), "freeze in a clean worktree")
    verify_bundle(bundle, identity["slots"])
    return dict(
        identity,
        build=git("rev-parse", "HEAD"),
        tree=git("rev-parse", "HEAD^{tree}"),
        scripts=fingerprints(),
        sdk=version("arc-agi"),
        engine=version("arcengine"),
        julia=subprocess.check_output([julia, "--version"], text=True).strip(),
        purpose="joint observation before and after internal substitution",
        control=False,
        progress_source="FrameDataRaw.levels_completed",
    )


def check_order(plan, samples, prior, commands, base, groups, ledger, offer):
    trial = w.propose(ledger, plan, samples, prior, commands, None, groups, version=2)
    arb = offer["ar"]
    selected = list(action(arb["choice"]["action"]))
    require(
        selected == offer["command"] and tuple(selected) in commands, "foreign command"
    )
    admission = w.admission(
        arb, dict(plan, **({"whole_trial": trial} if trial else {})), selected
    )
    contracts = [c for c in arb["contracts"] if "whole_probe" in c]
    if trial:
        require(
            admission["without"] == list(base)
            and len(contracts) == int(admission["served"])
            and (
                not contracts
                or contracts[0]["whole_probe"] == w.probe_for(plan["before"], trial)
            ),
            "question did not reach the original arbiter",
        )
    else:
        require(tuple(selected) == base and not contracts, "unaccounted vote")
    body = dict(
        before=plan["before"],
        selected=selected,
        reads=plan["reads"],
        whole_trial=trial,
        whole_admission=admission,
    )
    require(
        sha(offer["order"]) == sha(dict(body, seal=sha(body))),
        "unreproducible pre-action binding",
    )
    return offer["order"]


def check_payment(order, prior, frames, identity, boundary, groups, ledger, delivered):
    selected = order["selected"]
    continuous = boundary == "continuous"
    group = (
        sha([list(prior.shape), prior.ravel(order="F").tolist(), selected])
        if continuous
        else None
    )
    groups[identity] = group
    measured = service = None
    if order["whole_trial"]:
        measured = w.measure(
            order, identity, boundary, {"frame": frames}, groups, prior
        )
        if measured["served"]:
            service = (
                "resolved"
                if measured["status"] in ("supported", "refuted")
                else "pending"
            )
    expected = dict(event=identity, selected=selected, whole_trial=measured)
    require(
        sha(delivered["payment"]) == sha(expected)
        and delivered["group"] == group
        and delivered["service_status"] == service,
        "altered paid observation",
    )
    w.retain(ledger, order, dict(expected, boundary=boundary))
    return measured


class Journal:
    """Playback always reconstructs the same requests from the last receipt."""

    def __init__(self, stream, request, sdk):
        self.stream = stream
        self.request = request
        self.sdk = sdk
        self.when = 0

    def get(self, kind, number, compute):
        if self.request:
            t = perf_counter_ns()
            result = compute()
            packet = dict(data=result, elapsed_ns=perf_counter_ns() - t)
            append(
                self.stream, kind, number, packet, durable=kind in ("dispatch", "reset")
            )
        else:
            line = self.stream.readline()
            row = json.loads(line)
            require(
                row["kind"] == kind
                and row["number"] == number
                and row["time_ns"] >= self.when
                and canonical(row) + b"\n" == line,
                "changed journal order",
            )
            self.when = row["time_ns"]
            packet = row["value"]
        data = packet["data"]
        require(
            0 <= data.get("native_ns", 0) <= packet["elapsed_ns"], "impossible latency"
        )
        return data, packet["elapsed_ns"]


def classify(order, measured):
    result = Counter(actions=1)
    trial = order["whole_trial"]
    if not trial:
        result["no_offer"] = 1
        return result
    issue = order["whole_admission"]
    status = measured["status"]
    result.update(w.counts(dict(trial=trial, issued=issue, payment=measured)))
    result["offered_" + trial["stage"]] += 1
    result[
        "selection/"
        + (
            "changed"
            if issue["served"] and issue["changed"]
            else "same"
            if issue["served"]
            else "not_selected"
            if issue["ranked"]
            else "refused"
        )
    ] += 1
    if status in ("supported", "refuted"):
        result["observed"] += 1
        result["correct"] += status == "supported"
        result["bool_correct"] += measured["actual"] == trial["abstracted"]
        result["original_only"] += (
            status == "supported" and measured["actual"] != trial["abstracted"]
        )
        result["bool_only"] += (
            status == "refuted" and measured["actual"] == trial["abstracted"]
        )
        result["upper_conflict"] += (
            measured["actual"][:2] == [True, True] and not measured["actual"][2]
        )
    if trial["substituted_position"]:
        (record,) = [
            v
            for v in measured["substitutions"]
            if v["position"] == trial["substituted_position"]
        ]
        result["substituted"] += 1
        if issue["served"]:
            result["substitution_issued"] += 1
        if record["status"] in ("agrees", "differs"):
            result["substitution_independent"] += 1
            result["substitution_correct"] += (
                list(map(bool, record["views"])) == trial["predicted"]
            )
        result["used/" + record["status"] + "/" + status] += 1
    return result


def session(journal, spec, slot, report=None):
    game = spec["slots"][slot]
    schedule = Schedule(spec["schedule"]["study"], slot)
    counts = Counter()
    prior = None
    step = 0
    start, _ = journal.get("start", 0, lambda: journal.request(kind="start"))
    require(start == dict(versions=spec["versions"]), "wrong category backend")
    before = None
    while step < spec["steps"] and not (prior and prior.current[0] == "WIN"):
        if prior is None or prior.current[0] == "GAME_OVER":
            issue = Issue(step, RESET, {})
            reset, _ = journal.get("reset", step, lambda: dict(command=RESET))
            require(tuple(reset["command"]) == RESET, "not a reset")
            response, _ = journal.get(
                "anchor", step, lambda: journal.sdk.call(game, issue)
            )
            prior = validate_reply(response, issue, prior)
            before = sha([before, RESET, response["frame"], prior.menu])
            reply, _ = journal.get(
                "observed",
                step,
                lambda: journal.request(
                    kind="anchor", event=before, image=response["frame"][-1]
                ),
            )
            require(reply == dict(status="observed"), "missing reset confirmation")
            groups, ledger, samples, anchor = {}, {}, [], before
        commands, base = schedule.offer(prior)
        remaining = spec["steps"] - step
        step += 1
        plan = dict(
            mode="full",
            anchor=anchor,
            before=before,
            reads=[anchor] + [x.event for x in samples],
            protection=dict(remaining=remaining),
        )
        grid = np.frombuffer(prior.image, dtype=np.uint8).reshape(64, 64)
        offer, prepare = journal.get(
            "dispatch",
            step,
            lambda: journal.request(
                kind="offer",
                commands=commands,
                base=base,
                before=before,
                remaining=remaining,
            ),
        )
        order = check_order(plan, samples, grid, commands, base, groups, ledger, offer)
        cmd = grid_to_screen(tuple(order["selected"]), prior)
        issue = Issue(step, cmd, {})
        response, _ = journal.get(
            "receipt", step, lambda: journal.sdk.call(game, issue)
        )
        answer = validate_reply(response, issue, prior)
        frames = response["frame"]
        event = sha([before, cmd, frames, answer.menu])
        boundary = effects(prior, answer, cmd)
        settled, pay = journal.get(
            "settlement",
            step,
            lambda: journal.request(
                kind="pay", event=event, echo=cmd, frames=frames, boundary=boundary
            ),
        )
        observed = check_payment(
            order, grid, frames, event, boundary, groups, ledger, settled
        )
        delta = classify(order, observed)
        delta.update(
            prepare_ns=prepare,
            pay_ns=pay,
            native_ns=offer["native_ns"] + settled["native_ns"],
        )
        delta[boundary] += 1
        for k in range(1, 8):
            label = (
                "unavailable"
                if k not in prior.menu
                else "sent"
                if cmd[0] == k
                else "available_not_sent"
            )
            delta[f"{k}/{label}"] += 1
        for key in (
            "whole_proposed",
            "whole_served",
            "observed",
            "correct",
            "bool_correct",
            "substitution_independent",
            "substitution_correct",
        ):
            if delta[key]:
                delta[f"{cmd[0]}/" + key] += delta[key]
        counts.update(delta)
        if report is not None:
            report(game, step, prior, order, observed, delta, boundary, event)
        if boundary == "continuous":
            windows = [np.asarray(f, dtype=np.uint8).ravel() for f in frames]
            samples.append(
                original(
                    dict(event_id=event, before_ref=before),
                    list(cmd),
                    grid.ravel(),
                    windows,
                )
            )
        else:
            groups, ledger, samples, anchor = {}, {}, [], event
        prior, before = answer, event
        if journal.request and step % spec["interval"] == 0:
            print(
                game,
                step,
                counts["whole_proposed"],
                counts["whole_served"],
                counts["substituted"],
                flush=True,
            )
    last, _ = journal.get("end", step, lambda: journal.request(kind="end"))
    require(
        last == dict(status="closed")
        and (journal.request or not journal.stream.read(1)),
        "unfinished session",
    )
    return dict(game=game, steps=step, counts=counts, progress=prior.current[1])


def collect(output, bundle, julia):
    spec = register(bundle, julia)
    output.mkdir(parents=True, exist_ok=False)
    (output / "public").mkdir()
    save(output / "registration.json", dict(declaration=spec, seal=sha(spec)))
    rows = []
    print("registered", sha(spec), flush=True)
    with (
        client(output, julia, CONFIG, worker(), spec["build"]) as request,
        (output / "progress.jsonl").open("xb") as log,
    ):
        for i, game in enumerate(spec["slots"]):
            sdk = PublicSDK(bundle, output / "sdk" / game)
            path = output / "public" / (game + ".jsonl.gz")
            with gzip.open(path, "xb", compresslevel=2) as stream:
                row = session(Journal(stream, request, sdk), spec, i)
            row["raw"] = digest(path)
            rows.append(row)
            log.write(canonical(row) + b"\n")
            log.flush()
    require(register(bundle, julia) == spec, "changed whole trial")
    result = dict(
        seal=sha(spec),
        steps=sum(q["steps"] for q in rows),
        receipts=sha(rows),
        complete=True,
    )
    save(output / "completed.json", result)
    print(result, flush=True)


def previous_inputs(root, path):
    """Offline only. Collapse input aliases across old and recent panels."""
    from tests.bench import v22_blind_review as b

    keys = b.old_inputs(
        b.specification("public50"), root / "old-1.json", root / "official-diagnosis-1"
    )
    baseline = len(keys)
    receipts = settings()["schedule"]["priors"]
    for folder, seal in receipts.items():
        data = root / folder
        spec, logs = b.records(data)
        done = b.read(data / "completed.json")
        require(
            done["complete"]
            and done["receipts"] == seal == sha(logs)
            and done["seal"] == sha(spec),
            "unsealed reference panel",
        )
        total = 0
        for item in logs:
            name = item["game"] + ("-" + str(item["arm"]) if "arm" in item else "")
            filename = data / "public" / (name + ".jsonl.gz")
            require(digest(filename) == item["raw"], "changed input archive")
            pixels = None
            with gzip.open(filename, "rb") as stream:
                for row in map(json.loads, stream):
                    if row["kind"] in ("anchor", "receipt"):
                        pixels = bytes(
                            v for line in row["value"]["frame"][-1] for v in line
                        )
                    if row["kind"] == "dispatch":
                        packet = row["value"]
                        cmd = packet["offer" if "arm" in item else "dispatch"][
                            "command"
                        ]
                        keys.add(sha([pixels.hex(), cmd]))
                        total += 1
        require(total == done["steps"], "missing public observation")
    save(path, dict(baseline=baseline, priors=receipts, inputs=sorted(keys)))
    print("distinct", len(keys), digest(path))


def paired_effect(games):
    import random

    effects = {
        game: c.get("correct", 0) - c.get("bool_correct", 0)
        for game, c in games.items()
    }
    require(bool(effects), "empty study")
    gain = sum(effects.values())
    values = list(effects.values())
    rng = random.Random(131)
    totals = sorted(sum(rng.choices(values, k=len(values))) for _ in range(2000))
    return dict(
        net=gain,
        except_best=gain - max(values),
        contributing=sum(v != 0 for v in values),
        by_game=effects,
        grouped_interval=[totals[49], totals[1949]],
    )


def review(source, index, output):
    from tests.bench.v22_blind_review import records, read

    spec, logs = records(source)
    meta = settings()
    require(
        all(spec[k] == v for k, v in meta.items())
        and not spec["control"]
        and spec["tree"] == git("rev-parse", spec["build"] + "^{tree}"),
        "altered header",
    )
    require(spec["scripts"] == fingerprints(), "unregistered whole source")
    require(
        {f.name for f in (source / "public").iterdir()}
        == {g + ".jsonl.gz" for g in meta["slots"]},
        "missing or unregistered public receipts",
    )
    for filename, address in spec["scripts"].items():
        path = ROOT / filename
        require(
            path.is_relative_to(ROOT)
            and digest(path) == address == git_digest(spec["build"], filename),
            "different whole implementation",
        )
    require(
        [s["game"] for s in logs] == spec["slots"]
        and read(source / "completed.json")
        == dict(
            seal=sha(spec),
            steps=sum(s["steps"] for s in logs),
            receipts=sha(logs),
            complete=True,
        ),
        "unsealed whole panel",
    )
    require(
        digest(index) == spec["schedule"]["index_sha256"], "changed old input index"
    )
    archive = read(index)
    require(archive["priors"] == spec["schedule"]["priors"], "different prior panels")
    old = set(archive["inputs"])
    seen = set()
    examples = {}
    totals, novel = Counter(), Counter()
    fresh_by_game = {g: Counter() for g in meta["slots"]}
    output.mkdir(parents=True, exist_ok=False)
    target = output / "stages.jsonl.gz"
    with gzip.open(target, "xb") as out:
        for i, row in enumerate(logs):
            game = row["game"]
            path = source / "public" / (game + ".jsonl.gz")
            require(digest(path) == row["raw"], "changed session")
            trace = []

            def report(game, step, prior, order, observed, delta, boundary, event):
                key = sha([prior.image.hex(), order["selected"]])
                fresh = key not in seen and key not in old
                seen.add(key)
                if fresh:
                    novel.update(delta)
                    fresh_by_game[game].update(delta)
                totals.update(delta)
                trial = order["whole_trial"]
                note = dict(
                    game=game,
                    step=step,
                    identity=key,
                    fresh=fresh,
                    event=event,
                    command=order["selected"],
                    boundary=boundary,
                    counts=delta,
                    receipt=observed,
                )
                if trial:
                    note["trial"] = trial
                    note["admission"] = order["whole_admission"]
                    suffix = trial["stage"] + "/" + observed["status"]
                    examples.setdefault(suffix, note)
                    if trial["substituted_position"]:
                        (hist,) = [
                            s
                            for s in observed["substitutions"]
                            if s["position"] == trial["substituted_position"]
                        ]
                        name = "substitution/" + hist["status"] + "/" + suffix
                        examples.setdefault(name, note)
                        if fresh:
                            examples.setdefault("fresh/" + name, note)
                trace.append(note)
                if step % spec["interval"] == 0 or step == row["steps"]:
                    out.write(
                        canonical(dict(game=game, through=step, rows=trace)) + b"\n"
                    )
                    trace.clear()

            with gzip.open(path, "rb") as f:
                actual = session(Journal(f, None, None), spec, i, report)
            require(
                not trace and sha(dict(actual, raw=row["raw"])) == sha(row),
                "different session",
            )
    require(
        totals["actions"] == sum(x["steps"] for x in logs)
        and totals["observed"] == totals["whole_supported"] + totals["whole_refuted"]
        and totals["substitution_independent"]
        <= totals["substitution_issued"]
        <= totals["whole_served"],
        "incorrect opportunity denominators",
    )
    result = paired_effect({x["game"]: x["counts"] for x in logs})
    answer = dict(
        effect=result,
        fresh_effect=paired_effect(fresh_by_game),
        build=spec["build"],
        seal=sha(spec),
        counts=totals,
        new=novel,
        examples=examples,
        stages=digest(target),
        control=False,
        whole_frame=False,
    )
    save(output / "report.json", answer)
    print(totals)


def git_digest(commit, filename):
    from hashlib import sha256

    return sha256(
        subprocess.check_output(["git", "show", commit + ":" + filename], cwd=ROOT)
    ).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    for key, fields in (
        ("index", ("root", "output")),
        ("live", ("bundle", "julia", "output")),
        ("review", ("source", "index", "output")),
    ):
        cmd = sub.add_parser(key)
        for field in fields:
            cmd.add_argument(field, type=Path)
    args = parser.parse_args()
    if args.mode == "index":
        previous_inputs(args.root, args.output)
    elif args.mode == "live":
        collect(args.output, args.bundle.resolve(), args.julia.resolve())
    else:
        review(args.source, args.index, args.output)
