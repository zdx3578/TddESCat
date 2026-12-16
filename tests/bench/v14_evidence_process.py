"""Independently read the causal evidence, dependency and recovery contracts of an original capture."""
import hashlib
import json
import re
import zlib
from collections import defaultdict
from functools import lru_cache

from scripts.check_v13_process import public_response
from scripts.v14_public_prefix import public_blob, read_public_decision
from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_program_process import public_context, verify


def read(path):
    if path.parent.name == "checks":
        from scripts.v14_public_prefix import read_public_check
        return read_public_check(path.parent.parent, path.name)
    return json.loads(path.read_bytes())


def withdraw(body, seq, cutoff, refuted, adopted):
    nodes = body["nodes"]
    old, new = map(frozenset, (body["previous"], body["withdrawn"]))
    verify(old < new and new <= nodes.keys() | seq.keys(), "Invalid change in proof premises")
    verify(all("witness-" + semantic_digest(n) == k for k,n in nodes.items()), "Proof node content changed")

    @lru_cache(None)
    def visit(ref, removed):
        n = nodes[ref]
        own = set(n["event_reads"])
        verify(all(e in seq and seq[e] <= seq[cutoff] for e in own), "Proof used future evidence")
        if ref in removed or own & removed:
            return False, frozenset()
        children = [visit(p, removed) for p in n["parents"]]
        valid = (any if n["kind"] in ("or", "distinct_member") else all)(v for v,_ in children)
        return valid, frozenset(own.union(*(ev for ok,ev in children if ok))) if valid else frozenset()

    cause = body.get("cause")
    linked, alternatives, repeated, controlled = False, False, False, False
    verify(set(body["results"]) == nodes.keys(), "Withdrawal omitted proof nodes")
    for key,n in nodes.items():
        valid,events = visit(key,new)
        measured = body["results"][key]
        verify(valid == measured["valid"] and sorted(events) == measured["events"],
               "Independent proof traversal disagrees with surviving event set")
        if key in (new-old) and n["kind"] == "control_claim" and (cause, tuple(n["detail"])) in refuted:
            linked = cause in seq and seq[cause] <= seq[cutoff]
        if n["kind"] not in ("or","distinct_member") or not valid:
            continue
        live = [p for p in n["parents"] if visit(p,new)[0]]
        lost = [p for p in n["parents"] if visit(p,old)[0] and not visit(p,new)[0]]
        if lost and live:
            alternatives = True
            controlled |= any(nodes[p]["kind"]=="control_claim" and
                              (cutoff,tuple(nodes[p]["detail"])) in adopted for p in live)
        evidence = [visit(p,old)[1] for p in n["parents"]]
        repeated |= bool(evidence and sum(map(len,evidence)) > len(set.union(set(), *evidence)))
    return {"selective":alternatives,"deduplicated":repeated,"confirmed_refutation":linked,"next_control":controlled}


def checked_publication(body, op, public):
    frozen = {r["id"]:r["digest"] for r in body["frozen"]}
    current = {r["id"]:r["digest"] for r in body["current"]}
    match = all(current.get(k)==v for k,v in frozen.items())
    manifest = body["acquired"]
    verify(manifest["library_base_version"]==body["frozen_version"] and
           manifest["evidence_snapshot_id"]==body["inputs"]==body["evidence"],"Background result changed its frozen input")
    if op == "changed_dependency":
        verify(not match, "Valid dependency rejected as stale")
        return {"changed_dependency"}
    verify(match, "Stale result reached the consumer")
    if op == "rejected_consumer":
        verify(body["rechecked"],"Publication rejected without rechecking its consumer")
        return {"consumer_rejected"}
    path = public/"publication"/(body["publication"]+".json")
    data = path.read_bytes()
    verify(hashlib.sha256(data).hexdigest()==body["publication"],"Published library content changed")
    bundle=json.loads(data)
    verify(bundle["frozen_job_sha256"]==body["job"] and bundle["evidence_snapshot_id"]==body["inputs"],"Unrelated publication used")
    if op == "published_rebased":
        rebase=bundle["global_library"]
        verify(rebase["parent_version"]==body["current_version"] and rebase["frozen_version"]==body["frozen_version"]
               and {e["stable_id"]:semantic_digest(e) for e in rebase["entries"] if e["stable_id"] in current}==current,
               "Rebase lost a surviving dependency or changed its source")
        return {"unrelated_preserved","atomic_versions"} | ({"consumer_rechecked"} if body["rechecked"] else set())
    return {"atomic_versions"}


