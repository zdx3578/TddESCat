using Test,TddESCat

@testset "一次实发的绑定、端口独立真值、联合真值和进展分开" begin
    T=TddESCat
    before=T.PublicObservation("game","run",[zeros(UInt8,3,3)],"NOT_FINISHED",0,3,Dict("id"=>0),[1,2],false)
    action=Dict("id"=>1)
    after=T.PublicObservation("game","run",[ones(UInt8,3,3)],"NOT_FINISHED",0,3,action,[1,2],false)
    event=Dict("event_id"=>"paid","before_ref"=>"prefix","action"=>action)
    object=(;missing=false,source="source",version="definition",scope="binding",before_ref="prefix",action)
    use=(;question="q",before_ref="prefix",scope="test",definition=(;owner=:public_goal,action),
        ports=[(;kind=:effect,query=q) for q in ("a","b","c")],object_requirement=object)
    reading(q,status)=(;query_ref=q,status,applicability=:applicable,joint_status=:refuted,
        event="paid",observable=true,independent=true)
    effects=[reading("a",:supported),reading("b",:refuted),merge(reading("c",:supported),(;event="other"))]
    inputs=(;effects,endpoints=())
    row=(;question="q",source_outside=true,event="paid",object...,missing=String[],result="supported")
    stability=(;rows=[row])
    result=(;preparation=T.proven,next_action=Dict("id"=>2))
    answer=(;question="q",scope="test",event="paid",result,source_outside=true,group="paid",
        participation=:dispatch,ports=T.control_port_results(use.ports,effects,(),"paid"),
        scope_conflict=false,admitted=nothing,withdrawal=nothing)
    evaluate(u=use,a=answer,s=stability)=T.control_components(u,a,before,after,event,inputs,s)
    report=evaluate()
    @test report.binding==:supported && report.joint==:refuted
    @test [p.status for p in report.ports]==[:supported,:refuted,:unread]
    @test report.progress==:unchanged && report.continuation_status==:pending
    @test evaluate(use,answer,nothing).binding==:unread
    @test_throws ErrorException evaluate(use,answer,(;rows=[merge(row,(;version="wrong"))]))
    @test_throws ErrorException evaluate(use,merge(answer,(;event="other")))
    @test_throws ErrorException evaluate(use,merge(answer,(result=(;indices=[1,1]),)))
    branch=merge(answer,(result=(;indices=[1]),ports=[(;query="a",status=:supported)]))
    @test evaluate(use,branch).joint==:supported
    @test [p.status for p in evaluate(use,branch).ports]==[:supported,:outside_branch,:outside_branch]
    @test evaluate(use,merge(branch,(;ports=[]))).joint==:unread
    @test evaluate(merge(use,(;ports=NamedTuple[])),merge(answer,(;ports=[]))).joint==:not_required
    won=T.PublicObservation("game","run",after.frames,"WIN",3,3,action,Int[],false)
    @test T.control_components(use,answer,before,won,event,inputs,stability).progress==:advanced
    # The single-branch result never carries next_action. Its source is
    # exclusively the frozen use, exactly as for the live goal cursor.
    next=Dict("id"=>2)
    single=(;next_action=next)
    planned(x)=merge(use,(definition=merge(use.definition,(target=(successor=x,),)),))
    confirmed=merge(answer,(;status=:supported,result=(preparation=T.proven,),
        ports=[(;query=q,status=:supported) for q in ("a","b","c")]))
    one=planned(single)
    v2(u,a)=T.control_components(u,a,before,after,event,inputs,stability;version=2)
    receipt=v2(one,confirmed)
    @test receipt.continuation==T.goal_next_action(single,confirmed)==next
    @test receipt.request==(kind=:single,planned=next,available=true)
    @test receipt.continuation_status==:pending
    @test v2(one,merge(confirmed,(status=:refuted,))).continuation_status==:withdrawn
    @test v2(one,merge(confirmed,(status=:unread,))).continuation_status==:suspended
    @test v2(one,merge(confirmed,(participation=:follow,))).continuation_status==:not_selected
    @test v2(use,confirmed).continuation_status==:not_requested
    @test v2(planned((next_action=Dict("id"=>3),)),confirmed).continuation_status==:suspended
    @test evaluate(one,confirmed).continuation_status==:not_requested # historical version
    forks=(branches=[(;indices=[1],successor=single),(;indices=[2,3],successor=(next_action=action,))],)
    observed=merge(confirmed,(result=(;indices=[1],next_action=next),))
    @test v2(planned(forks),observed).continuation==next
    @test_throws ErrorException v2(planned(forks),merge(observed,(result=(;indices=[2],next_action=next),)))
    unclear=merge(confirmed,(status=:unread,result=(;indices=Int[],next_action=nothing),))
    @test isnothing(v2(planned(forks),unclear).continuation)
    @test v2(planned(forks),unclear).continuation_status==:suspended
    if haskey(ENV,"TDDE_CONTROL_SUCCESSOR")
        d=(;control_components_version=2,question_contracts=[(;question="q",control_use=one)])
        c=(;control_qualifications=[confirmed],control_components=[receipt],effect_query_checks=effects,
            action_object_unit=(;stability))
        T.atomic_json(ENV["TDDE_CONTROL_SUCCESSOR"],(;before,after,event,check=c,decision=d))
    end
    if haskey(ENV,"TDDE_CONTROL_COMPONENTS")
        decision=(;control_components_version=1,question_contracts=[(;question="q",control_use=use)])
        check=(;control_qualifications=[answer],control_components=[report],effect_query_checks=effects,
            action_object_unit=(;stability))
        T.atomic_json(ENV["TDDE_CONTROL_COMPONENTS"],(;before,after,event,check,decision))
    end
