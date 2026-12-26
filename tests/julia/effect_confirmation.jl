using Test

# Load the production algorithm and its real confirmation state initializer.
module ConfirmationCore
using SHA
import JSON
import TddESCat: confirmation_response, frame_key, receipt_query_boundary, query_window, append_command_history!,
    origin_price_history, NativeActionCategory, LIVE_AUTHORITY, authority_request, authority_id, response_digest
include(joinpath(@__DIR__, "../../julia/TddESCat/src/RunStore.jl"))
include(joinpath(@__DIR__, "../../julia/TddESCat/src/ActionConfirmation.jl"))

# A test adapter for the storage ports used by the real offline audit algorithm.
# It intentionally performs no transport and is not an online-resume test.
const TEST_RECORDS = Dict{String,Any}()
store_path(root::String,parts...) = joinpath(root,parts...)
test_json(value) = value
test_json(value::NamedTuple) = Dict(string(key)=>test_json(part) for (key,part) in pairs(value))
test_json(value::AbstractDict) = Dict(string(key)=>test_json(part) for (key,part) in pairs(value))
test_json(value::AbstractVector) = [test_json(part) for part in value]
function atomic_json(path::String,value)
    mkpath(dirname(path))
    touch(path)
    TEST_RECORDS[path] = test_json(value)
    return path
end
read_json(path::String) = deepcopy(TEST_RECORDS[path])
# records() is the actual RunStore implementation, including its command/event
# filename identity checks.  Only serialization is replaced by this adapter.
end

const EC = ConfirmationCore
const CLICK = Dict("id"=>6, "x"=>1, "y"=>2)

function observation(;color=0,frames=[fill(color,4,4)],action=copy(CLICK),
        state="NOT_FINISHED",levels_completed=0,win_levels=1,
        available_actions=[1,6],game_id="fixture",guid="session",full_reset=false)
    return (;frames=[UInt8.(f) for f in frames],action,state,levels_completed,win_levels,available_actions,
        game_id,guid,full_reset)
end

function entry(id,before;kwargs...)
    return (;event=Dict("event_id"=>id,"before_ref"=>before,"command_ref"=>"c-"*id),
        observation=observation(;kwargs...))
end

function seed(;kwargs...)
    state = EC.EffectConfirmationState()
    before = entry("e0",nothing;action=Dict("id"=>0))
    after = entry("e1","e0";color=1,kwargs...)
    report = EC.observe_effect_confirmation!(state,before,after,after.observation.action)
    return (;state,before,after,report)
end

@testset "Sequential repeats follow the unresolved response distinction" begin
    item = seed()
    state = item.state
    @test item.report.status == "pending"
    @test item.report.confirmed_repeats == 0 && item.report.remaining == 1
    @test item.report.evidence_unit == "one_sequential_confirmation_group"
    @test item.report.effect_stability == "not_inferred"
    @test state.pending == "e1" && length(state.groups) == 1
    first = EC.repeat_confirmation_candidate!(state,item.after.observation,"e1")
    @test first.action == CLICK && first.ordinal == 1 && first.question == :reproduce_response
    @test first.origin == "e1" && first.before_ref == "e1"
    # Candidate inspection does not consume a confirmation or change coordinates.
    @test EC.repeat_confirmation_candidate!(state,item.after.observation,"e1") == first
    second = entry("e2","e1";color=1)
    report = EC.observe_effect_confirmation!(state,item.after,second,CLICK;selected=first)
    @test report.status == "pending" && report.confirmed_repeats == 1
    @test !last(report.observations).changed
    next = EC.repeat_confirmation_candidate!(state,second.observation,"e2")
    @test next.action == CLICK && next.ordinal == 2
    third = entry("e3","e2";color=1)
    report = EC.observe_effect_confirmation!(state,second,third,CLICK;selected=next)
    @test report.status == "completed" && report.remaining == 0
    @test report.receipts == ["e2","e3"]
    @test [row.before_ref for row in report.observations] == ["e0","e1","e2"]
    @test [row.changed for row in report.observations] == [true,false,false]
    @test isnothing(state.pending)
    @test isnothing(EC.repeat_confirmation_candidate!(state,third.observation,"e3"))
end

@testset "Confirmation changes are not recursively confirmed" begin
    item = seed()
    previous = item.after
    for ordinal in 1:2
        selected = EC.repeat_confirmation_candidate!(item.state,previous.observation,previous.event["event_id"])
        following = entry("e$(ordinal+1)",previous.event["event_id"];color=ordinal+1)
        report = EC.observe_effect_confirmation!(item.state,previous,following,CLICK;selected)
        @test last(report.observations).changed
        previous = following
    end
    @test length(item.state.groups) == 1
    @test item.state.pending == "e1"
    @test EC.repeat_confirmation_candidate!(item.state,previous.observation,"e3").question == :distinguish_history_response
