#= Stream a Public25 capture through the current TddESCat package.
The issued command is fixed. A new proposal is measured but never dispatched.
Neither the old forecast nor its success label is an input or a correctness oracle.
Usage: julia --project=julia/TddESCat tests/bench/v21_adjacent_receipts.jl <capture>
For a sealed cohort with no menu log, use --issued-only <public.jsonl.gz> ...
Use --historical-commitments <public.jsonl.gz> ... to retain the complete recorded choice set.
This mode verifies the actual public action and emits its forecast before settlement.
It does not evaluate proposal choice.
=#
using TddESCat
import TddESCat: NativeActionCategory, AdjacentEffects, PublicObservation, PublicTrial, OnlineKnowledge, matrix_frame,
    receipt_pattern, observed_effects, motion_example, receipt_query_boundary, refresh_adjacent!,
    adjacent_commitment, adjacent_settlement, pack_cognition, unpack_cognition, parse_json, JSON

function public_action(command)
    action=Dict{String,Int}("id"=>first(command))
    first(command)==6 && merge!(action,Dict("x"=>command[2],"y"=>command[3]))
    action
end

function legal_command(raw,menu)
    length(raw)==3 && all(value->value isa Int,raw) || error("invalid command")
    action,column,row=raw
    1<=action<=7 && action in menu || error("command outside the public menu")
    if action==6
        0<=column<=63 && 0<=row<=63 || error("invalid screen coordinate")
    else
        column==row == -1 || error("unexpected action parameters")
    end
    (action,column,row)
end

# Verify the actual public frames directly, independently of the solver's
# differences, phase indexing and settle routine. A missing phase cannot hit.
function verify_windows(pattern,initial,frames)
    length(pattern.windows)==length(frames)>0 || error("wrong window count")
    earlier=initial
    for (window,frame) in zip(pattern.windows,frames)
        window.after_size==size(frame) || error("wrong frame extent")
        if window.alignment==:aligned
            size(earlier)==size(frame)==window.before_size || error("invalid alignment")
            restored=copy(earlier)
            length(window.edits)%4==0 || error("truncated window")
            for offset in 1:4:length(window.edits)
                column,row,old,new=ntuple(index->Int(window.edits[offset+index-1]),4)
                old!=new && earlier[row+1,column+1]==restored[row+1,column+1]==old ||
                    error("duplicate or stale write")
                restored[row+1,column+1]=new
            end
            restored==frame || error("lost intermediate change")
        else
            isempty(window.edits) || error("unaligned writes")
        end
        earlier=frame
    end
end

function verify_score(forecast,initial,frames,score)
    claimed=Set{NTuple{3,Int}}()
    predicted=hits=phase_claims=phase_hits=0
    for (phase,column,row,old,new) in forecast.edits
        address=(phase,column,row)
        phase>=0 && old!=new && !(address in claimed) || error("invalid forecast")
        push!(claimed,address)
        if phase==0
            predicted+=1
            initial[row+1,column+1]==old || error("wrong predicted starting value")
            hits+=last(frames)[row+1,column+1]==new
        else
            phase_claims+=1
            phase>length(frames) && continue
            earlier=phase==1 ? initial : frames[phase-1]
            phase_hits+=(earlier[row+1,column+1]==old && frames[phase][row+1,column+1]==new)
        end
    end
    changed=count(initial .!= last(frames))
    covered=predicted>0 || forecast.expects_empty
    exact=covered && changed==predicted==hits
    independent=(;changed,covered,exact,predicted,hits,missed=changed-hits,wrong=predicted-hits,
        phase_claims,phase_hits,windows=length(frames))
    for field in keys(independent)
        getproperty(score,field)==independent[field] || error("public recount differs at $field")
    end
    independent
end

function prefix_ticket(memory,knowledge,prior,commands,command)
    refresh_adjacent!(memory,knowledge,prior.event["event_id"])
    proposal=AdjacentEffects.choose(memory,last(prior.observation.frames),commands)
    proposal.route.proposal==proposal.forecast.command==commands[proposal.index] ||
        error("proposal binding differs")
    ticket=adjacent_commitment(memory,prior,public_action(command),proposal,:sdk_stream;archive=knowledge)
    ticket.forecast.command==command && !ticket.adopted || error("replay changed the issued command")
    all(source->source in memory.seen || source in memory.generated.reads,ticket.reads) || error("read outside the observed prefix")
    if first(command)==7
        isempty(ticket.forecast.edits) && !ticket.forecast.expects_empty || error("unisolated ACTION7")
    end
    ticket
