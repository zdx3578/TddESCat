# Pull back a collection of simultaneous occupancy predicates on one
# binding. Extend a physical command once over all roles, preserving the
# row for an inactive site. Only the forward label can reach the agenda.
function role_targets(q)
    tests=NamedTuple[]
    offset=0
    for (role,c) in enumerate(components(q))
        range=(offset+1):(offset+length(c.start))
        for site in c.targets
            push!(tests,(;role,range,site))
        end
        offset+=length(c.start)
    end
    tests
end

covers(state,target)=any(i->state[i]==target.site,target.range)
preserves(state,targets)=all(t->covers(state,t),targets)

# Queue order is nondecreasing distance. Each optimal edge points to a
# strictly earlier layer. No enumeration of the possible command strings.
mutable struct Layers
    states::Vector{Vector{Int}}
    index::Dict{Vector{Int},Int}
    distance::Vector{Int}
    edges::Vector{Vector{Tuple{Int,Int}}}
    counts::Vector{BigInt}
    generated::Int
    expanded::Int
    blocked::Int
    complete::Bool
    closed_depth::Int
    reason::Symbol
end

Layers()=Layers(Vector{Int}[],Dict{Vector{Int},Int}(),Int[],Vector{Tuple{Int,Int}}[],
    BigInt[],0,0,0,false,-1,:pending)

function bind_layer!(g,state,depth)
    i=get(g.index,state,0)
    i>0 && return i
    push!(g.states,state)
    i=length(g.states)
    g.index[state]=i
    push!(g.distance,depth)
    push!(g.edges,Tuple{Int,Int}[])
    push!(g.counts,depth==0 ? big(1) : big(0))
    i
end

function bind_predecessor!(g,state,key,endpoint,limit)
    depth=g.distance[endpoint]+1
    if length(g.states)>=limit && !haskey(g.index,state)
        g.reason=:state_limit
        return false
    end
    i=bind_layer!(g,state,depth)
    if g.distance[i]==depth
        push!(g.edges[i],(key,endpoint))
        g.counts[i]+=g.counts[endpoint]
    end
    true
end

function close_layers!(g)
    for row in g.edges
        length(row)>1 && sort!(row)
    end
    g
end

function reverse_layers(moves,inverse,q;hold=(),protect=(),limit=SLOT_SEARCH_LIMIT,
        needed=nothing,edge_limit=max(limit,4*limit))
    g=Layers()
    limit>=1 || return g
    bind_layer!(g,copy(q.targets),0)
    pending=isnothing(needed) ? nothing : Set{Vector{Int}}(needed)
    isnothing(pending) || delete!(pending,q.targets)
    sizes=role_sizes(q)
    for (end_id,after) in enumerate(g.states)
        depth=g.distance[end_id]
        # Even when the queried origin is found, finish every other edge
        # entering that layer. Otherwise shortest-path counts are biased.
        if depth>g.closed_depth
            g.closed_depth=depth
            if !isnothing(pending) && isempty(pending)
                g.reason=:asked_layers
                return close_layers!(g)
            end
        end
        g.expanded+=1
        for (key,pre) in pairs(inverse)
            if g.generated>=edge_limit
                g.reason=:edge_limit
                return close_layers!(g)
            end
            g.generated+=1
            before=A.canonical_roles(pre[after],sizes)
            if !preserves(before,hold) ||
                    any(t->covers(before,t) && !covers(after,t),protect)
                g.blocked+=1
                continue
            end
            # An equalizer of the admitted forward update and this fixed
            # endpoint. Re-read all roles after transport for this binding.
            A.canonical_roles(moves[key][before],sizes)==after ||
                error("noncommuting role preimage")
            bind_predecessor!(g,before,key,end_id,limit) || return close_layers!(g)
            isnothing(pending) || delete!(pending,before)
        end
    end
    g.complete=true
    g.closed_depth=maximum(g.distance)
    g.reason=:exhausted
    close_layers!(g)
end

function layer_read(g,state)
    i=get(g.index,state,0)
    if i==0
        return (;status=g.complete ? :unreachable : :unknown,distance=nothing,count=nothing,keys=Int[])
    end
    closed=g.distance[i]<=g.closed_depth
    (;status=closed ? :reachable : :incomplete,distance=g.distance[i],
        count=closed ? string(g.counts[i]) : nothing,keys=first.(g.edges[i]))
end

