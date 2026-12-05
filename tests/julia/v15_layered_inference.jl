using Test, TddESCat
const Layered = TddESCat

@testset "Serialized event mass distinguishes structural zeros and unread outputs" begin
    T=Layered
    targets=[Dict("kind"=>"response","domain"=>[0,1]),Dict("kind"=>"effect","domain"=>[0,1])]
    function member(id,weight,probabilities;forecast_status="supported")
        support=map(!isnothing,probabilities)
        forecast=Dict("status"=>forecast_status,"structural_support"=>support,"log_probabilities"=>probabilities)
        return Dict("id"=>id,"weight"=>weight,"log_weight"=>log(weight),"weight_status"=>"supported","forecast"=>forecast)
    end
    closed=[member("a",1.0,[log(0.5),nothing,nothing,log(0.5)])]
    lost=T.nested_circuit_mass(closed,targets,[1,0])
    @test lost.layers[2].conditional==(0.0,0.0) && lost.layers[2].conditional_surprise=="positive_infinity"
    @test lost.layers[2].parent_log_mass≈log(0.5)
    legacy=T.nested_circuit_mass(closed,targets,[1,0];extended=false)
    @test isnothing(legacy.layers[2].conditional_surprise)
    empty=[member("a",1.0,[0.0,nothing,nothing,nothing])]
    no_parent=T.nested_circuit_mass(empty,targets,[1,0]).layers[2]
    @test no_parent.status=="zero_parent" && isnothing(no_parent.conditional) && isnothing(no_parent.conditional_surprise)
    tail=[member("a",1.0,[0.0,nothing,-1001.0,-1000.0+log1p(-exp(-1.0))])]
    measured=T.nested_circuit_mass(tail,targets,[1,0])
    @test measured.layers[2].status=="numeric_underflow" && measured.layers[2].known_log_mass==-1001.0
    @test measured.layers[2].parent_log_mass≈-1000.0 && measured.layers[2].conditional_surprise≈1.0
    bounded=[member("a",0.5,[0.0,nothing,nothing,nothing]),member("b",0.5,[];forecast_status="unknown")]
    bounds=T.nested_circuit_mass(bounded,targets,[1,0]).layers[2]
    @test bounds.status=="bounded_member_mass" && bounds.conditional==(0.0,1.0) && isnothing(bounds.conditional_surprise)
    @test isnothing(T.nested_circuit_mass(closed,targets,[nothing,nothing]))
    @test T.nested_circuit_mass(closed,targets,[1,2]).status=="outside_frozen_output_domain"
    @test_throws ArgumentError T.frozen_event_layer(log(0.5),log(0.75),-Inf;exact=true)
    @test_throws ArgumentError T.frozen_event_layer(-Inf,-1000.0,-Inf;exact=true)
    @test_throws ArgumentError T.nested_circuit_mass(closed,targets,[1])
    if haskey(ENV,"TD_TEST_EXTENDED_EVENT_MASS")
        material=[(;prediction=(;targets,members),actual,mass=T.nested_circuit_mass(members,targets,actual))
            for (members,actual) in ((closed,[1,0]),(empty,[1,0]),(tail,[1,0]),(bounded,[1,0]),
                (closed,[nothing,nothing]),(closed,[1,2]))]
        T.atomic_json(ENV["TD_TEST_EXTENDED_EVENT_MASS"],material)
    end
end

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
    unresolved=Layered.output_information_loss([0.5,0.5],[a,b],targets,[1];structure=log(2),parameter=nothing)
    @test unresolved.structure_lost≈log(2)
    @test all(isnothing,(unresolved.parameter_retained,unresolved.parameter_lost,unresolved.joint_lost))
    rounded=Dict("probabilities"=>[0.25,0.75+eps(),0,0])
    certain=Layered.output_information_loss([1.0],[rounded],targets,[1];structure=0.0,parameter=nothing)
    @test certain.structure_lost==certain.structure_retained==0.0
    bad=Dict("probabilities"=>[0.25,0.85,0,0])
    @test_throws ArgumentError Layered.output_information_loss([1.0],[bad],targets,[1];structure=0.0,parameter=nothing)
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

