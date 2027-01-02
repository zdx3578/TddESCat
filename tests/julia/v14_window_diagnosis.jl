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
        effect_checks=[Dict("query_ref"=>"query-$i","status"=>status,"raw_value"=>value)
            for (i,(status,value)) in enumerate((("supported",5),("refuted",3),("unknown",nothing),("inapplicable",nothing)))]
        check_record=Dict("event_ref"=>last_event["event_id"],"effect_query_checks"=>effect_checks)
        raw_check=" \n" * T.JSON.json(check_record) * "\n\n"
        T.atomic_write(T.store_path(store,"checks",last_event["command_ref"]*".json"),codeunits(raw_check))
        progress=(;counts=Dict("N"=>5),confirmed=last_event["event_id"],completed="e-6",
            open=Dict("e-7"=>Dict("status"=>"T")),closed=NamedTuple[])
        boundary=T.next_window_diagnosis(store,last_event,"cognitive_timeout",progress,nothing,"before",run,nothing)
        read(ref)=T.parse_json(String(T.read_blob(store,ref)))
        raw=read(boundary.record)
        @test raw["start_step"]==1 && raw["end_step"]==5
        @test [r["event"] for r in raw["interventions"]]==["e-2","e-3","e-5","e-6","e-7"]
        @test raw["cognition"]["open"]["e-7"]["status"]=="T"
        @test last(raw["interventions"])["check"]===nothing
        second=merge(progress,(completed="e-7",open=Dict()))
        adjudication=(event="e-7",check=T.content_hash(raw_check),verdict="L")
        proof=T.write_blob(store,T.JSON.json(Vector{UInt8},adjudication))
        state.intervention_closure.verdicts["e-7"]=(;verdict="L",proof)
        prior=Dict("self_diagnosis"=>T.parse_json(T.JSON.json(boundary)))
        closed=T.next_window_diagnosis(store,last_event,"settled",second,prior,"timeout-root",run,nothing)
        actual=read(closed.record)
        @test actual["id"]==raw["id"] && actual["revision"]
        @test actual["previous_record"]==boundary.record && isempty(actual["cognition"]["open"])
        finalized=last(actual["interventions"])
        @test finalized["check"]==T.content_hash(raw_check)
        @test finalized["effect_queries"]==effect_checks
        current=merge(run,(;recursive_discovery_version=5))
        published=T.next_window_diagnosis(store,last_event,"settled",second,prior,"timeout-root",current,nothing)
        @test last(read(published.record)["interventions"])["effect_queries"]==effect_checks
        compact=T.next_window_diagnosis(store,last_event,"settled",second,prior,"timeout-root",
            merge(current,(window_effect_reference_version=1,)),nothing)
        rows=read(compact.record)["interventions"]
        @test !any(r->haskey(r,"effect_queries"),rows)
        @test count(r->haskey(r,"effect_query_ref"),rows)==1
        @test last(rows)["effect_query_ref"]==Dict("version"=>1,"field"=>"effect_query_checks",
            "count"=>length(effect_checks),"check"=>T.content_hash(raw_check))
        @test_throws ErrorException T.diagnosis_intervention(store,last_event,state,second;reference_version=2)
        elapsed=T.next_window_diagnosis(store,last_event,"settled",second,
            Dict("self_diagnosis"=>T.parse_json(T.JSON.json(closed))),"completed",run,nothing)
        @test elapsed["record"]==closed.record
        changed=T.write_blob(store,T.JSON.json(Vector{UInt8},merge(adjudication,(check="other",))))
        state.intervention_closure.verdicts["e-7"]=(verdict="L",proof=changed)
        @test_throws ErrorException T.diagnosis_intervention(store,last_event,state,second)
        @test_throws ErrorException T.diagnosis_intervention(store,last_event,state,second;reference_version=1)
    end
end

