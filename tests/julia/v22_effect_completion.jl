module EffectCompletionTests
using Test, TddESCat
const T=TddESCat
const X=T.ExperimentSearch
const G=T.GeneratedRoutes
const C=(1,-1,-1)
function entry(n,frames;level=0)
    action=Dict("id"=>1)
    event=Dict{String,Any}("event_id"=>"e$n","before_ref"=>"e$(n-1)","sequence"=>n,"action"=>action,
        "completion"=>"confirmed","response_blob"=>"blob$n")
    observation=T.PublicObservation("x","scope",frames,"NOT_FINISHED",level,3,action,[1,2],false)
    (;event,observation)
end

@testset "已有终值问题只接收整项获准的空白范围" begin
    @test isdefined(T.OnlineDriver,:bind_effect_completion!) &&
        T.OnlineDriver.bind_effect_completion! === T.bind_effect_completion!
    image=UInt8[1 2 2;1 1 1]
    a=entry(4,[image])
    action=a.event["action"]
    input=T.freeze_effect_input(a,action)
    relation=T.phase_write_relation(input,T.effect_phase(),[])
    base=T.freeze_effect_contract(input,[relation];trace=(;reason="observational"))
    book=G.Memory()
    prior=(;event="e3",binding="old",group="g",authorized=true)
    book.stats[X.placement_key("problem")]=prior
    opening=(;event="e3",seal="earlier",qualified=["old"])
    book.stats[X.REACH*"e3"]=opening
    row=(;path="reuse",problem="problem",ancestor="old",previous=X.application_stamp(prior),binding="new",
        slot=1,prior=2,value=3,execution=(;value=3),sites=[2,3],final=[2,2],use=true)
    law=(;targets=[2,3],problem="problem",prior=2,value=3)
    forecast=(;command=C,edits=[(0,0,0,1,4)],expects_empty=false)
    function request(;record=row,source=law,stamp="current",ready=true)
        consumer=X.placement_forecast("e4",C,true,[record])
        placements=(;state="checked",rows=[record],programs=[source],complete=ready,consumer,control=false)
        (;before="e4",selected=C,authority=false,mode="full",seal=stamp,placements,reads=["e2","e3","e4"])
    end
    uses=request()
    at=merge(row,(;path="trial"))
    trial=request(record=merge(at,(;use=false)))
    confirmed=(;binding=at.binding,group="g0",status="supported",separation="separate",equal=true)
    @test T.qualified_effects(trial,(;placements=[confirmed]))==["new"]
    for item in ((;status="refuted"),(;equal=false),(;separation="overlap"))
        @test isempty(T.qualified_effects(trial,(;placements=[merge(confirmed,item)])))
    end
    for shape in ((;binding="crossed"),(;group=nothing))
        @test_throws ErrorException T.qualified_effects(trial,(;placements=[merge(confirmed,shape)]))
    end
    @test isempty(T.qualified_effects(uses,(;placements=[confirmed])))
    @test isempty(T.qualified_effects(request(record=merge(at,(;use=false)),ready=false),
                                      (;placements=[confirmed])))
    supplement(;task=base,issue=uses,screen=forecast,invalid=Set{String}())=
        T.complete_effect_task(task,input,issue,screen,book,invalid)
    task=supplement()
    @test task!=base && T.effect_baseline(task)==base && !task.completion.control
    @test only(task.relations).writes==[(1,0,2,3),(2,0,2,3)]
    @test !only(task.relations).full && isempty(only(task.relations).holds)
    @test only(task.relations).proofs==[(;first=(1,0),proof=["new"])]
    @test supplement(issue=request(ready=false))==base
    @test supplement(issue=request(source=merge(law,(;targets=[2,3,4]))))==base
    @test supplement(issue=request(record=merge(row,(;use=false))))==base
    mixed=request(record=merge(row,(;final=[2,3])))
    @test_throws ErrorException supplement(issue=mixed)
    @test supplement(issue=mixed,screen=merge(forecast,(;edits=[(0,2,0,2,3)])))==base
    screen=merge(forecast,(;edits=[(0,2,0,2,3)]))
    contrast=(;state="extension",reference=[3],foreign=Int[])
    source=merge(law,(;contrast,context=(;state="consistent",misses=Int[])))
    function certified(record,program=source)
        issue=request(;record,source=program)
        merge(issue,(;placements=merge(issue.placements,(;version=10))))
    end
    for (sites,final) in (([2,3],[2,3]),([2],[2]))
        record=merge(row,(;sites,final,reference=fill(2,length(sites)),latest=final,cold=3,domain_last=2))
        issue=certified(record)
        extended=supplement(;issue,screen)
        @test only(extended.relations).writes==[(1,0,2,3)]
        @test only(extended.completion.partitions).protected==[3]
        @test supplement(;issue,screen,invalid=Set(["old"]))==base
        @test supplement(;issue=certified(record,merge(source,(;contrast=merge(contrast,(;reference=[2]))))),screen)==base
        r=(;binding="new",actual=fill(3,length(sites)),status="supported",equal=true,separation="separate")
        payment=T.effect_completion_receipt(extended,issue,(;placements=[r],boundary="continuous"),Set{String}())
        @test payment.delta.unchanged==payment.delta.final==1
        empty!(only(extended.completion.partitions).protected)
        @test_throws ErrorException T.check_effect_completion(extended,base,input,issue,screen,book,Set{String}())
    end
    @test supplement(issue=merge(uses,(;mode="shadow")))==base
    for id in ("old","earlier","e3","g","current","new")
        @test supplement(invalid=Set([id]))==base
    end
    @test_throws ErrorException supplement(screen=merge(forecast,(;command=(2,-1,-1))))
    @test_throws ErrorException supplement(screen=merge(forecast,(;edits=[(0,1,0,2,3)])))
    for rel in (T.phase_write_relation(input,T.effect_phase(0),[]),
                T.phase_write_relation(input,T.effect_phase(),[(0,0,1,"old")]),
                T.phase_write_relation(input,T.effect_phase(),[(0,0,4,"old")]),
                T.phase_write_relation(input,T.effect_phase(),[];closed=false))
        other=T.freeze_effect_contract(input,[rel];trace=base.trace)
        @test supplement(task=other)==other
    end
    erase=merge(task,(;relations=base.relations))
    @test_throws ErrorException T.check_effect_completion(erase,base,input,uses,forecast,book,Set{String}())
    @test_throws ErrorException T.check_effect_completion(base,base,input,uses,forecast,book,Set{String}())
    @test T.check_effect_completion(task,base,input,uses,forecast,book,Set{String}())
    @test_throws ErrorException T.check_effect_completion(task,base,input,uses,forecast,book,Set(["old"]))
    delete!(book.stats,X.REACH*"e3")
    @test supplement()==base
    book.stats[X.REACH*"e3"]=opening
    delete!(book.stats,X.placement_key("problem"))
    @test supplement()==base
    book.stats[X.placement_key("problem")]=prior
    function settle(;last=UInt8[4 3 3;1 1 1],revoke=String[],state="supported",cut=false,different=false)
        b=entry(5,[image,last];level=Int(cut))
        misses=count(i->T.GeneratedReads.ink(last,i)!=3,[2,3])
        errors=(;predicted=misses,original=2,unchanged=2,latest=2,domain_last=nothing,final=2,cold=misses)
        result=(;binding="new",group="h",status=state,equal=state=="supported",
                separation=state=="unknown" ? "overlap" : "separate",errors)
        paid=(;event="e5",placements=[result],boundary=cut ? "level_boundary" : "continuous")
        original=different ? request(stamp="other") : uses
        T.judge_completed_effect(task,original,paid,a,b,T.receipt_pattern(a,b),Set(revoke))
    end
    report=settle()
    @test report.status=="undecided" && report.completion.status=="supported"
    @test only(report.verdicts).status=="local_support"
    @test only(report.verdicts).score.outside==[(0,0)]
    @test report.completion.delta.final==2 && report.completion.delta.cold==0 &&
        isnothing(report.completion.delta.domain_last)
    @test only(settle(last=image,state="refuted").verdicts).status=="refuted"
    local_only=settle(state="refuted")
    @test only(local_only.verdicts).status=="local_support" && local_only.completion.status=="refuted"
    @test local_only.status=="undecided"
    for report in (settle(state="withdrawn"),settle(revoke=["old"]),settle(state="unknown"))
        @test only(report.verdicts).status=="uncommitted" && isnothing(report.completion.delta)
    end
    @test settle(cut=true).completion.status=="boundary"
    @test_throws ErrorException settle(different=true)
end

end
