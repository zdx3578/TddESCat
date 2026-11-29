using Test

length(ARGS) in (1,2) || error("usage: public_effect_confirmation.jl <cases.json> [depot-directory]")
length(ARGS) == 2 && pushfirst!(DEPOT_PATH,abspath(ARGS[2]))

# Load the production public transport, recorder, durable ledger and recovery.
# No solver transport or evidence-writing function is replaced in this test.
module TddESCat
    using TOML, SHA, Dates
    import HTTP, JSON
    const SOURCE = normpath(joinpath(@__DIR__,"..","..","julia","TddESCat","src"))
    for file in ("Config.jl","PublicAPI.jl","RunStore.jl","Evidence.jl","PhaseCheck.jl","ActionConfirmation.jl")
        include(joinpath(SOURCE,file))
    end
end

const TC = TddESCat
import JSON
submit_action!(args...;kwargs...) = TC.submit_action!(args...;kwargs...)

# Run the production collection loop, without importing unrelated learning or
# tensor backends. The function body is evaluated directly from scripts/run.jl.
script = Meta.parseall(read(joinpath(@__DIR__,"..","..","scripts","run.jl"),String))
collector = only(filter(script.args) do term
    term isa Expr && term.head == :function && term.args[1] isa Expr &&
        term.args[1].head == :call && first(term.args[1].args) == :explore!
end)
Core.eval(@__MODULE__,collector)

results = Any[]
for case in JSON.parsefile(first(ARGS);dicttype=Dict{String,Any})
    @testset "Public HTTP collector: $(case["mode"])" begin
        result = TC.with_run(case["public"]) do store
            config = TC.load_run_config(case["config"])
            rec = TC.Recorder(store,config)
            @test case["game_id"] in TC.list_games(rec.client)
            @test TC.open_scorecard!(rec)["completion"] == "confirmed"
            @test TC.reset!(rec,case["game_id"])["completion"] == "confirmed"
            explore!(rec)
            mode = case["mode"]
            if mode == "unknown-response"
                @test rec.frozen
            else
                @test !rec.frozen
                @test TC.close_scorecard!(rec)["completion"] == "confirmed"
            end
            entries = TC.recover_run(store)
            @test rec.confirmed_refs == [entry.event["event_id"] for entry in entries]
            raw_count = length(readdir(TC.store_path(store,"blobs")))
            commands_before = TC.records(store,"commands")
            audit = TC.recover_effect_confirmations!(store,entries)
            @test audit.online_resume == false
            @test TC.recover_effect_confirmations!(store,TC.recover_run(store)) == audit
            @test TC.records(store,"commands") == commands_before
            @test length(readdir(TC.store_path(store,"blobs"))) == raw_count
            replay = TC.replay_run!(store)
            @test replay.total == length(entries)
            @test TC.replay_run!(store).applied == 0
            ordinary = [entry for entry in entries if entry.observation.action["id"] != 0]
            actions = [entry.observation.action for entry in ordinary]
            groups = [TC.read_json(TC.store_path(store,"effect-confirmations",name))
                for name in readdir(TC.store_path(store,"effect-confirmations")) if name != "policy.json"]
            first_group = only(filter(g->g["origin"] == first(ordinary).event["event_id"],groups))
            if mode in ("click-once","click-always","transient")
                @test length(ordinary) == 4
                @test actions[1] == actions[2] == actions[3]
                @test first_group["confirmed_repeats"] == 2
                @test first_group["status"] == "completed"
                @test audit.completed == 1
                changed = [row["changed"] for row in first_group["observations"]]
                @test changed == (mode == "click-always" ? [true,true,true] : [true,false,false])
                if mode == "transient"
                    @test getindex.(actions,"id") == [1,1,1,2]
                    @test first_group["observations"][1]["changed_frames"] == [1]
                else
                    @test [(action["x"],action["y"]) for action in actions] == [(0,0),(0,0),(0,0),(1,0)]
                end
            elseif mode == "terminal"
                @test length(ordinary) == 2
                @test actions[1] == actions[2]
                @test first_group["confirmed_repeats"] == 1
                @test first_group["reason"] == "public_game_over"
            elseif mode == "unavailable"
                @test getindex.(actions,"id") == [1,2]
                @test first_group["confirmed_repeats"] == 0
                @test first_group["reason"] == "action_unavailable"
            elseif mode == "unknown-response"
                @test length(ordinary) == 1
                @test first_group["confirmed_repeats"] == 0
                @test first_group["reason"] == "outcome_unknown"
                @test first_group["remaining"] == 2
                unknown = filter(command->command["completion"] == "outcome_unknown",commands_before)
                @test length(unknown) == 1
                @test last(commands_before)["command_id"] == only(unknown)["command_id"]
            else
                error("Unsupported public fixture")
            end
            answer = (;mode,ordinary_events=length(ordinary),wire_commands=length(commands_before),
                raw_receipt_blobs=raw_count,quarantined=rec.frozen,recovery=audit,
                actions,first_group,collector="production_scripts_run_explore",transport="production_public_api")
            TC.atomic_json(TC.store_path(store,"public-http-check.json"),answer)
            answer
        end
        push!(results,result)
    end
end
println(JSON.json(results))
