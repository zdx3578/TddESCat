# Enumerate only subsets left open by a witnessed failure. Any *other*
# minimal failure in a cell must omit a member of the core just found.
# A solved cell discharges all its subsets. An interrupted reduction gives
# only a lower bound, never a certificate of separation.
function policy_core_family(inspect,states;limit=128,retain=false,identity=nothing,resume=nothing,partition=false)
    limit isa Int && limit>0 || throw(ArgumentError("Invalid conflict search allowance"))
    root=sort!(collect(states))
    pending=[root]
    required=partition ? [empty(root)] : nothing
    seen=Set{Tuple}()
    cache=Dict{Tuple,Symbol}()
    cores=Vector{typeof(root)}()
    slices=0
    if !isnothing(resume)
        body=resume["body"]
        retain && !isnothing(identity) && body["identity"]==identity && body["root"]==root &&
            body["limit"]==limit && resume["seal"]==semantic_hash(body) ||
            error("Changed conflict search or continuation")
        group(x)=convert(typeof(root),copy(x))
        pending=typeof(root)[group(c) for c in body["pending"]]
        body["partition"]===partition || error("Conflict search changed its ordering")
        if partition
            required=typeof(root)[group(c) for c in body["required"]]
            length(required)==length(pending) || error("Lost a partition of the conflict search")
        end
        union!(seen,Tuple.(body["seen"]))
        for (cell,result) in body["cache"]
            result in ("conflict","solved") || error("Unsettled conflict search result")
            cache[Tuple(cell)]=Symbol(result)
        end
        append!(cores,group(c) for c in body["cores"])
        slices=body["slices"]
    end
    queries=length(cache)
    visits=length(seen)
    function answer(status)
        result=(;status,cores,examined=length(cache))
        retain || return result
        cursor=if status==:work_limit
            # The top pending cell may be partway through minimization.
            # Replaying its cached deletions consumes no new model reads.
            state=(;identity,root,limit,slices=slices+1,pending,partition,required,seen=sort!(collect(seen)),
                cache=[(k,string(cache[k])) for k in sort!(collect(keys(cache)))],cores)
            body=parse_json(JSON.json(state))
            Dict{String,Any}("body"=>body,"seal"=>semantic_hash(body))
        end
        return merge(result,(;slices=slices+1,cursor))
    end
    function verdict(cell)
        key=Tuple(cell)
        haskey(cache,key) && return cache[key]
        length(cache)-queries>=limit && return :work_limit
        status=inspect(cell)
        (!retain || status in (:conflict,:solved)) && (cache[key]=status)
        return status
    end
    while !isempty(pending)
        cell=last(pending)
        if isempty(cell) || Tuple(cell) in seen
            partition && pop!(required)
            pop!(pending)
            continue
        end
        length(seen)-visits>=limit && return answer(:work_limit)
        j=findfirst(c->issubset(c,cell),cores)
        if isnothing(j)
            # A conflict of a mandatory source and one remaining member
            # discharges the costly deletion of every other member at once.
            # Failure of this test says nothing about larger obstructions.
            core=cell
            if partition && length(cell)>2
                fixed=last(required)
                trial=sort!(first([fixed;filter(s->s ∉ fixed,cell)],2))
                tested=verdict(trial)
                tested in (:conflict,:solved) || return answer(tested)
                tested==:conflict && (core=trial)
            end
            status=verdict(core)
            if status==:solved
                partition && pop!(required)
                push!(seen,Tuple(pop!(pending)))
                continue
            end
            status==:conflict || return answer(status)
            for s in core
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
        push!(seen,Tuple(pop!(pending)))
        # Every other minimal conflict has a first missing member of
        # this core. Insist on all earlier members in each later branch.
        # The sibling subproblems then have disjoint candidate families.
        fixed=partition ? pop!(required) : nothing
        for s in core
            if partition
                s in fixed && continue
                any(c->issubset(c,fixed),cores) && break
                push!(required,copy(fixed))
                push!(fixed,s)
            end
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
