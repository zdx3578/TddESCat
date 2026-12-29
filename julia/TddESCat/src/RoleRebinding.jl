# An isolated observation can challenge the prediction of continued
# ambiguity at another site. This translates a *visible* destination. It
# never asserts identity or issues a second command.
function relative_role(cells)
    x,y,_=first(cells)
    return [(u-x,v-y,ink) for (u,v,ink) in cells]
end

function role_offset(spec,i)
    i==0 && return nothing
    source=first(spec.attribute["origins"])
    target=spec.attribute["targets"][i]
    relative_role(source)==relative_role(target) || error("Unrelated destination template")
    return (first(target)[1]-first(source)[1],first(target)[2]-first(source)[2])
end

function role_rebinding(index,space,p;cutoff=typemax(Int))
    probe=first(p.spec.attribute["origins"])
    template=relative_role(probe)
    proofs=NamedTuple[]
    events=Set{String}()
    groups=Set{String}()
    for key in get(index.watches,(:interest,space,1,p.action["id"]),())
        key in index.invalid && continue
        origin=index.owners[key].origin
        origin.action==p.action && length(origin.facts)>1 || continue
        for id in origin.facts
            id in index.invalid && continue
            row=index.owners[id].origin.fact
            hasproperty(row,:role_sources) && row.sequence<cutoff && row.scope!=p.scope &&
                row.readings==p.current && isdisjoint(row.role_sources,index.invalid) || continue
            shape=first(row.spec.attribute["origins"])
            shape!=probe && relative_role(shape)==template || continue
            parents=[index.owners[s].origin.fact for s in row.role_sources]
            !isempty(parents) && all(r->r.scope==row.scope && r.sequence<row.sequence,parents) ||
                error("Role transfer has no original measurement")
            outside=!isnothing(row.group) && all(r->!isnothing(r.group) && r.group!=row.group,parents)
            for r in (row,parents...)
                push!(events,r.event)
                isnothing(r.group) || push!(groups,r.group)
            end
            push!(proofs,(;id,parents=row.role_sources,outside,offset=role_offset(row.spec,row.answer)))
        end
    end
    isempty(proofs) && return nothing
    sort!(proofs;by=r->r.id)
    # A same-group conflict still blocks use. Same-group agreement cannot
    # supply the independent source required to start the experiment.
    shifts=unique([r.offset for r in proofs])
    offset=length(shifts)==1 ? only(shifts) : nothing
    hits=isnothing(offset) ? Int[] : [i for i in eachindex(p.spec.attribute["targets"])
        if role_offset(p.spec,i)==offset]
    status=isnothing(offset) ? "conflict" : !any(r->r.outside,proofs) ? "dependent" :
        length(hits)!=1 ? "unbound" : "forecast"
    expected=status=="forecast" ? only(hits) : nothing
    return (;proofs,offset,status,expected,events=sort!(collect(events)),groups=sort!(collect(groups)))
end

function role_readout(plan,answer,group,outside)
    status=isnothing(plan.expected) ? "abstained" : isnothing(answer) ? "unknown" :
        plan.expected==answer ? "supported" : "refuted"
    independent=status in ("supported","refuted") && outside && !isnothing(group) && group ∉ plan.groups
    return (;source=response_digest(plan),plan.expected,status,independent)
end

function role_observation(probe,reading,group)
    hasproperty(probe,:role_rebinding) || return reading
    plan=probe.role_rebinding
    result=merge(reading,(role_sources=probe.facts,))
    isnothing(plan) && return result
    return merge(result,(role_rebinding=role_readout(plan,reading.answer,group,reading.outside),))
end

function check_role_permissions(index,contracts)
    for c in contracts
        probe=get(c,:observation_probe,nothing)
        hasproperty(probe,:role_rebinding) || continue
        isdisjoint(probe.facts,index.invalid) || error("Withdrawn role observation")
        plan=probe.role_rebinding
        isnothing(plan) && continue
        for proof in plan.proofs
            proof.id ∉ index.invalid && isdisjoint(proof.parents,index.invalid) &&
                haskey(index.owners,proof.id) && index.owners[proof.id].origin.fact.role_sources==proof.parents ||
                error("Role forecast lost its source before dispatch")
        end
    end
end

function verify_role_record!(index,before,event,readers,data,group;services=Dict())
    space="observation/"*response_digest(observation_domain(before))
    for row in data["answers"]
        p=isnothing(row["question"]) && get(row,"mode",nothing)=="repeat" ? get(services,row["scope"],nothing) :
            get(readers,row["question"],nothing)
        if isnothing(p) || p["spec"]["kind"]!="role_destination"
            !haskey(row,"role_sources") && !haskey(row,"role_rebinding") &&
                (isnothing(p) || !haskey(p,"role_rebinding")) || error("Foreign role projection")
            continue
        end
        spec=p["spec"]
        query=(;action=p["action"],scope=p["scope"],current=Tuple(p["current"]),
            spec=(attribute=spec["attribute"],))
        plan=role_rebinding(index,space,query;cutoff=event["sequence"])
        outside=!isnothing(group) && all(!isnothing,p["groups"]) && group ∉ p["groups"]
        row["scope"]==p["scope"] && row["spec"]==spec && row["groups"]==p["groups"] &&
            row["outside"]===outside && row["role_sources"]==p["facts"] &&
            response_digest(plan)==response_digest(p["role_rebinding"]) ||
            error("Changed role projection or independent evidence")
        if isnothing(plan)
            haskey(row,"role_rebinding") && error("Unexpected role result")
        else
            response_digest(role_readout(plan,row["answer"],group,outside))==response_digest(row["role_rebinding"]) ||
                error("Changed role projection result")
        end
    end
end
