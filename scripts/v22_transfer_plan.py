"""Pre-issue and settle a generated role correction on the paid SDK trials."""
from dataclasses import dataclass
from hashlib import sha256
import json

from scripts.v21_capture_identity import action_category_identity
from scripts.v22_operational import digest, require
from scripts.v22_reader_branches import charts, proposals
from scripts.v22_transfer_scope import audit, audit_holdout, evidence_overlap, grouped, ablate, held_scores


def launch_files():
    return ("panels.json", "binding.json", "branch-model.json", "scope-model.json", "scope-holdout.json")


@dataclass(frozen=True)
class Plan:
    files: dict
    request: dict
    issued: dict
    held: list
    sizes: list
    overlap: dict

    @property
    def commitment(self):
        return dict(version=1, commands=len(self.request["commands"]), binding=digest(self.request),
                    files=digest(self.files), projection=digest(self.issued), holdout=digest(self.held),
                    splits=digest(self.sizes), overlap=digest(self.overlap))


def checked(root, ticket):
    require(set(ticket) == set(launch_files()), "missing role files")

    def read(name):
        data = (root/name).read_bytes()
        require(sha256(data).hexdigest() == ticket[name], "changed role plan file")
        return json.loads(data)

    panels, request, baseline, issued, holdout = map(read, launch_files())
    source = dict(training=ticket["panels.json"], application=ticket["binding.json"])
    require(issued["backend"] == action_category_identity() and all(issued[k] == v for k, v in source.items()),
            "different native projection or binding")
    models = [charts(p) for p in panels]
    require(baseline == dict(**source, structures=models, branches=[proposals(m, request) for m in models]),
            "changed role baseline")
    audit(panels, issued, request)
    held, sizes = audit_holdout(panels, request, issued, holdout)
    return Plan(ticket.copy(), request, issued, held, sizes, evidence_overlap(panels, request, issued))


def settle(plan, commitment, replies):
    """Only score the two original projections, on the same complete receipts."""
    require(commitment == plan.commitment, "role commitment changed after signing")
    require(list(replies) == list(map(tuple, plan.request["commands"])), "different issued commands")
    claims = plan.issued["claims"]
    return dict(mode="precommitted", authority=False, ordinary_credit=False, commitment=commitment,
                overlap=plan.overlap, summary=grouped(claims, replies),
                holdout=dict(folds=plan.sizes, **held_scores(claims, plan.held, replies)),
                deletion=ablate(plan.issued, plan.request, replies))


def verify(root, manifest, request, actual, recorded, replies):
    enabled = "v22_transfer_plan.jl" in manifest["verifier"]["benchmarks"]
    generated = request["generated"]
    if not enabled:
        require("scope" not in request and "scope-model.json" not in generated and
                "scope-holdout.json" not in generated and actual is None and recorded is None,
                "unsigned projection in a historical stage")
        return None
    require("scope" in request and actual is not None and recorded is not None, "missing precommitted scope")
    result = settle(checked(root, generated), request["scope"], replies)
    require(actual == recorded == result, "changed role scope after settlement")
    return result