end

@testset "No-change and RESET receipts do not trigger confirmation" begin
    state = EC.EffectConfirmationState()
    before = entry("e0",nothing;action=Dict("id"=>0))
    after = entry("e1","e0")
    @test isnothing(EC.observe_effect_confirmation!(state,before,after,CLICK))
    reset = entry("e2","e1";color=3,action=Dict("id"=>0),full_reset=true)
    @test isnothing(EC.observe_effect_confirmation!(state,after,reset,Dict("id"=>0)))
    @test isempty(state.groups) && isnothing(state.pending)
end

@testset "Transient animation remains a visible effect after its last frame restores" begin
    state = EC.EffectConfirmationState()
    before = entry("e0",nothing;action=Dict("id"=>0))
    after = entry("e1","e0";frames=[fill(0,4,4),fill(7,4,4),fill(0,4,4)])
    report = EC.observe_effect_confirmation!(state,before,after,CLICK)
    @test report.status == "pending"
    @test only(report.observations).changed_frames == [1]
    @test only(report.observations).changed_pixels == [0,16,0]
    @test EC.repeat_confirmation_candidate!(state,after.observation,"e1").action == CLICK
end

@testset "An intermediate frame domain change interrupts even when the final size restores" begin
    state = EC.EffectConfirmationState()
    before = entry("e0",nothing;action=Dict("id"=>0))
    after = entry("e1","e0";frames=[fill(0,4,4),fill(7,2,2),fill(0,4,4)])
    report = EC.observe_effect_confirmation!(state,before,after,CLICK)
    @test report.status == "interrupted"
    @test report.reason == "observation_domain_changed"
    @test report.confirmed_repeats == 0
    @test isnothing(EC.repeat_confirmation_candidate!(state,after.observation,"e1"))
end

@testset "事件边界与普通历史资格分别保留" begin
    state=EC.EffectConfirmationState()
    before=entry("p",nothing;action=Dict("id"=>0))
    isolated=entry("q","p";action=Dict("id"=>7),color=2)
    @test EC.receipt_query_boundary(before.observation,isolated.observation).history==:isolated
    @test isnothing(EC.observe_effect_confirmation!(state,before,isolated,isolated.observation.action))
    @test isnothing(state.seen["q"]) && isnothing(state.pending)
    @test EC.receipt_query_boundary(observation(),observation(state="WIN")).history==:terminal
    @test EC.receipt_query_boundary(observation(),observation(levels_completed=1)).advanced
    delta=EC.confirmation_delta(observation(),observation(frames=[fill(1,3,4)]))
    @test delta.changed && isempty(delta.changed_frames) && only(delta.changed_pixels)===nothing
end

@testset "A single receipt with several changed objects starts one group" begin
    state = EC.EffectConfirmationState()
    before = entry("e0",nothing;action=Dict("id"=>0))
    frame = fill(0,4,4)
    frame[1,1],frame[4,4] = 2,3
    after = entry("e1","e0";frames=[frame])
    report = EC.observe_effect_confirmation!(state,before,after,CLICK)
    @test length(state.groups) == 1 && report.origin == "e1"
    @test only(report.observations).changed_pixels == [2]
    @test EC.repeat_confirmation_candidate!(state,after.observation,"e1").ordinal == 1
end

@testset "Public condition changes retain their actual context" begin
    state = EC.EffectConfirmationState()
    before = entry("e0",nothing;action=Dict("id"=>0))
    after = entry("e1","e0";available_actions=[6])
    report = EC.observe_effect_confirmation!(state,before,after,CLICK)
    @test only(report.observations).changed_public_conditions == ["available_actions"]
    selected = EC.repeat_confirmation_candidate!(state,after.observation,"e1")
    second = entry("e2","e1";available_actions=[1,6],color=2)
    report = EC.observe_effect_confirmation!(state,after,second,CLICK;selected)
    recorded = last(report.observations)
    @test recorded.before_available == [6] && recorded.after_available == [1,6]
    @test recorded.before_ref == "e1"
    @test report.effect_stability == "not_inferred"
    # Ordering alone does not make an action-domain change.
    @test !EC.confirmation_delta(observation(),observation(available_actions=[6,1])).changed
end

