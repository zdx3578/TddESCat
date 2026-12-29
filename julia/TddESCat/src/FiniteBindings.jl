# A chart contains n different role occurrences of a single whole.
# Each projection 1 -> 2 picks one role of that whole, so a binding is a
# presheaf with one element over 2 and exactly n elements over 1.
function chart_category(n)
    g=graph(2,[(1,1),(2,2),fill((1,2),n)...])
    product=Dict((1,1)=>1,(2,2)=>2)
    for e in 3:n+2
        product[1,e]=product[e,2]=e
    end
    internal(g,[1,2],product)
end

function chart_assignment(c,binding)
    n=length(binding)
    maps=[unit(n),unit(1),[arrow(1,n,[i]) for i in binding]...]
    model=interpretation(c.graph,[n,1],maps;opposite=true)
    universal=representable(c,model,2,1)
    (;model,universal)
end

# Projection from concrete and template slots to local template slots is
# idempotent. Its action is a *calculation* on role bindings. Merging a
# template's two parallel paths is valid for membership, never for a reader
# that must recover which occurrence supplied the observation.
function chart_projection(role)
    n=length(role)
    projection=[collect(1:n);role]
    table=hcat(1:2n,projection)
    result=action_category([1 2;2 2],1,table)
    check(result.status=="total","Missing slot projection")
    c=result.category
    labels=last.(result.rows)
    equations=[(c.units[i],c.units[i]+1) for i in 1:n]
    values=projection[c.graph.dst]
    compressed=quotient(c,equations,[values])
    check(compressed.status=="factor","Projection destroyed slot identity")
    changed=recovery(compressed.functor.edges,labels)
    check(!isnothing(changed.failure),"Occurrence identity was lost")
    (;projection,identities=length(equations),distinguished=true)
end

function bind_roles(expected,observed)
    n=length(expected)
    check(n==length(observed)>0,"Incomplete role domain")
    positions=Dict((x,y)=>i for (i,(x,y,_)) in pairs(expected))
    role=Int[get(positions,(x,y),0) for (x,y,_) in observed]
    check(length(positions)==n && allunique(role) && all(>(0),role),"Repeated or unbound member")
    # Match offsets first. Equal colours alone would give an unrelated
    # product of all equally coloured slots.
    pull=base_change(unit(n),arrow(n,n,role))
    binding=last.(pull.pairs)
    remap=arrow(n,n,binding)
    section=lift(pull,unit(n),remap)
    check(section==unit(n),"Nonunique member section")
    high=1+max(maximum(last,expected),maximum(last,observed))
    old=arrow(n,high,last.(expected) .+ 1)
    fresh=arrow(n,high,last.(observed) .+ 1)
    over(old,fresh,remap)
    square(old,fresh,remap,unit(high))
    c=chart_category(n)
    first=chart_assignment(c,1:n)
    second=chart_assignment(c,binding)
    transfer=transformation(first.model,second.model,[remap,unit(1)])
    inverse=transformation(second.model,first.model,[arrow(n,n,role),unit(1)])
    check(vertical(transfer,inverse)==identity_map(first.model),"Transfer has no local inverse")
    support=elements(c,second.model)
    indices=second.universal.bindings[1]
    check(sort(indices)==collect(3:n+2) && all(i->indices[binding[i]]==i+2,1:n),
        "Role cannot be recovered")
    projection=chart_projection(role)
    (;binding,elements=length(support.objects),role_arrows=length(indices),
        square=true,retraction=true,projection...)
end

# Two roles can refer to the same action. The middle occurrence keeps
# their labels distinct until the final projection to a support set.
function measured_outputs(blocks,events)
    check(!isempty(blocks) && all(!isempty,blocks),"Unmeasured role")
    left=Tuple{Int,Int,String}[]
    right=Tuple{Int,Int,String}[]
    sources=Int[]
    for (role,readings) in pairs(blocks), (i,value) in readings
        check(1<=i<=length(events) && value>=0,"Unbound branch")
        push!(sources,i)
        edge=length(sources)
        push!(left,(role,edge,string(role)))
        push!(right,(edge,value+1,events[i]))
    end
    image=compose_relation(left,right)
    answers=sort!(unique!(Int[y-1 for (_,y) in keys(image)]))
    support=sort!(Int[sources[i] for fiber in values(image) for (i,_,_) in fiber])
    domain=eachindex(blocks)
    check(length(support)==length(sources),"Lost branch")
    target=BitSet([first(answers)+1])
    qualified=quantify(domain,keys(image),target,domain)
    stable=length(qualified.safe)==length(blocks) ? first(answers) : nothing
    check(isnothing(stable)==(length(answers)>1),"Unwitnessed deterministic output")
    (;answers,support,stable)
end

# The two rows are actual receipts. Keeping them disjoint is essential
# even when the old reader could no longer tell their outputs apart.
function restore_guard(readings,outputs)
    n,p=size(readings)
    check(n==length(outputs)==2 && p>=1 && all(>=(0),readings),"Missing correction observation")
    rows=[collect(readings[i,:]) for i in 1:n]
    check(isnothing(recovery(rows,outputs).failure),"Correction still ambiguous")
    coarse=[r[1:end-1] for r in rows]
    check(recovery(coarse,outputs).failure==(1,2),"No loss from deleting the proposed guard")
    point=graph(1,PairID[])
    sources=coproduct(point,point)
    order=[only(sources.left.vertices),only(sources.right.vertices)]
    check(order==[1,2],"Mixed origins")
    full=graph(p+1,[(1,i+1) for i in 1:p])
    short=graph(p,[(1,i+1) for i in 1:p-1])
    inc=graph_map(short,full,1:p,1:p-1;monic=true)
    # Project each measured column onto its occupied values. The second
    # interpretation forgets all readings except the occurrence identity.
    labels=[readings[1,j]==readings[2,j] ? 1 : 2 for j in 1:p]
    values=interpretation(full,[n;labels],[arrow(n,x,[1,x]) for x in labels])
    blank=interpretation(full,[n;ones(Int,p)],[arrow(n,1,[1,1]) for _ in labels])
    forget_values=transformation(values,blank,[unit(n);[arrow(x,1,ones(Int,x)) for x in labels]])
    loss=forget(identity_map(values),forget_values,inc,coarse,outputs)
    check(loss.recovery.failure==(1,2) && loss.erased.edges==[p],"Wrong lost port")
    # Apply a one-edge insertion, leaving every other incident edge
    # anchored. Descend the result back to the full measured diagram.
    fresh=graph(2,[(1,2)])
    left=graph_map(point,point,[1],Int[])
    right=graph_map(point,fresh,[1],Int[])
    match=graph_map(point,short,[1],Int[])
    repaired=rewrite(left,right,match)
    leg=graph_map(fresh,full,[1,p+1],[p])
    reinstated=descend(repaired.output,inc,leg)
    check(reinstated.vertices==collect(1:p+1) && reinstated.edges==collect(1:p),"Changed retained port")
    (;ports=reinstated.edges,retained=inc.edges,inserted=only(leg.edges),sources=order,failed=loss.recovery.failure)
end
