"""Finite diagrams on dense local ordinals.

Edges have occurrence identities, even when their endpoints coincide. None of
these structural witnesses grants authority to perform an external action.
"""
module FinitePresentations

using ..TddESCat: NativeActionCategory, role_diagram, native_role_pushout, LIVE_AUTHORITY
const PairID=NTuple{2,Int}
const N=NativeActionCategory
check(test,msg)=test || throw(ArgumentError(msg))

function arrow(src::Int,dst::Int,values)
    data=collect(Int,values)
    check(src>=0 && dst>=0 && length(data)==src && all(i->1<=i<=dst,data),"Invalid finite map")
    (;src,dst,values=data)
end
unit(n)=arrow(n,n,1:n)
function compose(f,g)
    check(f.dst==g.src,"Noncomposable maps")
    arrow(f.src,g.dst,g.values[f.values])
end
function square(f,g,input,output)
    check(compose(f,output)==compose(input,g),"Noncommuting transfer")
    true
end

function graph(n::Int,edges)
    check(n>=0,"Negative graph cardinality")
    src=Int[]
    dst=Int[]
    for (u,v) in edges
        check(1<=u<=n && 1<=v<=n,"Unbound edge")
        push!(src,u)
        push!(dst,v)
    end
    (;n,src,dst)
end
function graph_map(a,b,vertices,edges;monic=false)
    v=arrow(a.n,b.n,vertices).values
    e=arrow(length(a.src),length(b.src),edges).values
    check(v[a.src]==b.src[e] && v[a.dst]==b.dst[e],"Changed direction or attachment")
    check(!monic || (allunique(v) && allunique(e)),"Identified occurrences")
    (;domain=a,codomain=b,vertices=v,edges=e)
end
function path(g,start,edges)
    check(1<=start<=g.n,"No source for path")
    stop=start
    for i in edges
        check(checkbounds(Bool,g.src,i) && g.src[i]==stop,"Broken path")
        stop=g.dst[i]
    end
    (;graph=g,start,stop,edges=collect(Int,edges))
end
function concat(p,q)
    check(p.graph==q.graph && p.stop==q.start,"Incompatible paths")
    path(p.graph,p.start,[p.edges;q.edges])
end

function evaluate(model,p)
    check(model.graph==p.graph && p==path(model.graph,p.start,p.edges),"Mismatched syntax")
    opposite=model.opposite
    answer=unit(model.sizes[opposite ? p.stop : p.start])
    for i in (opposite ? Iterators.reverse(p.edges) : p.edges)
        answer=compose(answer,model.maps[i])
    end
    answer
end
function interpretation(g,sizes,maps;equations=(),opposite=false)
    check(length(sizes)==g.n && length(maps)==length(g.src) && all(>=(0),sizes),"Incomplete assignment")
    for (i,m) in pairs(maps)
        a,b=sizes[g.src[i]],sizes[g.dst[i]]
        check(m==arrow(opposite ? b : a,opposite ? a : b,m.values),"Wrong variance or port")
    end
    model=(;graph=g,sizes=collect(Int,sizes),maps=collect(maps),equations=collect(equations),opposite)
    for (start,left,right) in equations
        p,q=path(g,start,left),path(g,start,right)
        check(p.stop==q.stop && evaluate(model,p)==evaluate(model,q),"Unsatisfied path equation")
    end
    model
end

function transformation(a,b,components)
    g=a.graph
    check(g==b.graph && a.opposite==b.opposite && length(components)==g.n,"Different signatures")
    for i in 1:g.n
        check(components[i]==arrow(a.sizes[i],b.sizes[i],components[i].values),"Missing component")
    end
    for i in eachindex(g.src)
        u,v=g.src[i],g.dst[i]
        square(a.maps[i],b.maps[i],components[a.opposite ? v : u],components[a.opposite ? u : v])
    end
    (;domain=a,codomain=b,components=collect(components))
end
function vertical(f,g)
    check(f.codomain==g.domain,"Unbound natural transformation")
    transformation(f.domain,g.codomain,compose.(f.components,g.components))
end
identity_map(model)=transformation(model,model,unit.(model.sizes))

function restrict_model(model,inc)
    check(inc.codomain==model.graph && allunique(inc.vertices) && allunique(inc.edges),"Not an embedding")
    objects=Dict(v=>i for (i,v) in pairs(inc.vertices))
    generators=Dict(v=>i for (i,v) in pairs(inc.edges))
    equations=Tuple{Int,Vector{Int},Vector{Int}}[]
    erased=Any[]
    for eq in model.equations
        s,l,r=eq
        if haskey(objects,s) && all(k->haskey(generators,k),Iterators.flatten((l,r)))
            push!(equations,(objects[s],getindex.(Ref(generators),l),getindex.(Ref(generators),r)))
        else
            push!(erased,eq)
        end
    end
    result=interpretation(inc.domain,model.sizes[inc.vertices],model.maps[inc.edges];equations,opposite=model.opposite)
    (;result,erased=(;vertices=setdiff(1:model.graph.n,inc.vertices),
        edges=setdiff(eachindex(model.maps),inc.edges),equations=erased))
end
function recovery(coarse,requested)
    check(length(coarse)==length(requested),"Changed support")
    firsts=Dict{eltype(coarse),Int}()
    for i in eachindex(coarse)
        j=get!(firsts,coarse[i],i)
        requested[i]==requested[j] || return (;failure=(j,i),factor=nothing)
    end
    (;failure=nothing,factor=Dict(key=>requested[i] for (key,i) in firsts))
