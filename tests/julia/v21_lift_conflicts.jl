using Test,TddESCat
@testset "看见任一结果都能打散三方冲突，不必存在一对互斥预测" begin
    T=TddESCat
    choices=Dict(1=>Set([1,2]),2=>Set([2,3]),3=>Set([1,3]),4=>Set([1,2,3]))
    states=Set(keys(choices))
    enabled=Dict(i=>union(set,[4,5,6,7]) for (i,set) in choices)
    labels=Dict(i=>Set([i]) for i in states)
    scope(targets,closed=true,reads=Set{String}())=T.SuccessorScope(Set(targets),T.proven,closed,reads)
    effects=Dict((s,a)=>scope([4]) for (s,commands) in enabled for a in commands)
    for s in states
        effects[s,4]=scope(choices[s],true,Set(["long1","long2"]))
        effects[s,5]=scope(choices[s])
        effects[s,6]=scope(union(choices[s],[2]))
        effects[s,7]=scope(choices[s],s!=1)
    end
    model=T.PlanningModel(states,enabled,effects,labels,Dict("long1"=>"a","long2"=>"b"))
    problem=T.lift_probe_family(model,choices,1,enabled)
    @test problem.status==:closed && only(problem.cores).core==[1,2,3]
    @test [p.action for p in problem.probes]==[5,4,6,7]
    probe=first(problem.probes)
    @test probe.usable && probe.worst==0 && probe.unread==1
    @test all(b->isempty(b.remaining) && length(b.survivors)==3 && 4 in b.survivors,probe.branches)
    @test problem.probes[3].worst==1 && problem.probes[3].best==0
    @test !last(problem.probes).usable && isnothing(last(problem.probes).worst)
    @test all(b->1 in b.survivors,last(problem.probes).branches)
    limits=deepcopy(enabled)
    delete!(limits[4],5)
    scoped=T.lift_probe_family(model,choices,1,limits)
    @test first(scoped.probes).action==4 && all(p->p.action!=5,scoped.probes)
    limited=T.lift_probe_family(model,choices,1,enabled;limit=1)
    @test limited.status==:work_limit && !any(p->p.usable,limited.probes)
    several=copy(choices)
    several[4]=Set([1,2])
    family=T.lift_probe_family(model,several,1,enabled)
    @test Set(Tuple(r.core) for r in family.cores)==Set([(1,2,3),(2,3,4)])
    @test only(filter(p->p.action==5,family.probes)).worst==1
    several[1]=Set{Int}()
    partial=T.lift_probe_family(model,several,1,enabled)
    @test any(r->r.core==[1],partial.cores) && !any(p->p.usable,partial.probes)
end

@testset "逐一穷举四状态三命令验证全部极小联合冲突及逐删幸存命令" begin
    T=TddESCat
    subsets=[[s for s in 1:4 if !iszero(bits & 1<<(s-1))] for bits in 1:15]
    choices=[Set(a for a in 1:3 if !iszero(bits & 1<<(a-1))) for bits in 0:7]
    function same(sets)
        common(g)=reduce(intersect,(sets[s] for s in g))
        conflict(g)=isempty(common(g))
        core(g)=conflict(g) && (length(g)==1 || all(s->!conflict(setdiff(g,[s])),g))
        answer=T.lift_obstruction_family(Dict(s=>sets[s] for s in 1:4))
        answer.status==:closed && Set(Tuple(row.core) for row in answer.cores)==Set(Tuple(g) for g in subsets if core(g)) &&
            all(row->all(r->Set(r.commands)==common(setdiff(row.core,[r.state])),row.deletion),answer.cores)
    end
    @test all(same,Iterators.product(choices,choices,choices,choices))
end