@testset "The ordinary dispatch freezes the publication that settlement actually uses" begin
    index=T.DependencyIndex()
    knowledge=(;dependencies=index)
    sample=(event="old",before="prior",response="old-response",cutoff=1,group="old-group")
    published=(definition="definition",proof="proof")
    owner=(kind=:construction_residual,key="question",publications=[published],receipts=[sample],
        source_set="training",uses=NamedTuple[],status=:awaiting_independent_receipt)
    T.register_consumer!(index,"problem",owner;reads=["definition"])
    q=(query_ref="query",output_reads=[(definition="definition",)],qualification_origin=(question="question",evidence="proof"),
        before_ref="before",action=Dict("id"=>1),reads=["before",sample.event],definition_version="version",holds=true,guard="proven")
    event=Dict("event_id"=>"new","before_ref"=>"before","action"=>q.action,"response_blob"=>"response","sequence"=>5)
    lineage,=T.freeze_construction_use_lineage(knowledge,[q,q])
    @test lineage==(problem="problem",query="query",definition="definition",question="question",proof="proof")
    @test isempty(T.freeze_construction_use_lineage(knowledge,[merge(q,(qualification_origin=nothing,))]))
    decision=Dict("adopted_proofs"=>(),"construction_use_lineage"=>[lineage])
    choice=(;q.action,source=:base,question="question",control=false)
    ticket=T.receipt_dispatch_inputs(decision,"digest","before",nothing,choice)
    compact=Base.structdiff(q,(;output_reads=nothing,qualification_origin=nothing))
    groups=Dict("old"=>"old-group","new"=>"new-group","shared"=>"new-group")
    settle(k,claim)=T.settle_construction_consumers!(k,[(claims=[claim],)],[(query_ref="query",status=:supported)],
        event,"new-group",ticket.decision_record,();groups)
    # A frozen publication identifies the reader but does not supply a missing
    # training root, repair a missing group or remove shared calibration.
    for reads in (["before"],["before","absent"],["before","old","shared"])
        probe=deepcopy(knowledge)
        use=only(settle(probe,merge(compact,(;reads))))
        @test !use.independent && use.status==:supported
        pending=probe.dependencies.owners["problem"].origin
        @test pending.status==:awaiting_independent_receipt && isempty(pending.qualified_uses)
    end
    rows=settle(knowledge,compact)
    @test only(rows).independent && only(rows).training==[sample]
    @test only(rows).problem==lineage.problem && only(rows).proof==lineage.proof
    @test only(rows).purpose==:prediction && only(rows).status==:supported
    @test index.owners["problem"].origin.status==:adopted
    @test isempty(settle(knowledge,compact)) && length(index.owners["problem"].origin.uses)==1
end

@testset "Complete coverage advances only on a confirmed command" begin
    before=(previous=[(key=(6,x,y),) for x in 0:63 for y in 0:63 if (x,y)!=(63,63)],)
    last=T.confirmed_action_coverage([1,6],before,(6,63,63))
    @test last.actions[2]==(id=6,legal=4096,confirmed=4096,unvisited=0)
    unchanged=T.confirmed_action_coverage([1,6],before,(1,-1,-1))
    @test unchanged.actions[2].unvisited==1
    @test T.confirmed_action_coverage([1,6],nothing,(6,0,0)).actions[2].unvisited===nothing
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

