using Test, TddESCat
const T = TddESCat

@testset "点击程序按画面共享前缀并完整保留格点和有向偏移" begin
    for n in (1,2,4,8)
        image=repeat(UInt8[0 0 1; 0 2 1; 2 2 1];inner=(n,n))
        groups=T.public_components(image)
        cache=IdDict{T.MotionShape,NamedTuple}()
        for group in groups, (x,y,_) in group
            @test T.transition_binding(T.click_action((x,y)),groups,cache)==
                T.transition_binding(T.click_action((x,y)),groups)
        end
        @test length(cache)==length(groups)
    end
end

function screen(frame,action;level=0,state="NOT_FINISHED")
    T.PublicObservation("public","session",[frame],state,level,4,action,[3,6],nothing)
end
function entry(id,parent,obs)
    response=T.content_hash(codeunits(T.JSON.json(obs)))
    return (event=Dict("event_id"=>id,"before_ref"=>parent,"response_blob"=>response),observation=obs)
end
components(obs) = T.public_components(last(obs.frames))
trial_for(proposal,key) = isnothing(proposal) ? nothing : findfirst(t->t.key==key,proposal.transitions)
click(x,y) = Dict("id"=>6,"x"=>x,"y"=>y)

function record!(agenda,before,after,proposal=nothing)
    effects = T.observed_effects(before,after)
    groups=components(before.observation)
    frozen=isnothing(proposal) ? nothing :
        T.bind_transition_trials(agenda,proposal,before.observation,effects.action,groups;before_ref=before.event["event_id"])
    return T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],frozen;
        groups,after_groups=components(after.observation))
end

function bars(width;offset=0,noise=false)
    frame = zeros(UInt8,28,40)
    frame[5:7,6+offset:5+offset+width] .= 3
    frame[19:21,3+offset:5+offset] .= 4
    noise && (frame[24,30]=7)
    return frame
end

@testset "A local boundary can be tested and refuted independently of unrelated pixels" begin
    agenda = T.RelationAgenda()
    action = click(3,19)
    base = entry("a",nothing,screen(bars(3),Dict("id"=>0)))
    first = entry("b","a",screen(bars(5;noise=true),action))
    learning = record!(agenda,base,first)
    @test !isempty(learning.transition_observations)
    @test !isempty(T.JSON.json(learning.transition_observations))
    obs = first.observation
    ranked = [(;action=Dict("id"=>3),rank=(1,0),reason="coverage")]
    decision = (;ranked,groups=components(obs))
    proposal = T.relation_experiment(agenda,obs,decision,nothing,T.relation_context(obs))
    @test proposal.intent==:test_endpoint_transform
    arbitrate(service)=T.task_arbitration(only(ranked),nothing,nothing,nothing,nothing;endpoint=proposal,
        program=false,continuing_contact=false,conditional=false,object_probes=true,service)
    service=T.ServiceRound()
    question=only(p for p in arbitrate(service).candidates if p.source==:endpoint)
    @test question.action==action && question.ready && question.separation>0
    push!(service.remaining,question.question)
    arb=arbitrate(service)
    @test arb.choice.question==question.question && arb.choice.action==action
    frozen=T.bind_transition_trials(agenda,proposal,obs,action,components(obs);before_ref="b")
    task = T.relation_task_record(frozen)
    prediction = T.relation_prediction((;before_ref="b"),frozen,nothing,task)
    @test length(proposal.transitions) == 3
    @test proposal.separation > 0
    key=only(t.key for t in proposal.transitions if t.expected.box==(5,4,11,6))
    expected = prediction.payload["predicted_values"]["endpoint-" * key]
    @test expected.box==(5,4,11,6)
    @test Set(prediction.payload["event_reads"])==Set(["a","b"])
    second = entry("c","b",screen(bars(7),action))
    feedback = record!(agenda,first,second,proposal).feedback
    @test feedback.result == :distinguished
    @test only(t for t in feedback.transition_checks if t.key==key).status == :established

    shifted = screen(bars(4;offset=4),action)
    shifted_action = click(7,19)
    transfer = T.bind_transition_trials(agenda,nothing,shifted,shifted_action,components(shifted))
    @test only(t for t in transfer.transitions if t.key==key).expected.box==(9,4,14,6)
    @test isnothing(T.bind_transition_trials(agenda,nothing,shifted,click(25,15),components(shifted)))
    # A no-op in the novel binding contradicts the proposed growth.
    wrong = entry("e","d",screen(bars(4;offset=4),shifted_action))
    negative = record!(agenda,entry("d",nothing,shifted),wrong,transfer)
    @test only(t for t in negative.feedback.transition_checks if t.key==key).status==:refuted
    @test isnothing(trial_for(T.bind_transition_trials(agenda,nothing,shifted,shifted_action,components(shifted)),key))
    @test isnothing(T.bind_transition_trials(agenda,nothing,screen(bars(8),action),action,
        components(screen(bars(8),action))))
    @test !isnothing(T.bind_transition_trials(agenda,nothing,base.observation,action,components(base.observation)))

    # At the same input length, a different remote context can retain its own positive witness.
    other = screen(bars(4;offset=4,noise=true),shifted_action)
    good = entry("g","f",screen(bars(6;offset=4,noise=true),shifted_action))
    record!(agenda,entry("f",nothing,other),good)
    restricted = T.bind_transition_trials(agenda,nothing,other,shifted_action,components(other))
    recovered=only(t for t in restricted.transitions if t.key==key)
    @test recovered.scope == :observed_context
    @test Set(["e","g"]) ⊆ Set(recovered.reads)
    @test isnothing(trial_for(T.bind_transition_trials(agenda,nothing,shifted,shifted_action,components(shifted)),key))

    joined = bars(3)
    joined[5:7,10:11] .= 3
    before = T.EndpointView(joined,T.public_components(joined))
    after = T.EndpointView(bars(6),T.public_components(bars(6)))
    @test isempty(T.edge_examples(before,after,(0,0)))
