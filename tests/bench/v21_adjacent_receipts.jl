#= Replay public SDK receipts through production ingestion and forecast binding.
This checks the recorded decisions. It never dispatches a substitute command.
Usage: julia --project=julia/TddESCat tests/bench/v21_adjacent_receipts.jl <capture>
=#
using TddESCat
import TddESCat: AdjacentEffects, PublicObservation, PublicTrial, OnlineKnowledge, matrix_frame,
    receipt_pattern, observed_effects, motion_example, receipt_query_boundary, refresh_adjacent!,
    adjacent_commitment, adjacent_settlement, pack_cognition, unpack_cognition, parse_json, JSON

function public_action(command)
    action=Dict{String,Int}("id"=>first(command))
    first(command)==6 && merge!(action,Dict("x"=>command[2],"y"=>command[3]))
    action
end

function check_file(path)
    game=first(split(basename(path),"."))
    memory=AdjacentEffects.Memory()
    knowledge=OnlineKnowledge()
    prior=nothing
    issued=nothing
    ticket=nothing
    last_score=nothing
    forecasts=checked=rebuilt=windows=0
    command=(0,-1,-1)
    open(`gzip -dc $path`,"r") do stream
        for line in eachline(stream)
            event=parse_json(line)
            kind,number,value=event["kind"],event["number"],event["value"]
            if kind=="reset"
                empty!(knowledge.trials)
                AdjacentEffects.boundary!(memory)
                command=(0,-1,-1)
                issued=nothing
                prior=nothing
            elseif kind=="dispatch"
                isnothing(issued) && !isnothing(prior) || error("wrong action order")
                issued=value
                command=Tuple(Int.(value["action"]))
                refresh_adjacent!(memory,knowledge,prior.event["event_id"])
                frame=last(prior.observation.frames)
                commands=AdjacentEffects.Command[Tuple(Int.(key)) for key in value["route"]["commands"]]
                proposal=AdjacentEffects.choose(memory,frame,commands)
                proposal.forecast.command==command || error("replayed proposal differs")
                ticket=adjacent_commitment(memory,prior,public_action(command),proposal,:sdk_stream)
                parse_json(JSON.json(ticket.forecast))==value["forecast"] || error("changed prefix forecast")
                forecasts+=1
                if !isempty(ticket.forecast.edits) && rebuilt==0
                    recovered=unpack_cognition(parse_json(JSON.json(pack_cognition(ticket))))
                    JSON.json(recovered)==JSON.json(ticket) || error("checkpoint mismatch")
                    ticket=recovered
                    fresh=AdjacentEffects.Memory()
                    refresh_adjacent!(fresh,knowledge,prior.event["event_id"])
                    JSON.json(AdjacentEffects.freeze(fresh,frame,command))==JSON.json(ticket.forecast) ||
                        error("rebuilt forecast differs")
                    rebuilt+=1
                end
            elseif kind=="receipt"
                action=public_action(command)
                action["id"]==value["action_input"]["id"] || error("command not echoed")
                # Use the file as the session boundary. A local event sequence is
                # only a provenance reference and is not passed as a feature.
                observation=PublicObservation(game,basename(path),matrix_frame.(value["frame"]),
                    value["state"],value["levels_completed"],value["win_levels"],
                    action,Int.(value["available_actions"]),value["full_reset"])
                entry=(;observation,event=Dict("event_id"=>string(number),
                    "before_ref"=>isnothing(prior) ? nothing : prior.event["event_id"]))
                if !isnothing(prior)
                    !isnothing(issued) || error("unissued action")
                    pattern=receipt_pattern(prior,entry)
                    boundary=receipt_query_boundary(prior.observation,observation)
                    last_score=adjacent_settlement(ticket,prior,entry,pattern,boundary)
                    windows+=length(pattern.windows)
                    if boundary.history==:continuous
                        effects=observed_effects(prior,entry)
                        trial=PublicTrial(motion_example(prior,entry),action,effects)
                        push!(knowledge.trials,trial)
                    else
                        empty!(knowledge.trials)
                        AdjacentEffects.boundary!(memory)
                    end
                end
                prior=entry
            elseif kind=="settlement" && !isnothing(issued)
                (last_score.status=="settled")==value["continuous"] || error("boundary mismatch")
                if value["continuous"]
                    for field in (:hits,:predicted,:changed,:exact,:covered,:phase_hits,:phase_claims)
                        getproperty(last_score,field)==value[String(field)] || error("settlement mismatch")
                    end
                end
                checked+=1
                issued=nothing
            end
        end
    end
    isnothing(issued) && checked==forecasts || error("incomplete capture")
    (;game,forecasts,checked,rebuilt,windows)
end

function check_directory(directory)
    summary=parse_json(read(joinpath(directory,"summary.json"),String))
    summary["complete"]==summary["required"]==25 || error("missing game")
    files=sort(filter(path->endswith(path,".jsonl.gz"),readdir(directory;join=true)))
    length(files)==25 || error("capture size")
    rows=map(files) do path
        result=check_file(path)
        println(JSON.json(result))
        flush(stdout)
        result
    end
    total=sum(row.checked for row in rows)
    total==summary["issued"] || error("missing settlements")
    println(JSON.json((;games=length(rows),total,restores=sum(row.rebuilt for row in rows),
        windows=sum(row.windows for row in rows))))
end
check_directory(only(ARGS))
