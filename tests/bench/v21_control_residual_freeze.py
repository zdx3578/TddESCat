"""Freeze supplements without changing any registered target, intervention or assigned site."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_control_residual_issue as issue
from tests.bench import v21_control_residual_readings as effects
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import digest, require, save


def code():
    paths = (Path(__file__), Path(effects.__file__), Path(effects.__file__).with_suffix(".g"),
             Path(issue.__file__), Path(issue.__file__).with_suffix(".jl"),
             Path(__file__).with_name("v21_target_control_terms.py"))
    return {p.name: digest(p) for p in paths}


def signed(folder):
    manifest = read(folder/"issued.json")
    require(manifest["schema"] == "residual.issue.v1" and manifest["history"] == issue.PUBLIC
            and manifest["agenda"] == issue.AGENDA and manifest["endpoints"] == issue.ENDPOINTS
            and manifest["artifact"] == digest(folder/"answers.jsonl.gz"), "different residual replay")
    return manifest


def compile_inputs(public, queries, frozen, direct):
    declarations = issue.planned(public, queries, frozen)
    archive = records(direct/"answers.jsonl.gz")
    for (q, nominations, binding), row in zip(declarations, archive, strict=True):
        require(row["issue"] == stamp(binding) and row["prefix"] == q["prefix"], "different public context")
        models = issue.readback(q, issue.demands(q, nominations), row)
        yield q, nominations, models, row


def schedule(args, manifest):
    indices = {}
    work = []
    counts = Counter()
    for q, nominations, models, row in compile_inputs(args.public, args.queries, args.frozen, args.direct):
        roles = [effects.bind(q, *term, models, indices) for term in nominations]
        claims = defaultdict(list)
        for role in roles:
            claims[role["command"]].append(role)
            counts["readings"] += len(role["cells"])
            counts["protected"] += len(role["original"])+len(role["held"])
        for roleset in claims.values():
            if len(roleset) > 1:
                counts["aliases"] += len(roleset)-1
                counts["different_aliases"] += int(len({stamp(r["original"]) for r in roleset}) > 1)
        work.append(dict(game=q["game"], step=q["step"], prefix=q["prefix"], models=stamp(row),
                         extent=q["extent"], roles=roles))
        counts.update(openings=1, selected=len(roles), contacts=len(models), queried=bool(models))
    require(all(counts[k] == manifest["counts"][k] for k in ("openings", "selected", "contacts", "queried")),
            "different supplemental scope")
    return work, list(indices), counts


def freeze(args):
    manifest = signed(args.direct)
    require(signed(args.reverse) == manifest and args.direct.resolve() != args.reverse.resolve(),
            "candidate order changed the forecast or the second computation is missing")
    work, indices, counts = schedule(args, manifest)
    response = effects.native(indices, args.gap, args.gap_root)
    args.output.mkdir(parents=True)
    save(args.output/"readings.json", response)
    totals = defaultdict(Counter)
    output = args.output/"supplements.jsonl.gz"
    with writer(output) as send:
        for question in work:
            contracts = []
            for role in question["roles"]:
                finished = effects.finish(role, question["extent"], response["codes"])
                contracts.append(finished)
                for arm in effects.ARMS:
                    group = totals[arm]
                    extra = finished["arms"][arm]["extra"]
                    group.update(finished["arms"][arm]["counts"])
                    group.update(questions=1, amended=bool(extra), writes=len(extra))
            send(dict(question, roles=contracts))
    header = dict(schema="residual.freeze.v1", readers=digest(args.direct/"issued.json"), code=code(),
                  proof=digest(args.output/"readings.json"), proposals=digest(output), counts=counts,
                  order_checked=True, atoms=len(indices), arms=totals, versions=response["versions"])
    save(args.output/"frozen.json", header)
    print(digest(args.output/"frozen.json"), counts, dict(totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("public", "queries", "frozen", "direct", "reverse", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--gap", required=True)
    parser.add_argument("--gap-root", required=True)
    freeze(parser.parse_args())