@testset "Typed effect declarations define output events in the original decision" begin
    T=Layered
    targets=[Dict("kind"=>"effect","id"=>"color","domain"=>["i0;","i1;"]),
        Dict("kind"=>"effect","id"=>"moves","domain"=>["i0;","i1;"])]
    action=Dict("id"=>6,"x"=>2,"y"=>3)
    claim=(;guard="proven",holds=true,before_ref="frozen",action,window=:final,phase=-1,
        definition_version="v",query_ref="colored",channel="color",value=1)
    moved=merge(claim,(;query_ref="moved",channel="moves"))
    ignored=[merge(claim,(;query_ref="elsewhere",before_ref="other")),
        merge(claim,(;query_ref="elsewhen",phase=0)),
        merge(claim,(;query_ref="other-click",action=Dict("id"=>6,"x"=>2,"y"=>4))),
        merge(claim,(;query_ref="untested",guard="unknown")),
        merge(claim,(;query_ref="outside",value=2))]
    views=T.effect_query_output_views(targets,[(;claims=[claim,moved,ignored...])],"frozen",action)
    @test getproperty.(views,:queries)==[["colored"],["moved"],["colored","moved"]]
    conjunction=last(views).mapping
    @test T.output_partition_classes([2,2],conjunction)==[0,0,0,1]
    @test T.project_output([0.2,0.3,0.4,0.1],[2,2],conjunction)≈[0.9,0.1]
    other=merge(claim,(;query_ref="alternative",value=0))
    conflicting=T.effect_query_output_views(targets,[(;claims=[claim,moved,other])],"frozen",action)
    @test length(conflicting)==3 && all(v->length(v.mapping.matches)==1,conflicting)
    probabilities=[0.2,0.3,0.4,0.1]
    member=Dict("id"=>"fitted","weight"=>1.0,"weight_status"=>"supported",
        "forecast"=>Dict("status"=>"supported","structural_support"=>trues(4),"log_probabilities"=>log.(probabilities)))
    partial=T.nested_circuit_mass([member],targets,["i0;",nothing];partitions=[conjunction])
    @test only(partial.mapped.views).value==0
    unread=T.nested_circuit_mass([member],targets,["i1;",nothing];partitions=[conjunction])
    @test isnothing(only(unread.mapped.views).value)
    unbound=T.nested_circuit_mass([member],targets,["i0;","i1;"];partitions=[conjunction],unread=(1,))
    @test only(unbound.mapped.views)==(mapping=conjunction,value=nothing,status="unread")
end

@testset "Actual member updates preserve the frozen predictive comparison" begin
    targets = [Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1,2,3])]
    function member(id,probabilities;logs=[p>0 ? log(p) : nothing for p in probabilities])
        return Dict("id"=>id,"weight"=>0.5,"log_weight"=>-log(2),
            "forecast"=>Dict("structural_support"=>probabilities.>0,"log_probabilities"=>logs))
    end
    a = member("a",[0.6,0.1,0.3,0])
    b = member("b",[0.2,0.3,0.5,0])
    score(p) = (;status="scored",log_probability=log(p))
    competed = Layered.circuit_postdictive_update([(a,score(0.6)),(b,score(0.2))],targets,log(0.4))
    @test exp.(getproperty.(competed.members,:log_weight)) ≈ [0.75,0.25]
    @test competed.structure.kl ≈ 0.5log(0.5/0.75)+0.5log(0.5/0.25)
    @test competed.prediction.kl ≈ sum(x*log(x/y) for (x,y) in zip([0.4,0.2,0.4],[0.5,0.15,0.35]))
    @test competed.prediction.kl ≈ competed.projection.outcome.kl+competed.projection.conditional.kl

    alternatives = [(a,score(0.6)),(member("other",[0,1,0,0]),(;status="structural_conflict"))]
    within = Layered.circuit_postdictive_update(alternatives,targets,log(0.3))
    @test within.structure.outside==[2] && isnothing(within.structure.kl)
    @test within.prediction.status=="finite_estimate"
    beyond = [(a,score(0.6)),(member("other",[0,0,0,1]),(;status="structural_conflict"))]
    compared = Layered.circuit_postdictive_update(beyond,targets,log(0.3))
    @test compared.prediction.outside==[4]
    @test compared.projection.conditional.status=="support_excluded"
    opposite = [(member("a",[1,0,0,0]),score(1.0)),last(beyond)]
    @test Layered.circuit_postdictive_update(opposite,targets,log(0.5)).projection.conditional.status=="zero_updated_condition"
    @test isnothing(Layered.circuit_postdictive_update(opposite,targets,nothing))
    missing = [(member("a",[0.6,0.1,0.3,0];logs=[log(0.6),nothing,log(0.3),nothing]),score(0.6)),last(beyond)]
    @test isnothing(Layered.circuit_postdictive_update(missing,targets,log(0.3)))
