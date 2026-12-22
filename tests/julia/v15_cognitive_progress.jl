using Test, TddESCat
const V15Progress = TddESCat

@testset "Receipt fit commits the exact original query identities and raw bytes" begin
    T=V15Progress
    event=Dict("event_id"=>"event","before_ref"=>"before","action"=>Dict("id"=>1))
    claims=[(;query_ref="a"^64,definition_version="v1"),(;query_ref="b"^64,definition_version="v2")]
    checks=[(;c...,event="event",status=i==1 ? :supported : :unknown) for (i,c) in enumerate(claims)]
    settlement=(;event="event",questions=NamedTuple[])
    check=Dict("event_ref"=>"event","action"=>event["action"],"question_settlement"=>settlement,
        "effect_query_checks"=>checks,"policy"=>Dict("public_goal_feedback"=>(;query_status=:preparation_observed)))
    choice=(;action=event["action"],source=:public_goal,question="goal",control=true)
    ticket=T.receipt_dispatch_inputs(Dict("adopted_proofs"=>[first(claims)]),"decision-digest","before",nothing,choice)
    fit=T.intervention_fit(check,reverse(claims),ticket.decision_record["adopted_proofs"],ticket.choice,(),event;
        frozen=false,compact=true)
    @test fit.roots.effects==(;count=2,sha256=T.content_hash(join([c.query_ref for c in claims],'\n')))
    @test fit.control==[first(claims).query_ref]
    @test ticket.choice.control===true
    @test isempty(T.confirmed_control_outputs(check,claims,ticket.choice,()))
    @test_throws ErrorException T.check_receipt_contracts([first(checks),first(checks)],claims,settlement,(),event)
    mktempdir() do dir
        path=joinpath(dir,"check.json")
        expected=T.JSON.json(check)*"\n"
        digest=T.atomic_json(path,check;digest=true)
        @test read(path,String)==expected
        @test digest==T.content_hash(expected)==T.content_hash_file(path)
        open(io->write(io,' '),path,"a")
        @test digest!=T.content_hash_file(path)
    end
end

@testset "Frozen diagnostic uses survive compact dispatch and receipt recovery" begin
    T=V15Progress
    choice=(;action=Dict("id"=>6,"x"=>6,"y"=>46),source=:intervention,question="probe",control=false)
    history=Dict("id"=>"history-review","window"=>"completed-window","receipt"=>"source-receipt")
    construction=Dict("id"=>"construction-review","window"=>"completed-window")
    decision=Dict("command_id"=>"c000000019","window_construction_request"=>construction,
        "task_arbitration"=>(;candidates=[choice],window_history_review=(;request=history,selected=choice)))
    bytes=T.JSON.json(Vector{UInt8},decision)
    for record in (decision,T.parse_json(String(copy(bytes)))), content in (bytes,T.content_hash(bytes))
        frozen=T.receipt_dispatch_inputs(record,content,"before",nothing,choice)
        @test frozen.decision_record["window_construction_request"]==construction
        @test frozen.window_history_request==history
        @test isnothing(frozen.window_history_wait)
        @test frozen.decision_sha256==T.content_hash(bytes)
    end
    waiting=(;id=history["id"],window=history["window"],reason="continuing_history",candidate=nothing)
    record=merge(decision,Dict("task_arbitration"=>(window_history_wait=waiting,)))
    frozen=T.receipt_dispatch_inputs(record,"digest","before",nothing,choice)
    @test frozen.window_history_wait==waiting && isnothing(frozen.window_history_request)
end

@testset "Source watermark verifies original grounding without a second payload" begin
    T=V15Progress
    mktempdir() do dir
        store=T.RunStore(dir)
        reset=Dict("event_id"=>"reset","before_ref"=>nothing,"response_blob"=>"response",
            "action"=>Dict("id"=>0))
        path=T.store_path(store,"grounding","reset.json")
        T.atomic_json(path,(;event="reset",before=nothing,response_blob="response",
            source_semantics=(;event="reset",)))
        scope=T.source_watermarks!(store,reset,"settled",nothing,nothing)
        @test scope.proof==T.content_hash_file(path)
        @test scope.proof_storage=="grounding"
        @test !ispath(T.store_path(store,"blobs",scope.proof))
        previous=Dict("event"=>"reset","changes"=>Dict("phase"=>"dispatch"),
            "source_watermarks"=>T.parse_json(T.JSON.json(scope)))
        next=Dict("event_id"=>"next","before_ref"=>"reset")
        progress=T.source_watermarks!(store,next,"source_semantics",previous,"previous-root")
        @test progress.completed=="reset" && progress.confirmed=="next"
        @test (progress.proof,progress.proof_storage)==(scope.proof,scope.proof_storage)
    end
end

@testset "Confirmed circuit weights reach the ordinary design and preserve adopted control" begin
    T=V15Progress
    memory=T.ResponseLearning()
    memory.circuit_ref="model"
    models=[(;id,prior=0.5,parameters=id,parameter_status="qualified",parameter_checkpoint=nothing,
        parameter_reason=nothing,posterior_ref=id) for id in ("first","second")]
    memory.ensemble=(;read_scope="scope",models)
    function forecast(probability,evidence)
        return Dict("status"=>"supported","structural_support"=>[true,true],
            "log_probabilities"=>log.([probability,1-probability]),"log_evidence"=>log(evidence))
    end
    forecasts=Dict("first"=>forecast(0.8,0.75),"second"=>forecast(0.2,0.25))
    design=T.circuit_design_members(m->forecasts[m.id],memory,"scope","stratum",models,[1])
    ticket=(;model_ref="model",scope="scope",stratum="stratum",design.members,weight_version=design.version,
        weight_events=String[],random=[1],targets=[(;domain=[0,1])])
    same_law=T.circuit_design_members(memory,"scope","stratum",models,[1]) do model
        forecast(0.8,model.id=="first" ? 0.75 : 0.25)
    end
    same_ticket=merge(ticket,(;same_law.members,weight_version=same_law.version))
    likelihoods=[Dict("id"=>id,"status"=>"scored","log_probability"=>log(p)) for (id,p) in zip(("first","second"),(0.8,0.2))]
    feedback=Dict("event"=>"new","scope"=>"scope","stratum"=>"stratum","prediction"=>"original-dispatch",
        "qualification"=>"frozen_forecast_on_confirmed_intervention","members"=>likelihoods,"mass_status"=>"supported")
    memory.evaluations["new"]=feedback
    learning_changes=NamedTuple[]
    gain=T.circuit_weight_learning(memory,ticket,feedback;changes=learning_changes)
    @test exp.(getproperty.(gain.before,:log_weight))≈[0.75,0.25]
    @test exp.(getproperty.(gain.after,:log_weight))≈[12/13,1/13]
    @test exp.(gain.current_prediction)≈[49/65,16/65]
    @test gain.weight_events==["new"] && gain.before_version!=gain.after_version
    next=T.circuit_design_members(m->forecasts[m.id],memory,"scope","stratum",models,[1])
    @test next.version==gain.after_version
    unchanged=NamedTuple[]
    still=T.circuit_weight_learning(memory,same_ticket,feedback;changes=unchanged)
    @test still.before_version!=still.after_version && isempty(unchanged)
    @test !T.circuit_prediction_changed(still.prior_prediction,still.current_prediction)
    likelihoods[2]["log_probability"]=likelihoods[1]["log_probability"]
    @test isnothing(T.circuit_weight_learning(memory,ticket,feedback))

    mktempdir() do path
        store=T.RunStore(path)
        state=(intervention_closure=T.InterventionClosure(),relations=(transitions=T.TransitionMemory(),))
        fit=(;roots=(),check="original",control=["adopted"],required_endpoints=String[],
            circuit_gain=gain,learning_primary=true,learning_changes)
        work=(;fit,fit.required_endpoints,source=(;learned=false),ticket=(;decision_sha256="original"),frozen=false)
        event=Dict("event_id"=>"new","before_ref"=>"predecessor","sequence"=>5,"completion"=>"confirmed",
            "action"=>Dict("id"=>1),"response_blob"=>"checked-response")
        resumed=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(work))))
        proof=T.adjudicate_intervention!(store,state,event,resumed)
        @test proof.verdict=="L" && proof.control==["adopted"] && proof.circuit_gain==gain
        @test proof.learning==T.receipt_learning_ledger(copy(learning_changes),event;frozen=false)
        @test length(resumed.fit.learning_changes)==1
        if haskey(ENV,"TD_TEST_RECEIPT_LEARNING")
            T.atomic_json(ENV["TD_TEST_RECEIPT_LEARNING"],(;event,proof))
        end
        state=merge(state,(intervention_closure=T.InterventionClosure(),))
        same_fit=merge(fit,(circuit_gain=still,learning_changes=unchanged))
        unchanged_proof=T.adjudicate_intervention!(store,state,event,merge(work,(fit=same_fit,)))
        @test unchanged_proof.verdict=="R" && isempty(unchanged_proof.learning.changes)
    end
end

@testset "An independently checked owner can establish learning on its original receipt" begin
    T=V15Progress
    changes=NamedTuple[]
    event=Dict("event_id"=>"event","before_ref"=>"predecessor","sequence"=>3,"completion"=>"confirmed",
        "action"=>Dict("id"=>1),"response_blob"=>"checked-response")
    T.record_learning_change!(changes,"event","distinct_observation_reader","query","binding",nothing,4,(value=4,))
    @test_throws ErrorException T.record_learning_change!(changes,"event","reader","query","binding",4,4,())
    @test_throws ErrorException T.receipt_learning_ledger([changes;changes],event;frozen=false)
    @test_throws ErrorException T.receipt_learning_ledger(copy(changes),event;frozen=true)
    @test_throws ErrorException T.receipt_learning_ledger(copy(changes),merge(event,Dict("event_id"=>"other"));frozen=false)
    mktempdir() do path
        store=T.RunStore(path)
        state=(intervention_closure=T.InterventionClosure(),relations=(transitions=T.TransitionMemory(),))
        fit=(;roots=(),check="original",control=String[],required_endpoints=String[],
            learning_changes=changes,learning_primary=true)
        work=(;fit,fit.required_endpoints,source=(;learned=false),ticket=(;decision_sha256="original"),frozen=false)
        proof=T.adjudicate_intervention!(store,state,event,work)
        @test proof.verdict=="L" && proof.learning.changes==changes
    end
end

@testset "History learning has a current confirmed response consumer" begin
    T=V15Progress
    event=Dict("event_id"=>"right")
    before_scope=(width=1,receipts=false)
    after_scope=(width=4,receipts=false)
    information=(;before=log(2),after=0.0,reads=["left","right"],before_scope,after_scope)
    matrix=(rows=[(cells=[(reads=["right"],status=:observed)],)],)
    refinement=(;context="same-before",status="refined",input_information_loss=information,
        evidence=["left","right"],response_matrix=matrix)
    changes=NamedTuple[]
    gain=T.history_input_gain((;history_refinement=refinement),event;changes)
    @test gain.consumer=="frontier_response_matrix" && gain.witnesses==["left","right"]
    @test gain.original_interventions==2 && gain.matrix_sha256==T.semantic_hash(T.parse_json(T.JSON.json(matrix)))
    @test only(changes).before!=only(changes).after && only(changes).evidence==T.response_digest(gain)
    @test isnothing(T.history_input_gain((;history_refinement=merge(refinement,(status="unresolved",))),event))
    @test_throws ErrorException T.history_input_gain((;history_refinement=merge(refinement,(response_matrix=(rows=[],),))),event)
end

