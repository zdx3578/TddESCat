"""Rebuild predictions on disjoint members of an already selected command.

These rows are not votes and never add a dispatch. Readings are determined
on the public prefix, including the cold comparison and all equal addresses.
"""
from collections import Counter

from scripts.v22_operational import digest, require
from scripts import v22_search_reach as reach


def signature(samples, row, width):
    addresses = row["ports"]
    used = set(row["sources"])
    clicks = [s.command[1]+s.command[2]*width+1 for s in samples if s.event in used]
    nodes = len({tuple(clicks if p == 0 else [p]*len(clicks)) for p in addresses})
    projection = "click" if 0 in addresses else None
    program = dict(operation="at", inputs=[1, 2], projection=projection)
    prior = row["previous"]
    checked = 0
    if row["path"] == "reuse" and len(addresses) == 1:
        checked = prior["checked"]
        require(type(checked) is int and 0 < checked < len(used)
                and row["sources"][checked] == prior["event"] and prior["port"] == addresses[0]
                and prior["support"] == digest([row["sources"][:checked], row["answers"][:checked]])
                and digest(prior["program"]) == digest(program), "unbound retained prediction")
    return dict(nodes=nodes, executions=(len(used)-checked)*(1+len(addresses)+nodes),
                distinct=len(set(row["values"]+[row["reference"]])), weighted=False,
                complete=True, operations=["at"], projection=projection, program=program, prefix=checked)


def key(row):
    return (row["problem"], tuple(row["command"]))


class Readers:
    def __init__(self, samples, selected, history, groups, offer, mode):
        self.samples = samples
        self.command = list(selected)
        self.history = history
        self.groups = groups
        self.offer = offer
        self.mode = mode
        self.pending = []
        self.gaps = []
        self.domain = None

    def collect(self, prefix, problem, sites, prior, sources, answers, conflict, ports, baseline, explicit, basis=None):
        cause = (dict(trigger="failure" if conflict else "opportunity") if basis is None
                 else reach.motivation(basis, self.command, conflict, self.mode, problem))
        if self.mode in ("no_discovery", "no_"+cause["trigger"]):
            return
        self.pending.append((prefix, problem, sites, prior, sources, answers, conflict, ports, baseline, explicit, cause))

    def predictions(self, choice):
        if not self.pending:
            return []
        seen = set(choice["sites"] if choice else [])
        command = self.command
        width = self.pending[0][0].width
        if self.offer:
            seen.update(1+y*width+x for x, y in self.offer["effect"]["members"])
        recent = next((s for s in reversed(self.samples) if list(s.command) == command), None)
        result = []
        for prefix, problem, sites, prior, sources, answers, conflict, ports, reference, explicit, cause in self.pending:
            if seen.intersection(sites):
                continue
            old = None if self.mode == "no_retention" else self.history.get((problem, tuple(command)))
            require(old is None or old["event"] in sources, "orphaned prediction")
            accepted = old is not None and old["port"] in ports
            order = [old["port"], *ports] if accepted else ports
            readings = {}
            for p in order:
                address = p-1 if p else command[2]*width+command[1]
                readings.setdefault(int(prefix.current[address]), p)
            if old is None and (len(readings) != 1 or list(readings) == [reference]):
                continue
            cold = ports[0]
            fallback = int(prefix.current[cold-1 if cold else command[2]*width+command[1]])
            latest = None if recent is None else int(recent.windows[-1][sites[0]-1])
            path = "new" if old is None else "reuse" if accepted and old["retired"] is None else "reproof"
            row = dict(sites=sites, prior=prior, command=command, sources=sources, answers=answers,
                       ports=list(readings.values()), values=list(readings), reference=reference, problem=problem,
                       **cause, conflict=conflict, explicit=explicit,
                       latest=latest, latest_event=None if recent is None else recent.event, fallback=fallback,
                       aliases=ports, origins=[self.groups.get(s) for s in sources], previous=old, path=path)
            row["verified"] = signature(self.samples, row, width)
            row["binding"] = digest([self.samples[-1].event, row])
            result.append(row)
            seen.update(sites)
        return sorted(result, key=lambda r: r["sites"][0])


def check_forecast(rows, signed):
    if not rows:
        require(signed is None, "unsolicited prediction use")
        return None
    require(isinstance(signed, dict), "missing additional predictions")
    cost = signed.get("cost")
    require(isinstance(cost, dict) and set(cost) == {"elapsed_ns", "allocated", "compile_ns"} and
            all(type(v) is int and v >= 0 for v in cost.values()), "unpriced paid prediction")
    expected = dict(version=1, control=False, rows=rows, cost=cost)
    require(digest(expected) == digest(signed), "altered pre-dispatch prediction")
    return expected


