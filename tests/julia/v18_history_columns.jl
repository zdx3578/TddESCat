using Test, TddESCat

@testset "观测历史的最小连续范围与稀疏区别" begin
    T=TddESCat
    S=T.RelationHistoryScope
    old=S(1,false)
    @test T.minimal_frontier_suffix(old,S(4,false),s->s.width>=3)==S(3,false)
    @test T.minimal_frontier_suffix(old,S(8,true),s->s.width>=3 && s.receipts)==S(3,true)
    @test T.minimal_frontier_suffix(old,S(2,true),s->s.receipts)==S(1,true)
    series=[(;event=string(2x+y),action=1,old=(0,),fine=((x,1),(1,1),(0,y)),output=x⊻y)
        for x in 0:1 for y in 0:1]
    for order in (series,reverse(series))
        cover=T.history_column_cover(order,old,S(3,true))
        @test cover.status==:complete && cover.proof.selected==[1,4]
        @test [cover.columns[k] for k in cover.proof.selected]==[(lag=1,field=:response),(lag=3,field=:command)]
        @test length(cover.proof.deletion)==2
    end
    short=[(;event="1",action=1,old=(1,),fine=(1,),output=0),
           (;event="2",action=1,old=(1,),fine=(0,1),output=1)]
    @test T.history_column_cover(short,old,S(2,false)).proof.selected==[1]
    @test_throws ErrorException T.history_column_cover([series;merge(first(series),(;output=1))],old,S(3,true))
end
