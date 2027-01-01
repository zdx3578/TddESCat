module ObservableGoals
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
const D=T.DirectionalConditions
scope(xs;complete=true,dependencies=Set{String}())=T.SuccessorScope(Set{Int}(xs),T.proven,complete,dependencies)
function test_goals()
    @testset "共同命令、真实可见分支与保护的逆像" begin
        states=Set(1:6)
        menu=Dict(1=>Set([1,2,3]),2=>Set([1,2,3]),3=>Set([1,2]),4=>Set([1,2]))
        labels=Dict(i=>Set([i<=2 ? 0 : i]) for i in states)
        warm=Set([1,2])
        goal=Set([5])
        edges=Dict((1,1)=>scope([5]),(1,2)=>scope([6]),(2,1)=>scope([6]),(2,2)=>scope([5]),
            (1,3)=>scope([3]),(2,3)=>scope([4]),(3,1)=>scope([5]),(4,1)=>scope([6]),
            (3,2)=>scope([6]),(4,2)=>scope([5]))
        model=T.PlanningModel(states,menu,edges,labels,Dict{String,String}())
        solve(;kwargs...)=T.regress_observable_goal(model,warm,goal;kwargs...)
        a=solve()
        @test a.status==:policy && a.steps==2 && a.policy.action==3
        @test only(a.accepted).action==3 && a.scope==:candidate_family
        @test a.policy.branches[3].action==1 && a.policy.branches[4].action==2
        @test length(only(a.conflict.cores).core)==2
        @test any(p->p.action==3 && p.usable,a.probes)
        @test T.finite_policy_certificate(model,a.policy,warm,goal)
        @test solve(depth=1).status==:depth_limit
        visited=Ref(0)
        limited=solve(max_work=1,transition_check=(s,c,d)->(visited[]+=1;true))
        @test limited.status==:incomplete && isempty(limited.accepted)
        @test visited[]==limited.checked==1
        @test solve(complete_environment=true).scope==:closed_model
        @test T.regress_observable_goal(model,goal,goal).steps==0
        @test_throws ArgumentError T.regress_observable_goal(model,Set{Int}(),goal)

        labels[4]=Set([3])
        merged=solve()
        @test merged.status==:no_common_policy && isempty(merged.accepted)
        # Only the third observation became indistinguishable. The other
        # probes can distinguish after some branches already lost the goal.
        @test !only(filter(p->p.action==3,merged.probes)).usable
        @test all(p->p.usable,filter(p->p.action in (1,2),merged.probes))
        labels[4]=Set{Int}()
        @test solve().status==:unresolved
        labels[4]=Set([4])
        frames(s,c,d)=s==1 && c==3 ? [true,false,true] : [true]
        guard=(s,c,d)->T.process_protection(frames(s,c,d),identity)
        broken=solve(transition_check=guard)
        @test isempty(broken.accepted) && isnothing(broken.policy)
        @test only(broken.rejected).protection==T.disproven
        @test T.process_protection(Bool[],identity)==T.unknown_truth
        @test T.process_protection([nothing,true],identity)==T.unknown_truth
        @test T.process_protection([nothing,false],identity)==T.disproven
        edges[(1,3)]=scope([3];complete=false)
        @test solve().status==:unresolved
        edges[(1,3)]=scope([])
        @test solve().status==:unresolved
        edges[(1,3)]=scope([3];dependencies=Set(["e"]))
        @test solve().status==:unresolved
        model.versions["e"]="v1"
        a=solve()
        @test a.status==:policy
        model.versions["e"]="v2"
        @test T.revalidate_policy(model,a.policy,warm)=="dependency_changed"
        edges[(1,3)]=scope([5,6])
        b=solve()
        branch=only(filter(r->r.state==1 && r.cmd==3,b.branches))
        @test branch.possible==T.proven && branch.guarantee==T.disproven
        @test branch.violations==Set([6]) && isnothing(b.policy)
        edges[(1,3)]=scope([5];complete=false)
        branch=only(filter(r->r.state==1 && r.cmd==3,solve().branches))
        @test branch.possible==T.proven && branch.guarantee==T.unknown_truth
    end

    @testset "同一回执里已经达到目标的成员也必须参加后续动作" begin
        actions=Dict(1=>Set([1]),2=>Set([1]),3=>Set([2]),4=>Set([2]))
        edges=Dict((1,1)=>scope([3]),(2,1)=>scope([4]),(3,2)=>scope([5]),(4,2)=>scope([5]))
        states=Set(1:5)
        labels=Dict(i=>Set([i==5 ? 1 : 0]) for i in states)
        m=T.PlanningModel(states,actions,edges,labels,Dict{String,String}())
        goals=Set([3,5])
        @test T.regress_observable_goal(m,Set(1:2),goals).steps==2
        edges[(3,2)]=scope([])
        @test isnothing(T.regress_observable_goal(m,Set(1:2),goals).policy)
    end

    @testset "三者冲突与分向作用域的事前目标反推" begin
        family=([1,2],[2,3],[1,3])
        actions=Dict(i=>Set(1:3) for i in eachindex(family))
        effects=Dict((i,c)=>scope([c in family[i] ? 4 : 5]) for i in 1:3 for c in 1:3)
        labels=Dict(i=>Set([i<=3 ? 0 : i]) for i in 1:5)
        model=T.PlanningModel(Set(1:5),actions,effects,labels,Dict{String,String}())
        result=T.regress_observable_goal(model,Set(1:3),Set([4]))
        @test result.status==:no_common_policy && isempty(result.accepted)
        proof=only(result.conflict.cores)
        @test Set(proof.core)==Set(1:3) && all(d->length(d.commands)==1,proof.deletion)
        for i in 1:3
            @test T.regress_observable_goal(model,setdiff(Set(1:3),[i]),Set([4])).steps==1
        end

        l=D.Ledger()
        q(id)=D.Statement("menu","predicate","v1",id,"observed")
        x,y=q("a"),q("b")
        for side in D.SIDES
            D.support!(l,x,side,["s1"])
            D.support!(l,y,side,["s2"])
        end
        a,b,c=(1,-1,-1),(2,-1,-1),(3,-1,-1)
        menu=[a,b,c]
        opportunities=[D.Opportunity(p,cmd,"joint",v) for p in (x,y)
            for (cmd,v) in [(a,p==x),(b,true),(c,false)]]
        f=D.freeze!(l,"frame","earlier",menu,opportunities)
        solve()=T.regress_observable_goal(l,f;binding="joint",effect="observed")
        diagnosis=solve()
        @test getproperty.(diagnosis.commands,:status)==[:possible_only,:guaranteed_in_family,:impossible_in_family]
        @test diagnosis.answer.policy.action==b
        @test T.regress_observable_goal(l,f;binding="other",effect="observed").status==:unbound
        D.withdraw!(l,"s2")
        @test solve().answer.status==:unresolved
        @test getproperty.(solve().commands,:status)==[:possible_only,:possible_only,:unknown]
        D.settle!(l,f,"frame","earlier",c,c,"actual","group",(k,m)->true)
        @test_throws ArgumentError solve()
    end
end
test_goals()
N.with_backend(N.contract()) do
    test_goals()
end
end
