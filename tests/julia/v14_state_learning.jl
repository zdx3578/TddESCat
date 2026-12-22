using Test, TddESCat
include("v14_recorded_circuit.jl")
const StateLearn = TddESCat

function record_state_sample!(agenda,memory,id,unchanged;attempt=1,preceding=0,context="origin",
        response="receipt",declarations=(),checks=(),action=Dict("id"=>id),binding=nothing,
        event="event-"*string(length(agenda.samples)+1),before_ref="before-"*event)
    effects = StateLearn.PublicEffects(event,before_ref,action,0,1,StateLearn.LocalEffect[],StateLearn.Pixel[],
        String[],Dict{String,Any}(),true,0,StateLearn.MeterBinding[],String[])
    depth = preceding==0 ? 1 : agenda.samples[preceding].history_depth+1
    sample = StateLearn.RelationSample(effects,0,attempt,context,unchanged ? context : response,response,preceding,
        depth,"NOT_FINISHED",false,unchanged,[1,2,6],binding,nothing,nothing,NamedTuple[])
    push!(agenda.samples,sample)
    agenda.previous=length(agenda.samples)
    StateLearn.observe_response!(memory,agenda;declarations,checks)
    return sample
end

@testset "Frozen query variables and shared public-prefix encoding" begin
    agenda,m = StateLearn.RelationAgenda(),StateLearn.ResponseLearning()
    plain = record_state_sample!(agenda,m,1,true)
    claim = (definition="learned",context="origin",channel="count",guard="proven",reads=["source"])
    claims = [(claims=[claim,claim],)]
    check = (definition="learned",context="origin",channel="count",actual=3,event="event-2")
    added = record_state_sample!(agenda,m,1,false;preceding=1,declarations=claims,checks=[check,check])
    @test length(m.observations)==2
    @test isnothing(StateLearn.observe_response!(m,agenda;declarations=claims,checks=[check,check]))
    @test_throws ErrorException StateLearn.observe_response!(m,agenda)
    old = StateLearn.response_encoding(m,agenda,plain)
    new = StateLearn.response_encoding(m,agenda,added)
    pg = only(findall(v->v.kind=="predicate",m.schema))
    pe = only(findall(v->v.kind=="effect",m.schema))
    @test old.values[pg]===nothing && old.values[pe]===nothing
    @test new.values[pg]==1 && new.values[pe]==0
    agenda.history_scopes["origin"]=StateLearn.RelationHistoryScope(2,true)
    third = record_state_sample!(agenda,m,1,true;preceding=2)
    cell = StateLearn.public_history_cell(agenda,"origin",2)
    shared = only(findall(v->v.id==cell.definition,m.schema))
    @test cell.reads==["event-1","event-2"]
    @test last(StateLearn.frontier_state(agenda,"origin",2))==cell.value
    read=StateLearn.endpoint_history_from(agenda,[1,2],2)
    @test StateLearn.endpoint_receipt_keys(read)==cell.value
    @test StateLearn.endpoint_receipt_reads(read)==Tuple(cell.reads)
    @test m.schema[shared].domain[StateLearn.response_encoding(m,agenda,third).values[shared]+1]==StateLearn.response_digest(cell.value)
    @test StateLearn.model_information([0.5,0.5],[[0.5,0.5],[0.5,0.5]])==0
    @test StateLearn.model_information([0.5,0.5],[[1.0,0],[0.0,1]])≈log(2)
    structures,next=StateLearn.response_structures(m.schema,big(0),32)
    @test next==32 && length(unique(StateLearn.response_digest(s.tree) for s in structures))>=2
    @test all(s->StateLearn.circuit_scope(s.tree)==Set(0:length(m.schema)-1),structures)
end

@testset "Receipt language distinguishes previously identical endpoint inputs" begin
    T=StateLearn
    frame=zeros(UInt8,4,4)
    view=T.EndpointView(frame,T.public_components(frame))
    old=(actions=(1,),reads=("a",))
    first=merge(old,(receipt_keys=(((1,-1,-1),"first-visible-response"),),))
    second=(actions=(1,),reads=("b",),receipt_keys=(((1,-1,-1),"other-visible-response"),))
    rows=[(;observation=T.transition_condition_observation(view,(0,0),h)) for h in (old,first,second)]
    atom=("public_receipt_suffix",first.receipt_keys)
    @test map(row->T.condition_value(atom,row.observation),rows)==[T.unknown_truth,T.proven,T.disproven]
    @test any(p->p.atom==atom && p.required, T.transition_condition_pool(rows))
    @test T.endpoint_history_binding(old)!=T.endpoint_history_binding(first)
    @test T.endpoint_history_binding(first)!=T.endpoint_history_binding(second)
end

function response_worker()
    worker=StateLearn.ComputeWorker(StateLearn.native_compute_worker_command())
    StateLearn.declare_compute_backend!(worker,"state regression","cvc5",
                                        ["train_circuit","sample_circuit","query_circuit","learn_history"])
    return worker
end

function current_designs(memory,agenda,worker,before,items)
    decision=(;groups=[],ranked=items)
    return StateLearn.evaluate_circuit_designs(memory,agenda,"origin",decision,worker;before_ref=before)
end

@testset "Ordinary response fitting finds a higher-order output dependence" begin
    T=StateLearn
    agenda,memory=T.RelationAgenda(),T.ResponseLearning()
    action=Dict("id"=>1)
    initial=T.PublicObservation("joint-fixture","guid",[zeros(UInt8,2,2)],"NOT_FINISHED",0,1,Dict("id"=>0),[1,2],false)
    context=T.relation_context(initial)
    channels=("a","b","c","unrelated")
    function source(i,values)
        before="before-"*string(i)
        event="event-"*string(i)
        claims=[(;definition=channel,channel,predicate="present",definition_version=channel*"-v",
            query_ref=before*"-"*channel,action,before_ref=before,window=:final,phase=-1,guard="proven",
            holds=true,value=1,reads=[before]) for channel in channels]
        checks=[(;q.definition,q.channel,event,actual) for (q,actual) in zip(claims,values)]
        return [(;claims)],checks
    end
    full=[(a,b,xor(a,b),u) for a in 0:1 for b in 0:1 for u in 0:1 for _ in 1:2]
    for (i,values) in enumerate([full;[(0,0,nothing,0),(1,1,nothing,1)]])
        declarations,checks=source(i,values)
        record_state_sample!(agenda,memory,1,true;attempt=i,context,action,declarations,checks,
            before_ref="before-"*string(i))
    end
    rows=[T.response_encoding(memory,agenda,r) for r in agenda.samples]
    fit=T.select_output_dependence(memory.schema,rows)
    @test getproperty.(memory.schema[fit.columns],:id)==["a","b","c"]
    @test fit.events==getproperty.(rows[1:16],:event) && getproperty.(fit.outcomes,:count)==fill(4,4)
    @test fit.log_gain≈16log(2) && fit.penalty≈2log(16)
    dims=length.(getproperty.(memory.schema,:domain))
    @test all(isapprox(T.measured_output_dependence(rows[1:16],pair,dims).log_gain,0;atol=1e-12)
        for pair in ((fit.columns[1],fit.columns[2]),(fit.columns[1],fit.columns[3]),(fit.columns[2],fit.columns[3])))
    @test isnothing(T.select_output_dependence(memory.schema,
        [merge(r,(;context=string(r.values[fit.columns]))) for r in rows]))

    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            T.request_response_model!(memory,worker,agenda,last(rows).event,4;store,policy=(;steps=4,structure_work=1))
            report=T.read_circuit_job(store,memory.pending.id)
            job=report["job"]
            selected=job["output_dependence"]
            @test job["output_selection_contract"]==1 && !haskey(job,"output_revision")
            @test job["targets"]==[fit.columns;length(memory.schema)] && selected["events"]==fit.events
            @test length(job["samples"])==18 && all(isnothing(r["values"][fit.columns[3]]) for r in job["samples"][17:18])
            model=only(s for s in job["structures"] if s["identity"]==selected["member"])
            @test model["source"]=="observed-output-dependence"
            @test T.response_digest(T.observed_output_dependence_structure(memory.schema,fit))==model["identity"]
            ready=T.circuit_blob(store,fetch(memory.job))
            T.collect_response_model!(memory,store,agenda)
            posterior_status()=ready["members"][selected["member"]]["parameter_status"]
            while posterior_status() in ("continuation_required","readaptation_required")
                T.request_response_model!(memory,worker,agenda,last(rows).event,4;store,policy=(;steps=4,structure_work=1))
                @test memory.pending.id==ready["id"]
                ready=T.circuit_blob(store,fetch(memory.job))
                T.collect_response_model!(memory,store,agenda)
            end
            @test posterior_status()=="qualified"
            @test memory.targets==job["targets"]
            declarations,_=source(19,(1,0,1,0))
            item=(;action,forecasts=declarations)
            design=only(values(current_designs(memory,agenda,worker,"before-19",[item])))
            @test getindex.(design.targets,"id")==["a","b","c","public-action-response"]
            forecast=only(m.forecast for m in design.members if m.id==selected["member"])
            @test forecast["status"]=="supported" && all(forecast["structural_support"])
            consistent=[xor(a,b)==c for a in 0:1 for b in 0:1 for c in 0:1 for _ in 0:3]
            @test 0.5<sum(forecast["probabilities"][consistent])<1.0
        end
    finally
        close(worker)
    end
end

