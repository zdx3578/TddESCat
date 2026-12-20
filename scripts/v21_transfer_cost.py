"""Check rotation balance, proof identity and integer time accounting."""
from statistics import median
from scripts.v20_target_audit import require
from tests.bench.v14_computation_process import digest


def checked_costs(result):
    costs = result["costs"]
    arms = ("old_old", "new_knowledge", "new_generator", "both")
    require(type(costs["version"]) is int and costs["version"] == 1 and len(costs["cycles"]) == 4,
            "Unknown cost protocol")
    totals = ("task_ns", "install_ns", "solve_ns", "rebuild_ns")
    stats = ("total_ns", "gc_ns", "allocated_bytes", "definition_bytes", *totals)
    expected = []
    for i in range(4):
        rows = [a["arms"][i] for a in result["answers"]]
        keys = ("solution", "work", "executions")
        witness = digest([{k: row[k] for k in keys} for row in rows])
        expected.append((rows[0]["execution"]["generator"]["definition"], rows[0]["definition"], witness))
    observations = {name: [] for name in arms}
    for j, cycle in enumerate([costs["warmup"], *costs["cycles"]], -1):
        require(len(cycle) == 4, "Missing measurement arm")
        for position, r in enumerate(cycle):
            k = (position + max(0, j)) % 4
            require(type(r["arm"]) is int and r["arm"] == k+1
                    and (r["definition"], r["producer"], r["outputs"]) == expected[k],
                    "Measured another arm or changed its work")
            require(all(type(r[f]) is int and r[f] >= 0 for f in stats)
                    and r["total_ns"] == sum(r[f] for f in totals) and r["definition_bytes"] > 0,
                    "Unaccounted measurement cost")
            if j >= 0:
                observations[arms[k]].append(r)
    summary = {n: {f: median(r[f] for r in batch) for f in stats} for n, batch in observations.items()}
    deltas = {}
    for new, base in (("new_generator", "old_old"), ("both", "new_knowledge")):
        deltas[new] = {f: [a[f]-b[f] for a, b in zip(observations[new], observations[base], strict=True)]
                       for f in ("solve_ns", "total_ns", "allocated_bytes")}
    return dict(scope="offline_rebuild_and_solve", medians=summary, paired_changes=deltas,
                excluded=["target_extraction", "persistent_transactions", "live_withdrawal", "external_audit"],
                claim="no_end_to_end_speed_claim")
