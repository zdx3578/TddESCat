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

include("V22TransferSequences.jl")

mutable struct Session
    prior::NamedTuple
    before::String
    current::History
    events::Vector{String}
    archived::Vector{String}
    levels::History
    table::Vector{Row}
    cached::Dict{Command,NamedTuple}
    witnesses::Dict{Tuple{Command,Role,NTuple{4,Int}},Vector{Int}}
    earlier::Dict{NTuple{4,Int},Vector{Int}}
    source_sequence::SequenceIndex
    local_sequence::SequenceIndex
end

Session(p)=Session(p,"",History(),String[],String[],History(),Row[],Dict(),Dict(),Dict(),
                   SequenceIndex(),SequenceIndex())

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
    rebuild=state.archived!=old
    if rebuild
        state.levels=History()
        state.source_sequence=SequenceIndex()
        for r in earlier
            advance!(state.levels,r.original,r.result,r.before,r.event,r.command;
                     sequence=state.source_sequence)
        end
        empty!(state.earlier)
        for (i,a) in pairs(state.levels.atoms)
            push!(get!(Vector{Int},state.earlier,a.row[1:4]),i)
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
    if rebuild || length(state.events)>length(segment) ||
        any(i->state.events[i]!=segment[i].event,eachindex(state.events))
        state.current=History()
        state.local_sequence=SequenceIndex()
        empty!(state.events)
        empty!(state.witnesses)
    end
    for i in length(state.events)+1:length(segment)
        r=segment[i]
        offset=length(state.current.atoms)
        sequence=isempty(state.source_sequence.rows) ? nothing : state.local_sequence
        advance!(state.current,r.original,r.result,r.before,r.event,r.command;sequence)
        for j in offset+1:length(state.current.atoms)
            a=state.current.atoms[j]
            role=(a.u,a.v,[p.-first(a.members) for p in a.members])
            push!(get!(Vector{Int},state.witnesses,(a.command,role,a.row[1:4])),j)
        end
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

# The original event ids stay with the caller. The service receives the
# exact empirical fibre, and returns indices of all withdrawals in it.
function rebind(state,member,witness,frame)
    command=witness.command
    # Every native binding already evaluates the empty-source control.
    # Reuse its answer without sending the member graph a second time.
    game_table=state.prior.table
    level_table=state.table
    blank(raw)=merge(raw,(;status=raw.blank,value=0,changes=Edit[]))
    if isempty(game_table)
        b=bind(member,witness,frame;table=level_table)
        a=blank(b)
    else
        a=bind(member,witness,frame;table=game_table)
        b=isempty(level_table) ? blank(a) : level_table==game_table ? a :
            bind(member,witness,frame;table=level_table)
    end
    a.key==b.key || error("Different input under a prior ablation")
    support=get(state.witnesses,(command,member.role,a.key),())
    rows=NTuple{7,Int}[(a.key...,0,first(member.members)...)]
    for slot in support
        r=state.current.atoms[slot]
        push!(rows,(r.row...,first(r.members)...))
    end
    reply=ask(5,rows;head=(a.status,a.value,b.status,b.value))
    s1,s2,mask,choice,tested,n1,n2=reply[1:7]
    length(reply)==7+n1+n2 && mask in 0:3 && choice in -1:2 && tested in 0:1 ||
        error("Incomplete transfer decision")
    function outcome(raw,status,block)
        blockers=String[state.current.atoms[support[i]].event for i in block]
        if status==9
            !isempty(blockers) && raw.status==1 || error("Missing local obstruction")
            return merge(raw,(;status,value=0,changes=Edit[],blockers))
        end
        status==raw.status && isempty(blockers) || error("Changed transfer claim")
        (;raw...,blockers)
    end
    game=outcome(a,s1,@view reply[8:7+n1])
    level=outcome(b,s2,@view reply[8+n1:end])
    providers=String[("game","level")[i] for i in 1:2 if !iszero(mask & (1<<(i-1)))]
    changes=choice>0 ? (game,level)[choice].changes : Edit[]
    (;game,level,providers,changes,choice,tested)
end

