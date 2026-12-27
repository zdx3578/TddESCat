using TddESCat, Test

@testset "最终命令的阶段使用与旁读，空构造仍可结算" begin
    T=TddESCat
    cmd=(6,1,0)
    action=Dict("id"=>6,"x"=>1,"y"=>0)
    scope=(;before="B",command=cmd)
    row=(;definition="program",admission="grant",old=1,value=2,
        phase=(;kind="indexed",index=0),cells=[(1,0,1)])
    empty=merge(row,(;definition="empty",cells=Tuple{Int,Int,Int}[]))
    other=merge(row,(;definition="other",admission=nothing))
    trace=(;parts=[row,empty,other])
    response=(;scope,seal="paid",trace)
    call=(;command=cmd,proposed=true,response)
    menu=(;calls=[merge(call,(;command=(6,0,0))),call])
    event=Dict("event_id"=>"E","before_ref"=>"B","action"=>action)
    outcome=(;seal="paid",judgment=(;event="E",seal="paid",boundary="continuous"),
        parts=[(;definition=p.definition,status=isempty(p.cells) ? "no_targets" : "supported",
            wrong=Tuple{Int,Int}[]) for p in trace.parts])
    index=(;owners=Dict(),)
    for (primary,served,role) in [(false,false,"same_command"),(false,true,"shared_experiment"),
                                    (true,true,"primary_experiment")]
        d=Dict{String,Any}("scoped_use_version"=>5,"action"=>action,"before_ref"=>"B",
            "scoped_uses"=>T.freeze_scoped_uses((),(),(),()),
            "effect_invention"=>T.bind_effect_menu(menu,action;primary,served))
        T.finalize_scoped_uses!(d,index)
        use=d["scoped_uses"]
        @test isempty(use.constructed) && isempty(use.services)
        @test [a.role for a in use.applications]==[role,"same_command"]
        @test all(a->a.reader=="phase",use.applications)
        @test allunique(a.id for a in use.applications)
        @test T.finalize_scoped_uses!(d,index)["scoped_uses"]==use
        facts=T.scoped_program_receipts(d,event,nothing,outcome,nothing,nothing)
        @test [r.status for r in facts]==["supported","supported"]
        @test_throws ErrorException T.scoped_program_receipts(d,event,nothing,nothing,nothing,nothing)
        @test_throws ErrorException T.scoped_program_receipts(d,event,nothing,
            merge(outcome,(;seal="foreign")),nothing,nothing)
        @test_throws ErrorException T.finalize_scoped_uses!(merge(d,Dict("action"=>Dict("id"=>1))),index)
        @test_throws ErrorException T.finalize_scoped_uses!(merge(d,Dict("before_ref"=>"changed")),index)
        @test_throws ErrorException T.finalize_scoped_uses!(merge(d,Dict("scoped_history"=>["new"])),index)
        restored=T.parse_json(T.JSON.json(d))
        @test T.parse_json(T.JSON.json(T.scoped_applications(restored)))==restored["scoped_uses"]["applications"]
    end
end

