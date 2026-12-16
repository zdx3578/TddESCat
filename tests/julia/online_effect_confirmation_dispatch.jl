using Test
import TddESCat
const Dispatch = TddESCat

@testset "An unvisited legal action and a repeat compete in the same round" begin
    service = Dispatch.ServiceRound()
    base = (;action=Dict("id"=>2),reason="uncovered",unvisited=true)
    repeat = (;action=Dict("id"=>1),origin="seed",ordinal=1)
    experiment = (;action=base.action,round=1,cursor=1)
    choose(endpoint=nothing;coverage_service=true) = Dispatch.task_arbitration(base,nothing,nothing,endpoint,experiment;
        confirmation=repeat,program=false,continuing_contact=false,conditional=false,object_probes=false,service,
        coverage_service)
    with_endpoint = choose((;action=repeat.action,intent=:test_endpoint_transform,
        separation=2,reads=["seed"],tests=[],transitions=[]);coverage_service=false)
    @test with_endpoint.choice.action==repeat.action
    @test Set(with_endpoint.sources)==Set([:relation,:repeat_confirmation])
    @test choose(;coverage_service=false).choice.action==repeat.action
    after_revision = choose()
    @test after_revision.coverage_start
    @test after_revision.choice.action==base.action
    @test after_revision.without_comparison.action==base.action
    @test isempty(service.receipts)
    contracts=Dispatch.freeze_question_contracts(after_revision,(;action=base.action),"before",[],nothing)
    ticket=merge(after_revision,(;contracts))
    event=Dict("event_id"=>"heldout","before_ref"=>"before","action"=>base.action,"completion"=>"confirmed")
    @test_throws ErrorException Dispatch.settle_service!(service,ticket,merge(event,Dict("action"=>repeat.action)))
    Dispatch.settle_service!(service,ticket,event)
    @test !choose().coverage_start
    @test choose().choice.action==repeat.action
end

function audit_confirmation_dispatch(public)
    store=Dispatch.RunStore(public)
    entries=Dispatch.recover_run(store;read_only=true)
    seen=Set{String}()
    co_served=false
    interrupted=false
    for entry in entries
        e=entry.event
        e["action"]["id"]==0 && continue
        cmd=e["command_ref"]
        @test cmd ∉ seen
        push!(seen,cmd)
        decision=Dispatch.read_json(Dispatch.store_path(store,"decisions",cmd*".json"))
        checks=Dispatch.read_json(Dispatch.store_path(store,"checks",cmd*".json"))
        slate=decision["task_arbitration"]
        @test slate["choice"]["action"]==e["action"]==checks["action"]
        @test checks["event_ref"]==e["event_id"]
        repeat=get(decision,"repeat_confirmation",nothing)
        obligations=filter(p->p["source"]=="repeat_confirmation",slate["candidates"])
        if !isnothing(repeat)
            @test repeat["before_ref"]==e["before_ref"] && repeat["action"]==e["action"]
            @test checks["repeat_confirmation"]["origin"]==repeat["origin"]
            co_served |= any(p->p["source"]!="repeat_confirmation" && p["action"]==e["action"] &&
                p["question"] in slate["served"],slate["candidates"])
        elseif !isempty(obligations)
            interrupted |= all(p->p["action"]!=e["action"],obligations)
        end
    end
    @test co_served
    @test interrupted
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__) && length(ARGS)==1
    audit_confirmation_dispatch(only(ARGS))
end
