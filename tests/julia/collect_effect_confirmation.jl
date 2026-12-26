using Test
import TddESCat as ProductionConfirmation

# Execute the production collector function against a deterministic public
# transport. The full learning stack is not required for this dispatch check.
module TddESCat
    using SHA
    import JSON
    import Main.ProductionConfirmation: frame_key,confirmation_response,content_hash,append_command_history!,
        check_decision_blobs,parse_json,execution_stage!,receipt_query_boundary,query_window,origin_price_history,
        NativeActionCategory,LIVE_AUTHORITY,authority_request,authority_id,response_digest
    const written = Dict{String,Any}()
    json_value(value::NamedTuple) = Dict(string(key)=>json_value(item) for (key,item) in pairs(value))
    json_value(value::AbstractDict) = Dict(string(key)=>json_value(item) for (key,item) in value)
    json_value(value::Union{AbstractVector,Tuple}) = [json_value(item) for item in value]
    json_value(value::Symbol) = string(value)
    json_value(value) = value
    store_path(store,parts...) = joinpath(store,parts...)
    function atomic_json(path,value)
        mkpath(dirname(path))
        write(path,JSON.json(value))
        written[path] = json_value(value)
    end
    read_json(path) = deepcopy(written[path])
    # Keep the real ledger filename/identity checks: arbitrary report folders
    # cannot be read as command folders merely because both contain JSON.
    store_syntax = Meta.parseall(read(joinpath(@__DIR__,"..","..","julia","TddESCat","src","RunStore.jl"),String))
    records_function = only(filter(store_syntax.args) do term
        term isa Expr && term.head == :function && term.args[1] isa Expr &&
            term.args[1].head == :call && first(term.args[1].args) == :records
    end)
    Core.eval(@__MODULE__,records_function)
    # Use the real recorded-dispatch checks against the fixture transport.
    online = Meta.parseall(read(joinpath(@__DIR__,"..","..","julia","TddESCat","src","OnlineSession.jl"),String))
    function dispatch_method(term)
        term isa Expr || return nothing
        if term.head==:function
            call=term.args[1]
            return call isa Expr && call.head==:call && first(call.args)==:dispatch_recorded_action! ? term : nothing
        end
        for argument in term.args
            result=dispatch_method(argument)
            isnothing(result) || return result
        end
    end
    Core.eval(@__MODULE__,dispatch_method(online))
    command_id(sequence) = "c" * lpad(sequence,9,'0')
    include(joinpath(@__DIR__,"..","..","julia","TddESCat","src","ActionConfirmation.jl"))

    mutable struct Recorder
        store::String
        next_sequence::Int
        observation::Any
        before_ref::String
        frozen::Bool
        card_id::Union{Nothing,String}
        limit::Int
        calls::Vector{Dict{String,Int}}
        entries::Vector{Any}
        respond::Function
        unknown_at::Union{Nothing,Int}
    end
    public_budget_available(rec) = length(rec.calls) < rec.limit
    function submit_action!(rec,id;x=nothing,y=nothing,prediction=nothing,decision_sha256)
        recorded=store_path(rec.store,"decisions",command_id(rec.next_sequence)*".json")
        content_hash(read(recorded))==decision_sha256 || error("Fixture lost the frozen dispatch")
        action = id == 6 ? Dict("id"=>id,"x"=>x,"y"=>y) : Dict("id"=>id)
        push!(rec.calls,action)
        sequence = rec.next_sequence
        rec.next_sequence += 1
        command = command_id(sequence)
        if sequence == rec.unknown_at
            rec.frozen = true
            result = Dict("command_id"=>command,"sequence"=>sequence,"kind"=>"action",
                "before_ref"=>rec.before_ref,"completion"=>"outcome_unknown","action"=>action)
            atomic_json(store_path(rec.store,"commands",command * ".json"),result)
            return result
        end
        observation = rec.respond(sequence,action,rec.observation)
        event_id = "event-" * string(sequence)
        event = Dict("event_id"=>event_id,"before_ref"=>rec.before_ref,"command_ref"=>command,
            "completion"=>"confirmed","action"=>action)
        result = Dict("command_id"=>command,"sequence"=>sequence,"kind"=>"action",
            "before_ref"=>rec.before_ref,"completion"=>"confirmed","action"=>action)
        atomic_json(store_path(rec.store,"commands",command * ".json"),result)
        atomic_json(store_path(rec.store,"events",event_id * ".json"),event)
        rec.observation = observation
        rec.before_ref = event_id
        push!(rec.entries,(;event,observation))
        return result
    end
end

submit_action!(args...;kwargs...) = TddESCat.submit_action!(args...;kwargs...)
script = Meta.parseall(read(joinpath(@__DIR__,"..","..","scripts","run.jl"),String))
collector = only(filter(script.args) do term
    term isa Expr && term.head == :function && term.args[1] isa Expr &&
        term.args[1].head == :call && first(term.args[1].args) == :explore!
end)
Core.eval(@__MODULE__,collector)

function public_observation(action;value=0,frames=[fill(UInt8(value),2,2)],available=[1,2],state="NOT_FINISHED",level=0)
    return (;game_id="collector",guid="session",frames,state,levels_completed=level,
        win_levels=3,action,available_actions=available,full_reset=false)
