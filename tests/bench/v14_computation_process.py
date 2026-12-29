"""Audit installed computation against confirmed original public interventions."""
from collections import Counter, defaultdict
from functools import lru_cache
from fractions import Fraction
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import tomllib

from scripts.v14_public_prefix import continuous_history, read_public_decision, read_public_prediction, temporal_input_protocol
from tddesc_tools.contracts import Contracts
from tddesc_tools.public_run import retained_search_roots, search_obligation_handoff
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tddesc_tools.stitch import frozen_search_job, verified_search_exit

ROOT = Path(__file__).resolve().parents[2]
# The diagnostic and window verifiers run independently of the compute
# daemon. Resolve the same checkout without eagerly loading PyTorch.
_COMPUTE_SOURCE = str(ROOT / "python/compute/src")
if _COMPUTE_SOURCE not in sys.path:
    sys.path.insert(0, _COMPUTE_SOURCE)
IDS = ("P28", "P29", "P30", "P31", "P35", "P41", "I08", "I09", "I10", "I13", "I16",
       "learned_probabilistic_state", "public_circuit_choice", "public_history_choice", "stitch_growth")


def load(path):
    if path.parent.name == "checks":
        from scripts.v14_public_prefix import read_public_check
        return read_public_check(path.parent.parent, path.name)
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
    # Reconstructed residuals use tuples as dictionary keys. On the
    # cross-language wire they have the same ordered array representation
    # as the original JSON readings, including empty and nested arrays.
    if type(x) in (list, tuple):
        return b"[" + b"".join(map(wire, x)) + b"]"
    if not isinstance(x, dict):
        raise ValueError("Unsupported public computation value")
    return b"{" + b"".join(wire(k) + wire(x[k]) for k in sorted(x)) + b"}"


def digest(x):
    return hashlib.sha256(wire(x)).hexdigest()


def literal_reader(port):
    return digest({k: port[k] for k in ("family", "channel", "operand", "layout", "reader")})


def literal_prediction_cases(record):
    request = record["request"]
    if (request["premise"]["comparison"] != "distinguish_concrete_effects"
            or request.get("window") != "final" or request.get("phase") != -1):
        return None
    cases = {}
    for h in request["hypotheses"]:
        if h["scope"] not in ("bound", "replicated"):
            return None
        model = digest({name: h[name] for name in ("mechanism", "definition", "scope", "conditions")})
        ports = {}
        for port in h["ports"]:
            r, family, channel = port["reader"], port["family"], port["channel"]
            if not r["complete"] or r["expected_rows"] is not None or port["operand"] is None:
                continue
            value = h["expected"][channel]
            if family in ("translation", "selection"):
                if not isinstance(value, list) or len(value) != 2 or any(type(v) is not int for v in value):
                    continue
            elif family in ("pigment", "count", "measurement"):
                if type(value) is not int or (family != "pigment" and r["numeric"] is None):
                    continue
            else:
                continue
            reader = literal_reader(port)
            if reader in ports:
                return None
            ports[reader] = dict(family=family, channel=channel, value=value)
        if cases.setdefault(model, ports) != ports:
            return None
    return cases


def checked_literal_model_evaluation(record):
    """Count each frozen hypothesis once, independently of the compiled indicator."""
    request = record["request"]
    cases = literal_prediction_cases(record)
    if not cases or len(cases) < 2:
        return None
    census = sorted(cases)
    width = (len(census) - 1).bit_length()
    literals = []
    for reader in sorted(set.intersection(*(set(cases[m]) for m in census))):
        predictions = [cases[m][reader] for m in census]
        values = {digest(p["value"]): p for p in predictions}
        if len(values) > 1:
            for code in sorted(values):
                literals.append(dict(bit=width+len(literals), reader=reader, **values[code]))
    if not literals:
        return None

    def selector(ordinal):
        return [[i, bool(ordinal & (1 << (width-i-1)))] for i in range(width)]

    def count(total, joint):
        q = Fraction(joint, total) if total else None
        return dict(total=[str(total), "1"], joint=[str(joint), "1"],
                    conditional=None if q is None else [str(q.numerator), str(q.denominator)])

    rows, measures, scores = [], [], []
    for i, model in enumerate(census):
        tests = [[p["bit"], cases[model][p["reader"]]["value"] == p["value"]] for p in literals]
        rows.append(dict(op="cube", literals=selector(i)+tests))
    for literal in literals:
        bit = literal["bit"]
        positive = sum(row["literals"][bit][1] for row in rows)
        reference = int(rows[0]["literals"][bit][1])
        negative = len(census) - positive
        measures.append(dict(bit=bit, negative=count(negative, 1-reference), positive=count(positive, reference)))
        scores.append(negative if reference else positive)
    best = max(range(len(scores)), key=scores.__getitem__)
    target = dict(op="cube", literals=selector(0))
    formula = dict(op="or", args=rows)
    layout = dict(order=list(range(width+len(literals))), style="balanced")
    domain = dict(kind="bound_effect_literal_count", before_ref=record["before_ref"], context=record["context"],
                  history=request["premise"].get("history"), census=census, reference=census[0])
    return dict(domain=domain, layout=layout, formula=digest(formula), target=digest(target),
                compile_inputs=[digest(dict(layout=layout, formula=expr)) for expr in (formula,target)],
                semantics="one_per_frozen_model",
                literals=literals, values=dict(semiring="natural_count", unconditional=count(len(census),1),
                                               literals=measures),
                bit=literals[best]["bit"], separation=scores[best])


def close(x, y):
    return x is not None and y is not None and math.isclose(x, y, rel_tol=2e-5, abs_tol=2e-6)


class ReceiptLedger(dict):
    """Keep the archived input protocol alongside immutable public events."""
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.bounded = temporal_input_protocol(session)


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

    session = public / "learning/session.json"
    ledger = ReceiptLedger(load(session) if session.is_file() else {})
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


def clicked_component(frame,a):
    if a["id"]!=6:
        return None
    x,y=a["x"],a["y"]
    if not (0<=y<len(frame) and 0<=x<len(frame[0])):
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
    return [(i,j,pigment) for i,j in sorted(filled)],(left,top),unit


