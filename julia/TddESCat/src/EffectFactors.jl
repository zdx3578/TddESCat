# A port is a finite, possibly disconnected collection of edits with the
# same pair of readings. It is not asserted to be an enduring object.
struct EffectPort
    prior::Int
    outcome::Int
    sites::Vector{Address}
end

struct EffectArrow
    source::Int
    target::Int
    shift::Address
    members::Vector{Address}   # absolute input support, including ties
end

struct EffectDiagram
    ports::Vector{EffectPort}
    arrows::Vector{EffectArrow}
    reads::Int
    deferred::Vector{Address}  # port pairs left for a larger search
end

function effect_ports(rows)
    grouped=Dict{Address,Vector{Address}}()
    seen=Set{Address}()
    for (x,y,a,b) in rows
        a!=b && (x,y) ∉ seen || throw(ArgumentError("overlapping or empty change"))
        push!(seen,(x,y))
        push!(get!(Vector{Address},grouped,(a,b)),(x,y))
    end
    ports=EffectPort[EffectPort(a,b,sort!(sites)) for ((a,b),sites) in grouped]
    sort!(ports;by=p->first(p.sites))
end

# Generate a finite read relation from prior labels to requested labels.
# The input role's own output is unconstrained. Thus a closed cycle, a
# fan-out, and a strict subregion can arise from precisely the same search.
function effect_diagram(rows;partial=true,work=1024)
    work>=0 || throw(ArgumentError("negative correspondence budget"))
    ports=effect_ports(rows)
    by_input=Dict{Int,Vector{Int}}()
    for (i,port) in pairs(ports)
        push!(get!(Vector{Int},by_input,port.prior),i)
    end
    arrows=EffectArrow[]
    deferred=Address[]
    reads=0
    remaining=work
    for (j,to) in pairs(ports)
        candidates=get(by_input,to.outcome,nothing)
        isnothing(candidates) && continue
        for i in candidates
            a,b=ports[i].sites,to.sites
            delta=first(b).-first(a)
            if length(a)==length(b)
                reads+=length(a)
                if all(x.+delta==y for (x,y) in zip(a,b))
                    push!(arrows,EffectArrow(i,j,delta,a))
                    continue
                end
            end
            partial || continue
            if length(a)>remaining÷length(b)
                push!(deferred,(i,j))
                continue
            end
            remaining-=length(a)*length(b)
            reads+=length(a)*length(b)
            # For a fixed input and output role retain every offset which
            # is maximal under inclusion of explained destination sites.
            groups=Dict{Address,Vector{Address}}()
            for p in a, q in b
                push!(get!(Vector{Address},groups,q.-p),p)
            end
            index=Dict{Address,Vector{Set{Address}}}()
            for shift in sort!(collect(keys(groups));by=d->(-length(groups[d]),d))
                members=groups[shift]
                domain=Set{Address}(p.+shift for p in members)
                larger=get(index,first(domain),nothing)
                !isnothing(larger) && any(other->length(other)>length(domain) &&
                    issubset(domain,other),larger) && continue
                if length(domain)>1
                    for q in domain
                        push!(get!(Vector{Set{Address}},index,q),domain)
                    end
                end
                push!(arrows,EffectArrow(i,j,shift,members))
            end
        end
    end
    EffectDiagram(ports,arrows,reads,deferred)
end

function effect_program(diagram,selection=eachindex(diagram.arrows))
    # One offset per jointly translated support. Shared parameters imply a
    # constraint, unlike simply dropping an absolute placement restriction.
    grouped=Dict{Address,Set{Address}}()
    for k in selection
        a=diagram.arrows[k]
        union!(get!(Set{Address},grouped,a.shift),a.members)
    end
    isempty(grouped) && return nothing
    shifts=sort!(collect(keys(grouped)))
    ports=ReadPort[ReadPort(:source_value,:colour,:projected),ReadPort(:active,:truth)]
    bindings=Dict{Symbol,ReadDatum}(:active=>ReadDatum(true,:before,"bound"))
    for (i,d) in pairs(shifts)
        members=Symbol(:members,i)
        step=Symbol(:step,i)
        push!(ports,ReadPort(members,:sites),ReadPort(step,:offset))
        bindings[members]=ReadDatum(grouped[d],:before,String(members))
        bindings[step]=ReadDatum(d,:before,String(step))
    end
    graph=ReadGraph(ports...)
    relations=[compose_read!(graph,:arrows,2i+1,2i+2) for i in eachindex(shifts)]
    root=foldl((a,b)->compose_read!(graph,:combine,a,b),relations)
    local_rule=LocalChange(:transport,2,root,1)
    program=ChangeProgram(graph,[[local_rule]],2)
    (;program,bindings,root,purpose=:reconstruction)
