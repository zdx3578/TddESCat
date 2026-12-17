using Test, TddESCat
const T=TddESCat

@testset "按两侧键的组合规模调度精确连接并保留稀疏遍历顺序" begin
    @test T.exact_join_routes(0,typemax(Int))==("empty_input",nothing)
    @test T.exact_join_routes(64,64)==("index","scan")
    @test T.exact_join_routes(4097,1)==("galley","index")
    @test T.exact_join_routes(typemax(Int),2)==("galley","index")
    @test_throws ArgumentError T.execute_join_backend(fill((1,),65),fill((1,),64),"scan","default")
    for (left,right) in (([(i%10,) for i in 1:54],[(2,),(1,),(2,)]),
                         ([(1,),(1,)],[(i%10,) for i in 1:54]),(fill((),33),fill((),2)))
        expected=[(i,j) for j in eachindex(right) for i in eachindex(left) if left[i]==right[j]]
        @test T.exact_join_pairs(left,right)==expected
        mktempdir() do dir
            T.with_compression_run(T.RunStore(dir)) do _
                for _ in 1:4
                    trial=T.execute_exact_join(left,right;consumer="exact-relation-join")
                    @test trial.backend in ("index","scan") && trial.pairs==expected
                end
                charges=T.COMPRESSION_RUN[].exact_joins.totals
                @test all(k->k[2]!="galley",keys(charges))
                @test any(k->k[2:3]==("scan","paired_alternative"),keys(charges))
            end
        end
    end
end

@testset "An ordinary indexed join advances its right input without changing pair semantics" begin
    mktempdir() do dir
        T.with_compression_run(T.RunStore(dir)) do _
            ledger=T.COMPRESSION_RUN[]
            left=[(1,),(2,),(3,),(4,),(2,)]
            revisions=[[(1,),(2,),(3,),(2,)],[(1,),(3,),(3,),(4,),(2,)],[(1,),(3,)],[(1,),(2,),(4,)]]
            retained=nothing
            for right in revisions
                obtained=T.execute_exact_join(left,right;consumer="exact-relation-join",
                    request_context=(types=(left=("Integer",),right=("Integer",)),layout="one-key"))
                expected=[(i,j) for (i,l) in enumerate(left) for (j,r) in enumerate(right) if l==r]
                @test obtained.backend=="index" && obtained.pairs==expected
                fresh=ledger.exact_joins.right_index.index
                @test fresh.keys==right
                if !isnothing(retained)
                    @test fresh.postings[(1,)]===retained
                end
                retained=fresh.postings[(1,)]
            end
        end
    end
end

@testset "A physical key traces projected before columns to their named definition" begin
    signature=Dict("sorts"=>[Dict("id"=>"before-table","descriptor"=>Dict("kind"=>"relation",
        "columns"=>[["Integer","before"],["Color","before"]]))])
    definitions=Dict("learned-before"=>Dict("parameter_sorts"=>["SceneBefore"],"result_sort"=>"before-table"))
    registry=Dict("projection"=>Dict("descriptor"=>Dict("kind"=>"Project","layout"=>Dict("columns"=>[1,0]))),
        "filter"=>Dict("descriptor"=>Dict("kind"=>"SelectEqual","layout"=>Dict("left"=>1,"value"=>1))),
        "merge"=>Dict("descriptor"=>Dict("kind"=>"Union","layout"=>Dict())))
    named=T.wire_call("learned-before",[T.wire_slot(0)])
    projected=T.wire_call("filter",[T.wire_call("projection",[named])])
    proof=T.named_before_join_attribute(signature,registry,definitions,projected,0,2)
    @test proof.definition=="learned-before" && proof.column==1 && proof.input_column==0
    @test proof.sort=="Color" && proof.phase=="before" && proof.side==2
    @test [row.source_column for row in proof.path]==[0,1]
    @test isnothing(T.named_before_join_attribute(signature,registry,definitions,
        T.wire_call("learned-before",[T.wire_slot(1)]),0,1))
    @test isnothing(T.named_before_join_attribute(signature,registry,definitions,
        T.wire_call("merge",[named,named]),0,1))
