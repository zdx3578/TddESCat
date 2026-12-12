using Test, TddESCat

@testset "极小附加要求与全后继可用性" begin
    # Small finite set systems. No observation, dispatch, recorder or environment.
    families=[[i for i in 1:3 if u & (1<<(i-1)) != 0] for u in 0:7]
    needs=[(;action=Dict("id"=>i)) for i in 1:3]
    problem=TddESCat.preservation_problem
    @test problem(needs,()).status=="no_success"
    @test problem(needs,[(;menu=nothing)]).status=="await_readable_menu"
    @test problem((),[(;menu=[1])]).status=="no_other_use"
    requirements=[Dict("action"=>r.action) for r in needs]
    @test_throws ErrorException TddESCat.missing_legal_requirements(requirements,[],Int[])
    for left in families, right in families
        menus=[left,right]
        @test TddESCat.missing_legal_requirements(requirements,menus,[1,2])==setdiff(1:3,intersect(left,right))
        result=problem(needs,[(;event=i,menu=m) for (i,m) in enumerate(menus)])
        if any(m->length(m)==3,menus)
            @test result.status=="reuse_available" && isempty(result.cover.selected)
        else
            @test result.status=="new_requirement"
            selected=result.cover.selected
            @test all(m->!issubset(selected,m),menus)
            @test all(w->setdiff(selected,menus[w.source])==[w.column],result.cover.deletion)
        end
    end
end