def cognitive_projection(public, digest):
    manifest=json.loads(public_blob(public,digest))
    graph=manifest.get("graph")
    if not graph:
        return None
    types=json.loads(public_blob(public,graph["types"]))
    nodes=[]
    for page in graph["pages"]:
        if isinstance(page,str):
            raw=public_blob(public,page)
        else:
            raw_chunks=set(page.get("raw_chunks", ()))
            verify(page["codec"] in ("zlib-gear-v1","gear-v2") and
                   all(1<=i<=len(page["chunks"]) for i in raw_chunks),"Invalid cognitive compression")
            raw=b"".join(x if i in raw_chunks else zlib.decompress(x) for i,x in enumerate(
                (public_blob(public,ref) for ref in page["chunks"]),1))
            verify(len(raw)==page["bytes"] and hashlib.sha256(raw).hexdigest()==page["sha256"],"Changed cognitive page")
        rows=json.loads(raw)
        verify(len(rows)==min(graph["page_size"],graph["nodes"]-len(nodes)),"Wrong cognitive page length")
        nodes.extend(rows)
    verify(types and len(nodes)==graph["nodes"],"Incomplete cognitive graph")
    def node(value):
        verify(isinstance(value,list) and value[0]=="ref" and 1<=value[1]<=len(nodes),"Invalid cognitive reference")
        return nodes[value[1]-1]
    def named(value):
        n=node(value)
        verify(n[0]=="named","Invalid cognitive owner")
        labels=n[1]
        if len(labels)==2 and labels[0]=="ref" and type(labels[1]) is int:
            layout=node(labels)
            verify(layout[0]=="tuple" and all(isinstance(v,list) and len(v)==2 and
                   v[0]=="symbol" and isinstance(v[1],str) for v in layout[1]),"Invalid cognitive field layout")
            labels=[v[1] for v in layout[1]]
        verify(len(set(labels))==len(n[2]),"Invalid cognitive owner")
        return dict(zip(labels,n[2],strict=True))
    root=named(graph["root"])
    run=named(root["run"])
    state,jobs=named(run["state"]),named(run["jobs"])
    owners=("knowledge","relations","experiments","service","exploration_frontier","program_frontier","confirmations",
            "effect_comparisons","relation_policy_cursor","program_cursor","goal")
    job_keys=("inflight","synthesis_input","completed_cohorts","submitted_policies","program_jobs")
    verify(all(k in state for k in owners) and all(k in jobs for k in job_keys),"Incomplete restored control state")
    for k in owners:
        if isinstance(state[k],list) and state[k][0]=="ref":
            node(state[k])
    return {"count":state["count"],"owners":list(owners),"jobs":list(job_keys),"response_refs":manifest["response_refs"],
            "event":manifest["event"],"sequence":manifest["sequence"]}


