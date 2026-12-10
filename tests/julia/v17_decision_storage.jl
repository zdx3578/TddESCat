using Test
using TddESCat

const T = TddESCat

@testset "effect declaration storage keeps the original logical decisions" begin
    mktempdir() do directory
        store = T.RunStore(directory)
        filename = "c000000003.json"
        rows = [Dict{String,Any}("query_ref" => string(i), "reads" => ["e-previous"])
            for i in 1:(T.EFFECT_DECLARATIONS_CHUNK_ROWS + 1)]
        rows[1]["expression"] = nothing
        record = Dict{String,Any}("command_id" => "c000000003", "action" => Dict("id" => 2),
            "before_ref" => "e-previous", "effect_declarations" => rows)
        path = T.store_path(store, "decisions", filename)
        inline = merge(record, Dict("effect_declarations" => rows[1:end-1]))
        inline_digest = T.write_public_decision(store, filename, inline)
        @test inline_digest == T.content_hash_file(path)
        @test T.read_json(path) == inline
        @test T.read_public_decision(store, filename) == inline
        @test !isdir(T.store_path(store, "blobs"))

        digest = T.write_public_decision(store, filename, record)
        stored = T.read_json(path)
        storage = stored["effect_declarations_storage"]
        chunks = storage["chunks"]
        @test digest == T.content_hash_file(path)
        @test !haskey(stored, "effect_declarations")
        @test getindex.(chunks, "count") == [T.EFFECT_DECLARATIONS_CHUNK_ROWS, 1]
        @test T.read_public_decision(store, filename) == record
        @test T.check_decision_blobs(store, stored) === nothing
        @test haskey(rows[1], "expression") && !haskey(rows[2], "expression")

        blob = T.blob_path(store, chunks[1]["sha256"])
        T.atomic_write(blob, UInt8[0x00])
        @test_throws ErrorException T.check_decision_blobs(store, stored)
        @test_throws ErrorException T.read_public_decision(store, filename)
        pop!(chunks)
        T.atomic_json(path, stored)
        @test_throws ErrorException T.read_public_decision(store, filename)

        T.atomic_json(path, record)
        @test T.read_public_decision(store, filename) == record
    end
end

@testset "Ordinary effect question lists share only byte-identical ordered contents" begin
    mktempdir() do directory
        store=T.RunStore(directory)
        filename="c000000004.json"
        path=T.store_path(store,"decisions",filename)
        definitions=[T.content_hash(string(i)) for i in 1:(T.EFFECT_DECLARATIONS_CHUNK_ROWS+1)]
        queries=reverse(definitions)
        reason="distinguish_effect_definitions"
        candidate=(;reason,subject=definitions,comparison_domain=(;unit="excluded_models",target=definitions))
        contract=(;reason,subject=copy(definitions),queries)
        unrelated=(;reason="uncovered",subject=definitions)
        record=Dict{String,Any}("task_arbitration"=>(;choice=candidate,baseline=unrelated,candidates=[candidate,unrelated]),
            "question_contracts"=>[contract])
        expected=T.parse_json(T.JSON.json(record))
        digest=T.write_public_decision(store,filename,record)
        stored=T.read_json(path)
        @test digest==T.content_hash_file(path) && T.has_effect_question_storage(path)
        definitions_ref=stored["task_arbitration"]["choice"]["subject"]["effect_question_list"]
        queries_ref=only(stored["question_contracts"])["queries"]["effect_question_list"]
        @test definitions_ref != queries_ref
        @test stored["task_arbitration"]["baseline"]["subject"]==definitions
        @test stored["task_arbitration"]["candidates"][1]["comparison_domain"]["target"]==
            Dict("effect_question_list"=>definitions_ref)
        @test only(stored["question_contracts"])["subject"]==Dict("effect_question_list"=>definitions_ref)
        @test length(stored["effect_question_storage"]["entries"])==2
        @test T.check_decision_blobs(store,stored)===nothing && haskey(stored,"effect_question_storage")
        @test T.read_public_decision(store,filename)==expected
        logical=T.read_public_decision(store,filename)
        pop!(logical["task_arbitration"]["choice"]["subject"])
        @test logical["task_arbitration"]["candidates"][1]["subject"]==definitions
        @test logical["task_arbitration"]["choice"]["comparison_domain"]["target"]==definitions
        @test T.parse_json(T.JSON.json(record))==expected
        proofs=[(;definition,holds=true) for definition in definitions[1:3]]
        model=(;action=Dict("id"=>2),forecasts=[(;claims=proofs)],separation=1)
        ar=T.task_arbitration((;action=Dict("id"=>1),reason="uncovered"),nothing,nothing,nothing,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,contrast=model)
        offer=only(p for p in ar.candidates if p.reason==reason)
        @test offer.comparison_scope==T.response_digest(offer.comparison_domain)

        broken=deepcopy(stored)
        delete!(only(broken["question_contracts"]),"queries")
        @test_throws ErrorException T.check_decision_blobs(store,broken)
        missing=deepcopy(stored)
        delete!(missing,"effect_question_storage")
        @test_throws ErrorException T.expand_public_decision!(store,missing)
        blob=T.blob_path(store,queries_ref)
        bytes=read(blob)
        @test length(bytes)==32*length(queries)
        T.atomic_write(blob,bytes[1:end-1])
        @test_throws ErrorException T.check_decision_blobs(store,stored)
        bytes[1]⊻=0x01
        T.atomic_write(blob,bytes)
        @test_throws ErrorException T.read_public_decision(store,filename)

        T.atomic_json(path,record)
        @test !T.has_effect_question_storage(path)
        @test T.read_public_decision(store,filename)==expected
    end
