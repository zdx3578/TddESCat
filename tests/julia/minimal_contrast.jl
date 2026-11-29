using Test

# Execute the production algorithms and concrete sample/frontier types without
# loading external compute backends. Full public-observation integration lives
# in minimal_contrast_integration.jl and public_frontier.jl.
module ContrastAlgorithms end
const TC = ContrastAlgorithms
const SOURCE = normpath(joinpath(@__DIR__,"..","..","julia","TddESCat","src"))

function declaration_name(expression)
    expression isa Expr || return nothing
    expression.head == :macrocall && return declaration_name(last(expression.args))
    expression.head == :struct && return expression.args[2]
    expression.head == :const && return declaration_name(only(expression.args))
    expression.head in (:function,:(=)) || return nothing
    name = first(expression.args)
    while name isa Expr && name.head in (:where,:(::))
        name = first(name.args)
    end
    return name isa Expr && name.head == :call ? first(name.args) : name isa Symbol ? name : nothing
end

function load_production(file,names)
    expected = Set(Symbol.(names))
    loaded = Set{Symbol}()
    for expression in Meta.parseall(read(joinpath(SOURCE,file),String)).args
        name = declaration_name(expression)
        name in expected || continue
        Core.eval(TC,expression)
        push!(loaded,name)
    end
    loaded == expected || error("Missing production definitions: $(setdiff(expected,loaded))")
end

load_production("Contexts.jl",[:Pixel,:ColorCell,:Window])
load_production("Mechanisms.jl",[:MotionShape])
load_production("Measurement.jl",[:MeterFace,:MeterBinding])
load_production("VisualFields.jl",[:VisualValue,:VisualField])
load_production("ContactLearning.jl",[:VisualSite,:ContactFacts,:ContactSample])
load_production("LocalEffects.jl",[:LocalEffect,:PublicEffects,:SHARED_SCENE_TRANSLATION,:scene_translation_unresolved])
load_production("AssociationScheduler.jl",[:PublicActionKey,:concrete_action])
Base.include(TC,joinpath(SOURCE,"PublicFrontier.jl"))
load_production("OnlineSession.jl",[:action_key])
load_production("RelationUse.jl",[:RelationUseIndex,:compatible_omission_history,:omission_evidence_refs,
    :omission_priority,:omission_order,:omitted_preparation_experiment])
load_production("RelationTasks.jl",[:RelationSample,:relation_ref,:relation_refs,:relation_trial_origin,
    :previous_key,:observed_failure,:verified_instance,:matches_outcome_binding,:task_arbitration])

function agenda_fixture()
    return (;samples=TC.RelationSample[],confirmation_groups=Dict{Int,String}(),
        visits=Dict{Tuple{String,TC.PublicActionKey},Vector{Int}}(),
        history_scopes=Dict{String,TC.RelationHistoryScope}(),
        failures=Dict{Tuple{String,TC.PublicActionKey,TC.PublicActionKey},Int}(),
        uses=TC.RelationUseIndex(),previous=0)
end

function add_sample!(agenda,context,next_context,action;previous=0,group=nothing,binding=nothing)
    index = length(agenda.samples)+1
    event = "event-$index"
    effects = TC.PublicEffects(event,"before-$index",action,1,1,TC.LocalEffect[],TC.Pixel[],
        String[],Dict{String,Any}(),true,0,TC.MeterBinding[],String[])
    sample = TC.RelationSample(effects,0,1,context,next_context,"receipt-$index",previous,index,
        "NOT_FINISHED",false,false,collect(1:6),binding,nothing,nothing,NamedTuple[])
    push!(agenda.samples,sample)
    agenda.confirmation_groups[index] = isnothing(group) ? event : group
    push!(get!(Vector{Int},agenda.visits,(context,TC.action_key(action))),index)
    return index
end

function obligation(consumer;isolated=true,pixels=0,candidates=1,available_changes=Int[])
    slots = [(;writer=1,output_port=port,producer="observed",relation="role-$port")
        for port in 1:candidates]
    spans = pixels == 0 ? NTuple{5,Int}[] : [(0,0,pixels-1,0,1)]
    uncontrolled = (;pixel_spans=spans,available_added=available_changes,available_removed=Int[],
        observed_before="before",prepared_before="prepared")
    return (;writer=1,output_port=1,producer="observed",relation="role-1",consumer,
        comparison_context="current",candidates=slots,uncontrolled,isolated)
end

