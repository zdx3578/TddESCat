using Test,TddESCat

@testset "处理块的词法实例、捕获、剩余能力与端口检查" begin
    T=TddESCat
    dimension=T.DimensionDefinition(:advance,:range,"public-rows";uses=(:filter,))
    op=T.ComputationOperation(dimension,(:name,),:natural;mode=:advance)
    outer=T.computation_instance("outer",op)
    inner=T.computation_instance("inner",op;requires=("outer",))
    other=T.computation_instance("another",op)
    free=T.computation_site(op,("a",);reads=("e",))
    bound=T.computation_site(op,("a",);reads=("e",),instance="outer")
    call=T.computation_block((free,bound),("e",))
    lower(sites;frames=((inner,),),host=(outer,),purpose=:filter,phase=:before,allowed=("e",),returns=())=
        T.lower_computation_requests(sites,frames,host;purpose,phase,allowed,returns)
    code=lower((call,))
    @test code.residual==("outer",)
    @test getproperty.(code.steps,:receiver)==("inner","outer")
    @test lower((free,)).residual==("outer",)
    @test lower((call,)).definition==code.definition
    @test lower((bound,);frames=((inner,other),)).steps[1].receiver=="outer"
    @test_throws ErrorException lower((free,);frames=((inner,other),))
    @test_throws ErrorException lower((call,);frames=((outer,),))
    @test_throws ErrorException lower((free,);host=())
    @test_throws ErrorException lower((free,);frames=(),host=())
    cycle=T.computation_instance("inner",op;requires=("inner",))
    @test_throws ErrorException lower((free,);frames=((cycle,),))
    @test_throws ErrorException lower((call,);purpose=:predict)
    @test_throws ErrorException lower((call,);phase=:final)
    @test_throws ErrorException lower((call,);allowed=())
    @test_throws ErrorException lower((T.computation_block((call,),()),))
    @test_throws ErrorException lower((call,);returns=("inner",))
    @test_throws ArgumentError T.computation_site(op,("a",);accept=:name)
    @test_throws ArgumentError T.computation_site(op,("a",);exit=:name)
    @test_throws ArgumentError T.computation_site(op,(["a"],))
    @test_throws ArgumentError T.computation_context("s",0,1,())
    @test_throws ArgumentError T.computation_context("s",1,[],())
    @test_throws ArgumentError T.ComputationOperation(
        T.DimensionDefinition(:leak,:range,"public-rows";phase=:after),(),:name)
    @test !T.computation_matches(:truth,missing)
    @test !T.computation_matches(:natural,true)
    ports=[(index=0,ref="a",phase="before",source="e",sort="Integer")]
    registry=T.evidence_signature()
    graph=T.open_relation_program([T.Slot(0),T.Slot(0)],ports,registry)
    code=T.lower_open_reads(graph,registry,op,((inner,),),(outer,);purpose=:filter,phase=:before)
    @test length(code.steps)==2
    @test getproperty.(code.steps,:port)==(1,2)
    @test getproperty.(code.steps,:reads)==(("e",),("e",))
    context=T.computation_context(("episode","s"),2,0,("e",))
    @test_throws ErrorException T.step_computation(code,(;context...,rights=()),1)
    @test_throws ArgumentError T.step_computation((;code...,steps=()),context,1)
    @test_throws ArgumentError T.step_computation(code,context,2)
    a,b=T.ComputationClaims(),T.ComputationClaims()
    req=T.begin_computation!(a,code,context;dependencies=("root",))
    stored=T.begin_computation!(b,code,context;dependencies=("root",))
    @test req.key!=stored.key && req.resume===stored.resume
    @test_throws ArgumentError T.resume_computation!(b,code,req,context,"inner",1)
    @test_throws ArgumentError T.wait_computation(req,"",("e",2))
    waitpoint=T.wait_computation(req,"next",("e",2))
    @test waitpoint.request===req && waitpoint.kind=="wait"
    @test_throws ErrorException T.resume_computation!(a,code,req,context,"outer",1)
    @test_throws ArgumentError T.resume_computation!(a,code,req,context,"inner",-1)
    first_reply=T.resume_computation!(a,code,req,context,"inner",1;proof=("p",))
    @test first_reply.status==:delivered && first_reply.step.site.occurrence==2
    retry=T.resume_computation!(a,code,req,context,"inner",1;proof=("p",))
    @test retry.status==:already_delivered && first_reply.step===retry.step
    @test_throws ErrorException T.resume_computation!(a,code,req,context,"inner",2;proof=("p",))
    complete=T.resume_computation!(a,code,retry.step,context,"inner",2)
    @test complete.step==(;kind="done",answers=(1,2))
    @test T.resume_computation!(a,code,retry.step,context,"inner",2;invalid=("p",)).status==:invalidated
    @test T.resume_computation!(a,code,req,context,"inner",1;proof=("p",)).status==:invalidated
    @test T.resume_computation!(b,code,stored,(;context...,version=2),"inner",1).status==:invalidated
    for altered in ((;context...,binding=1),(;context...,scope=("other","s")),(;context...,cutoff=3))
        fresh=T.begin_computation!(b,code,context)
        @test T.resume_computation!(b,code,fresh,altered,"inner",1).status==:invalidated
    end
    fresh=T.begin_computation!(b,code,context)
    @sync begin
        replies=[Threads.@spawn T.resume_computation!(b,code,fresh,context,"inner",1) for _ in 1:4]
        @test count(q->fetch(q).status==:delivered,replies)==1
        @test length(b.open)==1
    end