@testset "One continuous history conflict can nominate a later prospective experiment" begin
    T=StateLearn
    agenda,search,memory=T.RelationAgenda(),T.PublicFrontier(),T.ResponseLearning()
    origin=zeros(UInt8,5,5)
    visible=copy(origin)
    visible[2,2]=0x03
    left,right=copy(visible),copy(visible)
    left[3,3],right[3,3]=0x04,0x07
    function entry(event,before,frame,action,available)
        observation=T.PublicObservation("history-fixture","guid",[frame],"NOT_FINISHED",0,1,
            Dict("id"=>action),available,false)
        return (;event=Dict("event_id"=>event,"before_ref"=>before),observation)
    end
    previous=entry("reset",nothing,origin,0,[1])
    conflict=nothing
    # ACTION7 terminates a prefix, so use an ordinary response for the continuous case.
    sequence=[(1,origin,[5]),(5,visible,[3]),(3,left,[4]),(4,origin,[5]),(5,visible,[3]),(3,right,[4])]
    isolated=T.RelationAgenda()
    last_entry=previous
    for (i,(action,frame,allowed)) in enumerate([(1,origin,[7]),(7,left,[4]),(4,origin,[5])])
        next=entry("isolate-$i",last_entry.event["event_id"],frame,action,allowed)
        T.observe_relations!(isolated,last_entry,next,T.observed_effects(last_entry,next),nothing,NamedTuple[],nothing)
        @test last(isolated.samples).preceding==0
        @test isolated.previous==(action==7 ? 0 : i)
        last_entry=next
    end
    for (i,(action,frame,allowed)) in enumerate(sequence)
        ref="known-$i"
        next=entry(ref,previous.event["event_id"],frame,action,allowed)
        T.observe_relations!(agenda,previous,next,T.observed_effects(previous,next),nothing,NamedTuple[],nothing)
        conflict=T.frontier_observe!(search,agenda)
        T.observe_response!(memory,agenda;refinement=conflict)
        previous=next
        if i<6
            @test isnothing(T.response_history_task(agenda,0;counterexamples=memory.history.counterexamples))
        end
    end
    @test conflict.evidence==["known-3","known-6"] && length(memory.history.counterexamples)==2
    corpus=T.response_history_task(agenda,0;counterexamples=memory.history.counterexamples)
    @test length(corpus.episodes)==1 && corpus.counterexamples==conflict.evidence

    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            T.request_history_model!(memory,worker,agenda,"known-6",8;priority=true)
            wait(memory.history.job)
            T.collect_history_model!(memory,store,agenda)
            @test isnothing(memory.history.model) && !isnothing(memory.spectral_ref)
            @test memory.spectral["intervention_control"]=="unqualified"
            sources=[test["source"]["counterexample"] for test in memory.spectral["tests"] if
                haskey(test["source"],"counterexample")]
            @test "known-3" in sources && "known-6" in sources
            fresh=T.ResponseLearning()
            result=T.restore_response_artifacts!(fresh,store,agenda,worker;refs=T.response_artifact_refs(memory))
            @test result.history==:research_restored && fresh.spectral_ref==memory.spectral_ref
            # An actual later start of the originally measured prefix has a different event identity.
            T.begin_relation_attempt!(agenda,nothing;observation=entry("later-reset",nothing,origin,0,[1]).observation)
            reset=entry("later-reset",nothing,origin,0,[1])
            root_context=T.relation_context(reset.observation)
            root_model=T.history_experiment(fresh,agenda,root_context,0;before_ref="later-reset")
            root_item=(action=Dict("id"=>1),reason="uncovered",rank=(0,))
            root_decision=(ranked=[root_item],)
            offered=T.history_test_proposals(root_model,root_decision,[1])
            prepared=only(t for t in offered if t.intent==:prepare_history_response && t.obligation.source=="known-3")
            @test prepared.obligation.route==["known-1"] && prepared.obligation.current==[]
            @test isempty(T.history_test_proposals(root_model,root_decision,[2]))
            @test !any(t->t.intent==:test_history_response,offered)
            arbitrate(service)=T.task_arbitration(root_item,nothing,nothing,[prepared],nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false,service)
            service=T.ServiceRound()
            question=only(p.question for p in arbitrate(service).candidates if p.reason=="prepare_history_response")
            push!(service.remaining,question)
            arbitration=arbitrate(service)
            @test arbitration.choice.question==question && !arbitration.choice.control
            contracts=T.freeze_question_contracts(arbitration,root_item,"later-reset",(),T.relation_task_record(prepared))
            broken=deepcopy(agenda)
            later=entry("later-1","later-reset",origin,1,[5])
            T.observe_relations!(agenda,reset,later,T.observed_effects(reset,later),nothing,NamedTuple[],nothing)
            receipt=merge(later.event,Dict("action"=>prepared.action,"completion"=>"confirmed"))
            history_routes=T.settle_history_preparations(agenda,contracts,receipt)
            @test history_routes[question].matched
            report=T.settle_service!(service,merge(arbitration,(;contracts)),receipt;observations=(;history_routes))
            @test only(report.questions).reason==:history_preparation_observed
            divergent=entry("later-1","later-reset",right,1,[5])
            T.observe_relations!(broken,reset,divergent,T.observed_effects(reset,divergent),nothing,NamedTuple[],nothing)
            wrong=T.settle_history_preparations(broken,contracts,receipt)
            @test !wrong[question].matched
            off_path=T.history_experiment(fresh,broken,T.relation_context(divergent.observation),0;before_ref="later-1")
            @test all(t->t.intent!=:test_history_response,T.history_test_proposals(off_path,root_decision,[5]))
            context=T.relation_context(later.observation)
            model=T.history_experiment(fresh,agenda,context,0;before_ref="later-1")
            ranked=[(;action=Dict("id"=>5),reason="uncovered",rank=(0,))]
            offers=T.history_test_proposals(model,(;ranked),later.observation.available_actions)
            selected=only(o for o in offers if o.intent==:test_history_response && o.obligation.history.source=="known-3")
            @test selected.action==Dict("id"=>5) && selected.obligation.history.window==2
            test=only(t for t in model.next_tests if t.ticket==selected.obligation.history.ticket)
            @test test.before_ref=="later-1" && isempty(test.events)
            @test all(isnothing,values(model.edges))
        end
    finally
        close(worker)
    end
end

@testset "CirKit member checkpoints, independent designs and restoration" begin
    worker=response_worker()
    try
        mktempdir() do path
            store=StateLearn.RunStore(path)
            agenda,m=StateLearn.RelationAgenda(),StateLearn.ResponseLearning()
            for i in 1:30
                id=i%3==0 ? 2 : 1
                record_state_sample!(agenda,m,id,id==2;attempt=i)
            end
            waiting=deepcopy(m)
            StateLearn.request_response_model!(waiting,worker,agenda,"event-30",4;store,launch=false)
            original=StateLearn.response_artifact_refs(waiting)
            @test isnothing(waiting.job) && original.pending.snapshot=="event-30"
            queued_before=StateLearn.read_circuit_job(store,original.pending.id)
            @test queued_before["state"]=="queued" && isempty(queued_before["members"])
            @test isnothing(StateLearn.read_json(StateLearn.circuit_job_path(store,original.pending.id))["worker_pid"])
            StateLearn.request_response_model!(waiting,worker,agenda,"event-31",4;store,launch=false)
            @test isnothing(waiting.job) && StateLearn.response_artifact_refs(waiting)==original
            waiting.history.needed=true
            StateLearn.request_history_model!(waiting,worker,agenda,"event-30",1;launch=false)
            frozen_history=waiting.history.pending
            @test isnothing(waiting.history.job) && frozen_history.snapshot=="event-30"
            StateLearn.request_history_model!(waiting,worker,agenda,"event-31",1;priority=true,launch=false)
            @test isnothing(waiting.history.job) && waiting.history.pending===frozen_history
            StateLearn.request_response_model!(m,worker,agenda,"event-30",4;store)
            pending=StateLearn.response_artifact_refs(m)
            @test !isnothing(m.job) && pending.pending.snapshot=="event-30"
            jobid=pending.pending.id
            @test pending==original
            queued=StateLearn.read_circuit_job(store,jobid)
            @test queued["job"]["construction_events"]==StateLearn.relation_ref.(agenda.samples)
            wait(m.job)
            StateLearn.collect_response_model!(m,store,agenda)
            refs=StateLearn.response_artifact_refs(m)
            report=StateLearn.circuit_blob(store,refs.circuit)
            job=report["job"]
            @test isnothing(refs.pending) && m.scope==m.ensemble.read_scope
            @test job["snapshot"]=="event-30" && report["id"]==jobid && job==queued["job"]
            @test getindex.(job["samples"],"event")==job["construction_events"]
            @test job["posterior_contract"]==StateLearn.response_posterior_contract(job["schema"])
            ids=getindex.(job["structures"],"identity")
            @test length(ids)>=2 && Set(ids)==Set(keys(report["members"]))
            @test all(r->r["status"] in ("fitted","conflict","unfinished"),values(report["members"]))
            parameters=Dict(model.id=>model.parameters for model in m.ensemble.models)
            @test length(parameters)>=2
            for model in m.ensemble.models
                @test model.model["events"]==job["construction_events"]
                @test model.model["completed_steps"]==job["fitting"]["steps"]
                @test report["members"][model.id]["parameters"]==model.parameters
            end
            @test isempty(m.evaluations)

            items=[(;action=Dict("id"=>id)) for id in (1,2)]
            partial=audit_partial_circuit(m,store,agenda,worker,"origin",(;groups=[],ranked=items),"event-30")
            @test isnothing(partial) || (partial.job==jobid && !isempty(partial.missing) && !isempty(partial.fitted))
            designs=current_designs(m,agenda,worker,"event-30",items)
            values_by_action=StateLearn.circuit_design_scores(designs)
            @test length(values_by_action)==count(d->!isnothing(d.declared_model_information),values(designs))
            for d in values(designs)
                @test d.intervention_control=="unqualified" && isempty(d.calibration.same_frozen_weights)
                @test isempty(d.weight_events) && d.before_ref=="event-30"
                @test Set(member.id for member in d.members)==Set(keys(parameters))
                scored=filter(x->x.forecast["status"]=="supported" && x.weight_status=="supported",d.members)
                weights=getproperty.(scored,:weight)
                @test all(x->x.parameter_status=="qualified" && !isnothing(x.posterior_ref),scored)
                @test isempty(d.unresolved) || isnothing(d.value)
                if isempty(scored)
                    @test isnothing(d.structure_information)
                else
                    @test d.structure_information≈StateLearn.model_information(weights./sum(weights),
                                                      [x.forecast["probabilities"] for x in scored])
                end
            end
            # A second read of a checkpoint must not consume more posterior
            # samples or promote a result that was still pending at dispatch.
            path_before=StateLearn.circuit_job_path(store,jobid)
            bytes=read(path_before)
            for _ in 1:2
                held=StateLearn.ResponseLearning()
                parked=StateLearn.restore_response_artifacts!(held,store,agenda,worker;refs=pending,resume_pending=false)
                @test parked.retained.circuit==jobid && isempty(parked.resumed)
                @test held.pending==pending.pending && isnothing(held.job) && isnothing(held.ensemble)
                @test read(path_before)==bytes
            end
            invalid=merge(pending,(;pending=merge(pending.pending,(;snapshot="other"))))
            @test_throws ErrorException StateLearn.restore_response_artifacts!(StateLearn.ResponseLearning(),store,agenda,
                worker;refs=invalid,resume_pending=false)
            restarted=StateLearn.ResponseLearning()
            status=StateLearn.restore_response_artifacts!(restarted,store,agenda,worker;refs=pending)
            @test status.circuit==:restored && "circuit_same_input" in status.resumed
            @test restarted.ensemble.job==job && length(restarted.observations)==30
            @test Dict(model.id=>model.parameters for model in restarted.ensemble.models)==parameters
            recovered=StateLearn.ResponseLearning()
            @test StateLearn.restore_response_artifacts!(recovered,store,agenda,worker;refs).circuit==:restored
            @test recovered.frontier==m.frontier && recovered.ensemble.job==job
            @test StateLearn.restore_response_artifacts!(StateLearn.ResponseLearning(),store,agenda,nothing;refs).circuit==:rebuild
            wrong=StateLearn.ResponseLearning()
            stale=repeat("f",64)
            status=StateLearn.restore_response_artifacts!(wrong,store,agenda,worker;refs=merge(refs,(schema=stale,)))
            @test status.circuit==:rebuild && isnothing(wrong.ensemble)
            queued_wrong=StateLearn.ResponseLearning()
            status=StateLearn.restore_response_artifacts!(queued_wrong,store,agenda,worker;refs=merge(pending,(schema=stale,)))
            @test status.circuit==:rebuild && isempty(status.resumed) && isempty(queued_wrong.unfinished)
            obligations=StateLearn.read_json.(readdir(StateLearn.store_path(store,"learning","circuit-obligations");join=true))
            @test any(row->get(row,"job",nothing)==jobid && get(row,"expected_schema",nothing)==stale &&
                row["reason"]=="changed_response_dependencies" && StateLearn.circuit_blob(store,row["checkpoint"])["id"]==jobid,obligations)

            StateLearn.request_response_model!(recovered,worker,agenda,"new-frontier",4;store,resume=true,policy=(steps=4,))
            wait(recovered.job)
            StateLearn.collect_response_model!(recovered,store,agenda)
            continued=StateLearn.circuit_blob(store,recovered.checkpoint_ref)
            @test continued["id"]!=jobid && continued["job"]["construction_events"]==job["construction_events"]
            @test continued["job"]["cursor"]==job["next"] && continued["job"]["fitting"]["steps"]==4
            @test all(m->m["completed_steps"]==4,[m for m in values(continued["members"]) if m["status"]=="fitted"])
            @test StateLearn.circuit_blob(store,refs.circuit)==report

            m.history.needed=true
            StateLearn.request_history_model!(m,worker,agenda,"event-30",1)
            @test m.history.pending==frozen_history
            wait(m.history.job)
            StateLearn.collect_history_model!(m,store,agenda)
            @test !isnothing(m.history.model) && !isnothing(m.spectral)
            restored=StateLearn.ResponseLearning()
            status=StateLearn.restore_response_artifacts!(restored,store,agenda,worker;refs=StateLearn.response_artifact_refs(m))
            @test status.history==:restored && restored.spectral==m.spectral
            @test StateLearn.history_walk(restored.history.model,[(input="unexecuted",output="?",event="heldout")]).status==:unknown
            record_state_sample!(agenda,m,1,true;attempt=31)
            @test m.ensemble.job==job && isnothing(m.history.model)
            @test isempty(m.evaluations) # Merely observing data cannot create a preregistered score.
        end
    finally
        close(worker)
    end
