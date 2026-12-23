using Test
using TddESCat

@testset "有限关系连接按完整行对维护证明与投影支持" begin
    T=TddESCat
    scope=T.RelationScope("algebra","columns","terms","integer","before")
    evaluation=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    columns=fill(("Integer","before"),2)
    layout=Dict{String,Any}("shared"=>[(1,0)],"distinct"=>[(0,3)],"output"=>[3,0])
    literal(detail)=T.relation_witness!(evaluation,"literal",();detail)
    function relation(side,values;reproved=(),version=1,complete=true)
        rows=Dict{Tuple,String}(row=>literal((side,row,row in reproved ? 2 : 1)) for row in values)
        closure=complete ? literal((side,sort!(collect(keys(rows))),version)) : nothing
        return T.RelationTable(columns,scope,rows,true,complete,true,closure)
    end

    # Independent nested loops over finite relations, without the index,
    # maintained state or any intermediate nodes from earlier evaluations.
    function full(left,right,header)
        fresh=T.RelationEvaluation(scope,Dict{String,Int}(),1)
        for table in (left,right)
            for ref in values(table.rows)
                fresh.witnesses[ref]=evaluation.witnesses[ref]
            end
            ref=table.completion_ref
            isnothing(ref) || (fresh.witnesses[ref]=evaluation.witnesses[ref])
        end
        groups=Dict{Tuple,Vector{String}}()
        for ((x,k),a) in left.rows, ((j,y),b) in right.rows
            k==j && x!=y || continue
            detail=[layout["shared"],layout["output"],layout["distinct"],(x,k,j,y)]
            ref=T.relation_witness!(fresh,"and",[a,b];detail)
            push!(get!(Vector{String},groups,(y,x)),ref)
        end
        return T.finite_relation_result(fresh,"join",header,groups,[left,right];detail=layout)
    end

    function check(left,right,previous=nothing;inserted=0,removed=0,replaced=0,carried=0,
                   rebuilt=0,retained=0,reorder=false)
        header=T.joined_columns(left.columns,right.columns,layout["shared"],layout["output"],layout["distinct"])
        left_rows,right_rows=collect(left.rows),collect(right.rows)
        if reorder
            reverse!(left_rows)
            reverse!(right_rows)
        end
        pairs=T.indexed_join_pairs([(row[2],) for (row,_) in left_rows],[(row[1],) for (row,_) in right_rows])
        state=isnothing(previous) ? nothing : previous.state
        result=T.maintain_join_proofs(evaluation,left,right,layout,header,left_rows,right_rows,pairs,state)
        expected=full(left,right,header)
        @test T.same_relation(result.table,expected)
        @test all(ref->T.relation_support(evaluation,ref).valid,values(result.table.rows))
        d=result.delta
        @test (d.inserted,d.removed,d.replaced,d.carried)==(inserted,removed,replaced,carried)
        @test (d.rebuilt_outputs,d.retained_outputs)==(rebuilt,retained)
        if !isnothing(previous)
            @test d.completion_changed==(expected.completion_ref!=previous.table.completion_ref)
        end
        return result
    end

    a=[(0,1),(0,2),(4,5)]
    b=[(1,3),(2,3),(5,6),(1,0),(2,0),(8,9)]
    l,r=relation("left",a),relation("right",b)
    cold=check(l,r;inserted=3,rebuilt=2)
    @test Set(keys(cold.table.rows))==Set([(3,0),(6,4)])
    @test length(evaluation.witnesses[cold.table.rows[(3,0)]]["parents"])==2
    hot=check(l,r,cold;carried=3,retained=2,reorder=true)

    # Both sides change. The new pair through 7 replaces one of two paths
    # to the same output, while the path through 8 creates a new output.
    a=[(0,2),(4,5),(0,7),(7,8)]
    b=[(2,3),(5,6),(7,3),(1,0),(2,0),(8,9)]
    l,r=relation("left",a),relation("right",b)
    changed=check(l,r,hot;inserted=2,removed=1,carried=2,rebuilt=2,retained=1)
    @test changed.table.rows[(3,0)]!=hot.table.rows[(3,0)]
    @test changed.table.rows[(6,4)]==hot.table.rows[(6,4)]
    @test haskey(changed.table.rows,(9,7))

    # Replacing both proofs of one pair counts once. A changed proof on a
    # pair rejected by distinct must not change any projected output.
    l=relation("left",a;reproved=[(0,2)])
    r=relation("right",b;reproved=[(2,3),(2,0)])
    replaced=check(l,r,changed;replaced=1,carried=3,rebuilt=1,retained=2)
    @test replaced.table.rows[(3,0)]!=changed.table.rows[(3,0)]
    r=relation("right",b;reproved=[(2,3)])
    unchanged=check(l,r,replaced;carried=4,retained=3)
    r=relation("right",b;reproved=[(2,3),(5,6)])
    one_side=check(l,r,unchanged;replaced=1,carried=3,rebuilt=1,retained=2)

    l=relation("left",[(0,2),(4,5),(7,8)];reproved=[(0,2)])
    single=check(l,r,one_side;removed=1,carried=3,rebuilt=1,retained=2)
    @test evaluation.witnesses[single.table.rows[(3,0)]]["kind"]=="and"
    remaining=[(5,6),(7,3),(1,0),(2,0),(8,9)]
    r=relation("right",remaining;reproved=[(5,6)])
    withdrawn=check(l,r,single;removed=1,carried=2,retained=2)
    @test !haskey(withdrawn.table.rows,(3,0))

    # Completion is a separate proof, even if every positive row survives.
    r=relation("right",remaining;reproved=[(5,6)],version=2)
    resealed=check(l,r,withdrawn;carried=2,retained=2)
    @test resealed.delta.completion_changed
    empty_right=relation("right",Tuple[])
    closed=check(l,empty_right,resealed;removed=2)
    @test isempty(closed.table.rows) && !isnothing(closed.table.completion_ref)
    incomplete=check(l,relation("right",Tuple[];complete=false),closed)
    @test isempty(incomplete.table.rows) && isnothing(incomplete.table.completion_ref)
    both_empty=check(relation("left",Tuple[]),empty_right,incomplete)
    @test both_empty.table.domain_complete
    check(l,r,both_empty;inserted=2,rebuilt=2)
