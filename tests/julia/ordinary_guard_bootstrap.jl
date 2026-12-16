using Test, TOML, TddESCat
const G = TddESCat

function trial(name, action, terminal, outcome; y=4)
    before = zeros(UInt8,16,24)
    # Seven full-height bands give a nine-edge path to the terminal color.
    for i in 1:7
        x = 9 + 2*(i-1)
        before[:,x:x+1] .= isodd(i) ? 1 : 2
    end
    before[:,23:end] .= terminal
    before[y:y+1,3:4] .= 4
    after = copy(before)
    if outcome != :stationary
        after[y:y+1,3:4] .= 0
        outcome == :moved && (after[y+4:y+5,3:4] .= 4)
    end
    event = G.semantic_hash(["ordinary-guard-event",name])
    predecessor = G.semantic_hash(["ordinary-guard-predecessor",name])
    sample = G.MotionExample(event,predecessor,action,before,after,[0])
    return G.PublicTrial(sample,Dict("id"=>action))
end

function experiment(name, action, color)
    trials = [trial(name * "-moves",action,color,:moved),
        trial(name * "-stays",action,12,:stationary),trial(name * "-unknown",action,13,:unseen)]
    sample = first(trials).sample
    support = G.point_component(G.public_components(sample.before),(2,3))
    effect = G.EffectModel(:translation,G.shape_template(support),nothing,[0,4],G.MotionShape(),false)
    rule = G.JointMechanism(name,action,[effect],[],sample.event_id,[G.anchor(support)],[(0,0)],UInt8[0],nothing,nothing)
    return (;trials,rule)
end

relation_guards(model) = [predicate for p in model.condition.atoms for atom in G.guard_leaves(p)
    for predicate in (G.inner_predicate(atom),) if predicate isa G.RelationPredicate]
source_rows(predicate) = Dict(r["event_ref"]=>(r["before_ref"],r["verdict"]) for r in predicate.certificate["comparison"])

function ordinary_limits(dir)
    profile_path = abspath(joinpath(@__DIR__,"..","..","config","v14_public25.toml"))
    profile = TOML.parsefile(profile_path)
    delete!(profile,"compute")
    profile["run_root"] = joinpath(dir,"fixture")
    profile["learning"]["policy_file"] = joinpath(dirname(profile_path),profile["learning"]["policy_file"])
    config = joinpath(dir,"agent.toml")
    open(io->TOML.print(io,profile),config,"w")
    return G.mechanism_limits(G.load_run_config(config))
end

