using Test, TddESCat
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
    @test m.schema[shared].domain[StateLearn.response_encoding(m,agenda,third).values[shared]+1]==StateLearn.response_digest(cell.value)
    @test StateLearn.model_information([0.5,0.5],[[0.5,0.5],[0.5,0.5]])==0
    @test StateLearn.model_information([0.5,0.5],[[1.0,0],[0.0,1]])≈log(2)
    structures,next=StateLearn.response_structures(m.schema,big(0),32)
    @test next==32 && length(unique(StateLearn.response_digest(s.tree) for s in structures))>=2
    @test all(s->StateLearn.circuit_scope(s.tree)==Set(0:length(m.schema)-1),structures)
end

@testset "CirKit structure competition, whole-prefix replay and recovery" begin
    root = normpath(joinpath(@__DIR__,"..",".."))
    executable=joinpath(root,"python","compute",".venv","bin","python")
    worker=StateLearn.ComputeWorker(`$executable -m tddesc_compute.worker`)
    try
        mktempdir() do path
            store = StateLearn.RunStore(path)
            agenda,m = StateLearn.RelationAgenda(),StateLearn.ResponseLearning()
            for i in 1:30
                id = i%3==0 ? 2 : 1
                record_state_sample!(agenda,m,id,id==2;attempt=i)
            end
            StateLearn.request_response_model!(m,worker,agenda,"event-30",4)
            @test !isnothing(m.job)
            pending = StateLearn.response_artifact_refs(m)
            @test pending.pending.snapshot=="event-30"
            wait(m.job)
            StateLearn.collect_response_model!(m,store,agenda)
            @test m.scope=="event-30"
            refs=StateLearn.response_artifact_refs(m)
            @test !isnothing(refs.circuit) && isnothing(refs.pending)
            restarted=StateLearn.ResponseLearning()
            status=StateLearn.restore_response_artifacts!(restarted,store,agenda,worker;refs=pending)
            @test status.circuit==:restored && "circuit_same_input" in status.resumed
            @test restarted.circuit_ref==m.circuit_ref && length(restarted.observations)==30
            artifact=StateLearn.parse_json(String(StateLearn.read_blob(store,refs.circuit)))
            @test length(artifact["models"])>=2
            @test artifact["model"]["sample_count"]==24 && length(artifact["calibration"]["events"])==6
            @test artifact["calibration"]["intervention_control"]=="unqualified"
            published=StateLearn.circuit_experiment_scores(m,agenda;context="origin")
            @test length(published)==2 && maximum(values(published))>0
            @test isempty(StateLearn.circuit_experiment_scores(m,agenda;context="another"))
            recovered=StateLearn.ResponseLearning()
            @test StateLearn.restore_response_artifacts!(recovered,store,agenda,worker;refs).circuit==:restored
            @test StateLearn.circuit_experiment_scores(recovered,agenda;context="origin")==published
            @test recovered.frontier==m.frontier
            StateLearn.request_response_model!(recovered,worker,agenda,"resumed-cut",4;resume=true,policy=(steps=4,))
            wait(recovered.job)
            StateLearn.collect_response_model!(recovered,store,agenda)
            continued=StateLearn.parse_json(String(StateLearn.read_blob(store,recovered.checkpoint_ref)))
            prior=Dict(StateLearn.response_digest(s["tree"])=>model["completed_steps"] for (s,model) in zip(artifact["structures"],artifact["models"]))
            @test all(model["completed_steps"]==prior[StateLearn.response_digest(s["tree"])]+4 for (s,model) in zip(continued["structures"],continued["models"]) if haskey(prior,StateLearn.response_digest(s["tree"])))
            @test continued["events"]==artifact["events"]
            @test StateLearn.restore_response_artifacts!(StateLearn.ResponseLearning(),store,agenda,nothing;refs).circuit==:rebuild
            @test StateLearn.restore_response_artifacts!(StateLearn.ResponseLearning(),store,agenda,worker;refs=merge(refs,(schema="invalid",))).circuit==:rebuild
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
            @test m.scope=="event-30" && isnothing(m.history.model)
            fresh=StateLearn.ResponseLearning()
            @test StateLearn.restore_response_artifacts!(fresh,store,agenda,worker;refs=StateLearn.response_artifact_refs(m)).circuit==:restored
            @test StateLearn.circuit_experiment_scores(fresh,agenda;context="origin")==StateLearn.circuit_experiment_scores(m,agenda;context="origin")
            bad=(;context="origin",action=(1,-1,-1),conditions=[0],probabilities=[[0.0,1.0],[0.5,0.5]])
            @test !StateLearn.valid_response_support([bad],(context="origin",action=(1,-1,-1),conditions=[0],values=[0,0]),[2],(1,2))

        end
    finally
        close(worker)
    end
end

@testset "Joint residual creates a structure and consumes live held-out predicates" begin
    root = normpath(joinpath(@__DIR__,"..",".."))
    executable=joinpath(root,"python","compute",".venv","bin","python")
    worker=StateLearn.ComputeWorker(`$executable -m tddesc_compute.worker`)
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
            StateLearn.request_response_model!(m,worker,agenda,"xor-cut",8)
            wait(m.job)
            store=StateLearn.RunStore(path)
            StateLearn.collect_response_model!(m,store,agenda)
            @test m.scope=="xor-cut"
            a=StateLearn.parse_json(String(StateLearn.read_blob(store,m.circuit_ref)))
            i=only(findall(s->s["source"]=="joint-conditional-residual",a["structures"]))
            @test a["weights"][i]>a["prior"][i]
            @test a["calibration"]["accepted"]
            @test length(a["structures"][i]["tree"]["children"])==4
            known = [(;action=Dict("id"=>1),forecasts=forecast(true,false))]
            scores=StateLearn.circuit_experiment_scores(m,agenda;context="origin",decision=(groups=[],ranked=known))
            cell=only(r for r in m.summaries if r.conditions==[0,1,0])
            @test scores[(1,-1,-1)]==cell.information
            @test cell.probabilities[i][2]>.9
            @test any(s->s["source"]=="shared-response-factors",a["structures"])
            independent_set = Set(getproperty.(agenda.samples,:attempt))
            @test length(independent_set)==length(a["events"])==97
            @test all(isnothing,StateLearn.response_encoding(m,agenda,first(agenda.samples)).conditions[2:end])
        end
    finally
        close(worker)
    end
end
