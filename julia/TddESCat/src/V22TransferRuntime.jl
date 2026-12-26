# Included inside V22Transfer. These are disposable projections of the
# recorded PublicTrial prefix. A restart requires no new mutable authority.
const T=parentmodule(@__MODULE__)

function configured(config,frozen)
    settings=config.execution
    path=get(settings,"v22_transfer_file",nothing)
    seal=get(settings,"v22_transfer_sha256",nothing)
    isnothing(path) && isnothing(seal) && return nothing
    frozen && error("A sealed transfer comparison requires a fresh live target")
    !isnothing(config.learning) && !haskey(config.learning,"prior_evidence") &&
        config.environment["game_selection"]=="explicit" && !config.environment["competition_mode"] ||
        error("Target must start with empty native knowledge")
    game=config.environment["game_id"]
    prior=load_prior(path,seal,game)
    (;path,seal,game,prior...)
end

function contract(config,frozen)
    prior=configured(config,frozen)
    isnothing(prior) ? T.transfer_contract(frozen) : prior.contract
end

mutable struct Session
    prior::NamedTuple
    before::String
    current::History
    events::Vector{String}
    archived::Vector{String}
    levels::History
    table::Vector{Row}
    cached::Dict{Command,Vector{NamedTuple}}
end

Session(p)=Session(p,"",History(),String[],String[],History(),Row[],Dict())

function with_prior(f,config,session,frozen)
    prior=configured(config,frozen)
    if isnothing(prior)
        stored=get(session,"transport_library",nothing)
        stored isa AbstractDict && get(stored,"version",1)==2 && error("Missing target prior on restart")
        return f()
    end
    session["transport_library"]==prior.contract || error("Target prior changed on restart")
    Base.ScopedValues.with(f,ACTIVE=>Session(prior))
end

function verify_active!()
    state=ACTIVE[]
    isnothing(state) && return
    p=state.prior
    !islink(p.path) && T.content_hash_file(p.path)==p.seal || error("Withdrawn target prior")
    nothing
end

function prior_levels(knowledge,obs)
    invalid=knowledge.dependencies.invalid
    eligible=NamedTuple[]
    domains=filter(d->first(d)==obs.game_id && d[2]<obs.levels_completed,
                   collect(keys(knowledge.trial_archive)))
    for domain in sort!(domains), t in knowledge.trial_archive[domain]
        T.adjacent_trial_continuous(t) || continue
        sample=t.sample
        if !isempty(invalid)
            sample.event_id in invalid && continue
            sample.before_id in invalid && continue
            isnothing(T.response_source_roots(knowledge.dependencies,t)) && continue
        end
        push!(eligible,(;event=sample.event_id,before=sample.before_id,command=T.action_key(t.action),
                         original=sample.before,result=sample.after))
    end
    eligible
end

function refresh!(state,earlier,current,before)
    old=String[r.event for r in earlier]
    if state.archived!=old
        state.levels=History()
        for r in earlier
            advance!(state.levels,r.original,r.result,r.before,r.event,r.command)
        end
        state.archived=old
        state.table=fit(Row[a.row for a in state.levels.atoms]).table
    end
    # Only immediately linked observations may license a local command.
    # Independent earlier levels supply hypotheses, never such a licence.
    start=length(current)+1
    cursor=before
    for i in reverse(eachindex(current))
        current[i].event==cursor || break
        start=i
        cursor=current[i].before
    end
    segment=@view current[start:end]
    if length(state.events)>length(segment) ||
        any(i->state.events[i]!=segment[i].event,eachindex(state.events))
        state.current=History()
        empty!(state.events)
    end
    for i in length(state.events)+1:length(segment)
        r=segment[i]
        advance!(state.current,r.original,r.result,r.before,r.event,r.command)
        push!(state.events,r.event)
    end
    empty!(state.cached)
    state.before=before
    nothing
end