function check_bootstrap(dir)
    limits = ordinary_limits(dir)
    @test limits.relation_guards && !limits.association
    without_seed = merge(limits,(;relation_guards=false))
    knowledge = G.OnlineKnowledge()
    store = G.RunStore(dir)
    publication = joinpath(dir,"publication")
    first_scope = experiment("first-path",1,5)
    @test [G.evaluate_joint_trial(first_scope.rule,t).verdict for t in first_scope.trials] ==
        [G.proven,G.disproven,G.unknown_truth]
    @test isempty(relation_guards(G.fit_joint_condition(first_scope.rule,first_scope.trials,without_seed;knowledge)))
    @test isempty(relation_guards(G.fit_joint_condition(first_scope.rule,first_scope.trials[[1,3]],limits;knowledge)))
    original = G.fit_joint_condition(first_scope.rule,first_scope.trials,limits;knowledge)
    first_guard = only(relation_guards(original))
    @test source_rows(first_guard) == Dict(t.sample.event_id=>(t.sample.before_id,string(verdict))
        for (t,verdict) in zip(first_scope.trials,(G.proven,G.disproven,G.unknown_truth)))
    @test any(c->"invented_path" in c["generators"],first_guard.certificate["candidates"])
    key,local_index=only(knowledge.association_indexes)
    @test length(local_index.orders.records)==6length(first_scope.trials)
    @test length(unique(first(k) for k in keys(local_index.orders.domains)))==6
    local_examples=collect(values(local_index.entries))
    repeated=[local_examples;first(local_examples)]
    ranked=G.rank_guard_sources!(knowledge.association_indexes,key...,repeated)
    @test sort([e.sample.event_id for e in ranked])==sort([e.sample.event_id for e in repeated])
    @test length(ranked)==4 && length(local_index.entries)==3
    @test first(ranked).sample.event_id==first(G.recall_associations(local_index,last(repeated))).sample.event_id
    snapshot=G.unpack_cognition(G.parse_json(G.JSON.json(G.pack_cognition(knowledge))))
    G.rank_guard_sources!(snapshot.association_indexes,key...,local_examples[2:3])
    @test length(snapshot.association_indexes[key].orders.records)==12
    @test length(local_index.orders.records)==18
    indexed = G.fit_joint_condition(first_scope.rule,first_scope.trials,merge(limits,(;association=true)))
    @test source_rows(only(relation_guards(indexed))) == source_rows(first_guard)
    @test Set(only(relation_guards(indexed)).candidates) == Set(first_guard.candidates)
    G.persist_relation_certificates!(store,[original];knowledge)
    @test isempty(G.current_learning_library(publication).methods)

    second_scope = experiment("second-path",2,6)
    second = G.fit_joint_condition(second_scope.rule,second_scope.trials,limits;knowledge)
    G.persist_relation_certificates!(store,[second];knowledge)
    methods = Dict(m["id"]=>m for m in G.current_learning_library(publication).methods)
    @test !isempty(methods)
    restored = G.unpack_cognition(G.parse_json(G.JSON.json(G.pack_cognition(knowledge))))
    @test isempty(relation_guards(G.fit_joint_condition(first_scope.rule,first_scope.trials,without_seed;knowledge=restored)))

    third_scope = experiment("fresh-path",3,7)
    ordinary = G.fit_joint_condition(third_scope.rule,third_scope.trials,limits;knowledge=restored)
    ordinary_query = only(relation_guards(ordinary))
    reused = Dict(c["entry"]["stable_id"]=>c["construction_method"] for c in ordinary_query.certificate["candidates"]
        if haskey(c,"construction_method") && "invented_path" in c["generators"])
    @test !isempty(reused) && allunique(ordinary_query.candidates)
    continued = G.fit_joint_condition(third_scope.rule,third_scope.trials,without_seed;knowledge=restored)
    continued_query = only(relation_guards(continued))
    @test source_rows(continued_query) == source_rows(ordinary_query)
    @test all(c->haskey(c,"construction_method"),continued_query.certificate["candidates"])
    @test !isempty(intersect(keys(reused),continued_query.candidates))
    G.persist_relation_certificates!(store,[ordinary];knowledge=restored)
    published = G.current_learning_library(publication)

    function ordinary_reads(item)
        sample, action = item.sample,item.action
        frame, before, history = sample.before,sample.before_id,sample.previous_actions
        observation = G.PublicObservation("fixture","guard-bootstrap",[frame],"NOT_FINISHED",0,1,Dict("id"=>0),
            [1,2,3],false)
        components = G.color_components(frame)
        groups = G.public_components(frame)
        selected = G.candidate_evaluation(ordinary,frame,groups,G.enclosure_pairs(groups),action,history;
            source=before,components)
        queries = G.frozen_effect_queries(ordinary,selected,frame,history,G.relation_context(observation),Dict();
            source=before,transients=nothing,components,action)
        return [(;query,read) for query in queries if query.semantics==:sufficient
            for read in query.relation_reads if haskey(reused,read.definition)]
    end

    held = trial("ordinary-held",3,7,:moved;y=6)
    contrary = trial("ordinary-contrary",3,12,:stationary;y=7)
    chosen = first(ordinary_reads(held))
    method = only(chosen.read.methods)
    @test haskey(methods,method) && chosen.read.method_reads == methods[method]["reads"]
    @test chosen.read.truth == "proven" && chosen.query.holds === true
    @test any(r->r.read.definition==chosen.read.definition && r.read.truth=="disproven",
        ordinary_reads(contrary))
    @test all(in(chosen.query.reads),chosen.read.method_reads)
    @test any(r->r["stable_id"]==chosen.read.definition && r["guard_method_application"]==reused[chosen.read.definition],
        published.evidence)

    sources = Dict()
    for (i,item) in enumerate([first_scope.trials;second_scope.trials;third_scope.trials])
        sample = item.sample
        sources[sample.before_id] = (;sequence=2i-1,frame=[collect.(eachrow(sample.before))])
        sources[sample.event_id] = (;completion="confirmed",sequence=2i,before_ref=sample.before_id)
    end
    before = held.sample.before_id
    prior = (;frame=[collect.(eachrow(held.sample.before))])
    G.atomic_json(joinpath(dir,"guard-method-fixture.json"),(;read=chosen.read,sources,prior,before))
end

@testset "Ordinary effect fitting grows and uses published guards from a cold library" begin
    if isempty(ARGS)
        mktempdir(check_bootstrap)
    else
        dir = abspath(only(ARGS))
        isempty(readdir(mkpath(dir))) || error("Use a fresh guard proof directory")
        check_bootstrap(dir)
    end
end