end

function slots(colors)
    frame = zeros(UInt8,30,30)
    for ((x,y),color) in zip([(3,3),(7,17),(14,10),(23,6)],colors)
        frame[y:y+1,x:x+2] .= color
    end
    return frame
end

@testset "Learn an arbitrary permutation with repeated colors and retain uncertainty" begin
    agenda = T.RelationAgenda()
    action = Dict("id"=>3)
    reorder(c) = c[[3,4,1,2]]
    function trial(colors,ref;terminal=false,wrong=false)
        current = screen(slots(colors),action)
        proposal = T.bind_transition_trials(agenda,nothing,current,action,components(current))
        next = screen(slots(wrong ? colors : reorder(colors)),action;
            level=terminal ? 1 : 0,state=terminal ? "WIN" : "NOT_FINISHED")
        result = record!(agenda,entry(ref*"a",nothing,current),entry(ref*"b",ref*"a",next),proposal)
        return (;proposal,result)
    end
    @test isnothing(trial([1,1,2,3],"first").proposal)
    partial = trial([4,6,8,7],"second")
    claim = only(partial.proposal.transitions).expected
    @test claim.total==4 && claim.colors==[8,7]
    phase=only(partial.result.feedback.transition_checks)
    @test phase.status==:unresolved
    @test count(q->q.observable && q.agreement==:established,phase.queries)==2
    heldout = trial([9,1,3,6],"third")
    @test only(heldout.proposal.transitions).expected.colors==[3,6,9,1]
    @test heldout.result.feedback.result==:established
    @test trial([2,4,5,9],"terminal";terminal=true).result.feedback.result==:unresolved
    @test trial([2,4,5,9],"counter";wrong=true).result.feedback.result==:refuted
    @test isnothing(trial([2,4,5,9],"withdrawn";wrong=true).proposal)
end

@testset "No-op or counterexample can separate repeated slot colors" begin
    agenda = T.RelationAgenda()
    action = Dict("id"=>3)
    function observe(colors,output,ref)
        obs = screen(slots(colors),action)
        test = T.bind_transition_trials(agenda,nothing,obs,action,components(obs))
        return record!(agenda,entry(ref*"a",nothing,obs),entry(ref*"b",ref*"a",
            screen(slots(output),action)),test)
    end
    observe([1,1,2,2],[2,2,1,1],"training")
    check = only(observe([4,5,6,7],[4,5,6,7],"no-op").feedback.transition_checks)
    @test check.query_status==:unresolved && check.status==:refuted
    obs = screen(slots([4,5,6,7]),action)
    @test isnothing(T.bind_transition_trials(agenda,nothing,obs,action,components(obs)))
end

@testset "Ordered intermediate displacement and restoration constitute one experiment" begin
    action = click(3,19)
    agenda = T.RelationAgenda()
    function animated(widths; level=0)
        T.PublicObservation("public","session",bars.(widths),"NOT_FINISHED",level,4,action,[3,6],nothing)
    end
    base = entry("base",nothing,animated([3]))
    first = entry("first","base",animated([5,5,3]))
    result = record!(agenda,base,first)
    learned = sort!([row for row in result.transition_observations if row.phase==2 &&
        row.rule isa T.EdgeExpression];by=r->r.key)
    @test !isempty(learned) && all(row->row.reads==["base","first"],learned)
    key=Base.first(learned).key
    tested(rows)=only(row for row in rows if row.key==key)
    obs = first.observation
    proposal = T.transition_experiment(agenda,obs,(;groups=components(obs),ranked=[]),T.relation_context(obs))
    @test proposal.action == action && tested(proposal.transitions).expected.frame_index == 1
    ok = entry("ok","first",animated([5,5,3]))
    measured = tested(record!(agenda,first,ok,proposal).feedback.transition_checks)
    @test measured.status == :established && only(q.agreement for q in measured.queries if q.window==:recovery)==:established
    short = entry("short","ok",animated([3]))
    unanswered = tested(record!(agenda,ok,short,proposal).feedback.transition_checks)
    @test unanswered.status == :unresolved
    @test only(q.observation_reason for q in unanswered.queries if q.window==:indexed)==:missing_phase
    unrestored = animated([6,6,3])
    last(unrestored.frames)[5:7,6:8].=8
    wrong = entry("wrong","short",unrestored)
    contradicted = tested(record!(agenda,short,wrong,proposal).feedback.transition_checks)
    @test contradicted.status == :refuted && only(q.agreement for q in contradicted.queries if q.window==:recovery)==:refuted
    later = T.bind_transition_trials(agenda,nothing,obs,action,components(obs))
    @test isnothing(later) || all(t->t.key != key,later.transitions)
    @test isempty(record!(T.RelationAgenda(),base,entry("advance","base",animated([5,3];level=1))).transition_observations)
