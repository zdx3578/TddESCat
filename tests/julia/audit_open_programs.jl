using Test,TddESCat

@testset "按真实已付相位重新构造多端口作用程序" begin
    T=TddESCat
    results=Any[]
    for public in ARGS[2:end]
        trace=T.recover_run(T.RunStore(public);read_only=true)
        pairs=[(a,b) for (a,b) in zip(trace,Iterators.drop(trace,1)) if b.event["action"]["id"]!=0]
        observations=Dict{String,T.PublicEffects}()
        T.replay_effects!(observations,[trace])
        observed=T.relation_corpus(pairs;observations)
        @test !isempty(observed.observed)
        for (id,binding) in observed.bindings
            @test length(binding["open_program"].graph.outputs)==length(binding["effects"])
            @test id=="effects-"*binding["event_ref"]
        end
        push!(results,(;public,bindings=observed.bindings,observed.role_questions,observed.interface_failures))
    end
    @test !isempty(results) && any(r->any(b->length(b["effects"])>1,values(r.bindings)),results)
    T.atomic_json(first(ARGS),results)
end
