# Names are rebound on every use. Only the labelled ordinal span is a
# mathematical cache key. An absent occurrence declaration is a private edge.
const ROLE_SPAN_VERSION=2
const RoleOccurrence=@NamedTuple{origin::String,ref::String,role::String,phase::String}
const RoleSpanKey=@NamedTuple{version::Int,pieces::Vector{Vector{Vector{Int}}},
    kinds::Vector{Tuple{String,String}},edge_kinds::Vector{Tuple{String,String}},
    boundaries::Vector{NTuple{3,Int}}}

function role_diagram(contracts,types)
    names=Dict{String,Int}()
    kinds=Dict{Tuple{String,String},Int}()
    edge_kinds=Dict{Tuple{String,String},Int}()
    shared=Dict{Tuple{String,String},Int}()
    pieces=Vector{Vector{Int}}[]
    boundaries=NTuple{3,Int}[]
    edges=NTuple{2,Int}[]
    labels=Int[]
    for c in contracts
        refs=unique(String[p.ref for p in c.ports])
        local_ids=Dict(v=>i for (i,v) in pairs(refs))
        vertices=Int[get!(names,ref,length(names)+1) for ref in refs]
        sorts=Int[get!(kinds,types[ref],length(kinds)+1) for ref in refs]
        push!(boundaries,ntuple(i->get(local_ids,get(c,(:event,:before,:after)[i],""),0),3))
        declarations=get(c,:occurrences,nothing)
        isnothing(declarations) || length(declarations)==length(c.incidence) ||
            return role_interface_conflict(c,c.ref,:missing_occurrence)
        sources=Int[]
        targets=Int[]
        images=Int[]
        attributes=Int[]
        for (i,(u,v)) in pairs(c.incidence)
            push!(sources,local_ids[u])
            push!(targets,local_ids[v])
            direction=(names[u],names[v])
            edge=isnothing(declarations) ? nothing : declarations[i]
            if isnothing(edge)
                id=length(edges)+1
                kind=("","")
            else
                all(k->hasproperty(edge,k) && edge[k] isa String && !isempty(edge[k]),
                    (:origin,:ref,:role,:phase)) && edge.origin==c.event ||
                    return role_interface_conflict(c,c.ref,:unbound_occurrence)
                id=get!(shared,(edge.origin,edge.ref),length(edges)+1)
                kind=(edge.role,edge.phase)
            end
            label=get!(edge_kinds,kind,length(edge_kinds)+1)
            if id>length(edges)
                push!(edges,direction)
                push!(labels,label)
            elseif direction!=edges[id] || label!=labels[id]
                return role_interface_conflict(c,edge.ref,:incompatible_occurrence)
            end
            push!(images,id)
            push!(attributes,label)
        end
        allunique(images) || return role_interface_conflict(c,c.ref,:noninjective_occurrence)
        push!(pieces,[vertices,sorts,sources,targets,images,attributes])
    end
    ordered(d)=sort!(collect(keys(d));by=k->d[k])
    key=(;version=ROLE_SPAN_VERSION,pieces,kinds=ordered(kinds),edge_kinds=ordered(edge_kinds),boundaries)
    (;status=:compatible,names,edges,key)
end

# The wire contains two independent injections per piece. Verify every
# reference in its original order, including all copies of a shared edge.
# Each name set is a permutation, so the images cover and intersect exactly
# on the declared subgraph. Normalize CAP numbering only after these checks.
function role_pushout_reply(raw,diagram)
    (;names,edges,key)=diagram
    n,e=length(names),length(edges)
    m=sum(p->length(p[1]),key.pieces)
    k=sum(p->length(p[5]),key.pieces)
    length(raw)==3+2n+m+4*e+k && raw[1:3]==[key.version,n,e] ||
        error("Wrong typed incidence version or width")
    offset=3
    function take(width)
        part=@view raw[offset+1:offset+width]
        offset+=width
        part
    end
    vertices,sorts,vi=take(n),take(n),take(m)
    occurrences,attributes,src,dst,ei=take(e),take(e),take(e),take(e),take(k)
    isperm(vertices) && isperm(occurrences) || error("Lost or duplicate occurrence")
    legs=Vector{Int}[]
    a=b=0
    for p in key.pieces
        for j in eachindex(p[1])
            i=vi[a+j]
            1<=i<=n && vertices[i]==p[1][j] && sorts[i]==p[2][j] || error("Changed port image")
        end
        images=Int[]
        for j in eachindex(p[5])
            i=ei[b+j]
            1<=i<=e && occurrences[i]==p[5][j] && attributes[i]==p[6][j] ||
                error("Changed edge occurrence")
            (src[i],dst[i])==(vi[a+p[3][j]],vi[a+p[4][j]]) || error("Changed directed incidence")
            push!(images,occurrences[i])
        end
        push!(legs,images)
        a+=length(p[1])
        b+=length(p[5])
    end
    (;vertices=names,span=(;version=key.version,edges,legs))
end

function native_role_pushout(worker,diagram)
    diagram.status===:compatible || throw(ArgumentError("Conflicting role span"))
    key=diagram.key
    raw=get!(worker.role_spans,key) do
        buf=IOBuffer()
        println(buf,length(key.pieces))
        for p in key.pieces
            println(buf,key.version,' ',length(p[1]),' ',length(p[5]))
            for col in p
                println(buf,join(col,' '))
            end
        end
        NativeActionCategory.exchange(worker,buf,"role_pushout")
    end
    role_pushout_reply(raw,diagram)
end
