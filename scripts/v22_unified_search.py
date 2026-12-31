"""Independently rebuild demand, program, issue and consumption on a public prefix.

The observer never calls the learner. Only static capability discovery uses
the sealed native package. Products, conflicts and minima use raw occurrences.
"""
from collections import Counter
from functools import lru_cache
import json

from scripts import v22_search_domain, v22_search_methods
from scripts.v22_operational import action, require, digest
from scripts.v22_search_proofs import PublicBlocks, canonical, check_proof, collision, minima as minima

NAME = "unified_search"
MODES = ("full", "shadow", "no_failure", "no_opportunity", "no_discovery", "no_retention")
LEGACY_COSTS = ("preparation", "application", "observed", "direct", "comparison", "solve", "publish")
STAGES = (*LEGACY_COSTS, "probe", "induction")
SRC = "julia/TddESCat/src/"
ROUTES = {"scripts/run.jl": b'"unified_search_version"=>',
          SRC+"OnlineDriver.jl": b"TddESCat.freeze_search(",
          SRC+"OnlineSession.jl": b"settle_search!(",
          SRC+"GeneratedReads.jl": b"observe(d,delta,d.groups,words,word_ids)",
          SRC+"UnifiedSearch.jl": b"function advance_search!(",
          SRC+"SearchSettlement.jl": b"function freeze_search(",
          SRC+"SearchPartitions.jl": b"function coordinate_program(",
          SRC+"SearchCatalog.jl": b"function search_inventory(",
          "gap/ActionCognition/protocol.tsv": b"search_inventory"}


@lru_cache(maxsize=32)
def supplied(commit):
    from scripts.v22_capabilities import snapshot
    method = SRC+"SearchMethods.jl"
    files = snapshot(commit, (*ROUTES, method))
    present = [tag in files.get(name, b"") for name, tag in ROUTES.items()]
    require(not any(present) or all(present), "partial unified search producer")
    source = files.get(SRC+"UnifiedSearch.jl", b"")
    if b"const UNIFIED_SEARCH_VERSION=2" in source:
        require(all(present) and b'include("SearchMethods.jl")' in source
                and b"function revise_search_method!(" in files.get(method, b"")
                and b"revise_search_method!(" in files[SRC+"SearchSettlement.jl"], "unbound search method")
        return 2
    require(method not in files and (not any(present) or b"const UNIFIED_SEARCH_VERSION=1" in source),
            "unrecognized search version")
    return int(all(present))


def declaration(commit, record, source, frozen=False):
    keys = {NAME+"_"+suffix for suffix in ("version", "mode", "build")}
    if not supplied(commit):
        require(not keys.intersection(record), "search on unversioned producer")
        return None
    version, mode = record.get(NAME+"_version"), record.get(NAME+"_mode")
    require(type(version) is int and version == (0 if frozen else supplied(commit)) and mode in MODES
            and source and record.get(NAME+"_build") == source, "unbound search mode or build")
    return None if frozen else mode


@lru_cache(maxsize=32)
def configured(commit):
    from scripts.v22_capabilities import snapshot
    tags = {"scripts/v22_acceptance.py": b'launch["search_config_version"] = 1',
            "scripts/v14_public_validation.py": b'identity["search_configuration"] = pin',
            "scripts/run.jl": b"TddESCat.configured_search_mode(config)",
            SRC+"UnifiedSearch.jl": b'get(config.execution,"unified_search_mode"'}
    files = snapshot(commit, tags)
    matches = [tag in files.get(name, b"") for name, tag in tags.items()]
    require(all(matches) or not any(matches), "partial search configuration protocol")
    return all(matches)