@testset "An observed output distinction changes the same-domain predictive query" begin
    T=V15Progress
    targets=[Dict("kind"=>"response","id"=>"public-action-response","phase"=>"receipt","domain"=>[0,1,2,3])]
    coarse=T.public_response_quotient(targets)
    splits=T.public_response_splits(coarse)
    rows=[[0.7,0.1,0.1,0.1],[0.1,0.7,0.1,0.1]]
    weights=[0.5,0.5]
    structure=T.model_information(weights,rows)
    make_forecast(p)=Dict("status"=>"supported","probabilities"=>p,"log_probabilities"=>log.(p),
        "structural_support"=>fill(true,4),"projections"=>[
            Dict("quotient"=>Dict("position"=>q.position,"classes"=>q.classes),
                "status"=>"supported","parameter_information"=>0.0) for q in (coarse,getproperty.(splits,:quotient)...)])
    forecasts=make_forecast.(rows)
    parent=T.output_information_loss(weights,forecasts,targets,coarse;structure,parameter=0.0)
    candidate=only(T.qualified_output_splits(weights,forecasts,targets,parent,splits;structure,parameter=0.0))
    @test candidate.values==[0,1] && candidate.gain≈structure && candidate.mass≈[0.4,0.4]
    @test candidate.refined.structure_retained≈structure && iszero(candidate.parameter_gain) &&
        candidate.information_target=="structure_and_finite_posterior_draws"
    fields(x)=T.parse_json(T.JSON.json(x))
    p=fields((;provenance="live_decision",targets,output_refinement_tests=[candidate],
        structure_information=structure,parameter_information=0.0,weight_events=String[],
        members=[(;weight,weight_status="supported",forecast) for (weight,forecast) in zip(weights,forecasts)]))
    memory=T.ResponseLearning()
    original=T.confirm_output_projection(memory,p,[0])
    @test original.refinement==only(p["output_refinement_tests"]) && original.observation===nothing
    @test T.confirm_output_projection(memory,p,[2]).refinement===nothing
    memory.evaluations["source"]=Dict("prediction"=>"old","output_refinement"=>original.refinement)
    output=T.published_output_projection(memory,["source"],targets,weights,forecasts)
    @test output.event=="source" && output.quotient==first(splits).quotient
    @test exp.(output.log_probabilities)≈[0.4,0.4,0.2]
    applied=copy(p)
    delete!(applied,"output_refinement_tests")
    applied["weight_events"]=["source"]
    applied["output_abstraction"]=fields(output)
    actual=T.confirm_output_projection(memory,applied,[1]).observation
    @test actual.source=="source" && actual.result==1 && exp(actual.log_probability)≈0.4
    applied["weight_events"]=[]
    @test_throws ErrorException T.confirm_output_projection(memory,applied,[1])
    unqualified=deepcopy(forecasts)
    unqualified[1]["projections"][2]["status"]="unknown"
    structural=only(T.qualified_output_splits(weights,unqualified,targets,parent,splits;structure,parameter=0.0))
    @test structural.information_target=="structure" && structural.parameter_gain===nothing && structural.gain≈structure
end

@testset "Successive public output refinements keep both original learning receipts" begin
    T=V15Progress
    mktempdir() do dir
        store=T.RunStore(dir)
        memory,agenda=T.ResponseLearning(),T.RelationAgenda()
        targets=[Dict("kind"=>"response","id"=>"public-action-response","phase"=>"receipt","domain"=>[0,1,2,3])]
        parent=T.public_response_quotient(targets)
        still,terminal=[split.quotient for split in T.public_response_splits(parent)]
        full=only(T.public_response_splits(still)).quotient
        @test full==only(T.public_response_splits(terminal)).quotient && full.classes==[0,1,2,3]
        @test isempty(T.public_response_splits(full))
        maps=[parent,still,terminal,full]
        projections=[Dict("quotient"=>Dict("position"=>q.position,"classes"=>q.classes),
            "status"=>"supported","parameter_information"=>0.0) for q in maps]
        models=[(;id,prior=0.5,parameters=id*"-parameters",parameter_status="qualified",
            parameter_checkpoint=id*"-posterior",parameter_reason=nothing,posterior_ref=id*"-posterior",
            model=(;),posterior=(;)) for id in ("first","second")]
        job=Dict("format"=>"frozen-response-fit/v4","schema"=>targets,"schema_digest"=>T.response_digest(targets),
            "targets"=>[1],"baseline"=>fill(0.25,4),"posterior_contract"=>T.response_posterior_contract(targets),
            "construction_events"=>String[],"structures"=>[Dict("identity"=>m.id,"prior"=>m.prior) for m in models],
            "worker_pin"=>"fixture","config_digest"=>"fixture","snapshot"=>"initial")
        publication=Dict("id"=>T.response_digest(job),"job"=>job,"members"=>
            Dict(m.id=>Dict("status"=>"supported","parameters"=>m.parameters,
                "posterior"=>m.posterior_ref,"parameter_status"=>"qualified") for m in models))
        memory.circuit_ref=T.save_circuit_blob(store,publication)
        memory.scope=T.response_digest((;job=publication["id"],members=[(m.id,m.parameters,m.posterior_ref) for m in models]))
        memory.ensemble=(;job,read_scope=memory.scope,models,conflicts=String[])
        public_output_contract=2
        for (m,probabilities) in zip(models,([0.2,0.5,0.2,0.1],[0.2,0.2,0.1,0.5]))
            memory.design_cache[(memory.scope,m.id,((),()),public_output_contract)]=Dict("status"=>"supported","probabilities"=>probabilities,
                "structural_support"=>fill(true,4),"log_probabilities"=>log.(probabilities),
                "parameter_information"=>0.0,"projections"=>projections)
        end
        T.atomic_json(T.store_path(store,"learning","session.json"),Dict("cognitive_closure_version"=>32))
        action=Dict("id"=>1)
        item=(;action,forecasts=())
        decision=(ranked=[item],groups=nothing)
        worker=(pin="fixture",config_digest="fixture")
        before_raw=Dict("state"=>"NOT_FINISHED","levels_completed"=>0,"available_actions"=>[1],"frame"=>[[[0]]])
        context=T.semantic_hash([0,[1,1],T.content_hash(UInt8[0]),[1]])
        ended=merge(before_raw,Dict("state"=>"GAME_OVER"))
        after_raw=merge(before_raw,Dict("frame"=>[[[1]]]))
        function dispatch(before,id,command,sequence,prior,raw)
            row=only(values(T.evaluate_circuit_designs(memory,agenda,context,decision,worker;
                before_ref=before,public_output_contract)))
            frozen_prediction=T.freeze_circuit_prediction(memory,agenda,context,decision,item,worker,before,command,
                Dict(T.action_key(action)=>row);public_output_contract)
            receipt=Dict("event_id"=>id,"before_ref"=>before,"action"=>action,"command_ref"=>command,
                "sequence"=>sequence,"completion"=>"confirmed",
                "response_blob"=>T.write_blob(store,codeunits(T.JSON.json(raw))))
            effects=T.PublicEffects(id,before,action,0,1,T.LocalEffect[],T.Pixel[],String[],Dict{String,Any}(),
                true,0,T.MeterBinding[],String[])
            unchanged=prior["frame"]==raw["frame"]
            push!(agenda.samples,T.RelationSample(effects,0,1,context,context,"response",0,1,
                raw["state"],false,unchanged,[1],nothing,nothing,nothing,NamedTuple[]))
            T.atomic_json(T.store_path(store,"events",id*".json"),receipt)
            T.atomic_json(T.store_path(store,"decisions",command*".json"),(;circuit_prediction=frozen_prediction))
            settled=T.settle_circuit_prediction!(memory,store,frozen_prediction,agenda;event=receipt)
            return (;ticket=frozen_prediction,event=receipt,feedback=settled,raw)
        end
        function settle_learning(row)
            ticket,event,feedback=row.ticket,row.event,row.feedback
            ref=event["event_id"]
            read=T.confirmed_circuit_read(memory,ticket,feedback)
            changes=NamedTuple[]
            weights=T.circuit_weight_learning(memory,ticket,feedback;read,changes)
            gain=T.circuit_output_projection_learning(memory,ticket,feedback,read;changes)
            check=Dict("event_ref"=>ref,"action"=>action,"question_settlement"=>(;event=ref,questions=NamedTuple[]),
                "effect_query_checks"=>(),"circuit_output_projection_gain"=>gain,"circuit_weight_gain"=>weights)
            choice=(;action,source=:base,question="none",control=false)
            fit=T.intervention_fit(check,(),(),choice,(),event;frozen=false,compact=true,learning_changes=changes)
            work=(;fit=merge(fit,(;check="original")),fit.required_endpoints,source=(;learned=false),
                ticket=(;decision_sha256="original"),frozen=false)
            state=(intervention_closure=T.InterventionClosure(),relations=(transitions=T.TransitionMemory(),))
            restored_work=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(work))))
            proof=T.adjudicate_intervention!(store,state,event,restored_work)
            @test proof.verdict=="L" && isempty(proof.control) && proof.circuit_output_gain==gain
            @test proof.learning==T.receipt_learning_ledger(copy(changes),event;frozen=false)
            @test count(c->c.consumer=="published_output_projection",changes)==1
            return (;gain,check,proof,read,weights)
        end
        original=dispatch("initial","source","c000000001",1,before_raw,before_raw)
        first_learning=settle_learning(original)
        first_gain=first_learning.gain
        @test original.feedback["actual"]==[0] && original.feedback["output_refinement"]["values"]==[0,1]
        @test isnothing(first_learning.weights) && isnothing(first_gain.parent_event)
        @test first_gain.before==first_gain.after==first_gain.observed==0 && first_gain.mapping==still
        @test first_gain.weight_events==["source"] && first_gain.forecast==original.ticket.digest
        @test_throws ErrorException T.circuit_output_projection_learning(memory,
            merge(original.ticket,(stratum="other",)),original.feedback,first_learning.read)
        unqualified=merge(first_learning.read,(members=[merge(m,(weight_status="numeric_unknown",)) for m in first_learning.read.members],))
        @test isnothing(T.circuit_output_projection_learning(memory,original.ticket,original.feedback,unqualified))

        second=dispatch("source","ended","c000000002",2,before_raw,ended)
        second_learning=settle_learning(second)
        second_gain=second_learning.gain
        @test second.ticket.output_abstraction.event=="source" && second.ticket.output_abstraction.forecast==original.ticket.digest
        @test second.feedback["actual"]==[3] && second.feedback["output_observation"]["source"]=="source"
        @test only(second.ticket.output_refinement_tests).values==[2,3]
        @test second_gain.parent_event=="source" && second_gain.parent==still && second_gain.mapping==full
        @test second_gain.before==2 && second_gain.after==3 && second_gain.weight_events==["ended","source"]
        @test !isnothing(second_learning.weights)
        @test_throws ErrorException T.public_output_lineage(memory,["ended"],parent;contract=2,action)
        @test only(T.public_output_lineage(memory,["ended","source"],parent;contract=1)).event=="source"
        @test isempty(T.public_output_lineage(memory,["ended","source"],parent;contract=2,action=Dict("id"=>2)))
        frozen_second=T.parse_json(T.JSON.json(second.ticket))
        other=T.confirm_output_projection(memory,frozen_second,[1])
        @test isnothing(other.refinement) && other.observation.source=="source"
        @test isnothing(T.confirm_output_projection(memory,frozen_second,[nothing]).refinement)
        remaining=only(second.ticket.output_refinement_tests).gain
        @test 0<remaining<second.ticket.public_outcome_loss.structure_lost

        reset=Dict("event_id"=>"reset","before_ref"=>"ended","action"=>Dict("id"=>0),
            "sequence"=>3,"command_ref"=>"c000000003","completion"=>"confirmed",
            "response_blob"=>T.write_blob(store,codeunits(T.JSON.json(before_raw))))
        T.atomic_json(T.store_path(store,"events","reset.json"),reset)
        later=dispatch("reset","later","c000000004",4,before_raw,after_raw)
        @test later.ticket.output_abstraction.event=="ended" && later.ticket.output_abstraction.forecast==second.ticket.digest
        @test [s.event for s in later.ticket.output_abstraction.lineage]==["source","ended"]
        @test later.ticket.output_partitions==[parent,still,full]
        @test later.ticket.predictive_public_lineage_contract==1
        original_update=original.feedback["postdictive_update"]
        later_update=later.feedback["postdictive_update"]
        @test !haskey(original_update,"public_refinement_kl")
        @test only(second.feedback["postdictive_update"]["public_refinement_kl"])["event"]=="source"
        steps=later_update["public_refinement_kl"]
        @test [(d["parent_event"],d["event"]) for d in steps]==[(nothing,"source"),("source","ended")]
        projected=[d["outcome"]["kl"] for d in later_update["projections"]]
        gains=[d["conditional"]["kl"] for d in steps]
        @test all(>(0),gains) && gains ≈ diff(projected)
        @test first(projected)+sum(gains) ≈ later_update["prediction"]["kl"]
        @test later.feedback["output_observation"]["result"]==1 && !haskey(later.feedback,"output_refinement")
        @test !hasproperty(later.ticket,:output_refinement_tests)
        @test isnothing(T.circuit_output_projection_learning(memory,later.ticket,later.feedback,
            T.confirmed_circuit_read(memory,later.ticket,later.feedback)))
        restored=T.ResponseLearning()
        refs=(;memory.evaluation_refs)
        T.restore_circuit_evaluations!(restored,store,agenda,refs)
        @test restored.evaluations==memory.evaluations
        for changed in (Dict("actual"=>[1]),Dict("qualification"=>"ordered_recorded_recomputation"))
            forged=T.store_response_record(store,"forgery",merge(original.feedback,changed))
            invalid=(evaluation_refs=merge(refs.evaluation_refs,Dict("source"=>forged)),)
            @test_throws ErrorException T.restore_circuit_evaluations!(restored,store,agenda,invalid)
        end
        forged_change=merge(second.feedback["output_refinement"],Dict("parent_event"=>"elsewhere"))
        forged=T.store_response_record(store,"forgery",merge(second.feedback,Dict("output_refinement"=>forged_change)))
        invalid=(evaluation_refs=merge(refs.evaluation_refs,Dict("ended"=>forged)),)
        @test_throws ErrorException T.restore_circuit_evaluations!(restored,store,agenda,invalid)
        if haskey(ENV,"TD_TEST_PROGRESSIVE_PUBLIC_OUTPUT")
            T.atomic_json(ENV["TD_TEST_PROGRESSIVE_PUBLIC_OUTPUT"],(;before_raw,publication,
                original,second,reset,later,first_learning,second_learning))
        end
    end
