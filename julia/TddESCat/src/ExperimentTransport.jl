# A command projection is an experiment in its own right. It never
# supplies an "exact" row to an existing whole-command permission.
const TRANSPORT="experiment-search/transport/"
transport_key(problem,role,signal)=TRANSPORT*T.semantic_hash((problem,role,signal))

function command_roles(frame,c)
    point=T.grid_to_screen((0,0),1,c[2:3],1)
    first(c)==6 && !isnothing(point) && point.point==c[2:3] || return nothing
    x,y=point.point
    checkbounds(Bool,frame,y+1,x+1) || return nothing
    view=T.click_binding_view(T.frame_regions(frame))
    root=view.regions.owner[y+1,x+1]
    index=Dict(r=>i for (i,r) in pairs(view.roots))
    adjacent=[Int[] for _ in view.roots]
    for (i,parents) in pairs(view.alternatives), r in parents
        j=index[r]
        push!(adjacent[i],j)
        push!(adjacent[j],i)
    end
    # Least equivalence containing the observed incidence. No distance,
    # common bounding box or implicit choice among alternative parents.
    block=BitSet([root])
    frontier=[root]
    while !isempty(frontier)
        for i in adjacent[pop!(frontier)]
            i in block && continue
            push!(block,i)
            push!(frontier,i)
        end
    end
    width=size(frame,2)
    project(set)=T.semantic_hash(sort!([(D.site(width,a,b),Int(v)) for i in set
                                        for (a,b,v) in view.regions.groups[i]]))
    owner=project((root,))
    (owner,length(block)==1 ? owner : project(block))
end

# Re-solve the two relations after deleting each confirmation group.
# In particular a conflicting alternative may then become a function.
function transport_deletions(probes,origins)
    map(unique(origins)) do origin
        rows=findall(!=(origin),origins)
        values=Int[]
        for probe in probes
            table=Dict{Int,Int}()
            col=only(probe.columns)
            fits=all(i->get!(table,col[i],probe.answers[i])==probe.answers[i],rows)
            y=get(table,only(probe.query),nothing)
            fits && !isnothing(y) && push!(values,y)
        end
        (;origin,values=sort!(unique!(values)))
    end
end

function transport_proof!(cache,budget,d,c,q,p)
    indices=[q.indices;0]
    n=length(indices)
    cost=length(d.frame)*count(i->!haskey(cache,i),indices)+2*n*(1+length(unique(p.origins)))
    cost>budget[] && return (;path="incomplete",spent=0)
    budget[]-=cost
    history=map(indices) do i
        get!(cache,i) do
            iszero(i) ? command_roles(d.frame,c) :
                command_roles(d.samples[i].frame,d.samples[i].command)
        end
    end
    any(isnothing,history) && return (;path="unread",spent=cost)
    probes=map(1:2) do j
        labels=Dict{String,Int}()
        ids=Int[get!(labels,h[j],length(labels)+1) for h in history]
        (;columns=[ids[1:end-1]],q.answers,query=[last(ids)])
    end
    replies=Native.structure_factors!(Native.CHANNEL[],probes)
    alternatives=map(1:2) do j
        # Permission is deliberately absent from the ordinary exact fibre.
        proof=proved_factor(probes,replies,j,Int[])
        (;role=j==1 ? "owner" : "closure",signal=last(history)[j],proof)
    end
    deletions=transport_deletions(probes,p.origins)
    (;path="checked",spent=cost,alternatives,deletions)
end

