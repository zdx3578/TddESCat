using TddESCat, Test

@testset "碰撞扩展可逆解码器族，严格改善才替换原程序" begin
    T=TddESCat
    bits=[(0,0),(1,1),(0,1),(1,0)]
    rows=[(i-1,x,y,x|y) for (i,(x,y)) in enumerate(repeat(bits,2))]
    derive(rows)=T.derive_ordered_count_keys(rows,4,[0],[1,2],(3,))
    result=derive(rows)
    family=result.decoder_family
    @test family.seed==(;columns=(0,),entries=8,cells=24)
    @test family.status==:complete && family.order==(1,2,0)
    @test [t.collision for t in family.trials] == [(1,3),(1,4),nothing]
    @test result.layout.determinant==(1,2)
    @test result.encoded==16 && result.entries==4
    @test Tuple(family.order[i] for i in result.decoder.selected)==result.layout.determinant
    for witness in result.decoder.deletion
        a,b=rows[collect(witness.source)]
        @test a[4]!=b[4]
        @test [i for i in result.decoder.selected if a[family.order[i]+1]!=b[family.order[i]+1]]==[witness.column]
    end
    columns=fill(("Integer","before"),4)
    domain=(;columns=columns[1:1],rows=Dict((r[1],)=>"domain" for r in rows),role=:observation)
    operand(rows)=(;columns,rows=Dict{Tuple,String}(r=>string(r[1]) for r in rows),role=:observation)
    before=operand(rows)
    contract(input)=T.count_support_contract(input,domain,[0],[1,2],:observation)
    old=contract(before)
    @test old.method.encoding.determinant==(1,2)
    plan=T.count_support_plan(old)
    state=plan.init((before,domain))
    @test T.count_state_valid(state,before,old)
    after=operand(rows[2:end])
    updated=contract(after)
    @test T.count_support_plan(updated)===plan
    @test !isnothing(plan.advance((state,after,domain)))
    @test T.count_state_valid(state,after,updated)
    @test T.count_support_digest(state)==T.count_support_digest(plan.init((after,domain)))
    @test Dict(T.count_source_rows(merge(state,(contract=updated,))))==after.rows

    tie=derive([(i,i,i,i) for i in 1:4])
    @test tie.layout.determinant==(0,) && length(tie.decoder_family.trials)==2
    bigrows=[(i,i%2,0,0,0,0,i%2) for i in 0:512]
    large(input)=T.derive_ordered_count_keys(input,7,[0],[1,2,3,4,5],(6,))
    @test large(bigrows[1:512]).layout.determinant==(1,)
    limited=large(bigrows)
    @test limited.decoder_family.status==:work_limit && isempty(limited.decoder_family.trials)
    @test limited.layout.determinant==(0,)
end
