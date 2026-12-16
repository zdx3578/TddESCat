using Test, TddESCat

@testset "同域联合读数的最坏界与先履行控制责任" begin
    T=TddESCat
    census=["a","b","c","d"]
    function question(k;required=true,graph=false)
        reader=(;reader="r",family=:count,phase=-1,window=:final,required)
        branch=[(members=census[1:k],),(members=census[k+1:end],)]
        result=(;status=:compared,domain=(;census),readers=[reader],branches=branch,
            unread_models=required ? String[] : census,conditional=4-k,guaranteed=required ? 4-k : 0)
        return graph ? merge(result,(;branches=NamedTuple[],survivor_graph=(;terminals=[collect(1:k),collect(k+1:4)]))) : result
    end
    partial,even,hidden=question(3),question(2),question(2;required=false)
    @test T.joint_read_bound(even)==T.joint_read_bound(question(2;graph=true))
    @test T.joint_read_bound(even).bits_log2==[4,2]
    @test T.joint_read_bound(partial).worst_pairs_upper==3
    @test T.joint_read_bound(hidden).worst_pairs_upper==6
    @test T.joint_read_bound(hidden).guaranteed==0
    @test T.joint_read_bound(hidden).readable==2
    @test isnothing(T.joint_read_bound(nothing))
    @test T.joint_read_bound((status=:branch_limit,))==(status=:branch_limit,)
    @test_throws ErrorException T.joint_read_bound(merge(hidden,(guaranteed=2,)))
    @test_throws ErrorException T.joint_read_bound(merge(hidden,(unread_models=String[],)))
    @test_throws ErrorException T.joint_read_bound(merge(even,(branches=NamedTuple[],)))
    @test_throws ErrorException T.joint_read_bound(merge(even,(domain=(census=["a","a","b","c"],),)))
    rows=[(;science,goal=nothing) for science in (partial,even,hidden,even)]
    rate(rs)=T.comparable_action_scores(rs;tradeoffs=true,compact=true,finite_route=true)
    @test rate(rows).values==[-3//4,-1//2,-1,-1//2]
    @test rate(rows).unit==:worst_remaining_fraction
    @test rate([rows[3],rows[3]]).unit==:conditional_exclusions
    @test isnothing(rate([rows[2],(;goal=nothing,science=(status=:branch_limit,))]))
    joint=[merge(row,(goal=(domain="same",guaranteed=i),)) for (i,row) in pairs(rows)]
    @test rate(joint).values==[-1,-2,-3,-4]
    @test isnothing(rate([joint[1],rows[2]]))
    base=(action=Dict("id"=>2),reason="base")
    arb=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,action_comparison=true,finite_route=true)
    @test arb.action_comparison_report.finite_route.bounds==[nothing]
    @test arb.action_comparison_report.finite_route.tied==[(2,-1,-1)]
end
