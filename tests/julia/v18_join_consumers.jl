using Test, TddESCat

@testset "守卫只返回本次所选表达式的连接和计数读者" begin
    T=TddESCat
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"observed-guard-v1",
        "operators"=>Dict{String,Any}[],"sorts"=>Dict{String,Any}[])
    query=T.relation_condition!(sig,4,1)
    compiled=T.prepare_relation_query(query.term,sig;slots=["SceneBefore"])
    scope=T.RelationScope("algebra","rows","relations","roles","before")
    env=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    role,color=T.BEFORE_ROLE_COLUMN,T.BEFORE_COLOR_COLUMN
    proof(x)=T.relation_witness!(env,"literal",();detail=x)
    function atom(name,cols,rows)
        sources=Dict{Tuple,String}(r=>proof((name,r)) for r in rows)
        T.install_relation_atom!(env,name,T.RelationTable(cols,scope,sources,true,true,true,proof((name,rows))))
    end
    atom("adjacent-4",[role,role],[("s","a"),("s","b")])
    atom("color-4",[role,color],[("s",0),("a",1),("b",2)])
    reads=NamedTuple[]
    first=T.evaluate_prepared_relation(compiled,env,:observation;count_reads=reads)
    @test Set(keys(first.rows))==Set([("s",)])
    @test length(reads)==1
    link=only(reads)
    @test link.join=="unpriced" && isnothing(link.operation)
    program=T.render_term(query.term)
    @test isempty(T.frozen_count_reads(reads,"rows",program))
    @test isempty(T.frozen_join_reads(reads,"elsewhere",program))
    @test isempty(T.frozen_join_reads(reads,"rows","different"))
    links=T.frozen_join_reads(reads,"rows",program)
    @test only(links)==(;kind="unpriced",operation=nothing,link.request,link.term)
    again=NamedTuple[]
    second=T.evaluate_prepared_relation(compiled,env,:observation;count_reads=again)
    @test T.same_relation(first,second)
    @test T.frozen_join_reads(again,"rows",program)==links
    prior=env.count_workspace[:join_proofs]
    independent=NamedTuple[]
    trial=Base.ScopedValues.with(T.COMPRESSION_TRIAL=>:direct) do
        T.evaluate_prepared_relation(compiled,env,:observation;count_reads=independent)
    end
    @test env.count_workspace[:join_proofs]===prior
    @test T.same_relation(first,trial)
    @test T.frozen_join_reads(independent,"rows",program)==links
end

@testset "守卫折叠来源与依赖闭包可从认知存储还原" begin
    T=TddESCat
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"observed-guard-v1",
        "operators"=>Dict{String,Any}[],"sorts"=>Dict{String,Any}[])
    query=T.relation_condition!(sig,4,1)
    entry=T.relation_definition(query.term,sig)
    ref=entry["stable_id"]
    program=T.render_term(query.term)
    original=T.RelationPredicate([ref],[program],sig,Dict(),T.semantic_hash([ref]),[],[])
    folded="("*ref*" \$0)"
    source=T.semantic_hash([entry,folded])
    active=T.published_relation_predicate(original,
        (;programs=[folded],signature=sig,library=[entry],definitions=[ref],publication=source))
    @test isnothing(original.publication)
    @test T.predicate_meaning(active)==T.predicate_meaning(original)
    wire=T.parse_json(T.JSON.json(T.pack_cognition(active)))
    again=T.unpack_cognition(wire)
    frozen=T.frozen_guard_program(again,only(again.programs))
    @test frozen.publication==source
    @test only(frozen.entries).stable_id==ref
    @test only(frozen.entries).definition==entry["definition"]
    @test frozen.program==folded
    old=only(n for n in wire["nodes"] if n[1]=="struct" && length(n[3])==8)
    pop!(old[3])
    @test isnothing(T.unpack_cognition(wire).publication)
end