end

@testset "Receipt parameter divergence retains member qualification" begin
    expected=-1.0
    update=Dict("expected_log_probability"=>expected,"kl"=>0.3,"draws"=>64,"mcse_nats"=>0.02,"diagnostic_status"=>"qualified")
    forecast=Dict("conditional_parameter_updates"=>[nothing,update])
    parameter=Layered.observed_parameter_update(forecast,nothing,[2],-0.7,"posterior")
    @test parameter.kl≈0.3 && parameter.posterior=="posterior" && parameter.draws==64
    @test isnothing(Layered.observed_parameter_update(forecast,nothing,[1,2],-0.7,"posterior"))
    @test_throws ErrorException Layered.observed_parameter_update(forecast,nothing,[2],-0.9,"posterior")
    active=[(Dict("weight"=>0.5),(;parameter_update=parameter)),
        (Dict("weight"=>0.5),(;parameter_update=merge(parameter,(kl=0.1,))))]
    @test Layered.circuit_bayesian_update(active,(structure=(kl=0.2,),)).kl≈0.4
    empirical=[(Dict("weight"=>1.0),(parameter_update=merge(parameter,(diagnostic_status="unqualified",)),))]
    @test Layered.circuit_bayesian_update(empirical,(structure=(kl=0.2,),)).status=="finite_draw_comparison"
    @test isnothing(Layered.circuit_bayesian_update([(Dict("weight"=>1.0),(parameter_update=nothing,))],(structure=(kl=0.2,),)))
    @test Layered.circuit_bayesian_update(active,(structure=(kl=nothing,),)).status=="support_excluded"
end

@testset "Receipt conditioning changes predictive KL with the same structure" begin
    targets = [Dict("id"=>"public-action-response","kind"=>"response","domain"=>[0,1,2,3])]
    forecast = Dict("log_probabilities"=>[log(0.5),log(0.5),nothing,nothing],
        "structural_support"=>[true,true,false,false])
    member = Dict("id"=>"unchanged-structure","log_weight"=>0.0,"weight"=>1.0,"forecast"=>forecast)
    result = Dict("status"=>"supported","log_probabilities"=>[log(0.68),log(0.32),nothing,nothing])
    direct = Dict("receipt_prediction"=>result)
    observed = (;status="scored",log_probability=log(0.5),direct)
    partitions = Layered.declared_output_partitions(targets,nothing,nothing)
    active = [(member,observed)]
    structural = Layered.circuit_postdictive_update(active,targets,log(0.5);partitions)
    @test structural.prediction.kl == 0
    full = Layered.circuit_parameter_predictive_update(active,targets,structural,partitions)
    @test full.scope == "structure_and_parameters_on_original_input"
    @test full.prediction.kl ≈ 0.5log(0.5/0.68) + 0.5log(0.5/0.32)
    @test full.projection.outcome.kl == 0
    @test full.projection.conditional.kl ≈ full.prediction.kl
    lineage=[Dict("event"=>"split","quotient"=>Dict("classes"=>[0,1,2,2],"position"=>0))]
    with_lineage=Layered.circuit_parameter_predictive_update(active,targets,structural,partitions;
        public_lineage=lineage)
    @test only(with_lineage.public_refinement_kl).conditional.kl ≈ full.prediction.kl
    @test only(with_lineage.public_refinement_kl).parent_event === nothing
    unknown = [(member,merge(observed,(;direct=nothing)))]
    debt = Layered.circuit_parameter_predictive_update(unknown,targets,structural,partitions)
    @test debt.status == "unresolved_parameter_prediction"
    @test debt.unavailable == [member["id"]]
end

