using TddESCat, Test

@testset "逐来源重建本轮资格、续步、优先、期限与命令" begin
    T=TddESCat
    act(id)=Dict("id"=>id)
    base=(;action=act(1),reason="uncovered")
    circuit=(;action=act(2),intent=:compare_models,information=1.0,
        obligation=(comparison_scope="distribution",question_scope=("contrast",2)))
    comparison=(;action=act(4),stage=:measure,series=(;reads=["a","b"]))
    query=(;action=act(3),intent=:probe_blocked_query,obligation=(;reopened=String[]))
    method=(;action=act(1),intent=:test_joint_role_method)
    control=(;action=act(2),intent=:recover_confirmed_progress)
    history=(;action=act(4),intent=:test_history_response,
        obligation=(;history=(;ticket="history",continuation=false,window=2,answer="unknown")))
    function run(service;except=nothing,enable=true,use_history=true)
        relations=NamedTuple[control]
        use_history && push!(relations,history)
        except==:query || push!(relations,query)
        except==:joint_method || push!(relations,method)
        T.task_arbitration(base,nothing,nothing,relations,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service,
            circuit=except==:circuit ? nothing : circuit,comparison=except==:comparison ? nothing : comparison,
            action_comparison=true,action_tradeoffs=true,compatible_service_votes=true,
            coverage_service=true,protect_opportunities=true,remaining_actions=3,experiment_deadline_version=1,
            source_routes=enable,science_scope=(;before_ref="prefix"),scope_rotation_version=1,spatial_start_version=1)
    end
    blank=T.ServiceRound()
    first_offer=run(blank)
    @test length(first_offer.source_replay.contrasts)==4
    @test isempty(blank.receipts) && isempty(blank.remaining)
    captures=NamedTuple[]
    for name in (:query,:joint_method,:comparison,:circuit,nothing), use_history in (false,true)
        s=T.ServiceRound()
        if !isnothing(name)
            s.number=4
            push!(s.remaining,only(p.question for p in first_offer.candidates if T.proposal_source(p)===name))
        end
        prior=deepcopy(s)
        a=run(s;use_history)
        legacy=run(s;use_history,enable=false)
        @test a.choice==legacy.choice && a.ready==legacy.ready && a.served==legacy.served
        @test a.round==legacy.round && isnothing(legacy.source_replay)
        for row in a.source_replay.contrasts
            # Ground truth is a separate invocation starting at the four
            # suppliers, with no proposal from this source generated.
            removed=run(s;use_history,except=row.source,enable=false)
            q=removed.choice
            @test row.replay.choice==(;q.question,q.action)
            @test row.replay.eligible==removed.ranking_ready
            @test row.history==removed.history_starts
            @test row.round==removed.round
            @test row.late.action==getproperty(legacy,Symbol(:without_,row.source)).action
            @test row.replay.choice.action==getproperty(a,Symbol(:without_,row.source)).action
            @test row.changed_candidates==(a.ranking_ready!=removed.ranking_ready)
            if row.source===name
                @test row.round==5 && row.replay.eligible!=a.ranking_ready
                use_history && @test isempty(row.history) && !isempty(a.history_starts)
            end
        end
        @test s.number==prior.number && s.remaining==prior.remaining && s.blocked==prior.blocked && s.pending==prior.pending
        arb=(;a.candidates,a.round,a.ready,a.served,a.ranking_ready,a.service_index,a.choice,a.source_replay,
            a.history_starts,a.history_continuations,a.branch_continuations,a.spatial_starts,
            a.visual_continuations,a.coverage_start,service_vote_version=1,spatial_start_version=1,
            comparison=a.action_comparison_report,comparison_before="prefix",remaining_actions=3,experiment_deadline_version=1,
            revision_service_version=4,coverage_service_version=1,action_comparison_version=3,scope_rotation_version=1)
        push!(captures,(;arb,previous=sort!(collect(s.remaining)),s.number))
    end
    @test any(r.late!=r.replay.choice for c in captures for r in c.arb.source_replay.contrasts)
    haskey(ENV,"TDDE_SOURCE_ROUTES") && T.atomic_json(ENV["TDDE_SOURCE_ROUTES"],captures)
end

@testset "移除全部相位关系提议后重建发令前的服务轮" begin
    T=TddESCat
    act(id)=Dict("id"=>id)
    base=(;action=act(1),reason="uncovered")
    query=(;action=act(3),intent=:probe_blocked_query,obligation=(;reopened=String[]))
    generated=[(;action=act(i),probe=(;command=(i,-1,-1),definitions=["def-$i"])) for i in (1,2)]
    function choose(service;routes=true,enabled=true,other=true,expose=true)
        T.task_arbitration(base,nothing,nothing,other ? [query] : NamedTuple[],nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service,
            effect_offers=expose ? generated : (),source_routes=routes,phase_routes=enabled,
            action_comparison=true,action_tradeoffs=true,compatible_service_votes=true,
            coverage_service=true,protect_opportunities=true,remaining_actions=3,experiment_deadline_version=1,
            science_scope=(;before_ref="prefix"),scope_rotation_version=1,spatial_start_version=1)
    end
    @test_throws ErrorException choose(T.ServiceRound();routes=false)
    seen=NamedTuple[]
    for other in (true,false), old in (nothing,1,2)
        s=T.ServiceRound()
        if !isnothing(old)
            s.number=7
            initial=choose(s;other)
            push!(s.remaining,only(p.question for p in initial.candidates if hasproperty(p,:effect_probe) &&
                p.action["id"]==old))
        end
        prior=deepcopy(s)
        a=choose(s;other)
        legacy=choose(s;other,enabled=false)
        masked=choose(s;other,expose=false)
        contrast=only(r for r in a.source_replay.contrasts if r.source===:phase_relation)
        @test legacy.choice==a.choice && a.candidates==legacy.candidates && a.served==legacy.served
        @test length(a.source_replay.contrasts)==1+Int(other)
        @test isnothing(legacy.source_replay)==!other
        @test all(p->!p.control,[a.candidates[i] for i in contrast.removed]) && length(contrast.removed)==2
        @test contrast.replay.choice==(;masked.choice.question,masked.choice.action)
        @test contrast.replay.eligible==masked.ranking_ready && contrast.round==masked.round
        @test contrast.restored==(;a.choice.question,a.choice.action)
        @test contrast.direct_only.choice.question in contrast.direct_only.eligible
        @test contrast.changed_command==(a.choice.action!=masked.choice.action)
        @test contrast.changed_question==(a.choice.question!=masked.choice.question)
        @test s.number==prior.number && s.remaining==prior.remaining && isempty(s.receipts)
        if old===2
            @test contrast.changed_command && contrast.round==8
        end
        arb=(;a.candidates,a.round,a.ready,a.served,a.ranking_ready,a.service_index,a.choice,a.source_replay,
            a.history_starts,a.history_continuations,a.branch_continuations,a.spatial_starts,
            a.visual_continuations,a.coverage_start,service_vote_version=1,spatial_start_version=1,
            comparison=a.action_comparison_report,comparison_before="prefix",remaining_actions=3,experiment_deadline_version=1,
            revision_service_version=4,coverage_service_version=1,action_comparison_version=3,scope_rotation_version=1)
        push!(seen,(;arb,previous=sort!(collect(s.remaining)),s.number,legacy=legacy.source_replay))
    end
    haskey(ENV,"TDDE_PHASE_ROUTES") && T.atomic_json(ENV["TDDE_PHASE_ROUTES"],seen)
end