end

@testset "Counterexamples qualify a transferable condition on the affected boundary" begin
    agenda = T.RelationAgenda()
    action = click(3,19)
    function run!(a,b,mark,id)
        obs = screen(bars(a;noise=mark),action)
        next = screen(bars(b;noise=mark),action)
        proposal = T.bind_transition_trials(agenda,nothing,obs,action,components(obs))
        result = record!(agenda,entry(id*"a",nothing,obs),entry(id*"b",id*"a",next),proposal)
        return (;proposal,result)
    end
    initial=run!(3,5,true,"first")
    key=only(row.key for row in initial.result.transition_observations if row.rule isa T.EdgeExpression &&
        row.rule.expression isa T.ScalarProgram && T.scalar_value(row.rule.expression,0)==2 &&
        T.scalar_value(row.rule.expression,1)==3)
    matching(rows)=only(row for row in rows if row.key==key)
    @test matching(run!(5,7,true,"second").result.feedback.transition_checks).status==:established
    actual=matching(run!(3,3,false,"negative").result.feedback.transition_checks)
    @test actual.status==:refuted && hasproperty(actual,:revision)
    fit=T.fit_revised_endpoint!(agenda.transitions,key,"negativeb",()->nothing)
    @test fit.status=="finite_scope_evaluated"

    positive=screen(bars(9;noise=true),action)
    negative=screen(bars(9),action)
    positive_proposal=T.bind_transition_trials(agenda,nothing,positive,action,components(positive))
    scoped=matching(positive_proposal.transitions)
    @test scoped.scope==:inferred_context && scoped.expected.box==(5,4,15,6)
    @test Set(["firsta","firstb","seconda","secondb","negativea","negativeb"]) ⊆ Set(scoped.reads)
    measured=matching(run!(9,9,false,"same-binding-negative").result.feedback.transition_checks)
    @test measured.status==:refuted && hasproperty(measured,:revision)
    @test T.fit_revised_endpoint!(agenda.transitions,key,"same-binding-negativeb",()->nothing).status=="finite_scope_evaluated"
    negative_proposal=T.bind_transition_trials(agenda,nothing,negative,action,components(negative))
    @test isnothing(negative_proposal) || all(t->t.key!=key || !t.supported_here,negative_proposal.transitions)
    new=matching(run!(9,9,true,"counter").result.feedback.transition_checks)
    @test new.status==:refuted && hasproperty(new,:revision)
    after=T.bind_transition_trials(agenda,nothing,positive,action,components(positive))
    @test isnothing(after) || all(t->t.key!=key || !t.supported_here,after.transitions)
end

@testset "The first response frame uses the confirmed predecessor within its scene" begin
    a = bars(3)
    b = copy(a)
    b[18,30] = 12
    act = click(3,19)
    observation(frames,action,level) = T.PublicObservation("public","session",frames,"NOT_FINISHED",level,4,action,[3,6],nothing)
    event(id,parent,o) = (;event=Dict("event_id"=>id,"before_ref"=>parent,"completion"=>"confirmed",
        "frame_count"=>length(o.frames)),observation=o)
    prev = event("pre",nothing,observation([a],act,0))
    for (action,level,expected) in ((act,0,Set(UInt8[12])),(act,1,Set{UInt8}()),(Dict("id"=>0),0,Set{UInt8}()))
        reply = event("reply","pre",observation([b,a],action,level))
        regions = T.receipt_regions(reply;previous=prev)
        @test regions.transients == expected
        @test isequal(first(regions.differences),isempty(expected) ? nothing : 1)
        @test length(regions.frames) == 2
    end
    k = T.OnlineKnowledge()
    limits = (;)
    T.activate_trial_domain!(k,prev.observation,limits)
    source = k.trials
    T.activate_trial_domain!(k,observation([a],act,1),limits)
    @test k.trials !== source && k.trial_archive[T.trial_domain(prev.observation)] === source
    T.activate_trial_domain!(k,prev.observation,limits)
    @test k.trials === source
end
