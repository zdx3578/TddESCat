source_event_id(source::AbstractString) = source
source_event_id(source) = source.event_id

function check_available(reads, sequence_by_event, decision_cutoff::Integer)
    violations = [
        source for source in reads if get(sequence_by_event, source_event_id(source), typemax(Int)) >= decision_cutoff
    ]
    return (available=isempty(violations), violations=violations)
end

function receipt_edit_map(edits)
    return Dict((Int(edits[i]),Int(edits[i+1]))=>(edits[i+2],edits[i+3]) for i in 1:4:length(edits))
end

"""A public query for the exact support that changes mid-receipt and later recovers."""
function recovering_phase_query(pattern;endpoint_view=nothing,reader=nothing)
    (isnothing(pattern) || pattern.boundary != :continuous || length(pattern.windows) < 2 ||
        any(w->w.alignment != :aligned,pattern.windows) ||
        all(w->isempty(w.edits),@view(pattern.windows[1:end-1]))) && return nothing
    edits = receipt_edit_map.(receipt_endpoint_edits(pattern,endpoint_view;reader))
    baseline = Dict{Pixel,UInt8}()
    for phase in @view(edits[1:end-1]), (point,(old,_)) in phase
        haskey(last(edits),point) || (baseline[point] = old)
    end
    isempty(baseline) && return nothing
    points = sort!(collect(keys(baseline)))
    initial = bytes2hex(UInt8[baseline[p] for p in points])
    shape = first(pattern.windows).before_size
    response = [bytes2hex(UInt8[last(get(phase,p,(baseline[p],baseline[p]))) for p in points]) for phase in edits]
    body = (;shape,points,initial,response)
    return merge(body,(;scope=semantic_hash(body)))
end

function endpoint_phase_query(pattern)
    (isnothing(pattern) || pattern.boundary != :continuous ||
        any(w->w.alignment != :aligned,pattern.windows)) && return nothing
    edits = receipt_edit_map(last(receipt_endpoint_edits(pattern)))
    isempty(edits) && return nothing
    points = sort!(collect(keys(edits)))
    initial = bytes2hex(UInt8[first(edits[p]) for p in points])
    response = [bytes2hex(UInt8[last(edits[p]) for p in points])]
    body = (;shape=first(pattern.windows).before_size,points,initial,response)
    return merge(body,(;scope=semantic_hash(body)))
end

function phase_pattern_values(pattern,query;endpoint_view=nothing)
    frame_count = length(query.response)
    values = Union{Nothing,String}[nothing for _ in 1:frame_count]
    (isnothing(pattern) || pattern.boundary != :continuous ||
        first(pattern.windows).before_size != query.shape) && return values
    baseline = hex2bytes(query.initial)
    endpoints = receipt_endpoint_edits(pattern,endpoint_view)
    for i in eachindex(values)
        observed = i == frame_count ? last(endpoints) : i < length(endpoints) ? endpoints[i] : nothing
        isnothing(observed) && continue
        edits = receipt_edit_map(observed)
        values[i] = bytes2hex(UInt8[last(get(edits,p,(initial,initial)))
            for (p,initial) in zip(query.points,baseline)])
    end
    return values
end

function phase_prediction_result(expected, actual)
    any(!isnothing(o) && o != e for (e,o) in zip(expected,actual)) && return :refuted
    return any(isnothing,actual) ? :unread : :supported
end

function phase_action_object_distinction(query, alternatives, action)
    known(m) = !isnothing(m.expected) && length(m.expected)==length(query.response) &&
        all(!isnothing,m.expected)
    first_model=findfirst(known,alternatives)
    isnothing(first_model) && return nothing
    left=alternatives[first_model]
    transition(model,_) = known(model) ? (;legal=true,output=model.expected,next=nothing) : nothing
    for right in @view alternatives[first_model+1:end]
        result=dynamic_distinction(left,right,(action,),transition)
        result.status==:distinguished || continue
        witness=result.witness
        phase=findfirst(i->witness.left[i]!=witness.right[i],eachindex(witness.left))
        a,b=hex2bytes(witness.left[phase]),hex2bytes(witness.right[phase])
        point=findfirst(i->a[i]!=b[i],eachindex(a))
        # A single differing pixel distinguishes this pair. Keep the other
        # ordered phases in the ordinary query for receipt adjudication.
        return (;command=witness.label,models=[left.version,right.version],phase=phase-1,
            point=query.points[point],left=a[point],right=b[point])
    end
    return nothing
end

function phase_response_summary(pattern;endpoint_view=nothing)
    query = recovering_phase_query(pattern;endpoint_view,reader=:phase_response_summary)
    isnothing(query) && return nothing
    prior = hex2bytes(query.initial)
    phases = [(;phase=i-1,digest=content_hash(hex2bytes(values)),
        changed=count(a!=b for (a,b) in zip(prior,hex2bytes(values)))) for (i,values) in enumerate(query.response)]
    return (;query.scope,query.shape,point_count=length(query.points),scope_digest=semantic_hash(query.points),
        phases,final_recovery=last(query.response)==query.initial,causal_status=:unresolved)
end

function phase_response_readings(contracts,before,after,event,pattern;endpoint_view=nothing)
    answers = Dict{String,NamedTuple}()
    for c in contracts
        q = get(c,:public_query,nothing)
        get(something(q,(;)),:kind,nothing) == :phase_response_contrast || continue
        before_ref,action = event["before_ref"],event["action"]
        q.before_ref == before_ref == c.before_ref && q.action == action == after.action == c.action &&
            q.previous == action_key(before.action) && q.context == relation_context(before) ||
            error("Ordered phase question changed its frozen public prefix or command")
        frame = last(before.frames)
        query = q.query
        size(frame) == query.shape &&
            bytes2hex(UInt8[frame[y+1,x+1] for (x,y) in query.points]) == query.initial ||
            error("Ordered phase question changed its frozen support")
        if hasproperty(q,:distinction)
            isequal(q.distinction,phase_action_object_distinction(query,q.alternatives,action)) &&
                !isnothing(q.distinction) || error("Ordered phase distinction changed its common command or minimal read")
        end
        isnothing(pattern) || pattern.before == before_ref && pattern.event == event["event_id"] ||
            error("Ordered phase question was read from a different response")
        observed = phase_pattern_values(pattern,query;endpoint_view)
        verdicts = [(;m.kind,m.version,result=phase_prediction_result(m.expected,observed)) for m in q.alternatives]
        statuses = Set(r.result for r in verdicts)
        status,reason = if statuses == Set([:refuted])
            :resolved,:phase_predictions_refuted
        elseif :supported in statuses && :refuted in statuses
            :resolved,:phase_predictions_distinguished
        else
            :pending,:phase_response_unread_or_indistinguishable
        end
        answers[q.scope] = (;status,reason,observed=(;q.scope,event=event["event_id"],before_ref,action,
            response_blob=event["response_blob"],values=observed,verdicts))
    end
    return answers
end
