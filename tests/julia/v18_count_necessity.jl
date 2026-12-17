using Test
using TddESCat

@testset "关系操作的分支长度不改变回执编码和证据地址" begin
    T=TddESCat
    rows=[(;values=("a",1),sources=["e1","e2"],valid=true,witness="w")]
    # The chosen method, deletion witness and nested counterexamples differ
    # between the one-, two- and three-position proof domains.
    for width in 1:3
        certificate=T.count_support_certificate(width)
        body=(;backend="finite",inputs=[(;rows)],output=(;rows),
            count_update=(;omitted=Tuple(0:width-1),certificate,change=nothing),
            roles=(:before,:after),proofs=(),scope=("e1","a\"b","\n","计数"))
        wire=T.relation_receipt_fields(body)
        @test wire isa T.JSON.Object{String,Any}
        @test wire["inputs"]===body.inputs
        @test wire["output"]["rows"]===rows
        @test collect(keys(wire))==String.(collect(keys(body)))
        @test wire["count_update"]["certificate"]["candidates"] isa Vector{Any}
        for header in ((;family="relations",operation="CountDistinct"),
                       (;family="relations",operation="CountDistinct",cutoff="e3"))
            original=T.JSON.json(Vector{UInt8},(;header...,body))
            emitted=T.JSON.json(Vector{UInt8},(;header...,body=wire))
            @test original==emitted
            @test T.content_hash(original)==T.content_hash(emitted)
        end
    end
end

@testset "计数摘要覆盖稳定划分中的全部区别" begin
    # Each digit is an absent row or a symbolic witness. Deletions and proof
    # replacements separate all different states in these finite domains.
    for width in 1:3
        certificate=TddESCat.count_support_certificate(width)
        proof=certificate.necessity
        states=sort(vec(collect(Iterators.product(ntuple(_->0:2,width)...))))
        function summaries(state)
            live=filter(!iszero,state)
            return (!isempty(live),length(live),Set(live),state)
        end
        obligations=NamedTuple[]
        for i in eachindex(states), j in i+1:length(states)
            a,b=states[i],states[j]
            left,right=summaries(a),summaries(b)
            columns=findall(k->left[k]!=right[k],1:4)
            push!(obligations,(source=(a,b),columns=columns))
        end
        @test proof.status==:covered
        @test proof.requirements==length(obligations)==binomial(3^width,2)
        @test proof.digest==TddESCat.semantic_hash(obligations)
        @test all(r->!isdisjoint(proof.selected,r.columns),obligations)
        @test proof.selected==[width==1 ? 3 : 4]
        @test certificate.selected==certificate.candidates[only(proof.selected)].candidate
        for evidence in proof.deletion
            obligation=only(r for r in obligations if r.source==evidence.source)
            @test intersect(obligation.columns,proof.selected)==[evidence.column]
        end
    end
end

@testset "批量更新保留先前见证并与全量支持一致" begin
    groups=(0,)
    distinct=(1,)
    domain=(rows=Dict((0,)=>"g"),)
    rows(s)=(rows=Dict{Tuple,String}((0,0,i)=>string(x) for (i,x) in pairs(s) if x!=0),)
    rebuild(s)=(rows=rows(s).rows,grouped=TddESCat.complete_count_support(rows(s),domain,groups,distinct))
    states=vec(collect(Iterators.product(0:2,0:2)))
    for a in states,b in states
        old=rebuild(a)
        old_digest=TddESCat.count_support_digest(old)
        private=(rows=copy(old.rows),grouped=copy(old.grouped))
        previous=(rows=private.rows,contains=row->haskey(private.rows,row))
        edits=TddESCat.count_input_edits(previous,rows(b))
        change=TddESCat.apply_count_support_edits!(private,edits,domain,groups,distinct)
        @test TddESCat.count_support_digest(private)==TddESCat.count_support_digest(rebuild(b))
        @test TddESCat.count_support_digest(old)==old_digest
        @test change.appeared-change.disappeared==Int(any(!iszero,b))-Int(any(!iszero,a))
    end
end

