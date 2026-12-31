# The supported adhesive fragment consists of injective graphs and
# injective matches. No other identification is silently accepted.
# Monic spans name shared parts by the original interface ordinal. Private
# names are scoped to one side even when their two endpoints coincide.
function native_span(worker,i,j)
    event="interface"
    function piece(leg,side)
        g=leg.codomain
        ids=[string(side,v) for v in 1:g.n]
        for (k,v) in pairs(leg.vertices)
            ids[v]=string("shared",k)
        end
        refs=Dict(e=>string(k) for (k,e) in pairs(leg.edges))
        ports=[(;ref) for ref in ids]
        incidence=[(ids[u],ids[v]) for (u,v) in zip(g.src,g.dst)]
        occurrences=[haskey(refs,e) ? (;origin=event,ref=refs[e],role="edge",phase="span") : nothing
                     for e in eachindex(g.src)]
        (;ref=side,event,ports,incidence,occurrences)
    end
    parts=[piece(i,"left"),piece(j,"right")]
    types=Dict(p.ref=>("vertex","") for part in parts for p in part.ports)
    native=native_role_pushout(worker,role_diagram(parts,types))
    vs=[[native.vertices[p.ref] for p in part.ports] for part in parts]
    result=graph(length(native.vertices),native.span.edges)
    result,vs...,native.span.legs...
end

function merge_legs(n,m,f,g)
    check(allunique(f) && allunique(g) && length(f)==length(g),"Noninjective span")
    output=zeros(Int,m)
    output[g]=f
    total=n
    for j in eachindex(output)
        if iszero(output[j])
            total+=1
            output[j]=total
        end
    end
    (;left=collect(1:n),right=output,total)
end
function pushout(i,j)
    check(i.domain==j.domain,"Missing common interface")
    a,b=i.codomain,j.codomain
    graph_map(i.domain,a,i.vertices,i.edges;monic=true)
    graph_map(j.domain,b,j.vertices,j.edges;monic=true)
    worker=N.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing native pushout")
        v=merge_legs(a.n,b.n,i.vertices,j.vertices)
        e=merge_legs(length(a.src),length(b.src),i.edges,j.edges)
        edges=Vector{PairID}(undef,e.total)
        for (g,vs,es) in ((a,v.left,e.left),(b,v.right,e.right)), k in eachindex(g.src)
            edges[es[k]]=(vs[g.src[k]],vs[g.dst[k]])
        end
        result=graph(v.total,edges)
        vl,vr,el,er=v.left,v.right,e.left,e.right
    else
        result,vl,vr,el,er=native_span(worker,i,j)
    end
    left=graph_map(a,result,vl,el;monic=true)
    right=graph_map(b,result,vr,er;monic=true)
    check(vl[i.vertices]==vr[j.vertices] && el[i.edges]==er[j.edges],"Broken pushout square")
    (;graph=result,left,right)
end
function coproduct(a,b)
    empty=graph(0,PairID[])
    pushout(graph_map(empty,a,Int[],Int[]),graph_map(empty,b,Int[],Int[]))
end
function descend(push,p,q)
    check(p.domain==push.left.domain && q.domain==push.right.domain && p.codomain==q.codomain,"Mixed cocone")
    function unique_factor(n,name)
        values=zeros(Int,n)
        for (leg,map) in ((push.left,p),(push.right,q))
            for (i,j) in zip(getproperty(leg,name),getproperty(map,name))
                check(values[i] in (0,j),"Incompatible cocone on shared port")
                values[i]=j
            end
        end
        check(all(!iszero,values),"Undetermined mediator")
        values
    end
    graph_map(push.graph,p.codomain,unique_factor(push.graph.n,:vertices),
        unique_factor(length(push.graph.src),:edges))
end
function rewrite(i,j,match)
    check(i.domain==j.domain && i.codomain==match.domain,"Unbound rewrite")
    graph_map(match.domain,match.codomain,match.vertices,match.edges;monic=true)
    g=match.codomain
    removed_v=setdiff(match.vertices,match.vertices[i.vertices])
    removed_e=setdiff(match.edges,match.edges[i.edges])
    retained_v=setdiff(1:g.n,removed_v)
    retained_e=setdiff(eachindex(g.src),removed_e)
    index=Dict(x=>k for (k,x) in pairs(retained_v))
    edge_index=Dict(x=>k for (k,x) in pairs(retained_e))
    for e in retained_e
        check(haskey(index,g.src[e]) && haskey(index,g.dst[e]),"Dangling external edge")
    end
    complement=graph(length(retained_v),[(index[g.src[e]],index[g.dst[e]]) for e in retained_e])
    embed=graph_map(complement,g,retained_v,retained_e;monic=true)
    k=graph_map(i.domain,complement,[index[match.vertices[v]] for v in i.vertices],
        [edge_index[match.edges[e]] for e in i.edges];monic=true)
    input=pushout(i,k)
    original=descend(input,match,embed)
    check(sort(original.vertices)==collect(1:g.n) && sort(original.edges)==collect(eachindex(g.src)),
        "Missing pushout complement")
    output=pushout(k,j)
    (;complement,embed,interface=k,original,output)
end

# A concrete application of the free path and the forgetful map: an
# ordered edit history shared by several positions. Keep each occurrence
# and check every projection before exposing the common computation.
function observed_path(words)
    check(!isempty(words) && !isempty(first(words)),"Empty edit path")
    original=first(words)
    phases=first.(original)
    check(issorted(phases) && allunique(phases) && first(phases)>0,"Reordered actual edits")
    colors=unique(Int[first(original)[2];last.(original)])
    ids=Dict(v=>i for (i,v) in pairs(colors))
    check(all(r->haskey(ids,r[2]),original),"Missing endpoint")
    shared=graph(length(colors),[(ids[a],ids[b]) for (_,a,b) in original])
    walk=path(shared,1,eachindex(original))
    occurrences=PairID[]
    labels=Int[]
    for word in words
        check(first.(word)==phases,"Different phase binding")
        for (i,(_,a,b)) in pairs(word)
            check(haskey(ids,a) && haskey(ids,b) && a!=b,"Unbound member")
            push!(occurrences,(ids[a],ids[b]))
            push!(labels,i)
        end
    end
    concrete=graph(length(colors),occurrences)
    graph_map(concrete,shared,collect(eachindex(colors)),labels)
    (;colors,phases,start=first(colors),stop=colors[walk.stop],occurrences=length(labels))
end
