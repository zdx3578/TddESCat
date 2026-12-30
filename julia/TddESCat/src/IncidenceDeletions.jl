# All tables live for one command and one frozen prefix only. They
# describe inputs and local counterexamples, never an authorization.
function incidence_projection(d,c,origins,budget)
    length(origins)==length(d.samples) || error("Incomplete incidence ownership")
    exact=Int[]
    arrivals=Dict{NTuple{2,Int},Vector{NTuple{2,Int}}}()
    history=Dict{NTuple{2,Int},Dict{Int,Vector{Int}}}()
    Owner=Union{Nothing,eltype(origins)}
    owners=Dict{Int,Owner}()
    for (i,s) in pairs(d.samples)
        budget[]-=length(s.writes)+1
        budget[]<0 && return nothing
        same=s.command==c
        same && push!(exact,i)
        for k in sort!(collect(keys(s.writes)))
            pair=D.ends(s.writes[k])
            times=get!(Dict{Int,Vector{Int}},history,pair)
            push!(get!(Vector{Int},times,i),k)
            same && push!(get!(Vector{NTuple{2,Int}},arrivals,pair),(i,k))
            get!(owners,k,origins[i])==origins[i] || (owners[k]=nothing)
        end
    end
    budget[]-=length(owners)
    budget[]<0 && return nothing
    active=BitSet(keys(owners))
    omit=Dict{Owner,BitSet}()
    for (k,group) in owners
        isnothing(group) || push!(get!(BitSet,omit,group),k)
    end
    impacts=Dict{NTuple{2,Int},Vector{Set{Owner}}}()
    excess=Dict{Tuple{Int,NTuple{2,Int},NTuple{2,Int}},Int}()
    components=Dict{Tuple{Int,Int,Int,NTuple{2,Int},Vector{Int}},Union{Bool,Vector{Int}}}()
    (;exact,arrivals,history,owners,active,omit,impacts,excess,components)
end

function retained_incidence(p,origin,kept,arrivals,incident,focus,budget)
    lost=get(p.omit,origin,BitSet())
    budget[]-=length(lost)+length(p.exact)
    kept=BitSet(kept)
    exact=filter(in(kept),p.exact)
    history=empty(p.history)
    for (pair,times) in p.history
        budget[]-=length(times)+1
        budget[]<0 && return nothing
        history[pair]=filter(q->first(q) in kept,times)
    end
    for (pair,events) in p.arrivals
        target=isnothing(focus) || first(pair) in focus ? arrivals : incident
        if length(exact)==length(p.exact)
            target[pair]=events
        else
            budget[]-=length(events)
            budget[]<0 && return nothing
            rows=filter(q->first(q) in kept,events)
            isempty(rows) || (target[pair]=rows)
        end
    end
    (;active=setdiff(p.active,lost),exact,history)
end

# An unchanged list of positive rows admits no new offsets after
# deletion. Keep exactly the offsets whose required sources remain.
function retained_offsets(p,origin,d,pair,positive,offsets,budget)
    if !haskey(p.impacts,pair)
        budget[]-=length(positive)*length(offsets)
        budget[]<0 && return nothing
        h,w=size(d.frame)
        sets=valtype(p.impacts)()
        for delta in offsets
            reverse=(-delta[1],-delta[2])
            lost=eltype(sets)()
            for (_,k) in positive
                push!(lost,p.owners[move_site(k,reverse,h,w)])
            end
            push!(sets,lost)
        end
        p.impacts[pair]=sets
    end
    [delta for (delta,groups) in zip(offsets,p.impacts[pair]) if origin ∉ groups]
end

# A retained row is immutable. A surplus donor proves an overprediction
# until its last support disappears. When that happens, test the rest.
function excess_witness(d,projection,active,index,pair,delta,i,budget)
    key=(i,pair,delta)
    budget[]-=1
    budget[]<0 && return nothing
    witness=get(projection.excess,key,-1)
    iszero(witness) && return false
    witness>0 && witness in active && return true
    prior,value=pair
    s=d.samples[i]
    height,width=size(d.frame)
    for k in get(index,(i,value),Int[])
        budget[]-=1
        budget[]<0 && return nothing
        t=move_site(k,delta,height,width)
        iszero(t) && continue
        if D.ink(s.frame,t)==prior && D.paint(get(s.writes,t,0),prior)!=value
            get!(projection.excess,key,k)
            k in active && return true
        end
    end
    get!(projection.excess,key,0)
    false
end
