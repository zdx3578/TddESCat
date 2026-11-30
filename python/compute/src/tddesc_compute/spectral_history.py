"""Controlled predictive-state realization on measured action/response strings."""

from collections import Counter, defaultdict

from .worker import digest

import numpy as np


def spectral_history(episodes, counterexamples=()):
    # Each held-out episode is disjoint from all events used to select a test.
    # Once a future counterexample is *used* to create a test, retire that
    # entire episode from the independent evaluation of this new realization.
    cut = max(1, len(episodes)*4//5)
    witnesses = set(counterexamples)
    training, validation = [], []
    for index,ep in enumerate(episodes):
        (training if index<cut or any(s["event"] in witnesses for s in ep["steps"]) else validation).append(ep)
    tests = {}
    prefix_outputs = {}
    for episode in training:
        symbols=[]
        actions=[]
        for step in episode["steps"]:
            a,o,e=step["input"],step["output"],step["event"]
            actions.append(a)
            symbols.append((a,o))
            tests.setdefault(((a,o),),{}).setdefault("observed",e)
            previous=prefix_outputs.setdefault(tuple(actions),(o,e))
            conflict = previous[0]!=o
            if (e in witnesses or conflict) and len(symbols)>1:
                # Extend the shortest previously represented suffix using a
                # preceding measured transition, preserving its original source.
                for size in range(2,len(symbols)+1):
                    candidate=tuple(symbols[-size:])
                    if candidate not in tests:
                        source={"selection":"frozen_history_conflict" if e in witnesses else "observed_prefix_disagreement",
                                "counterexample":e,"events":[s["event"] for s in episode["steps"][len(symbols)-size:len(symbols)]]}
                        if conflict:
                            source["other_event"]=previous[1]
                        tests[candidate]=source
                        break
            if len(symbols)>1:
                adjacent=tuple(symbols[-2:])
                tests.setdefault(adjacent,{"selection":"measured_shifted_test",
                                          "events":[seq["event"] for seq in episode["steps"][len(symbols)-2:len(symbols)]]})
    columns=sorted(tests)
    singles=[q[0] for q in columns if len(q)==1]
    # Shifted blocks need joint observations of (a,o) followed by the full
    # test. No product of separately measured one-step frequencies is used.
    column_words={tuple(a for a,_ in q) for q in columns}
    lengths=sorted({len(word) for word in column_words}|{len(word)+1 for word in column_words})
    cells=defaultdict(lambda:defaultdict(dict))
    truncated=defaultdict(list)
    origin=training[0]["origin"] if training else None
    root=digest(["controlled-history-prefix",origin])
    prefix_nodes={root:(None,None)}
    for ep in training:
        seq=ep["steps"]
        past=root
        for i,s in enumerate(seq):
            row=cells[past]
            for size in lengths:
                window=seq[i:i+size]
                actual=tuple(t["input"] for t in window)
                if len(window)<size:
                    truncated[past].append((size,actual,s["event"]))
                elif actual in column_words or actual[1:] in column_words:
                    row[actual][s["event"]]=tuple(t["output"] for t in window)
            pair=[s["input"],s["output"]]
            node=digest([past,*pair])
            prefix_nodes[node]=(past,pair)
            past=node
    def measure(h,q):
        word=tuple(a for a,_ in q)
        expected=tuple(o for _,o in q)
        observed=cells[h].get(word,{})
        gaps={event for size,available,event in truncated[h] if size==len(word) and word[:len(available)]==available}
        matched=sum(v==expected for v in observed.values())
        return {"opportunities":len(observed),"matched":matched,"mismatched":len(observed)-matched,
                "missing_continuation":len(gaps),"opportunity_events":sorted(observed),"incomplete_events":sorted(gaps),
                "observed_probability":matched/len(observed) if observed and not gaps else None}
    row_keys=list(cells)
    matrix=[]
    by_word=defaultdict(list)
    by_tail=defaultdict(list)
    count_first=Counter(q[0][0] for q in columns)
    for j,q in enumerate(columns):
        word=tuple(a for a,_ in q)
        by_word[word].append(j)
        for n in range(1,len(q)):
            by_tail[len(q),word[:n]].append(j)
    for h in row_keys:
        observed={j for word in cells[h] for j in by_word.get(word,())}
        for n,available,_ in truncated[h]:
            observed.update(by_tail.get((n,available),()))
        measured=[(j,measure(h,columns[j])) for j in sorted(observed)]
        complete=Counter(columns[j][0][0] for j,c in measured if c["observed_probability"] is not None)
        parent,symbol=prefix_nodes[h]
        matrix.append({"prefix_id":h,"parent":parent,"symbol":symbol,"cells":[{"column":j,**c} for j,c in measured],
                       "completely_observed_first_actions":sorted(a for a,n in complete.items() if n==count_first[a])})
    result={"method":"controlled-empirical-hankel-svd","status":"incomplete","scope":"observed_action_selection_protocol",
            "multi_step_policy":"conditioned_on_recorded_adaptive_action_strings","intervention_control":"unqualified",
            "training_events":[s["event"] for ep in training for s in ep["steps"]],
            "validation_events":[s["event"] for ep in validation for s in ep["steps"]],
            "origin":origin,"prefix_root":root,"tests":[{"steps":[list(p) for p in q],"source":tests[q]} for q in columns],
            "matrix":matrix,"absent_cell":"unmeasured"}
    def probability(p,q):
        return measure(p,q)["observed_probability"]
    eligible=[q for q in columns if probability(root,q) is not None]
    result["measured_basis_columns"]=[columns.index(q) for q in eligible]
    basis=[p for p in row_keys if all(probability(p,q) is not None for q in eligible)]
    result["complete_prefixes"]=len(basis)
    if not eligible or root not in basis:
        return {**result,"reason":"missing_complete_initial_test_block"}
    h=np.array([[1.0,*(probability(p,q) for q in eligible)] for p in basis])
    _, singular, vt=np.linalg.svd(h,full_matrices=False)
    tol=np.finfo(float).eps*max(h.shape)*singular[0]
    rank=int((singular>tol).sum())
    coordinates=h@vt[:rank].T
    initial=coordinates[basis.index(root)]
    omega=vt[:rank,0]
    ops={}
    blocked={}
    result.update(rank=rank,rank_tolerance=tol,singular_values=singular.tolist())
    for a,o in singles:
        source,shifted=[],[]
        for i,p in enumerate(basis):
            actual=[probability(p,((a,o),)),*(probability(p,((a,o),)+q) for q in eligible)]
            if all(v is not None for v in actual):
                source.append(coordinates[i])
                shifted.append(np.asarray(actual)@vt[:rank].T)
        if not source or np.linalg.matrix_rank(source)<rank:
            blocked[a]="missing_measured_shifted_tests"
            continue
        op=np.linalg.lstsq(source,shifted,rcond=None)[0]
        if not np.allclose(np.asarray(source)@op,shifted,atol=1e-8,rtol=1e-8):
            blocked[a]="observed_test_basis_not_closed"
            continue
        ops[a,o]=op
    result["blocked_operations"]=blocked
    ops={(a,o):op for (a,o),op in ops.items() if a not in blocked}
    if not ops:
        return {**result,"reason":"missing_or_unclosed_measured_shifted_tests"}
    if not validation:
        return {**result,"reason":"missing_independent_episode_after_test_selection"}
    losses=[]
    scored_events=[]
    unknown_events=[]
    for ep in validation:
        state=initial.copy()
        for s in ep["steps"]:
            action,actual=s["input"],s["output"]
            if action not in {a for a,_ in ops}:
                # No state update is identified after this action. Only the
                # independent prefix through the preceding update was scored.
                unknown_events.append(s["event"])
                break
            mass={o:float(state@op@omega) for (a,o),op in ops.items() if a==action}
            if actual not in mass:
                return {**result,"reason":"new_output_in_heldout_action_scope","event":s["event"]}
            if min(mass.values())<0 or not np.isclose(sum(mass.values()),1,atol=1e-8):
                return {**result,"reason":"invalid_heldout_distribution","event":s["event"]}
            if mass[actual]<=0:
                return {**result,"reason":"heldout_zero_likelihood","event":s["event"]}
            losses.append(-np.log(mass[actual]))
            scored_events.append(s["event"])
            state=state@ops[action,actual]/mass[actual]
    result.update(scored_validation_events=scored_events,unmeasured_validation_boundaries=unknown_events)
    if not losses:
        return {**result,"reason":"empty_holdout"}
    return {**result,"status":"validated_observed_tests","initial":initial.tolist(),"termination":omega.tolist(),
            "operators":[{"test":[a,o],"matrix":m.tolist()} for (a,o),m in ops.items()],"heldout_log_loss":float(np.mean(losses))}