function questions(state,frame,command)
    get!(state.cached,command) do
        trials=NamedTuple[]
        tags=NTuple{2,Int}[]
        for member in state.current.recent
            witness=get(state.current.local_roles,(command,member.role),nothing)
            isnothing(witness) && continue
            (;game,level,providers,changes,choice,tested)=rebind(state,member,witness,frame)
            reads=String[member.before,member.event,witness.before,witness.event]
            union!(reads,game.blockers,level.blockers)
            for slot in get(state.earlier,level.key,())
                a=state.levels.atoms[slot]
                append!(reads,(a.start,a.before,a.event,a.origin,a.witness))
            end
            push!(trials,(;start=member.before,origin=witness.before,witness=witness.event,
                member.u,member.v,member.members,game,level,providers,dispute=choice<0,changes,
                reads=sort!(unique!(reads))))
            push!(tags,(choice,tested))
        end
        (;trials,tags)
    end
end

# Ask before expansion. A protected route needs no candidate questions.
# A second native decision names the exact cited candidates and the slot.
function propose(frame,route,coverage)
    state=ACTIVE[]
    (isnothing(state) || isempty(state.current.recent) || isempty(route.commands)) && return nothing
    header=(Int(!isnothing(coverage)),Int(route.changed),length(route.target))
    rows=NTuple{4,Int}[(i,first(s),0,0) for (i,s) in pairs(route.scores)]
    domain=ask(6,rows;head=(header...,0))
    isempty(domain) && return nothing
    empty!(rows)
    refs=Tuple{Int,Int}[]
    for i in domain
        command=route.commands[i]
        (;trials,tags)=questions(state,frame,command)
        score=first(route.scores[i])
        if isempty(trials)
            push!(rows,(i,score,0,0))
            push!(refs,(i,0))
        else
            for j in eachindex(trials)
                push!(rows,(i,score,tags[j]...))
                push!(refs,(i,j))
            end
        end
    end
    reply=ask(6,rows;head=(header...,1))
    isempty(reply) && return nothing
    index=first(reply)
    plans=NamedTuple[]
    for r in @view reply[2:end]
        i,j=refs[r]
        t=state.cached[route.commands[i]].trials[j]
        push!(plans,(;index=i,t.witness,t.members,t.providers,t.changes))
    end
    first(plans).index==index || error("Unlinked transfer proposal")
    (;version=1,index,proposal=route.commands[index],plans)
end

const FILTERS=(:disputed_prior,:unbound,:expected_hold,:protected,:conflicting,:unseen,:bound,:overlap)

function resolve(trials,original,base,generated,registration,frame)
    items=NamedTuple[]
    reads=String[]
    isempty(trials) && return (;items,reads,reasons=Symbol[],extra=Edit[])
    held=T.protected_response_sites(generated)
    removed=Set(e[2:3] for e in generated.trace.removed)
    visible=!isnothing(registration) && registration.mode==:visible
    mask=visible ? AdjacentEffects.reference_domain(frame,registration,generated.trace.programs).unknown : nothing
    prior=Dict(e[1:2]=>e[3:4] for e in base)
    rows=NTuple{11,Int}[]
    for (slot,t) in pairs(trials)
        union!(reads,t.reads)
        if isempty(t.changes)
            push!(rows,(slot,-Int(t.dispute),0,0,0,0,0,0,0,0,0))
        else
            for e in t.changes
                location=e[1:2]
                blind=visible && mask[e[2]+1,e[1]+1]
                push!(rows,(slot,1,e...,get(prior,location,(-1,-1))...,
                    Int(location in held),Int(location in removed),Int(blind)))
            end
        end
    end
    verdict=ask(7,rows;head=(Int(original.expects_empty),Int(!isnothing(generated.trace.programs.exterior))))
    n=length(trials)
    reasons=Symbol[FILTERS[i] for i in view(verdict,1:n)]
    for (slot,t) in pairs(trials)
        reasons[slot]===:bound && push!(items,(;slot,t.providers,t.changes))
    end
    extra=sort!(Edit[rows[i][3:6] for i in view(verdict,n+1:length(verdict))])
    (;items,reads,reasons,extra)
end

function compose(memory,entry,command,generated,registration,baseline)
    state=ACTIVE[]
    state.before==entry.event["event_id"] && command[1] in entry.observation.available_actions ||
        error("Transfer requires an unchanged legal prefix")
    frame=last(entry.observation.frames)
    trials=issued_trials(state,frame,command)
    original=baseline.forecast
    base=Set(Edit[Base.tail(e) for e in original.edits if e[1]==0])
    (;items,reads,reasons,extra)=resolve(trials,original,base,generated,registration,frame)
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
