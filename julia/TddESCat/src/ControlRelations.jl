# Positive successor IDs are continuing states. Distinguish joint
# completion (0), observed loss (-1) and an unknown transition (-2).
# A cycle cut off from completion must not keep itself "reachable".
struct Continuations
    rows::Vector{Vector{Int}}
    incoming::Vector{Set{Tuple{Int,Int}}}
    distances::Vector{Int}
    tight::Vector{BitSet}
end

function distance_at(graph,i)
    i>0 ? graph.distances[i] : i==0 ? 0 : -1
end

function repair!(g,queue)
    changed=BitSet()
    examined=0
    for i in queue
        examined+=1
        best=-1
        tight=BitSet()
        for (k,j) in pairs(g.rows[i])
            d=distance_at(g,j)
            d<0 && continue
            if best<0 || d+1<best
                best=d+1
                empty!(tight)
            end
            d+1==best && push!(tight,k)
        end
        old=g.distances[i]
        old==best && g.tight[i]==tight && continue
        push!(changed,i)
        g.tight[i]=tight
        g.distances[i]=best
        if old!=best
            for (p,_) in g.incoming[i]
                push!(queue,p)
            end
        end
    end
    (;examined,changed)
end

function continuations(rows)
    n=length(rows)
    g=Continuations(deepcopy(rows),[Set{Tuple{Int,Int}}() for _ in rows],
        fill(-1,n),[BitSet() for _ in rows])
    for (i,row) in pairs(rows),(k,j) in pairs(row)
        -2<=j<=n || throw(ArgumentError("invalid successor"))
        j>0 && push!(g.incoming[j],(i,k))
    end
    repair!(g,findall(row->0 in row,rows))
    g
end

# Invalidate only dependent shortest paths. A surviving equal edge keeps
# its distance. Then seed improvements at the changed transition and
# at the boundary of the affected subset, including a lowered cost.
function replace_edge!(g,i,k,j)
    -2<=j<=length(g.rows) || throw(ArgumentError("invalid successor"))
    prior=g.rows[i][k]
    prior==j && return (;examined=0,invalidated=Int[],changed=BitSet())
    prior>0 && delete!(g.incoming[prior],(i,k))
    g.rows[i][k]=j
    j>0 && push!(g.incoming[j],(i,k))
    invalidated=Int[]
    changed=BitSet([i])
    function remove(p,key)
        key in g.tight[p] || return
        delete!(g.tight[p],key)
        push!(changed,p)
        isempty(g.tight[p]) && push!(invalidated,p)
    end
    remove(i,k)
    for u in invalidated
        g.distances[u]=-1
        for (p,key) in g.incoming[u]
            remove(p,key)
        end
    end
    result=repair!(g,isempty(invalidated) ? [i] : copy(invalidated))
    (;result.examined,invalidated,changed=union!(changed,result.changed))
end

function uncertain_sources(g)
    queue=findall(row->-2 in row,g.rows)
    pending=BitSet(queue)
    for i in queue
        for (p,_) in g.incoming[i]
            p in pending && continue
            push!(pending,p)
            push!(queue,p)
        end
    end
    pending
end

# Refine only affected, non-singleton fibres. The immediate read keeps
# completion, loss, unknown and continuation distinct at each menu index.
# A block with identical immediate reads can still have different futures.
function continuation_projection!(owners,proof,groups,affected,labels,signatures,reads)
    N=NativeActionCategory
    selected=Int[]
    for id in affected
        length(groups[id])>1 && append!(selected,groups[id])
    end
    isempty(selected) && return
    q=N.projection(N.labels(labels[selected]),N.labels(reads[selected]),N.labels(signatures[selected]))
    for (k,i) in pairs(selected)
        owners[i]=selected[q.representative[k]]
    end
    push!(proof,(;members=length(selected),q.blocks,q.classes,q.common,q.conflicts))
end

