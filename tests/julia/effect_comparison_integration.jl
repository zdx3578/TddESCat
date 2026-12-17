using TddESCat, Test
const C = TddESCat
const A = Dict("id"=>6,"x"=>1,"y"=>1)
const MOVE = Dict("id"=>2)
function board(width; switch=0)
    f = zeros(UInt8,12,16)
    f[2,2] = f[2,10] = 4
    f[5,3:2+width] .= 3
    f[9,14] = switch
    f
end
function receipt(i,frames,action=A; available=[2,6],state="NOT_FINISHED",level=0)
    obs = C.PublicObservation("test","session",frames,state,level,4,action,available,nothing)
    (;event=Dict("event_id"=>"e$i","before_ref"=>"e$(i-1)","response_blob"=>C.content_hash(C.JSON.json(frames))),observation=obs)
end
groups(e) = C.public_components(last(e.observation.frames))
function confirmation_token(m)
    series = m.pending
    isnothing(series) && return nothing
    return (;origin=series.reads[2],action=C.concrete_action(series.action),
        ordinal=length(series.judgments)+1)
end
choose(m,e) = C.next_effect_comparison(m,e.observation,groups(e);
    context=C.relation_context(e.observation),confirmation=confirmation_token(m))
# This fixture supplies the lifecycle ticket above and closes its two-repeat
# study even for negative responses. Completion alone never grants transfer.
study_done(p)=!isnothing(p) && p.stage==:repeat && p.ordinal==2
settle(m,a,b,p=nothing;remaining=10) = C.settle_effect_comparison!(m,a,b,p;
    remaining,confirmation_done=study_done(p),context=C.relation_context(a.observation))

@testset "Two receipts before changing a condition or binding" begin
    m = C.EffectComparisons()
    a,b,c,d = [receipt(i,[board(i)]) for i in 1:4]
    @test settle(m,a,b).status == :pending
    for (n,left,right) in [(1,b,c),(2,c,d)]
        p = choose(m,left)
        @test p.stage == :repeat && p.ordinal == n && p.action == A
        @test choose(m,left).ordinal == n
        item = (;action=MOVE,reason="program")
        unowned = C.task_arbitration(item,nothing,nothing,nothing,nothing;
            program=true,continuing_contact=false,conditional=false,object_probes=true,comparison=p)
        @test unowned.choice.action == MOVE
        arbitration = C.task_arbitration(item,nothing,nothing,nothing,nothing;
            program=true,continuing_contact=false,conditional=false,object_probes=true,
            comparison=p,confirmation=confirmation_token(m))
        @test arbitration.choice.source == :repeat_confirmation && arbitration.choice.action == A
        @test arbitration.without_comparison.action == A
        observed = settle(m,left,right,p)
        @test observed.verdict == :same_displaced
        @test observed.status == (n == 1 ? :pending : :completed)
    end
    @test isnothing(m.pending) && length(m.completed) == 1
    @test isnothing(choose(m,d))
    # Same click and source picture plus one remote visible switch.
    x = receipt(5,[board(1;switch=7)])
    p = choose(m,x)
    @test p.stage == :one_condition && p.condition.pixels == 1 && p.action == A
    @test C.comparison_record(p,x.observation).reads == ["e1","e2","e3","e4"]
    for (n,width) in enumerate(2:4)
        y = receipt(5+n,[board(width;switch=7)])
        @test settle(m,x,y,p).verdict in (:same_at_origin,:same_displaced)
        x=y
        p=choose(m,x)
    end
    restored=receipt(9,[board(1;switch=7)])
    transfer=choose(m,restored)
    @test transfer.stage == :other_binding && transfer.action == Dict("id"=>6,"x"=>9,"y"=>1)
    @test "e2" in C.comparison_record(transfer,restored.observation).reads
    # The original remote target changing under a different click is a fixed
    # response. Rebinding the affected role would have shifted the change by 8.
    outcome=settle(m,restored,receipt(10,[board(2;switch=7)],transfer.action),transfer)
    @test outcome.verdict == :same_fixed_response && outcome.status == :pending
end