@testset "交替查询的有限工作区按实例匹配" begin
    # Symbolic keys exercise the bounded lookup only. No operations are run.
    function advance(last,key,rows=1)
        history=TddESCat.count_instance_history(last,key,:scope)
        return (instance=key,row_count=rows,operation=key,capture=:scope,history=history)
    end
    a=advance(nothing,:a)
    b=advance(a,:b)
    @test TddESCat.count_predecessor(b,:a).operation==:a
    @test isnothing(TddESCat.count_predecessor(b,:c))
    @test isempty(TddESCat.count_instance_history(b,:c,:another_scope))
    @test isempty(advance(advance(nothing,:big,4097),:small).history)
    recent=foldl(advance,(:c,:d,:e,:f);init=b)
    @test [r.instance for r in recent.history]==[:e,:d,:c]
    @test all(r->isempty(r.history),recent.history)
    @test isnothing(TddESCat.count_predecessor(recent,:b))
    surviving=TddESCat.surviving_count_instances
    @test surviving(recent,:missing,:scope)==recent
    @test [r.instance for r in surviving(recent,:d,:scope).history]==[:e,:c]
    @test surviving(recent,:f,:scope).instance==:e
    large=advance(recent,:big,4097)
    @test surviving(large,:missing,:scope)==large
    @test surviving(large,:e,:scope).instance==:big
    @test isnothing(surviving(large,:e,:foreign))
    @test isnothing(surviving(large,:e,nothing))
    @test isnothing(surviving(large,nothing,:scope))
end

@testset "用真实输入列的碰撞与可逆性生成不同支持程序" begin
    T=TddESCat
    columns=fill(("Integer","before"),4)
    domain=(;columns=columns[1:1],rows=Dict((0,)=>"g",(1,)=>"h"),role=:observation)
    relation(rows)=(;columns,rows=Dict{Tuple,String}(rows),role=:observation)
    contract(input)=T.count_support_contract(input,domain,[0],[1],:observation)
    # Projection identifies rows in the first family. In the second, a
    # delete at (group,value) is ambiguous until column 2 is recovered.
    for indexed in (false,true)
        source=relation((g,x,z,g+10)=>string(x%2) for g in 0:1 for x in 0:7 for z in 0:Int(indexed))
        before=contract(source)
        @test before.derivation.status==:lossless
        @test before.method.encoding.indexed==indexed
        @test before.method.encoding.retained==(indexed ? (0,1,2) : (0,1))
        @test before.method.encoding.determinant==(0,)
        @test before.derivation.encoded<before.derivation.original
        @test length(before.derivation.identity.deletion)==Int(indexed)
        plan=T.count_support_plan(before)
        @test plan.program.ref==(indexed ? "414ff1b25377d544d119814201b642197563ea9b6dc02f462b61fdcf9c628669" :
            "2248c0b9964323a2e479251c727c7b29cf61750b8b79ae2c6f2d07c167fe7458")
        @test plan.program.initial.body.operator==(indexed ? "bind_index" : "bind_groups")
        @test plan.program.step.body.args[2].operator==(indexed ? "edit_index_and_decoder" : "edit_decoder")
        state=plan.init((source,domain))
        @test T.count_state_valid(state,source,before)
        @test Dict(T.count_source_rows(merge(state,(contract=before,))))==source.rows
        digest=T.count_support_digest(state)
        @test digest==(indexed ? "42d6a2e3b7e9c2e2f4940420a9727fd4b96b1b610a7b118730bba0fa285ee0e4" :
            "22c7a0405bfb149c9d789523a207c2c222a72a3c57bfcef5713c34b845fb854b")
        # Net insert, withdrawal, proof replacement, and a change of a
        # dependent value under the very same determinant.
        for replacement in (10,30)
            target=relation((g,x,z,g+replacement)=>(x==4 ? "changed" : string(x%2))
                for g in 0:1 for x in 1:8 for z in 0:Int(indexed) if !(indexed && x==2 && z==1))
            next=contract(target)
            @test T.count_support_plan(next)===plan
            staged=(;rows=isnothing(state.rows) ? nothing : copy(state.rows),
                grouped=copy(state.grouped),decoder=copy(state.decoder))
            change=plan.advance((staged,target,domain))
            @test !isnothing(change)
            @test change.appeared==change.disappeared==2
            @test change.replacements==(replacement==10 ? 2*(1+Int(indexed)) : 0)
            @test T.count_support_digest(staged)==T.count_support_digest(plan.init((target,domain)))
            @test T.count_state_valid(staged,target,next)
            @test T.count_support_digest(state)==digest
            empty!(staged.decoder)
            @test !T.count_state_valid(staged,target,next)
        end
    end
    both=relation((0,0,x,y)=>string(x+y) for x in 0:1 for y in 0:1)
    @test contract(both).derivation.status==:all_columns
    @test contract(both).method.state==:row_witnesses
    @test isnothing(T.count_support_contract(both,domain,[0],[1],nothing))
