using Test, TddESCat
module ContactTests
using Test, TddESCat
const A=TddESCat.AdjacentEffects

@testset "点击点与遮挡地面的可执行重新绑定" begin
    for w in (2,4), h in (2,3), ink in (3,7), off in (0,1)
        function paint(i,j)
            frame=fill(UInt8(1),13,25)
            frame[5,10]=5
            frame[j+1:j+h,i+1:i+w].=ink
            frame[1,20:22].=ink
            frame
        end
        st=A.ContactIndex()
        s=A.SweepBank()
        function add(i,j,x,y)
            f,g=paint(i,j),paint(x,y)
            push!(s.history,A.EffectTrial(f,g,(6,x+off,y+1),string(length(s.history)+1),"",count(f.!=g),1))
        end
        clock=Dict(1=>4)
        add(2,3,6,3)
        function predict(a,b,x,y;equalize=A.local_equalizer)
            A.contact_effect(st,s,paint(a,b),(6,x,y),clock,A.Edit[];equalize)
        end
        @test isnothing(last(predict(6,3,5,3)))
        add(6,3,9,3)
        e,proof=predict(9,3,10+off,5)
        @test proof.mode==:placed && proof.offset==(off,1) && proof.dst==(10,4)
        @test sort(e)==sort(A.edits(paint(9,3),paint(10,4)))
        @test (9,4,ink,5) in e
        @test last(predict(9,3,0,0)).mode==:idle
        @test last(predict(9,3,24,12)).mode==:far
        @test_throws ErrorException predict(9,3,10,5;equalize=x->Bool[])
        @test isnothing(last(predict(9,3,-1,3)))
        @test isnothing(last(predict(8,7,10,4)))
        @test isnothing(last(A.contact_effect(st,s,paint(9,3),(3,-1,-1),clock,A.Edit[])))
        add(9,3,6,3)
        push!(s.history,A.EffectTrial(paint(6,3),paint(9,3),(6,10-off,4),"dispute","",1,1))
        @test isnothing(last(predict(9,3,7,3)))
        resize!(s.history,2)
        @test last(predict(9,3,11,4)).mode==:placed
    end
end
end