end

@testset "成员和输出在账本开关两侧都只检查本程序读域" begin
    T=TddESCat
    e=T.RelationEvaluation(T.RelationScope("episode","scene","ordinary","bound_action","before"),Dict("a"=>1),2)
    cols=[("Integer","before")]
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"constraints",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    q=T.relation_atom!(signature,"used",cols)
    program=T.render_term(q.term)
    compiled=T.prepare_relation_query(program,signature;slots=["SceneBefore"])
    observed=(context=e,subjects=Dict(4=>2,8=>3))
    @test T.relation_truth(program,signature,observed,4).verdict==T.unknown_truth
    table=T.observe_relation!(e,"used",cols,[(1,),(2,)];event_reads=["a"],domain_complete=true)
    unused=T.observe_relation!(e,"unused",cols,[(i,) for i in 1:10000];event_reads=["a"],domain_complete=true)
    function check()
        log=NamedTuple[]
        Base.ScopedValues.with(T.RELATION_REQUEST_TRACE=>log) do
            answer=T.relation_truth(program,signature,observed,4)
            @test answer.verdict==T.proven && answer.witness==table.rows[(2,)]
            @test answer==T.relation_truth(compiled,observed,4)
            @test T.relation_truth(compiled,observed,8).verdict==T.disproven
            result=T.execute_output_relation((;signature,program),e)
            @test T.same_relation(table,result)
            @test !haskey(e.postings,unused) && all(k->k[1]!="unused",keys(e.reads))
            @test length(log)==4
            @test all(r->r.context.rights==r.occurrences==("used",) && r.total_ns>=r.checks_ns,log)
            @test all(r->isnothing(r.work.first) || r.work.first.source=="used",log)
            @test 0<=sum(r.work.sorted for r in log)<=4
            @test log[1].instance=="before/filter" && log[1].arguments[2]==(2,)
            @test log[4].instance=="before/predict" && log[4].arguments[2]==(nothing,)
            e.sequence_by_event["a"]=2
            @test_throws ErrorException T.relation_truth(compiled,observed,4)
            @test_throws ErrorException T.execute_output_relation((;signature,program),e)
            e.sequence_by_event["a"]=1
            e.atoms["used"]=T.RelationTable(cols,e.scope,table.rows,true,true,true,table.completion_ref,:prediction)
            @test_throws ErrorException T.relation_truth(program,signature,observed,4)
            @test_throws ErrorException T.execute_output_relation((;signature,program),e)
            e.atoms["used"]=table
        end
    end
    mktempdir() do dir
        trace=T.ExecutionTrace(T.RunStore(dir))
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            check()
        end
        @test trace.counters["member_request"]==3
        @test trace.counters["member_request_sorted_rows"]==2
        @test trace.counters["member_request_range_bytes"]>0
        @test trace.counters["member_request_materialized_rows"]==0
        @test trace.counters["output_request"]==1
    end
    mktempdir() do dir
        T.with_compression_run(T.RunStore(dir)) do _
            check()
        end
    end
end
