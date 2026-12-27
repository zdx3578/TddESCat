"""Read only the published dependency columns and committed generator windows needed by a proof."""
from collections import defaultdict, deque
import json

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v21_cover_revisions import revision_roots
from scripts.v21_generator_lineage import parent_from_records
from scripts.v22_health import require
from tests.bench.v14_computation_process import digest


def grounded(roots, graph):
    """Least fixed point of mandatory inputs AND one complete alternative, seeded only by external roots."""
    live = set(roots)
    require(live.isdisjoint(graph), "consumer supplied as its own external root")
    waits, needed, paths = defaultdict(list), {}, {}
    queue = deque(live)
    # Reserve slot zero for mandatory edges. A node with no input is not a fact.
    for node, (required, alternatives) in graph.items():
        require(all(alternatives), f"empty proof path {node}")
        paths[node] = not alternatives
        for slot, refs in enumerate([required, *alternatives]):
            needed[node, slot] = len(set(refs))
            for ref in set(refs):
                waits[ref].append((node, slot))
    while queue:
        for node, slot in waits.pop(queue.popleft(), ()):
            if node in live:
                continue
            needed[node, slot] -= 1
            if slot and not needed[node, slot]:
                paths[node] = True
            if paths[node] and not needed[node, 0]:
                live.add(node)
                queue.append(node)
    return live.intersection(graph)


def proof_change(cuts, graph, external, invalid):
    """Compare live readers, including a path witness or the first missing edge for each mismatch."""
    cuts = set(cuts)
    require(cuts and cuts.isdisjoint(graph), "missing or ambiguous root withdrawal")
    live = grounded(set(external) - cuts, graph)
    available = live | (set(external) - cuts)
    result = []
    for name in sorted(cuts | graph.keys()):
        required, paths = graph.get(name, ([], []))
        path = next((sorted(p) for p in paths if set(p) <= available), None)
        missing = sorted(set(required) - available)
        if paths and not path:
            missing.extend(sorted(min(set(p) - available) for p in paths))
        kept = name not in invalid
        result.append(dict(problem=name, root=name in cuts, expected=name in live, actual=kept,
                           alternative=path, broken=missing[:1], cuts=sorted(cuts) if name not in cuts else [name]))
    return result


def settled(public, step):
    path = "learning/cognitive-journal/" + step["event"] + "-settled.json"
    pointer = json.loads(read_public_file(public, path)[0])
    manifest = json.loads(public_blob(public, pointer["manifest"]))
    require(manifest["event"] == step["event"] and manifest["changes"]["phase"] == "settled"
            and manifest["sequence"] == step["sequence"] and manifest["response"] == step["response"],
            "foreign proof checkpoint " + step["event"])
    return pointer["manifest"], manifest


def before_dispatch(public, step):
    path = "learning/cognitive-journal/" + step["before"] + "-dispatch.json"
    key = json.loads(read_public_file(public, path)[0])["manifest"]
    manifest = json.loads(public_blob(public, key))
    require(manifest["event"] == step["before"] and manifest["changes"]["phase"] == "dispatch"
            and manifest["sequence"] < step["sequence"], "changed pre-withdrawal checkpoint")
    return key, Dependencies(public, manifest)


class Dependencies:
    """Only open graph pages for an actual withdrawal or selected source. Do not restore Julia objects."""
    def __init__(self, public, manifest):
        d = self.graph = DispatchGraph(manifest["graph"], lambda key: public_blob(public, key))
        state = d.named(d.named(d.named(d.root)["run"])["state"])
        self.dep = d.node(d.struct(state["knowledge"], "OnlineKnowledge", 25)[22], "dependency_index")
        self.invalid = set(d.node(self.dep[2], "set")[2])
        require(all(isinstance(v, str) for v in self.invalid), "invalid withdrawal column")
        self.state = state

    def revoked(self, cuts, expected_edges, before):
        d = self.graph
        postings, owners = d.mapping(self.dep[1]), d.mapping(self.dep[3])
        queue, affected, edges = deque(cuts), set(cuts), defaultdict(set)
        while queue:
            source = queue.popleft()
            if source not in postings:
                continue
            for target in d.node(postings[source], "set")[2]:
                edges[target].add(source)
                if target not in affected:
                    queue.append(target)
                    affected.add(target)
        for target, source in expected_edges.items():
            if source in cuts:
                require(target in owners and source in edges[target], f"lost proof edge {source} -> {target}")
        graph, external = {}, set()
        for target in sorted(affected - set(cuts)):
            mandatory, paths = edges[target].copy(), []
            if target in owners:
                owner = d.named(owners[target])
                origin = d.named(owner["origin"])
                col = d.node(owner["reads"])
                reads = set(col[2] if col[0] == "read_column" else d.vector(owner["reads"]))
                proofs = set(d.value(owner["proofs"]))
                if "proof_paths" in origin:
                    paths = d.value(origin["proof_paths"])
                    alternatives = set().union(*paths)
                    required = (set(d.value(origin["required_reads"])) if "required_reads" in origin
                                else (reads | proofs) - alternatives)
                    require(reads == required | alternatives, f"missing alternative proof for {target}")
                    mandatory = (mandatory - reads) | required
                else:
                    mandatory |= reads | proofs
                require((reads | proofs) & affected <= edges[target], f"unposted proof edge {target}")
            graph[target] = mandatory, paths
            external.update(mandatory, *paths)
        # Seed alternatives from the signed *prior* checkpoint. Using the observed
        # invalid column here would let an excessive retraction certify itself.
        return proof_change(cuts, graph, external - affected - before.invalid, self.invalid)


