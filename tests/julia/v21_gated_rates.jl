using Test, TddESCat
module GatedRateTests
using Test, TddESCat
const A=TddESCat.AdjacentEffects

@testset "异步输入与中断后的可见相位" begin
    for word in ([1,0],[1,1,0],[2,0,1,0],[1,0,2,1,0])
        history=repeat(word,4)
        for k in 1:length(word)
            fresh=history[k:k+length(word)-1]
            @test A.resumed_sweep(history,fresh)==word[k]
            @test isnothing(A.resumed_sweep(history,fresh[2:end]))
            @test isnothing(A.resumed_sweep(history,vcat(fresh[1:end-1],9)))
        end
    end
    @test isnothing(A.resumed_sweep(fill(2,9),fill(2,9)))
    @test isnothing(A.resumed_sweep([1,0,1,0],[0,1]))
    # Contradict the hypothesis of a single unconditional clock.
    for reverse in (false,true), turn in (false,true)
        function frame(n)
            f=fill(UInt8(2),7,23)
            f[3,1:n].=4
            reverse && (f=f[:,end:-1:1])
            turn ? permutedims(f) : f
        end
        move=(2,-1,-1)
        pause=(4,-1,-1)
        bank=A.SweepBank()
        k=0
        for (i,c) in enumerate([move,move,pause,move,pause,pause,move,move,pause])
            start=frame(k)
            k+=Int(c==move)
            dest=frame(k)
            d=A.edits(start,dest)
            A.sweep_learn!(bank,A.EffectTrial(start,dest,c,string(i),string(i-1),length(d),bank.segment),d)
        end
        for c in (move,pause)
            readings,proof=A.sweep_predict(bank,frame(k),c,A.Edit[])
            @test only(proof).mode==:clock_type
            @test A.sweep_apply(frame(k),A.Edit[],readings)==A.edits(frame(k),frame(k+Int(c==move)))
        end
        bank.segment+=1
        _,fresh=A.sweep_predict(bank,frame(k),pause,A.Edit[])
        @test !any(r->r.mode==:clock_type,fresh)
    end
end

end
