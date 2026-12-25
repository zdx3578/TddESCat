module FixedControlChecks
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const purpose=A.Edit[(0,0,1,2),(0,1,3,4)]
const chosen=(1,-1,-1)
const rival=(2,-1,-1)
const other=(6,1,0)
readout(c,ed=A.Edit[];hold=false,held=A.Edit[])=A.ControlReading(c,ed,held,hold,String[])
rank(items;kw...)=A.compare_controls(purpose,items,chosen,rival;kw...)

@testset "多格控制目的保留全部未知和对照结果" begin
    a=readout(chosen,purpose[1:1])
    b=readout(rival)
    c=readout(other,purpose)
    seen=Ref(0)
    equalize=rows->begin
        seen[]+=length(rows)
        A.local_equalizer(rows)
    end
    r=rank([a,b,c];equalize)
    @test seen[]==3
    @test r.selected==other && r.reason==:complete_substitute
    @test r.strict==:unknown && r.scores[1].unknown==1 && r.scores[2].unknown==2
    b=readout(rival;hold=true)
    @test rank([c,b,a]).strict==:supported
    @test rank([b,c,a]).selected==other
    @test rank([a,readout(rival,purpose[1:1]),c]).strict==:refuted
    @test rank([readout(chosen,purpose),b,c]).selected==chosen
    @test rank([a,b]).reason==:unresolved
    refused=readout(chosen;held=A.Edit[(0,1,3,3)])
    @test rank([refused,b]).reason==:no_complete_substitute
    @test rank([refused,b]).strict==:refuted
    @test_throws ErrorException rank([a,b];equalize=x->Bool[])
    @test_throws ErrorException rank([c,c,a,b])
    @test_throws ErrorException rank([a,b,readout((7,-1,-1))])
    @test_throws ErrorException rank([a,b,readout(other,[purpose;purpose])])
    @test_throws ErrorException A.compare_controls([purpose;purpose],[a,b],chosen,rival)
end
end
