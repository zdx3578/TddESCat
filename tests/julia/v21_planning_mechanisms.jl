using Test,TddESCat
@testset "规划父机制用各自的输出域双向模拟，仍检查所有动作和后继" begin
    T=TddESCat
    function model(rows,read;omit=false)
        states=Set(keys(rows))
        enabled=Dict(i=>Set(isempty(rows[i]) ? Int[] : [read]) for i in states)
        effects=Dict((i,read)=>T.SuccessorScope(Set(xs),T.proven,!omit,Set([string(read)]))
            for (i,xs) in rows if !isempty(xs))
        T.PlanningModel(states,enabled,effects,Dict(i=>Set([i in (3,9) ? "done" : "working"]) for i in states),
            Dict(string(read)=>"v1"))
    end
    low=model(Dict(1=>[1,3],2=>[2,3],3=>Int[]),2)
    high=model(Dict(8=>[8,9],9=>Int[]),4)
    alpha=Dict(1=>8,2=>8,3=>9)
    rho=Dict((1,4)=>Set([2]),(2,4)=>Set([2]))
    labels=Dict("working"=>"working","done"=>"done")
    compare(l=low,h=high;commands=rho,source="identity")=T.planning_mechanism_order(l,h,alpha,commands,labels;source)
    r=compare()
    @test r.truth==T.proven && r.reason==:equivalent
    @test r.reads==Set(["2","4"]) && r.work>0
    @test r.comparison.forward.witness.source=="identity"
    @test any(p->p[1]!=p[2],r.comparison.forward.witness.pairs)
    @test compare(;commands=Dict((1,4)=>Set([2]))).truth==T.unknown_truth
    @test compare(;source="").truth==T.unknown_truth
    missing=model(Dict(8=>[8],9=>Int[]),4)
    @test compare(low,missing).comparison.forward.truth==T.disproven
    fewer=model(Dict(1=>[1],2=>[2,3],3=>Int[]),2)
    @test compare(fewer).comparison.backward.truth==T.disproven
    @test compare(low,model(Dict(8=>[8,9],9=>Int[]),4;omit=true)).truth==T.unknown_truth
    high.observations[9]=Set(["working"])
    @test compare().truth==T.disproven
end
