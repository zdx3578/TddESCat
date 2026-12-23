"""Independent replay of registered relation programs on source and held-out SDK inputs."""
from collections import Counter, defaultdict
from functools import cache
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import expand_public_decision, read_public_decision
from scripts.v14_public_validation import semantic_digest


def nodes(tree):
    yield tree
    for child in tree["children"]:
        yield from nodes(child)


def logic(expr,values):
    if "var" in expr:
        return values.get(expr["var"])
    if "value" in expr:
        return expr["value"]
    parts = [logic(c,values) for c in expr["args"]]
    op=expr["op"]
    if op=="and":
        return False if False in parts else None if None in parts else True
    if op=="or":
        return True if True in parts else None if None in parts else False
    if None in parts:
        return None
    if op=="not":
        return not parts[0]
    if op=="eq":
        return parts[0]==parts[1]
    if op=="ite":
        return parts[1] if parts[0] else parts[2]
    return None


def checked_view_conflict(rows, answers, result):
    """Independently decide the finite relation and replay the two original indices."""
    if not rows or len(rows)!=len(answers) or any(type(y) is not bool for y in answers):
        raise ValueError("Incomplete policy domain")
    groups={}
    for row,answer in zip(rows,answers,strict=True):
        if len(row)!=len(rows[0]) or any(type(v) is not bool for v in row):
            raise ValueError("Undecided input reached policy synthesis")
        groups.setdefault(tuple(row),set()).add(answer)
    conflict=any(len(y)>1 for y in groups.values())
    if result["status"]!=("insufficient" if conflict else "determined"):
        raise ValueError("Determination differs from the original row partition")
    if conflict:
        i,j=result["left"],result["right"]
        if (any(type(k) is not int or not 1<=k<=len(rows) for k in (i,j))
                or rows[i-1]!=rows[j-1] or answers[i-1]==answers[j-1]):
            raise ValueError("Claimed policy conflict does not separate opposite labels")
        return i-1,j-1


def previous_command(observation):
    action=observation["action_input"]
    data=action.get("data") or {}
    if ("x" in data)!=("y" in data):
        return None
    return [action["id"],data.get("x",-1),data.get("y",-1)]


def policy_history_in_scope(proof,command):
    return (not proof or proof["version"]==1 or
            proof["version"] in (2,3,4) and (proof["history"] is None or command in proof["history"]["domain"]))


def guard_value(layout,observation,memberships,*,consumed=False):
    from tests.bench.v14_program_process import components
    proof=layout.get("determinacy")
    if proof and proof.get("history") is not None and not policy_history_in_scope(proof,previous_command(observation)):
        if consumed:
            raise ValueError("A selected branch read a command outside its training domain")
        return None
    frame=observation["frame"][-1]
    if memberships is None:
        memberships=components(frame)
    counts=Counter()
    for cells in memberships[1].values():
        if len(cells)*4>len(frame)*len(frame[0]):
            continue
        x0=min(x for x,y in cells); y0=min(y for x,y in cells)
        shape=sorted((x-x0,y-y0,frame[y][x]) for x,y in cells)
        counts[semantic_digest(shape)]+=1
    def atom(n):
        kind=n["kind"]
        if kind=="all":
            vals=[atom(k) for k in n["members"]]
            return False if False in vals else None if None in vals else True
        if kind=="available_action":
            return n["value"] in observation["available_actions"]
        if kind=="previous_action":
            return n["value"]==observation["action_input"]["id"]
        if kind=="previous_command":
            command=previous_command(observation)
            return None if command is None else n["value"]==command
        if kind=="color_present":
            return any(n["value"] in row for row in frame)
        if kind=="shape_count_at_least":
            return counts[n["shape"]]>=n["threshold"]
        return None
    if "guard_schema" in layout:
        return logic(layout["guard"],{k:atom(n) for k,n in layout["atoms"].items()})
    if "feature" in layout and "present" in layout:
        return (counts[layout["feature"]]>0)==layout["present"]
    return None


def activation_refs(public,sequence):
    from tests.bench.v14_program_process import read, verify
    policies=defaultdict(list)
    session=public/"learning/session.json"
    grouped=session.is_file() and read(session).get("policy_evidence_version")==1
    for path in sorted((public/"learning").glob("job-*/policy-publication.json")):
        activated=read(path)
        if not activated.get("policies"):
            continue
        corpus_path=path.parent/"policy-corpus.json"
        bundle_path=public/"publication"/(activated["publication"]+".json")
        manifest_path=path.parent/"input"/"manifest.json"
        if not all(f.is_file() for f in (corpus_path,bundle_path,manifest_path)):
            continue
        corpus,bundle=read(corpus_path),read(bundle_path)
        digest=sha256(manifest_path.read_bytes()).hexdigest()
        verify(activated["publication"]==sha256(bundle_path.read_bytes()).hexdigest() and
               bundle["input_sha256"]==activated["input_sha256"]==digest and bundle["source_programs"]==corpus["programs"],
               "Learned policy, E-Stitch publication and actual frozen corpus differ")
        compiled={c["definition_ref"] for c in bundle["calls"]}
        for p in activated["policies"]:
            body=p["body"]
            if body.get("structure_source")!="confirmed_task_trajectory" or not body.get("tree"):
                continue
            verify(set(body["definitions"])<=compiled and set(p["training"])<=set(corpus["events"]),
                   "Policy carries an unverified source definition or foreign training events")
            if not set(p["training"])<=set(sequence) or p["available_after"] not in sequence:
                continue
            # Episodes and uses retain source references across library compression.
            episodes=[e for e in corpus["episodes"] if e.get("body")==body["tree"] and
                      e.get("structure")==body["structure"] and e.get("events") and set(e["events"])<=set(p["training"])]
            if episodes:
                for node in nodes(body["tree"]):
                    layout=node.get("layout") or {}
                    if grouped and node["kind"]=="RelationTest" and "partition" not in layout.get("determinacy",layout):
                        raise ValueError("A strategy omitted its confirmation partition")
                    if "partition" in layout:
                        from scripts.v21_policy_sources import check_policy_source_result
                        check_policy_source_result(public,sequence,p["available_after"],layout,training=p["training"])
                    elif "determinacy" in layout:
                        from tests.bench.v14_construction_process import checked_policy_determinacy
                        checked_policy_determinacy(public,sequence,p["available_after"],layout,training=p["training"])
                    elif any(a["kind"]=="previous_command" for a in layout.get("atoms",{}).values()):
                        raise ValueError("Command refinement lacks a policy conflict")
                policies[p["publication"],p["definition"]].append((p,episodes,digest))
    return policies


def inspect_programs(public,sequence,state):
    from tests.bench.v14_program_process import read, verify, key
    from scripts.check_v13_process import public_response
    activations=activation_refs(public,sequence)
    if not activations:
        return
    families=defaultdict(set)
    for ref in sequence:
        event=read(public/"events"/(ref+".json"))
        if not event["action"]["id"]:
            continue
        name=event["command_ref"]+".json"
        decision=read(public/"decisions"/name)
        selected=decision.get("relation_policy") or {}
        if not selected or (selected.get("publication"),selected.get("definition")) not in activations:
            continue
        check=read(public/"checks"/name)
        feedback=check.get("relation_policy_feedback") or {}
        before=public_response(public,read(public/"events"/(event["before_ref"]+".json")))
        observation=public_response(public,event)
        for p,episodes,digest in activations.get((selected.get("publication"),selected.get("definition")),()):
            if selected["training"]!=p["training"] or ref in p["training"]:
                continue
            verify(p["available_after"] in sequence and sequence[p["available_after"]]<sequence[ref] and
                   all(sequence[x]<sequence[ref] for x in p["training"]) and
                   feedback.get("definition")==p["definition"] and feedback.get("event")==ref,
                   "Published program was used before its evidence or without a corresponding receipt")
            proof={"corpus":digest,"publication":selected["publication"],"definition":p["definition"],"event":ref}
            tree=p["body"]["tree"]; all_nodes=list(nodes(tree)); kinds={n["kind"] for n in all_nodes}
            for name in ("corpus","published","adopted"):
                state.record("P36",name,proof)
            state.record("P34","source_ast",proof)
            task=(decision.get("public_relation_task") or {}).get("obligation") or {}
            if task.get("sought"):
                family=("observed_effect",*sorted({n.split("-",1)[0] for n in task["sought"]}))
            elif task.get("public_outcome") is not None:
                family=("public_outcome",task["public_outcome"])
            elif task.get("public_available"):
                family=("available_actions",)
            else:
                family=()
            if family:
                families[family].add(p["definition"])
            if len(families)>1 and len(set.union(*families.values()))>1:
                state.record("P34","two_task_families",dict(proof,targets=sorted(families)))
            if "RelationSequence" in kinds:
                state.record("P34","sequence",proof)
            contract=decision.get("public_relation_task") or {}
            if contract.get("action")==event["action"] and contract["action"]["id"] in before["available_actions"]:
                state.record("P36","step_control",proof)
            for observed,context,branches in ((event["before_ref"],before,selected.get("branches",())),
                                              (ref,observation,feedback.get("branches",()))):
                for choice in branches:
                    kind={"branch":"RelationBranch","repeat":"RelationRepeat"}.get(choice["control"])
                    if not kind:
                        continue
                    candidates=[n for n in all_nodes if n["kind"]==kind and
                             (not choice.get("guard_ref") or semantic_digest(n["children"][0])==choice["guard_ref"])]
                    layouts={key(n["children"][0]["layout"]):n["children"][0]["layout"] for n in candidates}
                    grouped=decision.get("policy_evidence_version")==1
                    if grouped:
                        verify(len(layouts)==1 and choice.get("guard_ref") and choice.get("source"),
                               "Branch lacks a unique guard or new source")
                    if len(layouts)!=1:
                        continue
                    layout=next(iter(layouts.values()))
                    if grouped:
                        from scripts.v21_policy_sources import check_policy_branch
                        truth=check_policy_branch(public,sequence,observed,layout,choice,p["definition"])
                    else:
                        truth=guard_value(layout,context,None,consumed=True)
                    if truth is None:
                        continue
                    verify(truth==choice["outcome"],"Original public guard disagrees with actual branch selection")
                    state.record("P34","public_guard",proof); state.record("P34",choice["control"],proof)
                    state.record("I12",choice["control"] if kind=="RelationBranch" else "loop",proof)
                    state.record("I12","heldout",proof)
                    if layout.get("synthesis")=="cvc5":
                        for name in ("heldout_replay","interpreter"):
                            state.record("I11",name,proof)
                        if len(layout.get("atoms",{}))>1:
                            state.record("I12","joint_guard",proof)
                        if any(a.get("kind") in ("previous_action","previous_command") for a in layout.get("atoms",{}).values()):
                            state.record("I12","history_guard",proof)
                    if kind=="RelationRepeat":
                        if not truth:
                            state.record("P34","loop_exit",proof)
                        if any("observed_bound" in n["layout"] for n in candidates) and choice["iteration"]>=0:
                            state.record("I12","observed_bound",proof)
            scope=feedback.get("claim_scope") or {}
            q=scope.get("ports",[])
            if q and any(any(v=="supported" for v in port["queries"].values()) for port in q):
                if any(v for v in scope["outputs"]):
                    state.record("P34","ports",proof)


def frame_digest(frame):
    return sha256(bytes(row[x] for x in range(len(frame[0])) for row in frame)).hexdigest()


