module WindowRoutingTests
using TddESCat, Test, Random
const T=TddESCat
const N=T.NativeActionCategory
function slot(id,ws,ds;kind="purpose",scope="s",missing=false,pressure=true)
    (;id,groups=ws,domains=Set(ds),kind,scope,missing,pressure,
     ready=pressure && !missing && !isempty(ws))
end
@testset "原始证据分组、同用途偏序和待执行窗口" begin
    rng=MersenneTwister(61)
    cases=[begin
        [slot(j,unique(rand(rng,1:6,rand(rng,0:6))),rand(rng,1:4,rand(rng,1:6)),
              scope=rand(rng,1:2),kind=rand(rng,1:2),missing=rand(rng)<0.12,pressure=rand(rng)<0.87) for j in 1:n]
    end for n in rand(rng,1:26,150)]
    reference=T.residual_request_order.(cases)
    demands=[[Tuple(rand(rng,Bool,width)) for _ in 1:rand(rng,1:22)] for width in repeat([2,6],55)]
    baseline=T.window_demand.(demands)
    N.with_backend(N.contract()) do
        for (sample,expected) in zip(cases,reference)
            @test T.residual_request_order(sample)==expected
        end
        for (sample,expected) in zip(demands,baseline)
            @test T.window_demand(sample)==expected
        end
        tasks=[(true,false),(false,false),(true,true),(true,true)]
        @test T.window_demand(tasks)==(3,[2,1,0,7])
        tasks[1]=(true,true)
        @test T.window_demand(tasks)==(1,[0,1,7,7])
        a=slot(1,["g1"],[1])
        b=slot(2,["g1","g2"],[1,2])
        @test T.residual_request_order([a,b])==([2,1],[(1,2)])
        @test T.residual_request_order([a,slot(2,["g2","g2"],[1])])==([1,2],[])
        @test T.residual_request_order([a,slot(2,["g1","g2"],[2])])==([1,2],[])
        @test T.window_demand([])==(0,Int[])
        @test T.residual_request_order([])==(Int[],Tuple{Int,Int}[])
        obs=(game_id="g",levels_completed=2,frames=[zeros(Int,2,2)])
        scope=T.trial_domain(obs)
        rows=[(;event,residuals=[(window="final",phase=1,old=1,new=2)],qualifications=[]) for event in ["e","f","dup"]]
        groups=Dict("e"=>"1","f"=>"2","dup"=>"1")
        make(id,events)=(;id,window="w",question=id,catalog="c",scope,owner="construction",source=(;kind="conflict",events))
        pending=(;pending_requests=[make("a",["e","dup"]),make("b",["e","f"])])
        routed,proof=T.route_window_requests(pending,rows,T.diagnosis_pressure(rows),groups,"w")
        @test proof.ordered==["b","a"]
        # A restart rehydrates only source-linked residual domains. The
        # next window can contain no residuals of its own.
        saved,snapshot=T.route_window_requests(pending,rows,T.diagnosis_pressure(rows),groups,"w";
            previous=Dict())
        @test snapshot.version==2 && snapshot.ordered==["b","a"]
        restored=T.parse_json(T.JSON.json(saved))
        history=restored["construction_evidence"]
        live=(;pending_requests=sort(restored["pending_requests"];by=x->x["id"]))
        replay(g)=T.route_window_requests(live,NamedTuple[],T.diagnosis_pressure(NamedTuple[]),g,"next";previous=history)
        again,report=replay(groups)
        @test report.ordered==["b","a"] && report.moves==snapshot.moves
        @test again.construction_evidence==history
        @test last(replay(Dict("e"=>"1","dup"=>"1"))).ordered==["a","b"]
        @test last(replay(Dict("e"=>"1","dup"=>"1","f"=>"1"))).ordered==["a","b"]
        @test last(replay(groups)).ordered==["b","a"]
        @test_throws ErrorException T.route_window_requests(live,rows,T.diagnosis_pressure(rows),groups,"next";
            previous=Dict())
        # A fresh named tuple and a saved JSON array represent the same scope.
        mixed=(;pending_requests=[first(live.pending_requests),merge(make("d",["u","v"]),(;window="next"))])
        fresh=[merge(rows[i],(;event=event)) for (i,event) in pairs(["u","v"])]
        active=merge(groups,Dict("u"=>"3","v"=>"4"))
        later,order=T.route_window_requests(mixed,fresh,T.diagnosis_pressure(fresh),active,"next";previous=history)
        @test order.ordered==["d","a"] && Set(keys(later.construction_evidence))==Set(["a","d"])
        @test_throws ErrorException T.route_window_requests(live,rows,T.diagnosis_pressure(rows),groups,"next";
            previous=merge(history,Dict("a"=>Dict("unrelated"=>nothing))))
        bank=(;queue=["a","b"],tasks=Dict(id=>(;front=(;catalog="c"),domain=scope) for id in ["a","b"]))
        req=T.parse_json(T.JSON.json(routed.pending_requests))
        selected()=T.active_window_construction_request(req,(;constructions=bank),obs)
        req[1]["catalog"]="expired"
        @test selected()["id"]=="a"
        req[1]["catalog"]="c"
        feedback=Ref{Any}(nothing)
        @test T.window_construction_slice(bank,selected(),feedback)=="b"
        @test feedback[].status=="construction_slice_reordered"
        @test selected()["id"]=="a"
        @test_throws ErrorException T.route_window_requests((;pending_requests=[first(pending.pending_requests),first(pending.pending_requests)]),
            rows,T.diagnosis_pressure(rows),groups,"w")
    end
end
end
