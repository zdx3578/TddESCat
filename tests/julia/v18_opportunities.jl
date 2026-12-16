using TddESCat, Test

@testset "同命令的多个用途必须有相容领用者" begin
    # A finite incidence relation between abstract tickets and commands.
    command=Dict("id"=>1)
    goal=(;question="g",action=command,source=:public_goal,goal_continuation=true,
        planning_service=(;linked=true,binding=false))
    history=(;question="h",action=command,source=:relation)
    ordinary=(;question="o",action=command,source=:base)
    function check(offers,required)
        ready=Set(p.question for p in offers)
        groups=Dict(TddESCat.action_key(command)=>offers)
        inputs=(;history=Set(required),branches=Set{String}())
        TddESCat.continuation_opportunities(offers,groups,ready,inputs)
    end
    feasible=check([ordinary,goal],())
    @test feasible.eligible==[2] && isnothing(feasible.conflict)
    clash=check([ordinary,goal,history],["h"])
    @test clash.conflict.selected==[1,2]
    @test clash.eligible==[2]
    @test [w.source for w in clash.conflict.deletion]==[3,2]
    original=check([history,merge(ordinary,(;receipt_goal=true))],["h"])
    @test original.eligible==[2] && original.conflict.status==:covered
    @test isnothing(check([ordinary],()))
end

@testset "已付义务按联合服务能力比较，问题摘要不决定先后" begin
    function branch(q,id;preparing=false,control=false)
        p=(;question=q,action=Dict("id"=>id),source=:relation,control)
        return preparing ? merge(p,(;visual_continuation=(;next=(;prepares=true)))) : p
    end
    function compare(offers;history=String[])
        ready=Set(p.question for p in offers)
        groups=Dict(TddESCat.action_key(p.action)=>[r for r in offers if r.action==p.action] for p in offers)
        inputs=(;history=Set(history),branches=ready,joint_service=true)
        TddESCat.continuation_opportunities(offers,groups,ready,inputs)
    end
    for name in ("00","ff")
        check=branch(name,2)
        prepare=branch("aa",1;preparing=true)
        result=compare([prepare,check])
        @test result.eligible==[2] && result.unserved_by_priority==(0,0,0,1,0,0)
        @test result.conflict.selected==[1,2]
        @test compare([check,prepare];history=["aa"]).eligible==[2]
        @test compare([check,merge(prepare,(;control=true))]).eligible==[1,2]
        @test compare([check,prepare,branch("bb",1)]).eligible==[2,3]
        @test compare([check,branch("bb",2)]).eligible==[1,2]
    end
end
