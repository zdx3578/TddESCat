using Test, TddESCat

@testset "重绑定联合签名保留两端语义，端口编号置换不改变已匹配角色" begin
    T=TddESCat
    edge(a,b)=(;family=:translation,before=[a],after=[b],values=[b-a])
    written=[edge(1,3),edge(2,4)]
    used=[edge(4,6),edge(3,5)]
    c=(;producer=Dict("id"=>2),consumer=Dict("id"=>1),ports=[(;output_port=i,input_port=3-i) for i in (1,2)])
    family=T.rebound_family(1,(1,-1,-1),c,written,used)
    @test family=="f9f10a63a8405c432211d5fce124bae0ed07fb9daf7c3b02d3817e557976011e"
    @test T.rebound_family(1,(1,-1,-1),merge(c,(;ports=reverse(c.ports))),written,used)==family
    @test T.rebound_family(1,(2,-1,-1),c,written,used)!=family
    @test T.rebound_family(2,(1,-1,-1),c,written,used)!=family
    for change in ((;family=:other),(;before=[0]),(;after=[9]),(;values=[-1]))
        @test T.rebound_family(1,(1,-1,-1),c,[merge(written[1],change),written[2]],used)!=family
        @test T.rebound_family(1,(1,-1,-1),c,written,[merge(used[1],change),used[2]])!=family
    end
    bindings=T.rebound_binding_map(c)
    partial=T.rebound_matches_by_binding(bindings,[3,0])
    @test partial==T.rebound_matches_by_binding(reverse(bindings),[0,5])
    @test partial!=T.rebound_matches_by_binding(bindings,[0,3])
    @test_throws ErrorException T.rebound_matches_by_binding(bindings,[3])
    @test_throws ErrorException T.rebound_matches_by_binding(fill(first(bindings),2),[3,0])
end

@testset "外部变化只可严格缩小，或在相同参考上限一次单点替换" begin
    T=TddESCat
    spans=[(1,2,4,5,6),(2,1,1,3,4)]
    cells=T.rebound_difference(spans)
    @test T.semantic_hash(cells)=="d46ecf76ae075a90874f0f47c08399d2abb121a7afe515932542f73e59f82950"
    @test T.rebound_difference([(2,1,1,3,4),(1,2,2,5,6),(1,3,4,5,6)])==cells
    @test_throws ErrorException T.rebound_difference([])
    @test_throws ErrorException T.rebound_difference([(1,3,2,5,6)])
    @test_throws ErrorException T.rebound_difference([(1,2,2,5,5)])
    @test_throws ErrorException T.rebound_difference([(1,2,3,5,6),(1,3,3,5,7)])
    @test T.rebound_contrast(cells,cells[1:3],true)==:smaller_uncontrolled
    @test isnothing(T.rebound_contrast(cells,cells,false))
    @test isnothing(T.rebound_contrast(cells,cells[1:0],false))
    @test isnothing(T.rebound_contrast(cells[1:3],cells,false))
    single=T.rebound_difference([(1,2,4,5,6),(2,1,1,3,7)])
    @test T.rebound_contrast(cells,single,false)==:single_change
    @test isnothing(T.rebound_contrast(cells,single,true))
    for other in ((2,2,2,3,4),(2,1,1,7,4))
        @test isnothing(T.rebound_contrast(cells,T.rebound_difference([first(spans),other]),false))
    end
    # The existing tuple set codec must retain the finite relation through
    # recovery, including removal of its latest stored comparison.
    marker=(:rebound_observation,"f",1,(;bindings=[(1,2)],ports=[0]),spans)
    ledger=Set{Tuple}([marker,(:rebound_tested,"f",T.semantic_hash(cells))])
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(ledger))))
    @test T.rebound_anchor(restored,"f")==marker
    delete!(restored,T.rebound_anchor(restored,"f"))
    @test length(restored)==1
end