end

@testset "投影丢列时合并有效的独立支持，碰撞后退回完整投影" begin
    T=TddESCat
    # Pure proof algebra. These literals have no public event or source.
    scope=T.RelationScope("algebra","columns","terms","integer","before")
    evaluation=(;scope,witnesses=Dict{String,Any}())
    a,b,c,d=[T.relation_witness!(evaluation,"literal",();detail=i) for i in 1:4]
    columns=fill(("Integer","before"),3)
    rows=Dict((0,0,3)=>a,(0,1,3)=>b,(1,0,3)=>c)
    support=T.count_projection_support((;columns,rows),[0])
    @test support.key.selected==(1,)
    @test only(support.key.proof.deletion).source==(1,2)
    edits=(;removed=[((0,0,3),a)],inserted=[],replaced=[((1,0,3),c,d)],completion=(;before=a,after=d))
    changes=T.count_projection_batch(evaluation,support,[0],edits)
    @test isempty(changes.inserted) && isempty(changes.removed)
    @test Set(changes.replaced)==Set([((0,),T.relation_witness!(evaluation,"or",[a,b]),b),((1,),c,d)])
    @test length(support.buckets[(0,)])==2
    single=T.count_projection_support((;columns,rows=Dict((0,0,3)=>a,(1,0,3)=>c)),[0])
    @test isempty(single.key.selected)
    collision=merge(edits,(removed=[],inserted=[((0,1,3),b)]))
    @test isnothing(T.count_projection_batch(evaluation,single,[0],collision))
    shape=(;count_sort="count",select_sort="count",project_sort="project",
        select_layout=Dict("left"=>2,"value"=>3),project_layout=Dict("columns"=>[0]))
    plan=T.compile_count_projection(shape,"p";support_keys=support.key.selected)
    @test plan.material.project.body.args[3].operator=="aggregate_project_edits"
end

