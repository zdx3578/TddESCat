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

# Rebuild from an independent prefix. The lifted role slots use only
# incidence, never pixel values. Withdrawal below is a test perturbation,
# not another observation or a paid intervention.
function witness_replay(trace,output,contracts,joined,reference)
    slots=Dict{Int,Int}()
    slot(v)=get!(slots,v,length(slots))
    roles=[(slot(u),slot(v)) for (u,v) in joined.roles]
    w=N.CHANNEL[]
    wire=T.AdjacentEffects.action_number("wire_schedule")
    before=w.kernel.traffic[wire]
    after_join=w.kernel.sequence
    started=time_ns()
    empty!(trace.counters)
    actual=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        T.bound_effect_program(output,contracts,joined,roles)
    end
    ns=time_ns()-started
    traffic=w.kernel.traffic[wire].-before
    # Recompute the schedule independently. Also execute the original
    # wires in declaration order to compare the entire ordered trace.
    offline=Base.ScopedValues.with(N.CHANNEL=>nothing) do
        T.bound_effect_program(output,contracts,reference,roles)
    end
    graph=actual.proof.graph
    recorded=T.run_relation_diagram(graph,only(reference.binding.rows))
    @assert actual.proof==offline.proof && actual.proof.result==T.response_digest(recorded)
    @assert T.render_term.(actual.terms)==T.render_term.(offline.terms)
    @assert length(graph.outputs)==length(contracts) && recorded.reads==reduce(vcat,collect.(roles))
    @assert trace.counters["role_port_fetches"]==length(slots)
    @assert trace.counters["role_port_reuses"]==length(recorded.reads)-length(slots)
    withdrawn=length(contracts)>1
    if withdrawn
        part=contracts[1:end-1]
        target=(;output.event_id,output.before_id,output.action,output.frame_before,output.frame_after,
                 effects=output.effects[1:end-1])
        rejected=try
            T.bound_effect_program(target,part,joined,roles[1:end-1])
            false
        catch e
            e isa ArgumentError || rethrow()
            true
        end
        @assert rejected
        restored=T.join_effect_roles(part)
        @assert restored.status==:bound && restored.binding.reads==getproperty.(part,:ref)
        @assert Set(keys(restored.vertices))==Set(p.ref for c in part for p in c.ports)
        reduced=T.bound_effect_program(target,part,restored,roles[1:end-1])
        replay=T.run_relation_diagram(reduced.proof.graph,only(restored.binding.rows))
        @assert replay.value==recorded.value[1:end-1] && replay.reads==recorded.reads[1:end-2]
        @assert T.render_term.(reduced.terms)==T.render_term.(actual.terms[1:end-1])
    end
    (;outputs=length(contracts),withdrawn,proof=T.semantic_hash(actual.proof),
        ns,traffic,counters=copy(trace.counters),after_join,after_replay=w.kernel.sequence,
        session_digits=ndigits(w.kernel.session))
end

function verify()
    w=N.CHANNEL[]
    extra=length(ARGS)==2 && ARGS[2]=="--handoffs"
    length(ARGS)==1 || extra || error("Pass TRACE_DIR [--handoffs]")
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
        report=(;game,archive,number,result.status,interfaces=length(contracts),result.binding.work,
            rows=length(result.binding.rows),traffic,pushout=w.kernel.traffic[pushout].-span,counters=copy(trace.counters),
            sources=T.semantic_hash([result.binding.reads,result.binding.rows]))
        if extra
            handoff=witness_replay(trace,effects,contracts,result,ref)
            report=merge(report,(;handoff))
        end
        println(JSON.json(report))
        flush(stdout)
    end
end
N.with_backend(verify,N.contract())