end

@testset "Joint residual produces distinct responses for current predicate bindings" begin
    worker=response_worker()
    try
        mktempdir() do path
            m,agenda=StateLearn.ResponseLearning(),StateLearn.RelationAgenda()
            function forecast(x,y)
                return [(claims=[(definition="source-"*p,predicate=p,channel="local-count",
                        guard=v ? "proven" : "disproven",reads=["published-"*p]) for (p,v) in (("x",x),("y",y))],)]
            end
            # The new definitions first occur on the second intervention. Earlier
            # recordings retain unknown cells and do not acquire invented values.
            record_state_sample!(agenda,m,1,true;attempt=1)
            for i in 0:95
                x,y=(i%4 in (1,3)),(i%4 in (2,3))
                record_state_sample!(agenda,m,1,!xor(x,y);attempt=i+2,declarations=forecast(x,y))
            end
            store=StateLearn.RunStore(path)
            StateLearn.request_response_model!(m,worker,agenda,"xor-cut",8;store)
            wait(m.job)
            StateLearn.collect_response_model!(m,store,agenda)
            report=StateLearn.circuit_blob(store,m.circuit_ref)
            job=report["job"]
            @test job["snapshot"]=="xor-cut" && m.scope==m.ensemble.read_scope
            learned=only(filter(s->s["source"]=="joint-conditional-residual",job["structures"]))
            @test length(learned["tree"]["children"])==4
            @test any(s->s["source"]=="shared-response-factors",job["structures"])
            @test haskey(report["members"],learned["identity"])
            function conditional(x,y)
                item=(;action=Dict("id"=>1),forecasts=forecast(x,y))
                d=only(values(current_designs(m,agenda,worker,"event-97",[item])))
                member=only(filter(row->row.id==learned["identity"],d.members))
                @test d.conditions==[0,Int(x),Int(y)] && d.intervention_control=="unqualified"
                @test isempty(d.calibration.same_frozen_weights) && isempty(d.weight_events)
                cell=StateLearn.public_history_cell(agenda,"origin",agenda.previous)
                @test d.reads==sort!(unique([cell.reads;"published-x";"published-y"]))
                if member.forecast["status"]=="supported"
                    @test member.parameter_status=="qualified" && !isnothing(member.posterior_ref)
                else
                    @test member.forecast["status"]=="unknown" &&
                        any(r->r.id==member.id,d.unresolved) && isnothing(d.value)
                end
                # Inspect the fitted structure through the explicitly separate
                # point-fit API. Its score never enters posterior arbitration.
                artifact=StateLearn.circuit_blob(store,report["members"][member.id]["artifact"])["artifact"]
                evidence=[d.conditions;fill(nothing,length(job["posterior_contract"]["receipt"]))]
                point=StateLearn.require_compute_value(StateLearn.compute_request!(worker,"xor-point-fit","query_circuit",
                    (;artifact,evidence=[evidence],target=job["targets"].-1)))
                return only(point["rows"])["probabilities"]
            end
            @test conditional(true,false)[2]>.8
            @test conditional(true,true)[1]>.8
            @test isempty(m.evaluations)
            independent_set = Set(getproperty.(agenda.samples,:attempt))
            @test length(independent_set)==length(job["construction_events"])==97
            @test all(isnothing,StateLearn.response_encoding(m,agenda,first(agenda.samples)).conditions[2:end])
        end
    finally
        close(worker)
    end
end

@testset "A busy response fit preserves an intervening change on its original design" begin
    T=StateLearn
    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            memory,agenda=T.ResponseLearning(),T.RelationAgenda()
            for i in 1:24
                record_state_sample!(agenda,memory,2,i<=22;attempt=i)
            end
            schema=T.parse_json(T.JSON.json(memory.schema))
            indicator(variable,value)=(;kind="indicator",variable,value)
            response()=T.circuit_mixture([indicator(1,0),indicator(1,1)])
            shared=T.circuit_product([T.circuit_leaf(1),response()])
            separate=T.circuit_mixture([T.circuit_product([indicator(0,id),response()]) for id in 0:1])
            policy=(;steps=6,structure_work=1)
            fitting=T.response_training_policy(policy)
            fitting=merge(fitting,(posterior=merge(fitting.posterior,
                Dict("min_ess"=>8,"max_rhat"=>1.5,"max_probability_mcse"=>0.15)),))
            origins=T.relation_ref.(agenda.samples)
            structures=[(;tree,identity=T.response_digest(tree),source="shared-or-separate",
                prior=0.5,generated_at=last(origins),source_events=origins) for tree in (shared,separate)]
            append!(memory.catalogue,structures)
            function start_fit(cursor)
                rows=[T.response_encoding(memory,agenda,row) for row in agenda.samples]
                snapshot=last(rows).event
                events=getproperty.(rows,:event)
                job=(;format="frozen-response-fit/v4",batch=24,schema,schema_digest=T.response_digest(schema),
                    dimensions=length.(getindex.(schema,"domain")),targets=[2],baseline=fill(0.25,4),
                    posterior_contract=T.response_posterior_contract(schema),structures,construction_events=events,
                    worker_pin=worker.pin,worker.config_digest,samples=[(;r.event,r.values) for r in rows],
                    events_digest=T.response_digest(rows),snapshot,memory.level,fitting,
                    submitted=length(rows),cursor=string(cursor),next=string(cursor+1))
                id=T.response_digest(job)
                T.checkpoint_circuit_job!(store,job,Dict();state="queued",worker)
                T.run_circuit_job!(memory,store,worker,id)
                memory.submitted=length(rows)
                memory.worker=worker
                return id
            end
            start_fit(0)
            wait(memory.job)
            T.collect_response_model!(memory,store,agenda)
            original=memory.circuit_ref
            @test all(m->m.parameter_status=="qualified",memory.ensemble.models)

            function confirm_response(number,id,unchanged)
                item=(;action=Dict("id"=>id))
                before="event-"*string(number-1)
                command="c"*lpad(number,9,'0')
                designs=current_designs(memory,agenda,worker,before,[item])
                decision=(;groups=[],ranked=[item])
                ticket=T.freeze_circuit_prediction(memory,agenda,"origin",decision,item,worker,before,command,designs)
                sample=record_state_sample!(agenda,memory,id,unchanged;attempt=number,before_ref=before)
                event=Dict("event_id"=>T.relation_ref(sample),"before_ref"=>before,"command_ref"=>command,
                    "action"=>item.action,"sequence"=>number)
                decision=(;circuit_prediction=ticket)
                T.atomic_json(T.store_path(store,"events",event["event_id"]*".json"),event)
                T.atomic_json(T.store_path(store,"decisions",command*".json"),decision)
                feedback=T.settle_circuit_prediction!(memory,store,ticket,agenda;event,worker)
                T.request_response_model!(memory,worker,agenda,event["event_id"],24;store,policy)
                return (;event,decision,feedback)
            end
            learned=confirm_response(25,1,true)
            older=start_fit(1)
            changed=confirm_response(26,1,false)
            neutral=confirm_response(27,2,true)
            @test only(changed.decision.circuit_prediction.weight_events)==learned.event["event_id"]
            pressure=T.same_design_refit(changed.feedback)
            @test pressure.event=="event-26" && pressure.model==original && pressure.log_ratio>0
            @test isnothing(T.same_design_refit(neutral.feedback)) && memory.pending.id==older
            @test memory.submitted==25 && length(agenda.samples)==27
            saved=T.response_artifact_refs(memory)
            wait(memory.job)
            T.service_response_fitting!(memory,store,agenda,worker,24;policy)
            fit_id=memory.pending.id
            @test fit_id!=older && memory.ensemble.job["snapshot"]=="event-25" && memory.circuit_ref!=original
            job=T.read_circuit_job(store,fit_id)["job"]
            source=job["comparison_source"]
            @test source==Dict("event"=>"event-26","feedback"=>memory.evaluation_refs["event-26"],
                "change_log_ratio"=>pressure.log_ratio)
            @test job["snapshot"]=="event-27" && length(job["samples"])==27
            @test memory.submitted==27 && isnothing(T.unfitted_circuit_evidence(memory,agenda).change)
            wait(memory.job)
            fit_ref=fetch(memory.job)
            fit=T.circuit_blob(store,fit_ref)
            proof=fit["predictive_comparison"]
            @test proof["event"]=="event-26" && proof["old_model"]==original
            @test proof["before"]==changed.event["before_ref"] && proof["command"]==changed.event["command_ref"]
            @test_throws ErrorException T.circuit_fit_predictive_comparison(store,worker,
                merge(job,Dict("comparison_source"=>merge(source,Dict("change_log_ratio"=>2*pressure.log_ratio)))),
                fit["members"],fit_id)

            restored=T.ResponseLearning()
            restored.observations=copy(memory.observations)
            restored.schema=memory.schema
            restored.level=memory.level
            recovered=T.restore_response_artifacts!(restored,store,agenda,worker;refs=saved)
            @test recovered.circuit==:restored && "circuit_same_input" in recovered.resumed
            @test restored.submitted==25 && restored.evaluations["event-26"]==changed.feedback
            T.service_response_fitting!(restored,store,agenda,worker,24;policy)
            @test restored.pending.id==fit_id && restored.submitted==27
            wait(restored.job)
            final_ref=fetch(restored.job)
            final=T.circuit_blob(store,final_ref)
            for _ in 1:10
                final["state"]=="continuation_required" || break
                T.service_response_fitting!(restored,store,agenda,worker,24;policy)
                @test restored.pending.id==fit_id
                wait(restored.job)
                final_ref=fetch(restored.job)
                final=T.circuit_blob(store,final_ref)
            end
            compared=final["predictive_comparison"]
            @test compared["status"]=="compared" && compared["forecast"]==proof["forecast"]
            T.service_response_fitting!(restored,store,agenda,worker,24;policy)
            @test isnothing(restored.job) && restored.circuit_ref==final_ref
            design=only(values(current_designs(restored,agenda,worker,"event-27",[(action=changed.event["action"],)])))
            predicted=T.circuit_predictive_logs(getproperty.(design.members,:log_weight),
                getproperty.(design.members,:forecast),length(only(design.targets)["domain"]))
            @test exp.(something.(compared["after_prediction"],-Inf)) ≈ exp.(predicted)
            if haskey(ENV,"TD_TEST_RESPONSE_PRESSURE_EVIDENCE")
                publications=Dict(original=>T.circuit_blob(store,original),fit_ref=>fit,
                    final_ref=>final,source["feedback"]=>changed.feedback)
                for publication in (publications[original],fit,final), member in values(publication["members"])
                    for field in ("artifact","posterior")
                        ref=get(member,field,nothing)
                        isnothing(ref) || (publications[ref]=T.circuit_blob(store,ref))
                    end
                end
                T.atomic_json(ENV["TD_TEST_RESPONSE_PRESSURE_EVIDENCE"],(;changed,neutral,fit,final,publications))
            end
        end
    finally
        close(worker)
    end
