module GeneratedWaitingTests
using Test,TddESCat
const T=TddESCat
const G=T.GeneratedRoutes
include("v22_purpose_contract.jl")
const C=GeneratedPurposeCandidateTests
const pay=C.arm
const source=T.PublicObservation("opaque","arbitrary",[C.frame],"NOT_FINISHED",0,1,
    Dict("id"=>1),[1,2,6],false)
const endframe=UInt8[1 1 3;7 7 5]

function hold(;groups=C.groups,selected=pay,remain=3,only_passive=false,arrived=false,protected=false,
        extra=Set{String}())
    positions=C.b
    gain=C.effect("unmet",7,9,"z",positions;guards=[(x,y,7) for (x,y) in positions])
    need=NamedTuple[C.row(C.caller,gain)]
    old,_=C.compare(progress=true)
    history=[(;event=ref,command=cmd) for (ref,cmd) in
        [("u",C.arm),("v",C.caller),("y",C.second),("z",C.caller),("w",C.caller)]]
    if protected
        amended=merge(old.offer.plan,(;holds=[(2,0,3)]))
        old=merge(old,(;offer=merge(old.offer,(;plan=amended))))
    end
    only_passive && (old=merge(old,(;plans=NamedTuple[])))
    frame=arrived ? UInt8[1 1 3;9 9 5] : C.frame
    G.waiting(old,need,frame,history,groups,selected,remain;withdrawn=extra)
end

function readback(wait; selected=pay,before="now",event="paid",remaining=1,expires=false,
        state="NOT_FINISHED",levels=0,frames=[endframe],phase=0,answer=9,caller=C.caller,
        id="unmet",omitted=false,withdrawn=Set{String}(),missing=false,menu=[1,2,6],mismatch=false)
    prev=(;event=Dict("event_id"=>before),observation=source)
    received=T.PublicObservation("opaque","arbitrary",frames,state,levels,1,G.action(selected),menu,false)
    receipt=Dict("event_id"=>event,"before_ref"=>before,"action"=>G.action(selected),"completion"=>"confirmed")
    next=(;event=receipt,observation=received)
    e=merge(C.effect(id,7,answer,"z",C.b),(;phase))
    forecast=(;command=caller,before=expires ? "stale" : event,reads=missing ? ["paid"] : [C.reads;event],
        effects=omitted ? NamedTuple[] : NamedTuple[e])
    G.revisit_wait(wait,prev,next,forecast,remaining;withdrawn,
        ticket=mismatch ? "other" : wait.ticket)
end

function verify()
    @testset "同一终值在无首令权限时也可等待实收" begin
        wait=hold()
        @test wait.mode=="universal" && wait.authority===false
        @test wait.selected==pay && wait.refs==["y","z"]
        @test wait.use.consumer==C.caller && wait.use.output==[(0,1,9),(1,1,9)]
        @test !hasproperty(wait,:offer) && !hasproperty(wait,:command)
        @test hold(only_passive=true).mode=="passive"
        @test hold(groups=Dict("z"=>"z")).mode=="passive"
        @test hold(groups=merge(C.groups,Dict("y"=>"z"))).mode=="passive"
        @test isnothing(hold(groups=Dict("y"=>"y")))
        @test isnothing(hold(extra=Set(["z"])))
        @test isnothing(hold(remain=1))
        @test isnothing(hold(arrived=true))
        @test_throws ErrorException hold(selected=(6,0,0))
        accepted=readback(wait)
        @test accepted.status=="natural" && accepted.ready && !accepted.authority
        @test accepted.consumer==C.caller && accepted.event=="paid"
        @test readback(hold(only_passive=true)).ready
    end
    @testset "撤证、过期、跨关、首令串线与相位损伤均不重绑" begin
        wait=hold()
        for (kw,reason) in [
            ((;before="other"),"expired"),((;expires=true),"expired"),((;event="now"),"expired"),
            ((;levels=1),"boundary"),((;remaining=0),"budget"),((;selected=C.caller),"expired"),
            ((;menu=[1,6]),"unavailable"),((;withdrawn=Set(["y"])),"withdrawn"),
            ((;withdrawn=Set(["z"])),"withdrawn"),((;withdrawn=Set(["paid"])),"withdrawn"),
            ((;missing=true),"withdrawn"),((;frames=[C.frame]),"refuted"),((;answer=8),"rejected"),
            ((;id="other"),"rejected"),((;phase=1),"missing"),((;caller=C.arm),"unavailable"),
            ((;omitted=true),"missing"),((;mismatch=true),"expired")]
            r=readback(wait;kw...)
            @test !r.ready && r.status==reason
        end
        guarded=hold(only_passive=true,protected=true)
        damaged=UInt8[1 1 7;4 4 5]
        @test readback(guarded;frames=[damaged,endframe]).status=="violated"
        @test readback(guarded).ready
    end
end
verify()
T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    verify()
end
end
