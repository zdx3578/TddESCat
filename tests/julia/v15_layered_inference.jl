using Test, TddESCat
const Layered = TddESCat

@testset "Frozen event layers keep common unresolved member mass" begin
    targets=[Dict("kind"=>"response","domain"=>[0,1]),Dict("kind"=>"effect","domain"=>[0,1])]
    known=Dict("status"=>"supported","structural_support"=>[true,true,false,true],
        "log_probabilities"=>[log(0.2),log(0.3),nothing,log(0.5)])
    first=Dict("weight_status"=>"supported","weight"=>0.6,"id"=>"observed","forecast"=>known)
    other=Dict("weight_status"=>"supported","weight"=>0.4,"id"=>"unfinished","forecast"=>Dict("status"=>"unknown"))
    mass=Layered.nested_circuit_mass([first,other],targets,[0,0])
    @test mass.status=="bounds_on_frozen_member_estimates"
    @test collect(mass.layers[2].mass)≈[0.12,0.52]
    @test collect(mass.layers[2].conditional)≈[0.12/0.70,0.52/0.70]
    @test isnothing(mass.layers[2].conditional_surprise)
    closed=[merge(first,Dict("weight"=>1.0))]
    @test Layered.nested_circuit_mass(closed,targets,[1,0]).layers[2].status=="structural_zero"
    layered=Layered.nested_circuit_mass(closed,targets,[0,0])
    @test sum(layer.conditional_surprise for layer in layered.layers)≈-log(0.2)
    underflow=Dict("status"=>"supported","structural_support"=>[true,false,true,false],
        "log_probabilities"=>[0.0,nothing,-1000.0,nothing])
    @test Layered.nested_circuit_mass([merge(only(closed),Dict("forecast"=>underflow))],targets,[1,0]).layers[2].status=="numeric_underflow"
    stats=Layered.frozen_forecast_statistics([1.0],[underflow],[1.0,0.0,0.0,0.0])
    @test stats.infinite && stats.outside==[3]
end

@testset "Crossed response and effect observations refine the same frozen event" begin
    targets=[Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1,2,3]),
        Dict("kind"=>"effect","id"=>"color","domain"=>[0,1])]
    probabilities=[0.1,0.1,0,0.2,0.2,0,0.4,0]
    forecasts=[Dict("weight_status"=>"supported","weight"=>1.0,"id"=>"frozen",
        "forecast"=>Dict("status"=>"supported","structural_support"=>probabilities.>0,
            "log_probabilities"=>[p>0 ? log(p) : nothing for p in probabilities]))]
    layers=Layered.nested_circuit_mass(forecasts,targets,[0,0])
    relations=layers.refinement
    @test relations.event_relation.disjoint==[[0,0],[1,0]]
    @test exp(relations.public_event.known_log_mass)≈0.4
    @test exp(relations.effects_event.known_log_mass)≈0.7
    @test first(relations.joint_given_public.conditional)≈0.1/0.4
    @test first(relations.joint_given_effects.conditional)≈0.1/0.7
    @test relations.exact_given_joint.conditional_surprise≈0.0
    conflict=Layered.nested_circuit_mass(forecasts,targets,[2,1]).refinement
    @test conflict.public_event.status==conflict.effects_event.status=="estimate"
    @test conflict.joint_given_public.status==conflict.joint_given_effects.status=="structural_zero"
end

@testset "Projection separates structural and conditional parameter loss" begin
    a=Dict("probabilities"=>[0.5,0,0.5,0],"projections"=>[Dict("positions"=>[0],
        "status"=>"supported","parameter_information"=>0.05)])
    b=Dict("probabilities"=>[0,0.5,0,0.5],"projections"=>[Dict("positions"=>[0],
        "status"=>"supported","parameter_information"=>0.05)])
    targets=fill(Dict("kind"=>"effect","domain"=>[0,1]),2)
    loss=Layered.output_information_loss([0.5,0.5],[a,b],targets,[1];structure=log(2),parameter=0.1)
    @test loss.structure_retained≈0.0
    @test loss.structure_lost≈log(2)
    @test loss.parameter_lost≈0.05
    @test loss.joint_lost≈log(2)+0.05
end

@testset "Public result classes aggregate the frozen response labels" begin
    t=[Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1,2,3])]
    map=Layered.public_response_quotient(t)
    @test Layered.project_output([0.1,0.2,0.3,0.4],[4],map)≈[0.3,0.7]
    forecasts=[Dict("probabilities"=>p,"projections"=>[Dict("quotient"=>Dict("position"=>0,"classes"=>[0,0,1,1]),
        "status"=>"supported","parameter_information"=>0.05)]) for p in ([0.6,0,0.4,0],[0,0.6,0,0.4])]
    loss=Layered.output_information_loss([0.5,0.5],forecasts,t,map;structure=log(2),parameter=0.14)
    @test loss.structure_retained≈0.0
    @test loss.structure_lost≈log(2)
    @test loss.parameter_lost≈0.09
end

@testset "Independent response disagreements retain the actual falsified models" begin
    event=Dict("event_id"=>"result","before_ref"=>"prefix","action"=>Dict("id"=>1),"command_ref"=>"command")
    design=(;before_ref="prefix",action=event["action"],command="command")
    history=(;design...,digest="history",model_ref="h",point=(;output="2:context"))
    m=(;weight_status="supported",weight=1.0,
        forecast=Dict("status"=>"supported","structural_support"=>[true,true,false,false]))
    circuit=(;design...,digest="circuit",model_ref="c",
        targets=[Dict("id"=>"public-action-response","kind"=>"response","domain"=>[0,1,2,3])],members=[m])
    compare(c,result)=Layered.compare_frozen_response_models(c,history,(actual=[result],),
        (actual=string(result)*":context",),event)
    @test compare(circuit,0).revisions==["history_model"]
    @test compare(circuit,2).revisions==["circuit_structure"]
    @test compare(circuit,3).revisions==["history_model","circuit_structure"]
    unavailable=merge(m,(;weight_status="numeric_unknown",weight=nothing))
    @test isnothing(compare(merge(circuit,(;members=[unavailable])),3))
end