@testset "The same predictive update is decomposed on learned and crossing output views" begin
    targets = [Dict("id"=>"public-action-response","kind"=>"response","domain"=>[0,1,2,3]),
               Dict("id"=>"typed-output","kind"=>"effect","domain"=>["absent","present"])]
    public_view = (;quotient=(;position=0, classes=[0,1,2,2]))
    views = Layered.declared_output_partitions(targets,public_view,(;positions=[1,2]))
    @test length(views) == 7
    joint = (;parts=[(;position=0, classes=[0,0,1,1]), (;positions=[2])])
    @test joint in views
    @test Layered.output_partition_classes([4,2],joint) == [0,1,0,1,2,3,2,3]
    arbitrary = (;classes=[0,1,1,0,1,0,0,1])
    @test Layered.output_partition_classes([4,2],arbitrary) == arbitrary.classes
    @test_throws ArgumentError Layered.output_partition_classes([4,2],(;position=0,classes=[0,0,2,2]))
    @test_throws ArgumentError Layered.output_partition_classes([4,2],(;positions=[2,1]))

    a = [0.30,0.10,0.05,0.05,0.10,0.10,0.10,0.20]
    b = [0.05,0.05,0.10,0.20,0.10,0.20,0.20,0.10]
    member(id,p) = Dict("id"=>id,"weight"=>0.5,"log_weight"=>-log(2),
        "forecast"=>Dict("structural_support"=>trues(8),"log_probabilities"=>log.(p)))
    score(p) = (;status="scored",log_probability=log(p[1]))
    report = Layered.circuit_postdictive_update([(member("a",a),score(a)),(member("b",b),score(b))],
        targets,log((a[1]+b[1])/2);partitions=[views;arbitrary])
    before, after = (a.+b)./2, (6 .* a .+ b)./7
    @test report.prediction.kl ≈ sum(before .* log.(before ./ after))
    comparable = only(r for r in report.projections if r.mapping == joint)
    fibres = [[1,3],[2,4],[5,7],[6,8]]
    within = sum(sum(before[g] .* log.((before[g]./sum(before[g])) ./ (after[g]./sum(after[g])))) for g in fibres)
    @test within > 0
    @test comparable.conditional.kl ≈ within
    @test all(isapprox(report.prediction.kl,r.outcome.kl+r.conditional.kl;atol=1e-10) for r in report.projections)
    @test only(r for r in report.projections if r.mapping == (;positions=[1,2])).conditional.kl ≈ 0.0 atol=1e-12

    stages=[Dict("event"=>e,"quotient"=>Dict("classes"=>c,"position"=>0)) for
        (e,c) in (("first",[0,1,2,2]),("second",[0,1,2,3]))]
    dropped=[log(0.25),log(0.25),nothing,nothing,log(0.25),log(0.25),nothing,nothing]
    extended=Layered.circuit_predictive_change(fill(log(0.125),8),dropped,targets,views;public_lineage=stages)
    @test [d.conditional.status for d in extended.public_refinement_kl]==["support_excluded","zero_updated_condition"]
    @test all(d->d.conditional.kl===nothing,extended.public_refinement_kl)
end

@testset "Refits compare only aligned input values and output semantics" begin
    action=Dict("id"=>"action","kind"=>"action","phase"=>"before","domain"=>[1,2])
    read=Dict("id"=>"public-action-response","kind"=>"response","phase"=>"receipt","domain"=>[0,1,2,3])
    effect=Dict("id"=>"effect","kind"=>"effect","phase"=>"receipt","domain"=>["old","new"])
    before=Dict("schema"=>[action,read,effect],"posterior_contract"=>Dict("before"=>[0]))
    ticket=Dict("conditions"=>[0],"random"=>[0],"targets"=>[read,effect],
        "output_partitions"=>[(;position=0,classes=[0,0,1,1]),(;positions=[2])])
    wider=merge(effect,Dict("domain"=>["old","new","another"]))
    after=Dict("schema"=>[merge(action,Dict("domain"=>[2,1])),wider,
                         merge(read,Dict("domain"=>[2,3,0,1]))])
    aligned=Layered.align_circuit_fit_design(ticket,before,after)
    @test aligned.evidence==[1,nothing,nothing] && aligned.random==[0]
    @test aligned.positions==[1] && aligned.columns==[3] && aligned.domain_order==[[3,4,1,2]]
    classes=Layered.output_partition_classes([4,2],(;positions=aligned.positions))
    @test Layered.fit_comparison_partitions(ticket,aligned.positions,classes)==[(;classes=[0,0,1,1])]
    missing=Dict("schema"=>[merge(action,Dict("domain"=>[2])),read])
    @test Layered.align_circuit_fit_design(ticket,before,missing).status=="original_condition_unaligned"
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

