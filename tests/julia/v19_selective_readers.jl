using Test, TddESCat

@testset "候选读取保留谓词、别名来源和未决争议，按需展开身份" begin
    T=TddESCat
    claims=T.ProjectedClaims()
    first=(definition="a",channel="count",predicate="true-head",guard="proven",
        value=0,holds=true,semantics=:sufficient,reads=["common"])
    unresolved=merge(first,(definition="u",predicate="unknown-head",guard="unknown_truth",
        holds=nothing,semantics=:total))
    push!(claims,first)
    T.append_alias!(claims,1,T.DeclarationAlias("b","qualification","ref",nothing,["extra"],String[]))
    push!(claims,unresolved)
    raw=collect(claims)
    # No restoration recipe here. Any accidental identity read will fail.
    claims.pending=(branches=[(predicate="true-other",truth=T.proven),
        (predicate="unknown-other",truth=T.unknown_truth)],missing=3)
    group=(;claims,choice=(model=(id="model",),))
    full=[raw;merge(raw[1],(predicate="true-other",definition="c"));
        merge(raw[2],(predicate="true-other",definition="d"));
        merge(raw[3],(predicate="unknown-other",definition="v"))]
    features=T.frozen_response_features("",[group],())
    @test features==T.frozen_response_features("",[(;claims=full)],())
    @test features.reads==["common","extra"]
    @test features.pre["true-other"]==1
    @test isnothing(features.pre["unknown-other"])
    conflict=(;claims=[merge(first,(predicate="true-other",guard="disproven"))])
    for rows in ((conflict,group),(group,conflict))
        @test isnothing(T.frozen_response_features("",rows,()).pre["true-other"])
    end
    expected=Dict("count"=>0)
    @test !T.projected_claims_covered([(;expected)],claims)
    @test T.disputed_control_channels([(;expected)],[group])==Set(["count"])
    @test isnothing(T.compatible_frame_projection((),expected,zeros(UInt8,2,2);forecasts=[group]).choice)
    target(id,n)=Dict("kind"=>"effect","id"=>id,"domain"=>collect(1:n))
    declarations=NamedTuple[group,conflict]
    for (id,n,controls,keep) in (("other",2,true,false),("count",1,false,false),
                                ("count",1,true,true),("count",2,false,true))
        view=T.distinction_declarations(declarations,[target(id,n)],controls)
        @test length(view)==1+keep
        @test last(view)===conflict
        keep && @test view[1]===group
    end
    @test T.has_pending_count(claims)
    @test isempty(T.pending_count_recipes(claims))
    T.add_history_reads!(claims,["history"])
    @test T.frozen_response_features("",[group],()).reads==["common","extra","history"]
    claims.pending=merge(claims.pending,(;recipes=nothing))
    @test isempty(T.pending_count_recipes(claims))
    T.add_history_reads!(claims,["late"])
    @test T.frozen_response_features("",[group],()).reads==["common","extra","history","late"]
    @test T.has_pending_count(claims)
end

@testset "电路设计只需输入谓词，仍保留每个别名的独有证据" begin
    T=TddESCat
    claims=T.ProjectedClaims()
    push!(claims,(definition="first",channel="f",predicate="a",guard="proven",reads=["first"]))
    push!(claims,(definition="b",channel="g",guard="disproven",reads=["second"]))
    scope=T.AliasScope(T.SHA.SHA256_CTX(),"suffix")
    for (name,slot,branch) in (("third",1,(predicate="c",guard="disproven")),
                              ("fourth",1,(guard="disproven",)),("fifth",2,nothing))
        T.append_alias!(claims,slot,T.DeclarationAlias(name,scope,scope,nothing,[name],String[],branch))
    end
    raw=collect(claims)
    expected=T.frozen_response_features("",[(claims=raw,)],())
    @test expected.pre==Dict("a"=>nothing,"b"=>0,"c"=>0,"fifth"=>0)
    @test T.frozen_response_features("",[(;claims)],())==expected
    for predicates in (Set{String}(),Set(["a","c"]),Set(["b","fifth","unused"]))
        restricted=T.frozen_response_features("",[(;claims)],();predicates)
        @test restricted.pre==filter(p->first(p) in predicates,expected.pre)
        @test restricted.reads==sort(["first","second","third","fourth","fifth"])
        @test restricted.post==expected.post
    end
    # A consumer that needs the identities and channel checks still sees them.
    checks=[(event="e",definition="fifth",channel="g",actual=2)]
    @test T.frozen_response_features("e",[(;claims)],checks)==
        T.frozen_response_features("e",[(claims=raw,)],checks)
    @test collect(claims)==raw
end

@testset "重复引用只合并冻结来源，条件改绑和冲突仍按声明读取" begin
    T=TddESCat
    claims=T.ProjectedClaims()
    push!(claims,(definition="base",channel="left",predicate="plain",guard=T.proven,reads=["first"]))
    push!(claims,(definition="other",channel="right",guard=T.disproven,reads=["second"]))
    shared=["shared","shared"]
    alternative=copy(shared)
    scope=T.AliasScope(T.SHA.SHA256_CTX(),"suffix")
    function alias(name,slot,reads,branch=nothing)
        a=T.DeclarationAlias(name,scope,scope,nothing,reads,String[],branch)
        T.append_alias!(claims,slot,a)
    end
    alias("left",1,shared,(predicate="p",))
    alias("right",2,shared,(predicate="p",))
    alias("same",1,["same-source"],(predicate="p",))
    alias("one",1,alternative,(predicate="q",))
    alias("second",1,shared,(predicate="q",guard=T.disproven))
    alias("again",1,("tuple-source",),(predicate="q",))
    alias("flip",1,shared,(guard="disproven",))
    alias("unknown",2,shared,(predicate="s",guard=nothing))
    alias("plain-body",1,shared)
    alias("default-a",2,shared)
    alias("default-b",2,["extra"])
    function compare(groups)
        raw=[(;claims=collect(g.claims)) for g in groups]
        for predicates in (nothing,Set(["q","s","default-b"]),Set{String}())
            @test T.frozen_response_features("",groups,();predicates)==
                  T.frozen_response_features("",raw,();predicates)
        end
        T.frozen_response_features("",groups,())
    end
    group=(;claims)
    original=compare([group])
    @test original.reads==["extra","first","same-source","second","shared","tuple-source"]
    @test all(isnothing(original.pre[id]) for id in ("plain","p","q","s"))
    @test original.pre["default-a"]==original.pre["default-b"]==0
    push!(alternative,"new")
    push!(shared,"history")
    @test compare([group]).reads==sort([original.reads;"new";"history"])
    @test "new" ∉ original.reads
    # The same slot number in a different projection can have another guard.
    replacement=T.ProjectedClaims()
    push!(replacement,(definition="b",channel="left",predicate="b",guard=T.disproven,reads=String[]))
    T.append_alias!(replacement,1,T.DeclarationAlias("a",scope,scope,nothing,shared,String[],(predicate="first-seen",)))
    alias("a",1,shared,(predicate="first-seen",))
    for rows in ([group,(claims=replacement,)],[(claims=replacement,),group])
        @test isnothing(compare(rows).pre["first-seen"])
    end
end
