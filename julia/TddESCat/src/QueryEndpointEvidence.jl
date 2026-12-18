# An unserved comparison can share a measurement already paid for by the
# same public command. It is neither a service vote nor a new intervention.
const ENDPOINT_EVIDENCE_VERSION=1

function query_endpoint_scope(request,reader)
    (;action,probe)=reader
    o=probe.observation
    models=[(;p.definition,p.version,p.value) for p in o.predictions]
    return response_digest((;request,action,probe.question,o.context,o.variable,o.predicate,
        o.attempt,models,reads=sort!(unique(o.reads))))
end

function query_endpoint_answer(request,reader,event,result)
    payload=(;request,scope=query_endpoint_scope(request,reader),reader=reader.id,
        event=event["event_id"],intervention_group=get(event,"intervention_group",nothing),
        result.status,result.value,result.excluded)
    return (;payload...,seal=response_digest(payload))
end

function recheck_query_endpoint(saved,request,reader,before)
    isnothing(saved) && return nothing
    saved.event==before && saved.request==request && saved.scope==query_endpoint_scope(request,reader) ||
        return nothing
    response_digest(Base.structdiff(saved,(;saved.seal)))==saved.seal ||
        error("Changed endpoint observation or source")
    predictions=reader.probe.observation.predictions
    excluded=sort!(unique(p.definition for p in predictions if p.value!=saved.value))
    status=any(p->p.value==saved.value,predictions) ? "separated" : "neither"
    !isnothing(saved.value) && saved.status==status && saved.excluded==excluded ||
        error("Rebound endpoint prediction no longer supports its answer")
    return (;reader=reader.id,answer=saved)
end

function same_command_endpoints(frozen,attempts,readers,event,boundary,feedback)
    evidence=NamedTuple[]
    get(frozen,:endpoint_evidence_version,0)==ENDPOINT_EVIDENCE_VERSION &&
        boundary.history==:continuous && !frozen.transfer || return evidence
    trials=get(something(get(something(feedback,(;)),:feedback,nothing),(;)),:transition_checks,())
    isempty(trials) && return evidence
    for p in frozen.proposals
        (p.served || p.action!=event["action"]) && continue
        p.selected && error("Selected comparison must have a service contract")
        for id in p.requests
            row=attempts[id]
            row.request.use=="local_effect" && row.reason=="missing_target_producer" || continue
            b=only(b for b in row.bindings if b.action==p.action)
            length(b.readers)==1 || continue
            reader=readers[only(b.readers)]
            probe=reader.probe
            probe.kind=="endpoint" || continue
            o=probe.observation
            reader.action==p.action && reader.id in p.readers &&
                response_digest((;frozen.before,p.action,probe))==reader.id &&
                o.context==frozen.context && o.predicate==:distinguish &&
                o.variable[1] in ("edge","support") && o.variable[end-1:end]==("final",-1) &&
                isempty(b.producers) && isempty(b.rejections) && issubset(o.reads,b.reads) ||
                error("Stale same-command endpoint")
            # Never ask for an extra trial. A missing or unread port remains open.
            wanted=Set(x.query_ref for x in o.predictions)
            checks=Dict{String,NamedTuple}()
            for trial in trials, q in get(trial,:queries,())
                hasproperty(q,:query_ref) && q.query_ref in wanted || continue
                haskey(checks,q.query_ref) && error("Duplicate same-command endpoint")
                checks[q.query_ref]=q
            end
            length(checks)==length(wanted) || continue
            result=read_query_endpoint(probe,checks,frozen.before,event["event_id"],boundary)
            isnothing(result.value) && continue
            push!(evidence,query_endpoint_answer(id,reader,event,result))
        end
    end
    allunique(r.request for r in evidence) || error("Repeated endpoint observation")
    return evidence
end
