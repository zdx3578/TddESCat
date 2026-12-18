using Test, TddESCat

@testset "普通证明丢失、重登记、更新与恢复" begin
    T=TddESCat
    restore(g)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
    g=T.DependencyIndex()
    function install!(idx;audience="door",reads=["body"],proofs=["clock"])
        T.register_consumer!(idx,"answer",(;kind=:threshold,audience);reads,proofs)
    end
    install!(g)
    T.track_reads!(g,"command",["answer"])
    @test g.readers["clock"]==Set(["answer"])
    @test only(T.affected_by(g;changed=["clock"])).origin.audience=="door"
    @test T.invalidate_dependents!(g,["clock"])==["answer","clock","command"]
    serial=g.generation
    for idx in (g,restore(g))
        install!(idx)
        @test idx.generation==serial && "answer" in idx.invalid
        install!(idx;audience="new")
        @test "answer" in idx.invalid
        install!(idx;reads=["body","other"])
        @test "answer" in idx.invalid
        install!(idx;proofs=String[])
        @test "answer" in idx.invalid
        T.track_reads!(idx,"late",["answer"])
        @test "late" in idx.invalid
        install!(idx;proofs=["new-clock"])
        @test "answer" ∉ idx.invalid && "command" in idx.invalid && "late" in idx.invalid
        @test !haskey(idx.readers,"clock")
        @test T.dependency_proof_status(idx,"answer",idx.owners["answer"],_ -> true)==:preserved
        T.forget_consumer!(idx,"answer")
        @test !haskey(idx.readers,"new-clock")
    end
    # Restore old flat evidence without a posting for its separate proof.
    legacy=T.DependencyIndex()
    install!(legacy)
    delete!(legacy.readers,"clock")
    push!(legacy.invalid,"clock")
    @test "answer" in restore(legacy).invalid
    damaged=T.DependencyIndex()
    install!(damaged)
    T.track_reads!(damaged,"queued",["answer"])
    delete!(damaged.readers,"body")
    @test Set(["answer","queued"])<=restore(damaged).invalid
    T.register_consumer!(damaged,"reader",(;kind=:test);reads=["v"])
    @test_throws ErrorException T.register_consumer!(damaged,"reader",(;kind=:changed);
        watches=[(;kind=:bad,space="test",pattern=())])
    @test damaged.owners["reader"].origin.kind==:test && "reader" in damaged.readers["v"]
end

@testset "换证后没有外根的环失效，有独立来源的完整替代仍可用" begin
    T=TddESCat
    restore(g)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
    mixed=T.DependencyIndex()
    T.register_consumer!(mixed,"grant",(;kind=:permission,proof_paths=[["reader"]]))
    T.track_reads!(mixed,"command",["grant"])
    T.register_consumer!(mixed,"reader",(;kind=:query);reads=["grant"])
    @test mixed.invalid==Set(["reader","grant","command"])
    for keep in (true,false)
        g=T.DependencyIndex()
        paths=[["root"]]
        reg(id,ps)=T.register_consumer!(g,id,(;kind=:permission,proof_paths=ps))
        reg("a",paths)
        empty!(first(paths))
        @test g.owners["a"].origin.proof_paths==[["root"]]
        reg("b",keep ? [["a"],["backup","version"]] : [["a"]])
        T.track_reads!(g,"tail",["a","b"])
        reg("a",[["b"]])
        @test (isempty(g.invalid))==keep
        empty!(g.invalid)   # older checkpoint omitted this withdrawal
        recovered=restore(g)
        @test recovered.invalid==(keep ? Set{String}() : Set(["a","b","tail"]))
        @test Set(T.invalidate_dependents!(recovered,["version"]))==
            (keep ? Set(["version","a","b","tail"]) : Set(["version"]))
    end
end

