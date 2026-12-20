# Enumerate only subsets left open by a witnessed failure. Any *other*
# minimal failure in a cell must omit a member of the core just found.
# A solved cell discharges all its subsets. An interrupted reduction gives
# only a lower bound, never a certificate of separation.
function policy_core_family(inspect,states;limit=128)
    root=sort!(collect(states))
    pending=[root]
    seen=Set{Tuple}()
    cache=Dict{Tuple,Symbol}()
    cores=Vector{typeof(root)}()
    answer(status)=(;status,cores,examined=length(cache))
    function verdict(cell)
        key=Tuple(cell)
        haskey(cache,key) && return cache[key]
        length(cache)>=limit && return :work_limit
        return cache[key]=inspect(cell)
    end
    while !isempty(pending)
        cell=pop!(pending)
        isempty(cell) && continue
        Tuple(cell) in seen && continue
        length(seen)>=limit && return answer(:work_limit)
        push!(seen,Tuple(cell))
        j=findfirst(c->issubset(c,cell),cores)
        if isnothing(j)
            status=verdict(cell)
            status==:solved && continue
            status==:conflict || return answer(status)
            core=cell
            for s in cell
                length(core)==1 && break
                subset=filter(!=(s),core)
                status=verdict(subset)
                status==:solved && continue
                status==:conflict || return answer(status)
                core=subset
            end
            # A deletion proved solvable on a superset is also solvable
            # on the final deletion. A singleton is a missing operation.
            push!(cores,core)
        else
            core=cores[j]
        end
        for s in core
            push!(pending,filter(!=(s),cell))
        end
    end
    return answer(:closed)
end

function policy_core_reader(model,goal)
    answers=Dict{Tuple,Symbol}()
    families=Dict{Tuple,NamedTuple}()
    function inspect(cell)
        return get!(answers,Tuple(cell)) do
            proof=solve_policy(model,Set(cell),goal;abstract=false,root_frontier=true,max_work=4096)
            haskey(proof.nodes,1) ? :solved : proof.interrupted ? :work_limit : proof.missing ? :open : :conflict
        end
    end
    return states->get!(families,Tuple(sort!(collect(states)))) do
        policy_core_family(inspect,states)
    end
end

# A successor conflict is additional if the *entire* set of sources
# producing it admitted a common policy. Count by successor state sets.
# Record an unread reply as the union of all possible successor cells.
function successor_conflicts(model,roots,action,branches,read)
    old=read(roots)
    sources=Dict{eltype(roots),Set{eltype(roots)}}()
    for state in roots, target in transition_view(model,state,action).states
        push!(get!(Set{eltype(roots)},sources,target),state)
    end
    function recheck(next)
        family=read(next)
        rows=map(family.cores) do core
            parents=sort!(collect(reduce(union,(sources[state] for state in core))))
            inherited=findall(c->issubset(c,parents),old.cores)
            added=!isempty(inherited) ? false : old.status==:closed ? true : nothing
            (;core,parents,inherited,added)
        end
        return (;family.status,family.examined,rows)
    end
    visible=[(;b.label,recheck(b.successors)...) for b in branches]
    unread=recheck(keys(sources))
    allcells=[visible;unread]
    open=old.status!=:closed || any(b->b.status!=:closed,allcells)
    added=maximum(b->count(r->r.added===true,b.rows),allcells)
    remaining=maximum(b->length(b.rows),allcells)
    lost=any(b->any(r->length(r.core)==1,b.rows),allcells)
    return (;version=1,old,visible,unread,open,added,remaining,lost)
end

# Only a minimal *pair* certifies a binary disagreement. Keep larger
# obstructions in the existing successor calculation. An unread receipt
# leaves the entire original cohort possible.
function control_pair_separation(old,roots,branches)
    n=length(roots)
    n>0 && allunique(roots) || error("Missing control cohort")
    largest=maximum(b->length(b.survivors),branches)
    0<largest<=n || error("Invalid control branch")
    pairs=filter(c->length(c)==2,old.cores)
    retained=[findall(c->issubset(c,b.survivors),pairs) for b in branches]
    closed=old.status==:closed
    upper=closed ? length(pairs) : binomial(n,2)
    return (;closed,pairs,retained,upper,unread=upper,guaranteed=0,
        conditional=closed ? length(pairs)-maximum(length,retained) : nothing,
        bits_log2=[n,n],readable_bits_log2=[n,largest])
end

function policy_front_order(row)
    cost=row.conflicts
    gain=something(row.separation.conditional,0)
    return (!row.ordinary,first(row.worst),cost.open,cost.added,cost.remaining,
        row.worst[2],-gain,last(row.separation.readable_bits_log2),row.worst[3],repr(row.action))
end
