using Test, TddESCat

const T = TddESCat

@testset "Program goal and successor action domain" begin
    before = (;frames=[zeros(UInt8,4,4)],available_actions=[1],levels_completed=0,game_id="unit")
    frame = zeros(UInt8,4,4)
    frame[2:3,2:3] .= 4
    contract = (;frame,status="witnessed_base",version="scope",training="predecessor",reads=["scope"],
        coverage=(;frame_complete=true,action_complete=true,next_actions=[3],reads=["receipt"]))
    after = T.projected_program_state(contract,before,[1])
    @test after.frames == [frame]
    @test after.history == [1]
    @test after.available_actions == [3]
    @test after.coverage.reads == ["receipt"]

    goal(condition) = T.PublicPreparation("goal",0,before.available_actions,Dict("id"=>3),
        condition,String[],nothing)
    context = goal((kind=:observed_context,context=T.relation_context(after)))
    @test only(T.projected_goal_relations(context,after)) == T.proven
    @test only(T.projected_goal_relations(context,merge(after,(available_actions=[1],)))) == T.disproven
    projection = T.project_goal_model(T.OnlineKnowledge(),after,after.history,context,1,0)
    @test projection.goals == Set([1])
    @test projection.work == 0

    incomplete = merge(contract,(coverage=merge(contract.coverage,(action_complete=false,)),))
    unknown = T.projected_program_state(incomplete,before,[1])
    @test isnothing(unknown.available_actions)
    @test only(T.projected_goal_relations(context,unknown)) == T.unknown_truth
    item = (;action=Dict("id"=>1),projection_contract=incomplete)
    @test isnothing(T.projected_preparation(context,item,Int[]))
    rectangle = goal((kind=:solid_rectangle,box=(1,1,2,2),color=4))
    @test only(T.projected_goal_relations(rectangle,unknown)) == T.proven
    @test !isnothing(T.projected_preparation(rectangle,item,Int[]))
end