# Reach the first partial relation without discarding the rest of the
# marked state. Only expand steps reducing its one-site lower bound.
function first_arrivals(moves,inverse,q,test;limit=SLOT_SEARCH_LIMIT)
    d=Dict(test.site=>0)
    queue=[test.site]
    for site in queue
        for pre in inverse
            u=pre[site]
            haskey(d,u) && continue
            d[u]=1+d[site]
            push!(queue,u)
        end
    end
    bound(state)=minimum(i->get(d,state[i],typemax(Int)),test.range)
    first=bound(q.start)
    first==typemax(Int) && return (;status=:unreachable,distance=nothing,states=Vector{Int}[],examined=length(d))
    layer=Set([copy(q.start)])
    examined=length(d)
    for left in first:-1:1
        next=Set{Vector{Int}}()
        for state in layer,move in moves
            examined+=1
            if examined>limit
                return (;status=:incomplete,distance=first,states=Vector{Int}[],examined)
            end
            minimum(i->get(d,move[state[i]],typemax(Int)),test.range)==left-1 || continue
            push!(next,canonical(q,move[state]))
        end
        layer=next
    end
    all(s->covers(s,test),layer) || error("missing reached role")
    (;status=:reachable,distance=first,states=sort!(collect(layer)),examined)
end

function layer_path(g,root;first_step=nothing,choice=nothing)
    path=Int[]
    i=root
    while g.distance[i]>0
        edge=isempty(path) && !isnothing(first_step) ? first_step :
            isnothing(choice) ? first(g.edges[i]) : choice[i]
        key,j=edge
        g.distance[j]+1==g.distance[i] || error("non-descending inverse witness")
        push!(path,key)
        i=j
    end
    path
end

function summarize_layers(g)
    (;states=length(g.states),g.expanded,g.generated,g.blocked,g.reason,g.complete,g.closed_depth,
        tied_edges=sum(length,g.edges;init=0))
end

# Earliest permanent coverage along the complete shortest subgraph. The
# recurrence permits touching, leaving and covering again. An explicit
# protection obligation is instead enforced while producing predecessors.
function stable_path(g,root,test;branches=false)
    stable=zeros(Int,root)
    counts=fill(big(1),root)
    selected=fill((0,0),root)
    for i in 1:root
        g.distance[i]==0 && continue
        present=covers(g.states[i],test)
        best=typemax(Int)
        count=big(0)
        for edge in g.edges[i]
            j=last(edge)
            t=present && iszero(stable[j]) ? 0 : 1+stable[j]
            if t<best
                best=t
                count=counts[j]
                selected[i]=edge
            elseif t==best
                count+=counts[j]
            end
        end
        stable[i],counts[i]=best,count
    end
    t=stable[root]
    i=root
    for _ in 1:t
        i=last(selected[i])
    end
    covers(g.states[i],test) || error("missing held endpoint")
    if branches
        return [layer_path(g,root;first_step=edge,choice=selected) for edge in g.edges[root]]
    end
    (;at=t,count=string(counts[root]),state=g.states[i],remaining=g.distance[i],
        path=layer_path(g,root;choice=selected))
end

function held_attributes(state,move,q,test)
    covers(state,test) || return nothing
    next=canonical(q,move[state])
    fixed=move[test.site]==test.site
    other=any(i->i!=test.site && move[i]!=i,state)
    covered=covers(next,test)
    changed=state!=next
    (;fixed,other,covered,changed,exchange=covered && !fixed)
end

function relation_report(g,root,moves,inverse,q,test,early,limit)
    best=stable_path(g,root,test)
    wanted=[early.states;[best.state]]
    held=reverse_layers(moves,inverse,q;hold=(test,),needed=wanted,limit)
    validated=layer_read(held,best.state)
    if validated.status==:reachable
        validated.distance==best.remaining && best.at+validated.distance==g.distance[root] ||
            error("stable prefix has a shorter feasible continuation")
    end
    arrivals=[(;state,free=layer_read(g,state),holding=layer_read(held,state)) for state in early.states]
    witness=(;role=test.role,site=test.site,first=early.distance,early.status,early.examined,
        arrivals,stable=best,remaining=validated,work=summarize_layers(held))
    witness
end

function outcome_keys(g,root,moves,q,tests)
    state=g.states[root]
    allowed=first.(g.edges[root])
    map(eachindex(moves)) do k
        move=moves[k]
        after=canonical(q,move[state])
        remaining=layer_read(g,after)
        attributes=[(;role=t.role,site=t.site,values=held_attributes(state,move,q,t)) for t in tests if covers(state,t)]
        reason=k in allowed ? :optimal : state==after ? :same_occupancy :
            remaining.status==:unreachable ? :unreachable : remaining.status==:reachable ? :longer : :not_in_previous_layer
        (;key=k,after,reason,remaining,attributes)
    end