end

function collected(respond;available=[1,2],limit=4,unknown_at=nothing)
    store = mktempdir()
    observation = public_observation(Dict("id"=>0);available)
    event = Dict("event_id"=>"event-0","before_ref"=>nothing,"command_ref"=>"reset",
        "completion"=>"confirmed","action"=>Dict("id"=>0))
    TddESCat.atomic_json(TddESCat.store_path(store,"events","event-0.json"),event)
    rec = TddESCat.Recorder(store,1,observation,"event-0",false,"card",limit,
        Dict{String,Int}[],Any[(;event,observation)],respond,unknown_at)
    explore!(rec)
    return rec
end

group(rec) = TddESCat.read_json(TddESCat.store_path(rec.store,"effect-confirmations","event-1.json"))
decision(rec,at) = TddESCat.read_json(TddESCat.store_path(rec.store,"decisions",TddESCat.command_id(at) * ".json"))

@testset "Public collector confirms change before the next experiment" begin
    rec = collected() do step,action,before
        value = step == 1 || step == 2 ? 1 : 2
        public_observation(action;value)
    end
    @test getindex.(rec.calls,"id") == [1,1,1,2]
    @test !haskey(decision(rec,1),"repeat_confirmation")
    @test decision(rec,2)["repeat_confirmation"]["ordinal"] == 1
    @test decision(rec,3)["repeat_confirmation"]["ordinal"] == 2
    @test !haskey(decision(rec,4),"repeat_confirmation")
    report = group(rec)
    @test report["status"] == "completed"
    @test report["confirmed_repeats"] == 2
    @test report["remaining"] == 0
    @test report["observations"][2]["changed"] == false
    @test report["observations"][3]["changed"] == true
    @test TddESCat.recover_effect_confirmations!(rec.store,rec.entries).completed == 1
end

@testset "Confirmation clicks preserve coordinates and do not skip coverage" begin
    rec = collected(;available=[6]) do step,action,before
        public_observation(action;available=[6],value=step == 1 ? 1 : Int(last(before.frames)[1,1]))
    end
    @test [(row["x"],row["y"]) for row in rec.calls] == [(0,0),(0,0),(0,0),(1,0)]
    @test all(row["id"] == 6 for row in rec.calls)
    @test group(rec)["confirmed_repeats"] == 2
end

@testset "Transient frames and no-change controls" begin
    rec = collected() do step,action,before
        frames = step == 1 ? [fill(UInt8(0),2,2),fill(UInt8(1),2,2),fill(UInt8(0),2,2)] :
            [fill(UInt8(0),2,2)]
        public_observation(action;frames)
    end
    @test getindex.(rec.calls,"id") == [1,1,2,1]
    @test group(rec)["confirmed_repeats"] == 1
    @test group(rec)["observations"][1]["changed_frames"] == [1]
    silent = collected() do step,action,before
        public_observation(action)
    end
    @test getindex.(silent.calls,"id") == [1,2,1,2]
    @test all(!haskey(decision(silent,index),"repeat_confirmation") for index in 1:4)
end

@testset "Unknown response stops without counting or resending" begin
    rec = collected(;unknown_at=2,limit=6) do step,action,before
        public_observation(action;value=1)
    end
    @test length(rec.calls) == 2
    @test rec.frozen
    @test length(rec.entries) == 2
    report = group(rec)
    @test report["confirmed_repeats"] == 0
    @test report["remaining"] == 1
    @test report["status"] == "blocked"
    @test report["reason"] == "outcome_unknown"
    @test report["blocked_command"] == TddESCat.command_id(2)
    recovered = TddESCat.recover_effect_confirmations!(rec.store,rec.entries)
    @test recovered.unfinished == 1
    @test length(rec.calls) == 2
    @test group(rec)["reason"] == "outcome_unknown"
end

@testset "Public termination and existing run limits remain explicit" begin
    terminal = collected(;limit=6) do step,action,before
        public_observation(action;value=1,state=step == 2 ? "GAME_OVER" : "NOT_FINISHED")
    end
    @test getindex.(terminal.calls,"id") == [1,1]
    @test group(terminal)["confirmed_repeats"] == 1
    @test group(terminal)["reason"] == "public_game_over"
    limited = collected(;limit=2) do step,action,before
        public_observation(action;value=1)
    end
    @test length(limited.calls) == 2
    @test group(limited)["confirmed_repeats"] == 1
    @test group(limited)["remaining"] == 1
    @test group(limited)["reason"] == "public_action_limit"
    TddESCat.recover_effect_confirmations!(limited.store,limited.entries)
    @test group(limited)["reason"] == "public_action_limit"
end

@testset "换关后的确认历史在采集和恢复时同样从空开始" begin
    rec = collected(;limit=3) do step,action,before
        public_observation(action;value=step,level=1)
    end
    @test group(rec)["reason"] == "level_changed"
    report()=TddESCat.read_json(TddESCat.store_path(rec.store,"effect-confirmations","event-2.json"))
    histories()=getindex.(report()["observations"],"history")
    @test histories()==[Int[],[rec.calls[2]["id"]]]
    TddESCat.recover_effect_confirmations!(rec.store,rec.entries)
    @test histories()==[Int[],[rec.calls[2]["id"]]]
end
