module NativeConfirmationTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function evidence(variant)
    first=("edge",variant)
    second=("edge","unknown")
    series=(;reads=["root","seed","repeat","last","again"],
        judgments=[:same_at_origin,:unresolved,:same_displaced],
        local_checks=[Dict(first=>:supported,second=>:refuted),Dict(first=>:supported),Dict(first=>:supported)])
    proof=T.series_evidence(series)
    @test proof.confidence.response==(;grade=:supported_twice,matches=2,refutations=0,unresolved=1)
    @test !proof.reproduced && proof.strength==3
    @test proof.versions==Set([first])
    @test only(c for c in proof.confidence.contracts if c.version=="unknown").unresolved==2
    proof
end

function check_ticket()
    click=Dict("id"=>6,"x"=>1,"y"=>2)
    state=T.EffectConfirmationState()
    function entry(id,prior,value;action=click)
        observation=T.PublicObservation("test","session",[fill(UInt8(value),4,4)],
            "NOT_FINISHED",0,1,action,[1,6],false)
        (;observation,event=Dict("event_id"=>id,"before_ref"=>prior,"command_ref"=>"c-"*id))
    end
    a=entry("a",nothing,0;action=Dict("id"=>0))
    b=entry("b","a",1)
    c=entry("c","b",1)
    T.observe_effect_confirmation!(state,a,b,click)
    ticket=T.repeat_confirmation_candidate!(state,b.observation,"b")
    for change in ((;action=merge(click,Dict("x"=>2))),(;ordinal=2),(;origin="other",),
                   (;before_ref="a",),(;mode=:revisit,),(;mode=:other,))
        @test_throws ErrorException T.observe_effect_confirmation!(state,b,c,click;selected=merge(ticket,change))
        @test !haskey(state.seen,"c") && isempty(state.groups["b"].receipts)
    end
    T.observe_effect_confirmation!(state,b,c,click;selected=ticket)
    T.interrupt_effect_confirmation!(state,"test")
    d=entry("d","c",0;action=Dict("id"=>1))
    revisit=T.repeat_confirmation_candidate!(state,d.observation,"d")
    @test revisit.mode==:revisit
    e=entry("e","d",1)
    for change in ((;action=merge(click,Dict("x"=>2))),(;ordinal=2),(;origin="other",),
                   (;forecast=(;definition="orphan"),))
        @test_throws ErrorException T.observe_effect_confirmation!(state,d,e,click;selected=merge(revisit,change))
        @test !haskey(state.seen,"e") && isempty(state.groups["b"].followups)
    end
    T.observe_effect_confirmation!(state,d,e,click;selected=revisit)
    @test length(state.groups["b"].followups)==1
    state.seen
end

@testset "同一连续确认组按版本核验，缺测不支持重绑" begin
    @test isnothing(N.CHANNEL[])
    reference=evidence("original")
    closed=check_ticket()
    N.with_backend(N.contract()) do
        w=N.CHANNEL[]
        sequence=w.kernel.sequence
        @test evidence("original")==reference
        other=evidence("other")
        @test other.versions!=reference.versions
        @test w.kernel.sequence==sequence+1
        N.begin_dispatch!()
        @test isempty(w.ledger.series_proofs)
        @test check_ticket()==closed
        Base.include(Module(),joinpath(@__DIR__,"effect_confirmation.jl"))
        Base.include(Module(),joinpath(@__DIR__,"effect_comparison_integration.jl"))
    end
    @test isnothing(N.CHANNEL[])
end
end
