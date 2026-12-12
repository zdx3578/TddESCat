# The process-wide compiler and GC counters can overlap. Only the monotonic
# samples measure elapsed time. Never subtract these counters from wall time.
mutable struct OnlineStartup
    samples::Vector{NTuple{4,UInt64}}
    active::Bool
end
const ONLINE_STARTUP = Base.ScopedValues.ScopedValue{Union{Nothing,OnlineStartup}}(nothing)

function record_startup_point!()
    meter=ONLINE_STARTUP[]
    isnothing(meter) && return
    compile,recompile=Base.cumulative_compile_time_ns()
    push!(meter.samples,(time_ns(),compile,recompile,Base.gc_time_ns()))
    return
end

function stop_startup!(meter)
    if meter.active
        Base.cumulative_compile_timing(false)
        meter.active=false
    end
end

# Keep the precompiled run_online! signature unchanged. A resumption never
# starts a second meter and cannot attest to the cold launch of the first one.
function with_startup_measurement(f)
    meter=OnlineStartup(NTuple{4,UInt64}[],false)
    sizehint!(meter.samples,5)
    Base.ScopedValues.with(ONLINE_STARTUP=>meter) do
        Base.cumulative_compile_timing(true)
        meter.active=true
        try
            record_startup_point!()
            return f()
        finally
            stop_startup!(meter)
        end
    end
end

function finish_startup!(manifest)
    meter=ONLINE_STARTUP[]
    isnothing(meter) && return nothing
    record_startup_point!()
    stop_startup!(meter)
    invoke,online,recorded,initializing,settled=meter.samples
    return (;version=1,manifest,invoke,online,recorded,before_checkpoint=initializing,settled)
end
