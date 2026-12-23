# Original commands only. No event, response length or result masks cross
# the before_action callback. The replay does not write in the run directory.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))

function replay_effect_tasks(public,limit;on_freeze=nothing,build=T.freeze_effect_task)
    game=pinned_source(public)
    before=nothing
    history=NamedTuple[]
    rows=NamedTuple[]
    pending=Ref{Any}(nothing)
    function prepare(q)
        q.action["id"]==0 && return
        isnothing(pending[]) && before.event["event_id"]==q.before || error("Wrong open commitment")
        input=T.freeze_effect_input(before,q.action)
        work=@timed build(history,before,q.action)
        contract=work.value
        contract.scope==input.scope || error("Wrong frozen input")
        if hasproperty(contract.trace,:tasks)
            for (task,answer) in zip(contract.trace.tasks,contract.relations)
                T.evaluate_effect_task(input,task;chunk=17).relation==answer || error("Chunk-dependent result")
            end
        end
        isnothing(on_freeze) || on_freeze(q,contract)
        pending[]=(;contract,elapsed_ns=round(Int,work.time*1e9),allocated=work.bytes)
    end
    each_receipt(public,limit;before_action=prepare) do entry
        (;event,observation)=entry
        game==observation.game_id || error("Changed game")
        if event["action"]["id"]==0
            empty!(history)
        else
            p=T.receipt_pattern(before,entry)
            forecast=pending[]
            judgment=T.judge_effect_relation(forecast.contract,before,entry,p)
            push!(rows,(;forecast...,judgment))
            if T.receipt_query_boundary(before.observation,observation).history==:continuous
                sample=(;event_id=p.event,before_id=p.before,action=event["action"]["id"],
                    before=last(before.observation.frames),after=last(observation.frames))
                push!(history,(;sample,action=event["action"],effects=(pattern=p,)))
            else
                empty!(history)
            end
            pending[]=nothing
        end
        before=entry
    end
    isnothing(pending[]) || error("Unsettled action")
    return (;game,rows)
end

function export_effect_tasks(args;build=T.freeze_effect_task)
    dest,limit,paths=first(args),parse(Int,args[2]),args[3:end]
    !ispath(dest) && !isempty(paths) && limit>0 || error("Fresh report, positive limit and public paths required")
    images=map(paths) do public
        report=replay_effect_tasks(public,limit;build)
        println((;report.game,actions=length(report.rows),committed=count(r->!isempty(r.contract.relations),report.rows)))
        report
    end
    T.atomic_json(dest,images)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && export_effect_tasks(ARGS)
