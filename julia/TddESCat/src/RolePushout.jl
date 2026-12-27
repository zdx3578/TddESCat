# Name, type and phase are local labels. Values must have at least one
# joint solution before structural gluing. The proof consists of both
# injections on every visible port and one image per edge occurrence.
function native_role_vertices(worker,contracts,types)
    keys=String[]
    names=Dict{String,Int}()
    kinds=Dict{Tuple{String,String},Int}()
    pieces=Vector{Vector{Int}}[]
    labels=Int[]
    for c in contracts
        refs=unique(String[p.ref for p in c.ports])
        local_ids=Dict(v=>i for (i,v) in pairs(refs))
        refs_column=Int[]
        kinds_column=Int[]
        for ref in refs
            id=get!(kinds,types[ref],length(kinds)+1)
            if !haskey(names,ref)
                push!(keys,ref)
                push!(labels,id)
                names[ref]=length(keys)
            end
            push!(refs_column,names[ref])
            push!(kinds_column,id)
        end
        push!(pieces,[refs_column,kinds_column,Int[local_ids[u] for (u,_) in c.incidence],
                   Int[local_ids[v] for (_,v) in c.incidence]])
    end
    raw=get!(worker.role_spans,pieces) do
        buf=IOBuffer()
        println(buf,"71 ",length(pieces))
        for p in pieces
            println(buf,length(p[1]),' ',length(p[3]))
            for col in p
                println(buf,join(col,' '))
            end
        end
        NativeActionCategory.exchange(worker,buf,"role_pushout")
    end
    n=length(names)
    m=sum(r->length(r[1]),pieces)
    edges=sum(r->length(r[3]),pieces)
    length(raw)==1+2n+m+2edges && first(raw)==n || error("Wrong typed incidence width")
    vertices=Dict{String,Int}()
    for i in 1:n
        id=raw[1+i]
        1<=id<=n && !haskey(vertices,keys[id]) && labels[id]==raw[1+n+i] ||
            error("Changed role meaning")
        vertices[keys[id]]=i
    end
    # Verify both projections on the original references. Repeated and
    # reversed edges are separate even if their endpoints share a colour.
    a,b=1+2n,1+2n+m
    for (c,p) in zip(contracts,pieces)
        for id in p[1]
            a+=1
            vertices[keys[id]]==raw[a] || error("Unbound port image")
        end
        for (u,v) in c.incidence
            b+=1
            (vertices[u],vertices[v])==(raw[b],raw[b+edges]) || error("Changed directed incidence")
        end
    end
    vertices
end