end

@testset "An unresolved parameter member keeps its scope and surviving sibling" begin
    worker=response_worker()
    try
        mktempdir() do path
            store=StateLearn.RunStore(path)
            memory,agenda=StateLearn.ResponseLearning(),StateLearn.RelationAgenda()
            for i in 1:4
                record_state_sample!(agenda,memory,1,true;attempt=i)
            end
            tree=StateLearn.circuit_product([(kind="indicator",variable=i,value=0) for i in 0:1])
            id=StateLearn.response_digest(tree)
            push!(memory.catalogue,(;tree,source="fixed-statistical-fixture",prior=1.0,identity=id,
                generated_at="event-4",source_events=["event-1","event-2","event-3","event-4"]))
            StateLearn.request_response_model!(memory,worker,agenda,"event-4",4;policy=(;steps=1,structure_work=1),store)
            wait(memory.job)
            StateLearn.collect_response_model!(memory,store,agenda)
            decision=(;groups=[],ranked=[(;action=Dict("id"=>1))])
            part=audit_partial_circuit(memory,store,agenda,worker,"origin",decision,"event-4")
            @test !isnothing(part) && id in part.fitted && !isempty(part.missing)
            @test StateLearn.comparable_circuit_design_scores(Dict(1=>(comparison_domain="one",),
                2=>(comparison_domain="two",)),Dict(1=>0.2,2=>0.4))==Dict()
        end
    finally
        close(worker)
    end
end

@testset "A receipt reweights the native parameter prediction at its original action" begin
    T=StateLearn
    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            agenda,memory=T.RelationAgenda(),T.ResponseLearning()
            for i in 1:16
                record_state_sample!(agenda,memory,1,isodd(i);attempt=i)
            end
            rows=[T.response_encoding(memory,agenda,row) for row in agenda.samples]
            schema=T.parse_json(T.JSON.json(memory.schema))
            @test [(v["kind"],v["phase"]) for v in schema]==[("action","before"),("response","receipt")]
            dimensions=length.(getindex.(schema,"domain"))
            structure=T.circuit_product([(;kind="indicator",variable=0,value=0),
                T.circuit_mixture([(;kind="indicator",variable=1,value=c) for c in 0:1])])
            identity=T.response_digest(structure)
            params=T.response_training_policy((;steps=6,structure_work=1))
            policy=merge(params.posterior,Dict("min_ess"=>8,"max_rhat"=>1.5,"max_probability_mcse"=>0.15))
            fitting=merge(params,(;posterior=policy))
            sources=T.relation_ref.(agenda.samples)
            job=(;format="frozen-response-fit/v4",schema,schema_digest=T.response_digest(schema),dimensions,
                targets=[2],posterior_contract=T.response_posterior_contract(schema),baseline=fill(0.25,4),
                construction_events=sources,snapshot=last(sources),memory.level,structures=[(;identity,tree=structure,prior=1.0)],
                worker_pin=worker.pin,worker.config_digest,samples=[(;r.event,r.values) for r in rows],
                events_digest=T.response_digest(rows),cursor="0",next="1",fitting)
            id=T.response_digest(job)
            T.checkpoint_circuit_job!(store,job,Dict();state="queued",worker)
            T.run_circuit_job!(memory,store,worker,id)
            report_ref=fetch(memory.job)
            report=T.circuit_blob(store,report_ref)
            @test report["members"][identity]["parameter_status"]=="qualified"
            @test T.activate_circuit!(memory,store,report,report_ref,agenda,worker)
            item=(;action=Dict("id"=>1))
            decision=(;ranked=[item],groups=[])
            designs=current_designs(memory,agenda,worker,"before-event-17",[item])
            prediction=T.freeze_circuit_prediction(memory,agenda,"origin",decision,item,worker,
                "before-event-17","c000000018",designs)
            @test prediction.receipt_parameter_conditioning
            @test prediction.extended_surprise_contract==2
            @test prediction.variational_contract.status=="declared"
            event=Dict("event_id"=>"event-17","before_ref"=>prediction.before_ref,
                "action"=>item.action,"command_ref"=>prediction.command)
            T.atomic_json(T.store_path(store,"events","event-17.json"),event)
            T.atomic_json(T.store_path(store,"decisions",prediction.command*".json"),(;circuit_prediction=prediction))
            record_state_sample!(agenda,memory,1,true;attempt=17)
            feedback=T.settle_circuit_prediction!(memory,store,prediction,agenda;event,worker)
            @test feedback["actual"]==[0]
            @test feedback["surprise"]["variational_fit"]["exact_posterior_in_family"]
            @test feedback["surprise"]["entries"]["minimized_free_energy"]["value"]≈-feedback["log_probability"]
            @test feedback["postdictive_update"]["prediction"]["kl"]≈0.0 atol=1e-12
            @test feedback["parameter_predictive_update"]["status"]=="supported"
            @test feedback["parameter_predictive_update"]["prediction"]["kl"]>0
            @test feedback["surprise"]["entries"]["postdictive.old"]["scope"]=="structure_and_parameters_on_original_input"
            @test only(feedback["members"])["direct"]["receipt_prediction"]["draws"]>0
            @test feedback == T.settle_circuit_prediction!(memory,store,prediction,agenda;event,worker)

            # A later fit can add a structural outcome. Its prediction must
            # still use the original action and original target definitions.
            updated_structure=T.circuit_product([(;kind="indicator",variable=0,value=0),
                T.circuit_mixture([(;kind="indicator",variable=1,value=c) for c in 0:2])])
            updated_id=T.response_digest(updated_structure)
            rows=[T.response_encoding(memory,agenda,row) for row in agenda.samples]
            refit=merge(job,(;snapshot=event["event_id"],construction_events=T.relation_ref.(agenda.samples),
                structures=[(;identity=updated_id,tree=updated_structure,prior=1.0)],
                samples=[(;r.event,r.values) for r in rows],events_digest=T.response_digest(rows),cursor="1",next="2",
                comparison_source=(;event=event["event_id"],feedback=memory.evaluation_refs[event["event_id"]])))
            T.checkpoint_circuit_job!(store,refit,Dict();state="queued",worker)
            T.run_circuit_job!(memory,store,worker,T.response_digest(refit))
            publication_ref=fetch(memory.job)
            publication=T.circuit_blob(store,publication_ref)
            comparison=publication["predictive_comparison"]
            @test comparison["status"]=="compared"
            @test comparison["forecast"]==prediction.digest && comparison["before"]==prediction.before_ref
            @test comparison["aligned"]["evidence"]==[0,nothing] && comparison["targets"]==schema[[2]]
            @test only(comparison["members"])["id"]==updated_id && updated_id != identity
            @test isnothing(comparison["before_prediction"][3]) && isfinite(comparison["after_prediction"][3])
            @test comparison["prediction"]["kl"]>0
            @test T.activate_circuit!(memory,store,publication,publication_ref,agenda,worker)
            refitted=only(values(current_designs(memory,agenda,worker,"before-event-18",[item])))
            @test exp.(something.(comparison["after_prediction"],-Inf)) ≈ only(refitted.members).forecast["probabilities"]
        end
    finally
        close(worker)
    end
end

