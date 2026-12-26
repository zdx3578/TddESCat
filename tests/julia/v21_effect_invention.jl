using Test, TddESCat

@testset "前件、分组覆盖和需要保留的子答案" begin
    T=TddESCat
    d=T.derive_effect_decompositions()
    @test length(d.alternatives)==3 && d.ready
    @test !T.derive_effect_decompositions(inputs=(:old,)).ready
    T.withdraw_capability!(d.plan.catalog,:project_1,1)
    @test [a.key for a in T.derive_effect_decompositions(catalog=d.plan.catalog).alternatives]==[0,2]
    no_root=T.ComputeCapabilities()
    T.register_capability!(no_root,:project_0,:fibres,(:fibres,),identity,isequal)
    @test !T.derive_effect_decompositions(catalog=no_root).ready
    f=UInt8[0 3 2; 1 2 0; 1 1 0; 1 2 3]
    ps=getproperty.(d.ports,:p)
    for value in 0:4
        whole=T.reference_effect_columns(f,value,ps)
        split=T.compiled_effect_columns(f,value,ps;chunk=3)
        @test whole.columns==split.columns && whole.points==split.points
    end
    @test !T.verify_effect_fibres(Dict(0=>[1,1]),[(1,0),(0,1)],0)
    layer=T.effect_layer(1:5,"fixed")
    @test T.map_effect_layer(length,layer)==(bindings="fixed",span=1:5,children=(3,2))
    @test_throws ArgumentError T.effect_layer(2:1,nothing)
    @test_throws ArgumentError T.effect_layer(1:2,nothing;cut="cycle")
    sample=[(blocks=[[9],[9]],answer=1),(blocks=[[8],[9]],answer=2)]
    induction=T.synthesize_effect_fold(sample)
    learned=only(induction.answers)
    @test learned.merge=="union" && learned.view=="length"
    @test T.interpret_effect_fold(learned,[4,5,5,8])==3
    @test any(row->row.p.merge=="add",induction.rejected)
    @test T.synthesize_effect_fold([(blocks=[[missing]],answer=1)]).status==:incomplete
    @test T.synthesize_effect_fold([sample;(blocks=[[9],[9]],answer=2)]).status==:missing_expression
    ordered=T.synthesize_effect_fold([(blocks=[[2],[3]],answer=3),(blocks=[[3],[2]],answer=2)])
    @test only(ordered.answers).merge=="append"
    @test T.interpret_effect_fold(only(ordered.answers),[7,6,1])==1
end

