using Test
using TddESCat

const TC = TddESCat

@testset "Input information orders guard work without removing alternatives" begin
    ids=["p1","p2","n1","n2"]
    atoms=sort(TC.MotionPredicate[TC.DestinationColor(UInt8(c)) for c in 1:3];by=TC.predicate_key)
    results=Dict(TC.predicate_key(p)=>values for (p,values) in zip(atoms,(
        [TC.proven,TC.proven,TC.disproven,TC.proven],
        [TC.proven,TC.proven,TC.proven,TC.disproven],
        [TC.proven,TC.proven,TC.disproven,TC.disproven])))
    read=(atom,i)->results[TC.predicate_key(atom)][i]
    population=[(;event=id,before="before-"*id,action=(1,-1,-1),weight=1,old="joint-effect",fine=i,output=i<3)
        for (i,id) in enumerate(ids)]
    options=(;max_atoms=nothing,local_scopes=false,keep_frontier=true)
    ordinary=TC.search_guard_branches(ids,[1,2],[3,4],atoms,read;options...,max_work=1,frontier=nothing)
    preferred=TC.search_guard_branches(ids,[1,2],[3,4],atoms,read;options...,max_work=1,frontier=nothing,
        input_population=population)
    @test ordinary.frontier.queue[2]==BitSet([1])
    @test preferred.frontier.queue[2]==BitSet([3])
    continued=TC.search_guard_branches(ids,[1,2],[3,4],atoms,read;options...,max_work=nothing,frontier=preferred.frontier,
        input_population=population)
    @test continued.complete && Set(Tuple.(continued.frontier.solutions))==Set([(3,),(1,2)])
    info=TC.guard_input_information(population,atoms,read)
    @test last(info.entries).recovered≈log(2)
    @test first(info.entries).recovered<last(info.entries).recovered
    unread=copy(population)
    # The same selected population is retained when a required guard read is missing.
    gap=(atom,i)->i==4 ? TC.unknown_truth : read(atom,i)
    @test all(e->e.status=="unread" && e.missing==["n2"] && isnothing(e.recovered),
        TC.guard_input_information(unread,atoms,gap).entries)
end

@testset "相同真值列共享信息量，保留每个谓词的顺序、未读和越界证据" begin
    population=[(;event="e$i",before="b$i",action=(1,-1,-1),weight=1,old="joint",fine=max(i,2),output=i<=2)
        for i in 1:5]
    yes,no,gap=TC.proven,TC.disproven,TC.unknown_truth
    columns=[[yes,yes,no,no,no],[yes,no,no,no,no],[yes,yes,no,no,gap],[no,no,yes,yes,yes]]
    order=[1,2,1,3,3,4,2,1]
    seen=Tuple{Int,Int}[]
    function observed(p,i)
        push!(seen,(p,i))
        columns[order[p]][i]
    end
    trace=TC.ExecutionTrace("","test",ReentrantLock(),"","",0,0,Dict(),Dict())
    info=Base.ScopedValues.with(TC.ACTIVE_EXECUTION=>trace) do
        TC.guard_input_information(population,eachindex(order),observed)
    end
    @test seen==[(j,i) for j in eachindex(order) for i in eachindex(population)]
    @test getproperty.(info.entries,:position)==collect(eachindex(order))
    @test getproperty.(info.entries,:status)==
        ["measured","condition_outside_fine_input","measured","unread","unread",
         "measured","condition_outside_fine_input","measured"]
    for j in (1,3,6,8)
        rows=[merge(x,(;refined=(x.old,y==yes))) for (x,y) in zip(population,columns[order[j]])]
        @test isequal(info.entries[j].recovered,TC.input_partition_information(rows).recovered)
    end
    @test info.entries[4].missing==info.entries[5].missing==["e5"]
    @test info.entries[4].missing!==info.entries[5].missing
    @test get(trace.counters,"guard_information_profiles",0)==3
    @test get(trace.counters,"guard_information_reuses",0)==3
    @test get(trace.counters,"guard_information_unread",0)==2
    changed=[merge(x,(;output=true)) for x in population]
    @test TC.guard_input_information(changed,[1],observed).entries[1].recovered==0.0
end