def clicked_role(frame,a):
    component=clicked_component(frame,a)
    if component is None:
        return None
    cells,(left,top),unit=component
    x,y=a["x"],a["y"]
    divisor=math.gcd(unit,x-left,y-top)
    return canonical([6,[[i-left,j-top,pigment] for i,j,pigment in cells], [[(x-left)//divisor,(y-top)//divisor],unit//divisor]])


def frozen_claims(decision):
    return [claim for entry in decision.get("effect_declarations",[]) for claim in entry.get("claims",[entry])]


def class_cells(public, ledger, eid):
    e = ledger[eid][0]
    name = e["command_ref"] + ".json"
    dpath = public / "decisions" / name
    cpath = public / "checks" / name
    decision = read_public_decision(public, name) if dpath.is_file() else {}
    check = load(cpath) if cpath.is_file() else {}
    claims = frozen_claims(decision)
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


def public_phase_contract(schema):
    before,receipt=[i for i,v in enumerate(schema) if v["phase"]=="before"],[i for i,v in enumerate(schema) if v["phase"]=="receipt"]
    insist(receipt and before+receipt==list(range(len(schema))),"Invalid public probability variable partition")
    return {"version":"public-before-joint-receipt/v1","missing":"marginalize-unobserved",
            "before":before,"receipt":receipt}


def posterior_identity(job, artifact, post):
    phase=public_phase_contract(job["schema"])
    policy=job["fitting"]["posterior"]
    payload={"artifact":artifact,"samples":job["samples"],"contract":phase,"schema_sha256":job["schema_digest"],
             "prior":{k:policy[k] for k in ("prior","prior_scale")},"format":"conditional-pc-hmc/v2"}
    target=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    events=[r["event"] for r in job["samples"]]
    observed=[r["event"] for r in job["samples"] if any(r["values"][i] is not None for i in phase["receipt"])]
    insist(job["posterior_contract"]==phase==post["contract"] and post["format"]==payload["format"]
           and post["schema_sha256"]==job["schema_digest"] and post["target"]==target
           and post["sample_events"]==events and post["observed_events"]==observed
           and post["policy"]==policy and post["threads"]==job["fitting"]["backend"]["threads"],
           "Posterior did not preserve the real joint before/receipt target")
    return target


def checked_output_revision(public, ledger, blob, job, values):
    revision = job.get("output_revision")
    if revision is None:
        return None
    eid = revision["event"]
    event, _ = ledger[eid]
    decision, check, _, post = values(eid)
    frozen = decision["circuit_prediction"]
    feedback = blob(revision["source"])
    basis = blob(frozen["model_ref"])
    source = basis["job"]
    claimed = load(public/"learning/circuit-obligations"/(eid+".json"))
    insist(eid in job["construction_events"] and eid not in source["construction_events"]
           and ledger[source["snapshot"]][0]["sequence"] < event["sequence"]
           and frozen["digest"]==digest({k:v for k,v in frozen.items() if k!="digest"})
           and (frozen["before_ref"],frozen["command"],frozen["action"])==
               (event["before_ref"],event["command_ref"],event["action"])
           and (revision["forecast"],revision["model_ref"],revision["scope"],revision["stratum"],revision["action"])==
               (frozen["digest"],frozen["model_ref"],frozen["scope"],frozen["stratum"],event["action"])
           and frozen["provenance"]=="live_decision" and feedback==check["circuit_prediction_feedback"]
           and (feedback["event"],feedback["prediction"],feedback["model_ref"],feedback["mass_status"])==
               (eid,frozen["digest"],frozen["model_ref"],"structural_zero")
           and feedback["qualification"]=="frozen_forecast_on_confirmed_intervention" and feedback["structure_growth"],
           "Directed construction detached its original confirmed forecast")
    insist(revision.get("effect_withdrawal")==claimed.get("effect_withdrawal")==feedback.get("effect_withdrawal"),
           "Directed construction changed the original effect withdrawal")
    targets = frozen["targets"]
    actual = [raw_class(ledger,eid) if t["kind"]=="response" else post.get(t["id"]) for t in targets]
    coordinates = [i for i, value in enumerate(actual) if value is not None]
    insist(actual == feedback["actual"] and coordinates
           and all(actual[i] in targets[i]["domain"] for i in coordinates)
           and targets == [source["schema"][i-1] for i in source["targets"]],
           "Directed construction changed the observed relation or source carrier")
    sizes = [len(t["domain"]) for t in targets]
    domain = list(itertools.product(*(range(size) for size in sizes)))
    trees = {s["identity"]:s["tree"] for s in source["structures"]}
    members = [m for m in frozen["members"] if m["weight_status"] != "excluded"]
    insist(members and all(m["weight_status"]=="supported" and isinstance(m["weight"], (int,float))
                          and m["weight"]>=0 for m in members) and close(sum(m["weight"] for m in members),1.),
           "Directed construction replaced an unknown model weight with zero")
    supported = set()
    for m in members:
        if m["weight"] == 0:
            continue
        tree = trees[m["id"]]
        assignment = frozen["conditions"] + [None]*(len(source["schema"])-len(frozen["conditions"]))
        support = []
        for row in domain:
            for i, value in zip(source["targets"], row, strict=True):
                assignment[i-1] = value
            support.append(admitted(tree, assignment))
        insist(m["forecast"]["status"]=="supported" and any(support) and support==m["forecast"]["structural_support"],
               "Directed output conflict does not follow the frozen structural support")
        supported.update(tuple(t["domain"][x] for t,x in zip(targets,row,strict=True))
                         for row, ok in zip(domain,support,strict=True) if ok)

    def allows(row, coordinates):
        return all(row[i]==actual[i] for i in coordinates)

    insist(supported and not any(allows(row,coordinates) for row in supported),
           "Directed construction treated an allowed or unavailable response as an exact conflict")
    position = next((i for i in coordinates if (targets[i]["kind"],targets[i]["id"],targets[i]["domain"])
                     ==("response","public-action-response",[0,1,2,3])),None)
    fibre, layer = None, None
    if position is not None:
        fibre = [0,1] if actual[position] in (0,1) else [2,3]
        other = [i for i in coordinates if i!=position]
        public_rows = {row for row in supported if row[position] in fibre}
        effect_rows = {row for row in supported if allows(row,other)}
        if not public_rows:
            layer, selected = "public_outcome", [position]
        elif not effect_rows:
            layer, selected = "effect_outputs", other
        elif not public_rows & effect_rows:
            layer, selected = "common_refinement", sorted([position, *other])
    if layer is None:
        selected = []
        for i in sorted(coordinates,key=lambda i:(targets[i]["kind"]!="response",i)):
            selected.append(i)
            if not any(allows(row,selected) for row in supported):
                break
    positions = [i+1 for i in selected]
    rejected = dict(layer=layer,positions=positions) if layer else None
    contract = frozen.get("mapped_conflict_contract")
    if contract in (1,2,3):
        insist(feedback["layered_mass"].get("mapped_conflict_contract")==contract,
               "A structural repair changed its frozen projection contract")
        if "query_views" in frozen:
            insist(frozen["query_views"]==frozen_effect_query_views(frozen,decision),
                   "A scoped structural repair used an output query absent from the original decision")
        unread=checked_control_output_reads(frozen,decision,check,feedback,actual,eid,
            readable=not output_reads_need_window(frozen) or control_output_readable(ledger,event))
        mapped = mapped_repair_scope(frozen,actual,supported,selected,unread=unread)
        if mapped is not None:
            rejected = mapped
            positions = mapped["positions"]
            selected = [i-1 for i in positions]
    projection = [targets[i] for i in selected]
    insist(claimed==dict(event=eid,source=revision["source"],scope=frozen["scope"],stratum=frozen["stratum"],
                         action=event["action"],targets=targets,conflict_projection=projection,rejected=rejected,
                         reason="all_declared_members_refuted_in_this_design",next="expand_structure_and_discriminate")
           and revision["obligation"]==digest(claimed) and revision["positions"]==positions
           and revision["rejected"]==rejected and revision["targets"]==projection
           and revision["request"]==digest(dict(source=revision["source"],schema=job["schema_digest"])),
           "Directed circuit chose a different output than the original scoped counterexample")
    sample = next(row["values"] for row in job["samples"] if row["event"]==eid)
    cells = []
    tuples = rejected.get("allowed_tuples") if rejected else None
    new_domains = []
    for index,i in enumerate(selected):
        t = targets[i]
        (j,) = (j for j,v in enumerate(job["schema"]) if
                all(v[k]==t[k] for k in ("id","kind","phase")))
        d = job["schema"][j]["domain"]
        if tuples is not None:
            allowed = {row[index] for row in tuples}
            values_here = [v for v in targets[i]["domain"] if v in allowed]
        elif rejected and rejected["layer"] == "mapped_output":
            values_here = rejected["allowed_values"][index]
        else:
            values_here = fibre if i==position and layer in ("public_outcome","common_refinement") else [actual[i]]
        observed = None if actual[i] is None else d.index(actual[i])
        insist(sample[j]==observed,"Directed circuit did not train on the original response")
        new_domains.append(d)
        cells.append(dict(index=j+1,values=[d.index(value) for value in values_here]))
    full = [dict(kind="category",variable=i) for i in range(len(job["schema"]))]
    focused = full.copy()

    def combine(kind, children):
        return children[0] if len(children)==1 else dict(kind=kind,children=children)

    joint_rows = None
    if tuples is None:
        for cell in cells:
            j = cell["index"]-1
            focused[j] = combine("sum",[dict(kind="indicator",variable=j,value=k) for k in cell["values"]])
        focused = combine("product",focused)
    else:
        joint_rows = [[d.index(value) for d,value in zip(new_domains,row,strict=True)] for row in tuples]
        positions_in_job = [cell["index"]-1 for cell in cells]
        shared = [leaf for i,leaf in enumerate(full) if i not in positions_in_job]
        terms = [combine("product",[dict(kind="indicator",variable=j,value=v)
                  for j,v in zip(positions_in_job,row,strict=True)]) for row in joint_rows]
        focused = combine("product",[*shared,combine("sum",terms)])
    expected = dict(kind="sum",children=[combine("product",full),focused])
    insist(revision["cells"]==cells and job["targets"]==sorted({len(full),*(c["index"] for c in cells)})
           and revision.get("allowed_tuples")==joint_rows
           and revision["member"]==digest(expected) and any(s["identity"]==revision["member"] and s["tree"]==expected
                                                          for s in job["structures"]),
           "Directed circuit did not evaluate the entire rejected output relation")
    return dict(event=eid,member=revision["member"],positions=positions,layer=rejected["layer"] if rejected else None)


def measured_output_dependence(rows, columns, dimensions):
    complete = [(r["event"], tuple(r["values"][i-1] for i in columns)) for r in rows]
    complete = [(event, row) for event, row in complete if None not in row]
    counts = Counter(row for _, row in complete)
    margins = [Counter(row[i] for _, row in complete) for i in range(len(columns))]
    if any(len(m) <= 1 for m in margins):
        return None
    n = len(complete)
    log_gain = math.fsum(count * (math.log(count/n) -
                        math.fsum(math.log(m[v]/n) for m, v in zip(margins, values, strict=True)))
                        for values, count in counts.items())
    sizes = [dimensions[i-1] for i in columns]
    extra_parameters = math.prod(sizes) - 1 - sum(size-1 for size in sizes)
    try:
        penalty = float(extra_parameters) * math.log(n)/2
    except OverflowError:
        penalty = math.inf
    outcomes = [dict(values=list(values), count=counts[values]) for values in sorted(counts)]
    return dict(columns=list(columns), events=[e for e, _ in complete], outcomes=outcomes,
                log_gain=max(0., log_gain), penalty=penalty)


def selected_output_dependence(job, ledger):
    schema = job["schema"]
    effects = [i for i, v in enumerate(schema, 1) if v["kind"] == "effect" and len(v["domain"]) > 1]
    if len(effects) < 2:
        return None
    dimensions = [len(v["domain"]) for v in schema]
    before = public_phase_contract(schema)["before"]
    strata = defaultdict(list)
    for row in job["samples"]:
        event = ledger[row["event"]][0]
        prior = ledger[event["before_ref"]][1]
        key = (response_context(prior), tuple(action_key(event["action"])), tuple(row["values"][i] for i in before))
        strata[key].append(row)
    best_key, best = None, None
    for (context, action, conditions), rows in strata.items():
        varied = [i for i in effects if len({r["values"][i-1] for r in rows if r["values"][i-1] is not None}) > 1]
        if len(varied) < 2:
            continue
        masks = {tuple(i for i in varied if r["values"][i-1] is not None) for r in rows}
        measured, reduced = {}, set()

        def rank(columns):
            if columns not in measured:
                measured[columns] = measured_output_dependence(rows, columns, dimensions)
            fit = measured[columns]
            return (math.inf if fit is None else -round(fit["log_gain"]-fit["penalty"], 9),
                    math.prod(dimensions[i-1] for i in columns), columns)

        for columns in masks:
            while len(columns) >= 2 and columns not in reduced:
                reduced.add(columns)
                rank(columns)
                if len(columns) == 2:
                    break
                columns = min((columns[:j]+columns[j+1:] for j in range(len(columns))), key=rank)
        for columns, fit in measured.items():
            if fit is None or fit["log_gain"]-fit["penalty"] <= math.sqrt(math.ulp(1.)):
                continue
            key = (*rank(columns), digest([context, list(action), list(conditions)]))
            if best_key is None or key < best_key:
                best_key, best = key, dict(fit, context=context, action=list(action), conditions=list(conditions))
    return best


def checked_output_selection(job, ledger):
    contract = job.get("output_selection_contract")
    if contract is None:
        return None
    insist(contract == 1, "Unknown observed output selection contract")
    evidence = job.get("output_dependence")
    if job.get("output_revision") is not None:
        insist(evidence is None, "Ordinary target selection replaced a required output revision")
        return None
    expected = selected_output_dependence(job, ledger)
    schema = job["schema"]
    if expected is None:
        effects = [i for i, v in enumerate(schema, 1) if v["kind"] == "effect" and len(v["domain"]) > 1]
        targets = [effects[(int(job["cursor"])//job["fitting"]["work"]) % len(effects)]] if effects else []
        insist(evidence is None and job["targets"] == [*targets, len(schema)],
               "Ordinary fitting selected an output without measured dependence")
        return None
    insist(evidence is not None and evidence.keys() == expected.keys() | {"member"} and all(
        (close(evidence[k], v) if k in ("log_gain", "penalty") else evidence[k] == v)
        for k, v in expected.items()), "Frozen joint output changed its measured source population or evidence")
    columns, conditions = expected["columns"], expected["conditions"]
    full = [dict(kind="category", variable=i) for i in range(len(schema))]
    indicator = lambda i, v: dict(kind="indicator", variable=i, value=v)
    shared = [indicator(i, conditions[i]) if i < len(conditions) and conditions[i] is not None else leaf
              for i, leaf in enumerate(full) if i+1 not in columns]
    tuples = [dict(kind="product", children=[indicator(i-1, v) for i, v in zip(columns, o["values"], strict=True)])
              for o in expected["outcomes"]]
    tree = dict(kind="sum", children=[dict(kind="product", children=full),
                dict(kind="product", children=[*shared, dict(kind="sum", children=tuples)])])
    insist(job["targets"] == [*columns, len(schema)] and evidence["member"] == digest(tree)
           and any(s["identity"] == evidence["member"] and s["tree"] == tree for s in job["structures"]),
           "Ordinary fit did not use its measured joint output relation")
    return evidence


def temporal_refs(ledger, before, width=None):
    """Read only confirmed ordinary actions in a continuous causal suffix."""
    refs = []
    while before and (width is None or len(refs)<width):
        event, raw = ledger[before]
        prev = event["before_ref"]
        if not prev or not 1<=event["action"]["id"]<=6:
            break
        prior, source = ledger[prev]
        insist(event["sequence"]==prior["sequence"]+1, "Non-adjacent circuit history")
        if not continuous_history(event, source, raw):
            break
        refs.append(before)
        before = prev
    return refs[::-1]


def circuit_history_input(ledger, job, before, action, field):
    if field["kind"]=="last_action":
        insist(field["domain"]==list(range(1,7)) and field["id"]=="previous-public-action",
               "Frozen last_action domain includes a boundary")
        refs=temporal_refs(ledger,before,1) if 1<=action["id"]<=6 else []
        return ledger[refs[0]][0]["action"]["id"] if refs else None
    ctx=response_context(ledger[before][1])
    scope=next((v for v in job["history_definitions"] if v["context"]==ctx),None)
    if not scope or not 1<=action["id"]<=6:
        return None
    definition=canonical(["public_pre_action_suffix",ctx,scope["width"],scope["receipts"]])
    if definition!=field["id"]:
        return None
    suffix=history_suffix(ledger,before,scope,bounded=True)
    return digest(suffix) if suffix else None


def check_circuit_history(ledger, job, design):
    if not temporal_input_protocol(job):
        return
    fields=(v for v in job["schema"] if v["phase"]=="before")
    for field, stored in zip(fields,design["conditions"],strict=True):
        if field["kind"] in ("last_action","public_history"):
            value=circuit_history_input(ledger,job,design["before_ref"],design["action"],field)
            index=field["domain"].index(value) if value in field["domain"] else None
            insist(index==stored and type(index) is type(stored), "Circuit design crossed a history boundary")


def training(public, ledger, blob, report, values):
    job = report["job"]
    bounded=temporal_input_protocol(getattr(ledger,"session",job),job)
    ids = [r["event"] for r in job["samples"]]
    unknowns, multiple = set(), False
    insist(report["id"] == digest(job) and job["schema_digest"] == digest(job["schema"])
           and len(ids) == len(set(ids)) and set(ids) <= set(job["construction_events"]),
           "Frozen circuit input is inconsistent")
    if job.get("format")=="frozen-response-fit/v4":
        phase=public_phase_contract(job["schema"])
        insist(job["posterior_contract"]==phase and all(i-1 in phase["receipt"] for i in job["targets"]),
               "Frozen posterior target is outside the published receipt phase")
    cutoff = ledger[job["snapshot"]][0]["sequence"]
    insist(all(ledger[e][0]["sequence"] <= cutoff for e in job["construction_events"]), "Training saw a future event")
    if job.get("output_selection_contract") == 1:
        active_events = [e for e in job["construction_events"]
                         if ledger[ledger[e][0]["before_ref"]][1]["levels_completed"] == job["level"]]
        insist(ids == active_events, "Output selection changed its active training population")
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
            if bounded and k in ("last_action","public_history"):
                observed=circuit_history_input(ledger,job,e["before_ref"],a,v)
            elif k=="role":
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
            insist(idx == stored and (not bounded or type(idx) is type(stored)), f"Frozen {k} cell differs at {eid}")
    revision=checked_output_revision(public,ledger,blob,job,values)
    dependence=checked_output_selection(job,ledger)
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
            "variables":[v["kind"] for v in job["schema"]], "output_revision":revision, "output_dependence":dependence}


def log_sum(values):
    xs=[v for v in values if v!=-math.inf]
    if not xs:
        return -math.inf
    high=max(xs)
    return high+math.log(sum(math.exp(v-high) for v in xs))


def information(weights, rows):
    logs=[log_sum(math.log(w)+math.log(r[k]) for w,r in zip(weights,rows,strict=True) if w and r[k])
          for k in range(len(rows[0]))]
    return sum(w*p*(math.log(p)-logs[k]) for w,r in zip(weights,rows,strict=True) if w for k,p in enumerate(r) if p)


def admitted(node, assignment):
    kind=node["kind"]
    if kind in ("one","category"):
        return True
    if kind=="indicator":
        value=assignment[node["variable"]]
        return value is None or value==node["value"]
    if kind=="shared":
        return admitted(node["child"],assignment)
    if kind in ("sum","product"):
        return (any if kind=="sum" else all)(admitted(child,assignment) for child in node["children"])
    raise ValueError("Unrecognized circuit expression")


def scalar_chain_error(samples, policy):
    size=len(samples[0])//2
    if size<2:
        return None,"unqualified"
    halves=[half for row in samples for half in (row[:size],row[-size:])]
    means=[statistics.mean(row) for row in halves]
    residuals=[[x-m for x in row] for row,m in zip(halves,means,strict=True)]
    within=statistics.mean(statistics.variance(row) for row in halves)
    between=size*statistics.variance(means)
    if not within and between:
        return None,"unqualified"
    pooled=((size-1)*within+between)/size
    ratio=max(1.,math.sqrt(pooled/within)) if within else 1.
    autocorrelation=[1.]
    for lag in range(1,size):
        lag_covariance=math.fsum(a*b for row in residuals for a,b in zip(row,row[lag:]))/(size*len(halves))
        autocorrelation.append(1-(within-lag_covariance)/pooled if pooled else 0.)
    positive=0.
    last=math.inf
    for a,b in zip(autocorrelation[::2],autocorrelation[1::2]):
        last=min(last,a+b)
        if last<=0:
            break
        positive+=last
    ess=len(halves)*size/max(1.,2*positive-1)
    error=math.sqrt(pooled/ess)
    status="qualified" if ratio<=policy["max_rhat"] and ess>=policy["min_ess"] else "unqualified"
    return error,status


def coordinate_fibres(shape, positions):
    fibres = [[] for _ in range(math.prod(shape[i] for i in positions))]
    for i, row in enumerate(itertools.product(*(range(d) for d in shape))):
        group = 0
        for pos in positions:
            group = group * shape[pos] + row[pos]
        fibres[group].append(i)
    return fibres


def assignment_inputs(torch, model, artifact, rows):
    # All inputs are concrete. Freeze the structural support once per
    # assignment, independently of every numeric draw and later answer.
    inputs = torch.tensor([[row[i] for i in model.active] for row in rows], dtype=torch.long)
    possible = torch.tensor([admitted(artifact["structure"], row) for row in rows], dtype=torch.bool)
    return inputs, possible


def checked_mass(torch, net, inputs, possible):
    lp = net(inputs).reshape(-1).double()
    insist((lp[~possible] < math.log(1e-12)).all().item(),
           "Impossible indicator assignment has non-negligible native mass")
    insist(torch.isfinite(lp[possible]).all().item(),
           "Structurally admissible assignment lacks a finite native log mass")
    return lp.masked_fill(~possible, -math.inf)


def assignment_plan(torch, model, artifact, evidence, targets, fixed, full):
    """Index a finite domain shared across draws, before numeric work."""
    dims = artifact["dimensions"]
    domain = [range(d) if full or v is None else (v,) for d, v in zip(dims, fixed, strict=True)]
    length = math.prod(map(len, domain))
    if (model.compiled is None or length < 256 or length*len(dims) > 2097152
            or not targets or len(set(targets)) != len(targets) or any(evidence[i] is not None for i in targets)):
        return None
    batches, bases = [], []
    fibres = [[] for _ in range(math.prod(dims[i] for i in targets))]
    index = 0
    for block in itertools.batched(itertools.product(*domain), 16384):
        batches.append(assignment_inputs(torch, model, artifact, block))
        for row in block:
            if not full or all(v is None or row[i] == v for i, v in enumerate(fixed)):
                bases.append(index)
                if all(v is None or row[i] == v for i, v in enumerate(evidence)):
                    cell = 0
                    for i in targets:
                        cell = cell*dims[i]+row[i]
                    fibres[cell].append(index)
            index += 1
    insist(index == length and len({len(f) for f in fibres}) == 1, "Incomplete assignment fibres")
    position = torch.tensor(fibres, dtype=torch.long)
    support = torch.cat([s for _, s in batches])[position].any(dim=1).tolist()
    return batches, torch.tensor(bases, dtype=torch.long), position, support


def assignment_sums(torch, net, plan, full):
    batches, bases, position, _ = plan
    masses = torch.cat([checked_mass(torch, net, x, mask) for x, mask in batches])
    if full:
        insist(close(masses.exp().sum().item(), 1.0), "Complete circuit assignments do not normalize")
    cells = torch.logsumexp(masses[position], dim=1).tolist()
    return cells, torch.logsumexp(masses[bases], dim=0).item()


def factor_large_domain(dims, fixed, full):
    cardinality = math.prod(d for d, v in zip(dims, fixed, strict=True) if full or v is None)
    return cardinality > 16384 or cardinality * len(dims) > 2097152


def enumerated(artifact, chain, evidence, targets, random_columns, *, verify_full_mass=False, quotient=None,
               alternative_quotients=(), coordinate_projections=(), query_fibres=(), event_cells=None,
               repeat_prediction=False, qualify_queries=False):
    """Sum all complete assignments, factoring large domains outside the model API."""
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
    log_means, log_weights = [], []
    supported=[False]*math.prod(shape)
    factored = plan = None
    if model.compiled is not None and factor_large_domain(dims, fixed, verify_full_mass):
        from tests.bench.v14_circuit_sums import finite_sums
        supported, factored = finite_sums(torch, model, chain, draws, evidence, targets, fixed, admitted)
    else:
        params = dict(model.compiled.named_parameters()) if model.compiled is not None else {}
        plan = assignment_plan(torch, model, artifact, evidence, targets, fixed, verify_full_mass) if len(draws) > 1 else None
        if plan is not None:
            supported = plan[-1]
    for index_draw, draw in enumerate(draws):
        with torch.no_grad():
            if factored is None and draw is not None:
                at = 0
                for item in chain["layout"]:
                    dest = params[item["parameter"]]
                    insist(list(dest.shape) == item["shape"] and item["reference"] == dest.shape[-1]-1, "HMC layout differs")
                    size = dest[..., :-1].numel()
                    dest[..., :-1].copy_(torch.tensor(draw[at:at+size], dtype=torch.float64).reshape(dest[..., :-1].shape))
                    dest[..., -1] = 0
                    at += size
                insist(at == len(draw), "A shared parameter was counted twice")
            if factored is not None:
                cells, base = factored[index_draw]
            elif plan is not None:
                cells, base = assignment_sums(torch, model.compiled, plan, verify_full_mass)
            else:
                cells, base, all_mass = [-math.inf]*len(supported), -math.inf, 0.0
                domain = itertools.product(*(range(d) if verify_full_mass or v is None else (v,) for d, v in zip(dims, fixed, strict=True)))
                for batch in itertools.batched(domain, 256):
                    mass = model.log_mass([list(row) for row in batch]).double().tolist()
                    for row, lp in zip(batch, mass, strict=True):
                        if not admitted(artifact["structure"],row):
                            # The stored point-mass indicator is exact. Native log
                            # backends can give its zero the floating-point floor.
                            insist(lp<math.log(1e-12),"Impossible indicator assignment has non-negligible native mass")
                            continue
                        insist(math.isfinite(lp),"Structurally admissible assignment lacks a finite native log mass")
                        if verify_full_mass:
                            all_mass+=math.exp(lp)
                        if verify_full_mass and any(v is not None and row[i]!=v for i,v in enumerate(fixed)):
                            continue
                        base = log_sum((base,lp))
                        if all(v is None or row[i] == v for i, v in enumerate(evidence)):
                            index = 0
                            for i in targets:
                                index = index*dims[i] + row[i]
                            supported[index]=True
                            cells[index]=log_sum((cells[index],lp))
                if verify_full_mass:
                    insist(close(all_mass,1.0),"Complete circuit assignments do not normalize")
        total=log_sum(cells)
        if total==-math.inf or base==-math.inf:
            return None
        log_weights.append(total-base)
        log_means.append([v-total for v in cells])
    norm=log_sum(log_weights)
    logs=[log_sum(w+row[i] for w,row in zip(log_weights,log_means,strict=True))-norm for i in range(len(supported))]
    weights=[math.exp(w-norm) for w in log_weights]
    def integrate(fibres, qualify=False):
        projected = [math.exp(log_sum(logs[i] for i in f)) for f in fibres]
        distributions = [[math.exp(log_sum(row[i] for i in f)) for f in fibres] for row in log_means]
        info = information(weights, distributions)
        if not qualify:
            return projected, info
        if draws[0] is None:
            return projected, info, True
        boundaries=list(itertools.accumulate((len(c["draws"]) for c in chain["chains"]),initial=0))
        for mass, cells in zip(projected, zip(*distributions,strict=True),strict=True):
            if max(cells)-min(cells)<=1e-14:
                continue
            centered=[len(draws)*w*(p-mass) for w,p in zip(weights,cells,strict=True)]
            error,status=scalar_chain_error([centered[a:b] for a,b in itertools.pairwise(boundaries)],chain["policy"])
            if status!="qualified" or error>chain["policy"]["max_probability_mcse"]:
                return projected, info, False
        return projected, info, True

    def project(mapping):
        position, classes = mapping
        fibres = [[i for i, outcome in enumerate(itertools.product(*(range(d) for d in shape)))
                   if classes[outcome[position]] == k] for k in range(max(classes) + 1)]
        return integrate(fibres)
    projected = ((project(quotient), {q:project(q) for q in alternative_quotients}) if alternative_quotients else
                 None if quotient is None else project(quotient))
    result=([math.exp(v) for v in logs],information(weights,[[math.exp(v) for v in row] for row in log_means]),
            norm-math.log(len(weights)),logs,supported,projected)
    if coordinate_projections:
        result=(*result,{key:integrate(coordinate_fibres(shape,key)) for key in coordinate_projections})
    if query_fibres:
        result=(*result,{groups:integrate(groups,qualify_queries) for groups in query_fibres})
    if event_cells is None:
        return result
    event_logs=[log_sum(draw[i] for i in event_cells) for draw in log_means]
    if not all(math.isfinite(v) for v in event_logs):
        return (*result,None,None) if repeat_prediction else (*result,None)
    expected=math.fsum(w*l for w,l in zip(weights,event_logs,strict=True))
    integrated=log_sum(logs[i] for i in event_cells)
    if draws[0] is None:
        update=(expected,0.,0,0.,"exact")
        return (*result,update,(log_means[0],0,None,True)) if repeat_prediction else (*result,update)
    influence=[len(draws)*(math.exp(l+z-norm-integrated)-w*(1+l-expected))
               for w,l,z in zip(weights,event_logs,log_weights,strict=True)]
    boundaries=list(itertools.accumulate((len(c["draws"]) for c in chain["chains"]),initial=0))
    def assess(values):
        return scalar_chain_error([values[a:b] for a,b in itertools.pairwise(boundaries)],chain["policy"])
    error,status=assess(influence)
    update=(expected,max(0.0,integrated-expected),len(draws),error,status)
    if not repeat_prediction:
        return (*result,update)

    updated=[l+z-norm-integrated for l,z in zip(event_logs,log_weights,strict=True)]
    draw_ess=1.0 / math.fsum(math.exp(2*w) for w in updated)
    predicted=[log_sum(w+row[i] for w,row in zip(updated,log_means,strict=True)) for i in range(len(supported))]
    checks = [assess([len(draws)*math.exp(w)*(math.exp(row[i])-math.exp(q))
                     for w,row in zip(updated,log_means,strict=True)]) for i,q in enumerate(predicted)]
    qualifies = draw_ess >= chain["policy"]["min_ess"] and all(
        s == "qualified" and e <= chain["policy"]["max_probability_mcse"] for e,s in checks)
    return (*result,update,(predicted,len(draws),draw_ess,qualifies))


def checked_projected_information(prediction, loss, weights, projections):
    probabilities = [v[0] for v in projections]
    structural = information(weights, probabilities)
    insist(loss["unit"] == "nats" and loss["target"] == "structure_and_finite_posterior_draws"
           and loss["domain"] == [len(t["domain"]) for t in prediction["targets"]]
           and close(loss["structure_retained"], structural)
           and close(loss["structure_lost"], max(0., prediction["structure_information"] - structural)),
           "Quotient changed the frozen structure-information comparison")
    fitted = [m for m in prediction["members"] if m["weight_status"] == "supported"]
    key, code = ("quotient",loss["quotient"]) if "quotient" in loss else ("positions",[i-1 for i in loss["positions"]])
    projected_parameters = [
        next((row for row in member["forecast"].get("projections", ()) if row.get(key) == code), None)
        for member in fitted
    ]
    if prediction.get("parameter_information") is None or any(
        row is None or row["status"] != "supported" for row in projected_parameters
    ):
        insist(all(loss[k] is None for k in ("parameter_retained","parameter_lost","joint_lost")),
               "Unqualified projected draws received a joint information score")
    else:
        for row, (_, expected) in zip(projected_parameters, projections, strict=True):
            insist(close(row["parameter_information"], expected),
                   "Coarse parameter information differs on the same posterior draws")
        param=sum(w*p[1] for w,p in zip(weights,projections,strict=True))
        difference=max(0.,prediction["parameter_information"]-param)
        insist(close(loss["parameter_retained"],param) and close(loss["parameter_lost"],difference)
               and close(loss["joint_lost"],loss["structure_lost"]+difference),
               "Coarse information mixed structural and parameter uncertainty")


def public_output_splits(parent):
    classes = parent["classes"]
    for cells in ([0,1], [2,3]):
        if classes[cells[0]] != classes[cells[1]]:
            continue
        labels = {}
        child = [labels.setdefault((value, i if i in cells else None), len(labels))
                 for i, value in enumerate(classes)]
        yield cells, dict(position=parent["position"],classes=child)


def checked_public_output_scope(prediction, report, prior):
    job=report["job"]
    members=[]
    for s in job["structures"]:
        identity=s["identity"]
        published=report["members"].get(identity,{})
        if published.get("status")=="conflict":
            continue
        posterior=published.get("posterior") if published.get("parameter_status")=="qualified" else None
        members.append([identity,published.get("parameters"),posterior])
    scope=digest(dict(job=report["id"],members=members))
    context=response_context(prior)
    p=prediction
    stratum=digest(dict(scope=scope,context=context,role=p["role"],conditions=[p["conditions"],p["random"]],
                        targets=job["targets"]))
    insist((p["scope"],p["context"],p["stratum"])==(scope,context,stratum),
           "Public output forecast changed its fitted or before-action scope")


def checked_public_output_lineage(p, base, values):
    candidates = [(ref,src) for ref in p["weight_events"]
                  if (src:=values(ref)[1].get("circuit_prediction_feedback")) and src.get("output_refinement")]
    if p.get("public_output_contract",1) == 1:
        return [dict(event=src["event"],forecast=src["prediction"],quotient=src["output_refinement"]["refined"]["quotient"])
                for _,src in candidates[:1]]
    command=action_key(p["action"])
    candidates=[entry for entry in candidates if entry[1]["output_refinement"].get("action")==command]
    parent, parent_event = base, None
    lineage = []
    while candidates:
        linked = [entry for entry in candidates if entry[1]["output_refinement"].get("parent_event") == parent_event]
        insist(len(linked)==1,"Output partition lost its original parent observation")
        ref,source = linked[0]
        candidates.remove(linked[0])
        change = source["output_refinement"]
        child = change["refined"]["quotient"]
        insist(source["event"]==ref and
               source["qualification"]=="frozen_forecast_on_confirmed_intervention" and
               (source["scope"],source["stratum"])==(p["scope"],p["stratum"])
               and change["coarse"]==parent and (change["values"],child) in public_output_splits(parent),
               "Output partition no longer refines its original observed class")
        parent, parent_event = child, source["event"]
        lineage.append(dict(event=parent_event,forecast=source["prediction"],quotient=child))
    return lineage


def checked_output_abstraction(p, feedback, actual, member_logs, weights, projections, values, *, include_current=False):
    loss = p["public_outcome_loss"]
    position = loss["quotient"]["position"]
    raw = actual[position]
    progressive = p.get("public_output_contract",1)==2
    shape = [len(t["domain"]) for t in p["targets"]]
    domain = list(itertools.product(*(range(size) for size in shape)))
    fitted = [m for m in p["members"] if m["weight_status"]=="supported"]
    mixture = [log_sum(math.log(w)+member_logs[m["id"]][i] for w,m in zip(weights,fitted,strict=True))
               for i in range(len(domain))]
    frozen = p.get("output_abstraction")
    lineage = checked_public_output_lineage(p,loss["quotient"],values)
    previous = lineage[-1] if lineage else None
    tests = p.get("output_refinement_tests",[])
    if previous is not None:
        parent = previous["quotient"]
        log_probs = [log_sum(lp for row,lp in zip(domain,mixture,strict=True) if parent["classes"][row[position]]==c)
                     for c in range(max(parent["classes"])+1)]
        insist(frozen and all(frozen[k]==v for k,v in previous.items())
               and (frozen.get("lineage")==lineage if progressive else "lineage" not in frozen)
               and all(y is None if x==-math.inf else close(x,y)
                       for x,y in zip(log_probs,frozen["log_probabilities"],strict=True)),
               "Ordinary circuit omitted or changed a published output distinction")
        if not progressive:
            older=values(previous["event"])[1]["circuit_prediction_feedback"]
            insist((older["scope"],older["stratum"])==(p["scope"],p["stratum"]),
                   "Ordinary circuit read a foreign output distinction")
        observed = None
        if raw is not None and p["provenance"]=="live_decision":
            result = parent["classes"][raw]
            score = log_probs[result]
            status = ("structural_zero" if score==-math.inf else
                      "numeric_underflow" if math.exp(score)==0. else "finite_posterior_estimate")
            observed = dict(source=previous["event"],result=result,log_probability=score,status=status)
        recorded = feedback.get("output_observation")
        if recorded is not None and observed is not None and observed["log_probability"]!=-math.inf:
            insist(close(recorded["log_probability"],observed["log_probability"]),
                   "Observed output used a different frozen abstraction weight")
            observed["log_probability"] = recorded["log_probability"]
        if observed is not None and observed["log_probability"]==-math.inf:
            observed["log_probability"] = None
        insist(recorded==observed,"Raw response did not settle its published output abstraction")
        if not progressive:
            insist(not tests and feedback.get("output_refinement") is None,
                   "A fixed output partition supplied another refinement")
            return dict(event=previous["event"],applied=True)
    else:
        insist(frozen is None and feedback.get("output_observation") is None,
               "An output map was used before its original confirmed observation")
        parent = loss["quotient"]

    def retained_parameter(mapping, projected):
        parameters = [next((r for r in m["forecast"].get("projections",()) if r.get("quotient")==mapping),None)
                      for m in fitted]
        if p.get("parameter_information") is None or any(r is None or r["status"]!="supported" for r in parameters):
            return None
        return sum(w*v[1] for w,v in zip(weights,projected,strict=True))

    expected = []
    parent_structure, parent_parameter = loss["structure_retained"], loss["parameter_retained"]
    if previous is not None:
        parent_rows = projections[(position,tuple(parent["classes"]))]
        parent_structure = information(weights,[r[0] for r in parent_rows])
        parent_parameter = retained_parameter(parent,parent_rows)
    for cells, spec in public_output_splits(parent):
        projected = projections[(position,tuple(spec["classes"]))]
        structural_gain = information(weights,[v[0] for v in projected])-parent_structure
        parameter = retained_parameter(spec,projected)
        param_gain = None if parent_parameter is None or parameter is None else max(0.,parameter-parent_parameter)
        target = "structure" if param_gain is None else "structure_and_finite_posterior_draws"
        gain = max(0.,structural_gain)+(param_gain or 0.)
        mass = [math.exp(log_sum(lp for row,lp in zip(domain,mixture,strict=True) if row[position]==c)) for c in cells]
        if gain<=1e-8 or not all(mass):
            continue
        expected.append(cells)
        selected = next((test for test in tests if test["values"]==cells),None)
        insist(selected and selected["coarse"]==parent and selected["refined"]["quotient"]==spec
               and (selected.get("parent_event",False)==(previous["event"] if previous else None) if progressive
                    else "parent_event" not in selected)
               and (selected.get("action")==action_key(p["action"]) if progressive else "action" not in selected)
               and all(close(x,y) for x,y in zip(selected["mass"],mass,strict=True))
               and close(selected["structure_gain"],max(0.,structural_gain))
               and selected["information_target"]==target
               and (selected["parameter_gain"] is None if param_gain is None else close(selected["parameter_gain"],param_gain))
               and close(selected["gain"],gain),
               "A qualified observable split did not preserve its finite-draw distinction")
        checked_projected_information(p,selected["refined"],weights,projected)
    insist([test["values"] for test in tests]==expected, "Frozen output refinements changed their observable carrier")
    applied = next((test for test in tests if raw in test["values"]),None) if p["provenance"]=="live_decision" else None
    insist(feedback.get("output_refinement")==applied,
           "Output refinement was published without its declared observed fibre")
    if applied is None:
        return None if previous is None else dict(event=previous["event"],applied=True)
    result = dict(event=feedback["event"],applied=False)
    if include_current:
        parent, mapping = applied["coarse"], applied["refined"]["quotient"]
        result["current"] = dict(parent=parent,mapping=mapping,observed=raw,
                                 before=parent["classes"][raw],after=mapping["classes"][raw])
        if progressive:
            result["current"]["parent_event"] = applied["parent_event"]
    if previous is not None:
        result["read_event"] = previous["event"]
    return result


def effect_projection_columns(targets, contract=1, parent=None):
    if parent is None:
        parent = tuple(i for i,t in enumerate(targets) if t["kind"]=="response")
    effects = [i for i,t in enumerate(targets) if i not in parent and t["kind"]=="effect" and len(t["domain"])>1]
    last = len(effects) if contract >= 2 else 1
    children = {added:tuple(sorted((*parent,*added))) for count in range(1,last+1)
                for added in itertools.combinations(effects,count)}
    return parent,children


def refined_effect_mapping(parent, added):
    if "positions" in parent and "positions" in added:
        return dict(positions=sorted(set(parent["positions"]) | set(added["positions"])))
    return dict(parts=[parent,added])


def effect_view_identity(view):
    identity={k:view.get(k) for k in ("mapping","version","definitions")}
    if view.get("control") is not None:
        identity["control"]={k:v for k,v in view["control"].items() if k!="question"}
    return digest(identity)


def joint_effect_query_binding(parts, *, record_sources=False):
    sources = [effect_view_identity(b) for b in parts]
    definitions = sorted({tuple(d) for b in parts for d in b["definitions"]}, key=lambda d: (d[0], d[1] or ""))
    binding = dict(mapping=dict(parts=[b["mapping"] for b in parts]), version=digest(dict(parts=sources)),
                   queries=sorted({q for b in parts for q in b["queries"]}), definitions=[list(d) for d in definitions])
    if record_sources:
        binding["sources"] = sources
    return binding


def joint_effect_query_bindings(bindings):
    atoms = [b for b in bindings if "control" not in b and len(b["mapping"].get("matches", ())) == 1]
    joint = []
    for left, right in itertools.combinations(atoms, 2):
        if left["version"] == right["version"]:
            continue
        if left["mapping"]["matches"][0]["position"] == right["mapping"]["matches"][0]["position"]:
            continue
        joint.append(joint_effect_query_binding([left, right]))
    return joint


def higher_order_effect_bindings(bindings, targets):
    ports = defaultdict(dict)
    for binding in bindings:
        matches = binding["mapping"].get("matches", ())
        if "control" not in binding and len(matches) == 1:
            atom, = matches
            ports[atom["position"]].setdefault(atom["value"], binding)
    representatives = {}
    for position, atoms in ports.items():
        values = sorted(atoms)
        if len(values) == len(targets[position-1]["domain"]):
            values.pop()
        representatives[position] = [atoms[v] for v in values]
    return [joint_effect_query_binding([part for i in group for part in representatives[i]], record_sources=True)
            for size in range(3, len(ports)+1) for group in itertools.combinations(sorted(ports), size)]


def rebind_effect_view(available, view):
    identity = effect_view_identity(view)
    current = available.get(identity)
    if current is None and view.get("sources") and all(id in available for id in view["sources"]):
        candidate = joint_effect_query_binding([available[id] for id in view["sources"]], record_sources=True)
        if effect_view_identity(candidate) == identity:
            current = candidate
    return current


def effect_binding_readable(binding, confirmed):
    return not binding or not (binding.get("control") or binding.get("sources")) or effect_view_identity(binding) in confirmed


def effect_evidence_scope(p):
    return digest({k:p[k] for k in ("schema_digest","context","action","role","conditions","random","targets")})


def effect_variable(variable):
    return variable["phase"], variable["kind"], variable["id"]


def effect_input_scope(p, job):
    phase = job.get("posterior_contract")
    if phase is None:
        return None
    variables = []
    for j, cell in zip(phase["before"], p["conditions"], strict=True):
        v = job["schema"][j]
        variables.append(dict(variable=list(effect_variable(v)), domain=sorted(v["domain"], key=wire),
                              value=None if cell is None else v["domain"][cell], random=j in p["random"]))
    variables.sort(key=lambda v: v["variable"])
    return digest(dict(format="effect-input/v1", context=p["context"], action=p["action"], role=p["role"], variables=variables))


def align_effect_targets(original, targets):
    indices = {effect_variable(v): i for i, v in enumerate(targets, 1)}
    columns = []
    for old in original:
        index = indices.get(effect_variable(old))
        if index is None:
            columns.append(None)
            continue
        codes = {wire(v): i for i, v in enumerate(targets[index-1]["domain"])}
        order = [codes.get(wire(v)) for v in old["domain"]]
        columns.append((index, order) if len(order) == len(codes) and None not in order else None)
    return columns, [len(v["domain"]) for v in original], [len(v["domain"]) for v in targets]


def lift_effect_mapping(mapping, alignment):
    columns, old_sizes, sizes = alignment
    if "positions" in mapping:
        bound = [columns[i-1] for i in mapping["positions"]]
        return None if None in bound else dict(positions=sorted(c[0] for c in bound))
    if "matches" in mapping:
        lifted = []
        for match in mapping["matches"]:
            col = columns[match["position"]-1]
            if col is None:
                return None
            lifted.append(dict(position=col[0], value=col[1][match["value"]]))
        return dict(matches=sorted(lifted, key=lambda m: m["position"]))
    if "parts" in mapping:
        parts = [lift_effect_mapping(part, alignment) for part in mapping["parts"]]
        return None if None in parts else dict(parts=parts)
    if "classes" not in mapping:
        return None
    classes = mapping["classes"]
    if "position" in mapping:
        col = columns[mapping["position"]]
        if col is None:
            return None
        position, order = col
        return dict(position=position-1, classes=[classes[i] for i in sorted(range(len(order)), key=order.__getitem__)])
    if None in columns:
        return None
    inverse = [(pos-1, {new: old for old, new in enumerate(order)}) for pos, order in columns]
    mapped = []
    for cells in itertools.product(*(range(n) for n in sizes)):
        index = 0
        for (j, original), n in zip(inverse, old_sizes, strict=True):
            index = index*n + original[cells[j]]
        mapped.append(classes[index])
    return dict(classes=mapped)


def same_effect_partition(sizes, left, right):
    return left is not None and (left == right or
        sorted(output_partition_fibres(left,sizes)) == sorted(output_partition_fibres(right,sizes)))


def lift_effect_view(available, view, original_bindings, alignment):
    mapping = lift_effect_mapping(view["mapping"], alignment)
    if mapping is None:
        return None
    current = rebind_effect_view(available, dict(view, mapping=mapping, sources=None))
    if current is not None or view.get("control"):
        return current
    old = {effect_view_identity(b): b for b in original_bindings}
    sources = view.get("sources")
    if sources is None:
        parts = view["mapping"].get("parts", ())
        if len(parts) != 2:
            return None
        atoms = [b for b in original_bindings if not b.get("control") and len(b["mapping"].get("matches", ())) == 1
                 and set(b["queries"]) <= set(view["queries"])]
        sources = next(([effect_view_identity(a),effect_view_identity(b)] for a in atoms for b in atoms
                        if [a["mapping"],b["mapping"]] == parts and
                        effect_view_identity(joint_effect_query_binding([a,b]))==effect_view_identity(view)),None)
    if sources is None:
        return None
    rebound = [lift_effect_view(available, old[source], original_bindings, alignment) for source in sources]
    return None if None in rebound else joint_effect_query_binding(rebound, record_sources=True)


def checked_effect_history(p,ledger,values,cache,blob=None):
    before=p["before_ref"]
    index=cache.setdefault(("effect_evidence_index",),dict(events={},scopes=defaultdict(list),last=None,
                                                       semantic=defaultdict(list),pending=[]))
    if before not in index["events"]:
        pending=[]
        walked=set()
        ref=before
        while ref is not None and ref not in index["events"]:
            insist(ref not in walked,"Effect provenance has a cyclic public prefix")
            walked.add(ref)
            event,_=ledger[ref]
            pending.append(event)
            ref=event["before_ref"]
        insist(ref==index["last"],"Effect evidence did not follow the confirmed public prefix")
        for event in reversed(pending):
            ref,seq=event["event_id"],event["sequence"]
            insist(index["last"] is None or index["events"][index["last"]]<seq,
                   "Effect publications are not in public receipt order")
            index["events"][ref]=seq
            index["last"]=ref
            if not event["action"]["id"]:
                continue
            decision,check,_,_=values(ref)
            past=check.get("circuit_prediction_feedback") or {}
            if "effect_scope" in past:
                prediction=decision["circuit_prediction"]
                scope=effect_evidence_scope(prediction)
                insist(scope==prediction.get("effect_scope")==past["effect_scope"]
                       and past["qualification"]=="frozen_forecast_on_confirmed_intervention"
                       and ("effect_refinement" in past)!=("effect_withdrawal" in past),
                       "Published effect evidence changed its original receipt scope")
                index["scopes"][scope].append((seq,ref))
                fields=("model_ref","schema_digest","targets","conditions","context","action","role","random")
                index["pending"].append((seq,ref,{key:prediction[key] for key in fields}))
    scope=effect_evidence_scope(p)
    cutoff=index["events"][before]
    legacy=[e for e in p["weight_events"] if "effect_scope" not in values(e)[1]["circuit_prediction_feedback"]
            and "effect_refinement" in values(e)[1]["circuit_prediction_feedback"]]
    events={ref for seq,ref in index["scopes"][scope] if seq<=cutoff}
    input_scope=None
    if p.get("effect_projection_contract")==8:
        job=blob(p["model_ref"])["job"]
        input_scope=effect_input_scope(p,job)
        insist(p["effect_input"]==input_scope,"Effect evidence changed its frozen input")
        for seq,ref,previous in index["pending"]:
            model=blob(previous["model_ref"])["job"]
            insist(model["schema_digest"]==previous["schema_digest"] and
                   [model["schema"][i-1] for i in model["targets"]]==previous["targets"],
                   "Published effect evidence changed its original carrier")
            key=effect_input_scope(previous,model)
            if key is not None:
                index["semantic"][key].append((seq,ref))
        index["pending"].clear()
        events.update(ref for seq,ref in index["semantic"][input_scope] if seq<=cutoff)
    expected=sorted(set(legacy)|events,key=(lambda e:(-1 if e in legacy else index["events"][e],e))
                    if input_scope is not None else None)
    insist(p["effect_scope"]==scope and p["effect_history"]==expected,
           "Forecast omitted or changed an earlier effect publication or withdrawal")


def planned_effect_refinements(p, decision, values, *, coordinates=True, experiment_views=None):
    definitions = {}
    for claim in frozen_claims(decision):
        if (claim.get("guard") != "proven" or claim.get("holds") is not True or claim.get("window") != "final"
                or claim.get("phase") != -1 or claim.get("before_ref") != p["before_ref"] or claim.get("action") != p["action"]):
            continue
        ref, definition, meaning = claim.get("query_ref"), claim.get("definition"), claim.get("semantic_digest")
        if isinstance(ref,str) and isinstance(definition,str) and (meaning is None or isinstance(meaning,str)):
            insist(definitions.setdefault(ref,(definition,meaning)) == (definition,meaning),
                   "One frozen output query claimed different definitions")
    if experiment_views is None:
        experiment_views=frozen_experiment_output_views(p,decision)
    scoped_queries=[dict(mapping=v["mapping"],version=v["owner"]["version"],control=v["owner"],
                         queries=sorted({port["query"] for port in v["ports"]})) for v in experiment_views]
    bindings=[]
    for query in [*scoped_queries,*frozen_effect_query_views(p,decision)]:
        if all(r in definitions for r in query["queries"]):
            meanings=sorted({definitions[r] for r in query["queries"]},key=lambda d:(d[0],d[1] or ""))
            binding=dict(query,definitions=[list(d) for d in meanings])
            if binding not in bindings:
                bindings.append(binding)
    contract = p.get("effect_projection_contract")
    if contract in (6,7,8):
        bindings += joint_effect_query_bindings(bindings)
    if contract in (7,8):
        bindings += higher_order_effect_bindings(bindings, p["targets"])
    insist(p["effect_query_bindings"] == bindings,"Output refinement used a definition absent from the dispatch")
    targets = p["targets"]
    dimensions = [len(t["domain"]) for t in targets]
    effects = [i for i,t in enumerate(targets,1) if t["kind"]=="effect" and len(t["domain"])>1]
    base = dict(positions=[i for i,t in enumerate(targets,1) if t["kind"]=="response"])
    parent, stages = base, []
    available = {effect_view_identity(view):view for view in bindings}
    scoped=contract in (5,6,7,8)
    input_scope=p.get("effect_input") if contract == 8 else None
    if scoped:
        history=p["effect_history"]
        insist(p["effect_scope"]==effect_evidence_scope(p) and len(history)==len(set(history)) and
               (input_scope is not None or history==sorted(history)),
               "Effect history changed its declared semantic input")
    for event in p["effect_history"] if scoped else p["weight_events"]:
        previous, check = values(event)[:2]
        prior = check["circuit_prediction_feedback"]
        original, alignment = None, None
        if scoped and "effect_scope" in prior:
            if prior["effect_scope"]!=p["effect_scope"]:
                insist(input_scope is not None,"Effect evidence moved to another semantic input")
                original=previous["circuit_prediction"]
                alignment=align_effect_targets(original["targets"],targets)
            withdrawal=prior.get("effect_withdrawal")
            if withdrawal:
                source=withdrawal["source"]
                at=next((i for i,(stage,_,_) in enumerate(stages) if stage==source),None)
                if at is not None and (alignment is None or same_effect_partition(dimensions,
                        lift_effect_mapping(withdrawal["observed"]["mapping"],alignment),stages[at][1])):
                    del stages[at:]
                    parent=stages[-1][1] if stages else base
                continue
        else:
            insist((prior["scope"],prior["stratum"]) == (p["scope"],p["stratum"]),
                   "The learned output partition moved to another input")
        proof = prior.get("effect_refinement")
        if not proof:
            continue
        binding=None
        if "view" not in proof:
            positions = parent.get("positions")
            child = proof["refined"]["positions"]
            if positions is None or proof["parent"]!=positions:
                continue
            added = set(child)-set(positions)
            if not added or not added<=set(effects) or child!=sorted(set(positions)|added):
                continue
            parent = dict(positions=child)
        else:
            observed_parent=proof["parent"] if alignment is None else lift_effect_mapping(proof["parent"],alignment)
            if not (observed_parent==parent if input_scope is None else same_effect_partition(dimensions,observed_parent,parent)):
                continue
            view = proof["view"]
            if "version" in view:
                current = (rebind_effect_view(available,view) if alignment is None else
                           lift_effect_view(available,view,original.get("effect_query_bindings",()),alignment))
                if current is None:
                    continue
                binding=current
                added=binding["mapping"]
            else:
                added=view["mapping"] if alignment is None else lift_effect_mapping(view["mapping"],alignment)
                if not added or not added.get("positions") or not set(added["positions"])<=set(effects):
                    continue
            refined=refined_effect_mapping(parent,added)
            if alignment is None:
                insist(proof["refined"]["partition"]==refined,"The prior receipt published a different effect partition")
            elif not same_effect_partition(dimensions,lift_effect_mapping(proof["refined"]["partition"],alignment),refined):
                continue
            parent=refined
        stages.append((dict(event=event,forecast=prior["prediction"]),parent,binding))
    published=stages[-1][0] if stages else None
    reads=[binding for _,_,binding in stages if binding is not None]
    lineage=[dict(stage,mapping=mapping) for stage,mapping,_ in stages]
    parent_groups = tuple(map(tuple,output_partition_fibres(parent,dimensions)))
    coordinate_views = [dict(mapping=dict(positions=list(group))) for count in range(1,len(effects)+1)
                        for group in itertools.combinations(effects,count)] if coordinates else []
    views = [*bindings,*coordinate_views]
    preferred = p.get("selected_output_distinction")
    if preferred:
        found = next((i for i,v in enumerate(views) if effect_view_identity(v)==effect_view_identity(preferred["view"])),None)
        insist(found is not None,"Selected distinction lost its bound output query")
        views.insert(0,views.pop(found))
    candidates, seen = [], set()
    for view in views:
        mapping = refined_effect_mapping(parent,view["mapping"])
        groups = tuple(map(tuple,output_partition_fibres(mapping,dimensions)))
        canonical = tuple(sorted(groups))
        if len(groups)>len(parent_groups) and canonical not in seen:
            seen.add(canonical)
            candidates.append((view,mapping,groups))
    return parent, parent_groups, published, reads, candidates, lineage, [binding for _,_,binding in stages]


def checked_refined_effect_partitions(p,feedback,actual,member_logs,marginals,plan,*,confirmed=()):
    parent,parent_groups,published,reads,candidates,lineage,requirements = plan
    shape = [len(t["domain"]) for t in p["targets"]]
    fitted = [m for m in p["members"] if m["weight_status"]=="supported"]
    weights = [m["weight"] for m in fitted]
    total = math.fsum(weights)
    weights = [w/total for w in weights]
    mixture = [log_sum(math.log(w)+member_logs[m["id"]][i] for w,m in zip(weights,fitted,strict=True))
               for i in range(math.prod(shape))]

    def loss(mapping, groups):
        records = [marginals[m["id"]][groups] for m in fitted]
        retained = information(weights,[r[0] for r in records])
        structure_lost = max(0.,p["structure_information"]-retained)
        labels = class_labels(groups,math.prod(shape))
        projected = [next((r for r in m["forecast"].get("projections",())
                           if r.get("partition")=={"classes":labels}),None) for m in fitted]
        for row,(_,expected) in zip(projected,records,strict=True):
            if row is not None and row["status"]=="supported":
                insist(close(row["parameter_information"],expected),"An effect refinement integral changed its original draws")
        parameter = None if p["parameter_information"] is None or any(r is None or r["status"]!="supported" for r in projected) else (
            math.fsum(w*r[1] for w,r in zip(weights,records,strict=True)))
        parameter_lost = None if parameter is None else max(0.,p["parameter_information"]-parameter)
        return dict(partition=mapping,domain=shape,structure_retained=retained,structure_lost=structure_lost,
                    parameter_retained=parameter,parameter_lost=parameter_lost,
                    joint_lost=None if parameter_lost is None else structure_lost+parameter_lost,
                    unit="nats",target="structure_and_finite_posterior_draws")

    def same(a,b):
        if isinstance(b,float):
            return close(a,b)
        if isinstance(b,dict):
            return isinstance(a,dict) and a.keys()==b.keys() and all(same(a[k],v) for k,v in b.items())
        if isinstance(b,list):
            return isinstance(a,list) and len(a)==len(b) and all(same(x,y) for x,y in zip(a,b,strict=True))
        return a==b

    root = loss(parent,parent_groups)
    insist(same(p["effect_parent_loss"],root),"Effect refinement evaluated a different parent partition")
    logs = [log_sum(mixture[i] for i in group) for group in parent_groups]
    if published is None:
        expected_projection = None
    else:
        expected_projection = dict(**published,mapping=parent,bindings=reads,
                                   log_probabilities=[x if math.isfinite(x) else None for x in logs])
        if p.get("effect_projection_contract") in (5,6,7,8):
            expected_projection["lineage"]=lineage
    insist(same(p["effect_abstraction"],expected_projection),"Ordinary prediction did not read its qualified effect partition")
    scored = []
    parent_labels = class_labels(parent_groups,math.prod(shape))
    for view,mapping,groups in candidates:
        by_parent = defaultdict(list)
        finer = [log_sum(mixture[i] for i in group) for group in groups]
        for value,group in enumerate(groups):
            (label,) = {parent_labels[i] for i in group}
            if math.isfinite(finer[value]):
                by_parent[label].append(value)
        witnesses = [dict(parent_value=k,values=group,log_mass=[finer[i] for i in group])
                     for k,group in sorted(by_parent.items()) if len(group)>1]
        if not witnesses:
            continue
        refined = loss(mapping,groups)
        structural = max(0.,root["structure_lost"]-refined["structure_lost"])
        before,after = root["parameter_lost"],refined["parameter_lost"]
        parameter = None if before is None or after is None else max(0.,before-after)
        scored.append((dict(parent=parent,view=view,refined=refined,witnesses=witnesses,structure_gain=structural,
                            parameter_gain=parameter,classes=len(groups)),groups))
    joint = all(c["parameter_gain"] is not None for c,_ in scored)
    target = "structure_and_finite_posterior_draws" if joint else "structure"
    for c,_ in scored:
        c.update(gain=c["structure_gain"]+(c["parameter_gain"] if joint else 0.),information_target=target)
    expected = sorted(((c,groups) for c,groups in scored if c["gain"]>1e-8),
                      key=lambda row:(-round(row[0]["gain"],10),row[0]["classes"],"version" not in row[0]["view"]))
    preferred = p.get("selected_output_distinction")
    if preferred:
        insist(preferred["condition"]==digest(output_distinction_condition(p)),"Selected distinction changed its frozen input")
        selection=next(((c,g) for c,g in scored if c["view"]==preferred["view"]),None)
        insist(selection is not None,"Selected distinction lacked a supported comparison")
        candidate,groups=selection
        child=checked_output_distinction_score(preferred,candidate["parent"],candidate["view"],
                                               candidate["refined"]["partition"],candidate["structure_gain"],
                                               candidate["parameter_gain"])
        preferred_test=dict(candidate,gain=child,information_target=preferred["information_target"])
        expected=[(preferred_test,groups),*((c,g) for c,g in expected if c["view"]!=candidate["view"])]
    tests = p["effect_refinement_tests"]
    insist(same(tests,[r for r,_ in expected]),"Frozen effect refinements changed their common measure or witnesses")
    outcomes = itertools.product(*(t["domain"] for t in p["targets"]))
    fine = {i for i,row in enumerate(outcomes) if all(v is None or v==x for v,x in zip(actual,row,strict=True))}
    def observed(groups):
        return next((i for i,g in enumerate(groups) if fine and fine.issubset(g)),None)

    def readable(binding):
        return effect_binding_readable(binding, confirmed)

    live = p["provenance"]=="live_decision"
    qualified_parent=all(map(readable, reads))
    coarse = observed(parent_groups) if qualified_parent else None
    selected, result = None, None
    if live and coarse is not None and feedback["mass_status"] in ("supported","numeric_underflow"):
        for recorded,(_,groups) in zip(tests,expected,strict=True):
            if not readable(recorded["view"]):
                continue
            value = observed(groups)
            if any(w["parent_value"]==coarse and value in w["values"] for w in recorded["witnesses"]):
                selected,result=recorded,value
                break
    insist(feedback.get("effect_refinement")==selected,"A refinement was credited without its original witnessed distinction")
    observation = None
    if live and published is not None and coarse is not None:
        logp=logs[coarse]
        status="structural_zero" if not math.isfinite(logp) else "numeric_underflow" if math.exp(logp)==0 else "finite_posterior_estimate"
        observation=dict(source=published["event"],result=coarse,log_probability=logp if math.isfinite(logp) else None,status=status)
    insist(same(feedback.get("effect_observation"),observation),"The receipt changed the published effect partition's raw observation")
    if p.get("effect_projection_contract") in (5,6,7,8):
        withdrawal=None
        if live and feedback["mass_status"]=="structural_zero":
            def read(mapping):
                groups=output_partition_fibres(mapping,shape)
                result=observed(groups)
                if result is None:
                    return None
                lp=log_sum(mixture[i] for i in groups[result])
                return dict(mapping=mapping,result=result,log_probability=lp if math.isfinite(lp) else None)
            coarser=read(dict(positions=[i for i,t in enumerate(p["targets"],1) if t["kind"]=="response"]))
            for i,stage in enumerate(lineage):
                measured=read(stage["mapping"])
                if not coarser or coarser["log_probability"] is None or not readable(requirements[i]) or not measured:
                    break
                if measured["log_probability"] is None:
                    removed=[{k:s[k] for k in ("event","forecast")} for s in lineage[i:]]
                    withdrawal=dict(source=removed[0],parent=coarser,observed=measured,removed=removed)
                    break
                coarser=measured
        scope=p["effect_scope"] if selected or withdrawal else None
        insist(same(feedback.get("effect_withdrawal"),withdrawal) and feedback.get("effect_scope")==scope,
               "Effect withdrawal did not remove exactly the first refuted refinement and its descendants")
    if selected is None:
        return {"event":published["event"],"applied":True} if published is not None and qualified_parent else None
    return dict(event=feedback["event"],applied=False,current=dict(parent=parent,mapping=selected["refined"]["partition"],
                before=coarse,after=result))


def checked_effect_projection(p, feedback, actual, member_logs, weights, projections, values):
    targets = p["targets"]
    contract = p["effect_projection_contract"]
    parent, children = effect_projection_columns(targets,contract)
    domains = [t["domain"] for t in targets]
    shape = list(map(len,domains))
    column = lambda key:[i+1 for i in key]
    live = p["provenance"]=="live_decision"
    fitted = [m for m in p["members"] if m["weight_status"]=="supported"]
    insist(children and contract in (1,2,3) and not p["unresolved"] and close(sum(weights),1.),
           "Effect projection omitted a declared member or output")
    loss = p["output_loss"]
    insist(loss["positions"]==column(parent),"Effect projection changed its parent response")
    checked_projected_information(p,loss,weights,projections[parent])
    mixture = [log_sum(math.log(w)+member_logs[m["id"]][i] for w,m in zip(weights,fitted,strict=True))
               for i in range(math.prod(shape))]

    def observed(positions):
        result = 0
        for i in positions:
            if actual[i] not in domains[i]:
                return None
            result = result*shape[i]+domains[i].index(actual[i])
        return result

    published = None
    for eid in p["weight_events"]:
        prior = values(eid)[1].get("circuit_prediction_feedback") or {}
        distinction = prior.get("effect_refinement")
        if not distinction:
            continue
        added = tuple(i-1 for i in distinction["refined"]["positions"] if i not in distinction["parent"])
        positions = children.get(added)
        if (positions is None or distinction["parent"]!=column(parent) or
                distinction["position"]!=(added[0]+1 if len(added)==1 else None) or
                distinction["refined"]["positions"]!=column(positions)):
            continue
        published = (eid,prior,positions)
        if contract<3:
            break
        parent,children = effect_projection_columns(targets,contract,parent=positions)

    if published is not None:
        eid,prior,positions = published
        frozen = p.get("effect_abstraction")
        logs = [log_sum(mixture[i] for i in cells) for cells in coordinate_fibres(shape,positions)]
        insist(frozen and (contract >= 3 or not p.get("effect_refinement_tests")) and
               (prior["scope"],prior["stratum"])==(p["scope"],p["stratum"]) and
               (frozen["event"],frozen["forecast"],frozen["positions"])==(eid,prior["prediction"],column(positions)) and
               all(q is None if r==-math.inf else close(r,q) for r,q in zip(logs,frozen["log_probabilities"],strict=True)),
               "Ordinary circuit changed a published effect projection")
        result = observed(positions)
        received = feedback.get("effect_observation")
        if live and result is not None:
            logp = logs[result]
            status = ("structural_zero" if logp==-math.inf else "numeric_underflow" if math.exp(logp)==0 else
                      "finite_posterior_estimate")
            insist(received and (received["source"],received["result"],received["status"])==(eid,result,status) and
                   (received["log_probability"] is None if logp==-math.inf else close(logp,received["log_probability"])),
                   "Raw effect outcome did not settle its frozen projection")
        else:
            insist(received is None,"An unread effect received a projection score")
        if contract<3:
            insist(feedback.get("effect_refinement") is None,"A previously published effect was credited twice")
            return {"event":eid,"applied":True}
        loss = p.get("effect_parent_loss")
        insist(loss and loss["positions"]==column(positions),"Effect refinement abandoned its previously qualified parent")
        checked_projected_information(p,loss,weights,projections[parent])
    else:
        insist(p.get("effect_abstraction") is None and p.get("effect_parent_loss") is None
               and feedback.get("effect_observation") is None,"An effect projection was used before its defining observation")

    tests = p.get("effect_refinement_tests",[])
    qualified = []
    for added, positions in children.items():
        records = projections[positions]
        structural_gain=max(0.,information(weights,[x[0] for x in records])-loss["structure_retained"])
        parameters=[next(r for r in m["forecast"]["projections"] if r.get("positions")==list(positions)) for m in fitted]
        parameter_gain = (None if loss["parameter_retained"] is None or any(r["status"]!="supported" for r in parameters)
                          else max(0.,sum(w*x[1] for w,x in zip(weights,records,strict=True))-loss["parameter_retained"]))
        gain = structural_gain+(parameter_gain or 0.)
        if gain<=1e-8:
            continue
        observations = []
        groups = [set(group) for group in coordinate_fibres(shape,added)]
        for row, cells in enumerate(coordinate_fibres(shape,parent)):
            mass = [math.exp(log_sum(mixture[i] for i in cells if i in group)) for group in groups]
            values_at = [i for i,v in enumerate(mass) if v>0]
            if len(values_at)>1:
                observations.append(dict(parent_value=row,values=values_at,mass=[mass[i] for i in values_at]))
        if not observations:
            continue
        selected = next((test for test in tests if test["refined"]["positions"]==column(positions)),None)
        insist(selected and selected["refined"]["positions"]==column(positions) and selected["parent"]==column(parent) and
               selected["position"]==(added[0]+1 if len(added)==1 else None) and
               close(selected["gain"],gain) and close(selected["structure_gain"],structural_gain) and
               (selected["parameter_gain"] is None if parameter_gain is None else close(selected["parameter_gain"],parameter_gain)) and
               all((a["parent_value"],a["values"])==(b["parent_value"],b["values"]) and
                   all(close(x,y) for x,y in zip(a["mass"],b["mass"],strict=True))
                   for a,b in zip(selected["witnesses"],observations,strict=True)),
               "Effect distinction does not refine its original observed response")
        checked_projected_information(p,selected["refined"],weights,records)
        qualified.append(selected)
    def additions(test):
        return tuple(i-1 for i in test["refined"]["positions"] if i-1 not in parent)
    insist(tests==sorted(qualified,key=lambda t:(-t["gain"],len(additions(t)),additions(t))),
           "Effect distinction omitted a qualified test")
    coarse=observed(parent)
    applied = next((t for t in tests if any(w["parent_value"]==coarse and observed(additions(t)) in w["values"]
                                           for w in t["witnesses"])),None) if live else None
    insist(feedback.get("effect_refinement")==applied,"Effect distinction lacked its originally declared observation")
    if applied is None:
        return {"event":published[0],"applied":True} if published is not None else None
    positions=children[additions(applied)]
    result=observed(positions)
    fibres=coordinate_fibres(shape,positions)
    insist(result is not None and math.isfinite(log_sum(mixture[i] for i in fibres[result])),
           "Confirmed effect cannot be read by the current ordinary projection")
    return dict(event=feedback["event"],applied=False,current=dict(position=applied["position"],parent=column(parent),
                positions=column(positions),before=coarse,after=result))


def readable_frozen_mass(member, enumerated_members):
    forecast = member.get("forecast", {})
    return member["id"] in enumerated_members and forecast.get("status", "supported") == "supported" and all(
        not supported or log_mass is not None and math.isfinite(log_mass)
        for supported, log_mass in zip(forecast.get("structural_support", ()), forecast.get("log_probabilities", ()),
                                       strict=True))


def frozen_event_mass_verifier(members, enumerated_members, *, extended=False):
    eligible = [m for m in members if m["weight_status"] != "excluded"]
    insist(eligible and all(type(m["weight"]) in (int,float) and m["weight"]>=0 for m in eligible)
           and close(math.fsum(m["weight"] for m in eligible),1.0),
           "Unresolved model weights supplied a numeric refinement")

    qualified = [m for m in eligible if m["weight"] > 0 and readable_frozen_mass(m, enumerated_members)]
    debt = math.fsum(m["weight"] for m in eligible if m not in qualified)
    exact = not debt

    def mass(cell):
        return log_sum(m["log_weight"] + enumerated_members[m["id"]][i] for m in qualified for i in cell)

    def same_number(value, expected):
        return value == expected if expected is None or isinstance(expected,str) else (
            type(value) in (int,float) and close(value, expected))

    def check(got, child, parent):
        insist(child <= parent, "Observable projection is not nested within its claimed parent")
        a, b = mass(parent), mass(child)
        upper = math.exp(b) + debt
        insist(all(close(x, y) for x, y in zip(got["mass"], (math.exp(b), min(1., upper)), strict=True))
               and same_number(got["known_log_mass"], b if math.isfinite(b) else None)
               and same_number(got["parent_log_mass"], a if math.isfinite(a) else None),
               "Common refinement mass differs from the frozen-member enumeration")
        log_debt = math.log(debt) if debt else -math.inf
        upper_parent = log_sum((a, log_debt))
        if math.isfinite(upper_parent):
            interval = (math.exp(b - upper_parent), math.exp(log_sum((b, log_debt)) - upper_parent))
            insist(all(close(x, min(1., y)) for x, y in zip(got["conditional"], interval, strict=True)),
                   "Layered bounds used independent uncertainty for linked events")
        else:
            insist(got["conditional"] is None, "A zero-mass parent acquired a conditional probability")
        expected = None
        if exact and math.isfinite(a):
            expected = max(0., a - b) if math.isfinite(b) else "positive_infinity" if extended else None
        status = ("bounded_member_mass" if not exact else "zero_parent" if not math.isfinite(a)
                  else "structural_zero" if not math.isfinite(b)
                  else "numeric_underflow" if math.exp(b) == 0 else "estimate")
        insist(same_number(got["conditional_surprise"], expected) and got["status"] == status,
               "Layered surprise differs from the same-event likelihood ratio")
    return check


def checked_layered_event_mass(prediction, actual, enumerated_members, mass):
    targets = prediction["targets"]
    positions = sorted((i for i, value in enumerate(actual) if value is not None),
                       key=lambda i: (targets[i]["kind"] != "response", i))
    if not positions:
        insist(mass is None, "An unread event acquired a layered mass")
        return
    insist(mass is not None, "A read event lost its layered mass disposition")
    if any(actual[i] not in targets[i]["domain"] for i in positions):
        insist(mass["status"] == "outside_frozen_output_domain" and not mass["layers"],
               "A column outside the frozen output domain acquired a mass")
        return
    eligible = [m for m in prediction["members"] if m["weight_status"] != "excluded"]
    weights = [m["weight"] for m in eligible]
    if (not weights or any(type(w) not in (float,int) or not 0 <= w <= 1 for w in weights)
            or not math.isclose(math.fsum(weights), 1., rel_tol=0, abs_tol=1e-6)):
        insist(mass["status"] == "unresolved_design_weights" and mass["positions"] == [i+1 for i in positions]
               and mass["unresolved_members"] == [m["id"] for m in eligible] and not mass["layers"],
               "Unknown frozen weights acquired a numerical layered mass")
        return
    missing = [dict(id=m["id"], weight=m["weight"]) for m in eligible
               if m["weight"] > 0 and not readable_frozen_mass(m, enumerated_members)]
    status = "bounds_on_frozen_member_estimates" if missing else "finite_posterior_estimate"
    insist(mass["unresolved_members"] == missing and mass["status"] == status,
           "The layered score changed its unresolved population")
    verify = frozen_event_mass_verifier(prediction["members"], enumerated_members, extended=True)
    cells = list(itertools.product(*(t["domain"] for t in targets)))
    parent = set(range(len(cells)))
    for depth, (pos, layer) in enumerate(zip(positions, mass["layers"], strict=True), 1):
        child = {i for i in parent if cells[i][pos] == actual[pos]}
        insist((layer["positions"], layer["position"], layer["cardinality"]) ==
               ([i+1 for i in positions[:depth]], pos+1, len(child)),
               "Layered mass changed the frozen observation columns")
        verify(layer, child, parent)
        parent = child


def checked_response_refinement(targets, actual, members, enumerated_members, refinement, *, extended=False):
    response, = (i for i, t in enumerate(targets) if t["id"] == "public-action-response"
                 and t["kind"] == "response" and t["domain"] == [0, 1, 2, 3])
    allowed = [2, 3] if actual[response] in (2, 3) else [0, 1]
    remaining = [i for i, v in enumerate(actual) if i != response and v is not None]
    rows = list(itertools.product(*(t["domain"] for t in targets)))
    cubes = [[v if i == response else None if x is None else t["domain"].index(x)
              for i, (x, t) in enumerate(zip(actual, targets, strict=True))] for v in allowed]
    insist(actual[response] is not None and refinement["fiber"] == {
        "position": response + 1, "values": allowed,
        "meaning": "advancement_or_failure" if allowed[0] else "local_response"}
        and refinement["other_positions"] == [i + 1 for i in remaining]
        and refinement["event_relation"] == {"disjoint": cubes},
        "Abstract response fiber changed the frozen observable domain")
    root = set(range(len(rows)))
    public_cells = {i for i, row in enumerate(rows) if row[response] in allowed}
    effect_cells = {i for i, row in enumerate(rows) if all(row[j] == actual[j] for j in remaining)}
    joint = public_cells & effect_cells
    fine = {i for i in effect_cells if rows[i][response] == actual[response]}
    verify = frozen_event_mass_verifier(members,enumerated_members,extended=extended)
    for name, parent, child in (
        ("public_event", root, public_cells), ("effects_event", root, effect_cells),
        ("joint_given_public", public_cells, joint), ("joint_given_effects", effect_cells, joint),
        ("exact_given_joint", joint, fine),
    ):
        verify(refinement[name],child,parent)
    return True


def checked_independent_response(circuit, decision, check, event, actual, members):
    record=check["independent_response_feedback"]
    history=decision.get("history_prediction") or {}
    feedback=check.get("history_prediction_feedback") or {}
    point=history.get("point") or {}
    def category(output):
        parts=(output or "").split(":",1)
        return int(parts[0]) if len(parts)==2 and parts[1] and parts[0] in ("0","1","2","3") else None
    expected=category(point.get("output"))
    measured=category(feedback.get("actual"))
    target=next((i for i,t in enumerate(circuit["targets"]) if t["id"]=="public-action-response"
                 and t["kind"]=="response" and t["domain"]==[0,1,2,3]),None)
    active=[m for m in circuit["members"] if m["weight_status"]!="excluded"]
    comparable=(target is not None and expected is not None and measured is not None and active
                and all(m["weight_status"]=="supported" and m["id"] in members for m in active))
    wanted=None
    if comparable:
        insist(measured==actual[target] and history["before_ref"]==circuit["before_ref"]==event["before_ref"]
               and history["action"]==circuit["action"]==event["action"]
               and history["command"]==circuit["command"]==event["command_ref"]
               and feedback["prediction"]==history["digest"],
               "Independent forecasts do not share the same confirmed design and public outcome")
        outputs=list(itertools.product(*(t["domain"] for t in circuit["targets"])))
        supported=sorted({row[target] for i,row in enumerate(outputs) for m in active
                          if m["weight"]>0 and math.isfinite(members[m["id"]][i])})
        if expected not in supported:
            revisions=[]
            if measured!=expected:
                revisions.append("history_model")
            if measured not in supported:
                revisions.append("circuit_structure")
            wanted=dict(event=event["event_id"], before=event["before_ref"], action=event["action"],
                circuit=circuit["digest"], history=history["digest"], circuit_model=circuit["model_ref"],
                history_model=history["model_ref"], target=circuit["targets"][target], public_actual=measured,
                history_expected=expected, circuit_support=supported, revisions=revisions)
    insist(record==wanted,"Model comparison does not match the independently verified response support")


def output_partition_fibres(mapping, dimensions):
    assignments = list(itertools.product(*(range(n) for n in dimensions)))
    if "matches" in mapping:
        groups=[[],[]]
        for i,row in enumerate(assignments):
            value = all(row[claim["position"]-1]==claim["value"] for claim in mapping["matches"])
            groups[int(value)].append(i)
        return groups
    if "parts" in mapping:
        columns = []
        for part in mapping["parts"]:
            labels = [0] * len(assignments)
            for label, cells in enumerate(output_partition_fibres(part, dimensions)):
                for cell in cells:
                    labels[cell] = label
            columns.append(labels)
        fibres = {}
        for cell, values in enumerate(zip(*columns, strict=True)):
            fibres.setdefault(values, []).append(cell)
        return list(fibres.values())
    if "positions" in mapping:
        groups = {}
        for i, row in enumerate(assignments):
            values = tuple(row[p-1] for p in mapping["positions"])
            groups.setdefault(values, []).append(i)
        return [groups[k] for k in sorted(groups)]
    classes = mapping["classes"]
    if "position" in mapping:
        classes = [classes[row[mapping["position"]]] for row in assignments]
    fibres = [[] for _ in range(max(classes)+1)]
    for cell, label in enumerate(classes):
        fibres[label].append(cell)
    return fibres


def class_labels(groups, width):
    labels = [0]*width
    for label,group in enumerate(groups):
        for cell in group:
            labels[cell] = label
    return labels


def frozen_predictive_partitions(prediction, quotient, *, control=True, learned_effect=True):
    targets = prediction["targets"]
    responses = [i for i, t in enumerate(targets, 1) if t["kind"] == "response"]
    effects = [i for i, t in enumerate(targets, 1) if t["kind"] == "effect"]
    views = []
    if quotient:
        views.append(quotient)
    if 0 < len(responses) < len(targets):
        views.append({"positions":responses})
    if 0 < len(effects) < len(targets):
        views.append({"positions":effects})
        if quotient:
            views.append({"parts":[quotient, {"positions":effects}]})
    public = prediction.get("output_abstraction")
    if public is not None:
        views.extend(stage["quotient"] for stage in public.get("lineage",()))
        views.append(public["quotient"])
        if effects:
            views.append({"parts":[public["quotient"], {"positions":effects}]})
    effect = prediction.get("effect_abstraction") if learned_effect else None
    if effect is not None:
        views.extend(stage["mapping"] for stage in effect.get("lineage",()))
        mapped = effect["mapping"] if "mapping" in effect else {"positions":effect["positions"]}
        views.append(mapped)
        if public is not None:
            views.append({"parts":[mapped, public["quotient"]]})
    views.extend(q["mapping"] for q in prediction.get("query_views",()))
    if control:
        views.extend(q["mapping"] for q in prediction.get("control_views",()))
        views.extend(q["mapping"] for q in prediction.get("experiment_views",()))
    dimensions = [len(t["domain"]) for t in targets]
    distinct = {}
    for mapping in views:
        fibres = output_partition_fibres(mapping, dimensions)
        distinct.setdefault(tuple(tuple(cells) for cells in fibres), mapping)
    return list(distinct.values())


def frozen_effect_query_views(prediction,decision):
    versions=defaultdict(list)
    outputs={t["id"]:(i,t["domain"]) for i,t in enumerate(prediction["targets"],1)
             if t["kind"]=="effect" and len(t["domain"])>1}
    for q in frozen_claims(decision):
        version,ref=q.get("definition_version"),q.get("query_ref")
        if (q.get("guard")!="proven" or q.get("holds") is not True or q.get("before_ref")!=prediction["before_ref"]
                or q.get("action")!=prediction["action"] or q.get("window")!="final" or q.get("phase")!=-1
                or not isinstance(version,str) or not isinstance(ref,str) or q.get("value") is None
                or q["channel"] not in outputs):
            continue
        position,domain=outputs[q["channel"]]
        encoded=wire(q["value"]).decode()
        if encoded in domain:
            versions[version].append((position,domain.index(encoded),ref))
    views=[]
    for version,rows in sorted(versions.items()):
        matches=sorted({(p,c) for p,c,_ in rows})
        for position,code in matches:
            refs=sorted({ref for p,c,ref in rows if (p,c)==(position,code)})
            views.append(dict(version=version,queries=refs,mapping=dict(matches=[dict(position=position,value=code)])))
        if len(matches)>1 and len(matches)==len({p for p,_ in matches}):
            views.append(dict(version=version,queries=sorted({r for _,_,r in rows}),
                              mapping=dict(matches=[dict(position=p,value=c) for p,c in matches])))
    return views


def compile_control_output_views(prediction,decision,choice,*,proofs=(),call=None,preparation=None):
    from tests.bench.v14_preimage_evidence import typed_definition

    action=prediction["action"]
    scope=dict(before_ref=prediction["before_ref"],action=action,window="final",phase=-1,
               guard="proven",holds=True)
    if choice.get("action")!=action or choice.get("source") not in ("program","public_goal"):
        return []
    claims={q["query_ref"]:q for q in frozen_claims(decision) if isinstance(q.get("query_ref"),str)
            and all(q.get(k)==v for k,v in scope.items()) and q.get("holds") is True}
    columns={t["id"]:(i,t["domain"]) for i,t in enumerate(prediction["targets"],1) if t["kind"]=="effect"}

    def compile_view(owner, requirements):
        ports=[]
        for claim, expected, port in requirements:
            if claim["channel"] not in columns:
                return None
            position,domain=columns[claim["channel"]]
            encoded=wire(expected).decode()
            if encoded not in domain:
                return None
            ports.append(dict(query=claim["query_ref"],port=port,position=position,expected=encoded,value=domain.index(encoded)))
        if len({p["position"] for p in ports})!=len(ports) or not any(
                len(prediction["targets"][p["position"]-1]["domain"])>1 for p in ports):
            return None
        return dict(owner=owner,ports=ports,mapping=dict(matches=[
            dict(position=p["position"],value=p["value"]) for p in sorted(ports,key=lambda p:p["position"])]))

    question=choice["question"]
    if choice["source"]=="program":
        call=call or {}
        if choice.get("control") is not True or call.get("purpose")!="execute_program":
            return []
        application=call.get("parameter_binding") or {}
        stage=application.get("stage")
        interface=application.get("interface")
        revision=call.get("interface_read")
        if interface is None or revision is not None and (
                revision.get("interface")!=interface or revision.get("qualified") is not True):
            return []
        domains=application.get("domains",())
        if not domains or len(domains)!=len(proofs) or stage is None or stage!=call["index"]:
            return []
        requirements=[]
        for d in domains:
            matching=[p for p in proofs if p["kind"]=="effect" and p["consumer"]=="program" and
                      p["question"]==question and p["channel"]==d["effect"] and p["operand"]==d["role"]]
            if len(matching)!=1:
                return []
            proof=matching[0]
            q=claims.get(proof["query_ref"])
            if not q or any(q.get(k)!=proof.get(k) for k in ("port","channel","before_ref","action","window","phase",
                    "definition","definition_version","qualification","semantic_digest")):
                return []
            requirements.append((q,q["value"],d["port"]))
        if len({q["query_ref"] for q,_,_ in requirements})!=len(requirements):
            return []
        owner=dict(kind="program_outputs",question=question,definition=call["definition"],
                   publication=call["publication"],interface=interface,
                   version=interface if revision is None else revision.get("version"),stage=stage)
        compiled=compile_view(owner,requirements)
        return [] if compiled is None else [compiled]

    preparation=preparation or {}
    goal=preparation.get("goal") or {}
    target=goal.get("preparation") or {}
    op=preparation.get("operation")
    if target.get("kind")!="joint_effect_values" or target.get("phase")!="final" or op not in (
            "regress_public_goal","observe_goal_preimage"):
        return []
    worlds=((preparation.get("preimage") or {}).get("preimage") or {}).get("contracts",())
    views=[]
    for world in worlds:
        producer,version=world["rule"],world["version"]
        if world["action"]!=action or world["gate"]!="proven":
            continue
        reads=[]
        for wanted in target["rows"]:
            source=[r for r in world["rows"] if r["interface"]==wanted["interface"] and r["operand"]==wanted["operand"]]
            if len(source)!=1:
                break
            row=source[0]
            claim=next((claims[k] for k in sorted(claims) if
                        (q:=claims[k]).get("open_owner")==producer and q["definition_version"]==version and
                        q["port"]==row["port"] and q.get("operand")==wanted["operand"] and
                        (typed_definition(q) or q.get("output_interface"))==wanted["interface"] and
                        q["value"]==row["value"]),None)
            if claim is None:
                break
            reads.append((claim,wanted["value"],row["port"]))
        if len(reads)==len(target["rows"]):
            owner=dict(kind="goal_preparation",question=question,definition=goal["definition"],operation=op,
                       producer=producer,version=version)
            compiled=compile_view(owner,reads)
            if compiled is not None and compiled not in views:
                views.append(compiled)
    return views


def frozen_control_output_views(prediction,decision):
    if "control_views" not in prediction:
        return []
    choice=(decision.get("task_arbitration") or {}).get("choice",{})
    preparation=choice.get("preparation_probe") or {}
    target=(preparation.get("goal") or {}).get("preparation") or {}
    if (choice.get("source")=="public_goal" and choice.get("action")==prediction["action"] and
            target.get("kind")=="joint_effect_values" and target.get("phase")=="final" and
            preparation.get("operation") in ("regress_public_goal","observe_goal_preimage")):
        insist(any(c["source"]=="public_goal" and c["question"]==choice["question"] and
                   c["action"]==prediction["action"] and c["before_ref"]==prediction["before_ref"] and
                   c.get("preparation_probe")==preparation for c in decision.get("question_contracts",())),
               "Goal output mapping lacks its original preparation question")
    return compile_control_output_views(prediction,decision,choice,proofs=decision.get("adopted_proofs",()),
                                       call=decision.get("program"),preparation=preparation)


def frozen_experiment_output_views(prediction,decision):
    views=[]
    candidates=(decision.get("task_arbitration") or {}).get("candidates",())
    for source in decision.get("control_experiment_sources",()):
        choice=source["choice"]
        call,preparation=source["program"],source["preparation"]
        proofs=source["proofs"]
        options=[p for p in candidates if p["ready"] and all(p[k]==choice[k] for k in
                 ("source","action","question","control")) and p["action"]==prediction["action"]]
        insist(options,"Output experiment did not originate from a qualified control proposal")
        if choice["source"]=="program":
            fields=("query_ref","port","channel","definition","definition_version","semantic_digest")
            reads=sorted(tuple(q[k] for k in fields) for q in proofs)
            revision=(call or {}).get("interface_read") or {}
            def matches_program(p):
                use=p["subject"][0]
                return (isinstance(use,list) and len(use)==5 and
                        [use[i] for i in (0,1,3,4)]==[call["publication"],call["definition"],call["index"],revision.get("version")]
                        and sorted(tuple(q[k] for k in fields) for q in p.get("model_outputs",()))==reads)
            insist(call and not preparation and any(map(matches_program,options)),
                   "Output experiment changed the prepared program step or its necessary queries")
        else:
            def matches_goal(p):
                prepared=p.get("preparation_probe") or {}
                goal=prepared.get("goal") or {}
                worlds=(prepared.get("preimage",{}).get("preimage",{})).get("contracts",())
                contracts=[{k:r[k] for k in ("rule","version","action","gate","rows")} for r in worlds]
                return (all(goal.get(k)==v for k,v in preparation["goal"].items()) and
                        prepared.get("operation")==preparation["operation"] and
                        contracts==preparation["preimage"]["preimage"]["contracts"])
            insist(choice["source"]=="public_goal" and preparation and not call and not proofs and
                   any(map(matches_goal,options)),"Output experiment changed the prepared typed target")
        compiled=compile_control_output_views(prediction,decision,choice,proofs=proofs,call=call,preparation=preparation)
        insist(compiled,"Output experiment lacked an executable scope on the selected command")
        views.extend(v for v in compiled if v not in views)
    return views


def frozen_semantic_views(prediction,decision):
    adopted=frozen_control_output_views(prediction,decision)
    experimental=frozen_experiment_output_views(prediction,decision)
    insist(prediction.get("control_views",[])==adopted,"Control output view substituted the original program or goal")
    insist(prediction.get("experiment_views",[])==experimental,"Output experiment changed its prepared control queries")
    return [*adopted,*(v for v in experimental if v not in adopted)]


def control_output_readable(ledger,event):
    from scripts.v14_public_validation import receipt_boundary

    prior=ledger[event["before_ref"]][1]
    receipt=ledger[event["event_id"]][1]
    return receipt_boundary(event,prior,receipt)=="continuous" and (
        [len(row) for row in prior["frame"][-1]]==[len(row) for row in receipt["frame"][-1]])


def output_reads_need_window(prediction):
    return bool(prediction.get("control_views") or prediction.get("experiment_views") or
                any(b.get("sources") for b in prediction.get("effect_query_bindings", ())) or
                any(b.get("sources") for b in (prediction.get("effect_abstraction") or {}).get("bindings", ())))


def measured_effect_query(check):
    if (check.get("status") in ("supported", "refuted") and check.get("applicability") == "applicable"
            and check.get("observable") is True):
        return check.get("raw_value")
    return None


def checked_control_output_reads(prediction,decision,check,feedback,actual,event,*,readable=True,confirmed=None):
    views=frozen_semantic_views(prediction,decision)
    rows={r["query_ref"]:r for r in check.get("effect_query_checks",()) if r["event"]==event}
    answers=[]
    for v in views:
        reads=[]
        for p in (v["ports"] if readable else ()):
            r=rows.get(p["query"]) or {}
            value=measured_effect_query(r)
            if value is None:
                continue
            if v["owner"]["kind"]=="goal_preparation":
                typed=r.get("typed_observation") or {}
                if (typed.get("model"),typed.get("query"),typed.get("port"),typed.get("value"),r.get("definition_version"))!=(
                        v["owner"]["producer"],p["query"],p["port"],value,v["owner"]["version"]):
                    continue
            encoded=wire(value).decode()
            if encoded==actual[p["position"]-1]:
                reads.append(dict(query=p["query"],value=encoded,matched=encoded==p["expected"]))
        value=0 if any(not r["matched"] for r in reads) else 1 if len(reads)==len(v["ports"]) else None
        answers.append(dict(owner=v["owner"],value=value,reads=reads))
    insist(feedback.get("control_output_checks",[])==answers,"Control output feedback borrowed another receipt or port")
    witnessed={effect_view_identity(b) for b in prediction.get("effect_query_bindings",())
               if b.get("control") and any(r["value"] is not None and b["control"]==v["owner"] and
                  b["mapping"]==v["mapping"] and b["queries"]==sorted({p["query"] for p in v["ports"]})
                  for v,r in zip(views,answers,strict=True))}
    abstraction=prediction.get("effect_abstraction") or {}
    if readable:
        bindings=prediction.get("effect_query_bindings",())
        available={effect_view_identity(b):b for b in bindings}

        @lru_cache(maxsize=None)
        def joint_source_readable(source):
            atom=available.get(source)
            insist(atom and len(atom["mapping"].get("matches", ()))==1,"Joint distinction lost its original query")
            position=atom["mapping"]["matches"][0]["position"]
            for ref in atom["queries"]:
                read=rows.get(ref,{})
                value=measured_effect_query(read)
                if (value is not None and read.get("definition_version")==atom["version"] and
                        read.get("phase")==-1 and read.get("window")=="final" and
                        [read.get("definition"),read.get("semantic_digest")] in atom["definitions"] and
                        wire(value).decode()==actual[position-1]):
                    return True
            return False

        witnessed.update(effect_view_identity(b) for b in itertools.chain(bindings,abstraction.get("bindings", ()))
                         if b.get("sources") and all(map(joint_source_readable,b["sources"])))
    if confirmed is not None:
        confirmed.update(witnessed)
    readable_effect=all(effect_binding_readable(b,witnessed) for b in abstraction.get("bindings",()))
    if not views and readable_effect:
        return ()
    response=next((i for i,t in enumerate(prediction["targets"]) if t["kind"]=="response" and
                   t["id"]=="public-action-response" and t["domain"]==[0,1,2,3]),None)
    quotient=dict(position=response,classes=[0,0,1,1]) if response is not None else None
    ordinary=frozen_predictive_partitions(prediction,quotient,control=False,learned_effect=readable_effect)
    available=[*ordinary,*(v["mapping"] for v,r in zip(views,answers,strict=True) if r["value"] is not None)]
    dimensions=[len(t["domain"]) for t in prediction["targets"]]
    fibres=lambda m:tuple(map(tuple,output_partition_fibres(m,dimensions)))
    allowed={fibres(m) for m in available}
    return tuple(i for i,p in enumerate(prediction["output_partitions"],1) if fibres(p) not in allowed)


def checked_query_output_information(prediction,decision,member_logs,parameter_marginals):
    if "query_views" not in prediction:
        return False
    views=frozen_effect_query_views(prediction,decision)
    insist(prediction["query_views"]==views,"Forecast projected an output query absent from its frozen decision")
    views.extend(frozen_semantic_views(prediction,decision))
    recorded=prediction["query_information"]
    if prediction["declared_model_information"] is None or not views:
        insist(not recorded, "An uncovered model or query supplied a joint output information score")
        return False
    active=[m for m in prediction["members"] if m["weight_status"]=="supported"]
    weights=[m["weight"] for m in active]
    dimensions=[len(t["domain"]) for t in prediction["targets"]]
    insist(len(views)==len(recorded),"Executable output query has no information record")
    for view,entry in zip(views,recorded,strict=True):
        groups=tuple(map(tuple,output_partition_fibres(view["mapping"],dimensions)))
        laws=[[math.exp(log_sum(member_logs[m["id"]][i] for i in group)) for group in groups] for m in active]
        retained=information(weights,laws)
        lost=max(0.,prediction["structure_information"]-retained)
        loss=entry["loss"]
        insist(entry["view"]==view and loss["partition"]==view["mapping"] and loss["domain"]==dimensions
               and close(loss["structure_retained"],retained) and close(loss["structure_lost"],lost)
               and loss["unit"]=="nats" and loss["target"]=="structure_and_finite_posterior_draws",
               "Output query information changed the frozen structural measure")
        labels=class_labels(groups,math.prod(dimensions))
        rows=[]
        for m in active:
            matches=[row for row in m["forecast"].get("projections",())
                     if row.get("partition")=={"classes":labels}]
            insist(len(matches)<=1,"Repeated parameter integral for a single effect-query map")
            row=next(iter(matches),None)
            if row is not None:
                insist(row["status"] in ("supported","unknown"),"Invalid query projection qualification")
                if row["status"]=="supported":
                    insist(close(row["parameter_information"],parameter_marginals[m["id"]][groups][1]),
                           "Effect-query parameter information differs on the original posterior draws")
                else:
                    insist(row["parameter_information"] is None,"Unqualified query supplied parameter information")
            rows.append(row)
        parameter=prediction["parameter_information"]
        if parameter is None or any(row is None or row["status"]!="supported" for row in rows):
            insist(all(loss[k] is None for k in ("parameter_retained","parameter_lost","joint_lost")),
                   "Output query inferred unavailable parameter information")
        else:
            kept=math.fsum(w*parameter_marginals[m["id"]][groups][1] for w,m in zip(weights,active,strict=True))
            dropped=max(0.,parameter-kept)
            insist(close(loss["parameter_retained"],kept) and close(loss["parameter_lost"],dropped)
                   and close(loss["joint_lost"],lost+dropped),
                   "Output query changed conditional information on the original draws")
    return True


def mapped_observation_fibres(prediction, actual, *, unread=()):
    targets = prediction["targets"]
    dimensions = [len(t["domain"]) for t in targets]
    response = next((i for i,t in enumerate(targets) if t["id"]=="public-action-response"
                     and t["kind"]=="response" and t["domain"]==[0,1,2,3]),None)
    quotient = {"position":response,"classes":[0,0,1,1]} if response is not None else None
    partitions = frozen_predictive_partitions(prediction,quotient)
    insist(prediction["output_partitions"]==partitions,"Mapped observation changed its frozen output partitions")
    rows = list(itertools.product(*(t["domain"] for t in targets)))
    fine = {i for i,row in enumerate(rows) if all(v is None or v == y for v,y in zip(actual,row,strict=True))}
    insist(fine,"Mapped observation is outside the frozen output carrier")
    views = []
    for index,mapping in enumerate(partitions,1):
        groups = [set(group) for group in output_partition_fibres(mapping,dimensions)]
        match = next(((j,group) for j,group in enumerate(groups) if index not in unread and fine <= group),(None,None))
        views.append((dict(mapping=mapping,value=match[0]),match[1]))
    return rows,fine,views


def joint_conflict_views(fibres, support):
    if not fibres or not support or support.intersection(*fibres.values()):
        return []
    keep = set(fibres)
    for i in sorted(fibres,key=lambda i:(len(fibres[i]),-i)):
        others = keep - {i}
        if not support.intersection(*(fibres[j] for j in others)):
            keep = others
    return sorted(keep)


def mapped_repair_scope(prediction, actual, supported, original, *, unread=()):
    rows,_,views = mapped_observation_fibres(prediction,actual,unread=unread)
    support = {i for i,row in enumerate(rows) if row in supported}
    domains = [t["domain"] for t in prediction["targets"]]
    contract = prediction.get("mapped_conflict_contract")
    relations = contract in (2,3)
    best, rank = None, (len(original),0)
    def candidates():
        for i,(first_view,left) in enumerate(views):
            if left is None:
                continue
            if not left & support:
                yield [first_view],left
                continue
            for second_view,right in views[i+1:]:
                if right is None:
                    continue
                joint = left & right
                if joint != left and joint != right and not joint & support:
                    yield [first_view,second_view],joint
        if contract == 3:
            fibres = {i:group for i,(_,group) in enumerate(views) if group is not None}
            indices = joint_conflict_views(fibres,support)
            if len(indices)>=3:
                yield [views[i][0] for i in indices],set.intersection(*(fibres[i] for i in indices))

    for mappings,group in candidates():
        data = [rows[j] for j in sorted(group)]
        if not data:
            continue
        present = [set(values) for values in zip(*data)]
        allowed = [[v for v in domain if v in seen] for domain,seen in zip(domains,present,strict=True)]
        if len(data) == math.prod(map(len,allowed)):
            required = [c for c,(values,domain) in enumerate(zip(allowed,domains,strict=True)) if len(values)<len(domain)]
            relation = dict(layer="mapped_output",allowed_values=[allowed[c] for c in required])
        elif relations:
            required = []
            for c,domain in enumerate(domains):
                fibres = defaultdict(set)
                for row in data:
                    fibres[row[:c]+row[c+1:]].add(row[c])
                if any(len(values)<len(domain) for values in fibres.values()):
                    required.append(c)
            tuples = dict.fromkeys(tuple(row[c] for c in required) for row in data)
            relation = dict(layer="mapped_output_relation",allowed_tuples=[list(row) for row in tuples])
        else:
            continue
        focused = len(required)<=len(original) if relations else len(required)<len(original) and set(required)<=set(original)
        if required and focused and (len(required),-len(group))<rank:
            best = dict(positions=[c+1 for c in required],projections=mappings,**relation)
            rank = (len(required),-len(group))
    return best


def checked_mapped_observation(prediction, actual, record, verify, *, change=False, support=None, unread=()):
    rows,fine,views = mapped_observation_fibres(prediction,actual,unread=unread)
    whole = set(range(len(rows)))
    covered = {}
    insist(record is not None,"Mapped observation lost the frozen relation graph")
    for index,((expected,group),view) in enumerate(zip(views,record["views"],strict=True),1):
        insist(view["mapping"] == expected["mapping"],"Mapped observation used a different semantic partition")
        if group is None:
            insist(view["value"] is None and view["status"]=="unread" and
                   (view.get("comparison") is None if change else "event" not in view),
                   "An unread output partition acquired a measured value")
            continue
        insist(view["value"]==expected["value"] and view["status"]=="read" and (change or view["cardinality"]==len(group)),
               "Mapped observation changed the original observation fibre")
        scores = view["comparison"] if change else view
        verify(scores["event"],group,whole)
        verify(scores["observed_given_view"],fine,group)
        covered[index] = group
    pairs = [(li,ri) for li,ri in itertools.combinations(covered,2) if covered[li]!=covered[ri]]
    for (li,ri),link in zip(pairs,record["links"],strict=True):
        left,right = covered[li],covered[ri]
        joint = left & right
        relation = "left_refines_right" if joint==left else "right_refines_left" if joint==right else "crossing"
        insist((link["left"],link["right"],link["relation"])==(li,ri,relation) and
               (change or link["cardinality"]==len(joint)), "Mapped observation used a different common refinement")
        verify(link["joint_given_left"],joint,left)
        verify(link["joint_given_right"],joint,right)
        verify(link["observed_given_joint"],fine,joint)
    indices = joint_conflict_views(covered,support) if prediction.get("mapped_conflict_contract")==3 and support is not None else []
    higher = record.get("joint_conflict")
    if len(indices)<3:
        insist(higher is None,"A higher-order output conflict lacked an irreducible support witness")
        return True
    joint = set.intersection(*(covered[i] for i in indices))
    insist(higher is not None and higher["views"]==indices and (change or higher["cardinality"]==len(joint)),
           "A verified joint output conflict lost its original views")
    verify(higher["event"],joint,whole)
    verify(higher["observed_given_joint"],fine,joint)
    for i,parent in zip(indices,higher["parents"],strict=True):
        surviving = set.intersection(*(covered[j] for j in indices if j!=i))
        insist(surviving & support and i==parent["omitted"] and (change or parent["cardinality"]==len(surviving)),
               "A joint conflict view was not necessary on the original support")
        verify(parent["event"],surviving,whole)
        verify(parent["joint_given_parent"],joint,surviving)
    return True


def checked_distribution_kl(before, after, got):
    outside = [i for i, (a, b) in enumerate(zip(before, after, strict=True), 1)
               if math.isfinite(a) and b == -math.inf]
    if outside:
        insist(got == {"status": "support_excluded", "outside": outside, "kl": None},
               "Divergence concealed an originally possible outcome excluded by the update")
        return None
    expected = max(0.0, math.fsum(math.exp(a) * (a - b) for a, b in zip(before, after, strict=True) if math.isfinite(a)))
    insist(got["status"] == "finite_estimate" and got["outside"] == [] and close(got["kl"], expected),
           "Post-observation divergence differs from same-domain comparison")
    return expected


def checked_conditional_kl(prior, posterior, fibres, prior_coarse, post_coarse, conditional):
    if any(math.isfinite(a) and b == -math.inf for a,b in zip(prior_coarse,post_coarse,strict=True)):
        insist(conditional == {"status": "zero_updated_condition", "kl": None},
               "An excluded updated parent received a conditional divergence")
        return None
    if any(math.isfinite(a) and b == -math.inf for a,b in zip(prior,posterior,strict=True)):
        insist(conditional == {"status": "support_excluded", "kl": None},
               "Conditional divergence hid missing fine support under a retained parent")
        return None
    # Normalize each fibre independently before weighting by its old mass.
    within = math.fsum(
        math.exp(a) * math.fsum(
            math.exp(prior[i]-a) * (prior[i]-a - (posterior[i]-b))
            for i in group if math.isfinite(prior[i]))
        for a,b,group in zip(prior_coarse,post_coarse,fibres,strict=True) if math.isfinite(a)
    )
    insist(conditional["status"] == "finite_estimate" and close(conditional["kl"],max(0.0,within)),
           "Predictive KL did not decompose on the frozen partition")
    return within


def checked_public_refinement_kl(prediction, quotient, dimensions, prior, posterior, record):
    contract = prediction.get("predictive_public_lineage_contract")
    insist(contract is None or (type(contract) is int and contract == 1
           and prediction.get("public_output_contract") == 2 and prediction.get("provenance") == "live_decision"),
           "Invalid predictive public lineage contract")
    lineage = ((prediction.get("output_abstraction") or {}).get("lineage",())
               if contract is not None and quotient is not None else ())
    if not lineage:
        insist("public_refinement_kl" not in record, "Predictive KL used an unfrozen public refinement")
        return
    steps = record.get("public_refinement_kl")
    insist(isinstance(steps,list) and len(steps) == len(lineage),
           "Predictive KL lost a confirmed public refinement")
    parent = quotient["classes"]
    parent_event = None
    for stage,step in zip(lineage,steps,strict=True):
        insist(step["event"] == stage["event"] and step["parent_event"] == parent_event,
               "Predictive KL changed the public refinement confirmation order")
        child = stage["quotient"]["classes"]
        parents = [set() for _ in range(max(child)+1)]
        for p,c in zip(parent,child,strict=True):
            parents[c].add(p)
        insist(all(len(p) == 1 for p in parents) and len(parents) == max(parent)+2,
               "Predictive KL did not use consecutive nested public partitions")
        children = [[i for i,p in enumerate(parents) if p == {group}] for group in range(max(parent)+1)]
        groups = output_partition_fibres(dict(position=quotient["position"],classes=child),dimensions)
        left = [log_sum(prior[i] for i in group) for group in groups]
        right = [log_sum(posterior[i] for i in group) for group in groups]
        left_parent = [log_sum(left[i] for i in group) for group in children]
        right_parent = [log_sum(right[i] for i in group) for group in children]
        checked_conditional_kl(left,right,children,left_parent,right_parent,step["conditional"])
        parent,parent_event = child,stage["event"]


def checked_predictive_change(prediction, prior, posterior, record, *, aligned_views=None):
    targets = prediction["targets"]
    dimensions = [len(t["domain"]) for t in targets]
    fine = checked_distribution_kl(prior, posterior, record["prediction"])
    response = next((i for i, t in enumerate(targets) if t["id"] == "public-action-response"
                     and t["kind"] == "response" and t["domain"] == [0, 1, 2, 3]), None)
    quotient = {"position":response, "classes":[0,0,1,1]} if response is not None else None

    def check_partition(mapping, projection):
        fibres = output_partition_fibres(mapping, dimensions)
        prior_coarse = [log_sum(prior[i] for i in group) for group in fibres]
        post_coarse = [log_sum(posterior[i] for i in group) for group in fibres]
        broad = checked_distribution_kl(prior_coarse, post_coarse, projection["outcome"])
        within = checked_conditional_kl(prior,posterior,fibres,prior_coarse,post_coarse,projection["conditional"])
        if within is not None:
            insist(close(fine,broad+within), "Predictive KL did not decompose on the frozen partition")

    if quotient is None:
        insist(record["projection"] is None, "Predictive update used an unrelated output quotient")
    else:
        projection = record["projection"]
        insist(projection["quotient"] == quotient, "Predictive divergence changed its public response quotient")
        check_partition(quotient, projection)
    checked_public_refinement_kl(prediction,quotient,dimensions,prior,posterior,record)
    if aligned_views is None and "output_partitions" not in prediction:
        insist("projections" not in record, "Learned predictive views were not frozen")
        return
    views = frozen_predictive_partitions(prediction, quotient) if aligned_views is None else aligned_views
    if aligned_views is None:
        insist(prediction["output_partitions"] == views, "Frozen predictive views moved to different receipt ports")
    for mapping, projection in zip(views, record["projections"], strict=True):
        insist(projection["mapping"] == mapping, "Predictive divergence changed a frozen output partition")
        check_partition(mapping, projection)


def aligned_circuit_fit_design(ticket, previous, job):
    schema = job["schema"]
    by_name = {(v["phase"],v["kind"],v["id"]): i for i,v in enumerate(schema)}
    evidence = [None]*len(schema)
    random = []
    conditions = ticket.get("conditions")
    previous_columns = previous["posterior_contract"]["before"]
    if conditions is None or "random" not in ticket or len(conditions) != len(previous_columns):
        return {"status":"original_design_unavailable"}
    for i,(value,old_column) in enumerate(zip(conditions,previous_columns,strict=True)):
        if value is None:
            continue
        old = previous["schema"][old_column]
        j = by_name.get((old["phase"],old["kind"],old["id"]))
        original_value = old["domain"][value]
        if j is None or original_value not in schema[j]["domain"]:
            return {"status":"original_condition_unaligned","condition":old["id"]}
        evidence[j] = schema[j]["domain"].index(original_value)
        if i in ticket["random"]:
            random.append(j)
    if len(random) != len(ticket["random"]):
        return {"status":"original_random_condition_unaligned"}
    positions, columns, order = [], [], []
    for i,old in enumerate(ticket["targets"],1):
        j = by_name.get((old["phase"],old["kind"],old["id"]))
        if j is not None and len(old["domain"]) == len(schema[j]["domain"]) and all(
                v in schema[j]["domain"] for v in old["domain"]):
            positions.append(i)
            columns.append(j+1)
            order.append([schema[j]["domain"].index(v)+1 for v in old["domain"]])
    if not positions:
        return {"status":"no_common_output_carrier"}
    return dict(status="aligned",evidence=evidence,random=sorted(random),positions=positions,columns=columns,domain_order=order)


def checked_circuit_fit_comparison(ledger, blob, report, values):
    job = report["job"]
    source = job.get("comparison_source")
    result = report.get("predictive_comparison")
    if source is None:
        insist(result is None, "A refit comparison has no original forecast")
        return False
    if result is None and report["state"] in ("queued","working"):
        return False
    eid = source["event"]
    event, _ = ledger[eid]
    decision, check, *_ = values(eid)
    ticket = decision["circuit_prediction"]
    old = blob(ticket["model_ref"])
    feedback = blob(source["feedback"])
    insist(eid in (r["event"] for r in job["samples"]) and eid not in old["job"]["construction_events"]
           and all(ledger[read][0]["sequence"] < event["sequence"] for read in
                   (*old["job"]["construction_events"], *ticket["weight_events"]))
           and feedback == check["circuit_prediction_feedback"]
           and (feedback["event"],feedback["model_ref"]) == (eid,ticket["model_ref"])
           and feedback["qualification"] == "frozen_forecast_on_confirmed_intervention"
           and ticket["digest"] == digest({k:v for k,v in ticket.items() if k!="digest"})
           and ticket["provenance"] == "live_decision"
           and ticket["targets"] == [old["job"]["schema"][i-1] for i in old["job"]["targets"]]
           and (ticket["digest"],ticket["before_ref"],ticket["command"],ticket["action"]) ==
               (feedback["prediction"],event["before_ref"],event["command_ref"],event["action"]),
           "A refit comparison moved away from its original confirmed design")
    if "change_log_ratio" in source:
        from tests.bench.v14_surprise_evidence import checked_surprise

        checked_surprise(ticket, feedback, decision)
        score = feedback["surprise"]["entries"]["bayes_factor"]
        value = source["change_log_ratio"]
        insist(job.get("output_revision") is None and score["status"] == "qualified" and score["unit"] == "log_ratio"
               and type(value) in (int, float) and math.isfinite(value) and value > 0 and value == score["value"],
               "Response refit changed its qualified change evidence")
    proof = dict(event=eid,feedback=source["feedback"],forecast=ticket["digest"],fit=report["id"],
                 fit_cutoff=job["snapshot"],old_model=ticket["model_ref"],before=ticket["before_ref"],
                 command=ticket["command"],unit="nats")
    insist(result and all(result.get(k)==v for k,v in proof.items()),"A refit comparison changed its fit or frozen design")
    aligned = aligned_circuit_fit_design(ticket,old["job"],job)
    if aligned["status"] != "aligned":
        insist(result == {**proof, **aligned}, "An unaligned refit acquired a comparable output domain")
        return False
    insist(result["aligned"] == aligned, "Refit prediction read another input, output schema or covariate")
    if result["status"] != "compared":
        insist(result["status"] in ("original_prediction_unresolved","all_refitted_members_refuted","refitted_members_unresolved",
               "refitted_condition_excluded","refitted_prediction_unresolved") and "prediction" not in result,
               "An unresolved refit acquired a predictive comparison")
        return False

    def read(member, evidence, targets, random):
        stored = blob(member["artifact"])["artifact"]
        post = blob(member["posterior"])
        insist(member["parameter_status"]=="qualified" and post["status"]=="qualified", "Unqualified fit supplied predictive KL")
        return stored, enumerated(stored,post,evidence,targets,random)

    original = old["job"]
    dimensions = [len(t["domain"]) for t in ticket["targets"]]
    before = []
    evidence = ticket["conditions"]+[None]*(len(original["schema"])-len(ticket["conditions"]))
    for m in ticket["members"]:
        if m["weight_status"] == "excluded":
            continue
        _, values_read = read(old["members"][m["id"]],evidence,[t-1 for t in original["targets"]],ticket["random"])
        insist(values_read is not None and m["weight_status"]=="supported", "Original fit comparison discarded unresolved evidence")
        before.append((m["log_weight"],values_read[3]))
    keep = aligned["positions"]
    fibres = coordinate_fibres(dimensions,[i-1 for i in keep])
    prior = [log_sum(w+row[i] for i in group for w,row in before) for group in fibres]

    after = {}
    excluded = []
    conflicts = [s["identity"] for s in job["structures"]
                 if report["members"][s["identity"]]["status"] == "conflict"]
    insist(result["conflicts"] == conflicts,"Reported refit changed its structural exclusions")
    columns = [t-1 for t in aligned["columns"]]
    for s in job["structures"]:
        identity = s["identity"]
        if identity in conflicts:
            continue
        artifact, values_read = read(report["members"][identity],aligned["evidence"],columns,aligned["random"])
        if values_read is None:
            fixed = [None if i in aligned["random"] else v for i,v in enumerate(aligned["evidence"])]
            insist(aligned["random"] and admitted(artifact["structure"],fixed) and
                   not admitted(artifact["structure"],aligned["evidence"]), "Refit omitted an unresolved conditional member")
            excluded.append(identity)
            continue
        score = s.get("log_prior", math.log(s["prior"])) + (values_read[2] if aligned["random"] else 0.0)
        after[identity] = (score,values_read[3])
    norm = log_sum(score for score,_ in after.values())
    expected_ids = [s["identity"] for s in job["structures"] if s["identity"] not in conflicts]
    insist([m["id"] for m in result["members"]]==expected_ids,"Refit silently dropped a competing structure")
    for m in result["members"]:
        identity = m["id"]
        published = report["members"][identity]
        insist((m["parameters"],m["posterior_ref"]) == (published["parameters"],published["posterior"]),
               "Refit used another parameter checkpoint")
        if identity in excluded:
            insist(m["log_weight"] is None and m["weight_status"]=="excluded","Refit included a refuted random observation")
        else:
            insist(m["weight_status"]=="supported" and close(m["log_weight"],after[identity][0]-norm),
                   "Refitted model reused later prospective scores or lost the original random weights")
    used = result["members"]
    scope = digest(dict(job=report["id"],members=[[m["id"],m["parameters"],m["posterior_ref"]] for m in used]))
    version = digest(dict(generation=scope,weights=[[m["id"],m["log_weight"],m["weight_status"]] for m in used],
                          prior_events=[]))
    insist(result["weight_version"]==version,"Refit weight version changed its published member set")
    refitted = []
    for assignment in itertools.product(*aligned["domain_order"]):
        cell = 0
        for i,value in enumerate(assignment):
            cell = cell*len(aligned["domain_order"][i])+value-1
        refitted.append(log_sum(w-norm+row[cell] for w,row in after.values()))
    targets = [ticket["targets"][i-1] for i in keep]
    insist(result["scope"]=="refitted_prediction_on_original_input" and result["targets"]==targets
           and all(close(a,b) if math.isfinite(a) else b is None
                   for expected,reported in ((prior,result["before_prediction"]),(refitted,result["after_prediction"]))
                   for a,b in zip(expected,reported,strict=True)),
           "A refit prediction changed its original design or normalized output mass")
    maps = ticket.get("output_partitions")
    if maps is not None and len(keep) < len(dimensions):
        retained = []
        for mapping in maps:
            labels = {}
            for group,cells in enumerate(output_partition_fibres(mapping,dimensions)):
                labels.update(dict.fromkeys(cells,group))
            fibres_measures = [{labels[i] for i in group} for group in fibres]
            if all(len(s)==1 for s in fibres_measures):
                projected = {"classes":[next(iter(s)) for s in fibres_measures]}
                if projected not in retained:
                    retained.append(projected)
        maps=retained
    checked_predictive_change(dict(ticket,targets=targets),prior,refitted,result,aligned_views=maps)
    return True


def checked_postdictive_update(prediction, actual, member_logs, record):
    active = [m for m in prediction["members"] if m["weight_status"] != "excluded"]
    targets = prediction["targets"]
    qualified = active and all(
        m["weight_status"] == "supported" and m["id"] in member_logs
        and all(not supported or log_mass is not None and math.isfinite(log_mass)
                for supported, log_mass in zip(m["forecast"]["structural_support"],
                                               m["forecast"]["log_probabilities"], strict=True))
        for m in active)
    if (not qualified or not any(v is not None for v in actual)
            or any(v is not None and v not in t["domain"] for v, t in zip(actual, targets, strict=True))):
        insist(record is None, "Unresolved frozen designs acquired a predictive update score")
        return False
    outputs = list(itertools.product(*(t["domain"] for t in targets)))
    observed = [i for i, row in enumerate(outputs)
                if all(v is None or v == y for v, y in zip(actual, row, strict=True))]
    before = [m["log_weight"] for m in active]
    components = [member_logs[m["id"]] for m in active]
    updated = [w + log_sum(row[i] for i in observed) for w, row in zip(before, components, strict=True)]
    normalizer = log_sum(updated)
    if not math.isfinite(normalizer):
        insist(record is None, "An unsupported receipt acquired an updated predictive distribution")
        return False
    after = [a - normalizer for a in updated]
    insist(record and record["scope"] == "structure_update_with_frozen_parameter_estimates"
           and record["unit"] == "nats", "Qualified frozen weight update is missing")
    for m, w, r in zip(active, after, record["members"], strict=True):
        insist(r["id"] == m["id"] and (close(w, r["log_weight"]) if math.isfinite(w) else r["log_weight"] is None),
               "Post-observation structure weight did not follow from the original frozen member")

    def mixture(weight):
        return [log_sum(w + row[i] for w, row in zip(weight, components, strict=True)) for i in range(len(outputs))]

    checked_distribution_kl(before, after, record["structure"])
    checked_predictive_change(prediction, mixture(before), mixture(after), record)
    return True


def checked_receipt_predictive_change(prediction, original, conditioned, structure_update, record):
    if not prediction.get("receipt_parameter_conditioning") or structure_update is None:
        insist(record is None, "A receipt acquired a predictive parameter update without a qualified original design")
        return False
    scope = "structure_and_parameters_on_original_input"
    after = [(m["id"],m["log_weight"]) for m in structure_update["members"] if m["log_weight"] is not None]
    missing = [identity for identity,_ in after if identity not in conditioned]
    if missing:
        insist(record == dict(status="unresolved_parameter_prediction",scope=scope,unavailable=missing,unit="nats"),
               "An incomplete parameter prediction was normalized over a subset of members")
        return False
    insist(record and record["scope"] == scope and record["status"] == "supported" and record["unit"] == "nats" and
           record["parameter_measure"] == "receipt_conditioned_frozen_posterior_draws",
           "Qualified draws lost their full predictive parameter comparison")
    before = [(m["id"],m["log_weight"]) for m in prediction["members"] if m["weight_status"] == "supported"]
    width = math.prod(len(t["domain"]) for t in prediction["targets"])
    prior = [log_sum(w+original[identity][i] for identity,w in before) for i in range(width)]
    posterior = [log_sum(w+conditioned[identity][i] for identity,w in after) for i in range(width)]
    checked_predictive_change(prediction,prior,posterior,record)
    return True


def checked_structure_reference(hypothesis, active, job, random, member_logs, conditioning, *, uniform=False):
    priors = {} if uniform else {
        s["identity"]: s["log_prior"] if "log_prior" in s else math.log(s["prior"]) for s in job["structures"]
    }
    blocked = next((m for m in active if m["id"] not in member_logs or m["weight_status"] != "supported"), None)
    if blocked is not None:
        insist(hypothesis == {"status": "reset_member_unresolved", "member": blocked["id"]},
               "The structure reference omitted an unresolved member")
        return None
    prior = [priors.get(m["id"], 0.0) + (conditioning[m["id"]] if random else 0.0) for m in active]
    normalizer = log_sum(prior)
    alternative = [v - normalizer for v in prior]
    reason = ("reset_condition_unresolved" if not active else
              "reset_weight_numeric_unknown" if any(math.exp(v) == 0 for v in alternative) else None)
    if reason is not None:
        insist(hypothesis == {"status": reason}, "An undefined structure reference supplied weights")
        return None
    kind = "uniform_structures_with_shared_parameters" if uniform else "reset_prospective_structure_scores"
    insist(hypothesis["status"] == "declared" and hypothesis["kind"] == kind,
           "A qualified hypothesis lost its frozen definition")
    for m, v, h in zip(active, alternative, hypothesis["members"], strict=True):
        insist((h["id"], h["posterior"]) == (m["id"], m["posterior_ref"]) and close(h["log_weight"], v),
               "The frozen reference differs from its original structure probabilities or parameter checkpoint")
    return alternative


def checked_change_comparison(prediction, job, actual, member_logs, conditioning, excluded_by_random, record, *, unread=()):
    hypothesis = prediction.get("change_hypothesis")
    if hypothesis is None or not prediction["weight_events"]:
        insist(record is None and (hypothesis is None or hypothesis == {"status": "no_prospective_weight_evidence"}),
               "Change comparison used unavailable prospective weights")
        return False
    active = [m for m in prediction["members"] if m["id"] not in excluded_by_random]
    alternative = checked_structure_reference(hypothesis,active,job,prediction["random"],member_logs,conditioning)
    if alternative is None:
        insist(record is None, "A missing structure reference supplied a change score")
        return False
    targets = prediction["targets"]
    positions = sorted((i for i, value in enumerate(actual) if value is not None),
                       key=lambda i: (targets[i]["kind"] != "response", i))
    missing = ("receipt_unresolved" if not positions else
               "outside_frozen_output_domain" if any(actual[i] not in targets[i]["domain"] for i in positions)
               else "bounds_on_frozen_member_estimates" if any(
                   supported and lp is None for m in active for supported, lp in zip(
                       m["forecast"]["structural_support"], m["forecast"]["log_probabilities"], strict=True))
               else None)
    if missing:
        insist(record == {"status": missing}, "Unresolved receipts or weights acquired change scores")
        return False
    outputs = list(itertools.product(*(t["domain"] for t in targets)))
    def mixed(weights):
        return [log_sum(weight+member_logs[m["id"]][i] for weight, m in zip(weights, active, strict=True))
                for i in range(len(outputs))]
    old, reset = mixed([m["log_weight"] for m in active]), mixed(alternative)

    def verify(got, child, parent):
        a, b = (log_sum(logs[i] for i in child) for logs in (old, reset))
        if a == b == -math.inf:
            insist(got["status"] == "both_structural_zero" and all(got[k] is None for k in
                   ("old", "changed", "log_bayes_factor", "increment")),
                   "An observation with zero likelihood for both hypotheses acquired a Bayes factor")
            return "both_structural_zero"
        pa, pb = (log_sum(logs[i] for i in parent) for logs in (old, reset))
        insist(got["status"] == "finite_estimate" and close(got["old"], a) and close(got["changed"], b)
               and close(got["log_bayes_factor"], b-a) and close(got["increment"], (b-pb)-(a-pa)),
               "The change Bayes factor used different inputs, support or conditioning")
        return "finite_estimate"

    whole = list(range(len(outputs)))
    parent = whole
    insist(record and len(record["layers"]) == len(positions), "Change comparison failed to cover the nested observation")
    status = None
    for at, layer in enumerate(record["layers"], 1):
        prefix = positions[:at]
        insist(layer["positions"] == [i+1 for i in prefix], "The change comparison altered the nested observation")
        child = [j for j in parent if outputs[j][prefix[-1]] == actual[prefix[-1]]]
        status = verify(layer, child, parent)
        parent = child
    insist(record["status"] == status and record["unit"] == "nats", "Change comparison coverage differs")
    from tests.bench.v14_surprise_evidence import checked_change_probability

    checked_change_probability(prediction, record)
    response = next((i for i, t in enumerate(targets) if t["id"] == "public-action-response"
                     and t["kind"] == "response" and t["domain"] == [0, 1, 2, 3]), None)
    coarse = record["coarse"]
    if response not in positions:
        insist(coarse is None, "Unobserved outcomes acquired a change score")
    else:
        terminal = actual[response] in (2,3)
        group = [2,3] if terminal else [0,1]
        insist(coarse["fiber"] == {"position": response+1, "values": group,
                                 "meaning": "advancement_or_failure" if terminal else "local_response"},
               "Change comparison used a different public outcome mapping")
        public = [j for j in whole if outputs[j][response] in group]
        joint = [j for j in public if all(outputs[j][i] == actual[i] for i in positions if i != response)]
        verify(coarse["event"], public, whole)
        verify(coarse["joint_given_public"], joint, public)
        verify(coarse["exact_given_joint"], parent, joint)
    if prediction.get("projection_mass_contract") == 1:
        support={i for i,mass in enumerate(old) if math.isfinite(mass)}
        checked_mapped_observation(prediction,actual,record.get("mapped"),verify,change=True,support=support,unread=unread)
    return True


def checked_confidence_comparison(prediction, job, actual, member_logs, conditioning, excluded_by_random, feedback):
    from tests.bench.v14_surprise_evidence import extended_surprise, shared_confidence_parameters

    references = prediction.get("confidence_references")
    record = feedback.get("confidence_comparison")
    if references is None:
        insist(record is None, "A confidence comparison had no frozen reference")
        return False
    active = [m for m in prediction["members"] if m["id"] not in excluded_by_random]
    extended = extended_surprise(prediction)
    targets = prediction["targets"]
    support = feedback["mass_status"] != "unresolved"
    cells = [i for i, row in enumerate(itertools.product(*(t["domain"] for t in targets)))
             if all(v is None or v == y for v,y in zip(actual,row,strict=True))] if support else ()
    verified = False
    for label in ("uniform","reset"):
        reference = references[label]
        weights = checked_structure_reference(reference,active,job,prediction["random"],member_logs,conditioning,
                                              uniform=label=="uniform")
        if not support:
            insist(record is None,"An unresolved original forecast acquired confidence scores")
            continue
        insist(record is not None, "A qualified original forecast lost its declared confidence references")
        got = record[label]
        if weights is None:
            insist(got is None,"Confidence correction skipped unknown reference members")
            continue
        posterior = [w + log_sum(member_logs[m["id"]][i] for i in cells)
                     for w,m in zip(weights,active,strict=True)]
        probability = log_sum(posterior)
        if probability == -math.inf:
            insist(got == {"status":"zero_observation_support"}, "A zero likelihood acquired confidence weights")
            continue
        excluded = [i for i,p in enumerate(posterior,1) if p==-math.inf]
        structure = got["structure"]
        insist(got["reference"]==reference["kind"] and got["unit"]=="nats" and close(got["log_probability"],probability),
               "Confidence comparison changed references or its observation")
        insist(structure["outside"]==excluded,"Confidence comparison lost excluded original support")
        bayesian = feedback.get("bayesian_update") or {}
        parameter = None if extended and excluded else bayesian.get("parameter")
        insist((got["conditional_parameter_kl"] is None if parameter is None else
                close(got["conditional_parameter_kl"],parameter)), "Confidence correction changed the shared parameter law")
        if excluded:
            infinite = "positive_infinity" if extended else None
            joint = extended and shared_confidence_parameters(active, reference)
            insist(got["status"]==structure["status"]=="support_excluded" and structure["kl"]==infinite
                   and got["structural_and_parameter_kl"] == (infinite if joint else None)
                   and got["joint_qualification"] == ("marginal_support_excluded" if joint else None),
                   "Confidence divergence lost the original structural exclusion or parameter scope")
        else:
            expected = max(0.,math.fsum(m["weight"]*(m["log_weight"]-(w-probability))
                                       for m,w in zip(active,posterior,strict=True)))
            insist(got["status"]==structure["status"]=="finite_estimate" and close(structure["kl"],expected),
                   "Structure confidence divergence differs from conditioning the frozen reference")
            if parameter is None:
                insist(got["structural_and_parameter_kl"] is None and got["joint_qualification"] is None,
                       "An unknown parameter divergence acquired a joint score")
            else:
                insist(close(got["structural_and_parameter_kl"],expected+parameter) and
                       got["joint_qualification"]==bayesian["status"],
                       "Structure and parameter confidence divergence does not follow the conditional chain")
        verified = True
    return verified


def checked_parameter_update(member, outcome, matching, store_model, chain, evidence, targets, random, cache, key,
                             *, repeat_prediction):
    record = outcome["parameter_update"]
    metrics = member["forecast"] if len(matching) == 1 else outcome.get("direct")
    source = (metrics or {}).get("conditional_parameter_updates")
    index = matching[0] if len(matching) == 1 else 0
    expected = None if source is None or source[index] is None else {**source[index], "posterior": member["posterior_ref"]}
    insist(expected == record, "Conditional parameter update changed its original posterior or observed event")
    receipt = (outcome.get("direct") or {}).get("receipt_prediction")
    insist(repeat_prediction or receipt is None, "An unfrozen receipt update changed parameter predictions")
    if record is None and receipt is None:
        return
    identifier=("parameter_update",key,tuple(matching),receipt is not None)
    if identifier not in cache:
        cache[identifier]=enumerated(store_model["artifact"],chain,evidence,targets,random,event_cells=matching,
                                     repeat_prediction=receipt is not None)
    measured=cache[identifier][6]
    insist(measured is not None,"An impossible event received a finite parameter update")
    if record is not None:
        mean, kl, draws, error, diagnostic=measured
        checked_error = record["mcse_nats"] is None if error is None else close(error,record["mcse_nats"])
        insist(close(mean,record["expected_log_probability"]) and close(kl,record["kl"])
               and draws==record["draws"] and diagnostic==record["diagnostic_status"] and checked_error,
               "Parameter update differs from log expectations on the original draws")
    if receipt is None:
        return
    logs,n,ess,qualified = cache[identifier][7]
    insist(receipt["draws"]==n and (ess is None or close(ess,receipt["weight_ess"])),
           "Receipt-conditioned prediction changed the frozen draw population")
    if not qualified:
        insist(receipt["status"]=="unknown" and receipt["log_probabilities"] is None,
               "Unqualified receipt reweighting supplied a predictive distribution")
        return
    insist(receipt["status"]=="supported" and all(
        close(p,q) if math.isfinite(p) else q is None for p,q in zip(logs,receipt["log_probabilities"],strict=True)),
        "Receipt-conditioned prediction differs from reweighting the original draws")
    return logs


def checked_mixed_bayesian_update(prediction, feedback):
    predictive=feedback["postdictive_update"]
    reported=feedback["bayesian_update"]
    if predictive is None:
        insist(reported is None, "An unqualified design received a Bayesian comparison")
        return False
    structure=predictive["structure"]
    scope="structure_and_parameters_before_to_after_conditioning"
    if structure["status"]=="support_excluded":
        insist(reported==dict(scope=scope,status="support_excluded",kl=None,structure=None,parameter=None,unit="nats"),
               "A structurally impossible update was reported as finite")
        return True
    measures=[(m["weight"],o["parameter_update"]) for m,o in zip(prediction["members"],feedback["members"],strict=True)
              if m["weight_status"]=="supported" and m["weight"]>0]
    if any(value is None for _,value in measures):
        insist(reported is None, "A joint Bayesian comparison discarded unknown parameter mass")
        return False
    parameter=math.fsum(w*value["kl"] for w,value in measures)
    status=("finite_draw_comparison" if any(v["diagnostic_status"]=="unqualified" for _,v in measures)
            else "finite_posterior_estimate")
    insist(reported and reported["scope"]==scope and reported["unit"]=="nats"
           and reported["status"]==status and close(reported["structure"],structure["kl"])
           and close(reported["parameter"],parameter) and close(reported["kl"],structure["kl"]+parameter),
           "Joint Bayesian divergence does not follow the original structure and parameter weights")
    return True


def binary_marginals(targets, actual, weights, rows):
    """Positive-class mass of each declared binary coordinate in the joint law."""
    sizes = [len(t["domain"]) for t in targets]
    width = math.prod(sizes)
    if (not weights or any(not math.isfinite(v) or v < 0 for v in weights)
            or not close(math.fsum(weights), 1.) or len(weights) != len(rows)):
        return {}
    if not any(s == 2 for s in sizes):
        return {}
    if any(len(row) != width for row in rows):
        raise ValueError("A joint forecast changed the original target domain")
    mixture = [math.fsum(w*row[j] for w, row in zip(weights, rows, strict=True)) for j in range(width)]
    if any(not math.isfinite(v) or v < 0 for v in mixture) or not close(math.fsum(mixture), 1.):
        raise ValueError("Incomplete probability mass in a frozen forecast")
    result = {}
    for i, (size, observed) in enumerate(zip(sizes, actual, strict=True)):
        if size != 2:
            continue
        domain = targets[i]["domain"]
        stride = math.prod(sizes[i+1:])
        probability = math.fsum(v for j, v in enumerate(mixture) if j // stride % 2)
        success = int(observed == domain[1]) if observed is not None and observed in domain else None
        result[i] = dict(probability=probability, outcome=success)
    return result


def circuit_observation(public, ledger, blob, eid, p, feedback, values, cache, *, binary_audit=False):
    from tests.bench.v14_surprise_evidence import checked_frozen_change_rate, checked_surprise, extended_surprise

    extended = extended_surprise(p)
    event, _ = ledger[eid]
    insist(p["digest"] == digest({k:v for k,v in p.items() if k!="digest"}) and
           (p["before_ref"],p["command"],p["action"],p["digest"],p["weight_version"]) ==
           (event["before_ref"],event["command_ref"],event["action"],feedback["prediction"],feedback["weight_version"]),
           "Circuit forecast does not match its public receipt")
    session_key=("circuit_public_output_version", public)
    if session_key not in cache:
        session=public/"learning/session.json"
        cache[session_key]=load(session).get("cognitive_closure_version",0) if session.is_file() else 0
    public_output_contract=p.get("public_output_contract",1)
    insist(type(public_output_contract) is int and public_output_contract in (1,2) and
           (p["provenance"]!="live_decision" or cache[session_key]<32 or public_output_contract==2),
           "Circuit forecast lost its session's public output contract")
    config_path = public / "agent.toml"
    config_key = ("circuit_change_config", config_path)
    if config_key not in cache:
        cache[config_key] = tomllib.loads(config_path.read_text()) if config_path.is_file() else {}
    checked_frozen_change_rate(p, cache[config_key])
    report = blob(p["model_ref"])
    job = report["job"]
    if public_output_contract==2:
        checked_public_output_scope(p,report,ledger[event["before_ref"]][1])
    if report["id"] not in cache:
        cache[report["id"]] = training(public,ledger,blob,report,values)
    check_circuit_history(ledger,job,p)
    fit_key=("fit_comparison",p["model_ref"])
    if fit_key not in cache:
        cache[fit_key] = checked_circuit_fit_comparison(ledger,blob,report,values)
    fit_sources = set(job["construction_events"]) | set(p["weight_events"]) | set(p.get("effect_history",()))
    sources = fit_sources | set(p["reads"])
    insist(all(ledger[e][0]["sequence"] < event["sequence"] for e in sources), "Future leakage in model or weights")
    decision,check,_,effects = values(eid)
    sources = {ref for s in decision.get("control_experiment_sources",()) for ref in s["reads"]}
    if sources:
        dispatch=load(public/"predictions"/(event["command_ref"]+".json"))
        insist(sources<=set(dispatch.get("event_reads",())) and
               all(ledger[ref][0]["sequence"]<event["sequence"] for ref in sources),
               "An output experiment used a future or undeclared prepared control read")
    actual = [raw_class(ledger,eid) if t["kind"] == "response" else effects.get(t["id"]) for t in p["targets"]]
    insist(feedback["actual"] == actual and feedback["event"] == eid and feedback["model_ref"] == p["model_ref"],
           "Forecast feedback differs from raw result")
    confirmed=set()
    unread=checked_control_output_reads(p,decision,check,feedback,actual,eid,confirmed=confirmed,
        readable=not output_reads_need_window(p) or control_output_readable(ledger,event))
    observed=any(x is not None for x in actual)
    outside=any(y is not None and y not in t["domain"] for y,t in zip(actual,p["targets"],strict=True))
    partial, w, rows, verified, zero_denominator = False, [], [], [], []
    targets = [i-1 for i in job["targets"]]
    evidence = p["conditions"] + [None]*(len(job["dimensions"])-len(p["conditions"]))
    joint=job.get("format")=="frozen-response-fit/v4"
    if joint:
        phase=public_phase_contract(job["schema"])
        insist(p["posterior_contract"]==job["posterior_contract"]==phase and len(p["conditions"])==len(phase["before"])
               and set(p["random"])<=set(phase["before"]) and set(targets)<=set(phase["receipt"]),
               "Prospective forecast conditioned on a receipt variable")
    posterior_used = False
    weight_unknown=[]
    conditioning={}
    enumerated_members={}
    conditioned_members={}
    excluded_by_random=set()
    parameter_info=[]
    projected=[]
    alternative=()
    reduced={}
    effect_contract=p.get("effect_projection_contract")
    parent,effect_children=effect_projection_columns(p["targets"],effect_contract or 1)
    coordinate_projections=(parent,*effect_children.values()) if effect_contract in (1,2,3) else ()
    if effect_contract in (5,6,7,8):
        checked_effect_history(p,ledger,values,cache,blob)
    effect_plan=planned_effect_refinements(p,decision,values) if effect_contract in (4,5,6,7,8) else None
    dimensions=[len(t["domain"]) for t in p["targets"]]
    query_fibres=tuple(dict.fromkeys(
        tuple(map(tuple,output_partition_fibres(view["mapping"],dimensions)))
        for view in [*frozen_effect_query_views(p,decision), *frozen_semantic_views(p,decision)]
    )) if "query_views" in p and p["declared_model_information"] is not None else ()
    if effect_plan is not None:
        query_fibres=tuple(dict.fromkeys((*query_fibres,effect_plan[1],*(g for _,_,g in effect_plan[4]))))
    parameter_marginals={}
    effect_marginals={k:[] for k in coordinate_projections}
    insist(coordinate_projections or effect_plan is not None or all(v is None for v in (p.get("effect_abstraction"),p.get("effect_refinement_tests"),
           feedback.get("effect_refinement"),feedback.get("effect_observation"))),
           "Effect abstraction has no frozen projection contract")
    quotient_loss=p.get("public_outcome_loss")
    quotient=None
    if quotient_loss is not None:
        response, = (i for i,t in enumerate(p["targets"]) if t["id"]=="public-action-response"
                     and t["kind"]=="response" and t["domain"]==[0,1,2,3])
        insist(quotient_loss["quotient"]=={"position":response,"classes":[0,0,1,1]},
               "Forecast quotient does not represent the original public outcome classes")
        quotient=(response,(0,0,1,1))
        candidates=((response,(0,1,2,2)),(response,(0,0,1,2)))
        if public_output_contract==2:
            alternative=(*candidates,(response,(0,1,2,3)))
            reduced={q:[] for q in alternative}
        elif any(r.get("quotient",{}).get("classes") in ([0,1,2,2],[0,0,1,2])
               for m in p["members"] for r in m["forecast"].get("projections",())):
            alternative=candidates
            reduced={q:[] for q in alternative}
    insist(alternative or not (p.get("output_abstraction") or p.get("output_refinement_tests") or
                              feedback.get("output_refinement") or feedback.get("output_observation")),
           "Output abstraction has no original projected posterior draws")
    structures={s["identity"]:s["tree"] for s in job["structures"]}
    parameter_update = feedback["format"] in ("circuit-feedback/v5","circuit-feedback/v6")
    if "construction_conflicts" in p:
        removed=set(p["construction_conflicts"])
        remaining=[m["id"] for m in p["members"]]
        insist(len(remaining)==len(set(remaining)) and set(remaining)==structures.keys()-removed
               and removed=={i for i,m in report["members"].items() if m["status"]=="conflict"},
               "Frozen designs omitted a declared competitor without a construction conflict")
        for i in removed:
            proof=report["members"][i].get("result") or {}
            contradicted=[s["event"] for s in job["samples"] if not admitted(structures[i],s["values"])]
            insist(contradicted and set(contradicted)==set(proof.get("read_events",()))
                   and proof.get("reason")=="outside_declared_structural_support",
                   "Declared construction conflict lacks matching observed impossibilities")
    for member, outcome in zip(p["members"],feedback["members"],strict=True):
        if parameter_update and outcome["status"] != "scored":
            insist(outcome["parameter_update"] is None, "An unresolved member received a conditional parameter update")
        m = report["members"].get(member["id"],{})
        if m.get("status","unfinished")=="unfinished":
            insist(member["id"]==outcome["id"] and member["id"] in structures
                   and member["parameters"]==m.get("parameters") and member["forecast"]=={
                       "status":"unknown","reason":"unfinished_point_fit"}
                   and outcome["status"] in ("unknown","out_of_domain")
                   and any(row["id"]==member["id"] for row in p["unresolved"])
                   and feedback["accuracy"] is None and feedback["log_probability"] is None
                   and not feedback["structure_growth"] and p["declared_model_information"] is None,
                   "An unfinished point fit disappeared from the frozen distribution or earned a score")
            partial=True
            continue
        stored = blob(m["artifact"])
        insist(stored["events"] == [s["event"] for s in job["samples"]] and member["parameters"] == m["parameters"] ==
               stored["parameter_sha256"] and member["id"]==outcome["id"], "Foreign circuit member")
        if joint:
            insist(member["parameter_status"]==m.get("parameter_status","unfinished")
                   and member["parameter_checkpoint"]==m.get("posterior"),
                   "Member checkpoint disappeared from the frozen forecast")
            if member["parameter_status"]!="qualified":
                insist(member["forecast"]["status"] in ("unknown","out_of_domain","revoked_in_scope")
                       and member["posterior_ref"] is None and outcome["status"] in ("unknown","out_of_domain","already_revoked"),
                       "An unfinished parameter member was treated as a fitted probability")
        mass_status=member.get("weight_status","supported" if member["weight"] else "excluded")
        if mass_status=="excluded" and member["forecast"]["status"]=="revoked_in_scope":
            continue
        if mass_status=="conditioning_unknown":
            insist(member["weight"] is None and member["log_weight"] is None and p["random"]
                   and any(x["id"]==member["id"] and x["status"]=="conditioning_unknown" for x in p["unresolved"]),
                   "Unevaluated random evidence gave a precise member weight")
            partial=True
        elif mass_status=="numeric_unknown":
            insist(member["weight"] is None and (member["log_weight"] is None or math.exp(member["log_weight"])==0.0)
                   and any(x["id"]==member["id"] and x["status"]=="numeric_unknown" for x in p["unresolved"]),
                   "Unrepresentable positive posterior mass was credited as a zero")
            weight_unknown.append(member["id"])
            partial=True
        forecast = member["forecast"]
        if forecast["status"]=="revoked_in_scope":
            expected_status="already_revoked"
        elif outside or forecast["status"]=="out_of_domain":
            expected_status="out_of_domain"
        elif not observed or forecast["status"]!="supported":
            expected_status="unknown"
        else:
            expected_status=None
        if expected_status is not None:
            insist(outcome["status"]==expected_status and outcome["log_probability"] is None,
                   "Unavailable circuit event received a different member disposition")
        if forecast["status"]!="supported":
            if forecast["status"]=="excluded_by_evidence":
                structure=stored["artifact"]["structure"]
                fixed=[None if i in p["random"] else v for i,v in enumerate(evidence)]
                insist(p["random"] and admitted(structure,fixed) and not admitted(structure,evidence),
                       "A member with positive random-evidence support was excluded from conditioning")
                excluded_by_random.add(member["id"])
            if forecast.get("reason")=="structurally_unsupported_input":
                domain=itertools.product(*(range(n) if v is None else (v,) for n,v in zip(job["dimensions"],evidence,strict=True)))
                insist(not any(admitted(stored["artifact"]["structure"],r) for r in domain),
                       "Circuit excluded a structurally possible conditioning event")
                zero_denominator.append(member["id"])
            partial = True
            continue
        post = blob(m["posterior"]) if "posterior" in forecast else None
        if joint:
            insist(post and member["posterior_ref"]==m["posterior"] and post["status"]=="qualified"
                   and forecast["posterior"]==posterior_identity(job,stored["artifact"],post),
                   "A live joint probability did not integrate its qualified member")
            posterior_used=True
        elif post:
            legacy={"artifact":stored["artifact"],"samples":job["samples"],"targets":targets,
                    "schema_sha256":job["schema_digest"],"threads":job["fitting"]["backend"]["threads"],
                    "policy":job["fitting"]["posterior"]}
            checksum=hashlib.sha256(json.dumps(legacy,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
            insist(post["status"]=="qualified" and post["sample_events"]==stored["events"] and post["target"]==checksum,
                   "Historical artifact changed its original posterior target")
        key = (m["artifact"],m["posterior"] if post else None,tuple(evidence),tuple(targets),tuple(p["random"]),quotient,
               alternative,coordinate_projections,query_fibres)
        if key not in cache:
            normalization=("normalized",*key[:2])
            cache[key] = enumerated(stored["artifact"],post,evidence,targets,p["random"],
                                    verify_full_mass=normalization not in cache,quotient=quotient,
                                    alternative_quotients=alternative,coordinate_projections=coordinate_projections,
                                    query_fibres=query_fibres)
            cache[normalization]=True
        base = cache[key]
        insist(base is not None and all(close(x,y) for x,y in zip(base[0],forecast["probabilities"],strict=True)),
               "Finite-domain circuit distribution differs")
        if post:
            insist(close(base[1],forecast["parameter_information"]), "Posterior parameter information differs")
        if p["random"]:
            insist(close(base[2],forecast["log_evidence"]), "Additional evidence mass differs from full enumeration")
        conditioning[member["id"]]=base[2]
        enumerated_members[member["id"]]=base[3]
        if query_fibres:
            parameter_marginals[member["id"]]=base[-1]
        positions = list(itertools.product(*(x["domain"] for x in p["targets"])))
        matching = [i for i,r in enumerate(positions) if all(a is None or v==a for a,v in zip(actual,r,strict=True))]
        insist(base[4]==forecast["structural_support"],"Frozen support differs from the actual structure")
        eligible = [i for i in matching if base[4][i]]
        probability = log_sum(base[3][i] for i in eligible)
        if expected_status is None:
            expected_status="scored"
            if not eligible:
                expected_status="structural_conflict"
            elif any(not math.isfinite(base[3][i]) for i in eligible):
                expected_status="numeric_unknown"
            insist(outcome["status"]==expected_status, "Member disposition differs from enumerated receipt support or mass")
        if outcome["status"]=="scored":
            insist(math.isfinite(probability) and close(probability,outcome["log_probability"]), "Public held-out likelihood differs")
            if parameter_update:
                repeat = checked_parameter_update(member,outcome,matching,stored,post,evidence,targets,p["random"],cache,key,
                                                  repeat_prediction=p.get("receipt_parameter_conditioning",False))
                if repeat is not None:
                    conditioned_members[member["id"]]=repeat
        elif outcome["status"]=="structural_conflict":
            insist(not any(base[4][i] for i in matching) and probability==-math.inf,
                   "Numerical zero was promoted to a structural conflict")
        if mass_status=="supported":
            w.append(member["weight"])
            rows.append(base[0])
            parameter_info.append(base[1])
            if quotient is not None:
                if alternative:
                    before, refinements = base[5]
                    projected.append(before)
                    for q in alternative:
                        reduced[q].append(refinements[q])
                else:
                    projected.append(base[5])
            for positions in coordinate_projections:
                effect_marginals[positions].append(base[6][positions])
        verified.append(member["id"])
    if all("weight_status" in m for m in p["members"]):
        loss={s["identity"]:s["log_prior"] if "log_prior" in s else math.log(s["prior"]) for s in job["structures"]
              if s["identity"] in {m["id"] for m in p["members"]}}
        for earlier in p["weight_events"]:
            saved=public/"learning/circuit-feedback"/(earlier+".json")
            old=load(saved) if saved.is_file() else values(earlier)[1]["circuit_prediction_feedback"]
            insist((old["event"],old["scope"],old["stratum"])==(earlier,p["scope"],p["stratum"]),
                   "Weights used a different frozen population")
            for term in old["members"]:
                if term["status"]=="structural_conflict":
                    loss.pop(term["id"],None)
                elif term["status"]=="scored" and term["id"] in loss:
                    loss[term["id"]]+=term["log_probability"]
        pending_normalizer=False
        if p["random"]:
            pending_normalizer=any(m["id"] in loss and m["forecast"]["status"] not in ("supported","excluded_by_evidence")
                                   for m in p["members"])
            if not pending_normalizer:
                loss={k:v+conditioning[k] for k,v in loss.items() if k in conditioning}
        if loss:
            peak=max(loss.values())
            norm=math.log(sum(math.exp(x-peak) for x in loss.values()))
        for m in p["members"]:
            if m["id"] not in loss or pending_normalizer and m["forecast"]["status"]=="excluded_by_evidence":
                insist((m["weight"],m["log_weight"],m["weight_status"])==(0.0,None,"excluded"),
                       "Proven exclusion disagrees with reported posterior weight")
                continue
            log_weight=(loss[m["id"]]-peak)-norm
            if pending_normalizer:
                insist(m["weight_status"]=="conditioning_unknown" and m["weight"] is None and close(m["prior_log_weight"],log_weight),
                       "An unfinished random-evidence integral was replaced by a prior")
                continue
            mass=math.exp(log_weight)
            insist(close(m["log_weight"],log_weight) and (m["weight_status"]=="supported" and mass>0 and close(m["weight"],mass)
                   or m["weight_status"]=="numeric_unknown" and mass==0.0 and m["weight"] is None),
                   "Prospective log weight or numeric qualification differs")
        if weight_unknown:
            insist(feedback["accuracy"] is None and feedback["log_probability"] is None and not feedback["structure_growth"]
                   and p["declared_model_information"] is None,"An incomplete weight distribution was scored as a complete model")
    if w:
        insist(close(information([v/sum(w) for v in w],rows),p["structure_information"]), "Between-model information differs")
    if joint:
        active=[m for m in p["members"] if m["weight_status"]!="excluded"]
        covered=[m for m in active if m["weight_status"]=="supported" and m["forecast"]["status"]=="supported"]
        unknown=[m["id"] for m in active if m not in covered]
        insist(set(unknown)=={m["id"] for m in p["unresolved"]} and
               [(m["id"],m["posterior_ref"],m["weight"]) for m in covered]==
               [(m["id"],m["posterior_ref"],m["weight"]) for m in p["covered_members"]],
               "Forecast coverage omitted an independently qualified or unresolved member")
        mass=sum(w)
        expected=mass if all(m["weight_status"]=="supported" for m in active) else None
        if expected is None:
            insist(p["covered_weight"] is None and p["uncovered_weight"] is None,"Unknown evidence received a precise coverage mass")
        else:
            insist(close(p["covered_weight"],expected) and close(p["uncovered_weight"],max(0,1-expected)),
                   "Qualification coverage normalized away an unfinished member")
        if w:
            param=sum(a*b for a,b in zip(w,parameter_info,strict=True))/mass
            insist(close(p["parameter_information"],param) and close(p["subset_model_information"],p["structure_information"]+param),
                   "Partial joint posterior information differs")
        if unknown or not w:
            insist(all(p[k] is None for k in ("value","declared_model_information","comparison_domain")) and
                   feedback["accuracy"] is None and feedback["log_probability"] is None,
                   "A partial posterior supplied a comparable total")
        else:
            insist(close(p["value"],p["subset_model_information"]) and close(p["value"],p["declared_model_information"]),
                   "Full-domain posterior information differs")
    a = feedback.get("accuracy")
    if a and len(p["targets"])==1 and actual[0] in p["targets"][0]["domain"] and not partial and w:
        observed=p["targets"][0]["domain"].index(actual[0])
        mixture=[sum(rr[i]*ww for rr,ww in zip(rows,w,strict=True)) for i in range(len(rows[0]))]
        insist(close(sum((q-(i==observed))**2 for i,q in enumerate(mixture)),a["brier"]) and
               close(max(mixture),a["confidence"]), "Frozen calibration differs")
    live = p["provenance"]=="live_decision" and feedback["qualification"]=="frozen_forecast_on_confirmed_intervention"
    if quotient_loss is not None:
        insist(not p["unresolved"] and close(sum(w),1.), "Unfinished structure masses were projected and normalized away")
        checked_projected_information(p,quotient_loss,w,projected)
    output_abstraction = (checked_output_abstraction(p,feedback,actual,enumerated_members,w,reduced,values,include_current=True)
                          if alternative else None)
    effect_abstraction = None
    if effect_plan is not None:
        insist(not p["unresolved"],"An incomplete model supplied a classified effect refinement")
        effect_abstraction=checked_refined_effect_partitions(p,feedback,actual,enumerated_members,parameter_marginals,
                                                           effect_plan,confirmed=confirmed)
    elif coordinate_projections:
        effect_abstraction=checked_effect_projection(p,feedback,actual,enumerated_members,w,effect_marginals,values)
    query_information = checked_query_output_information(p,decision,enumerated_members,parameter_marginals)
    if "independent_response_feedback" in check:
        checked_independent_response(p,decision,check,event,actual,enumerated_members)
    refinement = (feedback.get("layered_mass") or {}).get("refinement")
    refined = refinement is not None and checked_response_refinement(
        p["targets"], actual, p["members"], enumerated_members, refinement, extended=extended)
    if extended:
        checked_layered_event_mass(p, actual, enumerated_members, feedback.get("layered_mass"))
    mass = feedback.get("layered_mass") or {}
    mapped = False
    if p.get("projection_mass_contract") == 1 and mass.get("status") in (
            "finite_posterior_estimate","bounds_on_frozen_member_estimates"):
        support = None
        if p.get("mapped_conflict_contract")==3 and mass["status"]=="finite_posterior_estimate":
            support = {i for m in p["members"] if m["weight_status"]=="supported" and m["weight"]>0
                       for i,lp in enumerate(enumerated_members[m["id"]]) if math.isfinite(lp)}
        mapped = checked_mapped_observation(p,actual,mass.get("mapped"),
            frozen_event_mass_verifier(p["members"],enumerated_members,extended=extended),support=support,unread=unread)
    else:
        insist("mapped" not in mass,"An unqualified output carrier supplied a mapped event calculation")
    updated = feedback["format"] in ("circuit-feedback/v4","circuit-feedback/v5","circuit-feedback/v6") and checked_postdictive_update(
        p, actual, enumerated_members, feedback["postdictive_update"])
    if p.get("receipt_parameter_conditioning") or "parameter_predictive_update" in feedback:
        parameter_predictive = checked_receipt_predictive_change(p,enumerated_members,conditioned_members,
            feedback["postdictive_update"],feedback.get("parameter_predictive_update"))
    else:
        parameter_predictive = False
    bayesian = parameter_update and checked_mixed_bayesian_update(p,feedback)
    change = checked_change_comparison(p,job,actual,enumerated_members,conditioning,excluded_by_random,
                                      feedback.get("change_comparison"),unread=unread)
    confidence = checked_confidence_comparison(p,job,actual,enumerated_members,conditioning,excluded_by_random,feedback)
    if feedback["format"] == "circuit-feedback/v6" or "surprise" in feedback:
        checked_surprise(p, feedback, decision)
    extra = {}
    if binary_audit and live and not partial and not p["unresolved"] and not weight_unknown:
        extra = dict(binary=binary_marginals(p["targets"], actual, w, rows), fit_sources=sorted(fit_sources))
    return {"event":eid,"model":report["id"],"forecast":p["digest"],"verified":verified,"posterior":posterior_used, **extra,
            "random_evidence":bool(p["random"]),"zero_denominator":zero_denominator,"underflow_unknown":weight_unknown,
            "live":live,"accuracy":a,"partial":partial,"unit":p["unit"],"response_refinement":refined,
            "output_abstraction":output_abstraction,
            "effect_abstraction":effect_abstraction,
            "postdictive_update_verified":updated,"bayesian_update_verified":bayesian,
            "parameter_predictive_update_verified":parameter_predictive,
            "refitted_prediction_verified":cache[fit_key],"mapped_event_mass_verified":mapped,
            "query_output_information_verified":query_information,
            "change_comparison_verified":change,"confidence_comparison_verified":confidence,
            "statuses":[m["status"] for m in feedback["members"]],"independence":p["calibration"]["independent_sampling"]}


def scored_circuit_weights(prediction,feedback):
    if (prediction is None or feedback is None or feedback["qualification"]!="frozen_forecast_on_confirmed_intervention"
            or feedback["mass_status"] not in ("supported","numeric_underflow","structural_zero")):
        return None
    members=prediction["members"]
    before=[dict(id=m["id"],log_weight=m["log_weight"],status=m["weight_status"]) for m in members]
    if any(m["status"] not in ("supported","excluded") for m in before):
        return None
    scores={}
    for m,o in zip(before,feedback["members"],strict=True):
        insist(m["id"]==o["id"],"A receipt updated a different circuit member")
        if m["status"]=="excluded" or o["status"]=="structural_conflict":
            continue
        insist(o["status"]=="scored" and math.isfinite(o["log_probability"]),
               "A qualified event lacks an original member likelihood")
        scores[m["id"]]=m["log_weight"]+o["log_probability"]
    denominator=log_sum(scores.values())
    after=[dict(id=m["id"],log_weight=scores[m["id"]]-denominator if m["id"] in scores else None,
                status="supported" if m["id"] in scores else "excluded") for m in before]
    if any(m["log_weight"] is not None and math.exp(m["log_weight"])==0 for m in after):
        return None
    return before,after


def checked_circuit_weight_read(prediction,feedback,reported):
    result=scored_circuit_weights(prediction,feedback)
    if result is None or not any(a["status"]!=b["status"] or a["status"]=="supported" and
            abs(a["log_weight"]-b["log_weight"])>1e-12 for a,b in zip(*result,strict=True)):
        insist(reported is None,"Unqualified or unchanged model weights were credited as learning")
        return None
    before,after=result
    members=prediction["members"]
    insist(reported is not None,"Observed structure update did not reach the ordinary circuit design")
    weight_events=sorted([*prediction["weight_events"],feedback["event"]])
    fixed=dict(event=feedback["event"],scope=prediction["scope"],stratum=prediction["stratum"],
               model_ref=prediction["model_ref"],source_prediction=prediction["digest"],
               before_version=prediction["weight_version"],weight_events=weight_events,
               consumer="circuit_design_members")
    insist(all(reported.get(k)==v for k,v in fixed.items()) and reported["before"]==before,
           "Circuit learning changed its original forecast or conditioning scope")
    def same_log(a,b):
        return a is b or a is not None and b is not None and math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10)
    insist(all(m["id"]==r["id"] and m["status"]==r["status"] and same_log(m["log_weight"],r["log_weight"])
               for m,r in zip(after,reported["after"],strict=True)),
           "Ordinary circuit design did not read the independently recomputed weights")
    version=digest(dict(generation=prediction["scope"],
                        weights=[[r["id"],r["log_weight"],r["status"]] for r in reported["after"]],
                        prior_events=weight_events))
    insist(reported["after_version"]==version,"Circuit design weight revision lost its original cutoff")
    width=math.prod(len(t["domain"]) for t in prediction["targets"])
    for log_weights,key in ((before,"prior_prediction"),(after,"current_prediction")):
        active=[(w["log_weight"],m["forecast"]) for w,m in zip(log_weights,members,strict=True)
                if w["status"]=="supported"]
        logs=[log_sum(w+f["log_probabilities"][i] for w,f in active if f["structural_support"][i])
              for i in range(width)] if active else None
        expected=None if logs is None else [None if value==-math.inf else value for value in logs]
        written=reported[key]
        insist(expected is written or expected is not None and written is not None and
               all(same_log(a,b) for a,b in zip(expected,written,strict=True)),
               "Ordinary circuit design did not use the revised predictive mixture")
    return reported


def question_sources(public, receipt):
    from scripts.v14_public_prefix import public_blob

    class ConfirmedReceipts:
        def __getitem__(self, ref):
            return receipt(ref)

    ledger=ConfirmedReceipts()
    session=public/"learning/session.json"
    ledger.session=load(session) if session.is_file() else {}
    ledger.bounded=temporal_input_protocol(ledger.session)

    @lru_cache(maxsize=32)
    def blob(ref):
        return json.loads(public_blob(public,ref))

    @lru_cache(maxsize=32)
    def values(ref):
        return class_cells(public,ledger,ref)

    return ledger,blob,values


def checked_current_effect_learning(prediction,feedback,reported,verified):
    read=(verified or {}).get("current")
    expected=None if read is None else dict(event=feedback["event"],scope=prediction["scope"],stratum=prediction["stratum"],
        forecast=prediction["digest"],consumer="published_effect_projection",**read)
    insist(reported==expected,"Effect learning certificate differs from the current verified forecast consumer")
    return expected


def checked_current_output_learning(prediction,feedback,reported,verified):
    read=(verified or {}).get("current")
    weights=scored_circuit_weights(prediction,feedback) if read is not None else None
    expected=None
    if weights is not None and any(m["status"]=="supported" for m in weights[1]):
        event=feedback["event"]
        insist(verified["event"]==event and event not in prediction["weight_events"]
               and feedback["prediction"]==prediction["digest"] and feedback["model_ref"]==prediction["model_ref"]
               and feedback["scope"]==prediction["scope"] and feedback["stratum"]==prediction["stratum"],
               "Public output learning changed its original forecast or conditioning scope")
        expected=dict(event=event,scope=prediction["scope"],stratum=prediction["stratum"],forecast=prediction["digest"],
                      weight_events=sorted([*prediction["weight_events"],event]),consumer="published_output_projection",**read)
    insist(reported==expected,"Public output learning differs from the verified current forecast consumer")
    return expected


def circuit_question_verifier(public, receipt, *, include_learning=False, forecast_audit=None):
    ledger,blob,values=question_sources(public,receipt)
    cache={}

    @lru_cache(maxsize=1024)
    def replay(ref):
        decision,check,_,_=values(ref)
        prediction=decision["circuit_prediction"]
        feedback=check["circuit_prediction_feedback"]
        result=circuit_observation(public,ledger,blob,ref,prediction,feedback,values,cache,binary_audit=forecast_audit is not None)
        insist(result["live"], "Circuit question lacks a prospective ordinary forecast")
        for earlier in dict.fromkeys((*prediction["weight_events"],*prediction.get("effect_history",()))):
            saved=public/"learning/circuit-feedback"/(earlier+".json")
            insist(not saved.is_file() or load(saved)==values(earlier)[1]["circuit_prediction_feedback"],
                   "Weight update differs from the original checked public forecast")
            replay(earlier)
        return result

    def check_answer(contract, decision, check, event):
        prediction=decision.get("circuit_prediction")
        feedback=check.get("circuit_prediction_feedback")
        model=contract.get("model")
        if not prediction:
            insist(model is None and not feedback, "Circuit question lost its frozen forecast")
            return ("pending","needs_qualified_model_observation")
        if contract["reason"]=="test_output_distinction":
            return checked_output_distinction_answer(contract,decision,event,prediction,feedback,blob,cache,values,
                                                     lambda:replay(event["event_id"]),prior=ledger[event["before_ref"]][1],
                                                     ledger=ledger)
        trial=decision.get("circuit_experiment") or {}
        obligation=trial.get("obligation",{})
        arb=decision["task_arbitration"]
        candidates=[p for p in arb["candidates"] if p["source"]=="circuit" and p["question"]==contract["question"]
                    and p["ready"] and p["action"]==event["action"]]
        design=("model_ref","weight_version","schema_digest","targets","question_scope","covered_members","comparison_domain")
        insist(feedback and model=={"kind":"circuit","digest":prediction["digest"],"model_ref":prediction["model_ref"]}
               and trial.get("action")==event["action"] and contract["question"] in arb["served"]
               and len(candidates)==1 and candidates[0]["subject"]==contract["subject"]==prediction["question_scope"]
               and obligation.get("circuit")==prediction["scope"] and all(obligation.get(k)==prediction[k] for k in design)
               and close(candidates[0]["information"],trial["information"]) and close(trial["information"],prediction["value"]),
               "Served circuit question changed its original frozen model, variables or design")
        statuses=replay(event["event_id"])["statuses"]
        if not statuses:
            return ("pending","needs_model_prediction")
        if "structural_conflict" in statuses:
            return ("pending","model_members_revised")
        if all(s=="scored" for s in statuses):
            return ("pending","likelihood_updated")
        return ("pending","needs_qualified_model_observation")

    def check_learning(decision,check,event,*,effect,output):
        prediction=decision.get("circuit_prediction")
        feedback=check.get("circuit_prediction_feedback")
        verified=None
        if prediction and not prediction["unresolved"]:
            insist(feedback is not None,"Qualified circuit forecast lost its original receipt")
            verified=replay(event["event_id"])
        weights=checked_circuit_weight_read(prediction,feedback,check.get("circuit_weight_gain"))
        if forecast_audit is not None:
            forecast_audit(event,prediction,verified)
        result=verified or {}
        projection=(checked_current_effect_learning(prediction,feedback,check.get("circuit_effect_projection_gain"),
                    result.get("effect_abstraction"))
                    if effect else None)
        output_projection=checked_current_output_learning(
            prediction,feedback,check.get("circuit_output_projection_gain"),result.get("output_abstraction") if output else None)
        return weights,projection,output_projection

    if include_learning:
        return check_answer,check_learning
    return check_answer


def history_question_verifier(public, receipt):
    ledger,blob,values=question_sources(public,receipt)

    @lru_cache(maxsize=32)
    def read_results(ref):
        decision,check,_,_=values(ref)
        prediction=decision["history_prediction"]
        feedback=check["history_prediction_feedback"]
        return check_frozen_future_tests(ledger,ref,prediction,feedback,blob,
                                         lambda k:values(k)[0]["history_prediction"])

    def answer(contract, decision, check, event):
        if ledger.bounded:
            insist(1<=event["action"]["id"]<=6, "Isolated action was used as a history experiment")
        if contract["reason"]=="prepare_history_response":
            return checked_history_preparation(ledger,blob,contract,decision,check,event)
        model=contract.get("model") or {}
        ticket=model.get("ticket")
        if ticket is None:
            from scripts.v21_history_questions import pending_history_input
            return pending_history_input(contract,decision,check,event,ledger,blob)
        prediction=decision["history_prediction"]
        feedback=check["history_prediction_feedback"]
        ref=event["event_id"]
        offered=[t for t in prediction["future_tests"] if t["id"]==ticket]
        insist(len(offered)==1 and model["kind"]=="history" and model["digest"]==prediction["digest"]==feedback["prediction"]
               and prediction["provenance"]=="live_decision" and feedback["snapshot"]==ref
               and model["model_ref"]==offered[0]["model_ref"] and prediction["action"]==event["action"],
               "History question changed its frozen ticket or public command")
        results=read_results(ref)
        selection=prediction.get("prospective_dispatch") or {}
        protocols=[p for p in feedback.get("protocols",()) if p["ticket"]==ticket]
        running=True
        if protocols or selection.get("ticket")==ticket:
            insist(len(protocols)==1 and (selection.get("ticket")!=ticket or selection["question"]==contract["question"]),
                   "Selected history question has no confirmed protocol state")
            protocol=blob(protocols[0]["ref"])
            checked_prospective_protocol(public,ledger,blob,values,protocol,ref)
            running="history_starts" not in decision["task_arbitration"] or protocol["status"]=="continuation"
        status=next(r["status"] for r in results if r["ticket"]==ticket)
        if status in ("matched","mismatched"):
            return ("resolved","future_test_observed")
        return ("pending","awaiting_next_input" if status=="continuation" and running else "requires_declared_future_sequence")

    return answer


def design_models(design, blob, *, ledger=None):
    """Bind each question to its own prefix, target, fit and posterior."""
    report=blob(design["model_ref"])
    job=report["job"]
    if ledger is not None:
        temporal_input_protocol(getattr(ledger,"session",job),job)
        check_circuit_history(ledger,job,design)
    phase=public_phase_contract(job["schema"])
    targets=[i-1 for i in job["targets"]]
    insist(not design["unresolved"] and design["metric"]=="structure_and_parameter_information"
           and design["unit"]=="nats" and design["qualification"]=="model_domain_estimate"
           and phase==job["posterior_contract"]==design["posterior_contract"]
           and len(design["conditions"])==len(phase["before"]) and set(design["random"])<=set(phase["before"])
           and set(targets)<=set(phase["receipt"]),"Arbitration compared an incomplete or different posterior domain")
    axes={"scope":design["scope"],"metric":design["metric"],"targets":job["targets"],
          "covered_members":design["covered_members"]}
    if design.get("information_route_version")==1:
        axes.update(weight_version=design["weight_version"],model_ref=design["model_ref"])
    expected=digest(axes)
    insist(expected==design["comparison_domain"],"Comparison domain does not identify its frozen members")
    evidence=design["conditions"]+[None]*len(phase["receipt"])
    for member in design["covered_members"]:
        stored=report["members"][member["id"]]
        value=blob(stored["artifact"])
        post=blob(stored["posterior"])
        insist(stored["parameter_status"]=="qualified" and post["status"]=="qualified"
               and stored["posterior"]==member["posterior_ref"],"Arbitration used an unqualified parameter estimate")
        posterior_identity(job,value["artifact"],post)
        key=(stored["artifact"],stored["posterior"],tuple(evidence),tuple(targets),tuple(design["random"]))
        yield key,value["artifact"],post,member["weight"]


def design_panel(artifact, chain, keys):
    """Share full assignments across designs on one immutable posterior.

    The target product is the first axis. Remaining missing evidence is
    enumerated independently for every target value, never marginalized
    through the solver's prediction API. No control or weights are shared.
    """
    import torch
    from tddesc_compute.circuit_adapter import Mixture

    torch.set_num_threads(1)
    model = Mixture.restore(artifact)
    dims = artifact["dimensions"]
    assignments = [d for c in chain["chains"] for d in c["draws"]]
    net = model.compiled.double()
    params = dict(net.named_parameters())
    draws = torch.tensor(assignments, dtype=torch.float64)
    at = 0
    bindings = []
    for item in chain["layout"]:
        dest = params[item["parameter"]]
        insist(list(dest.shape) == item["shape"] and item["reference"] == dest.shape[-1]-1,
               "HMC layout differs")
        width = dest[..., :-1].numel()
        sample = draws[:, at:at+width].reshape(len(assignments), *dest[..., :-1].shape)
        bindings.append((dest, sample))
        at += width
    insist(at == draws.shape[1], "A shared parameter was counted twice")
    # Keep the reduction order stable when a caller permutes candidates.
    keys = sorted(keys, key=lambda k: k[2])
    targets = keys[0][3]
    outcomes = math.prod(dims[i] for i in targets)
    hidden = tuple(i for i, v in enumerate(keys[0][2]) if v is None and i not in targets)
    span = math.prod(dims[i] for i in hidden)
    width = outcomes*span
    # Bound both classifier inputs and the draw/target matrix. Very large
    # single requests stay on the streaming scalar evaluator.
    size = min(16384//width, 4194304//(outcomes*len(assignments)))
    insist(size > 0, "unbounded design panel")
    axes = (*targets, *hidden)
    varying = list(itertools.product(*(range(dims[k]) for k in axes)))
    with torch.no_grad():
        for block in itertools.batched(keys, size):
            rows = []
            for key in block:
                row = list(key[2])
                for point in varying:
                    for k, v in zip(axes, point, strict=True):
                        row[k] = v
                    rows.append(row.copy())
            inputs, possible = assignment_inputs(torch, model, artifact, rows)
            support = possible.reshape(len(block), outcomes, span).any(dim=2)
            raw = torch.empty((len(assignments), len(block), outcomes), dtype=torch.float64)
            for n in range(len(assignments)):
                for dest, sample in bindings:
                    dest[..., :-1].copy_(sample[n])
                    dest[..., -1] = 0
                lp = checked_mass(torch, net, inputs, possible)
                cells = lp.view(len(block), outcomes, span)
                raw[n] = cells.squeeze(2) if span == 1 else torch.logsumexp(cells, dim=2)
            # No randomized evidence here, so the conditioning denominator
            # equals total evidence mass within each individual draw.
            total = torch.logsumexp(raw, dim=2, keepdim=True)
            insist(torch.isfinite(total).all().item(), "Unsupported posterior design")
            logs = raw-total
            mean = torch.logsumexp(logs, dim=0)-math.log(len(assignments))
            information = ((logs.exp()*(logs-mean)).masked_fill(~support, 0.)).sum(dim=2).mean(dim=0)
            for k, probs, part, values, valid in zip(block, mean.exp().tolist(), information.tolist(),
                                                      mean.tolist(), support.tolist(), strict=True):
                yield k, (probs, part, 0., values, valid, None)


def design_scores(designs, blob, cache, *, ledger=None):
    """Validate every use. Only identical pure cell evaluations can coalesce."""
    bound = [list(design_models(d, blob, ledger=ledger)) for d in designs]
    groups = defaultdict(dict)
    todo = {}
    for terms in bound:
        for key, artifact, post, _ in terms:
            if key in cache or key in todo:
                continue
            todo[key] = artifact, post
            a, p, evidence, targets, random = key
            dims = artifact["dimensions"]
            missing = tuple(i for i, v in enumerate(evidence) if v is None)
            draws = sum(len(c["draws"]) for c in post["chains"])
            if (not random and draws and len(dims) == len(evidence) and max(dims) > 1
                    and len(set(targets)) == len(targets) and set(targets) <= set(missing)
                    and math.prod(dims[i] for i in missing) <= 16384
                    and draws*math.prod(dims[i] for i in targets) <= 4194304):
                groups[a, p, targets, missing][key] = None
    for group in groups.values():
        keys = list(group)
        artifact, post = todo[keys[0]]
        cache.update(design_panel(artifact, post, keys))
    for key, (artifact, post) in todo.items():
        if key not in cache:
            _, _, evidence, targets, random = key
            cache[key] = enumerated(artifact, post, list(evidence), list(targets), list(random))
    return [design_result(d, terms, cache) for d, terms in zip(designs, bound, strict=True)]


def design_information(design, blob, cache, *, ledger=None):
    return design_scores([design], blob, cache, ledger=ledger)[0]


def design_result(design, terms, cache):
    weights,rows,parameter=[],[],[]
    for key,_,_,weight in terms:
        probability,part,_,_,_,projection=cache[key]
        insist(projection is None,"Projected posterior reused in an unprojected comparison")
        weights.append(weight)
        rows.append(probability)
        parameter.append(part)
    insist(weights and close(sum(weights),1),"Comparable designs must cover all posterior weight")
    structure=information(weights,rows)
    fitted=sum(w*p for w,p in zip(weights,parameter,strict=True))
    total=structure+fitted
    if design.get("information_route_version")==1:
        insist(close(structure,design["structure_information"]) and close(fitted,design["parameter_information"]),
               "Changed parameter or structure contribution")
    insist(close(total,design["declared_model_information"]) and close(total,design["value"]),
           "Comparative information did not follow the circuit draws")
    return total


def output_distinction_condition(design):
    return {k:design[k] for k in ("before_ref","action","scope","stratum","model_ref","weight_version","weight_events",
                                  "conditions","random","comparison_domain","question_scope","covered_members")}


def checked_output_distinction_score(scored,parent,view,mapping,structural,parameter):
    joint=scored["information_target"]=="structure_and_finite_posterior_draws"
    insist(not joint or parameter is not None,"An output distinction used unqualified parameter information")
    gain=structural+(parameter if joint else 0.)
    insist(scored["information_target"] in ("structure","structure_and_finite_posterior_draws")
           and (scored["parent"],scored["view"],scored["mapping"])==(parent,view,mapping)
           and (scored["parameter_gain"] is None if parameter is None else close(scored["parameter_gain"],parameter))
           and close(scored["structure_gain"],structural) and close(scored["gain"],gain) and gain>1e-8,
           "Output distinction changed its frozen mapping or conditional information")
    return gain


def output_distinction_domains(design,parent,view,target):
    question=digest(dict(question_scope=design["question_scope"],parent=parent,view=effect_view_identity(view)))
    comparison=digest(dict(domain=design["comparison_domain"],question_scope=question,information_target=target))
    return question,dict(unit="nats",target=comparison)


def compared_output_distinction(alternative,preferred,prediction,blob,cache,values,*,prior=None,ledger=None,task=None):
    design=alternative["conditions"]
    insist(all(design[k]==prediction[k] for k in
               ("before_ref","scope","model_ref","comparison_domain","question_scope","covered_members")),
           "Output distinctions compared different model sets or pre-action inputs")
    report=blob(design["model_ref"])
    job=report["job"]
    phase=public_phase_contract(job["schema"])
    targets=[i-1 for i in job["targets"]]
    inputs=[job["schema"][i] for i in phase["before"]]
    command=design["action"]
    check_circuit_history(ledger,job,design)
    if prior is not None:
        insist(command["id"] in prior["available_actions"] and (command["id"]!=6 or
               0<=command["x"]<64 and 0<=command["y"]<64),"Output experiment offered an unavailable command")
    insist(len(design["conditions"])==len(inputs) and phase==job["posterior_contract"]
           and set(design["random"])<=set(phase["before"]) and set(targets)<=set(phase["receipt"]),
           "Output experiment conditioned on an undeclared variable")
    for pos,field in enumerate(inputs):
        name=field["kind"]
        if name in ("action","x","y"):
            value=command.get("id" if name=="action" else name)
            expected=field["domain"].index(value) if value is not None else None
            insist(design["conditions"][pos]==expected,"Output experiment changed its legal command encoding")
        elif name in ("last_action","public_history") and not temporal_input_protocol(job):
            insist(design["conditions"][pos]==prediction["conditions"][pos],
                   "Actions on the same prefix used different pre-action histories")
        elif name=="role" and prior is not None:
            role=clicked_role(prior["frame"][-1],command)
            expected=field["domain"].index(role) if role in field["domain"] else None
            insist(design["conditions"][pos]==expected,"Output experiment changed its pre-action object binding")
    p=dict(design,targets=[job["schema"][i] for i in targets],effect_query_bindings=alternative["bindings"])
    if prediction.get("effect_projection_contract") in (6,7,8):
        insist(alternative.get("effect_projection_contract") == prediction["effect_projection_contract"] and
               "effect_history" in alternative,
               "Output comparison omitted its joint projection contract")
    if "effect_history" in alternative:
        contract=alternative.get("effect_projection_contract",5)
        insist(contract in (5,6,7,8) and contract==prediction.get("effect_projection_contract",5),
               "Output comparisons changed the dispatch's projection contract")
        p.update(effect_projection_contract=contract,effect_scope=alternative["effect_scope"],
                 effect_history=alternative["effect_history"],schema_digest=job["schema_digest"],
                 context=prediction["context"],role=alternative["role"])
        if contract==8:
            p["effect_input"]=alternative["effect_input"]
        if ledger is not None:
            checked_effect_history(p,ledger,values,cache,blob)
    declarations=dict(effect_declarations=alternative["claims"],task_arbitration=task,
                      control_experiment_sources=alternative.get("experiment_sources",()))
    parent,coarse,_,_,candidates=planned_effect_refinements(p,declarations,values,coordinates=False)[:5]
    identity=effect_view_identity(preferred["view"])
    selected=next(((view,mapping,groups) for view,mapping,groups in candidates if effect_view_identity(view)==identity),None)
    insist(parent==alternative["parent"]==preferred["parent"],"Output comparison changed its coarse abstraction")
    if selected is None:
        return None
    view,mapping,fine=selected
    evidence=design["conditions"]+[None]*len(phase["receipt"])
    weights,coarse_rows,fine_rows,parameter,qualified=[],[],[],[],[]
    supported=set()
    for member in design["covered_members"]:
        saved=report["members"][member["id"]]
        insist(saved["parameter_status"]=="qualified" and saved["posterior"]==member["posterior_ref"],
               "Output distinction changed its posterior member")
        artifact,chain=blob(saved["artifact"])["artifact"],blob(saved["posterior"])
        posterior_identity(job,artifact,chain)
        key=("output_distinction",saved["artifact"],saved["posterior"],tuple(evidence),tuple(targets),
             tuple(design["random"]),coarse,fine)
        if key not in cache:
            cache[key]=enumerated(artifact,chain,evidence,targets,design["random"],
                                  query_fibres=(coarse,fine),qualify_queries=True)
        result=cache[key]
        projections=result[-1]
        before,part_before,before_ok=projections[coarse]
        after,part_after,after_ok=projections[fine]
        weights.append(member["weight"])
        coarse_rows.append(before)
        fine_rows.append(after)
        parameter.append(part_after-part_before)
        qualified.append(before_ok and after_ok)
        supported.update(i for i,present in enumerate(result[4]) if present)
    coarse_labels=class_labels(coarse,math.prod(len(t["domain"]) for t in p["targets"]))
    admitted_children=Counter(coarse_labels[group[0]] for group in fine if supported.intersection(group))
    if max(admitted_children.values(),default=0)<2:
        insist(identity not in alternative["measured_parameters"],"Output experiment offered an unobservable distinction")
        return None
    insist(identity in alternative["measured_parameters"] and close(math.fsum(weights),1.),
           "The output experiment lost its qualified comparison")
    measured=alternative["measured_parameters"][identity]
    insist(not measured or all(qualified),"Unqualified projected parameter values influenced experiment selection")
    structural=information(weights,fine_rows)-information(weights,coarse_rows)
    param=math.fsum(w*v for w,v in zip(weights,parameter,strict=True)) if measured else None
    return view,mapping,max(0.,structural),None if param is None else max(0.,param)


def verified_output_distinction_order(decision,event,prediction,blob,cache,values,*,prior=None,ledger=None):
    from tests.bench.v14_program_process import frozen_history_priority, select_frozen_offer

    proof=decision.get("output_distinction_comparison")
    task=decision["task_arbitration"]
    choice=task["choice"]
    preferred=choice.get("output_distinction")
    insist(bool(proof)==bool(preferred) and preferred==prediction.get("selected_output_distinction"),
           "The actual output experiment lost its pre-action selection")
    if not proof:
        return None
    comparison_scope=choice["comparison_scope"]
    insist(proof["scope"]==comparison_scope and proof["question"]==choice["question"] and
           choice["reason"]=="test_output_distinction" and not choice["control"] and
           choice["question"] in task["served"] and
           event["action"]==choice["action"]==prediction["action"] and
           preferred["condition"]==digest(output_distinction_condition(prediction)),
           "Output experiment was not the actual experimental dispatch")
    alternatives={}
    for row in proof["alternatives"]:
        key=tuple(action_key(row["conditions"]["action"]))
        insist(key not in alternatives,"Output experiment counted one action twice")
        alternatives[key]=compared_output_distinction(row,preferred,prediction,blob,cache,values,prior=prior,
                                                     ledger=ledger,task=task)
    qualified={a:r for a,r in alternatives.items() if r is not None}
    joint=all(r[3] is not None for r in qualified.values())
    target="structure_and_finite_posterior_draws" if joint else "structure"
    expected={a:r for a,r in qualified.items() if r[2]+(r[3] if joint else 0.)>1e-8}
    offered=[p for p in task["candidates"] if p["ready"] and p["comparison_scope"]==comparison_scope]
    insist(set(expected)=={tuple(action_key(p["action"])) for p in offered} and len(expected)==len(offered),
           "The output frontier omitted a competing ready distinction")
    for row in offered:
        scored=row["output_distinction"]
        view,mapping,structural,parameter=expected[tuple(action_key(row["action"]))]
        design=next(a["conditions"] for a in proof["alternatives"] if a["conditions"]["action"]==row["action"])
        question_scope,domain=output_distinction_domains(design,preferred["parent"],view,target)
        insist(scored["condition"]==digest(design)
               and scored["question_scope"]==question_scope==row["subject"] and domain==row["comparison_domain"]
               and digest(domain)==row["comparison_scope"] and scored["information_target"]==target
               and close(row["information"],checked_output_distinction_score(
                   scored,preferred["parent"],view,mapping,structural,parameter)),
               "Output experiment used incomparable information in the actual arbiter")
    ready=[p for p in task["candidates"] if p["ready"]]
    compatible=task.get("service_vote_version")==1
    ranked=set(task["ranking_ready"] if compatible else task["ready"])
    pick=select_frozen_offer(ready,ranked,task["service_index"],priority=frozen_history_priority(task),compatible=compatible,arbitration=task)
    insist(pick==choice,"Output distinction did not win the original public comparison")
    return {"event":event["event_id"],"domain":comparison_scope,"rows":len(offered),"action":event["action"],
            "numerical_alternatives":len({r["information"] for r in offered}),"output_distinction":True}


def checked_output_distinction_answer(contract,decision,event,prediction,feedback,blob,cache,values,replay,
                                     *,prior=None,ledger=None):
    task=decision["task_arbitration"]
    scored=contract["output_distinction"]
    choices=[p for p in task["candidates"] if p["question"]==contract["question"] and p["action"]==event["action"] and p["ready"]]
    insist(len(choices)==1 and choices[0]["output_distinction"]==scored and choices[0]["subject"]==contract["subject"]
           and contract["question"] in task["served"],"Output question changed its frozen design")
    bound=(scored["condition"]==digest(output_distinction_condition(prediction))
           and scored["view"] in prediction.get("effect_query_bindings",()))
    if not bound:
        insist(contract["model"] is None and not contract["queries"],"An unbound output distinction claimed a measured query")
        return ("pending","needs_qualified_model_observation")
    insist(contract["model"]==dict(kind="circuit",digest=prediction["digest"],model_ref=prediction["model_ref"])
           and contract["queries"]==scored["view"]["queries"] and feedback,
           "Output question changed its original certified receipt queries")
    replay()
    if task["choice"]["question"]==contract["question"]:
        verified_output_distinction_order(decision,event,prediction,blob,cache,values,prior=prior,ledger=ledger)
    learned=feedback.get("effect_refinement")
    if learned and (learned["parent"],learned["view"],learned["refined"]["partition"])==(
            scored["parent"],scored["view"],scored["mapping"]):
        return ("resolved","output_distinction_refined")
    return ("pending","model_members_revised" if feedback["mass_status"]=="structural_zero" else "awaiting_output_distinction")


def verified_information_order(decision,event,prediction,blob,cache,*,ledger=None):
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking, scientific_vote

    trial=decision.get("circuit_experiment") or {}
    comparison=trial.get("comparison")
    secondary=decision.get("circuit_relation_order")
    selected,secondary_result=None,None
    if comparison:
        task=decision["task_arbitration"]
        compatible=task.get("service_vote_version")==1
        if compatible:
            offers=[p for p in task["candidates"] if p["ready"]]
            ranked=set(task["ranking_ready"])
            selection=frozen_history_priority(task) or ranked
            ready=[p for p in offers if p["question"] in selection]
            winner,domain,counts=frozen_offer_ranking(offers,ranked,task["service_index"],
                priority=selection,compatible=True,arbitration=task,check_report=True)
            insist(winner==task["choice"],"The circuit comparison selected a different serviceable action")
            tie_break="more_servable_questions_then_lexicographic_public_action"
        else:
            ready=[p for p in task["candidates"] if p["ready"] and p["question"] in task["ready"]]
            domains=sorted({p["comparison_scope"] for p in ready})
            domain=domains[task["service_index"]%len(domains)]
            tie_break="more_ready_questions_then_lexicographic_public_action"
        rows=comparison["rows"]
        candidates=[p for p in ready if p["comparison_scope"]==domain]
        insist(domain==comparison["scope"]==task["choice"]["comparison_scope"] and
               comparison["domain"]==task["choice"]["comparison_domain"] and comparison["domain"]["unit"]=="nats"
               and comparison["merit"]=="information"
               and comparison["tie_break"]==tie_break,
               "The circuit comparison does not match the actual ready ranking domain")
        values=design_scores([row["design"] for row in rows],blob,cache,ledger=ledger)
        for row,candidate,value in zip(rows,candidates,values,strict=True):
            count=(counts[tuple(action_key(row["action"]))] if compatible else
                   len({scientific_vote(p) for p in ready if p["action"]==row["action"]}))
            insist(candidate["source"]=="circuit" and all(row[k]==candidate[k] for k in ("action","question","information"))
                   and count==row["ready_questions"] and row["design"]["action"]==row["action"]
                   and row["design"]["comparison_domain"]==comparison["domain"]["target"]
                   and row["design"]["before_ref"]==event["before_ref"]
                   and close(row["information"],value),
                   "Comparable action lost its frozen information or ready-question count")
        # All rows are in the chosen unit. Stable first ties inside an action
        # follow the order in which the dispatch received the proposals.
        peak=min(rows,key=lambda r:(-r["information"],-r["ready_questions"],action_key(r["action"])))
        answer={"question":peak["question"],"action":peak["action"]}
        insist(answer==comparison["selection"] and answer["question"]==task["choice"]["question"]
               and answer["action"]==task["choice"]["action"]==event["action"]==prediction["action"]
               and close(peak["information"],prediction["value"]),
               "The actual dispatch did not win its frozen numerical comparison")
        selected={"event":event["event_id"],"domain":domain,"rows":len(rows),"action":event["action"],
                  "numerical_alternatives":len({r["information"] for r in rows})}
    if secondary:
        rows=secondary["rows"]
        domains={d["comparison_domain"] for d in secondary["designs"]}
        insist(len(domains)==1 and rows,"Secondary ranking mixed comparison domains")
        values=design_scores(secondary["designs"],blob,cache,ledger=ledger)
        for row,design,value in zip(rows,secondary["designs"],values,strict=True):
            if temporal_input_protocol(decision) and row["action"]["id"]==7:
                insist(not row["unseen"],"Isolated action received history experiment priority")
            insist(row["action"]==design["action"] and design["before_ref"]==event["before_ref"]
                   and close(row["information"],value),
                   "Secondary ranking used a different frozen design")
        base=min(rows,key=lambda r:(r["priority"],r["rank"]))
        circuit=min(rows,key=lambda r:(r["priority"],-r["information"],r["rank"]))
        preferred=(min(rows,key=lambda r:(r["priority"],not r["unseen"],-r["information"],r["rank"]))
                   if secondary["history_active"] else circuit)
        insist((base["action"],circuit["action"],preferred["action"])==
               (secondary["baseline"],secondary["circuit"],secondary["preferred"]),
               "Secondary comparison did not reproduce the order read by the experiment producer")
        secondary_result={"event":event["event_id"],"domain":next(iter(domains)),"rows":len(rows),
                          "preferred":preferred["action"],"changed":base["action"]!=circuit["action"]}
    return selected,secondary_result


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


def checked_history_columns(carrier, before, after):
    """Use the confirmed histories to challenge the retained suffix and its sparse keys."""
    from scripts.v14_public_validation import minimal_distinction_cover

    def sufficient(width, receipts):
        found = {}
        for r in carrier:
            suffix = r["fine"][-width:]
            if after["receipts"] and not receipts:
                suffix = tuple(pair[0] for pair in suffix)
            if found.setdefault((r["action"], suffix), r["output"]) != r["output"]:
                return False
        return True

    width = after["width"]
    if width > before["width"] and sufficient(width-1, after["receipts"]):
        raise ValueError("History retained a redundant earlier observation")
    if after["receipts"] and not before["receipts"] and sufficient(width, False):
        raise ValueError("History retained responses with no observed command collision")
    columns = []
    for lag in range(1, width+1):
        if lag > before["width"]:
            columns.append(dict(lag=lag, field="command"))
        if after["receipts"] and (not before["receipts"] or lag > before["width"]):
            columns.append(dict(lag=lag, field="response"))

    def value(row, column):
        if len(row["fine"]) < column["lag"]:
            return None
        cell = row["fine"][-column["lag"]]
        return cell[int(column["field"] == "response")] if after["receipts"] else cell

    clauses, witnesses = [], []
    while True:
        proof = minimal_distinction_cover(clauses, witnesses)
        if proof["unresolved"]:
            raise ValueError("Even reading the entire retained history left a conflict")
        seen = {}
        for row in carrier:
            selected = tuple(value(row, columns[i-1]) for i in proof["selected"])
            first = seen.setdefault((row["old"], row["action"], selected), row)
            if first["output"] != row["output"]:
                break
        else:
            return dict(version=1, status="complete", columns=columns, proof=proof)
        pair = [first["event"], row["event"]]
        if len(clauses) >= 64:
            return dict(version=1, status="work_limit", columns=columns, proof=proof, unresolved=pair)
        witnesses.append(pair)
        clauses.append([i for i, col in enumerate(columns, 1) if value(row, col) != value(first, col)])


def frontier_information_observation(event, refinement, receipt, visits, previous_scope, *, require_carrier=False,
                                     require_columns=False):
    """Reconstruct the complete empirical carrier and its input partitions."""
    ref = event["event_id"]
    report = refinement["input_information_loss"]
    before = {"width": refinement["before_width"], "receipts": refinement["before_receipts"]}
    after = {"width": refinement["width"], "receipts": refinement["receipts"]}
    fine = {"width": max(before["width"], after["width"]),
            "receipts": before["receipts"] or after["receipts"]}
    context = refinement["context"]
    insist(refinement["status"] == "refined" and before == previous_scope
           and type(after["width"]) is int and type(after["receipts"]) is bool
           and after["width"] >= before["width"] and after != before
           and (not before["receipts"] or after["receipts"]),
           "History information used an invalid refinement of the preceding scope")
    insist(bool(visits) and visits[-1] == ref and report["reads"] == visits
           and report["context"] == context and report["before_scope"] == before
           and report["after_scope"] == after and report["fine"] == fine
           and report["target"] == "public_successor_context_and_outcome"
           and report["measure"] == "uniform_over_confirmed_observed_interventions"
           and report["unit"] == "nats",
           "History information changed its original comparison population or target")

    @lru_cache(maxsize=128)
    def before_prefix(source):
        parts = []
        while source and len(parts) < fine["width"]:
            row, raw = receipt(source)
            if not row["action"]["id"]:
                break
            _, predecessor = receipt(row["before_ref"])
            if any(raw[k] != predecessor[k] for k in ("levels_completed", "guid", "game_id")):
                break
            action = tuple(action_key(row["action"]))
            value = canonical([response_context(raw), [frame_identity(f) for f in raw["frame"][:-1]]])
            parts.append((source, action, value))
            source = row["before_ref"]
        return tuple(reversed(parts))

    def scope_key(prefix, scope):
        selected = prefix[-scope["width"]:]
        return tuple((key, value) if scope["receipts"] else key for _, key, value in selected)

    input_counts = [{}, {}, {}]
    joint_counts = [Counter(), Counter(), Counter()]
    cells = {}
    records = {}
    actions = []
    carrier = []
    for observed in visits:
        row, response = receipt(observed)
        _, prior = receipt(row["before_ref"])
        insist(response_context(prior) == context and row["sequence"] <= event["sequence"]
               and row["action"]["id"] in prior["available_actions"],
               "History information used a source outside its confirmed decision domain")
        action = tuple(action_key(row["action"]))
        parent = row["before_ref"]
        prefix = before_prefix(parent)
        outcome = (response_context(response), response["state"], response["levels_completed"] > prior["levels_completed"])
        keys = [scope_key(prefix, scope) for scope in (before, after, fine)]
        carrier.append(dict(event=observed, before_ref=parent, prefix_reads=[r[0] for r in prefix], weight=1,
                            action=action, fine=keys[2], old=keys[0], refined=keys[1], output=outcome))
        records[observed] = (prefix, keys[0], action, outcome)
        if action not in actions:
            actions.append(action)
        for i, key in enumerate(keys):
            cell = (key, action)
            input_counts[i][cell] = input_counts[i].get(cell,0) + 1
            joint_counts[i][(cell, outcome)] += 1
        outputs, reads = cells.setdefault(keys[1], {}).setdefault(action, ([], []))
        if outcome not in outputs:
            outputs.append(outcome)
        reads.extend(value for value in (parent, observed) if value not in reads)

    entropies = [math.fsum(n * math.log(input_counts[i][cell] / n)
                 for (cell, _), n in counts.items()) / len(visits) for i, counts in enumerate(joint_counts)]
    old_loss, new_loss = [max(0.0, entropies[i] - entropies[2]) for i in (0, 1)]
    insist(report["actions"] == list(map(list, actions)) and old_loss > new_loss
           and math.isclose(report["before"], old_loss, abs_tol=1e-10)
           and math.isclose(report["after"], new_loss, abs_tol=1e-10),
           "History information does not follow from the original joint counts")


    if require_carrier or "carrier_sha256" in report:
        insist(report.get("complete") is True and report.get("total_weight")==len(visits)
               and report.get("cutoff")==ref and report.get("carrier_sha256")==canonical(carrier)
               and report.get("fine_domain")=="common_refinement_of_observed_history_scopes"
               and report.get("interpretation")=="historical_pre_action_reinterpretation"
               and report.get("tolerance")==1e-10 and len(set(visits))==len(visits)
               and math.isclose(report.get("recovered", -1), old_loss-new_loss, abs_tol=1e-10),
               "History loss lacks its fixed local fine carrier or changed the frozen population")

    other, current = refinement["evidence"]
    insist(current == ref and other != ref and other in records, "Refinement lacks its earlier confirmed witness")
    p, old, action, outcome = records[other]
    q, old_current, current_action, current_outcome = records[current]
    insist((old, action) == (old_current, current_action) and outcome != current_outcome
           and scope_key(p, after) != scope_key(q, after)
           and refinement["history_reads"] == [[row[0] for row in r[-after["width"]:]] for r in (p,q)],
           "Refinement witnesses do not separate the original indistinguishable inputs")

    matrix = refinement["response_matrix"]
    _, initial = receipt(receipt(visits[0])[0]["before_ref"])
    expected_rows = [{"history": keys, "cells": [
        dict(action=action,status="observed",outcomes=outcomes,reads=reads)
        for action,(outcomes,reads) in sorted(values.items())]}
        for keys,values in cells.items()]
    expected = {"context":context, **after, "actions":sorted(actions),
                "available_actions":initial["available_actions"],
                "coordinate_domain":4096 if 6 in initial["available_actions"] else 0,
                "unrecorded_response":"unknown","rows":expected_rows}
    insist(all(len(outcomes) == 1 for row in cells.values() for outcomes, _ in row.values())
           and canonical(matrix) == canonical(expected),
           "The new public history states did not populate the original query matrix")
    result = {"event": ref, "context": context, "before_scope": before, "after_scope": after,
            "before": old_loss, "after": new_loss, "original_interventions": len(visits),
            "witnesses": [other, current], "consumer": "frontier_response_matrix",
            "matrix_sha256": canonical(expected)}
    if require_columns or "column_cover" in report:
        cover = checked_history_columns(carrier, before, after)
        insist(digest(cover) == digest(report.get("column_cover")), "History changed a necessary column or its original collision")
        result["column_cover"] = cover
    if "carrier_sha256" in report:
        result.update(carrier_sha256=canonical(carrier), fine_domain=report["fine_domain"], cutoff=ref)
    return result


def history_suffix(ledger,eid,scope,*,bounded=False,receipt=False):
    if bounded:
        refs=temporal_refs(ledger,ledger[eid][0]["before_ref"] if receipt else eid,scope["width"]-int(receipt))
        if receipt:
            refs.append(eid)
        def value(ref):
            event,raw=ledger[ref]
            key=action_key(event["action"])
            if not scope["receipts"]:
                return key
            return [key,canonical([response_context(raw),[frame_identity(f) for f in raw["frame"][:-1]]])]
        return [value(ref) for ref in refs]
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
    return digest({"response":plain,"definition":identity,
                   "value":history_suffix(ledger,eid,scope,bounded=getattr(ledger,"bounded",False),receipt=True)})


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
    if "construction_episode_count" in spec:
        cut=spec["construction_episode_count"]
        insist(selected==model["episodes"][:cut] and remaining==model["episodes"][cut:]
               and set(model["counterexamples"])<=train,"PSR evaluated an episode preceding its frozen construction")
    visits = defaultdict(list)
    root = digest(["controlled-history-prefix",spec["origin"]])
    for episode in selected:
        prefix = root
        for i, s in enumerate(episode["steps"]):
            visits[prefix].append((episode["steps"],i))
            prefix = digest([prefix,s["input"],s["output"]])
    future_sets={}
    for j,t in enumerate(spec["tests"]):
        src=t["source"]
        if "prefix" not in src or "counterexample" not in src:
            continue
        q=tests[j]
        source_rows=[seq[i:i+len(q)] for seq,i in visits[src["prefix"]]
                     if seq[i]["event"]==src["events"][0]]
        insist(len(source_rows)==1 and [s["event"] for s in source_rows[0]]==src["events"] and
               [tuple((s["input"],s["output"])) for s in source_rows[0]]==list(q)
               and src["events"][-1]==src["counterexample"],"Invented history test changed its original counterexample")
        outcome={"column":j,"prefix":src["prefix"],"matched":[],"mismatched":[],"incomplete":[]}
        for ep in remaining:
            past=root
            for i,s in enumerate(ep["steps"]):
                if past==src["prefix"]:
                    window=ep["steps"][i:i+len(q)]
                    if all(w["input"]==pair[0] for w,pair in zip(window,q)):
                        key="incomplete" if len(window)<len(q) else "matched" if all(w["output"]==pair[1]
                            for w,pair in zip(window,q)) else "mismatched"
                        outcome[key].append([w["event"] for w in window])
                past=digest([past,s["input"],s["output"]])
        future_sets[j]=outcome
    if "future_test_followups" in spec:
        insist(future_sets=={s["column"]:s for s in spec["future_test_followups"]},
               "Reused future test lost a later original opportunity")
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
    @lru_cache(maxsize=100000)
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
    eligible = [q for q in tests if mass(root,q) is not None]
    hs = [h for h in visits if all(mass(h,q) is not None for q in eligible)]
    if selection := spec.get("basis_selection"):
        pairs = [q[0] for q in tests if len(q) == 1]
        insist(not any(mass(h,(pair,)) is not None and all(mass(h,(pair,)+q) is not None for q in eligible)
                       for h in hs for pair in pairs), "PSR discarded columns despite a complete full-block shift")
        actions = sorted({a for a,o in pairs if mass(root,((a,o),)) is not None})
        missing_by_column = {}
        for q in eligible:
            pending = sorted({a for a,o in pairs if a in actions and mass(root, ((a,o),)+q) is None})
            if pending:
                missing_by_column[tests.index(q)] = pending
        insist(selection == {"method":"observed_initial_shift_subblock", "initial_actions":actions,
                             "deferred_columns":[{"column":j, "missing_root_shifts":pending}
                                                 for j,pending in missing_by_column.items()]},
               "PSR changed its missing measured shifted tests")
        eligible = [q for q in eligible if tests.index(q) not in missing_by_column]
        insist(bool(eligible) and bool(missing_by_column), "Empty or redundant partial PSR basis")
        hs = [h for h in visits if all(mass(h,q) is not None for q in eligible)]
    insist([tests.index(q) for q in eligible] == spec["measured_basis_columns"], "PSR basis includes missing observations")
    rank=None
    if eligible and root in hs:
        h=np.asarray([[1.0,*[mass(k,q) for q in eligible]] for k in hs])
        u,s,v=np.linalg.svd(h,full_matrices=False)
        rank=int((s>np.finfo(float).eps*max(h.shape)*s[0]).sum())
        insist(rank==spec["rank"] and np.allclose(s,spec["singular_values"]),"Measured Hankel rank differs")
    checked_shifts=[]
    if "shifted_support" in spec:
        basis=np.asarray(spec["observation_basis"])
        insist(basis.shape==(rank,len(eligible)+1) and np.allclose(basis@basis.T,np.eye(rank))
               and np.allclose(h@basis.T@basis,h),"Declared spectral coordinates lost a measured test")
        coords=h@basis.T
        data={tuple(row["symbol"]):row for row in spec["shifted_support"]}
        insist(set(data)=={q[0] for q in tests if len(q)==1},"Missing shifted response blocks")
        blocked=set()
        for pair,row in data.items():
            possible=[];targets=[];unknown=[]
            for i,p in enumerate(hs):
                obs=[mass(p,(pair,)),*[mass(p,(pair,)+q) for q in eligible]]
                absent=[col for col,x in enumerate(obs) if x is None]
                if absent:
                    unknown.append({"prefix":p,"missing":absent})
                else:
                    possible.append(i);targets.append(obs)
            srank=int(np.linalg.matrix_rank(coords[possible])) if possible else 0
            insist(row["prefixes"]==[hs[i] for i in possible] and row["missing"]==unknown and
                   row["rank"]==srank,"Shifted block changed its raw opportunity mask")
            if srank<rank:
                blocked.add(pair[0])
            else:
                raw=np.asarray(targets)
                op=np.linalg.lstsq(coords[possible],raw@basis.T,rcond=None)[0]
                fitted=coords[possible]@op@basis
                residual=float(np.max(np.abs(fitted-raw)))
                insist(close(residual,row["closure_residual"]),"Shift closure masked an observed-space residual")
                if not np.allclose(fitted,raw,atol=1e-8,rtol=1e-8):
                    blocked.add(pair[0])
            checked_shifts.append({"symbol":list(pair),"observation_rank":srank,"missing_rows":len(unknown)})
        insist(blocked==set(spec["blocked_operations"]),"Missing or unclosed action was granted a spectral update")
    validated = spec["status"]=="validated_observed_tests"
    tested = []
    if validated:
        initial=np.asarray(spec["initial"])
        omega=np.asarray(spec["termination"])
        ops={tuple(o["test"]):np.asarray(o["matrix"]) for o in spec["operators"]}
        basis=np.asarray(spec.get("observation_basis",v[:rank]))
        coords=h@basis.T
        # Signs/basis choices can differ across LAPACK builds. Compare the observable equations.
        insist(close(float(initial@omega),1.0),"Invalid spectral start mass")
        for pair, op in ops.items():
            for i,prefix in enumerate(hs):
                shifted=[mass(prefix,(pair,)),*[mass(prefix,(pair,)+q) for q in eligible]]
                if None not in shifted:
                    insist(np.allclose(coords[i]@op@basis,shifted,atol=1e-7),"PSR shift does not reproduce its measured row")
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
            "multi_step":sum(len(t)>1 for t in eligible), "proposed_multi_step":sum(len(t)>1 for t in tests),
            "measured":measured,"unknown":missing,
            "counterexample_tests":sum("counterexample" in t["source"] for t in spec["tests"]),
            "actual_test_followups":list(future_sets.values()),"checked_shifts":checked_shifts}


def history_test_definition(model, column, requirement, probe=None):
    spec = model["spectral"]
    if requirement is None:
        q = spec["tests"][column]
        encoding = spec.get("output_scope_digest")
        if encoding is None and "scopes" in model:
            encoding = digest(model["scopes"])
        if probe is not None:
            source=q["source"]
            insist(source["selection"]=="measured_shifted_test" and spec["construction_episode_count"]==1
                   and not spec["validation_events"]
                   and len(source["events"])==2 and source["events"]==probe["events"]
                   and source["prefix"]==probe["source_prefix"]!=probe["target_prefix"],
                   "History probe lacks its original measured adjacent window")
            return dict(steps=q["steps"],origin=spec["origin"],root=spec["prefix_root"],
                        prefix=probe["target_prefix"],source=source["events"][0],
                        selection=source["selection"],encoding=encoding)
        return dict(steps=q["steps"],origin=spec["origin"],root=spec["prefix_root"],
                    prefix=q["source"]["prefix"],source=q["source"]["counterexample"],
                    selection=q["source"]["selection"],encoding=encoding)
    insist(probe is None,"A measured history probe changed into a controlled completion request")
    records = {r["ticket"]:r for r in model["prospective_tests"]}
    offset = len(spec.get("tests",()))
    seen = set()
    for block in spec["prospective_identification"]["blocks"]:
        ids = block["training_tickets"]+block["validation_tickets"]
        for query in block["queries"]:
            protocols = [(query["prefix"],steps) for steps in query.get("required_protocols",())]
            protocols.extend((q["prefix"],q["steps"]) for q in query.get("required_cells",()))
            if not protocols:
                continue
            basis = next(records[t] for t in ids if records[t]["prefix"]==query["prefix"] and
                         records[t]["steps"]==query["steps"])
            origin, scopes = basis["origin"], basis["scopes"]
            for prefix,steps in protocols:
                expansion = query.get("basis_extension")
                counterexample = query.get("later_counterexample")
                discrepancy = query.get("fit_discrepancy")
                if counterexample:
                    origin_record = records[counterexample["ticket"]]
                    applied = [r for r in origin_record["receipts"] if r["applied"]]
                    insist(counterexample["ticket"] in block["validation_tickets"] and
                           query["reason"]=="unpredicted_later_protocol_output" and origin_record["status"]=="completed" and
                           origin_record["prefix"]==prefix==query["prefix"] and origin_record["steps"]==query["steps"] and
                           [r["event"] for r in applied]==counterexample["events"] and
                           [[r["input"],r["output"]] for r in applied]==steps,
                           "Controlled revision moved away from the independent later response")
                    source=applied[-1]["event"]
                elif discrepancy:
                    origin_record = records[discrepancy["ticket"]]
                    measured = [r for r in origin_record["receipts"] if r["applied"]][:len(steps)]
                    insist(discrepancy["ticket"] in block["training_tickets"] and
                           query["reason"] in ("inconsistent_controlled_operator","inconsistent_controlled_response") and
                           origin_record["prefix"]==prefix==discrepancy["prefix"] and steps==discrepancy["steps"] and
                           [r["event"] for r in measured]==discrepancy["events"] and
                           [r["input"] for r in measured]==[a for a,_ in steps],
                           "Controlled fit revision lost the original measured cell")
                    source = measured[-1]["event"]
                elif expansion:
                    origin_record = records[expansion["ticket"]]
                    start = origin_record["receipts"][0]
                    continued = [r["event"] for r in origin_record["receipts"][1:] if r["applied"]]
                    insist(expansion["ticket"] in block["training_tickets"] and expansion["parent"]==origin_record["prefix"]
                           and start["applied"] and expansion["first_event"]==start["event"]
                           and expansion["head"]==[start["input"],start["output"]]
                           and expansion["prefix"]==prefix==digest([expansion["parent"],*expansion["head"]])
                           and expansion["source"] in continued,
                           "Controlled basis expansion lost its original confirmed successor")
                    source = expansion["source"]
                else:
                    origin_record = (basis if prefix==query["prefix"] else next(
                        records[t] for t in block["training_tickets"] if records[t]["prefix"]==prefix))
                    source = [r["event"] for r in origin_record["receipts"] if r["applied"]][-1]
                identity = digest([block["scope"],prefix,steps])
                if identity in seen:
                    continue
                seen.add(identity)
                if offset+len(seen)-1!=column:
                    continue
                expected=dict(scope=block["scope"],reason=query["reason"],query=query["steps"],prefix=prefix)
                if prefix!=query["prefix"]:
                    expected["query_prefix"]=query["prefix"]
                if expansion:
                    expected["basis_extension"]=expansion
                if counterexample:
                    expected["later_counterexample"]=counterexample
                if discrepancy:
                    expected["fit_discrepancy"]=discrepancy
                if "basis_refinement" in query:
                    expected["basis_refinement"]=query["basis_refinement"]
                insist(requirement==expected,
                       "Controlled protocol changed its original missing test")
                return dict(steps=steps,origin=origin,root=digest(["controlled-history-prefix",origin]),
                            prefix=prefix,source=source,selection="controlled_missing_test",encoding=digest(scopes))
    raise ValueError("Controlled protocol did not reference a published missing test")


def checked_history_preparation(ledger, blob, contract, decision, check, event):
    route = contract["subject"][4]
    model = blob(route["model_ref"])
    requirement = route.get("controlled_requirement")
    original = history_test_definition(model,route["column"],requirement)
    scopes, level = route["scopes"], route["level"]
    before = event["before_ref"]
    source = route["source"]
    inspected = {step["event"] for ep in model["episodes"] for step in ep["steps"]}
    insist(model["format"]=="response-history/v3" and route["prefix"]==original["prefix"] and
           route["origin"]==original["origin"] and source==original["source"] in inspected and
           (original["encoding"] is None or digest(scopes)==original["encoding"]) and
           all(ledger[ref][0]["sequence"]<event["sequence"] for ref in inspected),
           "History preparation changed its original future test")

    def continuous_prefix(ref):
        trace = []
        while True:
            item, actual = ledger[ref]
            if (item["action"]["id"]==0 or actual["state"]!="NOT_FINISHED" or
                    getattr(ledger,"bounded",False) and not temporal_refs(ledger,ref,1) or
                    actual["levels_completed"]!=level or ledger[item["before_ref"]][1]["levels_completed"]!=level):
                return ref, trace[::-1]
            trace.append(ref)
            ref = item["before_ref"]

    live_origin, current = continuous_prefix(before)
    origin, preceding_source = continuous_prefix(ledger[source][0]["before_ref"])
    path = route["route"]
    step = len(current)+1
    insist(origin==route["origin_ref"] and route["current"]==current and route["step"]==step and
           response_context(ledger[origin][1])==response_context(ledger[live_origin][1])==route["origin"] and
           step<=len(path) and preceding_source[:len(path)]==path and
           set(path)<=inspected and inspected.isdisjoint(current) and ledger[before][1]["levels_completed"]==level,
           "History preparation joined incompatible or previously inspected histories")

    def symbol(ref):
        primitive = ":".join(map(str,action_key(ledger[ref][0]["action"])))
        return primitive, historical_output(ledger,ref,scopes)

    observed_path = [symbol(ref) for ref in path]
    target = original["root"]
    for action, output in observed_path:
        target = digest([target,action,output])
    next_ref = path[step-1]
    source_step = ledger[next_ref][0]
    reads = {before,origin,source,*current,*path}
    insist(target==route["prefix"] and [symbol(ref) for ref in current]==observed_path[:step-1] and
           response_context(ledger[source_step["before_ref"]][1])==response_context(ledger[before][1]) and
           source_step["action"]==contract["action"]==event["action"] and
           route["expected"]==observed_path[step-1][1] and reads<=set(check["read_events"]),
           "History preparation did not reproduce the measured action prefix")
    arbitration = decision["task_arbitration"]
    if arbitration["choice"]["question"]==contract["question"]:
        task = decision["public_relation_task"]
        insist(task["intent"]=="prepare_history_response" and task["action"]==event["action"] and
               task["obligation"]==route and reads<=set(task["reads"]),
               "Selected history preparation lost its recorded dependencies")
    confirmed = ledger[event["event_id"]][1]
    matched = (confirmed["state"]=="NOT_FINISHED" and confirmed["levels_completed"]==level and
               historical_output(ledger,event["event_id"],scopes)==route["expected"])
    return ("resolved","history_preparation_observed" if matched else "history_preparation_refuted")


def check_measured_history_probe(ledger,model,definition,probe,start,scopes):
    first,second=probe["events"]
    source,after=ledger[first]
    _,before=ledger[source["before_ref"]]
    continuation,last=ledger[second]
    live,state=ledger[start]
    context=response_context(before)
    insist(probe["source_before"]==source["before_ref"] and second!=first
           and continuation["before_ref"]==first and source["sequence"]<continuation["sequence"]<=live["sequence"]
           and context==response_context(state)==probe["context"] and state["state"]=="NOT_FINISHED"
           and before["state"]==after["state"]==last["state"]=="NOT_FINISHED"
           and before["levels_completed"]==after["levels_completed"]==last["levels_completed"]==state["levels_completed"]
           and before["guid"]==after["guid"]==last["guid"]
           and source["action"]["id"] in state["available_actions"] and digest(scopes)==definition["encoding"],
           "History probe changed the original equal public scene or measured window")
    measured=[[":".join(map(str,action_key(ledger[e][0]["action"]))),historical_output(ledger,e,scopes)] for e in (first,second)]
    insist(measured==definition["steps"],"History probe copied a response outside its original window")
    training=model["episodes"][0]["steps"]
    position=next(i for i,s in enumerate(training) if s["event"]==first)
    insist([s["event"] for s in training[position:position+2]]==[first,second],
           "History probe joined nonconsecutive source observations")
    source_prefix=definition["root"]
    for s in training[:position]:
        source_prefix=digest([source_prefix,s["input"],historical_output(ledger,s["event"],scopes)])
    insist(source_prefix==probe["source_prefix"],"History probe changed its original measured prefix")


def check_frozen_future_tests(ledger,eid,decision,feedback,blob,prior_prediction):
    future=decision.get("future_tests",[])
    rows=feedback.get("future_tests",[])
    insist(len(rows)==len(future) and len({r["ticket"] for r in rows})==len(rows),"Lost a selected frozen future test")
    actual=[]
    for t,r in zip(future,rows,strict=True):
        case=blob(t["model_ref"])
        probe=t.get("probe")
        q=history_test_definition(case,t["column"],t.get("controlled_requirement"),probe)
        if probe is not None:
            check_measured_history_probe(ledger,case,q,probe,t["start"],t["scopes"])
        epochs={s["event"] for ep in case["episodes"] for s in ep["steps"]}
        window=[*t["events"],eid]
        insist(t["id"]==r["ticket"]==digest({"model_ref":t["model_ref"],"column":t["column"],"before_ref":t["start"]})
               and t["steps"]==q["steps"] and t["source"]==q["source"] in epochs
               and r["prefix"]==q["prefix"] and (t.get("controlled_requirement") is None or digest(t["scopes"])==q["encoding"])
               and window==r["events"] and not epochs.intersection(window),"Future-test artifact or later interventions changed")
        previous=t["start"]
        matched=True
        status="continuation"
        for i,k in enumerate(window):
            event=ledger[k][0]
            frozen=decision if k==eid else prior_prediction(k)
            active=next((z for z in frozen["future_tests"] if z["id"]==t["id"]),None)
            insist(active and active["events"]==window[:i] and active["start"]==t["start"] and
                   active.get("controlled_requirement")==t.get("controlled_requirement") and
                   active.get("probe")==probe and
                   frozen["command"]==event["command_ref"] and frozen["before_ref"]==event["before_ref"]
                   and frozen["digest"]==digest({kk:vv for kk,vv in frozen.items() if kk!="digest"}),
                   "Future test was declared after observing a tested transition")
            if i==0:
                insist(q["origin"]==frozen["origin"],"Future test started outside its frozen public origin")
                h=q["root"]
                for ref in frozen["reads"]:
                    h=digest([h,":".join(map(str,action_key(ledger[ref][0]["action"]))),historical_output(ledger,ref,active["scopes"])])
                insist(h==t["prefix"],"Future test was moved to an unrelated initial history")
            symbol=":".join(map(str,action_key(event["action"])))
            if event["before_ref"]!=previous or symbol!=q["steps"][i][0]:
                insist(k==eid,"Abandoned action protocol supplied a later test point")
                status="outside_action_protocol"
                break
            measured=historical_output(ledger,k,t["scopes"])
            matched &= measured==q["steps"][i][1]
            previous=k
            if i+1==len(q["steps"]):
                status="matched" if matched else "mismatched"
        insist(status==r["status"],"Prospective multi-step test verdict differs from its original receipts")
        actual.append({"ticket":t["id"],"model":t["model_ref"],"test":t["column"],"witness":t["source"],"selection":q["selection"],
                       "events":window,"status":status,"qualification":decision["provenance"]})
    return actual


def checked_prospective_protocol(public, ledger, blob, values, protocol, snapshot):
    test = blob(protocol["model_ref"])
    requirement = protocol.get("controlled_requirement")
    probe=protocol.get("probe")
    original = history_test_definition(test,protocol["column"],requirement,probe)
    trace = protocol["steps"]
    inspected = {s["event"] for ep in test["episodes"] for s in ep["steps"]}
    insist(protocol["format"] == "frozen-history-protocol/v1" and protocol["projection"] == "all_declared_action_prefixes"
           and protocol["ticket"] == digest({"model_ref":protocol["model_ref"],"column":protocol["column"],"before_ref":protocol["start"]})
           and protocol["origin"] == original["origin"]
           and digest(protocol["scopes"]) == original["encoding"]
           and trace == original["steps"] and protocol["source"] == original["source"] in inspected
           and len(trace)>=(1 if requirement is not None else 2),
           "Prospective protocol lost its original test or output definition")
    start = protocol["start"]
    if probe is not None:
        check_measured_history_probe(ledger,test,original,probe,start,protocol["scopes"])
    history = protocol["history"]
    prefix = original["root"]
    for i, s in enumerate(history):
        e, _ = ledger[s["event"]]
        insist(s["input"] == ":".join(map(str,action_key(e["action"]))) and (probe is not None or s["event"] not in inspected)
               and s["output"] == historical_output(ledger,s["event"],protocol["scopes"])
               and (i == 0 or e["before_ref"] == history[i-1]["event"]), "Prospective test changed its initial public history")
        prefix = digest([prefix,s["input"],s["output"]])
    insist(prefix == protocol["prefix"] == original["prefix"]
           and (history[-1]["event"] == start if history else protocol["origin"] == protocol["context"])
           and response_context(ledger[start][1]) == protocol["context"]
           and ledger[start][1]["levels_completed"] == protocol["level"], "Prospective test lost its original starting opportunity")
    status, reason, before, applied = "continuation", None, start, []
    feedback = None
    for i, r in enumerate(protocol["receipts"]):
        eid = r["event"]
        event, raw = ledger[eid]
        insist(status == "continuation" and i < len(trace) and eid not in inspected
               and event["sequence"] <= ledger[snapshot][0]["sequence"]
               and r["before"] == event["before_ref"] == before and r["command"] == event["command_ref"],
               "Prospective test reused or skipped a real receipt")
        a = ":".join(map(str,action_key(event["action"])))
        if event["action"]["id"] == 0 or getattr(ledger,"bounded",False) and event["action"]["id"] == 7:
            selected, output, prediction = False, None, None
            boundary = "public_reset" if event["action"]["id"] == 0 else "isolated_action"
            feedback = load(public/"learning/history-protocol-boundaries"/(eid+".json"))
        else:
            decision, checks, _, _ = values(eid)
            p = decision["history_prediction"]
            dispatch = p.get("prospective_dispatch")
            arb = decision["task_arbitration"]
            choice = arb["choice"]
            if "history_starts" in arb:
                from tests.bench.check_real_public import frozen_history_priority

                priority = frozen_history_priority(arb)
                insist(not priority or choice["question"] in priority,
                       "A ready history protocol escaped the shared dispatch order")
            if "history_continuations" in arb:
                continuing = arb["history_continuations"]
                demand, x, y = map(int, trace[i][0].split(":"))
                legal = (demand != 0 and demand in ledger[before][1]["available_actions"]
                         and (0 <= x < 64 and 0 <= y < 64 if demand == 6 else x == y == -1))
                insist(len(continuing) == len(set(continuing)) and set(continuing) <= set(arb["ready"])
                       and (not continuing or choice["question"] in continuing)
                       and (protocol["question"] in continuing) == (i > 0 and legal),
                       "A legal confirmed history continuation escaped the shared dispatch order")
            selected = (choice["source"] == "relation" and choice["reason"] == "test_history_response"
                        and choice["question"] in arb["served"] and (choice["subject"][4] or {}).get("history",{}).get("ticket") == protocol["ticket"])
            exact_tickets = [t for t in p["future_tests"] if t["id"] == protocol["ticket"]]
            insist(len(exact_tickets) == 1 and exact_tickets[0]["steps"] == trace and exact_tickets[0]["scopes"] == protocol["scopes"]
                   and exact_tickets[0].get("controlled_requirement")==requirement
                   and exact_tickets[0].get("probe")==probe
                   and exact_tickets[0]["events"] == [r["event"] for r in applied]
                   and p["provenance"] == "live_decision" and p["command"] == event["command_ref"]
                   and p["before_ref"] == before and p["action"] == event["action"]
                   and p["digest"] == digest({k:v for k,v in p.items() if k != "digest"}),
                   "Prospective test was not frozen for the aligned dispatch")
            if selected:
                insist(dispatch and dispatch["ticket"] == protocol["ticket"]
                       and dispatch["question"] == choice["question"] == protocol["question"],
                       "Public action was not selected to service the prospective test")
            if i == 0:
                insist(selected and dispatch["history"] == history and dispatch["context"] == protocol["context"]
                       and dispatch["level"] == protocol["level"] and p["digest"] == protocol["prediction"],
                       "First prospective command did not preregister the opportunity")
            output, prediction = historical_output(ledger,eid,protocol["scopes"]), p["digest"]
            boundary = ({"WIN":"win","GAME_OVER":"game_over"}.get(raw["state"]) or
                        ("level_advance" if raw_class(ledger,eid) == 2 else None))
            feedback = checks["history_prediction_feedback"]
        observed = selected and a == trace[i][0] and output is not None
        insist((a,output,boundary,selected,observed,prediction) ==
               tuple(r[k] for k in ("input","output","boundary","selected","applied","prediction")),
               "Prospective alignment changed its parameterized command or output")
        if observed:
            applied.append(r)
        if boundary in ("public_reset","isolated_action"):
            status, reason = "terminated", boundary
        elif not observed:
            status, reason = "deviated", "not_selected" if a == trace[i][0] else "outside_action_protocol"
        elif len(applied) == len(trace):
            status = "completed"
        elif boundary:
            status, reason = "terminated", boundary
        before = eid
    linked = [r for r in feedback["protocols"] if r["ticket"] == protocol["ticket"]]
    insist(len(linked) == 1 and blob(linked[0]["ref"]) == protocol and (status, reason) == (protocol["status"], protocol["reason"]),
           "Prospective corpus did not retain the confirmed protocol version")
    return applied


def check_required_history_protocols(query, block, train, later, cell, blocked):
    if "required_protocols" not in query:
        return
    prefix, trace = query["prefix"], tuple(map(tuple,query["steps"]))
    def probability(steps):
        return cell(prefix,steps)["probability"]
    actions = {a for a,_ in trace}
    single = [tuple(q[0]) for q in block["tests"] if len(q)==1 and q[0][0] in actions]
    missing = actions - {a for a,result in single if probability(((a,result),)) is not None}
    matches = lambda row: row["prefix"]==prefix and tuple(map(tuple,row["steps"]))==trace
    reason = query["reason"]
    if reason=="missing_earlier_same_protocol":
        insist(any(map(matches,later)) and not any(map(matches,train)), "Earlier protocol was already measured")
        expected = [trace]
    elif reason=="incomplete_or_overlapping_later_protocol":
        insist(blocked and query["blocked_later_tickets"]==blocked, "Later protocol is independent and complete")
        expected = [trace]
    elif reason=="missing_controlled_response":
        insist(probability(trace) is None, "Controlled response was already measured")
        expected = [trace]
    elif reason=="missing_controlled_one_step_domain":
        insist(probability(trace) is not None and missing, "One-step request has no missing response")
        expected = [min((pair,) for pair in trace if pair[0]==a) for a in missing]
    elif reason=="missing_controlled_shift":
        shifts = [(pair,)+trace for pair in single if probability((pair,)+trace) is None]
        insist(probability(trace) is not None and not missing and shifts and not any(
            probability(q) is not None and all(a in actions for a,_ in q) and
            all(probability((pair,)+tuple(map(tuple,q))) is not None for pair in single) for q in block["tests"]),
            "Controlled operator already has a complete candidate shift")
        expected = shifts
    elif reason=="missing_later_same_protocol":
        insist(not any(map(matches,later)) and probability(trace) is not None,
               "Requested later validation had an independent comparable opportunity")
        expected = [trace]
    else:
        raise ValueError("Unrecognized reason for a controlled protocol request")
    insist(query["required_protocols"]==[[list(pair) for pair in q] for q in sorted(set(expected))],
           "Controlled history request changed the missing action protocol")


def required_successor_basis(basis, eligible, singles, measured, cell):
    import numpy as np

    matrix = np.asarray(list(basis.values())).T
    rank = np.linalg.matrix_rank(matrix)
    for pair in singles:
        head = (pair,)
        shifts = [head + q for q in eligible]
        rows = [(h,[measured(h,head),*[measured(h,q) for q in shifts]]) for h in basis]
        rows = [(h,row) for h,row in rows if None not in row]
        if not rows or np.linalg.matrix_rank([basis[h] for h,row in rows]) < rank:
            continue
        for h, row in rows:
            if row[0]<=0:
                continue
            coeff = np.linalg.lstsq(matrix,row,rcond=None)[0]
            if np.allclose(matrix@coeff,row,atol=1e-8,rtol=1e-8):
                continue
            child = digest([h,*pair])
            tests = [*eligible,*((symbol,)+q for symbol in singles for q in eligible)]
            missing = [(child,q) for q in tests if measured(child,q) is None]
            if missing and child not in basis:
                reads = cell(h,shifts[0],head_only=True)["observed"]
                source = next(r for r in reads if r["matches"])
                witness = dict(parent=h,prefix=child,head=list(pair),ticket=source["ticket"],
                               first_event=source["events"][0],source=source["events"][-1])
                return witness, missing
    return None, []


def required_distinguishing_basis(basis, eligible, singles, measured, cell):
    import numpy as np

    rank = np.linalg.matrix_rank(list(basis.values()))
    for pair in singles:
        head = (pair,)
        shifts = [head, *(head + q for q in eligible)]
        prefixes = [h for h in basis if all(measured(h,test) is not None for test in shifts)]
        span = np.asarray([basis[h] for h in prefixes])
        if not prefixes or np.linalg.matrix_rank(span) != rank:
            continue
        for test in shifts:
            values = np.asarray([measured(h,test) for h in prefixes])
            forecast = span @ np.linalg.lstsq(span,values,rcond=None)[0]
            if np.allclose(forecast,values,atol=1e-8,rtol=1e-8):
                continue
            prerequisites = [test, *((symbol,)+test for symbol in singles)]
            missing = [(h,probe) for h in basis for probe in prerequisites if measured(h,probe) is None]
            if missing:
                witness = dict(symbol=list(pair),steps=[list(s) for s in test],
                               measured=[dict(prefix=h,**cell(h,test)) for h in prefixes])
                return witness, missing
    return None, []


def check_required_history_cells(query, block, cell, *, successor_basis=False, distinguishing_basis=False):
    import numpy as np

    prefix, trace = query["prefix"], tuple(map(tuple,query["steps"]))
    actions = {a for a,_ in trace}
    columns = [tuple(map(tuple,q)) for q in block["tests"]]
    singles = [q[0] for q in columns if len(q)==1 and q[0][0] in actions]
    def measured(at, steps):
        return cell(at,steps)["probability"]

    eligible = [q for q in columns if all(a in actions for a,_ in q) and measured(prefix,q) is not None and
                all(measured(prefix,(pair,)+q) is not None for pair in singles)]
    basis = {r["prefix"]:[1,*[measured(r["prefix"],q) for q in eligible]] for r in block["matrix"]}
    basis = {h:values for h,values in basis.items() if None not in values}
    reason = query["reason"]
    expected = []
    if reason == "unclosed_controlled_operator":
        insist(eligible and prefix in basis, "Missing operator has no measured predictive basis")
        rank = np.linalg.matrix_rank(list(basis.values()))
        insist(rank==query["fit"]["rank"], "Missing operator changed ranks of the original measured basis")
        for pair in singles:
            shifts = [(pair,), *((pair,)+q for q in eligible)]
            missing = [(h,q) for h in basis for q in shifts if measured(h,q) is None]
            observed = [values for h,values in basis.items() if all(measured(h,q) is not None for q in shifts)]
            if not observed or np.linalg.matrix_rank(observed) < rank:
                expected.extend(missing)
        if successor_basis or "basis_extension" in query:
            extension, extra = (None, []) if expected else required_successor_basis(basis,eligible,singles,measured,cell)
            insist(query.get("basis_extension")==extension,
                   "Controlled operator changed the observed successor that expands its basis")
            expected.extend(extra)
        if distinguishing_basis or "basis_refinement" in query:
            distinction, extra = (None, []) if expected else required_distinguishing_basis(basis,eligible,singles,measured,cell)
            insist(query.get("basis_refinement")==distinction,
                   "Controlled operator changed the measured test that distinguishes the original basis")
            expected.extend(extra)
    else:
        comparison = query["comparison"]
        h, shift = comparison["prefix"], tuple(map(tuple,comparison["shift"]))
        insist(len(shift)>1,"Controlled discrepancy lost its shifted action sequence")
        head, suffix = shift[:1], shift[1:]
        insist(h in basis and head[0] in singles and suffix in eligible,
               "Controlled discrepancy was detached from its measured basis")
        marginal = measured(h,head)
        report = dict(prefix=h, shift=[list(pair) for pair in shift])
        if reason in ("missing_controlled_basis_marginal", "inconsistent_controlled_shift_marginal"):
            observed = cell(h,shift,head_only=True)["probability"]
            report.update(direct=marginal,shifted=observed)
            if reason=="missing_controlled_basis_marginal":
                insist(marginal is None and observed is not None, "Controlled marginal was already available")
                expected = [(h,head)]
            else:
                insist(marginal is not None and observed is not None and not np.isclose(marginal,observed,atol=1e-8,rtol=0),
                       "Controlled comparison has no measured marginal difference")
                expected = [(h,head),(h,shift)]
        elif reason=="inconsistent_independent_successor":
            child = digest([h,*head[0]])
            observed, direct = measured(h,shift), measured(child,suffix)
            report.update(successor=child,direct=direct,marginal=marginal,shifted=observed)
            insist(None not in (marginal,observed,direct) and not np.isclose(marginal*direct,observed,atol=1e-8,rtol=0),
                   "Controlled comparison has no measured successor difference")
            expected = [(h,shift),(child,suffix)]
        else:
            raise ValueError("Unknown controlled history cell request")
        insist(report==comparison,"Controlled discrepancy changed its observed values")
    insist(query.get("required_cells",[])==[dict(prefix=h,steps=[list(pair) for pair in steps])
           for h,steps in sorted(set(expected))], "Controlled experiment changed the missing prefix or test")


def checked_controlled_forecast(q, block, cell, *, complete_basis=False):
    import numpy as np

    def probability(prefix,trace):
        return cell(prefix,trace)["probability"]

    fit = q["fit"]
    basis, prefixes = q["basis"], q["basis_prefixes"]
    measured_basis = [[1.0,*[probability(h,test) for test in basis]] for h in prefixes]
    insist(measured_basis and all(None not in row for row in measured_basis) and q["prefix"] in prefixes,
           "Controlled operator lacks its measured basis rows")
    hankel = np.asarray(measured_basis)
    rank = int(np.linalg.matrix_rank(hankel))
    vectors = np.asarray(fit["observation_basis"])
    insist(rank==fit["rank"] and vectors.shape==(rank,hankel.shape[1]) and np.allclose(vectors@vectors.T,np.eye(rank))
           and np.allclose(hankel@vectors.T@vectors,hankel),"Controlled test basis changed its measured row space")
    coordinates=hankel@vectors.T
    index=prefixes.index(q["prefix"])
    insist(np.allclose(coordinates[index],q["state"]) and np.allclose(vectors[:,0],q["termination"]),
           "Controlled state has a different measured normalization")
    ops = {tuple(d["test"]):np.asarray(d["matrix"]) for d in q["operators"]}
    insist(len(ops)==len(q["operators"]) and all(op.shape==(rank,rank) for op in ops.values()),
           "Controlled symbols do not have unique operators in the measured basis")
    if complete_basis:
        actions = {a for a,_ in q["steps"]}
        singles = [test[0] for test in block["tests"] if len(test)==1 and test[0][0] in actions]
        expected = [test for test in block["tests"] if all(a in actions for a,_ in test) and
                    probability(q["prefix"],test) is not None and
                    all(probability(q["prefix"],[pair,*test]) is not None for pair in singles)]
        insist(basis==expected and prefixes==[r["prefix"] for r in block["matrix"]
                   if all(probability(r["prefix"],test) is not None for test in expected)] and
               set(ops)==set(map(tuple,singles)),"Controlled operator omitted a measured basis or output symbol")
    shifts = {(h,pair) for h in prefixes for pair in ops}
    insist({(r["prefix"],tuple(r["symbol"])) for r in q["shifted_cells"]}==shifts and
           len(q["shifted_cells"])==len(shifts),"Lost a registered controlled shift")
    shifted_rank=defaultdict(list)
    for row in q["shifted_cells"]:
        h, pair = row["prefix"], row["symbol"]
        expected=[cell(h,[pair]),*[cell(h,[pair,*test]) for test in basis]]
        insist(row["cells"]==expected,"Controlled shift was inferred from an unregistered action window")
        measured=[x["probability"] for x in expected]
        if None not in measured:
            state=coordinates[prefixes.index(h)]
            key=tuple(pair)
            shifted_rank[key].append(state)
            insist(np.allclose(state@ops[key]@vectors,measured,atol=1e-8,rtol=1e-8),
                   "Controlled shift is outside the recorded closed test space")
    insist(all(shifted_rank[pair] and np.linalg.matrix_rank(shifted_rank[pair])==rank for pair in ops),
           "Controlled operator lacks a measured full-rank shift")

    def mass(trace, state=None):
        if state is None:
            state=np.asarray(q["state"])
        weight=1.0
        for action, output in trace:
            distribution={o:float(state@op@q["termination"]) for (a,o),op in ops.items() if a==action}
            if (output not in distribution or not np.isclose(sum(distribution.values()),1,atol=1e-8,rtol=0)
                    or not all(np.isfinite(v) and -1e-8<=v<=1+1e-8 for v in distribution.values())):
                return None
            p=distribution[output]
            if p<=0:
                return 0.0
            weight*=min(1.0,p)
            state=state@ops[action,output]/p
        return weight

    if complete_basis:
        for prefix,state in zip(prefixes,coordinates,strict=True):
            for test in basis:
                value=mass(test,state)
                if value is None or not np.isclose(value,probability(prefix,test),atol=1e-8,rtol=0):
                    return mass,rank,(prefix,test,value)
    return mass,rank,None


def checked_history_fit_discrepancy(q, block, cell):
    import numpy as np

    evidence=dict(q["counterexample_fit"],prefix=q["prefix"],steps=q["steps"])
    mass,_,difference=checked_controlled_forecast(evidence,block,cell,complete_basis=True)
    if difference is None:
        prefix, steps = q["prefix"], q["steps"]
        projected = mass(steps)
        measured = cell(prefix,steps)["probability"]
        insist(q["reason"]=="inconsistent_controlled_response" and measured is not None and
               (projected is None or not np.isclose(projected,measured,atol=1e-8,rtol=0)),
               "Controlled fit agrees with its original response")
    else:
        insist(q["reason"]=="inconsistent_controlled_operator", "Controlled operator disagrees with its measured basis")
        prefix,steps,projected=difference
    original=cell(prefix,steps)
    source=original["observed"][0]
    expected=dict(prefix=prefix,steps=steps,measured=original["probability"],ticket=source["ticket"],events=source["events"])
    report = dict(q["fit_discrepancy"])
    value = report.pop("projected")
    same_projection = (value is None and projected is None) or (value is not None and projected is not None and
                                                                 np.isclose(value,projected,atol=1e-8,rtol=0))
    insist(report==expected and same_projection and q["required_cells"]==[dict(prefix=prefix,steps=steps)],
           "Controlled fit revision changed the measured discrepancy or requested cell")


def checked_later_history_counterexample(q, block, cell, starts, applied, blocked):
    import numpy as np

    insist(starts and not blocked and not q["blocked_later_tickets"] and
           q["later_tickets"]==[r["ticket"] for r in starts],"Controlled counterexample lacks its independent later protocol")
    evidence=dict(q["counterexample_fit"],prefix=q["prefix"],steps=q["steps"])
    mass,_,difference=checked_controlled_forecast(evidence,block,cell,complete_basis=True)
    insist(difference is None,"Controlled fit cannot reproduce its own measured test")
    expected=cell(q["prefix"],q["steps"])["probability"]
    measured=mass(q["steps"])
    insist(expected is not None and measured is not None and np.isclose(expected,measured,atol=1e-8,rtol=0),
           "Controlled counterexample did not start from the measured original prediction")
    for record in starts:
        ticket=record["ticket"]
        expected_steps=[[r["input"],r["output"]] for r in applied[ticket]]
        value=mass(expected_steps)
        if value is None or value<=0:
            witness=dict(ticket=ticket,events=[r["event"] for r in applied[ticket]],likelihood=value)
            insist(q["later_counterexample"]==witness and q["required_cells"]==[dict(prefix=q["prefix"],steps=expected_steps)],
                   "Controlled revision changed the actual later response or its required experiment")
            return
    raise ValueError("Controlled revision has no counterexample to the measured prediction")


def check_prospective_history(public, ledger, blob, values, model):
    import numpy as np

    records = model.get("prospective_tests", [])
    spec = (model["spectral"] or {}).get("prospective_identification")
    if not records or spec is None:
        insist(not spec, "Prospective model has no source tickets")
        return None
    corpus = {k:model[k] for k in ("episodes","counterexamples","prospective_tests")}
    insist(digest(corpus) == model["corpus_digest"], "Frozen history corpus changed its prospective tests")
    by_ticket = {r["ticket"]:r for r in records}
    applied = {t:checked_prospective_protocol(public,ledger,blob,values,r,model["snapshot"]) for t,r in by_ticket.items()}
    owners = defaultdict(set)
    for ticket, receipts in applied.items():
        for r in receipts:
            owners[r["event"]].add(ticket)
    overlap = {t for group in owners.values() if len(group) > 1 for t in group}
    insist(len(by_ticket) == len(records) and set(spec["overlapping_tickets"]) == overlap,
           "Duplicate receipts were treated as independent controlled evidence")
    scopes = defaultdict(list)
    for r in records:
        scopes[digest({k:r[k] for k in ("origin","scopes","projection")})].append(r)
    insist({b["scope"] for b in spec["blocks"]} == set(scopes), "Prospective research lost a declared scope")
    version=spec.get("required_cell_version")
    qualified = []
    for block in spec["blocks"]:
        ordered = sorted(scopes[block["scope"]],key=lambda r: (ledger[r["receipts"][0]["event"]][0]["sequence"],r["ticket"]))
        cut = max(1,len(ordered)*4//5)
        train, later = ordered[:cut], ordered[cut:]
        insist([r["ticket"] for r in train] == block["training_tickets"] and [r["ticket"] for r in later] == block["validation_tickets"],
               "Prospective holdout is not a later frozen opportunity")
        if version in (3,4,5):
            declared=[tuple(map(tuple,r["steps"])) for r in train]
            measured=[tuple((s["input"],s["output"]) for s in applied[r["ticket"]]) for r in train if r["ticket"] not in overlap]
            columns=sorted({trace[:n] for trace in [*declared,*measured] for n in range(1,len(trace)+1)})
            insist(block["tests"]==[[list(pair) for pair in test] for test in columns],
                   "Controlled response vocabulary omitted a confirmed outcome or original test")
        if version in (4,5):
            insist(block["origin"]==ordered[0]["origin"] and
                   [r["prefix"] for r in block["matrix"]]==list(dict.fromkeys(r["prefix"] for r in train)),
                   "Controlled tests changed their origin or raw history order")

        def cell(prefix, query, *, head_only=False):
            word, expected = tuple(zip(*query))
            seen, missing = [], []
            for r in train:
                if r["prefix"] != prefix or tuple(a for a,_ in r["steps"][:len(word)]) != word:
                    continue
                ticket = r["ticket"]
                receipts = applied[ticket][:len(word)]
                row = {"ticket":ticket,"events":[s["event"] for s in receipts]}
                if ticket in overlap or len(receipts) != len(word):
                    missing.append({**row,"reason":"overlapping_receipts" if ticket in overlap else r["reason"] or r["status"]})
                else:
                    actual = tuple(s["output"] for s in receipts)
                    seen.append({**row,"matches":actual[0] == expected[0] if head_only else actual == expected})
            matched = sum(s["matches"] for s in seen)
            return {"opportunities":len(seen)+len(missing),"observed":seen,"missing":missing,"matched":matched,
                    "probability":matched/len(seen) if seen and not missing else None}

        words = {tuple(a for a,_ in q) for q in block["tests"]}
        insist({r["prefix"] for r in train} == {r["prefix"] for r in block["matrix"]}
               and len(block["matrix"]) == len({r["prefix"] for r in train}), "Lost a measured starting history")
        for row in block["matrix"]:
            written = {x["column"] for x in row["cells"]}
            actual = {i for i,q in enumerate(block["tests"]) if cell(row["prefix"],q)["opportunities"]}
            insist(written == actual and len(written) == len(row["cells"]), "Prospective matrix shifted or omitted an opportunity")
            for c in row["cells"]:
                insist({k:v for k,v in c.items() if k != "column"} == cell(row["prefix"],block["tests"][c["column"]]),
                       "Prospective matrix counts differ from the actual preregistered command prefixes")
        for q in block["queries"]:
            starts = [r for r in later if r["prefix"] == q["prefix"] and r["steps"] == q["steps"]]
            if q["status"] != "qualified":
                insist("operators" not in q and "probability" not in q,"Published an unresolved controlled query")
                train_events = {s["event"] for r in train for s in r["receipts"]}
                cutoff = max(ledger[e][0]["sequence"] for e in train_events if ledger[e][0]["action"]["id"]!=0)
                blocked = [r["ticket"] for r in starts if r["status"]!="completed" or r["ticket"] in overlap or
                           ledger[r["receipts"][0]["event"]][0]["sequence"]<=cutoff or
                           not train_events.isdisjoint(s["event"] for s in r["receipts"])]
                check_required_history_protocols(q,block,train,later,cell,blocked)
                if "later_counterexample" in q or version in (3,4,5) and q["reason"]=="unpredicted_later_protocol_output":
                    checked_later_history_counterexample(q,block,cell,starts,applied,blocked)
                elif "fit_discrepancy" in q or version in (4,5) and q["reason"] in (
                        "inconsistent_controlled_operator","inconsistent_controlled_response"):
                    checked_history_fit_discrepancy(q,block,cell)
                elif "required_cells" in q or version in (1,2,3,4,5) and q["reason"] in (
                        "missing_controlled_basis_marginal","inconsistent_controlled_shift_marginal",
                        "inconsistent_independent_successor","unclosed_controlled_operator"):
                    check_required_history_cells(q,block,cell,successor_basis=version in (2,3,4,5),distinguishing_basis=version==5)
                elif version in (4,5):
                    insist("required_protocols" in q,"Unresolved controlled query lost its missing protocol")
                continue
            insist("required_protocols" not in q and "required_cells" not in q,
                   "Qualified protocol reported an unmeasured requirement")
            train_events = {s["event"] for r in train for s in r["receipts"]}
            later_events = {s["event"] for r in starts for s in r["receipts"]}
            insist(starts and q["later_tickets"] == [r["ticket"] for r in starts] and not q["blocked_later_tickets"]
                   and train_events.isdisjoint(later_events)
                   and max(ledger[e][0]["sequence"] for e in train_events) < min(ledger[e][0]["sequence"] for e in later_events)
                   and all(r["status"] == "completed" and r["ticket"] not in overlap for r in starts),
                   "Controlled query has no independent later use of its original protocol")
            insist(tuple(a for a,_ in q["steps"]) in words
                   and any(r["prefix"] == q["prefix"] and r["steps"] == q["steps"] for r in train)
                   and cell(q["prefix"],q["steps"])["probability"] is not None, "Qualified a missing controlled response")
            mass,rank,difference = checked_controlled_forecast(q,block,cell,complete_basis=version in (3,4,5))
            insist(difference is None,"Controlled fit cannot reproduce its own measured test")
            later_mass = [mass([(r["input"],r["output"]) for r in applied[t["ticket"]]]) for t in starts]
            original=mass(q["steps"])
            insist(all(p is not None and p>0 for p in later_mass) and np.isclose(-np.log(later_mass).mean(),q["heldout_log_loss"],atol=1e-8,rtol=0)
                   and original is not None and np.isclose(original,q["probability"],atol=1e-8,rtol=0)
                   and np.isclose(cell(q["prefix"],q["steps"])["probability"],q["probability"],atol=1e-8,rtol=0),
                   "Controlled query score differs from the measured and later responses")
            qualified.append({"scope":block["scope"],"prefix":q["prefix"],"steps":q["steps"],
                              "later_tickets":q["later_tickets"],"later_events":sorted(later_events),"rank":rank})
    return {"tickets":len(records),"overlapping":sorted(overlap),"qualified_queries":qualified}


def checked_controlled_history_read(ledger, eid, ticket, feedback, model, qualification, withdrawn):
    import numpy as np

    binding = ticket["controlled"]
    record, _ = ledger[eid]
    action = ":".join(map(str,action_key(record["action"])))
    refs = []
    predecessor = record["before_ref"]
    bounded=temporal_input_protocol(model)
    while predecessor in ledger:
        row, current = ledger[predecessor]
        if bounded and not temporal_refs(ledger,predecessor,1):
            break
        if not row["action"]["id"] or current["levels_completed"] > ledger[row["before_ref"]][1]["levels_completed"]:
            break
        refs.append(predecessor)
        predecessor = row["before_ref"]
    refs.reverse()
    origin = response_context(ledger[predecessor][1])
    insist(ticket["reads"]==refs and origin==ticket["origin"] and ticket["spectral_ref"]==binding["model_ref"]
           and ledger[model["snapshot"]][0]["sequence"]<record["sequence"]
           and all(ledger[s["event"]][0]["sequence"]<record["sequence"] for ep in model["episodes"] for s in ep["steps"]),
           "Controlled history read an unrelated or future public prefix")
    block, = (b for b in model["spectral"]["prospective_identification"]["blocks"] if b["scope"]==binding["scope"])
    query, = (q for q in block["queries"] if q["status"]=="qualified" and
              digest([block["scope"],q["prefix"],q["steps"]])==binding["query"])
    insist(any(q["scope"]==block["scope"] and q["prefix"]==query["prefix"] and q["steps"]==query["steps"]
               and q["later_tickets"]==query["later_tickets"] for q in qualification["qualified_queries"]),
           "Ordinary history query acquired an unverified operator")
    records={r["ticket"]:r for r in model["prospective_tests"]}
    protocols=[records[t] for t in block["training_tickets"]+query["later_tickets"]]
    reads=sorted({r["event"] for protocol in protocols for r in protocol["receipts"] if r["applied"]})
    insist(all(protocol["origin"]==origin and
               all(ticket["scopes"].get(ctx,{"width":1,"receipts":False})==scope for ctx,scope in protocol["scopes"].items())
               for protocol in protocols) and all(ledger[e][0]["sequence"]<record["sequence"] for e in reads),
           "Controlled history forecast changed the observed response definition")
    symbols=[(":".join(map(str,action_key(ledger[e][0]["action"]))),historical_output(ledger,e,ticket["scopes"])) for e in refs]
    prefix=[digest(["controlled-history-prefix",origin])]
    for a,value in symbols:
        prefix.append(digest([prefix[-1],a,value]))
    insist(query["prefix"] in prefix,"Controlled state was not anchored in the measured history")
    anchor=prefix.index(query["prefix"])
    suffix=symbols[anchor:]
    steps=query["steps"]
    key=digest([ticket["spectral_ref"],binding["query"],prefix[-1],action])
    insist(len(suffix)<len(steps) and [a for a,_ in suffix]==[a for a,_ in steps[:len(suffix)]]
           and steps[len(suffix)][0]==action and key not in withdrawn and
           (binding["anchor"],binding["prefix"],binding["suffix"],binding["reads"],binding["key"])==
           (query["prefix"],prefix[-1],refs[anchor:],reads,key),
           "Controlled forecast replayed an unrelated prefix or a withdrawn query")
    state=np.asarray(query["state"])
    omega=np.asarray(query["termination"])
    operators={tuple(o["test"]):np.asarray(o["matrix"]) for o in query["operators"]}

    def transition(state, action):
        branches={value:state@op for (a,value),op in operators.items() if a==action}
        probabilities={value:float(projected@omega) for value,projected in branches.items()}
        insist(probabilities and all(math.isfinite(p) and -1e-8<=p<=1+1e-8 for p in probabilities.values())
               and math.isclose(sum(probabilities.values()),1.,rel_tol=0.,abs_tol=1e-8),
               "Controlled history forecast changed the normalized operator domain")
        return branches,probabilities

    for a,value in suffix:
        branches,probabilities=transition(state,a)
        insist(probabilities.get(value,0.)>0.,"Controlled history advanced through an unsupported response")
        state=branches[value]/probabilities[value]
    _, probabilities=transition(state,action)
    total=sum(max(0.,p) for p in probabilities.values())
    distribution=ticket["distribution"]
    insist(distribution.keys()==probabilities.keys() and
           all(close(distribution[k],max(0.,p)/total) for k,p in probabilities.items()),
           "Ordinary controlled history distribution differs from the anchored state")
    score=distribution.get(feedback["actual"])
    status=("outside_observed_outputs" if score is None else "zero_observed_mass" if score==0. else "scored")
    insist(feedback["controlled"]=={"evidence":binding,"status":status} and
           (close(feedback["log_probability"],math.log(score)) if score else feedback["log_probability"] is None),
           "Controlled history feedback did not use the frozen prediction")
    if not score:
        withdrawn.add(key)
    return dict(event=eid,model=ticket["spectral_ref"],scope=binding["scope"],query=binding["query"],
                anchor=binding["anchor"],suffix=binding["suffix"],status=status,live=ticket["provenance"]=="live_decision",
                later_tickets=query["later_tickets"])


def check_temporal_episodes(ledger,model):
    seen=set()
    for episode in model["episodes"]:
        insist(episode["steps"], "Empty history training episode")
        prior=None
        for step in episode["steps"]:
            eid=step["event"]
            event,_=ledger[eid]
            before=event["before_ref"]
            source=ledger[before][1]
            insist(eid not in seen and 1<=event["action"]["id"]<=6 and source["levels_completed"]==model["level"],
                   "Repeated or isolated history training action")
            if prior is None:
                insist(episode["origin"]==response_context(source), "History episode changed its public origin")
            else:
                insist(before==prior and temporal_refs(ledger,before,1)==[prior],
                       "History training episode crossed a causal boundary")
            seen.add(eid)
            prior=eid


def history_checks(public, ledger, blob, values):
    artifacts, frozen, probes, contrasts, future = {}, [], [], defaultdict(list), []
    controlled_reads, qualified_models, withdrawn = [], {}, set()
    for path in sorted((public/"learning/histories").glob("*.json")):
        model=load(path)
        if model.get("format")!="response-history/v3":
            continue
        bounded=temporal_input_protocol(getattr(ledger,"session",model),model)
        steps=[s for ep in model["episodes"] for s in ep["steps"]]
        if not steps or not all(s["event"] in ledger for s in steps):
            continue
        if bounded:
            check_temporal_episodes(ledger,model)
        scopes=model.get("scopes",{})
        spectral=model.get("spectral") or {}
        if "output_scopes" in spectral:
            contexts={response_context(ledger[s["event"]][1]) for s in steps}
            insist(set(scopes)==contexts and scopes==spectral["output_scopes"] and
                   digest(scopes)==spectral["output_scope_digest"],
                   "Frozen history model changed its original output scope reads")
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
        controlled = check_prospective_history(public,ledger,blob,values,model)
        artifacts[model["snapshot"]]={"source_cells":exact,"states":len(model["model"]["edges"]) if model["model"] else 0,
            "events":[s["event"] for s in steps],"matrix":result,"prospective_identification":controlled,
            "counterexamples":model["counterexamples"]}
    for eid,(e,raw) in ledger.items():
        if not e["action"]["id"]:
            continue
        before=ledger[e["before_ref"]][1]
        d,check,_,_=values(eid)
        task=d.get("public_relation_task") or {}
        obligation=task.get("obligation") or {}
        question=obligation.get("history") if isinstance(obligation,dict) else None
        actual_probe=False
        if (isinstance(question,dict) and question.get("answer")=="unknown" and not question.get("ticket")
                and isinstance(question.get("scope"),str) and re.fullmatch(r"[0-9a-f]{64}",question["scope"])):
            scope=question["scope"]
            source=blob(scope)
            if source.get("format")!="response-history/v3":
                raise ValueError("History probe lacks its frozen source model")
            model=source["model"]
            symbol=":".join(map(str,action_key(e["action"])))
            state=question["state"]
            mealy=state.get("mealy") if isinstance(state,dict) else state
            if (model and task.get("action")==e["action"] and mealy is not None
                    and all(ref in ledger for ref in task["reads"]) and str(mealy) in model["edges"]
                    and symbol not in model["edges"][str(mealy)] and question.get("changed_action")):
                old={s for s in model["read_events"]}
                actual_probe=all(s in ledger and ledger[s][0]["sequence"]<e["sequence"] for s in old)
                if actual_probe:
                    probes.append({"event":eid,"scope":scope,"state":mealy,"missing_input":symbol,
                                   "public_outcome":raw_class(ledger,eid)})
        hist=d.get("history_prediction")
        fb=check.get("history_prediction_feedback")
        if not hist or not fb:
            continue
        if getattr(ledger,"bounded",False):
            insist(1<=e["action"]["id"]<=6 and hist["reads"]==temporal_refs(ledger,e["before_ref"]),
                   "History forecast used an isolated action or crossed a causal boundary")
        insist(hist["digest"]==digest({k:v for k,v in hist.items() if k!="digest"})==fb["prediction"] and
               (hist["command"],hist["action"],hist["before_ref"])==(e["command_ref"],e["action"],e["before_ref"]),
               "History prediction does not bind to the current intervention")
        actual=historical_output(ledger,eid,hist["scopes"])
        insist(actual==fb["actual"],"History forecast used a different real response")
        if hist.get("controlled"):
            ref=hist["spectral_ref"]
            model=blob(ref)
            if ref not in qualified_models:
                qualified_models[ref]=check_prospective_history(public,ledger,blob,values,model)
            insist(qualified_models[ref],"Controlled history consumer has no qualified model")
            controlled_reads.append(checked_controlled_history_read(
                ledger,eid,hist,fb,model,qualified_models[ref],withdrawn))
        future.extend(check_frozen_future_tests(ledger,eid,hist,fb,blob,lambda k:values(k)[0]["history_prediction"]))
        model=blob(hist["model_ref"]) if hist["model_ref"] else None
        if not model or not hist["point"] or hist["provenance"]!="live_decision":
            continue
        point=hist["point"]
        if not all(s["event"] in ledger and ledger[s["event"]][0]["sequence"]<e["sequence"] for ep in model["episodes"] for s in ep["steps"]):
            continue
        expected="supported" if point["output"]==actual else "refuted"
        insist(expected==fb["verdict"],"Incorrect live RPNI verdict")
        use=(task.get("action")==e["action"] and task.get("intent") in ("test_history_response","test_history_model","test_history_distinction")
             and not (isinstance(task.get("obligation"),dict) and "transfer" in task["obligation"]))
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
    return artifacts,frozen,pairs,probes,future,controlled_reads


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
                generation=chain.get("generation",0)
                if generation==initial.get("generation",0):
                    for before,after in zip(initial["chains"],chain["chains"],strict=True):
                        insist(after["completed"]>=before["completed"] and after["draws"][:len(before["draws"])]==before["draws"],
                               "Lost or duplicated chain history")
                else:
                    insist(initial["status"]=="readaptation_required" and generation==initial["generation"]+1
                           and chain["history"]==initial["history"]+
                           [{k:initial[k] for k in ("generation","strategy","failure","chains")}],
                           "A failed HMC generation was lost or reused")
                if (old_pid and entry["worker_pid"] and old_pid!=entry["worker_pid"]
                        and job.get("format")=="frozen-response-fit/v4"
                        and initial["status"] in ("continuation_required","readaptation_required")):
                    from tddesc_compute import posterior
                    artifact=blob(member["artifact"])
                    posterior_identity(job,artifact["artifact"],chain)
                    payload={"artifact":artifact["artifact"],"samples":job["samples"],"contract":job["posterior_contract"],
                             "schema_sha256":job["schema_digest"],"threads":job["fitting"]["backend"]["threads"],
                             "policy":job["fitting"]["posterior"]}
                    continuous=posterior.sample(payload)
                    while (continuous!=chain and continuous["status"] in ("continuation_required","readaptation_required")
                           and (continuous["generation"],continuous["chains"][0]["completed"]) <=
                           (generation,chain["chains"][0]["completed"])):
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
                            "arrivals":record["new_obligations"],"denied":record["from_manifest"],
                            "counterexamples":record.get("counterexamples", [])}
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


def refuted_library_reads(decision, check, prediction, event, prior, response, earlier, previous_action, library_ids):
    from scripts.v14_public_validation import checked_query_contracts, revision_ports, semantic_digest

    eid = event["event_id"]
    scoped_revisions = defaultdict(list)
    for revision in check.get("revisions", ()):
        if (revision.get("event_ref") == eid and revision.get("domain_continuous") is True and
                revision.get("replacement") != revision.get("withdrawn")):
            for ref in revision.get("refuted_queries", ()):
                scoped_revisions[ref].append(revision)
    if not scoped_revisions:
        return []
    frozen = prediction.get("predicted_values", {})
    candidates = {}
    for q in frozen_claims(decision):
        ref = q["query_ref"]
        if ref not in scoped_revisions or q["guard"] != "proven" or q["holds"] is None:
            continue
        revisions = [r for r in scoped_revisions[ref] if r["withdrawn"] == q["definition_version"] and
                     r.get("parent_semantics") == q["semantic_digest"] == semantic_digest(r["parent_meaning"]) and
                     r.get("replacement_semantics") == semantic_digest(r["replacement_meaning"])]
        reads = set(q.get("definition_reads", ())) | {r["definition"] for r in q.get("relation_reads", ())}
        if not (dependencies := reads & library_ids) or not revisions:
            continue
        pre = frozen.get("claim-" + ref, {})
        insist(q["before_ref"] == event["before_ref"] and q["action"] == event["action"] and
               all(pre.get(field, []) == q.get(field, []) for field in ("definition_reads", "relation_reads")),
               "The library dependency was not read by the frozen query")
        candidates[ref] = dict(query=ref, definitions=sorted(dependencies),
            withdrawn=q["definition_version"], replacement=revisions[0]["replacement"])
    if not candidates:
        return []
    insist(prediction["created_before_command"] == {"command_id": event["command_ref"], "sequence": event["sequence"]}
           and prediction["action"] == event["action"] and check.get("event_ref") == eid,
           "Counterexample was not measured against the original dispatch")
    facts, uses = checked_query_contracts(decision, check, prediction, event, prior, response, earlier)
    facts = revision_ports(facts, uses, decision, check, prediction, event, prior, response, earlier,
                           previous_action, set(), requested=set(candidates))
    return [candidates[f["ref"]] for f in facts if f["status"] == "refuted" and f["ref"] in candidates]


def observe(public):
    from tests.bench.v14_program_process import circuit_dispatch_changed
    public=Path(public)
    ledger,blob=authenticated(public)
    values=lru_cache(maxsize=1024)(lambda eid:class_cells(public,ledger,eid))
    circuits,cache={},{}
    choices,agenda_changes,information_orders,relation_orders=[],[],[],[]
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
        if row["live"]:
            order,secondary=verified_information_order(d,e,p,blob,cache,ledger=ledger)
            if p.get("selected_output_distinction") or d.get("output_distinction_comparison"):
                order=verified_output_distinction_order(d,e,p,blob,cache,values,prior=ledger[e["before_ref"]][1],ledger=ledger)
            if order:
                information_orders.append(order)
                if order["numerical_alternatives"]>1:
                    choices.append(eid)
            if secondary:
                relation_orders.append(secondary)
        if row["live"] and trial and trial["action"]==e["action"]:
            insist(trial["obligation"]["model_ref"]==p["model_ref"] and trial["obligation"]["weight_version"]==p["weight_version"]
                   and close(trial["information"],p["value"]), "Arbitration credited a different information calculation")
            if p["value"]>0 and circuit_dispatch_changed(d):
                agenda_changes.append(eid)
    jobs=[v for k,v in cache.items() if type(k) is str]
    scopes={j["schema"] for j in jobs}
    schema_reencoded=any(a["schema"]!=b["schema"] and set(a["events"])<=set(b["events"]) and not
                         (a["unknown_encoders"] or b["unknown_encoders"]) for a in jobs for b in jobs)
    live=[r for r in circuits.values() if r["live"] and r["verified"]]
    later_conflict=any("structural_conflict" in r["statuses"] and "scored" in r["statuses"] for r in live)
    missing=any(None in s["values"] for job in jobs for p in (public/"learning/circuit-jobs").glob(job["id"]+".json")
                for s in blob(load(p)["ref"])["job"]["samples"])
    posterior=[r for r in live if r["posterior"]]
    histories,hist_preds,pairs,probes,future_tests,controlled_reads=history_checks(public,ledger,blob,values)
    exact=[h for h in histories.values() if h["source_cells"]]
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
    reopened=[]
    replay_jobs={r["manifest"]:r for r in lineage} if stale else {}
    for r in stale:
        old=next((s for s in with_frontier if s["job"]==r["old_output_rejected"]["from"]),None)
        if not old or old["manifest"] not in by_input or not r["fixed"] or r["final"]==old["final"]:
            continue
        bundle=by_input[old["manifest"]]
        old_ids={v["stable_id"] for v in bundle.get("library",[])}
        for eid in r["old_output_rejected"]["arrivals"]:
            if eid not in ledger or eid not in r["source_events"]:
                continue
            e,response=ledger[eid]
            previous=ledger.get(e["before_ref"])
            if not previous or not e["action"]["id"]:
                continue
            prediction_path=public/"predictions"/(e["command_ref"]+".json")
            if not prediction_path.is_file():
                continue
            earlier={id for id,(row,_) in ledger.items() if row["sequence"] < e["sequence"]}
            decl,checks,_,_=values(eid)
            rejected=refuted_library_reads(decl,checks,read_public_prediction(public,prediction_path.name),e,previous[1],response,earlier,
                                           previous[0]["action"]["id"],old_ids)
            causes=r["old_output_rejected"]["counterexamples"]
            if causes:
                declared={q["query"]:q for witness in causes if witness["event"]==eid for q in witness["reads"]}
                independently_rejected={q["query"]:q for q in rejected}
                insist(all(q in independently_rejected and set(cause["definitions"]) <= set(independently_rejected[q]["definitions"])
                           and all(cause[k]==independently_rejected[q][k] for k in ("withdrawn","replacement"))
                           for q,cause in declared.items()), "Search handoff differs from its actual frozen counterexample")
                rejected=[q for q in rejected if q["query"] in declared]
            if rejected:
                replay_jobs[old["manifest"]]=old
                reopened.append({"event":eid,"old":old["job"],"new":r["job"],"rejected":rejected})
    proofs=independently_replay_proofs(public,list(replay_jobs.values()))
    lineage_manifests={r["manifest"] for r in lineage}
    history_refuted=[r["event"] for r in hist_preds if r["verdict"]=="refuted"]
    repaired=[h for h in exact if set(h["counterexamples"]) & set(history_refuted)]
    posterior_evidence={"members":list(circuits.values()),"jobs":jobs,"later_member_conflict":later_conflict,
                        "reencoded_schemas":sorted(scopes),"unknown_variable_encoders":sorted({v for j in jobs for v in j["unknown_encoders"]})}
    history_evidence={"artifacts":histories,"frozen_feedback":hist_preds,"distinguishing_pairs":pairs,
                      "confirmed_missing_edge_probes":probes,"future_test_feedback":future_tests,
                      "controlled_prediction_reads":controlled_reads}
    search_evidence={"jobs":stitch,"library_lineage":[x["job"] for x in lineage],"stale_inputs":[x["job"] for x in stale],
                     "independent_proof_replays":proofs,"reopened_after_public_counterexample":reopened}
    interactions=[r for j in jobs for r in j["interactions"]]
    independent=[r for r in live if r["accuracy"] and r["independence"] in ("independent_heldout_episode","preregistered_independent_intervention")]
    evaluated={m for row in independent for m in row["verified"]}
    joint=any(r["member"] in evaluated and max(r["single"])<1e-12 and r["joint"]>1e-8 for r in interactions)
    rare=any(r["member"] in evaluated and r["min_count"]<r["max_count"] for r in interactions)
    consumed_families={j["member_families"][m] for j in jobs for r in live if j["id"]==r["model"] for m in r["verified"]}
    qualified_later_tickets={ticket for h in histories.values() if h["source_cells"] and (x:=h["prospective_identification"])
                             for q in x["qualified_queries"] for ticket in q["later_tickets"]}
    refined_tickets={t["ticket"] for t in future_tests
                       if t["qualification"]=="live_decision" and t["status"] in ("matched","mismatched")
                       and t["selection"]=="frozen_history_conflict" and t["witness"] in history_refuted
                       and t["ticket"] in qualified_later_tickets}
    session=public/"learning/session.json"
    version=load(session).get("cognitive_closure_version",0) if session.is_file() else 0
    used_tickets = {ticket for r in controlled_reads if r["live"] and r["status"]=="scored"
                    for ticket in r["later_tickets"] if ticket in refined_tickets}
    qualifying_tickets = refined_tickets if version < 16 else used_tickets
    identified=any(r["event"] in choices and r["posterior"] and any(j["id"]==r["model"] and "public_history" in j["variables"] for j in jobs) for r in live)
    from tests.bench.v14_acceptance_verdicts import dimensions
    return {
        "P28":dimensions(posterior_evidence,dict(independent=independent,joint=joint,rare=rare)),
        "P29":dimensions(posterior_evidence,dict(reencoded=schema_reencoded,missing=missing,conflict=later_conflict,
            latent="latent-split" in consumed_families,shared="shared-response-factors" in consumed_families)),
        "P30":(bool(pairs and repaired and experiments),history_evidence),
        "P31":(bool(qualifying_tickets),dict(history_evidence,original_ticket_chains=sorted(qualifying_tickets))),
        "P35":(bool(stale and any(p["id"] in lineage_manifests for p in proofs)),search_evidence),
        "P41":(bool(reopened),search_evidence),
        "I08":dimensions(posterior_evidence,dict(posterior=posterior,conditioned=any(r["random_evidence"] for r in posterior),
            unconditioned=any(not r["random_evidence"] for r in posterior),missing=missing,
            zero_denominator=any(r["zero_denominator"] for r in circuits.values()))),
        "I09":dimensions(posterior_evidence,dict(reencoded=schema_reencoded,multiple=any(j["multiframe_or_declarations"] for j in jobs))),
        "I10":dimensions({"same_target_restarts":continued,"live_parameter_queries":posterior,"localized_conflict":later_conflict},
            dict(optimizer=any(x["complete"] and x["kind"]=="optimizer" for x in continued),
                 posterior_resume=any(x["complete"] and x["kind"]=="posterior" for x in continued),
                 posterior=posterior,conflict=later_conflict)),
        "I13":(bool(with_frontier),search_evidence),
        "I16":(bool(repaired and pairs and probes and any(x["scope"]=="merged_state_prediction" for x in hist_preds)),history_evidence),
        "learned_probabilistic_state":(identified and bool(experiments),{"circuit_choices":choices,"history_choices":experiments}),
        "public_circuit_choice":(bool(choices),{"action_changes":agenda_changes,"numerical_choices":information_orders,
                                                "secondary_orders":relation_orders,"checked_models":jobs}),
        "public_history_choice":(bool(probes),history_evidence),
        "stitch_growth":(bool(lineage),search_evidence),
    }
