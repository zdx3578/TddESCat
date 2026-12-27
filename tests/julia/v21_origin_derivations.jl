using Test, TddESCat

@testset "反向切片保留替代生产者，钉住后仍须无环可达" begin
    T=TddESCat
    book=T.ComputeCapabilities()
    add(n,o,args;effect=:pure)=T.register_capability!(book,n,o,args,identity,isequal;effect)
    add(:base,:a,(:x,))
    add(:goal,:b,(:a,))
    add(:via_b,:a,(:b,))
    add(:slow,:a,(:c,))
    add(:via_x,:c,(:x,))
    add(:blocked,:a,(:missing,))
    add(:act,:a,(:other,);effect=:dispatch)
    add(:unused,:far,(:unrelated,))
    plan=T.resolve_capability(book,:b,(:x,))
    info=Dict(c.name=>c for c in T.capability_derivations(plan))
    @test [c.name for c in plan.steps]==[:base,:goal]
    @test :unused ∉ keys(info)
    @test info[:act].status==:effectful && info[:blocked].missing==(:missing,)
    @test info[:slow].status==info[:via_b].status==:inputs_ready
    @test isnothing(T.rebind_capability(plan,:a,:via_b,1))
    @test isnothing(T.rebind_capability(plan,:a,:blocked,1))
    @test isnothing(T.rebind_capability(plan,:far,:unused,1))
    alternative=T.rebind_capability(plan,:a,:slow,1)
    @test T.execute_capability(alternative,(;x=42))==42
    @test [c.name for c in alternative.steps]==[:via_x,:slow,:goal]
    T.withdraw_capability!(book,:base,1)
    @test_throws ErrorException T.execute_capability(plan,(;x=3))
    next=T.resolve_capability(book,:b,(:x,))
    @test [c.name for c in next.steps]==[c.name for c in alternative.steps]
    @test first(filter(c->c.name==:base,T.capability_derivations(next))).status==:withdrawn
    @test T.execute_capability(next,(;x=3))==3
end

@testset "在同一实收内按位置核验缓存复用，保持独立、同源和未知见证" begin
    T=TddESCat
    groups=Dict("now"=>"n","a"=>"p","b"=>"p","c"=>"n","wait"=>nothing)
    event="now"
    s=T.receipt_sources(groups,event;routing=true)
    no_request=T.source_independence_record(s).derivations
    @test isnothing(no_request.base) && isnothing(no_request.reuse) && isempty(no_request.calls)
    groups["a"]="n" # the receipt owns the frozen snapshot
    for refs in (["a","b"],["a","b"],["b","c","wait"],["a","now","wait","z"],["z"],String[])
        T.consume_source_declaration!(s,refs)
    end
    @test T.outside_confirmation_sources(s,event,["b"])
    @test !T.outside_confirmation_sources(s,event,["c"])
    record=T.source_independence_record(s)
    calls=record.derivations.calls
    @test length(calls)==record.executions==7
    @test first(calls).comparison.status===:no_earlier_read
    @test calls[2].prefix==[1,1,0,0]
    @test calls[2].active.frozen.raw==2
    @test calls[3].active.by_slot==[1,1,2,0] && calls[3].active.checked==[1,2,1,3,4]
    @test calls[4].active.frozen.raw==0 && record.proofs[4].missing==["z"]
    @test record.proofs[1].status===:separate
    @test record.proofs[2].overlap==["c"] && record.proofs[2].missing==["wait"]
    @test record.proofs[3].overlap==["now"] && record.proofs[3].missing==["wait","z"]
    @test record.proofs[4].status===:unknown
    @test all(c->c.comparison.status===:same_witness && c.comparison.removed.frozen.raw==length(c.prefix) &&
        c.comparison.passive.frozen.reason===:observe_only && c.active.frozen.raw<length(c.prefix),calls[2:end])
    @test count(x->x.status===:unmet,record.derivations.base.frontier)==1
    @test count(x->x.status===:excluded,record.derivations.reuse.frontier)==1
    second=T.receipt_sources(groups,event;routing=true)
    T.consume_source_declaration!(second,["a"])
    @test second.proofs[1].status===:overlap && second.routing.calls[1].active.frozen.path===:base
    @test isnothing(T.source_independence_record(second).derivations.reuse)
    second.routing.retained["a"]=(1,"forged")
    @test_throws ErrorException T.consume_source_declaration!(second,["a","b"])
    haskey(ENV,"TDDE_ORIGIN_AUDIT") && T.atomic_json(ENV["TDDE_ORIGIN_AUDIT"],record)