@testset "最终组合按程序、作用端口及事前来源结算，不借用旁路预测" begin
    T=TddESCat
    A=T.AdjacentEffects
    cmd=(6,1,0)
    action=Dict("id"=>6,"x"=>1,"y"=>0)
    prior=(;frames=[[4 1 1]])
    final=(;frames=[[4 2 1]])
    event=Dict{String,Any}("sequence"=>3,"event_id"=>"E","before_ref"=>"B","action"=>action,
        "completion"=>"confirmed","response_blob"=>"bytes")
    endpoint=[(1,0,1,2)]
    sources=["s1","s2"]
    rules=[(;dependencies=sources),(;dependencies=sources),(;dependencies=["s3"])]
    @test A.read_quotient_sources!(String[],rules)==["s1","s2","s3"]
    scope=(1,:point,-1,-1)
    axes=((:relative_cell,:click,(1,0),Dict(4=>1,6=>1)),)
    reading=(scope,:click,axes,(1,),[(0,0,-1,2)])
    other=(scope,:click,((:click,:identity,nothing),),(1,),last(reading))
    different=(scope,:click,axes,(1,),[(0,0,-1,256)])
    candidates=[(;reading,sources,verified=true),(;reading=other,sources=["s3"],verified=true),
        (;reading=different,sources=["s4"],verified=false)]
    members=[(;scope,sites=[(1,0)],observed=1,value=2,candidates),
        (;scope,sites=[(2,0)],observed=1,value=1,
            candidates=[(;reading=different,sources,verified=true)])]
    projections=[(;identity=((1,2),:click,axes,(1,),[(0,0,1,2)]),rule=first(rules))]
    report=(;admitted=true,edits=endpoint,confirmed=projections,members)
    memory=(;quotient=(;predictions=Dict(cmd=>report)))
    q=(;applied=[1,2],confirmed=1,enabled=true)
    forecast=(;command=cmd,edits=[(0,1,0,1,2)],reads=["s1","s2","s3","s4"],
        expects_empty=false,quotient=q)
    route=(;target=forecast.edits,proposal=cmd,baseline=(6,0,0),changed=true,quotient=(;))
    adjacent=(;before="B",adopted=true,forecast,route)
    d=Dict{String,Any}("scoped_use_version"=>5,"action"=>action,"before_ref"=>"B",
        "scoped_uses"=>T.freeze_scoped_uses((),(),(),()),"question_contracts"=>[],"adopted_proofs"=>[],
        "adjacent_effect"=>adjacent)
    k=T.OnlineKnowledge()
    T.finalize_scoped_uses!(d,k.dependencies;memory)
    frozen=d["scoped_uses"]
    @test length(d["quotient_bindings"])==3
    @test length(frozen.applications)==4
    @test [r.role for r in frozen.applications]==[fill("selected_experiment",3)...,"prediction"]
    @test frozen.applications[2].question==frozen.applications[3].question
    @test frozen.applications[2].definition!=frozen.applications[3].definition
    @test frozen.applications[2].binding!=frozen.applications[3].binding
    serialized=T.parse_json(T.JSON.json(d))
    @test T.check_scoped_dispatch(serialized,d)==5
    @test T.parse_json(T.JSON.json(T.scoped_applications(serialized)))==serialized["scoped_uses"]["applications"]
    disturbed=deepcopy(serialized)
    disturbed["quotient_bindings"][2]["active"][1]["sources"]=["s3"]
    @test_throws ErrorException T.verify_program_dispatch(disturbed)
    @test_throws ErrorException T.check_scoped_dispatch(disturbed,d)
    disturbed["quotient_bindings"][2]["active"][1]["sources"]=["unread"]
    @test_throws ErrorException T.scoped_applications(disturbed)
    drop=deepcopy(serialized)
    pop!(drop["quotient_bindings"])
    @test_throws ErrorException T.scoped_applications(drop)
    changed=deepcopy(serialized)
    changed["adjacent_effect"]["forecast"]["edits"]=[[0,2,0,1,7]]
    @test all(row->row.role=="replaced",T.scoped_applications(changed))
    verdict=(;status="settled",exact=true)
    closed=T.scoped_program_receipts(d,event,(;status="reset"),nothing,prior,final)
    @test all(row->row.status=="unreadable",closed)
    results=T.scoped_program_receipts(d,event,merge(verdict,(;exact=false)),nothing,prior,(;frames=[[4 2 7]]))
    @test [r.status for r in results]==["refuted","supported","supported","refuted"]
    function settle(after,observed)
        T.settle_scoped_uses!(k,d,(),(),(),event,Dict(),(;event="E",questions=()),Dict(),();
            adjacent=observed,before=prior,after)
    end
    first_payment=settle(final,verdict)
    @test length(first_payment.applications)==4
    @test all(r->r.status=="supported",first_payment.applications)
    @test isempty(first_payment.facts) && isempty(first_payment.services)
    @test settle(final,verdict)==first_payment
    @test_throws ErrorException settle((;frames=[[4 2 7]]),merge(verdict,(;exact=false)))
    mktempdir() do base
        T.with_run(joinpath(base,"session")) do store
            cmdname="c000000003"
            dp=T.store_path(store,"decisions",cmdname*".json")
            cp=T.store_path(store,"checks",cmdname*".json")
            T.atomic_json(dp,d)
            seal=Dict("decision_sha256"=>T.content_hash_file(dp))
            paid=merge(event,Dict("command_ref"=>cmdname,"dispatch"=>seal))
            restart=T.OnlineKnowledge()
            pay=T.settle_scoped_uses!(restart,d,(),(),(),paid,Dict(),(;event="E",questions=()),Dict(),();
                adjacent=verdict,before=prior,after=final)
            record=Dict{String,Any}("event_ref"=>"E","scoped_settlement"=>pay,"adjacent_effect"=>verdict)
            T.atomic_json(cp,record)
            closure=(;verdicts=Dict{String,Any}(),unfinished=Dict("E"=>true))
            service=(;receipts=Set(["E"]))
            state=(;knowledge=restart,service,intervention_closure=closure)
            reset=Dict{String,Any}("sequence"=>2,"event_id"=>"B","before_ref"=>nothing,
                "action"=>Dict("id"=>0),"command_ref"=>"c000000002")
            sources=[(;event=reset,observation=prior),(;event=paid,observation=final)]
            verify(view,entries=sources;frozen=false)=T.verify_scoped_prefix(store,view,entries,3;frozen,version=5)
            @test verify(state)==1
            @test verify((;knowledge=T.OnlineKnowledge(),service,intervention_closure=closure);frozen=true)==1
            copy_index=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(restart.dependencies))))
            restored=merge(state,(;knowledge=(;dependencies=copy_index)))
            @test verify(restored)==1
            @test_throws ErrorException verify(restored,sources[2:2])
            @test_throws ErrorException verify(restored,[sources;last(sources)])
            @test_throws ErrorException verify(restored,[first(sources),(;event=paid,observation=(;frames=[[4 2 7]]))])
            damaged=T.read_json(cp)
            damaged["scoped_settlement"]["applications"][1]["status"]="refuted"
            T.atomic_json(cp,damaged)
            @test_throws ErrorException verify(restored)
            T.atomic_json(cp,record)
            @test verify(restored)==1
            T.atomic_json(dp,disturbed)
            @test_throws ErrorException verify(restored)
        end
    end
    if !isempty(ARGS)
        T.atomic_json(only(ARGS),(;decision=d,event,check=(;adjacent_effect=verdict),
            frames=[(;frame=[[[4,1,1]]]),(;frame=[[[4,2,1]]])],payment=first_payment))
    end
end