def measure(order, event, boundary, image, groups):
    origin = groups.get(event)
    reads = order["reads"]
    require(event not in reads and event in groups, "missing prediction confirmation")
    overlap = origin is not None and any(groups.get(r) == origin for r in reads)
    result = []
    for p in order["predictions"]["rows"]:
        raw = {k:v for k,v in p.items() if k != "binding"}
        require(p["command"] == order["selected"] and set(p["sources"]).issubset(reads) and
                p["origins"] == [groups.get(r) for r in p["sources"]] and
                p["binding"] == digest([order["before"], raw]), "changed prediction source")
        status = "unknown"
        separation = comparison = withdrawn = retained = None
        actual, errors = [], []
        if boundary == "continuous":
            unknown = origin is None or None in p["origins"] or not p["origins"]
            separation = "overlap" if overlap else "unknown" if unknown else "separate"
            actual = [int(image[i-1]) for i in p["sites"]]
            errors = [sum(v != a for a in actual) for v in p["values"]]
            if separation == "separate" and order["mode"] != "shadow":
                status = "refuted" if errors[0] else "supported"
                if errors[0]:
                    withdrawn = p["binding"]
                retained = next((k for k, n in zip(p["ports"], errors, strict=True) if not n), None)
                constant = p["answers"][0] if len(set(p["answers"])) == 1 else None
                baselines = dict(original=p["reference"], unchanged=p["prior"], latest=p["latest"],
                                 constant=constant, domain_last=p["answers"][-1], cold=p["fallback"])
                comparison = {k: None if v is None else sum(v != a for a in actual)-errors[0]
                              for k, v in baselines.items()}
        result.append(dict(binding=p["binding"], status=status, separation=separation, group=origin,
                           actual=actual, errors=errors, comparison=comparison, withdrawn=withdrawn, retained=retained))
    return result


def retain(history, order, payments, event):
    if order["mode"] in ("shadow", "no_discovery", "no_retention"):
        return
    for p, r in zip(order["predictions"]["rows"], payments, strict=True):
        if r["status"] not in ("supported", "refuted"):
            continue
        require(history.get(key(p)) == p["previous"] and r["binding"] == p["binding"],
                "changed prediction predecessor")
        picked = r["retained"]
        program = None if picked is None else dict(p["verified"]["program"],
                                                   projection=p["verified"]["projection"] if picked == 0 else None)
        history[key(p)] = dict(event=event, binding=p["binding"], port=picked, status=r["status"],
                               retired=r["withdrawn"], checked=len(p["sources"]),
                               support=digest([p["sources"], p["answers"]]), program=program)


def counts(claim, paid):
    cost = claim["cost"]
    result = Counter(prediction_ns=cost["elapsed_ns"], prediction_allocated=cost["allocated"],
                     prediction_compile_ns=cost["compile_ns"])
    for row, receipt in zip(claim["rows"], paid, strict=True):
        result["predictions"] += 1
        result["prediction_"+row["trigger"]] += 1
        result["prediction_"+row["path"]] += 1
        result["prediction_"+receipt["status"]] += 1
        result["prediction_addresses"] += len(row["aliases"])
        result["prediction_prefix_samples"] += row["verified"]["prefix"]
        result["prediction_executed"] += row["verified"]["executions"]
        result["prediction_variants"] += len(row["values"])
        if receipt["comparison"] is None:
            continue
        for name, gain in receipt["comparison"].items():
            if gain is not None:
                result["prediction_against_"+name] += 1
                result["prediction_net_"+name] += gain
    return result



