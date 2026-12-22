using Test,TddESCat

@testset "单步无区别时沿全部成员的共同公开历史找下一次实验" begin
    T=TddESCat
    step(i)=(i,-1,-1)
    click(i)=(6,i,1)
    begin_states=Set(1:3)
    goals=Set(7:9)
    enabled=Dict(i=>i<=3 ? Set([step(1);filter(!=(click(i)),click.(1:3))]) :
        i<=6 ? Set([step(2),step(3)]) : Set{T.ConcreteAction}() for i in 1:9)
    labels=Dict(i=>Set([i<=3 ? "same" : i<=6 ? "next" : string(i)]) for i in 1:9)
    refs=Dict("f$i"=>"v$i" for i in 1:9)
    edge(t,s)=T.SuccessorScope(Set(t),T.proven,true,Set(["f$s"]))
    effects=Dict{Tuple{Int,T.ConcreteAction},T.SuccessorScope{Int}}()
    for s in 1:3
        effects[s,step(1)]=edge([s+3],s)
        effects[s+3,step(2)]=edge([s+6],s+3)
        effects[s+3,step(3)]=edge([s],s+3)
    end
    model=T.PlanningModel(Set(1:9),enabled,effects,labels,refs)
    choices=Dict(s=>setdiff(enabled[s],[step(1)]) for s in begin_states)
    function issue()
        proof=T.planning_wire(model,begin_states,goals,nothing)
        mapping=[(;state=s,commands=sort!(collect(choices[s]);by=repr)) for s in 1:3]
        allowed=[(;state=s,commands=sort!(collect(enabled[s]);by=repr)) for s in 1:3]
        scope=(;target="g",prefix=NamedTuple[],proof,mapping,allowed)
        ctx=(;target="g",cursors=Dict(),scope=()->scope)
        T.lift_probe_family(model,choices,1,enabled;context=ctx)
    end
    original=issue()
    @test !any(p->p.usable,original.probes)
    @test original.trajectory.status==:separable
    row=only(original.trajectory.tested)
    @test only(row.path).targets==[4,5,6] && only(row.path).states==[1,2,3]
    @test only(row.cores).core==[4,5,6]
    selected=only(T.lift_experiments(original))
    marker=selected.lift_probe
    @test selected.action==step(2) && marker["origin"]==[1,2,3] && marker["members"]==[4,5,6]
    comparison=(;trail=marker["trail"],belief=marker["members"])
    function route(depth=1)
        T.joint_experiment_route(model,begin_states,comparison,depth)
    end
    @test route(0).status=="depth_limit"
    @test route().policy.action==step(1)
    @test T.finite_policy_certificate(model,route().policy,begin_states,Set(4:6))
    effects[1,step(1)],effects[2,step(1)]=effects[2,step(1)],effects[1,step(1)]
    @test route().status=="belief_changed"
    effects[1,step(1)],effects[2,step(1)]=effects[2,step(1)],effects[1,step(1)]
    effects[1,step(1)]=edge([4,5],1)
    incomplete=issue()
    @test incomplete.trajectory.status==:open && isempty(T.lift_experiments(incomplete))
    effects[1,step(1)]=edge([4],1)
    effects[2,step(1)]=edge([4],2)
    merged=issue()
    @test merged.trajectory.status==:open && only(merged.trajectory.blocked).reason==:partial_merge
    effects[3,step(1)]=edge([4],3)
    collapsed=issue()
    @test collapsed.trajectory.status==:no_path_in_scope && isempty(collapsed.trajectory.tested)
    for s in begin_states
        effects[s,step(1)]=edge([s+3],s)
        for a in choices[s]
            effects[s,a]=edge([7],s)
        end
    end
    view=T.induce_control_abstraction(model,[Dict(s=>s in goals for s in model.states)];roots=begin_states,goals)
    @test view.status==:qualified
    op=only(last(k) for (k,v) in view.rho if first(k)==1 && v==choices[1])
    node=(;action=op,belief=Set(values(view.alpha)))
    failures=NamedTuple[]
    ctx=(target="q",cursors=Dict(),proof=()->T.planning_wire(model,begin_states,goals,nothing))
    @test isnothing(T.lift_abstract_policy(model,view,node,begin_states;lift_context=ctx,on_revision=w->push!(failures,w)))
    real=only(failures).query.lift_family
    @test real.scope.task_domain && length(real.scope.classes)==9 && real.trajectory.status==:separable
    haskey(ENV,"TDDE_LIFT_TRAJECTORIES") && write(ENV["TDDE_LIFT_TRAJECTORIES"],
        T.JSON.json((;original,selected,incomplete,merged,collapsed,real)))
end
