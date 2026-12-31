# Images use 1-based labels in order of first occurrence. Forest entries
# address the submitted equations, not positions in an unordered set.
const MemberRequest=NamedTuple{(:width,:pairs,:excluded),
    Tuple{Int,Vector{NTuple{2,Int}},Vector{Int}}}
const MemberProof=NamedTuple{(:projection,:forest,:allowed,:blocked),
    Tuple{Vector{Int},Vector{Int},Vector{Int},Vector{NTuple{2,Int}}}}

function member_request(r)
    all(k->hasproperty(r,k),(:width,:pairs,:excluded)) &&
        all(v->v isa Union{Tuple,AbstractVector},(r.pairs,r.excluded)) ||
        throw(ArgumentError("Incomplete membership domain"))
    width=structure_label(r.width)
    width>0 || throw(ArgumentError("Empty membership domain"))
    label(x)=begin
        i=structure_label(x)
        1<=i<=width || throw(ArgumentError("Member label outside domain"))
        i
    end
    pairs=NTuple{2,Int}[]
    for p in r.pairs
        p isa Union{Tuple,AbstractVector,Pair} && length(p)==2 ||
            throw(ArgumentError("Invalid member equation"))
        push!(pairs,(label(first(p)),label(last(p))))
    end
    (;width,pairs,excluded=Int[label(x) for x in r.excluded])
end

# Independent colour refinement on the small alphabet, in original row
# order. Moving the smaller class bounds the number of visits per label.
# In a live session this result can only reject the native reply.
function member_reference(r::MemberRequest)::MemberProof
    labels=collect(1:r.width)
    groups=[[i] for i in labels]
    forest=Int[]
    for (row,(i,j)) in enumerate(r.pairs)
        a,b=labels[i],labels[j]
        a==b && continue
        if length(groups[a])<length(groups[b])
            a,b=b,a
        end
        for x in groups[b]
            labels[x]=a
        end
        append!(groups[a],groups[b])
        empty!(groups[b])
        push!(forest,row)
    end
    ids=Dict{Int,Int}()
    projection=Int[get!(ids,x,length(ids)+1) for x in labels]
    blocked_by=Dict{Int,Int}()
    for x in r.excluded
        get!(blocked_by,projection[x],x)
    end
    allowed=Int[i for i in 1:length(ids) if !haskey(blocked_by,i)]
    blocked=NTuple{2,Int}[(i,blocked_by[i]) for i in 1:length(ids) if haskey(blocked_by,i)]
    (;projection,forest,allowed,blocked)
end

function member_reply(wire,requests)
    at=1
    function take(n)
        0<=n<=length(wire)-at+1 || error("Truncated member quotient")
        out=wire[at:at+n-1]
        at+=n
        out
    end
    only(take(1))==length(requests) || error("Wrong member batch size")
    answers=MemberProof[]
    for r in requests
        n,f,a,b=take(4)
        n==r.width && 0<=f<n && 0<=a<=n && 0<=b<=n && a+b==n-f ||
            error("Invalid member class counts")
        projection=take(n)
        forest=take(f)
        allowed=take(a)
        raw=take(2b)
        blocked=NTuple{2,Int}[(raw[2i-1],raw[2i]) for i in 1:b]
        native=(;projection,forest,allowed,blocked)
        native==member_reference(r) || error("Unverified native membership or connection")
        push!(answers,native)
    end
    at==length(wire)+1 || error("Unclaimed member certificate")
    answers
end

function member_quotients!(worker,requests)
    !isnothing(CHANNEL[]) && worker!==CHANNEL[] && error("Missing active member kernel")
    unique_rows=MemberRequest[]
    seen=Dict{MemberRequest,Int}()
    order=Int[]
    for raw in requests
        r=member_request(raw)
        i=get!(seen,r) do
            push!(unique_rows,r)
            length(unique_rows)
        end
        push!(order,i)
    end
    isempty(order) && return MemberProof[]
    proofs=if isnothing(worker)
        member_reference.(unique_rows)
    else
        message=IOBuffer()
        println(message,length(unique_rows))
        for r in unique_rows
            println(message,r.width,' ',length(r.pairs),' ',length(r.excluded))
            isempty(r.pairs) || println(message,join(Iterators.flatten(r.pairs),' '))
            isempty(r.excluded) || println(message,join(r.excluded,' '))
        end
        member_reply(exchange(worker,message,"member_quotients"),unique_rows)
    end
    length(proofs)==length(order) ? proofs : [deepcopy(proofs[i]) for i in order]
end
