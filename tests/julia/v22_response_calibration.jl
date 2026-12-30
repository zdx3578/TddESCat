module ResponseCalibrationTests

using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
raw(x)=T.parse_json(T.JSON.json(x))

@testset "实收超域与缺失分开，空联合单元不签发基线概率" begin
    targets=raw([(;domain=["a","b","c"]),(;domain=[1,2]),(;domain=[0,1,2])])
    baseline=raw(collect(1:18)./171)
    @test eltype(baseline)==Any
    full=[(x,y,z) for x in ("a","b","c") for y in (1,2) for z in 0:2]
    for x in ("a","b","c","d",nothing), y in (0,1,2,nothing), z in (0,1,2,3,nothing)
        actual=Any[x,y,z]
        expected=findall(row->all(isnothing(v) || a==v for (a,v) in zip(row,actual)),full)
        cells=T.circuit_receipt_indices(targets,actual)
        @test cells==expected
        mass=T.circuit_baseline_mass(baseline,cells)
        @test mass==(isempty(expected) ? 0.0 : sum(baseline[expected]))
    end
    @test_throws DimensionMismatch T.circuit_receipt_indices(targets,Any[1])
    @test T.circuit_receipt_indices(raw([(;domain=[1,1,2])]),Any[1])==[1,2]
end

function observe!(agenda,id,action,label;before="before-"*id)
    effects=T.PublicEffects(id,before,action,0,1,T.LocalEffect[],T.Pixel[],
        String[],Dict{String,Any}(),true,0,T.MeterBinding[],String[])
    sample=T.RelationSample(effects,0,agenda.attempt,"before","after","receipt",0,1,
        label==3 ? "GAME_OVER" : "NOT_FINISHED",label==2,label==0,[1,2],nothing,nothing,nothing,NamedTuple[])
    push!(agenda.samples,sample)
end

function consume!(memory,agenda,ticket,job,gate,id,label,group;accuracy=true)
    checksum=T.response_digest(ticket)
    gate.groups[id]=group
    observe!(agenda,id,ticket["action"],label;before=ticket["before_ref"])
    trial=T.settle_response_choice(memory,agenda,ticket,job,gate,id,checksum,[label],accuracy)
    memory.evaluations[id]=raw((;event=id,prediction=checksum,response_trial=trial,
        qualification="frozen_forecast_on_confirmed_intervention"))
    trial
end

function exercise()
    target=(;id="public-action-response",kind="response",phase="receipt",domain=0:3)
    action=Dict("id"=>1)
    group=Dict{String,Union{Nothing,String}}("a"=>"a","b"=>"b")
    gate=(;groups=group,invalid=Set{String}())
    agenda=T.RelationAgenda()
    memory=T.ResponseLearning()
    for id in ("a","b")
        observe!(agenda,id,action,1)
    end
    baseline=[1,3,1,1]./6
    job=raw((;submitted=2,targets=[1],schema=[target],construction_events=["a","b"],baseline,
        samples=[(;event=e,values=[1]) for e in ("a","b")]))
    member=(;id="distribution",weight_status="supported",posterior_ref="posterior",weight=1.,
        parameter_status="qualified",forecast=(;status="supported",probabilities=[.2,.4,.2,.2]))
    p=raw((;targets=[target],baseline,scope="scope",model_ref="model",schema_digest="schema",question_scope="q",
        action,conditions=[0],random=[],role=nothing,weight_events=[],weight_version="w1",
        outside=[],unresolved=[],members=[member],reads=[],before_ref="b"))
    choose(ticket=p)=T.freeze_response_choice(memory,agenda,ticket,job,gate)
    first=choose()
    @test first.arm=="mixture" && first.status=="untried" && !first.control
    p["response_choice"]=raw(first)
    original=consume!(memory,agenda,p,job,gate,"c",1,"c")
    @test original.status=="separate" && original.next=="reference" && original.loss>original.alternative
    p["before_ref"]="d"
    p["reads"]=["d"]
    @test choose().status=="dependent_source" # The origin of d is unknown.
    group["d"]="c"
    @test choose().status=="dependent_source"
    group["d"]="d"
    later=choose()
    @test later.law==baseline && later.source=="c" && later.revision==original.revision
    @test choose(merge(p,Dict("weight_version"=>"w2"))).status=="untried"
    @test choose(merge(p,Dict("model_ref"=>"replacement"))).status=="untried"
    @test choose(merge(p,Dict("conditions"=>[1]))).status=="untried"
    @test isnothing(choose(merge(p,Dict("unresolved"=>["unknown"]))).law)
    for withdrawn in ("a","c",original.revision)
        push!(gate.invalid,withdrawn)
        @test choose().status==(withdrawn=="a" ? "withdrawn" : "withdrawn_source")
        delete!(gate.invalid,withdrawn)
    end
    changed=copy(job["baseline"])
    job["baseline"][1]=0.
    @test_throws ErrorException choose()
    job["baseline"]=changed
    p["response_choice"]=raw(later)
    bad=deepcopy(p)
    bad["response_choice"]["law"][1]=.5
    @test_throws ErrorException T.settle_response_choice(memory,agenda,bad,job,gate,"e","bad",[1],true)
    repeat=consume!(memory,agenda,p,job,gate,"e",1,"c")
    @test repeat.status=="overlap" && isnothing(repeat.revision)
    @test choose()==later
    ambiguous=consume!(memory,agenda,p,job,gate,"f",1,nothing)
    @test ambiguous.status=="unknown" && isnothing(ambiguous.revision)
    reversal=consume!(memory,agenda,p,job,gate,"g",0,"g")
    @test reversal.loss>reversal.alternative && reversal.next=="mixture"
    @test choose().source=="g" && choose().arm=="mixture"
    T.begin_relation_attempt!(agenda,nothing)
    @test choose().status=="untried"
    (;first,original,later,reversal)
