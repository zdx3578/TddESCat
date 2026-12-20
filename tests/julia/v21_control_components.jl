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
    if haskey(ENV,"TDDE_CONTROL_COMPONENTS")
        decision=(;control_components_version=1,question_contracts=[(;question="q",control_use=use)])
        check=(;control_qualifications=[answer],control_components=[report],effect_query_checks=effects,
            action_object_unit=(;stability))
        T.atomic_json(ENV["TDDE_CONTROL_COMPONENTS"],(;before,after,event,check,decision))
    end
end