@testset "A selected typed output query reuses the native posterior at its original action" begin
    T=StateLearn
    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            agenda,memory=T.RelationAgenda(),T.ResponseLearning()
            action=Dict("id"=>1)
            function claims(i;before_ref="before-event-"*string(i))
                map(("count-first","second")) do channel
                    (;definition=channel,definition_version="two-effects",semantic_digest="typed-effects",
                        context="origin",qualification="original",query_ref="query-"*channel,before_ref,
                        action,window=:final,phase=-1,predicate="applicable",semantics=:sufficient,channel,
                        guard="proven",holds=true,value=1,reads=String[],port=channel=="count-first" ? 1 : 2,operand=[channel])
                end
            end
            checks(qs,i,cells)=[(;q.definition,q.channel,actual,event="event-"*string(i)) for (q,actual) in zip(qs,cells)]
            group(qs)=(;claims=collect(qs),choice=nothing,qualification="original")
            pairs=[(0,1),(1,0),(1,1)]
            for i in 1:18
                qs=claims(i)
                record_state_sample!(agenda,memory,1,true;attempt=i,declarations=[group(qs)],
                    checks=checks(qs,i,pairs[mod1(i,length(pairs))]))
            end
            rows=[T.response_encoding(memory,agenda,row) for row in agenda.samples]
            schema=T.parse_json(T.JSON.json(memory.schema))
            @test getindex.(schema,"id")==["public-action","applicable","count-first","second","public-action-response"]
            dimensions=length.(getindex.(schema,"domain"))
            indicator(variable,value)=(;kind="indicator",variable,value)
            effect_tree=T.circuit_mixture([T.circuit_product([indicator(2,a),indicator(3,b)]) for (a,b) in pairs])
            tree=T.circuit_product([indicator(0,0),indicator(1,1),effect_tree,indicator(4,0)])
            identity=T.response_digest(tree)
            params=T.response_training_policy((;steps=6,structure_work=1))
            policy=merge(params.posterior,Dict("min_ess"=>8,"max_rhat"=>1.5,"max_probability_mcse"=>0.15))
            sources=T.relation_ref.(agenda.samples)
            job=(;format="frozen-response-fit/v4",schema,schema_digest=T.response_digest(schema),dimensions,targets=[3,4,5],
                posterior_contract=T.response_posterior_contract(schema),baseline=fill(1/16,16),construction_events=sources,
                snapshot=last(sources),memory.level,structures=[(;identity,tree,prior=1.0)],worker_pin=worker.pin,worker.config_digest,
                samples=[(;r.event,r.values) for r in rows],events_digest=T.response_digest(rows),cursor="0",next="1",
                fitting=merge(params,(;posterior=policy)))
            id=T.response_digest(job)
            T.checkpoint_circuit_job!(store,job,Dict();state="queued",worker)
            T.run_circuit_job!(memory,store,worker,id)
            report_ref=fetch(memory.job)
            report=T.circuit_blob(store,report_ref)
            @test T.activate_circuit!(memory,store,report,report_ref,agenda,worker)
            function recorded(seq,before)
                id=T.command_id(seq)
                packet=Dict("game_id"=>"output-distinction-fixture","guid"=>"fixture-guid","state"=>"NOT_FINISHED",
                    "levels_completed"=>0,"win_levels"=>1,"action_input"=>action,"available_actions"=>[1,2],
                    "frame"=>[[fill(0,4) for _ in 1:4]])
                raw=codeunits(T.JSON.json(packet))
                command=Dict{String,Any}("command_id"=>id,"sequence"=>seq,"path"=>"/api/cmd/ACTION1",
                    "request_body"=>"{}","request_sha256"=>T.content_hash("{}"),"before_ref"=>before,
                    "kind"=>"action","prediction_ref"=>id,"response_blob"=>T.write_blob(store,raw),
                    "expected_game_id"=>packet["game_id"],"expected_guid"=>packet["guid"],"http_status"=>200)
                return T.finalize_receipt(store,command,T.decode_receipt(command,raw))
            end
            before=recorded(19,nothing)["event_id"]
            qs=claims(19;before_ref=before)
            other=merge(first(qs),(;query_ref="query-other-output",value=0))
            item=(;action,forecasts=[group([qs...;other])],chosen=nothing,reason="program output query")
            decision=(;ranked=[item],groups=[])
            designs=current_designs(memory,agenda,worker,before,[item])
            selected=(;source=:program,question="execute-interface",action,control=true)
            proofs=[(;kind=:effect,consumer=:program,selected.question,q.definition,q.definition_version,q.semantic_digest,
                q.qualification,q.channel,q.query_ref,q.port,q.operand,q.before_ref,q.action,q.phase,q.window) for q in qs]
            domains=[(;port=q.port,role=q.operand,effect=q.channel) for q in qs]
            program=(;purpose="execute_program",definition="learned-program",publication="release",index=1,
                parameter_binding=(;stage=1,interface="bound-interface",domains),
                interface_read=(;interface="bound-interface",version="confirmed-revision",qualified=true))
            control=(;choice=selected,proofs,program,preparation=nothing)
            prediction=T.freeze_circuit_prediction(memory,agenda,"origin",decision,item,worker,before,"c000000020",designs;control)
            @test length(prediction.query_views)==3
            conjunction=last(prediction.query_information)
            @test all(v->length(v.mapping.matches)==1,prediction.query_views)
            @test conjunction.view.owner.version=="confirmed-revision"
            @test getproperty.(conjunction.view.ports,:query)==["query-count-first","query-second"]
            @test 0 < conjunction.loss.parameter_retained < prediction.parameter_information
            @test conjunction.loss.parameter_retained+conjunction.loss.parameter_lost≈prediction.parameter_information
            @test !any(row->haskey(row,"partition"),only(only(values(designs)).members).forecast["projections"])
            @test any(row->haskey(row,"partition"),only(prediction.members).forecast["projections"])

            function arbitrate(qs,item,decision,designs;service=T.ServiceRound())
                fragments=[(;family=:count,instance=q.channel,expected=q.value) for q in qs]
                model=(;fragments,proofs=Dict(T.scope_key(f)=>q for (f,q) in zip(fragments,qs)))
                program_item=merge(item,(;program_choice=model))
                note=Dict{String,Any}(string(k)=>v for (k,v) in Base.pairs(program))
                note["interface_read"]=merge(program.interface_read,(;reads=sources))
                note["use_scope"]="program-at-public-frame"
                note["service_question"]=["release","learned-program","run",1,"confirmed-revision"]
                note["training_events"]=sources
                offer=(;item=program_item,note,cursor=(;next_step=1),forecast=nothing)
                compare=controls->T.output_distinction_proposals(memory,decision,designs,worker;controls)
                return T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
                    conditional=false,object_probes=false,program_offers=[offer],distinguish_outputs=compare,service)
            end

            initial=arbitrate(qs,item,decision,designs)
            candidates=filter(initial.candidates) do p
                hasproperty(p,:output_distinction) && hasproperty(p.output_distinction.view,:control)
            end
            @test length(candidates)==1
            service=T.ServiceRound()
            push!(service.remaining,only(candidates).question)
            arbitration=arbitrate(qs,item,decision,designs;service)
            chosen=arbitration.choice
            @test chosen.source==:circuit && chosen.reason=="test_output_distinction" && !chosen.control
            @test isnothing(arbitration.program_offer)
            distinctions=arbitration.output_distinctions
            experiment_sources=only(values(distinctions.sources))
            @test isempty(T.adopted_control_proofs(chosen,item,before,nothing,nothing))
            prediction=T.freeze_circuit_prediction(memory,agenda,"origin",decision,item,worker,before,"c000000020",
                distinctions.prepared;preference=chosen.output_distinction,experiment_sources)
            scope=only(prediction.experiment_views)
            @test scope.owner.version=="confirmed-revision" && !hasproperty(prediction,:control_views)
            @test first(prediction.effect_refinement_tests).view.control==scope.owner
            @test prediction.selected_output_distinction.gain>0

            frozen=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(
                (;forecasts=T.receipt_action_item(item).forecasts,experiment_sources)))))
            retained=frozen.forecasts
            event=recorded(20,before)
            id=event["event_id"]
            measured=[merge(r,(;q.query_ref,event=id,raw_value=r.actual,observable=true,applicability=:applicable,status=:supported))
                for (r,q) in zip(checks(qs,19,(1,1)),qs)]
            row=record_state_sample!(agenda,memory,1,true;attempt=19,declarations=retained,checks=measured,event=id,before_ref=before)
            p=T.parse_json(T.JSON.json(prediction))
            unread=T.control_output_checks([scope],[measured[1],merge(measured[2],(;event="different-receipt"))],
                ["i1;","i1;",0];event=id)
            @test isnothing(only(unread).value)
            confirmed=T.confirmed_control_bindings(p["effect_query_bindings"],[scope],unread)
            @test isempty(confirmed)
            unmatched=T.confirm_effect_projection(memory,p,["i1;","i1;",0];mass_status="supported",confirmed)
            @test isnothing(unmatched.refinement) || !haskey(unmatched.refinement["view"],"control")
            feedback=T.settle_circuit_prediction!(memory,store,prediction,agenda;
                event,declarations=retained,checks=measured,worker,experiment_sources=frozen.experiment_sources)
            mapped=feedback["layered_mass"]["mapped"]["views"]
            @test last(mapped)["value"]==1
            @test only(feedback["control_output_checks"])["value"]==1
            @test feedback["effect_refinement"]["view"]["control"]["question"]==scope.owner.question
            @test T.circuit_effect_projection_learning(memory,prediction,feedback).consumer=="published_effect_projection"
            @test feedback["parameter_predictive_update"]["status"]=="supported"
            @test any(row->row["mapping"]==last(mapped)["mapping"],
                feedback["parameter_predictive_update"]["projections"])
            @test only(prediction.numeric_ports).channel=="count-first"
            forecast=only(prediction.members).forecast["probabilities"]
            absolute=only(feedback["surprise"]["entries"]["absolute_error.old"]["value"])
            squared=only(feedback["surprise"]["entries"]["squared_error.old"]["value"])
            @test absolute["unit"]=="component" && absolute["value"]≈sum(forecast[1:8])
            @test squared["unit"]=="component^2" && squared["value"]≈absolute["value"]^2
            public_decision=(;task_arbitration=(;choice=chosen,arbitration.candidates,arbitration.ready,
                    arbitration.served,arbitration.service_index),circuit_prediction=prediction,
                control_experiment_sources=experiment_sources,effect_declarations=[qs...;other],
                output_distinction_comparison=T.output_distinction_comparison(arbitration,distinctions.compared))
            decision_path=T.store_path(store,"decisions",prediction.command*".json")
            check_path=T.store_path(store,"checks",prediction.command*".json")
            T.atomic_json(decision_path,public_decision)
            T.atomic_json(check_path,(;event_ref=id,effect_query_checks=measured))
            original=T.read_json(decision_path)
            prior=(;evaluations=Dict(),effect_evidence=Dict(),effect_carriers=Dict{String,NamedTuple}())
            @test T.restore_effect_evidence(prior,memory.observations[id],store,row,original,feedback)
            T.atomic_json(check_path,(;event_ref=id,effect_query_checks=[measured[1],merge(measured[2],(;event=before))]))
            @test_throws ErrorException T.restore_effect_evidence(prior,memory.observations[id],store,row,original,feedback)
            if haskey(ENV,"TD_TEST_CONTROL_EVIDENCE")
                member=report["members"][identity]
                model=(;artifact=T.circuit_blob(store,member["artifact"])["artifact"],artifact_ref=member["artifact"],
                    posterior=T.circuit_blob(store,member["posterior"]),posterior_ref=member["posterior"],
                    targets=job.targets,report,report_ref)
                T.atomic_json(ENV["TD_TEST_CONTROL_EVIDENCE"],(;prediction,decision=public_decision,feedback,
                    check=(;effect_query_checks=measured),event,model))
            end
            next_qs=map(q->merge(q,(;before_ref="before-event-20",query_ref=q.query_ref*"-next")),qs)
            next_other=merge(other,(;before_ref="before-event-20",query_ref=other.query_ref*"-next"))
            next_item=merge(item,(;forecasts=[group([next_qs...;next_other])]))
            next_decision=(;ranked=[next_item],groups=[])
            next_designs=current_designs(memory,agenda,worker,"before-event-20",[next_item])
            next_arbitration=arbitrate(next_qs,next_item,next_decision,next_designs)
            next_sources=only(values(next_arbitration.output_distinctions.sources))
            ordinary=T.freeze_circuit_prediction(memory,agenda,"origin",next_decision,next_item,worker,
                "before-event-20","c000000021",next_designs;experiment_sources=next_sources)
            @test ordinary.effect_abstraction.event==id
            @test only(ordinary.effect_abstraction.bindings).queries==[q.query_ref for q in next_qs]
        end
    finally
        close(worker)
    end
