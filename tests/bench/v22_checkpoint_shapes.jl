using TddESCat, Test
const T=TddESCat
function experiment(events)
    mktempdir() do dir
        store=T.RunStore(dir)
        build=(;mode="public-receipt-owner-variation")
        epoch=T.CognitiveEpoch()
        rows=NamedTuple[]
        history=String[]
        for (i,event) in enumerate(events)
            T.atomic_json(T.store_path(store,"events",event["event_id"]*".json"),event)
            push!(history,event["event_id"])
            old=nothing
            state=(;history,receipt=event,trace=Tuple(history))
            for kind in ("state","ticket","repeat")
                ticket=kind=="state" ? nothing : (;origin=event["event_id"],sources=Tuple(history))
                owners=(;run=(;state,ticket,jobs=()))
                m=@timed T.checkpoint_cognition!(store,event,owners,build;epoch)
                fields=copy(epoch.metrics)
                walk=fields["walk_and_evidence_refs_ns"]/1e9
                total=pop!(fields,"total_before_publication_ns")
                pop!(fields,"publish_and_sync_ns")
                other=(total-sum(values(fields)))/1e9
                manifest=T.parse_json(String(T.read_blob(store,m.value)))
                @test manifest["event"]==event["event_id"]
                @test manifest["changes"]["phase"]==(kind=="state" ? "settled" : "dispatch")
                if kind=="repeat"
                    @test old==manifest["graph"]
                    @test isempty(manifest["changes"]["changed_pages"])
                end
                old=manifest["graph"]
                graph=T.unpack_epoch_graph(store,old)
                @test graph["run"]==owners.run
                result=(;i,kind,m.time,m.compile_time,m.bytes,walk,other)
                push!(rows,result)
                @show result
                flush(stdout)
            end
        end
        return rows
    end
end
function main(source,output)
    ispath(output) && error("Existing result")
    events=[T.read_json(path) for path in sort(readdir(joinpath(source,"events");join=true))[1:6]]
    @test all(events[i]["before_ref"]==events[i-1]["event_id"] for i in 2:length(events))
    rows=experiment(events)
    T.atomic_json(output,(;events=[x["event_id"] for x in events],rows))
end
@testset "公开回执的可变外层元组与同型重写对照" begin
    main(ARGS...)
end