@testset "Changed, reversed, unchanged and truncated trials" begin
    m=C.EffectComparisons()
    a,b=receipt(1,[board(1)],MOVE),receipt(2,[board(2),board(1)],MOVE)
    @test settle(m,a,b).status == :pending
    c=receipt(3,[board(1)],MOVE)
    @test settle(m,b,c,choose(m,b)).verdict == :no_change
    d=receipt(4,[board(2)],MOVE)
    pending=deepcopy(m)
    decision=C.settle_effect_comparison!(pending,c,d,choose(pending,c);remaining=10,
        context=C.relation_context(c.observation))
    @test decision.status==:pending && !isnothing(pending.pending) && isempty(pending.completed)
    result=settle(m,c,d,choose(m,c))
    @test result.status == :completed && result.judgments == [:no_change,:different]
    @test isnothing(m.pending)
    @test settle(m,d,receipt(5,[board(2)],MOVE)).status == :no_change
    @test settle(m,a,b;remaining=0).status == :budget_exhausted && isnothing(m.pending)
    lost=receipt(2,[board(2)],MOVE;available=[6])
    @test settle(m,a,lost).status == :action_unavailable && isnothing(m.pending)
    settle(m,a,b)
    ended=deepcopy(m)
    terminal=receipt(3,[board(3)],MOVE;state="GAME_OVER")
    @test settle(ended,b,terminal,choose(ended,b)).status==:terminal_observation && isnothing(ended.pending)
    @test length(ended.completed)==1
    win=receipt(3,[board(3)],MOVE;state="WIN",level=4)
    @test settle(m,b,win,choose(m,b)).status == :scene_boundary && isnothing(m.pending)
    @test isempty(m.completed)
    @test settle(m,a,receipt(2,[board(1)],MOVE;available=[2])).status == :pending
    @test choose(m,a).action == MOVE
end

@testset "Only one separate external change qualifies" begin
    m=C.EffectComparisons()
    es=[receipt(i,[board(i)]) for i in 1:4]
    for i in 1:3
        settle(m,es[i],es[i+1],choose(m,es[i]))
    end
    s=only(m.completed)
    remote=board(1)
    remote[8:9,9] .= 1
    old=copy(s.frame)
    old[8:9,9] .= 5
    setfield!(s,:frame,old)
    o=receipt(7,[remote])
    @test choose(m,o).condition.pixels==2
    remote[10,14]=2
    @test isnothing(choose(m,o))
    remote=copy(old);remote[5,4]=9
    @test isnothing(choose(m,receipt(8,[remote])))
end

@testset "A local growth prediction survives unrelated pixel changes in both repeats" begin
    m=C.EffectComparisons()
    agenda=C.RelationAgenda()
    frames=[board(i) for i in 1:4]
    frames[2][12,3]=7
    frames[3][11,7]=6
    frames[4][10,10]=8
    es=[receipt(i,[f]) for (i,f) in enumerate(frames)]
    for i in 1:3
        left,right=es[i],es[i+1]
        compare=choose(m,left)
        task=C.bind_transition_trials(agenda,nothing,left.observation,A,groups(left);before_ref=left.event["event_id"])
        observed=C.observe_relations!(agenda,left,right,C.observed_effects(left,right),nothing,NamedTuple[],
            task;confirmation_group=right.event["event_id"],groups=groups(left),after_groups=groups(right))
        checks=C.comparison_local_checks(task,observed)
        feedback=C.settle_effect_comparison!(m,left,right,compare;context=C.relation_context(left.observation),
            remaining=9,confirmation_done=study_done(compare),local_checks=checks)
        if i==3
            @test feedback.judgments == [:different,:different]
            @test !isempty(feedback.twice_supported_local)
            rules=[agenda.transitions.candidates[k].rule for k in feedback.twice_supported_local]
            # An equivalent learned expression must move the same edge by
            # exactly one on every observed width and on the next width.
            function grows(r)
                r isa C.EdgeTransform && r.color==3 || return false
                for entry in es
                    view=C.EndpointView(last(entry.observation.frames),groups(entry))
                    input=C.endpoint_input(r,view,(1,1))
                    !isnothing(input) && C.edge_value(r,input)==input[r.edge]+1 || return false
                end
                return true
            end
            @test any(grows,rules)
        end
    end
