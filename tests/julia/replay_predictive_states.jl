# julia --project=julia/TddESCat tests/julia/replay_predictive_states.jl PUBLIC_DIR LIMIT ACTION_ID [X Y]
# A bounded, empirical response table for one exact public action repeated once or twice.
using TddESCat
include(joinpath(@__DIR__,"../../julia/research/PredictiveStates.jl"))
const TC = TddESCat

function observed_words(directory,limit,action)
    store = TC.RunStore(abspath(directory))
    events = sort!(TC.records(store,"events");by=e -> e["sequence"])
    cells = Dict()
    previous = nothing
    first_of_pair = nothing
    seen = Set{String}()
    states = Set()
    function record(history,word,receipt)
        data = get!(Dict,cells,(history,length(word)))
        haskey(data,receipt) && error("Duplicate start of a response test")
        data[receipt] = word
    end
    for event in Iterators.take(events,limit)
        id = event["event_id"]
        id in seen && error("Duplicate receipt")
        command = TC.read_json(TC.store_path(store,"commands",event["command_ref"] * ".json"))
        obs = TC.checked_receipt(store,command)
        event == TC.event_record(command,obs) || error("Receipt differs from command")
        parent = isnothing(previous) ? nothing : previous.id
        event["before_ref"] == parent || error("Discontinuous public prefix")
        push!(seen,id)
        if !isnothing(previous) && event["action"] == action
            before = previous.obs
            history = (before.game_id,before.levels_completed,TC.relation_context(before))
            # One observable per receipt. A change restored before the last frame still counts.
            outcome = any(frame -> frame != last(before.frames),obs.frames) ? :changed : :unchanged
            push!(states,history)
            record(history,(outcome,),id)
            if !isnothing(first_of_pair)
                record(first_of_pair.history,(first_of_pair.outcome,outcome),first_of_pair.id)
            end
            first_of_pair = obs.state == "NOT_FINISHED" && obs.levels_completed == before.levels_completed ?
                (;id,outcome,history) : nothing
        else
            first_of_pair = nothing
        end
        previous = (;id,obs)
    end
    return cells,sort!(collect(states)),length(seen)
end

function replay(directory,limit,action)
    words,histories,receipts = observed_words(directory,limit,action)
    isempty(histories) && return (;status=:no_comparable_history,action,receipts)
    key = TC.action_key(action)
    tests = [(),((key,:changed),),((key,:unchanged),)]
    function response(history,test)
        isempty(test) && return 1//1
        trials = get(words,(history,length(test)),nothing)
        isnothing(trials) && return missing
        observed = last.(test)
        return count(==(observed),values(trials)) // length(trials)
    end
    fit = PredictiveStates.identify(histories,tests,Dict(key=>[:changed,:unchanged]),response;source=:empirical)
    single = sum(length(v) for ((_,n),v) in words if n == 1;init=0)
    double = sum(length(v) for ((_,n),v) in words if n == 2;init=0)
    common = (;action,receipts,histories=length(histories),single,double,status=fit.status)
    return fit.status == :missing_tests ? (;common...,missing_cells=length(fit.gaps)) :
        (;common...,fit.singular_values,fit.sample_rank)
end

length(ARGS) in (3,5) || error("Expected PUBLIC_DIR LIMIT ACTION_ID [X Y]")
limit,id = parse.(Int,ARGS[2:3])
limit > 0 && 1 <= id <= 7 && (id == 6) == (length(ARGS) == 5) || error("Invalid action or receipt limit")
action = Dict("id"=>id)
if id == 6
    x,y = parse.(Int,ARGS[4:5])
    0 <= x <= 63 && 0 <= y <= 63 || error("Coordinates outside public domain")
    merge!(action,Dict("x"=>x,"y"=>y))
end
println(TC.JSON.json(replay(first(ARGS),limit,action)))
