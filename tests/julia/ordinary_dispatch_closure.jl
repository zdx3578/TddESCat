using TddESCat, Test

@testset "Ordinary learning dispatch checks the durable denominator before transport" begin
    T=TddESCat
    event=Dict("event_id"=>"b","before_ref"=>"a","sequence"=>2,"action"=>Dict("id"=>1))
    closure=T.InterventionClosure()
    counts=Dict("N"=>1,"L"=>0,"R"=>0,"T"=>0,"F"=>1,"O"=>0)
    progress=Dict("counts"=>counts,"open"=>Dict{String,Any}(),"latest"=>nothing)
    previous=Dict("cognitive_progress"=>progress)
    ticket=(;kind=:action,decision_sha256="new",cognitive_independence=nothing)
    run=(;state=(intervention_closure=closure,),ticket,enforce_ordinary_closure=true)
    advance(previous,run)=T.cognitive_progress(event,"dispatch",previous,"parent",run,nothing)
    @test_throws "failed confirmed intervention" advance(previous,run)
    # A restart loads JSON counts without relying on the in-memory verdict table.
    restored=T.parse_json(T.JSON.json(previous))
    @test_throws "failed confirmed intervention" advance(restored,run)
    counts["F"]=0
    counts["L"]=1
    @test advance(previous,run).counts["L"]==1

    failure=(;owner="event_fit",reason="required_cognition_deadline",elapsed_seconds=2.3,limit_seconds=2)
    @test T.timed_dispatch_exception(failure,nothing,"T")
    @test T.timed_dispatch_exception(nothing,failure,"O")
    @test !T.timed_dispatch_exception(merge(failure,(elapsed_seconds=1.2,)),nothing,"T")
    @test !T.timed_dispatch_exception(nothing,nothing,"O")
    @test !T.timed_dispatch_exception((reason="isolated_endpoint_failure",),failure,"F")

    open=(;event="b",before="a",response="raw",stage=:event_fit,failure,
          ticket=(decision_sha256="orig",),required_endpoints=String[],fit=(;))
    closure.unfinished["b"]=open
    record=Dict{String,Any}("before"=>"a","response"=>"raw","decision"=>"orig","dispatch"=>"original",
                "status"=>"T","sequence"=>2,"failure"=>failure,"stage"=>"event_fit")
    progress["open"]["b"]=record
    counts["L"]=0
    counts["T"]=1
    isolated=(;before="b",decision="new",unfinished=["b"])
    isolated_run=merge(run,(ticket=merge(ticket,(cognitive_independence=isolated,)),))
    @test_throws "unfinished intervention" advance(previous,run)
    @test advance(previous,isolated_run).counts["T"]==1
    closure.unfinished["b"]=merge(open,(failure=nothing,))
    @test_throws "measured optimization timeout" advance(previous,isolated_run)
    closure.unfinished["b"]=merge(open,(failure=nothing,endpoint_timeout=failure,))
    @test advance(previous,isolated_run).counts["O"]==1
end