@testset "公开关系的空读、原始分支和实际控制许可沿依赖传播" begin
    T=TddESCat
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"empty-read",
        "sorts"=>Dict{String,Any}[Dict("id"=>"Integer")],"operators"=>Dict{String,Any}[])
    scope=T.RelationScope("episode","before","exact","visible","before")
    columns=[("Integer","before")]
    ev=T.RelationEvaluation(scope,Dict("a"=>1,"b"=>2),3)
    graph=ev.dependencies
    atom=T.relation_atom!(sig,"role",columns).term
    absent=T.evaluate_relation(atom,ev,sig;slots=["SceneBefore"],consumer="query")
    @test isempty(absent.rows) && !absent.domain_complete
    d=(;owner=:relation,identity="goal")
    use=(;definition=d,scope=T.response_digest(d),grant=nothing,question="deliver",
        before_ref="before",training=["sample"])
    event=Dict("sequence"=>2,"response_blob"=>"blob")
    proof_paths=[(;reads=["query","validated"])]
    evidence=(;scope=use.scope,event="validation",group="outside",status=:supported,source_outside=true,proof_paths)
    grant=T.apply_control_evidence!(graph,use,evidence,event;changes=nothing,learn=true).admitted
    @test T.active_control_grant(graph,use.scope)==grant
    T.track_reads!(graph,"dispatch",[use.scope])
    T.register_consumer!(graph,"independent",(;kind=:consumer,proof_paths=[["query"],["external"]]))
    T.observe_relation!(ev,"other",columns,[(2,)];event_reads=["b"],domain_complete=true)
    @test isempty(graph.invalid)
    T.observe_relation!(ev,"role",columns,[(1,)];event_reads=["a"],domain_complete=true)
    @test Set(["query",use.scope,"dispatch"])<=graph.invalid && "independent" ∉ graph.invalid
    @test isnothing(T.active_control_grant(graph,use.scope))
    revised=T.evaluate_relation(atom,ev,sig;slots=["SceneBefore"],consumer="query")
    @test T.relation_member(revised,(1,))==T.proven && "query" ∉ graph.invalid
    @test isnothing(T.active_control_grant(graph,use.scope)) && "dispatch" in graph.invalid
    @test isnothing(T.proposed_control_use(graph,d,["sample"]))
    w1,w2=[T.relation_witness!(ev,"atom",();events=[r]) for r in ("a","b")]
    either=T.relation_witness!(ev,"or",[w1,w2])
    table=T.RelationTable(columns,scope,Dict((1,)=>either),true,false,true,nothing)
    origin=(;kind=:relation_query,scope=T.scope_identity(scope))
    T.register_relation_consumer!(ev,"union",origin,table,Dict())
    T.track_reads!(graph,"after-union",["union"])
    T.withdraw_relation_premises!(ev,["a"])
    @test "query" in graph.invalid && "union" ∉ graph.invalid && "after-union" ∉ graph.invalid
    T.withdraw_relation_premises!(ev,["b"])
    @test Set(["union","after-union"])<=graph.invalid
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(graph))))
    @test restored.invalid==graph.invalid && isnothing(T.active_control_grant(restored,use.scope))
end

@testset "效果失证撤回具体读者，历史反例仍可复算" begin
    T=TddESCat
    k=T.OnlineKnowledge()
    reader=(query="test",definition="program",qualification="instance",status=:supported,operands=NamedTuple[])
    watch=T.effect_dependency_watch(reader.definition,reader.qualification)
    scope=(;context="original")
    origin=(;kind=:effect_adjudication,event="first",query=reader.query,version="v1",scope,
        uses=[(;kind=:question,question="q")],choice=reader,equivalent=NamedTuple[])
    item=(;id="effect",origin,reads=["v1"],watches=[watch])
    T.register_receipt_effect_reads!(k.dependencies,[item])
    T.track_reads!(k.dependencies,"pending",["effect"])
    function feedback!(status,ref)
        k.query_feedback[("program","instance")]=(;event=ref,status)
        only(T.apply_effect_read_impacts!(k,[watch.space=>watch.pattern],Dict("event_id"=>ref,"sequence"=>2)))
    end
    lost=feedback!(:refuted,"counter")
    @test lost.status==:recheck && lost.source=="effect"
    @test k.dependencies.invalid==Set(["effect","pending"])
    @test k.dependencies.owners[lost.id].origin.source=="effect"
    T.register_receipt_effect_reads!(k.dependencies,[item])
    @test "effect" in k.dependencies.invalid
    @test feedback!(:supported,"independent").status==:preserved
    @test k.dependencies.invalid==Set(["pending"])
    T.invalidate_dependents!(k.dependencies,["v1"])
    @test feedback!(:supported,"again").status==:recheck
    @test "effect" in k.dependencies.invalid
