module IntervalRateTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects
function readout(n,ticks,k)
    whole,r=divrem(k*n,ticks)
    whole+Int(2r>=ticks)
end
@testset "静止前缀约束时间区间，多个周期允许相同下一读数" begin
    for extent in 2:10, duration in extent+1:3extent, k in 1:duration
        samples=diff([readout(extent,duration,i) for i in 0:k])
        actual=A.period_interval(samples,extent)
        if sum(samples)==0
            @test isnothing(actual)
        else
            limit=2*extent*findfirst(>(0),samples)
            fits=[d for d in k:limit if all(readout(extent,d,j)-readout(extent,d,j-1)==samples[j] for j in eachindex(samples))]
            @test !isnothing(actual) && collect(first(actual):last(actual))==fits
        end
    end
    for invalid in (Int[],[0,0,0],[1,-1],[1,0,0,1],[8,1])
        @test isnothing(A.period_interval(invalid,8))
    end
    t=(;stride=2)
    rows=[(;event=string(i)) for i in 1:5]
    prior=(;reference=[0,1,0,1],witnesses=1:4)
    choice=f->A.interval_projection(t,rows,4,4,prior,8,f)
    mode,delta,proof=choice(A.local_equalizer)
    @test (mode,delta,proof.lo,proof.hi)==(:interval,0,17,21)
    @test proof.sources==string.(1:4)
    @test isnothing(choice(p->falses(length(p))))
    @test_throws ErrorException choice(p->Bool[])
    @test isnothing(A.interval_projection(t,rows,3,4,prior,8,A.local_equalizer))
    ambiguous=(;reference=[0,1,0,1,0],witnesses=1:5)
    @test isnothing(A.interval_projection(t,rows,4,5,ambiguous,8,A.local_equalizer))
    for duration in (19,23), stride in (1,2), vertical in (true,false), invert in (true,false)
        extent=8
        horizon=stride*extent
        bank=A.SweepBank()
        command=(2,-1,-1)
        function frame(k)
            image=fill(UInt8(2),5,horizon+2)
            image[2,2:horizon+1].=6
            image[2,2:stride*readout(extent,duration,k)+1].=7
            invert && (image=reverse(image;dims=2))
            vertical ? permutedims(image) : image
        end
        lastphase=duration==19 ? 4 : 5
        for k in 1:lastphase
            a,b=frame(k-1),frame(k)
            change=A.edits(a,b)
            A.sweep_learn!(bank,A.EffectTrial(a,b,command,string(k),"",length(change),1),change)
        end
        f=frame(lastphase)
        values,proofs=A.sweep_predict(bank,f,command,A.Edit[])
        @test A.sweep_apply(f,A.Edit[],values)==A.edits(f,frame(lastphase+1))
        @test length(proofs)==1
        report=only(proofs)
        @test report.mode==:interval && report.interval.lo<=duration<=report.interval.hi
        @test report.interval.sources==string.(1:lastphase)
        @test_throws ErrorException A.sweep_predict(bank,f,command,A.Edit[];equalize=p->Bool[])
        bank.segment+=1
        _,proofs=A.sweep_predict(bank,frame(0),command,A.Edit[])
        @test only(proofs).interval.phase==0
        _,proofs=A.sweep_predict(bank,f,command,A.Edit[])
        @test !any(p->p.mode==:interval,proofs)
    end
end
end
