using Test, TddESCat
include("v14_recorded_circuit.jl")
const StateLearn = TddESCat

function record_state_sample!(agenda,memory,id,unchanged;attempt=1,preceding=0,context="origin",
        response="receipt",declarations=(),checks=(),action=Dict("id"=>id),binding=nothing)
    event = "event-"*string(length(agenda.samples)+1)
    effects = StateLearn.PublicEffects(event,"before-"*event,action,0,1,StateLearn.LocalEffect[],StateLearn.Pixel[],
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
            StateLearn.request_response_model!(m,worker,agenda,"event-30",4;store)
            pending=StateLearn.response_artifact_refs(m)
            @test !isnothing(m.job) && pending.pending.snapshot=="event-30"
            jobid=pending.pending.id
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
