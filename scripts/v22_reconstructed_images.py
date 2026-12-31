"""Independent finite projection and low-level continuation experiment.

The registry has no access to previously chosen motion anchors, member
equations, trajectory readers, clock solvers or future dispatches.
"""
import numpy as np

from scripts import v22_finite_discovery as integers
from scripts import v22_finite_maps as maps
from scripts import v22_motion_composition as images
from scripts import v22_motion_revisions as motion
from scripts.v22_operational import digest, require

LANGUAGE = "joint-reconstruction/v1"


def generated_supports(before, after, event, *, budget=65536):
    result = maps.discover(before, after, origin=event, budget=budget)
    cert = result["certificate"]
    roots, seen, excluded = [], set(), 0
    for r in result["candidates"]:
        if any(i != port for i, port in enumerate(r["ports"], 1)):
            excluded += 1
            continue
        if len(r["colors"]) <= 1:
            continue
        require(r["shared"] and len(r["source"]) == len(r["target"]), "one-point proposal")
        low = tuple(min(v) for v in zip(*r["source"], strict=True))
        offsets = [motion.delta(p, low) for p in r["source"]]
        paint = [int(before[y, x]) for x, y in r["source"]]
        op = cert["plans"][r["request"] - 1]
        require(all(q == tuple(p[k-1] + a for k, a in zip(op["ports"], op["step"], strict=True))
                    for p, q in zip(r["source"], r["target"], strict=True)), "wrong projection")
        seed = dict(kind="union", colors=r["colors"], marker=[], offsets=offsets, paint=paint)
        identity = motion.identifier(seed)
        require(identity not in seen, "duplicate support")
        seen.add(identity)
        ref = digest([LANGUAGE, event, identity, cert["input"], cert["binding"], r["evidence"]])
        roots.append((seed, dict(method="minimal", ref=ref)))
    report = dict(event=event, state=result["state"], requests=cert["distinct"], charged=cert["charged"],
                  checked=cert["checked"], candidates=len(result["candidates"]), excluded=excluded,
                  joint=len(roots), proof=digest(result), origins=[d["ref"] for _, d in roots])
    return roots, report


class Reconstruction:
    def __init__(self, budget=65536):
        require(type(budget) is int and budget >= 0, "bad reconstruction allowance")
        self.review = motion.MotionReview()
        self.pending = False
        self.budget = budget

    def observe(self, event, command, before, after):
        r = self.review
        require(event and event not in r.events and (r.frame is None or np.array_equal(r.frame, before))
                and before.shape == after.shape, "detached public sample")
        roots, report = generated_supports(before, after, event, budget=self.budget)
        r._record(event, command, before, after, r.positions or motion.sites(before), motion.sites(after),
                  roots, components=False)
        self.pending |= report["state"] == "pending"
        return report

    def issue(self, c, invalid=(), *, clock=True, method=True):
        require(type(clock) is bool and type(method) is bool, "unbound catalogue")
        review = self.review
        models = []

        def finish(state):
            plan = dict(version=2, control=False, models=models, trial=None)
            return dict(language=LANGUAGE, authority=False, state=state, models=models,
                        image=motion.commitment(plan, c))

        if not method or LANGUAGE in invalid:
            return finish("removed")
        if self.pending:
            return finish("pending")
        for key, model in review.models.items():
            roots = [j for j in model["roots"] if review.events[j-1] not in invalid
                     and model["origins"][j]["ref"] not in invalid]
            if not roots or key in invalid:
                continue
            start = roots[0]
            body = motion.bind(model["roots"][start], review.frame, review.positions)
            if not body:
                continue
            rows = [r for r in model["rows"] if r["slot"] >= start and r["event"] not in invalid]
            if not any(r["command"] == c for r in rows):
                continue
            predictions = [dict(command=c)]
            images.extend(predictions, review.samples, review.frame, key, model, rows, body, roots, invalid,
                          "full", "rebuilt" if clock else "removed", integers.rebuild)
            if "composition" in predictions[0]:
                models.append(dict(id=key, predictions=predictions))
        return finish("evaluated" if models else "no_consumer")
