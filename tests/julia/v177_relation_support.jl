using Test,TddESCat
const T=TddESCat

@testset "Withdrawals update support and provenance in the same relation scope" begin
    scope=T.RelationScope("episode","scene","ordinary","bound_action","before")
    sequences=Dict("a"=>1,"b"=>2,"c"=>3,"unrelated"=>4)
    evaluation=T.RelationEvaluation(scope,sequences,5)
    atom(event)=T.relation_witness!(evaluation,"atom",[];events=[event])
    a,b,c=atom.(["a","b","c"])
    either=T.relation_witness!(evaluation,"or",[a,b])
    required=T.relation_witness!(evaluation,"and",[either,c])
    support=T.RelationSupportCache(evaluation)
    holder=Ref{Union{Nothing,T.RelationSupportCache}}(support)
    function cached(id)
        inputs=T.relation_support_inputs(evaluation,support)
        return T.relation_support(evaluation,id;inputs...)
    end
    @test cached(required).events==Set(["a","b","c"])
    shared=support.memo[c]
    T.withdraw_relation_premises!(evaluation,["a"];support_ref=holder)
    @test !haskey(support.memo,either) && !haskey(support.memo,required)
    @test support.memo[c] === shared
    current=cached(required)
    @test current.valid && current.events==Set(["b","c"])
    @test current==T.relation_support(evaluation,required)
    T.withdraw_relation_premises!(evaluation,["unrelated"];support_ref=holder)
    @test cached(required) === current
    T.withdraw_relation_premises!(evaluation,[b];support_ref=holder)
    @test cached(required)==T.relation_support(evaluation,required)==(valid=false,events=Set{String}())
    @test_throws KeyError cached("missing")
    next=T.RelationEvaluation(scope,sequences,6)
    @test_throws ArgumentError T.withdraw_relation_premises!(next,["a"];support_ref=holder)
    @test isempty(next.withdrawn)
end

@testset "Ordinary joins keep the same witnesses after typed definitions are read from JSON" begin
    evaluation=T.RelationEvaluation(T.RelationScope("episode","scene","ordinary","bound_action","before"),
        Dict("left-source"=>1,"right-source"=>2),3)
    columns=fill(("Integer","before"),2)
    T.observe_relation!(evaluation,"left",columns,[(1,7),(2,8)];event_reads=["left-source"],domain_complete=true)
    T.observe_relation!(evaluation,"right",columns,[(1,9),(2,10)];event_reads=["right-source"],domain_complete=true)
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"join-witness",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    left=T.relation_atom!(signature,"left",columns)
    right=T.relation_atom!(signature,"right",columns)
    query=T.relation_join!(signature,left,right;shared=[(0,0)],output=[1,3],distinct=[(1,3)])
    direct=T.evaluate_relation(query.term,evaluation,signature;slots=["SceneBefore"])
    wire=T.parse_json(T.JSON.json(signature))
    empty!(evaluation.expressions)
    restored=T.evaluate_relation(query.term,evaluation,wire;slots=["SceneBefore"])
    @test T.same_relation(direct,restored)
    @test Set(keys(restored.rows))==Set([(7,9),(8,10)])
    @test all(T.relation_support(evaluation,id)==(valid=true,events=Set(["left-source","right-source"]))
        for id in values(restored.rows))

    id=restored.rows[(7,9)]
    saved=evaluation.witnesses[id]
    evaluation.witnesses[id]=merge(saved,Dict("detail"=>[saved["detail"][1:3]...,(1,7,1,10)]))
    empty!(evaluation.expressions)
    @test_throws "Relation witness digest collision" T.evaluate_relation(query.term,evaluation,wire;slots=["SceneBefore"])
end

function replay_control_withdrawals(directory)
    store=T.RunStore(directory)
    seq=Dict("retired-source"=>1,"keep-source"=>2,"second-port"=>3,"counterexample"=>4,"before"=>5)
    capture=T.OperationReceipts((;store,before_ref="before"),ReentrantLock(),Dict(),Set())
    function claim(definition,channel,value,source)
        return (;definition,qualification="qualified-"*definition,channel,value,holds=true,reads=[source])
    end
    first=claim("former-left","left",1,"retired-source")
    second=claim("former-right","right",2,"retired-source")
    next=claim("next-left","left",1,"keep-source")
    other=claim("next-right","right",2,"second-port")
    retired=[(query=q,cause="counterexample") for q in (first,second)]
    expected=Dict("left"=>1,"right"=>2)
    selected=Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
        T.surviving_control_proofs(expected,[next,other],retired,"before",seq)
    end
    @test selected==Dict("left"=>next,"right"=>other)
    capture_paths=readdir(joinpath(directory,"learning","operations");join=true)
    @test length(capture_paths)==2
    for path in capture_paths
        operation=T.read_json(path)
        @test operation["operation"]=="withdraw" && operation["cutoff"]=="before"
        body=operation["body"]
        scope=T.RelationScope("control","before","required_effects","bound_action","before")
        independent=T.RelationEvaluation(scope,seq,6)
        merge!(independent.witnesses,body["nodes"])
        union!(independent.withdrawn,body["withdrawn"])
        for (id,rs) in body["results"]
            from_scratch=T.relation_support(independent,id)
            @test from_scratch.valid==rs["valid"] && from_scratch.events==Set(rs["events"])
        end
    end
    absent=claim("unknown-input","left",1,"unread")
    @test isempty(T.surviving_control_proofs(expected,[absent,other],retired,"before",seq))
    @test isempty(T.surviving_control_proofs(expected,[other],retired,"before",seq))
    T.atomic_json(joinpath(directory,"support-fixture.json"),(;sequences=seq,
        refuted=[["counterexample",[q.definition,q.qualification]] for q in (first,second)],
        adopted=[["before",[q.definition,q.qualification]] for q in (next,other)]))
end

@testset "The ordinary controller delivers the original withdrawal evidence" begin
    if isempty(ARGS)
        mktempdir(replay_control_withdrawals)
    else
        directory=abspath(only(ARGS))
        isempty(readdir(mkpath(directory))) || error("Use a new proof directory")
        replay_control_withdrawals(directory)
    end
end