end

function close_domain!(knowledge)
    isempty(knowledge.trials) && return
    # As in the online owner, a closed domain can witness experience.
    # It cannot feed the previous action or any current temporal reads.
    id=length(knowledge.trial_archive)+1
    knowledge.trial_archive[(id,)]=copy(knowledge.trials)
    empty!(knowledge.trials)
end

function check_file(path;issued_only=false,emit_ticket=issued_only)
    game=first(split(basename(path),"."))
    memory=AdjacentEffects.Memory(;solve=NativeActionCategory.solve)
    knowledge=OnlineKnowledge()
    prior=ticket=last_score=nothing
    level=nothing
    stage=:start
    forecasts=checked=rebuilt=windows=resets=clicks=isolated=proposed_different=0
    restored_active=false
    totals=Dict(field=>0 for field in (:continuous,:nonempty,:exact_nonempty,:changed,:hits,
        :predicted,:wrong,:missed,:covered,:exact,:phase_claims,:phase_hits))
    command=(0,-1,-1)
    open(`gzip -dc $path`,"r") do stream
        for line in eachline(stream)
            event=parse_json(line)
            kind,number,value=event["kind"],event["number"],event["value"]
            if kind=="reset"
                (stage==:start || (stage==:ready && prior.observation.state=="GAME_OVER")) &&
                    number==checked || error("misplaced reset")
                AdjacentEffects.boundary!(memory;retain_level=true)
                command=(0,-1,-1)
                prior=nothing
                resets+=1
                stage=:receipt
            elseif kind=="dispatch"
                stage==:ready && prior.observation.state=="NOT_FINISHED" && number==checked+1 ||
                    error("wrong action order")
                menu=prior.observation.available_actions
                command=legal_command(value["action"],menu)
                if issued_only
                    haskey(value,"sealed") && !haskey(value,"route") || error("unexpected sealed dispatch")
                end
                recorded=issued_only ? [value["action"]] : value["route"]["commands"]
                commands=AdjacentEffects.Command[legal_command(key,menu) for key in recorded]
                command in commands && allunique(commands) || error("invalid recorded menu")
                # Nothing after this dispatch has been parsed. Recreate the same
                # truncated prefix from trials with no live index or future labels.
                ticket=prefix_ticket(memory,knowledge,prior,commands,command)
                proposed_different+=ticket.route.proposal!=command
                active=!isempty(ticket.forecast.edits)
                if rebuilt==0 || (active && !restored_active)
                    recovered=unpack_cognition(parse_json(JSON.json(pack_cognition(ticket))))
                    JSON.json(recovered)==JSON.json(ticket) || error("checkpoint mismatch")
                    fresh=AdjacentEffects.Memory(;solve=NativeActionCategory.solve)
                    replay=prefix_ticket(fresh,knowledge,prior,commands,command)
                    JSON.json(replay)==JSON.json(recovered) || error("rebuilt prefix differs")
                    ticket=recovered
                    memory=fresh
                    rebuilt+=1
                    restored_active|=active
                end
                if emit_ticket
                    image=last(prior.observation.frames)
                    wire=(;version=ticket.version,reads=ticket.reads,forecast=ticket.forecast,
                          generation=ticket.generation,category=ticket.category)
                    if hasproperty(ticket,:information)
                        wire=merge(wire,(;information=ticket.information,))
                    end
                    hasproperty(ticket,:transport) && (wire=merge(wire,(;transport=ticket.transport,)))
                    hasproperty(ticket,:registration) && (wire=merge(wire,(;registration=ticket.registration,)))
                    hasproperty(ticket,:holding) && (wire=merge(wire,(;holding=ticket.holding,)))
                    println(JSON.json((;game,number,command,shape=size(image),screen=bytes2hex(vec(image)),ticket=wire)))
                    flush(stdout)
                end
                forecasts+=1
                stage=:receipt
            elseif kind=="receipt"
                stage==:receipt && number==forecasts || error("unexpected public receipt")
                action=public_action(command)
                echoed=value["action_input"]
                action["id"]==echoed["id"] || error("command not echoed")
                if first(command)==6
                    echoed["data"]["x"]==command[2] && echoed["data"]["y"]==command[3] ||
                        error("click coordinates not echoed")
                    clicks+=1
                end
                observation=PublicObservation(game,basename(path),matrix_frame.(value["frame"]),
                    value["state"],value["levels_completed"],value["win_levels"],
                    action,Int.(value["available_actions"]),value["full_reset"])
                isempty(observation.frames) && error("missing public frames")
                entry=(;observation,event=Dict("event_id"=>string(number),
                    "before_ref"=>isnothing(prior) ? nothing : prior.event["event_id"]))
                pattern=receipt_pattern(prior,entry)
                if isnothing(prior)
                    pattern.boundary==:reset && first(command)==0 || error("missing reset boundary")
                    if observation.levels_completed!=level
                        close_domain!(knowledge)
                        AdjacentEffects.boundary!(memory)
                    end
                    verify_windows(pattern,nothing,observation.frames)
                else
                    initial=last(prior.observation.frames)
                    verify_windows(pattern,initial,observation.frames)
                    boundary=receipt_query_boundary(prior.observation,observation)
                    last_score=adjacent_settlement(ticket,prior,entry,pattern,boundary)
                    windows+=length(pattern.windows)
                    if first(command)==7
                        boundary.history!=:continuous || error("ACTION7 entered ordinary learning")
                        isolated+=1
                    end
                    if boundary.history==:continuous
                        last_score.status=="settled" || error("missing formal settlement")
                        counts=verify_score(ticket.forecast,initial,observation.frames,last_score)
                        totals[:continuous]+=1
                        totals[:nonempty]+=counts.changed>0
                        totals[:exact_nonempty]+=counts.changed>0 && counts.exact
                        for field in keys(counts)
                            field==:windows || (totals[field]+=counts[field])
                        end
                        effects=observed_effects(prior,entry)
                        trial=PublicTrial(motion_example(prior,entry),action,effects)
                        push!(knowledge.trials,trial)
                    else
                        last_score.status==String(boundary.history) && isnothing(last_score.target_hit) ||
                            error("boundary was scored")
                        same_level=level==observation.levels_completed &&
                            size(initial)==size(last(observation.frames))
                        same_level || close_domain!(knowledge)
                        AdjacentEffects.boundary!(memory;retain_level=same_level)
                    end
                end
                level=observation.levels_completed
                prior=entry
                stage=:settlement
            elseif kind=="settlement"
                stage==:settlement && number==forecasts || error("missing or duplicate settlement")
                if first(command)!=0
                    aligned=value[issued_only ? "aligned" : "continuous"]
                    (last_score.status=="settled")==aligned || error("boundary mismatch")
                    checked+=1
                end
                ticket=nothing
                stage=:ready
            elseif kind!="window"
                error("unexpected record $kind")
            end
        end
    end
    stage==:ready && checked==forecasts>0 && rebuilt>0 || error("incomplete capture")
    (;game,forecasts,checked,rebuilt,restored_active,windows,resets,clicks,isolated,proposed_different,totals)
