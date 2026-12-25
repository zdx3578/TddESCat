using Test, TddESCat
module FootprintTests
using Test, TddESCat
const A=TddESCat.AdjacentEffects

@testset "从覆盖差集恢复完整作用与正交无关的停止条件" begin
    for turn in (false,true), step in (-2,2), ink in (1,8), w in (2,4)
        function paint(x,y)
            f=fill(UInt8(6),10,16)
            f[y+1:y+3,x+1:x+w].=ink
            turn ? permutedims(f) : f
        end
        bank=A.FootprintIndex()
        s=A.SweepBank()
        c=(1,-1,-1)
        function observe(x,y,v)
            a,b=paint(x,y),paint(v,y)
            b[1]=4
            push!(s.history,A.EffectTrial(a,b,c,string(length(s.history)+1),"",count(a.!=b),1))
        end
        clock=Dict(1=>4)
        function forecast(f;equalize=A.local_equalizer)
            A.footprint_effect(bank,s,f,c,clock,A.Edit[];equalize)
        end
        observe(5,2,5+step)
        @test isnothing(last(forecast(paint(4,3))))
        observe(5+step,2,5+2step)
        frame=paint(4,3)
        e,p=forecast(frame)
        @test p.mode==:step && p.support==["1","2"]
        @test sort(e)==sort(A.edits(frame,paint(4+step,3)))
        @test length(e)==2*3*min(abs(step),w)
        @test_throws ErrorException forecast(frame;equalize=x->Bool[])
        blocked=copy(frame)
        px=step>0 ? 5+w : 4
        blocked[turn ? CartesianIndex(px,5) : CartesianIndex(5,px)]=3
        @test isnothing(last(forecast(blocked)))
        @test last(forecast(paint(step>0 ? 16-w : 0,3))).mode==:edge
        observe(4,1,4)
        e,hold=forecast(frame)
        @test isempty(e) && hold.mode==:stopped && hold.counterexample=="3"
        observe(4,5,4+step)
        @test last(forecast(frame)).mode==:step
        resize!(s.history,2)
        @test last(forecast(frame)).mode==:step && length(bank.rows)==2
        observe(5,2,5-step)
        @test isnothing(last(forecast(frame)))
        @test isnothing(A.footprint_observation(
            A.EffectTrial(zeros(UInt8,3,4),ones(UInt8,3,4),c,"","",12,1),BitSet()))
    end
end
end