def verify_launch(public, seal):
    """Check the selected session and every earlier charged attempt against the same opening."""
    from scripts.v14_public_prefix import read_public_file
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    keys = ("unified_search_mode", "unified_search_version", "unified_search_build",
            "search_experiment_mode", "search_experiment_version")
    for key in keys:
        require((key in seal) == (key in session) and type(seal.get(key)) is type(session.get(key))
                and seal.get(key) == session.get(key), "search launch/session mismatch in " + key)
    if "commit" in seal and "unified_search_version" in seal:
        require(("search_config_version" in seal) == configured(seal["commit"]),
                "changed search configuration protocol")
    if "search_config_version" in seal:
        import tomllib
        execution = tomllib.loads(read_public_file(public, "agent.toml")[0].decode())["execution"]
        require(type(seal["search_config_version"]) is int and seal["search_config_version"] == 1
                and execution["unified_search_mode"] == session["unified_search_mode"],
                "search mode differs from the effective public configuration")
    if "unified_search_version" in seal:
        mode = seal.get("unified_search_mode")
        require(session.get("frozen") is False and mode in MODES and
                seal.get("search_experiment_mode", mode) == mode, "invalid live search session")


@lru_cache(maxsize=4)
def inventory():
    from scripts.v21_action_category import ACTION_PROTOCOL
    from scripts.v21_capture_identity import ROOT, action_category_identity
    from tddesc_tools.toolchain import runtime_config
    from tests.bench.v22_partition_audit import kernel
    identity = action_category_identity()
    require(identity["protocol"] == ACTION_PROTOCOL and identity["operations"][76] == "search_inventory",
            "missing finite set inventory")
    with kernel(runtime_config(ROOT).with_name("action-category.toml")) as (query, _):
        wire = query(77, 1, "search_inventory", [])
    require(wire[:2] == [1, 1] and len(wire) > 3, "no finite-set capability inventory")
    return identity, digest(dict(identity=identity, wire=wire))


def configure(ledger, commit, source, session):
    mode = declaration(commit, session, source, session["frozen"])
    if mode is not None:
        identity, catalog = inventory()
        require(session["native_action_category"] == identity, "changed native search provider")
        ledger.unified_search = Observer(mode, source, catalog, version=supplied(commit),
                                         domain=v22_search_domain.supplied(commit))
    else:
        ledger.unified_search = False


def count_chains(rows):
    counts, seen = Counter(), set()
    for row in rows:
        if NAME not in row:
            continue
        entry = row[NAME]
        key = entry.get("occurrence", row["event"])
        if key in seen:
            continue
        seen.add(key)
        counts.update(entry["counts"])
    return dict(counts)


def projection_domain(issue, sample, old, paid, consumed):
    codes = {i: value for i, value, _ in consumed}
    labels = canonical(codes.get(i, 0) for i in range(1, len(old)+1))
    return digest([sample.event, issue["anchor"], issue["build"], issue["catalog"], issue["reads"],
                   old, paid, labels, [[i, word] for i, _, word in consumed]])


def verify_result(result, issue, sample, blocks, failed, width):
    old, raw, shared, _, consumed = blocks
    mode, previous = issue["mode"], issue["plans"]
    prior = previous[0]["fields"] if previous else list(range(1, width+1))
    blocked = (mode == "no_discovery" or mode == ("no_failure" if failed else "no_opportunity"))
    if blocked:
        expected = dict(trigger="masked", status="waiting", reason="comparison",
                        keys=[] if failed else [p["fields"] for p in previous])
    elif not failed and previous and not prior:
        expected = dict(trigger="none", status="satisfied", reason="already_minimal", keys=[[]])
    elif not previous and not consumed:
        expected = dict(trigger="none", status="satisfied", reason="no_distinction", keys=[])
    else:
        proof = result["proof"]
        fields = check_proof(proof, old, shared, raw, width,
                             domain=projection_domain(issue, sample, old, shared, consumed))
        masked = None
        cheaper = False
        if not failed and len(fields[0]) < len(prior):
            masked = result["masked"]
            control = check_proof(masked, old, None, raw, width,
                                  domain=projection_domain(issue, sample, old, None, consumed))
            cheaper = len(fields[0]) < len(control[0])
        unchanged = bool(previous) and not failed and fields == [p["fields"] for p in previous]
        trigger = (("failure" if previous else "collision") if failed else "opportunity" if cheaper
                   else "none" if unchanged or not previous else "refinement")
        publish = trigger != "none"
        expected = dict(trigger=trigger, status="ready" if publish else "satisfied",
                        keys=fields if publish or unchanged else [], proof=proof, masked=masked,
                        reason="verified" if publish else "unchanged" if unchanged else "equivalent")
    require(digest(result) == digest(expected), "wrong direction, mask or candidate")
    return expected


