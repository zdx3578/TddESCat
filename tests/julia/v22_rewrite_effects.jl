using Test, TddESCat
const T = TddESCat

# A fixed scene exercises the same measured source, publication, forecast and
# settlement code as typed_construction.jl. No game or synthetic control ticket.
function rewrite_scene(index, distance, marker, residual)
    before = zeros(UInt8, 12, 24)
    x = index==2 ? 4 : 3
    before[5, x:x+1] .= 1
    before[5:7, x+distance] .= marker
    after = copy(before)
    after[5, x:x+1] .= 0
    after[5, x+distance+residual:x+1+distance+residual] .= 1
    id, action = "rewrite-$index", Dict("id"=>1)
    scene(frame, i) = T.PublicObservation("rewrite", "fixed-input", [frame], "NOT_FINISHED", 0, 1,
        Dict("id"=>i), [1], false)
    origin = (event=Dict{String,Any}("event_id"=>id*"-before", "before_ref"=>nothing, "sequence"=>2index-1),
              observation=scene(before, 0))
    result = (event=Dict("event_id"=>id, "before_ref"=>id*"-before", "sequence"=>2index),
              observation=scene(after, 1))
    output = T.observed_effects(origin, result)
    effect = only(e for e in output.effects if e.family==:translation && first(e.before)[3]==1)
    trial = T.PublicTrial(T.motion_example(origin, result; history=[0]), action, output)
    model = T.observed_joint_model(output, before, after)
    example = (;event=id, before_ref=origin.event["event_id"], before, effect, pattern=output.pattern,
        command=action, prior=origin, result, previous_action=0, port=1)
    return (;example, trial, model, origin, result)
end

function rewrite_packet(source)
    o = source.observation
    event = merge(source.event, Dict("action"=>o.action, "completion"=>"confirmed"))
    response = (;o.guid, o.game_id, o.levels_completed, o.win_levels, o.state, o.full_reset, o.available_actions,
        action_input=o.action, frame=[[collect(row) for row in eachrow(f)] for f in o.frames])
    return (;event, response)
end

@testset "分区改写经过发布和恢复后在新输入读取，实测反例独立保留" begin
    examples = [rewrite_scene(i, d, m, m-2) for (i,(d,m)) in enumerate([(3,4),(3,4),(3,6),(5,6)])]
    probes = [rewrite_scene(5,7,6,4), rewrite_scene(6,6,6,3), rewrite_scene(7,8,4,2)]
    limits = (context_radii=(1,2), history_lengths=(0,1), allow_full_frame=false, association=false,
              guard_work=nothing)
    k = T.OnlineKnowledge()
    append!(k.trials, getproperty.(examples, :trial))
    marker = only(g for g in T.public_components(first(examples).example.before) if first(g)[3]==4)
    mktempdir() do dir
        T.register_output_construction!(k, (;ref="rewrite-input"), getproperty.(examples,:example),
            first(examples).model, T.current_learning_library(dir); new_roles=[T.open_role_geometry(marker)])
        task = k.constructions.tasks[only(k.constructions.queue)]
        image = only(T.residual_output_seeds(task.front, :translation))
        observation = T.judge_constructed_output(image, task.front.sources)
        @test length(observation.supported)==length(examples)
        accepted = T.accept_constructed_output!(k, task, (;image, observation), dir, limits)
        release = T.current_learning_library(dir)
        source = only(e for e in release.evidence if e["stable_id"]==accepted.definition)
        partition = source["typed_evidence"]["input_partition"]
        @test partition["rewrite"]["version"]==2
        verify(row) = T.verify_constructed_sources([row], release.signature, release.snapshot.entries)
        @test verify(source)
        for flaw in (:swap, :lost, :withdraw)
            altered = deepcopy(source)
            reader = altered["typed_evidence"]["input_partition"]["rewrite"]["reader"]
            if flaw==:swap
                a,b = reader["rows"][1:2]
                @test a["member"]==b["member"] && a["output"]==b["output"] && a["input"]!=b["input"]
                a["event"], b["event"] = b["event"], a["event"]
            elseif flaw==:lost
                pop!(reader["rows"])
            else
                reader["after_withdrawal"][1] += 1
            end
            @test_throws ErrorException verify(altered)
        end
        @test verify(source)
        restored = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        active = only(m for m in restored.active if m.rule.id==accepted.model)
        uses = map(probes) do r
            before, after = r.example.before, last(r.result.observation.frames)
            groups = T.public_components(before)
            forecast = T.candidate_evaluation(active,before,groups,T.enclosure_pairs(groups),r.example.command,
                [0]; source=r.example.before_ref, components=T.color_components(before))
            claims = T.frozen_effect_queries(active,forecast,before,[0],T.relation_context(r.origin.observation),
                Dict(); source=r.example.before_ref,transients=nothing,components=T.color_components(before),
                action=r.example.command, output_domain=T.trial_domain(r.origin.observation), typed_control_sources=true)
            group = (;choice=(model=active.rule, fragments=forecast.fragments),claims)
            frozen = T.freeze_effect_values!(Dict{String,Any}(),[group])
            boundary = T.receipt_query_boundary(r.origin.observation,r.result.observation)
            checks = T.settle_effect_queries!(restored,[group],after,r.trial.effects,T.public_components(after);
                boundary, before_frame=before, sequence=r.result.event["sequence"], learn=false)
            @test any(q->hasproperty(q,:qualification_origin), claims)
            return (;event=r.example.event, claims, frozen, checks)
        end
        @test [first(u.checks).status for u in uses]==[:supported,:refuted,:supported]
        target = isempty(ARGS) ? get(ENV, "TDDE_REWRITE_EFFECTS", nothing) : only(ARGS)
        if !isnothing(target)
            packets = [rewrite_packet(p) for r in [examples;probes] for p in (r.origin,r.result)]
            publication = (;release.signature, entries=release.snapshot.entries, evidence=release.evidence)
            T.atomic_json(target, (;publication, packets, uses))
        end
    end
end
