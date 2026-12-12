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
    selected=[(lag=1,field=:response),(lag=3,field=:command)]
    basis=(;kind=:history_projection,before_scope=old,after_scope=S(3,true),selected)
    key(s)=T.history_projection_key(basis,s)
    @test key(())==((),(nothing,nothing))
    @test key(((3,5),))==((3,),(5,nothing))
    @test key(((1,4),(2,6),(3,5)))==key(((1,9),(4,2),(3,5)))==((3,),(5,1))
    @test key(((1,4),(2,6),(3,5)))!=key(((1,4),(2,6),(4,5)))
    @test T.history_projection_key((;before_scope=old,after_scope=S(3,false),selected=selected[2:end]),(4,2,3))==((3,),(4,))
    # A sparse key and its original dependencies must survive the ordinary state codec.
    deps=T.DependencyIndex()
    id=T.history_projection_owner("a")
    T.register_consumer!(deps,id,basis;reads=["a","b"])
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(deps))))
    @test restored.owners[id]==deps.owners[id]
    @test id in T.invalidate_dependents!(restored,["a"])
    T.forget_consumer!(restored,id)
    @test isempty(restored.readers) && isempty(restored.owners)
    short=[(;event="1",action=1,old=(1,),fine=(1,),output=0),
           (;event="2",action=1,old=(1,),fine=(0,1),output=1)]
    @test T.history_column_cover(short,old,S(2,false)).proof.selected==[1]
    @test_throws ErrorException T.history_column_cover([series;merge(first(series),(;output=1))],old,S(3,true))
end
