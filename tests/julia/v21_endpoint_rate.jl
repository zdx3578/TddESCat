module EndpointRateTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects
function reading(n,ticks,k)
    # Independent integer rounding with ties directed upwards.
    q,r=divrem(n*k,ticks)
    q+(r+r>=ticks)
end
@testset "有限范围的取整时钟与反向约束" begin
    for n in 3:28, duration in 2:n, phase in 1:duration
        counts=diff([reading(n,duration,i) for i in 0:phase])
        fits=[d for d in 1:n if phase<=d &&
            diff([reading(n,d,i) for i in 0:phase])==counts]
        expected=length(fits)==1 ? only(fits) : nothing
        @test A.endpoint_rate(counts,n)===expected
    end
    @test isnothing(A.endpoint_rate(Int[],8))
    @test isnothing(A.endpoint_rate([0,1],4))
    @test isnothing(A.endpoint_rate([1,5],4))
    @test isnothing(A.endpoint_rate([2,1,1,3],11))
    for duration in (7,12,18), stride in (1,2)
        extent=duration+1
        horizon=stride*extent
        bank=A.SweepBank()
        command=(3,-1,-1)
        function frame(k)
            image=fill(UInt8(4),7,horizon)
            image[1,1:stride*reading(extent,duration,k)].=8
            image
        end
        for k in 1:duration-1
            a,b=frame(k-1),frame(k)
            change=A.edits(a,b)
            r=A.EffectTrial(a,b,command,string(k),"",length(change),1)
            A.sweep_learn!(bank,r,change)
        end
        observed=Tuple{Int,Int}[]
        checker=p->begin
            append!(observed,p)
            A.local_equalizer(p)
        end
        f=frame(duration-1)
        values,proof=A.sweep_predict(bank,f,command,A.Edit[];equalize=checker)
        @test A.sweep_apply(f,A.Edit[],values)==A.edits(f,frame(duration))
        @test length(proof)==1
        answer=only(proof)
        @test answer.mode==:endpoint && answer.endpoint.ticks==duration
        @test answer.endpoint.phase==duration-1
        @test answer.endpoint.sources==string.(1:duration-1)
        @test length(observed)==duration && all(p->p[1]==p[2],observed)
        @test_throws ErrorException A.sweep_predict(bank,f,command,A.Edit[];equalize=p->Bool[])
        bank.segment+=1
        _,proof=A.sweep_predict(bank,frame(0),command,A.Edit[])
        @test only(proof).endpoint.phase==0
        _,proof=A.sweep_predict(bank,f,command,A.Edit[])
        @test !any(p->p.mode==:endpoint,proof)
    end
end
end
