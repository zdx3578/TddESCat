# A conflict in projection can invalidate a uniform law without ruling
# out the direction itself. Reopen the question only for a unique flow.
# The new question is whether to emit the WHOLE preimage under that
# flow. A partially matched answer is not expressible by this operation.
const EFFECT_TRANSPORT_GUARDS=Base.ScopedValues.ScopedValue(false)

function frontier_context(frame,old,value,d,pull)
    a=pull ? old : value
    dx,dy=pull ? (-d[1],-d[2]) : d
    counts=Dict{Int,Int}()
    for pos in CartesianIndices(frame)
        frame[pos]==a || continue
        y,x=Tuple(pos)
        c=checkbounds(Bool,frame,y+dy,x+dx) ? Int(frame[y+dy,x+dx]) : -1
        counts[c]=get(counts,c,0)+1
    end
    return counts
end

function frontier_value(counts,reader)
    n=get(counts,reader.colour,0)
    reader.kind=="presence" && return Int(n>0)
    reader.kind=="count" || error("Unknown transport guard read")
    return n
end

function frontier_fields(histograms,active,kind)
    colours=sort!(unique!(Int[c for j in active for c in keys(histograms[j])]))
    fields=NamedTuple[]
    for colour in colours
        reader=(;colour,kind)
        v=frontier_value(histograms[first(active)],reader)
        any(j->frontier_value(histograms[j],reader)!=v,active) && push!(fields,reader)
    end
    return fields
end

# All labels here are obligations for a root answer, never per-child
# annotations. Equal public reads requiring unequal obligations force a
# refinement of the summary; no credential or event ID is a read.
function frontier_separation(histograms,labels)
    active=eachindex(labels)
    reject(status)=(;status)
    isempty(active) && return reject("missing_obligation")
    length(active)==length(histograms)==length(labels) || error("Unaligned transport frontier")
    fields=NamedTuple[]
    first_alias=nothing
    for kind in ("presence","count")
        append!(fields,frontier_fields(histograms,active,kind))
        values=[Tuple(frontier_value(h,p) for p in fields) for h in histograms]
        seen=Dict{Tuple,Int}()
        alias=nothing
        for j in active
            prior=get!(seen,values[j],j)
            if labels[prior]!=labels[j]
                alias=(prior,j)
                break
            end
        end
        if !isnothing(alias)
            isnothing(first_alias) || return (;status="missing_observation",first_alias,alias)
            first_alias=alias
            continue
        end
        ports=[(;cost=1,inputs=()) for _ in fields]
        obligations=[(;summary=0,public_key=values[i],values=values[i],answer=labels[i]) for i in active]
        result=separate_readings(obligations,ports)
        result.status==:solved || return reject(string(result.status))
        selected=result.selected
        readers=fields[selected]
        groups=Dict{Tuple,Vector{Int}}()
        for i in active
            labels[i] || continue
            key=Tuple(values[i][k] for k in selected)
            push!(get!(Vector{Int},groups,key),i)
        end
        any(g->length(g)<2,Base.values(groups)) && return reject("sparse_guard")
        guards=[(;g=(k,),origins=groups[k]) for k in sort!(collect(keys(groups)))]
        return (;status="candidate",first_alias,fields,selected,readers,guards,result.witnesses)
    end
    return reject("missing_observation")
end

function repair_transport(task,old,value,d)
    decline(status)=(;status)
    active=Int[]
    labels=Bool[]
    pull=scatter=0
    k=1+old
    for i in eachindex(task.rows)
        r=transport_projection(task,value,d,i)
        pull+=r.pull[k]
        scatter+=r.scatter
        r.actual[k]==r.predicted[k]==0 && continue
        r.actual[k]==0 || r.actual[k]==r.matched[k]==r.predicted[k] || return decline("partial_disagreement")
        push!(active,i)
        push!(labels,r.actual[k]>0)
    end
    count(labels)>=2 && !all(labels) || return decline("insufficient_contrast")
    histograms=[frontier_context(task.rows[i].before,old,value,d,pull<=scatter) for i in active]
    proof=frontier_separation(histograms,labels)
    proof.status=="candidate" || return proof
    # Compact conflict indices refer to the informative rows; proof
    # origins, in contrast, always index the complete training set.
    guards=[(;g.g,origins=active[g.origins]) for g in proof.guards]
    return (;proof...,active,guards,origins=active[labels],cost=(;pull,scatter))
end

function transport_guard_index(p,counts)
    r=only(p.readers)
    haskey(r,:context) || return 1
    key=Tuple(frontier_value(counts,field) for field in r.context)
    return findfirst(g->only(g.g)==key,p.guards)
end

# A non-firing applicability test makes no claim. The next obligation
# can only come from the actual aligned receipt; do not relearn the
# same branch on a lack of eligible targets.
function missing_frontier_write(p,latest)
    i=isnothing(p.phase.index) ? length(latest.views) : p.phase.index+1
    1<=i<=length(latest.views) || error("Unobserved transport phase")
    edits=latest.views[i].from_before
    return any(j->edits[j+2]==p.old && edits[j+3]==p.value,1:4:length(edits))
end
