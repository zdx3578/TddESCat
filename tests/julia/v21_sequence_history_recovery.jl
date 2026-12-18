using Test, TddESCat

@testset "恢复序列接口时以原始回执和派发前的历史声明为准" begin
    T=TddESCat
    mktempdir() do dir
        store=T.RunStore(dir)
        function receipt(i,id)
            action=id==6 ? Dict("id"=>6,"x"=>2,"y"=>1) : Dict("id"=>id)
            observation=T.PublicObservation("history","guid",[zeros(UInt8,5,5)],"NOT_FINISHED",0,2,action,[1,2,6,7],false)
            event=Dict{String,Any}("event_id"=>"e$i","command_ref"=>"c$i","before_ref"=>i==0 ? nothing : "e$(i-1)",
                "action"=>action,"sequence"=>i,"response_blob"=>"blob-$i")
            return (;event,observation)
        end
        sources=[receipt(i-1,id) for (i,id) in enumerate((0,1,6,2,7,1,2))]
        agenda=T.RelationAgenda()
        context=T.relation_context(first(sources).observation)
        agenda.history_scopes[context]=T.RelationHistoryScope(2,true)
        saved=Any[first(sources)]
        for (i,(before,after)) in enumerate(zip(sources,sources[2:end]))
            declared=T.confirmed_history_read(agenda,before.observation,before.event["event_id"])
            cell=i==1 ? nothing : T.qualified_history_read(declared)
            path=T.store_path(store,"decisions","c$i.json")
            T.atomic_json(path,i==1 ? (;) : (;state_definition=declared))
            after.event["dispatch"]=Dict("decision_sha256"=>T.content_hash(read(path)))
            push!(saved,merge(after,(pre_history=cell,)))
            T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
        end
        checkpoint(rows;watermark="e6")=(state=(;sequence_events=rows),report=(;watermark))
        restore(rows;kw...)=T.recovered_sequence_records(store,sources,checkpoint(rows;kw...);enabled=true)
        graph=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(checkpoint(saved)))))
        records=T.recovered_sequence_records(store,sources,graph;enabled=true)
        @test isnothing(records["e1"].pre_history) && isnothing(records["e5"].pre_history)
        @test records["e3"].event===sources[4].event && records["e3"].observation===sources[4].observation
        @test records["e3"].pre_history.reads==["e1","e2"]
        @test records["e6"].pre_history.reads==["e5"]
        evidence(after)=T.sequence_evidence(sources[3],after,T.observed_effects(sources[3],after);prior=sources[2])
        @test evidence(records["e3"])==evidence(saved[4])
        @test evidence(sources[4])!=evidence(saved[4])
        @test T.recovered_sequence_records(store,sources,nothing;enabled=true)["e3"]===sources[4]
        @test T.recovered_sequence_records(store,sources,checkpoint(Any[]);enabled=false)["e3"]===sources[4]
        @test_throws ErrorException restore(saved;watermark="e5")
        @test_throws ErrorException restore(saved[1:end-1])
        tampered=deepcopy(saved)
        tampered[4].observation.frames[1][1,1]=4
        @test_throws ErrorException restore(tampered)
        tampered=deepcopy(saved)
        tampered[4].event["response_blob"]="fake"
        @test_throws ErrorException restore(tampered)
        tampered=copy(saved)
        tampered[4]=sources[4]
        @test_throws ErrorException restore(tampered)
        cell=saved[4].pre_history
        for (i,fake) in ((1,cell),(4,nothing),(4,merge(cell,(;at="e1"))),(4,merge(cell,(;qualification=:witnessed_successor))),
                         (4,merge(cell,(;value=()))),(7,merge(cell,(;at="e5"))))
            tampered=copy(saved)
            tampered[i]=merge(saved[i],(pre_history=fake,))
            @test_throws ErrorException restore(tampered)
        end
        path=T.store_path(store,"decisions","c3.json")
        write(path,"{}")
        @test_throws ErrorException restore(saved)
        sources[4].event["dispatch"]["decision_sha256"]=T.content_hash(read(path))
        @test_throws ErrorException restore(saved)
    end
end
