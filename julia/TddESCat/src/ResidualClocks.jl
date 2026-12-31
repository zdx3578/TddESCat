# Keep *all* compatible explanations in the bounded language. Collapse
# equal next counts only for this prediction. The number of witnesses and
# the least witness of each class remain separately recoverable for replay.
# No floating point comparisons or extrapolation outside the public prefix.
function clocks(lengths,mode)
    n=length(lengths)
    n>0 && all(>=(0),lengths) || throw(ArgumentError("Invalid residual clock"))
    sums=cumsum(lengths)
    total=last(sums)
    # Values are (# phases, denominator, numerator, first phase).
    rates=Dict{Int,NTuple{4,Int}}()
    periods=Dict{Int,NTuple{2,Int}}()
    least=0
    checked=0
    for d in 1:2n
        # At time zero 0 <= phase < d. The terminal sum narrows the
        # numerator to at most four candidates before any other checks.
        a=max(0,cld(total*d-d+1,n))
        b=fld((total+1)*d-1,n)
        for r in a:b
            checked+=1
            lo,hi=0,d-1
            for t in eachindex(sums)
                residual=sums[t]*d-t*r
                lo,hi=max(lo,residual),min(hi,residual+d-1)
                lo>hi && break
            end
            lo<=hi || continue
            iszero(least) && (least=d)
            # Partition a surviving phase interval at its single possible
            # carry. Do not materialise one candidate per phase.
            for k in (fld((n+1)*r+lo,d)-total):(fld((n+1)*r+hi,d)-total)
                lower=max(lo,(total+k)*d-(n+1)*r)
                upper=min(hi,(total+k+1)*d-(n+1)*r-1)
                count,den,num,phase=get(rates,k,(0,d,r,lower))
                rates[k]=(count+upper-lower+1,den,num,phase)
            end
        end
    end
    shortest=0
    for k in 1:div(n,2)
        all(i->lengths[i]==lengths[i-k],k+1:n) || continue
        iszero(shortest) && (shortest=k)
        value=lengths[n-k+1]
        count,witness=get(periods,value,(0,k))
        periods[value]=(count+1,witness)
    end
    keys_all=sort!(union(collect(keys(rates)),collect(keys(periods))))
    alternatives=NamedTuple[]
    votes=Int[]
    for count in keys_all
        rate=get(rates,count,nothing)
        period=get(periods,count,nothing)
        push!(alternatives,(;count,rate,period))
        if mode=="consensus" || (mode=="rate" && !isnothing(rate) && rate[2]==least) ||
            (mode=="period" && !isnothing(period) && period[2]==shortest)
            push!(votes,count)
        end
    end
    proof=(;limit=2n,checked,least,shortest,disagreement=length(keys_all)>1)
    status=isempty(votes) ? "unresolved_time" : length(votes)==1 ? "defined" : "disagreement"
    (;proof,alternatives,status,count=length(votes)==1 ? only(votes) : nothing)
end
