using Test,TddESCat

@testset "抽象策略无法共同执行时保留极小冲突和逐项删减见证" begin
    T=TddESCat
    actions=Dict(1=>Set([1,2]),2=>Set([2,3]),3=>Set([1,3]),4=>Set([1,2,3]))
    labels=Dict(i=>Set([i]) for i in 1:4)
    scope(i)=T.SuccessorScope(Set([i]),T.proven,true,Set{String}())
    effects=Dict((i,a)=>scope(i) for (i,as) in actions for a in as)
    model=T.PlanningModel(Set(1:4),actions,effects,labels,Dict{String,String}())
    view=(;rho=Dict((i,1)=>copy(as) for (i,as) in actions),alpha=Dict(i=>1 for i in 1:4),
        reads=String[],labels=Dict(i=>1 for i in 1:4))
    node=(;action=1,belief=Set([1]),branches=Dict(1=>(;belief=Set([1]),action=nothing)))
    gaps=NamedTuple[]
    solve(ids)=T.lift_abstract_policy(model,view,node,Set(ids);on_revision=w->push!(gaps,w))
    @test isnothing(solve(1:4))
    gap=only(gaps)
    @test isempty(gap.actions) && gap.query.lift_conflict.core==[1,2,3]
    @test [r.commands for r in gap.query.lift_conflict.deletion]==[[3],[1],[2]]
    @test solve([1,2]).action==2 && length(gaps)==1
    view.rho[(1,1)]=Set([1])
    view.rho[(2,1)]=Set([3])
    @test isnothing(solve([1,2]))
    @test last(gaps).actions==Set([2]) && last(gaps).query.lift_conflict.core==[1,2]
    @test only(last(gaps).query.distinctions).guaranteed
    # The achievable pair reduction is conditional on the response being readable.
    old=(;status=:closed,cores=[[1,2],[1,3],[2,3,4]])
    branches=[(;survivors=[1,2,4]),(;survivors=[2,3,4])]
    p=T.control_pair_separation(old,1:4,branches)
    @test p.pairs==[[1,2],[1,3]] && p.retained==[[1],Int[]]
    @test p.guaranteed==0 && p.conditional==1 && p.unread==2
    @test p.bits_log2==[4,4] && p.readable_bits_log2==[4,3]
    unfinished=T.control_pair_separation(merge(old,(;status=:work_limit)),1:4,branches)
    @test unfinished.upper==6 && isnothing(unfinished.conditional)
    cert=(;status=:compared,domain=(;census=["only"]),readers=[],branches=[(;members=["only"])],
        unread_models=String[],guaranteed=0,conditional=0)
    @test T.joint_read_bound(cert).bits_log2==[1,1]
    @test T.joint_read_bound(merge(cert,(domain=(;census=String[]),))).status==:empty_census
end

@testset "不可共同控制的极小组按删除见证展开" begin
    T=TddESCat
    failed=[[1,2,3],[2,3,4],[2,5]]
    status(cell)=any(c->issubset(c,cell),failed) ? :conflict : :solved
    found=T.policy_core_family(status,1:6)
    @test found.status==:closed
    @test sort(found.cores)==sort(failed)
    @test found.examined < 2^6-1
    @test T.policy_core_family(status,1:6;limit=2).status==:work_limit
    @test T.policy_core_family(s->length(s)==2 ? :open : status(s),1:6).status==:open
    # Independent exhaustive subset oracle for all antichains on three inputs.
    cells=[[i for i in 1:3 if !iszero(mask & (1<<(i-1)))] for mask in 1:7]
    for mask in 0:127
        excluded=[cells[j] for j in 1:7 if !iszero(mask & (1<<(j-1)))]
        minimal=[s for s in excluded if !any(t->t!=s && issubset(t,s),excluded)]
        family=T.policy_core_family(s->any(c->issubset(c,s),excluded) ? :conflict : :solved,1:3)
        @test family.status==:closed && sort(family.cores)==sort(minimal)
    end
end

@testset "实验按新增的后继冲突排序，未读保留联合后继" begin
    T=TddESCat
    scope(ds)=T.SuccessorScope(Set(ds),T.proven,true,Set{String}())
    enabled=Dict(s=>Set{Tuple{Int}}() for s in 1:7)
    edges=Dict{Tuple{Int,Tuple{Int}},typeof(scope([7]))}()
    function step(s,a,ds)
        push!(enabled[s],(a,))
        edges[(s,(a,))]=scope(ds)
    end
    for s in 1:6
        step(s,30+s,[7])
    end
    step(1,10,[3,4,6])
    step(1,20,[3,4])
    for a in [10,20]
        step(2,a,[5])
    end
    labels=Dict(i=>Set([i==5 ? 1 : 0]) for i in 1:7)
    model=T.PlanningModel(Set(1:7),enabled,edges,labels,Dict{String,String}())
    roots,goal=Set([1,2]),Set([7])
    ref=T.policy_read_refinement(model,roots,goal,())
    graph=T.solve_policy(model,roots,goal;abstract=false,root_frontier=true)
    probes=T.policy_conflict_probes(model,ref)
    front=T.control_distinction_front(model,ref,goal,probes,graph)
    @test getproperty.(front,:action)==[(20,),(10,)]
    @test all(r->r.ordinary && r.guaranteed==0 && r.conditional==1,front)
    @test [r.conflicts.added for r in front]==[1,3]
    @test [r.conflicts.remaining for r in front]==[3,6]
    @test all(r->!r.conflicts.open && !r.conflicts.lost,front)
    @test only(first(front).conflicts.visible[1].rows).parents==[1]
    @test count(r->!r.added,first(front).conflicts.unread.rows)==2
    if haskey(ENV,"TDDE_CONFLICT_CASE")
        proof=T.planning_wire(model,roots,goal,nothing)
        T.atomic_json(ENV["TDDE_CONFLICT_CASE"],(;proof,refinement=ref,probes,control_front=front,conflict_family_version=2))
    end
end