@testset "Terminals, reset, domains, and availability stop an incomplete group" begin
    variants = (
        (state="WIN",), (state="GAME_OVER",), (levels_completed=1,),
        (guid="new-session",), (game_id="new-game",), (full_reset=true,),
        (frames=[fill(1,2,2)],), (available_actions=[1],),
    )
    for changes in variants
        item = seed(;changes...)
        @test item.report.status == "interrupted"
        @test !isnothing(item.report.reason)
        @test item.report.confirmed_repeats == 0 && item.report.remaining == 1
        @test isnothing(item.state.pending)
        @test isnothing(EC.repeat_confirmation_candidate!(item.state,item.after.observation,"e1"))
    end
    item = seed()
    selected = EC.repeat_confirmation_candidate!(item.state,item.after.observation,"e1")
    terminal = entry("e2","e1";color=2,state="WIN")
    report = EC.observe_effect_confirmation!(item.state,item.after,terminal,CLICK;selected)
    @test report.status == "interrupted" && report.confirmed_repeats == 1
    @test isnothing(item.state.pending)
end

@testset "Exact requests are protected against mutation and interleaving" begin
    item = seed()
    selected = EC.repeat_confirmation_candidate!(item.state,item.after.observation,"e1")
    selected.action["x"] = 3
    @test item.state.groups["e1"].action == CLICK
    following = entry("e2","e1";color=2)
    @test_throws ErrorException EC.observe_effect_confirmation!(item.state,item.after,following,CLICK;selected)
    @test isempty(item.state.groups["e1"].receipts)
    @test_throws ErrorException EC.observe_effect_confirmation!(item.state,item.after,following,CLICK)
    @test isnothing(EC.repeat_confirmation_candidate!(item.state,item.after.observation,"unexpected-event"))
    @test item.state.groups["e1"].status == :pending
    EC.close_confirmation_boundary!(item.state,item.after.observation,"unexpected-event")
    @test item.state.groups["e1"].status == :interrupted
end

@testset "An unknown dispatched outcome blocks rather than retries" begin
    item = seed()
    selected = EC.repeat_confirmation_candidate!(item.state,item.after.observation,"e1")
    @test selected.ordinal == 1
    report = EC.interrupt_effect_confirmation!(item.state,"outcome_unknown";command="c2",status=:blocked)
    @test report.status == "blocked" && report.blocked_command == "c2"
    @test report.confirmed_repeats == 0 && report.remaining == 1
    @test isnothing(item.state.pending)
    @test isnothing(EC.repeat_confirmation_candidate!(item.state,item.after.observation,"e1"))
end

@testset "Repeated observation callbacks are idempotent within one audit state" begin
    item = seed()
    repeated = EC.observe_effect_confirmation!(item.state,item.before,item.after,CLICK)
    @test repeated.confirmed_repeats == 0 && length(item.state.groups) == 1
    selected = EC.repeat_confirmation_candidate!(item.state,item.after.observation,"e1")
    second = entry("e2","e1";color=2)
    EC.observe_effect_confirmation!(item.state,item.after,second,CLICK;selected)
    repeated = EC.observe_effect_confirmation!(item.state,item.after,second,CLICK;selected)
    @test repeated.confirmed_repeats == 1 && repeated.receipts == ["e2"]
    @test length(repeated.observations) == 2
    @test EC.repeat_confirmation_candidate!(item.state,second.observation,"e2").ordinal == 2
end

@testset "Offline audit after one repeat preserves unknown or deliberate interruption" begin
    for reason in ("outcome_unknown","public_reset")
        mktempdir() do root
            state = EC.start_effect_confirmations!(root)
            before = entry("r0",nothing;action=Dict("id"=>0))
            origin = entry("r1","r0";color=1)
            report = EC.observe_effect_confirmation!(state,before,origin,CLICK)
            EC.persist_effect_confirmation!(root,report)
            selected = EC.repeat_confirmation_candidate!(state,origin.observation,"r1")
            first_repeat = entry("r2","r1";color=2)
            report = EC.observe_effect_confirmation!(state,origin,first_repeat,CLICK;selected)
            @test report.confirmed_repeats == 1
            EC.persist_effect_confirmation!(root,report)
            EC.atomic_json(joinpath(root,"decisions","c-r1.json"),Dict())
            EC.atomic_json(joinpath(root,"decisions","c-r2.json"),Dict("repeat_confirmation"=>selected))
            if reason == "outcome_unknown"
                EC.atomic_json(joinpath(root,"commands","c-r3.json"),
                    Dict("command_id"=>"c-r3","sequence"=>3,"completion"=>"outcome_unknown"))
            end
            report = EC.interrupt_effect_confirmation!(state,reason;
                command=reason == "outcome_unknown" ? "c-r3" : nothing,
                status=reason == "outcome_unknown" ? :blocked : :interrupted)
            EC.persist_effect_confirmation!(root,report)
            entries = [before,origin,first_repeat]
            for replay in 1:2
                result = EC.recover_effect_confirmations!(root,entries)
                @test result.groups == 1 && result.completed == 0 && result.unfinished == 1
                @test result.online_resume === false
                saved = EC.read_json(joinpath(root,"effect-confirmations","r1.json"))
                @test saved["confirmed_repeats"] == 1 && saved["remaining"] == 1
                @test saved["receipts"] == ["r2"]
                @test saved["reason"] == reason
                @test saved["blocked_command"] == (reason == "outcome_unknown" ? "c-r3" : nothing)
            end
        end
    end
