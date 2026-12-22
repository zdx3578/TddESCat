using TddESCat,Test

@testset "调控只改变下一次可买的实验，独立外验只修订同一研究问题" begin
    T=TddESCat
    monitor=T.OperatorMonitor()
    click=Dict("id"=>6,"x"=>1,"y"=>0)
    obs=(available_actions=[2,6],frames=[zeros(Int,2,3)])
    groups=Dict{String,Union{Nothing,String}}("q$i"=>"q$i" for i in 1:5)
    function training(i)
        ports=(status="forecast",kinds=["a"],emitted=[true],modes=["write"],lengths=[1])
        before="q$(i-1)"
        event="q$i"
        forecast=(;before,command=(6,1,0),signal="writes",version=1,history=(observations=3,changes=1),
            conditioned=nothing,projection=nothing,ports)
        j=T.regulate_operator(monitor,forecast)
        f=T.settle_operator_judgment(j,(;event,status="supported",changed=1),(;event,before,windows=[]),click)
        T.observe_operator!(monitor,f)
        return f
    end
    @test T.regulation_research(monitor,"q0",obs,groups).status==:no_feedback
    training(1)
    @test T.regulation_research(monitor,"q1",obs,groups).status==:no_revision
    feedback=training(2)
    @test feedback.regulation.reason==:revised
    study=T.regulation_research(monitor,"q2",obs,groups)
    @test study.probe.action==click && study.status==:offered
    @test T.regulation_research(monitor,"q1",obs,groups).status==:no_feedback
    @test T.regulation_research(monitor,"q2",obs,Dict()).status==:unknown_group
    pending=(action=click,)
    @test T.regulation_research(monitor,"q2",obs,Dict("q2"=>"q1");confirmation=pending).status==:awaiting_independence
    delayed=deepcopy(monitor)
    later=merge(feedback,(before="q2",event="q3",regulation=nothing,regulation_result=nothing))
    T.observe_operator!(delayed,later)
    resumed=T.regulation_research(delayed,"q3",obs,groups)
    @test resumed.probe.before=="q3" && resumed.probe.source=="q2" && resumed.probe.scope==study.probe.scope
    for i in 4:7
        T.observe_operator!(delayed,merge(later,(before="q$(i-1)",event="q$i")))
    end
    @test T.regulation_research(delayed,"q7",obs,groups).status==:no_revision
    @test T.regulation_research(monitor,"q2",(;obs...,available_actions=[2]),groups).status==:unavailable
    @test T.regulation_research(monitor,"q2",(;obs...,frames=[zeros(Int,1,1)]),groups).status==:unavailable
    @test T.regulation_intervention(study,3,nothing)==study
    @test T.regulation_intervention(study,3,4)==study
    held=T.regulation_intervention(study,3,3)
    @test held==(status=:withheld,previous="q2",probe=nothing)
    @test_throws ErrorException T.regulation_offer(held)
    offer=T.regulation_offer(study)
    function trial(item,service;with=true)
        T.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,service,open_questions=with ? [offer] : (),
            action_comparison=true,action_tradeoffs=true,compatible_service_votes=true,
            coverage_service=true,protect_opportunities=true,experiment_deadline_version=1,remaining_actions=3,
            source_routes=true,science_scope=(;before_ref="q2"),scope_rotation_version=1,spatial_start_version=1)
    end
    cases=NamedTuple[]
    for mode in (:chosen,:companion,:not_dispatched)
        item=(;action=mode==:companion ? click : Dict("id"=>2),reason="ordinary",forecasts=NamedTuple[])
        service=T.ServiceRound()
        first=trial(item,service)
        q=only(p.question for p in first.candidates if hasproperty(p,:regulation_probe))
        push!(service.remaining,mode==:chosen ? q : first.baseline.question)
        service.number=2
        a=trial(item,service)
        baseline=trial(item,service;with=false)
        row=only(a.source_replay.contrasts)
        @test row.source==:regulation && row.replay.choice.action==baseline.choice.action
        @test row.changed_command==(mode==:chosen) && row.changed_question==(mode==:chosen)
        @test (q in a.ranking_ready)==(mode==:chosen)
        @test (q in a.served)==(mode!=:not_dispatched)
        @test a.choice.question==(mode==:chosen ? q : a.baseline.question)
        @test !a.choice.control && isnothing(a.control_use)
        selected=merge(item,(;a.choice.action))
        contracts=T.freeze_question_contracts(a,selected,"q2",(),nothing)
        ar=(;a.candidates,a.round,a.ready,a.served,a.ranking_ready,a.service_index,a.choice,a.source_replay,
            a.history_starts,a.history_continuations,a.branch_continuations,a.spatial_starts,
            a.visual_continuations,a.coverage_start,service_vote_version=1,spatial_start_version=1,
            comparison=a.action_comparison_report,comparison_before="q2",remaining_actions=3,experiment_deadline_version=1,
            revision_service_version=4,coverage_service_version=1,action_comparison_version=3,scope_rotation_version=1)
        event=Dict("before_ref"=>"q2","event_id"=>"q3","action"=>a.choice.action)
        for (changes,group,outcome) in ((1,"q3",:alternative),(0,"q3",:reference),(1,"q2",:dependent),
                                         (nothing,"q3",:unread),(0,nothing,:unread))
            verdict=(event="q3",changed=changes)
            proof=merge(groups,Dict("q3"=>group))
            r=T.read_regulation_test(contracts,verdict,event,proof)
            push!(cases,(;mode,feedback,group,study,contracts,ar,event,verdict,r,previous=collect(service.remaining)))
            if mode==:not_dispatched
                @test isnothing(r)
                continue
            end
            @test r.outcome==outcome && r.event=="q3"
            c=only(c for c in contracts if hasproperty(c,:regulation_probe))
            answered=T.question_result(c,Dict(),(regulation_test=r,);event="q3")
            @test Base.first(answered)==(outcome in (:dependent,:unread) ? :pending : :resolved)
            @test_throws ErrorException T.question_result(c,Dict(),(regulation_test=r,);event="q4")
            @test_throws ErrorException T.read_regulation_test(contracts,verdict,merge(event,Dict("action"=>Dict("id"=>2))),proof)
            copy_monitor=deepcopy(monitor)
            latest=merge(feedback,(before="q2",event="q3",
                changed=isnothing(changes) ? nothing : !iszero(changes)))
            T.observe_operator!(copy_monitor,latest;regulation_test=r)
            next=T.regulation_research(copy_monitor,"q3",obs,proof;confirmation=outcome==:dependent ? pending : nothing)
            @test next.status==(isnothing(changes) ? :no_feedback : isnothing(group) ? :offered :
                outcome==:alternative ? :retained : outcome==:reference ? :suspended : :awaiting_independence)
            if outcome in (:alternative,:reference)
                @test next.previous=="q3"
                T.observe_operator!(copy_monitor,merge(latest,(before="q3",event="q4")))
                @test T.regulation_research(copy_monitor,"q4",obs,groups).status==next.status
            end
        end
    end
    haskey(ENV,"TDDE_REGULATION_CASES") && T.atomic_json(ENV["TDDE_REGULATION_CASES"],cases)
end
