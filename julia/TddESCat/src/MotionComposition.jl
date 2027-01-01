# A terminal image is a separate purpose from a tracked support. Link
# every hole, moved pixel and external edit to a prefix event. No
# process claim is inferred from an endpoint.
const Residual=T.ResidualProcesses
const Edit=NTuple{5,Int}

function content_rule(columns,values,query,rows)
    ids=partition(values)
    table=unique(values)
    p=project(columns,ids,query,String[r.event for r in rows])
    (;p...,slots=Int[r.slot for r in rows],values=table,
        value=isnothing(p.answer) ? nothing : table[p.answer])
end

# The support and its internal assignment have different domains. A
# movable label can disappear entirely when it is repainted in place.
function resolve_body(rows,body,c)
    same=[r for r in rows if r.command==c]
    (isempty(same) || isnothing(last(same).step)) && return nothing
    base=last(same)
    incomplete=findfirst(r->isnothing(r.step),rows)
    if !isnothing(incomplete)
        return (;base,status="lost",missing=rows[incomplete].slot,
            movement=nothing,palette=nothing,source=nothing)
    end
    movement=content_rule(([r.origin for r in same],[r.prior for r in same]),
        [r.step for r in same],(body.origin,body.paint),same)
    if isnothing(movement.value)
        return (;base,status="motion_"*movement.status,missing=nothing,movement,palette=nothing,source=nothing)
    end
    palette=content_rule(([r.step for r in rows],[r.prior for r in rows]),[r.paint for r in rows],
        (movement.value,body.paint),rows)
    source=same[findlast(r->r.step==movement.value,same)]
    status=isnothing(palette.value) ? "paint_"*palette.status : "defined"
    (;base,status,missing=nothing,movement,palette,source)
end

function endpoint_edits(frame,writes)
    edits=Edit[]
    for p in sort!(collect(keys(writes)))
        a,b=D.ink(frame,p),writes[p]
        a==b && continue
        x,y=point(frame,p)
        push!(edits,(0,x,y,a,b))
    end
    edits
end

function translated_call(d,body,step,paint,source;on_undefined=nothing)
    length(body.offsets)==length(paint) && source.step==step ||
        error("Unbound terminal assignment")
    target=T.OperationDomains.destination(body.origin,step)
    frame=d.frame
    failure=T.OperationDomains.write_failure(p->inside(frame,p),target,body.offsets)
    if !isnothing(failure)
        isnothing(on_undefined) || on_undefined((;target,failure,offsets=copy(body.offsets)))
        return nothing
    end
    sites=Int[]
    values=Dict{Int,Int}()
    for (offset,val) in zip(body.offsets,paint)
        p=T.OperationDomains.destination(target,offset)
        j=index(frame,p)
        push!(sites,j)
        values[j]=val
    end
    # Recreate vacated cells using only a prior, same-command, same-step
    # transition of the same normalized shape. Interior overlap is owned
    # by the translated support, including pixels that stayed unchanged.
    past=source.slot==length(d.samples) ? d.frame : d.samples[source.slot+1].frame
    fill=NTuple{2,Int}[]
    for offset in body.offsets
        i=index(frame,body.origin.+offset)
        haskey(values,i) && continue
        val=ink(past,source.origin.+offset)
        values[i]=val
        push!(fill,(i,val))
    end
    (;target,sites,paint,fill,slot=source.slot,claimed=sort!(collect(keys(values))),edits=endpoint_edits(frame,values))
end

function join_terminal(frame,body,external,invalid)
    isnothing(body) && return nothing
    Residual.protect(external,body.claimed;invalid,frame) || return nothing
    edits=copy(body.edits)
    for (p,new) in external.writes
        1<=p<=length(frame) && p ∉ body.claimed || error("Conflicting external edit")
        x,y=point(frame,p)
        old=D.ink(frame,p)
        old!=new || error("Spurious external edit")
        push!(edits,(0,x,y,old,new))
    end
    sort!(edits;by=r->(r[3],r[2]))
    allunique(e->(e[2],e[3]),edits) || error("Duplicate endpoint edit")
    edits