end

@testset "A measured effect further distinguishes the same public outcome" begin
    T=V15Progress
    targets=[Dict("kind"=>"effect","id"=>"observed-effect","domain"=>["left","right"]),
        Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1])]
    weights=[0.5,0.5]
    rows=[[1.0,0.0,0.0,0.0],[0.0,0.0,1.0,0.0]]
    function forecast(values,parameter=0.0)
        return Dict("status"=>"supported","probabilities"=>values,"structural_support"=>values.>0,
            "log_probabilities"=>[p>0 ? log(p) : nothing for p in values],"projections"=>[
                Dict("positions"=>[1],"status"=>"supported","parameter_information"=>0.0),
                Dict("positions"=>[0,1],"status"=>"supported","parameter_information"=>parameter)])
    end
    forecasts=forecast.(rows)
    structure=T.model_information(weights,rows)
    coarse=T.output_information_loss(weights,forecasts,targets,[2];structure,parameter=0.0)
    option=only(T.effect_projection_tests(weights,forecasts,targets,coarse;structure,parameter=0.0))
    @test option.position==1 && option.refined.positions==[1,2] && option.structure_gain≈log(2)
    @test option.witnesses==[(;parent_value=0,values=[0,1],mass=[0.5,0.5])]
    wire(x)=T.parse_json(T.JSON.json(x))
    prediction=wire((;provenance="live_decision",digest="frozen-first",scope="scope",stratum="stratum",
        effect_projection_contract=1,targets,structure_information=structure,
        parameter_information=0.0,weight_events=String[],effect_refinement_tests=[option],
        members=[(;weight,weight_status="supported",forecast=f) for (weight,f) in zip(weights,forecasts)]))
    memory=T.ResponseLearning()
    @test isnothing(T.confirm_effect_projection(memory,prediction,[nothing,0]).refinement)
    @test isnothing(T.confirm_effect_projection(memory,prediction,["left",1]).refinement)
    measured=T.confirm_effect_projection(memory,prediction,["left",0])
    @test measured.refinement==only(prediction["effect_refinement_tests"])
    memory.evaluations["first"]=Dict("prediction"=>"frozen-first","effect_refinement"=>measured.refinement)
    feedback=merge(memory.evaluations["first"],Dict("event"=>"first","actual"=>["left",0]))
    gain=T.circuit_effect_projection_learning(memory,prediction,feedback)
    @test gain.event=="first" && gain.forecast=="frozen-first" && gain.consumer=="published_effect_projection"
    @test gain.parent==[2] && gain.positions==[1,2] && gain.before==gain.after==0
    @test_throws ErrorException T.circuit_effect_projection_learning(memory,prediction,merge(feedback,Dict("prediction"=>"unrelated")))
    mktempdir() do path
        store=T.RunStore(path)
        state=(intervention_closure=T.InterventionClosure(),relations=(transitions=T.TransitionMemory(),))
        fit=(;roots=(),check="original",control=String[],required_endpoints=String[],
            circuit_effect_gain=gain,learning_primary=true)
        work=(;fit,fit.required_endpoints,source=(;learned=false),ticket=(;decision_sha256="original"),frozen=false)
        proof=T.adjudicate_intervention!(store,state,Dict("event_id"=>"first"),work)
        @test proof.verdict=="L" && isempty(proof.control) && proof.circuit_effect_gain==gain
    end
    projection=T.published_effect_projection(memory,["first"],targets,weights,forecasts,[2])
    delete!(prediction,"effect_refinement_tests")
    prediction["effect_abstraction"]=wire(projection)
    prediction["weight_events"]=["first"]
    observed=T.confirm_effect_projection(memory,prediction,["right",0]).observation
    @test observed.source=="first" && observed.result==2 && exp(observed.log_probability)≈0.5
    @test T.confirm_effect_projection(memory,prediction,["right",1]).observation.status=="structural_zero"
    prediction["effect_abstraction"]["positions"]=[2]
    @test_throws ErrorException T.confirm_effect_projection(memory,prediction,["right",0])

    draws=[forecast([0.5,0.0,0.5,0.0],log(2))]
    parent=T.output_information_loss([1.0],draws,targets,[2];structure=0.0,parameter=log(2))
    parameter=only(T.effect_projection_tests([1.0],draws,targets,parent;structure=0.0,parameter=log(2)))
    @test parameter.structure_gain==0.0 && parameter.parameter_gain≈log(2)
end

@testset "Jointly observed output ports can recover information absent from each marginal" begin
    T=V15Progress
    targets=[Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1]),
        Dict("kind"=>"effect","id"=>"first-port","domain"=>["a","b"]),
        Dict("kind"=>"effect","id"=>"second-port","domain"=>["a","b"])]
    parent=[1]
    weights=[0.5,0.5]
    rows=[[0.25,0,0,0.25,0.25,0,0,0.25],[0,0.25,0.25,0,0,0.25,0.25,0]]
    projections=[Dict("positions"=>i,"status"=>"supported","parameter_information"=>0.0)
        for i in ([0],[0,1],[0,2],[0,1,2])]
    forecasts=[Dict("status"=>"supported","probabilities"=>p,"structural_support"=>p.>0,
        "log_probabilities"=>[v>0 ? log(v) : nothing for v in p],"projections"=>projections) for p in rows]
    structure=T.model_information(weights,rows)
    coarse=T.output_information_loss(weights,forecasts,targets,parent;structure,parameter=0.0)
    @test isempty(T.effect_projection_tests(weights,forecasts,targets,coarse;structure,parameter=0.0))
    tests=T.effect_projection_tests(weights,forecasts,targets,coarse;structure,parameter=0.0,contract=2)
    joint=only(tests)
    @test isnothing(joint.position) && joint.refined.positions==[1,2,3]
    @test joint.gain≈log(2) && joint.parameter_gain==0.0
    @test last(joint.witnesses) == (;parent_value=1,values=[0,1,2,3],mass=fill(0.125,4))
    wire(x)=T.parse_json(T.JSON.json(x))
    prediction=wire((;provenance="live_decision",digest="first-forecast",scope="scope",stratum="stratum",
        effect_projection_contract=2,targets,structure_information=structure,parameter_information=0.0,
        weight_events=String[],effect_refinement_tests=tests,
        members=[(;weight,weight_status="supported",forecast) for (weight,forecast) in zip(weights,forecasts)]))
    memory=T.ResponseLearning()
    @test isnothing(T.confirm_effect_projection(memory,prediction,[0,"a",nothing]).refinement)
    @test isnothing(T.confirm_effect_projection(memory,prediction,[0,nothing,"b"]).refinement)
    confirmed=T.confirm_effect_projection(memory,prediction,[0,"a","b"]).refinement
    @test confirmed==only(prediction["effect_refinement_tests"])
    feedback=Dict("prediction"=>prediction["digest"],"event"=>"confirmed","actual"=>[0,"a","b"],"effect_refinement"=>confirmed)
    memory.evaluations["confirmed"]=feedback
    gain=T.circuit_effect_projection_learning(memory,prediction,feedback)
    @test gain.parent==[1] && gain.positions==[1,2,3] && gain.after==1
    published=T.published_effect_projection(memory,["confirmed"],targets,weights,forecasts,parent;contract=2)
    @test published.positions==gain.positions && exp.(published.log_probabilities)≈fill(0.125,8)
    prediction["effect_abstraction"]=wire(published)
    prediction["weight_events"]=["confirmed"]
    delete!(prediction,"effect_refinement_tests")
    observed=T.confirm_effect_projection(memory,prediction,[1,"b","a"]).observation
    @test observed.result==6 && observed.source=="confirmed" && exp(observed.log_probability)≈0.125
end

@testset "Independent executable output queries can select a joint distinction" begin
    T=V15Progress
    action=Dict("id"=>1)
    targets=[Dict("kind"=>"response","id"=>"response","domain"=>[0]),
        Dict("kind"=>"effect","id"=>"count","domain"=>["i0;","i1;"]),
        Dict("kind"=>"effect","id"=>"meter","domain"=>["i0;","i1;"])]
    declarations(before)=[(;claims=[(;before_ref=before,action,window=:final,phase=-1,guard="proven",holds=true,
        channel,definition=channel,definition_version=channel*"-v",query_ref=before*"-"*channel,
        semantic_digest=channel*"-meaning",value=1,reads=[before]) for channel in ("count","meter")])]
    sizes=[1,2,2]
    weights=[0.5,0.5]
    probabilities=[[0.5,0.0,0.0,0.5],[0.0,0.5,0.5,0.0]]
    structure=T.model_information(weights,probabilities)
    projections=[Dict("partition"=>Dict("classes"=>c),"status"=>"supported","parameter_information"=>0.0)
        for c in ([0,0,0,0],[0,0,1,1],[0,1,0,1],[0,1,2,3])]
    forecasts=[Dict("probabilities"=>p,"structural_support"=>p.>0,
        "log_probabilities"=>[v>0 ? log(v) : nothing for v in p],"projections"=>projections) for p in probabilities]
    members=[(;id,weight,forecast,weight_status="supported") for (id,weight,forecast) in zip(("equal","different"),weights,forecasts)]
    design=(;before_ref="before",action,targets,members,scope="scope",stratum="stratum",context="context",
        model_ref="model",schema_digest="schema",weight_version="prior",weight_events=String[],reads=String[],
        conditions=Int[],random=Int[],role=nothing,comparison_domain="domain",question_scope="question",
        covered_members=String[],declared_model_information=structure,structure_information=structure,parameter_information=0.0)
    state=T.ResponseLearning()
    memory=(;state.evaluations,state.effect_evidence,ensemble=(;job=Dict("schema"=>targets)))
    item=(;action,forecasts=declarations(design.before_ref),reason="unvisited",rank=(1,0))
    views=T.effect_query_output_views(targets,item.forecasts,design.before_ref,action)
    bindings=T.effect_refinement_bindings(views,item.forecasts,design.before_ref,action)
    old=T.effect_refinement_plan(memory,design,bindings;coordinates=false,contract=5)
    @test all(t->iszero(t.structure_gain),T.compare_effect_refinements(design,old).candidates)
    decision=(;ranked=[item])
    output=T.output_distinction_proposals(memory,decision,Dict(T.action_key(action)=>design),nothing)
    offer=only(output.offers)
    preference=offer.obligation.output_distinction
    @test offer.information≈log(2)
    @test preference.view.queries==["before-count","before-meter"] && preference.view.mapping.parts==getproperty.(views,:mapping)
    @test T.output_partition_classes(sizes,preference.mapping)==[0,1,2,3]

    select(service)=T.task_arbitration(item,nothing,nothing,nothing,nothing;circuit=output.offers,
        service,program=false,continuing_contact=false,conditional=false,object_probes=false)
    question=only(p.question for p in select(T.ServiceRound()).candidates if p.source==:circuit)
    arbitration=select(T.ServiceRound(1,Set([question]),Dict{String,NamedTuple}(),Set{String}()))
    @test arbitration.choice.reason=="test_output_distinction" && !arbitration.choice.control
    compared=only(T.output_distinction_comparison(arbitration,output.compared).alternatives)
    @test compared.effect_projection_contract==8
    design=only(values(output.prepared))
    plan=T.effect_refinement_plan(memory,design,compared.bindings;preference,contract=8)
    ticket=(;design...,digest="prediction",provenance="live_decision",
        selected_output_distinction=preference,T.effect_refinement_record(design,plan,compared.bindings;preference)...)
    contract=only(T.freeze_question_contracts(arbitration,item,"before",(),nothing;circuit=ticket))
    @test contract.queries==["before-count","before-meter"]
    wire(x)=T.parse_json(T.JSON.json(x))
    p=wire(ticket)
    @test isnothing(T.confirm_effect_projection(memory,p,[0,"i0;",nothing];mass_status="supported").refinement)
    @test isnothing(T.confirm_effect_projection(memory,p,[0,nothing,"i1;"];mass_status="supported").refinement)
    actual=[0,"i0;","i1;"]
    refinement=T.confirm_effect_projection(memory,p,actual;mass_status="supported").refinement
    @test refinement==first(p["effect_refinement_tests"])
    feedback=Dict("effect_refinement"=>refinement,"event"=>"event","actual"=>actual,"prediction"=>p["digest"],
        "effect_scope"=>p["effect_scope"],"model_ref"=>p["model_ref"],"mass_status"=>"supported")
    @test T.question_result(contract,Dict(),(;circuit=feedback))==(:resolved,:output_distinction_refined)
    memory.evaluations["event"]=feedback
    T.remember_effect_evidence!(memory.effect_evidence,feedback)
    gain=T.circuit_effect_projection_learning(memory,p,feedback)
    @test gain.consumer=="published_effect_projection" && gain.after==1

    later=declarations("later")
    later_views=T.effect_query_output_views(targets,later,"later",action)
    later_bindings=T.effect_refinement_bindings(later_views,later,"later",action;contract=6)
    later_design=merge(design,(;before_ref="later"))
    next=T.effect_refinement_plan(memory,later_design,later_bindings;contract=6)
    @test next.parent.source.event=="event" && T.response_digest(next.parent.mapping)==T.response_digest(preference.mapping)
    @test only(next.parent.reads).queries==["later-count","later-meter"]
    missing=T.effect_refinement_plan(memory,later_design,later_bindings[1:1];contract=6)
    @test isnothing(missing.parent.source)
