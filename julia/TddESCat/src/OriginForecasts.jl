# A window contributes at most the first independent call of each shape.
# Keep the permanent running disagreement as well as a new, contiguous
# series. A gap, a tie or a conflict cannot carry voting strength forward.
const ORIGIN_FORECAST_VERSION=3

function price_preference(delta_ns,delta_bytes)
    iszero(delta_ns) && iszero(delta_bytes) && return :tie
    delta_ns>=0 && delta_bytes>=0 && return :base
    delta_ns<=0 && delta_bytes<=0 && return :reuse
    return :tradeoff
end

function origin_period(window,row,prior)
    n=row.reuse_max_ns-row.base_max_ns
    b=row.reuse_max_bytes-row.base_max_bytes
    preference=price_preference(n,b)
    if !isnothing(prior) && prior.window+1==window && preference in (:base,:reuse) &&
            prior.period.preference==preference
        r=prior.period
        # Score the two forecasts issued by the *previous* window.
        # A change of era discards their authority, not their receipts.
        midpoint_error=abs(2*n-r.lower_ns-r.upper_ns)
        last_error=2*abs(n-r.last_ns)
        return (;preference,r.start,windows=r.windows+1,
            mid_loss=r.mid_loss+midpoint_error,last_loss=r.last_loss+last_error,
            mid_worst=max(r.mid_worst,midpoint_error),last_worst=max(r.last_worst,last_error),
            lower_ns=min(r.lower_ns,n),upper_ns=max(r.upper_ns,n),
            lower_bytes=min(r.lower_bytes,b),upper_bytes=max(r.upper_bytes,b),
            base_peak=max(r.base_peak,row.base_max_ns),reuse_peak=max(r.reuse_peak,row.reuse_max_ns),last_ns=n)
    end
    return (;preference,start=window,windows=1,mid_loss=0,last_loss=0,mid_worst=0,last_worst=0,
        lower_ns=n,upper_ns=n,lower_bytes=b,upper_bytes=b,
        base_peak=row.base_max_ns,reuse_peak=row.reuse_max_ns,last_ns=n)
end

function forecast_origin(pricing,estimate,history)
    !isnothing(history) && history.window>=pricing.window && error("Noncausal origin cost")
    recent=!isnothing(history) && history.window+1==pricing.window
    prior=recent ? history.period : nothing
    midpoint=!isnothing(prior) && prior.mid_loss<prior.last_loss
    margin=isnothing(prior) ? nothing : 2*min(abs(prior.lower_ns),abs(prior.upper_ns))-
        (midpoint ? prior.mid_worst : prior.last_worst)
    status=if estimate.status in (:no_prior,:dependent_group)
        estimate.status
    elseif isnothing(history)
        :need_windows
    elseif !recent
        :stale
    elseif prior.preference ∉ (:base,:reuse)
        :incomparable
    elseif prior.windows<2
        :need_windows
    elseif margin<=0
        :unresolved_cost
    else
        :stable
    end
    path=estimate.shape.retained==0 || status==:stable && prior.preference==:base ? :base : :reuse
    # Preserve every issuance's decision, but publish the prediction
    # interval only on the probe that will actually settle it.
    forecast=estimate.probe==:measure && !isnothing(prior) ?
        merge(prior,(;estimator=midpoint ? :midpoint : :last)) : nothing
    return merge(estimate,(;status,path,forecast,margin_twice_ns=margin))
end

function settle_origin_forecast(call,pair)
    e=call.estimate
    predicted=e.forecast
    delta_ns=pair.reuse.ns-pair.base.ns
    delta_bytes=pair.reuse.bytes-pair.base.bytes
    measured=price_preference(delta_ns,delta_bytes)
    chosen=e.path==:base ? pair.base : pair.reuse
    regret_ns=chosen.ns-min(pair.base.ns,pair.reuse.ns)
    baseline_ns=max(0,delta_ns)
    observed=(;call.slot,measured,delta_ns,delta_bytes,regret_ns,baseline_ns)
    isnothing(predicted) && return (;observed...,status=:unknown)
    prior=predicted
    outside=!(prior.lower_ns<=delta_ns<=prior.upper_ns && prior.lower_bytes<=delta_bytes<=prior.upper_bytes)
    upper=chosen.ns>(e.path==:base ? prior.base_peak : prior.reuse_peak)
    # Integral twice-errors retain interval midpoints and odd nanoseconds.
    absolute_twice_ns=abs(2*delta_ns-prior.lower_ns-prior.upper_ns)
    last_twice_ns=2*abs(delta_ns-prior.last_ns)
    status=e.status!=:stable ? :monitor : measured==prior.preference ? :supported : :contradicted
    selected_twice_ns=prior.estimator==:last ? last_twice_ns : absolute_twice_ns
    return (;observed...,status,outside,upper,absolute_twice_ns,last_twice_ns,selected_twice_ns)
end