@testset "A rejected learned view localizes a circuit repair to its actual ports" begin
    targets=[Dict("kind"=>"effect","id"=>"other","domain"=>["l","r"]),
        Dict("kind"=>"effect","id"=>"relevant","domain"=>["a","b"]),
        Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1,2,3])]
    support=[mod(div(i,4),2)==mod(i,4) for i in 0:15]
    forecast=Dict("status"=>"supported","structural_support"=>support,
        "log_probabilities"=>[yes ? log(0.25) : nothing for yes in support])
    members=[Dict("id"=>"a","weight_status"=>"supported","weight"=>1.0,"forecast"=>forecast)]
    partitions=Layered.declared_output_partitions(targets,nothing,(;positions=[2,3]))
    mass=Layered.nested_circuit_mass(members,targets,["l","b",0];partitions)
    @test Layered.response_conflict_projection(targets,mass).positions==[3,1,2]
    rejected=Layered.response_conflict_projection(targets,merge(mass,(mapped_conflict_contract=1,)))
    @test rejected.positions==[2,3]
    @test rejected.rejected.layer=="mapped_output" && rejected.rejected.allowed_values==[["b"],[0]]
    cells=[(;index=i,values=[findfirst(isequal(v),targets[i]["domain"])-1 for v in values])
        for (i,values) in zip(rejected.positions,rejected.rejected.allowed_values)]
    structure=Layered.response_conflict_structure(targets,(;cells))
    relevant=last(structure.children).children
    @test first(relevant).kind=="category" && getproperty.(relevant[2:end],:value)==[1,0]
    compatible=Layered.nested_circuit_mass(members,targets,["l","b",1];partitions)
    @test isnothing(Layered.response_conflict_projection(targets,merge(compatible,(mapped_conflict_contract=1,))).rejected)
end

@testset "A rejected intersection keeps the exact jointly allowed tuples" begin
    T=Layered
    targets=[Dict("kind"=>"effect","id"=>"a","domain"=>["i0;","i1;","i2;"]),
        Dict("kind"=>"effect","id"=>"b","domain"=>["i0;","i1;"]),
        Dict("kind"=>"effect","id"=>"unrelated","domain"=>["i0;","i1;"]),
        Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1,2,3])]
    partitions=T.declared_output_partitions(targets,nothing,nothing;query_views=[(;mapping=(;matches=[
        (;position=1,value=1),(;position=2,value=1)])),(;mapping=(;matches=[(;position=1,value=2)])),
        (;mapping=(;matches=[(;position=2,value=1)]))])
    support=[(div(i,16),mod(div(i,8),2)) in ((1,1),(2,0)) && mod(i,4)==0 for i in 0:47]
    forecast=Dict("status"=>"supported","structural_support"=>support,
        "log_probabilities"=>[yes ? log(0.25) : nothing for yes in support])
    members=[Dict("id"=>"a","weight_status"=>"supported","weight"=>1.0,"forecast"=>forecast)]
    mass(actual)=T.nested_circuit_mass(members,targets,actual;partitions)
    observed=mass(["i1;","i0;","i0;",0])
    old=T.response_conflict_projection(targets,merge(observed,(mapped_conflict_contract=1,)))
    @test old.rejected.layer=="mapped_output" && old.rejected.allowed_values==[["i0;","i1;"],["i0;"]]
    current=T.response_conflict_projection(targets,merge(observed,(mapped_conflict_contract=2,)))
    @test current.positions==[1,2]
    @test current.rejected.layer=="mapped_output_relation"
    @test current.rejected.allowed_tuples==[["i0;","i0;"],["i0;","i1;"],["i1;","i0;"]]
    @test length(current.rejected.projections)==2
    compatible=mass([nothing,"i0;","i0;",0])
    @test isnothing(T.response_conflict_projection(targets,merge(compatible,(mapped_conflict_contract=2,))).rejected)
    no_weight=merge(only(members),Dict("weight"=>nothing))
    bounded=T.nested_circuit_mass([no_weight],targets,["i1;","i0;","i0;",0];partitions)
    @test isnothing(T.response_conflict_projection(targets,merge(bounded,(mapped_conflict_contract=2,))).rejected)
end