end
function forget(f,g,inc,coarse,requested)
    limit(m)=restrict_model(m,inc).result
    lift(t)=transformation(limit(t.domain),limit(t.codomain),t.components[inc.vertices])
    check(lift(identity_map(f.domain))==identity_map(limit(f.domain)) &&
        lift(vertical(f,g))==vertical(lift(f),lift(g)),"Restriction changed composition")
    (;first=lift(f),second=lift(g),erased=restrict_model(f.domain,inc).erased,recovery=recovery(coarse,requested))
end

# Pull back the actual equalities only, with an explicit unique mediator.
function over(left,right,h)
    check(compose(h,right)==left,"Mixed base objects")
    true
end
function base_change(f,g)
    check(f.dst==g.dst,"Different base domains")
    byvalue=Dict{Int,Vector{Int}}()
    for (j,v) in pairs(g.values)
        push!(get!(Vector{Int},byvalue,v),j)
    end
    links=PairID[(i,j) for (i,v) in pairs(f.values) for j in get(byvalue,v,())]
    left=arrow(length(links),f.src,first.(links))
    right=arrow(length(links),g.src,last.(links))
    check(compose(left,f)==compose(right,g) && allunique(links),"Invalid pullback")
    (;base=f,along=g,pairs=links,left,right)
end
function lift(p,h,k)
    check(compose(h,p.base)==compose(k,p.along),"Inconsistent section")
    lookup=Dict(pair=>i for (i,pair) in pairs(p.pairs))
    m=arrow(h.src,length(p.pairs),[lookup[t] for t in zip(h.values,k.values)])
    check(compose(m,p.left)==h && compose(m,p.right)==k,"Lost pullback projection")
    m
end

function internal(g,units,mult)
    edges=length(g.src)
    check(length(units)==g.n && all(i->i in 1:edges,units),"Incomplete identities")
    for (i,e) in pairs(units)
        check(g.src[e]==i==g.dst[e],"Invalid identity")
    end
    join=base_change(arrow(edges,g.n,g.dst),arrow(edges,g.n,g.src))
    check(Set(keys(mult))==Set(join.pairs),"Composition must exist exactly on the pullback")
    for i in eachindex(g.src)
        check(mult[units[g.src[i]],i]==i==mult[i,units[g.dst[i]]],"Broken unit law")
    end
    right=Dict{Int,Vector{Int}}()
    for (i,j) in join.pairs
        k=mult[i,j]
        check(1<=k<=edges && g.src[k]==g.src[i] && g.dst[k]==g.dst[j],"Wrong composite")
        push!(get!(Vector{Int},right,i),j)
    end
    for (i,j) in join.pairs, k in right[j]
        check(mult[mult[i,j],k]==mult[i,mult[j,k]],"Nonassociative composition")
    end
    (;graph=g,units=collect(Int,units),mult=Dict{PairID,Int}(mult),pairs=join.pairs)
end
function internal_functor(a,b,vertices,edges)
    f=graph_map(a.graph,b.graph,vertices,edges)
    check(f.edges[a.units]==b.units[f.vertices],"Functors preserve identities")
    for (i,j) in a.pairs
        check(f.edges[a.mult[i,j]]==b.mult[f.edges[i],f.edges[j]],"Functor changed composition")
    end
    f
end
function check_presheaf(c,m)
    check(c.graph==m.graph && m.opposite,"Expected a presheaf")
    check(m.maps[c.units]==unit.(m.sizes),"Presheaf changed identities")
    for (i,j) in c.pairs
        check(m.maps[c.mult[i,j]]==compose(m.maps[j],m.maps[i]),"Broken restriction")
    end
end
function representable(c,m,object,element)
    check_presheaf(c,m)
    g=c.graph
    check(1<=object<=g.n && 1<=element<=m.sizes[object],"No universal element")
    bindings=[zeros(Int,n) for n in m.sizes]
    for i in eachindex(g.src)
        g.dst[i]==object || continue
        row=bindings[g.src[i]]
        value=m.maps[i].values[element]
        check(row[value]==0,"Multiple representing arrows")
        row[value]=i
    end
    check(all(r->all(!iszero,r),bindings),"Uncovered binding")
    for i in eachindex(g.src), (x,j) in pairs(bindings[g.dst[i]])
        check(bindings[g.src[i]][m.maps[i].values[x]]==c.mult[i,j],"Unnatural binding")
    end
    (;object,element,bindings)
end
function elements(c,m)
    check_presheaf(c,m)
    g=c.graph
    objects=PairID[(i,x) for i in 1:g.n for x in 1:m.sizes[i]]
    oid=Dict(p=>i for (i,p) in pairs(objects))
    labels=PairID[(e,x) for e in eachindex(g.src) for x in 1:m.sizes[g.dst[e]]]
    eid=Dict(p=>i for (i,p) in pairs(labels))
    h=graph(length(objects),[(oid[g.src[e],m.maps[e].values[x]],oid[g.dst[e],x]) for (e,x) in labels])
    units=[eid[c.units[i],x] for (i,x) in objects]
    n=length(labels)
    pull=base_change(arrow(n,h.n,h.dst),arrow(n,h.n,h.src))
    mult=Dict((i,j)=>eid[c.mult[labels[i][1],labels[j][1]],labels[j][2]] for (i,j) in pull.pairs)
    category=internal(h,units,mult)
    projection=internal_functor(category,c,first.(objects),first.(labels))
    (;objects,category,projection)
end

include("FiniteQuotients.jl")
include("OccurrenceRewriting.jl")
include("FiniteBindings.jl")
end