end

@testset "投影丢掉的原值和全体替代来源在连接复用时仍须相符" begin
    T=TddESCat
    scope=T.RelationScope("episode","before","exact","visible","before")
    ev=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    cols=fill(("Integer","before"),2)
    atom(k)=T.relation_witness!(ev,"atom",();detail=k)
    left=T.RelationTable(cols,scope,Dict((1,2)=>atom("first"),(1,3)=>atom("second")),true,false,true,nothing)
    right=T.RelationTable(cols,scope,Dict((2,4)=>atom("x"),(3,4)=>atom("y")),true,false,true,nothing)
    layout=Dict("shared"=>[(1,0)],"output"=>[0,3],"distinct"=>Tuple{Int,Int}[])
    l,r=collect(left.rows),collect(right.rows)
    pairs=T.indexed_join_pairs([(row[2],) for (row,_) in l],[(row[1],) for (row,_) in r])
    run(old)=T.maintain_join_proofs(ev,left,right,layout,cols,l,r,pairs,old)
    first=run(nothing)
    id=first.table.rows[(1,4)]
    @test run(first.state).delta.retained_outputs==1
    node=ev.witnesses[id]
    and_id=firstindex(node["parents"])
    pair_id=node["parents"][and_id]
    pair=ev.witnesses[pair_id]
    ev.witnesses[pair_id]=merge(pair,Dict("detail"=>[pair["detail"][1:3]...,(1,9,9,4)]))
    @test_throws "Relation witness digest collision" run(first.state)
    ev.witnesses[pair_id]=pair
    ev.witnesses[id]=merge(node,Dict("parents"=>[pair_id]))
    @test_throws "Relation witness digest collision" run(first.state)
    ev.witnesses[id]=node
    @test T.same_relation(run(first.state).table,first.table)
end

@testset "必需证据和计划边闭合的无根环立即失效，旧检查点同样重核" begin
    T=TddESCat
    restore(g)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
    for mode in (:flat,:proof,:plan)
        function bind!(g,id,source)
            mode==:flat && return T.register_consumer!(g,id,(;kind=:flat);reads=[source])
            mode==:proof && return T.register_consumer!(g,id,(;kind=:flat);proofs=[source])
            return T.track_reads!(g,id,[source])
        end
        g=T.DependencyIndex()
        bind!(g,"self","self")
        @test g.invalid==Set(["self"])
        empty!(g.invalid)
        @test restore(g).invalid==Set(["self"])
        g=T.DependencyIndex()
        T.register_consumer!(g,"safe",(;kind=:permission,proof_paths=[["a"],["independent"]]))
        T.track_reads!(g,"safe-plan",["safe"])
        bind!(g,"a","b")
        T.track_reads!(g,"plan",["a"])
        @test isempty(g.invalid)
        bind!(g,"b","a")
        @test g.invalid==Set(["a","b","plan"])
        empty!(g.invalid)
        checkpoint=restore(g)
        @test checkpoint.invalid==Set(["a","b","plan"])
        T.invalidate_dependents!(checkpoint,["independent"])
        @test Set(["safe","safe-plan"])<=checkpoint.invalid
    end
end
