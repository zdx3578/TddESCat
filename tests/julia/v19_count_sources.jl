using Test, TddESCat

@testset "普通计数只登记自身公式及共同条件，规划保留竞争输入" begin
    T=TddESCat
    frame=zeros(UInt8,8,8)
    action=Dict("id"=>1)
    template=T.ColorCell[(0,0,0x03)]
    images=NamedTuple[(;expression=(code=string(i),ports=(),guard=i==4 ? (("display/test",2),) : ()),
        value=2,applicable=T.proven,reads=i==1 ? ["initial","sample"] : ["sample"],definitions=["d"]) for i in 1:6]
    function generate(;direct=true,outer=false,visible=true,extra=false,order=images,projection=true,feedback=Dict(),
                      terms=T.MotionPredicate[T.RecentAction(2)],local_reads=Dict())
        effect=T.EffectModel(:count,template,nothing,[1,2],T.ColorCell[],false,nothing,
            T.CountDomain(T.MeterBinding[],visible))
        rule=T.JointMechanism("count",1,[effect],["lib"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
        guard=T.GuardSearch(terms,outer ? ["initial"] : ["guard"],["excluded"],String[],true,true,1)
        merge!(guard.local_support,local_reads)
        active=T.ActiveMechanism(rule,guard,String[],String[])
        portfolio=extra ? ["initial","sample","external"] : ["initial","sample"]
        part=(;family=:count,basis=1,instance="visible",token_support=template,expected=2,
            images=order,reads=portfolio,numeric_state=T.numeric_state(1))
        selected=(;fragments=[part],reason="published_joint_effects")
        bases=direct ? NamedTuple[] : nothing
        retired=NamedTuple[]
        claims=T.frozen_effect_queries(active,selected,frame,[2],"scene",feedback;source="old",action,retired,
            transients=nothing,version="v",digest="meaning",project_declarations=projection,count_bases=bases)
        return (;claims,retired,bases,part)
    end
    # A joint emission must agree with separately generated ordered
    # predicates even if the last predicate changes its evidence.
    branches=[T.MotionPredicate[],T.MotionPredicate[T.RecentAction(2)],T.MotionPredicate[T.RecentAction(3)]]
    competing=T.pack_guards(copy(branches))
    for local_reads in (Dict(),Dict(T.guard_identity(last(branches))=>["branch-only"])),project in (false,true)
        trace=T.ExecutionTrace("","offline",ReentrantLock(),"","",0,0,Dict(),Dict())
        together=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            generate(;terms=competing,local_reads,projection=project)
        end
        alone=[generate(;terms=branch,local_reads,projection=project) for branch in branches]
        @test collect(together.claims)==reduce(vcat,(collect(x.claims) for x in alone))
        @test together.bases==reduce(vcat,(x.bases for x in alone))
        @test trace.counters["count_read_column_lookups"]==(isempty(local_reads) ? 6 : 12)
        @test trace.counters["count_read_column_reuses"]==(isempty(local_reads) ? 12 : 6)
        @test trace.counters["count_read_unions"]==(isempty(local_reads) ? 2 : 4)
        @test trace.counters["count_read_union_reuses"]==(isempty(local_reads) ? 4 : 2)
        @test together.claims[1].reads!==together.claims[13].reads
        @test together.claims[1].reads===together.claims[2].reads
        target=together.claims[15]
        retired=generate(;terms=competing,local_reads,projection=project,
            feedback=Dict((target.definition,target.qualification)=>(status=:refuted,event="撤证")))
        @test only(retired.retired).query==target
        @test collect(retired.claims)==[q for q in together.claims if q.query_ref!=target.query_ref]
    end
    split=generate()
    old=generate(direct=false)
    @test length(split.claims)==12
    @test collect(split.claims)==generate(projection=false).claims
    @test Set(only(split.bases).reads)==Set(["training","guard","excluded"])
    @test all(q->"initial" in q.reads,old.claims)
    @test all(q->("initial" in q.reads)==(q.expression.code in ("1","4")),split.claims)
    @test all(q->issubset(["training","guard","excluded","sample"],q.reads),split.claims)
    @test [q.query_ref for q in split.claims]==[q.query_ref for q in old.claims]
    @test Set(q.query_ref=>q.reads for q in generate(order=reverse(images)).claims)==
        Set(q.query_ref=>q.reads for q in split.claims)
    @test all(q->"initial" in q.reads,generate(outer=true).claims)
    @test isempty(generate(visible=false).bases)
    @test all(q->"external" in q.reads,generate(extra=true).claims)
    @test isempty(generate(extra=true).bases)
    @test split.part.reads==["initial","sample"]
    q=split.claims[5]
    checked=generate(feedback=Dict((q.definition,q.qualification)=>(status=:refuted,event="lost")))
    @test only(checked.retired).query==q
    @test length(checked.claims)==11
    frozen=T.projected_receipt_claims(split.claims,IdDict{Any,String}())
    @test [q.reads for q in frozen]==[q.reads for q in split.claims]
    T.add_history_reads!(split.claims,["history","initial"])
    @test all(q->"initial" in q.reads && "history" in q.reads,split.claims)
end
