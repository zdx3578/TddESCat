# Host-only recomputation on immutable original requests and their confirmed public receipts.
include("audit_recorded_phase_queries.jl")

function audit_endpoint_revisions(public,limit,sample_file)
    game=pinned_source(public)
    memory=T.TransitionMemory()
    previous=nothing
    frozen_count=0
    revised=0
    retained=0
    established=Dict{String,Dict{Tuple{String,String},NamedTuple}}()
    examples=Dict{String,NamedTuple}()
    each_receipt(public,limit) do current
        if isnothing(previous)
            previous=current
            return
        end
        pre,obs=previous.observation,current.observation
        prior,event=previous.event["event_id"],current.event["event_id"]
        action=obs.action
        groups=T.public_components(last(pre.frames))
        view=T.EndpointView(last(pre.frames),groups)
        context=T.relation_context(pre)
        trials=T.transition_trials(memory,pre,action,view,context)
        frozen=[T.freeze_endpoint_trial(memory,t,context,prior,action) for t in trials]
        accountable=[t for t in frozen if hasproperty(t,:domain_definition)]
        frozen_count+=length(accountable)
        forecasts=Dict{String,Any}()
        for t in accountable
            task=T.relation_task_record((;intent=:apply_endpoint_transform,action,reads=t.reads,tests=NamedTuple[],obligation=nothing,transitions=[t]))
            forecast=T.relation_prediction((;before_ref=prior),(;action),nothing,task)
            @assert T.semantic_hash(t.domain_definition)==t.domain_ref
            if t.expected.known>0
                @assert forecast.payload["predicted_values"]["endpoint-domain-"*t.key].domain_ref==t.domain_ref
                forecasts[t.key]=forecast.payload
            end
        end
        recorded=T.observe_transitions!(memory,pre,obs,event,prior,(;transitions=frozen),groups,nothing;context)
        bykey=Dict(t.key=>t for t in accountable)
        for c in recorded.checks
            t=get(bykey,c.key,nothing)
            isnothing(t) && continue
            history=get!(Dict{Tuple{String,String},NamedTuple},established,c.key)
            r=memory.candidates[c.key]
            if c.status==:established
                history[(t.signature,context)]=(;pre,view,action,version=r.version)
            end
            hasproperty(c,:revision) || continue
            revision=c.revision
            @assert revision.event_ref==event && revision.withdrawn==t.domain_ref && revision.withdrawn_ticket==t.version
            @assert revision.replacement==T.semantic_hash(T.endpoint_domain_definition(t.key,r))!=revision.withdrawn
            @assert (t.signature,context) in revision.replacement_meaning.excluded
            @assert (t.signature,context) ∉ revision.parent_meaning.excluded && event in r.witnesses
            @assert !any(x->x.key==t.key && x.signature==t.signature,T.transition_trials(memory,pre,action,view,context))
            verified=filter(q->q.query_ref in revision.refuted_queries,c.queries)
            @assert !isempty(verified) && all(q->q.observable && q.independent && q.applicability==:applicable,verified)
            for q in verified
                frame=q.window==:indexed ? obs.frames[q.phase+1] : last(obs.frames)
                @assert raw_port(q,last(pre.frames),frame,raw_rectangles(frame))==q.raw_value!=q.expected
            end
            for (location,past) in history
                location in r.contradicted_contexts && continue
                past.version==r.version || continue
                retained_trial=only(x for x in T.transition_trials(memory,past.pre,past.action,past.view,last(location))
                                    if x.key==t.key && x.signature==first(location))
                @assert retained_trial.supported_here
                retained+=1
                break
            end
            revised+=1
            kind=string(t.expected.kind)
            haskey(examples,kind) || (examples[kind]=(;before=prior,event,action,context,trial=t,check=c,prediction=forecasts[t.key]))
        end
        T.expand_transition_frontier!(memory,8)
        previous=current
    end
    if !isnothing(sample_file)
        T.atomic_json(sample_file,(;game,public=abspath(public),examples))
    end
    return (;game,confirmed_domains=frozen_count,independently_withdrawn=revised,
        other_context_eligibility_retained=retained,example_events=Dict(k=>v.event for (k,v) in examples))
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    length(ARGS) in (2,3) || error("Expected command limit, original public directory, and optional output JSON")
    report=audit_endpoint_revisions(ARGS[2],parse(Int,ARGS[1]),get(ARGS,3,nothing))
    println(T.JSON.json(report))
    iszero(report.independently_withdrawn) && exit(2)
end