end

function grouped_frontier(g,root,model)
    # One compact certificate per optimal node. Represent sharing by
    # integer keys and keep counts exact even when many paths coalesce.
    open=[root]
    seen=BitSet(open)
    rows=NamedTuple[]
    used=BitSet()
    for i in open
        for (key,j) in g.edges[i]
            push!(used,key)
            j in seen && continue
            push!(seen,j)
            push!(open,j)
        end
        push!(rows,(;id=i,distance=g.distance[i],count=string(g.counts[i]),state=g.states[i],edges=g.edges[i]))
    end
    (;root,rows,used=collect(used))
end

# Partial objectives are considered only on demand. Until an assumption
# about continuous preservation is actually supported, it breaks ties
# among shortest witnesses, never removes a feasible joint route.
function inverse_search(model,q;limit=SLOT_SEARCH_LIMIT,protect=Int[],hold=Int[],
        keep_graph=false,prefer_stable=true)
    moves=getproperty.(model.maps,:move)
    inverse=invperm.(moves)
    tests=role_targets(q)
    fixed=tests[hold]
    required=tests[protect]
    if !preserves(q.start,fixed)
        return (;status="unsatisfied_start",method=:inverse,path=Int[],paths=Vector{Int}[],
            states=0,expanded=0,generated=0,blocked=0,state_bytes=0)
    end
    # Do not spend the full graph budget separately on every subgoal.
    # Blocking assumptions require an explicit state graph below.
    simple=isempty(protect) && isempty(hold)
    per=max(1,div(limit,max(1,length(tests))))
    early=simple && length(tests)>1 ?
        [first_arrivals(moves,inverse,q,t;limit=per) for t in tests] : NamedTuple[]
    needed=[q.start]
    for info in early
        append!(needed,info.states)
    end
    g=reverse_layers(moves,inverse,q;hold=fixed,protect=required,limit,
        needed=keep_graph ? nothing : needed)
    root=get(g.index,q.start,0)
    reached=root>0 && g.distance[root]<=g.closed_depth
    status=reached ? "reached" : g.complete ? "unreachable" : "budget"
    general=(;status,method=:inverse,states=length(g.states),g.expanded,g.generated,g.blocked,
        state_bytes=length(g.states)*length(q.start)*sizeof(Int),depth=g.closed_depth,
        g.complete,coverage=g.reason,through=:endpoints,protect,hold)
    if !reached
        return merge(general,(;path=Int[],paths=Vector{Int}[]))
    end
    baseline=layer_path(g,root)
    relations=[relation_report(g,root,moves,inverse,q,tests[i],early[i],per) for i in eachindex(early)]
    path=baseline
    preference=nothing
    if !isempty(relations) && prefer_stable
        best=argmin(r->(r.stable.at,r.role,r.site),relations)
        path=best.stable.path
        preference=(;role=best.role,site=best.site,at=best.stable.at)
        test=only(t for t in tests if t.site==best.site && t.role==best.role)
        # Keep the original action order. The worker derives the tie
        # break from a separate forward verification of the graph.
        paths=stable_path(g,root,test;branches=true)
    else
        paths=[layer_path(g,root;first_step=edge) for edge in g.edges[root]]
    end
    frontier=grouped_frontier(g,root,model)
    links=outcome_keys(g,root,moves,q,tests)
    scope=any(i->model.maps[i].alternatives>1,eachindex(moves)) ? :conditional_binding : :linked_bijections
    answer=merge(general,(;path,paths,frontier,links,relations,preference,baseline,
        distance=g.distance[root],count=string(g.counts[root]),scope,
        changed_order=path!=baseline,changed_first=!isempty(path) && first(path)!=first(baseline)))
    keep_graph ? merge(answer,(;graph=g)) : answer
end

