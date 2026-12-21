# If an initially full stroke is consumed in an integral number of active
# exposures, the cumulative advance t at exposure i is round(i * W / N).
# Intersect the half-open rounding constraints on N, without enumerating
# time steps. The range is conditional on this model, never a countdown.
function stroke_interval(loss,extent)
    extent>0 && !isempty(loss) || return nothing
    lower=1
    upper=typemax(Int)
    total=0
    for (i,n) in pairs(loss)
        n>=0 || return nothing
        total+=n
        total<extent || return nothing
        lower=max(lower,fld(2i*extent,2total+1)+1)
        iszero(total) || (upper=min(upper,fld(2i*extent,2total-1)))
        lower<=upper || return nothing
    end
    iszero(total) && return nothing
    delta(d)=fld(2(length(loss)+1)*extent+d,2d)-total
    return (;extent,lower,upper,least=delta(upper),most=delta(lower))
end

function stroke_prediction(loss,extent)
    simple=predicted_tick(loss)
    interval=isnothing(extent) || count(>(0),loss)<2 ? nothing : stroke_interval(loss,extent)
    isnothing(interval) && return (;signal=simple,stroke=nothing)
    # Only replace a point forecast on which every possible duration
    # agrees. A wider range remains an explicit ambiguity on the receipt.
    certain=interval.least==interval.most
    original=isnothing(simple) ? nothing : simple.next
    changed=certain && interval.least!=original
    stroke=(;interval...,original,changed)
    signal=changed ? (;next=interval.least,period=nothing,rate=nothing) : simple
    return (;signal,stroke)
end
