# Offline callers may explicitly select the pure Julia reference solver.
# A native solver always requires its matching worker, even on an empty input.
action_equalizer(memory)=memory.solve===AdjacentEffects.julia_cover && isnothing(NativeActionCategory.CHANNEL[]) ?
    AdjacentEffects.local_equalizer : NativeActionCategory.equalize

# Public trial history is the durable log. The local index is a derived view,
# never checkpointed or shared across runs. A restart rebuilds it from the exact
# predecessor chain, before any action/color/component training projection.
const COMMON_ACTION_VERSION=56
include("RevisitProjection.jl")
include("TransferCatalog.jl")
include("TransferEvaluation.jl")
include("V22Transfer.jl")

function adjacent_trial_continuous(trial)
    sample=trial.sample
    pattern=isnothing(trial.effects) ? nothing : trial.effects.pattern
    !isnothing(pattern) && pattern.event==sample.event_id && pattern.before==sample.before_id &&
        trial.action["id"]==sample.action && eligible_history(pattern,sample.action,size(sample.before))
end

function adjacent_from_receipt(pattern,command,prior,observed)
    windows=Vector{AdjacentEffects.Edit}[]
    for window in pattern.windows
        window.alignment==:aligned && length(window.edits)%4==0 || error("invalid aligned edits")
        rows=AdjacentEffects.Edit[]
        for offset in 1:4:length(window.edits)
            push!(rows,ntuple(index->Int(window.edits[offset+index-1]),4))
        end
        push!(windows,rows)
    end
    change,current=AdjacentEffects.transition(pattern.event,pattern.before,command,prior,windows)
    current==observed || error("adjacent edits do not reconstruct the actual endpoint")
    change
end

# Knowledge owns a separate trial vector for each public level and extent.
# Retain independent trials in that domain across a discontinuity. Reconstruct
# temporal edges only when the next public predecessor is an exact match.
function refresh_adjacent!(memory,knowledge,before;require_sources=false)
    NativeActionCategory.begin_dispatch!()
    invalid=knowledge.dependencies.invalid
    rows=memory.generated.sweeps.history
    trials=knowledge.trials
    lastrow=findlast(trial->trial.sample.event_id==before,trials)
    nextrow=isnothing(lastrow) ? findfirst(t->t.sample.before_id==before,trials) : nothing
    cutoff=something(lastrow,isnothing(nextrow) ? lastindex(trials) : nextrow-1)
    eligible=PublicTrial[]
    for i in firstindex(trials):cutoff
        trial=trials[i]
        sample=trial.sample
        (sample.event_id in invalid || sample.before_id in invalid) && continue
        adjacent_trial_continuous(trial) || continue
        if require_sources
            action_object_owner(sample.event_id) in invalid && continue
            if !isempty(invalid) && isnothing(response_source_roots(knowledge.dependencies,trial))
                continue
            end
        end
        push!(eligible,trial)
    end
    # The replay cursor is an event edge, not a count. A restored or
    # withdrawn edge can affect the learned guards of all its successors.
    saved=length(rows)
    restricted=nothing
    retained=0
    if saved>length(eligible) || any(i->begin
            sample=eligible[i].sample
            sample.event_id!=rows[i].event || sample.before_id!=rows[i].before
        end,1:saved)
        if !isnothing(memory.quotient)
            learning=memory.quotient
            old=learning.responses
            keep=Int[]
            for trial in eligible
                sample=trial.sample
                k=get(old.by_event,sample.event_id,0)
                (k==0 || !isempty(keep) && k<=last(keep)) && break
                prior=old.records[k]
                prior.change.before==sample.before_id && prior.change.command==action_key(trial.action) &&
                    prior.prior==sample.before && isdisjoint(prior.dependencies,invalid) || break
                push!(keep,k)
            end
            retained=length(keep)
            retained>0 && (restricted=AdjacentEffects.restricted_responses(learning.worker,old,keep))
        end
        AdjacentEffects.boundary!(memory)
        saved=0
    end
    for i in saved+1:length(eligible)
        # A restart may replay many already settled events. Keep only
        # the last linked observation in this dispatch's certificate.
        i>saved+1 && NativeActionCategory.begin_dispatch!()
        trial=eligible[i]
        sample=trial.sample
        if !isnothing(memory.previous) && memory.previous.event!=sample.before_id
            AdjacentEffects.boundary!(memory;retain_level=true)
        end
        command=action_key(trial.action)
        change=adjacent_from_receipt(trial.effects.pattern,command,sample.before,sample.after)
        state=memory.generated
        context=AdjacentEffects.context_forecast(state.archive,memory,sample.before,command,falses(size(sample.before)))
        AdjacentEffects.remember_generated!(state,memory,sample.before,change,context.prediction;
            menu=trial.effects.pattern.public_before.available_actions)
        roots=require_sources ? response_source_roots(knowledge.dependencies,trial) : String[]
        isnothing(roots) && error("Withdrawn observation reentered response training")
        AdjacentEffects.observe!(memory,change,sample.before;
            menu=trial.effects.pattern.public_before.available_actions,response_roots=roots,
            index_response=i>retained)
        # The restricted index contains later columns. It is not exposed
        # until all of its original predecessors have actually replayed.
        i==retained && (memory.quotient.responses=restricted)
    end
    if !isnothing(memory.previous) && memory.previous.event!=before
        NativeActionCategory.begin_dispatch!()
        AdjacentEffects.boundary!(memory;retain_level=true)
    end
    memory
