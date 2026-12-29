"""Extract scheduled numeric owners from a frozen predecessor and verify the rotation.

Run with python -m tests.bench.v22_numeric_guard_rotation PUBLIC PREDECESSOR SUCCESSOR.
The two manifest arguments are content hashes. Only send owner identities to Julia.
"""
import json
from pathlib import Path
import sys
import tomllib

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v19_cognitive_pages import require


def rotation(public, predecessor, successor):
    config = tomllib.loads(read_public_file(public, Path("agent.toml"))[0].decode())
    work = config["search"].get("synthesis_work_per_receipt", 8)
    require(type(work) is int and work >= 0, "Invalid rotation work")

    def owners(digest):
        manifest = json.loads(public_blob(public, digest))
        graph = DispatchGraph(manifest["graph"], lambda ref: public_blob(public, ref))
        state = graph.named(graph.named(graph.named(graph.root)["run"])["state"])
        knowledge = graph.struct(state["knowledge"], "OnlineKnowledge", 25)
        queue = [graph.node(ref, "tuple")[1] for ref in graph.vector(knowledge[19])]
        return graph, knowledge, queue

    graph, knowledge, previous = owners(predecessor)
    require(work <= len(previous), "Repeated owner in one slice")
    selected = previous[:work]
    observed = dict(graph.node(knowledge[2], "dict")[2])
    result = []
    for (kind, category), name, slot in selected:
        require(kind == "symbol" and category in ("observed", "active", "resource")
                and isinstance(name, str) and type(slot) is int, "Unexpected numeric owner")
        if category == "observed":
            model = graph.active_mechanism(observed[name])
            _, tag, fields = graph.node(model[0], "struct")
            require(graph.type_name(tag) == "JointMechanism", "Unexpected observed mechanism")
            name = fields[0]
        result.append([category, name, slot])
    # The next archive may add new owners. Reject turnover that displaced
    # one of the earlier requests. Never infer the requests from the result.
    _, _, after = owners(successor)
    require(selected == after[len(after)-work:], "Expected a different set of rotated owners")
    return result


if __name__ == "__main__":
    print(json.dumps(rotation(Path(sys.argv[1]), *sys.argv[2:]), separators=(",", ":")))
