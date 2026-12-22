include("OriginForecasts.jl")

# Per-run cost evidence. Only the first observation in a confirmation
# group feeds a window. Prices learned in a window cannot change it.
origin_price_history()=(;groups=Set{String}(),partial=Dict{String,Vector{NamedTuple}}(),
    closed=Dict{String,NamedTuple}())

function origin_machine()
    return (;machine=Sys.MACHINE,cpu=Sys.CPU_NAME,julia=string(VERSION),threads=Threads.nthreads(),
        optimization=Int(Base.JLOptions().opt_level),word=Sys.WORD_SIZE)
end

struct OriginPricing
    history::typeof(origin_price_history())
    group::Union{String,Nothing}
    eligible::Bool
    window::Int
    machine::typeof(origin_machine())
    stamp::String
    probes::Set{String}
    version::Int
end

function origin_context(history,group;machine=origin_machine(),version=2)
    version===2 || version===ORIGIN_FORECAST_VERSION || error("Unknown origin price protocol")
    eligible=!isnothing(group) && !(group in history.groups)
    window=1+div(length(history.groups),5)
    return OriginPricing(history,group,eligible,window,machine,semantic_hash(machine),Set{String}(),version)
end

function origin_shape(prefix,self,cold)
    novel=count(iszero,prefix)
    return (;inputs=length(prefix),retained=length(prefix)-novel,maintenance=novel,self,cold)
end

function origin_price_key(stamp,shape)
    return string(stamp,'/',shape.inputs,'/',shape.retained,'/',Int(shape.self),'/',Int(shape.cold))
end

function origin_quote(pricing,shape)
    key=origin_price_key(pricing.stamp,shape)
    history=get(pricing.history.closed,key,nothing)
    windows=isnothing(history) ? 0 : history.windows
    direction=isnothing(history) ? :unknown : history.direction
    status=if shape.retained==0
        :no_prior
    elseif !pricing.eligible
        :dependent_group
    elseif windows<2
        :need_windows
    elseif direction==:mixed
        :unstable
    else
        :stable
    end
    # Incomparable requests retain the declared, independently valid route.
    path=shape.retained==0 || (status==:stable && direction==:base) ? :base : :reuse
    # Price probes are separate from the paid semantic query. Within each
    # window compare only the first independent encounter of each shape.
    probe=if shape.retained==0
        :no_earlier_read
    elseif !pricing.eligible
        :dependent_group
    elseif haskey(pricing.history.partial,key) || key in pricing.probes
        :already_measured
    else
        :measure
    end
    estimate=(;key,shape,status,windows,direction,path,probe,last=isnothing(history) ? nothing : history.window)
    return pricing.version==2 ? estimate : forecast_origin(pricing,estimate,history)
end

# The sum of the middle two values is twice the median. Keep nanosecond
# prices integral including ties, and avoid weighting a window by its size.
function twice_origin_median(xs)
    sort!(xs)
    n=length(xs)
    return Base.Checked.checked_add(xs[(n+1)÷2],xs[(n+2)÷2])
end

function summarize_origin_window(key,window,rows,prior)
    delta=twice_origin_median([x.delta_twice_ns for x in rows])
    local_direction=delta>0 ? :base : delta<0 ? :reuse : :mixed
    direction=isnothing(prior) || prior.direction==local_direction ? local_direction : :mixed
    windows=isnothing(prior) ? 1 : prior.windows+1
    return (;key,window,windows,direction,local_direction,median_delta_fourfold_ns=delta,
        groups=length(rows),calls=sum(x.calls for x in rows),scope=:completed_pairs,
        base_max_ns=maximum(x.base_max_ns for x in rows),reuse_max_ns=maximum(x.reuse_max_ns for x in rows),
        base_max_bytes=maximum(x.base_max_bytes for x in rows),reuse_max_bytes=maximum(x.reuse_max_bytes for x in rows))
end

function origin_pair_price(call)
    # Charge shared monitoring and index maintenance to either hypothetical
    # delivery. The physical receipt pays these intervals only once.
    chosen=call.active.frozen.path==:base
    other=call.comparison
    function price(lookup,arm)
        return (;ns=lookup.elapsed_ns+arm.elapsed_ns+call.maintenance.elapsed_ns+call.monitor.elapsed_ns,
            bytes=lookup.allocated+arm.allocated+call.maintenance.allocated+call.monitor.allocated)
    end
    primary=price(call.selection,call.active)
    passive=price(other.passive_lookup,other.passive)
    return chosen ? (;base=primary,reuse=passive) : (;base=passive,reuse=primary)
end

function close_origin_prices!(context,calls)
    (;history,group,window,eligible,machine)=context
    closed=NamedTuple[]
    graded=NamedTuple[]
    if eligible
        push!(history.groups,group)
        buckets=Dict{String,Vector{NamedTuple}}()
        for call in calls
            call.comparison.status==:same_witness || continue
            pair=origin_pair_price(call)
            push!(get!(Vector{NamedTuple},buckets,call.estimate.key),pair)
            if context.version==ORIGIN_FORECAST_VERSION
                call.estimate.probe==:measure || error("Unissued origin comparison")
                push!(graded,settle_origin_forecast(call,pair))
            end
        end
        # Each group contributes once per stratum even with many derived
        # bindings. Keep the paired difference, not two unrelated medians.
        for (key,pairs) in buckets
            diff=twice_origin_median([x.reuse.ns-x.base.ns for x in pairs])
            row=(;delta_twice_ns=diff,calls=length(pairs),
                base_max_ns=maximum(x.base.ns for x in pairs),reuse_max_ns=maximum(x.reuse.ns for x in pairs),
                base_max_bytes=maximum(x.base.bytes for x in pairs),reuse_max_bytes=maximum(x.reuse.bytes for x in pairs))
            push!(get!(Vector{NamedTuple},history.partial,key),row)
        end
        if length(history.groups)%5==0
            for key in sort!(collect(keys(history.partial)))
                prior=get(history.closed,key,nothing)
                summary=summarize_origin_window(key,window,history.partial[key],prior)
                if context.version==ORIGIN_FORECAST_VERSION
                    row=only(history.partial[key])
                    row.calls==1 || error("Duplicate origin price")
                    summary=merge(summary,(period=origin_period(window,row,prior),))
                end
                history.closed[key]=summary
                push!(closed,summary)
            end
            empty!(history.partial)
        end
    end
    result=(;machine,window,eligible,closed)
    return context.version==2 ? result : merge(result,(;graded))
end
