using Test,TddESCat
module FrontierBlockTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects

function observe!(bank,pre,post,cmd)
    d=A.edits(pre,post)
    k=length(bank.history)
    A.sweep_learn!(bank,A.EffectTrial(pre,post,cmd,string(k+1),string(k),length(d),bank.segment),d)
end

@testset "独立相位以外的整块推进与可逆绑定" begin
    for (w,h,ink) in ((3,2,8),(4,3,10)), transpose in (false,true)
        function image(n,tick)
            f=fill(UInt8(1),17,37)
            f[6:5+h,3:2+n*w].=ink
            f[1,1:tick].=6
            transpose ? permutedims(f) : f
        end
        forward=(6,3,3)
        reverse=(6,12,12)
        sweeps=A.SweepBank()
        index=A.BlockHistory()
        for n in 1:2
            observe!(sweeps,image(n,n-1),image(n+1,n),forward)
        end
        function predict(n,i,key;domain=true)
            val=Dict{Int,Int}()
            if domain
                for k in 0:7
                    val[1+(transpose ? k : k*17)]=k<=i ? 6 : 1
                end
            end
            A.block_effect(index,sweeps,image(n,i),key,val,A.Edit[])
        end
        @test predict(3,2,forward;domain=false)==(A.Edit[],nothing)
        outcome,proof=predict(3,2,(6,4,4))
        @test sort(outcome)==A.edits(image(3,2),image(4,2))
        @test proof.mode==:step && proof.sources==["1","2"]
        @test predict(3,2,forward)==(outcome,proof)
        @test index.through==2 && length(index.positive)==2
        observe!(sweeps,image(3,2),image(2,3),reverse)
        back,witness=predict(2,3,reverse)
        @test sort(back)==A.edits(image(2,3),image(1,3))
        @test (witness.dx,witness.dy)==(-proof.dx,-proof.dy)
        observe!(sweeps,image(2,3),image(2,4),reverse)
        stopped,counter=predict(2,4,reverse)
        @test isempty(stopped)
        @test counter.mode==:stopped && counter.counterexample=="4"
        A.index_blocks!(index,sweeps.history,Dict(1=>-1))
        @test isempty(index.axes)
        @test last(predict(2,4,reverse)).mode==:stopped
        fresh=A.SweepBank()
        freshindex=A.BlockHistory()
        observe!(fresh,image(1,0),image(2,0),forward)
        fresh.segment+=1
        observe!(fresh,image(2,0),image(3,0),forward)
        A.index_blocks!(freshindex,fresh.history,Dict(1=>1))
        @test isempty(freshindex.axes)
    end
end
end