end

@testset "缓存命中仍受当初实际用到的生产者约束" for route in 0:3
    T=TddESCat
    groups=Dict("here"=>"1","a"=>"2","b"=>"3")
    book=T.compute_capabilities(;retained=true)
    pricing=route<2 ? nothing : T.origin_context(T.origin_price_history(),"1";version=route)
    s=T.receipt_sources(groups,"here";catalog=book,routing=route>0,pricing)
    a=["a"]
    b=["b"]
    T.consume_source_declaration!(s,a)
    T.consume_source_declaration!(s,b)
    @test T.outside_confirmation_sources(s,"here",b)
    T.withdraw_capability!(book,:reuse_verified_origins,1)
    @test T.outside_confirmation_sources(s,"here",a)
    if route>0
        @test_throws "withdrawn" T.consume_source_declaration!(s,b)
        @test_throws "withdrawn" T.consume_source_declaration!(s,copy(b))
        @test_throws "withdrawn" T.outside_confirmation_sources(s,"here",b)
    end
    T.withdraw_capability!(book,:read_confirmation_origins,1)
    T.register_capability!(book,:read_confirmation_origins,:origins,(:groups,:event,:sources),
        T.read_confirmation_origins,T.check_confirmation_origins;version=2,meaning=T.ORIGIN_MEANING)
    @test_throws "withdrawn" T.consume_source_declaration!(s,copy(a))
    @test_throws "withdrawn" T.consume_source_declaration!(s,a)
    @test_throws "withdrawn" T.outside_confirmation_sources(s,"here",a)
    @test_throws ErrorException T.outside_confirmation_sources(s,"here",["a","b"])
    history=T.source_independence_record(s)
    @test history.eligibility==[1,1] && history.runs==[(1,1),(2,1)]
    @test history.requests==2 && history.executions==2 && history.construction_count==4
    @test history.stages.probe.identity_hits==0 && history.stages.probe.key_hits==2
    if route>0
        @test any(c->c.name==:read_confirmation_origins && c.version==1 && c.status==:selected,
            history.derivations.base.frontier)
        @test length(s.routing.published)==length(s.routing.calls)==2
    end
    # Recovery uses a fresh request against the same frozen source map.
    # A replacement may not overwrite the capability on an earlier slot.
    next=T.receipt_sources(s.origins,"here";catalog=book,routing=route>0)
    @test T.outside_confirmation_sources(next,"here",a)
    used=route==0 ? next.plan : next.routing.base
    @test T.capability_id(first(used.steps))==(:read_confirmation_origins,2)
    @test only(next.proofs)==first(history.proofs)
end

@testset "组号相同也须由原先读取该引用的实收位置见证" begin
    T=TddESCat
    groups=Dict("m"=>"current","a"=>"one","b"=>"one","w"=>nothing,"z"=>"two")
    s=T.receipt_sources(groups,"m";routing=true)
    T.consume_source_declaration!(s,["a","m","z"])
    T.consume_source_declaration!(s,["a","m","w","z"])
    @test s.routing.calls[2].prefix==[1,1,0,1]
    for (key,wrong) in [("b",(0,"one")),("b",(-1,"one")),("b",(1,"one")),("missing",(2,nothing)),
            ("a",(2,"one")),("z",(2,"two")),("m",(2,"current"))]
        original=pop!(s.routing.retained,key,nothing)
        s.routing.retained[key]=wrong
        @test_throws r"[Oo]rigin slot" T.outside_confirmation_sources(s,"m",[key])
        delete!(s.routing.retained,key)
        isnothing(original) || (s.routing.retained[key]=original)
    end
    @test length(s.routing.calls)==length(s.proofs)==s.construction_count==2
    @test T.outside_confirmation_sources(s,"m",["b","a","z"])
    @test !T.outside_confirmation_sources(s,"m",["w","z"])
    @test s.routing.calls[3].prefix==[1,1,0,1]
    @test s.routing.calls[4].prefix==[1,2,1]
