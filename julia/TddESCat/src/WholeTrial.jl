function discover(d,c,column)
    pos=get(d.latest,c,0)
    pos>0 || return nothing
    s=d.samples[pos]
    length(s.words)>=3 || return nothing
    compiled=incremental(d,s,column,pos)
    isnothing(compiled) && return nothing
    paths=[decompose(compiled.a,i) for i in (compiled.choice.left,compiled.choice.right)]
    guard(s.frame,paths)==guard(d.frame,paths) || return nothing
    (;stage="new",position=pos,paths,parent=nothing,method="compact",edits=Vector{Int}[],
        work=0,indices=[pos],failure=nothing)
end

function proposal(book,d,commands,route,groups,snap,invalid)
    mode=snap.permissions.mode
    (mode in ("no_discovery","no_retention","shadow") || snap.protection.remaining<=1 ||
        isempty(d.samples) || d.anchor!=book.anchor || d.before!=book.last ||
        hasproperty(route,:rebind) && route.rebind.status=="withdrawn" ||
        !isnothing(route.offer) && route.offer.kind in ("prepare","continue") ||
        isnothing(T.confirmation_group(groups,d.before)) ||
        !isdisjoint(D.source_ids(d),invalid)) && return nothing
    winner=best=nothing
    for (turn,c) in pairs(commands)
        D.legal(c) && haskey(d.latest,c) || continue
        for column in 1:COLUMNS
            previous=get(book.stats,index_key(c,column),nothing)
            trial=isnothing(previous) || mode=="no_failure" && previous.status=="refuted" ?
                nothing : revisit(d,previous,column,invalid)
            if isnothing(trial)
                mode=="no_opportunity" && continue
                trial=discover(d,c,column)
                isnothing(trial) && continue
            end
            s=d.samples[trial.position]
            sources=String[d.samples[k].event for k in trial.indices]
            groups_seen=[T.confirmation_group(groups,e) for e in sources]
            any(isnothing,groups_seen) && continue
            origins=String[groups_seen...]
            allunique(origins) && isdisjoint(origins,invalid) || continue
            prior=guard(s.frame,trial.paths)
            problem=T.semantic_hash((d.anchor,c,column,trial.paths,prior))
            (problem in invalid || trial.stage=="new" && !isnothing(previous) && previous.problem==problem) &&
                continue
            cost=sum(length,trial.paths)
            score=(trial.stage=="new",trial.stage=="reused",cost,turn,column)
            !isnothing(best) && score>=best && continue
            best=score
            winner=(;version=VERSION,trial...,problem,command=c,column,sources,origins,prior)
        end
    end
    isnothing(winner) && return nothing
    s=d.samples[winner.position]
    if winner.stage=="new"
        compiled=incremental(d,s,winner.column,winner.position)
    else
        a=interface(build(domain(d,s,winner.column)))
        compiled=(;a,choice=contrast(a))
    end
    proof=certify_use(d,s,winner.column,compiled,winner.paths)
    # Supply the first applicable replacement to the actual consumer. The
    # comparison endpoint remains the originally commissioned role.
    views=copy(winner.method=="expanded" ? proof.outputs : proof.boundaries)
    used=0
    exchange_failures=failed_exchanges(d,winner,proof)
    for sub in proof.substitutions
        any(x->x.position==sub.position,exchange_failures) && continue
        sub.active && (winner.method!="expanded" || sub.raw_equal) || continue
        used=sub.position
        next=winner.method=="expanded" ? sub.output : intersect(sub.output,proof.retained)
        next==views[used] || error("Replacement changed the published interface")
        views[used]=next
        break
    end
    local_results=map(!isempty,views)
    predicted=[local_results;!isempty(intersect(views...))]
    abstracted=[local_results;all(local_results)]
    predicted!=abstracted || error("No observable difference for this experiment")
    basis=(;winner...,proof,predicted,abstracted,exchange_failures,substituted_position=used)
    binding=T.semantic_hash((snap.prefix,basis))
    binding in invalid ? nothing : (;basis...,binding)
end

function ballot(before,trial)
    identity=("whole_experiment",trial.problem,trial.command)
    question=T.service_question_key(:effect_discrimination,identity)
    whole_probe=(;question,before,trial.command,trial.problem,trial.binding)
    (;action=T.GeneratedRoutes.action(trial.command),identity,definition=trial.problem,
        reason="test_whole_projection",whole_probe)
end

