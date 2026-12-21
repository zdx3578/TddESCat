using Test,TddESCat

@testset "调控使用同一实发后果，控制基准变更和失去证据" begin
    T=TddESCat
    memory=T.OperatorMonitor()
    command=(6,0,0)
    function job(i;before="q$(i-1)",base=(observations=3,changes=1),p=nothing,changed=true)
        ports=(status="forecast",kinds=["a"],emitted=[true],modes=["write"],lengths=[1])
        event="q$i"
        frozen=(;before,version=1,command,history=base,conditioned=nothing,signal="writes",projection=p,ports)
        j=T.regulate_operator(memory,frozen)
        f=T.settle_operator_judgment(j,(;event,status="supported",changed=isnothing(changed) ? nothing : Int(changed)),
            (;event,before,windows=[]),Dict("id"=>6,"x"=>0,"y"=>0))
        T.observe_operator!(memory,f)
        return f
    end
    cold=job(1;base=nothing)
    @test isnothing(cold.regulation) && isnothing(cold.regulation_result)
    first=job(2)
    @test first.regulation.reason==:no_trial && first.regulation.policy==:reference
    @test first.regulation_result.winners==[5]
    @test first.regulation.price.allocated>=0 && first.regulation.price.elapsed_ns>=0
    revised=job(3;changed=false)
    @test revised.regulation.reason==:revised && revised.regulation.policy==:point
    @test revised.regulation.events==["q2"]
    @test revised.regulation_result.selected==(numerator=1,denominator=1)
    @test revised.regulation_result.reference==(numerator=1,denominator=9)
    @test job(4).regulation.reason==:conflict
    p=(route=:projection,history=(observations=3,changes=1),internal=(observations=1,changes=0),external=nothing)
    @test job(5;p,base=(observations=2,changes=2)).regulation.reason==:no_trial
    @test job(6;p).regulation.reason==:ambiguous
    @test job(7;p,before="lost").regulation.reason==:no_trial
    @test isnothing(job(8;p,changed=nothing).regulation_result)
    @test isempty(memory.prefix)
    @test isnothing(job(9;base=(observations=2,changes=2)).regulation)
end

@testset "两两可共用的三个判断仍可能需要区别" begin
    T=TddESCat
    trial=(a,b,allowed)->(profile=(a,b,7),winners=allowed,distinct=(false,true,true))
    rows=[trial(1,2,[1,2]),trial(2,1,[2,3]),trial(1,1,[1,3])]
    result=T.regulatory_readings(rows,(2,2,7))
    @test [r.key for r in result]==[[1],[2]]
    @test result[1].matches==[2] && result[1].eligible==[2,3]
    @test result[2].matches==[1] && result[2].eligible==[1,2]
    @test isempty(T.regulatory_readings([trial(1,1,[1]),trial(1,1,[2])],(1,1,1)))
    @test isempty(T.regulatory_readings(rows,(3,2,7))[1].eligible)
end
