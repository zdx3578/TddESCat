using Test,TddESCat

@testset "前像按完整后继与确认组结算，独立时段重新检验阈值" begin
    T=TddESCat
    refs=Dict{String,Any}()
    entries=Dict{String,NamedTuple}()
    agenda=T.RelationAgenda()
    function sample(x,id,menu;level=0)
        n=length(refs)+1
        ref="paid-$n"
        action=Dict("id"=>id)
        before=n==1 ? nothing : "paid-$(n-1)"
        event=Dict{String,Any}("action"=>action,"event_id"=>ref,"completion"=>"confirmed",
            "sequence"=>n,"command_ref"=>T.command_id(n),"before_ref"=>before,"response_blob"=>"blob-$n")
        frame=zeros(UInt8,6,9)
        frame[3:4,x:x+1].=7
        observation=T.PublicObservation("unit-risk","session",[frame],"NOT_FINISHED",level,2,action,menu,false)
        refs[ref]=event
        return entries[ref]=(;event,observation)
    end
    groups=Dict{String,Union{Nothing,String}}()
    outcomes=[1,2,1,2,2]
    for (i,y) in pairs(outcomes)
        before=sample(2,0,[1,2])
        after=sample(3,1,y==1 ? [1,2] : [1,2,3])
        effects=T.observed_effects(before,after)
        T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing)
        groups[after.event["event_id"]]="group-$(min(i,4))"
    end
    ready=sample(3,0,[1,2])
    advanced=sample(3,2,[1,2];level=1)
    T.observe_relations!(agenda,ready,advanced,T.observed_effects(ready,advanced),nothing,NamedTuple[],nothing)
    current=sample(2,0,[1,2])
    obs=current.observation
    sequences=Dict(k=>v["sequence"] for (k,v) in refs)
    cutoff=length(refs)+1
    read=T.receipt_successor_readers(agenda,r->refs[r],e->entries[e["event_id"]],cutoff,1;partitioned=true)
    action=Dict("id"=>1)
    observed=read.successor(obs,action,[0])
    partition=T.successor_partition(observed.groups)
    @test length(partition)==2 && partition[1].frame==partition[2].frame && partition[1].actions!=partition[2].actions
    frequencies=T.successor_frequencies(partition,sequences,groups,cutoff)
    @test frequencies.fit==frequencies.check==[1,1] && length(frequencies.samples)==4
    @test frequencies.weights==Dict(1=>1//2,2=>1//2)
    dup=deepcopy(partition)
    push!(dup[1].sources,first(partition[1].sources))
    @test T.successor_frequencies(dup,sequences,groups,cutoff)==frequencies
    push!(dup[2].sources,first(partition[1].sources))
    @test isnothing(T.successor_frequencies(dup,sequences,groups,cutoff))
    @test isnothing(T.successor_frequencies(partition,sequences,groups,10))
    @test isnothing(T.successor_frequencies(partition,sequences,merge(groups,Dict("paid-4"=>nothing)),cutoff))
    @test isnothing(T.successor_frequencies(partition,sequences,merge(groups,Dict("paid-4"=>"group-1")),cutoff))
    @test isnothing(T.successor_frequencies(partition,sequences,groups,cutoff;invalid=["paid-1"]))
    @test isnothing(T.successor_frequencies([partition;partition[1]],sequences,groups,cutoff))
    knowledge=T.OnlineKnowledge()
    source=T.observed_effects(entries["paid-1"],entries["paid-2"])
    e=only(source.effects)
    start=last(obs.frames)
    anchor=T.anchor(e.before)
    effect=T.EffectModel(:translation,T.MotionShape(collect(T.shape_template(e.before))),nothing,e.values,T.MotionShape(),false)
    colors=T.destination_entry(start,T.MotionBinding(e.before,anchor),Tuple(e.values))
    function method(name,training)
        rule=T.JointMechanism(name,1,[effect],String[],training,[anchor],[(0,0)],sort!(collect(colors)),
            nothing,T.frame_patch(source,start,last(entries["paid-2"].observation.frames),[anchor]))
        guard=T.GuardSearch(T.MotionPredicate[],[training],String[],String[],true,true,1)
        temp=T.OnlineKnowledge()
        push!(temp.active,T.ActiveMechanism(rule,guard,String[],String[]))
        first(T.ranked_public_actions(temp,obs,[0],Dict{T.ConcreteAction,Int}(),0;guard_source="paid-13",
            composing=false,review_successors=true).ranked)
    end
    function make_candidate(ranked)
        original=only(ranked.effect_sources)
        support=original.model.rule.training_event
        branches=[T.qualified_receipt_projection(knowledge.projections,original,obs,action,[0],
            merge(observed,(;g.frame,g.actions,g.sources,partition)),support) for g in observed.groups]
        return merge(original,(;receipt_projection=nothing,receipt_branches=branches))
    end
    ranked=method("walk","paid-2")
    sources=[make_candidate(ranked),make_candidate(method("alias","paid-4"))]
    item=(;ranked...,effect_sources=sources,chosen=first(sources),forecasts=NamedTuple[])
    evidence=(receipt_successors=read.successor,sequence_by_event=sequences,confirmation_groups=groups)
    dist=T.goal_distribution(knowledge,item,obs,[0],evidence)
    @test length(dist.projections)==2 && length(dist.distribution.aliases)==4
    @test dist.weights==frequencies.weights
    @test isnothing(T.goal_distribution(knowledge,item,obs,[1],evidence))
    @test isnothing(T.goal_distribution(knowledge,(;item...,action=Dict("id"=>2)),obs,[0],evidence))
    incomplete=map(c->merge(c,(receipt_branches=c.receipt_branches[1:1],)),sources)
    @test isnothing(T.goal_distribution(knowledge,(;item...,effect_sources=incomplete),obs,[0],evidence))
    duplicate=merge(first(sources),(receipt_branches=[first(sources).receipt_branches;first(first(sources).receipt_branches)],))
    @test isnothing(T.goal_distribution(knowledge,(;item...,effect_sources=[duplicate,last(sources)]),obs,[0],evidence))
    push!(knowledge.dependencies.invalid,"paid-6")
    @test isnothing(T.goal_distribution(knowledge,item,obs,[0],evidence))
    delete!(knowledge.dependencies.invalid,"paid-6")
    condition=(kind=:observed_context,context=T.relation_context(entries["paid-2"].observation))
    terminal=Dict("id"=>2)
    goal=only(g for g in T.public_preparations(agenda,obs,nothing,nothing) if g.condition==condition)
    @test goal.outcome_action==terminal && goal.reads==["paid-11","paid-12"]
    risk=T.probability_preparation(goal)
    answer(g;prepared=dist)=T.projected_preparation(g,item,[0];observation=obs,memory=knowledge.projections,prepared)
    guaranteed=answer(goal)
    w=answer(risk)
    @test !guaranteed.control && w.control && w.quantifier==:probability
    @test risk.definition!=goal.definition && risk.condition.risk.parent==goal.definition
    @test w.preimage.answer.possible==T.proven && w.preimage.answer.guaranteed==T.disproven
    @test w.preimage.answer.probability==T.proven && w.preimage.answer.mass==1//2
    @test w.preimage.weights==[1//2,1//2] && w.preimage.readings==[T.proven,T.disproven]
    @test all(ref->ref in w.reads,["paid-$i" for i in 1:10])
    @test !answer(T.probability_preparation(goal,2//3)).control
    for weights in (nothing,Dict(1=>1//1),Dict(1=>2//1,2=>-1//1),Dict(1=>1//3,2=>1//3),
            Dict(1=>1//1,2=>0//1),Dict(1=>1//2,2=>1//2,3=>0//1))
        unknown=answer(risk;prepared=(;dist...,weights))
        @test !unknown.control && unknown.preimage.answer.mass===nothing
        @test unknown.preimage.answer.possible==T.proven && unknown.preimage.answer.guaranteed==T.disproven
    end
    tiny=big(1)//big(10)^500
    for a in (0//1,tiny,1//2,1//1)
        scope=T.SuccessorScope(Set([1,2]),T.proven,true,Set(["calibration"]);weights=Dict(1=>a,2=>1-a))
        answer0=T.effect_preimage(scope,[1];threshold=tiny)
        @test answer0.mass==a && answer0.probability==(a==0 ? T.disproven : T.proven)
        @test isnothing(T.effect_preimage(scope,[1];threshold=tiny,unread=[2]).mass)
    end
    @test !T.supported_goal_risk(w.preimage.answer,(fit=[1,1],check=[0,1]))
    @test !T.supported_goal_risk(w.preimage.answer,(fit=[2,0],check=[1,1]))
    @test_throws ArgumentError T.probability_preparation(goal,0//1)
    @test isnothing(answer(risk;prepared=(;dist...,projections=reverse(dist.projections))))
    T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(w))))==w || error("Risk changed on recovery")
    decision=(ranked=[item],projected_effect_evidence=evidence)
    offers=T.public_goal_offers([goal],agenda,knowledge,obs,[0],decision,0,(),2;before_ref="paid-13")
    @test any(o->get(o.note,"preparation_query",nothing)==w && o.note["status"]=="ready",offers)
    risk_offer=only(o for o in offers if get(o.note,"preparation_query",nothing)==w)
    use=T.goal_control_use(knowledge.dependencies,risk_offer,obs)
    @test !isnothing(use) && isnothing(use.grant) && use.definition.target.goal==risk.definition
    push!(knowledge.dependencies.invalid,goal.definition)
    @test isnothing(T.goal_control_use(knowledge.dependencies,risk_offer,obs))
    @test !any(o->haskey(o.note,"preparation_query"),
        T.public_goal_offers([goal],agenda,knowledge,obs,[0],decision,0,(),2;before_ref="paid-13"))
    delete!(knowledge.dependencies.invalid,goal.definition)
    @test any(o->get(o.note,"preparation_query",nothing)==guaranteed && o.note["status"]=="experimental",offers)
    baseline=(action=terminal,reason="alternate")
    arbitration=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,conditional=false,
        continuing_contact=false,object_probes=false,goal_offers=offers,qualify_control_uses=true,
        control_index=knowledge.dependencies)
    records=[c for c in arbitration.candidates if hasproperty(c,:preparation_probe)]
    @test length(records)==2 && all(!c.control for c in records)
    @test Set(c.preparation_probe.preimage.quantifier for c in records)==Set((:guaranteed,:probability))
    if haskey(ENV,"TDDE_GOAL_PROBABILITY")
        function public_wire(row)
            x=row.observation
            return (;row.event,response=(;x.game_id,x.guid,x.state,x.levels_completed,x.win_levels,x.available_actions,
                x.full_reset,action_input=x.action,frame=[[collect(r) for r in eachrow(f)] for f in x.frames]))
        end
        candidate=(;action,projected_sources=[(;rule=c.model.rule.id,mechanism=T.active_id(c.model),
            c.expected,bindings=T.program_input.(c.fragments)) for c in sources])
        probes=[(;goal=o.note["goal"],preimage=o.note["preparation_query"],operation=o.note["operation"])
            for o in offers if haskey(o.note,"preparation_query")]
        T.atomic_json(ENV["TDDE_GOAL_PROBABILITY"],(;records=[public_wire(entries["paid-$i"]) for i in 1:13],offers=records,
            groups,candidate,probes,event=(;sequence=cutoff,before_ref="paid-13",action)))
    end
end