@testset "Three-valued guard repair preserves counterexamples" begin
    ids = ["s1", "s2", "b1", "b2"]
    p, q = TC.RecentAction(1), TC.RecentAction(2)
    results = Dict(
        1 => [TC.proven, TC.proven, TC.disproven, TC.unknown_truth],
        2 => [TC.proven, TC.proven, TC.unknown_truth, TC.disproven],
    )
    evaluate = (atom, index) -> results[atom.id][index]
    combined = TC.search_guards(ids, [1, 2], [3, 4], [p, q], evaluate)
    @test combined.feasible
    @test length(combined.atoms) == 2
    @test combined.support == ids[1:2]
    @test combined.excluded == ids[3:4]
    @test combined.complete
    limited = TC.search_guards(ids, [1, 2], [3, 4], [p, q], evaluate; max_work=1)
    @test !limited.feasible && !limited.complete
    results[2][4] = TC.unknown_truth
    unresolved = TC.search_guards(ids, [1, 2], [3, 4], [p, q], evaluate)
    @test !unresolved.feasible && unresolved.unresolved == ids[3:4]
end

@testset "Whole support and actual read boundaries" begin
    frame = fill(UInt8(0), 14, 14)
    frame[6:7, 4:5] .= 2
    support = TC.support_candidates(frame)
    shape = only(filter(shape -> length(shape) == 4, support))
    template = TC.shape_template(shape)
    binding = TC.bind_motion(frame, template)
    @test TC.evaluate_predicate(TC.DestinationColor(0x00), frame, binding, (1, 0), [0]) == TC.proven
    frame[7, 6] = 3
    @test frame[6, 6] == 0
    @test TC.evaluate_predicate(TC.DestinationColor(0x00), frame, binding, (1, 0), [0]) == TC.disproven
    @test TC.evaluate_predicate(TC.DestinationColor(0x00), frame, binding, (12, 0), [0]) == TC.unknown_truth
    samples = [(frame=copy(frame), history=[], effect=TC.unknown_truth),
               (frame=copy(frame), history=[0, 5], effect=TC.proven),
               (frame=copy(frame), history=[0], effect=TC.disproven)]
    q = TC.factor_query(samples, row -> Tuple(vec(row.frame)), row -> row.effect)
    @test q.witness == (samples[2], samples[3])
    @test q.unknown == [samples[1]]
end

@testset "Unpredicted feedback restores a feasible mechanism" begin
    early = fill(UInt8(0), 14, 14)
    early[6:7, 4:5] .= 2
    early[2:3, 10:11] .= 4
    moved = copy(early)
    moved[6:7, 4] .= 0
    moved[6:7, 6] .= 2
    template = TC.shape_template(only(filter(s -> first(s)[3] == 2, TC.support_candidates(early))))
    supported = TC.MotionExample("support", "start-1", 1, early, moved, [0])
    refuted = TC.MotionExample("refute", "start-2", 1, early, early, [0])
    parameter = TC.MotionParameter((1, 0), ["support"], "(vec i1 i0)")
    stale = TC.fit_motion_claim("lib-motion", 1, template, parameter, [supported, refuted])
    @test !stale.guard.feasible
    controller = TC.MotionController(stale, [supported, refuted])
    new_before, new_after = copy(early), copy(moved)
    new_before[2:3, 10:11] .= 7
    new_after[2:3, 10:11] .= 7
    sample = TC.MotionExample("restoring", "start-3", 1, new_before, new_after, [0, 5])
    old = TC.cached_judgment(controller, 1, new_before, "start-3", [0, 5])
    @test old.predicate == TC.unknown_truth
    result = TC.assess_motion!(controller, sample, old)
    @test result.status == "recovered"
    @test result.revision["invalidated"] == ["start-3-action-1"]
    @test result.revision["withdrawn"] == stale.version
    @test controller.claim.guard.feasible
    @test Set(TC.claim_record(controller.claim)["outstanding"]) == Set(["support", "refute"])
    @test TC.cached_judgment(controller, 1, new_before, "start-4", [0, 5]).expected == (1, 0)
    frozen = TC.freeze_motion(controller)
    judgment = TC.cached_judgment(frozen, 1, new_before, "start-4", [0, 5])
    trial = TC.MotionExample("holdout-failure", "start-4", 1, new_before, new_before, [0, 5])
    snapshot = TC.claim_record(frozen.claim)
    @test TC.assess_motion!(frozen, trial, judgment).status == "refuted"
    @test snapshot == TC.claim_record(frozen.claim)
    @test trial.event_id ∉ controller.seen_events
    @test_throws ErrorException TC.assess_motion!(controller, sample, old)
end

