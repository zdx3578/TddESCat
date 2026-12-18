using Test, TddESCat

@testset "在线计数读者使用反统一构造，撤回后重新求解原请求" begin
    T=TddESCat
    function corpus()
        graph=T.DependencyIndex()
        a=(;family="numeric_guard",reads=["p"],receipt=(;phase=1,anchor=1,fields=["x"]),
            pairs=[[(3,1)],[(3,2)]],proof=T.minimal_distinction_cover([[1],[1]];sources=[2,3]))
        b=(;family="count_decoder",reads=["q"],receipt=(;phase=1),
            pairs=[[(3,1),(4,4)],[(1,1),(4,0)]],
            proof=T.minimal_distinction_cover([[1],[2]];sources=[(1,2),(2,3)]))
        T.publish_discovery_traces!(graph,Dict(:numeric_guard=>a),"a")
        T.publish_discovery_traces!(graph,Dict(:count_decoder=>b),"b")
        graph
    end
    ancestors=Dict(r=>r for r in ("a","p","b","q","r","s","t","u"))
    function ingest(graph,groups=ancestors,event="s",before="r";version=6)
        window=(;alignment=:aligned,before_size=(3,2),after_size=(3,2),
            edits=[0,0,5,2, 0,1,5,2, 1,0,5,2])
        pattern=(;boundary=:continuous,before,windows=[window])
        check=Dict{String,Any}()
        T.ingest_discovery_receipt!(check,Dict{Symbol,NamedTuple}(),pattern,graph,groups,event,before,version)
        check
    end
    older=ingest(corpus();version=5)
    @test !haskey(older,"role_cover")
    original=only(older["discovery_sources"]).material.proof
    graph=corpus()
    check=ingest(graph)
    plan=check["role_cover"]
    @test plan.reader=="count_decoder" && only(plan.deliveries).selected==[1,2]
    source=only(check["discovery_sources"])
    @test source.material.receipt.role_cover==only(plan.deliveries).definition
    @test source.material.proof==original
    @test haskey(graph.owners,"role-cover/"*plan.method)
    @test isempty(T.available_discovery_sources(graph,["a","b"];groups=ancestors))
    T.invalidate_dependents!(graph,["p"])
    @test "role-cover/"*plan.method in graph.invalid
    @test T.method_owner("count_decoder",source.definition) in graph.invalid
    for other in (ingest(graph,ancestors,"u","t"),ingest(corpus(),merge(ancestors,Dict("r"=>"a"))),
                  ingest(corpus(),Dict("a"=>"a","b"=>"b")))
        @test !haskey(other,"role_cover")
        @test only(other["discovery_sources"]).material.proof==original
    end
    groups=merge(ancestors,Dict("q"=>"a"))
    @test !haskey(ingest(corpus(),groups),"role_cover")
    @test !T.verified_count_projection([(0,0,5,2),(0,1,5,2),(1,0,5,2)],merge(original,(;selected=[1])))
end
