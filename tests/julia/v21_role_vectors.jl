using Test,TddESCat,TOML

@testset "单位复相位只改变候选核查次序，保留方向、重数和歧义" begin
    T=TddESCat
    cfg=TOML.parsefile(joinpath(@__DIR__,"../../config/v21_role_vectors.toml"))["symbols"]
    space=T.RoleVectorSpace(cfg)
    @test_throws ArgumentError T.RoleVectorSpace(merge(cfg,Dict("version"=>2)))
    @test_throws ArgumentError T.RoleVectorSpace(merge(cfg,Dict("dimensions"=>0)))
    original=[("left","member"),("right","support")]
    swapped=[("right","member"),("left","support")]
    repeated=[original;original]
    v=T.phase_structure(space,original)
    @test length(v)==cfg["dimensions"] && v≈T.phase_structure(T.RoleVectorSpace(cfg),original)
    @test all(z->abs(z)≈1,T.phase_word!(space,"role","left"))
    @test !(v≈T.phase_structure(space,swapped))
    @test T.phase_structure(space,repeated)≈2v
    @test isnothing(T.unbind_phase(space,zero(v),"left"))
    known=T.phase_structure(space,[("left","member")])
    @test T.phase_similarity(space,T.unbind_phase(space,known,"left"),"member")≈1
    choices=T.phase_proposals(space,original,[swapped,original,repeated])
    @test choices.order==[2,3,1] && choices.groups==[2,1] && choices.status==:ambiguous
    @test T.phase_proposals(space,original,[[("missing","x")],original]).status==:unknown
    @test T.phase_proposals(space,T.VectorBinding[],[original]).status==:unknown
    @test T.phase_ranking([1.,1.00000000001,0.9,2.],1e-10).order==[4,1,2,3]
    @test T.phase_ranking([NaN,0.],1e-10).order==[1,2]
    @test T.phase_ranking([0.,-0.1,-0.2],0.11).groups==[3]
    if haskey(ENV,"TDDE_V21_PHASE")
        T.atomic_json(ENV["TDDE_V21_PHASE"],(;original,swapped,choices,
            real=real.(v),imag=imag.(v),config=cfg))
    end
end