# Refine the effect of each concrete action jointly. The work queue
# contains only predecessors of a class that split in the last round.
function continuation_classes(g)
    n=length(g.rows)
    labels=ones(Int,n)
    rounds=isempty(labels) ? Int[] : [1]
    work=BitSet(1:n)
    groups=isempty(labels) ? BitSet[] : [copy(work)]
    signatures=Vector{Tuple}(undef,n)
    native=!isnothing(NativeActionCategory.CHANNEL[])
    proof=NamedTuple[]
    owners=Vector{Int}(undef,n)
    reads=native ? Tuple[Tuple(min(j,1) for j in row) for row in g.rows] : Tuple[]
    examined=0
    while !isempty(work)
        affected=BitSet()
        for i in work
            examined+=1
            signatures[i]=Tuple(j>0 ? labels[j] : j for j in g.rows[i])
            push!(affected,labels[i])
        end
        empty!(work)
        divided=false
        native && continuation_projection!(owners,proof,groups,affected,labels,signatures,reads)
        for id in affected
            length(groups[id])>1 || continue
            by_signature=native ? Dict{Int,BitSet}() : Dict{Tuple,BitSet}()
            for i in groups[id]
                owner=native ? owners[i] : signatures[i]
                push!(get!(BitSet,by_signature,owner),i)
            end
            length(by_signature)==1 && continue
            divided=true
            parts=sort!(collect(values(by_signature));by=x->(-length(x),first(x)))
            groups[id]=first(parts)
            for part in @view parts[2:end]
                push!(groups,part)
                for i in part
                    labels[i]=length(groups)
                    for (p,_) in g.incoming[i]
                        push!(work,p)
                    end
                end
            end
        end
        divided && push!(rounds,length(groups))
    end
    # Representatives are interchangeable only for this ordered menu.
    # Check every member once at the fixed point.
    quotient=[[j>0 ? labels[j] : j for j in g.rows[first(group)]] for group in groups]
    for (i,row) in pairs(g.rows)
        length(row)==length(quotient[labels[i]]) &&
            all((j>0 ? labels[j] : j)==quotient[labels[i]][k] for (k,j) in pairs(row)) ||
            error("noncommuting continuation quotient")
    end
    (;labels,rounds,examined,quotient,native_partition=native ? proof : nothing)
end

const HoldReads=(:fixed,:other,:covered,:changed)

function attribute_posts(attributes)
    [BitSet(findall(x->!isnothing(x) && getproperty(x,a),attributes)) for a in HoldReads]
end

# Closure and all inclusion-minimal generators on known instances.
# A deletion witness is a row admitted by dropping just this property.
function hold_concepts(graph,attributes,posts=attribute_posts(attributes))
    pending=uncertain_sources(graph)
    positive=BitSet()
    known=BitSet()
    examples=0
    for (i,row) in pairs(graph.rows),k in eachindex(row)
        examples+=1
        (i in pending || isnothing(attributes[examples])) && continue
        push!(known,examples)
        k in graph.tight[i] && push!(positive,examples)
    end
    examples==length(attributes) || error("different domains of attributes and transitions")
    raw_support=length.(posts)
    support=length(known)==examples ? copy(raw_support) : [count(in(known),p) for p in posts]
    coverage=(;examples,positive=length(positive),known=length(known),unknown=examples-length(known),
        support,raw_support)
    if isempty(positive)
        return (;status=:no_positive,coverage...,generators=NamedTuple[])
    end
    closure=findall(p->issubset(positive,p),posts)
    function extent(ids)
        result=copy(known)
        for f in ids
            intersect!(result,posts[f])
        end
        result
    end
    common=extent(closure)
    extras=setdiff(common,positive)
    generators=NamedTuple[]
    if isempty(extras)
        function minimize(ids,start)
            removed=false
            for i in eachindex(ids)
                smaller=copy(ids)
                deleteat!(smaller,i)
                extent(smaller)==positive || continue
                removed=true
                i>=start && minimize(smaller,i)
            end
            removed && return
            witnesses=[first(setdiff(extent(filter(!=(f),ids)),positive)) for f in ids]
            push!(generators,(;reads=[HoldReads[f] for f in ids],witnesses))
        end
        minimize(closure,1)
    end
    closest=if !isempty(extras)
        # Four binary readings give few distinct signatures. Compare
        # representatives of distinct signatures, never row pairs.
        function representatives(indices)
            out=Dict{Int,Int}()
            for i in indices
                mask=sum(1<<(k-1) for k in eachindex(posts) if i in posts;init=0)
                get!(out,mask,i)
            end
            out
        end
        pos,neg=representatives(positive),representatives(extras)
        minimum((;distance=count_ones(x⊻y),positive=i,negative=j) for (x,i) in pos for (y,j) in neg)
    end
    (;status=isempty(extras) ? :closed : :conflict,coverage...,
        closure=[HoldReads[f] for f in closure],extraneous=length(extras),closest,generators)
end

# Fix all but one of the required sites. Only the free member ranges
# over the remaining domain. This is linear in the number of positions.
function almost_complete(q,n)
    states=Vector{Int}[]
    labels=Vector{Int}[]
    ids=Dict{Vector{Int},Int}()
    occupied=BitSet(q.targets)
    for i in eachindex(q.targets),site in 1:n
        site in occupied && continue
        state=copy(q.targets)
        state[i]=site
        state=canonical(q,state)
        haskey(ids,state) && continue
        push!(states,state)
        push!(labels,filter(!=(i),collect(eachindex(q.targets))))
        ids[state]=length(states)
    end
    (;states,labels,ids)
end

function held_transition(domain,tests,q,i,move)
    s=domain.states[i]
    held=domain.labels[i]
    next=canonical(q,move[s])
    covered=all(j->covers(next,tests[j]),held)
    fixed=all(j->move[tests[j].site]==tests[j].site,held)
    free=only(setdiff(s,q.targets))
    other=move[free]!=free
    target=!covered ? -1 : next==q.targets ? 0 : domain.ids[next]
    (;target,attributes=(;fixed,other,covered,changed=s!=next,exchange=covered && !fixed))