end

@testset "A higher-order distinction uses the exact executable queries on one receipt" begin
    T=V15Progress
    action=Dict("id"=>1)
    store=T.RunStore(mktempdir())
    function receipt(sequence,before,command_action)
        command=T.command_id(sequence)
        reset=iszero(command_action)
        payload=(;game_id="joint-fixture",guid="fixture-guid",state="NOT_FINISHED",levels_completed=0,win_levels=1,
            action_input=(;id=command_action),available_actions=[1],frame=[[[0,0],[0,0]]])
        raw=Vector{UInt8}(codeunits(T.JSON.json(payload)))
        request=T.JSON.json((;game_id=payload.game_id,guid=payload.guid))
        record=Dict("sequence"=>sequence,"command_id"=>command,"before_ref"=>before,"kind"=>(reset ? "reset" : "action"),
            "path"=>(reset ? T.RESET_ROUTE : "/api/cmd/ACTION1"),"request_body"=>request,
            "request_sha256"=>T.content_hash(request),"expected_game_id"=>payload.game_id,"expected_guid"=>payload.guid,
            "http_status"=>200,"response_blob"=>T.write_blob(store,raw),"prediction_ref"=>nothing)
        return T.finalize_receipt(store,record,T.decode_receipt(record,raw))
    end
    before=receipt(1,nothing,0)["event_id"]
    event=receipt(2,before,1)
    id=event["event_id"]
    channels=("a","b","c","unrelated")
    targets=[Dict("kind"=>"response","id"=>"response","domain"=>[0]);
        [Dict("kind"=>"effect","id"=>channel,"domain"=>["i0;","i1;"]) for channel in channels]]
    foreach(t->(t["phase"]="receipt"),targets)
    function claim(before,channel;alias=false,value=1)
        definition=(alias ? "0-" : "1-")*channel
        return (;before_ref=before,action,window=:final,phase=-1,guard="proven",holds=true,
            channel,definition,definition_version=definition*"-v",query_ref=before*"-"*definition,
            semantic_digest=definition*"-meaning",value,reads=[before])
    end
    declarations(before)=[(;claims=[claim(before,channel) for channel in channels])]
    sizes=[1,2,2,2,2]
    weights=[0.5,0.5]
    probabilities=[[iseven(count_ones(i÷2))==even ? 1/8 : 0.0 for i in 0:15] for even in (true,false)]
    structure=T.model_information(weights,probabilities)
    positions=[[1],(c.positions for c in T.effect_projection_positions(targets,[1];contract=3))...]
    projections=[Dict("partition"=>Dict("classes"=>T.output_partition_classes(sizes,(;positions=pos))),
        "status"=>"supported","parameter_information"=>0.0) for pos in positions]
    forecasts=[Dict("status"=>"supported","probabilities"=>p,"structural_support"=>p.>0,
        "log_probabilities"=>[v>0 ? log(v) : nothing for v in p],"projections"=>projections) for p in probabilities]
    members=[(;id,weight,forecast,weight_status="supported",log_weight=log(weight),
        parameters=id*"-point",parameter_checkpoint=id*"-posterior",posterior_ref=id*"-posterior") for
        (id,weight,forecast) in zip(("even","odd"),weights,forecasts)]
    job=Dict("format"=>"frozen-response-fit/v4","schema"=>targets,"schema_digest"=>T.response_digest(targets),
        "targets"=>collect(eachindex(targets)),"baseline"=>fill(1/16,16),"posterior_contract"=>T.response_posterior_contract(targets),
        "construction_events"=>String[],"structures"=>[Dict("identity"=>m.id,"prior"=>m.weight) for m in members])
    publication=Dict("id"=>T.response_digest(job),"job"=>job,"members"=>
        Dict(m.id=>Dict("parameters"=>m.parameters,"posterior"=>m.posterior_ref,"parameter_status"=>"qualified") for m in members))
    model_ref=T.save_circuit_blob(store,publication)
    design=(;before_ref=before,action,targets,members,scope="scope",stratum="stratum",context="context",
        model_ref,schema_digest=job["schema_digest"],weight_version="prior",weight_events=String[],reads=[before],
        baseline=job["baseline"],posterior_contract=job["posterior_contract"],
        conditions=Int[],random=Int[],role=nothing,comparison_domain="domain",question_scope="question",
        covered_members=String[],declared_model_information=structure,structure_information=structure,
        parameter_information=0.0)
    memory,agenda=T.ResponseLearning(),T.RelationAgenda()
    memory.scope=design.scope
    memory.ensemble=(;job)
    item=(;action,forecasts=declarations(before),reason="unvisited",rank=(1,0))
    decision=(;ranked=[item],groups=[])
    views=T.effect_query_output_views(targets,item.forecasts,before,action)
    pairs=T.effect_refinement_bindings(views,item.forecasts,before,action;contract=6,targets)
    old=T.effect_refinement_plan(memory,design,pairs;coordinates=false,contract=6)
    @test all(t->iszero(t.structure_gain),T.compare_effect_refinements(design,old).candidates)
    output=T.output_distinction_proposals(memory,decision,Dict(T.action_key(action)=>design),nothing)
    offer=only(c for c in output.offers if length(c.obligation.output_distinction.view.sources)==3)
    preference=offer.obligation.output_distinction
    @test preference.view.queries==[before*"-1-"*c for c in ("a","b","c")] && offer.information≈log(2)
    @test length(output.offers)==2  # The other offered partition also observes the fourth port.
    select(service)=T.task_arbitration(item,nothing,nothing,nothing,nothing;circuit=output.offers,
        service,program=false,continuing_contact=false,conditional=false,object_probes=false)
    question=only(p.question for p in select(T.ServiceRound()).candidates
        if p.source==:circuit && p.output_distinction==preference)
    arbitration=select(T.ServiceRound(1,Set([question]),Dict{String,NamedTuple}(),Set{String}()))
    @test arbitration.choice.output_distinction==preference && !arbitration.choice.control
    ticket=T.freeze_circuit_prediction(memory,agenda,"context",decision,item,nothing,before,event["command_ref"],
        output.prepared;preference)
    contract=only(T.freeze_question_contracts(arbitration,item,before,(),nothing;circuit=ticket))
    @test ticket.effect_projection_contract==8 && contract.queries==preference.view.queries
    p=T.parse_json(T.JSON.json(ticket))
    actual=[0,"i0;","i1;","i1;",nothing]
    read(q,value;ref=id)=(;q.query_ref,q.definition,q.definition_version,q.semantic_digest,q.channel,q.window,q.phase,event=ref,
        actual=value,raw_value=value,applicability=:applicable,observable=true,status=value==q.value ? :supported : :refuted)
    checks=read.(only(item.forecasts).claims[1:3],[0,1,1])
    confirmed(rows)=T.confirm_joint_effect_bindings!(Set{String}(),p["effect_query_bindings"],(),rows,actual;
        event=id,readable=true)
    for substitute in (merge(checks[3],(;event="foreign")),read(claim(before,"c";alias=true),1),
            merge(checks[3],(;phase=0)))
        wrong=[checks[1:2];substitute]
        @test isnothing(T.confirm_effect_projection(memory,p,actual;mass_status="supported",confirmed=confirmed(wrong)).refinement)
    end
    sealed=confirmed(checks)
    @test T.effect_view_identity(preference.view) in sealed
    effects=T.PublicEffects(id,before,action,0,1,T.LocalEffect[],T.Pixel[],String[],Dict{String,Any}(),
        true,0,T.MeterBinding[],String[])
    push!(agenda.samples,T.RelationSample(effects,0,1,"context","context","response",0,1,
        "NOT_FINISHED",false,true,[1],nothing,nothing,nothing,NamedTuple[]))
    feedback=T.settle_circuit_prediction!(memory,store,ticket,agenda;event,declarations=item.forecasts,checks)
    @test feedback["actual"]==actual && feedback["effect_refinement"]==first(p["effect_refinement_tests"])
    @test T.question_result(contract,Dict(),(;circuit=feedback))==(:resolved,:output_distinction_refined)
    @test T.circuit_effect_projection_learning(memory,p,feedback).consumer=="published_effect_projection"
    command=event["command_ref"]
    T.atomic_json(T.store_path(store,"decisions",command*".json"),(;circuit_prediction=ticket,effect_declarations=item.forecasts))
    check_path=T.store_path(store,"checks",command*".json")
    T.atomic_json(check_path,(;event_ref=id,effect_query_checks=checks))
    restored=T.ResponseLearning()
    restored.observations[id]=T.frozen_response_features(id,item.forecasts,checks)
    refs=(;memory.evaluation_refs)
    T.restore_circuit_evaluations!(restored,store,agenda,refs)
    @test restored.evaluations[id]==feedback
    T.atomic_json(check_path,(;event_ref=id,effect_query_checks=[checks[1:2];read(claim(before,"c";alias=true),1)]))
    @test_throws ErrorException T.restore_circuit_evaluations!(restored,store,agenda,refs)

    later=only(declarations("later")).claims
    aliased=claim("later","c";alias=true)
    function later_plan(claims)
        later_declarations=[(;claims)]
        views=T.effect_query_output_views(targets,later_declarations,"later",action)
        bindings=T.effect_refinement_bindings(views,later_declarations,"later",action;contract=7,targets)
        return T.effect_refinement_plan(memory,merge(design,(;before_ref="later")),bindings;contract=7)
    end
    next=later_plan([later;aliased])
    @test next.parent.source.event==id && only(next.parent.reads).queries==["later-1-a","later-1-b","later-1-c"]
    @test isnothing(later_plan([filter(q->q.channel!="c",later);aliased]).parent.source)

    T.atomic_json(check_path,(;event_ref=id,effect_query_checks=checks))
    extra=Dict("kind"=>"effect","id"=>"extra","domain"=>["i0;","i1;"],"phase"=>"receipt")
    reversed=merge(targets[4],Dict("domain"=>reverse(targets[4]["domain"])))
    extended=[targets[1],targets[3],extra,reversed,targets[2],targets[5]]
    extended_sizes=length.(getindex.(extended,"domain"))
    strides=[prod(extended_sizes[i+1:end];init=1) for i in eachindex(extended)]
    digit(k,i)=mod(div(k,strides[i]),extended_sizes[i])
    new_probability=[iseven(digit(k,2)+1-digit(k,4)+digit(k,5)) ? 1/16 : 0.0 for k in 0:31]
    positions=[[1],(c.positions for c in T.effect_projection_positions(extended,[1];contract=3))...]
    new_claims=[only(declarations(id)).claims;claim(id,"extra")]
    new_item=merge(item,(;forecasts=[(;claims=new_claims)]))
    views=T.effect_query_output_views(extended,new_item.forecasts,id,action)
    maps=[[(;positions=pos) for pos in positions];getproperty.(views,:mapping)]
    classes=unique([T.output_partition_classes(extended_sizes,m) for m in maps])
    projections=[Dict("partition"=>Dict("classes"=>col),"status"=>"supported","parameter_information"=>0.0)
        for col in classes]
    forecast=Dict("status"=>"supported","probabilities"=>new_probability,"structural_support"=>new_probability.>0,
        "log_probabilities"=>[v>0 ? log(v) : nothing for v in new_probability],"projections"=>projections)
    next_member=merge(members[1],(;weight=1.0,log_weight=0.0,forecast))
    expanded_job=merge(job,Dict("schema"=>extended,"schema_digest"=>T.response_digest(extended),
        "targets"=>collect(eachindex(extended)),"baseline"=>fill(1/32,32),
        "posterior_contract"=>T.response_posterior_contract(extended),"construction_events"=>[id],
        "structures"=>[Dict("identity"=>next_member.id,"prior"=>1.0)]))
    expanded_publication=Dict("id"=>T.response_digest(expanded_job),"job"=>expanded_job,
        "members"=>Dict(next_member.id=>publication["members"][next_member.id]))
    expanded_ref=T.save_circuit_blob(store,expanded_publication)
    expanded=merge(design,(;before_ref=id,reads=[id],scope="expanded",model_ref=expanded_ref,
        targets=extended,schema_digest=expanded_job["schema_digest"],baseline=expanded_job["baseline"],
        posterior_contract=expanded_job["posterior_contract"],members=[next_member],declared_model_information=0.0,
        structure_information=0.0))
    memory.ensemble=(;job=expanded_job)
    memory.scope=expanded.scope
    new_event=receipt(3,id,1)
    new_id=new_event["event_id"]
    new_decision=(;ranked=[new_item],groups=[])
    next_ticket=T.freeze_circuit_prediction(memory,agenda,"context",new_decision,new_item,nothing,id,new_event["command_ref"],
        Dict(T.action_key(action)=>expanded))
    @test next_ticket.effect_scope!=p["effect_scope"] && next_ticket.effect_input==p["effect_input"]
    @test next_ticket.effect_history==[id] && next_ticket.effect_abstraction.event==id
    @test exp.(filter(!isnothing,next_ticket.effect_abstraction.log_probabilities))≈fill(0.25,4)
    @test count(isnothing,next_ticket.effect_abstraction.log_probabilities)==4
    incompatible=copy(extended)
    incompatible[4]=merge(reversed,Dict("domain"=>["i1;","i0;","i2;"]))
    @test isnothing(T.lift_effect_mapping(p["effect_refinement_tests"][1]["refined"]["partition"],
        T.align_effect_targets(targets,incompatible)))

    effect=T.PublicEffects(new_id,id,action,0,1,T.LocalEffect[],T.Pixel[],String[],Dict{String,Any}(),
        true,0,T.MeterBinding[],String[])
    push!(agenda.samples,T.RelationSample(effect,0,1,"context","context","response",1,2,
        "NOT_FINISHED",false,true,[1],nothing,nothing,nothing,NamedTuple[]))
    reads=[read(q,v;ref=new_id) for (q,v) in zip(new_claims[1:3],(0,1,0))]
    rejected=T.settle_circuit_prediction!(memory,store,next_ticket,agenda;
        event=new_event,declarations=new_item.forecasts,checks=reads)
    @test rejected["effect_withdrawal"]["source"]["event"]==id
    after=T.effect_refinement_plan(memory,merge(design,(;effect_input=p["effect_input"])),
        ticket.effect_query_bindings;contract=8)
    @test after.history==[id,new_id] && isnothing(after.parent.source)

    new_command=new_event["command_ref"]
    T.atomic_json(T.store_path(store,"decisions",new_command*".json"),
        (;circuit_prediction=next_ticket,effect_declarations=new_item.forecasts))
    T.atomic_json(T.store_path(store,"checks",new_command*".json"),(;event_ref=new_id,effect_query_checks=reads))
    restored.observations[new_id]=T.frozen_response_features(new_id,new_item.forecasts,reads)
    T.restore_circuit_evaluations!(restored,store,agenda,(;memory.evaluation_refs))
    @test restored.evaluations[new_id]==rejected
    recovered=T.effect_refinement_plan(restored,merge(design,(;effect_input=p["effect_input"])),
        ticket.effect_query_bindings;contract=8)
    @test recovered.history==after.history && isnothing(recovered.parent.source)