end

@testset "A controlled exception predicts no change until refuted; transfer checks the predicted displacement" begin
    for permitted in (false,true)
        memory=C.EffectComparisons()
        es=[receipt(i,[board(i)]) for i in 1:4]
        for i in 1:3
            settle(memory,es[i],es[i+1],choose(memory,es[i]))
        end
        left=receipt(5,[board(1;switch=6)])
        p=choose(memory,left)
        @test p.stage==:one_condition
        if !permitted
            feedback=settle(memory,left,receipt(6,[board(1;switch=6)]),p)
            @test feedback.verdict==:no_change && !isnothing(memory.pending)
            @test isnothing(C.controlled_response(memory,left.observation,A))
            for i in 6:7
                here=receipt(i,[board(1;switch=6)])
                again=choose(memory,here)
                @test again.stage==:repeat && !C.expected_comparison(again).changed
                @test settle(memory,here,receipt(i+1,[board(1;switch=6)]),again).verdict==:same_no_change
            end
            original=C.controlled_response(memory,es[1].observation,A)
            variant=C.controlled_response(memory,left.observation,A)
            @test original.expected.changed && !variant.expected.changed && variant.distinct
            altered=board(1;switch=6);altered[7,7]=3
            @test isnothing(C.controlled_response(memory,receipt(9,[altered]).observation,A))
            unexpected=receipt(9,[board(2;switch=6)])
            rev=C.settle_effect_comparison!(memory,receipt(8,[board(1;switch=6)]),unexpected,nothing;
                remaining=7,context=C.relation_context(left.observation),conditional=variant)
            @test rev.conditional_result.verdict==:different
            @test isnothing(C.controlled_response(memory,left.observation,A))
            @test isnothing(C.controlled_response(memory,es[1].observation,A))
            continue
        end
        for i in 2:4
            right=receipt(i+4,[board(i;switch=6)])
            settle(memory,left,right,p)
            left=right
            p=choose(memory,left)
        end
        restored=receipt(9,[board(1;switch=6)])
        transfer=choose(memory,restored)
        @test transfer.stage==:other_binding
        actual=board(1;switch=6)
        actual[5,12]=3   # Original added pixel at (3,4), clicked binding shifted by (8,0).
        checked=settle(memory,restored,receipt(10,[actual],transfer.action),transfer)
        @test checked.verdict==:matches_rebound
        @test choose(memory,receipt(10,[actual],transfer.action)).action==transfer.action
    end
end

@testset "A non-coordinate action predicts opposite edge changes under one visible condition" begin
    m = C.EffectComparisons()
    action = Dict("id"=>3)
    sample(n,width,switch) = receipt(n,[board(width;switch)],action;available=[3,6])
    grow = [sample(i+1,4+i,0) for i in 0:3]
    shrink = [sample(i+5,4-i,6) for i in 0:3]
    for (index,trial) in enumerate((grow,shrink))
        for i in 1:3
            proposal = choose(m,trial[i])
            if index == 2 && i == 1
                @test proposal.stage == :one_condition && proposal.action == action
                @test proposal.condition.pixels == 1
            end
            settle(m,trial[i],trial[i+1],proposal)
        end
    end
    for (index,trial) in enumerate((grow,shrink))
        model = C.controlled_response(m,first(trial).observation,action)
        observed,_ = C.confirmation_response(trial[1].observation,trial[2].observation)
        @test model.distinct && model.expected == merge(observed,(window=:ordered,))
        @test model.branch == (index == 1 ? :original : :variant)
        @test C.controlled_response(m,first(trial).observation,Dict("id"=>6,"x"=>1,"y"=>1)) === nothing
    end
end


