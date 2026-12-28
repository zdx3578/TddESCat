module SelfForecastTests
using TddESCat,Test
const T=TddESCat
const N=T.NativeActionCategory
raw(x)=T.parse_json(T.JSON.json(x))
function evidence(i,action,outcome)
    fields=Dict("wrong_write"=>outcome,"ordered_path"=>false)
    Dict("group"=>"g$i", "rows"=>[Dict("task"=>k,"failed"=>v) for (k,v) in fields])
end

@testset "窗末冻结，同一来源一次，后继先读后判" begin
    scope=(;before=Dict("levels_completed"=>1),after=Dict("levels_completed"=>1))
    items=[(;event="e$i",sequence=i+2,action=Dict("id"=>i<4 ? 6 : 2),
            public_observation=scope,check="check$i",verdict="L") for i in 1:5]
    groups=Dict("e$i"=>"g$i" for i in 1:5)
    inputs=Dict("e$i"=>evidence(i,items[i].action["id"],isodd(i)) for i in 1:5)
    row=(;phase="settled",frozen=false,final=false,cognition=(;open=Dict()),source_sequence=7,
          start_step=1,end_step=5,id="w1",game="fixture",interventions=items)
    propose(r=row,invalid=Set{String}())=T.self_forecast_publication(r,inputs,groups,invalid,"parent")
    expected=propose()
    @test isnothing(propose(merge(row,(;cognition=(;open=Dict("e4"=>1)),))))
    @test isnothing(propose(merge(row,(;final=true))))
    @test isnothing(propose(merge(row,(;phase="cognitive_timeout"))))
    @test isnothing(propose(merge(row,(;frozen=true))))
    @test isnothing(propose(merge(row,(;end_step=4))))
    @test length(expected.rules)==4
    @test expected.sources==["e$i" for i in 1:5]
    @test only([x.warn for x in expected.rules if x.action==6 && x.task=="wrong_write"])===true
    @test only([x.warn for x in expected.rules if x.action==2 && x.task=="wrong_write"])===nothing
    @test only([x.warn for x in expected.rules if x.action==6 && x.task=="ordered_path"])===false
    N.with_backend(N.contract()) do
        @test propose()==expected
        @test propose(row,Set(["e2"])).sources==["e1","e3","e4","e5"]
        groups["e3"]="g1"
        inputs["e3"]["group"]="g1"
        @test isnothing(only([x.warn for x in propose().rules if x.action==6 && x.task=="wrong_write"]))
        inputs["e3"]["group"]="g3"
        @test_throws ErrorException propose()
        groups["e3"]="g3"
    end
    manifest=raw((;event="e5",sequence=7,cognitive_progress=(;open=Dict(),counts=Dict("N"=>5)),
        self_diagnosis=(;record="proof",window="w1")))
    doc=raw(merge(row,(;self_forecast=expected)))
    record=Dict{String,Any}("command_id"=>"c6","action"=>Dict("id"=>6),"before_ref"=>"e5",
        "operational_domain"=>(;counts=Dict("tested_members"=>7),offers=[],probes=[]))
    base=T.self_scope(record,1)
    apply(b=base;g="parent",bad=String[])=T.forecast_application(b,"epoch",manifest,
        ref->(ref=="proof" ? doc : error("wrong publication")),()->g,bad)
    readout=apply()
    @test readout.status=="read" && length(readout.rules)==2
    @test apply(;g="child").status=="changed_generator"
    @test apply(;bad=["e4"]).status=="withdrawn"
    @test apply(;bad=["g4"]).status=="withdrawn"
    @test apply(T.self_scope(record,2)).status=="changed_scope"
    manifest["sequence"]=8
    @test apply().status=="changed_scope"
    manifest["sequence"]=7
    manifest["cognitive_progress"]["open"]["e5"]=true
    @test apply().status=="pending"
    empty!(manifest["cognitive_progress"]["open"])
    doc["source_sequence"]=8
    @test_throws ErrorException apply()
    doc["source_sequence"]=7
    receipt=Dict{String,Any}("source_independence"=>(;group="g6"),"adjacent_effect"=>
        (;status="settled",predicted=1,wrong=0,changed=1,missed=1,ordered=(;status=:scored,exact=false),
          operational=[(;hit=true),(;hit=false)]))
    grade=T.settle_self_forecast(readout,receipt)
    @test length(grade.rows)==5
    @test [i.outcome for i in grade.rows]==["false_alarm","miss","miss","miss","miss"]
    @test raw(grade)==raw(T.settle_self_forecast(raw(readout),raw(receipt)))
    if !isempty(ARGS)
        T.atomic_json(only(ARGS),(;model=expected,readout,grade))
    end
    receipt["source_independence"]=(;group="g4")
    @test all(r->r.outcome=="unscored",T.settle_self_forecast(readout,receipt).rows)
    receipt["source_independence"]=(;group="g1")
    @test all(r->r.outcome=="unscored",filter(r->r.task in ("wrong_write","ordered_path"),
        T.settle_self_forecast(readout,receipt).rows))
    receipt["adjacent_effect"]=(;status="boundary")
    @test isempty(T.settle_self_forecast(readout,receipt).rows)
end
end

include("v22_self_witnesses.jl")