end

@testset "A later action can refine an already learned output view" begin
    T=V15Progress
    targets=[Dict("kind"=>"response","id"=>"state","domain"=>[0]),
        Dict("kind"=>"effect","id"=>"first-port","domain"=>["a","b"]),
        Dict("kind"=>"effect","id"=>"second-port","domain"=>["a","b"])]
    base=[1]
    weights=[0.5,0.5]
    rows=[[0.5625,0.1875,0.1875,0.0625],[0.0625,0.1875,0.1875,0.5625]]
    projections=[Dict("positions"=>i,"status"=>"supported","parameter_information"=>0.0)
        for i in ([0],[0,1],[0,2],[0,1,2])]
    forecasts=[Dict("status"=>"supported","probabilities"=>p,"structural_support"=>trues(4),
        "log_probabilities"=>log.(p),"projections"=>projections) for p in rows]
    structure=T.model_information(weights,rows)
    loss(positions)=T.output_information_loss(weights,forecasts,targets,positions;structure,parameter=0.0)
    tests(parent)=T.effect_projection_tests(weights,forecasts,targets,loss(parent);structure,parameter=0.0,contract=3)
    wire(x)=T.parse_json(T.JSON.json(x))
    initial=wire((;provenance="live_decision",digest="first-forecast",scope="scope",stratum="stratum",
        effect_projection_contract=3,targets,structure_information=structure,parameter_information=0.0,
        weight_events=String[],effect_refinement_tests=tests(base),
        members=[(;weight,weight_status="supported",forecast) for (weight,forecast) in zip(weights,forecasts)]))
    memory=T.ResponseLearning()
    first=T.confirm_effect_projection(memory,initial,[0,"a",nothing])
    @test first.refinement["refined"]["positions"]==[1,2]
    memory.evaluations["first"]=Dict("prediction"=>"first-forecast","effect_refinement"=>first.refinement)
    function during(events,digest)
        published=T.published_effect_projection(memory,events,targets,weights,forecasts,base;contract=3)
        return merge(initial,wire((;weight_events=events,digest,effect_abstraction=published,
            effect_parent_loss=loss(published.positions),effect_refinement_tests=tests(published.positions))))
    end
    second=during(["first"],"second-forecast")
    own=T.confirm_effect_projection(memory,second,[0,"a","b"])
    @test own.observation.source=="first" && own.observation.result==0
    @test own.refinement["parent"]==[1,2] && own.refinement["refined"]["positions"]==[1,2,3]
    @test own.refinement["gain"]≈structure-loss([1,2]).structure_retained
    @test isnothing(T.confirm_effect_projection(memory,second,[0,"a",nothing]).refinement)
    forged=deepcopy(second)
    forged["effect_parent_loss"]["positions"]=[1]
    @test_throws ErrorException T.confirm_effect_projection(memory,forged,[0,"a","b"])
    feedback=Dict("prediction"=>"second-forecast","event"=>"second","actual"=>[0,"a","b"],"effect_refinement"=>own.refinement)
    memory.evaluations["second"]=feedback
    gain=T.circuit_effect_projection_learning(memory,second,feedback)
    @test gain.parent==[1,2] && gain.positions==[1,2,3]
    third=during(["first","second"],"third-forecast")
    final=T.confirm_effect_projection(memory,third,[0,"b","a"])
    @test final.observation.source=="second" && final.observation.result==2
    @test isnothing(final.refinement) && isempty(third["effect_refinement_tests"])
end

@testset "Effect refinements use a common information measure and preserve partial observations" begin
    T=V15Progress
    targets=[Dict("kind"=>"response","id"=>"response","domain"=>[0]),
             Dict("kind"=>"effect","id"=>"value","domain"=>[0,1,2])]
    query=(;mapping=(;matches=[(;position=2,value=1)]),version="v",queries=["q"],definitions=[("effect","semantic")])
    parent=(;positions=[1])
    child=T.refined_effect_mapping(parent,query.mapping)
    projections=[Dict("partition"=>Dict("classes"=>T.output_partition_classes([1,3],mapping)),
                      "status"=>"supported","parameter_information"=>kept)
        for (mapping,kept) in ((parent,0.0),(child,0.08))]
    probabilities=[[0.7,0.2,0.1],[0.1,0.8,0.1]]
    forecasts=[Dict("probabilities"=>row,"log_probabilities"=>log.(row),"structural_support"=>trues(3),
                    "projections"=>projections) for row in probabilities]
    structure=T.model_information([0.5,0.5],probabilities)
    design=(;declared_model_information=structure+0.2,targets,scope="scope",stratum="input",
        weight_events=String[],structure_information=structure,parameter_information=0.2,
        members=[(;weight=0.5,weight_status="supported",forecast) for forecast in forecasts])
    bindings=[query]
    plan=T.effect_refinement_plan(T.ResponseLearning(),design,bindings)
    tests=T.effect_refinement_record(design,plan,bindings).effect_refinement_tests
    @test length(tests)==2
    @test all(t->t.information_target=="structure" && t.gain==t.structure_gain,tests)
    @test only(t for t in tests if hasproperty(t.view,:version)).parameter_gain≈0.08
    extra=[targets;Dict("kind"=>"effect","id"=>"other","domain"=>[0,1])]
    conjunction=(;matches=[(;position=2,value=1),(;position=3,value=1)])
    @test T.observed_effect_partition(extra,[0,0,nothing],conjunction)==0
    @test isnothing(T.observed_effect_partition(extra,[0,1,nothing],conjunction))
end

@testset "A partial receipt can refute a parent of an unread output refinement" begin
    T=V15Progress
    targets=[Dict("kind"=>(i==1 ? "response" : "effect"),"id"=>string(i),"domain"=>(i==1 ? [0] : [0,1]))
        for i in 1:4]
    lineage=[(;event="event-$i",forecast="forecast-$i",mapping=(;positions=collect(1:i+1))) for i in 1:3]
    logs=[fill(log(1/6),6);nothing;nothing]
    forecast=Dict("log_probabilities"=>logs,"structural_support"=>map(!isnothing,logs))
    p=Dict("targets"=>targets,"members"=>[Dict("weight_status"=>"supported","log_weight"=>0.0,"forecast"=>forecast)])
    plan=(;parent=(;lineage))
    result=T.effect_projection_withdrawal(p,[0,1,1,nothing],plan)
    @test result.source.event=="event-2"
    @test getproperty.(result.removed,:event)==["event-2","event-3"]
    @test result.parent.mapping==first(lineage).mapping
    @test isnothing(T.effect_projection_withdrawal(p,[0,1,nothing,nothing],plan))
end

