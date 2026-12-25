using Test,TddESCat
module OrientedTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects
@testset "两个不同支持之间交换位置、方向与读法" begin
    for ink in (1,9), step in (4,6)
        function pose(x,y,filled,flip=false)
            frame=fill(UInt8(3),13,18)
            highlight=flip ? 1 : 0
            frame[y+1+highlight,x+1:x+2].=ink
            frame[y+2-highlight,x+1]=7
            filled && (frame[y+2-highlight,x+2]=ink)
            frame
        end
        command=(3,-1,-1)
        trial(f,g,c,id)=A.EffectTrial(f,g,c,string(id),"",count(f.!=g),1)
        records=[trial(pose(1,2,false),pose(1+step,2,true),command,1)]
        bank=A.OrientationBank()
        function forecast(f,c=command;equalize=A.local_equalizer)
            A.orientation_effect(bank,records,f,c,Dict(1=>2),A.Edit[];equalize)
        end
        before=pose(3,5,false,true)
        after=pose(3+step,5,true,true)
        e,proof=forecast(before)
        @test proof.mode==:step && proof.reading.event=="1"
        @test sort(e)==sort(A.edits(before,after))
        @test isnothing(last(forecast(before,(2,-1,-1))))
        @test_throws ErrorException forecast(before;equalize=p->Bool[])
        @test isnothing(last(forecast(fill(UInt8(3),size(before)))))
        second=(5,-1,-1)
        push!(records,trial(pose(3,7,false),pose(3,7-step,true),second,2))
        f=permutedims(pose(3,4,false))
        r=permutedims(pose(3+step,4,true))
        third=(1,-1,-1)
        push!(records,trial(pose(1,1,false),pose(1,1+step,true),third,3))
        @test sort(first(forecast(f,third)))==sort(A.edits(f,r))
        push!(records,trial(after,before,command,4))
        @test isnothing(last(forecast(before)))
        resize!(records,1)
        @test sort(first(forecast(before)))==sort(A.edits(before,after))
    end
end
end