def preparation_history_version(raw, coverage, scopes):
    from tests.bench.v14_program_process import public_context
    context = public_context(raw)
    scope = scopes.get(context)
    if scope is None or coverage is None:
        return None
    definition = semantic_digest(["public_pre_action_suffix", context, scope["width"], scope["receipts"]])
    return semantic_digest([definition, coverage.suffix(coverage.previous, scope)[0]])


def projected_public_history(ref, width, receipt):
    history = []
    while ref and len(history) < width:
        row, _ = receipt(ref)
        history.append(row["action"]["id"])
        ref = row["before_ref"] if row["action"]["id"] else None
    return history[::-1]


def projected_state_observed(state, ref, raw, receipt):
    frame = raw["frame"][-1]
    return (state["frame"] == frame_digest(frame) and state["shape"] == [len(frame), len(frame[0])]
            and state["actions"] == sorted(raw["available_actions"])
            and state["history"] == projected_public_history(ref, len(state["history"]), receipt))


def projected_command_legal(state, command):
    verb, x, y = command
    return (verb in state["actions"] and
            (0 <= x < 64 and 0 <= y < 64 if verb == 6 else x == y == -1))


def observable_successor(raw):
    frame = raw["frame"][-1]
    return dict(frame=frame_digest(frame), shape=[len(frame), len(frame[0])], actions=sorted(raw["available_actions"]))


def preparation_receipt_reader(visits, receipt, cutoff, coverage=None, history_scopes=None):
    from scripts.v14_public_validation import response_context, transition_condition_continuous

    history_scopes=dict(history_scopes or {})
    cache={}

    def version_matches(required, context, preceding):
        if required is None:
            return True
        scope=history_scopes.get(context)
        if scope is None or coverage is None:
            return False
        definition=semantic_digest(["public_pre_action_suffix",context,scope["width"],scope["receipts"]])
        return semantic_digest([definition,coverage.suffix(preceding,scope)[0]])==required

    def read(game, level, before_state, command, targets):
        context=semantic_digest([level,before_state["shape"],before_state["frame"],before_state["actions"]])
        key=semantic_digest([game,level,before_state,command,targets])
        if key in cache:
            return cache[key]
        action=dict(id=command[0])
        if command[0]==6:
            action.update(x=command[1],y=command[2])
        cache[key]=None
        supported=set()
        sources=[]
        for ref in visits.get(context, ()):
            witness, after=receipt(ref)
            if witness["sequence"]>=cutoff or witness["action"]!=action:
                continue
            before_ref=witness["before_ref"]
            _, before=receipt(before_ref)
            preceding=coverage.rows[ref][0] if coverage is not None else None
            if (before["game_id"]!=game or response_context(before)!=context
                    or not projected_state_observed(before_state,before_ref,before,receipt)
                    or not version_matches(before_state["history_version"],context,preceding)):
                continue
            if after["state"]!="NOT_FINISHED" or not transition_condition_continuous(witness,before,after):
                return None
            next_context=response_context(after)
            observed={target["id"] for target in targets if projected_state_observed(target,ref,after,receipt)
                      and version_matches(target["history_version"],next_context,ref)}
            if not observed:
                return None
            supported.update(observed)
            sources.append(dict(before=before_ref,event=ref))
        if supported=={target["id"] for target in targets}:
            cache[key]=sources
        return cache[key]
    return read


def confirmed_preparation_reads(receipt_census, game, level, state, command, targets, *, frozen=None):
    sources=None if receipt_census is None else receipt_census(game,level,state,command,targets)
    if not sources:
        raise ValueError("Projected preparation has an omitted or unverified public successor")
    if frozen is not None and frozen!=sources:
        raise ValueError("Projected preparation changed its comparable original receipts")
    return {r[k] for r in sources for k in ("before","event")}


def prepared_suffix_reads(proof, states, nodes, start, inputs, game, receipt_census):
    reads=set()
    pending=[(start,set(inputs))]
    visited=defaultdict(set)
    while pending:
        index, admitted=pending.pop()
        fresh=admitted-visited[index]
        if not fresh:
            continue
        visited[index].update(fresh)
        node=nodes[index]
        reached=set()
        for scope in node["scopes"]:
            if scope["state"] not in fresh:
                continue
            targets=[states[t] for t in scope["targets"]]
            reads.update(confirmed_preparation_reads(receipt_census,game,proof["level"],
                                                    states[scope["state"]],node["action"],targets))
            reached.update(scope["targets"])
        for branch in node["branches"]:
            target=branch["next"]
            pending.append((target,reached.intersection(nodes[target]["belief"])))
    return reads


def same_projected_input(original, scope):
    history=original["history"]
    return (all(original[k]==scope[k] for k in ("frame","shape","actions"))
            and (not history or scope["history"][-len(history):]==history)
            and (original["history_version"] is None or original["history_version"]==scope["history_version"]))


def refutes_projected_scope(fact,scope,rule,mechanism,successor):
    if any(fact[k]!=scope[k] for k in ("game","level","action")):
        return False
    for original in fact["scopes"]:
        if (same_projected_input(original,scope)
                and original["versions"].get(rule)==mechanism and successor in original["successors"]):
            return True
    return False


def checked_projection_refutation_reads(versions, scope, command, event, prior, receipt, refutations):
    prefix="projection-refutation:"
    action=dict(id=command[0])
    if command[0]==6:
        action.update(x=command[1],y=command[2])
    sources=set()
    for key, version in versions.items():
        if not key.startswith(prefix):
            continue
        ref=key.removeprefix(prefix)
        fact=(refutations or {}).get(ref)
        if fact is None or semantic_digest(fact)!=version:
            raise ValueError("Projected policy lost a verified successor refutation")
        source, _=receipt(ref)
        if source["sequence"]>=event["sequence"]:
            raise ValueError("Projected policy read a future successor refutation")
        if (scope is None or fact["action"]!=action or fact["game"]!=prior["game_id"]
                or fact["level"]!=prior["levels_completed"]
                or not any(same_projected_input(original,scope) for original in fact["scopes"])):
            raise ValueError("Projected policy reused a successor refutation outside its input scope")
        sources.add(ref)
    return sources


def checked_projected_receipt_learning(decision,check,event,distinctions,refutations,separators):
    ref=event["event_id"]
    gains=[]
    if distinctions and (observed := check.get("abstraction_feedback")) is not None:
        contract,=(c for c in decision["question_contracts"] if c["question"] in distinctions)
        if observed["event"]!=ref or contract["action"]!=event["action"] or contract["before_ref"]!=event["before_ref"]:
            raise ValueError("Projection learning changed its original frozen experiment")
        material=dict(event=ref,question=contract["question"])
        if "successor" in observed and (feature := observed["separator"]) is not None:
            domain={k:observed[k] for k in ("game","level")}
            signature=semantic_digest([domain,feature])
            if signature not in separators:
                gains.append(dict(material,kind="separator",scope=domain,feature=feature))
            separators.add(signature)
        if fact := refutations.get(ref):
            earlier=[value for key,value in refutations.items() if key!=ref]
            seen=set()
            for source in fact["scopes"]:
                base={k:fact[k] for k in ("game","level","action")}
                base.update({k:source[k] for k in ("frame","shape","actions","history","history_version")})
                for rule,mechanism in source["versions"].items():
                    if not mechanism.startswith("mechanism-") or rule==mechanism:
                        continue
                    scope=dict(base,rule=rule,mechanism=mechanism)
                    for successor in source["successors"]:
                        key=semantic_digest([scope,successor])
                        if key in seen or any(refutes_projected_scope(other,scope,rule,mechanism,successor)
                                              for other in earlier):
                            continue
                        seen.add(key)
                        gains.append(dict(material,kind="excluded_successor",scope=scope,successor=successor))
    gains.sort(key=semantic_digest)
    if check.get("projected_learning",[])!=gains:
        raise ValueError("Projection learning differs from the newly answered scoped queries")
    return gains


def checked_preimage_successors(decision,prediction,event,prior,receipt,refutations,before_version):
    """Replay the direct goal inverse against the original, unfiltered command alternatives."""
    from scripts.v14_public_validation import transition_condition_continuous
    from tests.bench.v14_computation_process import action_key
    from tests.bench.v14_preimage_evidence import check_preimage

    public=observable_successor(prior)
    commands={tuple(action_key(fact["action"])) for fact in refutations.values()
              if fact["game"]==prior["game_id"] and fact["level"]==prior["levels_completed"]
              and any(s["frame"]==public["frame"] for s in fact["scopes"])}
    ranked=None
    arbitration=decision.get("task_arbitration") or {}
    proposals=[*arbitration.get("candidates",()),arbitration.get("choice") or {},
               *decision.get("question_contracts",())]
    for candidate in proposals:
        probe=candidate.get("preparation_probe")
        if not probe:
            continue
        action=candidate["action"]
        key=tuple(action_key(action))
        witness=probe["preimage"]
        preimage=witness["preimage"]
        review=preimage.get("successor_review")
        if "distribution" in preimage:
            # These are whole, measured partitions, including all aliases.
            # The full prefix audit reads the visit and confirmation ledgers.
            if review or decision.get("goal_probability_version")!=1:
                raise ValueError("Unknown or conflicting goal probability scope")
            continue
        target=probe["goal"]["preparation"]
        if key not in commands or target["kind"]=="joint_effect_values":
            if review is not None:
                raise ValueError("A preimage borrowed a different successor review")
            continue
        if not review or not projected_command_legal(public,key):
            raise ValueError("Goal preimage omitted a required successor review")
        history=review["history"]
        if (review["history_version"] not in (None,before_version)
                or history!=projected_public_history(event["before_ref"],len(history),receipt)):
            raise ValueError("Goal preimage changed the public prefix")
        if ranked is None:
            ranked={tuple(action_key(r["action"])):r["projected_sources"] for r in decision["candidates"]}
        original=ranked.get(key)
        if not original or len(original)!=len(review["outcomes"]):
            raise ValueError("Goal preimage changed the original successor census")
        check_preimage(witness,probe["goal"],action,{})
        scope=dict(public,action=action,game=prior["game_id"],level=prior["levels_completed"],
                   history=history,history_version=review["history_version"])
        retained=[]
        reads=set()
        for binding,row in zip(original,review["outcomes"],strict=True):
            if (row["rule"],row["mechanism"])!=(binding["rule"],binding["mechanism"]):
                raise ValueError("Goal preimage switched an original rule or version")
            successor=row["successor"]
            excluded=None
            if successor is not None:
                excluded=next((ref for ref,fact in sorted(refutations.items()) if refutes_projected_scope(
                    fact,scope,row["rule"],row["mechanism"],successor)),None)
                refs=set(row["reads"])
                witnessed=False
                for ref in refs:
                    sample,after=receipt(ref)
                    if sample["sequence"]>=event["sequence"]:
                        raise ValueError("Goal preimage read a future successor")
                    before=sample["before_ref"]
                    if before not in refs or sample["action"]!=action:
                        continue
                    _,source=receipt(before)
                    if (sample["completion"]=="confirmed" and source["game_id"]==scope["game"]
                            and source["levels_completed"]==scope["level"] and observable_successor(source)==public
                            and transition_condition_continuous(sample,source,after) and after["state"]=="NOT_FINISHED"
                            and observable_successor(after)==successor):
                        witnessed=True
                if not witnessed or not row["projection"]:
                    raise ValueError("Goal preimage lacks support for its public successor")
                reads.update(refs)
            elif row["reads"] or witness["full_frame"] and witness["next_action_known"]:
                raise ValueError("Goal preimage hid a readable successor")
            if excluded!=row["event"]:
                raise ValueError("Goal preimage retained or wrongly excluded a successor")
            if excluded is None:
                retained.append((row,binding))
            else:
                reads.add(excluded)
        if (not retained or len(retained)!=len(preimage["contracts"]) or len(retained)!=len(preimage["readings"])
                or not reads<=set(witness["reads"])<=set(prediction["event_reads"])
                or witness["reads"]!=preimage["reads"] or set(witness["reads"])!=set(preimage["answer"]["reads"])):
            raise ValueError("Goal preimage lost a surviving binding or its dependencies")
        for i,(row,binding) in enumerate(retained):
            contract=preimage["contracts"][i]
            if (contract["rule"]!=row["rule"] or contract["version"]!=row["mechanism"]
                    or contract["action"]!=action or contract["outputs"]!=binding["expected"]
                    or preimage["projections"][i]!=row["projection"]):
                raise ValueError("Goal preimage substituted an excluded mechanism")
            if target["kind"]=="observed_context":
                successor=row["successor"]
                answer="unknown_truth"
                if successor is not None:
                    context=semantic_digest([scope["level"],successor["shape"],successor["frame"],successor["actions"]])
                    answer="proven" if context==target["context"] else "disproven"
                if preimage["readings"][i]!=answer:
                    raise ValueError("Goal preimage changed a complete public context")
        hits=preimage["answer"]["hits"]
        if not hits or witness["projection"]!=preimage["projections"][min(hits)-1]:
            raise ValueError("Goal preimage selected an excluded projection")


