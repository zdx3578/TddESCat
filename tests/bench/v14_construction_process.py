"""Constructive learning observations from original public events and actual consumers."""
from collections import defaultdict
from functools import lru_cache
from itertools import product
import math
from hashlib import sha256
from pathlib import Path
import json
import re
import zlib

from tests.bench.v14_numeric_process import construction_sources, digest, load, observe as observe_numeric
from scripts.check_v13_process import public_response

IDS=("P26","P27","P32","P40","P42","compression_preservation_and_cost","open_definition_reuse","public_domain_revision")


def components(frame, diagonal):
    steps=[(0,1),(0,-1),(1,0),(-1,0)]
    if diagonal:
        steps += [(1,1),(1,-1),(-1,1),(-1,-1)]
    free={(x,y) for y,row in enumerate(frame) for x in range(len(row))}
    owner={}
    parts=[]
    while free:
        x,y=free.pop()
        color=frame[y][x]
        search=[(x,y)]
        for a,b in search:
            owner[a,b]=len(parts)
            for dx,dy in steps:
                p=a+dx,b+dy
                if p in free and frame[p[1]][p[0]]==color:
                    free.remove(p)
                    search.append(p)
        parts.append((color,set(search)))
    return owner,parts,steps


def incidence(frame, grouping, support):
    owner,parts,steps=grouping
    cells={(x,y) for x,y,c in support if (x,y) in owner and frame[y][x]==c}
    ids={owner[p] for p in cells}
    if len(cells)!=len(support) or not ids or set().union(*(parts[i][1] for i in ids))!=cells:
        return "?"*16
    colors={parts[owner[p]][0] for x,y in cells for dx,dy in steps for p in [(x+dx,y+dy)]
            if p in owner and owner[p] not in ids}
    return "".join("1" if c in colors else "0" for c in range(16))


def check_factor(view):
    objects,attrs,rows=view["objects"],view["attributes"],view["rows"]
    if len(set(objects))!=len(objects) or len(set(attrs))!=len(attrs) or len(rows)!=len(objects):
        raise ValueError("Incidence domain has duplicate or missing members")
    cells={(o,a):r[j] for o,r in zip(objects,rows,strict=True) for j,a in enumerate(attrs)}
    if any(len(r)!=len(attrs) for r in rows) or set(cells.values())-{"0","1","?"}:
        raise ValueError("Partial incidence uses an invalid truth or shape")
    concepts=[]
    for seed in view["seeds"]:
        if not seed:
            continue
        intent=[a for a in attrs if all(cells[o,a]=="1" for o in seed)]
        if not intent:
            continue
        extent=[o for o in objects if all(cells[o,a]=="1" for a in intent)]
        possible=[o for o in objects if all(cells[o,a]!="0" for a in intent)]
        c={"extent":extent,"intent":intent,"possible":possible}
        if c not in concepts:
            concepts.append(c)
    if concepts!=view["concepts"]:
        raise ValueError("Closure, known extent or possible extent differs from the real incidence")
    covered={(o,a) for f in view["factors"] for o in f["extent"] for a in f["intent"]}
    yes={k for k,v in cells.items() if v=="1"}
    if (covered | set(map(tuple,view["residual"])) != yes or covered-set(yes) or
            set(map(tuple,view["negative"]))!={k for k,v in cells.items() if v=="0"}):
        raise ValueError("Boolean rectangles lost explicit false, unknown or residual cells")
    return set(cells.values())


def factor_evidence(public,events,used):
    views=[]
    cache={}
    for path in (public/"publication"/"constructed").glob("*.json"):
        blob=load(path)
        cert=blob.get("certificate",{})
        if "incidence_views" not in cert:
            continue
        if digest(cert)!=path.stem or blob["certificate_sha256"]!=path.stem:
            raise ValueError("Incidence certificate differs from its content")
        for rec in cert["incidence_views"]:
            view=rec["view"]
            for expected,role in zip(view["rows"],rec["operands"],strict=True):
                e=events.get(role["event"])
                if e is None or e["before_ref"]!=role["before"]:
                    raise ValueError("Factor row uses a different intervention")
                k=role["before"],rec["connectivity"]
                if k not in cache:
                    frame=public_response(public,events[k[0]])["frame"][-1]
                    cache[k]=frame,components(frame,k[1]==8)
                frame,parts=cache[k]
                if incidence(frame,parts,role["support"])!=expected:
                    raise ValueError("Factor incidence differs from the original component neighbourhood")
            truths=check_factor(view)
            closures={r["entry"]["stable_id"] for r in cert["candidates"] if "incidence_closure" in r["generators"]}
            views.append({"certificate":path.stem,"connectivity":rec["connectivity"],"truths":sorted(truths),
                "objects":len(view["objects"]),"rectangles":len(view["factors"]),"used":sorted(closures & used)})
    return views