end

# A reset opens a new execution segment. It does not make a repeatedly
# resolved public question novel. Change only the coverage tie, leaving
# the original control route intact for audit and any service override.
function coverage_proposal(memory,frame,menu,route)
    A=AdjacentEffects
    commands=route.commands
    length(commands)>1 && !route.changed && isempty(route.target) &&
        all(s->iszero(first(s)),route.scores) || return nothing
    state=memory.generated
    state.ordered.previous==0 && !isempty(state.ordered.cases) || return nothing
    test=A.process_query(state,frame,route.baseline,menu,memory.solve,action_equalizer(memory))
    isnothing(test) && return nothing
    q=test.query
    q.mode==:repeated && q.separate && iszero(q.mask) || return nothing
    allowed=sort!(unique!(collect(Int,menu)))
    known=Set{A.Command}()
    sources=String[]
    for r in state.ordered.cases
        r.command in commands && r.menu==allowed && r.prior==frame || continue
        push!(known,r.command)
        push!(sources,r.event)
    end
    index=findfirst(c->c ∉ known,commands)
    isnothing(index) && return nothing
    (;version=1,index,alternative=commands[index],query=q,sources=sort!(sources))
end

include("ResponseAdmission.jl")
include("OperationalCommitment.jl")

# Freeze the complete ordered input to this decision before any later
# arbitration supplement can change the ranking. One row per occurrence.
ranking_row(r)=Int[action_key(r.action)...,!isnothing(r.follow),!isnothing(r.experiment),
                   !isnothing(r.chosen),r.rank...]
ranking_input(ranked)=map(ranking_row,ranked)

# The historical rank may have different arities. Never tie (1,) with
# (1,0) by padding away a distinction.
function ranked_alternatives(rows;locked,force_baseline)
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && error("Public alternative admission requires GAP")
    n=length(rows)
    n>0 && minimum(length,rows)>=7 || error("Empty public rank")
    width=maximum(length,rows)-6
    menu=unique(first.(rows))
    request=IOBuffer()
    println(request,length(menu))
    println(request,"-2 ",n,' ',Int(locked),' ',Int(force_baseline)," 0 1 ",width)
    println(request,join(menu,' '))
    for r in rows
        print(request,r[1],' ',r[4],' ',r[5],' ',r[6],' ',length(r)-6)
        for k in 7:6+width
            print(request,' ',k<=length(r) ? r[k] : 0)
        end
        println(request)
    end
    raw=NativeActionCategory.exchange(worker,request,"public_domain")
    !isempty(raw) && 1<=first(raw)<=n && length(raw)==1+first(raw)+n ||
        error("Truncated public alternative selection")
    indices=raw[2:1+first(raw)]
    blocked=raw[2+first(raw):end]
    first(indices)==1 && issorted(indices) && allunique(indices) && last(indices)<=n &&
        all(x->x in (0,-1,-2,3,4,5,-6,-7,-8),blocked) || error("Unknown ranked alternative")
    (;indices,blocked)
