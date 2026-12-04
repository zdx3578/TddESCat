using Test, TddESCat
const T=TddESCat

@testset "Queries preserve proofs across finite slices, range restriction and restored intermediates" begin
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"slice",
        "sorts"=>Dict{String,Any}[Dict("id"=>s) for s in ("Integer","Boolean")],"operators"=>Dict{String,Any}[])
    cols=fill(("Integer","before"),2)
    input=T.relation_atom!(sig,"pairs",cols)
    j=T.relation_join!(sig,input,input;shared=[(1,0)],output=[0,3])
    yes=T.pure_scalar_operator!(sig,"true",String[])
    q=T.expected_rows_operator!(sig,[j,j],[("Integer","after"),("Integer","after")],
        [T.wire_parameter(0),T.wire_parameter(3)],T.wire_call(yes,[]))
    function context()
        e=T.RelationEvaluation(T.RelationScope("game","before","owner","graph","before"),Dict("before"=>1),2)
        T.observe_relation!(e,"pairs",cols,[(a,b) for a in 1:5 for b in 1:5 if a!=b];
            event_reads=["before"],domain_complete=true)
        e
    end
    e=context()
    full=T.evaluate_relation(q.term,e,sig;slots=["SceneBefore"],purpose=:prediction)
    cursor=T.relation_execution(q.term,e,sig;slots=["SceneBefore"],purpose=:prediction,pattern=(2,nothing))
    first=T.advance_relation_execution!(cursor,e,9)
    @test first.status==:incomplete && first.table===nothing && first.work==9
    saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((;cursor,e)))))
    legacy=T.parse_json(T.JSON.json(T.pack_cognition((;cursor,e))))
    for name in ("RelationExecution","RelationEvaluation")
        node=only(r for r in legacy["nodes"] if r[1]=="struct" && legacy["types"][r[2]]==["type",name])
        pop!(node[3])
    end
    recovered=T.unpack_cognition(legacy)
    @test recovered.cursor.role_slots==recovered.e.role_slots==0
    @test T.advance_relation_execution!(recovered.cursor,recovered.e,1000).table.rows==
        Dict(r=>v for (r,v) in full.rows if r[1]==2)
    c=saved.cursor
    while true
        res=T.advance_relation_execution!(c,saved.e,17)
        res.status==:incomplete && continue
        @test res.status==:completed
        @test res.table.rows==Dict(r=>v for (r,v) in full.rows if r[1]==2)
        @test res.table.completion_ref==full.completion_ref
        @test res.table.domain_complete && res.table.witnesses_complete && res.table.role==:prediction
        break
    end
    @test haskey(c.reads,("pairs",(2,nothing)))
    # Shared equal expressions occupy one complete table and retain empty read interests.
    clean=context()
    a=T.relation_execution(q.term,clean,sig;slots=["SceneBefore"],purpose=:prediction)
    @test length(a.nodes)==3
    @test T.advance_relation_execution!(a,clean,1000).table.rows==full.rows
    b=T.relation_execution(q.term,clean,sig;slots=["SceneBefore"],purpose=:prediction)
    @test T.advance_relation_execution!(b,clean,4).table.rows==full.rows
    @test b.reused==2
    empty_eval=T.RelationEvaluation(e.scope,Dict("before"=>1),2)
    empty_query=T.relation_execution(q.term,empty_eval,sig;slots=["SceneBefore"],purpose=:prediction,pattern=(99,nothing))
    @test T.advance_relation_execution!(empty_query,empty_eval,1).status==:incomplete
    T.observe_relation!(empty_eval,"pairs",cols,[(99,1)];event_reads=["before"],domain_complete=true)
    @test T.advance_relation_execution!(empty_query,empty_eval,10).status==:invalidated
end

@testset "Full physical cost changes the next equivalent-plan decision" begin
    # Actual work spent on preparing a source-backed representation is charged to its observed consumers.
    mktempdir() do dir
        path=isempty(ARGS) ? dir : mkpath(only(ARGS))
        T.with_compression_run(T.RunStore(path)) do store
            function work()
                s=0
                for n in 1:100
                    s+=n
                end
                s
            end
            expected=work()
            prep=@timed [work() for _ in 1:1000]
            estimate=T.compression_ns(prep)
            for _ in 1:4
                r=T.compression_choice(:program,"same-interface",["read"],work,()->expected,==;
                    consumer="compiled-query",setup_ns=estimate,setup_token="created-once")
                @test r.value==expected
            end
            row=only(values(T.COMPRESSION_RUN[].choices))
            @test row.account.prepared==estimate
            @test row.account.direct_served+row.account.alternative_served==row.uses
            @test row.estimate.common>=0 && row.account.direct_storage>0 && row.account.alternative_storage>0
            @test (row.status=="materialized")==(row.alternative<row.baseline)
            @test row.estimate.alternative>=cld(estimate,max(1,row.account.alternative_served))
        end
    end
end

@testset "Accumulated maintenance changes a later selected realization on the same contract" begin
    mktempdir() do dir
        path=isempty(ARGS) ? dir : mkpath(only(ARGS))
        T.with_compression_run(T.RunStore(path)) do store
            # The elapsed work is intentionally asymmetric while both functions return the same value.
            direct()=(sleep(0.02); 7)
            read_cache()=7
            choose()=T.compression_choice(:program,"durable",["source"],direct,read_cache,==;consumer="qualified-test")
            for _ in 1:4
                choose()
            end
            @test choose().alternate
            measured=@timed sleep(0.3)
            ledger=T.COMPRESSION_RUN[]
            ledger.maintenance[(:program,"durable")]=T.compression_ns(measured)
            @test !choose().alternate
            state=only(values(ledger.choices))
            @test state.basis.maintenance==T.compression_ns(measured)
            @test state.estimate.alternative>state.estimate.direct
        end
    end
end
