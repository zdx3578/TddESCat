using TddESCat
using Test

const TC = TddESCat

function action_object_entry(sequence, action, frames; completed=0)
    previous=sequence==1 ? nothing : "receipt-$(sequence-1)"
    observation=TC.PublicObservation("test-action-object","constructed",frames,"NOT_FINISHED",
        completed,3,action,[1,2,3,4],false)
    event=Dict("event_id"=>"receipt-$sequence","before_ref"=>previous,"response_blob"=>"blob-$sequence",
        "command_ref"=>"command-$sequence","sequence"=>sequence,"action"=>action,"completion"=>"confirmed")
    return (;observation,event)
end

@testset "Original phase observations and later interpretations have separate identities" begin
    static=fill(0x00,4,4)
    changed=copy(static)
    changed[2,3]=0x05
    reset=action_object_entry(1,Dict("id"=>0),[static])
    first=action_object_entry(2,Dict("id"=>1),[changed,static,static])
    second=action_object_entry(3,Dict("id"=>2),[static,changed])
    first_pattern=TC.receipt_pattern(reset,first)
    second_pattern=TC.receipt_pattern(first,second)
    index=TC.DependencyIndex()

    original=TC.record_action_object!(index,reset,first,first_pattern,"decision-2",(),(),Dict())
    @test original.source.before=="receipt-1"
    @test original.source.pre_action_cutoff==1 && original.source.observed_at==2
    @test [r.adjacent.changed for r in original.phases]==[1,1,0]
    @test [r.from_before.changed for r in original.phases]==[1,0,0]
    @test [r.from_before.held for r in original.phases]==[15,16,16]
    @test original.initial.object===nothing && original.initial.cause===nothing
    @test "preceding_command_or_delayed_effect" ∉ original.initial.alternatives
    @test isempty(original.revisions)

    scope=(;transition="end-a",definition="suffix-v2",context="finite-scene")
    old_reads=(;before="receipt-1",prefix=["receipt-1"])
    kind="endpoint_history_condition"
    work=TC.interpretation_work_id("receipt-2",kind,scope,old_reads)
    history=[(;event="receipt-2",before="receipt-1",scope,reads=old_reads,work)]
    query=(;kind=:phase_response_contrast,scope="phase-observation",sources=[(event="receipt-2",)])
    contracts=[(;question="phase-question",public_query=query)]
    verdict=(;kind=:scene_invariant,version="scene-v1",result=:supported)
    counterexample=(;kind=:current_command,version="command-v1",result=:refuted)
    observed=(;values=["00","05"],verdicts=[verdict,counterexample])
    answers=Dict("phase-observation"=>(;status=:resolved,observed))
    second_record=TC.record_action_object!(index,first,second,second_pattern,"decision-3",history,contracts,answers)
    @test "preceding_command_or_delayed_effect" in second_record.initial.alternatives
    @test length(second_record.revisions)==3
    revision, phase_revision, phase_current=second_record.revisions
    @test revision.source=="receipt-2" && revision.issued_at=="receipt-3"
    @test revision.pre_action_cutoff==1 && revision.source_reads==["receipt-1","receipt-2"]
    @test revision.unit==original.initial.unit && revision.previous==original.initial.version
    @test phase_revision.previous==revision.version && phase_revision.source=="receipt-2"
    @test phase_current.previous==second_record.initial.version && phase_current.source=="receipt-3"
    rebuilt=TC.action_object_observation(first_pattern,reset,first,"decision-2")
    @test all(k->getproperty(original,k)==getproperty(rebuilt,k),keys(rebuilt))
    affected=TC.affected_by(index;changed=("suffix-v2",))
    @test only(affected).origin.source==original.source
    @test only(affected).origin.version==phase_revision.version
    @test isnothing(TC.verify_action_object_source!(index,reset,first,
        (action_object_contract_version=1,decision_sha256="decision-2")))
    @test_throws ErrorException TC.verify_action_object_source!(index,reset,first,
        (action_object_contract_version=1,decision_sha256="altered"))
    @test_throws ErrorException TC.record_action_object!(index,reset,first,first_pattern,
        "decision-2",(),(),Dict())

    advanced=action_object_entry(4,Dict("id"=>3),[static,changed];completed=1)
    boundary=TC.action_object_observation(TC.receipt_pattern(second,advanced),second,advanced,"decision-4")
    @test boundary.boundary=="level_boundary"
    @test isnothing(boundary.phases[1].adjacent)
    @test boundary.phases[2].adjacent.changed==1
    @test all(r->isnothing(r.from_before),boundary.phases)
    @test "preceding_command_or_delayed_effect" ∉ boundary.initial.alternatives
end