end

# An intervening goal can insert and re-sort fully evaluated commands.
# Match the frozen rows as a subsequence, never by their later slot.
function restored_baseline(ranked,ranking)
    0<length(ranking)<=length(ranked) || error("Missing public candidate")
    first_slot=0
    next=1
    for (i,row) in enumerate(ranked)
        r=ranking[next]
        if action_key(row.action)==(r[1],r[2],r[3])
            ranking_row(row)==r || error("Changed public candidate")
            next==1 && (first_slot=i)
            next==length(ranking) && return ranked[first_slot]
            next+=1
        end
    end
    error("Original public order lost")
end

function adjacent_selection(memory,knowledge,entry,ranked;locked,prefix,force_baseline=false,
                            ranking=ranking_input(ranked))
    before=entry.event["event_id"]
    verify_response_prefix(prefix,memory,knowledge,entry,locked)
    extra=length(ranking)!=length(ranked)
    extra && !force_baseline && error("Changed public candidate population")
    restriction=ranked_alternatives(ranking;locked,force_baseline)
    if extra
        restriction.indices==[1] || error("Supplement entered an earlier vote")
        choices=[restored_baseline(ranked,ranking)]
    else
        choices=ranked[restriction.indices]
    end
    baseline=first(choices)
    frame=last(entry.observation.frames)
    decision=AdjacentEffects.choose(memory,frame,action_key.(getproperty.(choices,:action));
        menu=entry.observation.available_actions,equalize=action_equalizer(memory))
    coverage=length(choices)>1 && get(baseline,:unvisited,false) ?
        coverage_proposal(memory,frame,entry.observation.available_actions,decision.route) : nothing
    V22Transfer.prepare!(memory,knowledge,entry)
    probe=V22Transfer.propose(frame,decision.route,coverage)
    index=!isnothing(probe) ? probe.index : isnothing(coverage) ? decision.index : coverage.index
    result=(;item=choices[index],decision.route,coverage,probe,restriction)
    haskey(decision,:prepared) ? merge(result,(;prepared=(;before,decision.prepared...))) : result
end

function process_commitment(memory,entry,command,generated)
    prior=last(entry.observation.frames)
    test=AdjacentEffects.process_query(memory.generated,prior,command,entry.observation.available_actions,
                                      memory.solve,action_equalizer(memory))
    isnothing(test) && return nothing,generated.trace
    order=AdjacentEffects.reuse_process(test,generated.prediction,generated.trace.ordered)
    expected=isnothing(test.witness) ? nothing : semantic_hash(map(sort,test.witness.windows))
    applied=order.status==:process
    information=(;test.query...,expected,applied)
    information,merge(generated.trace,(ordered=order,))
end

function settle_process(frozen,change)
    issued=get(frozen,:information,nothing)
    (isnothing(issued) || isnothing(issued.expected)) && return nothing
    actual=semantic_hash(map(sort,change.windows))
    matched=actual==issued.expected
    # A repeated observation in the same trajectory cannot enable reuse.
    # Refutation is local to the current projected key.
    outcome=!matched ? :refuted : issued.separate && issued.mode==:candidate ? :repeated : :unchanged
    (;matched,actual,outcome)
end

function process_learning!(changes,frozen,settled,event)
    (isnothing(changes) || isnothing(settled)) && return
    effect=get(settled,:information,nothing)
    (isnothing(effect) || effect.outcome==:unchanged) && return
    issued=frozen.information
    q=(frozen.forecast.command,issued.expected)
    scope=(issued.mask,issued.current,issued.support)
    record_learning_change!(changes,event,"ordered_process_test",q,scope,String(issued.mode),
        String(effect.outcome),(issued.sources,issued.labels,issued.cuts,issued.separate,effect.actual))
end

function registered_commitment(bank,frame,command,generated)
    N=NativeActionCategory
    p=generated.trace.programs
    isnothing(p.heading) && (isnothing(p.section) || p.section.mode!=:replaced) && return generated,nothing
    diagram=isnothing(N.CHANNEL[]) ? nothing : N.SectionMemo()
    outcome=AdjacentEffects.reference_candidate(bank,frame,command,generated,diagram)
    isnothing(outcome) && return generated,nothing
    result,proof=outcome
    # Timings belong in runtime metrics, never in a replayable decision.
    native=isnothing(diagram) ? nothing :
        (;diagram.calls,diagram.queries,diagram.sent,diagram.received)
    result,merge(proof,(;native))
