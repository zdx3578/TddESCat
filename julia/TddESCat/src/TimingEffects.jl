# Hold the public predecessor fixed. A clock, a response to the current
# command and a one-command delay may explain the same physical write.
# Only the ordinary image predictor removes repeated strips. This reader
# preserves each rival, with neither a causal assertion nor a grant.
const TIMING_EFFECT_VERSION=1

function timing_words(edits)
    raw=UInt8[]
    sizehint!(raw,4*length(edits))
    for write in sort!(collect(edits))
        append!(raw,write)
    end
    return bytes2hex(raw)
end

function timing_pool!(pool,word)
    prior=findfirst(==(word),pool)
    isnothing(prior) || return prior
    push!(pool,word)
    return length(pool)
end

function timing_wire(pool,edits)
    return timing_pool!(pool,timing_words(edits))
end

function timing_sources(rows,indices;lag=false)
    refs=String[]
    for i in indices
        lag && push!(refs,rows[i-1].event_id)
        push!(refs,rows[i].event_id)
    end
    lag && !isempty(indices) && push!(refs,last(rows).event_id)
    return unique!(refs)
end

function timing_candidate(pool,rows,frame,indices,parts;lag=false,clock=false)
    samples=timing_sources(rows,indices;lag)
    if !clock
        # Exact repetitions can predict the entire pulse, including return
        # writes hidden at the endpoint. A changed duration is a dispute.
        same=filter(i->rows[i].before==frame,indices)
        if !isempty(same)
            a=rows[last(same)]
            known=all(i->!isnothing(rows[i].pattern) && !isempty(rows[i].pattern.windows),same)
            windows=known ? a.pattern.windows : nothing
            unanimous=known && all(i->begin
                others=rows[i].pattern.windows
                length(windows)==length(others) && all(z->z[1].edits==z[2].edits,zip(windows,others))
            end,same)
            if unanimous
                sources=timing_sources(rows,same;lag)
                endpoint=timing_wire(pool,a.edits)
                phases=[timing_pool!(pool,bytes2hex(w.edits)) for w in windows]
                return (;kind="exact",sources,endpoint,phases)
            elseif known
                return (;kind="conflict",sources=timing_sources(rows,same;lag),endpoint=nothing,phases=nothing)
            end
        end
    end
    isempty(parts) && return (;kind="unread",sources=samples,endpoint=nothing,phases=nothing)
    writes=Set{ResponseWrite}()
    unresolved=false
    for p in parts
        if p.mode=="unknown"
            unresolved=true
            continue
        end
        union!(writes,p.writes)
    end
    # Overlapping boxes at the same colour do not buy another vote.
    if length(Set(w[1:2] for w in writes))!=length(writes)
        return (;kind="conflict",sources=samples,endpoint=nothing,phases=nothing)
    end
    if unresolved && isempty(writes)
        return (;kind="unread",sources=samples,endpoint=nothing,phases=nothing)
    end
    endpoint=timing_wire(pool,writes)
    aligned=all(i->!isnothing(rows[i].pattern) && length(rows[i].pattern.windows)==1,indices)
    # Underlay reconstruction may have read a different command earlier
    # in this continuous suffix. Keep that dependence for projected moves.
    sources=clock ? samples : [r.event_id for r in rows]
    return (;kind=unresolved ? "partial" : "projection",sources,endpoint,phases=aligned ? [endpoint] : nothing)
end

