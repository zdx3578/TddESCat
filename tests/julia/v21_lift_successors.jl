using Test,TddESCat

@testset "多方实验逐联合后继求解，包含未读、新冲突、前提损失与全拒绝" begin
    T=TddESCat
    action(i)=(i,-1,-1)
    click(i)=(6,i,1)
    members=Set(1:3)
    allowed=([1,2],[2,3],[3,1])
    mapping=Dict(s=>Set(click.(allowed[s])) for s in members)
    enabled=Dict(s=>s<=3 ? union(mapping[s],action.(1:5)) : Set{T.ConcreteAction}() for s in 1:9)
    effects=Dict{Tuple{Int,T.ConcreteAction},T.SuccessorScope{Int}}()
    scope(out;complete=true)=T.SuccessorScope(Set(out),T.proven,complete,Set(["e"]))
    for s in members
        effects[s,action(1)]=scope(s==1 ? [4,5] : [s+2])
        effects[s,action(2)]=scope(s==1 ? [4,8] : [s==2 ? 4 : 8])
        effects[s,action(3)]=scope(s==1 ? [4,6] : [s==2 ? 4 : 6])
        effects[s,action(4)]=scope([s==2 ? 4 : 6];complete=s!=1)
        effects[s,action(5)]=scope([s==1 ? 4 : 9])
    end
    for s in 4:6
        a=action(s==6 ? 2 : 1)
        push!(enabled[s],a)
        effects[s,a]=scope([7])
    end
    views=[(;id=i,frame="f$i",shape=(4,5),actions=[1,2,3,4,5,6]) for i in 1:9]
    labels=Dict(v.id=>Set([T.semantic_hash((;v.frame,v.shape,v.actions))]) for v in views)
    model=T.PlanningModel(Set(1:9),enabled,effects,labels,Dict("e"=>"v"))
    view=(;rho=Dict((s,1)=>commands for (s,commands) in mapping),alpha=Dict(i=>1 for i in members),
        reads=["e"],labels=Dict(only(labels[i])=>1 for i in 1:9))
    function issue(;inputs=nothing)
        proof=T.planning_wire(model,members,Set([7]),nothing)
        isnothing(inputs) || (proof=merge(proof,(;projected_inputs=inputs)))
        context=(target="g",cursors=Dict(),proof=()->proof)
        output=NamedTuple[]
        node=(;belief=Set([1]),action=1,branches=Dict())
        T.lift_abstract_policy(model,view,node,members;lift_context=context,on_revision=w->push!(output,w))
        return only(output).query.lift_family
    end
    row(q,id)=only(p for p in q.probes if p.action==action(id))
    full=issue()
    @test first(full.probes).action==action(1)
    a=row(full,1).after
    @test a.certified && a.rank==1 && a.conditional==1 && a.guaranteed==0
    @test a.bits_log2==[3,3] && a.readable_bits_log2==[3,2] && a.conditional_cores==1
    @test all(c->c.status==:solved,a.cells)
    @test !row(full,2).usable && row(full,2).after.status==:necessary_loss
    @test all(p->p.lift_probe["action"]!=action(2),T.lift_experiments(full))
    @test row(full,3).usable && row(full,3).after.status==:no_common_policy
    @test !row(full,3).after.certified && row(full,3).after.unresolved==1
    @test only(last(row(full,3).after.cells).conflicts).core==[4,6]
    @test row(full,4).after.status==:incomplete_response
    @test !row(full,5).usable
    partial=issue(;inputs=(;views,frontier=[9]))
    @test row(partial,5).usable && row(partial,5).after.status==:open
    @test Set(b.mask for b in row(partial,1).after.branches)==Set(0:7)
    @test length(row(partial,1).after.cells)==3
    protected=Dict("scope"=>Dict("phase"=>"command_boundary"),
        "rows"=>[Dict("maintain"=>i!=5,"settled"=>i==7) for i in 1:9])
    broken=issue(;inputs=(;views,frontier=[9],contact_boundary=protected))
    @test !row(broken,1).usable && row(broken,1).after.status==:necessary_loss
    @test row(broken,3).usable
    probe=first(T.lift_experiments(full)).lift_probe
    cmp=[Dict("state"=>i) for i in 1:3]
    direct=[true,false,false]
    actual=T.settle_lift_probe(probe,cmp,["compatible","compatible","counterexample"],direct;
        successor=(;views[4].frame,views[4].shape,views[4].actions))
    @test actual["resolved"] && isnothing(actual["control_achieved"])
    @test actual["continuation"]["status"]=="solved" && actual["continuation"]["first"]==[1,-1,-1]
    for v in ("unknown","counterexample")
        stopped=T.settle_lift_probe(probe,cmp,fill(v,3),direct)
        @test !stopped["resolved"] && isnothing(stopped["continuation"])
    end
    haskey(ENV,"TDDE_LIFT_SUCCESSOR") && write(ENV["TDDE_LIFT_SUCCESSOR"],T.JSON.json((;full,actual)))
end

