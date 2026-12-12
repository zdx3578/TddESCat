using Test
using TddESCat

@testset "计数键沿列内相等模式迁移，碰撞改变时重新求解" begin
    T=TddESCat
    ordered(rows)=sort!(Tuple[r for r in rows];by=T.canonical_bytes)
    # The same integer can have a different first-occurrence rank in each column.
    probe=ordered([(0,1,2),(0,2,1),(1,1,1),(2,1,2)])
    @test T.count_equality_pattern(probe,3)==[[1,1,1],[1,2,2],[2,1,2],[3,1,1]]

    columns=fill(("Integer","before"),4)
    groups,distinct,omitted=[0],[1],(2,3)
    relation(rows,name)=(;columns,role=:observation,
        rows=Dict{Tuple,String}(row=>string(name,i) for (i,row) in pairs(rows)))
    function check(rows,previous,status)
        found=T.count_key_search(rows,4,groups,distinct,omitted,previous)
        @test found.status==status
        @test found.pattern==T.semantic_hash(T.count_equality_pattern(rows,4))
        @test found.derivation==T.count_key_derivation(relation(rows,"cold"),groups,distinct,omitted)
        return found
    end

    source=ordered((g,x,z,g+7) for g in 0:1 for x in 0:3 for z in 0:1)
    initial=check(source,nothing,:cold)
    @test initial.derivation.status==:lossless
    @test initial.derivation.layout.retained==(0,1,2)
    witness=only(initial.derivation.identity.deletion)
    i,j=witness.source
    @test source[i][1:2]==source[j][1:2] && source[i][3]!=source[j][3]
    previous=(;initial.pattern,initial.derivation)

    renamed=ordered((g+5,x+4,z+2,y-4) for (g,x,z,y) in source)
    transferred=check(renamed,previous,:reused)
    @test transferred.pattern==initial.pattern
    @test transferred.derivation==initial.derivation
    @test renamed[i][1:2]==renamed[j][1:2] && renamed[i][3]!=renamed[j][3]

    # Removing all base-key collisions drops the auxiliary index. Exchanging
    # the two omitted columns preserves cardinality but moves the required key.
    single=check(filter(r->r[3]==0,source),previous,:changed)
    @test single.derivation.status==:lossless && !single.derivation.layout.indexed
    switched=check(ordered((g,x,y,z) for (g,x,z,y) in source),previous,:changed)
    @test switched.derivation.layout.retained==(0,1,3)
    @test switched.pattern!=initial.pattern
    # A previously constant dependency on the group can also disappear.
    constant=check(ordered((g,x,z,7) for (g,x,z,_) in source),previous,:changed)
    @test isempty(constant.derivation.layout.determinant)
    extra=check(ordered(vcat(source,Tuple[(0,0,0,8)])),previous,:changed)
    @test extra.derivation.status==:all_columns

    # Reuse the executable plan, then reconstruct full rows from each separate
    # operand. Neither changed values nor changed proofs may leak across fits.
    function initialize(rows,name,search)
        input=relation(rows,name)
        domain=(;columns=columns[1:1],role=:observation,
            rows=Dict{Tuple,String}((r[1],)=>string(name,"-group-",r[1]) for r in rows))
        contract=T.count_support_contract(input,domain,groups,distinct,:observation;search)
        @test contract.derivation==initial.derivation
        plan=T.count_support_plan(contract)
        state=plan.init((input,domain))
        @test T.count_state_valid(state,input,contract)
        @test Dict(T.count_source_rows(merge(state,(;contract))))==input.rows
        return (;plan,state)
    end
    old=initialize(source,"a",initial)
    prior=T.count_support_digest(old.state)
    for rows in (renamed,source)
        new=initialize(rows,"b",check(rows,previous,:reused))
        @test old.plan===new.plan
        @test old.state.decoder!==new.state.decoder && old.state.grouped!==new.state.grouped
        @test isdisjoint(values(old.state.rows),values(new.state.rows))
        @test T.count_support_digest(old.state)==prior
    end
end
