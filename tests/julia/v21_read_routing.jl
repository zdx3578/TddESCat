using Test
import TddESCat as T

@testset "同一十一项读数，第四行目标决定严格换序" begin
    # The last key has not been accessed. Either value would violate the
    # original access contract if supplied as an input to the route.
    known=[(0,0),(0,0),(1,1)]
    function legacy(rows,paid)
        bins=[[last(row) for row in rows if first(row)==key] for key in unique(first.(rows)) if key!==nothing]
        same=sort!([length(b) for b in bins if allequal(b)])
        n=length(rows)-paid
        return (paid,n,length(bins),length(bins)-length(same),length(same),paid-sum(same),
            sum(same),maximum(same),minimum(same),sum(last(same,n)),sum(first(same,n)))
    end
    @test legacy([known;[(nothing,0)]],3)==legacy([known;[(nothing,1)]],3)
    plan=T.reread_plan(known,1,3)
    @test T.reread_verdict(plan,Int[])===nothing
    for t in 0:1
        result=T.reread_maximum(known,[t],0:1)
        @test result.maximum==2+t
        @test T.reread_verdict(plan,[t])==iszero(t)
        @test T.reread_decision(i->t,plan)==(swap=iszero(t),accessed=[t])
    end
end

@testset "未决位置和已付费用只从已发生的访问产生" begin
    seen=Int[]
    probe(i)=begin
        push!(seen,i)
        i<=3 || error("Unrequested key")
        i==3 ? 1 : 0
    end
    call=T.observe_reads([1,1,1,2],[3,3,4,3],probe)
    @test seen==[1,2,3]
    @test call.secondaries==[0,0,1,nothing]
    @test call.paid==[true,true,true,false]
    @test_throws ArgumentError T.observe_reads([nothing],[1],probe)
    @test_throws ArgumentError T.learn_read_relation([(;first=[0],targets=[0],paid=[nothing])])
    @test_throws DimensionMismatch T.observe_reads([1,2],[1],probe)
    @test T.reread_maximum([(0,0)],[1],nothing)===nothing
    @test T.reread_maximum([(0,0)],[1],1:2)===nothing
    @test T.reread_maximum([(0,0)],[1],0:1;independent=false)===nothing
    @test T.reread_maximum([(0,0)],[1],0:1;scalar=false)===nothing
    @test T.reread_plan([(0,0)],1,2)===nothing
    @test T.reread_plan([(0,0),(1,1)],1,2;complete=false)===nothing
    @test T.reread_plan([(0,0),(1,1)],1,2;scalar=false)===nothing
    @test T.reread_plan([(0,0),(1,1)],1,2;independent=false)===nothing
    @test T.reread_decision(i->error("unnecessary"),T.reread_plan([(1,0),(1,1)],1,2))==
        (swap=false,accessed=Int[])
    @test T.reread_decision(i->error("unnecessary"),T.reread_plan([(0,0),(1,1),(2,1)],1,3))==
        (swap=true,accessed=Int[])
    @test T.reread_decision(i->nothing,T.reread_plan([(0,0),(0,0),(1,1)],1,3)).swap===nothing
    @test T.reread_maximum([(0,0)],[0,0],0:1).maximum==0
    @test T.reread_maximum(Tuple{Int,Int}[],[1,0],0:1).maximum==2
end

@testset "单行和双行语法只就已证模式下结论" begin
    call(a,b)=T.observe_reads(a,b,identity)
    weak=call([1,1,2],[1,2,1])
    @test !T.certified_collision(T.learn_read_relation([weak]))
    @test_throws ArgumentError T.comparison_bits(1:12)
    # With two peers a single pair can supply the required information.
    # Losing one signature must not prune a valid alternative.
    for positives in ([[1,2]],[[0,3],[2,5]],[[0],[4,2]],[[1,3],[3,5],[4,6]]), banned in ([0],[1,4],[2,3,4],Int[])
        valid(m)=all(row->any(w->all(n->!iszero((w⊻n)&m),banned),row),positives)
        good=filter(valid,0:7)
        actual=T.minimal_witness_relations(positives,banned)
        @test [r.mask for r in actual.minimal]==filter(m->!any(j->j!=m && j&m==j,good),good)
    end
end
