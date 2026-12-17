using Test, TddESCat

@testset "由缺失输出反向找纯能力，检查版本、缺项和替代途径" begin
    T=TddESCat
    catalog=T.compute_capabilities()
    never(args...)=error("Unrequested capability executed")
    T.register_capability!(catalog,:wrong,:source_independence,(:world,),never,never;effect=:dispatch)
    T.register_capability!(catalog,:unrelated,:other,(:world,),never,never)
    T.register_capability!(catalog,:loop,:origins,(:source_independence,),never,never)
    plan()=T.resolve_capability(catalog,:source_independence,(:event,:groups,:sources))
    binding=(;event="now",groups=Dict("earlier"=>"first","now"=>"next"),sources=["earlier"])
    p=plan()
    @test p.ready && isempty(p.missing)
    @test [c.name for c in p.steps]==[:read_confirmation_origins,:assess_source_independence]
    @test T.execute_capability(p,binding).status==:separate
    @test_throws ArgumentError T.execute_capability(p,(;binding...,unknown=true))
    @test :groups in T.resolve_capability(catalog,:source_independence,(:event,:sources)).missing
    T.withdraw_capability!(catalog,:read_confirmation_origins,1)
    @test !plan().ready
    @test_throws ErrorException T.execute_capability(p,binding)
    T.register_capability!(catalog,:read_confirmation_origins,:origins,(:groups,:event,:sources),
                           T.read_confirmation_origins,T.check_confirmation_origins;version=2)
    @test T.execute_capability(plan(),binding).status==:separate
    T.register_capability!(catalog,:bad,:untrusted,(:event,),identity,(v,e)->false)
    @test_throws ErrorException T.execute_capability(T.resolve_capability(catalog,:untrusted,(:event,)),(;event="x"))
end

@testset "按真实读集分组，未决、重叠和资格分别保留" begin
    T=TddESCat
    groups=Dict("first"=>"a","second"=>"a","now"=>"b","again"=>"b","absent"=>nothing)
    batch=T.receipt_sources(groups,"now")
    one=["first","reset"]
    for refs in (one,one,reverse(one),["second","reset"],["reset","again"],["first"],one)
        T.consume_source_declaration!(batch,refs)
    end
    @test T.outside_confirmation_sources(batch,"now",["first"])
    @test !T.outside_confirmation_sources(batch,"now",["again","reset","again"])
    @test !T.outside_confirmation_sources(batch,"now",["absent"])
    @test_throws ErrorException T.outside_confirmation_sources(batch,"first",["now"])
    r=T.source_independence_record(batch)
    @test r.requests==7 && r.executions==5 && r.consumers[:eligibility]==3
    @test r.runs==[(1,3),(2,1),(3,1),(4,1),(1,1)]
    @test r.proofs[1].source_groups==r.proofs[2].source_groups==["a"]
    @test r.proofs[1].reads!=r.proofs[2].reads
    @test r.proofs[3].status==:overlap && r.proofs[3].missing==["reset"] && r.proofs[3].overlap==["again"]
    @test r.service_ns>=r.execution_ns
    stages=r.stages
    @test stages.version==1
    @test stages.probe.requests==stages.recovery.requests==10
    @test stages.probe.identity_hits==2 && stages.probe.key_hits==3
    @test stages.construction.requests==r.construction_count==8
    @test stages.evaluation.requests==r.executions==5
    @test stages.evaluation.ns==r.execution_ns
    @test stages.recovery.declarations==7 && stages.recovery.eligibility==3
    @test stages.probe.ns+stages.construction.ns+stages.evaluation.ns+stages.recovery.ns==r.service_ns
    # A later correction, withdrawal or newly known group must never alter
    # an earlier committed read. New batches are rebuilt at a new cutoff.
    groups["first"]="b"
    groups["absent"]="a"
    @test T.outside_confirmation_sources(batch,"now",["first"])
    next=T.receipt_sources(groups,"now")
    @test !T.outside_confirmation_sources(next,"now",["first"])
    @test T.outside_confirmation_sources(next,"now",["absent"])
    delete!(groups,"absent")
    @test !T.outside_confirmation_sources(T.receipt_sources(groups,"now"),"now",["absent"])
    @test all(p->T.assess_source_independence(batch.origins,"now",p.reads)==
        Base.structdiff(p,(;reads=nothing)),r.proofs)
