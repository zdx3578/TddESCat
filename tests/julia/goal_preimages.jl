using Test,TddESCat
const GPre=TddESCat

@testset "Whole successors and qualified goal thresholds" begin
    T=GPre
    scope(open;weights=nothing,failed=false)=T.SuccessorScope(Set([1,2]),T.proven,!open,Set(["source"]);weights,failed)
    a=T.effect_preimage(scope(false;weights=Dict(1=>1//4,2=>3//4)),[2];threshold=3//4)
    @test (a.possible,a.guaranteed,a.probability,a.mass)==(T.proven,T.disproven,T.proven,3//4)
    @test T.effect_preimage(scope(true),[1];unread=[2]).guaranteed==T.unknown_truth
    @test T.effect_preimage(scope(true),Int[]).possible==T.unknown_truth
    @test T.effect_preimage(scope(false),[1,2];threshold=0.4).probability==T.unknown_truth
    @test T.effect_preimage(scope(false;failed=true),[1,2]).guaranteed==T.unknown_truth
    @test T.effect_preimage(T.SuccessorScope(Set{Int}(),T.proven,true,Set{String}()),Int[]).guaranteed==T.disproven
    @test_throws ArgumentError T.effect_preimage(scope(false),[1];threshold=1.01)
    @test_throws ArgumentError T.effect_preimage(scope(false),[1];unread=[1])
    wanted=[(interface="x",operand=0,value=1),(interface="y",operand=0,value=2)]
    readings=[merge(first(wanted),(model="left",)),merge(last(wanted),(model="right",))]
    @test T.confirmed_output_membership(wanted,readings)==T.unknown_truth
    @test T.confirmed_output_membership(wanted,[readings;merge(last(wanted),(model="left",))])==T.proven
end

@testset "Retain a sibling mapping after testing a common fine action" begin
    T=GPre
    states=Set(1:4); enabled=Dict(i=>Set([1]) for i in states)
    edges=Dict((i,1)=>T.SuccessorScope(Set([i<=2 ? 3 : i]),T.proven,true,Set(["rule"])) for i in states)
    model=T.PlanningModel(states,enabled,edges,Dict(i=>Set([i<=2 ? 0 : 1]) for i in states),Dict("rule"=>"v","observed"=>"q1"))
    goal=Dict(i=>(i>2) for i in states)
    kept=T.induce_control_abstraction(model,[goal])
    bad=merge(kept,(rho=merge(kept.rho,Dict(first(keys(kept.rho))=>Set([9]))),))
    checked=T.control_parent_paths(model,kept,["refuted"=>bad,"retained"=>kept],[goal])
    @test checked[1].result.truth==T.disproven && checked[1].result.witness.action==9
    @test checked[2].result.truth==T.proven && "rule" in checked[2].result.reads
    another=Dict(i=>(i==4) for i in states)
    solved=T.solve_policy(model,Set([1,2]),Set([3,4]);queries=[another],query_reads=["observed"])
    @test !isnothing(solved.policy) && T.finite_policy_certificate(model,solved.policy,Set([1,2]),Set([3,4]))
    @test hasproperty(solved.abstraction,:selected_parent) && solved.abstraction.selected_parent!="common_refinement"
end

@testset "Original frozen evaluation and concrete refit responsibility" begin
    T=GPre
    forecast(a)=Dict("probabilities"=>[a,1-a],"structural_support"=>[true,true],"log_probabilities"=>log.([a,1-a]))
    members=[Dict("id"=>"a","weight"=>0.8,"forecast"=>forecast(0.8)),Dict("id"=>"b","weight"=>0.2,"forecast"=>forecast(0.2))]
    ticket=Dict{String,Any}("before_ref"=>"input","command"=>"c4","model_ref"=>"generation","weight_version"=>"prior",
        "targets"=>[Dict("domain"=>[0,1])],"members"=>members,"numeric_encoding"=>Dict("values"=>[2,6],"unit"=>"cells"))
    response=(;actual=[0],prediction="frozen",log_probability=log(0.68),mass_status="supported",members=[
        (;id="a",status="scored",log_probability=log(0.8)),(;id="b",status="scored",log_probability=log(0.2))],
        postdictive_update=nothing,bayesian_update=nothing,confidence_comparison=nothing,
        change_comparison=(status="finite_estimate",layers=[(log_bayes_factor=0.2,)],))
    result=T.surprise_catalog(ticket,response)
    @test length(result.entries)==18
    @test result.entries["shannon.old"].value≈-log(0.68)
    @test result.entries["squared_error.old"].value≈(4*0.32)^2
    @test result.entries["absolute_error.mixed"].reason=="no_qualified_change_rate"
    @test result.entries["unsigned_reward_error.old"].status=="inapplicable"
    @test result.entries["minimized_free_energy"].value===nothing
    ticket["change_rate"]=Dict("before_ref"=>"input","model_ref"=>"generation","status"=>"qualified","probability"=>0.5)
    ticket["change_hypothesis"]=Dict("status"=>"declared","members"=>[Dict("id"=>"a","log_weight"=>log(0.2)),
        Dict("id"=>"b","log_weight"=>log(0.8))])
    calculated=T.surprise_catalog(ticket,response)
    if haskey(ENV,"TD_TEST_SURPRISE_EVIDENCE")
        original=merge(ticket,Dict("digest"=>response.prediction))
        old=merge(copy(original),Dict("change_rate"=>nothing))
        T.atomic_json(ENV["TD_TEST_SURPRISE_EVIDENCE"],[(ticket=p,feedback=merge(response,(surprise=r,structure_growth=false)))
            for (p,r) in ((old,result),(original,calculated))])
    end
    @test calculated.entries["shannon.mixed"].value≈log(2)
    @test calculated.entries["state_prediction_error.mixed"].value≈0.5
    @test calculated.entries["bayesian.mixed"].value≈0.5*log(0.5/0.8)+0.5*log(0.5/0.2)
    @test calculated.entries["postdictive.mixed"].value>0
    feedback=Dict("model_ref"=>"generation","qualification"=>"frozen_forecast_on_confirmed_intervention",
        "surprise"=>T.parse_json(T.JSON.json(result)),"prediction"=>"frozen","command"=>"c4","event"=>"response")
    @test T.same_design_refit(feedback,"generation").event=="response"
    @test isnothing(T.same_design_refit(feedback,"new-generation"))
end

@testset "Numeric surprise reads the scoped units and marginal of a joint prediction" begin
    T=GPre
    action=Dict("id"=>6,"x"=>2,"y"=>3)
    targets=[Dict("kind"=>"effect","id"=>channel,"domain"=>domain) for (channel,domain) in
        (("translation-2-3",["[i0;i0;]","[i2;i-1;]"]),("count-role",["i1;","i3;"]),("pigment-2-3",["i2;","i7;"]))]
    declarations=[(;claims=[(;channel=t["id"],before_ref="input",action,window=:final,phase=-1,
        guard="proven",holds=true,query_ref=t["id"]*"-query") for t in targets])]
    ports=T.frozen_numeric_effect_ports(targets,declarations,"input",action)
    @test getproperty.(ports,:kind)==["pixel_displacement","component_count"]
    @test isnothing(T.numeric_effect_value("[i2;i-1;]","component_count"))
    probabilities=[0.1,0,0.4,0,0.1,0,0.4,0]
    forecast=Dict("status"=>"supported","probabilities"=>probabilities)
    ticket=Dict{String,Any}("before_ref"=>"input","command"=>"c4","model_ref"=>"generation","weight_version"=>"prior",
        "targets"=>targets,"members"=>[Dict("id"=>"a","weight"=>1.0,"forecast"=>forecast)],
        "numeric_ports"=>T.parse_json(T.JSON.json(ports)))
    response=(;actual=["[i4;i-1;]","i1;","i9;"],prediction="frozen",log_probability=nothing,
        mass_status="outside_frozen_output_domain",members=[(;id="a",status="outside_frozen_output_domain")],
        postdictive_update=nothing,bayesian_update=nothing,confidence_comparison=nothing,change_comparison=nothing)
    result=T.surprise_catalog(ticket,response).entries
    @test getproperty.(result["absolute_error.old"].value,:value)≈[3.5,1.6]
    @test getproperty.(result["squared_error.old"].value,:value)≈[9.25,2.56]
    @test getproperty.(result["squared_error.old"].value,:unit)==["pixel^2","component^2"]
    @test result["absolute_error.mixed"].status=="unsupported"
    partial=T.surprise_catalog(ticket,merge(response,(;actual=[nothing,"i1;","i9;"]))).entries
    @test only(partial["absolute_error.old"].value).channel=="count-role"
    forecast["status"]="unknown"
    unknown=T.surprise_catalog(ticket,response).entries
    @test unknown["absolute_error.old"].status=="incomplete"
    @test isnothing(unknown["absolute_error.old"].value)
end
