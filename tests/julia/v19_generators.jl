using Test, TddESCat

@testset "生成表示、分解与共同答案输送" begin
    T=TddESCat
    generators=[[1,2],[3,4]]
    targets=[["A","B"],[1,2]]
    paths=[(;generator=1,target=1,images=["A","B"],reads=["p"]),
           (;generator=2,target=1,images=["B","A"],reads=["q"]),
           (;generator=1,target=2,images=[2,1],reads=["r"])]
    extend(;opts...)=T.extend_generators(generators,targets,paths;opts...)
    free=extend()
    @test free.status==:extended && free.components==[[[1],[2]],[[3]]]
    @test free.generators in ([1,4],[2,3])
    links=[(;from=1,to=2,mapping=[2,1],reads=["f"])]
    joined=extend(factorizations=links)
    @test joined.status==:extended && joined.components==[[[1,2]],[[3]]]
    @test extend(factorizations=links,withdrawn=["f"]).components==free.components
    @test extend(factorizations=links,withdrawn=["p"]).components==[[[2]],[[3]]]
    @test extend(withdrawn=["p","q"]).gaps==[1]
    @test extend(factorizations=[(;from=1,to=2,mapping=[1,2])]).status==:invalid_composite
    @test extend(factorizations=[(;from=1,to=2,mapping=[2,nothing])]).status==:incomplete
    @test extend(max_work=1).status==:work_limit
    # Individually both targets are covered, but the shared generator would
    # have to choose two different answers.
    collision=T.extend_generators(generators,[["A"],[1]],paths)
    @test collision.status==:incompatible
    @test Set(r.index for r in collision.core)==Set([1,3])
    @test length(collision.deletion)==2
    @test T.extend_generators(generators,[["A"],[1]],paths;withdrawn=["p"]).status==:extended
    @test T.extend_generators([Int[],[3,4]],[["A"]],paths[1:2];withdrawn=["p"]).answers==["A"]
    @test_throws DimensionMismatch T.extend_generators([[1]],targets,[paths[1]])
end

@testset "下层方案保留重复行并检验替代路径" begin
    T=TddESCat
    prior=(;source="previous",clauses=[[1],[1],[2]],selected=[1,2],
        deletion=[(;column=1,row=1),(;column=2,row=3)])
    clauses=[[2],[1],[1]]
    fresh=["x","y","z"]
    restored=T.reuse_cover_template([prior],clauses,fresh)
    @test restored.cover==T.minimal_distinction_cover(clauses;sources=fresh)
    @test only(restored.routes).mapping==[2,3,1]
    @test isnothing(T.reuse_cover_template([prior],[[2],[2],[1]],fresh))
    @test isnothing(T.reuse_cover_template([prior],[[1],[1],[3]],fresh))
    t1=(;source="a",clauses=[[1,2]],selected=[1],deletion=[(;column=1,row=1)])
    t2=(;source="b",clauses=[[1,2]],selected=[2],deletion=[(;column=2,row=1)])
    @test isnothing(T.reuse_cover_template([t1,t2],[[1,2]],["fresh"]))
    @test length(T.reuse_cover_template([t1,merge(t1,(;source="c"))],[[1,2]],["fresh"]).routes)==2
end