end

@testset "零机会与仅资格读取保持独立请求分母" begin
    T=TddESCat
    service=T.receipt_sources(Dict("before"=>"a","after"=>"b"),"after")
    empty_record=T.source_independence_record(service)
    @test all(s->s.ns==0 && s.requests==0, (empty_record.stages.probe,empty_record.stages.construction,
        empty_record.stages.evaluation,empty_record.stages.recovery))
    refs=["before"]
    @test T.outside_confirmation_sources(service,"after",refs)
    @test T.outside_confirmation_sources(service,"after",refs)
    record=T.source_independence_record(service)
    @test record.requests==0 && record.stages.recovery.eligibility==2
    @test record.stages.probe.identity_hits==0 && record.stages.probe.key_hits==1
    @test record.stages.construction.requests==2 && record.stages.evaluation.requests==1
end

@testset "独立后置核验拒绝漏报、借组和虚假的分离" begin
    T=TddESCat
    groups=Dict("now"=>"g","alias"=>"g","prior"=>"h","other"=>"h")
    reads=["alias","other","prior","reset"]
    origins=T.read_confirmation_origins(groups,"now",reads)
    proof=T.assess_source_independence(origins,"now",reads)
    valid(p)=T.check_independence_witness(p,origins,"now",reads)
    @test T.check_confirmation_origins(origins,groups,"now",reads)
    @test valid(proof)
    @test !T.check_confirmation_origins(merge(origins,Dict("prior"=>"g")),groups,"now",reads)
    @test !T.check_confirmation_origins(merge(origins,Dict("now"=>nothing)),groups,"now",reads)
    @test !valid(merge(proof,(;missing=String[])))
    @test !valid(merge(proof,(;overlap=String[],status=:unknown)))
    @test !valid(merge(proof,(;overlap=String[],missing=String[],status=:separate)))
    @test !valid(merge(proof,(;overlap=["alias","alias"])))
    @test !valid(merge(proof,(;source_groups=["g"])))
    @test !valid(merge(proof,(;source_groups=["g","h","z"])))
    @test !valid(merge(proof,(;source_groups=["h","g"])))
    @test !valid(merge(proof,(;source_groups=["g","h","h"])))
    for event in ("now","unassigned"), refs in (String[],["reset"],["prior"],[event],["prior",event])
        origins2=T.read_confirmation_origins(groups,event,refs)
        answer=T.assess_source_independence(origins2,event,refs)
        @test T.check_independence_witness(answer,origins2,event,refs)
        if !isempty(answer.missing)
            @test !T.check_independence_witness(merge(answer,(;missing=String[],status=:separate)),origins2,event,refs)
        end
    end
end

@testset "可从离散历史重建的单列只使用本身的输入，保留发现时全组合和双重身份" begin
    T=TddESCat
    model=T.EffectModel(:count,T.ColorCell[(0,0,0x03)],nothing,[1,2],T.ColorCell[],false,nothing,
        T.CountDomain(T.MeterBinding[],true))
    f=model.numeric
    input=(instance="port",meters=[(face=(source="prior",),calibrated_at="train1")])
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        T.observe_numeric!(f,"train1",0,0,T.numeric_state(0);guard_input=input)
        T.observe_numeric!(f,"train2",1,0,T.numeric_state(1);guard_input=input)
    end
    images=T.numeric_images(f,T.numeric_state(0),0;instance="port")
    matching=filter(x->x.expression.guard==(("value",0),) && x.expression.code=="0",images)
    @test length(matching)==1
    image=only(matching)
    before=copy(image.reads)
    scope=T.singleton_count_scope(model,(;visibility=model.visibility,instance="port"))
    @test Set(T.singleton_count_reads(scope,image.expression,image.reads))==Set(["train1","train2"])
    @test "prior" in before && before==image.reads
    @test T.singleton_count_reads(nothing,image.expression,before)===before
    for name in ("display/calibration","unrecognized/new-rule")
        expr=merge(image.expression,(guard=((name,0),),))
        @test T.singleton_count_reads(scope,expr,before)===before
    end
    @test isnothing(T.singleton_count_scope(model,(;visibility=model.visibility,instance="changed")))
    @test_throws ErrorException T.singleton_count_reads(scope,image.expression,[before;"unaccounted"])
end
