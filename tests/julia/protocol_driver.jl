using TddESCat
import JSON

function crash_hook(op)
    stage = get(op, "crash_at", nothing)
    return (reached, _) -> if string(reached) == stage
        ccall(:_exit, Cvoid, (Cint,), 79)
    end
end

if length(ARGS) == 2 && first(ARGS) == "--replay"
    println(JSON.json(with_run(replay_run!, last(ARGS))))
else
    for run in JSON.parsefile(only(ARGS))
        cfg = load_run_config(run["config"])
        with_run(run["public"]) do store
            rec = Recorder(store, cfg)
            for op in run["ops"]
                name = op["op"]
                hook = crash_hook(op)
                if name == "open"
                    open_scorecard!(rec; hook)
                elseif name == "reset"
                    reset!(rec, op["game_id"]; hook)
                elseif name == "action"
                    x, y = get(op, "x", nothing), get(op, "y", nothing)
                    if haskey(op, "origin_x")
                        x, y = screen_click(x, y; origin_x=op["origin_x"], origin_y=op["origin_y"])
                    end
                    if get(op, "future_read", false)
                        prediction = (before_ref=rec.before_ref, payload=Dict(
                            "action"=>Dict("id"=>op["id"]), "event_reads"=>[rec.before_ref, "future-event"]))
                        rejected = try
                            submit_action!(rec, op["id"]; x, y, hook, prediction)
                            false
                        catch error
                            error isa ArgumentError && occursin("future evidence", error.msg) || rethrow()
                            true
                        end
                        rejected || error("A future read reached the network")
                    else
                        submit_action!(rec, op["id"]; x, y, hook)
                    end
                elseif name == "close"
                    close_scorecard!(rec)
                else
                    error("Invalid test operation")
                end
            end
            trace = recover_run(store)
            refs = [row.event["event_id"] for row in trace]
            rec.confirmed_refs == refs || error("Live confirmed order differs from replay")
            if !isempty(refs)
                reference = first(refs)
                probe = (rule=(training_event=reference,),
                    condition=TddESCat.GuardSearch([TddESCat.HistorySuffix([1,2])],
                        String[],String[],String[],true,true,1),
                    port_conditions=Dict(),counterexamples=String[])
                expected = sort!(unique([last(refs);reference;last(refs,min(length(refs),2))]))
                TddESCat.recovery_reads(rec,probe) == expected || error("History reads differ from replay")
            end
        end
    end
end