end

# A concrete binding can be expanded only on the *input* image. No
# stored result values enter the compiled effect.
function effect_expansion(instance,initial;bindings=instance.bindings)
    result=execute_changes(instance.program,initial,bindings;max_windows=1)
    result.status==:stopped || error("unbound transfer")
    claim=first(result.claims)
    isempty(claim.conflicts) || error("disagreeing member reads")
    sort(claim.changes)
end

function factor_edits(diagram,initial,rows;selection=eachindex(diagram.arrows))
    explained=Dict{Address,Edit}()
    for k in selection
        arrow=diagram.arrows[k]
        for p in arrow.members
            q=p.+arrow.shift
            src,dst=Int(initial[p[2]+1,p[1]+1]),Int(initial[q[2]+1,q[1]+1])
            src==diagram.ports[arrow.source].prior==diagram.ports[arrow.target].outcome &&
                dst==diagram.ports[arrow.target].prior || error("stale effect binding")
            row=(q...,dst,src)
            get!(explained,q,row)==row || error("different member values")
        end
    end
    common=sort!(collect(values(explained)))
    residual=Edit[e for e in rows if !haskey(explained,e[1:2])]
    sort!(vcat(common,residual))==sort(rows) || error("lossy effect factorization")
    (;common,residual)
end

# A closed subprogram is a path returning to the original port. For each
# arc take a shortest return. All alternative edges remain in the diagram.
function closed_factors(diagram)
    incoming=[Int[] for _ in diagram.ports]
    outgoing=[Int[] for _ in diagram.ports]
    for (k,a) in pairs(diagram.arrows)
        length(a.members)==length(diagram.ports[a.source].sites)==length(diagram.ports[a.target].sites) ||
            continue
        push!(incoming[a.target],k)
        push!(outgoing[a.source],k)
    end
    result=Vector{Int}[]
    seen=Set{Vector{Int}}()
    for origin in eachindex(incoming)
        isempty(outgoing[origin]) && continue
        back=zeros(Int,length(incoming))
        queue=[origin]
        for j in queue
            for k in incoming[j]
                p=diagram.arrows[k].source
                p==origin || back[p]!=0 || begin
                    back[p]=k
                    push!(queue,p)
                end
            end
        end
        for k in outgoing[origin]
            j=diagram.arrows[k].target
            back[j]>0 || continue
            path=[k]
            while j!=origin
                push!(path,back[j])
                j=diagram.arrows[back[j]].target
            end
            signature=sort(path)
            signature in seen && continue
            push!(seen,signature)
            push!(result,path)
        end
    end
    result
end

# Use current readings, never recovered historical colours, for a newly
# supplied concrete binding. The domain is intentionally partial.
function rebind_effect(program,links,source)
    !isempty(source) && !isempty(links) || throw(ArgumentError("missing rebind evidence"))
    d=Dict{Symbol,ReadDatum}(:active=>ReadDatum(true,:before,source))
    for (i,(sites,delta)) in enumerate(links)
        !isempty(sites) && allunique(sites) && delta isa Address || throw(ArgumentError("invalid transfer ports"))
        d[Symbol(:members,i)]=ReadDatum(Set{Address}(sites),:before,source)
        d[Symbol(:step,i)]=ReadDatum(delta,:before,source)
    end
    Set(keys(d))==Set(p.name for p in program.graph.ports if p.phase==:before) ||
        throw(ArgumentError("incomplete binding"))
    (;program,bindings=d,purpose=:prediction)
end