end

# Only the pre-action prediction and its already published model are read
# before the choice. This replay never publishes another game event.
function replay(public)
    store=T.RunStore(public)
    paths=sort!(filter(p->endswith(p,".json"),readdir(joinpath(public,"events");join=true));
        by=p->T.read_json(p)["sequence"])
    memory,agenda=T.ResponseLearning(),T.RelationAgenda()
    gate=(groups=Dict{String,Union{Nothing,String}}(),invalid=Set{String}())
    rows=NamedTuple[]
    previous=nothing
    for path in paths
        event=T.read_json(path)
        id=event["event_id"]
        if event["action"]["id"]==0
            T.begin_relation_attempt!(agenda,nothing)
            previous=T.experiment_entry(store,event).observation
            continue
        end
        name=event["command_ref"]*".json"
        decision=T.read_json(joinpath(public,"decisions",name))
        ticket=get(decision,"circuit_prediction",nothing)
        if !isnothing(ticket)
            original=pop!(ticket,"digest")
            @test T.response_digest(ticket)==original && ticket["action"]==event["action"]
            job=T.circuit_blob(store,ticket["model_ref"])["job"]
            choice=T.freeze_response_choice(memory,agenda,ticket,job,gate)
            ticket["response_choice"]=raw(choice)
        end
        current=T.experiment_entry(store,event).observation
        label=current.state=="GAME_OVER" ? 3 : current.levels_completed>previous.levels_completed ? 2 :
            Int(!(T.same_intervention_context(previous,current) && all(==(last(previous.frames)),current.frames)))
        check=T.read_json(joinpath(public,"checks",name))
        group=check["coverage"]["confirmation_group"]
        if isnothing(ticket)
            observe!(agenda,id,event["action"],label;before=event["before_ref"])
            gate.groups[id]=group
        else
            receipt=check["circuit_prediction_feedback"]
            trial=consume!(memory,agenda,ticket,job,gate,id,label,group;accuracy=receipt["accuracy"])
            push!(rows,(;event=id,original,choice,trial))
        end
        previous=current
    end
    rows
end

@testset "预测先冻结，两臂同域计分，下一独立回执才触发修订" begin
    plain=exercise()
    N.with_backend(N.contract()) do
        @test exercise()==plain
        @test !isempty(N.CHANNEL[].ledger.origins)
        if !isempty(ARGS)
            public,destination=ARGS
            rows=replay(public)
            T.atomic_json(destination,(;kind="ordered_replay",rows))
        end
    end
end

