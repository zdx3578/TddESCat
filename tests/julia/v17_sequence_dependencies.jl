using TddESCat
using Test

const T = TddESCat

function scene(move, color, marker=30, cover=20)
    frame = fill(0x00,14,42)
    frame[3:4,move:move+1] .= 0x03
    frame[8:9,marker:marker+1] .= color
    frame[8:9,cover:cover+1] .= 0x09
    return frame
end

function record(frame,step;action=step == 0 ? 0 : 1,frames=[frame])
    id = "sequence-$step"
    observation = T.PublicObservation("sequence-property","constructed-sequence",frames,"NOT_FINISHED",
        0,1,Dict("id"=>action),[1,2,3],false)
    event = Dict("event_id"=>id,"before_ref"=>step == 0 ? nothing : "sequence-$(step-1)",
        "sequence"=>step+1,"response_blob"=>"frame-$step")
    return (;event,observation)
end

# Model an unimplemented effect interpretation while keeping all public
# frame differences from the original mathematical test input.
function leave_unresolved(output,family)
    omitted = filter(e->e.family == family,output.effects)
    @test !isempty(omitted)
    accepted = [e for e in output.effects if e.family != family]
    residual = sort!(unique!([output.residual; [p for e in omitted for p in e.changed]]))
    return T.PublicEffects(output.event_id,output.before_id,output.action,output.frame_before,output.frame_after,
        accepted,residual,output.alternatives,output.public_delta,output.complete,output.candidate_roles,
        output.live_meters,output.uncertain_meters,output.pattern)
end

function observed_sequence(records)
    return T.replay_effects!(Dict{String,T.PublicEffects}(),[records])
end

function dependency_at(corpus,step)
    return filter(o->o["reason"]=="suffix_read_unresolved" && o["event_ref"]=="sequence-$step",
        corpus.obligations)
end

@testset "An ordinary step can inherit an unresolved source across a window" begin
    frames = [scene(2+2*step,step < 4 ? 0x05 : 0x06,step < 6 ? 30 : 32) for step in 0:7]
    records = [record(frame,step) for (step,frame) in zip(0:7,frames)]
    observations = observed_sequence(records)
    observations["sequence-4"] = leave_unresolved(observations["sequence-4"],:pigment)
    first_window = T.compile_sequence_corpus([records[1:6]];observations,close_revisits=true)
    @test isempty(dependency_at(first_window,5))
    full = T.compile_sequence_corpus([records];observations,close_revisits=true)
    @test only(dependency_at(full,6))["dependency_events"] == ["sequence-4"]
    @test only(dependency_at(full,6))["dependency_event"] == "sequence-4"
    @test all(!("sequence-6" in scope["events"]) for scope in full.scopes)
    @test isempty(full.dependency_discharges)
    @test full.scopes[1]["events"] == first_window.scopes[1]["events"]

    # A same-coordinate residue supplies a second source rather than
    # replacing the first. The step that reads it must account for both.
    repeat = copy(frames)
    repeat[6] = scene(12,0x07)
    repeat[7] = scene(14,0x07,32)
    repeated = [record(frame,step) for (step,frame) in zip(0:7,repeat)]
    inputs = observed_sequence(repeated)
    for step in (4,5)
        inputs["sequence-$step"] = leave_unresolved(inputs["sequence-$step"],:pigment)
    end
    corpus = T.compile_sequence_corpus([repeated];observations=inputs)
    @test only(dependency_at(corpus,6))["dependency_events"] == ["sequence-4","sequence-5"]

    # Reset does end attribution to the old scene even when it returns the
    # same pixels and public game identifier.
    reset = copy(records)
    reset[6] = record(frames[6],5;action=0)
    reset_outputs = observed_sequence(reset)
    reset_outputs["sequence-4"] = leave_unresolved(reset_outputs["sequence-4"],:pigment)
    reset_corpus = T.compile_sequence_corpus([reset];observations=reset_outputs)
    @test isempty(dependency_at(reset_corpus,6))
    boundary = only(reset_corpus.dependency_boundaries)
    @test boundary["event_ref"] == "sequence-5" && boundary["reason"] == "reset"
    @test Set(keys(boundary["sources"])) == Set(["sequence-4"])
end

@testset "A verified independent overwrite discharges the covered points" begin
    frames = [scene(2+2*step,step < 4 ? 0x05 : 0x00,30,step < 5 ? 20 : step == 5 ? 30 : 34)
        for step in 0:7]
    records = [record(frame,step) for (step,frame) in zip(0:7,frames)]
    observations = observed_sequence(records)
    observations["sequence-4"] = leave_unresolved(observations["sequence-4"],:count)
    corpus = T.compile_sequence_corpus([records];observations)
    @test isempty(dependency_at(corpus,6))
    discharge = only(corpus.dependency_discharges)
    @test discharge["source_event"] == "sequence-4" && discharge["event_ref"] == "sequence-5"
    @test discharge["response_blob"] == "frame-5" && discharge["phase"] == 0
    @test Set(discharge["points"]) == Set(observations["sequence-4"].residual)
    @test !discharge["source_remains"]
end

@testset "A restored phase remains a possible source for a later matching endpoint reader" begin
    frames = [scene(2+2*step,0x05,step<6 ? 30 : 32) for step in 0:7]
    records = [record(frame,step) for (step,frame) in zip(0:7,frames)]
    for step in (3,4)
        final=frames[step+1]
        transient=copy(final)
        transient[8:9,30:31] .= 0x07
        records[step+1]=record(final,step;frames=[transient,final])
    end
    corpus=T.compile_sequence_corpus([records];close_revisits=true)
    @test isempty(dependency_at(corpus,6))
    @test !any(p->p.event=="sequence-5",corpus.phase_dependencies)
    reading=only(row for row in corpus.phase_dependencies if row.event=="sequence-6")
    @test reading.before=="sequence-5"
    @test reading.candidates==[(event="sequence-3",phase=0,qualification="possible_history_input"),
        (event="sequence-4",phase=0,qualification="possible_history_input")]
    @test any("sequence-6" in scope["events"] for scope in corpus.scopes)

    reset=copy(records)
    reset[6]=record(frames[6],5;action=0)
    reset_corpus=T.compile_sequence_corpus([reset])
    @test !any(p->p.event=="sequence-6",reset_corpus.phase_dependencies)
    boundary=only(row for row in reset_corpus.dependency_boundaries if row["event_ref"]=="sequence-5")
    @test boundary["reason"]=="reset"
    @test [r.event for r in boundary["phase_sources"]]==["sequence-3","sequence-4"]
end
