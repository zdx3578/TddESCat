# An entry in the wire dictionary is private to one partitions request.
# Coordinates with different sources, orders, or ranks must stay distinct.
const NativeCoordinate=Tuple{Int,Int,Vector{QuotientOption}}

function decode_quotient_products!(emit,roots,ids,minima,data,start,blocks,compact)
    cursor=start
    steps=QuotientSteps()
    ranks=Dict{Tuple{Int,Int},Int}()
    byindex=Dict{Tuple{Int,Int},Int}()
    vectors=NativeCoordinate[]
    names=Set{Vector{NTuple{3,Int}}}()
    images=Set{Tuple{Tuple,Tuple}}()
    function take()
        cursor<=length(data) || error("Incomplete quotient product")
        value=data[cursor]
        cursor+=1
        value
    end
    function coordinate()::NativeCoordinate
        count=take()
        1<=count<=(length(data)+1-cursor)÷3 || error("Invalid quotient alternatives")
        options=NTuple{3,Int}[]
        local origin=target=0
        for _ in 1:count
            i,j,rank=take(),take(),take()
            1<=i<=length(roots) && 1<=j<=length(roots[i]) && 1<=rank<=length(roots[i]) ||
                error("Unknown quotient program")
            get!(ranks,(i,rank),j)==j && get!(byindex,(i,j),rank)==rank ||
                error("Ambiguous quotient rank")
            a,b=first(roots[i]).column,roots[i][j].column
            if isempty(options)
                origin,target=ids[a],ids[b]
            else
                (i,j,rank)>last(options) || error("Repeated or unordered quotient program")
            end
            ids[a]==origin && ids[b]==target || error("Unequal quotient alternatives")
            j==1 || quotient_step!(steps,a,b).strict || error("Nonquotient replacement")
            push!(options,(i,j,rank))
        end
        compact && in!(options,names) && error("Repeated quotient coordinate")
        (origin,target,QuotientOption[(i,rank,roots[i][j]) for (i,j,rank) in options])
    end
    if compact
        k=take()
        0<=k<=(length(data)+1-cursor)÷4 || error("Invalid quotient dictionary size")
        for _ in 1:k
            push!(vectors,coordinate())
        end
    end
    used=decoded=expanded=0
    for _ in 1:blocks
        width=take()
        0<=width<=min(length(roots),length(data)+1-cursor) || error("Invalid quotient width")
        product=QuotientChoices()
        base=Int[]
        targets=Int[]
        for _ in 1:width
            if compact
                id=take()
                1<=id<=min(used+1,length(vectors)) || error("Unknown or unordered quotient coordinate")
                used=max(used,id)
                origin,target,items=vectors[id]
            else
                origin,target,items=coordinate()
                decoded+=1
                expanded+=length(items)
            end
            push!(base,origin)
            push!(targets,target)
            push!(product,items)
        end
        Tuple(base) in minima && allunique(base) || error("Unknown quotient ancestor")
        in!((Tuple(base),Tuple(targets)),images) && error("Repeated quotient block")
        emit(product)
    end
    used==length(vectors) && cursor==length(data)+1 || error("Broken quotient frontier")
    compact ? (used,sum(v->length(v[3]),vectors;init=0)) : (decoded,expanded)
end
