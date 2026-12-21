using Test,TddESCat

@testset "在相同父本上从调用学习投影，再从投影后的实参学习直接返回" begin
    T=TddESCat
    program=T.cover_modifier()
    generator=T.cover_generator()
    function input(i,x;groups=["e$i","b$i"])
        source="e$i"
        reference=T.minimal_distinction_cover([x];sources=[source])
        return (;id=string(i),source,columns=x,groups,answer=T.response_digest(reference))
    end
    a,b,c,d=input(1,[1,4]),input(2,[2,4,8]),input(3,[4,9]),input(4,[5,9,13,21])
    @test T.fit_modifier(program,[],[]).status==:no_extension
    @test T.fit_modifier(program,[a,b],a.groups).status==:insufficient_roots
    @test T.fit_modifier(program,[a,a],[]).status==:insufficient_roots
    @test T.fit_modifier(program,[a,merge(b,(groups=["e1","e2"],))],[]).status==:insufficient_roots
    result=T.fit_modifier(program,[a,b],[])
    @test result.status==:generated && result.work==6 && result.next.body.steps==(:first,)
    @test [t.accepted for t in first(result.roots).trials]==[false,true,false]
    first_program=result.next
    @test T.fit_modifier(program,[c,d],[]).next==first_program
    extension=T.fit_modifier(first_program,[c,d],[])
    @test extension.status==:generated && extension.next.body.steps==(:first,:only)
    @test T.fit_modifier(extension.next,[c,d],[]).status==:no_extension
    @test T.fit_modifier(program,[input(5,[3]),input(6,[9])],[]).next.body.steps==(:only,)
    @test_throws ArgumentError T.specialize_cover(T.cover_modifier((:last,)),[[1,2]])
    @test_throws ArgumentError T.specialize_cover(merge(program,(definition="stale",)),[[1,2]])
    @test T.compare_modifiers(generator,first_program,extension.next,merge(d,(answer="other",))).status==:regression
    for n in 2:18
        x=collect(3:3:3n)
        row=input(10+n,x)
        for (p,q,counts) in ((program,first_program,[n,1,n]),(first_program,extension.next,[1,0,1]))
            trial=T.compare_modifiers(generator,p,q,row)
            @test trial.status==:reduced && [a.supplied for a in trial.arms]==counts
            @test all(a->a.answer==row.answer && a.elapsed_ns>=0 && a.allocated>=0,trial.arms)
        end
    end
    plan=(solver=:original,rule=nothing)
    for losses in ([[2,1]],[[2,2]],[[1,2],[2,3]],[[1]],[Int[]])
        sources=collect(eachindex(losses))
        @test isnothing(T.specialize_cover(extension.next,losses))
        memo=T.CoverSolves()
        @test T.modified_cover_solve!(memo,losses,sources,plan,extension.next)==T.minimal_distinction_cover(losses;sources)
        @test only(memo.receipts).mode==:original
    end
end
