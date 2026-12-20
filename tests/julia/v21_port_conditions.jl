using Test,TddESCat
@testset "同命令异果按角色分别求最小条件，不向联合证明借用标签" begin
    T=TddESCat
    key=(1,-1,-1)
    cmd=Dict("id"=>1)
    function trial(id,a,b;at=5,outcomes=(a,b))
        before=zeros(UInt8,16,24)
        for (y,c,m) in ((3,4,a),(10,6,b))
            before[y:y+1,at:at+1].=c
            before[y:y+1,at+(m ? -1 : 2)].=7
        end
        after=copy(before)
        for (y,c,m) in ((3,4,outcomes[1]),(10,6,outcomes[2]))
            m || continue
            after[y:y+1,at:at+1].=0
            after[y:y+1,at+4:at+5].=c
        end
        return T.PublicTrial(T.MotionExample(id,"pre-"*id,1,before,after,[2]),cmd)
    end
    trials=[trial("both",true,true),trial("one",true,false),trial("two",false,true),trial("neither",false,false)]
    frame=first(trials).sample.before
    groups=T.public_components(frame)
    roles=[T.point_component(groups,p) for p in ((4,2),(4,9))]
    effects=[T.EffectModel(:translation,T.shape_template(shape),nothing,[4,0],T.MotionShape(),false) for shape in roles]
    rule=T.JointMechanism("pair",1,effects,[],"both",T.anchor.(roles),[(0,0),(0,7)],UInt8[0],nothing,nothing)
    fit(ts)=T.fit_joint_condition(rule,ts,(;allow_full_frame=false,context_radii=(),history_lengths=()))
    labels=[T.evaluate_joint_trial(rule,t) for t in trials]
    @test [v.verdict for v in labels]==[T.proven,T.disproven,T.disproven,T.disproven]
    @test labels[2].ports==[T.proven,T.disproven]
    @test labels[3].ports==[T.disproven,T.proven]
    # A fixed rule identity can be read against different member partitions.
    reread=trial("binding",true,true)
    split=T.trial_component_reader()
    split.parts[reread.sample.before]=T.color_components(zeros(UInt8,size(frame)))
    @test isnothing(T.evaluate_joint_trial(rule,reread;frame_components=split))
    @test T.evaluate_joint_trial(rule,reread).verdict==T.proven
    old=reread.cache_inputs[rule]
    push!(reread.sample.previous_actions,3)
    @test T.evaluate_joint_trial(rule,reread).verdict==T.proven && reread.cache_inputs[rule]!=old
    model=fit(trials)
    first_port=model.port_conditions[(key,1)]
    second_port=model.port_conditions[(key,2)]
    @test first_port.support==["both","one"] && first_port.refuted==["two","neither"]
    @test second_port.support==["both","two"] && second_port.refuted==["one","neither"]
    for p in (first_port,second_port)
        @test p.guard.complete && p.guard.feasible
        @test all(t->length(t)==1,T.guard_alternatives(p.guard.atoms))
    end
    function probe(m,t)
        f=t.sample.before
        gs=T.public_components(f)
        view=(;history=[2],transients=nothing,reads=_ -> ["both"])
        s=T.candidate_evaluation(m,f,gs,T.enclosure_pairs(gs),cmd,[2];relative_transfer=true)
        c=T.rejected_condition(m,s,cmd,f,view)
        @test isempty(T.port_forecasts(m,s,Dict("id"=>2),f,view))
        return (;s,c)
    end
    later=trial("later",true,false;at=13)
    result=probe(model,later)
    @test result.s.truth!=T.proven
    @test getproperty.(result.c.ports,:applicable)==["proven","disproven"]
    ids=["both","one","two","neither"]
    @test "later" ∉ result.c.reads && Set(result.c.reads)==Set([ids;"pre-".*ids])
    @test all(p->!isempty(p.origins),result.c.ports)
    @test all(p->all(o->o.consumer.slot==p.port && o.consumer.kind=="port" &&
        getproperty.(o.trials,:id)==ids && all(s->s.scope.command==key,o.sources),p.origins),result.c.ports)
    @test !isempty(model.condition.origins)
    @test any(o->!isempty(o.exceptions),model.condition.origins)
    @test all(o->o.consumer.kind=="joint",model.condition.origins)
    @test T.contrast_guard_reads(model.condition)==sort(result.c.reads)
    if haskey(ENV,"TDDE_ORIGIN_CASE")
        joint_atoms=[T.predicate_record(a) for g in model.condition.atoms for a in T.guard_leaves(g)]
        T.atomic_json(ENV["TDDE_ORIGIN_CASE"],(;result.c,joint_atoms,model.condition.origins,ids))
    end
    @test all(r->all(branch->issubset(branch.witnesses,r.support),r.branches),result.c.ports)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(model))))
    @test probe(restored,later).c==result.c
    @test restored.condition.origins==model.condition.origins
    bad=deepcopy(restored)
    empty!(first(bad.condition.origins).reads)
    @test_throws ArgumentError T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(bad))))
    partial=trial("joint-only",false,true)
    partial.assessments[rule]=T.JointTrialAssessment(T.disproven,labels[3].roles,nothing)
    mixed=fit([trials;partial])
    @test all(s->s.unknown==["joint-only"] && "joint-only" ∉ s.refuted,values(mixed.port_conditions))
    @test all(s->all(o->"joint-only" in o.missing,s.guard.origins),values(mixed.port_conditions))
    state=T.OnlineKnowledge()
    append!(state.trials,[trials;partial])
    T.add_condition_support!(state,"pair",model,"joint-only",
        (;allow_full_frame=false,context_radii=(),history_lengths=()),T.trial_component_reader())
    @test T.port_versions(state.observed_conditions["pair"])==T.port_versions(mixed)
    contrary=trial("contrary",true,false;outcomes=(false,false))
    revised=probe(fit([trials;contrary]),later)
    @test revised.c.ports[1].applicable=="unknown_truth"
    @test revised.c.ports[2].applicable=="disproven"
    @test revised.c.ports[1].version!=result.c.ports[1].version
    frag=first(result.s.fragments)
    @test T.port_verdicts([frag,frag,nothing],Dict(T.scope_key(frag)=>"supported"))==fill(T.unknown_truth,3)
    # Contradict the sole joint positive while leaving the second mover
    # predictable. Rebind both roles at a fresh position through the live
    # rejected-query path before reading any successor pixels.
    broken=fit([trials;trial("break-both",true,true;outcomes=(false,true))])
    @test !broken.condition.feasible
    target=trial("next",true,true;at=12,outcomes=(false,true))
    f=target.sample.before
    obs=T.PublicObservation("g","s",[f],"NOT_FINISHED",0,1,Dict("id"=>2),[1],false)
    batch=T.query_batch("prior",obs,T.relation_context(obs),false)
    agenda=T.RelationAgenda()
    agenda.by_action[T.primitive_profile(1)]=["p"]
    agenda.producers["p"]=T.RelationProducer(rule,["pair"],Int[],Int[])
    cv=(;models=Dict(T.relation_condition_key(rule)=>[broken]),history=[2],transients=nothing,reads=_ -> ["both"])
    decision=(;query_batch=batch,groups=T.public_components(f),condition_view=cv)
    b=T.query_binding!(agenda,obs,decision,(),cmd,[])
    @test b.reason=="unresolved_condition"
    bound=T.bind_effect_duties(b,nothing,b.history)
    @test length(bound.duties)==2 && length(bound.readers)==2
    row=(id="pair",)
    observations=[merge((;id),T.read_query_probe(batch.readers[id].probe,f,target.sample.after,
        decision.groups,T.public_components(target.sample.after),(history=:continuous,))) for id in bound.readers]
    answer=T.settle_effect_duties(row,bound,observations)
    @test getproperty.(answer.checks,:forecast)==[:abstained,:supported]
    @test answer.complete && all(j->isempty(j.known),answer.joint)
    if haskey(ENV,"TDDE_PORT_CASE")
        open(ENV["TDDE_PORT_CASE"],"w") do io
            T.JSON.json(io,(;row,bound,observations,answer,batch.context,batch.before,batch.readers,
                frame=[collect(r) for r in eachrow(f)]))
        end
    end
    knowledge=T.OnlineKnowledge()
    limits=(;allow_full_frame=false,context_radii=(),history_lengths=(),guard_work=1)
    step(frontier)=T.fit_joint_condition(rule,trials,limits;knowledge,frontier)
    initial=step(nothing)
    @test T.pending_port_search(initial)
    @test all(p->p.applicable=="unknown_truth",probe(initial,later).c.ports)
    push!(knowledge.active,T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(initial)))))
    frozen=T.frozen_knowledge_digest(knowledge)
    for _ in 1:100
        active=only(knowledge.active)
        T.pending_port_search(active) || break
        knowledge.active[1]=step(active.condition.frontier)
    end
    @test !T.pending_port_search(only(knowledge.active))
    @test frozen!=T.frozen_knowledge_digest(knowledge)
    @test T.port_versions(only(knowledge.active))==T.port_versions(model)
end
