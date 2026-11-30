"""Audit installed computation against confirmed original public interventions."""
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from tddesc_tools.contracts import Contracts
from tddesc_tools.public_run import retained_search_roots, search_obligation_handoff
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tddesc_tools.stitch import frozen_search_job, verified_search_exit

ROOT = Path(__file__).resolve().parents[2]
IDS = ("P28", "P29", "P30", "P31", "P35", "P41", "I08", "I09", "I10", "I13", "I16",
       "learned_probabilistic_state", "public_circuit_choice", "public_history_choice", "stitch_growth")


def load(path):
    return json.loads(path.read_bytes())


def insist(condition, message):
    if not condition:
        raise ValueError(message)


def wire(x):
    if x is None:
        return b"n"
    if type(x) is bool:
        return b"t" if x else b"f"
    if type(x) is int:
        return f"i{x};".encode()
    if type(x) is float:
        return b"d" + struct.pack(">d", x).hex().encode() + b";"
    if type(x) is str:
        data = x.encode()
        return f"s{len(data)}:".encode() + data
    if type(x) is list:
        return b"[" + b"".join(map(wire, x)) + b"]"
    return b"{" + b"".join(wire(k) + wire(x[k]) for k in sorted(x)) + b"}"


def digest(x):
    return hashlib.sha256(wire(x)).hexdigest()


def close(x, y):
    return x is not None and y is not None and math.isclose(x, y, rel_tol=2e-5, abs_tol=2e-6)


def authenticated(public):
    source = load(public / "arc-source.json")
    catalog = load(ROOT / "config/official-public25-sources.json")
    original = catalog["games"][source["game_id"]]
    insist((source["environment"], source["catalog_sha256"], source["game_source_sha256"], source["metadata_sha256"]) ==
           ("official_offline_http", catalog["catalog_sha256"], original["source_sha256"], original["metadata_sha256"]),
           "Unidentified original public source")

    @lru_cache(maxsize=128)
    def blob(ref):
        insist(isinstance(ref, str) and re.fullmatch(r"[0-9a-f]{64}", ref), "Invalid content reference")
        data = (public / "blobs" / ref).read_bytes()
        insist(hashlib.sha256(data).hexdigest() == ref, "Public content identity changed")
        return json.loads(data)

    ledger = {}
    for event in sorted((load(p) for p in (public / "events").glob("*.json")), key=lambda x: x["sequence"]):
        eid, cid = event["event_id"], event["command_ref"]
        insist(re.fullmatch(r"c\d{9,}", cid) and eid not in ledger, "Invalid public command reference")
        cmd = load(public / "commands" / (cid + ".json"))
        insist(cmd["completion"] == "confirmed" and cmd["event_id"] == eid and cmd["request_sha256"] == event["request_sha256"]
               and hashlib.sha256(cmd["request_body"].encode()).hexdigest() == cmd["request_sha256"]
               and cmd["response_blob"] == event["response_blob"], "Unconfirmed computation source")
        response = blob(event["response_blob"])
        insist(response["game_id"] == source["game_id"], "Foreign public game")
        ledger[eid] = (event, response)
    return ledger, blob


def raw_class(ledger, eid):
    event, after = ledger[eid]
    _, before = ledger[event["before_ref"]]
    if after["state"] == "GAME_OVER":
        return 3
    if after["levels_completed"] > before["levels_completed"]:
        return 2
    stable = all(before[k] == after[k] for k in ("state", "levels_completed", "available_actions"))
    return int(not (stable and all(frame == before["frame"][-1] for frame in after["frame"])))


