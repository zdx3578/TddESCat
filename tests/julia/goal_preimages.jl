using Test,TddESCat
const GPre=TddESCat

@testset "A safe goal action keeps independent evidence tradeoffs in the ordinary comparison" begin
    rows=[(;goal=(;guaranteed=steps,domain="goal"),science=(;status=:compared,domain="evidence",guaranteed=exclusions))
        for (steps,exclusions) in ((2,1),(3,3),(4,2),(2,1),(3,0),(3,4))]
    @test GPre.comparable_action_scores(rows;tradeoffs=true)==(;unit=:goal_and_guaranteed_exclusions,values=[1,0,0,1,0,1])
    @test GPre.comparable_action_scores(rows)==(;unit=:guaranteed_actions,values=[-2,-3,-4,-2,-3,-3])
    rows[4]=merge(rows[4],(;science=merge(rows[4].science,(;domain="another scope"))))
    @test GPre.comparable_action_scores(rows;tradeoffs=true).unit==:guaranteed_actions
end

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

@testset "Additional complete public tests split an observation class" begin
    T=GPre
    states=Set(1:4)
    enabled=Dict(i=>Set{T.ConcreteAction}() for i in states)
    edges=Dict{Tuple{Int,T.ConcreteAction},T.SuccessorScope{Int}}()
    model=T.PlanningModel(states,enabled,edges,Dict(i=>Set(["visible"]) for i in states),Dict("old"=>"v1","test"=>"v2"))
    shared=Dict(i=>1 for i in states)
    old=T.induce_control_abstraction(model,[shared];query_reads=["old"])
    @test old.status==:qualified && length(Set(values(old.alpha)))==1
    partial=T.induce_control_abstraction(model,[shared,Dict(1=>2,2=>2)];query_reads=["old","test"])
    @test partial.status==:unknown && partial.unresolved==Set([3,4])
    @test partial.alpha[1]==partial.alpha[2] && partial.alpha[3]!=partial.alpha[4]
    fresh=T.induce_control_abstraction(model,[shared,Dict(1=>2,2=>3,3=>2,4=>2)];query_reads=["old","test"])
    @test fresh.status==:qualified && fresh.alpha[1]==fresh.alpha[3] && fresh.alpha[1]!=fresh.alpha[2]
    @test fresh.reads==Set(["old","test"]) && only(fresh.revisions).reason==:query_disagreement
    projected=[T.ProjectedState(fill(UInt8(i),2,2),Int[],Int[]) for i in 1:4]
    projection=T.GoalProjection(model,projected,Dict(),Set{Int}(),NamedTuple[],0,0)
    roles=Dict("visible"=>(roles=Dict(),))
    T.record_projection_abstraction_gap!(projection,roles,only(fresh.revisions))
    gap=only(projection.gaps)
    @test isnothing(gap.action) && gap.reason=="query_disagreement" && gap.query.left_value != gap.query.right_value
end

@testset "A stable summary preserves the outputs of legal future changes" begin
    T=GPre
    present(n)=n>0
    deletion(n,_)=n==0 ? (;legal=false) : (;legal=true,output=present(n-1),next=n-1)
    immediate=T.dynamic_distinction(2,3,[:delete],deletion;class=present)
    @test immediate.status==:agree
    result=T.dynamic_state_partition(0:3,[:delete],present,deletion;complete_domain=true)
    @test result.status==:stable && result.coarsest && result.complete
    @test allunique(values(result.partition))
    witness=only(r.formula for r in result.splits if Set((r.left,r.right))==Set((2,3)))
    @test witness.kind==:successor && witness.label==:delete
    @test witness.continuation==(;label=:delete,kind=:output,left=false,right=true)
    open(n,label)=n==2 ? nothing : deletion(n,label)
    @test T.dynamic_distinction(2,3,[:delete],open;class=present).status==:unresolved
    partial=T.dynamic_state_partition(0:3,[:delete],present,open;complete_domain=true)
    @test partial.status==:unresolved && !partial.coarsest && partial.unresolved==Set([2])
    @test !T.dynamic_state_partition(0:3,[:delete],present,deletion).coarsest
    limited=T.dynamic_state_partition(0:3,[:delete],present,deletion;complete_domain=true,max_work=2)
    @test limited.status==:work_limit && limited.work==2 && !limited.complete
    @test T.dynamic_distinction(0,1,[:delete],deletion).witness.kind==:legality
end