function prepare!(memory,knowledge,entry)
    state=ACTIVE[]
    isnothing(state) && return
    obs=entry.observation
    state.prior.game==obs.game_id || error("Crossed target prior")
    earlier=state.prior.contract["arm"]=="sealed" ? prior_levels(knowledge,obs) : ()
    refresh!(state,earlier,memory.generated.sweeps.history,entry.event["event_id"])
end

function rebind(state,member,witness,frame,table)
    raw=bind(member,witness,frame;table)
    # Negative evidence is local to this command, role, enabled landings
    # and target context. Other roles and all source facts remain untouched.
    blockers=String[]
    if raw.status==1
        for a in state.current.atoms
            a.command==witness.command && a.row[1:4]==raw.key && a.row[5]!=raw.value &&
                a.u==member.u && a.v==member.v &&
                [p.-first(a.members) for p in a.members]==member.role[3] || continue
            push!(blockers,a.event)
        end
    end
    if !isempty(blockers)
        raw=bind(member,witness,frame;table,live=false)
        raw.status==9 && isempty(raw.changes) || error("Target veto lost")
    end
    (;raw...,blockers)
end

function questions(state,frame,command)
    get!(state.cached,command) do
        trials=NamedTuple[]
        for member in state.current.recent
            witness=get(state.current.local_roles,(command,member.role),nothing)
            isnothing(witness) && continue
            game=rebind(state,member,witness,frame,state.prior.table)
            level=rebind(state,member,witness,frame,state.table)
            game.key==level.key || error("Different input under a prior ablation")
            providers=String[]
            game.status==1 && push!(providers,"game")
            level.status==1 && push!(providers,"level")
            dispute=length(providers)==2 && game.changes!=level.changes
            changes=isempty(providers) || dispute ? Edit[] : game.status==1 ? game.changes : level.changes
            reads=String[member.before,member.event,witness.before,witness.event]
            union!(reads,game.blockers,level.blockers)
            for a in state.levels.atoms
                a.row[1:4]==level.key || continue
                append!(reads,(a.start,a.before,a.event,a.origin,a.witness))
            end
            push!(trials,(;start=member.before,origin=witness.before,witness=witness.event,
                member.u,member.v,member.members,game,level,providers,dispute,changes,
                reads=sort!(unique!(reads))))
        end
        trials
    end
end

# A prior can suggest a previously untested binding only inside the base
# solver's own unlocked tie. No change to eligibility or service ownership.
function propose(frame,route,coverage)
    state=ACTIVE[]
    (isnothing(state) || !isnothing(coverage) || route.changed || !isempty(route.target) ||
        length(route.commands)<2 || any(s->!iszero(first(s)),route.scores)) && return nothing
    plans=NamedTuple[]
    for (i,command) in pairs(route.commands)
        for t in questions(state,frame,command)
            isempty(t.changes) && continue
            tested=any(a->a.command==command && a.row[1:4]==t.game.key &&
                a.u==t.u && a.v==t.v && a.members==t.members,state.current.atoms)
            tested || push!(plans,(;index=i,t.witness,t.members,t.providers,t.changes))
        end
    end
    isempty(plans) && return nothing
    index=first(plans).index
    (;version=1,index,proposal=route.commands[index],plans)
end