function admission(plan,ar,contracts)
    trial=get(plan,:whole_trial,nothing)
    offers=findall(c->hasproperty(c,:whole_probe),ar.candidates)
    paid=filter(c->hasproperty(c,:whole_probe),contracts)
    replay=get(ar,:source_replay,nothing)
    cuts=isnothing(replay) ? () : filter(x->x.source===:whole_experiment,replay.contrasts)
    if isnothing(trial)
        isempty(offers) && isempty(paid) && isempty(cuts) || error("Unregistered whole proposal")
        return nothing
    end
    offer=ballot(plan.before,trial)
    probe=offer.whole_probe
    index=only(offers)
    p=ar.candidates[index]
    cut=only(cuts)
    question=probe.question
    selected=T.action_key(ar.choice.action)
    without=T.action_key(cut.replay.choice.action)
    ranked=question in ar.ranking_ready
    served=question in ar.served
    changed=selected!=without
    changed_question=ar.choice.question!=cut.replay.choice.question
    p.whole_probe==probe && p.question==question && p.ready && !p.control &&
        p.action==offer.action && cut.removed==[index] && cut.changed_command==changed &&
        cut.changed_question==changed_question && length(paid)==Int(served) &&
        (!served || (ranked && question in ar.ready && selected==trial.command &&
            only(paid).whole_probe==probe)) || error("Unbound whole competition")
    (;question,ranked,served,without,changed,changed_question)
end

function check_admission(order,arb)
    trial=get(order,:whole_trial,nothing)
    issued=get(order,:whole_admission,nothing)
    paid=filter(c->hasproperty(c,:whole_probe),arb.contracts)
    if isnothing(trial)
        isnothing(issued) && isempty(paid) || error("Unregistered whole contract")
        return
    end
    probe=ballot(order.before,trial).whole_probe
    issued.question==probe.question && issued.ranked==(probe.question in arb.ranking_ready) &&
        issued.served==(probe.question in arb.served) && issued.changed==(order.selected!=issued.without) &&
        length(paid)==Int(issued.served) && (!issued.served || issued.ranked &&
            only(paid).whole_probe==probe && order.selected==probe.command) || error("Changed whole contract")
end

# Read exactly the commissioned sites, including restorations. An upper
# negative alone never earns credit if either local prediction failed.
function observed(before,frames,column,paths)
    function at(p)
        keys=Int[]
        prior=D.ink(before,p)
        for (k,frame) in pairs(frames)
            current=D.ink(frame,p)
            current!=prior && push!(keys,(k,prior,current)[column])
            prior=current
        end
        sort!(unique!(keys))
    end
    result=[foldl(intersect,(at(p) for p in path)) for path in paths]
    push!(result,intersect(result...))
end

function payment(order,event,before,after,groups,boundary)
    trial=order.whole_trial
    issued=order.whole_admission
    issued.question==ballot(order.before,trial).whole_probe.question &&
        (!issued.served || issued.ranked && order.selected==trial.command) &&
        issubset(trial.sources,order.reads) && event ∉ order.reads &&
        trial.origins==[T.confirmation_group(groups,s) for s in trial.sources] &&
        trial.prior==guard(before,trial.paths) || error("Detached whole experiment")
    verdict=T.assess_source_independence(groups,event,trial.sources)
    overlap=!isnothing(verdict.group) && any(r->T.confirmation_group(groups,r)==verdict.group,order.reads)
    separation=overlap ? "overlap" : string(verdict.status)
    valid=issued.served && boundary=="continuous"
    supports=valid ? observed(before,after.frames,trial.column,trial.paths) : Vector{Int}[]
    actual=map(!isempty,supports)
    status=!issued.served ? "not_issued" : !valid || separation!="separate" ? "unknown" :
        actual==trial.predicted ? "supported" : "refuted"
    failure=if status=="refuted"
        slots=findall(!,@view actual[1:2])
        (;layer=isempty(slots) ? "shared_witness" : "membership",slots,
            affected=isempty(slots) ? trial.paths : trial.paths[slots])
    end
    gain=status in ("supported","refuted") ? Int(actual==trial.predicted)-Int(actual==trial.abstracted) : nothing
    result=(;event,order.selected,trial.binding,trial.problem,issued.question,issued.served,verdict.group,
        separation,status,actual,supports,failure,gain)
    trial.version==1 && return result
    trial.version==VERSION || error("Unknown whole trial version")
    entries=substituted(trial,before,valid ? after.frames : (),valid,separation,supports)
    (;result...,substitutions=entries)
end