end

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

@testset "Exact physical join preserves duplicate keys and counts ordinary deliveries once" begin
    left=[(1,),(2,),(1,)]
    right=[(1,),(1,),(3,)]
    context=(types=(left=("Integer",),right=("Integer",)),layout=(shared=((0,0),),output=(0,),distinct=()))
    expected=[(1,1),(1,2),(3,1),(3,2)]
    @test T.expected_join_pair_count(left,right)==4
    @test T.execute_exact_join(Tuple[],right;consumer="exact-relation-join").backend=="empty_input"
    @test T.exact_join_pairs([(),()],[(),(),()])==[(i,j) for i in 1:2 for j in 1:3]
    @test !T.exact_join_pair_certificate(left,right,
        T.ExactJoinPairResult([(1,1),(1,2),(3,1),(3,1)],"index"),T.ExactJoinPairResult(expected,"galley"))
    mktempdir() do temporary
        dir=isempty(ARGS) ? temporary : mktempdir(only(ARGS);prefix="exact-join-",cleanup=false)
        T.with_compression_run(T.RunStore(dir)) do store
            for _ in 1:3
                r=T.execute_exact_join(left,right;consumer="exact-relation-join",request_context=context)
                @test sort(r.pairs)==expected
            end
            observed=T.execute_exact_join(left[2:2],right;consumer="exact-relation-join",request_context=context)
            @test isempty(observed.pairs) && observed.backend=="index"
            hold=T.execute_exact_join(Tuple[],right;consumer="exact-relation-join",request_context=context)
            @test isempty(hold.pairs) && hold.backend=="empty_input"
            Base.ScopedValues.with(T.COMPRESSION_TRIAL=>:direct) do
                r=T.execute_exact_join(left,right;consumer="exact-relation-join",request_context=context)
                @test isnothing(r.request) && r.backend=="index" && r.pairs==expected
            end
        end
        store=T.RunStore(dir)
        rows=T.read_compression_decisions(store)
        choice=only(rows)
        @test choice["consumer"]=="exact-relation-join" && choice["shared_output_material"]
        @test choice["account"]["direct_storage"]==choice["account"]["alternative_storage"]==0
        @test choice["account"]["common_storage"]==choice["total"]["record_ns"]
        report=T.read_json(only(readdir(T.store_path(store,"learning","compression");join=true)))
        counts=report["exact_joins"]["rows"]
        @test sum(r["counts"]["requests"] for r in counts)==5
        @test sum(r["counts"]["deliveries"] for r in counts)==5
        @test any(r->r["lane"]=="outer_trial" && r["counts"]["attempts"]==1,counts)
        @test any(r->r["lane"]=="paired_alternative" && r["counts"]["attempts"]>=1,counts)
    end
end