def independent_sources(refs, groups, *, excluded=(), invalid=(), parents=None):
    """Trace aliases to paid leaves. Never infer independence from a renamed event or a parent cycle."""
    disabled, blocked = set(invalid), set(excluded)
    aliases = parents or {}
    leaves, seen, active = {}, set(), set()
    stack = [(name, False) for name in sorted(set(refs), reverse=True)]
    while stack:
        name, done = stack.pop()
        if done:
            active.remove(name)
            seen.add(name)
            continue
        if name in seen:
            continue
        if name in disabled:
            return [], "withdrawn", name
        if name in active:
            return [], "cycle", name
        if aliases.get(name):
            active.add(name)
            stack.append((name, True))
            stack.extend((src, False) for src in sorted(set(aliases[name]), reverse=True))
            continue
        group = groups.get(name)
        if group is None:
            return [], "unconfirmed", name
        if group in disabled:
            return [], "withdrawn", group
        if group in blocked:
            return [], "shared_ancestor", group
        seen.add(name)
        leaves.setdefault(group, name)
    return (sorted(leaves), "eligible", None) if leaves else ([], "no_root", None)


def revision_sources(record, groups, previous, invalid):
    """Only independently selectable roots count. Keep legal competition separate from missed admission."""
    discovery = record["discovery"]
    certificate = discovery["generator"]
    parent = parent_from_records(certificate, previous)
    proposal = certificate["proposal"]
    if record["cognition"]["open"]:
        require(proposal == dict(status="open_receipts"), "generator used open receipt")
        return []
    require(proposal["parent"] == parent["generator"]["definition"] and
            proposal.get("ancestors", []) == parent["claims"] and
            proposal["scope"] == dict(game=record["game"], cutoff=record["raw_cutoff"],
                                      window=record["id"], revision=record["revision"]),
            "detached source proposal")
    materials = list(discovery["sources"])
    for row in record["interventions"]:
        for source in (row.get("discovery") or {}).get("sources", ()):
            require(digest(source["material"]) == source["definition"], "changed source identity")
            materials.append(source["material"])
    # The same physical root is often listed in the discovery and the intervention.
    unique = {digest(m): m for m in materials}
    roots = revision_roots(record, groups, parent["groups"])
    wanted = {r["id"]: r for r in roots}
    actual = {r["id"]: r for r in proposal["roots"]}
    require(len(actual) == len(proposal["roots"]) and actual.keys() <= unique.keys(), "foreign or duplicate source")
    require(all(actual[k] == wanted[k] for k in actual.keys() & wanted.keys()), "changed source receipt")
    selected = set()
    for root in roots:
        require(selected.isdisjoint(root["groups"]), "renamed group reused in pair")
        selected.update(root["groups"])
    result = []
    for key, material in sorted(unique.items()):
        refs = sorted({material["event"], *material["reads"]})
        owner = f"discovery-source/{material['family']}/{key}"
        origins, reason, collision = independent_sources(refs, groups, excluded=parent["groups"], invalid=invalid)
        if key in invalid or owner in invalid:
            reason, collision = "withdrawn", owner
        if reason == "eligible" and key not in wanted:
            single = dict(discovery=dict(discovery, sources=[material]), interventions=[])
            if not revision_roots(single, groups):
                reason = "unsupported_material"
            elif set(origins) & selected:
                reason, collision = "shared_ancestor", min(set(origins) & selected)
            else:
                reason = "not_selected"
        if key in actual:
            require(actual[key]["groups"] == origins and set(actual[key]["reads"]) == set(refs)
                    and actual[key]["owner"] == owner, f"substituted source ancestor {key}")
        expected = key in wanted and reason == "eligible"
        result.append(dict(problem=record["id"], version=parent["generator"]["definition"],
                           source=key, groups=origins, reads=refs, reason=reason, collision=collision,
                           expected=expected, actual=key in actual, aliases=len(materials) - len(unique),
                           proposal=proposal.get("id"), ancestors=parent["claims"]))
    return result


def active_consumers(record, dependencies, groups, previous):
    """Verify the published parent and the held-out evaluation before opening the next menu reader."""
    from scripts.v21_generator_ledger import logical_ledger
    from scripts.v21_generator_lineage import active_lineage, verify_transfer

    ledger = logical_ledger(dependencies.graph.mapping(dependencies.state["generator"]))
    invalid = dependencies.invalid
    parent = active_lineage(ledger, invalid, previous.__getitem__)
    verify_transfer(record, parent, ledger, groups, invalid, previous.__getitem__)
    if not parent["claims"]:
        return []
    discovery = record["discovery"]
    menu = discovery.get("menu", {})
    tasks = {p["cohort"]: p for p in menu.get("problems", [])}
    result = []
    for method in menu.get("methods", []):
        execution = method["audit"].get("execution")
        if not execution:
            continue
        require(execution["generator"] == parent["generator"], "inactive source read by generator")
        current = tasks[method["cohort"]]
        references = {v for item in current["strategies"] for v in (item["event"], item["before"])}
        roots, status, collision = independent_sources(references, groups, excluded=parent["groups"], invalid=invalid)
        result.append(dict(problem=method["audit"]["problem"], version=parent["generator"]["definition"],
                           ancestors=parent["claims"], groups=roots, collision=collision, reason=status,
                           cohort=method["cohort"], reader=method["audit"]["definition"]))
    return result