@testset "Ordinary projection preserves a future public test without issuing its second command" begin
    T=GPre
    prepare,observe=(6,2,3),(6,4,5)
    enabled=Dict(1=>Set([prepare]),2=>Set([prepare]),3=>Set([observe]),4=>Set([observe]),
        5=>Set{typeof(prepare)}(),6=>Set{typeof(prepare)}())
    observations=Dict(i=>Set([label]) for (i,label) in enumerate(["origin","origin","prepared","prepared","left","right"]))
    dependencies=Dict("source-$i"=>"v1" for i in 1:4)
    sources(i)=Set(["source-$i"])
    edges=Dict((i,only(enabled[i]))=>T.SuccessorScope(Set([i+2]),T.proven,true,sources(i)) for i in 1:4)
    model=T.PlanningModel(Set(1:6),enabled,edges,observations,dependencies)
    view=T.induce_control_abstraction(model,[])
    first_split=only(r for r in view.revisions if Set((r.left,r.right))==Set((1,2)))
    @test view.status==:qualified && isempty(first_split.actions)
    @test first_split.reason==:no_public_distinguishing_command && isempty(first_split.query.distinctions)
    future=first_split.query.future
    @test future.qualification==:declared_model && future.distinction.kind==:output
    @test getproperty.(future.steps,:action)==[prepare,observe]
    @test future.reads==sort!(collect(keys(dependencies)))
    hidden=[Dict(3=>:first,4=>:second)]
    @test T.future_public_distinction(model,1,2,hidden).distinction.kind==:output
    states=[T.ProjectedState(fill(UInt8(i),2,2),Int[],Int[]) for i in 1:6]
    projection=T.GoalProjection(model,states,Dict(),Set{Int}(),NamedTuple[],0,0)
    roles=Dict(label=>(roles=Dict(),) for label in ("origin","prepared","left","right"))
    T.record_projection_abstraction_gap!(projection,roles,first_split)
    gap=only(projection.gaps)
    @test isnothing(gap.action) && gap.query.future==future
    open_edges=copy(edges)
    open_edges[(4,observe)]=T.SuccessorScope(Set([6]),T.proven,false,sources(4))
    open_model=T.PlanningModel(model.states,enabled,open_edges,observations,dependencies)
    @test isnothing(T.future_public_distinction(open_model,1,2,[]))
    @test T.future_public_distinction(open_model,1,2,hidden).distinction.kind==:query
    ambiguous=merge(observations,Dict(6=>Set(["left","right"])))
    ambiguous_model=T.PlanningModel(model.states,enabled,edges,ambiguous,dependencies)
    @test isnothing(T.future_public_distinction(ambiguous_model,1,2,[]))
end

@testset "A planning split needs one commonly legal command with different public outputs" begin
    T=GPre
    shared,left_only,right_only = ((6,1,1),(6,2,2),(6,3,3))
    enabled = Dict(1=>Set([shared,left_only]),2=>Set([shared,right_only]),
        3=>Set{typeof(shared)}(),4=>Set{typeof(shared)}())
    edges = Dict((s,a)=>T.SuccessorScope(Set([s+2]),T.proven,true,Set(["observation-$s"]))
        for s in (1,2) for a in enabled[s])
    versions = Dict("observation-1"=>"v1","observation-2"=>"v2")
    function example(right)
        return T.PlanningModel(Set(1:4),enabled,edges,
            Dict(1=>Set([:before]),2=>Set([:before]),3=>Set([:left]),4=>Set([right])),versions)
    end
    revisions = NamedTuple[]
    result = T.solve_policy(example(:right),Set([1,2]),Set([3,4]);on_revision=w->push!(revisions,w))
    @test result.policy.action == shared
    split = only(r for r in revisions if r.reason==:intervention)
    @test split.actions == Set([shared])
    distinction = only(split.query.distinctions)
    @test distinction.left == [:left] && distinction.right == [:right] && distinction.guaranteed
    @test distinction.reads == ["observation-1","observation-2"]
    empty!(revisions)
    T.solve_policy(example(:left),Set([1,2]),Set([3]);on_revision=w->push!(revisions,w))
    unobservable = only(r for r in revisions if r.reason==:no_public_distinguishing_command)
    @test isempty(unobservable.actions) && isempty(unobservable.query.distinctions)

    # Proving each pair of parent requirements satisfiable cannot supply a
    # single complete click for the three requirements together.
    menus = Dict(1=>Set([shared,left_only]),2=>Set([left_only,right_only]),
        3=>Set([right_only,shared]),4=>Set{typeof(shared)}())
    paths = Dict((s,a)=>T.SuccessorScope(Set([4]),T.proven,true,Set{String}())
        for s in (1,2,3) for a in menus[s])
    joint = T.PlanningModel(Set(1:4),menus,paths,
        Dict(1=>Set([:before]),2=>Set([:before]),3=>Set([:before]),4=>Set([:achieved])),Dict{String,String}())
    @test all(T.solve_policy(joint,Set(pair),Set([4])).policy !== nothing
        for pair in ((1,2),(2,3),(1,3)))
    @test isempty(T.common_actions(joint,Set([1,2,3])))
    @test T.solve_policy(joint,Set([1,2,3]),Set([4])).policy === nothing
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