class PredictionHistory:
    """Account for passive predictions separately from proposals and control."""

    def __init__(self):
        self.observed = set()
        self.accepted = {}
        self.restricted = {}

    def verify_read(self, trial, p):
        samples, answers = p["sources"], p["answers"]
        require(samples and len(set(samples)) == len(samples) == len(answers) == len(p["origins"])
                and trial["event"] not in samples and all(isinstance(v, str) and v for v in samples)
                and all(type(x) is int and 0 <= x < 256 for x in answers+p["values"])
                and sorted(set(p["aliases"])) == p["aliases"]
                and len(set(p["ports"])) == len(p["ports"]) and len(set(p["values"])) == len(p["values"]),
                "duplicated or unbound prediction argument")
        disagreement = next((s for s, a in zip(samples, answers) if a != answers[0]), None)
        cause = "failure" if disagreement else "opportunity"
        if "reach" in p:
            require(p["legacy_trigger"] == cause, "lost legacy trigger")
            test = p.get("test")
            if test:
                require(not disagreement and not test["authority"] and not test["masked"] and
                        test["constant"] == answers[0] and set(test["outside"]) == set(p["values"])-set(answers)
                        and test["outside"] == p["guard"]["outside"] and
                        all(t["ports"] and set(t["ports"]).issubset(p["aliases"]) for t in test["experiments"]),
                        "unbound extension test")
            cause = ("opportunity" if test and test["fresh"]
                     else reach.trigger(bool(disagreement), p["reach"], trial["mode"]))
        require(trial["mode"] not in ("no_discovery", "no_"+cause) and p["trigger"] == cause
                and p["conflict"] == ([samples[0], disagreement] if disagreement else []),
                "unobserved prediction trigger")
        past = self.accepted.get(key(p))
        previous = p["previous"]
        if past is None:
            require(previous is None and p["path"] == "new" and len(p["values"]) == 1
                    and p["values"][0] != p["reference"], "unpaid prediction opened again")
        else:
            require(digest(previous) == digest(past["grant"]), "unverified prediction permission")
            n = previous["checked"]
            reused = previous["port"] in p["aliases"]
            path = "reuse" if reused and not past["withdrawn"] else "reproof"
            require(n < len(samples) and samples[n] == previous["event"]
                    and previous["support"] == digest([samples[:n], answers[:n]])
                    and p["path"] == path and (not reused or p["ports"][0] == previous["port"]),
                    "retained program no longer applies")
        prefix = previous["checked"] if p["path"] == "reuse" and len(p["ports"]) == 1 else 0
        verified = p["verified"]
        require(type(verified["prefix"]) is int and verified["prefix"] == prefix
                and (not prefix or digest(verified["program"]) == digest(previous["program"])),
                "altered executable prediction prefix")

    @staticmethod
    def compare(p, r):
        answers = p["answers"]
        peers = dict(original=p["reference"], unchanged=p["prior"], latest=p["latest"],
                     constant=answers[0] if min(answers) == max(answers) else None,
                     domain_last=answers[-1], cold=p["fallback"])
        # Compute correct-member deltas from the public outcomes. An
        # extracted ledger cannot certify its own claimed improvement.
        hits = r["actual"].count(p["values"][0])
        expected = {name: None if value is None else hits-r["actual"].count(value)
                    for name, value in peers.items()}
        supplied = r["comparison"]
        require(isinstance(supplied, dict) and supplied == expected and
                all(v is None or type(v) is int for v in supplied.values()), "wrong prediction comparison")
        return expected

    def record(self, trial, location, counters, remember):
        detail = trial["predictions"]
        issue, payments = detail["issue"], detail["payments"]
        require(issue["version"] == 1 and issue["control"] is False and issue["rows"] and
                len(issue["rows"]) == len(payments) and trial["event"] == location["event"]
                and trial["before"] == location["before"], "misplaced selected-command reader")
        charged = set(trial.get("sites", ()))
        questions = set()
        for p, r in zip(issue["rows"], payments, strict=True):
            sites = p["sites"]
            problem = p["problem"]
            who = key(p)
            raw = {k: v for k, v in p.items() if k != "binding"}
            require(sites and sorted(set(sites)) == sites and not charged.intersection(sites)
                    and problem not in questions and p["command"] == trial["selected"]
                    and p["binding"] == r["binding"] == digest([trial["before"], raw])
                    and p["verified"]["complete"] is True and p["verified"]["weighted"] is False
                    and len(p["values"]) == len(p["ports"]) > 0 and set(p["ports"]).issubset(p["aliases"])
                    and r["group"] == trial["confirmation"], "missing or duplicated prediction proof")
            self.verify_read(trial, p)
            charged.update(sites)
            questions.add(problem)
            prefix = "reader_"+p["trigger"]+"_"
            counters[prefix+"issued"] += 1
            counters[prefix+"typed_executions"] += p["verified"]["executions"]
            counters[prefix+"used_program"] += int(p["verified"]["prefix"] > 0)
            counters[prefix+"reused_examples"] += p["verified"]["prefix"]
            if trial["boundary"] == "continuous":
                require(len(r["actual"]) == len(sites) and all(type(v) is int and 0 <= v < 256 for v in r["actual"])
                        and all(type(n) is int and n >= 0 for n in r["errors"]) and
                        [sum(a != x for a in r["actual"]) for x in p["values"]] == r["errors"],
                        "unmeasured prediction member")
            else:
                require(not r["actual"] and not r["errors"], "prediction crossed a boundary")
            if r["comparison"] is None:
                require(r["status"] in ("unknown", "withdrawn") and r["retained"] is None
                        and r["withdrawn"] is None, "unconfirmed prediction was priced")
                counters[prefix+"unpriced"] += 1
                continue
            require(trial["boundary"] == "continuous", "charged prediction crossed boundary")
            gains = self.compare(p, r)
            errors = r["errors"]
            supported = errors[0] == 0
            winner = next((x for x, n in zip(p["ports"], errors, strict=True) if not n), None)
            require(r["separation"] == "separate" and r["group"] and r["group"] not in p["origins"]
                    and None not in p["origins"] and trial["mode"] not in ("shadow", "no_discovery")
                    and r["retained"] == winner and r["withdrawn"] == (None if supported else p["binding"])
                    and r["status"] == ("supported" if supported else "refuted"),
                    "unconfirmed prediction charged")
            previous = p["previous"]
            past = self.accepted.get(who)
            if previous is not None:
                require(past and past["binding"] == previous["binding"]
                        and past["issue"]["event"] == previous["event"] in p["sources"]
                        and past["confirmation"] != r["group"] and past["issue"]["step"] < location["step"]
                        and previous["retired"] == past["withdrawn"] and previous["port"] == past["retained"],
                        "unverified prediction reuse")
            # Credit an occurrence only once, regardless of how many ports agree.
            stamp = (problem, r["group"])
            if stamp in self.observed:
                counters[prefix+"duplicate"] += 1
                continue
            self.observed.add(stamp)
            grant = dict(event=trial["event"], binding=p["binding"], port=winner, status=r["status"],
                         retired=r["withdrawn"], checked=len(p["sources"]), support=digest([p["sources"], p["answers"]]),
                         program=None if winner is None else dict(p["verified"]["program"],
                                                                  projection="click" if winner == 0 else None))
            detail = dict(problem=problem, trigger=p["trigger"], issue=location, command=p["command"],
                          confirmation=r["group"], binding=p["binding"], ports=p["ports"], path=p["path"],
                          sites=sites, values=p["values"], errors=errors, actual=r["actual"], sources=p["sources"],
                          grant=grant, withdrawn=r["withdrawn"], retained=winner, gains=gains, changed=trial["changed"])
            if trial["mode"] != "no_retention":
                self.accepted[who] = detail
            counters[prefix+"independent"] += 1
            counters[prefix+r["status"]] += 1
            counters[prefix+"members"] += len(sites)
            counters[prefix+"errors"] += errors[0]
            track = "single_" if len(errors) == 1 else "split_"
            counters[prefix+track+"independent"] += 1
            counters[prefix+track+r["status"]] += 1
            counters[prefix+track+"members"] += len(sites)
            counters[prefix+track+"errors"] += errors[0]
            for name, gain in gains.items():
                if gain is None:
                    counters[prefix+name+"_missing"] += 1
                    continue
                counters[prefix+track+name+"_net"] += gain
                counters[prefix+name+"_members"] += len(sites)
                counters[prefix+name+"_net"] += gain
                counters[prefix+name+("_gain" if gain > 0 else "_loss" if gain < 0 else "_tie")] += 1
            # Compare to every available historical baseline, and demand a
            # comparable complete command before claiming a joint advantage.
            strong = ("original", "unchanged", "latest", "domain_last")
            if all(gains[k] is not None for k in strong):
                counters[prefix+"comparable"] += 1
                counters[prefix+track+"comparable"] += 1
                if supported and all(gains[k] > 0 for k in strong):
                    counters[prefix+track+"all_improved"] += 1
                    remember(prefix+track+"all_improved", detail)
                if not supported and any(gains[k] == -errors[0] for k in strong):
                    counters[prefix+track+"regressed"] += 1
                    remember(prefix+track+"regressed", detail)
            if not supported:
                remember(prefix+"restricted", detail)
                if trial["mode"] != "no_retention":
                    self.restricted[who] = (detail, None)
                continue
            if past and p["path"] == "reuse" and past["retained"] == p["ports"][0]:
                counters[prefix+"successful_reuse"] += 1
                if gains["cold"] > 0:
                    counters[prefix+"reuse_beats_cold"] += 1
                    remember(prefix+"reuse_beats_cold", dict(previous=past, use=detail))
            loss, proof = self.restricted.get(who, (None, None))
            if loss and not proof and p["path"] == "reproof" and loss is past:
                counters[prefix+"reproved"] += 1
                remember(prefix+"reproved", dict(loss=loss, proof=detail))
                self.restricted[who] = (loss, detail)
            elif proof and proof is past and p["path"] == "reuse" and proof["retained"] == p["ports"][0]:
                counters[prefix+"recovered_use"] += 1
                counters[prefix+"recovered_over_cold"] += int(gains["cold"] > 0)
                remember(prefix+"recovered_use", dict(loss=loss, proof=proof, use=detail))
                del self.restricted[who]
        counters.update(counts(issue, payments))
