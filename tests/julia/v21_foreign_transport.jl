module TransferVocabularyTests
using Test,TddESCat
const T=TddESCat
const A=T.AdjacentEffects

function entry(label,prev,frame,id)
    observation=T.PublicObservation("synthetic-build","test",[frame],"NOT_FINISHED",0,1,
                                    Dict("id"=>id),[1,2,3,4,7],nothing)
    (;observation,event=Dict("event_id"=>label,"before_ref"=>prev))
end
function example()
    before=fill(UInt8(11),7,9)
    before[2,1]=before[4,1]=2
    frame=copy(before)
    frame[2,1]=frame[4,1]=11
    frame[2,3]=frame[4,3]=2
    first=entry("open",nothing,before,0)
    next=entry("first","open",frame,1)
    pattern=T.receipt_pattern(first,next)
    effects=T.observed_effects(first,next)
    trial=T.PublicTrial(T.motion_example(first,next),next.observation.action,effects)
    change=T.adjacent_from_receipt(pattern,(1,-1,-1),before,frame)
    (;before,frame,first,next,trial,change)
end

@testset "原生来源只用于排除本族和重新选择可执行程序" begin
    sample=T.parse_json(read(T.TRANSPORT_LIBRARY_PATH,String))
    @test T.transfer_contract()["library"]==T.content_hash(read(T.TRANSPORT_LIBRARY_PATH))
    @test isnothing(T.transfer_contract(true))
    @test T.applicable_transfers("synthetic-different").digest==sample["exclusions"]["*"]["digest"]
    eligible=first(k for k in keys(sample["exclusions"]) if k!="*")
    @test all(x->eligible ∉ x["suppliers"],sample["exclusions"][eligible]["operators"])
    @test eligible ∉ sample["exclusions"][eligible]["guard"]["suppliers"]
    for damage in (:guard,:insert,:duplicate,:parameter)
        copied=deepcopy(sample)
        spec=copied["exclusions"][eligible]
        rows=spec["operators"]
        damage==:guard && (spec["guard"]["when"]["experienced"]=true)
        damage==:insert && push!(first(rows)["suppliers"],eligible)
        damage==:duplicate && push!(rows,first(rows))
        damage==:parameter && (first(rows)["power"]=4)
        @test_throws ErrorException T.transfer_policies(copied)
    end
end

@testset "读写图使用当前绑定，丢失一格、撤证或冲突都不按原组写" begin
    e=example()
    read=A.local_equalizer
    rows=T.transfer_domain(e.change,e.frame,2,Dict(),read)
    @test only(rows).changes==A.edits(e.frame,e.before)
    @test length(only(rows).members)==2
    @test isempty(T.transfer_domain(e.change,e.frame,2,Dict((0,1)=>3),read))
    @test isempty(T.transfer_domain(e.change,e.frame,2,Dict(a[1:2]=>a[4] for a in only(rows).changes),read))
    @test isempty(T.transfer_domain(e.change,e.frame,2,Dict(),q->falses(length(q))))
    @test_throws ErrorException T.transfer_domain(e.change,e.frame,2,Dict(),q->trues(0))
    blocked=copy(e.frame)
    blocked[4,1]=9
    @test isempty(T.transfer_domain(e.change,blocked,2,Dict(),read))
    @test isempty(T.transfer_domain(e.change,e.frame,3,Dict(),read))
    # This binding permits a new assertion at two previously unchanged sites.
    advance=only(T.transfer_domain(e.change,e.frame,0,Dict(),read))
    @test (4,1,11,2) in advance.changes
    @test (4,3,11,2) in advance.changes
end

function issue(memory,knowledge,e,id)
    T.refresh_adjacent!(memory,knowledge,e.event["event_id"])
    choices=[(id,-1,-1)]
    route=A.choose(memory,last(e.observation.frames),choices)
    T.adjacent_commitment(memory,e,Dict("id"=>id),route,:other;archive=knowledge)
end

@testset "正式入口只在本流没有同命令先例时补缺，保留每个来源和结算" begin
    e=example()
    k=T.OnlineKnowledge()
    push!(k.trials,e.trial)
    m=A.Memory()
    ticket=issue(m,k,e.next,2)
    @test !isnothing(ticket.transport)
    @test ticket.transport.source=="first"
    @test ticket.transport.ports==(0,1)
    @test ticket.transport.extra==A.edits(e.frame,e.before)
    @test isempty(intersect(Set(ticket.transport.extra),Set(Base.tail.(ticket.forecast.confirmed))))
    @test Set(ticket.reads)==Set(["open","first"])
    @test ticket==issue(A.Memory(),k,e.next,2)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(ticket))))
    @test T.JSON.json(restored)==T.JSON.json(ticket)
    @test isnothing(issue(m,k,e.next,1).transport)
    @test isnothing(issue(m,k,e.next,7).transport)
    @test isnothing(issue(m,k,entry("isolated","first",e.frame,7),2).transport)
    push!(k.dependencies.invalid,"first")
    @test isnothing(issue(m,k,e.next,2).transport)
    empty!(k.dependencies.invalid)
    @test issue(m,k,e.next,2)==ticket
    outcome=T.transport_settlement(ticket.transport,[e.before],true)
    @test outcome.hits==outcome.added==4 && all(outcome.confirmed)
    @test !only(T.transport_settlement(ticket.transport,[e.frame],true).confirmed)
    @test T.transport_settlement(ticket.transport,[e.before],false).status==:boundary
    after=entry("last","first",e.before,2)
    k.trial_archive[(1,)]=[T.PublicTrial(T.motion_example(e.next,after),after.observation.action,
                                          T.observed_effects(e.next,after))]
    @test isnothing(issue(m,k,e.next,2).transport)
end
end