end

@testset "正式连接查询换源后撤回末份证明" begin
    T=TddESCat
    scope=T.RelationScope("algebra","columns","terms","integer","before")
    evaluation=T.RelationEvaluation(scope,Dict{String,Int}(),1)
    signature=Dict{String,Any}("schema_version"=>3,"sorts"=>Any[],"operators"=>Any[])
    columns=fill(("Integer","before"),2)
    left=T.relation_atom!(signature,"left",columns)
    right=T.relation_atom!(signature,"right",columns)
    joined=T.relation_join!(signature,left,right;shared=[(1,0)],output=[0,3])
    query=T.prepare_relation_query(joined.term,signature;slots=["SceneBefore"])
    a,b,c,d=[T.relation_witness!(evaluation,"literal",();detail=i) for i in 1:4]
    function input(name,rows)
        T.install_relation_atom!(evaluation,name,T.RelationTable(columns,scope,rows,true,true,true,d))
    end
    input("left",Dict((0,1)=>a,(0,2)=>b,(4,5)=>c))
    input("right",Dict((1,3)=>d,(2,3)=>d,(5,6)=>d))
    read_join()=T.evaluate_prepared_relation(query,evaluation,:observation)
    first=read_join()
    @test first.domain_complete && length(first.rows)==2
    @test evaluation.witnesses[first.rows[(0,3)]]["kind"]=="or"
    state()=evaluation.count_workspace[:join_proofs].state
    @test length(state().pairs)==3
    T.withdraw_relation_premises!(evaluation,[a])
    second=read_join()
    @test !second.domain_complete && isnothing(second.completion_ref)
    @test length(state().pairs)==2
    @test evaluation.witnesses[second.rows[(0,3)]]["kind"]=="and"
    @test second.rows[(4,6)]==first.rows[(4,6)]
    T.withdraw_relation_premises!(evaluation,[b])
    third=read_join()
    @test length(state().pairs)==1
    @test third.rows==Dict((4,6)=>first.rows[(4,6)])
    T.withdraw_relation_premises!(evaluation,[third.rows[(4,6)]])
    @test isempty(read_join().rows)