@testset "The condition follows the affected role across concrete bindings" begin
    origins = (7,19,31)
    function board(colors)
        scene = fill(0x00,28,44)
        for (x,color) in zip(origins,colors)
            scene[15:16,x+1:x+2] .= 0x02
            scene[7:8,x+3:x+4] .= color
        end
        return scene
    end
    function trial(name,scene,x,dx)
        post = copy(scene)
        post[15:16,x+1:x+2] .= 0x00
        post[15:16,x+1+dx:x+2+dx] .= 0x02
        action = TC.click_action((x,14))
        source = "$(name)-before"
        origin = (event=Dict("event_id"=>source,"before_ref"=>nothing),
            observation=TC.PublicObservation("test","guid",[scene],"NOT_FINISHED",0,1,Dict("id"=>5),[5,6],false))
        response = (event=Dict("event_id"=>name,"before_ref"=>source),
            observation=TC.PublicObservation("test","guid",[post],"NOT_FINISHED",0,1,action,[5,6],false))
        return TC.PublicTrial(TC.motion_example(origin,response;history=[0,5]),action,TC.observed_effects(origin,response))
    end
    left = board((0x03,0x08,0x08))
    right = board((0x08,0x03,0x08))
    known = [trial("left-good",left,origins[1],3),trial("left-bad",left,origins[2],-3),
        trial("right-good",right,origins[2],3),trial("right-bad",right,origins[1],-3)]
    actual = first(known)
    rule = TC.observed_joint_model(actual.effects,actual.sample.before,actual.sample.after)
    outcomes = [TC.evaluate_joint_trial(rule,row).verdict for row in known]
    @test outcomes == [TC.proven,TC.disproven,TC.proven,TC.disproven]
    fitted = TC.fit_joint_condition(rule,known,(;allow_full_frame=true,history_lengths=(1,2)))
    @test fitted.condition.feasible
    @test fitted.condition.support == ["left-good","right-good"]
    @test fitted.condition.excluded == ["left-bad","right-bad"]
    alternatives = only(fitted.condition.atoms)
    @test alternatives isa TC.CompetingGuards
    @test any(a->only(a) isa TC.GapGuard,alternatives.alternatives)
    @test any(a->only(a) isa TC.RelativeComponentColor,alternatives.alternatives)
    # The four observations also admit nearer-pigment hypotheses. Keep
    # the original markers, give both roles identical nearest distances,
    # and ask for two more independent observations with opposite outcomes.
    matched = copy(left)
    for x in origins
        matched[20,x+1] = 0x03
        matched[20,x+2] = 0x08
    end
    probes = [trial("matched-good",matched,origins[1],3),trial("matched-bad",matched,origins[2],-3)]
    @test [TC.evaluate_joint_trial(rule,row).verdict for row in probes] == [TC.proven,TC.disproven]
    fitted = TC.fit_joint_condition(rule,[known;probes],(;allow_full_frame=true,history_lengths=(1,2)))
    @test fitted.condition.feasible
    @test fitted.condition.support == ["left-good","matched-good","right-good"]
    @test fitted.condition.excluded == ["left-bad","right-bad","matched-bad"]
    guard = only(fitted.condition.atoms)
    @test guard isa TC.RelativeComponentColor
    @test guard.offset == (2,-8) && guard.pigment == 0x03
    check(frame) = begin
        groups = TC.public_components(frame)
        TC.candidate_evaluation(fitted,frame,groups,TC.enclosure_pairs(groups),
            TC.click_action((last(origins),14)),[0,5];relative_transfer=true)
    end
    @test check(board((0x08,0x08,0x03))).truth == TC.proven
    @test check(board((0x03,0x03,0x08))).truth == TC.disproven
    @test check(board((0x03,0x03,0x00))).truth == TC.unknown_truth
end

@testset "A joint condition reads its declared effect port" begin
    frame = zeros(UInt8,14,20)
    frame[5:6,4:5] .= 2
    frame[5:6,12:13] .= 3
    frame[4,12] = 6
    shape(x,y) = only(filter(s->TC.anchor(s)==(x,y),TC.public_components(frame)))
    left = (;family=:translation,basis=shape(3,4),expected=(1,0))
    right = (;family=:pigment,basis=shape(11,4),expected=4)
    clause = TC.RelativeComponentColor((0,-1),[(0,0)],6)
    condition = [TC.EffectPortPredicate(2,clause)]
    @test TC.effect_condition_truth(condition,[left,right],frame,[]) == TC.proven
    @test TC.effect_condition_truth(condition,[right,left],frame,[]) != TC.proven
    @test TC.effect_condition_truth(condition,[left],frame,[]) == TC.unknown_truth
    binding = TC.effect_role(right).binding
    source = TC.GuardQueryFrame("receipt-7",frame)
    first_read = TC.guard_context(frame,binding,source)
    @test first_read === TC.guard_context(frame,binding,source)
    @test first_read.context.scope.frame_ref == "receipt-7"
    @test_throws ArgumentError TC.guard_context(copy(frame),binding,source)
    @test TC.guard_context(frame,binding,nothing).context.scope.episode == "hypothetical-frame"
end