@testset "角色重绑进入正式关系构造器，撤证保留独立依据" begin
    T=TddESCat
    cfg=TOML.parsefile(joinpath(@__DIR__,"../../config/v21_role_vectors.toml"))["symbols"]
    index=T.RolePhaseIndex(cfg)
    function case(id,positive,neighbor)
        frame=zeros(UInt8,6,7)
        frame[3,3]=9
        frame[3,positive ? 2 : 4]=neighbor
        a=Dict("id"=>1)
        obs(action)=T.PublicObservation("scene","s",[frame],"NOT_FINISHED",0,1,action,[1,2],false)
        previous=obs(Dict("id"=>0))
        state=T.RebindingHistory("scene","before"*id)
        request=T.preaction_orders(state,previous,a,state.before)
        role=only(filter(r->r.site==(2,2),request.roles))
        rows=T.settle_role_orders!(state,request,previous,(;observation=obs(a),
            event=Dict("event_id"=>id,"before_ref"=>state.before)))
        paid=only(filter(r->r.role.site==(2,2),rows))
        ex=T.AssociationExample(T.MotionExample(id,paid.before,1,frame,frame,Int[]),
            T.MotionBinding(T.ColorCell[(2,2,9)],(2,2)),positive ? T.proven : T.disproven)
        return (;ex,request,paid,role)
    end
    yes=case("yes",true,3)
    no=case("no",false,2)
    mirrored=case("mirrored",false,3)
    # This separate query is frozen after the confirmed positives and negatives.
    prior=case("pending",true,3)
    state=T.RebindingHistory("scene","pending")
    f=prior.ex.sample.before
    obs=T.PublicObservation("scene","s",[f],"NOT_FINISHED",0,1,Dict("id"=>1),[1,2],false)
    state.prefix=yes.paid.root
    query=T.preaction_orders(state,obs,Dict("id"=>1),"pending")
    focus=only(filter(r->r.site==(2,2),query.roles))
    @test_throws ErrorException T.guard_role_proposal(index,yes.request,yes.role,[yes.paid])
    @test_throws ErrorException T.guard_role_proposal(index,query,focus,[merge(no.paid,(;game="other"))])
    # Swapping contact direction alone is invisible to the current
    # pigment/count language. Neither proposal order may certify it.
    counter=[mirrored.ex,yes.ex]
    mirror_plan=T.guard_role_proposal(index,query,focus,[mirrored.paid,yes.paid])
    @test mirror_plan.order==[2,1]
    @test isnothing(T.construct_relation(counter;local_sources=counter))
    @test isnothing(T.construct_relation(counter;local_sources=counter,role_proposal=mirror_plan))
    reversible=T.construct_relation(counter;local_sources=counter,directional=true)
    ordered=T.construct_relation(counter;local_sources=counter,directional=true,role_proposal=mirror_plan)
    @test Set(reversible.candidates)==Set(ordered.candidates)
    @test Set(c["entry_direction"] for c in reversible.certificate["candidates"])==Set(["left","right"])
    for model in (reversible,ordered),x in counter
        cache=T.GuardQueryFrame(x.sample.before_id,x.sample.before)
        for _ in 1:2
            @test T.evaluate_relation_predicate(model,x.sample.before,x.binding,cache)==x.verdict
        end
    end
    border=copy(f)
    border[3,:].=0
    border[3,1]=9
    bound=T.MotionBinding(T.ColorCell[(0,2,9)],(0,2))
    incoming=T.relation_predictions(reversible,border,bound,"border")
    for (ref,record) in zip(reversible.candidates,reversible.certificate["candidates"])
        @test incoming[ref].verdict==(record["entry_direction"]=="left" ? T.unknown_truth : T.proven)
    end
    haskey(ENV,"TDDE_ENTRY_CASE") && T.atomic_json(ENV["TDDE_ENTRY_CASE"],(;
        signature=reversible.signature,certificate=reversible.certificate,certificate_sha256=reversible.certificate_sha))
    rows=[no.paid,yes.paid,no.paid]
    p=T.guard_role_proposal(index,query,focus,rows)
    @test p.order==[2,1,3] && p.groups==[1,2]
    xs=[no.ex,yes.ex,no.ex]
    @test T.apply_role_proposal(xs,p)==xs[p.order]
    @test_throws ErrorException T.apply_role_proposal(xs,merge(p,(;order=[1,1,2])))
    @test_throws ErrorException T.apply_role_proposal(xs,merge(p,(;order=reverse(p.order))))
    @test_throws ErrorException T.apply_role_proposal(xs,merge(p,(;groups=Int[])))
    @test_throws ErrorException T.apply_role_proposal(reverse(xs[1:2]),T.guard_role_proposal(index,query,focus,rows[1:2]))
    base=T.construct_relation(xs;local_sources=xs)
    alternative=T.construct_relation(xs;local_sources=xs,role_proposal=p)
    @test alternative.certificate["recalled_events"]==["yes","no"]
    @test T.construct_relation(xs;local_sources=xs,directional=true).certificate_sha==base.certificate_sha
    for model in (base,alternative),x in (yes.ex,no.ex)
        @test T.evaluate_relation_predicate(model,x.sample.before,x.binding,x.sample.before_id)==x.verdict
    end
    extra=merge(yes.paid,(;event="second-copy"))
    address=T.index_phase_role!(index,extra)
    @test isempty(T.withdraw_phase_roles!(index,"scene","yes"))
    @test address in keys(index.entries)
    @test_throws ErrorException T.apply_role_proposal(xs,p)
    @test T.withdraw_phase_roles!(index,"scene","second-copy")==Set([address])
    @test_throws ArgumentError T.propose_phase_roles(index,query.roles[1],[address])
    @test T.index_phase_role!(index,yes.paid)==address
    restored=T.guard_role_proposal(index,query,focus,rows)
    @test restored.witnesses==p.witnesses && restored.order==p.order && restored.scores==p.scores
    @test_throws ErrorException T.apply_role_proposal(xs,p)
    @test T.apply_role_proposal(xs,restored)==xs[p.order]
end