end

function hold_summary(cache)
    (;graph,attributes,posts)=cache
    concepts=hold_concepts(graph,attributes,posts)
    partition=continuation_classes(graph)
    (;concepts,partition,domain=length(graph.rows),reachable=count(>=(0),graph.distances),
        reach_classes=length(unique(graph.distances.>=0)),distance_classes=length(unique(graph.distances)),
        exchanges=count(a->a.exchange,attributes),scope=:bound_model)
end

function hold_view!(history,model,q;limit=SLOT_SEARCH_LIMIT)
    w=length(q.start)
    w>1 || return nothing
    n=length(model.sites)
    m=length(model.maps)
    work=(n-w)*w*m
    0<work<=div(limit,w) || return nothing
    signature=(;model.sites,model.members,q.targets,sizes=role_sizes(q),
        bindings=getproperty.(model.rules,:command))
    prior=history.holding
    maps=getproperty.(model.maps,:move)
    tests=role_targets(q)
    changed=examined=removed=0
    if isnothing(prior) || prior.signature!=signature
        domain=almost_complete(q,n)
        rows=Vector{Int}[]
        attributes=NamedTuple[]
        for i in eachindex(domain.states)
            row=Int[]
            for move in maps
                link=held_transition(domain,tests,q,i,move)
                push!(row,link.target)
                push!(attributes,link.attributes)
            end
            push!(rows,row)
        end
        posts=attribute_posts(attributes)
        graph=continuations(rows)
        cache=(;domain,graph,attributes,posts,signature,maps)
        history.holding=merge(cache,(;summary=hold_summary(cache)))
        return (;cache=history.holding,update=(;mode=:new,changed=work,examined=work,removed))
    end
    (;domain,graph,attributes,posts)=prior
    mode=:reused
    for (k,move) in pairs(maps)
        old=prior.maps[k]
        old==move && continue
        mode=:refined
        for (i,state) in pairs(domain.states)
            all(p->old[p]==move[p],state) && continue
            changed+=1
            link=held_transition(domain,tests,q,i,move)
            edit=replace_edge!(graph,i,k,link.target)
            examined+=edit.examined
            removed+=length(edit.invalidated)
            id=(i-1)*m+k
            attributes[id]=link.attributes
            for (a,field) in pairs(HoldReads)
                if getproperty(link.attributes,field)
                    push!(posts[a],id)
                else
                    delete!(posts[a],id)
                end
            end
        end
    end
    if mode==:refined || (!isnothing(NativeActionCategory.CHANNEL[]) &&
            isnothing(get(prior.summary.partition,:native_partition,nothing)))
        history.holding=merge(prior,(;maps,summary=hold_summary(prior)))
    end
    (;cache=history.holding,update=(;mode,changed,examined,removed))
end

# Verify that the same word can finish in the continuation quotient.
# If there is no exact generator, use the full preimage, never an
# approximate concept or a label inferred from a future receipt.
function hold_policy(view,question,trace,path)
    isnothing(view) && return nothing
    (;summary,graph,domain,attributes)=view.cache
    (;concepts,partition)=summary
    n=length(first(graph.rows))
    origin=get(domain.ids,question.start,0)
    origin_keys=origin==0 ? Int[] : collect(graph.tight[origin])
    index=0
    history=NamedTuple[]
    for (step,key) in pairs(path)
        before=step==1 ? question.start : trace[step-1]
        id=get(domain.ids,before,0)
        id==0 && continue
        result=graph.rows[id][key]
        after=result<0 ? -1 : trace[step]==question.targets ? 0 : domain.ids[trace[step]]
        after==result || error("inconsistent continuation binding")
        cls=partition.labels[id]
        predicted=partition.quotient[cls][key]
        expected=after<=0 ? after : partition.labels[after]
        predicted==expected || error("lost an ordered successor")
        a=attributes[(id-1)*n+key]
        policy=key in graph.tight[id]
        if concepts.status==:closed
            for gen in concepts.generators
                all(k->getproperty(a,k),gen.reads)==policy || error("concept and shortest continuation differ")
            end
        end
        if result<0
            index=0
        elseif iszero(index)
            index=step
        end
        push!(history,(;step,cls,key,attributes=a,policy,after=predicted,remaining=graph.distances[id]))
    end
    if !iszero(index)
        last(history).after==0 && all(x->x.step<index || x.policy,history) ||
            error("shortest witness lost a cheaper holding continuation")
    end
    detail=Base.structdiff(summary,(;partition=nothing))
    if !isnothing(get(partition,:native_partition,nothing))
        detail=merge(detail,(;partition.native_partition))
    end
    (;detail...,view.update,origin,origin_keys,rounds=partition.rounds,
        classes=length(partition.quotient),partition_checks=partition.examined,
        final_hold_step=index,history)
end