end

function compose_body(d,model,body,c,decision,birth,external,invalid)
    (;movement,palette,source,base,missing)=decision
    baseline=translated_call(d,body,base.step,base.paint,base)
    corrected=decision.status=="defined" ?
        translated_call(d,body,movement.value,palette.value,source) : nothing
    joined=join_terminal(d.frame,corrected,external,invalid)
    old_joined=join_terminal(d.frame,baseline,external,invalid)
    refs=String[model.origins[birth].ref,external.method,external.binding,external.ref]
    stage=decision.status
    status=endswith(stage,"_disagreement") ? "disagreement" :
        stage!="defined" ? stage : isnothing(corrected) ? "outside_frame" :
        external.status!="defined" ? "external_"*external.status : isnothing(joined) ? "protected" : "defined"
    any(in(invalid),refs) && (status="withdrawn")
    forecast=status=="defined" ? joined : Edit[]
    raw=(;id=model.id,command=c,birth,stage,missing,movement,palette,baseline,corrected,old_joined,
        external,refs,sources=external.sources,status,forecast)
    ref=T.semantic_hash(raw)
    ref in invalid && return nothing
    (;raw...,ref)
end

# Materialize at most one exterior proposal for a support at a prefix,
# no matter how many commands, and only when a new image is requested.
function compose_calls!(predictions,d,model,rows,body,roots,invalid,mode,clock,rebuild)
    (model.seed.kind!="union" || isempty(predictions) ||
        mode in ("no_discovery","no_retention","no_failure")) && return
    i=findfirst(t->model.origins[t].method=="minimal",roots)
    isnothing(i) && return
    birth=roots[i]
    active=[r for r in rows if r.slot>=birth]
    isempty(active) && return
    external=nothing
    for j in eachindex(predictions)
        call=predictions[j]
        decision=resolve_body(active,body,call.command)
        isnothing(decision) && continue
        if isnothing(external)
            external=Residual.propose(d,model.seed.colors,birth,invalid;mode=clock,rebuild)
        end
        composition=compose_body(d,model,body,call.command,decision,birth,external,invalid)
        isnothing(composition) || (predictions[j]=merge(call,(;composition)))
    end
end

function score_image(plan,before,after)
    plan.ref==T.semantic_hash(Base.structdiff(plan,(;plan.ref))) &&
        size(before)==size(after)==plan.external.extent &&
        Residual.raster_hash(before)==plan.external.prior || error("Changed full-image commitment")
    actual=Edit[]
    for i in 1:length(before)
        a,b=D.ink(before,i),D.ink(after,i)
        a==b && continue
        x,y=point(before,i)
        push!(actual,(0,x,y,a,b))
    end
    exact(edits)=isnothing(edits) ? nothing : edits==actual
    function score(p)
        isnothing(p) && return nothing
        body=footprint(after,layers_once,plan.external.group)
        present=sort!(Int[index(after,point) for c in plan.external.group
            for point in get(layers_once,c,Point[])])
        local_match=!isnothing(body) && present==p.sites && body.paint==p.paint
        missed=Int[i for (i,v) in p.fill if D.ink(after,i)!=v]
        (;local_match,holes=missed,complete=exact(p.edits))
    end
    layers_once=layers(after)
    baseline=score(plan.baseline)
    corrected=score(plan.corrected)
    claimed=isnothing(plan.corrected) ? Int[] : plan.corrected.claimed
    outside=Residual.measure(plan.external,plan.external.group,before,after;claimed)
    complete=plan.status=="defined" ? exact(plan.forecast) : nothing
    (;plan.ref,plan.status,baseline,corrected,old_joined=exact(plan.old_joined),outside,complete)
end