@testset "Every view in a higher-order output conflict is individually necessary" begin
    T=Layered
    targets=[Dict("kind"=>"effect","id"=>name,"domain"=>[0,1]) for name in ("a","b","c","unrelated")]
    push!(targets,Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1,2,3]))
    queries=[(;mapping=(;matches=[(;position=i,value=1)])) for i in 1:3]
    partitions=T.declared_output_partitions(targets,nothing,nothing;query_views=queries)
    function member(id,weight,patterns)
        support=[i÷8 in patterns && i%4==0 for i in 0:63]
        logs=[yes ? -log(count(support)) : nothing for yes in support]
        return Dict("id"=>id,"weight"=>weight,"weight_status"=>"supported","log_weight"=>log(weight),
            "forecast"=>Dict("status"=>"supported","structural_support"=>support,"log_probabilities"=>logs))
    end
    members=[member("left",0.75,(3,)),member("right",0.25,(5,6))]
    actual=[1,1,1,0,0]
    old=T.nested_circuit_mass(members,targets,actual;partitions)
    newer=T.nested_circuit_mass(members,targets,actual;partitions,joint_conflicts=true)
    conflict=newer.mapped.joint_conflict
    @test newer.mapped.views[conflict.views] == [only(v for v in newer.mapped.views if v.mapping==q.mapping) for q in queries]
    @test conflict.event.status=="structural_zero" && conflict.cardinality==8
    @test conflict.event.conditional_surprise=="positive_infinity"
    @test conflict.observed_given_joint.status=="zero_parent" && isnothing(conflict.observed_given_joint.conditional_surprise)
    @test exp.(getproperty.(getproperty.(conflict.parents,:event),:known_log_mass))≈[0.75,0.125,0.125]
    @test all(w->w.joint_given_parent.status=="structural_zero" &&
        w.joint_given_parent.conditional_surprise=="positive_infinity",conflict.parents)
    prior=T.response_conflict_projection(targets,merge(old,(mapped_conflict_contract=2,)))
    choice=T.response_conflict_projection(targets,merge(newer,(mapped_conflict_contract=3,)))
    @test prior.positions==[1,2,3,4]
    @test choice.positions==[1,2,3] && choice.rejected.allowed_values==[[1],[1],[1]]
    hypothesis=Dict("status"=>"declared","members"=>[Dict("id"=>"left","log_weight"=>log(0.25)),
        Dict("id"=>"right","log_weight"=>log(0.75))])
    p=Dict("members"=>members,"targets"=>targets,"change_hypothesis"=>hypothesis,"output_partitions"=>partitions)
    changed=T.circuit_change_comparison(p,actual,newer).mapped.joint_conflict
    @test changed.event.status=="both_structural_zero"
    @test getproperty.(getproperty.(changed.parents,:event),:log_bayes_factor)≈[-log(3),log(3),log(3)]
    hidden=T.nested_circuit_mass(members,targets,[1,1,nothing,0,0];partitions,joint_conflicts=true)
    @test !hasproperty(hidden.mapped,:joint_conflict)
    unknown=Dict("id"=>"right","weight"=>0.25,"weight_status"=>"supported","forecast"=>Dict("status"=>"unknown"))
    bounded=T.nested_circuit_mass([first(members),unknown],targets,actual;partitions,joint_conflicts=true)
    @test bounded.status=="bounds_on_frozen_member_estimates" && !hasproperty(bounded.mapped,:joint_conflict)
    tiny=member("left",0.75,(3,5))
    forecast=tiny["forecast"]
    forecast["log_probabilities"]=[ok ? i÷8==3 ? -1000.0 : -log(2) : nothing
        for (i,ok) in zip(0:63,forecast["structural_support"])]
    tail=T.nested_circuit_mass([tiny,member("right",0.25,(6,))],targets,actual;partitions,joint_conflicts=true)
    @test tail.mapped.joint_conflict.views==conflict.views
    @test first(tail.mapped.joint_conflict.parents).event.status=="numeric_underflow"
end

