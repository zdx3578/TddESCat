using Test, TddESCat
const G = TddESCat

function marked_trial(label, action, colors; moved, x=9, y=11)
    before=zeros(UInt8,33,40)
    before[y:y+5,x:x+5] .= 15
    sites=[[(y-1,x+i) for i in 0:5];[(y+i,x-1) for i in 0:5]]
    for ((row,col),pigment) in zip(sites,colors)
        before[row,col]=pigment
    end
    after=copy(before)
    if moved
        after[y:y+5,x:x+5] .= 0
        after[y+9:y+14,x:x+5] .= 15
    end
    event=G.semantic_hash(["guard-generation-event",label])
    predecessor=G.semantic_hash(["guard-generation-before",label])
    sample=G.MotionExample(event,predecessor,action,before,after,[0])
    return G.PublicTrial(sample,Dict("id"=>action))
end

function model_at(name,rows)
    sample=first(rows).sample
    shape=only(s for s in G.public_components(sample.before) if length(s)==36 && all(c->c[3]==15,s))
    model=G.EffectModel(:translation,G.shape_template(shape),nothing,[0,9],G.MotionShape(),false)
    return G.JointMechanism(name,sample.action,[model],[],sample.event_id,[G.anchor(shape)],[(0,0)],UInt8[0],nothing,nothing)
end

function guard_records(model)
    return [r for term in model.condition.atoms for branch in G.guard_leaves(term)
        for p in (G.inner_predicate(branch),) if p isa G.RelationPredicate for r in p.certificate["candidates"]]
end

function check_generation(dir)
    store=G.RunStore(dir)
    knowledge=G.OnlineKnowledge()
    limits=(;association=false,relation_guards=true,context_radii=(1,),allow_full_frame=false,history_lengths=(1,))
    directory=joinpath(dir,"publication")
    sources=G.PublicTrial[]
    function fit_and_publish(label,action,colors)
        rows=[marked_trial(label*"-moved",action,colors;moved=true),
            marked_trial(label*"-stationary",action,colors[1:end-1];moved=false)]
        append!(sources,rows)
        rule=model_at(label,rows)
        @test [G.evaluate_joint_trial(rule,row).verdict for row in rows]==[G.proven,G.disproven]
        model=G.fit_joint_condition(rule,rows,limits;knowledge)
        @test any(r->"incidence_closure" in r["generators"],guard_records(model))
        G.persist_relation_certificates!(store,[model];knowledge)
        return model,G.current_learning_library(directory)
    end
    first_scope=[1,2,3,4,5]
    second_scope=[1,2,3,4,6]
    _,initial=fit_and_publish("first-ordinary-structure",1,first_scope)
    @test isempty(initial.methods)
    _,learned=fit_and_publish("independent-ordinary-structure",2,second_scope)
    previous=Set(m["id"] for m in learned.methods)
    @test !isempty(previous)

    longer=[1,2,3,4,7,8,9,10,11,12,13,14]
    changed=[1,2,3,4,6,7,8,9,10,11,12,14]
    composed,_=fit_and_publish("longer-ordinary-structure",3,longer)
    function inherits_original(record)
        haskey(record,"construction_method") || return false
        trace=record["construction_method"]["term"]
        return trace["kind"]=="Call" && !isdisjoint(previous,G.construction_method_calls(trace))
    end
    @test any(inherits_original,guard_records(composed))
    companion,second_generation=fit_and_publish("another-longer-ordinary-structure",4,changed)
    @test any(inherits_original,guard_records(companion))
    successors=Dict(m["id"]=>m for m in second_generation.methods if !isdisjoint(previous,G.construction_method_calls(m["body"])))
    @test !isempty(successors)

    fresh=[1,2,3,4,5,6,8,9,10,11,13,14]
    consumer,publication=fit_and_publish("ordinary-second-generation-consumer",5,fresh)
    applied=Set(r["entry"]["stable_id"] for r in guard_records(consumer) if haskey(r,"construction_method") &&
        !isdisjoint(keys(successors),G.construction_method_calls(r["construction_method"]["term"])))
    @test !isempty(applied)
    held=marked_trial("ordinary-source-external",5,fresh;moved=true,x=12,y=13)
    frame=held.sample.before
    source=held.sample.before_id
    parts=G.public_components(frame)
    candidate=G.candidate_evaluation(consumer,frame,parts,G.enclosure_pairs(parts),held.action,[0];source)
    observation=G.PublicObservation("fixture","guard-generation",[frame],"NOT_FINISHED",0,1,Dict("id"=>0),[5],false)
    claims=G.frozen_effect_queries(consumer,candidate,frame,[0],G.relation_context(observation),Dict();
        source,transients=nothing,action=held.action)
    used=first((;q,read) for q in claims if q.holds===true for read in q.relation_reads if read.definition in applied)
    child=only(m for m in used.read.methods if haskey(successors,m))
    @test used.read.truth=="proven" && used.read.method_reads==successors[child]["reads"]
    @test all(in(used.q.reads),used.read.method_reads)
    @test any(r->r["stable_id"]==used.read.definition && haskey(r,"guard_method_application"),publication.evidence)

    originals=Dict()
    for (i,row) in enumerate(sources)
        sample=row.sample
        originals[sample.before_id]=(;sequence=2i-1,frame=[collect.(eachrow(sample.before))])
        originals[sample.event_id]=(;sequence=2i,completion="confirmed",before_ref=sample.before_id)
    end
    G.atomic_json(joinpath(dir,"guard-method-fixture.json"),(;read=used.read,sources=originals,before=source,
        prior=(;frame=[collect.(eachrow(frame))])))
end

@testset "Ordinary effect conditions grow and apply a second generation of methods" begin
    if isempty(ARGS)
        mktempdir(check_generation)
    else
        dir=abspath(only(ARGS))
        isempty(readdir(mkpath(dir))) || error("Use a fresh guard proof directory")
        check_generation(dir)
    end
end
