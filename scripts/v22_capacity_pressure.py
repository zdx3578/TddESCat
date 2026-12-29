"""Read-only disk pressure scenarios. Never score, authorize or stop a collection."""
import argparse
import json
from pathlib import Path

if __package__:
    from . import v22_capacity as cap
else:
    import v22_capacity as cap


def first_excess(rows, mode, target, available):
    """First common paid step exceeding available bytes. Keep any longer prefix unchanged."""
    if available < 0:
        return 0
    series = [row["series"]["allocated"] for row in rows]
    observed = sum(map(sum, series))

    def added(step):
        return sum(round(cap.project(a, max(len(a), step), mode)) for a in series) - observed

    if added(target) <= available:
        return None
    # All three extrapolations have nonnegative slopes, so rounding per
    # game to whole bytes preserves monotonicity across paid cutoffs.
    lower, upper = min(map(len, series)), target
    while upper - lower > 1:
        mid = (lower + upper) // 2
        if added(mid) <= available:
            lower = mid
        else:
            upper = mid
    return upper


def pressure(root, *, at="latest", target=300, reference=None, reserve_bytes=0):
    cap.require(type(reserve_bytes) is int and reserve_bytes >= 0, "Invalid disk reserve")
    cap.require(type(target) is int and target > 0, "Invalid target")
    view = cap.calibrate(root, at, target, reference=reference)
    rows, unavailable = {}, {}
    for game, row in view["games"].items():
        if row["status"] != "observed":
            unavailable[game] = row
        elif row["disappeared"]:
            unavailable[game] = dict(status="unstable", disappeared=row["disappeared"])
        else:
            rows[game] = row
    ceiling = view["disk_free_bytes"] - reserve_bytes
    result = {k: view[k] for k in ("source", "manifest", "stage", "commit", "checked_ns",
                                    "at", "target", "disk_free_bytes", "reference")}
    scenarios = {}
    result.update(scope="capacity_pressure_only", formal_acceptance=False, reserve_bytes=reserve_bytes,
                  observed_games={g: dict(settled=v["settled"], resets=v["resets"], attempt=v["attempt"],
                                          manifest=v["last"]["manifest"]) for g, v in rows.items()},
                  unavailable=unavailable, scenarios=scenarios)
    for mode in cap.MODES:
        total = cap.aggregate(rows.values(), mode)
        if total is None:
            scenarios[mode] = None
            continue
        ordered = []
        for game, row in rows.items():
            predicted, series = row["projected"][mode], row["series"]
            public = predicted["public_bytes"] - sum(series["allocated"])
            seconds = predicted["observation_seconds"] - sum(series["elapsed"])
            item = dict(game=game, remaining_public_bytes=public, remaining_observation_seconds=seconds)
            if reference is not None:
                item["nonpublic_proxy_bytes"] = predicted["window_bytes"] + predicted["other_bytes"]
            ordered.append(item)
        remaining = total["projected_public_bytes"] - total["observed_bytes"]
        cap.require(remaining == sum(v["remaining_public_bytes"] for v in ordered), "Inconsistent remaining bytes")
        scenario = dict(projection=total, remaining_public_bytes=remaining,
                        public_margin_bytes=ceiling - remaining,
                        first_public_excess=first_excess(rows.values(), mode, target, ceiling),
                        largest_remaining_observation_seconds=max(v["remaining_observation_seconds"] for v in ordered),
                        games=sorted(ordered, key=lambda v: -v["remaining_public_bytes"]))
        if reference is not None:
            # Window archives and independent review outputs may already
            # exist. Reserve their full proxy, with no credit for partial
            # products, hard links or speculative new storage formats.
            extra = total["projected_bytes"] - total["projected_public_bytes"]
            scenario.update(nonpublic_proxy_bytes=extra, margin_after_proxy_bytes=ceiling - remaining - extra,
                            first_excess_after_proxy=first_excess(rows.values(), mode, target, ceiling - extra))
        scenarios[mode] = scenario
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--at", type=int, choices=cap.CUTS,
                        help="Fixed cutoff. Default uses the latest complete prefix per game")
    parser.add_argument("--target", type=int, default=300)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--reserve-bytes", type=int, default=0,
                        help="Free bytes reserved for other work, in addition to the nonpublic proxy")
    args = parser.parse_args()
    report = pressure(args.archive, at=args.at or "latest", target=args.target,
                      reference=args.reference, reserve_bytes=args.reserve_bytes)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