# Guards may destroy invertibility. Materialize only actually reachable
# labelled transitions on the required columns. A blocked edge has no
# fabricated successor and prevents a completeness claim outside the graph.
function guarded_preimages(model,q,context;limit=SLOT_SEARCH_LIMIT)
    n=length(q.start)
    start=[q.start;context.initial]
    ids=Dict(start=>1)
    queue=[start]
    depth=[0]
    parents=[Tuple{Int,Int}[]]
    final=Int[]
    generated=expanded=blocked=0
    best=typemax(Int)
    cut=false
    for (i,state) in enumerate(queue)
        depth[i]>=best && break
        if view(state,1:n)==q.targets
            push!(final,i)
            best=depth[i]
            continue
        end
        expanded+=1
        for (key,op) in pairs(model.maps)
            extra=context.advance(key,view(state,n+1:length(state)))
            if isnothing(extra)
                blocked+=1
                continue
            end
            generated+=1
            after=[canonical(q,op.move[view(state,1:n)]);extra]
            j=get(ids,after,0)
            if j==0
                if length(ids)>=limit || generated>4*limit
                    cut=true
                    break
                end
                j=length(queue)+1
                ids[after]=j
                push!(queue,after)
                push!(depth,depth[i]+1)
                push!(parents,Tuple{Int,Int}[])
            end
            if depth[j]==depth[i]+1
                push!(parents[j],(key,i))
                if view(after,1:n)==q.targets && length(parents[j])==1
                    best=depth[j]
                    push!(final,j)
                end
            end
        end
        cut && break
    end
    result=(;method=:guarded_preimages,expanded,generated,blocked,states=length(queue),
        state_bytes=length(queue)*length(start)*sizeof(Int),scope=:guarded_prefix,
        coverage=cut ? :budget : blocked>0 ? :unresolved_conditions : :reached_layers,through=:endpoints)
    if cut || isempty(final)
        status=cut ? "budget" : blocked>0 ? "unknown_guard" : "unreachable"
        return merge(result,(;status,path=Int[],paths=Vector{Int}[]))
    end
    g=Layers()
    for j in final
        bind_layer!(g,queue[j],0)
    end
    for (i,after) in enumerate(g.states)
        for (key,j) in parents[ids[after]]
            bind_predecessor!(g,queue[j],key,i,limit) || error("guarded graph exceeded closed domain")
        end
    end
    close_layers!(g)
    root=g.index[start]
    paths=[layer_path(g,root;first_step=edge) for edge in g.edges[root]]
    path=layer_path(g,root)
    merge(result,(;status="reached",distance=g.distance[root],count=string(g.counts[root]),path,paths,
        frontier=grouped_frontier(g,root,model),relations=NamedTuple[],baseline=path))
end

function orbit_witness(model,q)
    # Occupancy counts per role are conserved on each joint orbit.
    # This rejects disconnected goals without opening the product and
    # remains a necessary condition even with extra edge guards.
    labels=zeros(Int,length(first(model.maps).move))
    inspected=0
    for start in Iterators.flatten((q.start,q.targets))
        iszero(labels[start]) || continue
        queue=[start]
        labels[start]=start
        for site in queue,op in model.maps
            inspected+=1
            next=op.move[site]
            iszero(labels[next]) || continue
            labels[next]=start
            push!(queue,next)
        end
    end
    for (role,group) in enumerate(components(q))
        before=sort!(labels[group.start])
        after=sort!(labels[group.targets])
        before==after || return (;role,before,after,inspected)
    end
    nothing
end

function solve_inverse(model,q,context;limit=SLOT_SEARCH_LIMIT)
    if length(model.maps)>1
        conflict=orbit_witness(model,q)
        if !isnothing(conflict)
            scope=any(m->hasproperty(m,:alternatives) && m.alternatives>1,model.maps) ?
                :conditional_binding : :linked_bijections
            return (;status="unreachable",method=:orbit_counts,scope,conflict,states=1,
                generated=0,expanded=0,blocked=0,state_bytes=sizeof(Int)*length(q.start),
                path=Int[],paths=Vector{Int}[])
        end
    end
    isnothing(context) || return guarded_preimages(model,q,context;limit)
    if length(model.maps)==1
        op=only(model.maps)
        time=linked_times(q,op)
        simple=(;method=:linked_phase,states=1,expanded=0,generated=0,blocked=0,
            state_bytes=sizeof(Int)*length(q.start),scope=op.alternatives>1 ? :conditional_binding : :linked_bijections)
        if isnothing(time) || time.first>limit
            return merge(simple,(;status=isnothing(time) ? "unreachable" : "budget",path=Int[],paths=Vector{Int}[],
                schedule=isnothing(time) ? nothing : string(time.first)))
        end
        if length(q.start)==1
            path=fill(1,Int(time.first))
            return merge(simple,(;status="reached",path,paths=[path],baseline=path,distance=length(path),
                count="1",time.constraints,time.evaluated,period=string(time.period),through=:endpoints))
        end
        result=inverse_search(model,q;limit)
        result.status=="reached" && length(result.path)!=time.first && error("linked count and graph differ")
        return merge(result,(;time.constraints,time.evaluated,period=string(time.period)))
    end
    inverse_search(model,q;limit)
end
