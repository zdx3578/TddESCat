using Test, TddESCat

@testset "即时同答的后缀进入普通实验入口" begin
    T=TddESCat
    # A finite planning relation, with no synthesized game receipts.
    a,b=(1,-1,-1),(2,-1,-1)
    frames=[fill(UInt8(c),2,2) for c in (0,0,1,1,2,3)]
    histories=[[3,2],[4,3],[2,1],[3,1],[1,2],[1,2]]
    states=[T.ProjectedState(frame,i<=2 ? [1] : i<=4 ? [2] : Int[],histories[i]) for (i,frame) in pairs(frames)]
    labels=Dict(i=>Set([T.semantic_hash(T.observable_successor(s.frame,s.actions))]) for (i,s) in pairs(states))
    effect(t;complete=true)=T.SuccessorScope(Set([t]),T.proven,complete,Set(["r$t"]))
    effects=Dict((1,a)=>effect(3),(2,a)=>effect(4),(3,b)=>effect(5),(4,b)=>effect(6))
    enabled=Dict(i=>Set{T.ConcreteAction}(i<=2 ? [a] : i<=4 ? [b] : []) for i in 1:6)
    model=T.PlanningModel(Set(1:6),enabled,effects,labels,Dict("r$i"=>"v$i" for i in 3:6))
    projection=T.GoalProjection(model,states,Dict(),Set([5]),NamedTuple[],4,0)
    view=T.induce_control_abstraction(model,[Dict(i=>i==5 for i in 1:6)])
    witness=only(r for r in view.revisions if hasproperty(r.query,:future))
    @test isempty(witness.actions) && length(witness.query.future.steps)==2
    roles=Dict(only(labels[i])=>T.projected_roles(s.frame) for (i,s) in pairs(states))
    T.record_projection_abstraction_gap!(projection,roles,witness)
    goal=T.ObservedGoal(1,T.Pixel[],T.MotionShape(),nothing,1)
    decision=(;ranked=[(;action=T.concrete_action(a))],recursive_discovery_version=1)
    offer(d=decision;remaining=2,kwargs...)=T.abstraction_experiment(projection,d,goal;
        observable_successors=true,remaining,kwargs...)
    @test isnothing(offer(merge(decision,(;recursive_discovery_version=0))))
    @test isnothing(offer(;remaining=1))
    @test isnothing(offer(;receipt_census=(_...)->nothing))
    @test isnothing(offer(merge(decision,(;ranked=[(;action=T.concrete_action(b))]))))
    chosen=offer()
    @test chosen.item.action==T.concrete_action(a)
    @test chosen.note["phase"]=="preparation" && chosen.note["command"]==b
    proof=chosen.note["preparation"]
    @test proof["target"]==3 && proof["delayed"]["start"]==1
    @test [n["rank"] for n in proof["nodes"]]==[1,0]
    @test [s["id"] for s in proof["states"]]==[1,3]
    @test T.semantic_hash(proof)==chosen.note["preparation_sha256"]
    @test all(r["complete"] for r in chosen.note["comparisons"])
    # Two different prefixes converge on exactly the same state pair.
    # The first lacks the peer receipt and must not consume the second.
    c=(3,-1,-1)
    for i in (1,2)
        push!(states[i].actions,3)
        push!(enabled[i],c)
        effects[(i,c)]=effect(i+2)
    end
    expanded=merge(decision,(;ranked=[(;action=T.concrete_action(x)) for x in (a,c)]))
    census(game,level,source,command,targets)=source["id"]==2 && Tuple(command)==a ?
        nothing : [(;before="input",event=string(source["id"]))]
    blocked=NamedTuple[]
    later=offer(expanded;receipt_census=census,reachability=blocked)
    @test any(r->r.status=="unverified_competing_path",blocked)
    @test any(r->r.status=="missing_prefix_receipt" && r.position==1 && r.target==2,blocked)
    @test later.item.action==T.concrete_action(c)
    @test later.note["preparation"]["delayed"]["peer"][1]["action"]==collect(c)
    @test offer(merge(decision,(;ranked=[(;action=T.concrete_action(c))]))).item.action==T.concrete_action(c)
    @test isnothing(offer(expanded;remaining=1,receipt_census=census))
    for i in (1,2)
        pop!(states[i].actions)
        delete!(enabled[i],c)
        delete!(effects,(i,c))
    end
    model.versions["r4"]="withdrawn"
    @test isnothing(offer())
    model.versions["r4"]="v4"
    effects[(2,a)]=effect(4;complete=false)
    @test isnothing(offer())
    effects[(2,a)]=effect(4)
    push!(projection.roots,2)
    @test isnothing(offer()) # selecting an individual root would fake the next belief
    delete!(projection.roots,2)
    empty!(states[4].actions)
    @test isnothing(offer())
end