end

@testset "直接与维护入口先剔除已撤行，相同空表仍按域隔离" begin
    T=TddESCat
    scene=T.RelationScope("public","now","components","binding","before")
    prior=T.RelationScope("public","then","components","binding","before")
    columns=fill(("Integer","before"),2)
    layout=Dict("shared"=>[(1,0)],"distinct"=>Tuple{Int,Int}[],"output"=>[0,3])
    unread(scope)=T.RelationTable(columns,scope,Dict(),false,false,false,nothing)
    @test T.same_relation(unread(scene),unread(T.RelationScope(T.scope_identity(scene)...)))
    @test !T.same_relation(unread(scene),unread(prior))
    for (shared,output,distinct) in (([(true,0)],[0,3],[]), ([(1,false)],[0,3],[]),
            ([(1,0,2)],[0,3],[]), (Any[(1,0),[1,0]],[0,3],[]), ([(1,0)],[true],[]),
            ([(1,0)],[0,3],[(false,2)]), ([(1,0)],[0,3],[(0,2,3)]))
        @test_throws ErrorException T.joined_columns(columns,columns,shared,output,distinct)
    end
    for mode in (:operand,:conjunction,:group,:completion,:observation)
        env=T.RelationEvaluation(scene,Dict("now"=>0),1)
        left=T.observe_relation!(env,"left",columns,[(1,2),(1,3),(7,8)];event_reads=["now"],domain_complete=true)
        right=T.observe_relation!(env,"right",columns,[(2,4),(3,4),(8,9)];event_reads=["now"],domain_complete=true)
        query=(;request=T.relation_request(env,["SceneBefore"],:observation,"binary",(nothing,nothing)),term="binary")
        function read_both()
            direct=T.exact_relation_join(env,left,right,layout)
            tracked=T.exact_relation_join(env,left,right,layout;maintenance_request=query)
            @test T.same_relation(direct,tracked)
            @test T.live_relation_table(env,direct) === direct
            @test all(T.relation_support(env,w).valid for w in values(direct.rows))
            return direct
        end
        @test_throws ErrorException T.exact_relation_join(env,unread(prior),right,layout)
        original=read_both()
        @test original.domain_complete && length(original.rows)==2
        id=original.rows[(1,4)]
        paths=env.witnesses[id]["parents"]
        @test length(paths)==2
        before=copy(original.rows)
        if mode in (:operand,:conjunction)
            a,b=mode==:operand ? [left.rows[(1,2)],left.rows[(1,3)]] : paths
            T.withdraw_relation_premises!(env,[a])
            alternative=read_both()
            @test alternative.rows[(1,4)]!=id && alternative.rows[(7,9)]==before[(7,9)]
            @test !alternative.domain_complete || mode==:conjunction
            @test T.relation_support(env,id).valid
            @test T.relation_support(env,alternative.rows[(1,4)]).events==Set(["now"])
            T.withdraw_relation_premises!(env,[b])
            @test !T.relation_support(env,id).valid
        elseif mode==:group
            T.withdraw_relation_premises!(env,[id])
            mktempdir() do directory
                capture=T.OperationReceipts((;store=T.RunStore(directory),before_ref="now"),ReentrantLock(),Dict(),Set())
                delivery=Ref{Union{Nothing,String}}("stale")
                guard=merge(query,(;delivery))
                Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
                    @test_throws ErrorException T.exact_relation_join(env,left,right,layout;maintenance_request=guard)
                end
                @test isnothing(delivery[])
                folder=joinpath(directory,"learning","operations")
                @test !isdir(folder) || isempty(readdir(folder))
            end
        elseif mode==:completion
            T.withdraw_relation_premises!(env,[original.completion_ref])
        else
            T.withdraw_relation_premises!(env,["now"])
        end
        final=read_both()
        @test isnothing(final.completion_ref) && !final.domain_complete
        expected=mode==:observation ? Dict() : mode==:completion ? before : Dict((7,9)=>before[(7,9)])
        @test final.rows==expected && original.rows==before
        empty!(env.withdrawn)
        @test T.same_relation(read_both(),original)
    end
end
