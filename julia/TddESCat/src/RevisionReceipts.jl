function separation(order,event,use,groups)
    event ∉ order.reads && issubset(use.sources,order.reads) &&
        use.origins==[T.confirmation_group(groups,e) for e in use.sources] &&
        use.prior==order.protection.image || error("Detached revision evidence")
    verdict=T.assess_source_independence(groups,event,use.sources)
    overlap=!isnothing(verdict.group) && any(e->T.confirmation_group(groups,e)==verdict.group,order.reads)
    (;verdict.group,separation=overlap ? "overlap" : string(verdict.status))
end

function observe_trial(order,event,before,frames,groups,boundary)
    (;trial,admission,model)=order.revision
    isnothing(trial) && return nothing
    a=admission
    a.question==ballot(order.before,trial).revision_probe.question &&
        a.served==!isnothing(model) && (!a.served || (a.ranked || a.companion) &&
        order.selected==trial.command && model.id==trial.id && model.evidence.ref==trial.evidence) || error("Uncommissioned revision answer")
    origin=separation(order,event,trial,groups)
    status=a.served ? "unknown" : "not_issued"
    observation=nothing
    if a.served && boundary=="continuous"
        # Do not let a newly inferred model answer its own training query.
        subset=(;version=VERSION,control=false,models=[model])
        observed=M.measure(subset,order.selected,before,frames)
        row=only(observed.details)
        row.id==trial.id || error("Changed revision target")
        failed=get(row,:failed,nothing)
        actual=get(row,:actual,nothing)
        observation=(;seal=T.semantic_hash(observed),row.status,failed,actual,
            group=get(row,:group,nothing),bridges=length(observed.bridges))
        if origin.separation=="separate"
            # Disagreement is measured, never treated as a whole-frame hit.
            status=!isnothing(failed) ? "refuted" : isnothing(actual) ? "unknown" : "distinguished"
        end
    end
    (;event,order.selected,trial.binding,trial.problem,a.question,a.served,origin...,status,observation)
end

function observe_prediction(order,event,before,frames,groups,boundary)
    use=order.revision.prediction
    isnothing(use) && return nothing
    use.command==order.selected || error("Revision prediction belongs to another command")
    origin=separation(order,event,use,groups)
    status="unknown"
    correct=nothing
    missed=Int[]
    wrong=Int[]
    extra=Int[]
    if boundary=="continuous"
        after=last(frames)
        size(before)==size(after) || error("Changed revision extent")
        remaining=endpoints(before,use.forecast)
        for p in 1:length(before)
            old=D.ink(before,p)
            new=D.ink(after,p)
            old==new && continue
            v=pop!(remaining,p,nothing)
            if isnothing(v)
                push!(missed,p)
            elseif v!=new
                push!(wrong,p)
            end
        end
        append!(extra,sort!(collect(keys(remaining))))
        correct=isempty(missed)&&isempty(wrong)&&isempty(extra)
        origin.separation=="separate" && (status=correct ? "supported" : "refuted")
    end
    (;event,order.selected,use.binding,use.problem,origin...,status,correct,missed,wrong,extra)
end

function payment(order,event,before,after,groups,boundary)
    order.revision.version===VERSION && order.authority===false && !isempty(after.frames) &&
        G.route_image((;frames=[before]))==order.protection.image || error("Revision scope changed")
    trial=observe_trial(order,event,before,after.frames,groups,boundary)
    prediction=observe_prediction(order,event,before,after.frames,groups,boundary)
    (;event,order.selected,order.revision.seal,trial,prediction,authority=false)
end

# A confirmation root is attached to the path that actually read it.
# Alternatives cannot lend individual premises to each other.
function dependencies(order,use,result)
    grant=KEY*T.semantic_hash((use.role,use.binding,result.event))
    required=unique!(String[order.seal,use.binding,use.problem,result.event,result.group])
    isnothing(use.parent) || push!(required,use.parent)
    origins=Dict(zip(use.sources,use.origins))
    roots(path)=String[path;String[origins[ref] for ref in path]]
    paths=if use.role=="prediction"
        [unique!(String[w.id;w.ref;get(w,:refs,String[]);roots(w.sources)]) for w in use.witnesses]
    else
        push!(required,use.id,use.evidence)
        [unique!(roots(path)) for path in use.proof_paths]
    end
    (;grant,required,paths)
end

function permitted(order,use,result,invalid)
    (isnothing(result) || result.status ∉ ("distinguished","refuted","supported")) && return result
    deps=dependencies(order,use,result)
    live(deps,invalid) ? result : merge(result,(;status="withdrawn"))
end

function allowed(order,observed,invalid)
    calls=order.revision
    trial=permitted(order,calls.trial,observed.trial,invalid)
    prediction=permitted(order,calls.prediction,observed.prediction,invalid)
    (;observed...,trial,prediction)
end

# Register only after the usual receipt cursor has rejected duplicates.
# Every retained call consumes the current real result. Reuse additionally
# consumes its parent, provided every surviving implementation used it.
function retain!(index,book,order,paid)
    result=paid.revision
    result.authority===false && result.event==paid.event && result.selected==paid.selected &&
        result.seal==order.revision.seal || error("Detached revision payment")
    for role in (:trial,:prediction)
        row=getproperty(result,role)
        (isnothing(row) || row.status ∉ ("distinguished","refuted","supported")) && continue
        use=getproperty(order.revision,role)
        row.event==paid.event && row.selected==use.command==paid.selected &&
            row.binding==use.binding && row.problem==use.problem && row.separation=="separate" &&
            paid.event ∉ use.sources && get(row,:served,true) || error("Unpaid revision observation")
        prev=get(book.stats,use.key,nothing)
        !isnothing(prev) && prev.event==paid.event && error("Repeated revision payment")
        if !isnothing(use.parent)
            !isnothing(prev) && prev.grant==use.parent && live(prev,index.invalid) ||
                error("Lost revision parent")
        end
        deps=dependencies(order,use,row)
        live(deps,index.invalid) || error("Withdrawn revision evidence")
        origin=(;kind=:revision_use,event=paid.event,source=order.seal,use.role,use.problem,
            row.status,proof_paths=deps.paths)
        T.register_consumer!(index,deps.grant,origin;reads=deps.required)
        deps.grant ∉ index.invalid || error("Ungrounded revision")
        book.stats[use.key]=(;deps...,event=paid.event,row.status,use.prior,use.prediction,use.stage)
    end
end
