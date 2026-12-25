module CoupledTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects

@testset "两个成员共用位移方向和独立遮挡" begin
    for ink in (2,7), scale in (1,2), mirror in (-1,1)
        along,across=(1,-1,-1),(2,-1,-1)
        function image(x,y; drift=0)
            local f=fill(UInt8(6),15scale,21scale)
            function paint(i,j,k)
                f[j*scale+1:(j+1)*scale,i*scale+1:(i+2)*scale].=k
            end
            paint(2+x,2+y,ink)
            paint(13+mirror*x+drift,2+y,4)
            f
        end
        trial(a,b,c,k)=A.EffectTrial(a,b,c,string(k),"",count(a.!=b),1)
        rows=[trial(image(0,0),image(1,0),along,1)]
        bank=A.CoupledBank()
        forecast(f,c=along;equalize=A.local_equalizer)=
            A.coupled_effect(bank,rows,f,c,Dict(1=>6),A.Edit[];equalize)
        @test isnothing(last(forecast(image(1,0))))
        push!(rows,trial(image(1,0),image(1,2),across,2))
        f=image(1,2)
        edits,p=forecast(f)
        @test p.mode==:step && p.direction==(mirror,1,false)
        @test Set(edits)==Set(A.edits(f,image(2,2)))
        @test p.support==["1","2"] && p.source=="1"
        @test Set(first(forecast(f,across)))==Set(A.edits(f,image(1,4)))
        @test isnothing(last(forecast(f,(3,-1,-1))))
        @test isnothing(last(forecast(image(1,2;drift=1))))
        @test_throws ErrorException forecast(f;equalize=k->Bool[])
        @test last(forecast(image(1,11),across)).mode==:held
        # A transient obstruction away from both supports is outside the proposal.
        z=copy(f);z[end,end]=1
        @test Set(first(forecast(z)))==Set(A.edits(f,image(2,2)))
        push!(rows,trial(image(1,2),image(3,2),along,3))
        @test isnothing(last(forecast(image(3,2))))
        @test p.support==["1","2"]
        resize!(rows,2)
        @test Set(first(forecast(f)))==Set(edits)
        pair=bank.pair
        @test length(pair.heading)==1
        left=copy(pair.origin)
        left[2]=left[1]
        painted=A.coupled_render(pair,left)
        original=copy(painted)
        u,v=left[1]
        alt=pair.parts[1].primary
        painted[v+1,u+1]=alt
        A.coupled_render(pair,left;sample=original)
        A.coupled_render(pair,left;sample=painted)
        @test A.coupled_render(pair,left)[v+1,u+1]==pair.scene[v+1,u+1]
        other=[(x,y+2scale) for (x,y) in left]
        learned=A.coupled_render(pair,other)
        learned[v+2scale+1,u+1]=alt
        A.coupled_render(pair,other;sample=learned)
        @test A.coupled_render(pair,other)[v+2scale+1,u+1]==alt
        empty!(rows)
        @test isnothing(last(forecast(f)))
    end
end
end
