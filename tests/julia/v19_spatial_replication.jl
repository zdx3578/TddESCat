using Test, TddESCat

@testset "普通相邻帧另证完整位移，不借 RESET 或同组增信" begin
    T=TddESCat
    role=T.ColorCell[(0,0,0x01),(0,1,0x02)]
    function stage(x,id;blocked=false)
        f=zeros(UInt8,4,10)
        f[2:3,x+1]=[0x01,0x02]
        blocked && (f[2,x+3]=0x03)
        T.PublicObservation("g","run",[f],"NOT_FINISHED",0,2,Dict("id"=>id),[1,2],false)
    end
    first,middle,lastobs,answer=stage(1,1),stage(3,2),stage(5,2),stage(7,2)
    action=middle.action
    rows=Dict(ref=>Dict{String,Any}("event_id"=>ref,"before_ref"=>prior,"sequence"=>k,
        "action"=>Dict("id"=>id),"completion"=>"confirmed","response_blob"=>"blob")
        for (k,(ref,prior,id)) in enumerate([("reset","",0),("a","reset",1),("b","a",2),("c","b",2),("d","c",2)]))
    samples=Dict("a"=>first,"b"=>middle,"c"=>lastobs)
    t=(;role,orientations=(),binding=(point=(5,1),orientation=1),destination=(7,1),orientation=nothing,signal=nothing)
    d=(;owner=:spatial,action,context=T.control_use_context(lastobs),target=t,ports=())
    index=T.DependencyIndex()
    u=merge(T.proposed_control_use(index,d,["a","reset","b","c"]),
        (;before_ref="c",question="q",cutoff=4,ports=NamedTuple[],participation=:dispatch))
    proof(x=u)=T.replicated_spatial_transition(x,r->rows[r],e->samples[e["event_id"]])
    p=proof()
    @test p.witnesses==["b","c"] && p.reads==["a","b","c"]
    @test p.delta==(2,0) && p.boundary=="reset"
    @test isnothing(proof(merge(u,(training=["reset","b","c"],))))
    samples["b"]=stage(1,2)
    @test isnothing(proof())
    samples["b"]=middle
    samples["a"]=stage(1,1;blocked=true)
    @test proof().witnesses==["c"]
    samples["a"]=first
    groups=Dict("a"=>"A","b"=>"B","c"=>"C","d"=>"D")
    use=merge(u,(replication=p,))
    settle(i,g,contract=use)=T.settle_control_uses!(i,[contract],lastobs,answer,rows["d"],4,g;
        learning_changes=NamedTuple[])["q"]
    @test isnothing(settle(deepcopy(index),groups,u).admitted)
    @test isnothing(settle(deepcopy(index),merge(groups,Dict("d"=>"C"))).admitted)
    @test isnothing(settle(deepcopy(index),filter(x->x.first!="a",groups)).admitted)
    @test_throws ErrorException settle(deepcopy(index),groups,merge(u,(replication=merge(p,(reads=["b","c"],)),)))
    r=settle(index,groups)
    @test r.source_outside && !isnothing(r.admitted) && !isnothing(r.replication_proof)
    @test settle(index,groups)==r
    for source in ("reset","a","b","c","d")
        @test use.scope in T.invalidate_dependents!(deepcopy(index),[source])
    end
end