def original_claims(public, report, events):
    seq={e["event_id"]:e["sequence"] for e in events}
    proofs,refuted,adopted,closures=[],set(),set(),[]
    consumers, unknowns, cutoffs, circuits, refinements = set(),[],[],[],[]
    samples, last={},None
    for e in events:
        p=public_response(public,e)
        ref=e["event_id"]
        if last and e["action"]["id"]:
            command=e["command_ref"]+".json"
            d=read_public_decision(public, command); c=read(public/"checks"/command)
            prior=last[1]
            frozen=d.get("effect_declarations",())
            results={q.get("query_ref"):q for q in c.get("effect_query_checks",())}
            for q in frozen:
                if "qualification" not in q:
                    continue
                verify(q["before_ref"]==e["before_ref"] and q["action"]==e["action"] and q["reads"] and
                       all(r in seq and seq[r]<e["sequence"] for r in q["reads"]), "Unfrozen or future effect premise")
                r=results[q["query_ref"]]
                if r["status"]=="refuted":
                    refuted.add((ref,(q["definition"],q["qualification"])))
                if r["raw_value"] is None:
                    verify(r["status"] in ("unknown","inapplicable"),"Missing public observation promoted to a verdict")
                    unknowns.append((ref,q["query_ref"]))
                cutoffs.append(ref)
            for p0 in d.get("adopted_proofs",()):
                if p0.get("kind")=="effect" and "qualification" in p0:
                    adopted.add((e["before_ref"],(p0["definition"],p0["qualification"])))
            cell=d.get("context_coverage") or {}
            hist=cell.get("history",{})
            role_condition=(public_context(prior),semantic_digest(hist.get("value")),semantic_digest(e["action"]))
            samples[ref]=(role_condition,(public_context(p),p["state"],p["levels_completed"]>prior["levels_completed"]))
            rel=c.get("public_relation_feedback") or {}
            h=rel.get("history_refinement")
            if h:
                a,b=h["evidence"]
                verify(b==ref and a in samples and a!=b,"History repair lacks independent original commands")
                if hist:
                    verify(samples[a][0][:1]==samples[b][0][:1] and samples[a][0][2]==samples[b][0][2] and
                           samples[a][1]!=samples[b][1],"Missing comparable action conflict")
                    if h["status"]=="refined":
                        verify(h["width"]>h["before_width"] or h["receipts"]!=h["before_receipts"],"No history refinement")
                        refinements.append((ref,h["context"]))
            for key in ("public_relation_task","circuit_experiment"):
                trial=d.get(key) or {}
                if trial.get("action")==e["action"] and ("history" in str(trial.get("intent","")) or key=="circuit_experiment"):
                    consumers.add((ref,public_context(prior)))
            fb=c.get("circuit_prediction_feedback")
            if fb and d.get("circuit_prediction"):
                circuits.append((ref,d["circuit_prediction"],fb))
        last=e,p
    dependency=set(); rejected=set()
    for path in sorted((public/"learning/operations").glob("*.json")):
        raw=path.read_bytes(); op=json.loads(raw)
        if op.get("status") in ("omitted_size","sample_limit") or op["family"] not in ("relation_contract","publications"):
            continue
        verify(hashlib.sha256(raw).hexdigest()==path.stem and op["cutoff"] in seq,"Unidentified operation evidence")
        b=op["body"]; tag=op["operation"]
        if op["family"]=="publications":
            dependency.update(checked_publication(b,tag,public)); continue
        if tag=="withdraw":
            proofs.append(withdraw(b,seq,op["cutoff"],refuted,adopted)); continue
        if tag=="different_join_domains":
            domains=b["domains"]
            verify(len(domains)==3 and all(len(domain)==5 for domain in domains) and
                   len({tuple(domain) for domain in domains})>1,"Join with identical scopes rejected")
            if all(e in seq and seq[e]<=seq[op["cutoff"]] for e in b["events"]):
                rejected.add(tag)
            continue
        header=b["columns"]
        verify(b["events"] and all(r in seq and seq[r]<=seq[op["cutoff"]] for r in b["events"]),"Rejected relation used future data")
        if tag=="invalid_column_phase":
            verify(any(phase not in (b["phase"],"timeless") for _,phase in header),"Compatible relation phase rejected")
        elif tag=="invalid_column_type":
            def valid(sort,v):
                if sort in ("Color","Integer"):
                    return type(v) is int and (sort!="Color" or 0<=v<=15)
                if sort=="Boolean":
                    return type(v) is bool
                return isinstance(v,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*",v) is not None
            values=b["values"]
            verify(len(values)!=len(header) or not all(valid(col[0],v) for col,v in zip(header,values)),"Compatible relation types rejected")
        else:
            continue
        rejected.add(tag)
    for resume in report.get("resumed_ledgers",()):
        before=cognitive_projection(public,resume["manifest"])
        original=cognitive_projection(public,resume["original_manifest"])
        if before and original:
            verify(original["sequence"]<=before["sequence"] and original["owners"]==before["owners"] and
                   original["jobs"]==before["jobs"],"Missing owner or lost recovery boundary")
            for envelope in (before["response_refs"],original["response_refs"]):
                for key in ("circuit","history","spectral","checkpoint"):
                    if envelope.get(key):
                        public_blob(public,envelope[key])
            pos=seq[resume["watermark"]]
            verify(before["count"]==sum(bool(r["action"]["id"]) for r in events if r["sequence"]<=pos) and
                   before["event"]==resume["watermark"],"Recovered cognition count differs from actual confirmations")
            closures.append((resume,before))
    model_feedback=defaultdict(list)
    if circuits:
        from tests.bench.v14_computation_process import authenticated, class_cells, circuit_observation
        ledger,blob=authenticated(public)
        cached_cells=lru_cache(maxsize=256)(lambda event:class_cells(public,ledger,event))
        cache={}
        for ref,forecast,feedback in circuits:
            if not all(r in ledger for r in blob(forecast["model_ref"])["job"]["construction_events"]):
                continue
            checked=circuit_observation(public,ledger,blob,ref,forecast,feedback,cached_cells,cache)
            if not checked["live"] or not checked["verified"] or checked["partial"]:
                continue
            for member in forecast["members"]:
                law=(member.get("forecast") or {}).get("probabilities",())
                if member["weight"] and sum(v>0 for v in law)>1:
                    group=(samples[ref][0],forecast["model_ref"],member["id"],semantic_digest(forecast["conditions"]))
                    model_feedback[group].append((ref,feedback["actual"]))
    multiple_outcomes=[group for group in model_feedback.values() if len({semantic_digest(outcome) for _,outcome in group})>1]
    refined_next=[(r,c) for r,scope in refinements for c,ctx in consumers if ctx==scope and seq[c]>seq[r]]
    return {"P03":(bool(cutoffs and unknowns and {"invalid_column_type","different_join_domains"}<=rejected),
                   {"unknown_queries":unknowns[:12],"checked_prefixes":len(set(cutoffs)),"actual_rejections":sorted(rejected)}),
            "P04":(any(all(x.values()) for x in proofs),{"causal_withdrawals":proofs}),
            "P05":(bool(refined_next and multiple_outcomes and unknowns),{"refinements":refinements,"next_experiments":refined_next,"comparable_multivalued_distributions":multiple_outcomes}),
            "P06":({"changed_dependency","unrelated_preserved","consumer_rechecked","atomic_versions"}<=dependency,
                   {"verified_publication_outcomes":sorted(dependency)}),
            "P07":(bool(closures),{"verified_native_resumptions":closures}),
            "restored_scientific_state":(bool(closures and any(r["pending"] for r,_ in closures)),
                                          {"restored_pending_and_next_command":closures})}