@testset "Qualified controlled operators begin at the measured prefix and reach ordinary forecasts" begin
    T=V15Progress
    memory,agenda=T.ResponseLearning(),T.RelationAgenda()
    visible=zeros(UInt8,4,4)
    changed=copy(visible)
    changed[1,1]=1
    function readback(id,before,action,frame)
        choice=Dict("id"=>action)
        event=Dict("event_id"=>id,"before_ref"=>before,"command_ref"=>"command-"*id,"action"=>choice)
        observation=T.PublicObservation("game","run",[frame],"NOT_FINISHED",0,1,choice,[1,2,3],false)
        return (;event,observation)
    end
    function confirm(before,after)
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
    end
    reset=readback("reset",nothing,0,visible)
    first=readback("prefix","reset",3,visible)
    confirm(reset,first)
    T.observe_response!(memory,agenda)
    context=T.relation_context(first.observation)
    prefix=T.recorded_history_prefix(agenda,context)
    outcome=only(prefix.steps).output
    anchor=foldl((parent,s)->T.response_digest([parent,s.input,s.output]),prefix.steps;
        init=T.response_digest(["controlled-history-prefix",prefix.origin]))
    scopes=Dict{String,Any}()
    scope=T.response_digest((;prefix.origin,scopes,projection="all_declared_action_prefixes"))
    steps=[["1:-1:-1",outcome],["2:-1:-1",outcome]]
    operator(action,value,probability)=Dict("test"=>[action,value],"matrix"=>[[probability]])
    query=Dict("status"=>"qualified","prefix"=>anchor,"steps"=>steps,"later_tickets"=>["test"],
        "blocked_later_tickets"=>[],"termination"=>[1.0],"state"=>[1.0],
        "operators"=>[operator(steps[1][1],outcome,0.75),operator(steps[1][1],"alternative",0.25),
            operator(steps[2][1],outcome,1.0)])
    block=Dict("origin"=>prefix.origin,"scope"=>scope,"training_tickets"=>["train"],
        "validation_tickets"=>["test"],"queries"=>[query])
    spec=Dict("method"=>"prospective-empirical-hankel-svd","scope"=>"preregistered_action_prefixes",
        "overlapping_tickets"=>[],"blocks"=>[block])
    protocol(ticket)=Dict("ticket"=>ticket,"origin"=>prefix.origin,"scopes"=>scopes,"prefix"=>anchor,
        "projection"=>"all_declared_action_prefixes","steps"=>steps,"status"=>"completed",
        "receipts"=>[Dict("event"=>"evidence-"*ticket,"applied"=>true)])
    spectral=Dict("origin"=>"other-passive-origin","prospective_identification"=>spec)
    record=(;format="response-history/v3",spectral,scopes,prospective_tests=[protocol("train"),protocol("test")],episodes=[])
    mktempdir() do path
        store=T.RunStore(path)
        @testset "A missing response is offered, selected and measured under its own frozen protocol" begin
            missing=Dict("status"=>"unknown","reason"=>"missing_controlled_one_step_domain","prefix"=>anchor,
                "steps"=>steps,"required_protocols"=>[[last(steps)]])
            need_spec=merge(spec,Dict("blocks"=>[merge(block,Dict("queries"=>[missing]))]))
            need_record=merge(record,(;spectral=merge(spectral,Dict("prospective_identification"=>need_spec)),
                episodes=[Dict("steps"=>[Dict("event"=>"evidence-train")])]))
            learner=T.ResponseLearning()
            learner.level=0
            learner.spectral_ref=T.save_circuit_blob(store,need_record)
            learner.spectral=T.history_spectral_record(T.circuit_blob(store,learner.spectral_ref))
            current_public_prefix=(origin=prefix.origin,steps=[
                merge(only(prefix.steps),(event="evidence-train",))])
            @test isempty(T.frozen_future_tests(learner,current_public_prefix,nothing,"duplicate-prefix",scopes))
            work=T.history_experiment(learner,agenda,context,0;before_ref="prefix")
            @test only(work.next_tests).window==1
            @test only(work.next_tests).requirement.reason=="missing_controlled_one_step_domain"
            baseline=(;action=Dict("id"=>1),reason="test",rank=1)
            @test isempty(T.history_test_proposals(work,(;ranked=[baseline]),[1,3]))
            offered=T.history_test_proposals(work,(;ranked=[baseline]),[1,2,3])
            choice=T.task_arbitration(baseline,nothing,nothing,offered,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false)
            @test choice.choice.action==Dict("id"=>2) && choice.history_starts==[choice.choice.question]
            selected=T.history_dispatch_ticket(choice)
            measured=readback("measured-missing","prefix",2,visible)
            plan=T.freeze_history_prediction(learner,agenda,context,measured.event["action"],"prefix","command-measured-missing";
                selected_ticket=selected)
            @test only(plan.future_tests).controlled_requirement==only(work.next_tests).requirement
            copied=deepcopy(agenda)
            T.observe_relations!(copied,first,measured,T.observed_effects(first,measured),nothing,NamedTuple[],nothing)
            read=T.settle_history_prediction!(learner,store,plan,copied;event=measured.event)
            @test only(read.protocols).status=="completed" && only(read.future_tests).status=="matched"
            @test isempty(T.frozen_future_tests(learner,prefix,nothing,"prefix",scopes))
        end
        @testset "An open operator asks at the measured target prefix" begin
            root=T.response_digest(["controlled-history-prefix",prefix.origin])
            missing=Dict("status"=>"unknown","reason"=>"unclosed_controlled_operator","prefix"=>anchor,
                "steps"=>steps,"required_cells"=>[Dict("prefix"=>root,"steps"=>reverse(steps))])
            need_spec=merge(spec,Dict("blocks"=>[merge(block,Dict("queries"=>[missing],"training_tickets"=>["train","target"]))]))
            target_protocol=merge(protocol("target"),Dict("prefix"=>root,"steps"=>[last(steps)]))
            need_record=merge(record,(;spectral=merge(spectral,Dict("prospective_identification"=>need_spec)),
                prospective_tests=[record.prospective_tests;target_protocol]))
            learner=T.ResponseLearning()
            learner.level=0
            learner.spectral_ref=T.save_circuit_blob(store,need_record)
            learner.spectral=T.history_spectral_record(T.circuit_blob(store,learner.spectral_ref))
            @test isempty(T.frozen_future_tests(learner,prefix,nothing,"wrong-root",scopes))
            initial=T.RelationAgenda()
            work=T.history_experiment(learner,initial,prefix.origin,0;before_ref="fresh-root")
            offered=only(work.next_tests)
            @test offered.prefix==root && offered.source=="evidence-target" && offered.requirement.query_prefix==anchor
            @test offered.action=="2:-1:-1" && offered.window==2
            baseline=(;action=Dict("id"=>1),reason="test",rank=1)
            proposals=T.history_test_proposals(work,(;ranked=[baseline]),[1,2])
            choice=T.task_arbitration(baseline,nothing,nothing,proposals,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false)
            @test choice.choice.action==Dict("id"=>2)
            plan=T.freeze_history_prediction(learner,initial,prefix.origin,choice.choice.action,"fresh-root","fresh-command";
                selected_ticket=T.history_dispatch_ticket(choice))
            @test only(plan.future_tests).controlled_requirement==offered.requirement
        end
        @testset "A witnessed shift can request a new independently measured basis row" begin
            root=T.response_digest(["controlled-history-prefix",prefix.origin])
            head=only(prefix.steps)
            symbol=[head.input,head.output]
            parent_protocol=merge(protocol("parent"),Dict("prefix"=>root,"steps"=>[symbol,steps[1]],
                "receipts"=>[Dict("event"=>"basis-transition","input"=>head.input,"output"=>head.output,"applied"=>true),
                    Dict("event"=>"basis-continuation","applied"=>true)]))
            extension=Dict("parent"=>root,"prefix"=>anchor,"head"=>symbol,"ticket"=>"parent",
                "first_event"=>"basis-transition","source"=>"basis-continuation")
            missing=Dict("status"=>"unknown","reason"=>"unclosed_controlled_operator","prefix"=>root,
                "steps"=>parent_protocol["steps"],"basis_extension"=>extension,
                "required_cells"=>[Dict("prefix"=>anchor,"steps"=>[steps[1]])])
            need_block=merge(block,Dict("queries"=>[missing],"training_tickets"=>["parent"],"validation_tickets"=>String[]))
            need_spectral=merge(spectral,Dict("prospective_identification"=>merge(spec,Dict("blocks"=>[need_block]))))
            need_record=merge(record,(;spectral=need_spectral,prospective_tests=[parent_protocol]))
            learner=T.ResponseLearning()
            learner.level=0
            learner.spectral_ref=T.save_circuit_blob(store,need_record)
            learner.spectral=T.history_spectral_record(T.circuit_blob(store,learner.spectral_ref))
            work=T.history_experiment(learner,agenda,context,0;before_ref="prefix")
            candidate=only(work.next_tests)
            @test candidate.source=="basis-continuation" && candidate.prefix==anchor
            @test candidate.requirement.basis_extension==extension && candidate.requirement.query_prefix==root
            baseline=(;action=Dict("id"=>2),reason="test",rank=1)
            proposals=T.history_test_proposals(work,(;ranked=[baseline]),[1,2,3])
            choice=T.task_arbitration(baseline,nothing,nothing,proposals,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false)
            @test choice.choice.action==Dict("id"=>1)
            plan=T.freeze_history_prediction(learner,agenda,context,choice.choice.action,"prefix","basis-command";
                selected_ticket=T.history_dispatch_ticket(choice))
            wire=T.parse_json(T.JSON.json(only(plan.future_tests)))
            @test T.checked_future_test(wire,T.circuit_blob(store,learner.spectral_ref),
                Set(["basis-transition","basis-continuation"]))
            extension["first_event"]="unrelated"
            @test_throws ErrorException T.controlled_history_requirements(need_spectral,[parent_protocol])
        end
        @testset "An independent later counterexample supplies the next ordinary history test" begin
            actual=[steps[1],[steps[2][1],"unmodeled"]]
            later_rows=[Dict("event"=>"later-"*string(i),"input"=>pair[1],"output"=>pair[2],"applied"=>true)
                        for (i,pair) in enumerate(actual)]
            later=merge(protocol("test"),Dict("receipts"=>later_rows))
            counterexample=Dict("ticket"=>"test","events"=>["later-1","later-2"],"likelihood"=>nothing)
            rejected=Dict("status"=>"unknown","reason"=>"unpredicted_later_protocol_output","prefix"=>anchor,
                "steps"=>steps,"later_counterexample"=>counterexample,
                "required_cells"=>[Dict("prefix"=>anchor,"steps"=>actual)])
            need_block=merge(block,Dict("queries"=>[rejected]))
            need_spectral=merge(spectral,Dict("prospective_identification"=>merge(spec,Dict("blocks"=>[need_block]))))
            need_record=merge(record,(;spectral=need_spectral,prospective_tests=[protocol("train"),later]))
            learner=T.ResponseLearning()
            learner.level=0
            learner.spectral_ref=T.save_circuit_blob(store,need_record)
            learner.spectral=T.history_spectral_record(T.circuit_blob(store,learner.spectral_ref))
            work=T.history_experiment(learner,agenda,context,0;before_ref="prefix")
            candidate=only(work.next_tests)
            @test candidate.source=="later-2" && candidate.requirement.later_counterexample==counterexample
            @test isempty(work.edges)
            preferred=(;action=Dict("id"=>2),reason="test",rank=1)
            proposals=T.history_test_proposals(work,(;ranked=[preferred]),[1,2,3])
            choice=T.task_arbitration(preferred,nothing,nothing,proposals,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false)
            @test choice.choice.action==Dict("id"=>1)
            plan=T.freeze_history_prediction(learner,agenda,context,choice.choice.action,"prefix","revision-command";
                selected_ticket=T.history_dispatch_ticket(choice))
            @test only(plan.future_tests).steps==actual && isnothing(plan.distribution)
            counterexample["events"]=["later-1"]
            @test_throws ErrorException T.controlled_history_requirements(need_spectral,[protocol("train"),later])
        end
        @testset "A closed operator discrepancy reopens only its confirmed measurement" begin
            actual=[[steps[1][1],"unmodeled"],steps[2]]
            rows=[Dict("event"=>"measurement-"*string(i),"input"=>pair[1],"output"=>pair[2],"applied"=>true)
                  for (i,pair) in enumerate(actual)]
            measured=merge(protocol("train"),Dict("receipts"=>rows))
            cell=[actual[1]]
            discrepancy=Dict("ticket"=>"train","prefix"=>anchor,"steps"=>cell,"events"=>["measurement-1"],
                "measured"=>0.5,"projected"=>0.25)
            failed=Dict("status"=>"unknown","reason"=>"inconsistent_controlled_operator","prefix"=>anchor,
                "steps"=>steps,"fit_discrepancy"=>discrepancy,"required_cells"=>[Dict("prefix"=>anchor,"steps"=>cell)])
            need_block=merge(block,Dict("queries"=>[failed]))
            need_spectral=merge(spectral,Dict("prospective_identification"=>merge(spec,Dict("blocks"=>[need_block]))))
            need_record=merge(record,(;spectral=need_spectral,prospective_tests=[measured,protocol("test")]))
            learner=T.ResponseLearning()
            learner.level=0
            learner.spectral_ref=T.save_circuit_blob(store,need_record)
            learner.spectral=T.history_spectral_record(T.circuit_blob(store,learner.spectral_ref))
            work=T.history_experiment(learner,agenda,context,0;before_ref="prefix")
            candidate=only(work.next_tests)
            @test candidate.source=="measurement-1" && candidate.requirement.fit_discrepancy==discrepancy
            @test candidate.window==1 && isempty(work.edges)
            @test only(T.history_test_proposals(work,(;ranked=[(;action=Dict("id"=>2),reason="test",rank=1)]),
                [1,2,3])).action==Dict("id"=>1)
            discrepancy["events"]=["measurement-2"]
            @test_throws ErrorException T.controlled_history_requirements(need_spectral,[measured,protocol("test")])
        end
        @testset "A measured distinction between aliased states freezes the required shift" begin
            root=T.response_digest(["controlled-history-prefix",prefix.origin])
            symbol=steps[1]
            function measured(ticket,at,value)
                row=Dict("event"=>"measurement-"*ticket,"input"=>symbol[1],"output"=>value,"applied"=>true)
                return merge(protocol(ticket),Dict("prefix"=>at,"receipts"=>[row]))
            end
            records=[measured("train",anchor,symbol[2]),measured("other",root,"different")]
            cells=map(records) do row
                only_read=only(row["receipts"])
                matches=only_read["output"]==symbol[2]
                observed=[Dict("ticket"=>row["ticket"],"events"=>[only_read["event"]],"matches"=>matches)]
                Dict("prefix"=>row["prefix"],"observed"=>observed,"opportunities"=>1,"missing"=>[],
                    "matched"=>Int(matches),"probability"=>Float64(matches))
            end
            refinement=Dict("symbol"=>symbol,"steps"=>[symbol],"measured"=>cells)
            required=[steps[2],symbol]
            failed=Dict("status"=>"unknown","reason"=>"unclosed_controlled_operator","prefix"=>anchor,
                "steps"=>steps,"basis_refinement"=>refinement,
                "required_cells"=>[Dict("prefix"=>anchor,"steps"=>required)])
            need_block=merge(block,Dict("queries"=>[failed],"training_tickets"=>["train","other"],"validation_tickets"=>String[]))
            need_spectral=merge(spectral,Dict("prospective_identification"=>merge(spec,Dict("blocks"=>[need_block]))))
            experiment=only(T.controlled_history_requirements(need_spectral,records))
            @test experiment.steps==required && experiment.controlled_requirement.basis_refinement==refinement
            @test experiment.prefix==anchor && experiment.source=="measurement-train"
            cells[2]["probability"]=1.0
            @test_throws ErrorException T.controlled_history_requirements(need_spectral,records)
        end
        memory.spectral_ref=T.save_circuit_blob(store,record)
        memory.spectral=T.history_spectral_record(T.circuit_blob(store,memory.spectral_ref))
        current=T.history_experiment(memory,agenda,context,0;before_ref="prefix")
        @test current.edges[steps[1][1]][outcome]≈0.75 && !haskey(current.edges,steps[2][1])
        @test current.reads==["evidence-test","evidence-train"]
        second=readback("second","prefix",1,visible)
        p=T.freeze_history_prediction(memory,agenda,context,second.event["action"],"prefix","command-second")
        @test p.controlled.anchor==anchor && isempty(p.controlled.suffix) && p.reads==["prefix"]
        @test p.distribution[outcome]≈0.75
        confirm(first,second)
        agenda.history_scopes[context]=T.RelationHistoryScope(2,true)
        feedback=T.settle_history_prediction!(memory,store,p,agenda;event=second.event)
        @test feedback.controlled.status=="scored" && exp(feedback.log_probability)≈0.75
        delete!(agenda.history_scopes,context)
        extended=T.recorded_history_prefix(agenda,context)
        next=T.controlled_history_state(memory.spectral,memory.spectral_ref,extended,scopes)
        @test collect(keys(next))==[steps[2][1]] && next[steps[2][1]].evidence.suffix==["second"]
        third=readback("third","second",2,changed)
        p=T.freeze_history_prediction(memory,agenda,context,third.event["action"],"second","command-third")
        @test p.controlled.suffix==["second"] && p.distribution[outcome]==1
        T.atomic_json(T.store_path(store,"events","third.json"),third.event)
        T.atomic_json(T.store_path(store,"decisions","command-third.json"),(;history_prediction=p))
        confirm(second,third)
        failed=T.settle_history_prediction!(memory,store,p,agenda;event=third.event)
        @test failed.controlled.status=="outside_observed_outputs" && failed.log_probability===nothing
        @test T.settle_history_prediction!(memory,store,p,agenda;event=third.event)==failed
        @test isempty(T.controlled_history_state(memory.spectral,memory.spectral_ref,extended,scopes,
            memory.history.controlled_refutations))
        refs=T.response_artifact_refs(memory)
        recovered=T.ResponseLearning()
        T.restore_response_artifacts!(recovered,store,agenda,nothing;refs)
        @test recovered.history.controlled_refutations==Dict(p.controlled.key=>"third")
    end