def reconstruct_plans(issue, root, result, revoked):
    plans = []
    previous = issue["plans"]
    if issue["mode"] == "no_retention":
        return plans
    for fields in result["keys"]:
        if any(p["id"] in revoked and p["fields"] == fields for p in previous):
            continue
        definition = digest([root["origin"]["problem"], fields, issue["catalog"], issue["build"]])
        identifier = "search-use/"+digest([root["occurrence"], definition, issue["seal"]])
        if result["trigger"] in ("masked", "none"):
            birth = next(p["birth"] for p in previous if p["fields"] == fields)
        else:
            birth = dict(trigger=result["trigger"], event=root["origin"]["origin"], occurrence=root["occurrence"],
                         replaced=previous[0]["fields"] if previous else None)
        plans.append(dict(id=identifier, definition=definition, fields=fields, birth=birth))
    return plans


def cost_summary(receipt, version=2):
    stages = STAGES if version == 2 else LEGACY_COSTS
    require(set(receipt) == set(stages), "missing search charges")
    counts = Counter()
    for stage, usage in receipt.items():
        require(set(usage) == {"elapsed_ns", "allocated", "compile_ns"}
                and all(type(n) is int and n >= 0 for n in usage.values()), "invalid search charge")
        counts[stage+"_ns"] = usage["elapsed_ns"]
        counts["allocated_bytes"] += usage["allocated"]
        counts["compile_ns"] += usage["compile_ns"]
    # This conservative comparison includes the continuously paid direct guard.
    counts["added_ns"] = sum(receipt[k]["elapsed_ns"] for k in stages if k != "direct")
    return counts


class Requests:
    def __init__(self):
        self.waiting = {}

    def before(self, reader, mode):
        requests = []
        if mode in ("no_discovery", "no_failure"):
            return requests
        conditions = {"known": "available", "withdrawn": "authorization", "inapplicable": "guard",
                      "inseparable": "distinction", "missing_read": "prerequisite"}
        for i, row in enumerate(reader["rows"], 1):
            name = digest([reader["anchor"], reader["command"], row["prior"], row["sites"]])
            previous = self.waiting.get(name)
            if row["status"] == "known" and previous is None:
                continue
            conflicts = [reader["reads"][j] for j in row["conflict"] or []]
            requests.append(dict(problem=name, old=previous, row=i, status=row["status"], conflict=conflicts,
                                 condition=conditions.get(row["status"], "observation")))
        return requests

    def settle(self, issue, reader, sample):
        result = []
        for request in issue["requests"]:
            row = reader["rows"][request["row"]-1]
            name = request["problem"]
            old = self.waiting.pop(name, None)
            if request["condition"] == "available":
                correct = sum(int(sample.windows[-1][i-1]) == row["value"] for i in row["sites"])
                total = len(row["sites"])
                result.append(dict(problem=name, prior=old, status="supported" if correct == total else "refuted",
                                   tested=total, correct=correct))
            elif issue["mode"] != "no_retention":
                body = dict(problem=name, anchor=issue["anchor"], command=issue["command"], source=sample.event,
                            condition=request["condition"], conflict=request["conflict"])
                key = "search-wait/"+digest(body)
                self.waiting[name] = key
                result.append(dict(problem=name, prior=old, status="waiting", id=key))
        return result