@testset "The reset hypothesis compares the same frozen nested receipt" begin
    targets = [Dict("kind"=>"response","id"=>"public-action-response","domain"=>[0,1,2,3]),
               Dict("kind"=>"effect","domain"=>[0,1])]
    function member(id,weight,outcomes,evidence)
        return Dict("id"=>id,"posterior_ref"=>id*"-checkpoint","weight"=>weight,"log_weight"=>log(weight),
            "weight_status"=>"supported","forecast"=>Dict("status"=>"supported","log_evidence"=>log(evidence),
                "structural_support"=>outcomes.>0,"log_probabilities"=>[v>0 ? log(v) : nothing for v in outcomes]))
    end
    a = member("a",0.8,[0.3,0.1,0.1,0.1,0.1,0.1,0.2,0.0],0.9)
    b = member("b",0.2,[0.1,0.1,0.1,0.1,0.1,0.1,0.4,0.0],0.3)
    job = Dict("structures"=>[Dict("identity"=>"a","prior"=>1.0),Dict("identity"=>"b","prior"=>1.0)])
    members = [a,b]
    freeze(evidence) = Layered.circuit_change_hypothesis(job,members,["earlier-receipt"],evidence)
    fixed = freeze(Int[])
    random = freeze([0])
    @test exp.(getproperty.(fixed.members,:log_weight))≈[0.5,0.5]
    @test exp.(getproperty.(random.members,:log_weight))≈[0.75,0.25]
    @test getproperty.(random.members,:posterior)==["a-checkpoint","b-checkpoint"]
    function score(hypothesis,actual)
        frozen=Layered.parse_json(Layered.JSON.json(hypothesis))
        prediction=Dict("members"=>members,"targets"=>targets,"change_hypothesis"=>frozen)
        old=Layered.nested_circuit_mass(members,targets,actual)
        return Layered.circuit_change_comparison(prediction,actual,old)
    end
    compared = score(fixed,[0,0])
    @test compared.status=="finite_estimate"
    @test last(compared.layers).log_bayes_factor≈log(0.20/0.26)
    @test sum(l.increment for l in compared.layers)≈last(compared.layers).log_bayes_factor
    @test compared.coarse.event.log_bayes_factor+compared.coarse.joint_given_public.increment+
        compared.coarse.exact_given_joint.increment≈last(compared.layers).log_bayes_factor
    @test isnothing(compared.change_probability)
    @test last(score(random,[0,0]).layers).log_bayes_factor≈log(0.25/0.26)
    impossible=score(fixed,[3,1])
    @test impossible.status=="both_structural_zero"
    @test isnothing(last(impossible.layers).log_bayes_factor)
    @test Layered.circuit_change_hypothesis(job,members,[],[]).status=="no_prospective_weight_evidence"
    partitions=Layered.declared_output_partitions(targets,nothing,nothing)
    observed=Layered.nested_circuit_mass(members,targets,[0,0];partitions)
    crossing=only(e for e in observed.mapped.links if (e.left,e.right)==(1,3))
    @test crossing.relation=="crossing" && crossing.cardinality==2
    @test crossing.joint_given_left.conditional_surprise≈log(0.56/0.36)
    @test crossing.joint_given_right.conditional_surprise≈log(0.70/0.36)
    @test observed.mapped.views[1].event.conditional_surprise+crossing.joint_given_left.conditional_surprise+
        crossing.observed_given_joint.conditional_surprise≈-log(0.26)
    @test observed.mapped.views[3].event.conditional_surprise+crossing.joint_given_right.conditional_surprise+
        crossing.observed_given_joint.conditional_surprise≈-log(0.26)
    partial=Layered.nested_circuit_mass(members,targets,[0,nothing];partitions)
    @test partial.mapped.views[3].status=="unread" && isnothing(partial.mapped.views[3].value)
    prediction=Dict("members"=>members,"targets"=>targets,"output_partitions"=>partitions,"projection_mass_contract"=>1,
        "change_hypothesis"=>Layered.parse_json(Layered.JSON.json(fixed)))
    update=Layered.circuit_change_comparison(prediction,[0,0],observed)
    route=only(e for e in update.mapped.links if (e.left,e.right)==(1,3))
    @test update.mapped.views[1].comparison.event.log_bayes_factor+route.joint_given_left.increment+
        route.observed_given_joint.increment≈log(0.20/0.26)
    @test update.mapped.views[3].comparison.event.log_bayes_factor+route.joint_given_right.increment+
        route.observed_given_joint.increment≈log(0.20/0.26)
    b["forecast"] = Dict("status"=>"unknown")
    @test freeze([])==(;status="reset_member_unresolved",member="b")
end

@testset "Confidence correction uses a frozen reference and the same parameter law" begin
    a = Dict("id"=>"a","log_weight"=>log(0.6),"weight_status"=>"supported","posterior_ref"=>"pa",
             "forecast"=>Dict("status"=>"supported","log_evidence"=>log(0.9)))
    b = Dict("id"=>"b","log_weight"=>log(0.4),"weight_status"=>"supported","posterior_ref"=>"pb",
             "forecast"=>Dict("status"=>"supported","log_evidence"=>log(0.3)))
    job = Dict("structures"=>[Dict("identity"=>"a","prior"=>0.8),Dict("identity"=>"b","prior"=>0.2)])
    refs = Layered.circuit_confidence_references(job,[a,b],[0])
    @test exp.(getproperty.(refs.uniform.members,:log_weight))≈[0.75,0.25]
    @test exp.(getproperty.(refs.reset.members,:log_weight))≈[0.72/0.78,0.06/0.78]
    frozen=Layered.parse_json(Layered.JSON.json(refs))
    score(p)=(;status="scored",log_probability=log(p))
    zero=(;status="structural_conflict",log_probability=nothing)
    measured=Layered.circuit_confidence_comparison(frozen,[(a,score(0.7)),(b,score(0.2))],
        (;status="finite_draw_comparison",parameter=0.03))
    terms=[0.75*0.7,0.25*0.2]
    @test measured.uniform.log_probability≈log(sum(terms))
    expected=sum(p*log(p/q) for (p,q) in zip([0.6,0.4],terms./sum(terms)))
    @test measured.uniform.structure.kl≈expected
    @test measured.uniform.structural_and_parameter_kl≈expected+0.03
    @test measured.uniform.joint_qualification=="finite_draw_comparison"
    @test !isapprox(measured.uniform.structure.kl,measured.reset.structure.kl)
    excluded=Layered.circuit_confidence_comparison(frozen,[(a,score(0.7)),(b,zero)],nothing)
    @test excluded.reset.status=="support_excluded" && excluded.reset.structure.outside==[2]
    @test excluded.uniform.structure.kl==excluded.reset.structure.kl=="positive_infinity"
    @test isnothing(excluded.reset.structural_and_parameter_kl)
    @test Layered.circuit_confidence_comparison(frozen,[(a,zero),(b,zero)],nothing).uniform==
          (;status="zero_observation_support")