@testset "联合实验在等价根原地派发，非根须把全体送到同一公开输入" begin
    T=TddESCat
    a,b=(1,-1,-1),(4,-1,-1)
    click(x)=(6,x,2)
    keys6=click.(1:3)
    same=[T.ProjectedState(fill(UInt8(i<=4 ? 1 : i),3,4),[1,4,6],Int[]) for i in 1:7]
    labels=Dict(i=>Set([T.semantic_hash(T.observable_successor(s.frame,s.actions))]) for (i,s) in pairs(same))
    allowed=Dict(i=>Set(c for c in keys6 if c!=click(i-1)) for i in 2:4)
    members=Set(2:4)
    commands=Dict(i=>i<=4 ? Set([a;keys6]) : Set{T.ConcreteAction}() for i in 1:7)
    edge(t)=T.ProjectedEdge(t,"r$t",Dict{String,Any}("q"=>t))
    edges=Dict((1,a)=>edge.(5:7))
    for i in members
        edges[i,a]=[edge(i+3)]
    end
    versions=Dict("r$i"=>"v$i" for i in 2:7)
    function instance(prepared)
        catalog=copy(edges)
        enabled=deepcopy(commands)
        if prepared
            enabled[1]=Set([b])
            delete!(catalog,(1,a))
            catalog[1,b]=edge.(2:4)
        end
        census=Dict{Tuple{Int,T.ConcreteAction},NamedTuple}()
        function records(es)
            return (;receipts=[(;e.rule,reads=String[]) for e in es],
                candidates=[(;e.rule,e.expected,mechanism=versions[e.rule]) for e in es],unresolved=String[],refuted=String[])
        end
        for ((s,c),es) in catalog
            census[s,c]=prepared || s==1 ? records(es) : merge(records(edges[1,a]),(;binding=only(es).rule))
        end
        effects=Dict(k=>T.SuccessorScope(Set(e.target for e in es),T.proven,true,
            Set(e.rule for e in (prepared ? es : edges[1,a]))) for (k,es) in catalog)
        model=T.PlanningModel(Set(1:7),enabled,effects,labels,copy(versions))
        roots=prepared ? Set([1]) : members
        p=T.GoalProjection(model,same,catalog,roots,census,Set(5:7),NamedTuple[],0,0)
        path=prepared ? [(;action=b,label=only(labels[2]))] : NamedTuple[]
        view=(;rho=Dict((s,1)=>choices for (s,choices) in allowed),alpha=Dict(i=>1 for i in members),
            reads=String[],labels=Dict(only(labels[i])=>1 for i in 1:7))
        node=(;belief=Set([1]),action=1,branches=Dict())
        wire=merge(T.planning_wire(model,roots,p.goals,nothing),(projected_inputs=T.projection_inputs(p),))
        ctx=(target="goal",cursors=Dict(),proof=()->wire)
        T.lift_abstract_policy(model,view,node,members;lift_context=ctx,prefix=path,
            on_revision=w->T.record_projection_abstraction_gap!(p,Dict(),w))
        return p
    end
    d=(ranked=[(;action=Dict("id"=>k),reason="ordinary") for k in (1,4)],lift_reviews=NamedTuple[])
    goal=T.PublicPreparation("goal",0,[1,4,6],Dict("id"=>1),(kind=:observed_context,context="g"),String[],nothing)
    function offer(p;remaining=2)
        T.abstraction_experiment(p,d,goal;observable_successors=true,conflict_probes=true,remaining)
    end
    root=instance(false)
    direct=offer(root)
    @test !isnothing(direct) && direct.note["phase"]=="intervention"
    @test direct.note["lift_probe"]["version"]==2 && direct.note["command"]==a
    @test [c["reads"] for c in direct.note["comparisons"]]==[["r5"],["r6"],["r7"]]
    @test direct.note["lift_probe"]["after"]["rank"]==0
    @test !haskey(direct.note,"preparation")
    @test only(d.lift_reviews).selected==a && only(only(d.lift_reviews).alternatives).status=="achieved"
    direct_review=first(d.lift_reviews)
    root.model.versions["r5"]="next"
    @test isnothing(offer(root))
    @test only(last(d.lift_reviews).alternatives).status=="changed_source_version"
    root.model.versions["r5"]="v5"
    child=instance(true)
    @test isnothing(offer(child))  # receipt census deliberately absent
    @test isnothing(offer(child;remaining=1))
    endpoint=(;action=a,belief=sort!(collect(members)))
    function reach()
        T.experiment_reachability(child,2;comparison=endpoint)
    end
    @test reach().status=="incomplete"
    child.model.effects[1,b]=T.SuccessorScope(Set([2,3]),T.proven,true,Set(["r2","r3"]))
    @test reach().status!="policy"
    @test isnothing(offer(child))
    haskey(ENV,"TDDE_LIFT_ROOT") && write(ENV["TDDE_LIFT_ROOT"],T.JSON.json((;gap=only(root.gaps),direct_review)))
    decision=(;family_before="paid",lift_comparisons=NamedTuple[])
    levels=Dict(only(labels[i])=>T.projected_roles(s.frame) for (i,s) in pairs(same))
    reading=Dict(i=>i<=4 for i in 1:7)
    test=Dict("attributes"=>[Dict("kind"=>"anchors","role"=>only(keys(T.projected_roles(same[1].frame).roles)))],
        "positive"=>[[[[0,0]]]],"negative"=>[[[]]])
    prior=Dict("separator"=>Dict("kind"=>"joint_partition","tests"=>[test]),"event"=>"src","game"=>"g","level"=>0)
    root.model.versions["src"]=T.semantic_hash(prior)
    learned=(;queries=[reading],reads=["src"],joint=[(;index=1,event="src",key=T.semantic_hash(test))])
    old=T.solve_policy(root.model,root.roots,root.goals)
    T.compare_lift_queries!(decision,root,learned,levels,"goal",old,nothing)
    record=only(decision.lift_comparisons)
    @test record.with_read.indices==[1] && isempty(record.without_read.indices)
    @test record.with_read.first==a==record.without_read.first
    @test record.live.valid && record.with_read.valid && record.without_read.valid
    @test record.with_read.rank==record.without_read.rank==record.live.rank==1
    haskey(ENV,"TDDE_LIFT_PAIRED") && write(ENV["TDDE_LIFT_PAIRED"],T.JSON.json((;record,prior)))
end
