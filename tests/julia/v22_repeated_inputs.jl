module RepeatedInputTests
using Test, TddESCat
const T=TddESCat

function receipt(n,id,tag;before=n==1 ? nothing : string(n-1),x=2)
    action=id==6 ? Dict("id"=>6,"x"=>x,"y"=>1) : Dict("id"=>id)
    Dict{String,Any}("event_id"=>string(n),"completion"=>"confirmed","sequence"=>n,
        "before_ref"=>before,"action"=>action,"response_blob"=>tag)
end

function path!(index,offset;endtag="c",middle="b",x=2)
    for item in [receipt(offset+1,0,"a"),receipt(offset+2,6,middle;x),receipt(offset+3,2,endtag)]
        T.record_repeat_input!(index,item)
    end
end

@testset "独立发生、完整序列、分歧与受保护的实验" begin
    t=(id="t",model_ref="k",column=4,source="3",events=String[],
        steps=[["6:2:1","blue"],["2:-1:-1","green"]])
    idx=T.RepeatedInputs()
    path!(idx,0)
    T.record_repeat_input!(idx,receipt(4,0,"a"))
    @test isnothing(T.witnessed_history(idx,t))
    T.record_repeat_input!(idx,receipt(5,6,"b"))
    T.record_repeat_input!(idx,receipt(6,2,"c"))
    @test isnothing(T.witnessed_history(idx,t))
    T.record_repeat_input!(idx,receipt(7,0,"a"))
    check=T.witnessed_history(idx,t)
    @test check==(ticket="t",model="k",column=4,source=["2","3"],reproduction=["5","6"])
    for kw in ((probe="contrast",),(controlled_requirement="goal",),(events=["4"],),
            (source="99",),(source="1",),(steps=[["2:-1:-1","green"]],),
            (steps=[["6:2:2","blue"],["2:-1:-1","green"]],))
        @test isnothing(T.witnessed_history(idx,merge(t,kw)))
    end
    for params in ((endtag="z",),(middle="z",),(x=4,))
        edited=T.RepeatedInputs()
        path!(edited,0)
        path!(edited,3;params...)
        T.record_repeat_input!(edited,receipt(7,0,"a"))
        @test isnothing(T.witnessed_history(edited,t))
    end
    same=T.RepeatedInputs()
    for e in (receipt(1,0,"a"),receipt(2,6,"b"),receipt(3,2,"c"),receipt(4,4,"a"),
              receipt(5,6,"b"),receipt(6,2,"c"),receipt(7,1,"a"))
        T.record_repeat_input!(same,e)
    end
    @test isnothing(T.witnessed_history(same,t))
    path!(idx,7;endtag="ambiguous")
    T.record_repeat_input!(idx,receipt(11,0,"a"))
    @test isnothing(T.witnessed_history(idx,t))
    @test_throws ErrorException T.record_repeat_input!(idx,receipt(13,0,"a"))
    @test_throws ErrorException T.record_repeat_input!(idx,receipt(12,6,"a";before="1"))
    @test_throws ErrorException T.record_repeat_input!(idx,merge(receipt(12,6,"a"),Dict("completion"=>"prepared")))
end

@testset "从原始事件恢复，终局回执只影响无新用途的普通候选" begin
    mktempdir() do dir
        store=T.RunStore(dir)
        mkdir(joinpath(dir,"events"))
        mkdir(joinpath(dir,"blobs"))
        value=T.write_blob(store,Vector{UInt8}(codeunits("""{"state":"GAME_OVER","levels_completed":1}""")))
        events=[receipt(1,0,"a"),receipt(2,6,value),receipt(3,0,"a")]
        for e in events
            T.atomic_json(T.store_path(store,"events",e["event_id"]*".json"),e)
        end
        idx=T.RepeatedInputs()
        T.sync_repeat_inputs!(idx,store,last(events))
        @test idx.segment==2 && idx.last=="3"
        proof=T.repeat_input_proof(idx,store,1)
        @test only(proof.rows).loss && only(proof.rows).sources==["2"]
        @test !only(T.repeat_input_proof(idx,store,0).rows).loss
        T.sync_repeat_inputs!(idx,store,last(events))
        @test T.repeat_input_proof(idx,store,1)==proof
        old=(source=:intervention,question="old",action=events[2]["action"],
             control=false,unvisited=false,unit=:observation)
        fresh=merge(old,(question="new",action=receipt(2,6,value;x=3)["action"]))
        ready=Set(["old","new"])
        priority=Set(["old"])
        choose(group;flags=(;repeated_inputs=proof))=T.prefer_unseen(group,priority,ready,flags)
        @test choose([old,fresh])==([fresh],ready)
        @test choose([old])==([old],priority)
        @test choose([old,fresh];flags=(;))==([old,fresh],priority)
        @test choose([old,fresh];flags=(;repeated_inputs=proof,branches=["paid"]))==([old,fresh],priority)
        for extra in ((;control=true),(;source=:repeat_confirmation),(;unvisited=true),
                (;source=:relation),(;operational_probe=true),(;control_use=true),(;unit=:public_coverage),
                (;common_probe=(supplied=false,question_supported=true)))
            group=NamedTuple[old,merge(old,extra),fresh]
            @test choose(group)==(group,priority)
        end
        T.record_repeat_input!(idx,receipt(4,6,"other"))
        T.record_repeat_input!(idx,receipt(5,0,"a"))
        @test isnothing(T.repeat_input_proof(idx,store,1))
        @test only(proof.rows).sources==["2"]
    end
end

function ballot(proof)
    base=(action=Dict("id"=>5),reason="uncovered",unvisited=false)
    common=(action=Dict("id"=>3),reason="sample_action_alternative",goal=nothing,
        common_probe=(command=(3,-1,-1),supplied=false,question_supported=false))
    T.task_arbitration(base,nothing,[common],nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,action_comparison=true,action_tradeoffs=true,
        compatible_service_votes=true,coverage_service=true,protect_opportunities=true,
        remaining_actions=7,experiment_deadline_version=1,scope_rotation_version=1,
        spatial_start_version=1,science_scope=(;before_ref="prefix"),repeated_inputs=proof)
end

@testset "重排必须进入实际投票，原生与独立求值保留相同候选及选择" begin
    input=(;rows=[(command=(3,-1,-1),loss=true)])
    function results()
        old=ballot(nothing)
        revised=ballot(input)
        @test old.choice.action["id"]==3
        @test revised.choice.action["id"]==5
        @test revised.candidates==old.candidates
        return revised.choice
    end
    expected=results()
    N=T.NativeActionCategory
    N.with_backend(N.contract()) do
        @test results()==expected
    end
end
end
