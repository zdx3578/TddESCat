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
