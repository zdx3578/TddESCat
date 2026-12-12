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