end

function hold_commitment(memory,frame,command,menu,forecast,generation)
    A=AdjacentEffects
    q=generation.ordered
    if q.status!=:uncertain || forecast.expects_empty || !isempty(forecast.edits)
        return forecast,generation,nothing
    end
    bank=memory.generated.ordered
    proof=A.hold_condition(bank,frame,command,menu,q,memory.solve,action_equalizer(memory))
    isnothing(proof) && return forecast,generation,nothing
    candidate=(;status=:induced_hold,q.count,windows=[A.Edit[] for _ in 1:q.count],sources=proof.support)
    ordered=A.ordered_predict(bank,frame,command,A.Edit[],true,();candidate)
    ordered.status==:induced_hold || return forecast,generation,nothing
    reads=sort!(union(forecast.reads,proof.sources,proof.seed))
    merge(forecast,(;expects_empty=true,reads)),merge(generation,(;ordered)),proof
end

# Both forecasts share the exact pre-composition program and observation.
# Re-evaluate only downstream operators whose input changed.
function adjacent_suffix(memory,entry,command,generated,archive)
    frame=last(entry.observation.frames)
    generated,registration=registered_commitment(memory.generated.ordered,frame,command,generated)
    if !isnothing(V22Transfer.ACTIVE[])
        baseline=finish_adjacent_suffix(memory,entry,command,generated,registration,nothing)
        return V22Transfer.compose(memory,entry,command,generated,registration,baseline)
    end
    extended,transport=extend_transport(memory,entry,command,generated,archive)
    if !isnothing(transport) && !isnothing(registration) && registration.mode==:visible
        d=AdjacentEffects.reference_domain(frame,registration,generated.trace.programs)
        if any(e->d.unknown[e[2]+1,e[1]+1],transport.extra)
            # A transferred factor must remain whole, with every target bound.
            extended,transport=generated,nothing
        end
    end
    finish_adjacent_suffix(memory,entry,command,extended,registration,transport)
end

function finish_adjacent_suffix(memory,entry,command,generated,registration,transport)
    frame=last(entry.observation.frames)
    forecast=generated.prediction
    information,generation=process_commitment(memory,entry,command,generated)
    forecast,generation,holding=hold_commitment(memory,frame,command,entry.observation.available_actions,
                                                forecast,generation)
    registration=AdjacentEffects.bind_domain(frame,registration,generation.programs,forecast)
    (;forecast,generation,registration,transport,information,holding)
end

