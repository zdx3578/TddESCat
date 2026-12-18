using Test, TddESCat

@testset "V21 单一在线协议和首条任务合并" begin
    T = TddESCat
    config = joinpath(@__DIR__,"../../config/v14_public25.toml")
    @test T.load_run_config(config).learning["unified_cognition_version"] === 1
    for v in ("true","0","2","1.0")
        mktemp() do path, io
            write(io,replace(read(config,String),"unified_cognition_version = 1"=>"unified_cognition_version = "*v))
            close(io)
            @test_throws ArgumentError T.load_run_config(path)
        end
    end
    # Archived requests, never converted into invented interventions.
    base = joinpath(@__DIR__,"../../docs/changelog")
    folder = only(filter(p->startswith(p,"2026-12-17-V20"),readdir(base)))
    records = T.read_json(joinpath(base,folder,"验收","ls20-bindings.json"))["checks"]
    agenda = T.RelationAgenda()
    counts = Dict{String,Int}()
    for step in unique(r["step"] for r in records)
        batch = (;before=string(step),context=step,attempts=Dict{String,NamedTuple}())
        for r in filter(r->r["step"]==step,records)
            request=(id=r["id"],sought=r["sought"])
            for scope in r["policy"], _ in 1:2
                T.register_blocked_query!(agenda,batch,request,(;scope),NamedTuple[],r["rejected"])
            end
        end
        @test length(batch.attempts)==3
        @test sum(length(r.consumers) for r in values(batch.attempts))==5
        for r in values(batch.attempts)
            counts[r.reason]=get(counts,r.reason,0)+1
        end
    end
    @test isempty(agenda.query_heads)
    @test counts==Dict("missing_target_producer"=>9,"competing_measurement_successors"=>15)
end

# Rebind using the public prefix only. Checkpoint the original question, then
# continue from the deserialized state on the next confirmed observation.
function check_recorded_queries(directory)
    T=TddESCat
    entries=T.recover_run(T.RunStore(directory);read_only=true)
    agenda=T.RelationAgenda()
    meters=T.MeterContext()
    woke=0
    seen=Set{String}()
    for (entry,next) in zip(entries,Iterators.drop(entries,1))
        obs=entry.observation
        before=entry.event["event_id"]
        push!(seen,before)
        T.meter_context!(meters,obs)
        batch=T.query_batch(before,obs,T.relation_context(obs),false)
        groups=T.public_components(last(obs.frames))
        ranked=[(action=Dict("id"=>id),) for id in obs.available_actions if 1<=id<=5]
        decision=(;groups,ranked,query_batch=batch)
        orders=T.query_experiments!(agenda,obs,decision,collect(values(meters.bindings)))
        @test length(orders)==length(unique(T.action_key(o.action) for o in orders))
        @test all(id in seen for r in values(batch.attempts) for b in r.bindings for id in b.reads)
        @test all(r.before==before for r in values(batch.attempts))
        woke+=count(r->r.change=="blocker_changed" && !isnothing(r.pending_since),values(batch.attempts))
        effects=T.observed_effects(entry,next;meters)
        T.observe_relations!(agenda,entry,next,effects,nothing,NamedTuple[],nothing)
        # No computed proposal is treated as an issued command in offline analysis.
        row=(;batch.before,batch.context,attempts=collect(values(batch.attempts)),proposals=(),readers=())
        close()=T.settle_query_batch!(agenda,row,(),obs,next.observation,next.event,groups,
            T.public_components(last(next.observation.frames)),T.receipt_query_boundary(obs,next.observation),nothing)
        @test isempty(close().results)
        heads=copy(agenda.query_heads)
        @test isempty(close().results) && heads==agenda.query_heads
        agenda.query_heads=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(heads))))
    end
    @test woke>0
end
if !isempty(ARGS)
    @testset "真实公开前缀触发下一次重绑" begin
        check_recorded_queries(only(ARGS))
    end
end