@testset "Window request outcomes follow the original adjudication proof" begin
    mktempdir() do root
        store=T.RunStore(root)
        state=(intervention_closure=T.InterventionClosure(),relations=(transitions=T.TransitionMemory(),))
        action=Dict("id"=>1)
        choice=(;action,control=false)
        construction=(id="construct",status="no_construction_work",candidates=["source"])
        history=(id="history",status="same_public_response",context="held")
        old=Dict("retired_requests"=>String[],"pending_requests"=>[
            Dict("id"=>"construct","owner"=>"construction","window"=>"previous-window"),
            Dict("id"=>"history","owner"=>"history","window"=>"previous-window")])

        function close_receipt(sequence,feedback;legacy=false)
            ref="event-$sequence"
            command="command-$sequence"
            event=Dict("event_id"=>ref,"command_ref"=>command,"before_ref"=>"before",
                "sequence"=>sequence,"action"=>action)
            T.atomic_json(T.store_path(store,"events",ref*".json"),event)
            check=Dict("event_ref"=>ref,"action"=>action,"effect_query_checks"=>(),
                "question_settlement"=>(;event=ref,questions=()),feedback...)
            path=T.store_path(store,"checks",command*".json")
            digest=T.atomic_json(path,check;digest=true)
            fitted=T.intervention_fit(check,(),(),choice,(),event;frozen=false,compact=true)
            legacy && (fitted=Base.structdiff(fitted,(;window_request_feedback=nothing)))
            work=(;fit=merge(fitted,(;check=digest)),fitted.required_endpoints,source=(;learned=true),
                ticket=(;decision_sha256="dispatch"),frozen=false)
            proof=T.adjudicate_intervention!(store,state,event,work)
            pending=Dict(ref=>Dict("status"=>"O","sequence"=>sequence,"dispatch"=>"dispatch"))
            counts=Dict("N"=>1,"L"=>0,"R"=>0,"T"=>0,"F"=>0,"O"=>1)
            prior=Dict("cognitive_progress"=>Dict("open"=>pending,"counts"=>counts,
                "confirmed"=>ref,"latest"=>nothing))
            progress=T.cognitive_progress(event,"settled",prior,"parent",(;state),nothing)
            return (;proof,path,progress)
        end

        unrelated=close_receipt(1,())
        @test unrelated.proof.window_request_feedback==(version=1,construction=nothing,history=nothing)
        rm(unrelated.path)
        @test T.settled_diagnosis_requests(store,unrelated.progress,old)===old

        feedback=("window_construction_feedback"=>construction,"window_history_feedback"=>history)
        confirmed=close_receipt(2,feedback)
        @test confirmed.proof.check==T.content_hash_file(confirmed.path)
        @test confirmed.proof.window_request_feedback==(version=1,
            construction=(id=construction.id,status=construction.status),history=(id=history.id,status=history.status))
        rm(confirmed.path)
        settled=T.settled_diagnosis_requests(store,confirmed.progress,old)
        @test isempty(settled["pending_requests"])
        left=[Dict("owner"=>"construction","id"=>id,"window"=>"previous-window") for id in ["z","c","a"]]
        ordered=merge(old,Dict("pending_requests"=>[left[1];old["pending_requests"];left[2:end]]))
        restored=T.parse_json(T.JSON.json(ordered))
        for route in (ordered,restored)
            partial=T.settled_diagnosis_requests(store,confirmed.progress,route)
            @test partial["pending_requests"]==left
            @test T.settled_diagnosis_requests(store,(;closed=[]),partial)===partial
        end
        @test [(r.id,r.status) for r in settled["last_consumptions"]]==[
            (construction.id,construction.status),(history.id,history.status)]
        unrelated_proof=(;closed=[merge(only(confirmed.progress.closed),(event="different-event",))])
        @test_throws ErrorException T.settled_diagnosis_requests(store,unrelated_proof,old)
        bad_seal=T.write_blob(store,T.JSON.json(Vector{UInt8},merge(confirmed.proof,(check="invalid-digest",))))
        malformed=(;closed=[merge(only(confirmed.progress.closed),(proof=bad_seal,))])
        @test_throws ErrorException T.settled_diagnosis_requests(store,malformed,old)

        legacy=close_receipt(3,(first(feedback),);legacy=true)
        @test !hasproperty(legacy.proof,:window_request_feedback)
        settled_legacy=T.settled_diagnosis_requests(store,legacy.progress,old)
        @test only(settled_legacy["last_consumptions"]).id==construction.id
        @test only(settled_legacy["pending_requests"])["id"]==history.id
        open(io->write(io,' '),legacy.path,"a")
        @test_throws ErrorException T.settled_diagnosis_requests(store,legacy.progress,old)
    end