@testset "Published join columns retain each earlier source and its physical proof" begin
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"join-attribute",
        "sorts"=>[Dict{String,Any}("id"=>s) for s in ("SceneBefore","Integer")],"operators"=>Dict{String,Any}[])
    columns=fill(("Integer","before"),2)
    atom=T.relation_atom!(sig,T.BEFORE_ROLE_ORDER,columns)
    attribute=T.relation_definition(T.render_term(atom.term),sig)
    operand=(;term=T.Call(attribute["stable_id"],T.Slot(0)),sort=atom.sort)
    projected=T.relation_project!(sig,operand,[1,0])
    body=T.relation_join!(sig,projected,projected;shared=[(1,1)],output=[0,2])
    definition=T.relation_definition(T.render_term(body.term),sig,[attribute])
    library=[attribute,definition]
    program=T.Call(definition["stable_id"],T.Slot(0))
    function evaluation(before)
        e=T.RelationEvaluation(T.RelationScope("game",before,"owner","graph","before"),Dict(before=>1),2)
        T.observe_relation!(e,T.BEFORE_ROLE_ORDER,columns,[(1,2),(1,3),(2,1)];event_reads=[before],domain_complete=true)
        return e
    end
    mktempdir() do temporary
        dir=isempty(ARGS) ? temporary : mktempdir(only(ARGS);prefix="join-attribute-",cleanup=false)
        published=joinpath(dir,"publication")
        content=T.JSON.json((;schema_version=1,entries=library,signature=sig,evidence=[]))
        ref=T.content_hash(content)
        T.atomic_write(joinpath(published,"construction-"*ref*".json"),content)
        T.stage_library_block!(published,"construction",ref,Set([e["stable_id"] for e in library]))
        knowledge=T.OnlineKnowledge()
        base=T.output_construction_language(:translation,nothing)
        original=T.typed_relation_catalog("original",base.sig,base.entries,T.OUTPUT_ATOMS,base.output,NamedTuple[])
        knowledge.constructions.tasks["original"]=(;base_question="original",family=:translation,front=original)
        for (id,before) in (("original-conflict","first"),("other-conflict","unrelated"))
            origin=(;kind=:construction_residual,key="original",receipts=[(;before)],source_set="source-set",
                reopen=Dict{String,NamedTuple}())
            T.register_consumer!(knowledge.dependencies,id,origin;reads=[before])
        end
        T.with_compression_run(T.RunStore(dir)) do store
            for before in ("first","first","later")
                table=T.evaluate_relation(program,evaluation(before),sig;slots=["SceneBefore"],library)
                @test Set(keys(table.rows))==Set([(2,2),(2,3),(3,2),(3,3),(1,1)])
            end
            method=Dict{String,Any}("id"=>"independent-method","header"=>atom.sort,
                "questions"=>["another-question"],"reads"=>["another-input"],"body"=>T.wire_parameter(0),
                "parameters"=>[],"result"=>"Integer")
            live=merge(T.current_learning_library(published),(methods=[method],))
            T.stage_join_attribute_suggestions!(knowledge,live)
            routed=knowledge.dependencies.owners["original-conflict"].origin
            @test length(routed.physical_sources)==2 && all(s->s.before=="first",routed.physical_sources)
            @test isempty(knowledge.dependencies.owners["other-conflict"].origin.reopen)
            catalog=knowledge.constructions.tasks[only(knowledge.constructions.queue)]
            @test any(r->r.kind==:method && r.symbol==method["id"],catalog.front.rules)
            language=T.output_construction_language(:translation,live)
            stage(ids)=T.stage_output_catalog!(knowledge,knowledge.constructions.tasks["original"],language,Set(ids))
            @test stage(["missing"]).status==:not_registered
            again=stage([method["id"]])
            @test again.status==:existing && again.task===catalog
            @test only(knowledge.constructions.queue)==again.key
            @test again.key!=T.semantic_hash(["original",sort!([e["stable_id"] for e in language.entries])])
            T.stage_join_attribute_suggestions!(knowledge,live)
            @test length(knowledge.constructions.queue)==1
            @test count(image->get(image,:attribute_probe,nothing)==attribute["stable_id"],catalog.seeds)==1
            ledger=T.COMPRESSION_RUN[]
            @test isempty(T.pending_join_suggestions!(ledger,knowledge.dependencies))
            @test isempty(ledger.exact_joins.pending_predecessors)
            function subscribe(before,id)
                origin=(;kind=:construction_residual,key="original",receipts=[(;before)],source_set="new-proof",
                    reopen=Dict{String,NamedTuple}())
                T.register_consumer!(knowledge.dependencies,id,origin;reads=[before])
            end
            subscribe("later","new-conflict")
            @test length(T.pending_join_suggestions!(ledger,knowledge.dependencies))==2
            T.stage_join_attribute_suggestions!(knowledge,live)
            @test length(knowledge.dependencies.owners["new-conflict"].origin.physical_sources)==2
            subscribe("first","original-conflict")
            @test length(T.pending_join_suggestions!(ledger,knowledge.dependencies))==2
            T.stage_join_attribute_suggestions!(knowledge,live)
            @test isempty(T.pending_join_suggestions!(ledger,knowledge.dependencies))
            @test length(knowledge.constructions.queue)==1
        end
        joins=T.read_json(only(readdir(joinpath(dir,"learning","compression");join=true)))["exact_joins"]
        suggestions=joins["suggestions"]
        @test length(suggestions)==4 && Set(s["before"] for s in suggestions)==Set(["first","later"])
        @test all(s->s["column"]["definition"]==attribute["stable_id"] && s["definitions"]==[definition["stable_id"]],suggestions)
        @test all(s->s["column"]["input_column"]==1 && s["column"]["column"]==0 &&
            only(s["column"]["path"])["operation"]=="Project",suggestions)
        @test length(unique(s["proof"]["operands"]["context"]["sha256"] for s in suggestions))==2
    end
