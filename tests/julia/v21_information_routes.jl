using TddESCat, Test

@testset "交叉撤去直接提案、间接排序及历史偏好并重算实付前缀" begin
    T=TddESCat
    act(i)=Dict("id"=>i)
    base=(;action=act(4),reason="uncovered")
    rows=[(;action=act(i),rank=i) for i in (1,2,3)]
    measures=[0.2,0.9,0.1]
    scores=Dict(T.action_key(r.action)=>measures[r.rank] for r in rows)
    @test T.comparable_information(rows,scores)
    for invalid in (Inf,NaN,-1.0)
        @test !T.comparable_information(rows,merge(scores,Dict(T.action_key(act(1))=>invalid)))
    end
    @test !T.comparable_information(rows,Dict(1=>2.0))
    @test !T.comparable_information(rows,Dict(k=>v for (k,v) in scores if v!=0.2))
    @test !T.comparable_information([(;action=act(7),rank=1)],Dict(T.action_key(act(7))=>1.0))
    function design(r)
        return (;action=r.action,unresolved=(),value=measures[r.rank],qualification="model_domain_estimate",unit="nats",
            metric="structure_and_parameter_information",comparison_domain="d",covered_members=("m1","m2"),
            before_ref="now",model_ref="m",schema_digest="s",weight_version="v",question_scope="q")
    end
    ds=Dict(T.action_key(r.action)=>design(r) for r in rows)
    @test T.comparable_information_scores(ds,scores)==scores
    for change in ((;weight_version="old"),(;before_ref="previous"),(;unresolved=("m1",)),(;covered_members=()),
            (;model_ref="other"),(;comparison_domain="another"),(;unit="bits"),(;question_scope="mixed"))
        key=T.action_key(act(3))
        @test isempty(T.comparable_information_scores(merge(ds,Dict(key=>merge(ds[key],change))),scores))
    end
    xs=[(;action=T.click_action((x,5)),rank=x) for x in 0:2]
    @test !T.comparable_information(xs,Dict(T.action_key(first(xs).action)=>1.0,6=>1.0))
    priority(r)=(false,false,0)
    unseen(r)=r.rank==3
    order=T.relation_order_record(rows,priority,unseen,scores,"prefix",true,true,true)
    @test (order.baseline,order.circuit,order.preferred)==(act(1),act(2),act(3))
    none=T.relation_order_record(rows,priority,unseen,Dict(),"prefix",true,true,false)
    @test none.circuit==none.baseline && all(r->isnothing(r.information),none.rows)
    @test T.relation_preference(none,true,true)==act(3)
    @test T.relation_preference(none,true,false)==act(1)
    history_only=T.relation_order_record(rows,priority,unseen,scores,"prefix",false,true,true)
    circuit=[(;action=r.action,intent=:test_circuit_structure,information=measures[r.rank],
        obligation=(comparison_scope="distribution",question_scope=("contrast",r.rank))) for r in rows]
    function run(service,order;direct=true,indirect=true,history=true,compare=false)
        relation=NamedTuple[]
        if !isnothing(order)
            selected=T.relation_preference(order,indirect,history)
            for row in sort(order.rows;by=r->r.action!=selected,alg=Base.Sort.MergeSort)
                initial=(;prefix="prefix",baseline=order.baseline,action=act(4))
                order.delayed && push!(relation,(;row.action,intent=:test_delayed_effect,tests=NamedTuple[],
                    obligation=(;initial...,history=nothing)))
                row.unseen && push!(relation,(;row.action,intent=:test_history_response,tests=NamedTuple[],
                    obligation=(;initial...,history=(;scope="seen",state=2,answer="unknown",
                        changed_action=row.action!=T.relation_preference(order,indirect,false)))))
            end
        end
        return T.task_arbitration(base,nothing,nothing,relation,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service,
            circuit=direct ? circuit : nothing,action_comparison=true,action_tradeoffs=true,
            compatible_service_votes=true,coverage_service=true,protect_opportunities=true,remaining_actions=3,
            experiment_deadline_version=1,source_routes=true,information_routing=compare,
            information_order=compare ? order : nothing,science_scope=(;before_ref="prefix"),scope_rotation_version=1,
            spatial_start_version=1)
    end
    separate=(;source=:relation,reason="test_history_response",subject=(;baseline=act(1),prefix="prefix",
        history=(;scope="history",ticket="independent",answer="unknown")))
    @test !T.information_relation(merge(separate,(;subject=(separate.subject,))))
    @test !T.information_relation(merge(separate,(;subject=((;separate.subject...,action=act(1)),))))
    captures=NamedTuple[]
    @test isnothing(run(T.ServiceRound(),nothing;direct=false,compare=true).circuit_routes)
    for (o,propose) in ((order,true),(history_only,true),(nothing,true),(order,false),(none,false)), resume in (false,true)
        service=T.ServiceRound()
        if resume
            service.number=4
            p=first(filter(r->r.source==(propose ? :circuit : :relation),run(service,o;direct=propose).candidates))
            push!(service.remaining,p.question)
        end
        saved=deepcopy(service)
        a=run(service,o;direct=propose,compare=true)
        route=a.circuit_routes
        @test route.version==1 && length(route.cases)==8
        @test length(route.outcomes)<=length(route.cases)
        @test isnothing(first(route.outcomes).cost)
        for r in route.cases
            trial=route.outcomes[r.id].result
            rebuilt=run(service,o;direct=propose && r.direct,indirect=r.indirect,history=r.history)
            @test trial.trace.eligible==rebuilt.ranking_ready
            @test trial.trace.choice==(;rebuilt.choice.question,rebuilt.choice.action)
            @test trial.round==rebuilt.round && trial.history==rebuilt.history_starts
            @test r.changed_command==(a.choice.action!=rebuilt.choice.action)
            order_after=T.information_variant(a.candidates,T.information_layout(a.candidates,o),
                route.outcomes[r.id].positions,r.direct)
            @test [(p.question,p.action) for p in order_after]==[(p.question,p.action) for p in rebuilt.candidates if p.ready]
        end
        if o===order && propose
            @test length(route.outcomes)==6
            broken=reverse(a.candidates)
            @test_throws ErrorException T.information_layout(broken,o)
        end
        @test saved.remaining==service.remaining && saved.number==service.number && saved.receipts==service.receipts
        arb=(;a.candidates,a.round,a.ready,a.served,a.ranking_ready,a.service_index,a.choice,a.source_replay,
            a.circuit_routes,a.history_starts,a.history_continuations,a.branch_continuations,a.spatial_starts,
            a.visual_continuations,a.coverage_start,service_vote_version=1,spatial_start_version=1,
            comparison=a.action_comparison_report,comparison_before="prefix",remaining_actions=3,experiment_deadline_version=1,
            revision_service_version=4,coverage_service_version=1,action_comparison_version=3,scope_rotation_version=1)
        push!(captures,(;arb,previous=sort!(collect(service.remaining)),service.number))
    end
    @test any(any(c.changed_command for c in r.arb.circuit_routes.cases) for r in captures)
    @test_throws ErrorException T.cognitive_run_protocol(Dict("information_route_version"=>1),false)
    session=Dict("source_route_version"=>1,"information_route_version"=>1,"dispatch_inventory_version"=>1,
        "metered_motion_version"=>1,"motion_experiment_version"=>2)
    @test T.cognitive_run_protocol(session,false).information_route_version==1
    @test_throws ErrorException T.cognitive_run_protocol(session,true)
    destination=isempty(ARGS) ? get(ENV,"TDDE_INFORMATION_ROUTES",nothing) : only(ARGS)
    isnothing(destination) || T.atomic_json(destination,captures)
end