def checked_projected_successor_reviews(decision,prediction,event,prior,receipt,refutations,before_version,
                                        *,review_preimages=False):
    from scripts.v14_public_validation import transition_condition_continuous
    if review_preimages:
        checked_preimage_successors(decision,prediction,event,prior,receipt,refutations,before_version)
    public = observable_successor(prior)
    def disproved(action,history,history_version,outcome):
        scope=dict(public,action=action,game=prior["game_id"],level=prior["levels_completed"],
                   history=history,history_version=history_version)
        for ref,fact in sorted(refutations.items()):
            if refutes_projected_scope(fact,scope,outcome["rule"],outcome["mechanism"],outcome["successor"]):
                return ref
        return None

    def check(review):
        history,action=review["history"],review["action"]
        command=[action["id"],action.get("x",-1),action.get("y",-1)]
        if (review["before"]!=public["frame"] or review["shape"]!=public["shape"] or review["actions"]!=public["actions"]
                or review["game"]!=prior["game_id"] or review["level"]!=prior["levels_completed"]
                or review["history_version"] not in (None,before_version)
                or history!=projected_public_history(event["before_ref"],len(history),receipt)
                or not projected_command_legal(public,command)):
            raise ValueError("Successor review changed its public input or command")
        for outcome in review["outcomes"]:
            source=disproved(action,history,review["history_version"],outcome)
            if outcome["event"]!=source:
                raise ValueError("Successor exclusion lacks its matching confirmed contradiction")
        excluded={row["event"] for row in review["outcomes"] if row["event"] is not None}
        if not excluded or not excluded <= set(prediction["event_reads"]):
            raise ValueError("Successor review omitted its preceding counterexample reads")
        surviving=[row for row in review["outcomes"] if row["event"] is None]
        selected=review["selected"]
        if selected is not None and (selected not in surviving or
                                     any(row["successor"]!=selected["successor"] for row in surviving)):
            raise ValueError("Projection used an excluded or contested successor")

    reviews=decision.get("projected_successor_reviews", ())
    for review in reviews:
        check(review)
    claim=decision.get("projection") or {}
    coverage=claim.get("coverage") or {}
    if coverage.get("frame_complete") and coverage.get("action_complete"):
        successor=dict(frame=claim["projected_sha256"],shape=public["shape"],actions=coverage["next_actions"])
        selected=dict(rule=claim["rule"],mechanism=claim["mechanism"],successor=successor,event=None)
        if disproved(event["action"],claim["history"],before_version,selected) is not None:
            raise ValueError("Projection reused a refuted whole successor")
        if review := claim.get("successor_review"):
            check(review)
            if review["action"]!=event["action"] or review["selected"]!=selected:
                raise ValueError("Frozen projection changed its surviving proof")
            reads=set(coverage["reads"])
            if not reads <= set(prediction["event_reads"]):
                raise ValueError("Surviving successor omitted its positive receipt reads")
            history=(claim.get("receipt_successor") or claim)["history"]
            observed=[]
            for ref in reads:
                descriptor,after=receipt(ref)
                if descriptor["sequence"]>=event["sequence"]:
                    raise ValueError("Surviving successor read a future receipt")
                source_ref=descriptor["before_ref"]
                if source_ref not in reads or descriptor["action"]!=event["action"]:
                    continue
                _,source=receipt(source_ref)
                if (source["game_id"]!=prior["game_id"] or source["levels_completed"]!=prior["levels_completed"]
                        or observable_successor(source)!=public
                        or projected_public_history(source_ref,len(history),receipt)!=history):
                    continue
                observed.append(transition_condition_continuous(descriptor,source,after)
                    and after["state"]=="NOT_FINISHED" and observable_successor(after)==successor)
            if not observed or not all(observed):
                raise ValueError("Surviving successor lacks consistent positive receipts")
    return reviews


def successor_key(row):
    return row["frame"], tuple(row["shape"]), tuple(row["actions"])


def comparison_outcomes(row):
    return {successor_key(s) for s in row["successors"]} if "successors" in row else set(row["frames"])


def comparison_input_matches(row, ref, raw, receipt):
    observed = observable_successor(raw)
    return (row["before"] == observed["frame"]
            and projected_public_history(ref, len(row["history"]), receipt) == row["history"]
            and ("source_shape" not in row or row["source_shape"] == observed["shape"]
                 and row["source_actions"] == observed["actions"]))


def checked_comparison_partition(partition, pairs, declared):
    """Check every original source, then restrict predictions to the bound rules."""
    observed = {}
    classes = set()
    for group in partition:
        key = successor_key(group)
        if key in classes or not group["sources"]:
            raise ValueError("Repeated or unsupported public outcome in a comparison")
        classes.add(key)
        for link in group["sources"]:
            source = link["before"], link["event"]
            if source in observed:
                raise ValueError("Repeated public comparison support")
            observed[source] = key
    if len(classes) < 2 or observed != pairs or not declared or not declared <= classes:
        raise ValueError("Comparison changed its complete partition or its source assignments")
    return {answer for answer in observed.values() if answer in declared}


def checked_abstraction_comparisons(note, event, prior, receipt, refutations=None):
    from scripts.v14_public_validation import transition_condition_continuous
    comparisons = note["comparisons"]
    modern = note.get("observable_successor_version", 0) == 1
    joint = note.get("lift_probe")
    if joint is not None:
        if (not modern or len(comparisons) <= 2 or not all(r["complete"] for r in comparisons)
                or joint["action"] != note["command"] or joint["members"] != [r["state"] for r in comparisons]
                or any(k in note for k in ("scene_method", "scene_distinction", "policy_conflict_probe"))):
            raise ValueError("Joint experiment changed the binding of a member")
    elif len(comparisons) != 2:
        raise ValueError("Pair experiment changed its arity")
    if modern:
        for row in comparisons:
            if not {"source_shape", "source_actions", "source_history_version", "successors"} <= row.keys() or "frames" in row:
                raise ValueError("Distinction lost its complete public successor contract")
            outcomes = [successor_key(s) for s in row["successors"]]
            if outcomes != sorted(set(outcomes)) or not projected_command_legal(
                    {"actions": row["source_actions"]}, note["command"]):
                raise ValueError("Distinction changed its canonical successors or legal input")
    outcomes = [comparison_outcomes(r) for r in comparisons]
    material = [note["goal"]["definition"], note["command"], comparisons]
    if joint is not None:
        material.append(joint)
        separate = any(o != outcomes[0] for o in outcomes[1:])
    else:
        a, b = outcomes
        separate = comparisons[0]["complete"] and b-a or comparisons[1]["complete"] and a-b
    if (not all(outcomes) or any(r["domain"] != "proven" for r in comparisons)
            or not separate or note["question"] != semantic_digest(material)):
        raise ValueError("Experiment lacks a frozen distinguishable prediction")
    sources = set()
    for row, declared in zip(comparisons, outcomes, strict=True):
        scope=dict(frame=row["before"],shape=row["source_shape"],actions=row["source_actions"],
                   history=row["history"],history_version=row["source_history_version"]) if modern else None
        sources.update(checked_projection_refutation_reads(row["versions"],scope,note["command"],
                                                           event,prior,receipt,refutations))
        observed, pairs = set(), {}
        for ref, version in row["versions"].items():
            if ref != version:
                continue
            witness, after = receipt(ref)
            if witness["sequence"] >= event["sequence"]:
                raise ValueError("Distinction read a future prediction source")
            sources.add(ref)
            if not witness["before_ref"] or ("policy_conflict_probe" in note and
                    row["versions"].get(witness["before_ref"]) != witness["before_ref"]):
                continue
            _, before = receipt(witness["before_ref"])
            action = witness["action"]
            command = [action["id"], action.get("x", -1), action.get("y", -1)]
            if (command != note["command"] or before["game_id"] != prior["game_id"]
                    or before["levels_completed"] != prior["levels_completed"]
                    or not comparison_input_matches(row, witness["before_ref"], before, receipt)
                    or not transition_condition_continuous(witness, before, after)):
                continue
            if modern:
                if after["state"] == "NOT_FINISHED":
                    answer = successor_key(observable_successor(after))
                    observed.add(answer)
                    pairs[witness["before_ref"], ref] = answer
            else:
                observed.add(frame_digest(after["frame"][-1]))
        if "partition" in row:
            group = joint is not None and joint["version"] == 2
            if not modern or ("policy_conflict_probe" not in note and not group) or not row["complete"]:
                raise ValueError("Outcome partition outside a complete policy experiment")
            observed = checked_comparison_partition(row["partition"], pairs, declared)
        if not declared <= observed or modern and row["complete"] and declared != observed:
            raise ValueError("Distinction changed the support of a competing prediction")
    return sources


def abstraction_separator(left, right):
    a, b = left["history"], right["history"]
    for n in range(1, max(len(a), len(b)) + 1):
        if a[-n:] != b[-n:]:
            return dict(kind="history_suffix", width=n, value=a[-n:])
    if left["source_actions"] != right["source_actions"]:
        return dict(kind="legal_actions", value=left["source_actions"])
    a, b = left["public_roles"], right["public_roles"]
    for role in sorted(a.keys() | b.keys()):
        if a.get(role, []) != b.get(role, []):
            return dict(kind="role_anchors", role=role, value=a.get(role, []))
    return None


