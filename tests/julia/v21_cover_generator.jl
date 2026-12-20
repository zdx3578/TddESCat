using TddESCat, Test

@testset "支撑保留要求按全部原位成员核验，同色异位和同位变形均不替代" begin
    T=TddESCat
    before=UInt8[0 4 0 0 4; 0 0 0 0 0]
    moved=UInt8[0 4 0 4 0; 0 0 0 0 0]
    merged=UInt8[0 4 0 4 4; 0 0 0 0 0]
    row(id,f)=(;event=id,before,after=f)
    p=T.support_preservation([row("a",moved),row("b",merged)])
    id=findfirst(==(T.response_digest([(0,0,4)])),p.roles)
    @test !isnothing(id) && length(p.roles)==2
    @test all(r->r.anchors[id]==[(1,0),(4,0)] && r.missing[id]==[(4,0)],p.bindings)
    @test all(r->id ∉ r.retained,p.strategies)
    original=T.preservation_problem(p.needs,p.strategies)
    @test original.cover.status==:covered && only(original.cover.deletion).source=="a"
    proof=T.run_preservation(T.base_cover_search(),p.needs,p.strategies;
        generator=T.cover_generator(;solver=:shared_minima)).proof
    @test proof.status==:verified && proof.solution.cover==original.cover
    @test proof.solution.program.left==("support",) && proof.solution.program.right==("retained",)
    @test any(call->length(get(call,:minima,[]))==1 && call.answer==original.cover,proof.execution.calls)
    q=T.support_preservation([row("a",before),row("b",merged)])
    @test q.roles==p.roles && T.preservation_problem(q.needs,q.strategies).cover.unresolved==["a"]
    @test_throws ArgumentError T.support_preservation([row("a",before),row("a",merged)])
    @test_throws ArgumentError T.support_preservation([row("a",before[:,1:3])])
    other=fill(UInt8(9),size(before))
    @test isnothing(T.support_preservation([row("a",before),(;event="b",before=other,after=moved)]))
end

@testset "生成器由定义决定搜索、停止位置、求解与回填" begin
    T=TddESCat
    memo=T.CoverSolves()
    solve(rows)=T.checked_cover_solve!(memo,rows,collect(eachindex(rows)),:shared_minima)
    first_use=solve([[1,2],[2]])
    @test first_use.selected==[2] && only(first_use.deletion).source==1
    second=solve([[2],[1,2],[2]])
    @test last(memo.receipts).hit && length(second.requirements)==3
    @test solve([[1,2]]).selected==[1]
    @test !last(memo.receipts).hit
    for bits in 0:255
        rows=[[k for k in 1:3 if isodd(j>>(k-1))] for j in 0:7 if isodd(bits>>j)]
        @test solve(rows)==T.minimal_distinction_cover(rows)
        reverse!(rows)
        @test solve(rows)==T.minimal_distinction_cover(rows)
    end
    needs=[(;action=Dict("id"=>i)) for i in 1:3]
    strategies=[(;event="first",menu=[3]),(;event="second",menu=[1,3])]
    problem=(;needs,strategies)
    run(g;limit=10000)=T.discover_preservation(nothing,needs,strategies;generator=g,max_work=limit)
    standard=run(T.cover_generator())
    generator=T.cover_generator(;solver=:shared_minima)
    compact=run(generator)
    @test standard.result==compact.result==T.preservation_problem(needs,strategies)
    @test standard.audit.paths==compact.audit.paths
    short=run(T.cover_generator(;solver=:shared_minima,comparisons=(:different,),quantifiers=(:all,),
        recoveries=(:requirement,)))
    @test length(short.audit.paths)==1 && short.result==standard.result && short.audit.work<compact.audit.work
    @test isnothing(run(T.cover_generator(;recoveries=(:strategy,))).result.cover)
    @test_throws ArgumentError run(merge(generator,(;definition="old")))
    @test_throws ArgumentError run(T.cover_generator(;quantifiers=(:none,)))
    @test_throws ArgumentError run(T.cover_generator(;comparisons=(:equal,:equal)))
    stopped=run(generator;limit=4)
    @test stopped.audit.execution.interrupted.row==2 && stopped.audit.execution.interrupted.column==2
    @test isempty(stopped.audit.paths) && stopped.audit.status==:work_limit
    bad=deepcopy(compact.result.cover)
    bad.deletion[1]=(;column=2,source="second")
    @test !T.check_preservation_program((;cover=bad,program=last(compact.audit.paths).program),needs,strategies)
    if haskey(ENV,"TDDE_GENERATOR_CASES")
        T.atomic_json(ENV["TDDE_GENERATOR_CASES"],(;problem,standard,compact,short,stopped))
    end
end