function compose(memory,entry,command,generated,registration,baseline)
    state=ACTIVE[]
    state.before==entry.event["event_id"] && command[1] in entry.observation.available_actions ||
        error("Transfer requires an unchanged legal prefix")
    frame=last(entry.observation.frames)
    trials=questions(state,frame,command)
    original=baseline.forecast
    base=Set(Edit[Base.tail(e) for e in original.edits if e[1]==0])
    occupied=Set(e[1:2] for e in base)
    held=T.protected_response_sites(generated)
    removed=Set(e[2:3] for e in generated.trace.removed)
    visible=!isnothing(registration) && registration.mode==:visible
    mask=visible ? AdjacentEffects.reference_domain(frame,registration,generated.trace.programs).unknown : nothing
    eligible=Int[]
    reasons=Symbol[]
    proposals=Dict{Point,Int}()
    disputed=Set{Point}()
    reads=String[]
    for (slot,t) in pairs(trials)
        union!(reads,t.reads)
        reason=if t.dispute
            :disputed_prior
        elseif isempty(t.changes)
            :unbound
        elseif original.expects_empty
            :expected_hold
        elseif any(e->e[1:2] in held,t.changes)
            :protected
        elseif any(e->e ∉ base && (e[1:2] in removed || e[1:2] in occupied ||
                !isnothing(generated.trace.programs.exterior)),t.changes)
            :conflicting
        elseif visible && any(e->mask[e[2]+1,e[1]+1],t.changes)
            :unseen
        else
            push!(eligible,slot)
            for (x,y,_,v) in t.changes
                get!(proposals,(x,y),v)==v || push!(disputed,(x,y))
            end
            :bound
        end
        push!(reasons,reason)
    end
    items=NamedTuple[]
    for slot in eligible
        t=trials[slot]
        if any(e->e[1:2] in disputed,t.changes)
            reasons[slot]=:overlap
        else
            push!(items,(;slot,t.providers,t.changes))
        end
    end
    extra=sort!(unique!(Edit[e for item in items for e in item.changes if e ∉ base]))
    library=state.prior.seal
    program=digest((library,state.archived,state.table))
    proof=(;version=2,library,program,before=state.before,command,arm=state.prior.contract["arm"],
        active=digest(state.events),archived=state.archived,levels=state.table,trials,reasons,items,extra,
        prior=digest(sort!(collect(base))),reads=sort!(reads))
    isempty(extra) && return merge(baseline,(;transport=proof))
    prediction=generated.prediction
    net=sort!(collect(union(base,extra)))
    allunique(e->e[1:2],net) || error("Inconsistent transferred effects")
    edits=sort!(vcat(prediction.edits,[(0,e...) for e in extra]))
    ordered=AdjacentEffects.ordered_predict(memory.generated.ordered,frame,command,net,false,
                                             generated.trace.programs.sweeps)
    prediction=merge(prediction,(;edits,predicted=length(net),reads=sort!(union(prediction.reads,reads))))
    extended=merge(generated,(;prediction,trace=merge(generated.trace,(;ordered))))
    T.finish_adjacent_suffix(memory,entry,command,extended,registration,proof)
end

# This runs while the recorder owns the one-inflight lock. Check both
# local supports and the external seal immediately before authorization.
function revision(knowledge,entry,record;include_valid=false)
    state=ACTIVE[]
    isnothing(state) && return nothing
    verify_active!()
    ticket=get(record,"adjacent_effect",nothing)
    isnothing(ticket) && return nothing
    proof=ticket.transport
    proof.version==2 && proof.library==state.prior.seal && proof.before==entry.event["event_id"] &&
        proof.command==T.action_key(record["action"]) || error("Wrong transfer ticket")
    invalid=knowledge.dependencies.invalid
    active=String[]
    cursor=proof.before
    for trial in Iterators.reverse(knowledge.trials)
        s=trial.sample
        s.event_id==cursor || continue
        T.adjacent_trial_continuous(trial) || break
        if !isempty(invalid)
            (s.event_id in invalid || s.before_id in invalid ||
                isnothing(T.response_source_roots(knowledge.dependencies,trial))) && break
        end
        push!(active,s.event_id)
        cursor=s.before_id
    end
    reverse!(active)
    archived=proof.arm=="cold" ? String[] : String[r.event for r in prior_levels(knowledge,entry.observation)]
    previous=digest((proof.active,proof.archived))
    current=digest((digest(active),archived))
    !include_valid && previous==current && return nothing
    (;reason=:transfer_sources,previous,current,active,archived)
end