def checked_observable_distinction(note, found, event, prior, response, receipt, before_version):
    from scripts.v14_public_validation import transition_condition_continuous
    if not transition_condition_continuous(event, prior, response):
        if found is not None:
            raise ValueError("Distinction settled outside its public scene")
        return False, False
    comparisons = note["comparisons"]
    left = comparisons[0]
    joint = note.get("lift_probe")
    if joint is None and len(comparisons) != 2:
        raise ValueError("Unexpected group experiment")
    inputs = comparisons if joint is not None or "policy_conflict_probe" in note else [left]
    direct = [comparison_input_matches(c, event["before_ref"], prior, receipt)
              and c["source_history_version"] in (None, before_version) for c in inputs]
    matched = all(direct) if "policy_conflict_probe" in note else direct[0]
    successor = observable_successor(response) if response["state"] == "NOT_FINISHED" else None
    key = None if successor is None else successor_key(successor)
    verdicts = [("unknown" if not matched or key is None or row["domain"] != "proven"
                 else "compatible" if key in comparison_outcomes(row)
                 else "counterexample" if row["complete"] else "unknown") for row in comparisons]
    resolved = "counterexample" in verdicts and "unknown" not in verdicts
    if joint is not None:
        from scripts.v21_lift_conflicts import checked_lift_result
        assessment = checked_lift_result(joint, comparisons, verdicts, direct, successor=successor)
        resolved = assessment["resolved"]
    separator = None
    refinement = None
    if joint is not None and joint["version"] >= 2:
        from scripts.v21_lift_dimensions import joint_partition, support_histories
        support = None
        if "unknown" not in verdicts and {"compatible", "counterexample"} <= set(verdicts):
            support = support_histories(comparisons, note["command"], receipt, event["before_ref"], prior)
        refinement = joint_partition(comparisons, verdicts, direct, support)
        separator = refinement["feature"]
    elif resolved and verdicts[0] == "compatible":
        feature = abstraction_separator(left, comparisons[verdicts.index("counterexample")])
        if feature is not None:
            def read(row):
                if feature["kind"] == "history_suffix":
                    return row["history"][-feature["width"]:]
                if feature["kind"] == "legal_actions":
                    return row["source_actions"]
                return row["public_roles"].get(feature["role"], [])
            if all((read(r) == feature["value"]) == (v == "compatible")
                   for r, v in zip(comparisons, verdicts, strict=True)):
                separator = feature
    expected = dict(question=note["question"], game=prior["game_id"], level=prior["levels_completed"],
        event=event["event_id"], before=frame_digest(prior["frame"][-1]), after=frame_digest(response["frame"][-1]),
        command=note["command"], history=left["history"], comparisons=note["comparisons"], verdicts=verdicts,
        status="resolved" if resolved else "open", successor=successor,
        separator=separator)
    if joint is not None:
        expected["lift_result"] = assessment
    if refinement is not None:
        expected["joint_refinement"] = refinement
    if "policy_conflict_probe" in note:
        expected["policy_conflict_probe"] = note["policy_conflict_probe"]
    if "scene_distinction" in note:
        from scripts.v21_scene_dimensions import scene_feedback
        expected["scene_query"] = scene_feedback(note["scene_distinction"], response, matched)
    if "scene_method" in note:
        from tests.bench.v21_scene_method import checked_method_feedback
        expected["scene_method"] = checked_method_feedback(note, event, response, receipt, matched)
    if found != expected:
        raise ValueError("Distinction verdict disagrees with the public successor and legal actions")
    return resolved, matched


def checked_experiment_policy(proof, note, event, prior, receipt, refutations=None, *,
                              receipt_census=None, require_census=False):
    from scripts.v14_public_validation import transition_condition_continuous
    states = {s["id"]: s for s in proof["states"]}
    nodes = {n["id"]: n for n in proof["nodes"]}
    root, target = proof["root"], proof["target"]
    comparison = (note.get("comparisons") or [note])[0]
    version = proof.get("receipt_transition_contract", 0)
    if type(version) is not int or version not in (0, 1, 2, 3) or require_census and version != 3:
        raise ValueError("Unknown preparation receipt contract")
    if (proof["scope"] != "declared_projected_model" or proof["level"] != prior["levels_completed"]
            or len(states) != len(proof["states"]) or list(nodes) != list(range(1, len(proof["nodes"]) + 1))
            or root != 1 or not nodes[root]["belief"] or nodes[root]["rank"] <= 0
            or any(not projected_state_observed(states[s], event["before_ref"], prior, receipt)
                   for s in nodes[root]["belief"])
            or states[target]["frame"] != comparison["before"] or states[target]["history"] != comparison["history"]
            or not projected_command_legal(states[target], note["command"])):
        raise ValueError("Distinction policy lost the original target, input or public command")
    if note.get("observable_successor_version")==1 and (
            comparison.get("source_shape") != states[target]["shape"]
            or comparison.get("source_actions") != states[target]["actions"]
            or comparison.get("source_history_version") != states[target]["history_version"]):
        raise ValueError("Preparation changed the observable distinction target")
    pending = [root]
    visited, sources, used_states = set(), set(), set()
    endpoint = proof.get("comparison")
    required_belief = {target}
    if endpoint is not None:
        required_belief = set(endpoint["belief"])
        if (version != 3 or target not in required_belief or endpoint["action"] != note["command"]
                or endpoint["belief"] != (sorted(note["lift_probe"]["members"])
                                           if (note.get("lift_probe") or {}).get("version") == 2
                                           else note["policy_conflict_probe"]["belief"])
                or any(any(states[s][k] != states[target][k] for k in
                           ("frame","shape","actions","history","history_version")) for s in required_belief)):
            raise ValueError("Future comparison requires a single public input for both predictions")
        sources.update(checked_projection_refutation_reads(endpoint["versions"], states[target], note["command"],
                                                           event, prior, receipt, refutations))
        sources.update(key for key, value in endpoint["versions"].items() if key == value)
    while pending:
        index = pending.pop()
        if index in visited:
            continue
        visited.add(index)
        node = nodes[index]
        belief = set(node["belief"])
        used_states.update(belief)
        if node["action"] is None:
            if belief != required_belief or node["rank"] or node["scopes"] or node["branches"]:
                raise ValueError("Distinction policy has an unfulfilled leaf")
            continue
        command = node["action"]
        scopes = {r["state"]: r for r in node["scopes"]}
        if not belief or belief != scopes.keys() or len(scopes) != len(node["scopes"]):
            raise ValueError("Preparation did not enumerate the input belief")
        expected = defaultdict(set)
        for s, scope in scopes.items():
            if not projected_command_legal(states[s], command) or not scope["targets"]:
                raise ValueError("Preparation is illegal or has an empty successor scope")
            sources.update(checked_projection_refutation_reads(scope["versions"],states[s],command,
                                                               event,prior,receipt,refutations))
            if version==3:
                if not isinstance(scope.get("receipts"),list):
                    raise ValueError("Projected preparation lost its frozen receipt census")
                sources.update(confirmed_preparation_reads(receipt_census,prior["game_id"],proof["level"],
                    states[s],command,[states[t] for t in scope["targets"]],frozen=scope["receipts"]))
            supported = set()
            for ref, dependency_version in scope["versions"].items():
                if ref != dependency_version:
                    continue
                witness, after = receipt(ref)
                if witness["sequence"] >= event["sequence"]:
                    raise ValueError("Distinction read a future event")
                sources.add(ref)
                if not witness["before_ref"]:
                    continue
                _, before = receipt(witness["before_ref"])
                action = witness["action"]
                key = [action["id"], action.get("x", -1), action.get("y", -1)]
                if (key != command or
                        before["levels_completed"] != proof["level"] or before["game_id"] != prior["game_id"]
                        or after["state"] != "NOT_FINISHED" or not transition_condition_continuous(witness, before, after)
                        or not projected_state_observed(states[s], witness["before_ref"], before, receipt)):
                    continue
                supported.update(t for t in scope["targets"] if projected_state_observed(states[t], ref, after, receipt))
            if supported != set(scope["targets"]):
                raise ValueError("Frozen successor lacks a corresponding public witness")
            for t in scope["targets"]:
                for label in states[t]["labels"]:
                    expected[label].add(t)
        branches = {r["label"]: r["next"] for r in node["branches"]}
        if (not branches or len(branches) != len(node["branches"]) or branches.keys() != expected.keys()
                or any(set(nodes[n]["belief"]) != expected[label] for label, n in branches.items())
                or node["rank"] != 1 + max(nodes[n]["rank"] for n in branches.values())):
            raise ValueError("Frozen policy omitted a successor branch or changed its decreasing rank")
        pending.extend(branches.values())
    if visited != nodes.keys() or used_states != states.keys():
        raise ValueError("Preparation proof contains unused nodes or states")
    if ("delayed" in proof) != (note.get("delayed_distinction_version") == 1):
        raise ValueError("Lost the delayed experimental contract")
    if "delayed" in proof:
        from scripts.v19_discovery import checked_delayed_route, checked_peer_census

        if version == 3:
            sources.update(checked_peer_census(proof, prior["game_id"], receipt_census, frozen=True))
        for ref in checked_delayed_route(proof, note, nodes, prior):
            if receipt(ref)[0]["sequence"] >= event["sequence"]:
                raise ValueError("Delayed test read a future receipt")
            sources.add(ref)
    if note["operation"] == "test_control_abstraction":
        sources.update(checked_abstraction_comparisons(note, event, prior, receipt, refutations))
    elif note["operation"] == "test_joint_interface":
        x, y = note["point"]
        height, width = states[target]["shape"]
        source, _ = receipt(note["source"])
        sources.add(note["source"])
        if (not 0 <= x < width or not 0 <= y < height or len(set(note["competing_values"])) < 2 or
                source["sequence"] >= event["sequence"] or note["question"] != semantic_digest([
                    note["rule"], note["version"], note["source"], note["command"], note["before"],
                    note["point"], note["competing_values"]])):
            raise ValueError("Distinction changed the targeted conflicting pixel")
    else:
        raise ValueError("Unknown prepared scientific experiment")
    return states, nodes, sources


def checked_projected_continuations(decision, event, prior, receipt, prepared, before_version, *, receipt_census=None):
    arbitration = decision.get("task_arbitration") or {}
    projected = [p for p in arbitration.get("candidates", ()) if p.get("projected_distinction")]
    ready = set(arbitration.get("ready", ()))
    served = set(arbitration.get("served", ()))
    outcomes = []
    admitted = set()
    for candidate in projected:
        mark = candidate["projected_distinction"]
        previous = mark["previous"]
        if previous is None:
            continue
        saved = prepared.get(previous)
        if previous != event["before_ref"] or saved is None:
            raise ValueError("Projected continuation lost its preceding confirmed receipt")
        proof, states, nodes, _, original, origin, next_node, inputs = saved
        if next_node is None or not inputs:
            raise ValueError("Projected continuation used an unconfirmed preparation")
        node = nodes[next_node]
        preparing = node["action"] is not None
        command = node["action"] if preparing else original["command"]
        phase = "preparation" if preparing else "intervention"
        expected = dict(origin=origin, previous=previous, node=next_node, question=original["question"],
                        phase=phase, digest=original["preparation_sha256"])
        action = candidate["action"]
        use = [original["goal"]["definition"], original["operation"], command]
        identity = [use, expected["question"], phase, expected["digest"], next_node]
        question = candidate["question"]
        if (mark != expected or candidate["source"] != "public_goal" or candidate["subject"] != use
                or candidate.get("policy_conflict_probe") != original.get("policy_conflict_probe")
                or candidate.get("lift_probe") != original.get("lift_probe")
                or question != semantic_digest(["public_goal", identity])
                or command != [action["id"], action.get("x", -1), action.get("y", -1)]):
            raise ValueError("Projected continuation changed the frozen experiment or successor node")
        observed = [s for s in inputs if projected_state_observed(states[s], previous, prior, receipt)
                    and (states[s]["history_version"] is None or states[s]["history_version"] == before_version)]
        if (prior["state"] != "NOT_FINISHED" or prior["levels_completed"] != proof["level"]
                or not observed or not projected_command_legal({"actions": prior["available_actions"]}, command)
                or not preparing and proof["target"] not in observed):
            raise ValueError("Projected continuation has no legal action in its confirmed state")
        if "comparison" in proof:
            live, = (c for c in decision["candidates"] if c["action"] == action)
            if (observed != node["belief"] or
                    any(row != live["projected_sources"] for row in node["candidates"])):
                raise ValueError("Prepared comparison changed its input hypotheses or live binding versions")
        if proof.get("receipt_transition_contract")==3:
            possible=[s for s in inputs if projected_state_observed(states[s],previous,prior,receipt) and
                      (before_version is None or states[s]["history_version"] in (None,before_version))]
            prepared_suffix_reads(proof,states,nodes,next_node,possible,prior["game_id"],receipt_census)
        if not candidate["ready"]:
            raise ValueError("Confirmed projected continuation lost its service slot")
        frozen = any(c["question"] == question and c.get("projected_distinction") == mark
                     and c["action"] == event["action"] == action for c in decision.get("question_contracts", ()))
        if frozen != (question in served):
            raise ValueError("Served projected continuation lacks its actual frozen question")
        if question in admitted:
            continue
        admitted.add(question)
        outcomes.append(dict(event=event["event_id"], question=question, original_question=mark["question"],
                             origin=origin, previous=previous, node=next_node, inputs=observed, action=action,
                             selected_action=event["action"], served=question in served))
    announced = set(arbitration.get("branch_continuations", ())) & {p["question"] for p in projected}
    if admitted != announced or not admitted <= ready:
        raise ValueError("Confirmed projected continuation lost its service slot")
    return outcomes