@testset "三方极小冲突从抽象策略进入可达的实验，按同一回执结算全体" begin
    T=TddESCat
    frame(x)=fill(UInt8(x),3,4)
    step=(4,-1,-1)
    click(x)=(6,x,1)
    allow=[[1,2],[2,3],[1,3]]
    states=[T.ProjectedState(frame(x),[4,6],Int[]) for x in 1:6]
    lift_observation(x)=T.PublicObservation("lifting","g",[frame(x)],"NOT_FINISHED",0,1,Dict("id"=>4),[4,6],false)
    choices=Dict(i=>Set(click.(allow[i])) for i in 1:3)
    enabled=Dict(i=>i>3 ? Set{T.ConcreteAction}() : union(choices[i],[step]) for i in 1:6)
    effects=Dict((s,step)=>T.SuccessorScope(Set(3 .+ allow[s]),T.proven,true,Set(["$s-$t" for t in allow[s]]))
        for s in 1:3)
    versions=Dict("$s-$t"=>"$s-$t" for s in 1:3 for t in allow[s])
    label(i)=T.semantic_hash(T.observable_successor(states[i].frame,states[i].actions))
    labels=Dict(i=>Set([label(i)]) for i in 1:6)
    model=T.PlanningModel(Set(1:6),enabled,effects,labels,versions)
    projection=T.GoalProjection(model,states,Dict(),Set([4,5,6]),NamedTuple[],1,0)
    view=(;rho=Dict((s,1)=>copy(a) for (s,a) in choices),alpha=Dict(s=>1 for s in 1:3),
        reads=String[],labels=Dict(label(s)=>1 for s in 1:6))
    node=(;action=1,belief=Set([1]),branches=Dict())
    function revised(w)
        @test w.actions==Set([step])
        @test w.query.lift_conflict.core==[1,2,3]
        T.record_projection_abstraction_gap!(projection,Dict(),w)
    end
    @test isnothing(T.lift_abstract_policy(model,view,node,Set(1:3);on_revision=revised))
    gap=only(projection.gaps)
    @test gap.reason=="joint_lift_conflict" && isnothing(gap.action)
    decision=(ranked=[(action=Dict("id"=>4),reason="ordinary")],)
    goal=T.PublicPreparation("goal",0,[4,6],Dict("id"=>4),(kind=:observed_context,context="g"),String[],nothing)
    propose(;permit=true,remaining=1)=T.abstraction_experiment(projection,decision,goal;obs=lift_observation(1),
        observable_successors=true,conflict_probes=permit,remaining)
    @test isnothing(propose(;permit=false)) && isnothing(propose(;remaining=0))
    offer=propose()
    @test !isnothing(offer)
    if !isnothing(offer)
        note=T.parse_json(T.JSON.json(offer.note))
        @test note["status"]=="experimental" && note["phase"]=="intervention"
        @test length(note["comparisons"])==3 && note["lift_probe"]["worst"]==0
        @test length(note["event_reads"])==6
        item=merge(offer.item,(chosen=(fragments=[nothing],),))
        tagged=merge(offer,(;item))
        @test isnothing(T.goal_control_use(nothing,tagged,lift_observation(1)))
        function arbitrate(o;baseline=item,service=T.ServiceRound())
            T.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
                conditional=false,object_probes=false,goal_offers=[o],service,qualify_control_uses=true,
                assess_use=_->error("Group probe wrongly required a control prediction"))
        end
        @test_throws ErrorException arbitrate(merge(tagged,(control_use=(;grant=nothing),)))
        wrong=merge(item,(action=Dict("id"=>6,"x"=>1,"y"=>1),))
        @test wrong.action!=item.action
        @test_throws ErrorException arbitrate(merge(tagged,(item=wrong,)))
        @test_throws ErrorException arbitrate(merge(tagged,(note=merge(tagged.note,Dict("status"=>"ready")),)))
        arb=arbitrate(tagged)
        @test arb.goal_offer===tagged && arb.choice.action==item.action
        candidate=only(c for c in arb.candidates if hasproperty(c,:lift_probe))
        @test !candidate.control && candidate.contrast && candidate.question in arb.served
        another=(action=Dict("id"=>6,"x"=>1,"y"=>1),reason="ordinary")
        service=T.ServiceRound(1,Set([candidate.question]),Dict{String,NamedTuple}(),Set{String}())
        selected=arbitrate(tagged;baseline=another,service)
        @test selected.choice.question==candidate.question && selected.choice.action==item.action
        @test selected.baseline.action==another.action && selected.goal_offer===tagged
        @test !selected.choice.control && selected.choice.contrast && selected.choice.lift_probe==candidate.lift_probe
        contracts=T.freeze_question_contracts(arb,item,"current",(),nothing)
        contract=only(c for c in contracts if hasproperty(c,:lift_probe))
        @test contract.lift_probe==candidate.lift_probe
        decision_record=(;policy=offer.note,abstract_query_obligations=[(;goal=note["goal"]["definition"],before_ref="current",gap)],
            task_arbitration=(;arb.choice,arb.candidates,arb.ready,arb.served),question_contracts=contracts)
        function check_status(row,status)
            event=Dict("event_id"=>row["event"],"before_ref"=>"current","sequence"=>12,"completion"=>"confirmed",
                "action"=>item.action)
            public=(;event=row["event"],window=:final,state="NOT_FINISHED",available_actions=[4,6],advanced=false)
            answer=T.settle_service!(T.ServiceRound(),merge(arb,(;contracts)),event;observations=(;abstraction=row,public))
            @test only(r for r in answer.questions if r.question==contract.question).status==status
        end
        results=Dict()
        for i in 4:6
            checked=T.observe_abstraction_trial!(T.ProjectionMemory(),note,offer.item.action,"new$i",
                lift_observation(1),lift_observation(i),Int[])
            @test checked["lift_result"]["resolved"] && checked["status"]=="resolved"
            @test checked["lift_result"]["direct"]==[true,false,false]
            @test checked["lift_result"]["survivors"]==findall(a->i-3 in a,allow)
            @test isempty(checked["lift_result"]["remaining"])
            @test all(c->c["state"]==1,T.direct_refutation_cases(checked))
            @test length(T.direct_refutation_cases(checked))==Int(i==6)
            check_status(checked,:resolved)
            results[string(i)]=checked
        end
        none=T.observe_abstraction_trial!(T.ProjectionMemory(),note,offer.item.action,"new7",lift_observation(1),lift_observation(7),Int[])
        @test none["status"]=="open" && isempty(none["lift_result"]["survivors"])
        @test none["lift_result"]["unexplained"] && none["lift_result"]["remaining"]==[1]
        check_status(none,:pending)
        unknown=T.observe_abstraction_trial!(T.ProjectionMemory(),note,offer.item.action,"new8",lift_observation(2),lift_observation(4),Int[])
        @test unknown["status"]=="open" && unknown["lift_result"]["unread"]
        @test unknown["lift_result"]["remaining"]==[1] && isempty(T.direct_refutation_cases(unknown))
        check_status(unknown,:pending)
        sample=deepcopy(note["comparisons"])
        for (i,row) in pairs(sample)
            row["history"]=[i]
        end
        signs=["compatible","compatible","counterexample"]
        @test isnothing(T.common_abstraction_separator(sample,signs))
        sample[2]["history"]=[1]
        @test T.common_abstraction_separator(sample,signs)["value"]==[1]
        inconsistent=deepcopy(note)
        reverse!(inconsistent["comparisons"])
        @test_throws ErrorException T.observe_abstraction_trial!(T.ProjectionMemory(),inconsistent,
            offer.item.action,"new9",lift_observation(1),lift_observation(4),Int[])
        if haskey(ENV,"TDDE_LIFT_CASE")
            write(ENV["TDDE_LIFT_CASE"],T.JSON.json((;gap,note,results,none,unknown,decision_record)))
        end
    end
end
