using Test,TddESCat,TOML

@testset "位置到作用的全频重建、按来源撤销和核宽留出" begin
    T=TddESCat
    config=TOML.parsefile(joinpath(@__DIR__,"../../config/v21_role_vectors.toml"))["functions"]
    scope=(;game="public",action=6,role="bound",level=0,history=(6,),window="last",effect="support_changed")
    space=T.RoleFunctionSpace((-4,-3),(5,4),config)
    @test space.period==(19,15)
    @test_throws ArgumentError T.RoleFunctionSpace((1,0),(0,0),config)
    @test_throws ArgumentError T.RoleFunction(space,merge(scope,(;action=2)))
    field=T.RoleFunction(space,scope)
    sample=T.PositionSample
    cases=[((-4,-3),true),((-1,-3),false),((-2,1),false),((0,2),true),((4,2),true),
           ((4,2),false),((4,2),nothing),((5,4),nothing),((-2,3),false),((3,-3),true)]
    for (i,(p,v)) in enumerate(cases)
        @test T.observe_position!(field,scope,"event$i",sample(p,v))
        @test !T.observe_position!(field,scope,"event$i",sample(p,v))
    end
    @test_throws ErrorException T.observe_position!(field,scope,"event1",sample((-4,-3),false))
    @test_throws ErrorException T.observe_position!(field,merge(scope,(;history=(1,))),"x",sample((0,0),false))
    @test_throws ArgumentError T.observe_position!(field,scope,"illegal",sample((6,-2),false))
    @test_throws ArgumentError T.exact_position(field,(-5,-2))
    @test_throws ArgumentError T.smooth_position(field,(0,0),(11,1))
    for x in -4:5,y in -3:4
        p=(x,y)
        actual=[v for (q,v) in cases if p==q && !isnothing(v)]
        out=T.exact_position(field,p)
        @test out.value==count(identity,actual) && out.support==length(actual)
        @test out.ratio==(isempty(actual) ? nothing : out.value/length(actual))
        for w in ((1,1),(1,4),(4,1),(2,2),(4,4),(8,8))
            a=T.direct_position(space,field.sources,p,w)
            b=T.smooth_position(field,p,w)
            @test isnothing(a)==isnothing(b)
            isnothing(a) && continue
            @test isapprox(a.total,b.total,atol=1e-10) && isapprox(a.support,b.support,atol=1e-10)
            @test abs(a.ratio-b.ratio)<a.error+b.error
        end
    end
    @test T.exact_position(field,(4,2)).ratio==0.5 && isnothing(T.exact_position(field,(5,4)).ratio)
    @test T.position_kernel(9,19,8)<T.position_kernel(1,19,8)
    training=T.train_position_kernels(space,field.sources)
    @test length(training.known)==8 && length(training.models)==3
    @test !("event7" in training.known || "event8" in training.known)
    points=[(x,y) for x in -4:5 for y in -3:4 if T.exact_position(field,(x,y)).support==0]
    fast=T.position_disagreement((p,w)->T.smooth_position(field,p,w),space,training,points)
    direct=T.position_disagreement((p,w)->T.direct_position(space,field.sources,p,w),space,training,points)
    @test all(m->m.choices==[(1,1)],training.models)
    @test isnothing(fast) && isnothing(direct)
    # This independent function separates along one axis only.
    other=T.RoleFunction(space,scope)
    layers=[((-4,-2),false),((-4,3),false),((-3,1),false),((1,0),true),
            ((2,4),true),((3,-1),true),((4,1),true),((0,4),nothing)]
    for (i,(p,v)) in enumerate(layers)
        T.observe_position!(other,scope,"layer$i",sample(p,v))
    end
    trained=T.train_position_kernels(space,other.sources)
    unseen=[(x,y) for x in -4:5 for y in -3:4 if T.exact_position(other,(x,y)).support==0]
    chosen=T.position_disagreement((p,w)->T.smooth_position(other,p,w),space,trained,unseen)
    reference=T.position_disagreement((p,w)->T.direct_position(space,other.sources,p,w),space,trained,unseen)
    @test !isnothing(chosen) && chosen.point==reference.point && chosen.permission==:proposal
    if !isnothing(chosen)
        @test isapprox(chosen.lower,reference.lower,atol=1e-11)
        @test isnothing(T.position_disagreement((p,w)->T.smooth_position(other,p,w),space,trained,[chosen.point,chosen.point]))
    end
    @test isnothing(T.position_disagreement((p,w)->nothing,space,trained,unseen))
    if haskey(ENV,"TDDE_POSITION_CASE")
        T.atomic_json(ENV["TDDE_POSITION_CASE"],(;scope,cases,training,points,fast,layers,trained,unseen,chosen,
            lower=space.lower,upper=space.upper,period=space.period))
    end
    for root in ("event5","event7","event8","event6")
        @test T.revoke_position!(field,root)
        @test !T.revoke_position!(field,root)
        replica=T.restore_positions(space,scope,field.sources)
        @test isapprox(replica.observed,field.observed,atol=1e-12)
        @test isapprox(replica.effects,field.effects,atol=1e-12)
        @test T.train_position_kernels(space,field.sources)==T.train_position_kernels(space,replica.sources)
    end
    @test isnothing(T.exact_position(field,(4,2)).ratio)
    @test T.observe_position!(field,scope,"event5",sample((4,2),true))
    @test T.exact_position(field,(4,2)).ratio==1
    @test isnothing(T.train_position_kernels(space,Dict("a"=>sample((2,1),true),"b"=>sample((2,1),false))))