def checked_projected_distinction(decision, check, prediction, event, prior, response, receipt, prepared, *,
                                  before_version=None, after_version=None, required=False, require_successors=False,
                                  refutations=None, receipt_census=None, require_census=False):
    from scripts.v14_public_validation import receipt_boundary, transition_condition_continuous
    note = decision.get("policy") or {}
    observable_version = note.get("observable_successor_version", 0)
    control_comparison = note.get("operation") == "test_control_abstraction"
    if (type(observable_version) is not int or observable_version not in (0, 1)
            or control_comparison and require_successors and observable_version != 1):
        raise ValueError("Distinction lost its observable successor version")
    contracts = [c for c in decision.get("question_contracts", ()) if c.get("projected_distinction")]
    if not contracts:
        if required and ("preparation_sha256" in note or control_comparison and observable_version == 1 or
                         note.get("operation") in ("test_joint_interface", "test_control_abstraction")
                         and note.get("phase") == "preparation"):
            raise ValueError("Preparation lost its frozen service question")
        return {}
    contract, = contracts
    mark = contract["projected_distinction"]
    origin, previous = mark["origin"], mark["previous"]
    action = event["action"]
    command = [action["id"], action.get("x", -1), action.get("y", -1)]

    def register(scopes):
        if refutations is not None:
            refutations[event["event_id"]] = dict(action=action,game=prior["game_id"],
                level=prior["levels_completed"],scopes=scopes)

    def checked_observable():
        found = check.get("abstraction_feedback")
        resolved, _ = checked_observable_distinction(note,found,event,prior,response,receipt,before_version)
        if found is not None and found["successor"] is not None:
            scopes = [dict(frame=source["before"],shape=source["source_shape"],actions=source["source_actions"],
                           history=source["history"],history_version=source["source_history_version"],
                           versions=source["versions"],successors=source["successors"])
                      for i,source in enumerate(note["comparisons"]) if found["verdicts"][i]=="counterexample"
                      and (i == 0 or len(source["successors"]) == 1 and ("policy_conflict_probe" in note
                           or "lift_probe" in note and found["lift_result"]["direct"][i]))]
            if scopes:
                register(scopes)
        return resolved

    use = [note["goal"]["definition"], note["operation"], command]
    identity = [use, mark["question"], mark["phase"], mark["digest"], mark["node"]]
    arb = decision["task_arbitration"]
    if (contract["source"] != "public_goal" or contract["subject"] != use or
            contract["question"] != semantic_digest(["public_goal", identity]) or
            contract["action"] != action or contract["before_ref"] != event["before_ref"] or
            mark != dict(question=note["question"], phase=note["phase"], node=note.get("preparation_node"),
                         digest=note.get("preparation_sha256"), origin=note.get("preparation_origin"),
                         previous=note.get("preparation_previous")) or not any(
                             p["question"] == contract["question"] and p["action"] == action and p["ready"]
                             and p.get("projected_distinction") == mark for p in arb["candidates"])):
        raise ValueError("Distinction changed its own frozen question or actual command")
    if mark["digest"] is None:
        if (not control_comparison or observable_version != 1 or mark["phase"] != "intervention"
                or any(mark[k] is not None for k in ("origin", "previous", "node")) or command != note["command"]
                or not projected_command_legal({"actions": prior["available_actions"]}, command)):
            raise ValueError("Invalid direct distinction dispatch")
        refs = checked_abstraction_comparisons(note, event, prior, receipt, refutations)
        if "scene_method" in note:
            packet = note["scene_method"]
            refs = refs.union(packet["sources"], packet["targets"])
        if not refs <= set((prediction or {}).get("event_reads", ())):
            raise ValueError("Direct distinction lost its original event reads")
        resolved = checked_observable()
        return {contract["question"]: ("resolved", "direct_distinction_observed") if resolved
            else ("pending", "direct_distinction_unread")}
    if origin is None:
        proof = note["preparation"]
        if previous is not None or mark["phase"] != "preparation" or mark["node"] != proof["root"]:
            raise ValueError("Invalid origin for preparation policy")
        states, nodes, refs = checked_experiment_policy(proof, note, event, prior, receipt, refutations,
            receipt_census=receipt_census, require_census=require_census)
        input_scope = nodes[mark["node"]]["belief"]
        origin = event["event_id"]
        original = note
    else:
        if origin not in prepared:
            raise ValueError("Distinction lost its confirmed preparation origin")
        proof, states, nodes, refs, original, root, _, _ = prepared[origin]
        if (previous != event["before_ref"] or previous not in prepared or
                origin != root or prepared[previous][-2] != mark["node"] or prepared[previous][0] is not proof or
                "preparation" in note or not {"command", "question", "operation", "goal"} <= original.keys() or
                any(v != note.get(k) for k, v in original.items()
                    if k not in ("preparation", "phase", "event_reads", "preparation_node"))):
            raise ValueError("Distinction did not continue its own confirmed preparation")
        input_scope = prepared[previous][-1] if proof.get("receipt_transition_contract") in (1,2,3) else nodes[mark["node"]]["belief"]
        refs = refs | {origin, previous}
    node = nodes[mark["node"]]
    version = proof.get("receipt_transition_contract",0)
    conditioned = version in (1,2,3)

    def measured(s, ref, raw, version):
        if not projected_state_observed(states[s], ref, raw, receipt):
            return False
        frozen = states[s]["history_version"]
        return True if frozen is None else None if version is None else version == frozen

    readings = {s: measured(s, event["before_ref"], prior, before_version) for s in input_scope}
    if previous is not None and version==3:
        if "delayed" in proof:
            from scripts.v19_discovery import checked_peer_census
            refs.update(checked_peer_census(proof, prior["game_id"], receipt_census))
        refs.update(prepared_suffix_reads(proof,states,nodes,mark["node"],
            [s for s, truth in readings.items() if truth is not False],prior["game_id"],receipt_census))
    if semantic_digest(proof) != mark["digest"] or not refs <= set((prediction or {}).get("event_reads", ())):
        raise ValueError("Distinction changed its frozen preparation or original event reads")
    inputs = [s for s, value in readings.items() if value is True]
    if prior["state"] != "NOT_FINISHED" or prior["levels_completed"] != proof["level"] or not inputs:
        raise ValueError("Prepared action escaped its frozen before-state")
    if "comparison" in proof and inputs != node["belief"]:
        raise ValueError("Prepared comparison discarded an unread competing input")
    live = transition_condition_continuous(event, prior, response)
    found = check.get("abstraction_feedback")
    frame = response["frame"][-1]
    if mark["phase"] == "preparation":
        if command != node["action"]:
            raise ValueError("Preparation changed its selected command")
        possible = {t for row in node["scopes"] if readings.get(row["state"], False) is not False for t in row["targets"]}
        certain = {t for row in node["scopes"] if row["state"] in inputs for t in row["targets"]}
        matches = defaultdict(set)
        boundary = receipt_boundary(event,prior,response)
        unknown = ((boundary != "continuous" or response["state"] != "NOT_FINISHED") if "comparison" in proof
                   else version>=2 and boundary not in ("continuous","level_boundary"))
        if live and response["state"] == "NOT_FINISHED":
            for branch in node["branches"]:
                next_node = branch["next"]
                for s in nodes[next_node]["belief"]:
                    if conditioned and s not in possible:
                        continue
                    answer = measured(s, event["event_id"], response, after_version)
                    if answer is True and (not conditioned or s in certain):
                        matches[next_node].add(s)
                    elif answer is not False or ("comparison" in proof and
                            branch["label"] == semantic_digest(observable_successor(response))):
                        unknown = True
        successor = next(iter(matches)) if len(matches) == 1 and not unknown else None
        status = "confirmed" if successor is not None else "unread" if unknown or matches else "refuted"
        successor_scope = sorted(matches[successor]) if successor is not None else []
        expected = dict(event=event["event_id"], before_ref=event["before_ref"], question=mark["question"],
                        preparation_sha256=mark["digest"], node=mark["node"], inputs=inputs, next_node=successor,
                        frame=frame_digest(frame), actions=sorted(response["available_actions"]), status=status)
        if conditioned:
            expected["next_states"] = successor_scope
        if version>=2:
            expected.update(action=action,before=frame_digest(prior["frame"][-1]),boundary=boundary)
        if found != expected:
            raise ValueError("Preparation feedback disagrees with the confirmed public successor")
        if version>=2 and status=="refuted":
            records = node["bindings"] if "comparison" in proof else node["scopes"]
            register([dict({k:states[row["state"]][k] for k in ("frame","shape","actions","history","history_version")},
                           versions=row["versions"],
                           successors=[row["successor"]] if "comparison" in proof else
                            [{k:states[t][k] for k in ("frame","shape","actions")} for t in row["targets"]])
                      for row in records if row["state"] in inputs])
        prepared[event["event_id"]] = (proof, states, nodes, refs, original, origin, successor, successor_scope)
        outcome = ("pending" if status == "unread" else "resolved", "experiment_preparation_" + status)
    else:
        if (mark["phase"] != "intervention" or node["action"] is not None or command != note["command"]
                or conditioned and proof["target"] not in inputs):
            raise ValueError("Prepared experiment ran before reaching its original target")
        if control_comparison and observable_version == 1:
            resolved = checked_observable()
            return {contract["question"]: ("resolved", "prepared_distinction_observed") if resolved
                else ("pending", "prepared_distinction_unread")}
        actual = frame_digest(frame)
        if note["operation"] == "test_control_abstraction":
            verdicts = ["unknown" if r["domain"] != "proven" else "compatible" if actual in r["frames"]
                        else "counterexample" if r["complete"] else "unknown" for r in note["comparisons"]]
        elif note["operation"] == "test_joint_interface":
            x, y = note["point"]
            raw = frame[y][x] if live and 0 <= y < len(frame) and 0 <= x < len(frame[y]) else None
            verdicts = ["unknown" if raw is None else "compatible" if raw == v else "counterexample"
                        for v in note["competing_values"]]
        else:
            raise ValueError("Unknown prepared scientific experiment")
        resolved = (live and "unknown" not in verdicts and
                    ("counterexample" in verdicts or note["operation"] == "test_joint_interface"))
        if (live and (not found or found["question"] != mark["question"] or found["after"] != actual
                      or found["event"] != event["event_id"] or found["command"] != command
                      or found["verdicts"] != verdicts
                      or (found["status"] == "resolved") != resolved)) or (not live and found is not None):
            raise ValueError("Prepared experiment verdict disagrees with the public observation")
        outcome = ("resolved", "prepared_distinction_observed") if resolved else ("pending", "prepared_distinction_unread")
    return {contract["question"]: outcome}