end

@testset "New measured histories reopen a settled scope without repeating its request" begin
    mktempdir() do root
        store=T.RunStore(root)
        function request(window,pairs)
            source=[(;actions) for actions in pairs]
            item=(;window,owner="history",context="same public scene",receipt="same ordered response",
                action_id=6,source,version=2)
            return merge(item,(id=T.response_digest([T.history_diagnosis_scope(item),T.history_diagnosis_traces(item)]),))
        end
        parse(value)=T.parse_json(T.JSON.json(value))
        a=[(6,1,1),(6,2,1)]
        b=[(6,1,2),(6,2,2)]
        c=[(6,1,3),(6,2,3)]
        d=[(6,1,4),(6,2,4)]
        original=request("original",[a,b])
        legacy=merge(Base.structdiff(original,(;version=nothing)),(id=T.history_diagnosis_scope(original),))
        record=T.write_blob(store,codeunits(T.JSON.json((;pending_requests=[legacy],previous_record=nothing))))
        settled=parse((;record,pending_requests=[],retired_requests=[legacy.id]))
        repeated=request("later",[b,a])
        @test repeated.id==original.id
        @test isempty(T.schedule_window_diagnoses(store,settled,[repeated],true).pending_requests)

        replacement=request("next",[b,c])
        following=request("following",[c,d])
        first=T.schedule_window_diagnoses(store,settled,[replacement,following],true)
        @test only(first.pending_requests)==replacement
        @test length(first.history_traces[T.history_diagnosis_scope(original)])==3
        reloaded=parse(first)
        still_pending=T.schedule_window_diagnoses(store,reloaded,[following],true)
        @test only(still_pending.pending_requests)==only(reloaded["pending_requests"])
        reloaded["pending_requests"]=[]
        push!(reloaded["retired_requests"],replacement.id)
        recombined=request("old evidence",[a,c])
        @test isempty(T.schedule_window_diagnoses(store,reloaded,[recombined],true).pending_requests)
        @test isempty(T.schedule_window_diagnoses(store,reloaded,[following],false).pending_requests)
        renewed=T.schedule_window_diagnoses(store,reloaded,[following],true)
        @test only(renewed.pending_requests)==following
        @test length(renewed.history_traces[T.history_diagnosis_scope(original)])==4
    end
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

@testset "五步内的同类构造压力先分组再调度，并实际进入下次构造" begin
    q=(window="final",phase=1,old=2,new=3)
    rows=[(;event,residuals=[q,q],qualifications=[]) for event in ("u","v","again")]
    groups=Dict("u"=>"one","v"=>"two","again"=>"one")
    obs=(game_id="g",levels_completed=2,frames=[zeros(Int,2,2)])
    scope=T.trial_domain(obs)
    make(id,events;window="w",domain=scope)=(;id,window,question=id,catalog="c",scope=domain,owner="construction",
        source=(;kind="retained_input_conflict",events))
    left=make("a",["u","again"])
    right=make("z",["u","v"])
    pending=(;pending_requests=Any[left,make("b",["v"];window="old"),(;id="c",owner="preservation"),right])
    route(p,g=groups)=T.route_window_requests(p,rows,T.diagnosis_pressure(rows),g,"w")
    result,proof=route(pending)
    @test proof.ordered==["z","b","c","a"] && proof.original==["a","b","c","z"]
    @test first(proof.evidence).groups==["one"] && only(proof.moves).preferred=="z"
    @test isempty(last(route(pending,Dict("u"=>"one","again"=>"one"))).moves)
    @test isempty(last(route(pending,Dict("u"=>"one","again"=>"one","v"=>"one"))).moves)
    @test isempty(last(route((;pending_requests=[left,make("z",["u","v"];domain=("g",3,(2,2)))]))).moves)
    requests=T.parse_json(T.JSON.json(result.pending_requests))
    tasks=Dict(id=>(;front=(;catalog="c"),domain=scope) for id in ("a","z"))
    bank=(;queue=["a","z"],tasks)
    reader()=T.active_window_construction_request(requests,(;constructions=bank),obs)
    @test reader()["id"]=="z"
    requests[1]["scope"][2]=3
    @test reader()["id"]=="a"
    requests[1]["scope"][2]=2
    feedback=Ref{Any}(nothing)
    @test T.window_construction_slice(bank,reader(),feedback)=="z"
    @test feedback[].status=="construction_slice_reordered"
