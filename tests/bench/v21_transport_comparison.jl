# Fresh solver state in both arms. Train and judge only on the historical
# commands. Alternate order within each source so elapsed time is visible
# separately from startup, process scheduling and independent verification.
include(joinpath(@__DIR__,"v21_effect_invention.jl"))

function compare_transport(output,sources;departures=false,motion=false,boundary=false,release=false)
    isempty(sources) && error("Require historical public paths")
    ispath(output) && error("Refusing to replace previous evidence")
    mkdir(output)
    for (i,public) in pairs(sources)
        for (pass,order) in (("first",(false,true)),("repeat",(true,false)))
            for active in order
                name=active ? "transport" : "baseline"
                label="$i-$pass-$name"
                dest=joinpath(output,"$label.json")
                version=Int(active)+(release ? 5 : boundary ? 4 : motion ? 3 : departures ? 2 : 0)
                run=@timed Base.ScopedValues.with(T.EFFECT_TRANSPORT=>(version>0),
                        T.EFFECT_TRANSPORT_GUARDS=>(version>=2),T.EFFECT_DEPARTURES=>(version>=3),
                        T.EFFECT_MOTION=>(version>=4),T.EFFECT_BOUNDARY=>(version>=5)) do
                    replay_effect_invention(public,typemax(Int);verify=true,learn=true,release=version==6)
                end
                payload=version>0 ? merge(run.value,(;effect_transport_version=version)) : run.value
                T.atomic_json(dest,(;payload,elapsed=run.time,allocation=run.bytes))
                println((;label,run.time,run.bytes,actions=length(payload.rows)))
                flush(stdout)
            end
        end
    end
end
if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    release=first(ARGS)=="--release"
    boundary=first(ARGS)=="--boundary"
    motion=first(ARGS)=="--motion"
    departures=first(ARGS)=="--departures"
    (release || boundary || motion || departures) && popfirst!(ARGS)
    compare_transport(first(ARGS),ARGS[2:end];departures,motion,boundary,release)
end