end

@testset "A confirmed joint output conflict directs the next ordinary circuit fit" begin
    T=StateLearn
    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            agenda,memory=T.RelationAgenda(),T.ResponseLearning()
            channels=["also","count"]
            declarations=[(claims=[(;definition="fixture",channel,guard="proven") for channel in channels],)]
            evidence(i,value)=[(;definition="fixture",channel,actual=value,event="event-"*string(i)) for channel in channels]
            for i in 1:4
                record_state_sample!(agenda,memory,2,true;attempt=i,declarations,checks=evidence(i,i%2))
            end
            schema=T.parse_json(T.JSON.json(memory.schema))
            targets=[findfirst(v->v["id"]=="count",schema),length(schema)]
            @test schema[first(targets)-1]["id"]=="also"
            branch(output,outcome)=T.circuit_product([i in targets ?
                (;kind="indicator",variable=i-1,value=i==first(targets) ? output : outcome) : T.circuit_leaf(i)
                for i in eachindex(schema)])
            original=T.circuit_mixture([branch(0,2),branch(1,0)])
            id=T.response_digest(original)
            baseline=fill(1/8,8)
            posterior_contract=T.response_posterior_contract(schema)
            job=(;format="frozen-response-fit/v4",schema,schema_digest=T.response_digest(schema),targets,
                posterior_contract,baseline,structures=[(;tree=original,identity=id)],snapshot="event-4",
                construction_events=T.relation_ref.(agenda.samples))
            member=(;parameters="fixture-parameters",posterior="fixture-posterior",parameter_status="qualified")
            publication=(;id=T.response_digest(job),job,members=Dict(id=>member))
            model_ref=T.save_circuit_blob(store,publication)
            support=[i in (3,5) for i in eachindex(baseline)]
            forecast=(;status="supported",structural_support=support,
                probabilities=[ok ? 0.5 : 0.0 for ok in support],log_probabilities=[ok ? log(0.5) : nothing for ok in support])
            members=[(;id,member.parameters,parameter_checkpoint=member.posterior,posterior_ref=member.posterior,
                weight=1.0,log_weight=0.0,weight_status="supported",forecast)]
            action=Dict("id"=>1)
            original_ticket=(;format="circuit-prediction/v3",command="c000000006",before_ref="before-event-5",action,
                job.schema_digest,model_ref,targets=schema[targets],baseline,posterior_contract,members,
                scope="original-scope",stratum="original-stratum",weight_version="original-weights",weight_events=String[],
                provenance="live_decision",extended_surprise_contract=1)
            ticket=(;original_ticket...,digest=T.response_digest(original_ticket))
            event=Dict("event_id"=>"event-5","command_ref"=>ticket.command,"before_ref"=>ticket.before_ref,"action"=>action)
            T.atomic_json(T.store_path(store,"events","event-5.json"),event)
            T.atomic_json(T.store_path(store,"decisions",ticket.command*".json"),(;circuit_prediction=ticket))
            checks=evidence(5,0)
            record_state_sample!(agenda,memory,1,true;attempt=5,declarations,checks)
            feedback=T.settle_circuit_prediction!(memory,store,ticket,agenda;event,declarations,checks)
            @test feedback["mass_status"]=="structural_zero" && feedback["structure_growth"]
            @test last(feedback["layered_mass"]["layers"])["conditional_surprise"]=="positive_infinity"
            memory.submitted=4
            T.request_response_model!(memory,worker,agenda,"event-5",4;store,policy=(;steps=4,structure_work=1))
            refs=T.response_artifact_refs(memory)
            @test refs.pending.snapshot=="event-5" && length(refs.revision_jobs)==1
            f=T.read_circuit_job(store,refs.pending.id)["job"]
            revision=f["output_revision"]
            @test revision["rejected"]==Dict("positions"=>[1,2],"layer"=>"common_refinement")
            @test revision["cells"]==[Dict("index"=>targets[1],"values"=>[0]),Dict("index"=>targets[2],"values"=>[0,1])]
            @test f["targets"]==targets && revision["source"]==memory.evaluation_refs["event-5"]
            wait(memory.job)
            T.collect_response_model!(memory,store,agenda)
            design=only(values(current_designs(memory,agenda,worker,"event-5",[(;action)])))
            @test design.targets==schema[targets]
            directed=only(m for m in design.members if m.id==revision["member"])
            @test directed.parameters!==nothing && directed.forecast["status"]=="supported"
            @test all(directed.forecast["structural_support"])
            recovered=T.ResponseLearning()
            # The ordinary recovery path has already reconstructed receipt features.
            recovered.observations=copy(memory.observations)
            recovered.schema=memory.schema
            recovered.level=memory.level
            restored=T.restore_response_artifacts!(recovered,store,agenda,worker;refs)
            @test restored.circuit==:restored && "circuit_same_input" in restored.resumed
            @test recovered.revision_jobs==refs.revision_jobs && recovered.ensemble.job==f
            T.request_response_model!(recovered,worker,agenda,"event-5",4;store)
            @test recovered.revision_jobs==refs.revision_jobs
        end
    finally
        close(worker)
    end
end

function fit_fixture_response_model!(memory,store,agenda,worker,schema,tree,targets)
    T=StateLearn
    identity=T.response_digest(tree)
    rows=[T.response_encoding(memory,agenda,row) for row in agenda.samples]
    dimensions=length.(getindex.(schema,"domain"))
    sources=T.relation_ref.(agenda.samples)
    config=T.response_training_policy((;steps=6,structure_work=1))
    posterior=merge(config.posterior,Dict("min_ess"=>8,"max_rhat"=>1.5,"max_probability_mcse"=>0.15))
    width=prod(dimensions[targets])
    job=(;format="frozen-response-fit/v4",schema,schema_digest=T.response_digest(schema),dimensions,
        targets,baseline=fill(1/width,width),posterior_contract=T.response_posterior_contract(schema),
        construction_events=sources,snapshot=last(sources),submitted=length(sources),batch=4,memory.level,
        structures=[(;identity,tree,prior=1.0,source="fixture-conditional",generated_at=last(sources),source_events=sources)],
        worker_pin=worker.pin,worker.config_digest,samples=[(;r.event,r.values) for r in rows],
        events_digest=T.response_digest(rows),cursor="0",next="1",fitting=merge(config,(;posterior)))
    T.checkpoint_circuit_job!(store,job,Dict();state="queued",worker)
    memory.worker=worker
    T.run_circuit_job!(memory,store,worker,T.response_digest(job))
    ref=fetch(memory.job)
    T.collect_response_model!(memory,store,agenda)
    return ref
end

@testset "Frozen crossing effect queries direct a joint fit and survive restoration" begin
    T=StateLearn
    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            agenda,memory=T.RelationAgenda(),T.ResponseLearning()
            function declarations(i,action)
                refs=(("a-one","a","pair",1),("b-one","b","pair",1),
                    ("a-two","a","other",2),("unrelated","unrelated","third",0))
                claims=[(;definition,channel,definition_version=version,query_ref=definition,action,
                    before_ref="before-event-"*string(i),window=:final,phase=-1,predicate="applicable",
                    guard="proven",holds=true,value) for (definition,channel,version,value) in refs]
                return [(;claims)]
            end
            checks(decls,i,a,b,z)=[(;q.definition,q.channel,event="event-"*string(i),
                actual=q.channel=="a" ? a : q.channel=="b" ? b : z) for q in only(decls).claims]
            cases=[(1,1,1),(1,2,0),(2,0,0)]
            for i in 1:12
                id,a,b=cases[mod1(i,3)]
                action=Dict("id"=>id)
                decls=declarations(i,action)
                record_state_sample!(agenda,memory,id,true;attempt=i,action,declarations=decls,
                    checks=checks(decls,i,a,b,mod(div(i-1,3),2)))
            end
            schema=T.parse_json(T.JSON.json(memory.schema))
            at(id)=only(findall(v->v["id"]==id,schema))
            variable,a,b,z,response=at.(("public-action","a","b","unrelated","public-action-response"))
            target_columns=[a,b,z,response]
            @test getindex.(schema[[a,b,z]],"domain")==[["i0;","i1;","i2;"],["i0;","i1;"],["i0;","i1;"]]
            indicator(i,value)=(;kind="indicator",variable=i-1,value)
            effect(a_value,b_value)=T.circuit_product([indicator(a,a_value),indicator(b,b_value)])
            action_branch=T.circuit_mixture([
                T.circuit_product([indicator(variable,0),T.circuit_mixture([effect(1,1),effect(2,0)])]),
                T.circuit_product([indicator(variable,1),T.circuit_leaf(a),T.circuit_leaf(b)])])
            shared=[T.circuit_leaf(i) for i in setdiff(eachindex(schema),[variable,a,b,response])]
            tree=T.circuit_product([shared;indicator(response,0);action_branch])
            original_ref=fit_fixture_response_model!(memory,store,agenda,worker,schema,tree,target_columns)
            @test only(memory.ensemble.models).parameter_status=="qualified"
            @test isnothing(memory.pending) && memory.circuit_ref==original_ref
            action=Dict("id"=>1)
            decls=declarations(13,action)
            item=(;action,forecasts=decls)
            decision=(;ranked=[item],groups=[])
            before="before-event-13"
            designs=current_designs(memory,agenda,worker,before,[item])
            ticket=T.freeze_circuit_prediction(memory,agenda,"origin",decision,item,worker,before,"c000000014",designs)
            @test ticket.mapped_conflict_contract==3
            @test only(ticket.members).forecast["status"]=="supported"
            event=Dict("event_id"=>"event-13","before_ref"=>before,"action"=>action,"command_ref"=>ticket.command)
            decision_record=(;circuit_prediction=ticket,effect_declarations=decls)
            T.atomic_json(T.store_path(store,"events","event-13.json"),event)
            T.atomic_json(T.store_path(store,"decisions",ticket.command*".json"),decision_record)
            observed=checks(decls,13,1,0,0)
            record_state_sample!(agenda,memory,1,true;attempt=13,declarations=decls,checks=observed)
            feedback=T.settle_circuit_prediction!(memory,store,ticket,agenda;event,declarations=decls,checks=observed,worker)
            @test feedback["structure_growth"] && feedback["mass_status"]=="structural_zero"
            memory.submitted=12
            T.request_response_model!(memory,worker,agenda,"event-13",4;store,policy=(;steps=4,structure_work=1))
            refs=T.response_artifact_refs(memory)
            next=T.read_circuit_job(store,refs.pending.id)["job"]
            revision=next["output_revision"]
            @test revision["rejected"]["layer"]=="mapped_output_relation"
            @test revision["rejected"]["allowed_tuples"]==[["i0;","i0;"],["i0;","i1;"],["i1;","i0;"]]
            @test revision["allowed_tuples"]==[[0,0],[0,1],[1,0]]
            @test next["targets"]==[a,b,response]
            wait(memory.job)
            T.collect_response_model!(memory,store,agenda)
            published()=only(m for m in memory.ensemble.models if m.id==revision["member"])
            for _ in 1:5
                published().parameter_status in ("continuation_required","readaptation_required") || break
                T.request_response_model!(memory,worker,agenda,"event-13",4;store)
                @test memory.pending.id==refs.pending.id
                wait(memory.job)
                T.collect_response_model!(memory,store,agenda)
            end
            @test published().parameter_status=="qualified"
            refs=T.response_artifact_refs(memory)
            updated=only(values(current_designs(memory,agenda,worker,"event-13",[(;action)])))
            directed=only(m for m in updated.members if m.id==revision["member"])
            @test directed.forecast["status"]=="supported" && directed.forecast["probabilities"][9]>0
            recovered=T.ResponseLearning()
            recovered.observations=copy(memory.observations)
            recovered.schema=memory.schema
            recovered.level=memory.level
            restored=T.restore_response_artifacts!(recovered,store,agenda,worker;refs)
            @test restored.circuit==:restored && recovered.ensemble.job["output_revision"]==revision
            T.request_response_model!(recovered,worker,agenda,"event-13",4;store)
            @test recovered.revision_jobs==refs.revision_jobs
        end
    finally
        close(worker)
    end