def valid_groups(rows,n):
    """Independently enumerate inclusion-minimal transversals of a finite clause set."""
    terms={frozenset()}
    for edges in rows:
        clause=frozenset(edges)
        if not clause:
            return set()
        expanded={g for g in terms if g & clause}
        expanded.update(g|{v} for g in terms if not g & clause for v in clause)
        minimal=set()
        for g in sorted(expanded,key=len):
            if not any(m<=g for m in minimal):
                minimal.add(g)
        terms=minimal
    return terms


def guard_evidence(public,events,*,source=None):
    source=source or public
    @lru_cache(maxsize=160)
    def raw(eid):
        return public_response(source,events[eid])
    @lru_cache(maxsize=64)
    def actual_parts(eid):
        return components(raw(eid)["frame"][-1],False)
    def ground(atom,eid):
        before=events[eid]["before_ref"]
        if before not in events:
            return None
        if atom["kind"] in ("previous_public_action","public_action_suffix"):
            expected=atom["actions"] if "actions" in atom else [atom["id"]]
            history=[]
            cursor=before
            while cursor in events and len(history)<len(expected):
                c=events[cursor]
                if not c["action"]["id"] or c["before_ref"] not in events or raw(cursor)["levels_completed"]!=raw(c["before_ref"])["levels_completed"]:
                    return None
                history.append(c["action"]["id"])
                cursor=c["before_ref"]
            return list(reversed(history))==expected if len(history)==len(expected) else None
        if atom["kind"]=="component_color":
            at=tuple(atom["position"])
            owner,parts,_=actual_parts(before)
            if at not in owner:
                return None
            pigment,cells=parts[owner[at]]
            x,y=min(x for x,y in cells),min(y for x,y in cells)
            if at!=(x,y) or {(u-x,v-y) for u,v in cells}!=set(map(tuple,atom["offsets"])):
                return None
            return pigment==atom["color"]
        return NotImplemented
    scopes={}
    certs=[]
    for path in (public/"learning"/"guard-proofs").glob("*/input.json"):
        inputs=load(path)
        ids=inputs["events"]
        if any(i not in events for i in ids) or len(ids)!=len(set(ids)):
            continue
        literals=inputs["literals"]
        if [json.loads(k) for k in literals]!=inputs["atoms"]:
            raise ValueError("Guard candidate changed its identity")
        rows=inputs["false_literals"]
        if len(rows)!=len(inputs["negative"]) or any(i<1 or i>len(literals) for c in rows for i in c):
            raise ValueError("Guard counterexample lies outside the declared finite scope")
        independent=bool(literals)
        atoms=inputs["atoms"]
        for i in inputs["positive"]:
            values=[ground(a,ids[i-1]) for a in atoms]
            if any(v is False for v in values):
                raise ValueError("Raw public precondition contradicts a declared true literal")
            independent &= all(v is True for v in values)
        for i,clause in zip(inputs["negative"],rows,strict=True):
            for j,atom in enumerate(atoms,1):
                truth=ground(atom,ids[i-1])
                if truth is None or truth is NotImplemented:
                    independent=False
                elif (truth is False)!=(j in clause):
                    raise ValueError("Independent public predicate differs from the exclusion certificate")
        solutions=valid_groups(rows,len(literals))
        for result in path.parent.glob("*.json"):
            if result==path:
                continue
            data=load(result)
            if data["scope"]!=path.parent.name or digest(data)!=result.stem:
                raise ValueError("Guard exclusion record changed")
            observed=set(map(frozenset,data["solutions"]))
            if not observed<=solutions or (data["complete"] and data["max_atoms"] is None and observed!=solutions):
                raise ValueError("Retained guards differ from independent finite enumeration")
            if data["complete"] and (data["pending"] or data["deferred"]):
                raise ValueError("Undischarged deterministic search advertised exhaustion")
            for p in data["pruning"]:
                group,reason=map(frozenset,(p["group"],p["reason"]))
                if p["kind"]=="has_adequate_subset":
                    valid=reason in solutions and reason<=group
                elif p["kind"]=="no_known_excluding_literal":
                    valid=any(i in reason and not c for i,c in zip(inputs["negative"],rows,strict=True))
                else:
                    parent=path.parent.parent/str(data["parent"])/"input.json"
                    old=load(parent) if parent.is_file() else None
                    valid=p["kind"]=="revalidated_minimal" and old is not None and group in solutions and reason in valid_groups(old["false_literals"],len(old["literals"])) and {old["literals"][j-1] for j in reason}=={literals[j-1] for j in group}
                if not valid:
                    raise ValueError("A pruned hypothesis has no scoped certificate")
            record={"scope":data["scope"],"parent":data["parent"],"complete":data["complete"],
                "raw_checked":independent,"dispositions":sorted({r["kind"] for r in data["pruning"]}),"events":ids}
            certs.append(record)
            scopes[data["scope"]]=inputs
    return certs


