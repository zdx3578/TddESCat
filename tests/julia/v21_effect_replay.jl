using Test, TddESCat

# Offline diagnostic only. Never write a dispatch for a historical command
# or use a counterfactual candidate as a public response.
function replay_effect_readers(directory,destination)
    T=TddESCat
    entries=T.recover_run(T.RunStore(directory);read_only=true)
    agenda=T.RelationAgenda()
    meters=T.MeterContext()
    source=Set{String}()
    projections=matched=0
    open(destination,"w") do io
        for (entry,next) in zip(entries,Iterators.drop(entries,1))
            obs=entry.observation
            after=next.observation
            before=entry.event["event_id"]
            push!(source,before)
            T.meter_context!(meters,obs)
            batch=T.query_batch(before,obs,T.relation_context(obs),false)
            groups=T.public_components(last(obs.frames))
            ranked=[(;action=Dict("id"=>id)) for id in obs.available_actions if 1<=id<=5]
            decision=(;groups,ranked,query_batch=batch)
            T.query_experiments!(agenda,obs,decision,collect(values(meters.bindings)))
            for row in values(batch.attempts), b in row.bindings
                hasproperty(b,:duties) || continue
                projections+=1
                @test all(r in source for r in b.reads)
                @test !isempty(b.duties)
                b.action==after.action && !isempty(b.readers) || continue
                matched+=1
                boundary=T.receipt_query_boundary(obs,after)
                after_groups=T.public_components(last(after.frames))
                cache=Dict{Int,Any}()
                observations=map(b.readers) do id
                    probe=batch.readers[id].probe
                    result=probe.kind=="support" ? T.read_query_probe(probe,last(obs.frames),last(after.frames),
                        groups,after_groups,boundary) : T.read_effect_probe(probe,obs,after,groups,after_groups,boundary,cache)
                    (;id,result...)
                end
                outcome=T.settle_effect_duties(row,b,observations)
                event=next.event["event_id"]
                readers=[batch.readers[id] for id in b.readers]
                println(io,T.JSON.json((;event,batch.before,batch.context,row,readers,observations,outcome)))
            end
            effects=T.observed_effects(entry,next;meters)
            T.observe_relations!(agenda,entry,next,effects,nothing,NamedTuple[],nothing)
        end
    end
    println("archived response pairs=$(length(entries)-1) projected bindings=$projections matched commands=$matched")
    @test projections>=matched>0
end

if haskey(ENV,"TDDE_EFFECT_REPLAY")
    @testset "用不可变公开前缀独立重建受阻读者" begin
        replay_effect_readers(ENV["TDDE_EFFECT_REPLAY"],ENV["TDDE_EFFECT_REPLAY_OUT"])
    end
end
