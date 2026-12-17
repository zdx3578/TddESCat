using Test, TddESCat

@testset "同一菜单下联合点击、作用对象与独立实收" begin
    T=TddESCat
    memory=T.joint_method_state()
    groups=Dict{String,String}()
    index=T.DependencyIndex()
    menu=(1,6)
    cases=NamedTuple[]
    function public_input(i,frame;prior=Dict("id"=>1),menu=menu)
        obs=T.PublicObservation("fixture","session",[frame],"NOT_FINISHED",0,2,prior,collect(menu),false)
        return (;observation=obs,event=Dict("event_id"=>"b$i","action"=>prior,"before_ref"=>nothing,"completion"=>"confirmed","frame_count"=>1,"sequence"=>2i+1,"response_blob"=>"source"))
    end
    function probe(i,point,change;shared=nothing,level=0,bigger=false,skip=false)
        frame=zeros(UInt8,9,11)
        frame[3,3]=0x02
        frame[3,8]=0x04
        bigger && (frame[4,3]=0x02)
        before=public_input(i,frame)
        a=T.click_action(point)
        b=before.event["event_id"]
        f="a$i"
        groups[b]=something(shared,"g-$b")
        skip || (groups[f]="g-$f")
        original=T.receipt_regions(before)
        view=T.click_binding_view(last(original.frames))
        ranked=[(;action=T.click_action(p)) for p in ((7,2),(2,2))]
        trial=T.joint_method_offer!(memory,T.RelationAgenda(),groups,index,before.observation,view,b,ranked)
        arbitration=if isnothing(trial.offer)
            (choice=(action=a,),)
        else
            @test trial.phase==:ordinary
            base=(action=T.click_action((7,2)),reason="uncovered")
            run(service)=T.task_arbitration(base,nothing,nothing,[trial.offer],nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false,service)
            service=T.ServiceRound()
            preview=run(service)
            domains=sort!(unique(p.comparison_scope for p in preview.candidates))
            id=only(p.comparison_scope for p in preview.candidates if p.reason=="test_joint_role_method")
            union!(service.receipts,("r$j" for j in 1:findfirst(==(id),domains)-1))
            run(service)
        end
        frozen=T.freeze_joint_method(trial,arbitration,a)
        mid=copy(frame)
        change && (mid[point[2]+1,point[1]+1]=0x00)
        event=Dict("event_id"=>f,"before_ref"=>b,"action"=>a,"completion"=>"confirmed","frame_count"=>2,"sequence"=>2i+2,"response_blob"=>"answer")
        after=(;event,observation=T.PublicObservation("fixture","session",[mid,frame],"NOT_FINISHED",
            level,2,a,collect(menu),false))
        boundary=T.receipt_query_boundary(before.observation,after.observation)
        shifted=T.receipt_regions(after;previous=before,previous_regions=original)
        domain=T.frozen_click_domain(before.observation,view,b,a,nothing)
        trace=T.settle_click_binding(domain,before,after,boundary;before_regions=original,after_regions=shifted)
        result=T.settle_joint_method!(memory,frozen,event,trace,groups,index)
        if haskey(ENV,"TD_JOINT_METHOD_CASES") && i<14
            arb=isnothing(trial.offer) ? (;candidates=NamedTuple[]) :
                (;arbitration.candidates,arbitration.choice,arbitration.served,arbitration.ready,
                    arbitration.service_index,ranking_ready=arbitration.ready)
            decision=(;joint_role_method=frozen,task_arbitration=arb)
            check=(;joint_role_method=result,click_binding=trace)
            prior=(;frame=[[collect(line) for line in eachrow(frame)]],available_actions=menu,levels_completed=0)
            push!(cases,(;decision,check,event,prior,prior_action=before.observation.action,groups=copy(groups)))
        end
        return (;frozen,trace,result,trial,arbitration,event)
    end
    @test probe(0,(2,2),true;skip=true).result.status==:missing_origin
    @test probe(1,(0,0),false).result.status==:unread
    @test probe(2,(7,2),true;level=1).result.status==:unread
    @test isempty(memory)
    for i in 3:5
        @test probe(i,isodd(i) ? (2,2) : (7,2),isodd(i)).result.status==:needs_independent_repair
    end
    learned=probe(6,(7,2),false).result
    @test learned.status==:generated
    @test learned.generation.material.fields==[:pigment]
    @test length(learned.generation.material.repairs)==2
    @test learned.generation.material.deletion[1].left=="a3"
    @test memory[menu].release===nothing
    @test probe(7,(7,2),false;shared=groups["b3"]).result.status==:shared_ancestor
    memory=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
    @test probe(8,(2,2),true).result.status==:selected
    @test probe(9,(2,2),true).result.status==:needs_opposite_holdout
    certified=probe(10,(7,2),false)
    @test certified.frozen.compare==(original=nothing,order=nothing,reuse=nothing,generated=false)
    @test certified.result.status==:certified
    @test certified.result.new_solution && !certified.result.lost
    release=certified.result.release
    @test index.owners[release].reads==certified.result.reads
    @test certified.result.witness==("a9","a10")
    @test certified.result.reads==sort!(["$prefix$i" for i in (3,4,5,6,8,9,10) for prefix in ("a","b")])
    snapshot=deepcopy(memory)
    deps=deepcopy(index)
    paid=probe(11,(2,2),true)
    @test paid.result.status==:supported
    @test paid.frozen.influence.changed && paid.frozen.influence.primary
    @test paid.frozen.influence.without==T.click_action((7,2))
    @test paid.arbitration.choice.control===false
    @test paid.trace.phases[2].component==:held
    contracts=T.freeze_question_contracts(paid.arbitration,(action=paid.frozen.action,),paid.frozen.before,(),
        T.relation_task_record(paid.trial.offer))
    ticket=merge(paid.arbitration,(;contracts))
    state=T.ServiceRound()
    verdict=T.settle_service!(state,ticket,paid.event;observations=(click_trace=paid.trace,))
    @test only(verdict.questions).reason==:joint_role_supported && isempty(verdict.after)
    @test isempty(T.settle_service!(state,ticket,paid.event;observations=(click_trace=paid.trace,)).questions)
    dispatch=T.receipt_dispatch_inputs(Dict("joint_role_method"=>paid.frozen),
        T.content_hash("dispatch"),paid.frozen.before,nothing,paid.arbitration.choice)
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(dispatch)))).decision_record["joint_role_method"]==paid.frozen
    contract=merge(paid.arbitration.choice,(before_ref=paid.frozen.before,))
    @test T.joint_method_service(contract,paid.trace)==(:resolved,:joint_role_supported)
    @test T.joint_method_service(contract,nothing)==(:pending,:joint_role_unread)
    @test_throws ErrorException T.joint_method_service(merge(contract,(before_ref="bad",)),paid.trace)
    @test_throws ErrorException T.settle_joint_method!(memory,paid.frozen,paid.event,
        merge(paid.trace,(before="unrelated",)),groups,index)
    T.register_consumer!(index,"downstream",(kind=:experiment,);reads=[release])
    refuted=probe(12,(2,2),false;bigger=true)
    @test refuted.result.status==:refuted
    @test release in index.invalid && "downstream" in index.invalid
    @test refuted.result.generation.definition!=learned.generation.definition
    @test refuted.result.generation.material.generator.costs[3]==2
    @test "a10" in refuted.result.generation.material.sources
    @test refuted.result.generation.material.generator.failures[1].definition==learned.generation.definition
    @test T.joint_method_phase(memory[menu])==:selection
    @test probe(13,(2,2),true).trial.offer===nothing
    haskey(ENV,"TD_JOINT_METHOD_CASES") && write(ENV["TD_JOINT_METHOD_CASES"],T.JSON.json(cases))
    memory=snapshot
    index=deps
    T.invalidate_dependents!(index,["a4"])
    canceled=probe(14,(2,2),true)
    @test isnothing(canceled.trial.offer) && canceled.frozen.withdrawal.release==release
    @test memory[menu].program===nothing
    view=paid.trial.view
    for before in (public_input(15,zeros(UInt8,9,11);prior=Dict("id"=>7)),
                   public_input(16,zeros(UInt8,9,11);menu=(6,)))
        @test isnothing(T.joint_method_offer!(memory,T.RelationAgenda(),groups,index,before.observation,view,
            before.event["event_id"],NamedTuple[]))
    end
end

@testset "必要联合键、删除见证和最小失败原件" begin
    T=TddESCat
    sample(i,a,b)=let
        inputs=(;cells=a,pigment=b,point=(b,0))
        (;event="e$i",before="p$i",groups=("g$i","j$i"),inputs,answer=a!=b)
    end
    cases=[sample(1,0,0),sample(2,0,1),sample(3,1,0),sample(4,1,1)]
    method=T.synthesize_joint_method(cases)
    @test method.material.fields==[:cells,:pigment]
    @test length(method.material.deletion)==2
    @test all(r->T.joint_method_prediction(method,r.inputs)==r.answer,cases)
    @test isnothing(T.joint_method_prediction(method,sample(5,3,1).inputs))
    other=merge(sample(6,1,1),(answer=true,))
    @test T.synthesize_joint_method([cases;other]).status==:unseparated
end
