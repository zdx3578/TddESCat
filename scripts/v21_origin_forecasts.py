"""Independent, forward-only grading of previously issued origin cost ranges."""

from scripts.v20_target_audit import require


def preference(ns, allocated):
    if ns == allocated == 0:
        return "tie"
    if min(ns, allocated) >= 0:
        return "base"
    if max(ns, allocated) <= 0:
        return "reuse"
    return "tradeoff"


def period(window, rows, previous):
    require(len(rows) == 1 and rows[0][1] == 1, "Two prices for one origin shape in a window")
    _, _, base, reuse, direct, indexed = rows[0]
    ns, allocated = reuse-base, indexed-direct
    winner = preference(ns, allocated)
    earlier = previous.get("period", {})
    start = window
    mid_loss = last_loss = mid_worst = last_worst = 0
    times, allocations = [ns], [allocated]
    if (winner in {"base", "reuse"} and winner == earlier.get("preference")
            and previous["window"] == window-1):
        start = earlier["start"]
        middle = abs(earlier["upper_ns"]+earlier["lower_ns"]-2*ns)
        last = 2*abs(earlier["last_ns"]-ns)
        mid_loss, last_loss = earlier["mid_loss"]+middle, earlier["last_loss"]+last
        mid_worst, last_worst = max(earlier["mid_worst"], middle), max(earlier["last_worst"], last)
        times += [earlier["lower_ns"], earlier["upper_ns"]]
        allocations += [earlier["lower_bytes"], earlier["upper_bytes"]]
        base, reuse = max(base, earlier["base_peak"]), max(reuse, earlier["reuse_peak"])
    return dict(preference=winner, start=start, windows=1+window-start,
                mid_loss=mid_loss, last_loss=last_loss, mid_worst=mid_worst, last_worst=last_worst,
                lower_ns=min(times), upper_ns=max(times), lower_bytes=min(allocations),
                upper_bytes=max(allocations), base_peak=base, reuse_peak=reuse, last_ns=ns)


def forecast(estimate, prior, window):
    require(not prior or prior["window"] < window, "Unclosed origin estimate")
    active = prior.get("period") if prior.get("window") == window-1 else None
    margin = model = None
    if active:
        midpoint = active["mid_loss"] < active["last_loss"]
        worst = active["mid_worst" if midpoint else "last_worst"]
        margin = min(abs(active[x])*2 for x in ("lower_ns", "upper_ns"))-worst
        model = dict(active, estimator="midpoint" if midpoint else "last")
    state = estimate["status"]
    if state not in {"no_prior", "dependent_group"}:
        if not prior:
            state = "need_windows"
        elif not active:
            state = "stale"
        elif active["preference"] not in ("reuse", "base"):
            state = "incomparable"
        else:
            state = ("need_windows" if active["windows"] < 2 else
                     "stable" if margin > 0 else "unresolved_cost")
    path = "base" if not estimate["shape"]["retained"] else "reuse"
    if state == "stable":
        path = active["preference"]
    return dict(estimate, path=path, status=state, margin_twice_ns=margin,
                forecast=model if estimate["probe"] == "measure" else None)


def grade(call, prices):
    base, reuse, direct, indexed = prices
    delta = reuse-base
    selected = call["estimate"]["path"]
    actual = base if selected == "base" else reuse
    winner = preference(delta, indexed-direct)
    row = dict(slot=call["slot"], measured=winner, delta_ns=delta, delta_bytes=indexed-direct,
               regret_ns=actual-min(base, reuse), baseline_ns=reuse-min(base, reuse))
    prior = call["estimate"]["forecast"]
    if prior is None:
        return dict(row, status="unknown")
    interval = prior["lower_ns"] <= delta <= prior["upper_ns"]
    memory = prior["lower_bytes"] <= indexed-direct <= prior["upper_bytes"]
    verdict = "supported" if prior["preference"] == winner else "contradicted"
    selected_twice = (2*prior["last_ns"] if prior["estimator"] == "last"
                      else prior["lower_ns"]+prior["upper_ns"])
    return dict(row, status=verdict if call["estimate"]["status"] == "stable" else "monitor",
                selected_twice_ns=abs(selected_twice-2*delta),
                outside=not (interval and memory), upper=actual > prior[selected+"_peak"],
                absolute_twice_ns=abs(prior["lower_ns"]+prior["upper_ns"]-2*delta),
                last_twice_ns=abs(2*(prior["last_ns"]-delta)))