@testset "同域移位且缺原位证据，向量只重排精确成员" begin
    T=TddESCat
    function source(id,x,neighbor;left=true,shade=9,positive=left,action=1,history=Int[],click=nothing)
        frame=zeros(UInt8,6,7)
        frame[3,x+1]=shade
        frame[3,x+(left ? 0 : 2)]=neighbor
        ex=T.MotionExample(id,"before"*id,action,frame,copy(frame),history,nothing,click)
        binding=T.MotionBinding(T.ColorCell[(x,2,shade)],(x,2))
        return T.AssociationExample(ex,binding,positive ? T.proven : T.disproven)
    end
    a,b,c=source("a",2,2;left=false),source("b",2,3),source("c",3,3)
    scope=("scene",0,size(c.sample.before))
    xs=[a,b,c]
    baseline=T.construct_relation(xs;local_sources=xs)
    @test isnothing(T.phase_guard_recall(scope,xs,c))
    Base.ScopedValues.with(T.GUARD_PHASE_RECOVERY=>true) do
        p=T.phase_guard_recall(scope,xs,c)
        @test p.positions==[1,2] && p.query==3 && p.proposal.order==[2,1]
        @test T.apply_role_proposal(xs,p)==[b,a,c]
        @test xs==[a,b,c]
        model=T.construct_relation(xs;local_sources=xs,role_proposal=p)
        @test Set(model.candidates)==Set(baseline.candidates)
        log=model.certificate["role_recall"]
        @test log["prior_events"]==["a","b","c"] && log["control"]===false
        @test model.certificate["recalled_events"]==["b","a","c"]
        @test log["first_valid"]==first(model.candidates)
        for m in (model,baseline), e in xs
            @test T.evaluate_relation_predicate(m,e.sample.before,e.binding,e.sample.before_id)==e.verdict
        end
        @test isnothing(T.phase_guard_recall(scope,[a,c],c))
        @test isnothing(T.phase_guard_recall(scope,[a,b,c,source("other",3,2)],c))
        @test isnothing(T.phase_guard_recall(("scene",0,(100,100)),xs,c))
        @test isnothing(T.phase_guard_recall(scope,[b,a,c],c))
        @test_throws ErrorException T.apply_role_proposal([a,c],p)
        @test_throws ErrorException T.apply_role_proposal([a,b,source("c",4,3)],p)
        @test_throws ErrorException T.apply_role_proposal([a,source("b",2,3;history=[2]),c],p)
        @test_throws ErrorException T.apply_role_proposal(xs,merge(p,(;positions=[1,1])))
        # Same public scene and same phase but a different precise member.
        wrong=T.AssociationExample(b.sample,T.MotionBinding(T.ColorCell[(2,2,8)],(2,2)),T.proven)
        @test_throws ErrorException T.apply_role_proposal([a,wrong,c],p)
        @test isnothing(T.phase_guard_recall(scope,[a,wrong,c],c))
        extra=source("d",1,4;action=2)
        others=[a,extra,c,b]
        held=T.phase_guard_recall(scope,others,c)
        @test T.apply_role_proposal(others,held)==[b,extra,c,a]
        @test isnothing(T.phase_guard_recall(scope,[a,extra,c],c))
        # Keep all public IDs in place. A formerly skipped occurrence can
        # restore the exact binding, or a corrected verdict can end the split.
        for revised in ([a,source("d",3,2),c,b],
                        [source("a",2,2;left=false,positive=true),extra,c,b])
            @test isnothing(T.phase_guard_recall(scope,revised,c))
            @test_throws ErrorException T.apply_role_proposal(revised,held)
        end
        Base.ScopedValues.with(T.GUARD_PHASE_RECOVERY=>false) do
            @test_throws ErrorException T.apply_role_proposal(others,held)
        end
        @test T.apply_role_proposal(others,held)==[b,extra,c,a]
        # No after-frame or verdict inferred by the similarity function.
        fill!(c.sample.after,8)
        @test T.phase_guard_recall(scope,xs,c).proposal.scores==p.proposal.scores
        @test T.apply_role_proposal(xs,p)==[b,a,c]
        click=source("point",3,3;action=6,click=(0,0))
        @test isnothing(T.phase_guard_occurrence(scope,click))
        point=source("point",3,3;action=6,click=(3,2))
        @test T.phase_guard_occurrence(scope,point).role.point==(0,0)
        if !isempty(ARGS)
            frames=Dict(e.sample.before_id=>[collect(row) for row in eachrow(e.sample.before)] for e in xs)
            T.atomic_json(only(ARGS),(;frames,pair=[(;certificate=m.certificate,
                certificate_sha256=m.certificate_sha) for m in (baseline,model)]))
        end
    end
end

@testset "普通守卫拟合只在启用认知的当前会话读取重排" begin
    T=TddESCat
    function bound_trial(id,x,left)
        before=zeros(UInt8,8,9)
        before[3,x+1]=9
        before[3,x+(left ? 0 : 2)]=left ? 3 : 2
        after=copy(before)
        if left
            after[3,x+1]=0
            after[5,x+1]=9
        end
        T.PublicTrial(T.MotionExample(id,"before"*id,1,before,after,Int[]),Dict("id"=>1))
    end
    scope=("scene",0,(8,9))
    trials=[bound_trial("a",2,false),bound_trial("b",2,true),bound_trial("c",3,true)]
    sample=trials[2].sample
    support=T.point_component(T.public_components(sample.before),(2,2))
    effect=T.EffectModel(:translation,T.shape_template(support),nothing,[0,2],T.MotionShape(),false)
    rule=T.JointMechanism("guard",1,[effect],[],sample.event_id,[T.anchor(support)],[(0,0)],UInt8[0],nothing,nothing)
    limits=(;context_radii=(1,2),allow_full_frame=false,history_lengths=(1,),relation_guards=true,association=false)
    function inspect_fit(contract,frozen)
        T.with_session_learning(contract,frozen) do
            result=T.fit_joint_condition(rule,trials,limits;association_scope=scope)
            only([p for part in result.condition.atoms for atom in T.guard_leaves(part)
                for p in (T.inner_predicate(atom),) if p isa T.RelationPredicate])
        end
    end
    contract=Dict("common_action_version"=>T.COMMON_ACTION_VERSION)
    baseline=inspect_fit(Dict{String,Int}(),false)
    active=inspect_fit(contract,false)
    held=inspect_fit(contract,true)
    @test !haskey(baseline.certificate,"role_recall") && !haskey(held.certificate,"role_recall")
    @test active.certificate["role_recall"]["order"]==[2,1]
    @test Set(active.candidates)==Set(baseline.candidates)==Set(held.candidates)
    @test !T.GUARD_PHASE_RECOVERY[]
end