function transport_row!(state,pool,c,q,p,spec,application,basis,mode)
    (first(c)!=6 || mode=="no_opportunity" || !isempty(spec.exact) ||
        !isnothing(application.use)) && return nothing
    (any(isnothing,p.origins) || (!isnothing(basis) && basis.status!="reconstructed")) &&
        return (;path="unassigned",spent=0)
    (;d,book,invalid)=pool
    commands=[d.samples[i].command for i in q.indices]
    all(x->first(x)==6 && x!=c,commands) || error("Changed role domain")
    # Rows sharing a historical question use the same mathematical
    # result, yet permissions remain specific to the full member set.
    shared=haskey(state.proofs,p.index)
    model=get!(state.proofs,p.index) do
        transport_proof!(state.frames,state.remaining,d,c,q,p)
    end
    spent=shared ? 0 : model.spent
    model.path=="checked" || return (;model.path,spent)
    values=sort!(unique(Int[x.proof.value for x in model.alternatives if x.proof.status=="defined"]))
    value=length(values)==1 ? only(values) : nothing
    routes=NamedTuple[]
    invalidated=false
    for (j,t) in pairs(model.alternatives)
        key=transport_key(p.problem,t.role,t.signal)
        old=mode=="no_retention" ? nothing : get(book.stats,key,nothing)
        other=model.alternatives[3-j].proof
        without=other.status=="defined" ? other.value : nothing
        usable=false
        if !isnothing(old) && old.authorized
            i=findfirst(==(old.event),p.sources)
            n=old.checked
            !isnothing(i) && i>n && commands[i]==old.command && i in t.proof.support &&
                p.origins[i]==old.group && old.support==T.semantic_hash((p.sources[1:n],q.answers[1:n])) &&
                q.answers[i]==old.value && old.role==t.role && old.signal==t.signal ||
                error("Detached role confirmation")
            invalidated|=old.binding in invalid || old.event in invalid
            # Execute the saved one-key action, then check commutation
            # with the newly reconstructed map on every observed row.
            read=T.finite_table([old.signal],[old.value])
            usable=t.proof.status=="defined" && read(t.signal)==t.proof.value
        end
        push!(routes,(;t...,without,previous=application_stamp(old),
            ancestor=isnothing(old) || !old.authorized ? nothing : old.binding,usable))
    end
    path=invalidated ? "withdrawn" : isempty(values) ? "unsupported" :
        isnothing(value) ? "split" : any(x->x.usable,routes) ? "reuse" : "trial"
    (;path,spent,commands,routes,values,value,model.deletions,control=false)
end

function transport_state()
    (;frames=Dict{Int,Union{Nothing,Tuple{String,String}}}(),proofs=Dict{Int,NamedTuple}(),
        remaining=Ref(COMMAND_BUDGET))
end

function measure_transport(t,actual,separation,mode)
    (isnothing(t) || !hasproperty(t,:routes)) && return nothing
    misses=isempty(actual) || isnothing(t.value) ? nothing : count(!=(t.value),actual)
    status=t.path=="withdrawn" ? "withdrawn" : isnothing(t.value) ? "unanswered" :
        isnothing(misses) || separation!="separate" || mode=="shadow" ? "unknown" :
        iszero(misses) ? "supported" : "refuted"
    (;status,separation,misses)
end

function permitted_transport(p,r,eligible,book,mode,invalid)
    result=r.transport
    isnothing(result) && return nothing
    for t in p.transport.routes
        key=transport_key(p.problem,t.role,t.signal)
        old=mode=="no_retention" ? nothing : get(book.stats,key,nothing)
        eligible &= t.previous==application_stamp(old) &&
            (isnothing(old) || (old.event ∉ invalid && old.binding ∉ invalid))
    end
    eligible ? result : merge(result,(;status="withdrawn"))
end

function retain_transport!(updates,book,p,r,request,event,c)
    m=r.transport
    (isnothing(m) || m.status=="withdrawn") && return
    for t in p.transport.routes
        key=transport_key(p.problem,t.role,t.signal)
        old=get(book.stats,key,nothing)
        application_stamp(old)==t.previous || error("Expired role receipt")
        if !isnothing(old) && old.authorized
            # The original test remains the sole authority. Overlapping
            # feedback can refute it, but cannot validate a new action.
            if !t.usable || any(!=(old.value),r.actual)
                push!(updates,key=>(;event,p.binding,authorized=false,retired=old.binding))
            end
        elseif m.status=="supported" && t.proof.status=="defined"
            # Do not install a second right for an observational alias.
            t.role=="closure" && !isnothing(t.without) &&
                t.proof.support==first(p.transport.routes).proof.support && continue
            item=(;event,p.binding,authorized=true,command=c,group=r.group,t.role,t.signal,t.proof.value,
                checked=length(p.sources),support=T.semantic_hash((p.sources,request.answers)))
            push!(updates,key=>item)
        end
    end
end