end

@testset "不同点击作用分开绑定角色、历史和可读窗口，撤证重建后仍可复查" begin
    T=TddESCat
    cfg=TOML.parsefile(joinpath(@__DIR__,"../../config/v21_role_vectors.toml"))["functions"]
    function observation(x,y;code=6,visible=true,sibling=false,history="NOT_FINISHED")
        f=zeros(UInt8,8,10)
        visible && (f[4,5]=4)
        sibling && (f[5,6]=4)
        a=code==6 ? Dict("id"=>code,"x"=>x,"y"=>y) : Dict("id"=>code)
        T.PublicObservation("public","scene",[f],history,0,2,a,[1,6],false)
    end
    prior=observation(1,1)
    bank=T.PositionBank("public","original",cfg)
    role=only(filter(r->r.scope.pigment==4,T.position_roles(prior)))
    @test isempty(filter(r->r.scope.pigment==4,T.position_roles(observation(1,1;sibling=true))))
    @test isempty(T.position_reviews(bank,prior,"original"))
    @test_throws ErrorException T.position_reviews(bank,prior,"other")
    samples=[((-4,-2),false),((-4,3),false),((-3,1),false),((1,0),true),
             ((2,4),true),((3,-1),true),((4,1),true)]
    for (i,((x,y),changed)) in enumerate(samples)
        next=observation(4+x,3+y;visible=!changed)
        ref="result$i"
        T.update_positions!(bank,prior,(;event=Dict("event_id"=>ref,"before_ref"=>bank.before),observation=next))
        prior=next
        if changed
            next=observation(1,1)
            T.update_positions!(bank,prior,(;event=Dict("event_id"=>"other$i","before_ref"=>bank.before),observation=next))
            prior=next
        end
    end
    @test length(bank.records[role.scope])==length(samples)
    @test isnothing(T.position_review(bank,merge(role,(;scope=merge(role.scope,(;history=(1,))),))))
    a=T.position_review(bank,role)
    b=T.position_review(bank,role;method=:direct)
    @test isnothing(a.action) && isnothing(b.action) && a.legal==b.legal==73
    # The wider displacement grid admits a narrower kernel. It has a tied
    # maximizer until an additional independent observation distinguishes it.
    next=observation(3,4)
    T.update_positions!(bank,prior,(;event=Dict("event_id"=>"last","before_ref"=>bank.before),observation=next))
    prior=next
    a=T.position_review(bank,role)
    b=T.position_review(bank,role;method=:direct)
    @test a.action==b.action==Dict("id"=>6,"x"=>9,"y"=>0) && a.legal==b.legal==72
    @test a.evaluated==b.evaluated==72 && !a.collapsed
    counter=Ref(0)
    @test isnothing(T.position_disagreement((p,w)->nothing,bank.fields[role.scope].space,a.training,
        [(1,2),(2,3)];visits=counter))
    @test counter[]==1
    @test T.position_reviews(bank,prior,bank.before)==T.position_reviews(bank,prior,bank.before)
    field=bank.fields[role.scope]
    for m in a.training.models,width in m.choices
        grid=T.position_grid(field,role.origin,role.scope.size_xy,width)
        for x in 0:9,y in 0:7
            exact=T.direct_position(field.space,field.sources,(x-4,y-3),width)
            @test isapprox(exact.total,grid.effects[x+1,y+1],atol=1e-11)
            @test isapprox(exact.support,grid.observed[x+1,y+1],atol=1e-11)
        end
    end
    if !isnothing(a.action)
        agenda=T.RelationAgenda()
        decision=T.ranked_public_actions(T.OnlineKnowledge(),prior,[6],Dict{T.PublicActionKey,Int}(),24)
        context=T.relation_context(prior)
        base=T.relation_experiments(agenda,prior,decision,nothing,context)
        offers=T.relation_experiments(agenda,prior,decision,nothing,context;position_bank=bank,before_ref=bank.before)
        @test offers[1:length(base)]==base
        offer=only(filter(o->o.intent==:test_position_disagreement && o.obligation.scope==T.semantic_hash(role.scope),offers))
        @test offer.action==a.action && isempty(offer.tests) && offer.reads==a.reads
        arb=T.task_arbitration(first(decision.ranked),nothing,nothing,offers,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=true)
        @test any(q->q.reason=="test_position_disagreement" && q.action==a.action && !q.control,arb.candidates)
    end
    removed=T.withdraw_positions!(bank,"result1")
    @test !isempty(removed) && isempty(T.withdraw_positions!(bank,"result1"))
    @test all(r->!haskey(field.sources,r),removed)
    @test field.sources==bank.records[role.scope]
    restored=T.restore_positions(field.space,role.scope,bank.records[role.scope])
    @test restored.effects≈field.effects && restored.observed≈field.observed
end
