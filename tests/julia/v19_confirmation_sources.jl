using Test, TddESCat

@testset "缺组、别名、授予和本次动作对象必须分别过关" begin
    T=TddESCat
    groups=Dict("a"=>"one","b"=>"two","repeated"=>"two","c"=>"three","missing"=>nothing)
    for (event,refs,verdict) in (("b",["a"],:separate),("b",["a","repeated"],:overlap),
            ("b",["a","missing"],:unknown),("absent",String[],:unknown),("b",String[],:unknown),
            ("missing",["missing"],:overlap),("b",["repeated","absent"],:overlap))
        proof=T.assess_source_independence(groups,event,refs)
        @test proof.status==verdict
        @test T.outside_confirmation_sources(groups,event,refs)==(verdict==:separate)
    end
    @test T.assess_source_independence(groups,"missing",["a","a","absent"]).missing==["absent","missing"]
    @test !T.outside_confirmation_sources(nothing,"b",["a"])
    @test !T.outside_confirmation_sources(groups,"b",(r for r in String[]))
    for routed in (false,true)
        batch=T.receipt_sources(groups,"b";routing=routed)
        @test !T.outside_confirmation_sources(batch,"b",String[])
        @test !T.outside_confirmation_sources(batch,"b",())
        @test length(batch.proofs)==1 && only(batch.proofs).status==:unknown
        @test T.outside_confirmation_sources(batch,"b",["a"])
    end
    event=Dict("event_id"=>"b","before_ref"=>"a","action"=>Dict("id"=>1),"response_blob"=>"blob")
    grant=(event="c",group="three")
    required=(unit="object",version="v1",source="origin",scope="binding",action=event["action"],
        before_ref="a",missing=false)
    reader="action-object-read/"*T.semantic_hash(["b","alias",required.unit,required.version])
    row=(;question="alias",event="b",group="two",result="supported",source_outside=true,
        required.source,required.version,required.scope,required.action,missing=String[],consumer=reader)
    origin=(;kind=:action_object_interpretation_read,row.question,row.event,response_blob="blob",
        row.version,required.unit,row.source,row.scope,row.result)
    index=(owners=Dict(reader=>(;origin,reads=["v1"])),invalid=Set{String}())
    function paths(stability,g=grant;training=["a"])
        use=(;question="main",grant=merge(g,(id="grant",)),before_ref="a",training=["a"],
            definition=(target=(;),ports=()))
        alias=merge(use,(;question="alias",object_requirement=required,training))
        rows=[(;use,replay=false),(;use=alias,replay=false)]
        return T.control_proof_paths(index,rows,event,groups,(rows=stability,))
    end
    ok(s,g=grant)=!isempty(paths([s],g))
    proofs=paths([row])
    @test Set(p.question for p in proofs)==Set(["main","alias"])
    @test all(p->issubset(["v1",reader,"grant","c","a","b"],p.reads),proofs)
    @test isempty(paths([row];training=["missing"]))
    @test isempty(paths([row];training=["repeated"]))
    @test isempty(paths([row,row]))
    @test isempty(paths(NamedTuple[]))
    push!(index.invalid,reader)
    @test !ok(row)
    delete!(index.invalid,reader)
    @test !ok(merge(row,(missing=["one-port"],)))
    @test_throws ErrorException ok(merge(row,(group="one",)))
    @test ok(row)
    @test !ok(row,(event="repeated",group="two"))
    @test !ok(row,(event="c",group="one"))
    @test !ok(merge(row,(result="unread",)))
    @test !ok(merge(row,(result="refuted",)))
    @test !ok(merge(row,(source_outside=false,)))
    @test_throws ErrorException ok(merge(row,(event="a",)))
    agenda=T.RelationAgenda()
    merge!(agenda.confirmation_groups,Dict(1=>nothing,2=>"x",3=>"x",4=>"y"))
    @test T.known_trial_groups(agenda,1:4)==Set(["x","y"])
    @test !T.distinct_trial_groups(agenda,[1,2,4])
    @test !T.distinct_trial_groups(agenda,[2,3])
    @test T.distinct_trial_groups(agenda,[2,4])
end
