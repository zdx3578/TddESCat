using Test,TddESCat
@testset "计量后继未定时只保留双端可复核的位移标签" begin
    T=TddESCat
    cmd=Dict("id"=>1)
    frame=zeros(UInt8,7,11)
    frame[2,2:6].=5
    frame[5,4]=3
    meter=T.MeterBinding(T.MeterFace(T.Window(1,1,5,1),0x05,0x00,"meter"),0x02,false,"scale")
    motion=T.EffectModel(:translation,T.ColorCell[(0,0,3)],nothing,[2,0],T.MotionShape(),false)
    quantity=T.EffectModel(:measurement,T.MotionShape(),nothing,Int[],T.MotionShape(),false,meter)
    rule=T.JointMechanism("meter-motion",1,[motion,quantity],String[],"source",
        [(3,4)],[(0,0)],UInt8[0],nothing,nothing)
    function trial(id,dx;near=dx==0,duplicate=false,wrong_event=false)
        before=copy(frame)
        before[5,near ? 5 : 3]=7
        after=copy(before)
        after[5,4]=0
        after[5,4+dx]=3
        duplicate && (after[7,8]=3)
        scene(x,prior,f)=(event=Dict("event_id"=>x,"before_ref"=>prior),
            observation=T.PublicObservation("g","s",[f],"NOT_FINISHED",0,1,cmd,[1,2],false))
        raw=T.observed_effects(scene("pre"*id,"earlier",before),scene(id,"pre"*id,after))
        output=T.PublicEffects(wrong_event ? "another" : id,raw.before_id,cmd,raw.frame_before,raw.frame_after,
            raw.effects,raw.residual,raw.alternatives,raw.public_delta,raw.complete,raw.candidate_roles,[meter],String[])
        return T.PublicTrial(T.MotionExample(id,"pre"*id,1,before,after,[1]),cmd,output)
    end
    good,bad=trial("yes",2),trial("no",0)
    fit(t)=T.evaluate_joint_trial(rule,t)
    @test fit(good).ports==[T.proven,T.unknown_truth]
    @test fit(bad).ports==[T.disproven,T.unknown_truth]
    @test all(t->fit(t).verdict==T.unknown_truth && isnothing(fit(t).meter_scope),[good,bad])
    @test isnothing(fit(trial("fork",2;duplicate=true)))
    @test isnothing(fit(trial("wrong",2;wrong_event=true)))
    parts=T.public_components(good.sample.before)
    fragments=T.evaluate_joint_rule(rule,good.sample.before,parts,T.enclosure_pairs(parts),cmd;meters=[meter]).fragments
    @test isnothing(T.measured_motion_ports(rule,good,fragments,parts,nothing;outside=true))
    other=T.public_components(bad.sample.before)
    bound=T.evaluate_joint_rule(rule,bad.sample.before,other,T.enclosure_pairs(other),cmd;meters=[meter])
    outside=T.measured_motion_ports(rule,bad,bound.fragments,other,nothing;outside=true)
    @test outside.verdict==T.unknown_truth && outside.ports==[T.disproven,T.unknown_truth]
    limits=(;context_radii=(),allow_full_frame=false,history_lengths=())
    model=T.fit_joint_condition(rule,[good,bad],limits)
    @test isempty(model.meter_scopes) && isempty(model.condition.support) && !model.condition.feasible
    key=T.action_key(cmd)
    moving=model.port_conditions[(key,1)]
    @test moving.support==["yes"] && moving.refuted==["no"] && moving.guard.feasible
    @test model.port_conditions[(key,2)].unknown==["yes","no"]
    @test !T.fit_joint_condition(rule,[good,bad,trial("contrary",0;near=false)],limits).port_conditions[(key,1)].guard.feasible
end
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
        computed=Ref(0)
        versions=IdDict()
        identify(model)=get!(versions,model) do
            computed[]+=1
            T.active_id(model)
        end
        shared=merge(view,(;version=identify))
        @test T.rejected_condition(m,s,cmd,f,shared)==c
        different=T.rejected_condition(m,s,Dict("id"=>2),f,merge(shared,(reads=_ -> ["other"],)))
        @test different==(;version=c.version,reads=["other"])
        @test computed[]==1
        empty!(versions)
        @test T.rejected_condition(m,s,cmd,f,shared)==c && computed[]==2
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
    # The directly observed failure belongs only to the whole relation.
    restored_trial=T.unpack_cognition(T.parse_json(T.JSON.json(
        T.pack_cognition((;rule,trials=[trials;partial])))))
    held=last(restored_trial.trials)
    @test only(keys(held.assessments))===restored_trial.rule
    @test all(t->isempty(t.assessments),restored_trial.trials[1:end-1])
    @test isempty(T.evaluate_joint_trial(restored_trial.rule,held).ports)
    refitted=T.fit_joint_condition(restored_trial.rule,restored_trial.trials,
        (;allow_full_frame=false,context_radii=(),history_lengths=()))
    @test T.port_versions(refitted)==T.port_versions(mixed)
    @test all(s->s.unknown==["joint-only"] && "joint-only" ∉ s.refuted,values(refitted.port_conditions))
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
