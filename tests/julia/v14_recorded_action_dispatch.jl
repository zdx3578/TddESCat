using Test, TddESCat
const T = TddESCat

@testset "The persisted public receipt retains one formal dispatch through recovery" begin
    source, destination = abspath.(ARGS)
    original=T.RunStore(source)
    rows=T.recover_run(original;read_only=true)
    first_action=findfirst(row->row.event["action"]["id"]!=0,rows)
    before,returned=rows[first_action-1],rows[first_action]
    event=returned.event
    store=T.RunStore(destination)
    for row in rows[1:first_action-1]
        T.commit_event(store,row.event)
        file=row.event["prediction_ref"] * ".json"
        T.atomic_write(T.store_path(store,"predictions",file),read(T.store_path(original,"predictions",file)))
    end
    for command in T.records(original,"commands")
        command["sequence"]<event["sequence"] || continue
        T.save_command(store,command)
        T.write_blob(store,T.read_blob(original,command["response_blob"]))
    end
    T.atomic_json(T.store_path(store,"learning","session.json"),Dict("raw_action_dispatch_version"=>1))
    command_ref=event["command_ref"]
    decision=T.store_path(store,"decisions",command_ref * ".json")
    T.atomic_write(decision,read(T.store_path(original,"decisions",command_ref * ".json")))
    digest=T.content_hash_file(decision)
    prediction=(;before_ref=event["before_ref"],
        payload=T.read_json(T.store_path(original,"predictions",command_ref * ".json")))
    opening=T.read_json(T.store_path(store,"commands","c000000001.json"))
    client=T.PublicClient(Dict{String,Any}(),T.HTTP.Client(),nothing)
    sequences=Dict(row.event["event_id"]=>row.event["sequence"] for row in rows[1:first_action-1])
    rec=T.Recorder(store,client,event["sequence"],first_action-1,nothing,0,nothing,T.checked_receipt(store,opening),
        before.observation,before.event["event_id"],false,ReentrantLock(),sequences,collect(keys(sequences)))
    origcmd=T.read_json(T.store_path(original,"commands",command_ref * ".json"))
    command=T.prepare_command(rec,"action",origcmd["path"],T.parse_json(origcmd["request_body"]);
        game_id=origcmd["expected_game_id"],guid=origcmd["expected_guid"],action=event["action"],prediction,decision_sha256=digest)
    @test command["completion"]=="prepared"
    @test command["dispatch"]["decision_sha256"]==digest
    @test command["dispatch"]["prediction_sha256"]==T.content_hash_file(T.store_path(store,"predictions",command_ref * ".json"))
    @test command["dispatch"]["before_response"]==before.event["response_blob"]
    @test command["dispatch"]["before_frame_sha256"]==T.frame_key(last(before.observation.frames))

    # Interrupt between the durable confirmation descriptor and command acknowledgement.
    command["response_blob"]=T.write_blob(store,T.read_blob(original,event["response_blob"]))
    command["http_status"]=origcmd["http_status"]
    command["completion"]="sent"
    T.save_command(store,command)
    response=T.checked_receipt(store,command)
    receipt=T.commit_event(store,T.event_record(command,response))
    @test receipt["event_id"]==event["event_id"] && receipt["response_blob"]==event["response_blob"]
    @test receipt["dispatch"]==command["dispatch"]
    @test T.read_json(T.store_path(store,"commands",command_ref * ".json"))["completion"]=="sent"
    T.atomic_json(joinpath(dirname(destination),"sent-command.json"),command)
    first=T.recover_run(store)
    @test last(first).event==receipt && length(first)==first_action
    after=T.read_json(T.store_path(store,"commands",command_ref * ".json"))
    @test after["completion"]=="confirmed" && after["event_id"]==receipt["event_id"]
    @test getproperty.(T.recover_run(store),:event)==getproperty.(first,:event)
    @test T.read_json(T.store_path(store,"commands",command_ref * ".json"))==after
    for file in (decision,T.store_path(store,"predictions",command_ref * ".json"))
        bytes=read(file)
        try
            T.atomic_write(file,[bytes;UInt8(' ')])
            @test_throws ErrorException T.recover_run(store;read_only=true)
        finally
            T.atomic_write(file,bytes)
        end
    end
end