end

@testset "Confirmed holds close a queried binding once per history" begin
    T=V15Progress
    agenda, search = T.RelationAgenda(), T.PublicFrontier()
    board = zeros(UInt8,4,4)
    available = [1,2]
    recorded(ref,previous,id) = (event=Dict("event_id"=>ref,"before_ref"=>previous),
        observation=T.PublicObservation("game","run",[board],"NOT_FINISHED",0,1,
            Dict("id"=>id),available,false))
    before = recorded("reset",nothing,0)
    for i in 1:3
        frozen=T.frozen_context_coverage(search,agenda,before.observation)
        after=recorded("hold-$i",before.event["event_id"],1)
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),
            nothing,NamedTuple[],nothing)
        @test isnothing(T.frontier_observe!(search,agenda))
        gain=T.frontier_binding_gain(search,agenda,frozen)
        if i<3
            @test gain.event==after.event["event_id"] && gain.before==before.event["event_id"]
            @test gain.outcome==(context=frozen.context,state="NOT_FINISHED",advanced=false)
        else
            @test isnothing(gain)
        end
        before=after
    end
end

@testset "Endpoint learning is tied to a new observed scope exclusion" begin
    T=V15Progress
    candidate=T.TransitionCandidate(T.EdgeDisplacement(3,3,(0,0,0,2),1),
        T.TransitionCondition(),0,"version",String[],Dict(),Dict(),Dict(),Set(),false,Set(),true)
    memory=T.TransitionMemory()
    memory.candidates["endpoint"]=candidate
    old=T.endpoint_domain_definition("endpoint",candidate)
    T.restrict_transition!(candidate,"event","signature","context")
    new=T.endpoint_domain_definition("endpoint",candidate)
    revision=(;kind="endpoint_domain",domain_continuous=true,event_ref="event",signature="signature",context="context",
        parent_meaning=old,replacement_meaning=new,withdrawn=T.semantic_hash(old),replacement=T.semantic_hash(new),
        refuted_queries=["query"])
    query=(;query_ref="query",event="event",observable=true,independent=true,window=:final,applicability=:applicable,
        agreement=:refuted)
    row=(;key="endpoint",revision,queries=[query])
    changes=NamedTuple[]
    gain=only(T.endpoint_scope_learning(memory,[row],"event";changes))
    @test gain.consumer=="transition_trials" && gain.refuted_queries==["query"]
    @test only(changes).scope==T.response_digest(("endpoint","signature","context"))
    @test gain.withdrawn!=gain.replacement && T.endpoint_scope_excluded(candidate,("signature","context"))
    @test !T.endpoint_scope_excluded(candidate,("signature","other"))
    @test isempty(T.endpoint_scope_learning(memory,[row],"later-event"))
    @test isempty(T.endpoint_scope_learning(memory,[merge(row,(;queries=[merge(query,(;observable=false))]))],"event"))
    @test isempty(T.endpoint_scope_learning(memory,[merge(row,(;revision=merge(revision,(;parent_meaning=new))))],"event"))
    empty!(candidate.contradicted_contexts)
    @test_throws ErrorException T.endpoint_scope_learning(memory,[row],"event")
end

@testset "A timed-out endpoint fit retains its original candidate outside the live queue" begin
    T=V15Progress
    live=T.TransitionMemory()
    candidate=T.TransitionCandidate(T.EdgeDisplacement(3,3,(0,0,0,2),1),
        T.TransitionCondition(),0,"version",String[],Dict(),Dict(),Dict(),Set(),false,Set(),true)
    candidate.condition.rows=Dict{String,NamedTuple}("first"=>(;event="first"))
    live.candidates["endpoint"]=candidate
    live.condition_queue=["endpoint","unrelated"]
    isolated=T.isolated_endpoint_fits(live,["endpoint"])
    ticket=(item=(action=Dict("id"=>1),),)
    failure=(;reason="required_cognition_deadline")
    work=(;stage=:event_fit,ticket,failure,required_endpoints=["endpoint"],endpoint_fit_memory=isolated)
    @test T.independent_of_endpoint_fit(work,Dict("id"=>2))
    @test !T.independent_of_endpoint_fit(work,Dict("id"=>1))
    @test !T.independent_of_endpoint_fit(merge(work,(;failure=nothing)),Dict("id"=>2))
    @test T.open_condition_cursor(live,keys(isolated.candidates))==2
    @test isnothing(T.open_condition_cursor(live,Set(live.condition_queue)))
    candidate.condition.rows["second"]=(;event="second")
    @test collect(keys(isolated.candidates["endpoint"].condition.rows))==["first"]
end

@testset "Measured timeout survives an ordinary slice and isolates a different click binding" begin
    T=V15Progress
    before=zeros(UInt8,8,8)
    before[2,2:3].=1
    before[6,6:7].=2
    old=T.click_action((1,1))
    new=T.click_action((5,5))
    overlap=T.click_action((2,1))
    obs=T.PublicObservation("original","session",[before],"NOT_FINISHED",0,1,old,[2,6],false)
    origin=T.cognitive_click_binding(obs,old)
    free=T.cognitive_click_binding(obs,new)
    shared=T.cognitive_click_binding(obs,overlap)
    memory=T.TransitionMemory()
    candidate=T.TransitionCandidate(T.EdgeDisplacement(3,3,(0,0,0,2),1),
        T.TransitionCondition(),0,"version",String[],Dict(),Dict(),Dict(),Set(),false,Set(),true)
    memory.candidates["endpoint"]=candidate
    ticket=(item=(action=old,),)
    work=(;stage=:event_fit,ticket,failure=nothing,required_endpoints=["endpoint"],
        endpoint_fit_memory=T.isolated_endpoint_fits(memory,["endpoint"]),timeout_binding=origin)
    @test !T.independent_of_endpoint_fit(work,new,free)

    optimize=T.required_endpoint_optimizer("original-event",1e-12)
    optimize(()->T.frame_key(before))
    expired=try
        optimize(()->nothing)
    catch error
        T.required_timeout_failure(error)
    end
    timed=T.record_intervention_failure(work,expired)
    running=merge(timed,(;failure=nothing))
    @test T.intervention_work_status(running)=="O" && running.first_timeout==running.endpoint_timeout==expired
    @test T.independent_of_endpoint_fit(running,new,free)
    @test !T.independent_of_endpoint_fit(running,overlap,shared)
    @test !T.independent_of_endpoint_fit(running,new,merge(free,(;guid="different-session")))
    @test !T.independent_of_endpoint_fit(merge(running,(;failure=(;reason="implementation_error"))),new,free)
    closure=T.InterventionClosure()
    closure.unfinished["original-event"]=running
    entry=(event=Dict("event_id"=>"latest"),observation=obs)
    receipt=(;read_events=["latest"],decision_sha256="frozen")
    choice=(;action=new,source=:experiment,control=false)
    evidence=T.independent_action_scope(entry,closure,Dict(),receipt,choice,())
    @test only(evidence.isolated).writes==["endpoint"] && evidence.binding==free
    other=merge(choice,(;action=Dict("id"=>2)))
    @test !isnothing(T.independent_action_scope(entry,closure,Dict(),receipt,other,()))
    for key in T.ISOLATED_READER_OUTPUTS
        @test isnothing(T.independent_action_scope(entry,closure,Dict(key=>[]),receipt,other,()))
    end
    @test isnothing(T.independent_action_scope(entry,closure,Dict("definition_refs"=>["endpoint"]),receipt,other,()))
    recheck=Dict("effect_choice_rechecks"=>[(impact="refuted-control",action=new)])
    @test isnothing(T.independent_action_scope(entry,closure,recheck,receipt,other,()))
    @test isnothing(T.independent_action_scope(entry,closure,Dict("effect_choice_context"=>(scene="room",)),receipt,other,()))
    out_of_frame=merge(choice,(;action=T.click_action((9,9))))
    @test isnothing(T.independent_action_scope(entry,closure,Dict(),receipt,out_of_frame,()))
    step=T.required_endpoint_optimizer("original-event",nothing;slice_limit=1)
    @test step(()->:safe)==:safe
    @test_throws T.RequiredCognitionSlice step(()->:next)