end

@testset "原目标、前态、完整命令和服务问题共同约束实发" begin
    T=TddESCat
    action=Dict("id"=>6,"x"=>7,"y"=>2)
    ticket=(root_command="c1",previous="settled")
    link=(;event=ticket.previous,ticket.root_command,next_action=action,status=:supported,scope="scope")
    p=(;action,question="q",source=:public_goal,ready=true,control=false,goal_continuation=ticket)
    a=(;choice=p,candidates=[p],ranking_ready=["q"])
    r=(;link,reason="offer_goal_action")
    offer=T.frozen_goal_offer(r,a)
    event=Dict("event_id"=>"paid","before_ref"=>"settled","action"=>action)
    f(o=offer,c=p,e=event)=T.settle_goal_offer(o,link,c,e,:advanced)
    @test f().disposition==:issued && f().progress==:advanced
    switched=f(offer,merge(p,(question="different",source=:base)))
    @test switched.action==action && switched.disposition==:switched && switched.progress==:unread
    waiting=T.frozen_goal_offer(r,merge(a,(ranking_ready=String[],)))
    @test f(waiting,merge(p,(question="other",))).disposition==:suspended
    @test_throws ErrorException f(waiting)
    @test_throws ErrorException f(merge(offer,(;offer=merge(offer.offer,(;action=merge(action,Dict("x"=>5)))))))
    @test_throws ErrorException f(offer,p,merge(event,Dict("event_id"=>"settled")))
    @test_throws ErrorException f(merge(offer,(;reason="goal_permission_withdrawn")))
    @test_throws ErrorException f(offer,p,merge(event,Dict("before_ref"=>"stale")))
    @test_throws ErrorException f(offer,p,merge(event,Dict("action"=>merge(action,Dict("x"=>5)))))
    @test_throws ErrorException T.frozen_goal_offer(r,merge(a,(candidates=[p,p],)))
    @test_throws ErrorException T.frozen_goal_offer(merge(r,(link=merge(link,(root_command="c2",)),)),a)
    revoked=merge(link,(status=:refuted,))
    expired=T.frozen_goal_offer((;link=revoked,reason="refuted"),merge(a,(candidates=NamedTuple[],)))
    @test T.settle_goal_offer(expired,revoked,p,event,:advanced).disposition==:withdrawn
    record=Dict("control_components_version"=>2,"public_goal_recheck"=>r,"task_arbitration"=>a)
    @test T.receipt_dispatch_inputs(record,"hash","settled",nothing,p).decision_record["goal_offer"]==offer
end