function freeze_timing_effects(trials,prefix,rows,frame,before,command,index,current,clocks)
    pool=String[]
    selected=findall(r->r.command==command,rows)
    previous=isempty(rows) ? nothing : last(rows).command
    # Do not condition the delayed rival on the as-yet unobserved command
    # response, or require past successors to have used today's command.
    delayed=[i for i in 2:length(rows) if rows[i-1].command==previous]
    start=length(rows)-maximum((length(p.loss) for p in clocks);init=0)+1
    cadence=timing_candidate(pool,rows,frame,start:length(rows),clocks;clock=true)
    direct=timing_candidate(pool,rows,frame,selected,current)
    parts=if isempty(delayed) || any(i->rows[i].before==frame && !isnothing(rows[i].pattern),delayed)
        ()
    elseif delayed==selected
        current
    else
        examples=response_examples(trials,prefix[delayed],index)
        operator_parts(examples,frame,trials,before,index)
    end
    lag=timing_candidate(pool,rows,frame,delayed,parts;lag=true)
    parents=Dict(rows[i].event_id=>trials[prefix[i]].sample.before_id for i in eachindex(rows))
    function bind(model)
        sources=String[]
        for id in model.sources
            parent=parents[id]
            isnothing(parent) || push!(sources,parent)
            push!(sources,id)
        end
        return merge(model,(sources=unique!(sources),))
    end
    return (;version=TIMING_EFFECT_VERSION,before,command,previous,pool,
        cadence=bind(cadence),direct=bind(direct),lag=bind(lag))
end

timing_set(hex::AbstractString)=timing_set(hex2bytes(hex))

function timing_set(data::Vector{UInt8})
    length(data)%4==0 || error("Truncated timing prediction")
    result=Set{ResponseWrite}()
    for i in 1:4:length(data)
        push!(result,ntuple(k->Int(data[i+k-1]),4))
    end
    return result
end

function compare_timing(predictions,actual)
    explained=Set{ResponseWrite}()
    for writes in predictions
        isnothing(writes) || union!(explained,writes)
    end
    scores=map(predictions) do writes
        isnothing(writes) && return nothing
        matched=count(in(actual),writes)
        return (;expected=length(writes),matched,missing=length(writes)-matched,extra=length(actual)-matched)
    end
    pairs=map(((1,2),(1,3),(2,3))) do (i,j)
        left,right=predictions[i],predictions[j]
        (isnothing(left) || isnothing(right)) && return nothing
        shared=count(in(right),left)
        return (;shared,confirmed=count(w->w in right && w in actual,left),
            different=length(left)+length(right)-2*shared)
    end
    return (;observed=length(actual),unexplained=count(w->w ∉ explained,actual),scores,pairs)
end

function settle_timing_effects(contract,prior,entry,pattern,groups)
    event=entry.event
    contract.version===TIMING_EFFECT_VERSION && contract.before==event["before_ref"]==pattern.before==prior.event["event_id"] &&
        contract.command==action_key(event["action"]) && event["event_id"]==pattern.event ||
        error("Timing candidates do not belong to this dispatch")
    models=(contract.cadence,contract.direct,contract.lag)
    origins=map(m->string(assess_source_independence(groups,pattern.event,m.sources).status),models)
    readable=pattern.boundary==:continuous && length(pattern.windows)==length(entry.observation.frames) &&
        !isempty(pattern.windows) && all(w->w.alignment==:aligned,pattern.windows)
    report=(;event=pattern.event,origins,control=false)
    if hasproperty(contract,:initial)
        interventions=map(m->timing_interventions(groups,pattern.event,m.sources,contract.initial),models)
        report=merge(report,(;interventions))
    end
    if !readable
        return (;report...,status="boundary",endpoint=nothing,phases=nothing)
    end
    sets=timing_set.(contract.pool)
    read_index(i)=isnothing(i) ? nothing : sets[i]
    expected=map(m->read_index(m.endpoint),models)
    actual=Set(response_edits(last(prior.observation.frames),last(entry.observation.frames)))
    endpoint=compare_timing(expected,actual)
    phases=map(eachindex(pattern.windows)) do i
        forecasts=map(m->isnothing(m.phases) || length(m.phases)!=length(pattern.windows) ?
            nothing : read_index(m.phases[i]),models)
        return length(pattern.windows)==1 && forecasts==expected ? endpoint :
            compare_timing(forecasts,timing_set(pattern.windows[i].edits))
    end
    return (;report...,status="measured",endpoint,phases)
end