end

function check_directory(directory)
    summary=parse_json(read(joinpath(directory,"summary.json"),String))
    identity=parse_json(read(joinpath(directory,"identity.json"),String))
    summary["complete"]==summary["required"]==length(unique(identity["games"]))==25 || error("missing game")
    files=sort(filter(path->endswith(path,".jsonl.gz"),readdir(directory;join=true)))
    basename.(files)==sort(string.(identity["games"],".jsonl.gz")) || error("capture game set")
    rows=map(files) do path
        result=check_file(path)
        println(JSON.json(result))
        flush(stdout)
        result
    end
    total=sum(row.checked for row in rows)
    total==summary["issued"] && sum(row.resets for row in rows)==summary["resets"] || error("capture counts")
    totals=Dict(field=>sum(row.totals[field] for row in rows) for field in keys(first(rows).totals))
    totals[:continuous]>0 && totals[:predicted]>0 && any(row->row.restored_active,rows) ||
        error("no substantive prediction was verified")
    println(JSON.json((;games=length(rows),total,restores=sum(row.rebuilt for row in rows),
        restored_active=count(row->row.restored_active,rows),windows=sum(row.windows for row in rows),
        resets=sum(row.resets for row in rows),clicks=sum(row.clicks for row in rows),
        isolated=sum(row.isolated for row in rows),proposed_different=sum(row.proposed_different for row in rows),
        totals)))
end
NativeActionCategory.with_backend(NativeActionCategory.contract()) do
    if !isempty(ARGS) && first(ARGS)=="--issued-only"
        length(ARGS)>1 || error("missing public receipts")
        foreach(path->check_file(path;issued_only=true),ARGS[2:end])
    elseif !isempty(ARGS) && first(ARGS)=="--historical-commitments"
        length(ARGS)>1 || error("missing public history")
        foreach(path->check_file(path;emit_ticket=true),ARGS[2:end])
    else
        check_directory(only(ARGS))
    end
end