end

@testset "Recovery uses confirmation identities instead of command identities" begin
    mktempdir() do root
        state = EC.start_effect_confirmations!(root)
        # This must fail under RunStore's real contract: policy/group records are
        # not command records.  recover_effect_confirmations! must not call it.
        @test_throws ErrorException EC.records(root,"effect-confirmations")
        before = entry("i0",nothing;action=Dict("id"=>0))
        after = entry("i1","i0";color=1)
        report = EC.observe_effect_confirmation!(state,before,after,CLICK)
        EC.persist_effect_confirmation!(root,report)
        EC.atomic_json(joinpath(root,"decisions","c-i1.json"),Dict())
        result = EC.recover_effect_confirmations!(root,[before,after])
        @test result.groups == 1 && result.online_resume === false
        stored = EC.read_json(joinpath(root,"effect-confirmations","i1.json"))
        stored["origin"] = "different-origin"
        EC.atomic_json(joinpath(root,"effect-confirmations","i1.json"),stored)
        @test_throws ErrorException EC.recover_effect_confirmations!(root,[before,after])
    end
end

@testset "One-condition absence is rechecked and recovered under the original policy" begin
    for enabled in (false,true)
        mktempdir() do root
            state = EC.start_effect_confirmations!(root)
            if !enabled
                path = joinpath(root,"effect-confirmations","policy.json")
                policy = EC.read_json(path)
                delete!(policy,"confirm_controlled_absence")
                EC.atomic_json(path,policy)
            end
            entries = [entry("a0",nothing;action=Dict("id"=>0))]
            for n in 1:3
                before = last(entries)
                after = entry("a$n","a$(n-1)")
                token = EC.repeat_confirmation_candidate!(state,before.observation,before.event["event_id"])
                decision = n == 1 ? Dict("effect_comparison"=>Dict("stage"=>"one_condition")) :
                    Dict("repeat_confirmation"=>token)
                EC.atomic_json(joinpath(root,"decisions","c-a$n.json"),decision)
                record = EC.observe_effect_confirmation!(state,before,after,CLICK;
                    selected=token,controlled_contrast=enabled && n == 1)
                EC.persist_effect_confirmation!(root,record)
                push!(entries,after)
            end
            replay = EC.recover_effect_confirmations!(root,entries)
            @test replay.groups == replay.completed == Int(enabled)
            if enabled
                group = EC.read_json(joinpath(root,"effect-confirmations","a1.json"))
                @test group["trigger"] == "controlled_absence"
                @test group["receipts"] == ["a2"]
                @test all(row->!row["changed"],group["observations"])
            end
        end
    end
end


@testset "A refined public history needs prospectively tested responses in both cells" begin
    state = EC.EffectConfirmationState()
    start = entry("p0",nothing;action=Dict("id"=>0))
    pulse = entry("p1","p0";frames=[ones(UInt8,4,4),zeros(UInt8,4,4)])
    EC.observe_effect_confirmation!(state,start,pulse,CLICK)
    seed = EC.repeat_confirmation_candidate!(state,pulse.observation,"p1")
    quiet = entry("p2","p1")
    EC.observe_effect_confirmation!(state,pulse,quiet,CLICK;selected=seed)
    g = state.groups["p1"]
    @test g.revisit==:distinguish_history_response
    cell(v) = (;definition="public-history",value=(v,),reads=["p1"])
    key(v) = EC.content_hash(EC.JSON.json(cell(v).value))
    samples = [(event="p1",cell=key(1)),(event="p2",cell=key(2))]
    @test length(EC.bind_confirmation_history!(state,"public-history",samples))==1
    @test isempty(g.history_test.heldout)
    other=entry("p3","p2";action=Dict("id"=>1))
    EC.observe_effect_confirmation!(state,quiet,other,other.observation.action)
    ticket=EC.repeat_confirmation_candidate!(state,other.observation,"p3";history_cell=cell(1))
    again=entry("p4","p3";frames=pulse.observation.frames)
    EC.observe_effect_confirmation!(state,other,again,CLICK;selected=ticket)
    @test g.revisit==:test_refined_history && length(g.history_test.heldout)==1
    @test isnothing(EC.repeat_confirmation_candidate!(state,again.observation,"p4";history_cell=cell(1)))
    ticket=EC.repeat_confirmation_candidate!(state,again.observation,"p4";history_cell=cell(2))
    last=entry("p5","p4")
    EC.observe_effect_confirmation!(state,again,last,CLICK;selected=ticket)
    @test isnothing(g.revisit) && Set(values(g.history_test.heldout))==Set(["p4","p5"])
end
