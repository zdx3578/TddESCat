# Fresh solver state in both arms. Train and judge only on the historical
# commands. Alternate order within each source so elapsed time is visible
# separately from startup, process scheduling and independent verification.
include(joinpath(@__DIR__,"v21_effect_invention.jl"))

function compare_transport(output,sources)
    isempty(sources) && error("Require historical public paths")
    ispath(output) && error("Refusing to replace previous evidence")
    mkdir(output)
    for (i,public) in pairs(sources)
        for (pass,order) in (("first",(false,true)),("repeat",(true,false)))
            for active in order
                name=active ? "transport" : "baseline"
                label="$i-$pass-$name"
                dest=joinpath(output,"$label.json")
                run=@timed Base.ScopedValues.with(T.EFFECT_TRANSPORT=>active) do
                    replay_effect_invention(public,typemax(Int);verify=true,learn=true)
                end
                payload=active ? merge(run.value,(;effect_transport_version=1)) : run.value
                T.atomic_json(dest,(;payload,elapsed=run.time,allocation=run.bytes))
                println((;label,run.time,run.bytes,actions=length(payload.rows)))
                flush(stdout)
            end
        end
    end
end
abspath(PROGRAM_FILE)==abspath(@__FILE__) && compare_transport(first(ARGS),ARGS[2:end])