def check_task_mapping(plan, before, sequence, cutoff):
    """Enumerate both sides of the exact state and action square on its declared scope."""
    from tests.bench.v14_program_process import verify
    mapping=plan.get("abstraction")
    if not mapping or "quotient" not in mapping or not mapping.get("certificate"):
        return None
    domain=mapping["certificate"]
    actual={s["id"]:s for s in plan["states"]}
    alpha={r["state"]:r["class"] for r in mapping["alpha"]}
    rho={(r["state"],r["operation"]):{tuple(a) for a in r["commands"]} for r in mapping["rho"]}
    ids={str(s):s for s in actual}
    enabled={ids[str(s)]:{tuple(a) for a in acts} for s,acts in domain["intervention_scope"].items()}
    scope=set(domain["state_scope"])
    verify(set(alpha)==set(enabled)==scope and set(domain["outside"])==set(actual)-scope
           and set(domain["starts"])<=scope and set(domain["goals"])=={s for s in scope if actual[s]["goal"]},
           "Preserved map has a different concrete query scope")
    if not scope:
        return None
    root=actual[plan.get("root",1)]
    verify(frame_digest(before["frame"][-1])==root["frame_sha256"] and
           sorted(before["available_actions"])==root["actions"],"Abstract model has another original root")
    if "public_component_color_and_size" in mapping["claimed_queries"]:
        from tests.bench.v14_numeric_process import components
        frame=before["frame"][-1]
        readings=sorted([c,len(g)] for c,g in components(frame))
        verify(mapping["role_refinements"][root["observation"]]["observation"]==
               semantic_digest([[len(frame),len(frame[0])],readings]),
               "Projected role observation differs from the original pixels")
    physical=defaultdict(list)
    for edge in plan["edges"]:
        physical[edge["before"],tuple(edge["action"])].append(edge)
    high={r["class"]:r for r in mapping["quotient"]}
    verify(set(alpha.values())==set(high),"Abstract quotient contains unrepresented states")
    evidence=set()
    high_queries={}
    for s,c in alpha.items():
        row=actual[s]
        low_labels={mapping["role_refinements"][row["observation"]]["observation"]}
        verify(low_labels==set(high[c]["observations"]),"Abstract observation changed for a concrete representative")
        values=tuple(q[str(s)] for q in domain["query_scope"])
        verify(values and values[0]==row["goal"] and None not in values and high_queries.setdefault(c,values)==values,
               "A declared query differs inside an abstract class")
        lifted=set()
        for k in high[c]["operations"]:
            actions=rho.get((s,k["operation"]),set())
            verify(actions and actions<=enabled[s],"Abstract action lacks an available refinement")
            lifted.update(actions)
            for a in actions:
                edges=physical[s,a]
                verify(edges and all(e["after"] in scope for e in edges)
                       and {alpha[e["after"]] for e in edges}==set(k["targets"]),
                       "Intervention successor image differs from the recorded quotient")
                for edge in edges:
                    reads={x for x in edge.get("reads",()) if x in sequence and sequence[x]<=sequence[cutoff]}
                    if not reads:
                        return None
                    evidence.update(reads)
        verify(lifted==enabled[s] and not any(a[0] not in row["actions"] for a in lifted),
               "Abstract action coverage lost a concrete refinement")
    return {"states":len(scope),"classes":len(high),"outside":len(domain["outside"]),
            "open_edges":sum(r.get("reason")=="open_successor" for r in domain["boundary"]),
            "reads":sorted(evidence),"versions":domain["versions"]}


def inspect_plans(public, sequence, state, refutations=None):
    from tests.bench.v14_program_process import read,verify
    from scripts.check_v13_process import public_response
    failed={}
    for ref in sequence:
        event=read(public/"events"/(ref+".json"))
        action=event["action"]
        if not action["id"]:
            continue
        name=event["command_ref"]+".json"
        decision=read(public/"decisions"/name)
        note=decision.get("policy") or {}
        path=public/"plans"/name
        if not path.is_file() and note.get("operation") not in ("test_control_abstraction","test_joint_interface"):
            continue
        before=public_response(public,read(public/"events"/(event["before_ref"]+".json")))
        after=public_response(public,event)
        result=read(public/"checks"/name)
        if path.is_file():
            plan=read(path)
            verify(plan["before_ref"]==event["before_ref"],"Plan uses another public prefix")
            proof=check_task_mapping(plan,before,sequence,event["before_ref"])
            if proof and proof["reads"]:
                point=dict(event=ref,**proof)
                state.record("P33","nonempty",point); state.record("P33","query_equivalence",point)
                state.record("I14","enumerated_states",point)
                if proof["open_edges"]:
                    state.record("I14","open_edge",point)
                for prior in plan["abstraction"]["refined_with"]:
                    if prior in failed and prior in proof["versions"] and failed[prior]["separator"]:
                        state.record("P33","index_revision",dict(point,change=prior))
                steps=plan["steps"]
                if steps and note.get("operation")=="freeze_observed_goal_policy" and note["status"]=="ready":
                    cmd=[action["id"],action.get("x",-1),action.get("y",-1)]
                    if steps[0]["action"]==cmd and steps[0]["before"] in plan.get("roots", [1]):
                        state.record("I14","guarded_plan",point)
                        snapshots={s["id"]:s for s in plan["states"]}
                        targets=[snapshots[s["after"]] for s in steps if s["before"] in plan.get("roots", [1])]
                        feedback=result.get("policy") or {}
                        if feedback.get("feedback") in ("supported","achieved") and any(
                                t["frame_sha256"]==frame_digest(after["frame"][-1])
                                and t["actions"]==sorted(after["available_actions"]) for t in targets):
                            state.record("I14","rebound",point);state.record("I14","confirmed_steps",point)
        row=result.get("abstraction_feedback") or {}
        if note.get("operation")!="test_control_abstraction" or note.get("phase")!="intervention" or not row:
            continue
        comparisons=note["comparisons"]
        verify(row["comparisons"]==comparisons and row["question"]==note["question"] and row["event"]==ref
               and row["before"]==frame_digest(before["frame"][-1]) and row["after"]==frame_digest(after["frame"][-1])
               and row["command"]==[action["id"],action.get("x",-1),action.get("y",-1)],
               "Abstract experiment was graded under a different intervention")
        def receipt(source):
            observed=read(public/"events"/(source+".json"))
            return observed, public_response(public,observed)
        if note.get("observable_successor_version",0)==1:
            cell=decision.get("state_definition") or {}
            version=(semantic_digest([cell["definition"],cell["value"]]) if cell.get("qualification") in
                     ("observed_public_prefix","witnessed_successor") else None)
            checked_abstraction_comparisons(note,event,before,receipt,refutations)
            _,matched=checked_observable_distinction(note,row,event,before,after,receipt,version)
            expect=row["verdicts"]
        else:
            source=comparisons[0]; history=[]; cursor=event["before_ref"]
            while cursor and len(history)<len(source["history"]):
                previous=read(public/"events"/(cursor+".json"))
                if not previous["action"]["id"]:
                    break
                history.append(previous["action"]["id"]); cursor=previous["before_ref"]
            matched=source["before"]==row["before"] and list(reversed(history))==source["history"]
            expect=["unknown" if not matched or r["domain"]!="proven" else "compatible" if row["after"] in r["frames"]
                    else "counterexample" if r["complete"] else "unknown" for r in comparisons]
            verify(row["verdicts"]==expect,"Held-out public observation disagrees with abstraction feedback")
        events=note.get("event_reads") or []
        if not events or not all(e in sequence and sequence[e]<sequence[ref] for e in events):
            continue
        point={"event":ref,"question":note["question"],"sources":events,"verdicts":expect}
        if matched and len(comparisons)==2 and comparisons[0]["history"]!=comparisons[1]["history"] and comparison_outcomes(comparisons[0])!=comparison_outcomes(comparisons[1]):
            state.record("P33","history_similarity",point)
        if row["status"]=="resolved" and "counterexample" in expect and "unknown" not in expect:
            state.record("P33","heldout_counterexample",point); failed[ref]=row


def macro_publications(public,sequence):
    from tests.bench.v14_program_process import read,verify
    activations={}
    identity=public/"source-identity.json"
    worker=(read(identity).get("learning_build") or {}).get("worker") if identity.is_file() else None
    for path in (public/"learning").glob("job-*/program-publication.json"):
        item=read(path); job=path.parent; pub=item["publication"]
        bundle_file=public/"publication"/(pub+".json")
        manifest_file=job/"input/manifest.json"
        sources=job/"sequence-corpus.json"
        if not bundle_file.is_file() or not sources.is_file() or not manifest_file.is_file():
            continue
        bundle,manifest,corpus=read(bundle_file),read(manifest_file),read(sources)
        verify(sha256(bundle_file.read_bytes()).hexdigest()==pub and
               sha256(manifest_file.read_bytes()).hexdigest()==item["input_sha256"]==bundle["input_sha256"]
               and bundle["source_programs"]==corpus["programs"],"Program publication lost its frozen corpus")
        engine=manifest["engine_pin"]
        native=False
        summary_file=job/"output/learning-summary.json"
        round_path=job/"output"/f'round-{bundle["round_index"]:06d}'/"result.json"
        if worker and summary_file.is_file() and round_path.is_file():
            summary=read(summary_file); round_=read(round_path)
            native=(engine==bundle["engine_pin"] and summary["input_sha256"]==item["input_sha256"] and
                    all(engine[k]==worker[k]==summary["scope_refs"][k.removesuffix("_sha256")]
                        for k in ("binary_sha256","build_sha256")) and
                    round_.get("round_index")==bundle["round_index"] and
                    read(job/"input"/manifest["programs_file"]["path"])==corpus["programs"])
        calls={(c["definition_ref"],c["program_index"]) for c in bundle["calls"]}
        for row in item.get("relation_contracts",()):
            c=row["contract"]; key_=(pub,row["definition"],tuple(c["source_events"]))
            if not set(key_[2])<=sequence.keys() or item["available_after"] not in sequence:
                continue
            for i,scope in enumerate(corpus["scopes"]):
                if (row["definition"],i) not in calls:
                    continue
                tokens=scope["events"]
                if not any(tuple(tokens[k:k+len(key_[2])])==key_[2] for k in range(len(tokens))):
                    continue
                for source in scope["steps"]:
                    if source["event_ref"] not in key_[2]:
                        continue
                    original=read(public/"events"/(source["event_ref"]+".json"))
                    verify(original["action"]==source["action"] and original["before_ref"]==source["before_ref"],
                           "Parameter source interval refers to a different original command")
                activations[key_]=(c,item["available_after"],native,item["input_sha256"])
                break
    return activations


