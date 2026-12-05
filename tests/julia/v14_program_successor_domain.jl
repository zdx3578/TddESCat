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

@testset "A retained goal checks a qualified effect before reaching its later step" begin
    first_action,second_action=(1,-1,-1),(2,-1,-1)
    empty_branches=Dict{String,T.PolicyNode{Int,T.ConcreteAction,String}}()
    goal=T.PolicyNode(Set([3]),nothing,empty_branches,Dict{String,String}())
    later=T.PolicyNode(Set([2]),second_action,Dict("goal"=>goal),Dict{String,String}())
    now=T.PolicyNode(Set([1]),first_action,Dict("later"=>later),Dict{String,String}())
    confirmation=(event="held-out",query="held-query",sequence=2,group="held-out")
    dep=(definition="output",scope="later-binding")
    proof=(definition="forecast",qualification="qualified-use",output_reads=[dep],control_validation=confirmation)
    edges=Dict((1,first_action)=>T.ProjectedEdge(2,"first",Dict{String,Any}()),
               (2,second_action)=>T.ProjectedEdge(3,"second",Dict{String,Any}(),NamedTuple[proof]))
    empty_effects=Dict{Tuple{Int,T.ConcreteAction},T.SuccessorScope{Int}}()
    model=T.PlanningModel(Set(1:3),Dict(1=>Set([first_action]),2=>Set([second_action])),empty_effects,
        Dict(1=>Set(["start"]),2=>Set(["later"]),3=>Set(["goal"])),Dict{String,String}())
    projection=T.GoalProjection(model,T.ProjectedState[],edges,Set([3]),NamedTuple[],0,0)
    cursor=T.GoalCursor(projection,now,"c000000003",1,T.DependencyIndex(),String[])
    feedback=Dict{Tuple{String,String},NamedTuple}(
        (proof.definition,proof.qualification)=>(status=:supported,event=confirmation.event,control_validation=confirmation),
        (dep.definition,"another-binding")=>(status=:refuted,event="unrelated",sequence=3,query="different"))
    @test isnothing(T.projected_qualification_change(cursor,feedback,nothing))
    feedback[(dep.definition,dep.scope)]=(status=:refuted,event="later-refutation",sequence=4,query="later-query")
    result=T.projected_qualification_change(cursor,feedback,nothing)
    @test result.state==2 && result.action==second_action
    @test only(result.refutations)==(;dep...,event="later-refutation",query="later-query")
    save=T.parse_json(T.JSON.json(T.pack_cognition(edges[(1,first_action)])))
    record=only(r for r in save["nodes"] if r[1]=="struct")
    pop!(record[3])
    @test isempty(T.unpack_cognition(save).control_proofs)
end
