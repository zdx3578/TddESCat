# Pure interface reconstruction on adjacent historical observations.
# Labels here are archive ordinals, never dispatch or causal authority.
using TddESCat
import JSON
const T=TddESCat
const N=T.NativeActionCategory

function entry(game,id,previous,number)
    row=T.parse_json(readline())
    command=row["action_input"]
    action=Dict("id"=>Int(command["id"]))
    if action["id"]==6
        for k in ("x","y")
            action[k]=Int(command["data"][k])
        end
    end
    frames=[permutedims(reshape(hex2bytes(readline()),64,64)) for _ in 1:row["frames"]]
    observation=T.PublicObservation(game,"archive",frames,row["state"],row["levels_completed"],
        row["win_levels"],action,row["available_actions"],row["full_reset"])
    event=Dict("event_id"=>id,"before_ref"=>previous,"sequence"=>number,"action"=>action,
               "command_ref"=>"c-"*id,"response_blob"=>"r-"*id,"completion"=>"confirmed")
    (;event,observation)
end

function verify()
    w=N.CHANNEL[]
    trace=T.ExecutionTrace(T.RunStore(ARGS[1]))
    joins=T.AdjacentEffects.action_number("join_support")
    pushout=T.AdjacentEffects.action_number("role_pushout")
    while !eof(stdin)
        game,step,prev,archive=String.(split(readline()))
        number=parse(Int,step)
        firstone=entry(game,"f-"*prev,nothing,number)
        lastone=entry(game,"t-"*step,"f-"*prev,number+1)
        facts=T.observed_effects(firstone,lastone)
        effects,ports=T.local_effect_projection(facts)
        contracts=T.observed_effect_interfaces(effects)
        if isempty(contracts)
            println(JSON.json((;game,archive,number,status="empty")))
            continue
        end
        before=w.kernel.traffic[joins]
        span=w.kernel.traffic[pushout]
        empty!(trace.counters)
        result=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            T.join_effect_roles(contracts)
        end
        ref=Base.ScopedValues.with(N.CHANNEL=>nothing) do
            T.join_effect_roles(contracts)
        end
        result==ref && T.order_binding_equal(result.binding.rows,ref.binding.rows) || error("Different join $game/$number")
        traffic=w.kernel.traffic[joins].-before
        @assert first(traffic)==1 && result.binding.reads==getproperty.(contracts,:ref)
        println(JSON.json((;game,archive,number,result.status,interfaces=length(contracts),result.binding.work,
            rows=length(result.binding.rows),traffic,pushout=w.kernel.traffic[pushout].-span,trace.counters,
            sources=T.semantic_hash([result.binding.reads,result.binding.rows]))))
        flush(stdout)
    end
end
N.with_backend(verify,N.contract())