def macro_port_witness(domain,claim,before,after,pred,action,*,numeric_scope=None):
    from scripts.v14_public_validation import has_public_component, selected_role_positions
    from tests.bench.v14_numeric_process import components,scoped_read
    name=domain["effect"]; kind=name.split("-",1)[0]
    raw=claim["raw_value"]
    if raw is None or claim["result"] not in ("supported","refuted") or (
            claim["result"]=="supported" and claim["binding"]!="observed"):
        return None
    role=domain["role"]
    if kind in ("translation","pigment") and isinstance(role,list):
        cells={tuple(x) for x in role}
        if not cells or not has_public_component(before,cells):
            return None
        if kind=="translation" and isinstance(raw,list) and len(raw)==2:
            new={(x+raw[0],y+raw[1],color) for x,y,color in cells}
        elif kind=="pigment" and type(raw) is int:
            new={(x,y,raw) for x,y,color in cells}
        else:
            return None
        if not has_public_component(after,new) or new!=cells and (
                has_public_component(before,new) or has_public_component(after,cells)):
            return None
        return sorted(map(list,new))
    if kind=="selection" and action["id"]==6 and isinstance(role,list):
        cells={tuple(x) for x in role}
        click=(action["x"],action["y"])
        if (not cells or click not in {(x,y) for x,y,_ in cells} or
                not has_public_component(before,cells) or not has_public_component(after,cells)):
            return None
        point=[min(x for x,_,_ in cells),min(y for _,y,_ in cells)]
        prior=selected_role_positions(before)
        if raw==point and len(prior)==1 and prior[0]!=point and selected_role_positions(after)==[point]:
            return sorted(map(list,cells))
    if kind in ("count","measurement") and isinstance(role,dict):
        scopes = [numeric_scope] if numeric_scope is not None else [
            v for k,v in pred["predicted_values"].items() if k.startswith("numeric-scope-") and
            v["family"]==kind and v["instance"]==role["instance"]]
        if not scopes:
            return None
        if (scopes[0]["family"],scopes[0]["instance"])!=(kind,role["instance"]):
            raise ValueError("Macro output changed its verified numerical role")
        value,members=scoped_read(scopes[0],before,components(before))
        result,groups=scoped_read(scopes[0],after,components(after))
        field="count" if kind=="count" else "value"
        if result!=raw or value!=role[field]:
            return None
        out={"instance":role["instance"],field:result}
        if kind=="count":
            out["support"]=sorted([[x,y,after[y][x]] for group in groups for x,y in group])
        return out
    return None


def macro_control_channels(decision, call):
    choice=(decision.get("task_arbitration") or {}).get("choice", {})
    question=choice.get("question")
    if (call.get("purpose")!="execute_program" or choice.get("source")!="program"
            or not question or choice.get("control") is not True or choice.get("action")!=decision.get("action")):
        return set()
    served={r for c in decision.get("question_contracts",()) if c["question"]==question and
            c["source"]=="program" and c["action"]==decision["action"] for r in c["queries"]}
    declared={q["query_ref"]:q["channel"] for q in decision.get("effect_declarations",())
              if q["query_ref"] in served and q["holds"] is True and q["guard"]=="proven" and q["window"]=="final"}
    return {p["channel"] for p in decision.get("adopted_proofs",()) if p["kind"]=="effect" and
            p["consumer"]=="program" and p["question"]==question and declared.get(p["query_ref"])==p["channel"]}


def inspect_macros(public,sequence,state,program_conditions=None):
    from tests.bench.v14_program_process import read, verify
    from scripts.check_v13_process import public_response
    from scripts.v14_public_validation import checked_program_interface_use, checked_program_numeric, read_recovered_program

    def receipt(ref):
        row=read(public/"events"/(ref+".json"))
        return row,public_response(public,row)

    programs=macro_publications(public,sequence)
    if not programs:
        return
    closures=defaultdict(dict); repairs={}; observations={}; observed_steps={}
    for ref in sequence:
        event=read(public/"events"/(ref+".json"))
        if not event["action"]["id"]:
            continue
        name=event["command_ref"]+".json"
        dec=read(public/"decisions"/name); call=dec.get("program") or {}
        identity=(call.get("publication"),call.get("definition"),tuple(call.get("training_events",())))
        if identity not in programs:
            continue
        contract,cutoff,native,input_sha=programs[identity]
        if cutoff!=call.get("available_after") or any(sequence[r]>=sequence[ref] for r in (*identity[2],cutoff)):
            continue
        check=read(public/"checks"/name); settled=check.get("program") or {}
        verify(all(settled.get(k)==call[k] for k in ("publication","definition","index","training_events"))
               and event["action"]==dec["action"],"Confirmed program refers to another application")
        proof={"publication":identity[0],"definition":identity[1],"event":ref,"input_sha256":input_sha}
        experimental_numeric = bool(call.get("numeric_step"))
        dec=expand_public_decision(public, dec)
        control_channels=macro_control_channels(dec,call)
        for tag in ("corpus","published"):
            state.record("P36",tag,proof)
        if control_channels:
            state.record("P36","adopted",proof)
        if native:
            state.record("P36","native_search",proof)
        params=call.get("parameter_binding"); binding=settled.get("confirmed_bindings")
        if not params or not binding or not contract.get("parameters"):
            continue
        stage=call["index"]
        verify(binding["step"]==params["stage"]==stage and binding["event"]==ref and
               binding["before"]==event["before_ref"] and binding["interface"]==params["interface"],
               "Program cursor settled another local interface")
        token=call["service_question"]
        verify(token[:2]==list(identity[:2]) and token[3]==stage,"Mixed program use identity")
        invocation=token[2] or semantic_digest([identity[0],identity[1],ref])
        previous=dict(closures.get(invocation,{}))
        pred=read(public/"predictions"/name)
        recovery_reads={r["confirmation"]:r for r in [*params["inputs"].values(),
                        *params.get("shared_inputs",()),*params.get("shared_roles",())] if "recovered_at" in r}
        for r in recovery_reads.values():
            recovered=read_recovered_program(public,r,event,pred)
            witness=recovered["proof"]
            verify(recovered["invocation"]==invocation and witness["definition"]==call["definition"] and
                   witness["publication"]==call["publication"] and witness["step"]<stage,
                   "Recovered output escaped its original program invocation")
            required=contract["shared"][witness["step"]-2] if witness["step"]>1 else ()
            verify({(r["source_port"],r["target_port"]) for r in witness["shared"]}==
                   {(source+1,target+1) for source,target in required},"Recovered step omitted a published shared port")
            previous.update((name,binding) for name,binding in recovered["substitution"].items()
                            if binding.get("event")==witness["event"] and binding["kind"]=="step_output")
            observed_steps[invocation,witness["step"]]=(witness["event"],recovered["outputs"],
                {"recovered_at":witness["recovered_at"],"confirmation":witness["digest"]})
        paramspec=contract["parameters"][stage-1]
        symbol=paramspec["action"]["variable"]
        cmd=event["action"]
        verify((params["inputs"][symbol]["value"] if symbol else paramspec["action"]["literal"])==cmd["id"],
               "Published action binding differs from the dispatched command")
        for variable,row in params["inputs"].items():
            if row.get("kind")=="step_output":
                verify(variable in previous and previous[variable]==row and row["event"] in sequence and
                       sequence[row["event"]]<sequence[ref],"A local output escaped its confirmed invocation")
        if previous and any(row.get("kind")=="step_output" for row in params["inputs"].values()):
            state.record("P36","local_variable",dict(proof,invocation=invocation))
        _, prior=receipt(event["before_ref"])
        response=public_response(public,event)
        before,after=prior["frame"][-1],response["frame"][-1]
        channels = (("shared_inputs", {"count", "measurement"}), ("shared_roles", {"translation", "pigment", "selection"}))
        for name, families in channels:
            shared = params.get(name)
            if not shared:
                continue
            previous_step=observed_steps.get((invocation,stage-1))
            verify(stage>1 and previous_step is not None,"Shared input has no preceding program receipt")
            predecessor,outputs,provenance=previous_step
            domains={d["port"]:d for d in params["domains"]}
            expected=[]
            for source,target in contract["shared"][stage-2]:
                domain=domains.get(target+1)
                if domain is None:
                    continue
                family=domain["effect"].split("-",1)[0]
                value=outputs.get(source+1)
                if family in families and value is not None and value==domain["role"]:
                    expected.append(dict(event=predecessor,step=stage-1,source_port=source+1,target_port=target+1,
                                         family=family,value=value,**provenance))
            verify(shared==expected and predecessor in pred["event_reads"] and sequence[predecessor]<sequence[ref],
                   "Program changed its confirmed shared input")
            state.record("P36","local_variable",dict(proof,invocation=invocation,producer=predecessor))
            state.record("P36","qualified_output",dict(proof,event=predecessor,consumer=ref))
        numeric_ports={}
        if experimental_numeric:
            declarations=[c for c in dec["question_contracts"] if "program_numeric" in c]
            verify(len(declarations)==1,"A dispatched numerical program needs one original observation contract")
            checked_program_numeric(declarations[0],dec,check,pred,event,prior,response,receipt)
            numeric_ports={p["query"]:p["raw"] for p in declarations[0]["program_numeric"]["ports"]}
        claims={c["port"]:c for c in settled["query_judgments"]}
        known={}; contradictions=set(); fresh=set()
        verify(set(claims)=={d["port"] for d in params["domains"]},"A program port disappeared in feedback")
        for domain in params["domains"]:
            n=domain["port"]; claim=claims[n]
            verify(claim["before"]==binding["before"] and claim["event"]==ref and
                   (claim["query"]==domain["effect"] or claim["query"].endswith("-"+domain["effect"])),
                   "Program port ceased to refer to its scoped query")
            raw=macro_port_witness(domain,claim,before,after,pred,cmd,numeric_scope=numeric_ports.get(claim["query"]))
            syntax=paramspec["ports"][n-1]
            for token,value in zip(syntax,domain["reading"],strict=True):
                var=token["variable"]; bound=(params["inputs"]|params["outputs"]).get(var)
                verify((bound and (bound["sort"],bound["value"])==(token["sort"],value)) if var else
                       value==token["literal"],"A shared formal parameter changed type or operand")
            if raw is None:
                continue
            verify((claim["result"]=="supported")==(claim["raw_value"]==claim["expected"]),"Misgraded program postcondition")
            if claim["result"]=="supported":
                known[n]=raw
            else:
                contradictions.add(claim["query"])
        if known:
            state.record("P36","binding",proof)
        step_control=(bool(control_channels) and set(known)==set(claims) and
                      {p["effect"] for p in params["domains"]}==control_channels and
                      settled.get("feedback") in ("advance","completed"))
        if step_control:
            state.record("P36","step_control",proof)
        for var,row in binding["substitution"].items():
            if row.get("kind")=="step_output" and row["event"]==ref:
                port=row["port"]
                verify(str(port) in binding["verified_outputs"] and claims[port]["result"]=="supported"
                       and claims[port]["binding"]=="observed","Step output bound without its observed port")
                if port not in known:
                    continue
                verify(binding["verified_outputs"][str(port)]==known[port],"Assigned role differs from original poststate")
                if var in params["outputs"]:
                    verify(row["value"]==claims[port]["raw_value"],"Assigned scalar differs from its public output")
                else:
                    verify(row["value"]==known[port],"Assigned role differs from its public output")
                fresh.add(var)
        closures[invocation]=dict(binding["substitution"])
        if settled.get("feedback")=="advance":
            outputs={n:raw for n,raw in known.items() if binding["verified_outputs"].get(str(n))==raw}
            observed_steps[invocation,stage]=(ref,outputs,{})
        if fresh:
            state.record("P36","qualified_output",proof)
        evidence=observations.setdefault(identity[:2],set())
        if native and fresh and step_control:
            evidence.add("qualified")
        inherited=call.get("interface_read") or {}
        if inherited.get("confirmation_contract")==1:
            expected={(source+1,target+1) for source,target in contract["shared"][stage-2]} if stage>1 else set()
            includes={(r["source_port"],r["target_port"]) for channel,_ in channels for r in params.get(channel,())}
            if settled.get("repaired_interface") or step_control:
                verify(includes==expected,"Repaired program omitted a published shared port")
            confirmation=checked_program_interface_use(public,event,dec) if step_control else None
            if confirmation:
                verify({(r["source_port"],r["target_port"]) for r in confirmation["shared"]}==expected,
                       "Repaired interface certificate omitted a published shared port")
            key_=(identity[1],inherited["interface"],inherited["version"])
            previous_use=(confirmation and key_ in repairs and repairs[key_]!=invocation and
                          ref not in inherited["reads"])
        else:
            repair=settled.get("repaired_interface") or {}
            key_=(identity[:2],repair.get("interface"),repair.get("version"))
            previous_use=(step_control and inherited and key_ in repairs and repairs[key_]!=invocation and
                          ref not in inherited["reads"] and repair["interface"]==inherited["interface"] and
                          repair["version"]==inherited["version"] and repair["event"]==ref and
                          inherited["ready"] and inherited.get("qualified") is True)
        if previous_use:
            state.record("P36","subsequent_use",proof)
            if native and "qualified" in evidence and previous and fresh:
                state.record("P36","same_program_chain",dict(proof,revision=key_[2],invocation=invocation))
        gap=settled.get("interface_revision")
        if program_conditions and (fit:=program_conditions.get(ref)):
            from scripts.v14_public_prefix import read_public_file
            raw=read_public_file(public,Path("learning/program-condition-proofs")/(ref+".json"))[0]
            verify(sha256(raw).hexdigest()==fit["certificate"],
                   "Program revision changed after the independent closure audit")
            record=json.loads(raw)
            gap=record["revision"]
            if refutation:=record.get("refutation"):
                contradictions.update(p["query"] for p in refutation["ports"])
                proof=dict(proof,observed_at=fit["root"]["recovered_at"])
        if gap and contradictions and set(gap["rejected_queries"])>=contradictions and ref in gap["failures"]:
            verify(gap["step"]==stage and ref in gap["reads"],"Revised interface lacks its original failed outcome")
            if control_channels and any(p["effect"] in control_channels and claims[p["port"]]["query"] in contradictions
                                        for p in params["domains"]):
                repairs[identity[:2],gap["interface"],gap["version"]]=invocation
                repairs[identity[1],gap["interface"],gap["version"]]=invocation
                state.record("P36","revision",dict(proof,rejected=sorted(contradictions)))