function adjacent_commitment(memory,entry,action,proposal,source;control=nothing,archive=nothing,claims=())
    command=action_key(action)
    # Other services can supersede our proposal. Always forecast the final
    # command on its own prefix; never score the unissued action.
    frame=last(entry.observation.frames)
    prepared=get(proposal,:prepared,nothing)
    reuse=!isnothing(prepared) && prepared.before==entry.event["event_id"] && prepared.command==command
    common=reuse ? prepared.common : AdjacentEffects.common_forecast(memory.history,frame,command,entry.observation.available_actions)
    generated=reuse ? prepared.generated : AdjacentEffects.generated_forecast(memory.generated,memory,frame,command,common;
        equalize=action_equalizer(memory))
    composed=compose_operational(memory,frame,command,generated,claims)
    actual=adjacent_suffix(memory,entry,command,composed,archive)
    (;forecast,generation,registration,transport,information,holding)=actual
    overlay=get(generation,:operational,nothing)
    audit_reads=String[]
    if !isnothing(overlay)
        without=nothing
        if !isempty(overlay.extra)
            ref=adjacent_suffix(memory,entry,command,generated,archive)
            ordered=ref.generation.ordered
            merge(generated.trace,(;ordered))==ref.generation ||
                error("A postprocessor changed the underlying program")
            without=(;ref.forecast,ordered,ref.registration,ref.transport,ref.information,ref.holding)
            union!(audit_reads,ref.forecast.reads)
            isnothing(ref.information) || union!(audit_reads,ref.information.sources)
        end
        generation=merge(generation,(operational=merge(overlay,(;version=2,without)),))
    end
    combination=generation.combination
    route=proposal.route
    adopted=route.changed && route.proposal==command && source==:base
    reads=union(route.reads,forecast.reads,audit_reads)
    if !isnothing(V22Transfer.ACTIVE[])
        union!(reads,transport.reads)
        probe=get(proposal,:probe,nothing)
        if !isnothing(probe)
            union!(reads,(p.witness for p in probe.plans))
            probe=merge(probe,(;issued=probe.proposal==command,base=source===:base))
        end
        transport=merge(transport,(;probe,))
    end
    revisits=get(proposal,:revisits,nothing)
    isnothing(revisits) || union!(reads,revisits.sources)
    coverage=get(proposal,:coverage,nothing)
    if !isnothing(coverage)
        union!(reads,coverage.sources)
        coverage=merge(coverage,(;issued=coverage.alternative==command,base=source==:base))
    end
    isnothing(information) || union!(reads,information.sources)
    isnothing(control) || union!(reads,get(control,:sources,String[]))
    if !isnothing(common)
        union!(reads,common.rule.sources)
        isnothing(common.rule.condition) || union!(reads,common.rule.condition.rejected)
    end
    (;version=COMMON_ACTION_VERSION,before=entry.event["event_id"],forecast,route,adopted,
        common,combination,control,generation,information,transport,registration,holding,coverage,
        category=NativeActionCategory.certificate(),
        history=memory.history.last,derived_from=memory.last_report,reads=sort!(reads))
end

function adjacent_settlement(frozen,entry,resulting,pattern,boundary)
    command=action_key(resulting.observation.action)
    frozen.before==entry.event["event_id"]==pattern.before && pattern.event==resulting.event["event_id"] &&
        command==frozen.forecast.command || error("different action or predecessor for adjacent forecast")
    counts=[window.alignment==:aligned ? length(window.edits)÷4 : nothing for window in pattern.windows]
    prior=last(entry.observation.frames)
    frames=resulting.observation.frames
    concrete=AdjacentEffects.action_frame_diff(pattern.event,pattern.before,command,prior,frames;
        boundary=boundary.history,menu=entry.observation.available_actions,
        progress=(entry.observation.levels_completed,resulting.observation.levels_completed))
    AdjacentEffects.replay(concrete;visit=(k,image)->image==frames[k] || error("lost public window"))
    evidence=AdjacentEffects.pattern_counts(concrete)
    ordered=AdjacentEffects.settle_ordered(frozen.generation.ordered,prior,frames,concrete)
    motion=AdjacentEffects.settle_motion(get(frozen,:common,nothing),prior,frames)
    transport=transport_settlement(get(frozen,:transport,nothing),frames,boundary.history==:continuous)
    registration=AdjacentEffects.settle_reference(get(frozen,:registration,nothing),frames,
        boundary.history==:continuous;prior,programs=frozen.generation.programs,forecast=frozen.forecast)
    control=CommonControl.settle(get(frozen,:control,nothing),concrete,frames)
    operational=settle_operational(frozen,concrete,frames,boundary.history)
    if boundary.history!=:continuous
        return (;status=String(boundary.history),operational,counts,frozen.adopted,target_hit=nothing,evidence,motion,control,
                ordered,transport,registration)
    end
    change=adjacent_from_receipt(pattern,command,prior,last(resulting.observation.frames))
    earlier=prior
    length(change.windows)==length(resulting.observation.frames) || error("incomplete action windows")
    for (window,frame) in zip(change.windows,resulting.observation.frames)
        window==AdjacentEffects.edits(earlier,frame) || error("lost intermediate action change")
        earlier=frame
    end
    score=AdjacentEffects.settle(frozen.forecast,change)
    actual=Set(change.endpoint)
    target_hit=frozen.adopted && !isempty(frozen.route.target) &&
        all(row->Base.tail(row) in actual,frozen.route.target)
    information=settle_process(frozen,change)
    (;status="settled",counts,score...,frozen.adopted,target_hit,evidence,motion,control,ordered,operational,
       information,transport,registration)
end