end

@testset "复用中间来源仅继承读者的传递依赖，不借旧的资格裁决" begin
    T=TddESCat
    groups=Dict("now"=>"g","before"=>"q","later"=>"r")
    book=T.compute_capabilities(;retained=true)
    T.register_capability!(book,:load,:ledger,(:groups,),identity,isequal)
    T.register_capability!(book,:bound_reader,:origins,(:ledger,:event,:sources),
        T.read_confirmation_origins,T.check_confirmation_origins;meaning=T.ORIGIN_MEANING)
    history=T.origin_price_history()
    push!(history.groups,"g")
    pricing=T.origin_context(history,"g";version=3)
    s=T.receipt_sources(groups,"now";catalog=book,routing=true,pricing)
    @test T.outside_confirmation_sources(s,"now",["before"])
    @test getproperty.(s.routing.published[1].readers,:name)==[:load,:bound_reader]
    T.withdraw_capability!(book,:assess_source_independence,1)
    T.register_capability!(book,:assess_source_independence,:source_independence,(:origins,:event,:sources),
        T.assess_source_independence,T.check_independence_witness;version=2,meaning=T.INDEPENDENCE_MEANING)
    @test_throws "withdrawn" T.outside_confirmation_sources(s,"now",["before"])
    @test T.outside_confirmation_sources(s,"now",["before","later"])
    @test T.outside_confirmation_sources(s,"now",["later","before"])
    @test s.routing.calls[2].active.frozen.path==:reuse
    @test T.capability_id.(s.routing.published[2].steps)==[
        (:reuse_verified_origins,1),(:assess_source_independence,2),(:load,1),(:bound_reader,1)]
    T.withdraw_capability!(book,:load,1)
    @test_throws "withdrawn" T.outside_confirmation_sources(s,"now",["before","later"])
    @test_throws "withdrawn" T.outside_confirmation_sources(s,"now",["later"])
    @test length(s.routing.calls)==length(s.proofs)==2
end

@testset "旁路检查期间发生撤版，不发布已失效的主路结果" for route in 1:3
    T=TddESCat
    groups=Dict("here"=>"1","a"=>"2","b"=>"3")
    book=T.compute_capabilities(;retained=true)
    calls=Ref(0)
    function observed(groups,event,sources)
        calls[]+=1
        calls[]==2 && T.withdraw_capability!(book,:reuse_verified_origins,1)
        return T.read_confirmation_origins(groups,event,sources)
    end
    T.register_capability!(book,:observed,:origins,(:groups,:event,:sources),
        observed,T.check_confirmation_origins;meaning=T.ORIGIN_MEANING)
    pricing=route==1 ? nothing : T.origin_context(T.origin_price_history(),"1";version=route)
    s=T.receipt_sources(groups,"here";catalog=book,routing=true,pricing)
    @test T.outside_confirmation_sources(s,"here",["a"])
    @test_throws "withdrawn" T.outside_confirmation_sources(s,"here",["b"])
    @test !haskey(s.routing.retained,"b")
    @test length(s.routing.calls)==length(s.routing.published)==length(s.proofs)==s.construction_count==1
    @test T.outside_confirmation_sources(s,"here",["a"])
    isnothing(pricing) || @test isempty(pricing.probes)
    @test isnothing(s.routing.reuse) && isnothing(s.routing.observed_reuse)
    @test isnothing(T.source_independence_record(s).derivations.reuse)
    @test (:reuse_verified_origins,1) in book.withdrawn
end
