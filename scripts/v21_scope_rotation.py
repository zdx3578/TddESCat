"""Reconstruct the turn order without ordering unrelated actions by receipt identity."""


def rotation_version(record):
    version = (record or {}).get("scope_rotation_version", 0)
    if type(version) is not int or version not in (0, 1):
        raise ValueError("Unsupported comparison scope rotation")
    return version


def service_order(offers, record):
    if not rotation_version(record):
        return sorted({p["comparison_scope"] for p in offers})
    by_scope = {}
    for p in offers:
        a = p["action"]
        key = (a["id"], a.get("x", -1), a.get("y", -1), p["source"], p["reason"], p["unit"])
        by_scope.setdefault(p["comparison_scope"], set()).add(key)
    # Transpose the queues of evidence scopes with equivalent public choices.
    # Each first occurrence gets a turn before the next equivalent occurrence.
    queues = {}
    for name, options in by_scope.items():
        queues.setdefault(tuple(sorted(options)), []).append(name)
    lanes = []
    for options in sorted(queues):
        for index, name in enumerate(sorted(queues[options])):
            if len(lanes) == index:
                lanes.append([])
            lanes[index].append(name)
    return [name for lane in lanes for name in lane]