@testset "Equally small contrasts use the reliability of the actual source effect" begin
    memory = C.EffectComparisons()
    run(n,width,id;switch=0) = receipt(n,[board(width;switch)],Dict("id"=>id);available=[1,2])
    for (start,id,widths) in [(1,1,[1,2,2,1]),(5,2,[1,2,3,4])]
        events = [run(start+i-1,width,id) for (i,width) in enumerate(widths)]
        for i in 1:3
            proposal = i == 1 ? nothing : choose(memory,events[i])
            feedback = settle(memory,events[i],events[i+1],proposal)
            if i == 1
                @test feedback.confidence.response.grade == :seed_only
                @test isempty(feedback.confidence.repeat_events)
            else
                @test feedback.confidence.repeat_events == ["e$(start+j)" for j in 2:i]
                @test feedback.confidence.origin == events[2].event["event_id"]
                if id == 2
                    @test feedback.confidence.response.grade == (i == 2 ? :supported_once : :supported_twice)
                else
                    @test feedback.confidence.response.grade == :refuted
                end
            end
        end
    end
    left = run(9,1,1;switch=6)
    proposed = choose(memory,left)
    @test proposed.stage == :one_condition && proposed.condition.pixels == 1
    @test proposed.action == Dict("id"=>2)
    @test C.comparison_record(proposed,left.observation).source_confidence.response.grade == :supported_twice
end

@testset "Local repetition evidence preserves versions, missing predictions, and refutations" begin
    for (v2,status,expected) in (("v1",:supported,:supported_twice),("v1",:refuted,:mixed),
                                 ("v1",:unresolved,:supported_once),("v2",:supported,:supported_once))
        memory = C.EffectComparisons()
        samples = [receipt(i,[board(i)]) for i in 1:4]
        for i in 1:3
            p = choose(memory,samples[i])
            version = i == 3 ? v2 : "v1"
            outcome = i == 3 ? status : :supported
            checks = (;witnessed=["edge"],matched=outcome==:supported ? Set(["edge"]) : Set{String}(),
                outcomes=Dict(("edge",version)=>outcome))
            before = isnothing(p) ? nothing : C.comparison_record(p,samples[i].observation)
            result = C.settle_effect_comparison!(memory,samples[i],samples[i+1],p;remaining=10,context="ctx",local_checks=checks)
            if i == 3
                @test only(before.source_confidence.contracts).grade == :supported_once
                @test before.source_confidence.repeat_events == ["e3"]
                original = only(filter(r->r.version=="v1",result.confidence.contracts))
                @test original.grade == expected
                @test ("edge" in result.twice_supported_local) == (expected == :supported_twice)
                @test length(result.confidence.contracts) == (v2=="v2" ? 2 : 1)
            end
        end
    end
end

@testset "A local effect only licenses a transfer experiment under its tested version" begin
    for variant_version in ("old","new")
        m = C.EffectComparisons()
        for (start,sw,version) in [(1,0,"old"),(5,6,variant_version)]
            steps = [board(i;switch=sw) for i in 1:4]
            for i in 2:4
                steps[i][10,i+1]=UInt8(i)
            end
            for i in 1:3
                here,after = receipt(start+i-1,[steps[i]]),receipt(start+i,[steps[i+1]])
                p = choose(m,here)
                checks = (;witnessed=["edge"],matched=Set(["edge"]),outcomes=Dict(("edge",version)=>:supported))
                C.settle_effect_comparison!(m,here,after,p;remaining=7,
                    context=C.relation_context(here.observation),confirmation_done=study_done(p),local_checks=checks)
            end
        end
        p = choose(m,receipt(9,[board(1;switch=6)]))
        @test (!isnothing(p) && p.stage == :other_binding) == (variant_version == "old")
    end
end

@testset "隔离动作的可见变化不能留下一项永远没有确认组的复试" begin
    memory=C.EffectComparisons()
    left=receipt(1,[board(1)],MOVE;available=[2,7])
    middle=receipt(2,[board(2)],Dict("id"=>7);available=[2,7])
    right=receipt(3,[board(3)],MOVE;available=[2,7])
    actual=C.settle_effect_comparison!(memory,left,middle,nothing;remaining=3,context="isolated")
    @test actual.status==:isolated_observation && actual.actual.changed
    @test isnothing(memory.pending) && isempty(memory.completed)
    following=C.settle_effect_comparison!(memory,middle,right,nothing;remaining=2,context="ordinary")
    @test following.status==:pending && following.seed=="e3"
    @test_throws ErrorException C.settle_effect_comparison!(memory,right,middle,nothing;remaining=1,context="blocked")
end