@testset "普通求值链先替换再撤回最后一条证明 $mode" for mode in (:row,:domain,:input_completion,:domain_completion)
    T=TddESCat
    # Typed integer terms and logical proofs only. No captured operations.
    scope=T.RelationScope("algebra","columns","terms","integer","before")
    evaluation=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    columns=fill(("Integer","before"),4)
    a,b,c=[T.relation_witness!(evaluation,"literal",();detail=i) for i in 1:3]
    both=T.relation_witness!(evaluation,"or",[a,b])
    signature=Dict("operators"=>Dict{String,Any}[],"sorts"=>Dict{String,Any}[])
    function call(kind,args,cols,layout)
        sort=T.query_sort!(signature,cols)
        op=T.relation_operator!(signature,kind,[x.sort for x in args],sort;layout)
        return (;term=T.wire_call(op,[x.term for x in args]),sort)
    end
    function atom(name,cols,rows,complete)
        table=T.RelationTable(cols,scope,rows,true,true,true,complete)
        T.install_relation_atom!(evaluation,name,table)
        return call("Atom",[(;sort="SceneBefore",term=T.wire_slot(0))],cols,Dict("name"=>name,"phase"=>"before"))
    end
    proof(kind)=mode==kind ? both : c
    input=atom("source",columns,Dict((0,0,1,7)=>proof(:row),(0,1,1,7)=>c),proof(:input_completion))
    domain=atom("domain",columns[1:2],Dict((0,0)=>proof(:domain),(0,1)=>c),proof(:domain_completion))
    counted_cols=[columns[1:2];[("Integer","timeless")]]
    counted=call("CountDistinct",[input,domain],counted_cols,Dict("groups"=>[0,1],"distinct"=>[2]))
    selected=call("SelectEqual",[counted],counted_cols,Dict("left"=>2,"value"=>1))
    projected=call("Project",[selected],columns[1:1],Dict("columns"=>[0]))
    registry=Dict(op["symbol"]=>op for op in signature["operators"])
    compiled=(;signature,slots=["SceneBefore"],registry,definitions=Dict(),wire=projected.term,sort=projected.sort)
    run()=T.evaluate_prepared_relation(compiled,evaluation,:observation)
    initial=run()
    previous=evaluation.count_workspace[:count_distinct]
    @test previous.contract.method.state==:keyed_witnesses
    @test previous.delivery.rebuilt==previous.delivery.domain_inserted==2
    @test previous.delivery.carried==0
    @test previous.delivery.available && T.count_delivery_live(evaluation,previous)
    if mode==:row
        # A separate proof graph over the same terms cannot carry this table.
        # Revoke the output itself, a member or the enclosing completion
        # without touching either count operand.
        for kind in ("distinct_count","distinct_member","count_distinct_complete")
            probe=T.RelationEvaluation(scope,Dict{String,Int}(),1)
            merge!(probe.witnesses,evaluation.witnesses)
            merge!(probe.atoms,evaluation.atoms)
            @test !T.count_delivery_live(probe,previous)
            root=merge(compiled,(wire=counted.term,sort=counted.sort))
            rows=T.evaluate_prepared_relation(root,probe,:observation)
            state=probe.count_workspace[:count_distinct]
            ref=rows.rows[(0,0,1)]
            target=kind=="distinct_count" ? ref : kind=="count_distinct_complete" ? rows.completion_ref :
                only(id for id in probe.witnesses[ref]["parents"] if probe.witnesses[id]["kind"]==kind)
            T.withdraw_relation_premises!(probe,[target])
            @test !T.count_delivery_live(probe,state)
            result=T.evaluate_prepared_relation(root,probe,:observation)
            @test !result.domain_complete && isnothing(result.completion_ref)
            @test !haskey(probe.count_workspace,:count_distinct)
            @test all(t->T.same_relation(T.live_relation_table(probe,t),t),values(probe.atoms))
            if kind!="count_distinct_complete"
                @test T.relation_member(result,(0,0,1))==T.unknown_truth
            end
        end
    end
    @test evaluation.count_workspace[:count_projection].support.key.selected==(1,)
    @test T.relation_member(initial,(0,))==T.proven
    T.withdraw_relation_premises!(evaluation,[a])
    next=run()
    current=evaluation.count_workspace[:count_distinct]
    @test current.delivery.input_completion_changed==(mode==:input_completion)
    @test current.delivery.domain_completion_changed==(mode==:domain_completion)
    @test current.delivery.domain_replaced==Int(mode==:domain)
    @test current.delivery.rebuilt==(mode==:input_completion ? 2 : mode==:domain_completion ? 0 : 1)
    @test current.delivery.rebuilt+current.delivery.carried==2
    scratch=T.exact_count_distinct(evaluation,evaluation.atoms["source"],evaluation.atoms["domain"],
        Dict("groups"=>[0,1],"distinct"=>[2]))
    @test current.delivery_state.rows==scratch.rows
    @test evaluation.count_workspace[:count_projection].applied
    @test (next.rows[(0,)]==initial.rows[(0,)])==(mode==:domain_completion)
    @test (next.completion_ref!=initial.completion_ref)==(mode in (:input_completion,:domain_completion))
    @test T.relation_member(next,(0,))==T.proven
    @test Dict(T.count_source_rows(previous))[(0,0,1,7)]==proof(:row)
    T.withdraw_relation_premises!(evaluation,[b])
    @test T.relation_member(run(),(0,))==T.unknown_truth
    @test isempty(evaluation.count_workspace)
end