end

@testset "A three-view conflict narrows the next native fit" begin
    T=StateLearn
    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            agenda,memory=T.RelationAgenda(),T.ResponseLearning()
            action=Dict("id"=>1)
            ports=("a","b","c","unrelated")
            function declarations(i)
                claims=[(;definition=port,channel=port,definition_version=port,query_ref=port,action,
                    before_ref="before-event-"*string(i),window=:final,phase=-1,predicate="applicable",
                    guard="proven",holds=true,value=1) for port in ports]
                return [(;claims)]
            end
            checks(i,values)=[(;definition=port,channel=port,event="event-"*string(i),actual)
                for (port,actual) in zip(ports,values)]
            rows=((0,1,1),(1,0,1),(1,1,0))
            for i in 1:12
                record_state_sample!(agenda,memory,1,true;attempt=i,declarations=declarations(i),
                    checks=checks(i,(rows[mod1(i,3)]...,mod(div(i-1,3),2))))
            end
            schema=T.parse_json(T.JSON.json(memory.schema))
            at(id)=only(findall(v->v["id"]==id,schema))
            effect_columns=collect(at.(ports))
            action_column,response=at.(("public-action","public-action-response"))
            targets=[effect_columns;response]
            primary=effect_columns[1:3]
            indicator(i,value)=(;kind="indicator",variable=i-1,value)
            effects=T.circuit_mixture([T.circuit_product([indicator(i,v) for (i,v) in zip(primary,r)]) for r in rows])
            shared=[T.circuit_leaf(i) for i in setdiff(eachindex(schema),[primary;action_column;response])]
            tree=T.circuit_product([shared;indicator(action_column,0);indicator(response,0);effects])
            original=fit_fixture_response_model!(memory,store,agenda,worker,schema,tree,targets)
            @test memory.circuit_ref==original && only(memory.ensemble.models).parameter_status=="qualified"
            decls=declarations(13)
            item=(;action,forecasts=decls)
            before="before-event-13"
            ticket=T.freeze_circuit_prediction(memory,agenda,"origin",(;ranked=[item],groups=[]),item,worker,before,
                "c000000014",current_designs(memory,agenda,worker,before,[item]))
            event=Dict("event_id"=>"event-13","before_ref"=>before,"action"=>action,"command_ref"=>ticket.command)
            decision_record=(;circuit_prediction=ticket,effect_declarations=decls)
            T.atomic_json(T.store_path(store,"events","event-13.json"),event)
            T.atomic_json(T.store_path(store,"decisions",ticket.command*".json"),decision_record)
            observed=checks(13,(1,1,1,1))
            record_state_sample!(agenda,memory,1,true;attempt=13,declarations=decls,checks=observed)
            feedback=T.settle_circuit_prediction!(memory,store,ticket,agenda;event,declarations=decls,checks=observed,worker)
            mapped=feedback["layered_mass"]["mapped"]
            joint=mapped["joint_conflict"]
            @test joint["event"]["status"]=="structural_zero" && length(joint["views"])==3
            @test all(w->w["event"]["status"]=="estimate",joint["parents"])
            @test [only(mapped["views"][i]["mapping"]["matches"])["position"] for i in joint["views"]]==[1,2,3]
            T.request_response_model!(memory,worker,agenda,event["event_id"],4;store,policy=(;steps=4,structure_work=1))
            fit_id=memory.pending.id
            fitted_job=T.read_circuit_job(store,fit_id)["job"]
            revision=fitted_job["output_revision"]
            @test fitted_job["targets"]==[primary;response]
            @test revision["positions"]==[1,2,3] && revision["rejected"]["allowed_values"]==[["i1;"],["i1;"],["i1;"]]
            @test getindex.(revision["cells"],"values")==[[1],[1],[1]]
            @test length(revision["rejected"]["projections"])==3
            wait(memory.job)
            T.collect_response_model!(memory,store,agenda)
            directed()=only(m for m in memory.ensemble.models if m.id==revision["member"])
            for _ in 1:5
                directed().parameter_status in ("continuation_required","readaptation_required") || break
                T.request_response_model!(memory,worker,agenda,event["event_id"],4;store)
                @test memory.pending.id==fit_id
                wait(memory.job)
                T.collect_response_model!(memory,store,agenda)
            end
            @test directed().parameter_status=="qualified"
            revised=only(values(current_designs(memory,agenda,worker,event["event_id"],[(;action)])))
            forecast=only(m.forecast for m in revised.members if m.id==revision["member"])
            @test forecast["status"]=="supported" && forecast["probabilities"][29]>0
        end
    finally
        close(worker)
    end
end

@testset "A measured semantic partition is read by a later ordinary forecast" begin
    T=StateLearn
    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            agenda,memory=T.RelationAgenda(),T.ResponseLearning()
            function item(i,id;meaning="typed-count")
                action=Dict("id"=>id)
                ref="count-query-"*string(i)*(id==1 ? "" : "-other")
                query=(;definition="count-effect",definition_version="original-count",semantic_digest=meaning,
                    context="origin",qualification="selected",query_ref=ref,
                    before_ref="before-event-"*string(i),action,window=:final,phase=-1,predicate="applicable",
                    semantics=:sufficient,channel="count-effect",guard="proven",holds=true,value=1,reads=String[],port=1)
                return (;action,forecasts=[(;claims=[query],choice=nothing,qualification="original")],
                    chosen=nothing,reason="observe the declared count")
            end
            checks(i,value)=isnothing(value) ? NamedTuple[] :
                [(;definition="count-effect",channel="count-effect",event="event-"*string(i),actual=value)]
            for i in 1:15
                id,observed=i<14 ? (1,mod(i,2)) : (2,2)
                choice=item(i,id)
                record_state_sample!(agenda,memory,id,i!=14;attempt=i,declarations=choice.forecasts,checks=checks(i,observed))
            end
            schema=T.parse_json(T.JSON.json(memory.schema))
            at(id)=only(findall(v->v["id"]==id,schema))
            control,count,response=at.(("public-action","count-effect","public-action-response"))
            @test schema[count]["domain"]==["i0;","i1;","i2;"]
            indicator(i,value)=(;kind="indicator",variable=i-1,value)
            normal=T.circuit_product([indicator(control,0),indicator(response,0),
                T.circuit_mixture([indicator(count,0),indicator(count,1)])])
            other=T.circuit_product([indicator(control,1),indicator(count,2),
                T.circuit_mixture([indicator(response,0),indicator(response,1)])])
            shared=[T.circuit_leaf(i) for i in setdiff(eachindex(schema),[control,count,response])]
            tree=T.circuit_product([shared;T.circuit_mixture([normal,other])])
            original=fit_fixture_response_model!(memory,store,agenda,worker,schema,tree,[count,response])
            @test memory.circuit_ref==original && only(memory.ensemble.models).parameter_status=="qualified"
            freeze(i,choice)=begin
                before="before-event-"*string(i)
                decision=(;ranked=[choice],groups=[])
                T.freeze_circuit_prediction(memory,agenda,"origin",decision,choice,worker,before,"command-"*string(i),
                    current_designs(memory,agenda,worker,before,[choice]))
            end
            function receive(i,choice,prediction,value)
                declarations=T.receipt_action_item(choice).forecasts
                observed=checks(i,value)
                event=Dict("event_id"=>"event-"*string(i),"before_ref"=>prediction.before_ref,
                    "action"=>choice.action,"command_ref"=>prediction.command)
                T.atomic_json(T.store_path(store,"events",event["event_id"]*".json"),event)
                T.atomic_json(T.store_path(store,"decisions",prediction.command*".json"),
                    (;circuit_prediction=prediction,effect_declarations=declarations))
                record_state_sample!(agenda,memory,1,true;attempt=i,declarations,checks=observed)
                feedback=T.settle_circuit_prediction!(memory,store,prediction,agenda;event,declarations,checks=observed,worker)
                return (;event,feedback,declarations,observed)
            end
            before="before-event-16"
            baseline=merge(item(16,2),(;rank=(1,0)))
            first_item=merge(item(16,1),(;rank=(2,0)))
            decision=(;ranked=[baseline,first_item],groups=[])
            designs=T.evaluate_circuit_designs(memory,agenda,"origin",decision,worker;before_ref=before)
            output=T.output_distinction_proposals(memory,decision,designs,worker)
            offer=only(output.offers)
            @test offer.action==first_item.action && offer.information>0
            @test offer.obligation.output_distinction.information_target=="structure_and_finite_posterior_draws"
            whole_output=T.circuit_information_proposal(decision,T.circuit_design_scores(designs),memory.scope;designs)
            @test whole_output.action==baseline.action && whole_output.information>offer.information
            select(service)=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;circuit=output.offers,
                service,program=false,continuing_contact=false,conditional=false,object_probes=false)
            initial=select(T.ServiceRound())
            question=only(p.question for p in initial.candidates if p.source==:circuit)
            arbitration=select(T.ServiceRound(1,Set([question]),Dict{String,NamedTuple}(),Set{String}()))
            @test arbitration.choice.action==first_item.action && arbitration.choice.reason=="test_output_distinction"
            @test arbitration.without_circuit.action==baseline.action
            @test !arbitration.choice.control && only(arbitration.served)==question
            comparison=T.output_distinction_comparison(arbitration,output.compared)
            @test length(comparison.alternatives)==2 && all(a->a.conditions.before_ref==before,comparison.alternatives)
            preference=arbitration.choice.output_distinction
            first=T.freeze_circuit_prediction(memory,agenda,"origin",decision,first_item,worker,before,"command-16",
                output.prepared;preference)
            @test_throws ErrorException T.freeze_circuit_prediction(memory,agenda,"origin",decision,first_item,worker,
                before,"command-16",output.prepared;preference=merge(preference,(condition="different-input",)))
            contract=only(T.freeze_question_contracts(arbitration,first_item,before,(),nothing;circuit=first))
            @test contract.model.digest==first.digest && contract.queries==["count-query-16"]
            @test first.effect_projection_contract==8 && isnothing(first.effect_abstraction)
            chosen=Base.first(first.effect_refinement_tests)
            @test chosen.view.queries==["count-query-16"] && chosen.parameter_gain>0 && chosen.classes==8
            @test chosen.classes<prod(length.(getindex.(first.targets,"domain")))
            receipt=receive(16,first_item,first,1)
            proof=receipt.feedback["effect_refinement"]
            @test proof["view"]["queries"]==["count-query-16"]
            use(feedback)=T.question_result(contract,Dict(),(;circuit=feedback))
            @test use(receipt.feedback)==(:resolved,:output_distinction_refined)
            @test use(nothing)==(:pending,:needs_qualified_model_observation)
            altered=copy(receipt.feedback)
            delete!(altered,"effect_refinement")
            @test use(altered)==(:pending,:awaiting_output_distinction)
            gain=T.circuit_effect_projection_learning(memory,first,receipt.feedback)
            @test gain.event=="event-16" && gain.consumer=="published_effect_projection"

            second_item=item(17,1)
            second=freeze(17,second_item)
            @test second.weight_events==["event-16"] && second.effect_abstraction.forecast==first.digest
            @test only(second.effect_abstraction.bindings).queries==["count-query-17"]
            @test second.effect_abstraction.mapping in second.output_partitions
            unread=receive(17,second_item,second,nothing)
            @test !haskey(unread.feedback,"effect_observation") && !haskey(unread.feedback,"effect_refinement")
            third_item=item(18,1)
            third=freeze(18,third_item)
            measured=receive(18,third_item,third,0)
            @test measured.feedback["effect_observation"]["source"]=="event-16"
            @test measured.feedback["effect_observation"]["status"]=="finite_posterior_estimate"
            replacement=freeze(19,item(19,1;meaning="replaced-count"))
            @test isnothing(replacement.effect_abstraction)
            @test only(replacement.effect_query_bindings).definitions==[("count-effect","replaced-count")]
        end
    finally
        close(worker)
    end