end

@testset "构造发布只属于实际执行的首个请求" begin
    receipt=(;id="request",question="q",selected="q",program="body",catalog="c",status="construction_slice_reordered")
    image=(;program="body")
    output=(;definition="definition",question="q",proof="receipt")
    for kind in ("construction_slice_reordered","ordinary_slice_already_due")
        result=T.construction_slice_publication(merge(receipt,(status=kind,)),output,image,"c")
        @test result.publication==(;question="q",definition="definition",proof="receipt",catalog="c")
        @test result.program==image.program
    end
    for status in ("public_scope_changed","no_construction_work","stale_construction_scope")
        blocked=merge(receipt,(;status))
        @test T.construction_slice_publication(blocked,output,image,"c")==blocked
    end
    for swap in ((program="other",),(question="other",),(selected="other",),(catalog="other",))
        @test_throws ErrorException T.construction_slice_publication(merge(receipt,swap),output,image,"c")
    end
    @test_throws ErrorException T.construction_slice_publication(receipt,merge(output,(question="other",)),image,"c")
end

@testset "窗口只读取所需字段，仍校验整份回执、数组和末尾" begin
    T=TddESCat
    mktempdir() do path
        file=joinpath(path,"paid.json")
        function project(raw, fields=T.WINDOW_DIAGNOSIS_FIELDS)
            write(file,raw)
            T.read_window_check(file,T.content_hash(raw),fields)
        end
        for n in (0,1,8193)
            ignored=repeat("文字与括号 },[ \" 段",n)
            answers=fill((;status="supported",actual=[1,2,3]),n)
            raw=" \n"*T.JSON.json((;extra=ignored,event_ref="收到",effect_query_checks=answers,
                operator_judgment=(event="收到",),window_comparisons=(history=(id="b",),),
                window_history_feedback=(id="b",status="confirmed"),policy=(key=" ]}, ",)))*"\n "
            full=T.parse_json(raw)
            short=project(raw)
            @test short.answer_count==n
            @test !haskey(short.check,"effect_query_checks")
            @test short.check==filter(p->p.first in T.WINDOW_DIAGNOSIS_FIELDS && p.first!="effect_query_checks",full)
            observed=T.read_window_check(file,T.content_hash_file(file),T.WINDOW_FEEDBACK_FIELDS)
            @test isnothing(observed.answer_count)
            @test observed.check==filter(p->p.first in T.WINDOW_FEEDBACK_FIELDS,full)
            @test isequal(observed.check["window_history_feedback"],full["window_history_feedback"])
            # Even changes to an unrequested field have to invalidate the original seal.
            write(file,replace(raw,"\"extra\""=>"\"other\""))
            @test_throws ErrorException T.read_window_check(file,T.content_hash(raw),T.WINDOW_FEEDBACK_FIELDS)
            @test_throws ArgumentError project(raw*"[]")
        end
        @test_throws ArgumentError project("{\"event_ref\":\"e\",\"other\":[1,]}")
        @test_throws ArgumentError project("[]")
        @test_throws ArgumentError project("{\"effect_query_checks\":[[],[1,}]]}")
        @test_throws ArgumentError project("{\"unused\":NaN}")
        wire=project("{\"effect_query_checks\":[1,2],\"effect_query_checks\":{\"count\":9}}")
        @test isnothing(wire.answer_count)
        @test wire.check["effect_query_checks"]==Dict("count"=>9)
        @test_throws KeyError T.checked_verdict_table(wire.check)
    end
end
