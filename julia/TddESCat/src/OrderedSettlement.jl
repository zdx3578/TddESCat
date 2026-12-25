# Compare every publicly visible image and every transition. Passing
# the net test alone never establishes a claim about the intermediate path.
function first_returns(initial,windows)
    returned=Dict{Address,Int}()
    for (i,rows) in pairs(windows), (x,y,_,b) in rows
        b==initial[y+1,x+1] && get!(returned,(x,y),i)
    end
    Set((x,y,k) for ((x,y),k) in returned)
end

function settle_ordered(order,initial,frames,pattern)
    boundary=pattern.boundary
    actual=length(frames)
    boundary==:continuous || return (;status=:boundary,actual)
    all(f->size(f)==size(initial),frames) && !isempty(frames) || error("unaligned receipt")
    expected=order.count
    missing=isnothing(expected) ? nothing : max(0,actual-expected)
    extra=isnothing(expected) ? nothing : max(0,expected-actual)
    actual==length(pattern.windows) || error("lost observed phase")
    returns=first_returns(initial,pattern.windows)
    extent=(;actual,expected,missing,extra,returns=length(returns))
    isempty(order.windows) && return (;status=:unknown,extent...)
    expected==length(order.windows) || error("incomplete ordered prediction")
    matched=transitions=0
    first_error=site=nothing
    function inspect(i,_,after)
        window=order.windows[i]
        image=after.pixels
        all(after.known) || error("incomplete closed phase")
        if i<=actual
            observed=frames[i]
            matched+=observed==image
            transitions+=pattern.windows[i]==window
            if isnothing(first_error) && observed!=image
                first_error=i
                z=findfirst(k->image[k]!=observed[k],CartesianIndices(image))
                site=(z[2]-1,z[1]-1,Int(image[z]),Int(observed[z]))
            end
        end
    end
    path=walk_claims(initial,order_claims(order.windows);visit=inspect)
    path.duration==expected || error("missing ordered termination")
    if isnothing(first_error) && expected!=actual
        first_error=min(expected,actual)+1
    end
    proposed=first_returns(initial,order.windows)
    hits=length(intersect(proposed,returns))
    exact=isnothing(first_error)
    (;status=:scored,extent...,exact,matched,transitions,first_error,site,
        endpoint=path.endpoint.changes==pattern.endpoint,returned=hits,
        missed_returns=length(returns)-hits,false_returns=length(proposed)-hits)
end
