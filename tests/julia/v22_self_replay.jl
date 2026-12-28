# Optional cross-language replay. Run after scripts.v22_self_replay generated
# the ordered panels from immutable public inputs. No writes to the game.
module SelfWitnessReplay
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
raw(x)=T.parse_json(T.JSON.json(x))

function replay(panel)
    public=panel["public"]
    store=T.RunStore(public)
    load(ref)=T.parse_json(String(T.read_blob(store,ref)))
    groups=Dict{String,Union{Nothing,String}}()
    checked=Dict{String,Any}()
    model=nothing
    publications=0
    for (i,row) in enumerate(panel["steps"])
        name=row["command"]*".json"
        event=T.read_json(joinpath(public,"events",row["event"]*".json"))
        signed=read(joinpath(public,"decisions",name),String)
        T.content_hash(signed)==row["decision"]==event["dispatch"]["decision_sha256"] || error("Changed decision")
        decision=T.parse_json(signed)
        epoch=row["prior"]["checkpoint"]
        manifest=load(epoch)
        function read_model(ref)
            doc=load(ref)
            isnothing(model) || (doc["self_forecast"]=model)
            doc
        end
        base=T.self_scope(decision,row["level"];version=2)
        invalid=Set{String}(row["withdrawn"])
        active()=row["generator"]
        view=row["isolated"] ? (;base...,epoch=nothing,record=nothing,status="interleaved",
                    generator=nothing,excluded=String[],rules=NamedTuple[]) :
            T.forecast_application(base,epoch,manifest,read_model,active,invalid)
        issued=T.self_gap_application(view,decision,model,active,groups,invalid)
        @test raw(issued)==row["used"]
        # Only now inspect the actual confirmation group and diagnostic outcome.
        body=read(joinpath(public,"checks",name),String)
        T.content_hash(body)==row["check"] || error("Changed receipt")
        check=T.parse_json(body)
        result=raw(T.settle_self_forecast(issued,check))
        @test result==row["assessment"]
        checked[row["event"]]=result
        groups[row["event"]]=result["group"]
        if !isnothing(row["publication"])
            pub=row["publication"]
            window=load(pub["record"])
            items=[(;event=r["event"],action=r["action"],sequence=r["sequence"],check=r["check"],
                      verdict=r["verdict"],public_observation=(;before=r["public_observation"]["before"],
                      after=r["public_observation"]["after"])) for r in window["interventions"]]
            record=(;phase=window["phase"],frozen=window["frozen"],final=window["final"],
                cognition=(open=window["cognition"]["open"],),source_sequence=window["source_sequence"],
                start_step=window["start_step"],end_step=window["end_step"],id=window["id"],game=window["game"],
                interventions=items)
            parent=pub["parent"]
            model=raw(T.self_forecast_publication(record,checked,groups,Set{String}(pub["invalid"]),parent;version=2))
            @test model==pub["model"]
            publications+=1
        elseif row["head"]!=row["prior"]["head"]
            model=nothing
        end
    end
    println(panel["game"]," decisions=",length(panel["steps"])," publications=",publications)
    flush(stdout)
end

@testset "历史公开签发、反馈与完整窗逐条配对" begin
    N.with_backend(N.contract()) do
        for panel in T.read_json(only(ARGS))
            replay(panel)
        end
    end
end
end
