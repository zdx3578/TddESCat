using Test, TddESCat
const T=TddESCat

@testset "A native five-action diagnosis keeps transport, settlement and recovery apart" begin
    mktempdir() do root
        store=T.RunStore(root)
        bank=T.RelationConstructionBank()
        state=(;knowledge=(;constructions=bank),intervention_closure=(;verdicts=Dict()))
        run=(;state,diagnosis_version=1,enforce_ordinary_closure=true,diagnosis_final=false)
        receipts=Dict{String,Any}[]
        for seq in 1:7
            reset=seq in (1,4)
            ref="e-"*string(seq)
            event=Dict("event_id"=>ref,"before_ref"=>seq==1 ? nothing : last(receipts)["event_id"],
                "sequence"=>seq,"response_blob"=>"response-"*ref,"command_ref"=>"c-"*string(seq),
                "action"=>Dict("id"=>reset ? 0 : 1),"version_refs"=>Dict("game"=>"five-step-game"),
                "frame_shapes"=>[[2,2]])
            T.atomic_json(T.store_path(store,"events",ref*".json"),event)
            push!(receipts,event)
        end
        last_event=last(receipts)
        progress=(;counts=Dict("N"=>5),confirmed=last_event["event_id"],completed="e-6",
            open=Dict("e-7"=>Dict("status"=>"T")),closed=NamedTuple[])
        boundary=T.next_window_diagnosis(store,last_event,"cognitive_timeout",progress,nothing,"before",run,nothing)
        read(ref)=T.parse_json(String(T.read_blob(store,ref)))
        raw=read(boundary.record)
        @test raw["start_step"]==1 && raw["end_step"]==5
        @test [r["event"] for r in raw["interventions"]]==["e-2","e-3","e-5","e-6","e-7"]
        @test raw["cognition"]["open"]["e-7"]["status"]=="T"
        second=merge(progress,(completed="e-7",open=Dict()))
        prior=Dict("self_diagnosis"=>T.parse_json(T.JSON.json(boundary)))
        closed=T.next_window_diagnosis(store,last_event,"settled",second,prior,"timeout-root",run,nothing)
        actual=read(closed.record)
        @test actual["id"]==raw["id"] && actual["revision"]
        @test actual["previous_record"]==boundary.record && isempty(actual["cognition"]["open"])
        elapsed=T.next_window_diagnosis(store,last_event,"settled",second,
            Dict("self_diagnosis"=>T.parse_json(T.JSON.json(closed))),"completed",run,nothing)
        @test elapsed["record"]==closed.record
    end
end

@testset "Diagnosis advances one existing construction slice under its original catalog" begin
    tasks=Dict("normal"=>(front=(catalog="base",),),"requested"=>(front=(catalog="new",),))
    bank=(;queue=["normal","requested"],tasks)
    diagnosis=Dict("id"=>"request","window"=>"previous-window","question"=>"requested","catalog"=>"new")
    feedback=Ref{Any}(nothing)
    @test T.window_construction_slice(bank,diagnosis,feedback)=="requested"
    @test bank.queue==["normal"]
    @test feedback[].original=="normal" && feedback[].candidates==["normal","requested"]
    @test feedback[].status=="construction_slice_reordered"
    @test T.window_construction_slice(bank,diagnosis,feedback)=="normal"
    @test feedback[].status=="stale_construction_scope"
end

@testset "A physical diagnosis can defer a single still-certified exact recheck" begin
    mktempdir() do root
        T.with_compression_run(T.RunStore(root)) do _
            ledger=T.COMPRESSION_RUN[]
            generation=ledger.exact_joins.generation
            key=(:relation,"scope","dependency")
            operands=(context=(sha256="certificate",),)
            ledger.choices[key]=(;kind="relation",consumer="exact-relation-join",status="materialized",paired_trials=2,
                shared_output_material=true,operands,scope=key[2],dependency=key[3],uses=3,
                baseline_ns=10000,alternative_ns=300,verification_ns=100)
            request,=T.exact_join_window_proposals("window")
            T.activate_exact_join_window_requests!((;pending_requests=[request]))
            @test only(values(ledger.exact_joins.window_reviews)).next_paired_use==4
            @test isempty(T.exact_join_window_proposals("later-window"))
            actual=T.take_exact_join_window_review!(ledger,key,ledger.choices[key],generation*"/21")
            @test actual.id==request.id && actual.request==generation*"/21" && actual.observed_use==4
            @test isnothing(T.take_exact_join_window_review!(ledger,key,ledger.choices[key],generation*"/22"))
            T.activate_exact_join_window_requests!((;pending_requests=[request]))
            later=merge(ledger.choices[key],(;operands=(context=(sha256="replaced",),)))
            @test isnothing(T.take_exact_join_window_review!(ledger,key,later,generation*"/22"))
            @test ledger.exact_joins.window_feedback[request.id].status=="superseded"
            T.activate_exact_join_window_requests!((;pending_requests=[request]))
            @test isempty(ledger.exact_joins.window_reviews)

            parse(value)=T.parse_json(T.JSON.json(value))
            old=parse((;pending_requests=[request,merge(request,(id="second-request",))],retired_requests=String[]))
            progress=(;closed=NamedTuple[])
            state=T.settled_diagnosis_requests(ledger.store,progress,old)
            @test only(state["last_consumptions"]).status=="superseded"
            ledger.exact_joins.window_feedback["second-request"]=merge(actual,(id="second-request",status="one_certified_route"))
            state=T.settled_diagnosis_requests(ledger.store,progress,parse(state))
            @test T.response_field.(state["last_consumptions"],:id)==[request.id,"second-request"]
            @test isempty(state["pending_requests"])
        end
    end
end

@testset "A reviewed ordinary result survives the operation sampling budget" begin
    mktempdir() do root
        store=T.RunStore(root)
        key=("relations","Join")
        capture=T.OperationReceipts((;store,before_ref="before"),ReentrantLock(),Dict(key=>7),Set())
        Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
            T.record_operation!(() -> error("ordinary sampling is exhausted"),key...,1)
            T.record_operation!(() -> (;join=(;request="process/8",window_review="diagnosis")),key...,1;identified=true)
        end
        file=only(readdir(T.store_path(store,"learning","operations");join=true))
        body=T.read_json(file)
        @test body["body"]["join"]==Dict("request"=>"process/8","window_review"=>"diagnosis")
        @test capture.counts[key]==7
    end
end
