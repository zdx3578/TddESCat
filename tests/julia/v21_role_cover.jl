using Test, TddESCat
@testset "从异构成功过程反统一读者算子，对新问题生成联合端口" begin
    T=TddESCat
    a=(;family="numeric_guard",event="a",reads=["before-a"],receipt=(;phase=1,anchor=1,fields=["z"]),
        pairs=[[(3,1)],[(3,2)]],proof=T.minimal_distinction_cover([[1],[1]];sources=[2,3]))
    b=(;family="count_decoder",event="b",reads=["before-b"],receipt=(;phase=1),
        pairs=[[(3,1),(4,4)],[(1,1),(4,0)]],
        proof=T.minimal_distinction_cover([[1],[2]];sources=[(1,2),(2,3)]))
    groups=Dict("a"=>"A","before-a"=>"A","b"=>"B","before-b"=>"B","p"=>"C","q"=>"C")
    learned=T.derive_role_cover([a,b],groups)
    @test learned.status==:generated
    @test learned.method.bindings==[["anchor"],["left"]]
    @test length(learned.method.parameters)==1
    @test T.derive_role_cover([a,a],groups).status==:overlap
    @test T.derive_role_cover([a,b],Dict()).status==:missing_ancestry
    @test T.derive_role_cover([a,b],groups;withdrawn=["before-b"]).status==:withdrawn
    @test T.derive_role_cover([merge(a,(;pairs=[[(3,1)],[(4,1)]])),b],groups).status==:unproved
    function sample(u,v,label;context="C")
        (;event="q",before="p",context,answer=label,inputs=(;feature=(;u,v),constant=4))
    end
    cases=[sample(0,0,1),sample(0,1,0),sample(1,0,0),sample(1,1,1)]
    run(xs=cases;kw...)=T.generate_role_cover(learned,xs,groups;kw...)
    out=run()
    @test out.status==:covered
    @test out.material.paths[out.material.cover.selected]==[["feature","u"],["feature","v"]]
    @test length(out.material.cover.deletion)==2
    @test run([cases;sample(0,0,0)]).status==:unseparated
    @test run([cases[1],sample(0,0,0;context="other")]).status==:no_conflict
    @test run([sample(0,1,nothing)]).status==:missing_value
    @test run([sample(false,true,1)]).status==:no_conflict
    @test run(;max_work=1).status==:work_limit
    @test run([merge(first(cases),(;event="a"))]).status==:overlap
    @test run([merge(first(cases),(;event="unknown"))]).status==:missing_ancestry
    for ref in ("q","C","before-a","B",learned.definition,first(learned.method.sources))
        @test run(;withdrawn=[ref]).status==:withdrawn
    end
    query=(;inputs=first(cases).inputs,context="C")
    @test T.read_role_projection(learned,out,cases,query,groups)==1
    @test isnothing(T.read_role_projection(learned,out,cases,merge(query,(;context="new")),groups))
    for r in ("a","p","A","C",learned.definition,out.definition,first(learned.method.sources))
        @test isnothing(T.read_role_projection(learned,out,cases,query,groups;withdrawn=[r]))
    end
    groups["b"]="A"
    @test run().status==:withdrawn
    @test isnothing(T.read_role_projection(learned,out,cases,query,groups))
    groups["b"]="B"
    learned.method.body["operator"]="any"
    @test run().status==:withdrawn
end