end

@testset "One resumable join is completed once across slices and cache reuse" begin
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"join-account",
        "sorts"=>[Dict{String,Any}("id"=>"Integer")],"operators"=>Dict{String,Any}[])
    cols=fill(("Integer","before"),2)
    atom=T.relation_atom!(sig,"pairs",cols)
    term=T.relation_join!(sig,atom,atom;shared=[(1,0)],output=[0,3]).term
    domain=T.RelationScope("game","before","owner","graph","before")
    function context()
        e=T.RelationEvaluation(domain,Dict("before"=>1),2)
        T.observe_relation!(e,"pairs",cols,[(1,2),(1,3),(2,4),(3,4)];event_reads=["before"],domain_complete=true)
        return e
    end
    mktempdir() do temporary
        dir=isempty(ARGS) ? temporary : mktempdir(only(ARGS);prefix="resumable-join-",cleanup=false)
        T.with_compression_run(T.RunStore(dir)) do store
            capture=T.OperationReceipts((;store,before_ref="before"),ReentrantLock(),Dict(),Set())
            Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                eager=context()
                expected=T.evaluate_relation(term,eager,sig;slots=["SceneBefore"])
                @test length(expected.rows)==1 && haskey(expected.rows,(1,4))
                @test eager.witnesses[expected.rows[(1,4)]]["kind"]=="or"
                sliced=context()
                first=T.relation_execution(term,sliced,sig;slots=["SceneBefore"])
                result=T.advance_relation_execution!(first,sliced,2)
                @test result.status==:incomplete
                while result.status==:incomplete
                    result=T.advance_relation_execution!(first,sliced,2)
                end
                @test T.same_relation(expected,result.table)
                again=T.relation_execution(term,sliced,sig;slots=["SceneBefore"])
                @test T.same_relation(expected,T.advance_relation_execution!(again,sliced,99).table)
            end
        end
        report=T.read_json(only(readdir(joinpath(dir,"learning","compression");join=true)))["exact_joins"]
        sliced=only(filter(r->r["backend"]=="resumable-index",report["rows"]))
        @test sliced["counts"]["attempts"]==sliced["counts"]["deliveries"]==1
        @test sliced["counts"]["fragments"]>1
        cached=only(filter(r->r["backend"]=="result_cache",report["rows"]))
        @test cached["counts"]["cache_hits"]==1 && cached["counts"]["attempts"]==0
        @test length(report["delivered"])==2 && isempty(report["open"])
    end
end

@testset "Accumulated maintenance changes a later selected realization on the same contract" begin
    mktempdir() do dir
        T.with_compression_run(T.RunStore(dir)) do _
            direct()=7
            read_cache()=7
            choose()=T.compression_choice(:program,"durable",["source"],direct,read_cache,==;consumer="qualified-test")
            choose()
            ledger=T.COMPRESSION_RUN[]
            key,certified=only(ledger.choices)
            @test certified.status in ("materialized","retained_source")
            # Use fixed costs after certification to isolate maintenance from host timing.
            account=T.plan_charge(T.EMPTY_PLAN_ACCOUNT;direct_calls=5,alternative_calls=2,
                direct_served=4,alternative_served=1,direct_exclusive=250_000_000,
                alternative_exclusive=2_000_000,requests=5)
            ledger.choices[key]=merge(certified,(;account,uses=5))
            @test choose().alternate
            maintenance=250_000_000
            ledger.maintenance[(:program,"durable")]=maintenance
            @test !choose().alternate
            state=only(values(ledger.choices))
            @test state.basis.maintenance==maintenance
            @test state.estimate.alternative>state.estimate.direct
        end
    end
end
