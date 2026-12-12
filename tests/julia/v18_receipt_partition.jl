using Test, TddESCat

@testset "同值证据、可见分支与完整后继" begin
    T=TddESCat
    # Finite relation. Numbers name graph edges and output equivalence classes.
    edge(i,f,menu)=(;source=i,frame=f,actions=menu)
    rows=[edge(1,4,[1]),edge(2,4,[2]),edge(3,4,[1]),edge(4,5,[1])]
    for inputs in (rows,reverse(rows))
        groups=T.observed_successor_groups(inputs)
        @test length(groups)==3
        @test T.observed_successor_groups([inputs;nothing])===nothing
        @test Set(only(g.sources for g in groups if g.frame==4 && g.actions==[1]))==Set([1,3])
        outcomes=[merge(g,(;shape=(1,))) for g in groups]
        @test T.covered_receipt_partition(outcomes,reverse(outcomes))
        @test T.covered_receipt_partition(outcomes,[outcomes;outcomes])
        @test !T.covered_receipt_partition(outcomes,outcomes[1:2])
        @test !T.covered_receipt_partition(outcomes,[outcomes;merge(last(outcomes),(;frame=6))])
        @test !T.covered_receipt_partition(outcomes,[merge(g,(;shape=(2,))) for g in outcomes])
        @test !T.covered_receipt_partition([outcomes;first(outcomes)],outcomes)
        @test T.receipt_groups_current(outcomes,[merge(g,(;sources=[g.sources;9])) for g in reverse(outcomes)])
        @test !T.receipt_groups_current(outcomes,[merge(g,(;sources=[9])) for g in outcomes])
        @test !T.receipt_groups_current(outcomes,[outcomes;merge(last(outcomes),(;actions=[3]))])
    end
    # A selected edge depends on both sides of the branch comparison.
    left=(sources=[(before=1,event=2)],)
    right=(sources=[(before=3,event=4),(before=4,event=5)],)
    reads(w)=T.projected_support_reads!(Int[],[Dict("receipt_successor"=>w)])
    @test reads(left)==[1,2]
    @test reads(merge(left,(partition=[left,right],)))==[1,2,3,4,4,5]
end
