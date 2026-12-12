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
