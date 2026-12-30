module GuardJoinSettlementTests
using Test,TddESCat
const T=TddESCat

function fixture(;label=9,complete=true,n=72,mirrored=false,wide=false,required=9,split=false)
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"guard-join-test",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    fields=fill(("Integer","before"),2)
    edges=T.relation_atom!(sig,"links",fields)
    steps=split ? T.relation_atom!(sig,"steps",fields) : edges
    targets=T.relation_atom!(sig,"labels",fields)
    distinct=split ? [(0,3)] : Tuple{Int,Int}[]
    path=T.relation_join!(sig,edges,steps;shared=[(1,0)],output=[0,3],distinct)
    ends=if isnothing(required)
        targets
    else
        select=T.relation_operator!(sig,"SelectEqual",[targets.sort],targets.sort;layout=Dict("left"=>1,"value"=>required))
        (;term=T.Call(select,targets.term),sort=targets.sort)
    end
    outer=T.relation_join!(sig,path,ends;shared=[(mirrored ? 0 : 1,0)],output=[mirrored ? 1 : 0])
    entry=T.relation_definition(outer.term,sig)
    query=T.prepare_relation_query(T.Call(entry["stable_id"],T.Slot(0)),sig;slots=["SceneBefore"],library=[entry])
    ev=T.RelationEvaluation(T.RelationScope("visible-frame","sample","parts","support","before"),Dict("sample"=>1),2)
    # Two different middles for each pair. A missing path must not erase
    # either alternative from the proof or change the row's identity.
    pairs=[[(i,j) for i in 1:n for j in (-1,-2)];[(j,i) for i in 1:n for j in (-1,-2)]]
    T.observe_relation!(ev,"links",fields,pairs;event_reads=["sample"],domain_complete=true)
    split && T.observe_relation!(ev,"steps",fields,reverse(pairs);event_reads=["sample"],domain_complete=true)
    targets=[(i,label) for i in 1:(wide ? n : 1)]
    isnothing(required) && append!(targets,[(1,label+1),(2,label)])
    T.observe_relation!(ev,"labels",fields,targets;event_reads=["sample"],domain_complete=complete)
    (;ev,query)
end

function call(work,q,e;kwargs...)
    T.with_guard_operand(work,e) do
        T.requested_relation_truth(q,e,2;caller=:operand_screen,kwargs...)
    end
end