@testset "后续独立实收允许观察、撤证和反驳各自关闭旧路径" begin
    T=TddESCat
    knowledge=(;dependencies=T.DependencyIndex(),constructions=T.RelationConstructionBank(),trials=NamedTuple[])
    origins=Dict{String,String}()
    function step(n,id,count;state="NOT_FINISHED")
        a=Dict("id"=>id)
        frame=zeros(UInt8,3,15)
        frame[2,2:2:2*count].=1
        event=Dict("event_id"=>"r$n","before_ref"=>"r$(n-1)","sequence"=>n,"action"=>a,
            "completion"=>"confirmed","response_blob"=>"s$n")
        observation=T.PublicObservation("test","same",[frame],state,0,2,a,[1,2,6,7],false)
        return (;event,observation)
    end
    function issue(a,b)
        frame=last(a.observation.frames)
        ranked=[(action=Dict("id"=>i),) for i in 1:2]
        menu=T.effect_menu(knowledge,a,ranked;verify=true)
        action=b.event["action"]
        decision=T.bind_effect_menu(menu.menu,action)
        p=T.receipt_pattern(a,b)
        sample=(;event_id=p.event,before_id=p.before,before=frame,action=action["id"])
        push!(knowledge.trials,(;sample,action,effects=(pattern=p,)))
        origins[p.event]=p.event
        result=T.settle_invented_response!(knowledge,decision,a,b,p,origins)
        return (;result,menu,decision)
    end
    first=step(1,0,7)
    a,b,c,d,e,f,g=step(2,1,6),step(3,2,6),step(4,1,5),step(5,2,5),step(6,1,4),step(7,2,4),step(8,1,3)
    for (x,y) in ((first,a),(a,b),(b,c),(c,d))
        @test isempty(issue(x,y).menu.offers)
    end
    test=issue(d,e)
    @test isempty(test.menu.offers) && only(test.result.generation.decisions).status=="admitted"
    live=only(values(knowledge.constructions.effect_images))
    @test !isempty(live.image.program.paths)
    recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge.constructions))))
    @test recovered.effect_images==knowledge.constructions.effect_images
    @test T.check_effect_image(only(values(recovered.effect_images)).image,T.derive_effect_decompositions())
    @test_throws ErrorException T.check_effect_image(merge(live.image,(;definition="changed")),T.derive_effect_decompositions())
    @test hasproperty(T.construction_release(knowledge.constructions),:effects)
    @test !isempty(issue(e,f).menu.offers)
    @test isempty(T.effect_menu(knowledge,f,[(;action=g.event["action"])];frozen=true).menu.calls)
    for state in ("GAME_OVER","WIN")
        terminal=step(8,1,3;state)
        p=T.receipt_pattern(f,terminal)
        @test p.boundary==:continuous
        k=deepcopy(knowledge)
        menu=T.effect_menu(k,f,[(action=Dict("id"=>i),) for i in 1:2];verify=true)
        decision=T.bind_effect_menu(menu.menu,terminal.event["action"])
        settled=T.settle_invented_response!(k,decision,f,terminal,p,copy(origins))
        @test only(settled.judgment.verdicts).score.correct==1
        @test only(settled.generation.decisions)==(;live.image.definition,status="boundary")
        @test isempty(settled.generation.paths) && isempty(settled.generation.accepted)
        @test isempty(k.constructions.effect_seeds) && isempty(k.constructions.effect_images)
        before=last(f.observation.frames)
        sample=(;event_id=p.event,before_id=p.before,before,action=1)
        trial=(;sample,action=terminal.event["action"],effects=(;pattern=p))
        @test !T.adjacent_trial_continuous(trial)
        bound=(;scope=(;before=p.event,command=(1,-1,-1),extent=size(before)))
        @test isempty(T.effect_training_prefix([trial],bound).rows)
    end
    missing=T.receipt_pattern(f,g)
    empty!(missing.windows)
    @test !T.eligible_history(missing,1,size(last(g.observation.frames)))
    next=issue(f,g)
    @test only(next.result.generation.decisions).status=="used"
    @test only(next.result.judgment.verdicts).score.correct==1
    @test_throws ErrorException T.bind_effect_menu(next.menu.menu,Dict("id"=>2);primary=true,served=true)
    offered=only(next.menu.offers)
    item=(;action=offered.action,reason="uncovered",forecasts=NamedTuple[])
    arb=T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,effect_offers=next.menu.offers,compatible_service_votes=true)
    contracts=T.freeze_question_contracts(arb,item,"r7",NamedTuple[],nothing)
    c=only(filter(q->hasproperty(q,:effect_probe),contracts))
    @test T.question_result(c,Dict(),(;invention=next.result);event="r8")==(:resolved,:phase_relation_observed)
    @test_throws ErrorException T.question_result(c,Dict(),(;invention=next.result);event="r9")
    @test all(!p.control for p in arb.candidates if hasproperty(p,:effect_probe))
    ticket=Dict("effect_invention"=>next.decision)
    T.check_effect_permissions(knowledge.dependencies,ticket,offered.action,"r7")
    copyindex=deepcopy(knowledge.dependencies)
    T.revalidate_consumers!(copyindex;withdrawn=("unrelated",))
    @test T.effect_method_current(copyindex,live)
    T.revalidate_consumers!(copyindex;withdrawn=("r2",))
    @test !T.effect_method_current(copyindex,live) && live.admission.id in copyindex.invalid
    @test_throws ErrorException T.check_effect_permissions(copyindex,ticket,offered.action,"r7")
    refuted=issue(g,step(9,1,3))
    @test only(refuted.result.parts).status=="refuted"
    @test live.image.definition in knowledge.dependencies.invalid
end
