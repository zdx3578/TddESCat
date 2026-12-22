using Test,TddESCat

@testset "逐用途局部细化保留类内原件、近邻、不可比见证、开放读数" begin
    T=TddESCat
    make(c;reads=["a","b"])=T.local_refinements(["e1","e2","e3","e4"],c;scope="before",reads)
    columns=Dict{String,Any}("all"=>[0,0,0,0],"color"=>[0,0,1,1],"tone"=>[true,true,false,false],
        "side"=>[0,1,0,1],"both"=>[1,2,3,4],"x"=>[0,0,nothing,0],"y"=>[0,0,nothing,0])
    d=make(columns)
    @test d.classes["color"]==["color","tone"]
    @test d.classes["x"]==["x"] && d.classes["y"]==["y"]
    @test Set(d.covers)==Set([("both","side"),("both","color"),("color","all"),("side","all")])
    @test d.comparisons[("color","side")].relation==:incomparable
    @test T.local_order_proof(d,"color","side").witness==("\"e1\"","\"e2\"")
    @test T.local_order_proof(d,"tone","color").truth==T.proven
    @test T.local_order_proof(d,"x","x").truth==T.proven
    @test T.local_order_proof(d,"x","y").truth==T.unknown_truth
    @test T.local_order_proof(d,"x","x";use=:plan).truth==T.unknown_truth
    @test make(columns;reads=["b","a"]).revision==d.revision
    @test make(columns;reads=["b"]).revision!=d.revision
    columns["tone"][1]=false
    updated=make(columns)
    @test updated.revision!=d.revision && updated.classes["color"]==["color"]
    @test T.local_order_proof(updated,"color","tone").truth==T.disproven
    @test_throws ArgumentError make(columns;reads=String[])
end

@testset "同值列交换来源仅共享计算，逐位置证明与失效相互独立" begin
    T=TddESCat
    ids=["one","two","three"]
    columns=Dict("a"=>[1,1,2],"b"=>[1,1,2],"hidden"=>[nothing,2,2])
    roots=Dict("a"=>[["p"],["q"],["r"]],"b"=>[["s"],["q"],["r"]],"hidden"=>[["q"],["r"],["s"]])
    make(o)=T.local_refinements(ids,columns;scope="ctx",reads=["p","q","r","s"],origins=o)
    a=make(roots)
    reverse!(roots["a"],1,2)
    b=make(roots)
    @test a.evaluation==b.evaluation && a.classes==b.classes && a.revision!=b.revision
    @test T.local_order_proof(a,"a","b").truth==T.proven
    @test T.local_order_proof(a,"b","b";invalid=["p"]).truth==T.proven
    @test T.local_order_proof(a,"a","b";invalid=["p"]).witness==(key="a",at=1,source="p")
    @test T.local_order_proof(b,"a","b";invalid=["p"]).witness==(key="a",at=2,source="p")
    @test_throws ArgumentError make(delete!(copy(roots),"b"))
    @test_throws ArgumentError make(merge(roots,Dict("a"=>[["z"],["r"],["q"]])))
    @test_throws ArgumentError make(merge(roots,Dict("a"=>[["p"],["q"]])))
end