function fitted_response(path,worker)
    store=T.RunStore(path)
    memory,agenda=T.ResponseLearning(),T.RelationAgenda()
    groups=Dict{String,Union{Nothing,String}}()
    gate=(;groups,invalid=Set{String}())
    action=Dict("id"=>1)
    item=(;action)
    decision=(;ranked=[item],groups=[])
    function accept(id,label)
        observe!(agenda,id,action,label)
        groups[id]=id
        agenda.confirmation_groups[length(agenda.samples)]=id
        T.observe_response!(memory,agenda)
    end
    for i=1:8
        accept("r$i",1)
    end
    policy=(;steps=6,structure_work=1)
    T.request_response_model!(memory,worker,agenda,"r8",8;store,policy)
    fit=memory.pending.id
    report=T.circuit_blob(store,fetch(memory.job))
    T.collect_response_model!(memory,store,agenda)
    function predict(i)
        before="before-r$i"
        T.freeze_circuit_prediction(memory,agenda,"frame-$i",decision,item,worker,before,"command-$i",
            Dict();response_gate=gate,public_output_contract=2)
    end
    function respond(prediction,i,label)
        id="r$i"
        event=Dict("event_id"=>id,"before_ref"=>prediction.before_ref,"action"=>action,"command_ref"=>prediction.command)
        T.atomic_json(T.store_path(store,"events",id*".json"),event)
        T.atomic_json(T.store_path(store,"decisions",prediction.command*".json"),(;circuit_prediction=prediction))
        accept(id,label)
        feedback=T.settle_circuit_prediction!(memory,store,prediction,agenda;event,worker,response_gate=gate)
        @test feedback==T.settle_circuit_prediction!(memory,store,prediction,agenda;event,worker,response_gate=gate)
        feedback
    end
    while report["state"]=="continuation_required"
        @test isnothing(predict(9).response_choice.law)
        T.request_response_model!(memory,worker,agenda,"r8",8;store,policy)
        @test memory.pending.id==fit
        report=T.circuit_blob(store,fetch(memory.job))
        T.collect_response_model!(memory,store,agenda)
    end
    @test report["state"]=="settled"
    first=predict(9)
    @test first.response_choice.status=="untried"
    feedback=respond(first,9,1)
    @test feedback["response_trial"]["status"]=="separate"
    @test feedback["response_trial"]["loss"]==feedback["accuracy"]["brier"]
    next=predict(10)
    @test next.stratum!=first.stratum && next.response_choice.key==first.response_choice.key
    @test next.response_choice.source=="r9" && next.response_choice.revision==feedback["response_trial"]["revision"]
    later=respond(next,10,0)
    @test later["response_trial"]["parent"]==next.response_choice.revision
    original=copy(memory.evaluation_refs)
    empty!(memory.evaluations)
    T.restore_circuit_evaluations!(memory,store,agenda,(;evaluation_refs=original))
    @test predict(11).response_choice.revision==later["response_trial"]["revision"]
    bad=deepcopy(later)
    bad["response_trial"]["loss"]+=.01
    altered=merge(original,Dict("r10"=>T.save_circuit_blob(store,bad)))
    @test_throws ErrorException T.restore_circuit_evaluations!(memory,store,agenda,(;evaluation_refs=altered))
end

@testset "原生拟合、生产冻结、结算与恢复共同读取同一修订" begin
    worker=T.ComputeWorker(T.native_compute_worker_command())
    try
        T.declare_compute_backend!(worker,"response calibration","cvc5",["train_circuit","sample_circuit","query_circuit"])
        mktempdir(path->fitted_response(path,worker))
    finally
        close(worker)
    end
end

@testset "后继前像拒绝旧分段、重复来源及被撤回确认组" begin
    partition=[(;sources=[(;before="before",event="source-$i"),(;before="x",event="g$(i+2)")]) for i=1:2]
    samples=[(;sequence=i,group="g$i",outcome=isodd(i) ? 1 : 2) for i=1:4]
    dist=(;fit=[1,1],check=[1,1],samples,partition,cutoff=5)
    answer=(;probability=T.proven,hits=[1],threshold=1//2,mass=1//2)
    @test T.supported_goal_risk(answer,dist)
    for s in ("g4","source-2","before")
        @test !T.supported_goal_risk(answer,dist;invalid=Set([s]))
    end
    for d in (merge(dist,(;fit=[2,0],check=[0,2])),merge(dist,(;cutoff=4)),
              merge(dist,(;partition=reverse(partition))),merge(dist,(;partition=fill(partition[1],2))),
              merge(dist,(;samples=[samples[1:3];merge(samples[4],(;group="g2"))])))
        @test !T.supported_goal_risk(answer,d)
        @test isnothing(T.verified_goal_weights(d,Dict(1=>1//2,2=>1//2)))
    end
    @test !T.supported_goal_risk(merge(answer,(;mass=1//1)),dist)
    @test !T.supported_goal_risk(merge(answer,(;mass=.5)),dist)
    @test !T.supported_goal_risk(merge(answer,(;hits=[1,1])),dist)
end
end
