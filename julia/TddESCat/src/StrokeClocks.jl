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

# In W/N's reduced form the denominator is the number of exposures in
# a repeat. If N is optimal and g=gcd(W,N), N must be the first feasible
# multiple of g: an earlier multiple would have a strictly shorter repeat.
# Only inspect divisors of W. Do not break ties using the duration's value.
function shortest_stroke(interval)
    (;extent,lower,upper)=interval
    best=typemax(Int)
    selected=nothing
    for a in 1:isqrt(extent)
        extent%a==0 || continue
        for g in (a,extent÷a)
            n=cld(lower,g)*g
            n<=upper || continue
            d=n÷gcd(extent,n)
            if d<best
                best,selected=d,n
            elseif d==best && n!=selected
                selected=nothing
            end
        end
    end
    return (;duration=selected,denominator=best)
end

# A repeating signal can start at a different rounding phase. Retain
# such an explanation when its mean tiles the full extent. Otherwise
# compare integral alternatives, keeping the entire range on the receipt.
function stroke_ranking(loss,interval,simple)
    isnothing(simple) && return nothing
    units,steps=isnothing(simple.period) ? simple.rate :
        (sum(@view loss[1:simple.period]),simple.period)
    units>0 && interval.extent*steps%units!=0 || return nothing
    best=shortest_stroke(interval)
    n=best.duration
    preferred=isnothing(n) ? nothing : fld(2(length(loss)+1)*interval.extent+n,2n)-sum(loss)
    return (;units,steps,best...,preferred)
end

function stroke_prediction(loss,extent;rank_duration=true)
    simple=predicted_tick(loss)
    interval=isnothing(extent) || count(>(0),loss)<2 ? nothing : stroke_interval(loss,extent)
    isnothing(interval) && return (;signal=simple,stroke=nothing)
    certain=interval.least==interval.most
    original=isnothing(simple) ? nothing : simple.next
    ranking=certain || !rank_duration ? nothing : stroke_ranking(loss,interval,simple)
    point=certain ? interval.least : isnothing(ranking) ? nothing : ranking.preferred
    changed=!isnothing(point) && point!=original
    stroke=(;interval...,original,changed,ranking)
    signal=changed ? (;next=point,period=nothing,rate=nothing) : simple
    return (;signal,stroke)
end