def inspect_construction_triggers(public,sequence,uses,state):
    """Link each prospective definition use to the source port that its body reconstructs."""
    from tests.bench.v14_program_process import read
    from scripts.check_v13_process import public_response
    from tests.bench.v14_numeric_process import construction_sources,unpack_term,grounded_relation,joint_term
    if not uses:
        return
    lib=public/"publication"
    defs,known=construction_sources(public)
    from scripts.v14_public_prefix import public_library_head
    record=read(lib/("construction-"+public_library_head(lib.parent)["construction"]+".json"))
    evidence=defaultdict(list)
    for row in record["evidence"]:
        evidence[row["stable_id"],tuple(row["events"])].append(row)
    bindings=defaultdict(list)
    for path in (public/"learning").glob("*/observations.json"):
        for binding in read(path).get("bindings",{}).values():
            if binding.get("role_slots"):
                bindings[binding["event_ref"]].append(binding)

    from tests.bench.v14_residual_process import verify_published_source

    @cache
    def source_receipt(source):
        event=read(public/"events"/(source+".json"))
        before=public_response(public,read(public/"events"/(event["before_ref"]+".json")))["frame"][-1]
        after=public_response(public,event)["frame"][-1]
        cmd=event["command_ref"]+".json"
        check=read(public/"checks"/cmd)
        observed=check.get("evidence") or {}
        if not observed or len(before)!=len(after) or len(before[0])!=len(after[0]):
            return None
        changed={(x,y) for y,(left,right) in enumerate(zip(before,after)) for x,(a,b) in enumerate(zip(left,right)) if a!=b}
        scopes=defaultdict(dict)
        for binding in bindings[source]:
            local=binding["effects"]
            if not local or not all(e in observed["effects"] for e in local):
                continue
            terms=[grounded_relation(e,pair) for e,pair in zip(local,binding["role_slots"],strict=True)]
            for port,term in enumerate([joint_term(terms),*terms]):
                part=local if port==0 else local[port-1:port]
                scopes[port,term][semantic_digest(part)]=part
        distinguished={q for row in (check.get("question_settlement") or {}).get("questions",())
                       if row.get("reason")=="distinguished_predictions" for q in row.get("queries",())}
        relevant=[(r["query_ref"],r["status"]) for r in check.get("effect_query_checks",()) if r.get("observable")
                  and (r.get("status")=="refuted" or r["query_ref"] in distinguished)]
        del check
        refuted_ports=defaultdict(list)
        distinguished_ports=set()
        if relevant:
            decision=read_public_decision(public, cmd)
            families={e["family"] for e in observed["effects"] if "family" in e}
            refs={ref for ref,_ in relevant}
            declarations={q["query_ref"]:q for q in decision.get("effect_declarations",()) if q.get("query_ref") in refs}
            for ref,status in relevant:
                q=declarations.get(ref)
                if q is None:
                    continue
                for family in families:
                    if q["channel"].startswith(family+"-"):
                        key=(family,semantic_digest(q.get("operand")))
                        if status=="refuted":
                            refuted_ports[key].append(ref)
                        if ref in distinguished:
                            distinguished_ports.add(key)
        return event,scopes,changed,refuted_ports,distinguished_ports

    @cache
    def expanded_term(term):
        return unpack_term(term,defs)

    residual_results={}
    for use in uses:
        definition=use["definition"]; sources=use["sources"]
        if sources not in known.get(definition,()) or any(sequence[s]>=sequence[use["event"]] for s in sources):
            continue
        for row in evidence[definition,tuple(sources)]:
            expanded=[expanded_term(term) for term in row["inputs"]]
            ops={t.split(" ",1)[0] for t in expanded}
            proof=dict(use,origin_ports=row["ports"])
            if len(expanded)>1 and len(ops)==1:
                state.record("P25","repeated_expression",proof)
            for source,port,source_term in zip(sources,row["ports"],expanded,strict=True):
                receipt=source_receipt(source)
                if receipt is None:
                    continue
                event,scopes,changed_pixels,refuted_ports,distinguished_ports=receipt
                # Port ordinals refer to a compiled local slice. An omitted
                # raw effect may precede it in the full original intervention.
                parts=scopes.get((port,source_term),{})
                if len(parts)!=1:
                    continue
                effects=next(iter(parts.values()))
                footprints=[{tuple(c[:2]) for c in effect["changed"]}&changed_pixels for effect in effects]
                changed=set().union(*footprints)
                if not changed:
                    continue
                if port==0 and len(footprints)>1 and all(footprints) and len({frozenset(f) for f in footprints})>1:
                    state.record("P25","co_change",dict(proof,source=source))
                if not port:
                    continue
                effect=effects[0]
                if effect["family"]=="count" and effect["context"].get("before_count")!=effect["context"].get("after_count"):
                    coords={tuple(c[:2]) for c in effect["before"]}^{tuple(c[:2]) for c in effect["after"]}
                    if coords&changed:
                        state.record("P25","new_set",dict(proof,source=source))
                # A conflict or designed experiment must concern this port. An
                # incidental remote residual in the same action is insufficient.
                port_key=(effect["family"],semantic_digest(effect["before"]))
                for ref in refuted_ports.get(port_key,()):
                    state.record("P25","conflict",dict(proof,source=source,failed_source_query=ref))
                if port_key in distinguished_ports:
                    state.record("P25","distinction",dict(proof,source=source))
                # A former unexplained region must specifically appear as a
                # construction source, then become explained by the selected port.
                for gap in row.get("residual_sources",()):
                    evt=gap.get("event")
                    if evt not in sequence or sequence[evt]>=sequence[source] or gap.get("port")!=port:
                        continue
                    if gap["consumer_event"]!=source:
                        continue
                    proof_id=semantic_digest(row)
                    # Equal syntax can have multiple source roles in the same
                    # intervention. Require this particular derivation at reuse.
                    if not any(a.get("source_proof")==proof_id and a["definition"]==definition
                               for b in bindings[use["event"]] for a in b.get("definition_applications",())):
                        continue
                    witness={tuple(p) for p in gap["points"]}
                    key=(source,semantic_digest(gap))
                    if key not in residual_results:
                        residual_results[key]=verify_published_source(public,event,gap)
                    if residual_results[key]=="supported" and witness<=changed:
                        state.record("P25","residual",dict(proof,source=source,residual=evt,problem=gap["problem"],
                                                          frozen_queries=gap["queries"]))


def replay_recorded_task(path):
    """Grade an offline finite observation map using the original input trees in its receipt."""
    from pathlib import Path
    from tests.bench.v14_program_process import read,verify
    from scripts.check_v13_process import public_response,check_command_binding
    report=read(path); model=report["model"]; events={}; visible={}
    states={s["id"]:s for s in model["states"]}
    for original in map(Path,report["inputs"]):
        source=read(original/"arc-source.json")
        catalog=read(Path(__file__).resolve().parents[2]/"config/official-public25-sources.json")
        pin=catalog["games"][source["game_id"]]
        verify(source["catalog_sha256"]==catalog["catalog_sha256"] and source["environment"]=="official_offline_http"
               and source["game_source_sha256"]==pin["source_sha256"] and source["metadata_sha256"]==pin["metadata_sha256"],
               "The task replay does not come from the original public edition")
        for ref,row in states.items():
            file=original/"events"/(ref+".json")
            if not file.is_file():
                continue
            e=read(file); check_command_binding(original,e,source["game_id"]); obs=public_response(original,e)
            label=semantic_digest([obs["game_id"],obs["levels_completed"],obs["state"],sorted(obs["available_actions"])])
            verify(row["frame_sha256"]==frame_digest(obs["frame"][-1]) and row["observation"]==label
                   and row["actions"]==sorted(obs["available_actions"]),"Wrong original state in finite quotient")
            events[ref]=e; visible[ref]=obs
    verify(events.keys()==states.keys(),"A finite observation state lacks an original receipt")
    for row in model["edges"]:
        a,b=row["before"],row["after"]; action=events[b]["action"]
        verify(events[b]["before_ref"]==a and row["action"]==[action["id"],action.get("x",-1),action.get("y",-1)] and
               row["reads"]==[a,b],"Finite model contains an unconfirmed intervention or destination")
    seq={k:v["sequence"] for k,v in events.items()}
    return check_task_mapping(model,visible[model["root"]],seq,max(seq,key=seq.get))


if __name__=="__main__":
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description="Independently check a recorded original finite task abstraction")
    parser.add_argument("finite_task_receipt", type=Path)
    args=parser.parse_args()
    print(json.dumps(replay_recorded_task(args.finite_task_receipt),ensure_ascii=False))