end

@testset "A learned output view survives refitting and withdraws the first refuted refinement" begin
    T=StateLearn
    worker=response_worker()
    try
        mktempdir() do path
            store=T.RunStore(path)
            agenda,memory=T.RelationAgenda(),T.ResponseLearning()
            action=Dict("id"=>1)
            function declarations(i,ports)
                claims=[(;definition=port,channel=port,definition_version="observed-"*port,semantic_digest="meaning-"*port,
                    query_ref="query-$port-$i",before_ref="before-event-$i",action,window=:final,phase=-1,predicate="applicable",
                    guard="proven",holds=true,value=1,reads=String[]) for port in ports]
                return [(;claims)]
            end
            checks(i,a,b)=[(;definition=port,channel=port,event="event-$i",actual) for (port,actual) in (("a",a),("b",b))
                if !isnothing(actual)]
            cases=((0,0),(0,1),(1,0))
            for i in 1:15
                record_state_sample!(agenda,memory,1,true;attempt=i,action,declarations=declarations(i,("a","b")),
                    checks=checks(i,cases[mod1(i,3)]...))
            end
            training=copy(memory.observations)
            schema=T.parse_json(T.JSON.json(memory.schema))
            res,control,a,b=[only(findall(t->t["id"]==id,schema)) for id in
                ("public-action-response","public-action","a","b")]
            indicator(i,v)=(;kind="indicator",variable=i-1,value=v)
            pairs=T.circuit_mixture([T.circuit_product([indicator(a,x),indicator(b,y)]) for (x,y) in cases])
            shared=[T.circuit_leaf(i) for i in setdiff(eachindex(schema),[res,control,a,b])]
            tree=T.circuit_product([shared;indicator(res,0);indicator(control,0);pairs])
            columns=[a,b,res]
            model=fit_fixture_response_model!(memory,store,agenda,worker,schema,tree,columns)
            @test memory.circuit_ref==model && only(memory.ensemble.models).parameter_status=="qualified"
            function freeze(m,i,ports=("a","b"))
                item=(;action,forecasts=declarations(i,ports))
                decision=(;ranked=[item],groups=[])
                before="before-event-$i"
                return T.freeze_circuit_prediction(m,agenda,"origin",decision,item,worker,before,"command-$i",
                    current_designs(m,agenda,worker,before,[item]))
            end
            function receive(i,p,a,b;ports=("a","b"))
                declarations_now=declarations(i,ports)
                measured=checks(i,a,b)
                event=Dict("event_id"=>"event-$i","command_ref"=>p.command,"before_ref"=>p.before_ref,"action"=>action)
                T.atomic_json(T.store_path(store,"events","event-$i.json"),event)
                T.atomic_json(T.store_path(store,"decisions",p.command*".json"),
                    (;circuit_prediction=p,effect_declarations=only(declarations_now).claims))
                T.atomic_json(T.store_path(store,"checks",p.command*".json"),
                    (;event_ref="event-$i",effect_query_checks=measured))
                record_state_sample!(agenda,memory,1,true;attempt=i,action,declarations=declarations_now,checks=measured)
                return T.settle_circuit_prediction!(memory,store,p,agenda;event,declarations=declarations_now,checks=measured,worker)
            end
            function recover(refs)
                recovered=T.ResponseLearning()
                recovered.observations=copy(training)
                recovered.schema=copy(memory.schema)
                recovered.level=memory.level
                T.restore_response_artifacts!(recovered,store,agenda,worker;refs).circuit==:restored ||
                    error("The test's current circuit was not restored")
                return recovered
            end

            first=freeze(memory,16,("a",))
            base=receive(16,first,0,nothing;ports=("a",))
            @test base["effect_refinement"]["view"]["version"]=="observed-a"
            refreshed=fit_fixture_response_model!(memory,store,agenda,worker,schema,tree,columns)
            @test refreshed!=model && only(memory.ensemble.models).parameter_status=="qualified"
            second=freeze(memory,17)
            @test second.scope!=first.scope && second.effect_scope==first.effect_scope
            @test isempty(second.weight_events) && second.effect_history==["event-16"]
            @test second.effect_abstraction.forecast==first.digest && second.effect_abstraction.event=="event-16"
            joined=receive(17,second,0,1)
            @test joined["effect_refinement"]["view"]["version"]=="observed-b"

            partial=freeze(memory,18)
            @test getproperty.(partial.effect_abstraction.lineage,:event)==["event-16","event-17"]
            @test !haskey(receive(18,partial,1,nothing),"effect_withdrawal")
            counter=freeze(memory,19)
            refuted=receive(19,counter,1,1)
            withdrawn=refuted["effect_withdrawal"]
            @test refuted["mass_status"]=="structural_zero" && refuted["effect_scope"]==first.effect_scope
            @test withdrawn["source"]==Dict("event"=>"event-17","forecast"=>second.digest)
            @test withdrawn["parent"]["log_probability"] isa Real && isnothing(withdrawn["observed"]["log_probability"])
            @test withdrawn["removed"]==[withdrawn["source"]]
            @test withdrawn["parent"]["mapping"]==base["effect_refinement"]["refined"]["partition"]

            refs=T.response_artifact_refs(memory)
            recovered=recover(refs)
            @test recovered.effect_evidence[first.effect_scope]==["event-16","event-17","event-19"]
            state=T.effect_refinement_parent(recovered,recovered.effect_evidence[first.effect_scope],counter.targets,
                counter.effect_query_bindings;scope=counter.scope,stratum=counter.stratum,evidence_scope=counter.effect_scope)
            @test state.mapping==second.effect_abstraction.mapping && state.source.event=="event-16"
            altered=copy(refuted)
            delete!(altered,"effect_withdrawal")
            bad_refs=copy(refs.evaluation_refs)
            bad_refs["event-19"]=T.save_circuit_blob(store,altered)
            @test_throws ErrorException recover(merge(refs,(;evaluation_refs=bad_refs)))

            T.request_response_model!(memory,worker,agenda,"event-19",4;store,policy=(;steps=4,structure_work=2))
            fit_id=memory.pending.id
            request=T.read_circuit_job(store,fit_id)["job"]["output_revision"]
            @test request["event"]=="event-19" && request["effect_withdrawal"]==withdrawn
            @test request["positions"]==[1,2]
            wait(memory.job)
            T.collect_response_model!(memory,store,agenda)
            while fit_id in memory.unfinished
                T.request_response_model!(memory,worker,agenda,"event-19",4;store)
                wait(memory.job)
                T.collect_response_model!(memory,store,agenda)
            end
            repaired=freeze(memory,20)
            isnothing(repaired.declared_model_information) && error("Directed fit prediction is still unresolved: $(repaired.unresolved)")
            @test repaired.scope!=second.scope && repaired.effect_scope==first.effect_scope
            @test repaired.effect_abstraction.event=="event-16"
            result=receive(20,repaired,1,1)
            @test result["mass_status"]=="supported" && !haskey(result,"effect_withdrawal")
            @test get(result,"effect_refinement",nothing)!==nothing
            @test freeze(memory,21).effect_abstraction.event=="event-20"
            @test freeze(recover(T.response_artifact_refs(memory)),21).effect_abstraction.event=="event-20"
        end
    finally
        close(worker)
    end
end