@testset "One repeated sequence cannot establish independent transfer" begin
    agenda = agenda_fixture()
    action = Dict("id"=>1)
    for index in 1:4
        add_sample!(agenda,"state-$index","state-$(index+1)",action;
            previous=index-1,group=index <= 3 ? "event-1" : nothing)
    end
    single = (;support=[2,3],refuted=Int[])
    key = TC.action_key(action)
    @test TC.verified_instance(agenda,single,"unseen",key,3,0) == :unverified
    @test TC.verified_instance(agenda,single,"state-2",key,1,0) == :bound
    independent = (;support=[2,3,4],refuted=Int[])
    @test TC.verified_instance(agenda,independent,"unseen",key,4,0) == :replicated
    @test TC.verified_instance(agenda,(;support=[2,3,4],refuted=[3]),"unseen",key,4,0) == :unverified
    @test TC.relation_history_key(agenda,"unseen",3;scope=TC.RelationHistoryScope(3,false)) == (key,key,key)
    @test length(agenda.samples) == 4
    @test TC.relation_trial_origin(agenda,2) == "event-1"
    @test TC.relation_trial_origin(agenda,4) == "event-4"
    delete!(agenda.confirmation_groups,4)
    @test_throws KeyError TC.relation_trial_origin(agenda,4)
    agenda.confirmation_groups[4] = "event-4"
    for one_group in (true,false)
        clicks = agenda_fixture()
        for (index,point) in enumerate(((2,2),(12,12)))
            binding = (;point,lineage="object-$index")
            add_sample!(clicks,"click-$index","after-$index",Dict("id"=>6,"x"=>point[1],"y"=>point[2]);
                binding,group=one_group ? "one-series" : nothing)
        end
        @test TC.verified_instance(clicks,(;support=[1,2],refuted=Int[]),"new-click",(6,19,19),0,0) ==
            (one_group ? :unverified : :replicated)
    end
end

@testset "Direct omission selection preserves legality and mixed status" begin
    agenda = agenda_fixture()
    add_sample!(agenda,"source-1","after-1",Dict("id"=>1))
    add_sample!(agenda,"source-2","after-2",Dict("id"=>2))
    mixed = obligation(1;isolated=false,pixels=6,candidates=2)
    isolated = obligation(2)
    agenda.uses.omissions["current"] = Dict((1,-1,-1)=>mixed,(2,-1,-1)=>isolated)
    obs = (;available_actions=[1,2],frames=[zeros(UInt8,20,20)])
    decision = (;groups=TC.MotionShape[])
    @test TC.omitted_preparation_experiment(agenda,obs,decision,"current").action == Dict("id"=>2)
    @test TC.frontier_omission_at(agenda,"current",0,[1,2]).experiment == (2,-1,-1)
    @test TC.frontier_omission_at(agenda,"current",0,[1]).experiment == (1,-1,-1)
    @test isnothing(TC.frontier_omission_at(agenda,"current",0,Int[]))
    @test TC.omitted_preparation_experiment(agenda,merge(obs,(available_actions=[1],)),decision,"current").action == Dict("id"=>1)
    @test !mixed.isolated
    @test TC.omission_priority(obligation(2;isolated=false,pixels=1)) < TC.omission_priority(mixed)
    @test TC.omission_priority(obligation(2;isolated=false,candidates=1)) <
        TC.omission_priority(obligation(1;isolated=false,candidates=2))
    agenda.failures[("current",(0,-1,-1),(2,-1,-1))] = 2
    @test TC.omitted_preparation_experiment(agenda,obs,decision,"current").action == Dict("id"=>1)
end

@testset "Compare only reachable routes and minimize changes before route length" begin
    agenda,search = agenda_fixture(),TC.PublicFrontier()
    add_sample!(agenda,"start","mixed",Dict("id"=>1))
    add_sample!(agenda,"start","middle",Dict("id"=>2))
    add_sample!(agenda,"middle","isolated",Dict("id"=>3);previous=2)
    for index in eachindex(agenda.samples)
        TC.index_frontier_observation!(search,agenda,index)
    end
    search.options["start"] = [(1,-1,-1),(2,-1,-1)]
    search.options["middle"] = [(3,-1,-1)]
    agenda.uses.omissions["mixed"] = Dict((5,-1,-1)=>obligation(1;isolated=false,pixels=2))
    agenda.uses.omissions["isolated"] = Dict((5,-1,-1)=>obligation(3))
    agenda.uses.omissions["unreachable"] = Dict((5,-1,-1)=>obligation(1))
    start = TC.frontier_state(agenda,"start",0)
    clean = TC.frontier_path(search,agenda,start;seek_omission=true)
    @test clean.route == [2,3]
    @test first(clean.target) == "isolated"
    add_sample!(agenda,"start","near-isolated",Dict("id"=>4))
    TC.index_frontier_observation!(search,agenda,4)
    push!(search.options["start"],(4,-1,-1))
    agenda.uses.omissions["near-isolated"] = Dict((5,-1,-1)=>obligation(4))
    @test TC.frontier_path(search,agenda,start;seek_omission=true).route == [4]
    delete!(agenda.uses.omissions,"near-isolated")
    add_sample!(agenda,"start","contrary",Dict("id"=>2))
    TC.index_frontier_observation!(search,agenda,5)
    reachable = TC.frontier_path(search,agenda,start;seek_omission=true)
    @test reachable.route == [1]
    @test !reachable.omission.isolated
    delete!(agenda.uses.omissions,"mixed")
    @test isnothing(TC.frontier_path(search,agenda,start;seek_omission=true))
end

@testset "Mandatory confirmation retains the single action arbitration" begin
    base = (;action=Dict("id"=>2),reason="ordinary")
    recovery = (;action=Dict("id"=>3),intent=:recover_confirmed_progress)
    confirmation = (;action=Dict("id"=>6,"x"=>17,"y"=>29))
    choice = TC.task_arbitration(base,nothing,nothing,recovery,nothing;
        program=true,continuing_contact=false,conditional=false,object_probes=true,confirmation)
    @test choice.choice.source == :repeat_confirmation
    @test choice.choice.action == confirmation.action
    @test choice.baseline.source == :relation
    @test count(row->row.source == :repeat_confirmation,choice.candidates) == 1
end