Base.ScopedValues.with(T.JOIN_PAIR_PROTOCOL=>T.INDEXED_PAIR_VERSION) do
    @testset "上游筛选只求末端可达路径，签证复原全部见证" begin
        for mirrored in (false,true), options in ((;label=9),(;label=8),(;split=true,required=nothing))
            (;ev,query)=fixture(;options...,mirrored)
            work=T.DeferredGuardJoin[]
            control=deepcopy(ev)
            a=T.requested_relation_truth(query,control,2;caller=:operand_screen)
            b=call(work,query,ev)
            @test a==b && b.verdict==(get(options,:label,9)==9 ? T.proven : T.disproven)
            @test ev.reads==control.reads
            @test length(work)==1
            @test length(ev.witnesses)<length(control.witnesses)÷2
            @test haskey(ev.witnesses,b.witness)
            @test T.relation_support(ev,b.witness)==T.relation_support(control,a.witness)
            # The pruned first join is not a reusable table.
            @test length(ev.expressions)+1==length(control.expressions)
            T.restore_guard_joins!(work)
            @test isempty(work) && ev.witnesses==control.witnesses
            @test T.semantic_hash(ev.witnesses)==T.semantic_hash(control.witnesses)
            @test ev.dependencies.owners==control.dependencies.owners
            @test keys(ev.expressions)==keys(control.expressions)
            @test all(T.same_relation(v.table,control.expressions[k].table) &&
                v.reads==control.expressions[k].reads for (k,v) in ev.expressions)
        end
    end

    @testset "两种末端条件共享待求的内层，签证只补一次" begin
        (;ev,query)=fixture()
        absent=fixture(;required=8).query
        work=T.DeferredGuardJoin[]
        control=T.member_reference_clone(ev)
        trace=T.ExecutionTrace("","offline",ReentrantLock(),"","",0,0,Dict(),Dict())
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            for q in (query,absent)
                @test call(work,q,ev)==T.requested_relation_truth(q,control,2;caller=:operand_screen)
            end
            @test length(work)==2 && first(work).key==last(work).key
            @test first(work).terminal!=last(work).terminal
            T.restore_guard_joins!(work)
            @test isempty(work) && ev.witnesses==control.witnesses
            @test ev.dependencies.owners==control.dependencies.owners
            @test trace.counters["guard_join_screens"]==2
            @test trace.counters["guard_join_restorations"]==1
        end
    end

    @testset "拒绝缺前提、大末端、跨作用域与独立读证旁路" begin
        work=T.DeferredGuardJoin[]
        for options in ((;n=4),(;wide=true),(;label=8,complete=false))
            (;ev,query)=fixture(;options...)
            direct=deepcopy(ev)
            answer=call(work,query,ev)
            @test answer==T.requested_relation_truth(query,direct,2;caller=:operand_screen)
            @test isempty(work) && ev.witnesses==direct.witnesses
            if !get(options,:complete,true)
                @test answer.verdict==T.unknown_truth && isnothing(answer.witness)
            end
        end
        (;ev,query)=fixture()
        complete=T.requested_relation_truth(query,ev,2;caller=:operand_screen)
        for mode in (:clone,:reader,:receipts,:task)
            owner=fixture().ev
            replica=mode===:clone ? T.member_reference_clone(owner) : owner
            reads=empty(owner.reads)
            receipts=NamedTuple[]
            answer=T.with_guard_operand(work,owner) do
                function execute()
                    T.requested_relation_truth(query,replica,2;caller=:operand_screen,
                        read_set=mode===:reader ? reads : nothing,count_reads=mode===:receipts ? receipts : nothing)
                end
                mode===:task ? fetch(@async execute()) : execute()
            end
            @test answer==complete && isempty(work)
            @test replica.witnesses==ev.witnesses
            mode===:reader && @test reads==ev.reads
            mode===:clone && @test isempty(owner.reads)
        end
    end

    @testset "撤掉备选、未命中中间行和完成证明均按原路径重算" begin
        for mode in (:alternative,:hidden,:complete)
            (;ev,query)=fixture(;label=mode===:alternative ? 9 : 8)
            control=deepcopy(ev)
            work=T.DeferredGuardJoin[]
            original=T.requested_relation_truth(query,control,2;caller=:operand_screen)
            @test call(work,query,ev)==original
            T.restore_guard_joins!(work)
            inner=only(x.table for x in values(control.expressions) if length(x.table.columns)==2 && length(x.table.rows)>1)
            cuts=mode===:alternative ? control.witnesses[inner.rows[(2,1)]]["parents"] :
                mode===:hidden ? [inner.rows[(2,2)]] : [inner.completion_ref]
            for ref in cuts
                T.withdraw_relation_premises!(ev,[ref])
                T.withdraw_relation_premises!(control,[ref])
                expected=T.requested_relation_truth(query,control,2;caller=:operand_screen)
                actual=call(work,query,ev)
                @test actual==expected && isempty(work)
                @test keys(ev.expressions)==keys(control.expressions)
            end
            empty!(ev.withdrawn)
            empty!(control.withdrawn)
            @test call(work,query,ev)==T.requested_relation_truth(query,control,2;caller=:operand_screen)==original
            T.restore_guard_joins!(work)
        end
        for source in ("links","labels")
            (;ev,query)=fixture()
            work=T.DeferredGuardJoin[]
            call(work,query,ev)
            T.withdraw_relation_premises!(ev,[ev.atoms[source].completion_ref])
            @test_throws ErrorException T.restore_guard_joins!(work)
        end
    end
    @testset "实收中出现跨布局重读，依照先后保留首条完整见证" begin
        function exercise(prior,allow)
            (;ev,query)=fixture(;label=8)
            work=allow ? T.DeferredGuardJoin[] : nothing
            node=T.instantiate_wire(query.definitions[query.wire["operator"]]["body"],query.wire["args"])
            shape=T.three_join_shape(node,query.registry,query.definitions)
            layout=Dict{String,Any}(shape.inner)
            layout["shared"]=[pair isa Tuple ? collect(pair) : Tuple(pair) for pair in layout["shared"]]
            alternate()=T.exact_relation_join(ev,ev.atoms["links"],ev.atoms["links"],layout)
            reuse=Ref{Any}(nothing)
            Base.ScopedValues.with(T.INGESTION_JOIN_REUSE=>reuse) do
                T.with_guard_operand(work,nothing) do
                    prior && alternate()
                    @test call(work,query,ev).verdict==T.disproven
                    allow && @test length(work)==Int(!prior)
                    prior || alternate()
                    allow && @test isempty(work)
                end
            end
            @test !isnothing(reuse[]) && reuse[].prior_layout!=reuse[].current_layout
            return reuse[]
        end
        for prior in (true,false)
            @test exercise(prior,true)==exercise(prior,false)
        end
    end

    @testset "未申请整表前无伪造回执，后续首次索要内层才按原证补齐" begin
        (;ev,query)=fixture()
        work=T.DeferredGuardJoin[]
        control=deepcopy(ev)
        direct=T.requested_relation_truth(query,control,2;caller=:operand_screen)
        mktempdir() do dir
            store=T.RunStore(dir)
            capture=T.OperationReceipts((;store,before_ref="later"),ReentrantLock(),Dict(),Set())
            trace=T.ExecutionTrace(store)
            reuse=Ref{Any}(nothing)
            Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture,T.INGESTION_JOIN_REUSE=>reuse,T.ACTIVE_EXECUTION=>trace) do
                T.with_guard_operand(work,nothing) do
                    @test call(work,query,ev)==direct && length(work)==1
                    @test !any(k->occursin("Join",k),capture.seen)
                    @test !haskey(trace.counters,"guard_join_restorations")
                    @test trace.counters["guard_join_inner_pairs"]>trace.counters["guard_join_triples"]>0
                    key=only(work).key
                    inner=T.prepare_relation_query(last(key),query.signature;slots=["SceneBefore"])
                    table=T.evaluate_prepared_relation(inner,ev,:observation)
                    @test T.same_relation(control.expressions[key].table,table)
                    @test isempty(work) && ev.witnesses==control.witnesses
                    @test isnothing(reuse[]) && trace.counters["guard_join_restorations"]==1
                    @test T.same_relation(table,T.evaluate_prepared_relation(inner,ev,:observation))
                    @test trace.counters["guard_join_restorations"]==1
                end
            end
        end
    end
end
end
