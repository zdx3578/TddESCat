using Test, TddESCat

@testset "共同策略的期限、未覆盖分支与区别实验" begin
    T=TddESCat
    a,b,c,d=[(i,-1,-1) for i in 1:4]
    edge(target)=T.SuccessorScope(Set([target]),T.proven,true,Set(["r"]))
    enabled=Dict(1=>Set([a,d]),2=>Set([a,d]),3=>Set([b,c]),4=>Set([c]),5=>Set([a]))
    effects=Dict((1,a)=>edge(3),(1,d)=>edge(3),(2,a)=>edge(4),(2,d)=>edge(4),
        (3,b)=>edge(6),(3,c)=>edge(6),(4,c)=>edge(6),(5,a)=>edge(5))
    labels=Dict(i=>Set([i<3 ? "start" : string(i)]) for i in 1:6)
    model=T.PlanningModel(Set(1:6),enabled,effects,labels,Dict("r"=>"v"))
    roots,goal=Set([1,2]),Set([6])
    tasks=[(;model,roots=(s,),goal) for s in sort!(collect(roots))]
    solve(;kwargs...)=T.solve_common_policy(tasks;kwargs...)
    old=T.solve_policy(model,roots,goal;abstract=false)
    @test_throws ArgumentError solve(deadline=-1)
    @test_throws ArgumentError solve(deadline=true)
    @test_throws ArgumentError T.solve_common_policy([merge(first(tasks),(goal=Set([7]),))])
    @test T.solve_common_policy([(;model,roots=goal,goal)];deadline=0).rank==0
    @test solve(deadline=0).status==:depth_limit
    short=T.joint_goal_policy(model,roots,goal,old;deadline=1)
    @test !short.family.prior_valid && isnothing(short.policy) && short.family.status==:depth_limit
    @test short.family.diagnosis.deadline==1
    @test !T.joint_goal_policy(model,roots,goal,old;deadline=1,max_work=1).family.prior_valid
    plan=solve(deadline=2)
    @test plan.rank==2 && plan.complete
    @test map(t->t.action,plan.policy[1].alternatives)==[a,d]
    @test map(t->t.action,plan.policy[plan.policy[1].children["3"]].alternatives)==[b,c]
    @test all(r->r.worst==1 && map(t->t.survivors,r.branches)==[[1],[2]],plan.diagnosis.experiments)
    @test all(r->all(b->b.rank==1,r.branches),plan.diagnosis.experiments)
    @test solve(max_work=1).status==:work_limit && isnothing(solve(max_work=1).diagnosis)
    @test T.solve_common_policy([merge(t,(maintain=s->s!=4,)) for t in tasks]).status==:no_policy_in_scope
    @test T.solve_common_policy([merge(t,(maintain=s->s==4 ? nothing : true,)) for t in tasks]).status==:incomplete
    @test T.solve_common_policy([merge(t,(settled=s->false,)) for t in tasks]).status==:no_policy_in_scope
    @test T.solve_common_policy([merge(t,(settled=s->missing,)) for t in tasks]).status==:incomplete
    @test T.solve_common_policy([merge(t,(locate=s->missing,)) for t in tasks];purpose=:locate).status==:incomplete
    @test T.solve_common_policy([(;model,roots=(5,),goal)]).status==:no_policy_in_scope
    @test T.solve_common_policy([(;model,roots=(3,5),goal)]).status==:no_policy_in_scope
    partial=solve(frontier=[3])
    @test partial.status==:solved && !partial.complete && partial.diagnosis.frontier==[3]
    @test all(r->isnothing(r.gain),partial.front)
    delete!(model.versions,"r")
    @test solve().diagnosis.rejected==[a,d] && solve().status==:incomplete
    model.versions["r"]="v"
    labels[3]=Set(["4"])
    @test all(r->r.worst==2,solve().diagnosis.experiments)
    delete!(enabled[3],c)
    delete!(effects,(3,c))
    conflict=solve()
    @test conflict.status==:no_policy_in_scope && isnothing(conflict.policy)
    @test all(r->isnothing(only(r.branches).rank) && only(r.branches).states==[3,4],conflict.diagnosis.experiments)
    @test solve(frontier=[3]).status==:incomplete
    effects[(2,a)]=T.SuccessorScope(Set([4]),T.proven,false,Set(["r"]))
    @test solve().status==:incomplete && solve().diagnosis.rejected==[a]
    @test only(solve().diagnosis.experiments).action==d
    effects[(2,d)]=T.SuccessorScope(Set{Int}(),T.proven,true,Set(["r"]))
    @test solve().status==:incomplete && isempty(solve().diagnosis.experiments)
end