end

@testset "Confidence surprise keeps the scope of a normalized reference posterior" begin
    T=Layered
    forecast(support) = Dict("status"=>"supported","structural_support"=>support,
        "log_probabilities"=>[s ? 0.0 : nothing for s in support])
    members = [Dict("id"=>id,"weight"=>0.5,"log_weight"=>-log(2),"weight_status"=>"supported",
        "posterior_ref"=>"draws-"*id,"forecast"=>forecast([i==1,i==2,false])) for (i,id) in enumerate(("a","b"))]
    job = Dict("structures"=>[Dict("identity"=>"a","prior"=>0.8),Dict("identity"=>"b","prior"=>0.2)])
    refs=T.parse_json(T.JSON.json(T.circuit_confidence_references(job,members,())))
    targets=[Dict("kind"=>"effect","domain"=>[0,1,2])]
    scored=(;id="a",status="scored",log_probability=0.0)
    conflict(id)=(;id,status="structural_conflict",log_probability=nothing)
    observed=[scored,conflict("b")]
    unobserved=[conflict("a"),conflict("b")]
    function evidence(members,outcomes;extended=1)
        measured=outcomes[1].status=="scored"
        ticket=Dict("digest"=>"design","before_ref"=>"input","command"=>"c4","model_ref"=>"model","weight_version"=>"prior",
            "targets"=>targets,"random"=>[],"members"=>members,"confidence_references"=>refs,"extended_surprise_contract"=>extended)
        comparison=T.circuit_confidence_comparison(refs,collect(zip(members,outcomes)),nothing;extended=extended==1)
        response=(;actual=[measured ? 0 : 2],prediction=ticket["digest"],log_probability=measured ? -log(2) : nothing,
            mass_status=measured ? "supported" : "structural_zero",members=outcomes,postdictive_update=nothing,
            bayesian_update=nothing,confidence_comparison=comparison,change_comparison=nothing,structure_growth=!measured)
        return (;ticket,feedback=merge(response,(surprise=T.surprise_catalog(ticket,response),)))
    end
    scoped=evidence(members,observed)
    certified=[merge(m,Dict("parameter_status"=>"qualified")) for m in members]
    joint=evidence(certified,observed)
    undefined=evidence(certified,unobserved)
    historical=evidence(certified,observed;extended=0)
    for reference in ("uniform","reset")
        key="confidence_corrected."*reference
        entry(x)=T.parse_json(T.JSON.json(x.feedback.surprise))["entries"][key]
        @test entry(scoped)==Dict("status"=>"qualified","value"=>"positive_infinity","unit"=>"nats",
            "reason"=>"support_excluded","scope"=>"structure_only")
        @test entry(joint)==Dict("status"=>"qualified","value"=>"positive_infinity","unit"=>"nats",
            "reason"=>"marginal_support_excluded","scope"=>"structure_and_parameters")
        @test entry(undefined)["value"]===nothing && entry(undefined)["reason"]=="zero_observation_support"
        @test entry(historical)["value"]===nothing
    end
    reverse=T.compared_log_distributions([0.0,nothing],[-log(2),-log(2)])
    @test reverse.kl≈log(2)
    if haskey(ENV,"TD_TEST_EXTENDED_CONFIDENCE")
        T.atomic_json(ENV["TD_TEST_EXTENDED_CONFIDENCE"],(;cases=[scoped,joint,undefined,historical],job))
    end
end
