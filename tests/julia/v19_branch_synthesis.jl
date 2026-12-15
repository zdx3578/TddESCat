using TddESCat, Test

@testset "原始正查询的最少分支与联合新增关系" begin
    T=TddESCat
    domain=[0,1]
    yes=[(0,0,0),(0,1,1),(1,0,1),(1,1,0)]
    no=[(a,b,1-c) for (a,b,c) in yes]
    base=[(name=:zero,allowed=[(0,)]),(name=:one,allowed=[(1,)]),(name=:ne,allowed=[(0,1),(1,0)])]
    extension=(;name=:parity,allowed=yes,readable=true,updatable=true,complete=true,cost=2)
    solution=T.discover_branches(domain,yes,no,base;extensions=[extension])
    @test solution.status==:solved
    @test [(s.cost,length(s.branches)) for s in solution.frontier]==[(0,2),(2,1)]
    first_bad=first(solution.conflicts)
    @test length(first_bad.group)==3 && first_bad.breakers==[1]
    @test Tuple(first_bad.assignment[j] for j in first_bad.query.ports)==first_bad.negative
    @test all(r->r in no,[bad.negative for bad in solution.conflicts])
    for s in solution.frontier
        language=isempty(s.selected) ? base : [base;extension]
        accepts(x)=any(b->T.evaluate_product(b.query,domain,language,x,T.DiscoveryWork(100000)) isa Vector,s.branches)
        @test all(accepts,yes)
        @test !any(accepts,no)
    end
    @test T.discover_branches(domain,yes,no,base;max_work=1).status==:work_limit
    @test T.discover_branches(domain,yes,[yes[1]],base).status==:no_program_in_scope
    @test T.discover_branches(domain,yes,[],base).status==:solved
    @test length(only(T.discover_branches(domain,yes,no,base;
        extensions=[merge(extension,(readable=false,))]).frontier).branches)==2
end
