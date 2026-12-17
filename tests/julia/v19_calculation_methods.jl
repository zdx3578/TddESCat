using Test,TddESCat
@testset "规范化只涉及已证明无效应、版本和输入相同的调用" begin
    t=TddESCat
    calls=[(:group,1,"a"),(:group,1,"a"),(:group,1,"b"),(:group,2,"a"),(:orphan,1,"z")]
    readers=[3,1,4,2,1]
    r=t.normalize_pure_calls(calls,readers)
    @test r.status==:verified && r.constructed==4 && length(r.programs)==3
    @test r.programs[r.slots]==calls[readers]
    @test t.normalize_pure_calls(calls,readers;effect=:grant).status==:unproved
    @test t.normalize_pure_calls(calls,readers;equations=(:unknown,)).status==:unproved
    cat=t.calculation_methods()
    plan=t.resolve_capability(cat,:leaders,(:rows,:prior))
    @test plan.ready && length(plan.steps)==2
    @test t.execute_capability(plan,(;rows=[(1,2),(1,3),(1,2)],prior=Int[]))==[(1,2),(1,3)]
    t.withdraw_capability!(cat,:refine_projection,1)
    @test_throws ErrorException t.execute_capability(plan,(;rows=[(1,2)],prior=Int[]))
    for i in 0:7, j in 0:7
        pool(k)=[(;used=Set(x for x in 1:3 if isodd(n>>(x-1)))) for n in k:-1:1]
        a,b=pool(i),pool(j)
        valid=[(x,y) for x in eachindex(a) for y in eachindex(b) if isdisjoint(a[x].used,b[y].used)]
        @test t.first_disjoint_pair(a,b)==(isempty(valid) ? nothing : first(valid))
    end
end
