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