class Observer:
    def __init__(self, mode, build, catalog, *, version=2, domain=False):
        self.version = version
        self.domain, self.prepared = domain, None
        self.mode, self.build, self.catalog = mode, build, catalog
        self.blocks = PublicBlocks()
        self.queries = Requests()
        self.seen = set()

    def prepare(self, prefix, reader, issue, retired):
        require(self.domain and self.prepared is None and isinstance(issue, dict), "missing or duplicate reader issue")
        requests = self.queries.before(reader, self.mode)
        terminal = v22_search_domain.before(prefix, reader, requests, issue.get("terminal"), retired)
        self.prepared = reader["seal"], requests, terminal

    def verify(self, event, decision, check, prior, samples, *, groups=None):
        issue, record = decision.get(NAME), check.get(NAME)
        reader = decision.get("generated_reads")
        due = reader is not None
        require(all((NAME in item) == due for item in (decision, check)), "missing or stray search")
        if not due:
            return dict(status="ineligible", counts=dict(ineligible=1))
        status = check["generated_reads"]["status"]
        if status == "settled":
            require(samples and samples[-1].event == event["event_id"], "no current public sample")
            self.blocks.align(samples[:-1], reader["anchor"], len(samples[-1].prior))
        if self.domain:
            require(self.prepared is not None and self.prepared[0] == reader["seal"], "unverified pre-action reader")
            _, requests, terminal = self.prepared
            self.prepared = None
        else:
            requests, terminal = self.queries.before(reader, self.mode), None
        body = dict(version=self.version, anchor=reader["anchor"], prefix=event["before_ref"], catalog=self.catalog,
                    build=self.build, command=list(action(event["action"])), sequence=event["sequence"],
                    menu=prior["available_actions"], protection=reader["extent"], mode=self.mode,
                    plans=self.blocks.plans if self.blocks.reads == reader["reads"] else [], invalid=[],
                    reads=reader["reads"], requests=requests)
        if terminal is not None:
            body["terminal"] = terminal
        if self.version == 2:
            body["method"] = (self.blocks.method or {}).get("next") if self.blocks.reads == reader["reads"] else None
        require(digest(issue) == digest(dict(body, seal=digest(body))), "missing or changed pre-action binding")
        if status != "settled":
            require(record == dict(status=status, source=issue["seal"]), "false use after boundary")
            self.blocks = PublicBlocks()
            self.queries = Requests()
            return dict(status=status, counts=dict(unavailable=1))
        return self.settle(samples[-1], issue, record, reader=reader, origins=groups)

    def settle(self, sample, issue, record, *, reader=None, origins=None):
        require(type(issue["version"]) is int and issue["version"] == self.version
                and sample.event not in self.seen and self.blocks.reads == issue["reads"]
                and self.blocks.plans == issue["plans"] and self.mode == issue["mode"]
                and self.build == issue["build"] and self.catalog == issue["catalog"]
                and issue["seal"] == digest({k: v for k, v in issue.items() if k != "seal"}),
                "crossed or repeated search receipt")
        self.seen.add(sample.event)
        histories = digest(self.blocks.history)
        blocks = self.blocks.extend(sample)
        old, raw, shared, groups, consumed = blocks
        previous = issue["plans"][0] if issue["plans"] else None
        tested = previous["fields"] if previous else []
        conflict = collision(old, shared, raw, tested)
        # Arity is an observation-format property, never a list of requested features.
        width = len(next(iter(sample.words.values()))[0]) if sample.words else 3
        role = dict(arity=width, domain=issue["protection"], anchor=issue["anchor"],
                    equality="ordered_fibres", roles=["prior", "observation"], phase="after")
        origin = dict(problem=digest(role), origin=sample.event, before=sample.before, conflict=conflict,
                      parents=digest(old), histories=histories, shared=digest(shared), consumed=digest(consumed))
        root = dict(role=role, origin=origin, occurrence=digest(origin))
        result = verify_result(record["result"], issue, sample, blocks, bool(conflict), width)
        alternatives = [dict(id=p["id"], valid=not collision(old, shared, raw, p["fields"]))
                        for p in issue["plans"][1:]]
        replaced = previous["birth"]["replaced"] if previous else None
        counter = None if replaced is None else not collision(old, shared, raw, replaced)
        revoked = ([previous["id"]] if previous and conflict else [])+[p["id"] for p in alternatives if not p["valid"]]
        plans = reconstruct_plans(issue, root, result, revoked)
        applied = bool(previous) and not conflict and self.mode != "shadow"
        evidence = self.queries.settle(issue, reader, sample)
        expected = dict(version=self.version, source=issue["seal"], root=root, previous=previous, tested=tested, evidence=evidence,
                        trial="conflict" if conflict else "verified", applied=applied, revoked=revoked,
                        alternatives=alternatives, counterfactual=counter, original=len(consumed), members=len(old),
                        representatives=len(groups), image=digest(groups), result=result, plans=plans, costs=record["costs"])
        if self.version == 2:
            require("method" in issue, "missing method seal")
            expected["method"] = v22_search_methods.reconstruct(self.blocks.method, issue, root, result, plans,
                                                               conflict, alternatives, blocks)
        if "terminal" in issue:
            require(self.domain and reader is not None, "unauthorized auxiliary prediction")
            expected["terminal"] = v22_search_domain.after(issue["terminal"], issue["reads"], self.mode,
                                                           sample.windows[-1], sample.event, origins)
        require(digest(record) == digest(expected), "changed binding, group, counterfactual or consumption")
        self.blocks.plans = plans
        counts = cost_summary(record["costs"], self.version)
        if self.version == 2:
            self.blocks.method = expected["method"]
            counts.update(v22_search_methods.counters(issue["method"], self.blocks.method))
        if "terminal" in expected:
            counts.update(v22_search_domain.counts(issue["terminal"], expected["terminal"]))
        counts.update("evidence_"+item["status"] for item in evidence)
        trigger = result["trigger"]
        sibling = any(p["valid"] for p in alternatives)
        counts.update(observed=1, positions=len(old), changed=len(consumed), paired=int(previous is not None),
                      verified=int(not conflict), applied=int(applied), delivered=int(bool(plans)),
                      restricted=int(bool(revoked)), structural_conflict=int(bool(conflict)),
                      searched=int("proof" in result), binding=int(result["status"] == "ready"),
                      **{"trigger_"+trigger: 1})
        chain = None
        if previous:
            birth = previous["birth"]
            independent = birth["event"] != sample.event
            require(independent and birth["event"] in issue["reads"], "self certified search")
            effective = applied and counter is False and not sibling
            saved = len(replaced)-len(tested) if applied and counter and not sibling else 0
            counts.update(reused=int(applied), valid_sibling=int(sibling), prior_still_valid=int(counter is True),
                          conditional_gain=int(effective), saved_coordinates=saved,
                          without_all_same=int(applied), **{"applied_"+birth["trigger"]: int(applied)})
            chain = dict(origin=birth["event"], cause=birth["occurrence"], trigger=birth["trigger"],
                         receiver=sample.event, binding=previous["id"], valid_sibling=sibling,
                         prior_valid=counter, used=applied, conditional_gain=effective, saved_coordinates=saved)
        conditions = {q["problem"]:q for q in issue.get("requests", [])}
        settled = {r["problem"]:r for r in evidence}
        requests = [dict(conditions[key], resolution=settled.get(key)) for key in conditions]
        paths = Counter()
        for word in sample.words.values():
            paths["returned" if word[0][1] == word[-1][2] else "different"] += 1
            paths["multiple"] += int(len(word) > 1)
            paths["edits"] += len(word)
        paths["untouched"] = len(old)-len(sample.words)
        return dict(status="checked", occurrence=root["occurrence"], problem=origin["problem"],
                    witness=conflict, trigger=trigger, chain=chain, counts=dict(counts), paths=dict(paths),
                    sign=issue["seal"], tested=tested, published=plans, revoked=revoked, alternatives=alternatives,
                    prior_method=issue.get("method"), queries=requests, result=result["status"], reason=result["reason"],
                    source=issue["anchor"], catalog=issue["catalog"],
                    **({"terminal": dict(issue=issue["terminal"], payment=expected["terminal"])}
                       if "terminal" in expected else {}),
                    **({"method": expected["method"]} if self.version == 2 else {}))