def clicked_role(frame,a):
    if a["id"]!=6:
        return None
    x,y=a["x"],a["y"]
    if y>=len(frame) or x>=len(frame[0]):
        return None
    pigment=frame[y][x]
    filled={(x,y)}
    todo=[(x,y)]
    while todo:
        i,j=todo.pop()
        for p,q in ((i-1,j),(i+1,j),(i,j-1),(i,j+1)):
            if 0<=q<len(frame) and 0<=p<len(frame[q]) and (p,q) not in filled and frame[q][p]==pigment:
                filled.add((p,q))
                todo.append((p,q))
    left,top=min(p for p,_ in filled),min(q for _,q in filled)
    unit=0
    for dx,dy in ((1,0),(0,1)):
        for px,py in filled:
            if (px-dx,py-dy) in filled:
                continue
            n=1
            while (px+n*dx,py+n*dy) in filled:
                n+=1
            unit=math.gcd(unit,n)
    if len({((i-left)//unit,(j-top)//unit) for i,j in filled})*unit**2!=len(filled):
        unit=1
    divisor=math.gcd(unit,x-left,y-top)
    return canonical([6,[[i-left,j-top,pigment] for i,j in sorted(filled)], [[(x-left)//divisor,(y-top)//divisor],unit//divisor]])


def class_cells(public, ledger, eid):
    e = ledger[eid][0]
    name = e["command_ref"] + ".json"
    dpath = public / "decisions" / name
    cpath = public / "checks" / name
    decision = load(dpath) if dpath.is_file() else {}
    check = load(cpath) if cpath.is_file() else {}
    claims = [c for group in decision.get("effect_declarations", []) for c in group["claims"]]
    allowed = {(c["definition"], c["channel"]) for c in claims}
    pre, post = {}, {}
    for c in claims:
        key = c.get("predicate", c["definition"])
        value = {"proven": 1, "disproven": 0}.get(c["guard"])
        pre[key] = value if pre.get(key, value) == value else None
    for row in check.get("effect_query_checks", []):
        if row.get("event") == eid and (row.get("definition"), row.get("channel")) in allowed and row.get("actual") is not None:
            key, value = row["channel"], wire(row["actual"]).decode()
            post[key] = value if post.get(key, value) == value else None
    return decision, check, pre, post


def training(public, ledger, report, values):
    job = report["job"]
    ids = [r["event"] for r in job["samples"]]
    unknowns, multiple = set(), False
    insist(report["id"] == digest(job) and job["schema_digest"] == digest(job["schema"])
           and len(ids) == len(set(ids)) and set(ids) <= set(job["construction_events"]),
           "Frozen circuit input is inconsistent")
    cutoff = ledger[job["snapshot"]][0]["sequence"]
    insist(all(ledger[e][0]["sequence"] <= cutoff for e in job["construction_events"]), "Training saw a future event")
    for row in job["samples"]:
        eid = row["event"]
        e, raw = ledger[eid]
        a = e["action"]
        _, check, pre, post = values(eid)
        prev = ledger[e["before_ref"]][0]["action"]
        multiple |= len(raw["frame"]) > 1 or len(check.get("effect_query_checks", [])) > 1
        for v, stored in zip(job["schema"], row["values"], strict=True):
            k, vid = v["kind"], v["id"]
            if k not in ("response", "action", "x", "y", "last_action", "role", "public_history", "predicate", "effect"):
                unknowns.add(k)
                continue
            if k=="role":
                observed=clicked_role(ledger[e["before_ref"]][1]["frame"][-1],a)
            elif k=="public_history":
                before=ledger[e["before_ref"]][1]
                scope_map={str(v["context"]):v for v in job["history_definitions"]}
                ctx=response_context(before)
                scope=scope_map.get(ctx,{"width":1,"receipts":False})
                definition=canonical(["public_pre_action_suffix",ctx,scope["width"],scope["receipts"]])
                observed=digest(history_suffix(ledger,e["before_ref"],scope)) if definition==vid else None
            else:
                observed = {"response": raw_class(ledger, eid), "action": a["id"], "x": a.get("x"), "y": a.get("y"),
                            "last_action": prev["id"], "predicate": pre.get(vid), "effect": post.get(vid)}[k]
            idx = v["domain"].index(observed) if observed in v["domain"] else None
            insist(idx == stored, f"Frozen {k} cell differs at {eid}")
    synergy=[]
    for s in job["structures"]:
        if s["source"] not in ("observed-cell-specialization","joint-conditional-residual","shared-response-factors"):
            continue
        indicators=set()
        def indicators_in(node):
            if node["kind"]=="indicator":
                indicators.add(node["variable"])
            for child in node.get("children",[]):
                indicators_in(child)
            if "child" in node:
                indicators_in(node["child"])
        indicators_in(s["tree"])
        before=[i for i in indicators if job["schema"][i]["phase"]=="before"]
        for i,j in itertools.combinations(sorted(before),2):
            for target in job["targets"]:
                data=[(r["values"][i],r["values"][j],r["values"][target-1]) for r in job["samples"]]
                data=[r for r in data if None not in r]
                if not data:
                    continue
                def empirical(columns):
                    a=Counter(tuple(r[t] for t in columns) for r in data)
                    b=Counter(r[2] for r in data)
                    ab=Counter((tuple(r[t] for t in columns),r[2]) for r in data)
                    return sum(n/len(data)*math.log(n*len(data)/(a[k]*b[y])) for (k,y),n in ab.items())
                singles, combined=[empirical([k]) for k in (i,j)],empirical([i,j])
                freq=Counter((r[0],r[1]) for r in data)
                synergy.append({"member":s["identity"],"variables":[i,j],"target":target-1,"joint":combined,
                    "single":singles,"observed_cells":len(freq),"min_count":min(freq.values()),"max_count":max(freq.values())})
    return {"id": report["id"], "cutoff": cutoff, "schema": job["schema_digest"], "events": ids, "interactions":synergy,
            "unknown_encoders": sorted(unknowns), "multiframe_or_declarations": multiple,
            "families": sorted({s["source"] for s in job["structures"]}), "level": job["level"],
            "member_families":{s["identity"]:s["source"] for s in job["structures"]},
            "variables":[v["kind"] for v in job["schema"]]}


def information(weights, rows):
    mean = [sum(w * r[k] for w, r in zip(weights, rows, strict=True)) for k in range(len(rows[0]))]
    return sum(w * sum(p * math.log(p / m) for p, m in zip(r, mean, strict=True) if p)
               for w, r in zip(weights, rows, strict=True))


def admitted(node, assignment):
    kind=node["kind"]
    if kind in ("one","category"):
        return True
    if kind=="indicator":
        return assignment[node["variable"]]==node["value"]
    if kind=="shared":
        return admitted(node["child"],assignment)
    if kind in ("sum","product"):
        return (any if kind=="sum" else all)(admitted(child,assignment) for child in node["children"])
    raise ValueError("Unrecognized circuit expression")


def enumerated(artifact, chain, evidence, targets, random_columns, *, verify_full_mass=False):
    """Evaluate complete assignments only. Sum and condition outside the model API."""
    import torch
    from tddesc_compute.circuit_adapter import Mixture
    torch.set_num_threads(1)
    model = Mixture.restore(artifact)
    if model.compiled is not None and chain:
        model.compiled.double()
    dims = artifact["dimensions"]
    fixed = [None if i in random_columns else v for i, v in enumerate(evidence)]
    shape = [dims[i] for i in targets]
    draws = [d for c in chain["chains"] for d in c["draws"]] if chain and chain["chains"] else [None]
    means, weights = [], []
    params = dict(model.compiled.named_parameters()) if model.compiled is not None else {}
    for draw in draws:
        with torch.no_grad():
            if draw is not None:
                at = 0
                for item in chain["layout"]:
                    dest = params[item["parameter"]]
                    insist(list(dest.shape) == item["shape"] and item["reference"] == dest.shape[-1]-1, "HMC layout differs")
                    size = dest[..., :-1].numel()
                    dest[..., :-1].copy_(torch.tensor(draw[at:at+size], dtype=torch.float64).reshape(dest[..., :-1].shape))
                    dest[..., -1] = 0
                    at += size
                insist(at == len(draw), "A shared parameter was counted twice")
            cells, base, all_mass = [0.0] * math.prod(shape), 0.0, 0.0
            domain = itertools.product(*(range(d) if verify_full_mass or v is None else (v,) for d, v in zip(dims, fixed, strict=True)))
            for batch in itertools.batched(domain, 256):
                mass = model.log_mass([list(row) for row in batch]).double().exp().tolist()
                for row, val in zip(batch, mass, strict=True):
                    if not admitted(artifact["structure"],row):
                        # The stored point-mass indicator is exact. Native log
                        # backends can give its zero the floating-point floor.
                        insist(val<1e-12,"Impossible indicator assignment has non-negligible native mass")
                        val=0.0
                    all_mass+=val
                    if verify_full_mass and any(v is not None and row[i]!=v for i,v in enumerate(fixed)):
                        continue
                    base += val
                    if all(v is None or row[i] == v for i, v in enumerate(evidence)):
                        index = 0
                        for i in targets:
                            index = index*dims[i] + row[i]
                        cells[index] += val
            if verify_full_mass:
                insist(close(all_mass,1.0),"Complete circuit assignments do not normalize")
        total = sum(cells)
        if total <= 0 or base <= 0:
            return None
        weights.append(total/base)
        means.append([v/total for v in cells])
    norm = sum(weights)
    weights = [p/norm for p in weights]
    return [sum(p*r[i] for p,r in zip(weights,means,strict=True)) for i in range(len(means[0]))], information(weights,means)


def circuit_observation(public, ledger, blob, eid, p, feedback, values, cache):
    event, _ = ledger[eid]
    insist(p["digest"] == digest({k:v for k,v in p.items() if k!="digest"}) and
           (p["before_ref"],p["command"],p["action"],p["digest"],p["weight_version"]) ==
           (event["before_ref"],event["command_ref"],event["action"],feedback["prediction"],feedback["weight_version"]),
           "Circuit forecast does not match its public receipt")
    report = blob(p["model_ref"])
    job = report["job"]
    if report["id"] not in cache:
        cache[report["id"]] = training(public,ledger,report,values)
    sources = set(job["construction_events"]) | set(p["weight_events"]) | set(p["reads"])
    insist(all(ledger[e][0]["sequence"] < event["sequence"] for e in sources), "Future leakage in model or weights")
    actual = [raw_class(ledger,eid) if t["kind"] == "response" else values(eid)[3].get(t["id"]) for t in p["targets"]]
    insist(feedback["actual"] == actual and feedback["event"] == eid and feedback["model_ref"] == p["model_ref"],
           "Forecast feedback differs from raw result")
    partial, w, rows, verified, zero_denominator = False, [], [], [], []
    targets = [i-1 for i in job["targets"]]
    evidence = p["conditions"] + [None]*(len(job["dimensions"])-len(p["conditions"]))
    posterior_used = False
    for member, outcome in zip(p["members"],feedback["members"],strict=True):
        m = report["members"][member["id"]]
        stored = blob(m["artifact"])
        insist(stored["events"] == [s["event"] for s in job["samples"]] and member["parameters"] == m["parameters"] ==
               stored["parameter_sha256"] and member["id"]==outcome["id"], "Foreign circuit member")
        if not member["weight"]:
            continue
        forecast = member["forecast"]
        if forecast["status"]!="supported":
            if forecast.get("reason")=="structurally_unsupported_input":
                domain=itertools.product(*(range(n) if v is None else (v,) for n,v in zip(job["dimensions"],evidence,strict=True)))
                insist(not any(admitted(stored["artifact"]["structure"],r) for r in domain),
                       "Circuit excluded a structurally possible conditioning event")
                zero_denominator.append(member["id"])
            partial = True
            continue
        post = blob(m["posterior"]) if "posterior" in forecast else None
        if post:
            signature={"artifact":stored["artifact"],"samples":job["samples"],"targets":targets,
                       "schema_sha256":job["schema_digest"],"threads":job["fitting"]["backend"]["threads"],
                       "policy":job["fitting"]["posterior"]}
            target_sha=hashlib.sha256(json.dumps(signature,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
            insist(post["status"]=="qualified" and post["sample_events"]==stored["events"] and post["target"]==target_sha,
                   "Unqualified or different posterior target")
            posterior_used = True
        key = (m["artifact"],m["posterior"] if post else None,tuple(evidence),tuple(targets),tuple(p["random"]))
        if key not in cache:
            normalization=("normalized",*key[:2])
            cache[key] = enumerated(stored["artifact"],post,evidence,targets,p["random"],verify_full_mass=normalization not in cache)
            cache[normalization]=True
        base = cache[key]
        insist(base is not None and all(close(x,y) for x,y in zip(base[0],forecast["probabilities"],strict=True)),
               "Finite-domain circuit distribution differs")
        if post:
            insist(close(base[1],forecast["parameter_information"]), "Posterior parameter information differs")
        positions = list(itertools.product(*(x["domain"] for x in p["targets"])))
        matching = [i for i,r in enumerate(positions) if all(a is None or v==a for a,v in zip(actual,r,strict=True))]
        probability = sum(base[0][i] for i in matching)
        if outcome["status"]=="scored":
            insist(probability>0 and close(math.log(probability),outcome["log_probability"]), "Public held-out likelihood differs")
        elif outcome["status"]=="structural_conflict":
            insist(not any(forecast["structural_support"][i] for i in matching) and probability==0,
                   "Numerical zero was promoted to a structural conflict")
        w.append(member["weight"])
        rows.append(base[0])
        verified.append(member["id"])
    if w:
        insist(close(information([v/sum(w) for v in w],rows),p["structure_information"]), "Between-model information differs")
    a = feedback.get("accuracy")
    if a and len(p["targets"])==1 and actual[0] in p["targets"][0]["domain"] and not partial and w:
        observed=p["targets"][0]["domain"].index(actual[0])
        mixture=[sum(rr[i]*ww for rr,ww in zip(rows,w,strict=True)) for i in range(len(rows[0]))]
        insist(close(sum((q-(i==observed))**2 for i,q in enumerate(mixture)),a["brier"]) and
               close(max(mixture),a["confidence"]), "Frozen calibration differs")
    live = p["provenance"]=="live_decision" and feedback["qualification"]=="frozen_forecast_on_confirmed_intervention"
    return {"event":eid,"model":report["id"],"forecast":p["digest"],"verified":verified,"posterior":posterior_used,
            "random_evidence":bool(p["random"]),"zero_denominator":zero_denominator,"live":live,"accuracy":a,"partial":partial,"unit":p["unit"],
            "statuses":[m["status"] for m in feedback["members"]],"independence":p["calibration"]["independent_sampling"]}


def canonical(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(",",":"), ensure_ascii=False).encode()).hexdigest()


def action_key(a):
    return [a["id"], a.get("x",-1), a.get("y",-1)]


def frame_identity(frame):
    height, width = len(frame), len(frame[0])
    return [[height,width],hashlib.sha256(bytes(frame[y][x] for x in range(width) for y in range(height))).hexdigest()]


def response_context(raw):
    shape, ref = frame_identity(raw["frame"][-1])
    return canonical([raw["levels_completed"],shape,ref,sorted(raw["available_actions"])])


def history_suffix(ledger,eid,scope):
    event, raw = ledger[eid]
    suffix = []
    while event["action"]["id"] and len(suffix)<scope["width"]:
        key = action_key(event["action"])
        receipt = canonical([response_context(raw),[frame_identity(f) for f in raw["frame"][:-1]]])
        suffix.append([key,receipt] if scope["receipts"] else key)
        event,raw = ledger[event["before_ref"]]
    return suffix[::-1]


def historical_output(ledger,eid,scopes):
    ctx=response_context(ledger[eid][1])
    plain=f"{raw_class(ledger,eid)}:{ctx}"
    scope=scopes.get(ctx,{"width":1,"receipts":False})
    if scope["width"]==1 and not scope["receipts"]:
        return plain
    identity=canonical(["public_pre_action_suffix",ctx,scope["width"],scope["receipts"]])
    return digest({"response":plain,"definition":identity,"value":history_suffix(ledger,eid,scope)})


def history_matrix(model):
    import numpy as np
    spec = model["spectral"]
    if not spec or "matrix" not in spec:
        return None
    tests = [tuple(map(tuple,t["steps"])) for t in spec["tests"]]
    train = set(spec["training_events"])
    valid = set(spec["validation_events"])
    insist(train.isdisjoint(valid),"PSR evaluated its own test discovery")
    selected, remaining = [], []
    for episode in model["episodes"]:
        ids = {s["event"] for s in episode["steps"]}
        if ids <= train:
            selected.append(episode)
        else:
            insist(ids <= valid,"A predictive-state episode crossed the construction split")
            remaining.append(episode)
    visits = defaultdict(list)
    root = digest(["controlled-history-prefix",spec["origin"]])
    for episode in selected:
        prefix = root
        for i, s in enumerate(episode["steps"]):
            visits[prefix].append((episode["steps"],i))
            prefix = digest([prefix,s["input"],s["output"]])
    def cell(prefix,q):
        ran, hits, gaps = [], [], []
        for seq,i in visits[prefix]:
            trial = seq[i:i+len(q)]
            if [v["input"] for v in trial] != [s[0] for s in q[:len(trial)]]:
                continue
            eid = seq[i]["event"]
            if len(trial)<len(q):
                gaps.append(eid)
            else:
                ran.append(eid)
                if [v["output"] for v in trial] == [s[1] for s in q]:
                    hits.append(eid)
        return ran,hits,gaps
    def mass(prefix,q):
        ran,hits,gaps=cell(prefix,q)
        return len(hits)/len(ran) if ran and not gaps else None
    measured = missing = 0
    for row in spec["matrix"]:
        h = row["prefix_id"]
        insist(h in visits,"A spectral history row lacks its public prefix")
        cells = {c["column"]:c for c in row["cells"]}
        for j,q in enumerate(tests):
            ran,hit,gap=cell(h,q)
            if j not in cells:
                insist(not ran and not gap,"An observed future opportunity disappeared")
                missing += 1
                continue
            c=cells[j]
            p=len(hit)/len(ran) if ran and not gap else None
            insist((sorted(ran),len(hit),len(ran)-len(hit),sorted(gap)) ==
                   (c["opportunity_events"],c["matched"],c["mismatched"],c["incomplete_events"])
                   and (p is None and c["observed_probability"] is None or close(p,c["observed_probability"])),
                   "PSR measured a different future")
            measured+=1
    eligible=[q for q in tests if mass(root,q) is not None]
    insist([tests.index(q) for q in eligible]==spec["measured_basis_columns"],"PSR basis includes missing observations")
    hs=[h for h in visits if all(mass(h,q) is not None for q in eligible)]
    rank=None
    if eligible and root in hs:
        h=np.asarray([[1.0,*[mass(k,q) for q in eligible]] for k in hs])
        u,s,v=np.linalg.svd(h,full_matrices=False)
        rank=int((s>np.finfo(float).eps*max(h.shape)*s[0]).sum())
        insist(rank==spec["rank"] and np.allclose(s,spec["singular_values"]),"Measured Hankel rank differs")
    validated = spec["status"]=="validated_observed_tests"
    tested = []
    if validated:
        initial=np.asarray(spec["initial"])
        omega=np.asarray(spec["termination"])
        ops={tuple(o["test"]):np.asarray(o["matrix"]) for o in spec["operators"]}
        coords=h@v[:rank].T
        # Signs/basis choices can differ across LAPACK builds. Compare the observable equations.
        insist(close(float(initial@omega),1.0),"Invalid spectral start mass")
        for pair, op in ops.items():
            for i,prefix in enumerate(hs):
                shifted=[mass(prefix,(pair,)),*[mass(prefix,(pair,)+q) for q in eligible]]
                if None not in shifted:
                    insist(np.allclose(coords[i]@op@v[:rank],shifted,atol=1e-7),"PSR shift does not reproduce its measured row")
        losses=[]
        for ep in remaining:
            state=initial.copy()
            for step in ep["steps"]:
                a,o=step["input"],step["output"]
                probs={z:float(state@m@omega) for (b,z),m in ops.items() if a==b}
                if not probs:
                    break
                insist(o in probs and probs[o]>0 and min(probs.values())>=0 and close(sum(probs.values()),1.0),
                       "PSR failed on an original held-out future")
                tested.append(step["event"])
                losses.append(-math.log(probs[o]))
                state=state@ops[a,o]/probs[o]
        insist(tested==spec["scored_validation_events"] and losses and close(sum(losses)/len(losses),spec["heldout_log_loss"]),
               "PSR holdout loss differs")
    return {"status":spec["status"],"reason":spec.get("reason"),"rank":rank,"independent":tested,
            "multi_step":sum(len(t)>1 for t in tests),"measured":measured,"unknown":missing,
            "counterexample_tests":sum("counterexample" in t["source"] for t in spec["tests"])}


def history_checks(public, ledger, blob, values):
    artifacts, frozen, probes, contrasts = {}, [], [], defaultdict(list)
    for path in sorted((public/"learning/histories").glob("*.json")):
        model=load(path)
        if model.get("format")!="response-history/v3":
            continue
        steps=[s for ep in model["episodes"] for s in ep["steps"]]
        if not steps or not all(s["event"] in ledger for s in steps):
            continue
        scopes=model.get("scopes",{})
        exact=True
        for s in steps:
            eid=s["event"]
            obs=":".join(map(str,action_key(ledger[eid][0]["action"])))
            insist(obs==s["input"],"History action differs from original coordinates")
            if historical_output(ledger,eid,scopes)!=s["output"]:
                if "scopes" not in model:
                    exact=False
                else:
                    raise ValueError("Historical output differs from its declared public suffix")
        if model["model"]:
            insist(set(model["model"]["read_events"])=={s["event"] for s in steps}, "RPNI read different interventions")
            machine=model["model"]
            for ep in model["episodes"]:
                state=machine["initial"]
                for s in ep["steps"]:
                    edge=machine["edges"][str(state)].get(s["input"])
                    insist(edge and edge["output"]==s["output"], "Learned Mealy transition disagrees with its source")
                    state=edge["state"]
        result = history_matrix(model)
        artifacts[model["snapshot"]]={"source_cells":exact,"states":len(model["model"]["edges"]) if model["model"] else 0,
            "events":[s["event"] for s in steps],"matrix":result,"counterexamples":model["counterexamples"]}
    for eid,(e,raw) in ledger.items():
        if not e["action"]["id"]:
            continue
        before=ledger[e["before_ref"]][1]
        d,check,_,_=values(eid)
        task=d.get("public_relation_task") or {}
        obligation=task.get("obligation") or {}
        question=obligation.get("history") if isinstance(obligation,dict) else None
        actual_probe=False
        if isinstance(question,dict) and question.get("answer")=="unknown" and question.get("scope") in artifacts:
            scope=question["scope"]
            model=load(public/"learning/histories"/(scope+".json"))["model"]
            symbol=":".join(map(str,action_key(e["action"])))
            if (model and task.get("action")==e["action"] and question["state"] is not None
                    and scope in task["reads"] and str(question["state"]) in model["edges"]
                    and symbol not in model["edges"][str(question["state"])] and question.get("changed_action")):
                old={s for s in model["read_events"]}
                actual_probe=all(s in ledger and ledger[s][0]["sequence"]<e["sequence"] for s in old)
                if actual_probe:
                    probes.append({"event":eid,"scope":scope,"state":question["state"],"missing_input":symbol,
                                   "public_outcome":raw_class(ledger,eid)})
        hist=d.get("history_prediction")
        fb=check.get("history_prediction_feedback")
        if not hist or not fb:
            continue
        insist(hist["digest"]==digest({k:v for k,v in hist.items() if k!="digest"})==fb["prediction"] and
               (hist["command"],hist["action"],hist["before_ref"])==(e["command_ref"],e["action"],e["before_ref"]),
               "History prediction does not bind to the current intervention")
        actual=historical_output(ledger,eid,hist["scopes"])
        insist(actual==fb["actual"],"History forecast used a different real response")
        model=blob(hist["model_ref"]) if hist["model_ref"] else None
        if not model or not hist["point"] or hist["provenance"]!="live_decision":
            continue
        point=hist["point"]
        if not all(s["event"] in ledger and ledger[s["event"]][0]["sequence"]<e["sequence"] for ep in model["episodes"] for s in ep["steps"]):
            continue
        expected="supported" if point["output"]==actual else "refuted"
        insist(expected==fb["verdict"],"Incorrect live RPNI verdict")
        use=task.get("action")==e["action"] and task.get("intent") in ("test_history_response","test_history_model","test_history_distinction")
        symbols=[]
        for ref in hist["reads"]:
            insist(ref in ledger and ledger[ref][0]["sequence"]<e["sequence"],"History state consumed a future observation")
            symbols.append([action_key(ledger[ref][0]["action"]),historical_output(ledger,ref,hist["scopes"])])
        r={"event":eid,"before":e["before_ref"],"model":hist["model_ref"],"state":point["state"],"verdict":expected,
           "scope":point["scope"],"consumer":use,"reads":hist["reads"],"history_symbols":digest(symbols)}
        frozen.append(r)
        contrasts[(response_context(before),before["state"],tuple(action_key(e["action"])))].append((actual,r))
    pairs=[(x,y) for rows in contrasts.values() for (a,x),(b,y) in itertools.combinations(rows,2)
           if a!=b and x["model"]==y["model"] and x["history_symbols"]!=y["history_symbols"] and x["state"]!=y["state"] and y["consumer"]]
    return artifacts,frozen,pairs,probes


def numerical_journal(public, blob, ledger):
    rows=[]
    for path in (public/"learning/circuit-jobs").glob("*.json"):
        pointer=load(path)
        current=pointer.get("journal")
        if not current:
            continue
        history=[]
        seen=set()
        while current:
            insist(current not in seen,"Cyclic circuit checkpoint history")
            seen.add(current)
            record=blob(current)
            insist(record["id"]==pointer["id"] and record["format"]=="circuit-job-history/v1","Different circuit job in journal")
            if history:
                insist(history[-1][0]["previous_report"]==record["ref"],"Disconnected circuit checkpoint history")
            report=blob(record["ref"])
            insist(digest(report["job"])==pointer["id"],"Posterior resumed across frozen targets")
            history.append((record,report))
            current=record["prior"]
        job=history[0][1]["job"]
        if not all(s["event"] in ledger for s in job["samples"]):
            continue
        history.reverse()
        previous={}
        point_checkpoints={}
        for entry,report in history:
            for key,member in report["members"].items():
                point=member.get("artifact")
                prior=point_checkpoints.get(key)
                if point and (not prior or prior[0]!=point):
                    fitted=blob(point)
                    pid=entry["worker_pid"]
                    if prior and prior[1] and pid and prior[1]!=pid:
                        old_fit=blob(prior[0])
                        insist(old_fit["training_sha256"]==fitted["training_sha256"] and
                               old_fit["completed_steps"]<fitted["completed_steps"],"Changed or rewound frozen Adam target")
                        from tddesc_compute.circuit_adapter import train
                        saved=job["fitting"]
                        structure=next(s["tree"] for s in job["structures"] if s["identity"]==key)
                        control=train({"dimensions":job["dimensions"],"units":1,"steps":fitted["completed_steps"],
                            "samples":job["samples"],"seed":saved["seed"],"schema_sha256":job["schema_digest"],
                            "structure":structure,"policy":saved["backend"]})
                        insist(all(control[k]==fitted[k] for k in ("training_sha256","parameter_sha256","optimizer","completed_steps")),
                               "Uninterrupted native Adam parameters or optimizer state differ")
                        rows.append({"kind":"optimizer","job":pointer["id"],"member":key,"from":prior[0],"to":point,
                            "pids":[prior[1],pid],"steps":[old_fit["completed_steps"],fitted["completed_steps"]],
                            "complete":fitted["completed_steps"]==saved["steps"]})
                    point_checkpoints[key]=(point,pid)
                ref=member.get("posterior")
                if not ref:
                    continue
                chain=blob(ref)
                old=previous.get(key)
                if not old or old[0]==ref:
                    if not old:
                        previous[key]=(ref,entry["worker_pid"],chain)
                    continue
                old_ref,old_pid,initial=old
                insist(initial["target"]==chain["target"] and initial["layout"]==chain["layout"],
                       "Old parameter chain reached a different target")
                for before,after in zip(initial["chains"],chain["chains"],strict=True):
                    insist(after["completed"]>=before["completed"] and after["draws"][:len(before["draws"])]==before["draws"],
                           "Lost or duplicated chain history")
                if old_pid and entry["worker_pid"] and old_pid!=entry["worker_pid"] and initial["status"]=="continuation_required":
                    from tddesc_compute import posterior
                    artifact=blob(member["artifact"])
                    payload={"artifact":artifact["artifact"],"samples":job["samples"],"targets":[i-1 for i in job["targets"]],
                             "schema_sha256":job["schema_digest"],"threads":job["fitting"]["backend"]["threads"],
                             "policy":job["fitting"]["posterior"]}
                    continuous=posterior.sample(payload)
                    while continuous["chains"] and continuous["chains"][0]["completed"]<chain["chains"][0]["completed"]:
                        continuous=posterior.sample({**payload,"resume":continuous})
                    insist(continuous==chain,"Uninterrupted HMC target, draws, RNG or diagnostics differ")
                    rows.append({"kind":"posterior","job":pointer["id"],"member":key,"from":old_ref,"to":ref,"pids":[old_pid,entry["worker_pid"]],
                                 "complete":chain["status"]=="qualified","optimizer":bool(artifact.get("optimizer")),
                                 "events":chain["sample_events"]})
                previous[key]=(ref,entry["worker_pid"],chain)
    return rows


def original_searches(public,ledger,*,binary=None):
    contracts=Contracts(ROOT/"protocol")
    binary=ROOT/"target/release/tddesc-stitch" if binary is None else binary
    actual_sha = None
    results=[]
    for job in sorted((public/"learning").glob("job-*")):
        if not re.fullmatch(r"job-\d{6,}",job.name) or not (job/"input/manifest.json").is_file():
            continue
        if not (job/"output/learning-summary.json").is_file():
            continue
        m=load(job/"input/manifest.json")
        if m.get("protocol_version")!="tddescat.learn.v3" or not (job/"input/semantic_context.json").is_file():
            continue
        if actual_sha is None:
            if not binary.is_file():
                break
            with binary.open("rb") as f:
                actual_sha=hashlib.file_digest(f,"sha256").hexdigest()
        if m["engine_pin"]["binary_sha256"]!=actual_sha:
            continue
        frozen=frozen_search_job(public,job/"input",contracts)
        identity={"scope":frozen[2],"manifest":frozen[1]}
        origins=load(job/"input"/m["origins_file"]["path"])
        if not origins or not all(o["event_ref"] in ledger for o in origins):
            continue
        summary=load(job/"output/learning-summary.json")
        if summary["scope_refs"] is None:
            continue
        code,_ = verified_search_exit(public,job/"output",frozen,contracts)
        handoff=search_obligation_handoff(public,job,frozen,contracts)
        separation=None
        if handoff:
            record=load(job/"search-obligation-handoff.json")
            predecessor=job.parent/record["from_job"]
            prior_summary=predecessor/"output/learning-summary.json"
            if prior_summary.is_file() and load(prior_summary)["input_sha256"]==record["from_manifest"]:
                try:
                    verified_search_exit(public,predecessor/"output",frozen,contracts)
                except ValueError as mismatch:
                    insist("frozen input" in str(mismatch), "Prior search failed for an unrelated reason")
                else:
                    raise ValueError("Old search was accepted as a new frozen result")
                separation={"from":record["from_job"],"changed":record["changed_dependencies"],
                            "arrivals":record["new_obligations"],"denied":record["from_manifest"]}
        roots=retained_search_roots(public,job,identity)
        cold=False
        if roots and code==0:
            with tempfile.TemporaryDirectory(prefix="tddesc-public-search-") as scratch:
                records=[]
                for suffix,paths in (("continuous",()),("resumed",roots)):
                    out=Path(scratch)/suffix
                    out.mkdir()
                    args=[binary,"--manifest",job/"input/manifest.json","--output",out]
                    for path in paths:
                        args += ["--resume-search",path]
                    process=subprocess.run(args,capture_output=True,check=True)
                    if paths:
                        for round_no in {int(p.parent.name[6:]) for root in roots for p in root.glob("round-*/latest.json")}:
                            max_pops=max(load(x)["heap_pops"] for root in roots if (x:=root/f"round-{round_no:06}"/"latest.json").is_file())
                            insist(f"resume round={round_no} heap_pops={max_pops}".encode() in process.stdout,
                                   "Native E-Stitch skipped its retained best-first state")
                    records.append(load(out/"learning-summary.json"))
                insist(records[0]==records[1]==summary,"Continuous and resumed original corpus differ")
                cold=True
        a_path=job/"assessment.json"
        assessment=load(a_path) if a_path.is_file() else {}
        prior=load(job/"input"/m["initial_library_file"]["path"])
        results.append({"job":job.name,"manifest":frozen[1],"prior_ids":[i["stable_id"] for i in prior],
            "obligation_handoff":handoff,"old_output_rejected":separation,"accepted":summary["accepted_definitions"],"final":summary["last_checkpoint"],
            "fixed":summary["fixed_point"],"continuous_comparison":cold,"frontier_sources":[str(x.relative_to(job)) for x in roots],
            "assessment":assessment.get("reason"),"published":assessment.get("publication"),
            "source_events":sorted({o["event_ref"] for o in origins})})
    return results


def independently_replay_proofs(public,rows):
    if not rows:
        return []
    runtime=runtime_paths(ROOT)
    jobs=[public/"learning"/r["job"] for r in rows]
    source='using TddESCat; for j in ARGS; r=TddESCat.read_stitch_rounds(joinpath(j,"input"),joinpath(j,"output")); println(TddESCat.JSON.json((;id=r.input_sha,rounds=length(r.verified)))); end'
    julia=julia_command(ROOT,runtime,"-e",source,*map(str,jobs))
    result=subprocess.run(julia,env=julia_environment(runtime),cwd=ROOT,check=True,capture_output=True,text=True)
    checked=[json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    insist([r["id"] for r in checked]==[r["manifest"] for r in rows] and all(r["rounds"] for r in checked),
           "Independent Julia term/proof replay omitted an original job")
    return checked


def observe(public):
    public=Path(public)
    ledger,blob=authenticated(public)
    values=lru_cache(maxsize=1024)(lambda eid:class_cells(public,ledger,eid))
    circuits,cache={},{}
    choices=[]
    for eid,(e,_) in ledger.items():
        if not e["action"]["id"]:
            continue
        d,c,_,_=values(eid)
        p=d.get("circuit_prediction")
        feedback=c.get("circuit_prediction_feedback")
        if not p or not feedback:
            continue
        report=blob(p["model_ref"])
        if not all(ref in ledger for ref in report["job"]["construction_events"]):
            continue
        row=circuit_observation(public,ledger,blob,eid,p,feedback,values,cache)
        circuits[eid]=row
        trial=d.get("circuit_experiment") or {}
        if row["live"] and trial and trial["action"]==e["action"]!=trial["obligation"]["baseline"]:
            insist(trial["obligation"]["model_ref"]==p["model_ref"] and trial["obligation"]["weight_version"]==p["weight_version"]
                   and close(trial["information"],p["value"]), "Arbitration credited a different information calculation")
            arb=d.get("task_arbitration") or {}
            adopted=any(c["source"]=="circuit" and c["action"]==e["action"] and c["question"] in arb.get("served",[])
                        and c["question"] in arb.get("ready",[]) for c in arb.get("candidates",[]))
            if adopted and p["value"]>0:
                choices.append(eid)
    jobs=[v for k,v in cache.items() if type(k) is str]
    scopes={j["schema"] for j in jobs}
    schema_reencoded=any(a["schema"]!=b["schema"] and set(a["events"])<=set(b["events"]) and not
                         (a["unknown_encoders"] or b["unknown_encoders"]) for a in jobs for b in jobs)
    live=[r for r in circuits.values() if r["live"] and r["verified"]]
    later_conflict=any("structural_conflict" in r["statuses"] and "scored" in r["statuses"] for r in live)
    missing=any(None in s["values"] for job in jobs for p in (public/"learning/circuit-jobs").glob(job["id"]+".json")
                for s in blob(load(p)["ref"])["job"]["samples"])
    posterior=[r for r in live if r["posterior"]]
    histories,hist_preds,pairs,probes=history_checks(public,ledger,blob,values)
    exact=[h for h in histories.values() if h["source_cells"]]
    spectral=[h["matrix"] for h in exact if h["matrix"]]
    experiments=[r for r in hist_preds if r["consumer"]]
    continued=numerical_journal(public,blob,ledger)
    stitch=original_searches(public,ledger)
    with_frontier=[r for r in stitch if r["continuous_comparison"]]
    # Check actual qualified/source-bound use independently of generation count.
    library=public/"publication"
    bundles=[load(p) for p in library.glob("*.json") if re.fullmatch(r"[a-f0-9]{64}",p.stem)]
    by_input={b.get("input_sha256"):b for b in bundles if b.get("input_sha256")}
    lineage=[r for r in stitch if r["manifest"] in by_input and r["accepted"] and r["prior_ids"] and
             any(prior["manifest"] in by_input and prior["job"]<r["job"] and
                 {v["stable_id"] for v in by_input[prior["manifest"]].get("library",[])} & set(r["prior_ids"]) for prior in stitch)]
    stale=[r for r in stitch if r["old_output_rejected"]]
    proofs=independently_replay_proofs(public,lineage) if stale else []
    reopened=[]
    for r in stale:
        old=next((s for s in with_frontier if s["job"]==r["old_output_rejected"]["from"]),None)
        if not old or old["manifest"] not in by_input or not r["fixed"] or r["final"]==old["final"]:
            continue
        old_ids={v["stable_id"] for v in by_input[old["manifest"]].get("library",[])}
        for eid in r["old_output_rejected"]["arrivals"]:
            if eid not in ledger or not ledger[eid][0]["action"]["id"]:
                continue
            decl,checks,_,_=values(eid)
            called={claim.get("definition") for group in decl.get("effect_declarations",[]) for claim in group.get("claims",[])}
            rejected={q.get("definition") for q in checks.get("effect_query_checks",[]) if
                      q.get("event")==eid and q.get("verdict",q.get("status"))=="refuted"}
            if called & rejected & old_ids:
                reopened.append({"event":eid,"old":old["job"],"new":r["job"],"rejected":sorted(called & rejected & old_ids)})
    history_refuted=[r["event"] for r in hist_preds if r["verdict"]=="refuted"]
    repaired=[h for h in exact if set(h["counterexamples"]) & set(history_refuted)]
    posterior_evidence={"members":list(circuits.values()),"jobs":jobs,"later_member_conflict":later_conflict,
                        "reencoded_schemas":sorted(scopes),"unknown_variable_encoders":sorted({v for j in jobs for v in j["unknown_encoders"]})}
    history_evidence={"artifacts":histories,"frozen_feedback":hist_preds,"distinguishing_pairs":pairs,"confirmed_missing_edge_probes":probes}
    search_evidence={"jobs":stitch,"library_lineage":[x["job"] for x in lineage],"stale_inputs":[x["job"] for x in stale],
                     "independent_proof_replays":proofs,"reopened_after_public_counterexample":reopened}
    interactions=[r for j in jobs for r in j["interactions"]]
    independent=[r for r in live if r["accuracy"] and r["independence"] in ("independent_heldout_episode","preregistered_independent_intervention")]
    evaluated={m for row in independent for m in row["verified"]}
    joint=any(r["member"] in evaluated and max(r["single"])<1e-12 and r["joint"]>1e-8 for r in interactions)
    rare=any(r["member"] in evaluated and r["min_count"]<r["max_count"] for r in interactions)
    consumed_families={j["member_families"][m] for j in jobs for r in live if j["id"]==r["model"] for m in r["verified"]}
    qualified_matrix=any(x["status"]=="validated_observed_tests" and x["independent"] and x["multi_step"] and x["rank"] for x in spectral)
    identified=any(r["event"] in choices and r["posterior"] and any(j["id"]==r["model"] and "public_history" in j["variables"] for j in jobs) for r in live)
    return {
        "P28":(bool(joint and independent and rare),posterior_evidence),
        "P29":(bool(schema_reencoded and missing and later_conflict and "latent-split" in consumed_families and
                    "shared-response-factors" in consumed_families),posterior_evidence),
        "P30":(bool(pairs and repaired and experiments),history_evidence),
        "P31":(bool(qualified_matrix),history_evidence),
        "P35":(bool(lineage and stale and proofs),search_evidence),
        "P41":(bool(reopened),search_evidence),
        "I08":(bool(posterior and any(r["random_evidence"] for r in posterior) and any(not r["random_evidence"] for r in posterior)
                    and missing and any(r["zero_denominator"] for r in circuits.values())),posterior_evidence),
        "I09":(bool(schema_reencoded and any(j["multiframe_or_declarations"] for j in jobs)),posterior_evidence),
        "I10":(bool(any(x["complete"] and x["kind"]=="optimizer" for x in continued) and
                    any(x["complete"] and x["kind"]=="posterior" for x in continued) and posterior and later_conflict),
               {"same_target_restarts":continued,"live_parameter_queries":posterior,"localized_conflict":later_conflict}),
        "I13":(bool(with_frontier),search_evidence),
        "I16":(bool(repaired and pairs and probes and any(x["scope"]=="merged_state_prediction" for x in hist_preds)),history_evidence),
        "learned_probabilistic_state":(identified and bool(experiments),{"circuit_choices":choices,"history_choices":experiments}),
        "public_circuit_choice":(bool(choices),{"action_changes":choices,"checked_models":jobs}),
        "public_history_choice":(bool(probes),history_evidence),
        "stitch_growth":(bool(lineage),search_evidence),
    }