end

@testset "A large effect forecast retains each claim across ordinary dispatch and recovery" begin
    mktempdir() do directory
        store=T.RunStore(directory)
        client=T.PublicClient(Dict{String,Any}(),T.HTTP.Client(),nothing)
        rec=T.Recorder(store,client,1,0,nothing,0,nothing,"card",nothing,nothing,false,
            ReentrantLock(),Dict{String,Int}(),String[])
        body=Dict("game_id"=>"fixture","guid"=>"fixture-run")
        function confirm_fixture!(command,id; interrupt=false)
            response=(;game_id="fixture",guid="fixture-run",state="NOT_FINISHED",levels_completed=0,win_levels=1,
                action_input=(;id),available_actions=[1],frame=[[[0,0],[0,0]]])
            raw=Vector{UInt8}(codeunits(T.JSON.json(response)))
            command["completion"]="sent"
            command["http_status"]=200
            command["response_blob"]=T.write_blob(store,raw)
            T.save_command(store,command)
            obs=T.checked_receipt(store,command)
            event=if interrupt
                T.commit_event(store,T.event_record(command,obs))
            else
                T.finalize_receipt(store,command,obs)
            end
            return (;event,observation=obs)
        end
        reset=T.prepare_command(rec,"reset",T.RESET_ROUTE,body;game_id="fixture",action=Dict("id"=>0))
        initial=confirm_fixture!(reset,0)
        before=initial.event["event_id"]
        rec.before_ref=before
        rec.observation=initial.observation
        rec.sequence_by_event[before]=1
        action=Dict("id"=>1)
        id=T.command_id(rec.next_sequence)
        filename=id * ".json"
        rows=NamedTuple[(;query_ref=string(i),holds=true,value=i,channel="channel",guard="proven",
            semantics="sufficient",context="context",definition_version="version",semantic_digest="meaning",
            qualification="qualification",port=1,before_ref=before,window="final",phase=-1,numeric_scope=nothing,
            expression=nothing,definition_reads=["definition"],action,operand=[3,4])
            for i in 1:(T.EFFECT_DECLARATIONS_CHUNK_ROWS+1)]
        rows[1]=merge(rows[1],(;numeric_scope="bound",open_owner=nothing,output_reads=[],output_revalidation=nothing,
            parent_predictions=[],qualification_origin=(;event=before)))
        rows[end]=merge(rows[end],(;joint_prediction=false,residual_omissions=[],relation_reads=[before]))
        decision=Dict{String,Any}("command_id"=>id,"before_ref"=>before,"action"=>action,"effect_declarations"=>rows)
        digest=T.write_public_decision(store,filename,decision)
        stored=T.read_json(T.store_path(store,"decisions",filename))
        model=T.EffectModel(:count,T.ColorCell[(0,0,0x03)],nothing,[1,1],T.ColorCell[],false)
        operand=(;instance="bound",unit="discrete-component",capacity=nothing,visibility=T.ColorCell[])
        fragment=(;operand,basis=1,numeric_state=T.numeric_state(1),live_meters=T.MeterBinding[])
        forecasts=[(;choice=(;model=(;effects=[model]),fragments=[fragment]),claims=rows)]
        initial_values()=Dict{String,Any}("numeric-scope-sample"=>Dict("value"=>9),"residual-sample"=>[1,2,3])
        forecast(values)=(;before_ref=before,payload=Dict{String,Any}(
            "action"=>action,"event_reads"=>[before],"query_scope"=>sort!(collect(keys(values))),"predicted_values"=>values))
        values=T.freeze_effect_values!(initial_values(),forecasts)
        scope=sort!(collect(keys(values)))
        prediction=forecast(values)
        @test T.compact_effect_prediction(prediction,rows[1:end-1],digest) === prediction
        storage=T.effect_declarations_storage(stored)
        altered=(;prediction.before_ref,payload=merge(prediction.payload,
            Dict("predicted_values"=>merge(values,Dict("claim-1"=>nothing)))))
        @test T.compact_effect_prediction(altered,rows,digest) === altered
        inline=initial_values()
        claim_keys=T.prospective_effect_claim_keys(inline,rows)
        @test length(claim_keys)==length(rows)
        T.freeze_effect_values!(inline,forecasts;inline_claims=false)
        @test Set(keys(inline))==Set(["numeric-scope-sample","numeric-scope-bound","residual-sample"])
        @test inline["numeric-scope-bound"] == values["numeric-scope-bound"]
        direct=forecast(inline)
        compact=T.compact_effect_prediction(direct,rows,digest;claim_keys)
        @test compact.payload == T.compact_effect_prediction(prediction,rows,digest).payload
        @test T.effect_claim_view_matches(compact.payload["effect_claim_view"],storage,digest)
        @test !T.effect_claim_view_matches(compact.payload["effect_claim_view"],storage,"another-decision")
        @test compact.payload["query_scope"] == scope
        @test T.prospective_effect_claim_keys(inline,rows[1:end-1]) === nothing
        @test T.prospective_effect_claim_keys(inline,NamedTuple[]) === nothing
        @test T.compact_effect_prediction(nothing,(),digest) === nothing
        swapped=reverse(claim_keys)
        @test_throws ErrorException T.compact_effect_prediction(direct,rows,digest;claim_keys=swapped)

        duplicates=copy(rows)
        duplicates[end]=merge(duplicates[end],(query_ref=rows[1].query_ref,))
        @test T.prospective_effect_claim_keys(inline,duplicates) === nothing
        repeated=forecast(T.freeze_effect_values!(initial_values(),[merge(only(forecasts),(claims=duplicates,))]))
        @test repeated.payload["predicted_values"]["claim-1"].value==last(rows).value
        @test T.compact_effect_prediction(repeated,duplicates,digest) === repeated
        foreign=merge(initial_values(),Dict("claim-foreign"=>false))
        @test T.prospective_effect_claim_keys(foreign,rows) === nothing
        conflicting=forecast(T.freeze_effect_values!(foreign,forecasts))
        @test T.compact_effect_prediction(conflicting,rows,digest) === conflicting
        overwritten=forecast(merge(inline,Dict("claim-1"=>nothing)))
        @test T.compact_effect_prediction(overwritten,rows,digest;claim_keys) === overwritten
        @test overwritten.payload["predicted_values"] == merge(values,Dict("claim-1"=>nothing))

        rebound=(;intent=:test_rebound_omission,reads=[before],
            transitions=[(;key="rebinding",expected=(;known=1,value=3))])
        legacy_rebound=T.relation_prediction(rec,(;action),prediction,rebound)
        direct_rebound=T.relation_prediction(rec,(;action),direct,rebound)
        compact=T.compact_effect_prediction(direct_rebound,rows,digest;claim_keys)
        @test compact.payload == T.compact_effect_prediction(legacy_rebound,rows,digest).payload
        @test Set(keys(compact.payload["predicted_values"])) ==
            Set(["numeric-scope-sample","numeric-scope-bound","endpoint-rebinding"])

        command=T.prepare_command(rec,"action","/api/cmd/ACTION1",body;
            game_id="fixture",guid="fixture-run",action,prediction=compact,decision_sha256=digest)
        path=T.store_path(store,"predictions",filename)
        @test command["dispatch"]["prediction_sha256"] == T.content_hash_file(path)
        @test command["dispatch"]["decision_sha256"] == digest
        @test T.read_public_prediction(store,filename;expand_claims=false)["effect_claim_view"]["count"] == length(rows)
        expected=T.parse_json(T.JSON.json(merge(legacy_rebound.payload,Dict("schema_version"=>1,
            "created_before_command"=>Dict("command_id"=>id,"sequence"=>2)))))
        actual=T.read_public_prediction(store,filename)
        @test actual == expected
        @test actual["predicted_values"]["claim-1"]["open_owner"] === nothing
        @test !haskey(actual["predicted_values"]["claim-2"],"open_owner")
        @test actual["predicted_values"]["claim-2"]["relation_reads"] == []

        sent=confirm_fixture!(command,1;interrupt=true)
        @test last(T.recover_run(store)).event == sent.event
        @test T.read_json(T.store_path(store,"commands",filename))["completion"] == "confirmed"
        @test last(T.recover_run(store;read_only=true)).event == sent.event
        blob=T.blob_path(store,first(storage["chunks"])["sha256"])
        T.atomic_write(blob,UInt8[0x00])
        @test_throws ErrorException T.recover_run(store;read_only=true)
        @test_throws ErrorException T.read_public_prediction(store,filename)
    end
end
