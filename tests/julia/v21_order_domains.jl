using Test,TddESCat

@testset "共同角色、时钟与派生量只在同一行上成立" begin
    T=TddESCat
    left=[Dict("path"=>"L","margin"=>2),Dict("path"=>"R","margin"=>4)]
    right=[Dict("path"=>"L","margin"=>4),Dict("path"=>"R","margin"=>2)]
    compare(a,b;kwargs...)=T.compare_joint_scopes(a,b;domain="world",columns=["path","margin"],kwargs...)
    @test compare(left,right).relation==:incomparable
    @test compare(left,right;right_complete=false).forward.truth==T.unknown_truth
    @test compare(left,left).relation==:equivalent
    @test compare(left,[Dict("path"=>"L")]).forward.truth==T.unknown_truth
    facts=[Dict("path"=>"L","width"=>5,"object"=>3,"margin"=>3),
           Dict("path"=>"R","width"=>7,"object"=>3,"margin"=>4)]
    validated=compare(facts,left;left_rules=[(:difference,"width","object","margin")])
    @test validated.relation==:strictly_finer
    idx=T.AssociationOrders()
    set=T.order_value(:set,"S",[1])
    time=T.order_value(:time,"T",[1,1,2])
    req=[(value=set,),(value=time,)]
    T.revise_order!(idx,"a",set,Dict("e"=>1,"a"=>"box","start"=>1,"end"=>3,"clock"=>"step");reads=["e1"])
    join_row(id,role,start,clock)=T.revise_order!(idx,id,time,
        Dict("e"=>1,"b"=>role,"t0"=>start,"t1"=>7,"unit"=>clock);reads=[id])
    join_row("same","box",1,"step")
    join_row("later","switch",4,"step")
    for v in (set,time)
        T.close_order_domain!(idx,v.axis,v.domain)
    end
    run(;kwargs...)=T.query_orders(idx,req;distinct=[("a","b")],
        constraints=[(:overlap,"start","end","t0","t1","clock","unit")],kwargs...)
    @test run().conflict.failed==2
    join_row("frames","lever",1,"frame")
    r=run()
    @test !r.complete && isnothing(r.conflict) && isempty(r.rows) && only(r.unknown)["b"]=="lever"
    join_row("ok","switch",2,"step")
    answer=run(explain=true)
    @test only(answer.rows)["b"]=="switch"
    @test answer.proofs[1]["a"]["reads"]==["e1"]
    page=run(max_work=1,explain=true)
    @test page.status==:partial && isnothing(page.conflict)
    cursor=T.parse_json(T.canonical_bytes(page.cursor))
    @test T.query_orders(idx,req;cursor,explain=true).status==:invalidated
    @test run(cursor=cursor,explain=true).rows==answer.rows
    @test_throws ArgumentError T.query_orders(idx,req;constraints=[(:same_name,"a","b")])
end

@testset "属性闭包、反例与有读者的删列证明" begin
    T=TddESCat
    obj=Dict("a"=>Dict("p"=>T.proven,"q"=>T.proven),"b"=>Dict("p"=>T.disproven))
    close()=T.order_closure(obj,["p","q"],["p"];closed=true)
    @test close().complete && close().lower==["p","q"]
    @test !T.order_closure(obj,["p","q"],["p"]).complete
    delete!(obj["b"],"p")
    @test close().lower==["p"] && close().upper==["p","q"] && !close().complete
    rows=[Dict("x"=>1,"y"=>2,"v"=>3),Dict("x"=>1,"y"=>4,"v"=>5)]
    prove(keys;kwargs...)=T.projection_proof(rows,keys,["v"];reads=["range"],kwargs...)
    @test prove(["x"];closed=true).witness==(1,2,"v")
    @test prove(["y"]).truth==T.unknown_truth
    @test prove(["y"];closed=true).truth==T.proven
    @test T.projection_proof(rows,["y"],["v"];closed=true).truth==T.unknown_truth
end

@testset "真假值不能与整数角色合并" begin
    T=TddESCat
    idx=T.AssociationOrders()
    a=T.order_value(:set,"a",[1])
    b=T.order_value(:set,"b",[1])
    T.revise_order!(idx,"first",a,Dict("x"=>false))
    T.revise_order!(idx,"second",b,Dict("x"=>0))
    pair()=T.query_orders(idx,[(;value=a),(;value=b)])
    @test isempty(pair().rows)
    T.revise_order!(idx,"second",b,Dict("x"=>false))
    @test only(pair().rows)["x"]===false
    @test T.constraint_truth(Dict{String,Any}("a"=>true,"b"=>1),(:equal,"a","b"))==T.disproven
    @test T.projection_proof([Dict{String,Any}("x"=>0),Dict{String,Any}("x"=>false)],String[],["x"];
        closed=true,reads=["e"]).truth==T.disproven
end