def wire_key(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"))


def mapping(pairs):
    return {wire_key(x["key"]):x["value"] for x in pairs}


def state_policy(context, artifact):
    """Replay a lifted or concrete branching policy against the same original finite transition."""
    if not artifact or not artifact.get("policy"):
        return False
    states=set(map(wire_key,context["states"]))
    goal=set(map(wire_key,context["goal"]))
    enabled={k:set(map(wire_key,v)) for k,v in mapping(context["enabled"]).items()}
    observations=mapping(context["observations"])
    versions=mapping(context["versions"])
    scope={(wire_key(r["state"]),wire_key(r["action"])):r["scope"] for r in context["transitions"]}
    def replay(node,belief):
        if not belief or not belief<=states or not belief<=set(map(wire_key,node["belief"])):
            return False
        if any(versions.get(k)!=v for k,v in mapping(node["dependencies"]).items()):
            return False
        if node["action"] is None:
            return belief<=goal
        action=wire_key(node["action"])
        children=mapping(node["branches"])
        successors=defaultdict(set)
        for state in belief:
            edge=scope.get((state,action))
            if action not in enabled.get(state,()) or not edge or edge["domain"]!="proven" or not edge["complete"] or edge["failed"] or not edge["states"]:
                return False
            for target in map(wire_key,edge["states"]):
                labels=observations.get(target,())
                if not labels:
                    return False
                for label in map(wire_key,labels):
                    successors[label].add(target)
        return all(label in children and replay(children[label],child) for label,child in successors.items())
    return replay(artifact["policy"],set(map(wire_key,context["belief"])))


def stochastic_pruning(public,events):
    """An admitted random outcome changes weight; only excluded support removes a member in this scope."""
    from tests.bench import v14_computation_process as pc
    if not (public/"learning"/"circuit-jobs").is_dir():
        return []
    ledger,blob=pc.authenticated(public)
    values=lru_cache(maxsize=128)(lambda eid:pc.class_cells(public,ledger,eid))
    cache,past,results={},{},[]
    for eid,(event,_) in ledger.items():
        if not event["action"]["id"]:
            continue
        dec,check,_,_=values(eid)
        p,feedback=dec.get("circuit_prediction"),check.get("circuit_prediction_feedback")
        if not p or not feedback or not set(blob(p["model_ref"])["job"]["construction_events"])<=events.keys():
            continue
        verified=pc.circuit_observation(public,ledger,blob,eid,p,feedback,values,cache)
        if not verified["live"]:
            continue
        model=blob(p["model_ref"])
        scope=(p["model_ref"],p["scope"],p["stratum"])
        history=past.setdefault(scope,{})
        loss={r["identity"]:math.log(r["prior"]) for r in model["job"]["structures"] if model["members"].get(r["identity"],{}).get("status")=="fitted"}
        excluded=set()
        if any(r not in history for r in p["weight_events"]):
            continue
        evidence=[history[r] for r in p["weight_events"]]
        for r in evidence:
            for mid,status in r.items():
                if status["fate"]=="structural_conflict":
                    excluded.add(mid)
                elif status["fate"]=="scored":
                    loss[mid]+=status["logp"]
        survivors=set(loss)-excluded
        peak=max((loss[m] for m in survivors),default=0)
        norm=sum(math.exp(loss[m]-peak) for m in survivors)
        new={}
        positions=list(product(*(t["domain"] for t in p["targets"])))
        for member,outcome in zip(p["members"],feedback["members"],strict=True):
            mid=member["id"]
            weight=(math.exp(loss[mid]-peak)/norm if mid in survivors else 0)
            if not pc.close(weight,member["weight"]):
                raise ValueError("Recomputed public member weight or exclusion differs")
            for oldid,r in zip(p["weight_events"],evidence,strict=True):
                if mid in r and r[mid]["multi"] and r[mid]["fate"]=="scored" and weight>0:
                    results.append({"previous":oldid,"event":eid,"member":mid,"status":"stochastic_survived"})
                if mid in r and r[mid]["fate"]=="structural_conflict" and mid in excluded and weight==0:
                    results.append({"previous":oldid,"event":eid,"member":mid,"status":"scoped_exclusion"})
            f=member["forecast"]
            if f["status"]!="supported":
                continue
            match=[i for i,r in enumerate(positions) if all(a is None or a==v for a,v in zip(feedback["actual"],r,strict=True))]
            admitted=any(f["structural_support"][i] for i in match)
            if outcome["status"]=="structural_conflict" and (admitted or all(a is None for a in feedback["actual"])):
                raise ValueError("Unresolved or supported public outcome pruned a random member")
            new[mid]={"fate":outcome["status"],"logp":outcome["log_probability"],
                      "multi":sum(v>0 for v in f["probabilities"])>1}
        history[eid]=new
    return results


def compressions(public):
    outcomes=defaultdict(list)
    base=public/"learning"
    for path in (base/"compression").glob("*.json"):
        data=load(path)
        if digest(data)!=path.stem:
            raise ValueError("Compression cost ledger digest changed")
        receipt=base/"compression-publication"/path.name
        if not receipt.is_file():
            continue
        published=load(receipt)
        if published["id"]!=path.stem or published["stored_bytes"]!=path.stat().st_size:
            raise ValueError("Compression publication differs from its physical artifact")
        for row in data["decisions"]:
            op=row.get("operands")
            if not op or "total" not in row:
                continue
            artifacts=[]
            for name in ("direct","alternative"):
                obj=op[name]
                raw=(base/"compression-operands"/obj["sha256"]).read_bytes()
                if len(raw)!=obj["bytes"] or sha256(raw).hexdigest()!=obj["sha256"]:
                    raise ValueError("Compression operands differ from the measured artifacts")
                artifacts.append(raw)
            a,b=artifacts
            kind=row["kind"]
            if kind=="raw":
                equal=zlib.decompress(b)==a
            elif kind=="search":
                equal=set(map(tuple,json.loads(a)))==set(map(tuple,json.loads(b)))
            elif kind=="state":
                env=op.get("context")
                if not env:
                    continue
                c=(base/"compression-operands"/env["sha256"]).read_bytes()
                if sha256(c).hexdigest()!=env["sha256"] or len(c)!=env["bytes"]:
                    raise ValueError("Concrete policy model changed")
                equal=all(state_policy(json.loads(c),json.loads(choice)) for choice in (a,b))
            else:
                equal=json.loads(a)==json.loads(b)
            if row["status"]=="materialized" and not equal:
                raise ValueError("Chosen alternate changed its compiled observation")
            total=row["total"]
            required={n+u for n in ("direct","alternative","verification","setup","lookup","reuse","record") for u in ("_ns","_allocated")}
            if set(total)!=required or any(type(v)!=int or v<0 for v in total.values()) or row["uses"]<row["paired_trials"]:
                raise ValueError("Compression report lacks cumulative work")
            trial=(row["alternative"]<row["baseline"])
            if row["status"] in ("materialized","retained_source") and trial!=(row["status"]=="materialized"):
                raise ValueError("Physical choice contradicts the measured objective")
            outcomes[kind].append({"scope":row["scope"],"consumed_by":row["consumer"],"equivalent":equal,
                "status":row["status"],"uses":row["uses"],"paired":row["paired_trials"],
                "total":total,"publication_ns":published["elapsed_ns"],"objective":row["objective"]})
    return dict(outcomes)


def type_sort(text,registry,slots):
    stream=iter(re.findall(r"[^()\s]+|[()]",text))
    def visit(token):
        if token.startswith("$"):
            return slots[int(token[1:])]
        if token!="(":
            if re.fullmatch(r"i-?\d+",token):
                return "Integer"
            if re.fullmatch(r"color\d+",token):
                return "Color"
            return registry[token][1]
        name=next(stream)
        args=[]
        for t in stream:
            if t==")":
                break
            args.append(visit(t))
        if args!=registry[name][0]:
            raise ValueError("Source term failed typed substitution")
        return registry[name][1]
    result=visit(next(stream))
    if next(stream,None) is not None:
        raise ValueError("Malformed typed source term")
    return result


def typed_sources(public,defs,sources):
    valid=[]
    if not sources:
        return valid,[]
    folder=public/"publication"
    record=load(folder/("construction-"+load(folder/"current.json")["construction"]+".json"))
    types={r["symbol"]:(r["inputs"],r["output"]) for r in record["signature"]["operators"]}
    types.update({ref:(d["parameter_sorts"],d["result_sort"]) for ref,d in defs.items()})
    for e in record["evidence"]:
        ref=e["stable_id"]
        if e["events"] not in sources.get(ref,()):
            continue
        d=defs[ref]
        used=re.findall(r"\?#(\d+)",d["pattern_text"])
        for term,args,slots in zip(e["inputs"],e["substitutions"],e["slot_sorts"],strict=True):
            if [type_sort(a,types,slots) for a in args]!=d["parameter_sorts"] or type_sort(term,types,slots)!=d["result_sort"]:
                raise ValueError("Anti-unification changed an input's port sort")
        valid.append({"definition":ref,"events":e["events"],"shared":len(used)>len(set(used))})
    rejected=[]
    for path in (public/"learning").glob("*/observations.json"):
        for binding in load(path).get("bindings",{}).values():
            for e in binding.get("type_rejections",()):
                expected=defs[e["definition"]]["parameter_sorts"][e["parameter"]]
                actual=type_sort(e["input"],types,e["slots"])
                if expected!=e["expected"] or actual!=e["actual"] or expected==actual:
                    raise ValueError("Unsound typed term rejection")
                rejected.append({"event":binding["event_ref"],"definition":e["definition"]})
    return valid,rejected


def used_relations(decision):
    def walk(x):
        if isinstance(x,dict):
            if x.get("kind")=="relation_predicate":
                yield from x.get("definition_ids",())
            for v in x.values():
                yield from walk(v)
        elif isinstance(x,list):
            for v in x:
                yield from walk(v)
    chosen=[c for c in decision.get("candidates",()) if c["action"]==decision["action"]]
    return set(walk(decision.get("relations",()))) | set(walk([r for c in chosen for r in c.get("relation_reads",())]))



def observe(public: Path):
    numeric=observe_numeric(public)
    defs,proofs=construction_sources(public)
    events={e["event_id"]:e for p in (public/"events").glob("*.json") for e in [load(p)]}
    used=set()
    domain_use=[]
    replacements=defaultdict(list)
    remote=[]
    earlier=set()
    for e in sorted(events.values(),key=lambda r:r["sequence"]):
        path=public/"decisions"/(e["command_ref"]+".json")
        if not path.is_file():
            earlier.add(e["event_id"])
            continue
        d=load(path)
        used.update(used_relations(d))
        prediction=public/"predictions"/path.name
        if prediction.is_file():
            pred=load(prediction)
            scopes=pred.get("predicted_values",{})
            for q in d.get("effect_declarations",()):
                key=q.get("numeric_scope")
                scope=scopes.get("numeric-scope-"+key) if key else None
                if scope and scope["family"]=="count":
                    domain_use.append((e["event_id"],scope["instance"],scope["source"]["template"],q))
            receipt=public/"checks"/path.name
            if receipt.is_file():
                check=load(receipt)
                for change in check.get("revisions",()):
                    if change.get("domain_continuous") and change.get("event_ref")==e["event_id"]:
                        replacements[e["event_id"]].append(change)
                if e["action"]["id"]==6 and any("qualification" in q for q in d.get("effect_declarations",())):
                    from scripts.v14_public_validation import checked_query_contracts
                    prior=public_response(public,events[e["before_ref"]])
                    resp=public_response(public,e)
                    facts,_=checked_query_contracts(d,check,pred,e,prior,resp,earlier)
                    before,after=prior["frame"][-1],resp["frame"][-1]
                    owner,view,_=components(before,False)
                    clicked=view[owner[e["action"]["x"],e["action"]["y"]]][1]
                    for f in facts:
                        cells={(x,y) for x,y,_ in f["support"]}
                        if f["status"]=="supported" and cells.isdisjoint(clicked) and any(before[y][x]!=after[y][x] for x,y in cells):
                            remote.append({"event":e["event_id"],"query":f["ref"],"sources":f["reads"]})
        earlier.add(e["event_id"])
    factors=factor_evidence(public,events,used)
    typed,rejections=typed_sources(public,defs,proofs)
    guard=guard_evidence(public,events)
    compression=compressions(public)
    validated=numeric["P20.numeric_domain"][1]["verified_queries"]
    consumed=numeric["P25.constructed_definition"][1]["prospective_uses"]
    physical={"raw","relation","algebra","semantic","program","state","search"}
    preserved={k for k,v in compression.items() if any(r["equivalent"] and r["uses"]>1 and r["paired"] for r in v)}
    costs=physical==preserved
    revisions=[]
    checked={(r["event"],r["query"]):r["status"] for r in validated}
    by_version=defaultdict(list)
    for event,scope,template,q in domain_use:
        by_version[q["definition_version"]].append((event,scope,template,q))
    for event,changes in replacements.items():
        for change in changes:
            for old,scope,template,q in by_version[change["withdrawn"]]:
                if old!=event or q["query_ref"] not in change.get("refuted_queries",()) or checked.get((event,q["query_ref"]))!="refuted":
                    continue
                if any(digest(change[k+"_meaning"])!=change[k+"_semantics"] for k in ("parent","replacement")):
                    raise ValueError("Revised domain meaning differs from declared ancestry")
                for later,new,t,r in by_version[change["replacement"]]:
                    if (events[later]["sequence"]>events[event]["sequence"] and new!=scope and t==template and
                            q["port"]==r["port"] and q["semantic_digest"]==change["parent_semantics"] and
                            r["semantic_digest"]==change["replacement_semantics"] and checked.get((later,r["query_ref"]))=="supported"):
                        revisions.append({"counterexample":event,"old_scope":scope,"event":later,"new_scope":new})
    roles=numeric["P18.joint_support"][1]["joint_writes"]
    phase=numeric["P21.numeric_phase"][1]["delayed_queries"]
    parts={"remote":bool(remote),"typed_resource":bool(validated),"registered":bool(consumed),"multi_object":bool(roles),
        "condition":any(r["guard"] for r in validated),
        "history":any(any(k=="previous-public-action" for k,v in r["guard"]) for r in validated),
        "delayed":bool(phase)}
    stochastic=stochastic_pruning(public,events)
    deterministic=(any(r["complete"] and r["raw_checked"] and "has_adequate_subset" in r["dispositions"] for r in guard) and
        any(r["parent"] and r["raw_checked"] and "revalidated_minimal" in r["dispositions"] for r in guard) and
        any(not r["complete"] for r in guard))
    protected=any(r["status"]=="stochastic_survived" for r in stochastic)
    guarded=bool(deterministic and protected and any(v["guard"] and v["status"]=="refuted" for v in validated))
    factored=any(set(r["truths"])=={"0","1","?"} and r["used"] and r["rectangles"] for r in factors)
    extended={}
    if costs:
        from tests.bench.v14_computation_process import observe as computations
        from tests.bench.v14_program_process import observe as programs
        mechanisms=computations(public)
        functions=programs(public)
        fulfilled=lambda k: (functions if k in functions else mechanisms)[k][0]
        extended={"raw":fulfilled("P09"),"relation":all(map(fulfilled,("P10","P11","P15","I03"))),
            "algebra":all(map(fulfilled,("P16","I05","I06"))),
            "semantic":bool(factored and typed and consumed and revisions),
            "program":all(map(fulfilled,("P34","P35","P36"))),
            "state":all(map(fulfilled,("P30","P31","P33","I16"))),"search":guarded and fulfilled("P41") and fulfilled("I13")}
    return {
        "P26":(all(parts.values()),{"observed":parts,"remote":remote,"role_writes":roles,"delayed":phase}),
        "P27":(bool(factored),{"factor_views":factors}),
        "P32":(bool(consumed and rejections and any(r["shared"] for r in typed)),{"verified_sources":typed,"real_type_rejections":rejections,"used":consumed}),
        "P40":(guarded,{"finite_guard_proofs":guard,"verified_stochastic_fates":stochastic,"pending_frontier":any(not r["complete"] for r in guard)}),
        "P42":(costs and all(extended.values()),{"physical_consumers":sorted(preserved),"categories":compression,
            "extended_semantics":extended,"missing_physical":sorted(physical-preserved)}),
        "compression_preservation_and_cost":(costs,{"certified_families":sorted(preserved),"categories":compression}),
        "open_definition_reuse":(bool(consumed and typed),{"grounded_definitions":typed,"confirmed_uses":consumed}),
        "public_domain_revision":(bool(revisions),{"revisions":revisions}),
    }