end

@testset "A younger result keeps the continuous prefix behind an unfinished earlier event" begin
    closure=V15Progress.InterventionClosure()
    state=(;intervention_closure=closure)
    receipt(ref,before,sequence,id)=Dict("event_id"=>ref,"before_ref"=>before,
        "sequence"=>sequence,"response_blob"=>"receipt-"*ref,"action"=>Dict("id"=>id))
    reset=receipt("reset",nothing,2,0)
    first=receipt("first","reset",3,1)
    second=receipt("second","first",4,2)
    as_wire(p)=V15Progress.parse_json(V15Progress.JSON.json(p))
    epoch(event,phase,progress)=Dict("event"=>event["event_id"],"changes"=>Dict("phase"=>phase),
        "cognitive_progress"=>as_wire(progress))
    commit(event,phase,previous,work=nothing;ticket=nothing)=
        V15Progress.cognitive_progress(event,phase,previous,"parent",(;state,ticket),work)
    expected(event,stage,failure=nothing)=(;stage,event=event["event_id"],before=event["before_ref"],
        response=event["response_blob"],ticket=(;decision_sha256="decision-"*event["event_id"]),failure)
    ready=commit(reset,"settled",nothing)
    dispatch=commit(reset,"dispatch",epoch(reset,"settled",ready);ticket=(;))
    first_work=expected(first,:source_semantics)
    closure.unfinished["first"]=first_work
    initial=commit(first,"source_semantics",epoch(reset,"dispatch",dispatch),first_work)
    @test initial.counts["N"]==initial.counts["O"]==1
    failure=(;reason="required_cognition_deadline",timing_scope="required_endpoint_optimization",
        elapsed_seconds=3.0,limit_seconds=1.0)
    timeout=V15Progress.record_intervention_failure(expected(first,:event_fit),failure)
    closure.unfinished["first"]=timeout
    paused=commit(first,"cognitive_timeout",epoch(first,"source_semantics",initial),timeout)
    @test paused.completed=="reset" && paused.counts["T"]==1
    @test_throws ErrorException commit(first,"dispatch",epoch(first,"cognitive_timeout",paused);ticket=(;decision_sha256="next"))
    proof=(;before="first",unfinished=["first"],decision="next")
    continued=merge(timeout,(;failure=nothing))
    closure.unfinished["first"]=continued
    slice=commit(first,"event_fit",epoch(first,"cognitive_timeout",paused),continued)
    @test slice.counts["O"]==1 && slice.completed=="reset"
    @test slice.open["first"]["first_timeout"]==failure
    reopened=commit(first,"dispatch",epoch(first,"event_fit",slice);
        ticket=(;decision_sha256="next",cognitive_independence=proof))
    @test reopened.open["first"]["status"]=="O" && reopened.open["first"]["endpoint_timeout"]==failure
    closure.unfinished["first"]=timeout
    allowed=commit(first,"dispatch",epoch(first,"cognitive_timeout",paused);
        ticket=(;decision_sha256="next",cognitive_independence=proof))
    second_work=expected(second,:source_semantics)
    closure.unfinished["second"]=second_work
    both=commit(second,"source_semantics",epoch(first,"dispatch",allowed),second_work)
    @test both.counts["N"]==2 && both.counts["T"]==both.counts["O"]==1
    @test Set(keys(both.open))==Set(["first","second"])
    delete!(closure.unfinished,"second")
    closure.verdicts["second"]=(;verdict="L",proof="second-adjudication")
    newer=commit(second,"settled",epoch(second,"source_semantics",both))
    @test newer.confirmed=="second" && newer.completed=="reset"
    @test newer.counts["N"]==2 && newer.counts["L"]==newer.counts["T"]==1
    delete!(closure.unfinished,"first")
    closure.verdicts["first"]=(;verdict="F",proof="first-adjudication")
    closed=commit(second,"settled",epoch(second,"settled",newer))
    @test closed.completed=="second" && isempty(closed.open)
    @test closed.counts==Dict("N"=>2,"F"=>1,"L"=>1,"R"=>0,"T"=>0,"O"=>0)
    @test only(closed.closed).event=="first"
end

@testset "Repeated frozen field layouts share a checkpoint object and survive resume" begin
    T=V15Progress
    scope=repeat("a",64)
    query=repeat("b",64)
    row(i)=(context=scope,query=query,definition_version=i,expected_value=i+1)
    rows=[row(i) for i in 1:24]
    root=(;rows)
    epoch=T.CognitiveEpoch()
    packed=T.pack_cognition(root;epoch)
    wire=(schema_version=1,types=epoch.types,nodes=epoch.nodes,root=packed.root)
    layouts(ep)=[n[2] for n in ep.nodes if !isnothing(n) && n[1]=="named" && first(n[2])=="ref"]
    @test length(layouts(epoch))==24 && allequal(layouts(epoch))
    @test length(T.JSON.json(wire)) < length(T.JSON.json(T.pack_cognition(root)))
    resumed=T.CognitiveEpoch()
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(wire));epoch=resumed)
    @test restored==root && !isempty(resumed.nodes)
    push!(restored.rows,row(25))
    next=T.pack_cognition(restored;epoch=resumed)
    wire=(schema_version=1,types=resumed.types,nodes=resumed.nodes,root=next.root)
    @test length(layouts(resumed))==25 && allequal(layouts(resumed))
    @test T.unpack_cognition(T.parse_json(T.JSON.json(wire)))==restored
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(root))))==root
end

@testset "Dispatch evidence with mixed record containers survives checkpointing" begin
    T=V15Progress
    # A continuation can combine records restored from JSON with native records.
    evidence=Union{AbstractDict,NamedTuple}[Dict("event"=>"confirmed"),(;event="continuation")]
    root=(;decision=(;evidence))
    wire=T.parse_json(T.JSON.json(T.pack_cognition(root)))
    restored=T.unpack_cognition(wire)
    @test restored==root
    @test eltype(restored.decision.evidence)===eltype(evidence)
    @test T.restore_type(T.state_type(AbstractDict{String,Any}))===AbstractDict{String,Any}
end

@testset "A measured two-step window starts a probe at a distinct confirmed prefix" begin
    T=V15Progress
    agenda,memory=T.RelationAgenda(),T.ResponseLearning()
    origin=zeros(UInt8,8,8)
    changed=copy(origin)
    changed[3,4]=0x05
    function entry(event,before,frame,action)
        observation=T.PublicObservation("history-probe","run",[frame],"NOT_FINISHED",0,1,
            Dict("id"=>action),[1,2,3],false)
        response_blob=T.content_hash(codeunits(T.JSON.json(observation)))
        return (;event=Dict("event_id"=>event,"before_ref"=>before,"response_blob"=>response_blob),observation)
    end
    base=entry("start",nothing,origin,0)
    middle=entry("first","start",changed,1)
    live=entry("second","first",origin,2)
    for (before,after) in ((base,middle),(middle,live))
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
        T.observe_response!(memory,agenda)
    end
    context=T.relation_context(live.observation)
    @test memory.history.needed && T.history_probe_windows(agenda,0,context)["first"].second=="second"
    corpus=T.response_history_task(agenda,0;allow_single=true)
    episode=only(corpus.episodes)
    root=T.response_digest(["controlled-history-prefix",episode.origin])
    scopes=T.history_corpus_scopes(agenda,corpus)
    steps=[[s.input,s.output] for s in episode.steps]
    source=Dict("selection"=>"measured_shifted_test","prefix"=>root,"events"=>["first","second"])
    spec=Dict("origin"=>episode.origin,"prefix_root"=>root,"tests"=>[Dict("steps"=>steps,"source"=>source)],
        "output_scopes"=>scopes,"output_scope_digest"=>T.response_digest(scopes),"training_events"=>["first","second"],
        "validation_events"=>String[],"construction_episode_count"=>1,"status"=>"incomplete","matrix"=>[])
    model=(format="response-history/v3",scopes,spectral=spec,episodes=corpus.episodes)
    memory.spectral,memory.spectral_ref=spec,T.content_hash(T.JSON.json(model))
    work=T.history_experiment(memory,agenda,context,0;before_ref="second")
    candidate=only(work.next_tests)
    @test candidate.probe.events==["first","second"] && candidate.probe.source_before=="start"
    @test candidate.prefix!=root && candidate.probe.target_prefix==candidate.prefix
    @test isempty(T.history_test_candidates(memory,T.recorded_history_prefix(agenda,context),scopes;agenda,context="other"))

    baseline=(action=Dict("id"=>3),reason="coverage")
    offers=T.history_test_proposals(work,(ranked=[baseline],),live.observation.available_actions)
    arb=T.task_arbitration(baseline,nothing,nothing,offers,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false)
    selected=T.history_dispatch_ticket(arb)
    @test arb.choice.action==Dict("id"=>1) && !arb.choice.control && selected.ticket==candidate.ticket
    @test Set(only(offers).reads)==Set(["start","first","second"])
    forecast=T.freeze_history_prediction(memory,agenda,context,arb.choice.action,"second","c000000005";selected_ticket=selected)
    @test isnothing(forecast.point) && isnothing(forecast.distribution)
    p=T.parse_json(T.JSON.json(forecast))
    original=T.parse_json(T.JSON.json(model))
    t=only(p["future_tests"])
    inspected=Set(["first","second"])
    T.checked_future_test(t,original,inspected)
    protocol=T.open_history_protocol(t,p,p["digest"],original)
    @test protocol["probe"]==t["probe"] && isempty(protocol["receipts"])
    following=entry("probe-first","second",changed,1)
    event=merge(following.event,Dict("command_ref"=>"c000000005","action"=>arb.choice.action,"completion"=>"confirmed"))
    following=merge(following,(;event))
    T.observe_relations!(agenda,live,following,T.observed_effects(live,following),nothing,NamedTuple[],nothing)
    output=T.history_test_output(agenda,agenda.previous,t["scopes"])
    confirmed=T.advance_history_protocol(protocol,event,output,nothing,p["prospective_dispatch"],p["digest"])
    @test confirmed["status"]=="continuation"
    @test Set(r["event"] for r in confirmed["history"])==inspected
    mktempdir() do dir
        store=T.RunStore(dir)
        @test T.save_circuit_blob(store,model)==memory.spectral_ref
        T.atomic_json(T.store_path(store,"events","probe-first.json"),event)
        T.atomic_json(T.store_path(store,"decisions","c000000005.json"),
            (;history_prediction=p,task_arbitration=(;arb.choice,arb.served)))
        ref=T.save_circuit_blob(store,confirmed)
        refs=(history_protocols=Dict(t["id"]=>ref),)
        restored=T.HistoryLearning()
        T.restore_history_protocols!(restored,store,agenda,refs)
        @test restored.protocols[t["id"]].record==confirmed
    end
    t["probe"]["source_prefix"]="different-prior"
    @test_throws ErrorException T.checked_future_test(t,original,inspected)
end
