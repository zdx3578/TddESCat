using TddESCat, Test

@testset "删除解释后最短首步不同，仍能证明同一读数需要后续区别" begin
    T=TddESCat
    scope(t;closed=true)=T.SuccessorScope(Set([t]),T.proven,closed,Set{String}())
    menus=Dict(1=>Set([1,4,6]),2=>Set([2,4,6]),3=>Set([8]),4=>Set([9]),5=>Set{Int}())
    edges=Dict((1,1)=>scope(5),(2,2)=>scope(5),(1,4)=>scope(3),(2,4)=>scope(4),
        (1,6)=>scope(3),(2,6)=>scope(4),(3,8)=>scope(5),(4,9)=>scope(5))
    labels=Dict(i=>Set([cld(i,2)]) for i in 1:5)
    model=T.PlanningModel(Set(1:5),menus,edges,labels,Dict{String,String}())
    future=NamedTuple[]
    solve(;kwargs...)=T.common_policy_conflict(model,Set([1,2]),Set([5]),();future,kwargs...)
    conflict=solve()
    @test conflict.status==:conflict
    @test [r.action for r in conflict.deletion]==[2,1]
    @test [r.action for r in future]==[4,6]
    @test all(r->r.answer==2 && r.successors==[3,4],future)
    @test all(r->r.deletion==[(;state=1,answer=2,successors=[4],rank=1),
                              (;state=2,answer=2,successors=[3],rank=1)],future)
    empty!(future)
    @test solve(;max_work=1).status==:work_limit && isempty(future)
    edges[(1,4)]=scope(3;closed=false)
    @test solve().status==:incomplete && isempty(future)
    edges[(1,4)]=scope(3)
    labels[4]=Set([4])
    @test solve().status==:solved && isempty(future)
end
